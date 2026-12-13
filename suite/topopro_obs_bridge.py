"""TopoPro OBS Bridge: atiende la API HTTP de vMix y la traduce a OBS (obs-websocket 5).

Los programas de la suite no cambian: se apunta su URL de vMix a este puente
(por defecto http://127.0.0.1:8088/api/, la misma que vMix).

Equivalencias:
- Cada input de vMix es una ESCENA de OBS. key = UUID de la escena,
  title = nombre de la escena. Cut/Fade/Wipe/Slide/Stinger = cambiar la escena
  al aire con la transición de OBS que corresponda.
- AddInput Video|archivo crea una escena con una fuente multimedia que no se
  reinicia al salir al aire; queda en pausa al principio, como en vMix.
- Play/Pause/SetPosition actúan sobre la fuente multimedia de esa escena.
- Los overlays 1..8 viven en la escena "TopoPro Overlays", que el puente
  anida arriba de la escena que sale al aire.
- Una List (AddInput VideoList|) es una escena con dos fuentes multimedia que
  se alternan: la que no se ve ya tiene abierto el próximo archivo, así el
  cambio entre avisos o temas no pasa por negro. El puente la hace avanzar
  sola al terminar cada archivo (y vuelve al primero con LoopOn).
- SetMultiViewOverlay / MultiViewOverlayOn/Off (fondo de la música) anidan
  el input de la capa dentro de la escena y lo muestran u ocultan.
- SetText: un título de vMix es una escena de OBS con fuentes de texto; el
  campo "Headline.Text" es la fuente de texto llamada "Headline".
- LBarIn/LBarOut (publicidad en L de TopoPro Engine): la escena "TopoPro L"
  lleva la publicidad de fondo y el programa anidado con sus overlays (logo,
  clima, banner), que se achican juntos hacia una esquina; sólo el negro del
  FTB queda a pantalla completa. Para la suite el input al aire sigue siendo
  el programa.
- Switch: el vúmetro master (meterF1/meterF2) es el pico de lo que suena al
  aire, por eventos de OBS en otra conexión; FadeToBlack es un negro arriba de
  los overlays; External es la cámara virtual; sin el modo estudio de OBS, la
  T-bar pasa Preview al aire al llegar al final.

Configuración: ProgramData\\TopoPro\\OBS\\obs_bridge.json. Si no tiene
contraseña, usa la de obs-websocket configurada en OBS en esta PC. Si no
fija listen_port/listen_host, el puente atiende en la dirección de vMix que
la suite tiene guardada (ProgramData\\TopoPro\\config.json, la carga Playout).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import itertools
import json
import os
import socket
import sys
import threading
import time
import urllib.parse
import uuid as uuid_module
import xml.etree.ElementTree as ET
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import websocket


APP_NAME = "TopoPro OBS Bridge"
APP_VERSION = "0.1"
APP_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro"
CONFIG_FILE = APP_DIR / "OBS" / "obs_bridge.json"
LOG_FILE = APP_DIR / "OBS" / "obs_bridge.log"
LOG_MAX_BYTES = 1_000_000
SUITE_CONFIG_FILE = APP_DIR / "config.json"
OBS_WEBSOCKET_CONFIG = Path(os.environ.get("APPDATA", str(Path.home()))) / "obs-studio" / "plugin_config" / "obs-websocket" / "config.json"
DEFAULT_CONFIG = {
    "obs_host": "127.0.0.1",
    "obs_port": 4455,
    "obs_password": "",
}
OBS_COMMON_PORTS = (4455, 4444)  # obs-websocket 5 de fábrica y el del plugin viejo
DEFAULT_LISTEN = ("127.0.0.1", 8088)
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
OVERLAY_SCENE = "TopoPro Overlays"
# Cada overlay muestra un espejo del input (una escena propia con las mismas fuentes), no la escena del
# input: así el mismo input puede estar al aire y en un overlay a la vez, como en vMix (anidar la escena
# al aire dentro de sus propios overlays sería una escena dentro de sí misma).
MIRROR_PREFIX = "TopoPro Overlay "
TRANSFORM_KEYS = ("positionX", "positionY", "rotation", "scaleX", "scaleY", "alignment", "boundsType",
                  "boundsAlignment", "boundsWidth", "boundsHeight", "cropLeft", "cropRight", "cropTop", "cropBottom")
# Publicidad en L (LBarIn/LBarOut de TopoPro Engine): una escena propia con la
# publicidad de fondo y el programa anidado (con sus overlays) achicado a una esquina.
LBAR_SCENE = "TopoPro L"
LBAR_VIDEO, LBAR_IMAGE = "TopoPro L (video)", "TopoPro L (imagen)"
LBAR_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tga", ".tif", ".tiff"}
LBAR_FRAME_SECONDS = 1 / 60
# Eventos de obs-websocket: Inputs (silenciar/renombrar) y los niveles de audio (alto volumen).
EVENT_INPUTS, EVENT_VOLUME_METERS = 1 << 3, 1 << 16
METER_STALE_SECONDS = 1.0
SPECIAL_INPUTS = ("desktop1", "desktop2", "mic1", "mic2", "mic3", "mic4")
# Fade to black: un negro arriba de todo en la escena de overlays, que se funde con su transparencia.
FTB_SOURCE = "TopoPro Negro (FTB)"
FTB_MS = 1000
TEXT_KINDS = {"text_gdiplus_v3", "text_gdiplus_v2", "text_gdiplus", "text_ft2_source_v2", "text_ft2_source"}
# OBS 32 no libera una fuente multimedia que salió del aire con fundido y
# después se borró. Por eso las escenas de archivos no se borran: quedan
# libres (sin archivo, ocultas para la suite) y el próximo AddInput las reusa.
POOL_PREFIX = "TopoPro libre"
OVERLAY_SLOTS = range(1, 9)
REFRESH_SECONDS = 0.3
RESCAN_ITEMS_SECONDS = 5.0
MEDIA_READY_TIMEOUT = 15.0

MEDIA_KINDS = {"ffmpeg_source", "vlc_source"}
VMIX_TYPES = {
    "ffmpeg_source": "Video", "vlc_source": "VideoList", "image_source": "Image",
    "color_source_v3": "Colour", "color_source": "Colour", "browser_source": "Browser",
}
MEDIA_STATES = {
    "OBS_MEDIA_STATE_PLAYING": "Running", "OBS_MEDIA_STATE_OPENING": "Running",
    "OBS_MEDIA_STATE_BUFFERING": "Running", "OBS_MEDIA_STATE_PAUSED": "Paused",
    "OBS_MEDIA_STATE_STOPPED": "Paused", "OBS_MEDIA_STATE_NONE": "Paused",
    "OBS_MEDIA_STATE_ENDED": "Completed", "OBS_MEDIA_STATE_ERROR": "Completed",
}
MEDIA_ACTIONS = {
    "play": "OBS_WEBSOCKET_MEDIA_INPUT_ACTION_PLAY", "pause": "OBS_WEBSOCKET_MEDIA_INPUT_ACTION_PAUSE",
    "stop": "OBS_WEBSOCKET_MEDIA_INPUT_ACTION_STOP", "restart": "OBS_WEBSOCKET_MEDIA_INPUT_ACTION_RESTART",
}
# Función de vMix/TopoPro Engine → (tipo de transición de OBS, dirección).
TRANSITIONS = {
    "cut": ("cut_transition", None), "fade": ("fade_transition", None),
    "wipe": ("swipe_transition", "right"), "wipereverse": ("swipe_transition", "left"),
    "verticalwipe": ("swipe_transition", "down"), "verticalwipereverse": ("swipe_transition", "up"),
    "slide": ("slide_transition", "left"), "slidereverse": ("slide_transition", "right"),
    "verticalslide": ("slide_transition", "up"), "verticalslidereverse": ("slide_transition", "down"),
    "zoom": ("fade_transition", None), "merge": ("fade_transition", None), "cubezoom": ("fade_transition", None),
    "quickplay": ("fade_transition", None), "cutdirect": ("cut_transition", None),
}
COLOUR_NAMES = {"black": "#000000", "white": "#FFFFFF", "red": "#FF0000", "green": "#00FF00", "blue": "#0000FF"}
# Una List de vMix son dos fuentes multimedia que se alternan: mientras una
# suena, la otra ya tiene el próximo archivo abierto y en pausa.
LIST_SLOTS = (" (lista A)", " (lista B)")
LIST_TICK_SECONDS = 0.04
LIST_ADVANCE_MS = 60
LIST_SWITCH_GRACE = 0.5  # recién cambiada, OBS puede informar todavía el estado del archivo anterior
LIST_FUNCTIONS = {"listadd", "listremoveall", "selectindex", "nextitem", "previousitem"}
MEDIA_FUNCTIONS = {"play", "pause", "stop", "restart", "playpause", "setposition", "loopon", "loopoff", "loop"}


class ObsError(Exception):
    pass


class ListInput:
    """Estado de una List de vMix armada en una escena de OBS."""

    def __init__(self, scene: str, sources: list[str], item_ids: list[int]):
        self.scene = scene
        self.sources = sources
        self.item_ids = item_ids
        self.items: list[str] = []
        self.index = 0                       # 1..len(items); 0 = lista vacía
        self.loop = False
        self.playing = False
        self.active = 0                      # fuente visible (0 = A, 1 = B)
        self.loaded: list[str | None] = [None, None]
        self.ready = [False, False]
        self.loads = [0, 0]                  # generación de la carga de cada fuente
        self.switched = 0.0                  # cuándo cambió de archivo (monotonic)

    @property
    def current(self) -> str:
        return self.items[self.index - 1] if 0 < self.index <= len(self.items) else ""

    def next_index(self) -> int:
        if not self.items:
            return 0
        if self.index < len(self.items):
            return self.index + 1
        return 1 if self.loop else 0


class ObsClient:
    """Cliente mínimo de obs-websocket 5: pedido y respuesta. Los eventos van
    por otra conexión (AudioMeters), así no se mezclan con las respuestas."""

    def __init__(self, host: str, port: int, password: str = "", timeout: float = 5.0, subscriptions: int = 0,
                 other_ports: tuple[int, ...] = ()):
        self.host = host
        # Si OBS no atiende en el puerto pedido se prueban los otros (4455 de fábrica, 4444 de antes).
        self.ports = [port] + [p for p in other_ports if p != port]
        self.url = f"ws://{host}:{port}"
        self.password = password
        self.timeout = timeout
        self.subscriptions = subscriptions
        self.ws = None
        self.lock = threading.Lock()
        self.ids = itertools.count(1)

    @property
    def connected(self) -> bool:
        return self.ws is not None

    def _open(self):
        """Abre el puerto que atiende, empezando por el último que anduvo."""
        error: Exception | None = None
        for port in self.ports:
            url = f"ws://{self.host}:{port}"
            try:
                ws = websocket.create_connection(url, timeout=self.timeout)
            except (OSError, websocket.WebSocketException) as exc:
                error = exc
                continue
            if url != self.url:
                print(f"OBS atiende en el puerto {port}.", flush=True)
            self.url = url
            self.ports.remove(port)
            self.ports.insert(0, port)
            return ws
        raise error or ObsError("Sin conexión con OBS")

    def connect(self) -> None:
        ws = self._open()
        try:
            hello = json.loads(ws.recv())["d"]
            identify: dict[str, Any] = {"rpcVersion": 1, "eventSubscriptions": self.subscriptions}
            auth = hello.get("authentication")
            if auth:
                secret = base64.b64encode(hashlib.sha256((self.password + auth["salt"]).encode()).digest())
                identify["authentication"] = base64.b64encode(
                    hashlib.sha256(secret + auth["challenge"].encode()).digest()).decode()
            ws.send(json.dumps({"op": 1, "d": identify}))
            reply = json.loads(ws.recv())
            if reply.get("op") != 2:
                raise ObsError("OBS rechazó la conexión (¿contraseña de obs-websocket?)")
        except Exception:
            ws.close()
            raise
        self.ws = ws

    def close(self) -> None:
        ws, self.ws = self.ws, None
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass

    def _exchange(self, op: int, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            if self.ws is None:
                raise ObsError("Sin conexión con OBS")
            request_id = str(next(self.ids))
            payload["requestId"] = request_id
            try:
                self.ws.send(json.dumps({"op": op, "d": payload}))
                while True:
                    message = json.loads(self.ws.recv())
                    if message.get("op") in (7, 9) and message["d"].get("requestId") == request_id:
                        return message["d"]
            except (OSError, websocket.WebSocketException, ValueError) as exc:
                self.close()
                raise ObsError(f"Se perdió la conexión con OBS: {exc}") from exc

    def call(self, request_type: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        reply = self._exchange(6, {"requestType": request_type, "requestData": data or {}})
        status = reply.get("requestStatus") or {}
        if not status.get("result"):
            raise ObsError(f"{request_type}: {status.get('comment') or status.get('code')}")
        return reply.get("responseData") or {}

    def batch(self, requests: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any] | None]:
        """Varios pedidos en un solo viaje; None en los que fallaron."""
        if not requests:
            return []
        reply = self._exchange(8, {"haltOnFailure": False, "requests": [
            {"requestType": kind, "requestData": data} for kind, data in requests]})
        return [(result.get("responseData") or {}) if (result.get("requestStatus") or {}).get("result") else None
                for result in reply.get("results") or []]


class AudioMeters:
    """Niveles de audio de OBS (evento InputVolumeMeters) por una conexión propia.
    master() da el pico de lo que suena al aire, como meterF1/meterF2 de vMix (0..1)."""

    def __init__(self, client):
        self.client = client
        self.lock = threading.Lock()
        self.levels: dict[str, tuple[float, float]] = {}  # fuente → pico (izq, der)
        self.muted: set[str] = set()
        self.updated = 0.0

    def handle(self, event: dict[str, Any]) -> None:
        kind, data = event.get("eventType"), event.get("eventData") or {}
        with self.lock:
            if kind == "InputVolumeMeters":
                levels = {}
                for source in data.get("inputs") or []:
                    # Cada canal: [magnitud, pico, pico de entrada], lineales.
                    peaks = [channel[1] for channel in source.get("inputLevelsMul") or [] if len(channel) > 1]
                    if peaks:
                        levels[source["inputName"]] = (peaks[0], peaks[1] if len(peaks) > 1 else peaks[0])
                self.levels, self.updated = levels, time.monotonic()
            elif kind == "InputMuteStateChanged":
                (self.muted.add if data.get("inputMuted") else self.muted.discard)(data.get("inputName"))
            elif kind == "InputNameChanged" and data.get("oldInputName") in self.muted:
                self.muted.discard(data["oldInputName"])
                self.muted.add(data.get("inputName"))

    def master(self, audible: set[str]) -> tuple[float, float]:
        with self.lock:
            if time.monotonic() - self.updated > METER_STALE_SECONDS:
                return 0.0, 0.0
            levels = [v for name, v in self.levels.items() if name in audible and name not in self.muted]
        return (min(1.0, max((v[0] for v in levels), default=0.0)),
                min(1.0, max((v[1] for v in levels), default=0.0)))

    def run(self, stop: threading.Event, initial_mutes) -> None:
        """Escucha eventos hasta que se pida parar; reconecta si OBS se cae."""
        while not stop.is_set():
            try:
                self.client.connect()
                muted = initial_mutes()
            except Exception:
                self.client.close()
                stop.wait(2.0)
                continue
            with self.lock:
                self.muted = muted
            while not stop.is_set():
                try:
                    message = json.loads(self.client.ws.recv())
                except websocket.WebSocketTimeoutException:
                    continue
                except (OSError, websocket.WebSocketException, ValueError, AttributeError):
                    break
                if message.get("op") == 5:
                    self.handle(message["d"])
            self.client.close()
            with self.lock:
                self.levels = {}


def volume_mul(volume: float) -> float:
    """Volumen de vMix (0-100) -> multiplicador de OBS. Curva cuadrática: 50 suena a la mitad (≈ -12 dB)."""
    return round((max(0.0, min(100.0, volume)) / 100) ** 2, 4)


def obs_color(value: str) -> int:
    """'#RRGGBB' o nombre → color ABGR de OBS."""
    text = COLOUR_NAMES.get(value.strip().lower(), value.strip()).lstrip("#")
    try:
        r, g, b = int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    except ValueError:
        r = g = b = 0
    return 0xFF000000 | (b << 16) | (g << 8) | r


class ObsBridge:
    """Modelo vMix sobre OBS. Todos los métodos públicos son seguros entre hilos."""

    def __init__(self, obs: ObsClient):
        self.obs = obs
        self.lock = threading.RLock()
        self.version = ""
        self.canvas = (1920, 1080)
        self.order: list[str] = []            # UUIDs de escena en orden de número de input
        self.scenes: dict[str, str] = {}      # uuid → nombre
        self.items: dict[str, list[dict]] = {}  # uuid → ítems de la escena (cache)
        self.items_scanned = 0.0
        self.media: dict[str, dict] = {}      # uuid → estado multimedia
        self.program = ""
        self.preview = ""
        self.studio = False
        self.recording = self.streaming = False
        self.overlay_uuid = ""
        self.overlays: dict[int, tuple[str, int]] = {}  # número → (uuid de escena, id del ítem)
        self.owned: dict[str, list[str]] = {}  # uuid de escena → fuentes que creó el puente
        self.loading: set[str] = set()        # escenas que todavía no se muestran como input
        self.layout: dict[str, list[float]] = {}  # uuid → zoom, pan x, pan y
        self.transitions: list[dict] = []
        self.lists: dict[str, ListInput] = {}
        self.layers: dict[str, dict[int, tuple[str, int]]] = {}  # escena → capa → (escena, ítem)
        self.keys: dict[str, str] = {}        # escena → key de vMix, si no es su UUID (escena reciclada)
        self.pool: list[str] = []             # escenas de archivos borrados, listas para reusar
        self.lbar: dict[str, Any] | None = None   # la L puesta: escena, programa, ítem, esquina, tamaño
        self.lbar_animation = 0               # generación: una animación nueva corta la anterior
        self.meters: AudioMeters | None = None
        self.audible: set[str] = set()        # fuentes que suenan al aire (para el vúmetro)
        self.specials: set[str] = set()       # audio global de OBS (escritorio, micrófonos)
        self.external = False                 # cámara virtual = "External" de vMix
        self.ftb = False
        self.ftb_animation = 0
        self.tbar_done = False                # T-bar sin modo estudio: ya hizo el cambio en este recorrido
        self.volume_fades: dict[str, int] = {}   # fuente -> generación del fundido de volumen en curso
        self.mirrors: dict[int, dict[str, Any]] = {}   # overlay -> {"scene": espejo, "source": input, "items": {ítem: ítem espejo}}

    def key(self, scene_uuid: str) -> str:
        return self.keys.get(scene_uuid, scene_uuid)

    def on_air(self) -> str:
        """La escena al aire para la suite: con la L puesta, el programa que va adentro."""
        if self.lbar and self.program == self.lbar["scene"]:
            return self.lbar["program"]
        return self.program

    # --- Conexión y estado ---

    def ensure_connected(self) -> bool:
        if self.obs.connected:
            return True
        try:
            self.obs.connect()
        except Exception:
            return False
        with self.lock:
            try:
                self.version = self.obs.call("GetVersion").get("obsVersion", "")
                video = self.obs.call("GetVideoSettings")
                self.canvas = (int(video["baseWidth"]), int(video["baseHeight"]))
                special = self.obs.call("GetSpecialInputs")
                self.specials = {special[k] for k in SPECIAL_INPUTS if special.get(k)}
                self.items.clear()
                self.items_scanned = 0.0
                self._ensure_overlay_scene()
                self.refresh()
                self._recover_lbar()
            except ObsError:
                self.obs.close()
                return False
        return True

    def _ensure_overlay_scene(self) -> None:
        scenes = self.obs.call("GetSceneList")["scenes"]
        found = next((s for s in scenes if s["sceneName"] == OVERLAY_SCENE), None)
        if found is None:
            self.obs.call("CreateScene", {"sceneName": OVERLAY_SCENE})
            found = next(s for s in self.obs.call("GetSceneList")["scenes"] if s["sceneName"] == OVERLAY_SCENE)
        self.overlay_uuid = found["sceneUuid"]
        # Si el puente se reinició con overlays al aire, se recuperan (el número sale del nombre del espejo).
        items = self.obs.call("GetSceneItemList", {"sceneUuid": self.overlay_uuid})["sceneItems"]
        self.overlays, self.mirrors = {}, {}
        ftb = next((i for i in items if i["sourceName"] == FTB_SOURCE), None)
        overlays = [i for i in sorted(items, key=lambda i: i["sceneItemIndex"]) if i is not ftb]
        free = iter(n for n in OVERLAY_SLOTS)
        for item in overlays:
            if not item.get("sourceUuid") or item.get("isGroup") is True:
                continue
            name = item.get("sourceName") or ""
            number = int(name[len(MIRROR_PREFIX):]) if name.startswith(MIRROR_PREFIX) and name[len(MIRROR_PREFIX):].isdigit() else None
            if number is None:
                number = next((n for n in free if n not in self.overlays), None)
                if number is not None:
                    self.overlays[number] = (item["sourceUuid"], item["sceneItemId"])
                continue
            source = self._mirror_source(item["sourceUuid"], scenes)
            if source:
                self.overlays[number] = (source, item["sceneItemId"])
                self.mirrors[number] = {"scene": item["sourceUuid"], "source": source, "items": {}}
        # Negro del fade to black, arriba de todo y transparente mientras no se usa.
        w, h = self.canvas
        if ftb is None:
            self.obs.call("CreateInput", {"sceneUuid": self.overlay_uuid, "inputName": FTB_SOURCE,
                                          "inputKind": "color_source_v3",
                                          "inputSettings": {"color": 0, "width": w, "height": h}})
            self.ftb = False
        else:
            color = self.obs.call("GetInputSettings", {"inputName": FTB_SOURCE})["inputSettings"].get("color", 0)
            self.ftb = (int(color) >> 24) == 0xFF
        self._ftb_on_top()

    def _mirror_source(self, mirror: str, scenes: list[dict]) -> str | None:
        """La escena del input que refleja un espejo: la que tiene su primera fuente."""
        mirrored = [i.get("sourceUuid") for i in self.obs.call("GetSceneItemList", {"sceneUuid": mirror})["sceneItems"]]
        if not mirrored:
            return None
        candidates = [s["sceneUuid"] for s in scenes
                      if s["sceneUuid"] not in (mirror, self.overlay_uuid) and not s["sceneName"].startswith(MIRROR_PREFIX)]
        results = self.obs.batch([("GetSceneItemList", {"sceneUuid": u}) for u in candidates])
        for uuid, result in zip(candidates, results):
            if any(i.get("sourceUuid") == mirrored[0] for i in (result or {}).get("sceneItems", [])):
                return uuid
        return None

    def _ftb_on_top(self) -> None:
        items = self.obs.call("GetSceneItemList", {"sceneUuid": self.overlay_uuid})["sceneItems"]
        ftb = next((i for i in items if i["sourceName"] == FTB_SOURCE), None)
        if ftb and ftb["sceneItemIndex"] != len(items) - 1:
            self.obs.call("SetSceneItemIndex", {"sceneUuid": self.overlay_uuid, "sceneItemId": ftb["sceneItemId"],
                                                "sceneItemIndex": len(items) - 1})

    def refresh(self) -> None:
        with self.lock:
            listing = self.obs.call("GetSceneList")
            scenes = [s for s in reversed(listing["scenes"])
                      if s["sceneUuid"] != self.overlay_uuid and s["sceneName"] != LBAR_SCENE
                      and not s["sceneName"].startswith(MIRROR_PREFIX)]
            uuids = [s["sceneUuid"] for s in scenes]
            self.scenes = {s["sceneUuid"]: s["sceneName"] for s in scenes}
            self.order = [u for u in self.order if u in self.scenes] + [u for u in uuids if u not in self.order]
            self.program = listing.get("currentProgramSceneUuid") or ""
            self.studio = bool(listing.get("currentPreviewSceneUuid"))
            if self.studio:
                self.preview = listing["currentPreviewSceneUuid"]
            for gone in set(self.items) - set(self.scenes):
                self.items.pop(gone, None)
                self.media.pop(gone, None)
            self.pool = [u for u in self.pool if u in self.scenes]
            rescan = time.monotonic() - self.items_scanned > RESCAN_ITEMS_SECONDS
            pending = [u for u in uuids if rescan or u not in self.items]
            if pending:
                results = self.obs.batch([("GetSceneItemList", {"sceneUuid": u}) for u in pending])
                for u, result in zip(pending, results):
                    self.items[u] = (result or {}).get("sceneItems", [])
                if rescan:
                    self.items_scanned = time.monotonic()
            # Escenas libres que dejó el puente antes de reiniciarse.
            for u in uuids:
                if self.scenes[u].startswith(POOL_PREFIX) and u not in self.pool:
                    media = next((i for i in self.items.get(u, []) if i.get("inputKind") == "ffmpeg_source"), None)
                    if media:
                        self.owned[u] = [media["sourceName"]]
                        self.pool.append(u)
            media_inputs = {u: self.media_input(u) for u in uuids}
            media_inputs = {u: name for u, name in media_inputs.items() if name}
            requests = [("GetMediaInputStatus", {"inputName": name}) for name in media_inputs.values()]
            # Escenas que no están en la cache (overlays, la L) para saber qué suena al aire.
            mirrors = [m["scene"] for m in self.mirrors.values()]
            extra = [u for u in (self.overlay_uuid, self.program, *mirrors) if u and u not in self.items]
            requests += [("GetSceneItemList", {"sceneUuid": u}) for u in extra]
            requests += [("GetRecordStatus", {}), ("GetStreamStatus", {}), ("GetVirtualCamStatus", {})]
            results = self.obs.batch(requests)
            for u, result in zip(media_inputs, results):
                if result is not None:
                    self.media[u] = result
            extra_items = {u: (r or {}).get("sceneItems", []) for u, r in zip(extra, results[len(media_inputs):])}
            record, stream, virtualcam = results[-3], results[-2], results[-1]
            self.recording = bool(record and record.get("outputActive"))
            self.streaming = bool(stream and stream.get("outputActive"))
            self.external = bool(virtualcam and virtualcam.get("outputActive"))
            self.audible = self._audible(self.program, extra_items) | self.specials

    def _audible(self, scene: str, extra_items: dict[str, list[dict]], seen: set[str] | None = None) -> set[str]:
        """Fuentes visibles en el programa, entrando en las escenas anidadas."""
        seen = seen if seen is not None else set()
        if not scene or scene in seen:
            return set()
        seen.add(scene)
        names: set[str] = set()
        for item in self.items.get(scene, extra_items.get(scene, [])):
            if item.get("sceneItemEnabled") is False:
                continue
            nested = item.get("sourceUuid")
            if nested in self.items or nested in extra_items or nested == self.overlay_uuid:
                names |= self._audible(nested, extra_items, seen)
            else:
                names.add(item.get("sourceName"))
        return names

    def initial_mutes(self) -> set[str]:
        """Fuentes silenciadas al conectar los vúmetros (después llegan por eventos)."""
        names = [i["inputName"] for i in self.obs.call("GetInputList").get("inputs", [])]
        results = self.obs.batch([("GetInputMute", {"inputName": n}) for n in names])
        return {n for n, r in zip(names, results) if r and r.get("inputMuted")}

    def main_item(self, scene_uuid: str) -> dict | None:
        """La fuente que representa al input: la que creó el puente o la primera multimedia."""
        items = self.items.get(scene_uuid) or []
        listed = self.list_for(scene_uuid)
        owned = [listed.sources[listed.active]] if listed else self.owned.get(scene_uuid) or []
        for item in items:
            if item.get("sourceName") in owned:
                return item
        for item in items:
            if item.get("inputKind") in MEDIA_KINDS:
                return item
        return next((i for i in items if i.get("sourceUuid") != self.overlay_uuid), None)

    def media_input(self, scene_uuid: str) -> str | None:
        listed = self.list_for(scene_uuid)
        if listed:
            return listed.sources[listed.active]
        item = self.main_item(scene_uuid)
        return item["sourceName"] if item and item.get("inputKind") in MEDIA_KINDS else None

    def list_for(self, scene_uuid: str) -> ListInput | None:
        """La List de esa escena; reconoce también las que armó el puente antes de reiniciarse."""
        found = self.lists.get(scene_uuid)
        if found or scene_uuid not in self.items:
            return found
        slots: dict[int, dict] = {}
        for item in self.items[scene_uuid]:
            for slot, suffix in enumerate(LIST_SLOTS):
                if (item.get("sourceName") or "").endswith(suffix):
                    slots[slot] = item
        if len(slots) != 2:
            return None
        found = ListInput(scene_uuid, [slots[0]["sourceName"], slots[1]["sourceName"]],
                          [slots[0]["sceneItemId"], slots[1]["sceneItemId"]])
        found.active = 1 if slots[1].get("sceneItemEnabled") and not slots[0].get("sceneItemEnabled") else 0
        self.lists[scene_uuid] = found
        self.owned[scene_uuid] = list(found.sources)
        return found

    # --- XML de vMix ---

    def number(self, scene_uuid: str) -> str:
        visible = self.visible_order()
        return str(visible.index(scene_uuid) + 1) if scene_uuid in visible else ""

    def visible_order(self) -> list[str]:
        return [u for u in self.order if u not in self.loading and u not in self.pool]

    def state_xml(self) -> bytes:
        with self.lock:
            root = ET.Element("vmix")
            ET.SubElement(root, "version").text = f"OBS {self.version}".strip()
            ET.SubElement(root, "edition").text = APP_NAME
            ET.SubElement(root, "preset").text = ""
            inputs = ET.SubElement(root, "inputs")
            for index, u in enumerate(self.visible_order(), start=1):
                name = self.scenes[u]
                item = self.main_item(u)
                listed = self.list_for(u)
                status = self.media.get(u) or {}
                if listed and not listed.ready[listed.active]:
                    status = {}
                media = item is not None and item.get("inputKind") in MEDIA_KINDS
                if listed and listed.playing and status.get("mediaState") != "OBS_MEDIA_STATE_ENDED":
                    # Como vMix: una List en Play figura Running también en el instante del cambio de archivo.
                    status = dict(status, mediaState="OBS_MEDIA_STATE_PLAYING")
                attributes = {
                    "key": self.key(u), "number": str(index),
                    "type": "VideoList" if listed else VMIX_TYPES.get((item or {}).get("inputKind"), "Scene"),
                    # En una List, title incluye el archivo actual; shortTitle es el nombre.
                    "title": f"{name} - {os.path.basename(listed.current)}" if listed and listed.current else name,
                    "shortTitle": name,
                    "state": MEDIA_STATES.get(status.get("mediaState"), "Paused") if media else "Running",
                    "position": str(int(status.get("mediaCursor") or 0)),
                    "duration": str(int(status.get("mediaDuration") or 0)),
                    "loop": str(bool(listed and listed.loop)), "muted": "False", "volume": "100", "balance": "0",
                    "solo": "False", "audiobusses": "M",
                }
                if listed:
                    attributes["selectedIndex"] = str(listed.index)
                node = ET.SubElement(inputs, "input", attributes)
                node.text = name
                if listed:
                    entries = ET.SubElement(node, "list")
                    for position, path in enumerate(listed.items, start=1):
                        entry = ET.SubElement(entries, "item", {"selected": "true"} if position == listed.index else {})
                        entry.text = path
            overlays = ET.SubElement(root, "overlays")
            for number in OVERLAY_SLOTS:
                node = ET.SubElement(overlays, "overlay", {"number": str(number)})
                if number in self.overlays:
                    node.text = self.number(self.overlays[number][0])
            ET.SubElement(root, "preview").text = self.number(self.preview)
            ET.SubElement(root, "active").text = self.number(self.on_air())
            for tag, value in (("fadeToBlack", self.ftb), ("recording", self.recording), ("external", self.external),
                               ("streaming", self.streaming), ("playList", False), ("multiCorder", False),
                               ("fullscreen", False)):
                ET.SubElement(root, tag).text = str(value)
            audio = ET.SubElement(root, "audio")
            left, right = self.meters.master(self.audible) if self.meters else (0.0, 0.0)
            ET.SubElement(audio, "master", {"volume": "100", "muted": "False", "meterF1": f"{left:.4f}",
                                            "meterF2": f"{right:.4f}", "headphonesVolume": "100"})
            return ET.tostring(root, encoding="utf-8", xml_declaration=True)

    # --- Funciones ---

    def resolve(self, value: str | None) -> str | None:
        """Input por key, número o nombre, como vMix."""
        text = str(value or "").strip()
        if not text:
            return None
        with self.lock:
            visible = self.visible_order()
            for scene, key in self.keys.items():
                if key == text and scene in visible:
                    return scene
            if text in self.scenes and text not in self.keys and text in visible:
                return text
            if text.isdigit():
                number = int(text)
                return visible[number - 1] if 0 < number <= len(visible) else None
            lower = text.lower()
            return next((u for u in visible if self.scenes[u].lower() == lower), None)

    def function(self, name: str, params: dict[str, str]) -> None:
        """Ejecuta una función de la API de vMix. ValueError = pedido inválido."""
        lower = name.lower()
        target = params.get("input")
        with self.lock:
            if lower == "addinput":
                return self.add_input(params.get("value") or "")
            if lower.startswith("overlayinput"):
                return self.overlay(lower[len("overlayinput"):], target)
            if lower in ("startrecording", "stoprecording", "startstreaming", "stopstreaming"):
                kind = "Record" if "record" in lower else "Stream"
                self.obs.call(("Start" if lower.startswith("start") else "Stop") + kind)
                return self.refresh()
            toggles = {"startstoprecording": "ToggleRecord", "startstopstreaming": "ToggleStream",
                       "startstopexternal": "ToggleVirtualCam"}
            if lower in toggles:
                # External de vMix = la cámara virtual de OBS.
                self.obs.call(toggles[lower])
                return self.refresh()
            if lower == "fadetoblack":
                return self.fade_to_black(params.get("duration"))
            if lower == "setfader":
                return self.set_fader(int(float(params.get("value") or 0)))
            if lower in TRANSITIONS or lower.startswith("stinger"):
                scene = self.resolve(target)
                from_preview = scene is None
                scene = scene or self.preview
                if not scene:
                    raise ValueError("Input inexistente")
                previous = self.on_air()
                self.transition(lower, scene, params.get("duration"))
                if from_preview and not self.studio and previous and previous != scene:
                    self.preview = previous  # como vMix: Program y Preview se intercambian
                return
            if lower == "lbarin":
                return self.lbar_in(params)
            if lower == "lbarout":
                return self.lbar_out(params.get("duration"))
            if lower == "previewinput":
                scene = self.require(target)
                self.preview = scene
                if self.studio:
                    self.obs.call("SetCurrentPreviewScene", {"sceneUuid": scene})
                return
            scene = self.require(target)
            listed = self.list_for(scene)
            if listed and (lower in LIST_FUNCTIONS or lower in MEDIA_FUNCTIONS):
                return self.list_function(listed, lower, params.get("value"))
            if lower in LIST_FUNCTIONS:
                raise ValueError(f"{name}: el input no es una List")
            if lower in MEDIA_FUNCTIONS:
                return self.media_function(lower, scene, params.get("value"))
            if lower == "setmultiviewoverlay":
                return self.set_layer(scene, params.get("value") or "")
            if lower in ("multiviewoverlayon", "multiviewoverlayoff"):
                return self.toggle_layer(scene, params.get("value"), lower.endswith("on"))
            if lower == "settext":
                return self.set_text(scene, params.get("selectedname") or "", params.get("value") or "")
            if lower in ("setvolume", "setvolumefade"):
                sources = list(listed.sources) if listed else [i["sourceName"] for i in [self.main_item(scene)] if i]
                volume_text, _, ms_text = str(params.get("value") or "").partition(",")
                volume = max(0.0, min(100.0, float(volume_text or 100)))
                ms = int(float(ms_text or 0)) if lower == "setvolumefade" else 0
                for source in sources:
                    self.fade_volume(source, volume, ms)
                return
            if lower in ("audioon", "audiooff"):
                sources = list(listed.sources) if listed else [i["sourceName"] for i in [self.main_item(scene)] if i]
                if not sources:
                    raise ValueError(f"{name}: el input no tiene audio")
                for source in sources:
                    self.obs.call("SetInputMute", {"inputName": source, "inputMuted": lower == "audiooff"})
                return
            if lower == "browsernavigate":
                item = self.main_item(scene)
                if not item or item.get("inputKind") != "browser_source":
                    raise ValueError("BrowserNavigate: el input no es un navegador")
                self.obs.call("SetInputSettings", {"inputName": item["sourceName"], "inputSettings": {"url": params.get("value") or ""}})
                return
            if lower == "removeinput":
                return self.remove_input(scene)
            if lower == "setinputname":
                self.obs.call("SetSceneName", {"sceneUuid": scene, "newSceneName": params.get("value") or ""})
                self.scenes[scene] = params.get("value") or ""
                return
            if lower in ("setzoom", "setpanx", "setpany"):
                return self.set_layout(scene, lower, params.get("value"))
            if lower == "setzoompan":
                # Propia del puente: zoom, paneo X y paneo Y en una sola orden ("0.5,0.2,-0.1"). Con las tres de
                # vMix por separado OBS movía el programa tres veces por cuadro y el zoom de Titles saltaba.
                return self.set_zoom_pan(scene, params.get("value"))
        raise ValueError(f"Función no soportada por {APP_NAME}: {name}")

    def require(self, target: str | None) -> str:
        scene = self.resolve(target)
        if not scene:
            raise ValueError(f"Input inexistente: {target}")
        return scene

    def unique_name(self, base: str) -> str:
        taken = {n.lower() for n in self.scenes.values()} | {OVERLAY_SCENE.lower()}
        for owned in self.owned.values():
            taken.update(n.lower() for n in owned)
        # OBS a veces retiene una fuente ya borrada (sigue ocupando su nombre).
        taken.update(i["inputName"].lower() for i in self.obs.call("GetInputList").get("inputs", []))
        name, counter = base, 2
        while any(f"{name}{suffix}".lower() in taken for suffix in ("", " (fuente)", *LIST_SLOTS)):
            name, counter = f"{base} ({counter})", counter + 1
        return name

    def add_input(self, value: str) -> None:
        kind, _, data = value.partition("|")
        kind = kind.strip().lower()
        if kind in ("video", "audiofile"):
            base, source_kind = os.path.basename(data), "ffmpeg_source"
            settings = {"local_file": data, "is_local_file": True, "restart_on_activate": False,
                        "close_when_inactive": False, "looping": False, "clear_on_media_end": False}
        elif kind == "image":
            base, source_kind, settings = os.path.basename(data), "image_source", {"file": data}
        elif kind == "colour":
            w, h = self.canvas
            base, source_kind = "Colour", "color_source_v3"
            settings = {"color": obs_color(data or "#000000"), "width": w, "height": h}
        elif kind == "browser":
            w, h = self.canvas
            base, source_kind, settings = "Browser", "browser_source", {"url": data, "width": w, "height": h}
        elif kind == "videolist":
            return self.add_list(data)
        else:
            raise ValueError(f"Tipo de input no soportado por {APP_NAME}: {kind or value}")
        name = self.unique_name(base or kind.title())
        source = f"{name} (fuente)"
        if source_kind == "ffmpeg_source" and self.pool:
            return self._reuse(self.pool[0], name, settings)
        scene = self.obs.call("CreateScene", {"sceneName": name})["sceneUuid"]
        self.owned[scene] = [source]
        if source_kind in MEDIA_KINDS:
            self.loading.add(scene)
        created = self.obs.call("CreateInput", {"sceneUuid": scene, "inputName": source, "inputKind": source_kind,
                                                "inputSettings": settings, "sceneItemEnabled": True})
        self.layout[scene] = [1.0, 0.0, 0.0]
        self.apply_layout(scene, created["sceneItemId"])
        self.refresh()
        if source_kind in MEDIA_KINDS:
            threading.Thread(target=self._prepare_media, args=(scene, source), daemon=True).start()

    def _reuse(self, scene: str, name: str, settings: dict[str, Any]) -> None:
        """Pone un archivo nuevo en una escena libre, con key nueva como un input nuevo de vMix."""
        old_source = self.owned[scene][0]
        source = f"{name} (fuente)"
        self.loading.add(scene)
        self.pool.remove(scene)
        self.keys[scene] = str(uuid_module.uuid4())
        self.obs.call("SetSceneName", {"sceneUuid": scene, "newSceneName": name})
        self.obs.call("SetInputName", {"inputName": old_source, "newInputName": source})
        self.owned[scene] = [source]
        self.order = [u for u in self.order if u != scene] + [scene]  # número nuevo, al final como vMix
        self.layout[scene] = [1.0, 0.0, 0.0]
        item_id = self.obs.call("GetSceneItemId", {"sceneUuid": scene, "sourceName": source})["sceneItemId"]
        self.apply_layout(scene, item_id)
        self.obs.call("SetInputSettings", {"inputName": source, "inputSettings": settings})
        self.items.pop(scene, None)
        self.refresh()
        threading.Thread(target=self._prepare_media, args=(scene, source), daemon=True).start()

    def _recycle(self, scene: str) -> None:
        """Deja la escena de un archivo libre para reusarla (ver POOL_PREFIX)."""
        source = self.owned[scene][0]
        name = self.unique_name(POOL_PREFIX)
        self.obs.call("SetInputSettings", {"inputName": source, "inputSettings": {"local_file": ""}})
        self.obs.call("SetSceneName", {"sceneUuid": scene, "newSceneName": name})
        self.obs.call("SetInputName", {"inputName": source, "newInputName": f"{name} (fuente)"})
        self.owned[scene] = [f"{name} (fuente)"]
        self.scenes[scene] = name
        self.pool.append(scene)
        self.keys.pop(scene, None)
        self.media.pop(scene, None)
        self.items.pop(scene, None)

    def _prepare_media(self, scene: str, source: str) -> None:
        """Espera que el archivo abra y lo deja en pausa al principio; recién
        ahí aparece como input (Playout le manda SetPosition apenas lo ve)."""
        try:
            self._wait_open(source)
            self._pause_at_start(source)
        except ObsError:
            pass
        finally:
            with self.lock:
                self.loading.discard(scene)
                try:
                    self.refresh()
                except ObsError:
                    pass

    def _wait_open(self, source: str, timeout: float = MEDIA_READY_TIMEOUT) -> None:
        """Espera que el archivo recién puesto arranque (la fuente no se reinicia
        al salir al aire, así que reproduce sola apenas abre)."""
        limit = time.monotonic() + timeout
        while time.monotonic() < limit:
            status = self.obs.call("GetMediaInputStatus", {"inputName": source})
            if status.get("mediaState") == "OBS_MEDIA_STATE_ERROR":
                return
            if status.get("mediaState") == "OBS_MEDIA_STATE_PLAYING" and (status.get("mediaDuration") or 0) > 0:
                return
            time.sleep(0.03)

    def _pause_at_start(self, source: str) -> None:
        # Recién abierto, OBS a veces ignora la pausa: se repite hasta que quede pausado.
        for _ in range(20):
            self.obs.call("TriggerMediaInputAction", {"inputName": source, "mediaAction": MEDIA_ACTIONS["pause"]})
            self.obs.call("SetMediaInputCursor", {"inputName": source, "mediaCursor": 0})
            time.sleep(0.05)
            if self.obs.call("GetMediaInputStatus", {"inputName": source}).get("mediaState") == "OBS_MEDIA_STATE_PAUSED":
                return

    # --- Lists (música de relleno, Break) ---

    def add_list(self, playlist: str) -> None:
        name = self.unique_name("List")
        scene = self.obs.call("CreateScene", {"sceneName": name})["sceneUuid"]
        sources, item_ids = [], []
        for slot, suffix in enumerate(LIST_SLOTS):
            source = f"{name}{suffix}"
            created = self.obs.call("CreateInput", {
                "sceneUuid": scene, "inputName": source, "inputKind": "ffmpeg_source", "sceneItemEnabled": slot == 0,
                "inputSettings": {"local_file": "", "is_local_file": True, "restart_on_activate": False,
                                  "close_when_inactive": False, "looping": False, "clear_on_media_end": False}})
            sources.append(source)
            item_ids.append(created["sceneItemId"])
        self.owned[scene] = list(sources)
        self.lists[scene] = listed = ListInput(scene, sources, item_ids)
        self.layout[scene] = [1.0, 0.0, 0.0]
        for item_id in item_ids:
            self.apply_layout(scene, item_id)
        try:
            lines = Path(playlist).read_text(encoding="utf-8-sig").splitlines() if playlist.strip() else []
        except OSError:
            lines = []
        for line in lines:
            if line.strip() and not line.startswith("#"):
                self.list_function(listed, "listadd", line.strip())
        self.refresh()

    def list_function(self, listed: ListInput, lower: str, value: str | None) -> None:
        active = listed.sources[listed.active]
        if lower == "listadd":
            listed.items.append(str(value or "").strip())
            if listed.index == 0:
                self.list_select(listed, 1)
            else:
                self._preload_next(listed)
        elif lower == "listremoveall":
            listed.items, listed.index, listed.playing = [], 0, False
            for slot, source in enumerate(listed.sources):
                listed.loads[slot] += 1
                listed.loaded[slot], listed.ready[slot] = None, False
                self.obs.call("SetInputSettings", {"inputName": source, "inputSettings": {"local_file": ""}})
        elif lower in ("selectindex", "nextitem", "previousitem"):
            if not listed.items:
                raise ValueError("La List está vacía")
            if lower == "selectindex":
                index = int(float(value or 0))
            else:
                index = (listed.index % len(listed.items)) + 1 if lower == "nextitem" else (listed.index - 2) % len(listed.items) + 1
            if not 0 < index <= len(listed.items):
                raise ValueError(f"SelectIndex fuera de la List: {value}")
            self.list_select(listed, index)
        elif lower in ("loopon", "loopoff", "loop"):
            listed.loop = (not listed.loop) if lower == "loop" else lower == "loopon"
            self._preload_next(listed)
        elif lower in ("play", "restart") or (lower == "playpause" and not listed.playing):
            if not listed.items:
                return
            listed.playing = True
            if lower == "restart":
                self.obs.call("SetMediaInputCursor", {"inputName": active, "mediaCursor": 0})
            if listed.ready[listed.active]:
                self.obs.call("TriggerMediaInputAction", {"inputName": active, "mediaAction": MEDIA_ACTIONS["play"]})
        elif lower in ("pause", "stop", "playpause"):
            listed.playing = False
            if listed.ready[listed.active]:
                self.obs.call("TriggerMediaInputAction", {"inputName": active, "mediaAction": MEDIA_ACTIONS["pause"]})
                if lower == "stop":
                    try:
                        self.obs.call("SetMediaInputCursor", {"inputName": active, "mediaCursor": 0})
                    except ObsError:
                        pass  # Un archivo terminado no acepta posición: ya está detenido.
        elif lower == "setposition":
            self.obs.call("SetMediaInputCursor", {"inputName": active, "mediaCursor": max(0, int(float(value or 0)))})
        self.refresh()

    def list_select(self, listed: ListInput, index: int) -> None:
        """Pasa al archivo `index`; si la otra fuente ya lo tiene abierto, cambia de fuente sin demora."""
        listed.index = index
        listed.switched = time.monotonic()
        path = listed.current
        standby = 1 - listed.active
        active = listed.sources[listed.active]
        if listed.loaded[standby] != path and listed.loaded[listed.active] == path:
            # Ya está en la fuente visible (o abriéndose: _finish_load la deja como corresponde).
            if listed.ready[listed.active]:
                self.obs.call("SetMediaInputCursor", {"inputName": active, "mediaCursor": 0})
                action = "play" if listed.playing else "pause"
                self.obs.call("TriggerMediaInputAction", {"inputName": active, "mediaAction": MEDIA_ACTIONS[action]})
        elif listed.loaded[standby] == path and listed.ready[standby]:
            old = listed.sources[listed.active]
            new = listed.sources[standby]
            if listed.playing:
                self.obs.call("TriggerMediaInputAction", {"inputName": new, "mediaAction": MEDIA_ACTIONS["play"]})
            self.obs.call("SetSceneItemEnabled", {"sceneUuid": listed.scene, "sceneItemId": listed.item_ids[standby],
                                                  "sceneItemEnabled": True})
            self.obs.call("SetSceneItemEnabled", {"sceneUuid": listed.scene, "sceneItemId": listed.item_ids[listed.active],
                                                  "sceneItemEnabled": False})
            self._mirror_follow(listed.scene, listed.item_ids[standby], enabled=True)
            self._mirror_follow(listed.scene, listed.item_ids[listed.active], enabled=False)
            self.obs.call("TriggerMediaInputAction", {"inputName": old, "mediaAction": MEDIA_ACTIONS["pause"]})
            # La que salió quedó en pausa cerca del final: no sirve como precarga
            # aunque el próximo archivo sea el mismo (List con loop).
            listed.loaded[listed.active], listed.ready[listed.active] = None, False
            listed.active = standby
            self.items.pop(listed.scene, None)
        else:
            self._load_slot(listed, listed.active, path)
        self._preload_next(listed)

    def _preload_next(self, listed: ListInput) -> None:
        index = listed.next_index()
        standby = 1 - listed.active
        if index and listed.loaded[standby] != listed.items[index - 1]:
            self._load_slot(listed, standby, listed.items[index - 1])

    def _load_slot(self, listed: ListInput, slot: int, path: str) -> None:
        """Abre `path` en esa fuente sin frenar al que llamó: queda en pausa al
        principio, o sonando si es la fuente visible y la List está en Play."""
        listed.loads[slot] += 1
        listed.loaded[slot], listed.ready[slot] = path, False
        threading.Thread(target=self._finish_load, args=(listed, slot, listed.loads[slot], path), daemon=True).start()

    def _finish_load(self, listed: ListInput, slot: int, generation: int, path: str) -> None:
        source = listed.sources[slot]
        try:
            # OBS no reabre un archivo igual al que ya tenía (y RESTART sobre una
            # fuente en pausa queda congelado): se lo nombra con la otra barra.
            current = self.obs.call("GetInputSettings", {"inputName": source})["inputSettings"].get("local_file")
            target = path
            if current == path:
                target = path.replace("\\", "/") if "\\" in path else path.replace("/", "\\")
            self.obs.call("SetInputSettings", {"inputName": source, "inputSettings": {"local_file": target}})
            self._wait_open(source, timeout=10.0)
            with self.lock:
                if listed.loads[slot] != generation:
                    return
                play = listed.playing and slot == listed.active
            if play:
                self.obs.call("SetMediaInputCursor", {"inputName": source, "mediaCursor": 0})
            else:
                self._pause_at_start(source)
            with self.lock:
                if listed.loads[slot] == generation:
                    listed.ready[slot] = True
                    # Si mientras abría le dieron Play, arranca ahora.
                    if listed.playing and slot == listed.active and not play:
                        self.obs.call("TriggerMediaInputAction", {"inputName": source, "mediaAction": MEDIA_ACTIONS["play"]})
        except ObsError as exc:
            print(f"[OBS] List {path}: {exc}", flush=True)

    def tick_lists(self) -> None:
        """Avanza las Lists que están en Play al terminar cada archivo, como vMix."""
        with self.lock:
            for listed in list(self.lists.values()):
                if not listed.playing or not listed.ready[listed.active] \
                        or time.monotonic() - listed.switched < LIST_SWITCH_GRACE:
                    continue
                status = self.obs.call("GetMediaInputStatus", {"inputName": listed.sources[listed.active]})
                cursor, duration = status.get("mediaCursor") or 0, status.get("mediaDuration") or 0
                ended = status.get("mediaState") == "OBS_MEDIA_STATE_ENDED" or (
                    status.get("mediaState") == "OBS_MEDIA_STATE_PLAYING" and duration > 0
                    and cursor >= duration - LIST_ADVANCE_MS)
                if not ended:
                    continue
                index = listed.next_index()
                if index:
                    self.list_select(listed, index)
                    self.refresh()
                elif status.get("mediaState") == "OBS_MEDIA_STATE_ENDED":
                    listed.playing = False

    # --- Capas de un input (SetMultiViewOverlay: fondo de la música) ---

    def set_layer(self, scene: str, value: str) -> None:
        number_text, _, ref = value.partition(",")
        number = int(number_text or 1)
        layer_scene = self.require(ref)
        layers = self.layers.setdefault(scene, {})
        self._remove_layer(scene, number)
        item_id = self.obs.call("CreateSceneItem", {"sceneUuid": scene, "sourceUuid": layer_scene})["sceneItemId"]
        layers[number] = (layer_scene, item_id)
        # Las capas quedan arriba del archivo y debajo de los overlays anidados.
        items = self.obs.call("GetSceneItemList", {"sceneUuid": scene})["sceneItems"]
        nested = next((i for i in items if i.get("sourceUuid") == self.overlay_uuid), None)
        if nested:
            self.obs.call("SetSceneItemIndex", {"sceneUuid": scene, "sceneItemId": nested["sceneItemId"],
                                                "sceneItemIndex": len(items) - 1})
        self.items.pop(scene, None)

    def toggle_layer(self, scene: str, value: str | None, enabled: bool) -> None:
        layer = self.layers.get(scene, {}).get(int(value or 1))
        if layer is None:
            raise ValueError(f"La capa {value} no está asignada")
        self.obs.call("SetSceneItemEnabled", {"sceneUuid": scene, "sceneItemId": layer[1], "sceneItemEnabled": enabled})

    def _remove_layer(self, scene: str, number: int) -> None:
        layer = self.layers.get(scene, {}).pop(number, None)
        if layer:
            try:
                self.obs.call("RemoveSceneItem", {"sceneUuid": scene, "sceneItemId": layer[1]})
            except ObsError:
                pass

    def remove_input(self, scene: str) -> None:
        if scene in (self.program, self.on_air()):
            raise ValueError("No se puede borrar el input que está al aire")
        for number, (overlay_scene, item_id) in list(self.overlays.items()):
            if overlay_scene == scene:
                self._overlay_off(number)
        for host, layers in self.layers.items():
            for number, (layer_scene, _) in list(layers.items()):
                if layer_scene == scene:
                    self._remove_layer(host, number)
        for number in list(self.layers.get(scene, {})):
            self._remove_layer(scene, number)
        owned = self.owned.get(scene) or []
        if len(owned) == 1 and scene not in self.lists and owned[0].endswith(" (fuente)") \
                and self.obs.call("GetInputSettings", {"inputName": owned[0]}).get("inputKind") == "ffmpeg_source":
            self._recycle(scene)
            self.layout.pop(scene, None)
            self.loading.discard(scene)
            return self.refresh()
        for source in self.owned.pop(scene, []):
            try:
                # Si OBS retiene la fuente después de borrarla, al menos no queda con el archivo abierto.
                if source.endswith(" (fuente)") or source.endswith(LIST_SLOTS):
                    kind = self.obs.call("GetInputSettings", {"inputName": source}).get("inputKind")
                    if kind in MEDIA_KINDS:
                        self.obs.call("SetInputSettings", {"inputName": source, "inputSettings": {"local_file": ""}})
                self.obs.call("RemoveInput", {"inputName": source})
            except ObsError:
                pass
        self.obs.call("RemoveScene", {"sceneUuid": scene})
        listed = self.lists.pop(scene, None)
        if listed:
            listed.playing = False
            listed.loads = [n + 1 for n in listed.loads]
        self.layers.pop(scene, None)
        self.keys.pop(scene, None)
        self.layout.pop(scene, None)
        self.loading.discard(scene)
        self.refresh()

    def media_function(self, lower: str, scene: str, value: str | None) -> None:
        source = self.media_input(scene)
        if not source:
            return  # Escena sin archivo (cámara, NDI...): como en vMix, no hace nada.
        if lower == "setposition":
            self.obs.call("SetMediaInputCursor", {"inputName": source, "mediaCursor": max(0, int(float(value or 0)))})
        elif lower in ("loopon", "loopoff", "loop"):
            looping = lower == "loopon"
            if lower == "loop":
                current = self.obs.call("GetInputSettings", {"inputName": source})["inputSettings"]
                looping = not current.get("looping")
            self.obs.call("SetInputSettings", {"inputName": source, "inputSettings": {"looping": looping}})
        elif lower == "restart":
            # RESTART de OBS sobre un archivo en pausa lo deja congelado: se vuelve a 0 y Play.
            try:
                self.obs.call("SetMediaInputCursor", {"inputName": source, "mediaCursor": 0})
                self.obs.call("TriggerMediaInputAction", {"inputName": source, "mediaAction": MEDIA_ACTIONS["play"]})
            except ObsError:
                self.obs.call("TriggerMediaInputAction", {"inputName": source, "mediaAction": MEDIA_ACTIONS["restart"]})
        else:
            if lower == "playpause":
                state = (self.media.get(scene) or {}).get("mediaState")
                lower = "pause" if state == "OBS_MEDIA_STATE_PLAYING" else "play"
            self.obs.call("TriggerMediaInputAction", {"inputName": source, "mediaAction": MEDIA_ACTIONS[lower]})
        self.refresh()

    # --- Volumen (SetVolume / SetVolumeFade de vMix: 0-100) ---

    def fade_volume(self, source: str, volume: float, ms: int) -> None:
        """Lleva el volumen de la fuente a `volume` (0-100) en `ms`; una orden nueva corta la anterior."""
        self.volume_fades[source] = generation = self.volume_fades.get(source, 0) + 1
        target = volume_mul(volume)
        if ms <= 0:
            self.obs.call("SetInputVolume", {"inputName": source, "inputVolumeMul": target})
            return
        start = float(self.obs.call("GetInputVolume", {"inputName": source}).get("inputVolumeMul", 1.0))

        def run():
            steps = max(1, int(ms / 50))
            try:
                for step in range(1, steps + 1):
                    if self.volume_fades.get(source) != generation:
                        return
                    self.obs.call("SetInputVolume", {"inputName": source,
                                                     "inputVolumeMul": start + (target - start) * step / steps})
                    time.sleep(ms / 1000 / steps)
            except ObsError as exc:
                print(f"[OBS] volumen {source}: {exc}", flush=True)

        threading.Thread(target=run, daemon=True).start()

    # --- Switch: fade to black y T-bar ---

    def fade_to_black(self, duration: str | None = None) -> None:
        """Alterna el negro de FTB, fundiendo su transparencia (queda arriba de los overlays)."""
        ms = max(0, int(float(duration or FTB_MS)))
        start = 1.0 if self.ftb else 0.0
        self.ftb = not self.ftb
        end = 1.0 if self.ftb else 0.0
        self.ftb_animation += 1
        generation = self.ftb_animation

        def run():
            steps = max(1, int(ms / 1000 / LBAR_FRAME_SECONDS))
            try:
                for step in range(1, steps + 1):
                    if self.ftb_animation != generation:
                        return
                    alpha = round(255 * (start + (end - start) * step / steps))
                    self.obs.call("SetInputSettings", {"inputName": FTB_SOURCE, "inputSettings": {"color": alpha << 24}})
                    if step < steps:
                        time.sleep(LBAR_FRAME_SECONDS)
            except ObsError as exc:
                print(f"[OBS] FTB: {exc}", flush=True)

        threading.Thread(target=run, daemon=True).start()

    def set_fader(self, value: int) -> None:
        """T-bar (0..255). Con el modo estudio de OBS mueve su T-bar; sin él, al llegar
        al final pasa Preview al aire con fundido, como si se soltara la palanca."""
        value = max(0, min(255, value))
        if self.studio:
            self.obs.call("SetTBarPosition", {"position": value / 255, "release": value in (0, 255)})
            return self.refresh()
        if value == 0:
            self.tbar_done = False
        elif value >= 250 and not self.tbar_done:
            self.tbar_done = True
            previous = self.on_air()
            if self.preview and self.preview != previous:
                self.transition("fade", self.preview, "300")
                self.preview = previous

    def find_transition(self, kind: str, stinger: int = 0) -> dict | None:
        matches = sorted((t for t in self.transitions if t.get("transitionKind") == kind),
                         key=lambda t: t["transitionName"].lower())
        if stinger:
            return matches[stinger - 1] if len(matches) >= stinger else None
        return matches[0] if matches else None

    def transition(self, lower: str, scene: str, duration: str | None) -> None:
        if self.lbar and self.program == self.lbar["scene"]:
            # Con la L puesta el cambio se hace adentro de la L (al corte).
            return self.lbar_swap(scene)
        self.transitions = self.obs.call("GetSceneTransitionList")["transitions"]
        kind = direction = None
        if lower.startswith("stinger"):
            suffix = lower[len("stinger"):]
            chosen = self.find_transition("obs_stinger_transition", int(suffix) if suffix.isdigit() else 1)
        else:
            kind, direction = TRANSITIONS[lower]
            chosen = self.find_transition(kind)
        chosen = chosen or self.find_transition("fade_transition") or self.find_transition("cut_transition")
        if chosen is None:
            raise ObsError("OBS no tiene transiciones")
        self.obs.call("SetCurrentSceneTransition", {"transitionName": chosen["transitionName"]})
        if duration and not chosen.get("transitionFixed") and chosen.get("transitionKind") != "obs_stinger_transition":
            self.obs.call("SetCurrentSceneTransitionDuration", {"transitionDuration": max(50, min(20000, int(float(duration))))})
        if direction and chosen.get("transitionKind") == kind:
            # La dirección es sólo para el swipe/slide pedido (un Fade de reemplazo no la acepta);
            # si OBS no la toma, el cambio de escena se hace igual.
            try:
                self.obs.call("SetCurrentSceneTransitionSettings", {"transitionSettings": {"direction": direction}})
            except ObsError as exc:
                print(f"[OBS] {chosen['transitionName']}: {exc}", flush=True)
        self.nest_overlays(scene)
        self.obs.call("SetCurrentProgramScene", {"sceneUuid": scene})
        self.program = scene
        self.refresh()

    # --- Overlays ---

    def nest_overlays(self, scene: str) -> None:
        """Deja la escena de overlays arriba de todo en la escena que sale al aire."""
        if not self.overlay_uuid or scene == self.overlay_uuid:
            return
        items = self.obs.call("GetSceneItemList", {"sceneUuid": scene})["sceneItems"]
        item = next((i for i in items if i.get("sourceUuid") == self.overlay_uuid), None)
        if item is None:
            item_id = self.obs.call("CreateSceneItem", {"sceneUuid": scene, "sourceUuid": self.overlay_uuid})["sceneItemId"]
            top = len(items)
        else:
            item_id, top = item["sceneItemId"], len(items) - 1
            if item["sceneItemIndex"] == top:
                return
        self.obs.call("SetSceneItemIndex", {"sceneUuid": scene, "sceneItemId": item_id, "sceneItemIndex": top})
        self.items.pop(scene, None)

    def overlay(self, rest: str, target: str | None) -> None:
        self._overlay(rest, target)
        self.refresh()  # el estado (y el vúmetro) ya muestran el cambio

    def _overlay(self, rest: str, target: str | None) -> None:
        number_text = "".join(itertools.takewhile(str.isdigit, rest))
        action = rest[len(number_text):] or "toggle"
        number = int(number_text or 1)
        if number not in OVERLAY_SLOTS:
            raise ValueError(f"Overlay inexistente: {number}")
        if action in ("off", "out"):
            return self._overlay_off(number)
        scene = self.require(target)
        current = self.overlays.get(number)
        if action in ("", "toggle") and current and current[0] == scene:
            return self._overlay_off(number)
        if action not in ("", "toggle", "in", "zoom"):
            raise ValueError(f"Función de overlay no soportada: OverlayInput{rest}")
        if current and current[0] == scene:
            return
        if current:
            self._overlay_off(number)
        mirror = self._fill_mirror(number, scene)
        item_id = self.obs.call("CreateSceneItem", {"sceneUuid": self.overlay_uuid, "sourceUuid": mirror})["sceneItemId"]
        self.overlays[number] = (scene, item_id)
        self._order_overlays()
        self._ftb_on_top()

    def _mirror_scene(self, number: int) -> str:
        name = f"{MIRROR_PREFIX}{number}"
        found = next((s["sceneUuid"] for s in self.obs.call("GetSceneList")["scenes"] if s["sceneName"] == name), None)
        return found or self.obs.call("CreateScene", {"sceneName": name})["sceneUuid"]

    def _fill_mirror(self, number: int, scene: str) -> str:
        """Arma el espejo del overlay con las fuentes de la escena del input, en el mismo lugar."""
        mirror = self._mirror_scene(number)
        for item in self.obs.call("GetSceneItemList", {"sceneUuid": mirror})["sceneItems"]:
            self.obs.call("RemoveSceneItem", {"sceneUuid": mirror, "sceneItemId": item["sceneItemId"]})
        mapping = {}
        for item in sorted(self.obs.call("GetSceneItemList", {"sceneUuid": scene})["sceneItems"], key=lambda i: i["sceneItemIndex"]):
            if item.get("inputKind") is None:
                continue   # escenas anidadas (los overlays, otras escenas): no, sería una escena dentro de sí misma
            copy = self.obs.call("CreateSceneItem", {"sceneUuid": mirror, "sourceUuid": item["sourceUuid"],
                                                     "sceneItemEnabled": item.get("sceneItemEnabled", True)})["sceneItemId"]
            transform = self.obs.call("GetSceneItemTransform", {"sceneUuid": scene, "sceneItemId": item["sceneItemId"]})
            self._set_transform(mirror, copy, transform.get("sceneItemTransform") or {})
            mapping[item["sceneItemId"]] = copy
        self.mirrors[number] = {"scene": mirror, "source": scene, "items": mapping}
        return mirror

    def _set_transform(self, scene: str, item_id: int, transform: dict[str, Any]) -> None:
        clean = {key: transform[key] for key in TRANSFORM_KEYS if transform.get(key) is not None}
        if clean.get("boundsType") == "OBS_BOUNDS_NONE":
            clean.pop("boundsWidth", None); clean.pop("boundsHeight", None)   # OBS no acepta bounds en 0 sin tipo
        if clean:
            self.obs.call("SetSceneItemTransform", {"sceneUuid": scene, "sceneItemId": item_id, "sceneItemTransform": clean})

    def _mirror_follow(self, scene: str, item_id: int, transform: dict[str, Any] | None = None,
                       enabled: bool | None = None) -> None:
        """Lo que cambia en un input (tamaño, posición, qué fuente se ve) también cambia en sus espejos."""
        for mirror in self.mirrors.values():
            copy = mirror["items"].get(item_id) if mirror["source"] == scene else None
            if copy is None:
                continue
            if transform is not None:
                self._set_transform(mirror["scene"], copy, transform)
            if enabled is not None:
                self.obs.call("SetSceneItemEnabled", {"sceneUuid": mirror["scene"], "sceneItemId": copy, "sceneItemEnabled": enabled})

    def _overlay_off(self, number: int) -> None:
        current = self.overlays.pop(number, None)
        mirror = self.mirrors.pop(number, None)
        if current:
            try:
                self.obs.call("RemoveSceneItem", {"sceneUuid": self.overlay_uuid, "sceneItemId": current[1]})
            except ObsError:
                pass
        if mirror:   # el espejo queda vacío, listo para el próximo
            for copy in mirror["items"].values():
                try:
                    self.obs.call("RemoveSceneItem", {"sceneUuid": mirror["scene"], "sceneItemId": copy})
                except ObsError:
                    pass

    def _order_overlays(self) -> None:
        """Overlay 1 abajo, 8 arriba."""
        for index, number in enumerate(sorted(self.overlays)):
            self.obs.call("SetSceneItemIndex", {"sceneUuid": self.overlay_uuid,
                                                "sceneItemId": self.overlays[number][1], "sceneItemIndex": index})

    # --- Títulos (SetText) ---

    def set_text(self, scene: str, selected: str, value: str) -> None:
        """Campo de un título de vMix ("Headline.Text") = fuente de texto de OBS
        llamada "Headline" en esa escena. Sin SelectedName, la primera de texto."""
        items = self.obs.call("GetSceneItemList", {"sceneUuid": scene})["sceneItems"]
        texts = [i for i in items if i.get("inputKind") in TEXT_KINDS]
        wanted = selected.strip().casefold()
        base = wanted[:-len(".text")] if wanted.endswith(".text") else wanted
        if not wanted:
            found = texts[0] if texts else None
        else:
            found = next((i for i in texts if i["sourceName"].casefold() in (wanted, base)), None) or next(
                (i for i in texts if i["sourceName"].casefold().endswith((" " + base, "." + base, "_" + base, "-" + base))), None)
        if found is None:
            raise ValueError(f"SetText: no hay una fuente de texto \"{selected or '(cualquiera)'}\" en {self.scenes.get(scene, scene)}")
        self.obs.call("SetInputSettings", {"inputName": found["sourceName"], "inputSettings": {"text": value}})

    # --- Publicidad en L (LBarIn / LBarOut) ---

    def _lbar_scene(self) -> str:
        """Escena de la L, con sus dos fuentes de publicidad (video e imagen); la crea si falta."""
        scenes = self.obs.call("GetSceneList")["scenes"]
        found = next((s["sceneUuid"] for s in scenes if s["sceneName"] == LBAR_SCENE), None)
        if found is None:
            found = self.obs.call("CreateScene", {"sceneName": LBAR_SCENE})["sceneUuid"]
        items = self.obs.call("GetSceneItemList", {"sceneUuid": found})["sceneItems"]
        names = {i["sourceName"] for i in items}
        w, h = self.canvas
        for source, kind, settings in (
                (LBAR_VIDEO, "ffmpeg_source", {"local_file": "", "is_local_file": True, "looping": True,
                                               "restart_on_activate": True, "close_when_inactive": True}),
                (LBAR_IMAGE, "image_source", {"file": ""})):
            if source in names:
                continue
            created = self.obs.call("CreateInput", {"sceneUuid": found, "inputName": source, "inputKind": kind,
                                                    "inputSettings": settings, "sceneItemEnabled": False})
            self.obs.call("SetSceneItemTransform", {"sceneUuid": found, "sceneItemId": created["sceneItemId"],
                                                    "sceneItemTransform": {"boundsType": "OBS_BOUNDS_SCALE_OUTER",
                                                                           "boundsAlignment": 0, "alignment": 5,
                                                                           "boundsWidth": w, "boundsHeight": h,
                                                                           "positionX": 0, "positionY": 0}})
            if kind == "ffmpeg_source":
                # La publicidad va muda: el audio sigue siendo el del programa.
                self.obs.call("SetInputMute", {"inputName": source, "inputMuted": True})
        return found

    def _recover_lbar(self) -> None:
        """Si el puente se reinició con la L al aire, la retoma (para poder sacarla)."""
        if self.program in self.scenes or not self.program:
            return
        names = {s["sceneUuid"]: s["sceneName"] for s in self.obs.call("GetSceneList")["scenes"]}
        if names.get(self.program) != LBAR_SCENE:
            return
        for item in self.obs.call("GetSceneItemList", {"sceneUuid": self.program})["sceneItems"]:
            if item["sourceName"] in (LBAR_VIDEO, LBAR_IMAGE, FTB_SOURCE) or item.get("sourceUuid") == self.overlay_uuid:
                continue
            transform = item.get("sceneItemTransform") or {}
            corner = ("t" if transform.get("positionY") else "b") + ("l" if transform.get("positionX") else "r")
            self.lbar = {"scene": self.program, "program": item["sourceUuid"], "item": item["sceneItemId"],
                         "position": corner, "size": float(transform.get("scaleX") or 1.0)}
            return

    def _lbar_frame(self, position: str, size: float) -> tuple[float, float, float]:
        """(escala, x, y) del programa: achicado hacia la esquina opuesta a la L."""
        w, h = self.canvas
        x = w * (1 - size) if position in ("bl", "tl") else 0.0
        y = h * (1 - size) if position in ("tr", "tl") else 0.0
        return size, x, y

    def _lbar_set(self, scene: str, item_id: int, frame: tuple[float, float, float]) -> None:
        scale, x, y = frame
        self.obs.call("SetSceneItemTransform", {"sceneUuid": scene, "sceneItemId": item_id, "sceneItemTransform": {
            "boundsType": "OBS_BOUNDS_NONE", "alignment": 5, "scaleX": scale, "scaleY": scale,
            "positionX": x, "positionY": y}})

    def _lbar_animate(self, frame_from, frame_to, ms: int, then=None) -> None:
        """Mueve el programa de un cuadro a otro en `ms` (en un hilo); `then` corre al final, con el lock."""
        self.lbar_animation += 1
        generation, lbar = self.lbar_animation, dict(self.lbar or {})

        def run():
            # Cada cuadro sale del reloj: si OBS tarda en contestar se saltea uno en vez de estirar la animación.
            # Antes cada paso esperaba 1/30 s además de lo que tardaba OBS, y la L iba a tirones y más lenta.
            begin = time.monotonic()
            try:
                while True:
                    if self.lbar_animation != generation:
                        return
                    tick = time.monotonic()
                    t = 1.0 if ms <= 0 else min(1.0, (tick - begin) * 1000 / ms)
                    eased = t * t * (3 - 2 * t)  # entra y sale suave
                    frame = tuple(a + (b - a) * eased for a, b in zip(frame_from, frame_to))
                    self._lbar_set(lbar["scene"], lbar["item"], frame)
                    if t >= 1.0:
                        break
                    time.sleep(max(0.0, tick + LBAR_FRAME_SECONDS - time.monotonic()))
                if then is not None:
                    with self.lock:
                        if self.lbar_animation == generation:
                            then()
            except ObsError as exc:
                print(f"[OBS] L: {exc}", flush=True)

        threading.Thread(target=run, daemon=True).start()

    def _lbar_source(self, scene: str, value: str) -> None:
        """Pone la publicidad en la fuente que corresponde (imagen o video) y oculta la otra."""
        is_image = Path(value.split("?", 1)[0]).suffix.lower() in LBAR_IMAGE_EXT
        if is_image:
            self.obs.call("SetInputSettings", {"inputName": LBAR_IMAGE, "inputSettings": {"file": value}})
        elif "://" in value:
            self.obs.call("SetInputSettings", {"inputName": LBAR_VIDEO, "inputSettings": {"is_local_file": False, "input": value}})
        else:
            self.obs.call("SetInputSettings", {"inputName": LBAR_VIDEO, "inputSettings": {"is_local_file": True, "local_file": value}})
        for source, show in ((LBAR_IMAGE, is_image), (LBAR_VIDEO, not is_image)):
            item_id = self.obs.call("GetSceneItemId", {"sceneUuid": scene, "sourceName": source})["sceneItemId"]
            self.obs.call("SetSceneItemEnabled", {"sceneUuid": scene, "sceneItemId": item_id, "sceneItemEnabled": show})

    def _lbar_nest(self, scene: str, program: str, frame: tuple[float, float, float]) -> int:
        """Anida el programa en la L con sus overlays adentro: logo, clima y banner se achican con él."""
        self.nest_overlays(program)
        item_id = self.obs.call("CreateSceneItem", {"sceneUuid": scene, "sourceUuid": program})["sceneItemId"]
        self._lbar_set(scene, item_id, frame)
        # Arriba de la publicidad y debajo del negro del FTB.
        self.obs.call("SetSceneItemIndex", {"sceneUuid": scene, "sceneItemId": item_id, "sceneItemIndex": 2})
        return item_id

    def lbar_in(self, params: dict[str, str]) -> None:
        value = (params.get("value") or "").strip()
        if not value:
            raise ValueError("LBarIn: falta el archivo de la publicidad (Value)")
        position = (params.get("position") or "br").strip().lower()
        if position not in ("br", "bl", "tr", "tl"):
            position = "br"
        size = max(0.4, min(0.95, float(params.get("size") or 75) / 100))
        ms = max(0, int(float(params.get("duration") or 800)))
        target = self._lbar_frame(position, size)
        if self.lbar and self.program == self.lbar["scene"]:
            # Ya está puesta: cambia la publicidad y, si hace falta, la esquina o el tamaño.
            self._lbar_source(self.lbar["scene"], value)
            current = self._lbar_frame(self.lbar["position"], self.lbar["size"])
            self.lbar.update(position=position, size=size)
            return self._lbar_animate(current, target, ms)
        program = self.program
        if not program:
            raise ValueError("LBarIn: no hay nada al aire")
        scene = self._lbar_scene()
        self._lbar_source(scene, value)
        full = (1.0, 0.0, 0.0)
        for item in self.obs.call("GetSceneItemList", {"sceneUuid": scene})["sceneItems"]:
            if item["sourceName"] not in (LBAR_VIDEO, LBAR_IMAGE):
                self.obs.call("RemoveSceneItem", {"sceneUuid": scene, "sceneItemId": item["sceneItemId"]})
        item_id = self._lbar_nest(scene, program, full)
        # El negro del FTB, aparte y a pantalla completa: un fade to black tapa también la publicidad.
        self.obs.call("CreateSceneItem", {"sceneUuid": scene, "sourceName": FTB_SOURCE})
        # Al principio la L se ve igual que el programa: el corte no se nota y después se achica.
        cut = self.find_transition("cut_transition") or next(
            (t for t in self.obs.call("GetSceneTransitionList")["transitions"] if t.get("transitionKind") == "cut_transition"), None)
        if cut:
            self.obs.call("SetCurrentSceneTransition", {"transitionName": cut["transitionName"]})
        self.obs.call("SetCurrentProgramScene", {"sceneUuid": scene})
        self.program = scene
        self.lbar = {"scene": scene, "program": program, "item": item_id, "position": position, "size": size}
        self._lbar_animate(full, target, ms)

    def lbar_out(self, duration: str | None = None) -> None:
        if not self.lbar:
            return
        lbar = self.lbar
        if self.program != lbar["scene"]:
            # Alguien sacó la L del aire desde OBS: sólo se desarma.
            self.lbar = None
            self.lbar_animation += 1
            self.obs.call("RemoveSceneItem", {"sceneUuid": lbar["scene"], "sceneItemId": lbar["item"]})
            return
        ms = max(0, int(float(duration or 800)))
        current = self._lbar_frame(lbar["position"], lbar["size"])

        def back_to_program():
            program = lbar["program"]
            self.nest_overlays(program)
            cut = next((t for t in self.obs.call("GetSceneTransitionList")["transitions"]
                        if t.get("transitionKind") == "cut_transition"), None)
            if cut:
                self.obs.call("SetCurrentSceneTransition", {"transitionName": cut["transitionName"]})
            self.obs.call("SetCurrentProgramScene", {"sceneUuid": program})
            self.program = program
            self.lbar = None
            self.obs.call("RemoveSceneItem", {"sceneUuid": lbar["scene"], "sceneItemId": lbar["item"]})
            self.obs.call("SetInputSettings", {"inputName": LBAR_VIDEO, "inputSettings": {"local_file": ""}})
            self.refresh()

        self._lbar_animate(current, (1.0, 0.0, 0.0), ms, then=back_to_program)

    def lbar_swap(self, scene: str) -> None:
        """Playout cambió de programa con la L puesta: el nuevo entra en el lugar del anterior."""
        lbar = self.lbar
        frame = self._lbar_frame(lbar["position"], lbar["size"])
        old = lbar["item"]
        lbar["item"] = self._lbar_nest(lbar["scene"], scene, frame)
        self.obs.call("RemoveSceneItem", {"sceneUuid": lbar["scene"], "sceneItemId": old})
        lbar["program"] = scene
        self.refresh()

    # --- Tamaño y posición (SetZoom / SetPanX / SetPanY) ---

    def set_zoom_pan(self, scene: str, value: str | None) -> None:
        try:
            zoom, pan_x, pan_y = (float(v) for v in str(value or "").split(","))
        except ValueError:
            raise ValueError("SetZoomPan: Value tiene que ser zoom,panx,pany") from None
        self.layout[scene] = [zoom, pan_x, pan_y]
        self._apply_scene_layout(scene)

    def set_layout(self, scene: str, lower: str, value: str | None) -> None:
        layout = self.layout.setdefault(scene, [1.0, 0.0, 0.0])
        layout[("setzoom", "setpanx", "setpany").index(lower)] = float(value or 0)
        self._apply_scene_layout(scene)

    def _apply_scene_layout(self, scene: str) -> None:
        listed = self.list_for(scene)
        if listed:
            for item_id in listed.item_ids:
                self.apply_layout(scene, item_id)
            return
        item = self.main_item(scene)
        if item is None:
            self.refresh()
            item = self.main_item(scene)
        if item is not None:
            self.apply_layout(scene, item["sceneItemId"])

    def apply_layout(self, scene: str, item_id: int) -> None:
        """Como vMix: zoom 1 = ocupa la pantalla; pan ±2 = fuera de pantalla."""
        zoom, pan_x, pan_y = self.layout.get(scene, [1.0, 0.0, 0.0])
        w, h = self.canvas
        transform = {
            "boundsType": "OBS_BOUNDS_SCALE_INNER", "boundsAlignment": 0, "alignment": 0,
            "boundsWidth": max(1.0, w * zoom), "boundsHeight": max(1.0, h * zoom),
            "positionX": w / 2 + pan_x * w / 2, "positionY": h / 2 - pan_y * h / 2,
        }
        self.obs.call("SetSceneItemTransform", {"sceneUuid": scene, "sceneItemId": item_id, "sceneItemTransform": transform})
        self._mirror_follow(scene, item_id, transform=transform)


class ApiHandler(BaseHTTPRequestHandler):
    bridge: ObsBridge

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - firma de la clase base
        pass

    def do_GET(self) -> None:
        self.handle_api(urllib.parse.urlsplit(self.path).query)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode("utf-8", errors="replace") if length else ""
        query = urllib.parse.urlsplit(self.path).query
        self.handle_api("&".join(q for q in (query, body) if q))

    def handle_api(self, query: str) -> None:
        if not urllib.parse.urlsplit(self.path).path.lower().rstrip("/").endswith("/api"):
            return self.reply(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")
        params = {k.lower(): v[-1] for k, v in urllib.parse.parse_qs(query, keep_blank_values=True).items()}
        bridge = self.bridge
        # La reconexión la hace refresh_loop: acá no se espera a OBS.
        if not bridge.obs.connected:
            return self.reply(HTTPStatus.SERVICE_UNAVAILABLE, "Sin conexión con OBS".encode(), "text/plain; charset=utf-8")
        function = params.pop("function", "")
        try:
            if not function:
                return self.reply(HTTPStatus.OK, bridge.state_xml(), "text/xml; charset=utf-8")
            bridge.function(function, params)
        except ValueError as exc:
            return self.reply(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc).encode(), "text/plain; charset=utf-8")
        except ObsError as exc:
            print(f"[OBS] {function}: {exc}", flush=True)
            return self.reply(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc).encode(), "text/plain; charset=utf-8")
        self.reply(HTTPStatus.OK, b"Function completed successfully.", "text/plain")

    def reply(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def refresh_loop(bridge: ObsBridge, stop: threading.Event) -> None:
    """Mantiene el estado al día y reconecta si OBS se cierra y vuelve."""
    was_connected = None
    while not stop.is_set():
        connected = bridge.ensure_connected()
        if connected:
            try:
                bridge.refresh()
            except ObsError:
                connected = False
        if connected != was_connected:
            print("OBS conectado." if connected else f"Esperando OBS en {bridge.obs.url}...", flush=True)
            was_connected = connected
        stop.wait(REFRESH_SECONDS if connected else 2.0)


def list_loop(bridge: ObsBridge, stop: threading.Event) -> None:
    while not stop.is_set():
        if bridge.obs.connected:
            try:
                bridge.tick_lists()
            except ObsError:
                pass
        stop.wait(LIST_TICK_SECONDS)


def suite_listen() -> tuple[str, int]:
    """Dónde escuchar según la dirección de vMix de la suite: el mismo puerto; en
    esta PC sola si la suite usa 127.0.0.1, o en la red si la usa por su IP."""
    try:
        url = str(json.loads(SUITE_CONFIG_FILE.read_text(encoding="utf-8-sig")).get("vmix_url") or "").strip()
    except (OSError, ValueError, AttributeError):
        return DEFAULT_LISTEN
    if not url:
        return DEFAULT_LISTEN
    parsed = urllib.parse.urlsplit(url if "://" in url else "http://" + url)
    try:
        port = parsed.port or DEFAULT_LISTEN[1]
    except ValueError:
        return DEFAULT_LISTEN
    return ("127.0.0.1" if (parsed.hostname or "127.0.0.1").lower() in LOCAL_HOSTS else "0.0.0.0"), port


def load_config() -> dict[str, Any]:
    config = dict(DEFAULT_CONFIG)
    try:
        config.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig")))
    except FileNotFoundError:
        try:
            CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
            CONFIG_FILE.write_text(json.dumps(DEFAULT_CONFIG, indent=2), encoding="utf-8")
        except OSError as exc:
            print(f"AVISO: no se pudo crear {CONFIG_FILE}: {exc}", flush=True)
    except (OSError, ValueError) as exc:
        print(f"AVISO: no se pudo leer {CONFIG_FILE}: {exc}", flush=True)
    suite_host, suite_port = suite_listen()
    config.setdefault("listen_host", suite_host)
    config.setdefault("listen_port", suite_port)
    try:
        local = json.loads(OBS_WEBSOCKET_CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        local = {}
    if not isinstance(local, dict):
        local = {}
    # El OBS de esta PC dice en qué puerto atiende (4444, 4455...): vale más que el guardado.
    if str(config.get("obs_host") or "").lower() in LOCAL_HOSTS and local.get("server_port"):
        try:
            config["obs_port"] = int(local["server_port"])
        except (TypeError, ValueError):
            pass
    if not config.get("obs_password") and local.get("auth_required"):
        config["obs_password"] = local.get("server_password") or ""
    return config


class BridgeServer(ThreadingHTTPServer):
    """Puerto exclusivo: en Windows, SO_REUSEADDR (lo que usa HTTPServer) deja abrir
    un puerto ocupado, y quedarían atendiendo dos (vMix o Engine y el puente, o dos puentes)."""

    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class TimestampedLog:
    """Archivo de registro con fecha y hora al comienzo de cada renglón."""

    def __init__(self, stream):
        self.stream = stream
        self.line_start = True

    def write(self, text: str) -> int:
        for part in text.splitlines(keepends=True):
            if self.line_start:
                self.stream.write(time.strftime("[%Y-%m-%d %H:%M:%S] "))
            self.stream.write(part)
            self.line_start = part.endswith("\n")
        self.stream.flush()
        return len(text)

    def flush(self) -> None:
        self.stream.flush()


def open_log():
    """ProgramData\\TopoPro\\OBS\\obs_bridge.log; se empieza de nuevo si pasa de 1 MB."""
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        mode = "w" if LOG_FILE.is_file() and LOG_FILE.stat().st_size > LOG_MAX_BYTES else "a"
        return TimestampedLog(open(LOG_FILE, mode, encoding="utf-8"))
    except OSError:
        return open(os.devnull, "w", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--obs-host")
    parser.add_argument("--obs-port", type=int)
    parser.add_argument("--listen-port", type=int)
    options = parser.parse_args()
    if sys.stdout is None or getattr(sys, "frozen", False):
        # Compilado sin ventana (lo abre Playout en segundo plano): los mensajes van al
        # registro, aunque Windows le haya dado una salida (NUL) que nadie lee.
        sys.stdout = sys.stderr = open_log()
    config = load_config()
    # TopoPro Espejo arranca un puente por cada OBS y le pasa su contraseña por el entorno.
    if os.environ.get("TOPOPRO_OBS_PASSWORD"):
        config["obs_password"] = os.environ["TOPOPRO_OBS_PASSWORD"]
    host = options.obs_host or config["obs_host"]
    port = options.obs_port or int(config["obs_port"])
    listen_port = options.listen_port or int(config["listen_port"])

    # También con --obs-port (Espejo): si OBS no atiende ahí, se prueban los habituales.
    other_ports = OBS_COMMON_PORTS
    bridge = ObsBridge(ObsClient(host, port, str(config.get("obs_password") or ""), other_ports=other_ports))
    ApiHandler.bridge = bridge
    try:
        server = BridgeServer((config["listen_host"], listen_port), ApiHandler)
    except OSError as exc:
        print(f"ERROR: el puerto {listen_port} está ocupado (¿vMix o TopoPro Engine abiertos?): {exc}", file=sys.stderr)
        sys.exit(1)
    stop = threading.Event()
    threading.Thread(target=refresh_loop, args=(bridge, stop), daemon=True).start()
    threading.Thread(target=list_loop, args=(bridge, stop), daemon=True).start()
    bridge.meters = AudioMeters(ObsClient(host, port, str(config.get("obs_password") or ""),
                                          subscriptions=EVENT_INPUTS | EVENT_VOLUME_METERS, other_ports=other_ports))
    threading.Thread(target=bridge.meters.run, args=(stop, bridge.initial_mutes), daemon=True).start()
    print(f"{APP_NAME} {APP_VERSION}: API de vMix en http://{config['listen_host']}:{listen_port}/api/ → OBS {host}:{port}",
          flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()
        bridge.obs.close()


if __name__ == "__main__":
    main()
