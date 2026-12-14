"""Panel web del motor sin pantalla: se maneja TopoPro Engine desde el navegador.

    http://IP-del-servidor:8100/        (usuario y contraseña; ver headless.py)

Todo pasa por la misma API que usan Playout y Switch (HttpApi.execute), así el panel no
tiene lógica propia del mezclador. Los POST piden la cabecera X-TopoPro (un sitio ajeno no
puede mandarla sin permiso CORS) y la cookie de sesión es HttpOnly y SameSite=Strict.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import ENGINE_VERSION
from .config import ENGINE_DIR, save_config
from .engine import EFFECTS, OVERLAYS
from .http_api import ApiError, stream_keys
from .mixer import MONITOR_SIZE, THUMB_COLUMNS, THUMB_SIZE

log = logging.getLogger("engine.panel")

PANEL_DIR = Path(__file__).resolve().parent / "panel"
MEDIA_DIR = ENGINE_DIR / "media"            # lo que se sube desde el panel
PASSWORD_FILE = ENGINE_DIR / "panel_clave_inicial.txt"
SESSION_HOURS = 12
MAX_BODY = 64 * 1024                        # pedidos JSON
MAX_UPLOAD = 8 * 1024 ** 3                  # archivos subidos (8 GB)
MEDIA_EXTENSIONS = {".mp4", ".mov", ".mxf", ".mkv", ".avi", ".ts", ".m2ts", ".mpg", ".mpeg", ".webm", ".wmv",
                    ".flv", ".mp3", ".wav", ".aac", ".m4a", ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp",
                    ".tga", ".tif", ".tiff", ".html", ".htm", ".m3u", ".csv", ".xlsx", ".json"}
ITERATIONS = 200_000
FAILS_LIMIT, FAILS_WINDOW = 8, 600.0        # intentos fallidos por IP antes de frenar


# ---- contraseña ----
def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), ITERATIONS).hex()
    return f"pbkdf2${ITERATIONS}${salt}${digest}"


def check_password(stored, password):
    try:
        _, rounds, salt, digest = stored.split("$")
        mine = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(rounds)).hex()
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(mine, digest)


def ensure_password(config):
    """Sin contraseña guardada se genera una y se deja en panel_clave_inicial.txt (solo la ve
    el dueño del servicio). Al cambiarla desde el panel ese archivo se borra."""
    panel = config.setdefault("panel", {})
    panel.setdefault("user", "admin")
    if panel.get("hash"):
        return None
    password = secrets.token_urlsafe(9)
    panel["hash"] = hash_password(password)
    ENGINE_DIR.mkdir(parents=True, exist_ok=True)
    PASSWORD_FILE.write_text(f"Usuario: {panel['user']}\nContraseña: {password}\n", encoding="utf-8")
    try:
        os.chmod(PASSWORD_FILE, 0o600)
    except OSError:
        pass
    try:
        save_config(config)
    except OSError as exc:
        log.warning("No se pudo guardar la contraseña del panel: %s", exc)
    return password


def safe_name(name):
    """Nombre de archivo sin carpetas ni caracteres raros; None si no sirve."""
    name = Path(str(name or "").replace("\\", "/")).name.strip()
    name = re.sub(r"[^\w.\- ()]+", "_", name, flags=re.UNICODE)[:120]
    if not name or name.startswith(".") or Path(name).suffix.lower() not in MEDIA_EXTENSIONS:
        return None
    return name


class Panel:
    """Estado del panel: sesiones, intentos fallidos e imágenes ya comprimidas."""

    def __init__(self, engine, api, config):
        self.engine, self.api, self.config = engine, api, config
        self.sessions = {}          # token → vencimiento (monotonic)
        self.fails = {}             # IP → [instantes de intentos fallidos]
        self.lock = threading.Lock()
        self._jpeg = (None, b"")    # (imagen de origen, JPEG)
        self._thumbs = (None, b"", [])
        self._image_lock = threading.Lock()
        self.dirty = False          # hubo cambios para guardar en la configuración
        self.restart = None         # motor sin pantalla: reinicia el servicio (cambio de formato)

    # ---- formato y codificador ----
    def video(self):
        """Formatos posibles y codificadores que funcionan en esta máquina (la prueba tarda la primera vez)."""
        from .core import FORMATS
        from .outputs import ENCODERS, encoder_works, resolve_encoder
        ffmpeg = self.engine.ffmpeg
        working = {key: key == "x264" or bool(ffmpeg and encoder_works(ffmpeg, key)) for key in ENCODERS}
        return {"format": self.engine.fmt.name, "formats": list(FORMATS),
                "canRestart": self.restart is not None,
                "encoder": self.config.get("encoder", "auto"),
                "auto": ENCODERS[resolve_encoder(ffmpeg, "auto")] if ffmpeg else ENCODERS["x264"],
                "encoders": [{"key": k, "label": v, "works": working[k]} for k, v in ENCODERS.items()]}

    def set_video(self, data):
        """Guarda formato y codificador. El codificador vale desde el próximo stream o grabación;
        el formato necesita reiniciar el motor. Devuelve True si se va a reiniciar."""
        from .core import FORMATS
        from .outputs import ENCODERS, encoder_works
        encoder = str(data.get("encoder") or "auto")
        if encoder != "auto" and encoder not in ENCODERS:
            raise ApiError("Codificador desconocido")
        if encoder not in ("auto", "x264") and not (self.engine.ffmpeg and encoder_works(self.engine.ffmpeg, encoder)):
            raise ApiError(f"Esta máquina no pudo usar {ENCODERS[encoder]}: revisá la placa de video y sus drivers.")
        fmt = str(data.get("format") or self.engine.fmt.name)
        if fmt not in FORMATS:
            raise ApiError("Formato desconocido")
        if fmt != self.engine.fmt.name and self.restart is None:
            raise ApiError("El formato se cambia desde Configurar en la ventana del motor")
        self.config["encoder"] = self.engine.encoder = encoder
        self.config["format"] = fmt
        save_config(self.config)
        if fmt != self.engine.fmt.name:
            threading.Timer(1.0, self.restart).start()      # después de contestar el pedido
            return True
        return False

    # ---- sesiones ----
    def login(self, ip, user, password):
        now = time.monotonic()
        with self.lock:
            recent = [t for t in self.fails.get(ip, []) if now - t < FAILS_WINDOW]
            self.fails[ip] = recent
            if len(recent) >= FAILS_LIMIT:
                return None, "demasiados"
        panel = self.config["panel"]
        ok = hmac.compare_digest(str(user).encode(), str(panel.get("user", "admin")).encode())
        ok = check_password(panel.get("hash", ""), str(password)) and ok
        with self.lock:
            if not ok:
                self.fails[ip].append(now)
                return None, "clave"
            self.fails.pop(ip, None)
            token = secrets.token_urlsafe(32)
            self.sessions = {t: v for t, v in self.sessions.items() if v > now}
            self.sessions[token] = now + SESSION_HOURS * 3600
        log.info("Panel: entró %s", ip)
        return token, None

    def valid(self, token):
        if not token:
            return False
        with self.lock:
            expiry = self.sessions.get(token)
            return expiry is not None and expiry > time.monotonic()

    def logout(self, token):
        with self.lock:
            self.sessions.pop(token, None)

    def change_password(self, current, new, keep_token):
        if not check_password(self.config["panel"].get("hash", ""), current):
            raise ApiError("La contraseña actual no es correcta")
        if len(new) < 8:
            raise ApiError("La contraseña nueva tiene que tener al menos 8 caracteres")
        self.config["panel"]["hash"] = hash_password(new)
        with self.lock:      # las demás sesiones abiertas se cierran
            self.sessions = {t: v for t, v in self.sessions.items() if t == keep_token}
        save_config(self.config)
        try:
            PASSWORD_FILE.unlink()
        except OSError:
            pass

    # ---- imágenes ----
    def monitor_jpeg(self):
        """Preview | programa (1280x360) en JPEG; se comprime una vez por imagen nueva."""
        monitor = self.engine.monitor_image
        if monitor is None:
            return None
        with self._image_lock:
            if self._jpeg[0] is not monitor:
                self._jpeg = (monitor, _jpeg(monitor[0], monitor[1], monitor[2], 72))
            return self._jpeg[1]

    def thumbs_jpeg(self):
        thumbs = self.engine.thumbs
        if thumbs is None:
            return None, []
        with self._image_lock:
            if self._thumbs[0] is not thumbs:
                width = THUMB_SIZE[0] * THUMB_COLUMNS
                height = len(thumbs[0]) // (width * 4)
                self._thumbs = (thumbs, _jpeg(thumbs[0], width, height, 65), list(thumbs[1]))
            return self._thumbs[1], self._thumbs[2]

    # ---- estado ----
    def state(self):
        engine, config = self.engine, self.config
        with engine.lock:
            inputs = [{
                "number": n, "key": i.key, "title": i.title, "kind": i.kind, "source": i.source,
                "playing": i.playing, "position": round(i.position, 2), "duration": round(i.duration or 0, 2),
                "loop": i.loop, "muted": i.muted, "volume": round(i.volume * 100), "status": i.health,
                "error": i.error or "", "vu": [round(v, 1) for v in i.vu],
                "list": [Path(p).name for p in i.items] if i.kind == "list" else None,
                "index": i.index if i.kind == "list" else None,
            } for n, i in sorted(engine.inputs.items())]
            overlays = [o["input"].number if o["input"] is not None and o["target"] > 0 else 0
                        for o in engine.overlays]
            outputs = {key: engine.output_status(key) for key in ["record", "ndi"] + stream_keys(config)}
            state = {
                "version": ENGINE_VERSION, "format": engine.fmt.name,
                "preview": engine.preview.number if engine.preview else 0,
                "program": engine.program.number if engine.program else 0,
                "overlays": overlays, "fadeToBlack": engine.fade_to_black,
                "lbar": engine.lbar_on, "inputs": inputs,
                "transitions": [dict(t) for t in engine.transitions],
                "stingers": [Path(s["path"]).name if s["path"] else "" for s in engine.stingers],
                "master": {"volume": round(engine.master_volume * 100), "muted": engine.master_muted,
                           "vu": [round(v, 1) for v in engine.vu]},
                "outputs": {k: (v if isinstance(v, str) else None) for k, v in outputs.items()},
                "render": {"fps": round(engine.fps_actual, 2), "tickMs": round(engine.tick_ms, 2),
                           "tickMsMax": round(engine.tick_ms_max, 2), "late": engine.late,
                           "errors": engine.render_errors},
            }
        state["streams"] = [{"url": config["stream"].get("url", ""), "key": bool(config["stream"].get("key"))}] + [
            {"url": e.get("url", ""), "key": bool(e.get("key"))} for e in config["streams_extra"]]
        state["effects"] = EFFECTS
        state["overlayCount"] = OVERLAYS
        state["user"] = config["panel"].get("user", "admin")
        state["videoKbps"] = config["stream"].get("video_kbps", 6000)
        return state

    def run(self, params):
        params = {str(k): str(v) for k, v in params.items() if v is not None}
        if not params.get("Function"):
            raise ApiError("Falta Function")
        self.api.execute(params)
        self.dirty = True

    def media(self):
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        files = []
        for path in sorted(MEDIA_DIR.iterdir(), key=lambda p: p.name.lower()):
            if path.is_file() and path.suffix.lower() in MEDIA_EXTENSIONS:
                files.append({"name": path.name, "path": str(path), "size": path.stat().st_size})
        return files

    def devices(self):
        from .producers import CAPTURE_PREFIX, linux_capture_devices
        from .ndi_input import NDI_PREFIX, list_ndi_sources
        found = []
        try:
            found = [{"label": f"{name} ({path})", "source": f"{CAPTURE_PREFIX}video={path}"}
                     for path, name in linux_capture_devices()]
        except Exception:
            pass
        ndi = list_ndi_sources(2.0)
        return {"capture": found,
                "ndi": [{"label": n, "source": NDI_PREFIX + n} for n in (ndi or [])],
                "ndiInstalled": ndi is not None}


def _jpeg(data, width, height, quality):
    from PIL import Image
    image = Image.frombuffer("RGBA", (width, height), data, "raw", "RGBA", 0, 1).convert("RGB")
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return out.getvalue()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "TopoProEngine"

    # ---- utilidades ----
    @property
    def panel(self):
        return self.server.panel

    def client_ip(self):
        ip = self.client_address[0]
        if ip in ("127.0.0.1", "::1"):     # detrás de Cloudflare Tunnel o nginx
            ip = self.headers.get("CF-Connecting-IP") or self.headers.get("X-Real-IP") or ip
        return ip

    def token(self):
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == "topopro_sesion":
                return value
        return None

    def https(self):
        return (self.headers.get("X-Forwarded-Proto", "").lower() == "https"
                or '"https"' in self.headers.get("CF-Visitor", ""))

    def reply(self, code, body=b"", content_type="application/json", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type + ("; charset=utf-8" if content_type.startswith(("text", "application/json")) else ""))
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

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            raise ValueError("tamaño")
        data = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(data, dict):
            raise ValueError("formato")
        return data

    def authorized(self):
        return self.panel.valid(self.token())

    # ---- GET ----
    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path
        if path in ("/", "/index.html"):
            return self.static("index.html")
        if path.startswith("/static/"):
            return self.static(path[len("/static/"):])
        if not self.authorized():
            return self.reply(401, {"error": "sesion"})
        if path == "/estado":
            return self.reply(200, self.panel.state())
        if path == "/monitor.jpg":
            image = self.panel.monitor_jpeg()
            if image is None:
                return self.reply(204)
            return self.reply(200, image, "image/jpeg", {"X-Monitor": f"{MONITOR_SIZE[0]}x{MONITOR_SIZE[1]}"})
        if path == "/miniaturas.jpg":
            image, numbers = self.panel.thumbs_jpeg()
            if not image:
                return self.reply(204)
            return self.reply(200, image, "image/jpeg", {"X-Numeros": ",".join(map(str, numbers)),
                                                          "X-Tam": f"{THUMB_SIZE[0]}x{THUMB_SIZE[1]}x{THUMB_COLUMNS}"})
        if path == "/archivos":
            return self.reply(200, self.panel.media())
        if path == "/dispositivos":
            return self.reply(200, self.panel.devices())
        if path == "/video":
            return self.reply(200, self.panel.video())
        return self.reply(404, {"error": "no existe"})

    do_HEAD = do_GET

    def static(self, name):
        target = (PANEL_DIR / name).resolve()
        if PANEL_DIR.resolve() not in target.parents or not target.is_file():
            return self.reply(404, "No existe", "text/plain")
        types = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml",
                 ".png": "image/png", ".ico": "image/x-icon"}
        headers = {"Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; "
                                              "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
                                              "frame-ancestors 'none'"}
        self.reply(200, target.read_bytes(), types.get(target.suffix, "application/octet-stream"), headers)

    # ---- POST ----
    def do_POST(self):
        path = urlsplit(self.path).path
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if self.headers.get("X-TopoPro") != "1":
            self.discard(length, MAX_BODY)
            return self.reply(403, {"error": "origen"})
        if path == "/login":
            return self.do_login()
        if not self.authorized():
            self.discard(length, MAX_BODY)
            return self.reply(401, {"error": "sesion"})
        if path == "/subir":
            return self.upload()
        try:
            data = self.read_json()
        except ValueError:
            self.close_connection = True
            return self.reply(400, {"error": "pedido"})
        try:
            if path == "/funcion":
                self.panel.run(data)
            elif path == "/salir":
                self.panel.logout(self.token())
                return self.reply(200, {"ok": True}, headers={"Set-Cookie": self.cookie("", 0)})
            elif path == "/clave":
                self.panel.change_password(str(data.get("actual", "")), str(data.get("nueva", "")), self.token())
            elif path == "/borrar_archivo":
                name = safe_name(data.get("nombre"))
                if name is None or not (MEDIA_DIR / name).is_file():
                    raise ApiError("No existe ese archivo")
                (MEDIA_DIR / name).unlink()
            elif path == "/guardar":
                self.server.save()
            elif path == "/video":
                if self.panel.set_video(data):
                    return self.reply(200, {"ok": True, "reinicia": True})
            elif path == "/calidad":
                try:
                    kbps = int(data.get("video_kbps"))
                except (TypeError, ValueError):
                    raise ApiError("Calidad inválida") from None
                if not 300 <= kbps <= 20000:
                    raise ApiError("La calidad va de 300 a 20000 kbps")
                self.panel.config["stream"]["video_kbps"] = kbps
                save_config(self.panel.config)
            else:
                return self.reply(404, {"error": "no existe"})
        except ApiError as exc:
            return self.reply(400, {"error": str(exc)})
        except Exception as exc:
            log.exception("Panel: %s", path)
            return self.reply(500, {"error": f"{type(exc).__name__}: {exc}"})
        self.reply(200, {"ok": True})

    def cookie(self, value, max_age):
        secure = "; Secure" if self.https() else ""
        return f"topopro_sesion={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}{secure}"

    def do_login(self):
        try:
            data = self.read_json()
        except ValueError:
            return self.reply(400, {"error": "pedido"})
        token, error = self.panel.login(self.client_ip(), data.get("usuario", ""), data.get("clave", ""))
        if token is None:
            return self.reply(429 if error == "demasiados" else 401, {"error": error})
        self.reply(200, {"ok": True}, headers={"Set-Cookie": self.cookie(token, SESSION_HOURS * 3600)})

    def discard(self, length, limit=32 * 1024 * 1024):
        """Lee y tira un cuerpo rechazado (si no, el navegador ve la conexión cortada y no la
        respuesta). Uno muy grande no se lee: se cierra la conexión."""
        if not 0 <= length <= limit:
            self.close_connection = True
            return
        while length > 0:
            chunk = self.rfile.read(min(1024 * 1024, length))
            if not chunk:
                break
            length -= len(chunk)

    def upload(self):
        """Cuerpo = el archivo; nombre en ?nombre=. Se escribe a .parte y se renombra al final."""
        query = parse_qs(urlsplit(self.path).query)
        name = safe_name(unquote((query.get("nombre") or [""])[0]))
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            length = -1
        if name is None:
            self.discard(length)
            return self.reply(400, {"error": "Tipo de archivo no permitido"})
        if not 0 < length <= MAX_UPLOAD:
            self.close_connection = True
            return self.reply(413, {"error": "Archivo vacío o demasiado grande"})
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        part = MEDIA_DIR / f".{secrets.token_hex(6)}.parte"
        remaining = length
        try:
            with open(part, "wb") as out:
                while remaining > 0:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise OSError("se cortó la subida")
                    out.write(chunk)
                    remaining -= len(chunk)
            os.replace(part, MEDIA_DIR / name)
        except OSError as exc:
            part.unlink(missing_ok=True)
            self.close_connection = True
            return self.reply(500, {"error": str(exc)})
        log.info("Panel: se subió %s (%d bytes)", name, length)
        self.reply(200, {"ok": True, "path": str(MEDIA_DIR / name)})

    def log_message(self, *args):
        pass


class PanelServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, panel, host, port, save):
        super().__init__((host, port), _Handler)
        self.panel = panel
        self.save = save
        threading.Thread(target=self.serve_forever, daemon=True, name="panel-web").start()
