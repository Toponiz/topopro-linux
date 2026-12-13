"""Portal web de TopoPro Suite en el servidor Linux (sin pantalla).

    http://IP-del-servidor:8120/          usuario admin; contraseña inicial en /var/lib/topopro/portal_clave_inicial.txt

Cada programa (Playout, Schedule, Titles, Break, Director) corre como servicio con su propia pantalla
virtual (Xvnc, ver topopro-app). El portal muestra esa pantalla en el navegador con noVNC, deja
iniciar / detener / reiniciar cada servicio y ver su registro. Core, OBS Bridge y Espejo no tienen
ventana: se ve su estado.

La pantalla de cada programa escucha en un socket Unix que sólo puede abrir el usuario topopro; el
navegador llega a ella únicamente por este portal, después de entrar con usuario y contraseña. Los POST
piden la cabecera X-TopoPro, la cookie es HttpOnly y SameSite=Strict y el WebSocket controla el Origin.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

log = logging.getLogger("portal")

DATA_DIR = Path(os.environ.get("TOPOPRO_DATA", "/var/lib/topopro"))
CONFIG_FILE = DATA_DIR / "portal.json"
PASSWORD_FILE = DATA_DIR / "portal_clave_inicial.txt"
VNC_DIR = DATA_DIR / "vnc"
WEB_DIR = Path(__file__).resolve().parent / "portal"
NOVNC_DIR = Path(os.environ.get("TOPOPRO_NOVNC", "/usr/share/novnc"))
SESSION_HOURS = 12
MAX_BODY = 64 * 1024
ITERATIONS = 200_000
FAILS_LIMIT, FAILS_WINDOW = 8, 600.0

# clave → (nombre, unidad de systemd o None, ¿tiene pantalla?, descripción)
APPS = {
    "playout": ("Playout", "topopro-app@playout", True, "Emisión de la programación"),
    "schedule": ("Schedule", "topopro-app@schedule", True, "Grilla de programación"),
    "titles": ("Titles", "topopro-app@titles", True, "Zócalos, ticker y gráficos"),
    "break": ("Break", "topopro-app@break", True, "Tandas publicitarias"),
    "director": ("Director", "topopro-app@director", True, "Motor de emisión de Playout"),
    "core": ("Core", "topopro-app@core", False, "Control remoto desde el celular"),
}
# Procesos sin servicio propio: los abre Playout (como en Windows). Se buscan por su script.
HIJOS = {
    "obs_bridge": ("OBS Bridge", "topopro_obs_bridge.py", "Conexión de Playout con OBS (lo abre Playout)"),
    "espejo": ("Espejo", "topopro_espejo.py", "Motor de respaldo (lo abre Playout)"),
}
ENGINE_UNIT = "topopro-engine"
ACCIONES = {"start", "stop", "restart"}


# ------------------------------------------------------------------ contraseña y configuración
def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), ITERATIONS).hex()
    return f"pbkdf2${ITERATIONS}${salt}${digest}"


def check_password(stored: str, password: str) -> bool:
    try:
        _, rounds, salt, digest = stored.split("$")
        mine = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(rounds)).hex()
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(mine, digest)


def load_config() -> dict:
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(config: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONFIG_FILE)


def ensure_password(config: dict) -> str | None:
    """Sin contraseña guardada se genera una y queda en portal_clave_inicial.txt (sólo la lee el
    usuario del servicio o root). Al cambiarla desde el portal ese archivo se borra."""
    config.setdefault("user", "admin")
    if config.get("hash"):
        return None
    password = secrets.token_urlsafe(9)
    config["hash"] = hash_password(password)
    save_config(config)
    PASSWORD_FILE.write_text(f"Usuario: {config['user']}\nContraseña: {password}\n", encoding="utf-8")
    try:
        os.chmod(PASSWORD_FILE, 0o600)
    except OSError:
        pass
    return password


# ------------------------------------------------------------------ servicios
def _run(args: list[str], timeout: float = 15) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                          env={**os.environ, "SYSTEMD_PAGER": "", "SYSTEMD_COLORS": "0"})


def unit_state(unit: str) -> dict:
    try:
        out = _run(["systemctl", "show", f"{unit}.service", "--no-pager",
                    "-p", "ActiveState,SubState,ActiveEnterTimestamp,NRestarts,UnitFileState,LoadState"]).stdout
    except (OSError, subprocess.SubprocessError):
        return {"estado": "desconocido"}
    props = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    if props.get("LoadState") == "not-found":
        return {"estado": "no instalado"}
    return {"estado": props.get("ActiveState", "desconocido"), "detalle": props.get("SubState", ""),
            "desde": props.get("ActiveEnterTimestamp", ""), "reinicios": props.get("NRestarts", "0"),
            "arranque": props.get("UnitFileState", "")}


def child_pids(script: str) -> list[int]:
    pids = []
    for entry in Path("/proc").iterdir() if Path("/proc").is_dir() else []:
        if not entry.name.isdigit():
            continue
        try:
            args = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if any(Path(a.decode("utf-8", "replace")).name == script for a in args[1:3]):
            pids.append(int(entry.name))
    return pids


def service_action(key: str, action: str) -> None:
    if key not in APPS or action not in ACCIONES:
        raise ValueError("Programa o acción desconocidos")
    # Sin sudo: la regla de polkit (instalar_suite_debian.sh) deja al usuario topopro manejar
    # únicamente las unidades topopro-app@*.
    result = _run(["systemctl", "--no-ask-password", action, f"{APPS[key][1]}.service"], timeout=40)
    if result.returncode:
        raise ValueError((result.stderr or result.stdout or "systemctl falló").strip()[:400])
    log.info("Portal: %s %s", action, key)


def journal(key: str, lines: int = 200) -> str:
    if key in APPS:
        unit = APPS[key][1]
    elif key == "engine":
        unit = ENGINE_UNIT
    else:
        raise ValueError("Programa desconocido")
    try:
        result = _run(["journalctl", "-u", f"{unit}.service", "-n", str(lines), "--no-pager", "-o", "short-iso"])
    except (OSError, subprocess.SubprocessError) as exc:
        return f"No se pudo leer el registro: {exc}"
    return result.stdout or result.stderr or "(vacío)"


# ------------------------------------------------------------------ portal
class Portal:
    def __init__(self, config: dict, engine_panel: str):
        self.config = config
        self.engine_panel = engine_panel
        self.sessions: dict[str, float] = {}
        self.fails: dict[str, list[float]] = {}
        self.lock = threading.Lock()

    def login(self, ip: str, user: str, password: str):
        now = time.monotonic()
        with self.lock:
            recent = [t for t in self.fails.get(ip, []) if now - t < FAILS_WINDOW]
            self.fails[ip] = recent
            if len(recent) >= FAILS_LIMIT:
                return None, "demasiados"
        ok = hmac.compare_digest(str(user).encode(), str(self.config.get("user", "admin")).encode())
        ok = check_password(self.config.get("hash", ""), str(password)) and ok
        with self.lock:
            if not ok:
                self.fails[ip].append(now)
                return None, "clave"
            self.fails.pop(ip, None)
            token = secrets.token_urlsafe(32)
            self.sessions = {t: v for t, v in self.sessions.items() if v > now}
            self.sessions[token] = now + SESSION_HOURS * 3600
        log.info("Portal: entró %s", ip)
        return token, None

    def valid(self, token: str | None) -> bool:
        if not token:
            return False
        with self.lock:
            expiry = self.sessions.get(token)
            return expiry is not None and expiry > time.monotonic()

    def logout(self, token: str | None) -> None:
        with self.lock:
            self.sessions.pop(token, None)

    def change_password(self, current: str, new: str, keep: str | None) -> None:
        if not check_password(self.config.get("hash", ""), current):
            raise ValueError("La contraseña actual no es correcta")
        if len(new) < 8:
            raise ValueError("La contraseña nueva tiene que tener al menos 8 caracteres")
        self.config["hash"] = hash_password(new)
        with self.lock:
            self.sessions = {t: v for t, v in self.sessions.items() if t == keep}
        save_config(self.config)
        try:
            PASSWORD_FILE.unlink()
        except OSError:
            pass

    def state(self) -> dict:
        apps = []
        for key, (name, unit, screen, desc) in APPS.items():
            apps.append({"clave": key, "nombre": name, "descripcion": desc, "pantalla": screen,
                         "servicio": True, **unit_state(unit)})
        for key, (name, script, desc) in HIJOS.items():
            pids = child_pids(script)
            apps.append({"clave": key, "nombre": name, "descripcion": desc, "pantalla": False,
                         "servicio": False, "estado": "active" if pids else "inactive",
                         "detalle": f"pid {', '.join(map(str, pids))}" if pids else ""})
        engine = unit_state(ENGINE_UNIT)
        return {"apps": apps, "engine": {**engine, "panel": self.engine_panel},
                "usuario": self.config.get("user", "admin"), "servidor": socket.gethostname()}


# ------------------------------------------------------------------ WebSocket → pantalla (VNC)
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _recv_exact(stream, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = stream.read(n - len(data))
        if not chunk:
            raise ConnectionError("cerrado")
        data += chunk
    return data


def ws_frame(opcode: int, payload: bytes) -> bytes:
    head = bytes([0x80 | opcode])
    n = len(payload)
    if n < 126:
        head += bytes([n])
    elif n < 65536:
        head += bytes([126]) + struct.pack("!H", n)
    else:
        head += bytes([127]) + struct.pack("!Q", n)
    return head + payload


def ws_read(stream) -> tuple[int, bytes]:
    """Un cuadro del navegador (siempre enmascarado). Devuelve (opcode, datos)."""
    b1, b2 = _recv_exact(stream, 2)
    opcode, masked, n = b1 & 0x0F, b2 & 0x80, b2 & 0x7F
    if n == 126:
        n = struct.unpack("!H", _recv_exact(stream, 2))[0]
    elif n == 127:
        n = struct.unpack("!Q", _recv_exact(stream, 8))[0]
    if not masked or n > 16 * 1024 * 1024:
        raise ConnectionError("cuadro inválido")
    mask = _recv_exact(stream, 4)
    data = bytearray(_recv_exact(stream, n))
    for i in range(n):
        data[i] ^= mask[i & 3]
    return opcode, bytes(data)


def open_vnc(key: str) -> socket.socket:
    target = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        target.connect(str(VNC_DIR / f"{key}.sock"))
    except OSError:
        target.close()
        raise
    return target


def vnc_proxy(handler, key: str) -> None:
    try:
        target = open_vnc(key)
    except OSError:
        handler.reply(503, {"error": "La pantalla de ese programa no está andando"})
        return
    accept = base64.b64encode(hashlib.sha1((handler.headers["Sec-WebSocket-Key"] + WS_GUID).encode()).digest())
    protocols = [p.strip() for p in handler.headers.get("Sec-WebSocket-Protocol", "").split(",") if p.strip()]
    lines = ["HTTP/1.1 101 Switching Protocols", "Upgrade: websocket", "Connection: Upgrade",
             f"Sec-WebSocket-Accept: {accept.decode()}"]
    if "binary" in protocols:
        lines.append("Sec-WebSocket-Protocol: binary")
    client = handler.connection
    client.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
    handler.close_connection = True
    send_lock = threading.Lock()
    log.info("Portal: pantalla de %s abierta desde %s", key, handler.client_ip())

    def send(opcode: int, payload: bytes) -> None:
        with send_lock:
            client.sendall(ws_frame(opcode, payload))

    def from_vnc():
        try:
            while True:
                data = target.recv(65536)
                if not data:
                    break
                send(0x2, data)
        except OSError:
            pass
        finally:
            try:
                send(0x8, struct.pack("!H", 1000))
            except OSError:
                pass
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    threading.Thread(target=from_vnc, daemon=True, name=f"vnc-{key}").start()
    try:
        while True:
            opcode, data = ws_read(handler.rfile)
            if opcode in (0x0, 0x1, 0x2):
                target.sendall(data)
            elif opcode == 0x8:
                break
            elif opcode == 0x9:
                send(0xA, data)
    except (ConnectionError, OSError):
        pass
    finally:
        try:
            target.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        target.close()


# ------------------------------------------------------------------ HTTP
CSP = ("default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".mjs": "text/javascript",
         ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon", ".json": "application/json",
         ".wasm": "application/wasm"}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "TopoProPortal"

    @property
    def portal(self) -> Portal:
        return self.server.portal

    def client_ip(self) -> str:
        ip = self.client_address[0] if self.client_address else "?"
        if ip in ("127.0.0.1", "::1"):     # detrás de Cloudflare Tunnel o nginx
            ip = self.headers.get("CF-Connecting-IP") or self.headers.get("X-Real-IP") or ip
        return ip

    def token(self) -> str | None:
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == "topopro_portal":
                return value
        return None

    def https(self) -> bool:
        return (self.headers.get("X-Forwarded-Proto", "").lower() == "https"
                or '"https"' in self.headers.get("CF-Visitor", ""))

    def reply(self, code: int, body=b"", content_type: str = "application/json", headers=None) -> None:
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        charset = "; charset=utf-8" if content_type.startswith(("text", "application/json")) else ""
        self.send_header("Content-Type", content_type + charset)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def static(self, root: Path, name: str) -> None:
        try:
            target = (root / name).resolve()
        except (OSError, ValueError):
            return self.reply(404, "No existe", "text/plain")
        if root.resolve() not in target.parents or not target.is_file():
            return self.reply(404, "No existe", "text/plain")
        self.reply(200, target.read_bytes(), TYPES.get(target.suffix, "application/octet-stream"),
                   {"Content-Security-Policy": CSP})

    def same_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return False
        return urlsplit(origin).netloc.lower() == self.headers.get("Host", "").lower()

    # ---- GET ----
    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path
        if path in ("/", "/index.html"):
            return self.static(WEB_DIR, "index.html")
        if path == "/ver" or path == "/ver.html":
            return self.static(WEB_DIR, "ver.html")
        if path.startswith("/static/"):
            return self.static(WEB_DIR, path[len("/static/"):])
        if not self.portal.valid(self.token()):
            return self.reply(401, {"error": "sesion"})
        if path.startswith("/novnc/"):
            return self.static(NOVNC_DIR, path[len("/novnc/"):])
        if path == "/estado":
            return self.reply(200, self.portal.state())
        if path == "/registro":
            key = (parse_qs(url.query).get("app") or [""])[0]
            try:
                return self.reply(200, journal(key), "text/plain")
            except ValueError as exc:
                return self.reply(400, {"error": str(exc)})
        match = re.fullmatch(r"/pantalla/([a-z_]+)", path)
        if match:
            key = match.group(1)
            if key not in APPS or not APPS[key][2]:
                return self.reply(404, {"error": "no existe"})
            if self.headers.get("Upgrade", "").lower() != "websocket" or not self.headers.get("Sec-WebSocket-Key"):
                return self.reply(400, {"error": "hace falta WebSocket"})
            if not self.same_origin():
                return self.reply(403, {"error": "origen"})
            return vnc_proxy(self, key)
        return self.reply(404, {"error": "no existe"})

    do_HEAD = do_GET

    # ---- POST ----
    def do_POST(self):
        path = urlsplit(self.path).path
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            self.close_connection = True
            return self.reply(413, {"error": "pedido"})
        body = self.rfile.read(length) if length else b""
        if self.headers.get("X-TopoPro") != "1":
            return self.reply(403, {"error": "origen"})
        try:
            data = json.loads(body or b"{}")
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            return self.reply(400, {"error": "pedido"})
        if path == "/login":
            token, error = self.portal.login(self.client_ip(), data.get("usuario", ""), data.get("clave", ""))
            if token is None:
                return self.reply(429 if error == "demasiados" else 401, {"error": error})
            return self.reply(200, {"ok": True}, headers={"Set-Cookie": self.cookie(token, SESSION_HOURS * 3600)})
        if not self.portal.valid(self.token()):
            return self.reply(401, {"error": "sesion"})
        try:
            if path == "/salir":
                self.portal.logout(self.token())
                return self.reply(200, {"ok": True}, headers={"Set-Cookie": self.cookie("", 0)})
            if path == "/clave":
                self.portal.change_password(str(data.get("actual", "")), str(data.get("nueva", "")), self.token())
            elif path == "/servicio":
                service_action(str(data.get("app", "")), str(data.get("accion", "")))
            else:
                return self.reply(404, {"error": "no existe"})
        except ValueError as exc:
            return self.reply(400, {"error": str(exc)})
        except Exception as exc:     # noqa: BLE001 - se informa en el panel
            log.exception("Portal: %s", path)
            return self.reply(500, {"error": f"{type(exc).__name__}: {exc}"})
        self.reply(200, {"ok": True})

    def cookie(self, value: str, max_age: int) -> str:
        secure = "; Secure" if self.https() else ""
        return f"topopro_portal={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}{secure}"

    def log_message(self, *args):
        pass


class PortalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, portal: Portal, host: str, port: int):
        super().__init__((host, port), Handler)
        self.portal = portal


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Portal web de TopoPro Suite")
    parser.add_argument("--port", type=int, default=int(os.environ.get("TOPOPRO_PORTAL_PORT", "8120")))
    parser.add_argument("--host", default=os.environ.get("TOPOPRO_PORTAL_HOST", "0.0.0.0"),
                        help="127.0.0.1 = sólo por Cloudflare Tunnel")
    parser.add_argument("--engine-panel", default=os.environ.get("TOPOPRO_ENGINE_PANEL", ":8100"),
                        help="dónde está el panel de TopoPro Engine (':8100' = este servidor)")
    options = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = load_config()
    if ensure_password(config):
        log.info("Contraseña inicial del portal en %s", PASSWORD_FILE)
    server = PortalServer(Portal(config, options.engine_panel), options.host, options.port)
    log.info("Portal en http://%s:%s/  (usuario %s)", options.host, options.port, config.get("user", "admin"))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
