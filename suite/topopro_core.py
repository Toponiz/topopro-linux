"""Núcleo independiente de TopoPro Agent Pack V0.1.

No importa ni modifica los programas existentes. Comparte con TopoPro Schedule
y Playout únicamente los JSON ubicados en ProgramData\\TopoPro.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass, asdict
from datetime import date, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


APP_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro"
PROGRAMACIONES_DIR = APP_DIR / "programaciones"
AGENT_DIR = APP_DIR / "Agent"
CONFIG_FILE = AGENT_DIR / "agent_config.json"
PLAYOUT_STATUS_FILE = AGENT_DIR / "playout_status.json"
DIRECTOR_STATUS_FILE = APP_DIR / "Director" / "director_status.json"
LIVE_SCHEDULE_FILE = PROGRAMACIONES_DIR / "topopro_live_schedule.json"
NEXT_SCHEDULE_FILE = PROGRAMACIONES_DIR / "topopro_next_schedule.json"
REMOTE_DIR = APP_DIR / "Remote"
REMOTE_CONFIG_FILE = REMOTE_DIR / "remote_config.json"
CORE_RUNTIME_FILE = REMOTE_DIR / "core_runtime.json"
REMOTE_COMMAND_FILE = AGENT_DIR / "remote_command.json"
REMOTE_ACTIONS = {"start", "skip", "stop", "filler_on", "filler_off", "air_backup", "air_main"}
# TopoPro Subtitles: su estado lo deja en un JSON y sus órdenes se le pasan por
# HTTP local (http://127.0.0.1:<puerto>/api/<orden>), no por Playout.
SUBTITLES_STATUS_FILE = APP_DIR / "Subtitles" / "subtitles_status.json"
SUBTITLE_ACTIONS = {
    "subtitles_air_on": ("air", {"on": "1"}), "subtitles_air_off": ("air", {"on": "0"}),
    "subtitles_clear": ("clear", {}), "subtitles_start": ("start", {}), "subtitles_stop": ("stop", {}),
}
CORE_VERSION = "0.3.5"
DEFAULT_PORT = 8765
DISCOVERY_PORT = 8766
CLOUD_INTERVAL_SECONDS = 5
ACTIVE_HTTP_PORT = DEFAULT_PORT


@dataclass
class AgentConfig:
    vmix_location: str = "local"  # local | remote
    vmix_host: str = "127.0.0.1"
    vmix_port: int = 8088
    language: str = "es"  # es | pt | en (lo escribe el instalador)
    microphone: str = ""
    require_wake_word: bool = False

    @property
    def vmix_url(self) -> str:
        return f"http://{self.vmix_host}:{self.vmix_port}/api/"


def _atomic_json_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=path.parent)
    try:
        # mkstemp crea el archivo sólo para su dueño (0600). En Linux el Engine corre con otro usuario y tiene
        # que poder leer estas páginas: mismos permisos que un archivo común.
        if os.name != "nt":
            os.chmod(temp_name, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def load_config() -> AgentConfig:
    try:
        raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return AgentConfig(
            vmix_location=str(raw.get("vmix_location") or "local"),
            vmix_host=str(raw.get("vmix_host") or "127.0.0.1"),
            vmix_port=int(raw.get("vmix_port") or 8088),
            language=str(raw.get("language") or raw.get("idioma") or "es").lower(),
            microphone=str(raw.get("microphone") or ""),
            require_wake_word=bool(raw.get("require_wake_word", False)),
        )
    except Exception:
        return AgentConfig()


def save_config(config: AgentConfig) -> None:
    _atomic_json_write(CONFIG_FILE, asdict(config))


class VMixClient:
    def __init__(self, config: AgentConfig, timeout: float = 2.0):
        self.config = config
        self.timeout = timeout

    def _get(self, params: dict[str, Any] | None = None) -> bytes:
        url = self.config.vmix_url
        if params:
            url += "?" + urllib.parse.urlencode(params)
        with urllib.request.urlopen(url, timeout=self.timeout) as response:
            return response.read()

    def state(self) -> dict[str, Any]:
        root = ET.fromstring(self._get())
        active_number = str(root.findtext("active") or "")
        preview_number = str(root.findtext("preview") or "")
        inputs: list[dict[str, str]] = []
        for node in root.findall("./inputs/input"):
            inputs.append({
                "number": str(node.get("number") or ""),
                "key": str(node.get("key") or ""),
                "title": str(node.get("title") or node.get("shortTitle") or ""),
                "type": str(node.get("type") or ""),
                "state": str(node.get("state") or ""),
            })
        by_number = {item["number"]: item for item in inputs}
        return {
            "connected": True,
            "version": str(root.findtext("version") or ""),
            "edition": str(root.findtext("edition") or ""),
            "active_number": active_number,
            "preview_number": preview_number,
            "active": by_number.get(active_number),
            "preview": by_number.get(preview_number),
            "recording": str(root.findtext("recording") or "false").lower() == "true",
            "streaming": str(root.findtext("streaming") or "false").lower() == "true",
            "inputs": inputs,
        }

    def function(self, name: str, **params: Any) -> None:
        query = {"Function": name, **params}
        self._get(query)


def read_playout_status() -> dict[str, Any]:
    try:
        return json.loads(PLAYOUT_STATUS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {
            "estado_motor": "SIN DATOS",
            "current_item": None,
            "next_item": None,
            "updated_at": "",
        }


def read_subtitles_status() -> dict[str, Any]:
    """Estado de TopoPro Subtitles para el celular. online=False si la ventana
    no está abierta (sin reporte en los últimos 5 s)."""
    raw = _read_json(SUBTITLES_STATUS_FILE, {})
    if not isinstance(raw, dict):
        raw = {}
    age = _iso_age_seconds(str(raw.get("updated_at") or ""))
    online = age is not None and age <= 5 and raw.get("port") is not None
    if not online:
        return {"online": False}
    return {"online": True, "running": bool(raw.get("running")), "state": str(raw.get("state") or ""),
            "on_air": bool(raw.get("on_air")), "lines": [str(x) for x in raw.get("lines") or []][:4],
            "source": raw.get("source"), "translate": bool(raw.get("translate")), "lag": raw.get("lag"),
            "clip": str(raw.get("clip") or ""), "message": str(raw.get("message") or ""), "port": raw.get("port")}


def subtitles_command(action: str, timeout: float = 3.0) -> tuple[int, str]:
    status = read_subtitles_status()
    if not status.get("online"):
        return 503, "TopoPro Subtitles no está abierto en la PC"
    name, params = SUBTITLE_ACTIONS[action]
    url = f"http://127.0.0.1:{int(status['port'])}/api/{name}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=b"", method="POST"), timeout=timeout) as resp:
            resp.read()
        return 200, ""
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, str(json.loads(exc.read().decode("utf-8")).get("error") or exc)
        except Exception:
            return exc.code, str(exc)
    except Exception as exc:
        return 503, f"TopoPro Subtitles no responde: {exc}"


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _iso_age_seconds(value: str) -> float | None:
    try:
        return max(0.0, (datetime.now() - datetime.fromisoformat(value)).total_seconds())
    except Exception:
        return None


def _seconds_text(value: int | None) -> str:
    total = max(0, int(value or 0))
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def _director_alerts(max_age_seconds: float = 30.0) -> list[dict[str, Any]]:
    """TopoPro Director corre aparte y deja sus avisos en director_status.json.
    Los sumamos acá con el mismo formato que ya usa `alerts`, así llegan al
    celular por el canal que ya existe (CloudReporter), sin nada nuevo que
    mantener del lado del teléfono. Solo se toman eventos recientes para que
    un aviso viejo no quede pegado para siempre en la pantalla."""
    data = _read_json(DIRECTOR_STATUS_FILE, {})
    eventos = data.get("eventos_recientes") if isinstance(data, dict) else None
    if not isinstance(eventos, list):
        return []
    alerts = []
    for evento in eventos:
        if not isinstance(evento, dict):
            continue
        age = _iso_age_seconds(str(evento.get("hora") or ""))
        if age is None or age > max_age_seconds:
            continue
        alerts.append({
            "level": "warning",
            "code": str(evento.get("tipo") or "DIRECTOR"),
            "message": str(evento.get("detalle") or ""),
            "source": "director",
        })
    return alerts


def _list_alerts() -> list[dict[str, Any]]:
    """Avisos de las 4 listas del Playout (lista detenida, mezclador caído, reemplazo de
    Director). Playout los deja en Agent\\alertas_listas.json; acá se suman a `alerts`."""
    try:
        import topopro_alertas
        return topopro_alertas.recientes()
    except Exception:
        return []


class PairingManager:
    """Vinculación temporal local. Los tokens quedan guardados sólo en esta PC."""
    def __init__(self):
        raw = _read_json(REMOTE_CONFIG_FILE, {})
        self.channel_name = str(raw.get("channel_name") or "Mi canal TopoPro")
        self.tokens = set(str(x) for x in raw.get("tokens", []) if x)
        self.code = ""
        self.expires_at = 0.0
        self.lock = threading.RLock()

    def reload(self) -> None:
        """Recarga cambios hechos por el generador de enlaces o el configurador."""
        raw = _read_json(REMOTE_CONFIG_FILE, {})
        with self.lock:
            self.channel_name = str(raw.get("channel_name") or self.channel_name)
            self.tokens = set(str(x) for x in raw.get("tokens", []) if x)

    def save(self) -> None:
        # Conserva opciones que pertenecen al Core, por ejemplo la URL de vMix.
        raw = _read_json(REMOTE_CONFIG_FILE, {})
        raw.update({
            "channel_name": self.channel_name,
            "tokens": sorted(self.tokens),
        })
        _atomic_json_write(REMOTE_CONFIG_FILE, raw)

    def new_code(self) -> tuple[str, int]:
        with self.lock:
            self.code = f"{secrets.randbelow(1_000_000):06d}"
            self.expires_at = time.time() + 300
            return self.code, 300

    def claim(self, code: str) -> str | None:
        with self.lock:
            if not self.code or time.time() > self.expires_at or not secrets.compare_digest(code, self.code):
                return None
            token = secrets.token_urlsafe(32)
            self.tokens.add(token)
            self.code = ""; self.expires_at = 0.0
            self.save()
            return token

    def authorized(self, token: str) -> bool:
        self.reload()
        with self.lock:
            return any(secrets.compare_digest(token, saved) for saved in self.tokens)


def configured_vmix_url() -> str:
    """Sigue a Playout; conserva alternativas para instalaciones anteriores."""
    playout = read_playout_status()
    remote = _read_json(REMOTE_CONFIG_FILE, {})
    schedule = _read_json(LIVE_SCHEDULE_FILE, {})
    for value in (playout.get("vmix_url"), remote.get("vmix_url"), schedule.get("vmix_url")):
        value = str(value or "").strip()
        if value:
            if not value.endswith("/"):
                value += "/"
            return value
    return load_config().vmix_url


def config_from_vmix_url(value: str) -> AgentConfig:
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("La URL de vMix no es válida")
    return AgentConfig(
        vmix_location="local" if parsed.hostname in {"127.0.0.1", "localhost"} else "remote",
        vmix_host=parsed.hostname,
        vmix_port=parsed.port or 8088,
    )


class StatusAggregator:
    def __init__(self):
        self.vmix_url = configured_vmix_url()
        self.vmix = VMixClient(config_from_vmix_url(self.vmix_url), timeout=1.5)
        self.cache: dict[str, Any] = {}
        self.cache_at = 0.0
        self.lock = threading.Lock()

    def _schedule_rows(self, status: dict[str, Any]) -> list[dict[str, Any]]:
        payload = _read_json(LIVE_SCHEDULE_FILE, {})
        days = payload.get("days") if isinstance(payload, dict) else {}
        day = str(status.get("dia_motor_activo") or "")
        rows = days.get(day, []) if isinstance(days, dict) else []
        if not rows and isinstance(days, dict):
            aliases = (
                ("lunes", "monday", "segunda-feira"), ("martes", "tuesday", "terca-feira"),
                ("miercoles", "wednesday", "quarta-feira"), ("jueves", "thursday", "quinta-feira"),
                ("viernes", "friday", "sexta-feira"), ("sabado", "saturday"),
                ("domingo", "sunday"),
            )
            group = next((names for names in aliases if self._normalize(day) in names), ())
            rows = next((value for key, value in days.items() if self._normalize(key) in group), [])
        return rows if isinstance(rows, list) else []

    @staticmethod
    def _normalize(value: Any) -> str:
        value = unicodedata.normalize("NFKD", str(value or "").strip().casefold())
        return "".join(char for char in value if not unicodedata.combining(char))

    @classmethod
    def _type(cls, item: dict[str, Any]) -> str:
        value = cls._normalize(item.get("tipo"))
        return {"pelicula": "PELICULA", "movie": "PELICULA", "program": "PELICULA",
                "vivo": "VIVO", "live": "VIVO", "tanda": "TANDA", "break": "TANDA"}.get(value, value.upper())

    @classmethod
    def _match_index(cls, item: dict[str, Any], rows: list[dict[str, Any]]) -> int | None:
        """Playout reasigna IDs al importar. Identifica la emisión, no el ID."""
        if not item:
            return None
        candidates = [(index, row) for index, row in enumerate(rows) if cls._type(row) == cls._type(item)]
        has_identity = False
        for key in ("hora_inicio", "path", "seek", "nombre"):
            value = item.get(key)
            if value is None or str(value).strip() == "":
                continue
            if key == "nombre" and has_identity:
                # Los vivos pueden tener nombre de programa en Schedule e input en Playout.
                continue
            if key == "seek":
                candidates = [(index, row) for index, row in candidates if int(row.get(key) or 0) == int(value)]
            elif key == "path":
                path = str(value).replace("\\", "/").casefold()
                candidates = [(index, row) for index, row in candidates
                              if str(row.get(key) or "").replace("\\", "/").casefold() == path]
                has_identity = True
            else:
                candidates = [(index, row) for index, row in candidates if cls._normalize(row.get(key)) == cls._normalize(value)]
                has_identity = True
        return candidates[0][0] if has_identity and len(candidates) == 1 else None

    def _future_rows(self, status: dict[str, Any], rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
        upcoming = status.get("upcoming_items")
        if isinstance(upcoming, list):
            return [row for row in upcoming if isinstance(row, dict)], True
        immediate = status.get("next_item") or {}
        if not immediate:
            return [], True
        current_index = self._match_index(status.get("current_item") or {}, rows)
        next_index = self._match_index(immediate, rows)
        # Se usa el siguiente real de Playout como ancla para comprobar el Schedule.
        if next_index is not None and (current_index is None or next_index == current_index + 1):
            return [immediate, *rows[next_index + 1:]], True
        return [immediate], False

    def _next_program(self, status: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any] | None:
        future, _ = self._future_rows(status, rows)
        return self._item(next((row for row in future if self._type(row) in {"PELICULA", "VIVO"}), None))

    def _next_break(self, status: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any] | None:
        current = status.get("current_item") or {}
        if self._type(current) == "TANDA":
            return {"seconds": 0, "text": "00:00:00", "item": self._item(current), "in_progress": True}
        future, _ = self._future_rows(status, rows)
        seconds = int(status.get("restante") or 0)
        for row in future:
            if self._type(row) == "TANDA":
                return {"seconds": seconds, "text": _seconds_text(seconds), "item": self._item(row), "in_progress": False}
            seconds += max(0, int(row.get("duracion") or 0))
        return None

    @staticmethod
    def _item(item: dict[str, Any] | None) -> dict[str, Any] | None:
        if not item:
            return None
        return {key: item.get(key) for key in ("id", "tipo", "nombre", "hora_inicio", "duracion", "seek", "path")}

    @staticmethod
    def _missing(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        missing = []
        for row in rows:
            if row.get("tipo") == "VIVO":
                continue
            path = str(row.get("path") or "").strip()
            if not path or not Path(path).is_file():
                missing.append({"id": row.get("id"), "nombre": row.get("nombre"), "path": path,
                                "hora_inicio": row.get("hora_inicio")})
            if len(missing) >= 50:
                break
        return missing

    def state(self, force: bool = False) -> dict[str, Any]:
        with self.lock:
            if not force and self.cache and time.time() - self.cache_at < 1:
                return self.cache
            raw = read_playout_status()
            current_vmix_url = configured_vmix_url()
            if current_vmix_url != self.vmix_url:
                previous_vmix_url = self.vmix_url
                self.vmix_url = current_vmix_url
                self.vmix = VMixClient(config_from_vmix_url(current_vmix_url), timeout=1.5)
            age = _iso_age_seconds(str(raw.get("updated_at") or ""))
            playout_online = age is not None and age <= 5
            try:
                vmix = self.vmix.state()
            except Exception as exc:
                vmix = {"connected": False, "error": str(exc)}
            rows = self._schedule_rows(raw)
            next_program = self._next_program(raw, rows)
            _, upcoming_available = self._future_rows(raw, rows)
            missing = self._missing(rows)
            alerts = []
            if not playout_online: alerts.append({"level":"error", "code":"PLAYOUT_OFFLINE", "message":"Playout sin reporte reciente."})
            if not vmix.get("connected"): alerts.append({"level":"error", "code":"VMIX_OFFLINE", "message":"Sin conexión con vMix."})
            if missing: alerts.append({"level":"warning", "code":"FILES_MISSING", "message":f"Hay {len(missing)} archivo(s) faltante(s)."})
            alerts.extend(_director_alerts())
            alerts.extend(_list_alerts())
            subtitles = read_subtitles_status()
            if subtitles.get("online") and subtitles.get("state") == "error":
                alerts.append({"level": "warning", "code": "SUBTITLES_ERROR",
                               "message": "Subtítulos: " + (subtitles.get("message") or "error")})
            result = {
                "format": "topopro-remote-status", "version": 1, "core_version": CORE_VERSION,
                "server_time": datetime.now().isoformat(timespec="seconds"),
                "playout_online": playout_online, "playout_age_seconds": age,
                "vmix_url_source": "playout" if raw.get("vmix_url") else "fallback",
                "vmix_url_changed": bool(locals().get("previous_vmix_url")),
                "engine": raw.get("estado_motor", "SIN DATOS"), "day": raw.get("dia_motor_activo"),
                "on_air": self._item(raw.get("current_item")), "next": next_program,
                "next_program": next_program, "upcoming_available": upcoming_available,
                "immediate_next": self._item(raw.get("next_item")),
                "elapsed_seconds": int(raw.get("transcurrido") or 0),
                "remaining_seconds": int(raw.get("restante") or 0),
                "remaining_text": _seconds_text(raw.get("restante")),
                "next_break": self._next_break(raw, rows), "recording": bool(raw.get("grabando")),
                "relleno_al_aire": bool(raw.get("relleno_al_aire")),
                "relleno_disponible": bool(raw.get("relleno_disponible")),
                "redundancia": raw.get("redundancia") if isinstance(raw.get("redundancia"), dict) else None,
                "vmix": {key: vmix.get(key) for key in ("connected", "version", "edition", "active_number", "preview_number", "recording", "streaming", "error")},
                "missing_count": len(missing), "missing_files": missing, "alerts": alerts,
                "subtitles": subtitles,
            }
            self.cache = result; self.cache_at = time.time()
            return result


class CommandRelay:
    """Deja la orden del celular en un JSON que Playout lee, igual que Local Break."""
    def __init__(self):
        self.seen: deque[str] = deque(maxlen=50)
        self.lock = threading.Lock()

    def submit(self, action: str, command_id: str, source: str = "") -> tuple[int, str]:
        """Devuelve (estado HTTP, error). Un id repetido no se vuelve a ejecutar."""
        action = action.strip().lower()
        command_id = command_id.strip()
        if action not in REMOTE_ACTIONS and action not in SUBTITLE_ACTIONS:
            return 400, "Comando desconocido"
        if not command_id:
            return 400, "Falta el id del comando"
        with self.lock:
            if command_id in self.seen:
                return 200, ""
            if action in SUBTITLE_ACTIONS:
                status, error = subtitles_command(action)
                if not error:
                    self.seen.append(command_id)
                return status, error
            # Sin Playout abierto la orden quedaría esperando y se ejecutaría más tarde.
            age = _iso_age_seconds(str(read_playout_status().get("updated_at") or ""))
            if age is None or age > 5:
                return 503, "Playout no está abierto en la PC"
            _atomic_json_write(REMOTE_COMMAND_FILE, {
                "format": "topopro-remote-command", "id": command_id, "action": action,
                "source": source, "created_at": datetime.now().isoformat(timespec="seconds"),
            })
            self.seen.append(command_id)
            return 200, ""


PAIRING = PairingManager()
STATUS = StatusAggregator()
COMMANDS = CommandRelay()


class CloudReporter:
    """Envía el estado agregado sin bloquear la API local ni Playout."""
    def __init__(self):
        self.last_ok = ""
        self.last_error = ""

    @staticmethod
    def config() -> tuple[str, str, str]:
        raw = _read_json(REMOTE_CONFIG_FILE, {})
        url = str(raw.get("cloud_url") or "https://remote.eymsa.com.ar").strip().rstrip("/")
        channel = str(raw.get("cloud_channel_code") or "").strip()
        key = str(raw.get("cloud_core_key") or "").strip()
        return url, channel, key

    def send_once(self) -> bool:
        url, channel, key = self.config()
        if not channel or not key:
            self.last_error = "Nube sin configurar"
            return False
        payload = json.dumps({"channel_code": channel, "status": STATUS.state(force=True)},
                             ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(
            url + "/api/v1/core/report", data=payload, method="POST",
            headers={"Content-Type": "application/json", "X-TopoPro-Core-Key": key,
                     "User-Agent": f"TopoPro-Core/{CORE_VERSION}"})
        try:
            with urllib.request.urlopen(request, timeout=4) as response:
                if response.status != 200:
                    raise OSError(f"HTTP {response.status}")
            self.last_ok = datetime.now().isoformat(timespec="seconds")
            self.last_error = ""
            return True
        except Exception as exc:
            self.last_error = str(exc)
            return False

    def run(self) -> None:
        while True:
            self.send_once()
            time.sleep(CLOUD_INTERVAL_SECONDS)


CLOUD = CloudReporter()


class CloudCommandPoller:
    """Espera en TopoPro Cloud las órdenes del celular y las pasa a CommandRelay.

    La consulta queda abierta hasta que llega una orden, así no depende del
    intervalo del reporte de estado."""
    def __init__(self):
        self.results: list[dict[str, Any]] = []

    def poll_once(self) -> None:
        url, channel, key = CLOUD.config()
        if not channel or not key:
            time.sleep(10)
            return
        payload = json.dumps({"channel_code": channel, "results": self.results, "wait": 25}).encode("utf-8")
        request = urllib.request.Request(
            url + "/api/v1/core/commands", data=payload, method="POST",
            headers={"Content-Type": "application/json", "X-TopoPro-Core-Key": key,
                     "User-Agent": f"TopoPro-Core/{CORE_VERSION}"})
        with urllib.request.urlopen(request, timeout=35) as response:
            answer = json.loads(response.read().decode("utf-8"))
        self.results = []
        for command in answer.get("commands") or []:
            command_id = str(command.get("id") or "")
            _, error = COMMANDS.submit(str(command.get("action") or ""), command_id, "cloud")
            self.results.append({"id": command_id, "ok": not error, "error": error})

    def run(self) -> None:
        while True:
            try:
                self.poll_once()
            except urllib.error.HTTPError as exc:
                time.sleep(60 if exc.code == 404 else 10)  # 404: la nube todavía no acepta comandos
            except Exception:
                time.sleep(5)


CLOUD_COMMANDS = CloudCommandPoller()


def run_discovery(port: int = DISCOVERY_PORT) -> None:
    """Permite que la APK encuentre el Core en la LAN sin escribir una IP."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", port))
    while True:
        try:
            data, address = sock.recvfrom(1024)
            if data.strip() != b"TOPOPRO_DISCOVER_V1":
                continue
            payload = json.dumps({
                "service": "topopro-core",
                "version": CORE_VERSION,
                "http_port": ACTIVE_HTTP_PORT,
                "channel_name": PAIRING.channel_name,
            }, ensure_ascii=False).encode("utf-8")
            sock.sendto(payload, address)
        except OSError:
            time.sleep(0.2)


DASHBOARD = r'''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>TopoPro Remote</title><style>body{margin:0;min-height:100vh;color:#f5f3ff;font-family:Segoe UI,Arial;background:radial-gradient(circle at 12% 8%,rgba(0,205,165,.55),transparent 45%),radial-gradient(circle at 92% 18%,rgba(124,108,255,.5),transparent 42%),radial-gradient(circle at 70% 100%,rgba(61,214,255,.4),transparent 50%),linear-gradient(135deg,#140f2e,#0d0b22 55%,#0a1426);background-attachment:fixed}.wrap{max-width:720px;margin:auto;padding:22px}.brand{display:inline-block;color:#fff;font-size:12px;font-weight:800;letter-spacing:2px;padding:4px 12px;border-radius:12px;background:linear-gradient(135deg,#00cda5,#3dd6ff)}.title{font-size:30px;font-weight:800;margin:10px 0 20px}.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}.card{background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.16);border-radius:22px;padding:18px;backdrop-filter:blur(18px) saturate(140%);-webkit-backdrop-filter:blur(18px) saturate(140%);box-shadow:0 10px 30px rgba(0,0,0,.25)}.wide{grid-column:1/-1}.muted{color:rgba(235,232,255,.62);font-size:12px;font-weight:700;letter-spacing:1px}.name{font-size:21px;font-weight:800;margin-top:6px}.clock{font-size:34px;color:#3dd6ff;font-weight:800}.ok{color:#5cf2c6}.bad{color:#ff6b86}.alert{padding:10px 14px;margin-top:8px;background:rgba(255,77,109,.18);border:1px solid rgba(255,77,109,.4);border-radius:14px}@media(max-width:560px){.grid{grid-template-columns:1fr}.wide{grid-column:auto}}</style></head>
<body><main class="wrap"><div class="brand">TOPOPRO / REMOTE</div><div class="title" id="channel">Monitor del canal</div><section class="grid"><div class="card wide"><div class="muted">AHORA AL AIRE</div><div class="name" id="air">Esperando…</div></div><div class="card"><div class="muted">SIGUIENTE PROGRAMA</div><div class="name" id="next">—</div></div><div class="card"><div class="muted">PRÓXIMA TANDA</div><div class="name" id="break">—</div></div><div class="card"><div class="muted">PLAYOUT</div><div class="name" id="playout">—</div></div><div class="card"><div class="muted">VMIX</div><div class="name" id="vmix">—</div></div><div class="card wide"><div class="muted">SUBTÍTULOS</div><div class="name" id="subs">—</div><div class="muted" id="subslines"></div></div><div class="card wide"><div class="muted">ALERTAS</div><div id="alerts">Sin alertas</div></div></section></main>
<script>
const query=new URLSearchParams(location.search);
const token=query.get('token')||localStorage.getItem('topopro_token')||'';
if(token)localStorage.setItem('topopro_token',token);
const el=id=>document.getElementById(id);
async function update(){
  try{
    const response=await fetch('/api/v1/status',{headers:{Authorization:'Bearer '+token},cache:'no-store'});
    const state=await response.json();
    if(!response.ok)throw Error(state.error||'No autorizado');
    el('air').textContent=state.on_air?.nombre||'Sin contenido al aire';
    el('next').textContent=state.next_program?.nombre||state.next?.nombre||(state.upcoming_available?'Sin próximo programa':'Siguiente programa no disponible');
    el('break').textContent=state.next_break?.item?.nombre
      ?(state.next_break.in_progress?'Tanda en curso: ':'')+state.next_break.item.nombre
      :(state.upcoming_available?'Sin tanda programada':'Próxima tanda no disponible');
    el('playout').textContent=state.playout_online?state.engine:'Desconectado';
    el('playout').className='name '+(state.playout_online?'ok':'bad');
    el('vmix').textContent=state.vmix?.connected?'Conectado':'Desconectado';
    el('vmix').className='name '+(state.vmix?.connected?'ok':'bad');
    const subs=state.subtitles||{};
    el('subs').textContent=!subs.online?'Cerrado':!subs.running?'Detenido':subs.on_air?'Al aire':'Fuera del aire';
    el('subs').className='name '+(subs.online&&subs.running&&subs.on_air?'ok':'');
    el('subslines').textContent=(subs.lines||[]).join(' / ')||subs.clip||'';
    el('alerts').replaceChildren();
    for(const alert of state.alerts||[]){const row=document.createElement('div');row.className='alert';row.textContent=alert.message;el('alerts').appendChild(row);}
    if(!el('alerts').childElementCount)el('alerts').textContent='Sin alertas';
  }catch(error){
    el('alerts').textContent=error.message;
    el('playout').textContent='Sin comunicación'; el('playout').className='name bad';
  }
}
update();setInterval(update,1000);
</script></body></html>'''


class CoreHandler(BaseHTTPRequestHandler):
    server_version = "TopoProCore/0.1"
    def _json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(body)
    def _body(self) -> dict[str, Any]:
        try: return json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0") or 0)))
        except Exception: return {}
    def _token(self) -> str:
        value = self.headers.get("Authorization", "")
        return value[7:].strip() if value.lower().startswith("bearer ") else ""
    def _local(self) -> bool:
        return self.client_address[0] in {"127.0.0.1", "::1"}
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/health": return self._json({"ok":True, "core_version":CORE_VERSION})
        if path == "/":
            body = DASHBOARD.encode("utf-8"); self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body); return
        if path == "/api/v1/status":
            if not PAIRING.authorized(self._token()): return self._json({"error":"No autorizado"}, 401)
            return self._json(STATUS.state())
        return self._json({"error":"No encontrado"}, 404)
    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/v1/pair/start":
            if not self._local(): return self._json({"error":"Sólo disponible desde esta PC"}, 403)
            code, seconds = PAIRING.new_code(); return self._json({"code":code, "expires_in":seconds})
        if path == "/api/v1/pair/claim":
            token = PAIRING.claim(str(self._body().get("code") or ""))
            if not token: return self._json({"error":"Código inválido o vencido"}, 400)
            return self._json({"token":token, "channel_name":PAIRING.channel_name})
        if path == "/api/v1/command":
            if not PAIRING.authorized(self._token()): return self._json({"error":"No autorizado"}, 401)
            body = self._body()
            status, error = COMMANDS.submit(str(body.get("action") or ""), str(body.get("id") or ""), str(body.get("source") or ""))
            return self._json({"ok":False, "error":error} if error else {"ok":True}, status)
        return self._json({"error":"No encontrado"}, 404)
    def log_message(self, fmt, *args):
        print("[Core]", fmt % args)


def run_server(host: str = "0.0.0.0", port: int = DEFAULT_PORT) -> None:
    global ACTIVE_HTTP_PORT
    REMOTE_DIR.mkdir(parents=True, exist_ok=True)
    candidates = [port] + [candidate for candidate in range(8775, 8800) if candidate != port]
    server = None
    last_error = None
    for candidate in candidates:
        try:
            server = ThreadingHTTPServer((host, candidate), CoreHandler)
            ACTIVE_HTTP_PORT = candidate
            break
        except OSError as exc:
            last_error = exc
    if server is None:
        raise last_error or OSError("No hay un puerto disponible para TopoPro Core")
    _atomic_json_write(CORE_RUNTIME_FILE, {"port": ACTIVE_HTTP_PORT, "updated_at": datetime.now().isoformat(timespec="seconds")})
    threading.Thread(target=run_discovery, daemon=True, name="topopro-discovery").start()
    threading.Thread(target=CLOUD.run, daemon=True, name="topopro-cloud-reporter").start()
    threading.Thread(target=CLOUD_COMMANDS.run, daemon=True, name="topopro-cloud-commands").start()
    print(f"TopoPro Core V{CORE_VERSION} activo en http://127.0.0.1:{ACTIVE_HTTP_PORT}")
    if ACTIVE_HTTP_PORT != port:
        print(f"Puerto {port} bloqueado por Windows; se eligió automáticamente {ACTIVE_HTTP_PORT}.")
    _, cloud_channel, cloud_key = CLOUD.config()
    print("TopoPro Cloud:", "configurado" if cloud_channel and cloud_key else "sin configurar")
    print("Para abrir el monitor de prueba ejecutá: python abrir_monitor_prueba.py")
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


def next_monday(today: date | None = None) -> date:
    today = today or date.today()
    days_ahead = (7 - today.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return today + timedelta(days=days_ahead)


def validate_schedule(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if payload.get("format") != "topopro-schedule":
        errors.append("El formato debe ser 'topopro-schedule'.")
    if int(payload.get("version") or 0) != 3:
        errors.append("La versión compatible debe ser 3.")
    days = payload.get("days")
    if not isinstance(days, dict):
        errors.append("Falta el objeto 'days'.")
        return errors
    for day, rows in days.items():
        if not isinstance(rows, list):
            errors.append(f"{day}: la programación no es una lista.")
            continue
        for index, row in enumerate(rows, 1):
            prefix = f"{day}, elemento {index}"
            if row.get("tipo") not in {"PELICULA", "TANDA", "VIVO"}:
                errors.append(f"{prefix}: tipo inválido.")
            if not row.get("hora_inicio"):
                errors.append(f"{prefix}: falta hora de inicio.")
            if int(row.get("duracion") or 0) <= 0:
                errors.append(f"{prefix}: duración inválida.")
            if row.get("tipo") == "VIVO" and not row.get("vmix_input"):
                errors.append(f"{prefix}: el VIVO no tiene input de vMix.")
            if row.get("tipo") != "VIVO" and not row.get("path"):
                errors.append(f"{prefix}: falta la ruta del archivo.")
    return errors


def publish_schedule(payload: dict[str, Any], mode: str) -> Path:
    mode = mode.lower().strip()
    if mode not in {"active", "next"}:
        raise ValueError("El modo debe ser 'active' o 'next'.")
    payload = dict(payload)
    payload["format"] = "topopro-schedule"
    payload["version"] = 3
    payload["created_at"] = datetime.now().isoformat(timespec="seconds")
    payload["schedule_mode"] = mode
    payload["activation_date"] = next_monday().isoformat() if mode == "next" else None
    errors = validate_schedule(payload)
    if errors:
        raise ValueError("\n".join(errors))
    target = NEXT_SCHEDULE_FILE if mode == "next" else LIVE_SCHEDULE_FILE
    _atomic_json_write(target, payload)
    return target


if __name__ == "__main__":
    run_server(port=int(os.environ.get("TOPOPRO_CORE_PORT", DEFAULT_PORT)))

# >>> TopoPro build metadata >>>
# Metadatos de build. No modificar: el arranque valida integridad.
try:
    from topopro_watermark import _KEEP as _TP_BUILD, build_profile as _tp_profile  # noqa
except Exception:  # pragma: no cover
    _TP_BUILD = None
    _tp_profile = None
_TP_RENDER_PROFILE = "13e1a47e614e6f366d41094c683741a5"  # perfil de render por defecto
# <<< TopoPro build metadata <<<
