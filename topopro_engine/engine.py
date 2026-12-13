"""Motor: entradas, buses de preview/programa, overlays, transiciones y hilo de render."""
from __future__ import annotations

import json
import logging
import math
import queue
import threading
import time
import uuid
from dataclasses import replace
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext, QSurface, QSurfaceFormat, QWindow

from .config import DEFAULT_TRANSITIONS
from .core import SAMPLE_RATE, Draw, MediaDelay, box_layout, peak_db, place
from .html import HtmlProducer, gui_call
from .mixer import MONITOR_SIZE, THUMB_COLUMNS, THUMB_ROWS, THUMB_SIZE, Mixer
from .ndi_input import NDI_PREFIX, NdiProducer
from .outputs import AudioMonitor, FFmpegOutput, NdiOutput, find_ffmpeg, new_snapshot_path, save_png
from .producers import CAPTURE_PREFIX, IMAGE_EXTENSIONS, ColorProducer, FFmpegProducer, ImageProducer, ReconnectingProducer, parse_color
from .realtime import RealtimeThread
from .web import WebProducer

log = logging.getLogger("engine")

OVERLAYS = 8
OVERLAY_FADE_SECONDS = 0.3
MAX_INPUTS = THUMB_COLUMNS * THUMB_ROWS
TITLE_EXTENSIONS = {".html", ".htm"}
KINDS = ("video", "list", "image", "color", "title", "web", "multi")
STINGERS = 4
STINGER_LIMIT_SECONDS = 30.0    # un stinger que no termina se corta solo
EFFECTS = {"fade": "Fundido", "wipe_right": "Barrido →", "wipe_left": "Barrido ←", "wipe_down": "Barrido ↓",
           "wipe_up": "Barrido ↑", "slide_left": "Deslizar ←", "slide_right": "Deslizar →",
           "slide_up": "Deslizar ↑", "slide_down": "Deslizar ↓", "zoom": "Zoom"}
CHROMA_DEFAULT = {"on": False, "color": "#00FF00", "tolerance": 0.15, "soft": 0.10, "spill": 0.6}
# Corrección de color de una entrada: tono en grados (-180..180), saturación (-1 = blanco y negro,
# 0 = original, 1 = el doble) y, por canal R, G, B: ganancia (1 = original), gamma (1 = original) y
# lift (levanta los negros; 0 = original).
CC_DEFAULT = {"hue": 0.0, "saturation": 0.0, "gain": [1.0, 1.0, 1.0], "gamma": [1.0, 1.0, 1.0],
              "lift": [0.0, 0.0, 0.0]}
CC_LIMITS = {"hue": (-180.0, 180.0), "saturation": (-1.0, 1.0), "gain": (0.0, 4.0), "gamma": (0.1, 4.0),
             "lift": (-1.0, 1.0)}
LUMA_709 = (0.2126, 0.7152, 0.0722)
FULL_CROP = (0.0, 0.0, 1.0, 1.0)    # recorte: izquierda, arriba, derecha, abajo (0..1 de la imagen)
MIN_CROP = 0.01                     # lo mínimo que puede quedar visible de cada lado


def _clamp(value, limits):
    return max(limits[0], min(limits[1], float(value)))


def normal_cc(cc):
    """Corrección de color completa y dentro de los límites (lo que falta, de fábrica)."""
    cc = cc if isinstance(cc, dict) else {}
    clean = {}
    for name, default in CC_DEFAULT.items():
        value = cc.get(name, default)
        try:
            if isinstance(default, list):
                if not isinstance(value, (list, tuple)):
                    value = [value] * 3          # un número: los tres canales
                if len(value) != 3:
                    raise ValueError(value)
                clean[name] = [_clamp(v, CC_LIMITS[name]) for v in value]
            else:
                clean[name] = _clamp(value, CC_LIMITS[name])
        except (TypeError, ValueError):
            clean[name] = list(default) if isinstance(default, list) else default    # roto: lo de fábrica
    return clean


def cc_matrix(hue, saturation):
    """Matriz 3x3 (fila por fila) que gira el tono `hue` grados alrededor del eje de los grises y
    después lleva la saturación a 1 + `saturation` respecto de la luminancia BT.709."""
    angle = math.radians(hue)
    cos, sin, third, root = math.cos(angle), math.sin(angle), 1.0 / 3.0, math.sqrt(1.0 / 3.0)
    cross = ((0.0, -root, root), (root, 0.0, -root), (-root, root, 0.0))
    rotate = [[(cos if i == j else 0.0) + sin * cross[i][j] + (1.0 - cos) * third for j in range(3)]
              for i in range(3)]
    scale = 1.0 + saturation
    saturate = [[(scale if i == j else 0.0) - saturation * LUMA_709[j] for j in range(3)] for i in range(3)]
    return [[sum(saturate[i][k] * rotate[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def cc_uniforms(cc):
    """Lo que necesita el shader: ganancia, lift, 1/gamma y la matriz (por columnas, como la pide
    OpenGL), o None si la corrección es la original (el shader se la saltea)."""
    if cc == CC_DEFAULT:
        return None
    matrix = cc_matrix(cc["hue"], cc["saturation"])
    columns = [matrix[i][j] for j in range(3) for i in range(3)]
    return tuple(cc["gain"]) + tuple(cc["lift"]) + tuple(1.0 / g for g in cc["gamma"]) + tuple(columns)


def parse_crop(values):
    """(izquierda, arriba, derecha, abajo) de 0 a 1; ValueError si no deja nada visible."""
    x1, y1, x2, y2 = (max(0.0, min(1.0, float(v))) for v in values)
    if x2 - x1 < MIN_CROP or y2 - y1 < MIN_CROP:
        raise ValueError("el recorte no deja nada visible")
    return (x1, y1, x2, y2)


def crop_join(*crops):
    """Intersección de recortes de la misma imagen; None si no queda nada."""
    x1, y1, x2, y2 = FULL_CROP
    for crop in crops:
        if crop:
            x1, y1, x2, y2 = max(x1, crop[0]), max(y1, crop[1]), min(x2, crop[2]), min(y2, crop[3])
    return (x1, y1, x2, y2) if x2 > x1 and y2 > y1 else None


# Geometría de una capa de composición (SetLayerN... de vMix). La caja es (x, y, ancho, alto) en
# fracción del cuadro; PanX/PanY mueven el centro (2 = un cuadro entero, como el paneo de una
# entrada; positivo = derecha / arriba) y Zoom, Width y Height cambian el tamaño sin mover el centro.
LAYER_FIELDS = ("panx", "pany", "zoom", "width", "height", "crop", "cropx1", "cropy1", "cropx2", "cropy2")


def set_layer_value(layer, field, value, frame_size):
    """Cambia `field` de la capa. Width y Height aceptan píxeles (más de 2) o fracción del cuadro."""
    x, y, w, h = (float(v) for v in layer.get("box", FULL_BOX))
    cx, cy = x + w / 2.0, y + h / 2.0
    if field == "crop":
        layer["crop"] = list(parse_crop(value))
        return
    if field.startswith("crop"):
        crop = list(layer.get("crop") or FULL_CROP)
        crop[{"cropx1": 0, "cropy1": 1, "cropx2": 2, "cropy2": 3}[field]] = float(value)
        layer["crop"] = list(parse_crop(crop))
        return
    value = float(value)
    if field == "panx":
        cx = 0.5 + value / 2.0
    elif field == "pany":
        cy = 0.5 - value / 2.0
    elif field == "zoom":
        if value <= 0.0:
            raise ValueError("el zoom tiene que ser mayor que 0")
        w = h = value
    else:
        size = value / (frame_size[0] if field == "width" else frame_size[1]) if value > 2.0 else value
        if size <= 0.0:
            raise ValueError("el tamaño tiene que ser mayor que 0")
        w, h = (size, h) if field == "width" else (w, size)
    layer["box"] = [cx - w / 2.0, cy - h / 2.0, w, h]
# L de publicidad: el programa se achica hacia una esquina y la publicidad ocupa el resto.
# La clave dice dónde queda la L (la publicidad); el video va a la esquina opuesta.
LBAR_POSITIONS = {"br": "Abajo a la derecha", "bl": "Abajo a la izquierda",
                  "tr": "Arriba a la derecha", "tl": "Arriba a la izquierda"}
LBAR_DEFAULT = {"source": "", "position": "br", "size": 0.75, "ms": 800}
LBAR_SIZE_RANGE = (0.4, 0.95)
FULL_BOX = (0.0, 0.0, 1.0, 1.0)
MAX_DELAY_MS = 2000             # retardo máximo de imagen o de audio de una entrada
MIN_MARK_SECONDS = 0.1          # lo mínimo entre el punto de entrada y el de salida
MIN_RATE, MAX_RATE = 0.1, 4.0   # velocidad de reproducción de un archivo (SetRate)
# Disparadores (como los "Triggers" de vMix): cuándo se ejecuta una función de la API.
TRIGGER_EVENTS = {"completion": "Al terminar", "transition_in": "Al entrar al programa",
                  "transition_out": "Al salir del programa", "overlay_in": "Al entrar como overlay",
                  "overlay_out": "Al salir del overlay", "remaining": "Cuando faltan N segundos",
                  "countdown_completed": "Al terminar la cuenta regresiva"}
MAX_GAIN_DB = 24.0
SELF_INPUT = "@self"            # en un disparador: la misma entrada que lo dispara
# Buses de audio (como en vMix): "M" es el master; A a G son mezclas aparte que una salida puede
# usar en vez del master (un stream sin música, la grabación con otro idioma, los auriculares).
MASTER = "M"
BUSES = "ABCDEFG"
MAX_BUS_VOLUME = 1.5
# Salidas que pueden elegir de qué bus sale su audio (clave de la salida → nombre en pantalla).
AUDIO_OUTPUTS = {"stream": "Stream", "stream2": "Stream 2", "stream3": "Stream 3", "record": "Grabación",
                 "ndi": "NDI®", "audio": "Monitor de audio"}


def parse_bus(text):
    """'A', 'busA', 'Master', 'M'... → "M" o una letra de BUSES; None si no se entiende."""
    word = str(text or "").strip().upper()
    if word.startswith("BUS"):
        word = word[3:]
    if word in ("M", "MASTER"):
        return MASTER
    return word if len(word) == 1 and word in BUSES else None


def parse_buses(text):
    """'MA', 'M,A', ['M', 'B'] → conjunto de buses válidos (los que no existen se ignoran)."""
    words = text if isinstance(text, (list, tuple, set)) else str(text or "").replace(",", " ").split()
    if isinstance(text, str) and len(words) == 1:
        words = list(words[0])              # "MAB" → M, A, B
    return {bus for bus in map(parse_bus, words) if bus is not None}


def buses_text(buses):
    """Conjunto de buses → 'M,A,C' (el master primero, como en el estado de la API)."""
    return ",".join(bus for bus in MASTER + BUSES if bus in buses)


class Bus:
    """Un bus de audio A..G: volumen (1 = original), silencio y si además va al master."""

    def __init__(self, name, volume=1.0, muted=False, send=False):
        self.name = name
        self.volume = max(0.0, min(MAX_BUS_VOLUME, float(volume)))
        self.muted = bool(muted)
        self.send = bool(send)      # "Send to Master" de vMix: el bus también suena en el master
        self.vu = (-60.0, -60.0)
        self._fade = None           # [volumen de partida, destino, ticks hechos, ticks totales]

    def to_config(self):
        return {"volume": self.volume, "muted": self.muted, "send": self.send}


_LBAR_WORDS = {"abajoderecha": "br", "abajoizquierda": "bl", "arribaderecha": "tr", "arribaizquierda": "tl",
               "bottomright": "br", "bottomleft": "bl", "topright": "tr", "topleft": "tl"}


def parse_lbar_position(text):
    """'br', 'Abajo-derecha', 'BottomRight'... → clave de LBAR_POSITIONS (None si no se entiende)."""
    word = "".join(c for c in str(text or "").lower() if c.isalpha())
    return word if word in LBAR_POSITIONS else _LBAR_WORDS.get(word)


def parse_lbar_size(text):
    """Tamaño del video: '75', '75%' o '0.75' → 0.75 (None si no es un número)."""
    try:
        value = float(str(text or "").replace("%", "").replace(",", ".").strip())
    except ValueError:
        return None
    return value / 100.0 if value > 1.0 else value


def lbar_box(position, size):
    """Caja (x, y, ancho, alto) del programa achicado para la L en `position`."""
    size = min(LBAR_SIZE_RANGE[1], max(LBAR_SIZE_RANGE[0], float(size)))
    x = 0.0 if position.endswith("r") else 1.0 - size
    y = 0.0 if position.startswith("b") else 1.0 - size
    return (x, y, size, size)
# Composiciones listas: cajas (x, y, ancho, alto) en fracción del cuadro, de atrás hacia adelante.
LAYOUTS = {
    "Dos lados": [(0.0, 0.0, 0.5, 1.0), (0.5, 0.0, 0.5, 1.0)],
    "Dos lados con margen": [(0.02, 0.25, 0.47, 0.5), (0.51, 0.25, 0.47, 0.5)],
    "PiP abajo a la derecha": [(0.0, 0.0, 1.0, 1.0), (0.68, 0.66, 0.29, 0.29)],
    "PiP abajo a la izquierda": [(0.0, 0.0, 1.0, 1.0), (0.03, 0.66, 0.29, 0.29)],
    "PiP arriba a la derecha": [(0.0, 0.0, 1.0, 1.0), (0.68, 0.05, 0.29, 0.29)],
    "Uno grande y dos chicos": [(0.0, 0.0, 0.667, 1.0), (0.667, 0.0, 0.333, 0.5), (0.667, 0.5, 0.333, 0.5)],
    "Tres columnas": [(0.0, 0.0, 0.3333, 1.0), (0.3333, 0.0, 0.3334, 1.0), (0.6667, 0.0, 0.3333, 1.0)],
    "Cuatro cuadros": [(0.0, 0.0, 0.5, 0.5), (0.5, 0.0, 0.5, 0.5), (0.0, 0.5, 0.5, 0.5), (0.5, 0.5, 0.5, 0.5)],
}


def transition_draws(effect, progress, old, new):
    """Dibujos del saliente y el entrante en el punto `progress` (0..1) de la transición."""
    kind, _, way = effect.partition("_")
    if kind == "fade" or new is None:
        return [old, replace(new, opacity=new.opacity * progress) if new is not None else None]
    p = progress * progress * (3.0 - 2.0 * progress)     # arranca y frena suave
    if kind == "wipe":
        clip = {"right": (0.0, 0.0, p, 1.0), "left": (1.0 - p, 0.0, 1.0, 1.0),
                "down": (0.0, 0.0, 1.0, p), "up": (0.0, 1.0 - p, 1.0, 1.0)}[way]
        return [old, replace(new, clip=clip)]
    if kind == "slide":
        dx, dy = {"left": (-1.0, 0.0), "right": (1.0, 0.0), "up": (0.0, -1.0), "down": (0.0, 1.0)}[way]
        return [place(old, (dx * p, dy * p, 1.0, 1.0)) if old is not None else None,
                place(new, (dx * (p - 1.0), dy * (p - 1.0), 1.0, 1.0))]
    grown = place(new, (0.5 - p / 2.0, 0.5 - p / 2.0, p, p))
    return [old, replace(grown, opacity=new.opacity * min(1.0, p * 2.0))]


def step_fade(owner, attr, value):
    """Avanza un fundido [desde, hasta, ticks hechos, ticks totales] guardado en `owner.attr`."""
    fade = getattr(owner, attr)
    if fade is None:
        return value
    fade[2] += 1
    if fade[2] >= fade[3]:
        setattr(owner, attr, None)
    return fade[0] + (fade[1] - fade[0]) * min(1.0, fade[2] / fade[3])


def parse_clock(text):
    """'01:30:00', '05:00', '90' o '2.5' → segundos."""
    parts = str(text or "").strip().replace(",", ".").split(":")
    if not parts or len(parts) > 3 or not all(p.strip() for p in parts):
        raise ValueError(f"tiempo inválido: {text}")
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + float(part)
    if seconds < 0:
        raise ValueError(f"tiempo inválido: {text}")
    return seconds


def countdown_text(seconds):
    """Lo que muestra la cuenta regresiva: MM:SS, o H:MM:SS desde una hora."""
    whole = math.ceil(max(0.0, seconds) - 1e-6)
    hours, rest = divmod(whole, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60:02d}:{rest % 60:02d}"


def guess_kind(source):
    """Tipo de entrada según la fuente: color, título HTML, imagen o video/stream."""
    text = str(source)
    if text.startswith("#"):
        return "color"
    suffix = Path(text.split("?", 1)[0]).suffix.lower()
    if suffix in TITLE_EXTENSIONS:
        return "title"
    if suffix in IMAGE_EXTENSIONS:
        return "image"
    return "video"


def is_live(source):
    text = str(source)
    return "://" in text and not text.lower().startswith("file://")


def _close_later(producer):
    """Cerrar un productor puede tardar (hilo de decodificación): nunca en el hilo de render."""
    if producer is not None:
        threading.Thread(target=producer.close, daemon=True).start()


class Input:
    """Una entrada del mezclador: conserva su fuente, su posición y su estado."""

    def __init__(self, engine, number, kind, source, title=None, items=None, loop=False, key=None):
        self.engine = engine
        self.number = number
        self.key = key or str(uuid.uuid4())   # identificador estable; la API lo publica como key
        self.zoom, self.pan_x, self.pan_y = 1.0, 0.0, 0.0
        self.kind = kind
        self.source = str(source)
        self.title = title or (Path(self.source).name if kind != "color" else self.source) or kind
        self.items = list(items or [])
        self.index = 0
        self.loop = loop
        self.playing = False
        self.volume = 1.0
        self.muted = False
        self.opacity = 1.0
        self.fill = (0.0, 0.0, 1.0, 1.0)
        self.chroma = dict(CHROMA_DEFAULT)
        self.crop = FULL_CROP           # recorte (izquierda, arriba, derecha, abajo): esconde los bordes
        self.cc = normal_cc(None)       # corrección de color (ver CC_DEFAULT)
        # solo "multi": {"input": key, "box": [x, y, ancho, alto], "cover": bool, "on": bool, "crop": [...]}
        self.layers = []
        self.list_effect = "cut"    # solo "list": paso de un video al siguiente ("cut" o uno de EFFECTS)
        self.list_ms = 1000
        self.video_only = False     # solo "web": el video de la página ocupa todo el cuadro
        self._fade = None           # [productor saliente, su último cuadro, ticks hechos, ticks totales, efecto]
        self._stamp = None
        self.frame = None
        self.audio = None
        self.vu = (-60.0, -60.0)    # pico de su audio ya con volumen y mute (mezclador)
        self.fault = None           # último error propio (no de la fuente): la entrada sigue con su último cuadro
        self._fault_logged = 0.0
        self.auto_play = True       # al salir al aire (programa u overlay) arranca sola
        self.auto_pause = True      # al dejar el aire se pausa
        self.auto_restart = False   # al salir al aire empieza desde el principio
        self.video_delay_ms = 0
        self.audio_delay_ms = 0
        self.triggers = []          # [{"event", "function", "input", "value", "seconds"}] (ver TRIGGER_EVENTS)
        self.gain_db = 0.0          # ganancia antes del volumen (0 a 24 dB, como en vMix)
        self.balance = 0.0          # -1 todo a la izquierda, 1 todo a la derecha
        self.audio_auto = True      # su audio suena solo cuando está al aire; False = suena siempre
        self.buses = {MASTER}       # a qué buses va su audio: "M" (master) y/o A..G
        # Solo archivos de video: puntos de entrada/salida en segundos del archivo (None = el final)
        # y velocidad (1 = normal; fuera de 1, sin sonido).
        self.mark_in, self.mark_out, self.rate = 0.0, None, 1.0
        self._volume_fade = None    # [volumen de partida, destino, ticks hechos, ticks totales]
        self.countdown = None       # cuenta regresiva de un título (ver set_countdown)
        self._delay = MediaDelay()
        self._remaining_fired = set()   # disparadores "faltan N s" ya ejecutados en esta pasada
        self._end_reported = False      # ya se disparó "al terminar" para este final
        self.producer = None
        self.next_producer = None
        self._open()

    def _open(self):
        fmt = self.engine.fmt
        if self.kind == "video" and self.source.startswith(NDI_PREFIX):
            self.producer = NdiProducer(self.source)
        elif self.kind == "video" and is_live(self.source):
            # Stream o cámara: se reconecta sola. A una cámara o capturadora se le pide el formato
            # (tamaño, cuadros y códec) que mejor sirve al canal.
            capture = ((self.engine.ffmpeg, fmt.width, fmt.height, float(fmt.fps))
                       if self.source.startswith(CAPTURE_PREFIX) else None)
            self.producer = ReconnectingProducer(
                self.source, factory=lambda: FFmpegProducer(self.source, live=True, capture=capture))
        elif self.kind == "video":
            self.producer = FFmpegProducer(self.source, loop=self.loop, start=self.mark_in)
            self.producer.set_marks(self.mark_in, self.mark_out)
            self.producer.rate = self.rate
        elif self.kind == "image":
            self.producer = ImageProducer(self.source)
        elif self.kind == "color":
            self.producer = ColorProducer(self.source)
        elif self.kind == "title":
            self.producer = HtmlProducer(self.source, fmt.width, fmt.height, float(fmt.fps))
        elif self.kind == "web":
            self.producer = WebProducer(self.source, fmt.width, fmt.height, float(fmt.fps), self.video_only)
        elif self.kind == "list":
            self._load_item(self.index)

    def set_video_only(self, on):
        self.video_only = bool(on)
        if self.kind == "web" and self.producer is not None:
            self.producer.set_video_only(self.video_only)

    # ---- lista ----
    def _load_item(self, index):
        """Carga el ítem `index` y deja precargado el siguiente para que el paso sea sin corte."""
        self._stop_fade()
        _close_later(self.producer)
        _close_later(self.next_producer)
        self.producer = self.next_producer = None
        if not self.items:
            self.index = 0
            return
        self.index = index % len(self.items)
        self.producer = FFmpegProducer(self.items[self.index])
        self._preload()

    def _next_index(self):
        if self.index + 1 < len(self.items):
            return self.index + 1
        return 0 if self.loop and self.items else None

    def _preload(self):
        _close_later(self.next_producer)
        following = self._next_index()
        self.next_producer = FFmpegProducer(self.items[following]) if following is not None else None

    def _advance(self, keep=False):
        """Pasa al ítem siguiente; con `keep` devuelve el saliente en vez de cerrarlo (transición)."""
        following = self._next_index()
        if following is None:
            self.playing = False
            return False
        outgoing = self.producer
        if not keep:
            _close_later(outgoing)
        self.producer = self.next_producer or FFmpegProducer(self.items[following])
        self.next_producer = None
        self.index = following
        self._preload()
        return outgoing if keep else True

    def _start_fade(self):
        """Arranca la transición al ítem siguiente cuando al actual le queda lo que dura."""
        if self._fade is not None or self.list_effect not in EFFECTS or self._next_index() is None:
            return
        seconds = max(0.04, self.list_ms / 1000.0)
        remaining = self.producer.remaining() if self.producer is not None else None
        if remaining is None or remaining > seconds:
            return
        self._fade_to_next(self.list_effect, min(seconds, remaining))

    def _fade_to_next(self, effect, seconds):
        """Pasa al ítem siguiente con `effect`: el saliente sigue debajo durante `seconds`."""
        old_frame = self.frame
        outgoing = self._advance(keep=True)
        if outgoing:
            total = max(1, round(seconds * float(self.engine.fmt.fps)))
            self._fade = [outgoing, old_frame, 0, total, effect]

    def _stop_fade(self):
        if self._fade is not None:
            _close_later(self._fade[0])
            self._fade = None

    def set_items(self, items):
        current = self.items[self.index] if self.items and self.index < len(self.items) else None
        self.items = list(items)
        if current in self.items and self.producer is not None:
            self.index = self.items.index(current)
            self._preload()
        else:
            self._load_item(0)

    def jump(self, index):
        if self.kind != "list" or not self.items:
            return
        if index % len(self.items) == self.index and self.producer is not None:
            if self.producer.position > 0.1 or self.producer.ended:
                self.producer.seek(0.0)
        else:
            self._load_item(index)

    def next_item(self, effect=None, milliseconds=0):
        """Pasa al ítem siguiente usando el que ya está precargado.

        Con `effect` (uno de EFFECTS) y duración, y la lista corriendo, el paso es una
        transición entre los dos archivos en vez de un corte.
        """
        if self.kind == "list" and self._next_index() is not None:
            playing = self.playing
            self._stop_fade()
            if playing and effect in EFFECTS and milliseconds > 0 and self.producer is not None:
                self._fade_to_next(effect, milliseconds / 1000.0)
            else:
                self._advance()
            self.playing = playing

    def set_zoom_pan(self, zoom=None, pan_x=None, pan_y=None):
        """Zoom y paneo como los usa el Playout: zoom 1 = 100 %, pan de -2 a 2 (2 = un cuadro entero)."""
        self.zoom = self.zoom if zoom is None else max(0.0, zoom)
        self.pan_x = self.pan_x if pan_x is None else pan_x
        self.pan_y = self.pan_y if pan_y is None else pan_y
        self.fill = (0.5 - self.zoom / 2 + self.pan_x / 2, 0.5 - self.zoom / 2 - self.pan_y / 2, self.zoom, self.zoom)

    # ---- transporte ----
    def set_loop(self, loop):
        self.loop = bool(loop)
        if self.kind == "video" and self.producer is not None:
            self.producer.loop = self.loop
        elif self.kind == "list":
            self._preload()

    def restart(self):
        if self.kind == "list":
            self._load_item(0)
        elif self.producer is not None:
            self.producer.seek(self.mark_in)        # el principio es el punto de entrada

    @property
    def can_mark(self):
        """Archivo de video (no en vivo): admite puntos de entrada/salida y velocidad."""
        return self.kind == "video" and isinstance(self.producer, FFmpegProducer) and not self.producer.live

    def set_marks(self, mark_in=None, mark_out=False):
        """Cambia el punto de entrada (None = no lo toca) y el de salida (False = no lo toca,
        None = hasta el final). ValueError si quedan al revés o fuera del archivo."""
        if not self.can_mark:
            raise ValueError("solo un archivo de video tiene puntos de entrada y salida")
        new_in = self.mark_in if mark_in is None else max(0.0, float(mark_in))
        new_out = self.mark_out if mark_out is False else (None if mark_out is None else float(mark_out))
        duration = self.duration
        if duration and new_in >= duration:
            raise ValueError("el punto de entrada está después del final")
        if new_out is not None and new_out - new_in < MIN_MARK_SECONDS:
            raise ValueError("el punto de salida tiene que estar después del de entrada")
        self.mark_in, self.mark_out = new_in, new_out
        self.producer.set_marks(new_in, new_out)

    def set_rate(self, rate):
        if not self.can_mark:
            raise ValueError("solo un archivo de video puede cambiar de velocidad")
        self.rate = max(MIN_RATE, min(MAX_RATE, float(rate)))
        self.producer.rate = self.rate

    def seek(self, seconds):
        if self.producer is not None:
            self.producer.seek(seconds)

    @property
    def has_next(self):
        """Es una lista y tiene un ítem siguiente (botón Siguiente)."""
        return self.kind == "list" and self._next_index() is not None

    @property
    def can_play(self):
        return self.kind in ("video", "list")

    @property
    def position(self):
        return self.producer.position if self.producer is not None else 0.0

    @property
    def duration(self):
        return self.producer.duration if self.producer is not None else None

    @property
    def error(self):
        if self.fault:
            return self.fault
        return self.producer.error if self.producer is not None else None

    @property
    def health(self):
        """ok, reconnecting (fuente en vivo caída que se está reconectando sola) o error."""
        if not self.error:
            return "ok"
        return "reconnecting" if not self.fault and getattr(self.producer, "reconnecting", False) else "error"

    def _report(self, exc):
        """Anota un error de esta entrada (llamar desde el except). El log se limita a uno cada
        10 s por entrada: un error que se repite en cada cuadro no llena el disco."""
        self.fault = f"falla interna: {exc}" if str(exc) else f"falla interna: {type(exc).__name__}"
        now = time.monotonic()
        if now - self._fault_logged > 10.0:
            self._fault_logged = now
            log.exception("Entrada %s (%s): error; sigue al aire con su último cuadro", self.number, self.title)

    # ---- composición ----
    def members(self):
        """Entradas que muestra esta composición, sin repetir."""
        found = (self.engine.by_key(layer.get("input")) for layer in self.layers if layer.get("on", True))
        return list(dict.fromkeys(item for item in found if item is not None and item is not self))

    def family(self, seen=None):
        """Los miembros y los miembros de sus miembros."""
        seen = [self] if seen is None else seen
        for item in self.members():
            if item not in seen:
                seen.append(item)
                item.family(seen)
        return seen[1:]

    def chroma_key(self):
        chroma = self.chroma
        if not chroma.get("on"):
            return None
        try:
            red, green, blue, _ = parse_color(str(chroma.get("color", "")))
        except ValueError:
            return None
        return (red, green, blue, float(chroma.get("tolerance", 0.15)), float(chroma.get("soft", 0.1)),
                float(chroma.get("spill", 0.6)))

    def ratio(self):
        """Proporción de la imagen relativa a la del canal (1 = la misma)."""
        frame = self.frame
        if frame is None or self.kind in ("title", "web", "multi") or frame.kind == "color" or frame.height in (480, 486, 576):
            return 1.0
        return (frame.width / frame.height) / (self.engine.fmt.width / self.engine.fmt.height)

    def tick(self, count, stamp=None):
        """Avanza la entrada un cuadro. Un error de esta entrada no frena al resto del motor."""
        try:
            self._tick(count, stamp)
            self.fault = None
        except Exception as exc:
            self.audio = None
            self.vu = (-60.0, -60.0)
            self._report(exc)

    def _tick(self, count, stamp):
        if stamp is not None:
            if self._stamp == stamp:
                return
            self._stamp = stamp
        self.volume = step_fade(self, "_volume_fade", self.volume)
        if self.countdown is not None:
            self._run_countdown(count)
        if self.kind == "multi":
            self.frame = self.audio = None
            total = None
            for member in self.members():
                member.tick(count, stamp)
                if member.audio is not None and len(member.audio) == count:
                    total = member.audio.copy() if total is None else total + member.audio
            self.audio = self._shape(total)
            self.vu = peak_db(self.audio)
            return
        producer = self.producer
        if producer is None:
            self.frame = self.audio = None
            self.vu = (-60.0, -60.0)
            return
        advance = self.playing and self.can_play
        if advance and self.kind == "list":
            self._start_fade()
            producer = self.producer
        frame, audio = producer.receive(count, advance)
        fade = self._fade
        if fade is not None and advance:
            # Transición entre ítems: el saliente sigue corriendo debajo hasta que termina.
            old_frame, old_audio = fade[0].receive(count, True)
            fade[1] = old_frame or fade[1]
            fade[2] += 1
            progress = min(1.0, fade[2] / fade[3])
            if audio is not None or old_audio is not None:
                mixed = np.zeros((count, 2), np.float32)
                if old_audio is not None and len(old_audio) == count:
                    mixed += old_audio * (1.0 - progress)
                if audio is not None and len(audio) == count:
                    mixed += audio * progress
                audio = mixed
            if fade[2] >= fade[3]:
                self._stop_fade()
        elif advance and producer.ended:
            if self.kind == "list":
                if self._advance():
                    frame, audio = self.producer.receive(count, True)
                else:
                    self._completed()               # terminó la lista entera
            elif not producer.loop:
                self.playing = False
                self._completed()
        if not producer.ended:
            self._end_reported = False
        if advance:
            self._check_remaining()
        fps = float(self.engine.fmt.fps)
        frame = self._delay.video(frame, round(self.video_delay_ms * fps / 1000.0))
        audio = self._delay.audio(audio, round(self.audio_delay_ms * SAMPLE_RATE / 1000.0))
        self.frame = frame
        self.audio = self._shape(audio)
        self.vu = peak_db(self.audio)

    # ---- audio ----
    def _shape(self, audio):
        """Audio de la entrada con mute, volumen, ganancia y balance."""
        if audio is None or self.muted:
            return None
        out = audio * (self.volume * 10.0 ** (self.gain_db / 20.0))
        if self.balance:
            out *= np.array([min(1.0, 1.0 - self.balance), min(1.0, 1.0 + self.balance)], np.float32)
        return out

    def fade_volume(self, target, milliseconds):
        """Lleva el volumen a `target` (1 = original) en `milliseconds`, de a poco."""
        ticks = round(max(0, milliseconds) / 1000.0 * float(self.engine.fmt.fps))
        self._volume_fade = [self.volume, max(0.0, target), 0, ticks] if ticks > 0 else None
        if ticks <= 0:
            self.volume = max(0.0, target)

    # ---- títulos ----
    def title_js(self, field, body, value=""):
        """Corre `body` en la página del título con `e` = el elemento cuyo id es `field` y `v` = valor."""
        producer = self.producer
        if not hasattr(producer, "run_js"):
            raise ValueError("la entrada no es un título")
        producer.run_js(f"(function(e,v){{if(!e)return;{body}}})"
                        f"(document.getElementById({json.dumps(field)}),{json.dumps(value)});")

    def set_title_text(self, field, value):
        """Escribe en el elemento `field` y, si la página define update(), le pasa {campo: valor}."""
        if hasattr(self.producer, "invoke"):
            self.producer.invoke("update", {field: value})
        self.title_js(field, "e.textContent=v;", value)

    def set_countdown(self, seconds, field="countdown"):
        self.countdown = {"total": max(0.0, float(seconds)), "left": max(0.0, float(seconds)),
                          "running": False, "field": field or "countdown", "shown": None}
        self._show_countdown()

    def countdown_command(self, action, seconds=0.0):
        """start, pause, stop (vuelve al principio) o adjust (suma `seconds`, negativo resta)."""
        clock = self.countdown
        if clock is None:
            raise ValueError("la entrada no tiene cuenta regresiva (SetCountdown)")
        if action == "start":
            clock["running"] = clock["left"] > 0
        elif action == "pause":
            clock["running"] = False
        elif action == "stop":
            clock["running"], clock["left"] = False, clock["total"]
        elif action == "adjust":
            clock["left"] = max(0.0, clock["left"] + float(seconds))
        self._show_countdown()

    def _run_countdown(self, count):
        clock = self.countdown
        if not clock["running"]:
            return
        clock["left"] = max(0.0, clock["left"] - count / SAMPLE_RATE)
        if clock["left"] <= 0:
            clock["running"] = False
            self._fire("countdown_completed")
        self._show_countdown()

    def _show_countdown(self):
        clock = self.countdown
        text = countdown_text(clock["left"])
        if text != clock["shown"] and hasattr(self.producer, "run_js"):
            clock["shown"] = text
            self.set_title_text(clock["field"], text)

    # ---- disparadores ----
    def _completed(self):
        """"Al terminar", una vez por final: volver a darle play a un clip ya terminado no lo repite."""
        if not self._end_reported:
            self._end_reported = True
            self._fire("completion")

    def _fire(self, event, only=None):
        fire = getattr(self.engine, "fire", None)
        if fire is not None:
            fire(self, event, only)

    def _check_remaining(self):
        """Disparadores "faltan N segundos": una vez por pasada; se rearman si el clip vuelve atrás."""
        if self.producer is None or not any(t.get("event") == "remaining" for t in self.triggers):
            return
        remaining = self.producer.remaining()
        if remaining is None:
            return
        for index, trigger in enumerate(self.triggers):
            if trigger.get("event") != "remaining":
                continue
            seconds = float(trigger.get("seconds") or 0)
            if remaining <= seconds and index not in self._remaining_fired:
                self._remaining_fired.add(index)
                self._fire("remaining", trigger)
            elif remaining > seconds + 0.5:
                self._remaining_fired.discard(index)

    def draw(self, opacity=1.0, stack=()):
        try:
            return self._compose(opacity, stack)
        except Exception as exc:
            self._report(exc)
            return None

    def _compose(self, opacity, stack):
        if self.kind == "multi":
            if self in stack:       # una composición que se contiene a sí misma
                return None
            children = []
            for layer in self.layers:
                member = self.engine.by_key(layer.get("input")) if layer.get("on", True) else None
                child = member.draw(1.0, stack + (self,)) if member is not None else None
                if child is None:
                    continue
                fill, crop = box_layout(member.ratio(), layer.get("box", (0.0, 0.0, 1.0, 1.0)), layer.get("cover", True))
                # El recorte propio de la entrada y el de la capa se suman al del encuadre.
                crop = crop_join(crop, child.crop, layer.get("crop"))
                if crop is not None:
                    children.append(replace(child, fill=fill, crop=crop))
            return Draw(None, opacity * self.opacity, self.fill, crop=self.crop, cc=cc_uniforms(self.cc),
                        children=children, group=self.number)
        fade = self._fade
        if fade is not None:
            # Saliente y entrante de la lista se componen juntos y se ubican como una sola imagen.
            progress = min(1.0, fade[2] / fade[3])
            children = [d for d in transition_draws(fade[4], progress, self._frame_draw(fade[1]),
                                                    self._frame_draw(self.frame)) if d is not None]
            if children:
                return Draw(None, opacity * self.opacity, self.fill, crop=self.crop, key=self.chroma_key(),
                            cc=cc_uniforms(self.cc), children=children, group=("list", self.number))
        frame = self.frame
        if frame is None:
            return None
        fill = self.fill
        fit = self.engine.fit(frame) if self.kind not in ("title", "web") else None
        if fit is not None:
            fill = (fill[0] + fit[0] * fill[2], fill[1] + fit[1] * fill[3], fit[2] * fill[2], fit[3] * fill[3])
        return Draw(frame, opacity * self.opacity, fill, crop=self.crop, key=self.chroma_key(), cc=cc_uniforms(self.cc))

    def set_crop(self, crop):
        self.crop = parse_crop(crop)

    def _frame_draw(self, frame):
        """Un cuadro de la lista ubicado en el cuadro entero, respetando su proporción."""
        if frame is None:
            return None
        fit = self.engine.fit(frame)
        return Draw(frame, 1.0, fit if fit is not None else (0.0, 0.0, 1.0, 1.0))

    def close(self):
        self._stop_fade()
        _close_later(self.producer)
        _close_later(self.next_producer)
        self.producer = self.next_producer = None

    def to_config(self):
        return {"kind": self.kind, "source": self.source, "title": self.title, "items": self.items,
                "loop": self.loop, "volume": self.volume, "muted": self.muted, "key": self.key,
                "zoom": self.zoom, "pan_x": self.pan_x, "pan_y": self.pan_y,
                "chroma": dict(self.chroma), "layers": [dict(layer) for layer in self.layers],
                "crop": list(self.crop), "cc": normal_cc(self.cc),
                "mark_in": self.mark_in, "mark_out": self.mark_out, "rate": self.rate,
                "list_effect": self.list_effect, "list_ms": self.list_ms, "video_only": self.video_only,
                "auto_play": self.auto_play, "auto_pause": self.auto_pause, "auto_restart": self.auto_restart,
                "video_delay_ms": self.video_delay_ms, "audio_delay_ms": self.audio_delay_ms,
                "triggers": [dict(trigger) for trigger in self.triggers],
                "gain_db": self.gain_db, "balance": self.balance, "audio_auto": self.audio_auto,
                "buses": buses_text(self.buses)}

    def set_bus(self, bus, on=None):
        """Manda (on=True), saca (False) o alterna (None) el audio de la entrada en el bus `bus`."""
        on = (bus not in self.buses) if on is None else on
        if on:
            self.buses.add(bus)
        else:
            self.buses.discard(bus)
        self.engine._changed()

    def set_gain(self, db):
        self.gain_db = max(0.0, min(MAX_GAIN_DB, float(db)))

    def set_balance(self, value):
        self.balance = max(-1.0, min(1.0, float(value)))

    def set_delays(self, video_ms=None, audio_ms=None):
        if video_ms is not None:
            self.video_delay_ms = max(0, min(MAX_DELAY_MS, int(video_ms)))
        if audio_ms is not None:
            self.audio_delay_ms = max(0, min(MAX_DELAY_MS, int(audio_ms)))


class _ScreenWindow(QWindow):
    """Ventana de salida a pantalla completa; Esc la cierra."""

    def __init__(self, engine):
        super().__init__()
        self._engine = engine
        self.setSurfaceType(QSurface.OpenGLSurface)
        self.setFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setTitle("TopoPro Engine - Salida")
        self.setCursor(Qt.BlankCursor)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._engine.set_screen(None)


class Engine:
    def __init__(self, fmt, ffmpeg=None):
        self.fmt = fmt
        self.ffmpeg = ffmpeg or find_ffmpeg()
        self.lock = threading.RLock()
        self.inputs = {}
        self.preview = None
        self.program = None
        # "last": la última entrada que salió en ese overlay (OverlayInputNLast la vuelve a poner)
        self.overlays = [{"input": None, "opacity": 0.0, "target": 0.0, "last": None} for _ in range(OVERLAYS)]
        self.master_volume = 1.0
        self.master_muted = False
        self._master_fade = None    # fundido del volumen maestro (como el de cada entrada)
        self.buses = {name: Bus(name) for name in BUSES}
        self.output_audio = {}      # clave de la salida → bus de donde sale su audio (sin clave: el master)
        self.fade_to_black = False
        self.encoder = "auto"       # x264, nvenc o amf; se aplica al iniciar cada stream o grabación
        self.outputs = {}           # clave → salida ("stream", "record", "ndi", "audio")
        self.revision = 0           # cambia cuando cambian las entradas o los buses
        self.monitor_image = None   # (bytes RGBA, ancho, alto): preview | programa
        self.thumbs = None          # (bytes RGBA, [números de entrada])
        self.on_monitor = None      # la interfaz: se la llama (desde el render) con cada imagen nueva
        self.show_thumbs = True     # la interfaz las apaga en la vista de lista
        self.vu = (-60.0, -60.0)
        self.fps_actual = 0.0
        self.late = 0               # veces que el render se atrasó tanto que tuvo que resincronizar
        self.tick_ms = 0.0          # tiempo promedio de armar un cuadro en el último segundo
        self.tick_ms_max = 0.0      # el peor cuadro del último segundo (si pasa el período, se atrasa)
        self.render_errors = 0
        self.heartbeat = 0.0        # perf_counter del último cuadro: lo mira el vigilante
        self._pending_out = None    # (tick, muestra, {bus: audio}) del cuadro cuya imagen se lee en el próximo
        self._thumb_numbers = None
        self.on_trigger = None      # quien ejecuta los disparadores (la API): fn(entrada, disparador)
        self._trigger_queue = queue.Queue()
        self._snapshots = []        # capturas pedidas: (ruta, número de entrada o None = programa)
        self.transitions = [dict(t) for t in DEFAULT_TRANSITIONS]   # botones de transición 1 a 4
        self.screen_index = None
        self._screen = None
        self._trans = None          # [entrada saliente, ticks transcurridos, ticks totales, efecto]
        self.stingers = [{"path": "", "cut_ms": 500, "producer": None} for _ in range(STINGERS)]
        self._sting = None          # stinger en curso: {"producer", "cut", "incoming", "ticks"}
        self.lbar = dict(LBAR_DEFAULT)  # publicidad, posición, tamaño del video y duración de la animación
        self.lbar_on = False
        self._lbar_producer = None
        self._lbar_path = ""
        self._lbar_box = FULL_BOX   # caja del programa en el último tick
        self._lbar_anim = None      # [caja de partida, caja de llegada, ticks hechos, ticks totales]
        self._running = False
        self._thread = None
        self._surface_format = QSurfaceFormat()
        self._surface_format.setVersion(3, 3)
        self._surface_format.setProfile(QSurfaceFormat.CoreProfile)
        self._surface_format.setSwapInterval(0)

    # ---- ciclo de vida ----
    def start(self):
        self._offscreen = QOffscreenSurface()
        self._offscreen.setFormat(self._surface_format)
        self._offscreen.create()
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True, name="render")
        self._thread.start()
        threading.Thread(target=self._watch, daemon=True, name="vigilante").start()
        threading.Thread(target=self._run_triggers, daemon=True, name="disparadores").start()

    def stop(self):
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=5)
        self.set_screen(None)
        with self.lock:
            outputs, self.outputs = list(self.outputs.values()), {}
            inputs, self.inputs = list(self.inputs.values()), {}
            stingers = [entry["producer"] for entry in self.stingers] + [self._sting["producer"] if self._sting else None]
            stingers.append(self._lbar_producer)
            self._sting = self._lbar_producer = None
        for producer in stingers:
            _close_later(producer)
        for output in outputs:
            output.close()
        for item in inputs:
            item.close()

    def _changed(self):
        self.revision += 1

    def fit(self, frame):
        """Encuadre que respeta la proporción; None si la fuente llena el cuadro."""
        if frame.kind == "color" or frame.height in (480, 486, 576):   # SD suele ser anamórfico
            return None
        ratio = (frame.width / frame.height) / (self.fmt.width / self.fmt.height)
        if abs(ratio - 1.0) < 0.02:
            return None
        if ratio > 1.0:
            return (0.0, (1.0 - 1.0 / ratio) / 2.0, 1.0, 1.0 / ratio)
        return ((1.0 - ratio) / 2.0, 0.0, ratio, 1.0)

    # ---- entradas ----
    def add_input(self, kind, source, title=None, items=None, loop=False, number=None, key=None):
        with self.lock:
            if number is None:
                number = next(n for n in range(1, MAX_INPUTS + 2) if n not in self.inputs)
            if number > MAX_INPUTS:
                raise ValueError(f"máximo {MAX_INPUTS} entradas")
        item = Input(self, number, kind, source, title, items, loop, key)   # abre la fuente fuera del candado
        with self.lock:
            self.inputs[number] = item
            if self.preview is None:
                self.preview = item
            self._changed()
        return item

    def remove_input(self, number):
        with self.lock:
            item = self.inputs.pop(number, None)
            if item is None:
                return
            if self.preview is item:
                self.preview = None
            if self.program is item:
                self.program = None
            if self._trans and self._trans[0] is item:
                self._trans = None
            for overlay in self.overlays:
                if overlay["input"] is item:
                    overlay.update(input=None, opacity=0.0, target=0.0)
                if overlay.get("last") is item:
                    overlay["last"] = None
            self._changed()
        item.close()

    def find_input(self, source):
        with self.lock:
            return next((i for i in self.inputs.values() if i.source == str(source)), None)

    def by_key(self, key):
        return next((i for i in self.inputs.values() if i.key == key), None) if key else None

    def _on_air(self, item):
        """Al aire por sí misma o como capa de una composición que lo está."""
        roots = [self.program, self._trans[0] if self._trans else None]
        roots += [o["input"] for o in self.overlays if o["target"] > 0]
        return item is not None and any(root is item or (root is not None and item in root.family()) for root in roots)

    def _airing(self, item):
        """La entrada y sus capas que ya estaban al aire (para no reiniciarlas al volver a entrar)."""
        return {each for each in [item] + item.family() if self._on_air(each)} if item is not None else set()

    def _enter(self, item, already=()):
        for each in [item] + item.family():
            if not each.can_play:
                continue
            # Ya al aire (en un overlay, o saliendo en una transición) no se reinicia, salvo que
            # haya terminado: un clip terminado que vuelve al aire empieza de nuevo.
            finished = each.producer is not None and getattr(each.producer, "ended", False)
            if each.auto_restart and (each not in already or finished):
                each.restart()
            if each.auto_play:
                each.playing = True

    def _leave(self, item):
        for each in ([item] + item.family()) if item is not None else ():
            # Una entrada con audio "siempre al aire" sigue corriendo: si no, se callaría.
            if not self._on_air(each) and each.auto_pause and each.audio_auto:
                each.playing = False

    def fade_master(self, target, milliseconds):
        ticks = round(max(0, milliseconds) / 1000.0 * float(self.fmt.fps))
        self._master_fade = [self.master_volume, max(0.0, target), 0, ticks] if ticks > 0 else None
        if ticks <= 0:
            self.master_volume = max(0.0, target)

    # ---- buses de audio ----
    def fade_bus(self, name, target, milliseconds=0):
        """Lleva el volumen del bus `name` (A..G) a `target` en `milliseconds` (0 = enseguida)."""
        bus = self.buses[name]
        target = max(0.0, min(MAX_BUS_VOLUME, target))
        ticks = round(max(0, milliseconds) / 1000.0 * float(self.fmt.fps))
        bus._fade = [bus.volume, target, 0, ticks] if ticks > 0 else None
        if ticks <= 0:
            bus.volume = target

    def set_output_audio(self, key, bus):
        """La salida `key` (ver AUDIO_OUTPUTS) toma su audio del bus `bus` ("M" = el master)."""
        if key not in AUDIO_OUTPUTS:
            raise ValueError(f"salida desconocida: {key}")
        if bus != MASTER and bus not in BUSES:
            raise ValueError(f"bus desconocido: {bus}")
        with self.lock:
            if bus == MASTER:
                self.output_audio.pop(key, None)
            else:
                self.output_audio[key] = bus
            self._changed()

    def buses_in_use(self):
        """Buses A..G que usa alguna entrada o alguna salida (los que muestra el mezclador)."""
        with self.lock:
            used = {bus for item in self.inputs.values() for bus in item.buses}
            used.update(self.output_audio.values())
        return [bus for bus in BUSES if bus in used]

    def load_buses(self, entries):
        for name, entry in (entries or {}).items():
            if name in self.buses and isinstance(entry, dict):
                self.buses[name] = Bus(name, entry.get("volume", 1.0), entry.get("muted", False), entry.get("send", False))

    def buses_config(self):
        return {name: bus.to_config() for name, bus in self.buses.items()}

    def load_output_audio(self, entries):
        """{salida: bus} guardado; lo que no se entiende queda en el master."""
        for key, name in (entries or {}).items():
            bus = parse_bus(name)
            if key in AUDIO_OUTPUTS and bus is not None:
                self.set_output_audio(key, bus)

    def _mix(self, count, sources):
        """Mezcla las fuentes que suenan, [(entrada, peso)], en el master y en cada bus que usan."""
        master, mixes = np.zeros((count, 2), np.float32), {}
        for item, weight in sources:
            if item is None or item.audio is None or weight <= 0.0:
                continue
            sound = item.audio if weight >= 1.0 else item.audio * weight
            for bus in item.buses:
                if bus == MASTER:
                    master += sound
                else:
                    if bus not in mixes:
                        mixes[bus] = np.zeros((count, 2), np.float32)
                    mixes[bus] += sound
        return master, mixes

    def _finish_buses(self, master, mixes):
        """Volumen y silencio de cada bus; los que van al master se suman antes del volumen maestro."""
        for name, bus in self.buses.items():
            bus.volume = step_fade(bus, "_fade", bus.volume)
            sound = mixes.get(name)
            if sound is None:
                bus.vu = (-60.0, -60.0)
                continue
            sound *= 0.0 if bus.muted else bus.volume
            if bus.send:
                master += sound
            np.clip(sound, -1.0, 1.0, out=sound)
            bus.vu = peak_db(sound)

    # ---- disparadores ----
    def fire(self, item, event, only=None):
        """Encola los disparadores de `item` para `event` (o solo `only`). Se ejecutan en un hilo
        aparte: una función lenta (abrir un archivo, arrancar un stream) nunca frena el render."""
        if getattr(self, "on_trigger", None) is None:
            return
        for trigger in ([only] if only is not None else item.triggers):
            if trigger.get("event") == event and trigger.get("function"):
                self._trigger_queue.put((item, trigger))

    def _run_triggers(self):
        while self._running:
            try:
                item, trigger = self._trigger_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            handler = self.on_trigger
            if handler is None:
                continue
            try:
                handler(item, trigger)
            except Exception as exc:
                log.warning("Disparador de %s (%s → %s) falló: %s", item.title, trigger.get("event"),
                            trigger.get("function"), exc)

    # ---- buses ----
    def set_preview(self, number):
        with self.lock:
            item = self.inputs.get(number)
            if item is not None:
                self.preview = item
                self._changed()

    def cut(self):
        self.transition(0)

    def fade(self, milliseconds=500):
        self.transition(milliseconds)

    def transition(self, milliseconds, effect="fade"):
        """Pasa el preview a programa (corte si la duración es 0) e intercambia los buses."""
        with self.lock:
            incoming = self.preview
            if incoming is None or incoming is self.program:
                return
            outgoing, previous = self.program, self._trans
            already = self._airing(incoming)
            self.program, self.preview, self._trans = incoming, outgoing, None
            if previous:
                self._leave(previous[0])
            ticks = round(milliseconds / 1000.0 * float(self.fmt.fps))
            if ticks > 0:
                self._trans = [outgoing, 0, ticks, effect if effect in EFFECTS else "fade"]
            self._enter(incoming, already)
            self._leave(outgoing)
            self._changed()
            self.fire(incoming, "transition_in")
            if outgoing is not None:
                self.fire(outgoing, "transition_out")

    def run_transition(self, index, number=None):
        """Botón de transición `index` (0..3) con su efecto y duración; con `number`, esa entrada."""
        entry = self.transitions[index]
        effect = entry.get("effect", "fade")
        milliseconds = 0 if effect == "cut" else max(0, int(entry.get("ms", 500)))
        if number is None:
            self.transition(milliseconds, effect)
        else:
            self.take(number, milliseconds, effect)

    def set_transition(self, index, effect=None, milliseconds=None):
        with self.lock:
            entry = self.transitions[index]
            if effect is not None:
                if effect != "cut" and effect not in EFFECTS:
                    raise ValueError(f"efecto desconocido: {effect}")
                entry["effect"] = effect
            if milliseconds is not None:
                entry["ms"] = max(0, min(10000, int(milliseconds)))
            self._changed()

    def take(self, number, milliseconds=0, effect="fade"):
        """Manda una entrada directo a programa (corte, o transición si se indica duración)."""
        with self.lock:
            item = self.inputs.get(number)
            if item is not None and item is not self.program:
                self.preview = item
                self.transition(milliseconds, effect)

    # ---- stingers ----
    def set_stinger(self, slot, path, cut_ms=500):
        """Deja cargado el video del stinger `slot` (0..3) para que arranque sin demora."""
        path = str(path or "")
        with self.lock:
            entry = self.stingers[slot]
            entry["cut_ms"] = max(0, int(cut_ms))
            if path == entry["path"] and (entry["producer"] is not None or not path):
                return
            old, entry["path"] = entry["producer"], path
            entry["producer"] = FFmpegProducer(path) if path else None
        _close_later(old)

    def stinger(self, slot, number=None):
        """Pasa a programa el preview (o la entrada `number`) tapando el corte con el stinger.

        Sin video cargado en ese slot hace un corte. Devuelve True si el stinger arrancó.
        """
        with self.lock:
            incoming = self.inputs.get(number) if number is not None else self.preview
            if incoming is None or incoming is self.program or self._sting is not None:
                return False
            entry = self.stingers[slot] if 0 <= slot < STINGERS else None
            producer = entry["producer"] if entry else None
            if producer is None or producer.error:
                self.preview = incoming
                self.transition(0)
                return False
            entry["producer"] = FFmpegProducer(entry["path"])      # el próximo ya queda cargado
            self._sting = {"producer": producer, "cut": entry["cut_ms"] / 1000.0, "incoming": incoming, "ticks": 0}
            return True

    def stinger_next(self, slot, number):
        """Pasa la lista `number` a su ítem siguiente tapando el cambio con el stinger `slot`.

        Sin video cargado en ese slot el paso es un corte. Devuelve True si el stinger arrancó.
        """
        with self.lock:
            item = self.inputs.get(number)
            if item is None or item.kind != "list":
                return False
            entry = self.stingers[slot] if 0 <= slot < STINGERS else None
            producer = entry["producer"] if entry else None
            if producer is None or producer.error or self._sting is not None:
                item.next_item()
                return False
            entry["producer"] = FFmpegProducer(entry["path"])
            self._sting = {"producer": producer, "cut": entry["cut_ms"] / 1000.0, "incoming": None,
                           "advance": item, "ticks": 0}
            return True

    def _run_stinger(self, count, program_draws, audio):
        sting = self._sting
        producer = sting["producer"]
        frame, sound = producer.receive(count, True)
        sting["ticks"] += 1
        late = sting["ticks"] > STINGER_LIMIT_SECONDS * float(self.fmt.fps)
        done = producer.ended or producer.error is not None or late
        advance = sting.get("advance")
        if advance is not None and (done or producer.position >= sting["cut"]):
            sting["advance"] = None
            if self.inputs.get(advance.number) is advance:
                advance.next_item()
        incoming = sting["incoming"]
        if incoming is not None and (done or producer.position >= sting["cut"]):
            sting["incoming"] = None
            if self.inputs.get(incoming.number) is incoming and incoming is not self.program:
                self.preview = incoming
                self.transition(0)      # se ve desde el tick siguiente, ya tapado por el stinger
        if frame is not None and not done:
            program_draws.append(Draw(frame, 1.0, self.fit(frame) or (0.0, 0.0, 1.0, 1.0)))
        if sound is not None:
            audio += sound
        if done:
            self._sting = None
            _close_later(producer)

    # ---- L de publicidad ----
    def set_lbar(self, source=None, position=None, size=None, ms=None):
        """Cambia la publicidad (imagen o video), la posición, el tamaño o la duración de la animación.

        Con la L al aire, el video se mueve a su nueva caja con la misma animación.
        """
        if source is not None:
            self._load_lbar(str(source).strip())
        with self.lock:
            if position in LBAR_POSITIONS:
                self.lbar["position"] = position
            if size is not None:
                self.lbar["size"] = min(LBAR_SIZE_RANGE[1], max(LBAR_SIZE_RANGE[0], float(size)))
            if ms is not None:
                self.lbar["ms"] = max(0, int(ms))
            if self.lbar_on:
                self._animate_lbar(lbar_box(self.lbar["position"], self.lbar["size"]))
            self._changed()

    def _load_lbar(self, path):
        """Deja abierta la publicidad para que la L entre sin demora (fuera del candado: abrir tarda)."""
        if path == self._lbar_path and (self._lbar_producer is not None or not path):
            return
        producer = None
        if path:
            producer = ImageProducer(path) if guess_kind(path) == "image" else FFmpegProducer(path, loop=True)
        with self.lock:
            old, self._lbar_producer, self._lbar_path = self._lbar_producer, producer, path
            self.lbar["source"] = path
        _close_later(old)

    def lbar_in(self, source=None, position=None, size=None, ms=None):
        """Pone la L al aire (con los cambios que se indiquen). Devuelve False si no hay publicidad cargada."""
        self.set_lbar(source, position, size, ms)
        with self.lock:
            producer = self._lbar_producer
            if producer is None:
                return False
            if not self.lbar_on and self._lbar_box == FULL_BOX:
                producer.seek(0.0)      # un video de publicidad arranca desde el principio
            self.lbar_on = True
            self._animate_lbar(lbar_box(self.lbar["position"], self.lbar["size"]))
            self._changed()
        return True

    def lbar_out(self, ms=None):
        """Saca la L: el programa vuelve a pantalla completa con la animación."""
        with self.lock:
            if ms is not None:
                self.lbar["ms"] = max(0, int(ms))
            if self.lbar_on:
                self.lbar_on = False
                self._animate_lbar(FULL_BOX)
                self._changed()

    def toggle_lbar(self):
        if self.lbar_on:
            self.lbar_out()
            return True
        return self.lbar_in()

    def _animate_lbar(self, target):
        ticks = round(self.lbar["ms"] / 1000.0 * float(self.fmt.fps))
        self._lbar_anim = [self._lbar_box, tuple(target), 0, ticks] if ticks > 0 else None
        if ticks <= 0:
            self._lbar_box = tuple(target)

    def _apply_lbar(self, count, program_draws):
        """Achica el programa a la caja de la L y pone la publicidad debajo (hilo de render, con candado)."""
        anim = self._lbar_anim
        if anim is not None:
            anim[2] += 1
            t = min(1.0, anim[2] / anim[3])
            t = t * t * (3.0 - 2.0 * t)
            self._lbar_box = tuple(a + (b - a) * t for a, b in zip(anim[0], anim[1]))
            if anim[2] >= anim[3]:
                self._lbar_box, self._lbar_anim = anim[1], None
        box = self._lbar_box
        producer = self._lbar_producer
        if box == FULL_BOX or producer is None:
            return program_draws
        frame, _ = producer.receive(count, True)    # su audio no se usa: sigue el del programa
        draws = []
        if frame is not None:
            draws.append(Draw(frame, 1.0, self.fit(frame) or FULL_BOX))
        children = [d for d in program_draws if d is not None]
        if children:
            draws.append(Draw(None, 1.0, box, children=children, group="lbar"))
        return draws

    @property
    def lbar_error(self):
        producer = self._lbar_producer
        return producer.error if producer is not None else None

    def clear_program(self):
        with self.lock:
            outgoing, self.program, self._trans = self.program, None, None
            self._leave(outgoing)
            self._changed()
            if outgoing is not None:
                self.fire(outgoing, "transition_out")

    def set_overlay(self, slot, number):
        """Pone la entrada `number` en el overlay `slot` (0..3); None lo saca con fundido."""
        with self.lock:
            overlay = self.overlays[slot]
            item = self.inputs.get(number) if number is not None else None
            if item is None:
                if overlay["input"] is not None and overlay["target"] > 0:
                    self.fire(overlay["input"], "overlay_out")
                overlay["target"] = 0.0
            else:
                already = self._airing(item)
                was_on = overlay["target"] > 0
                if overlay["input"] is not item:
                    previous, overlay["input"], overlay["opacity"] = overlay["input"], item, 0.0
                    self._leave(previous)
                    if previous is not None and was_on:
                        self.fire(previous, "overlay_out")
                    self.fire(item, "overlay_in")
                elif not was_on:
                    self.fire(item, "overlay_in")
                overlay["target"] = 1.0
                overlay["last"] = item
                self._enter(item, already)
            self._changed()

    def last_overlay(self, slot):
        """Número de la última entrada que estuvo en el overlay `slot`, o None."""
        with self.lock:
            item = self.overlays[slot].get("last")
            return item.number if item is not None and self.inputs.get(item.number) is item else None

    def step_preview(self, step):
        """Pasa el preview a la entrada siguiente (step=1) o anterior (-1), en orden de número."""
        with self.lock:
            numbers = sorted(self.inputs)
            if not numbers:
                return
            current = self.preview.number if self.preview is not None else None
            if current in numbers:
                index = (numbers.index(current) + step) % len(numbers)
            else:
                index = 0 if step > 0 else len(numbers) - 1
            self.preview = self.inputs[numbers[index]]
            self._changed()

    def overlay_slot(self, number):
        """Overlay donde está activa la entrada, o None."""
        for slot, overlay in enumerate(self.overlays):
            if overlay["input"] is not None and overlay["input"].number == number and overlay["target"] > 0:
                return slot
        return None

    # ---- salidas ----
    def _set_output(self, key, factory):
        with self.lock:
            previous = self.outputs.pop(key, None)
        if previous is not None:
            previous.close()
        if factory is not None:
            output = factory()
            with self.lock:
                self.outputs[key] = output
        self._changed()

    def start_stream(self, url, video_kbps=6000, audio_kbps=192, extra=(), key="stream", options=None):
        """`options`: calidad del stream (tamaño, perfil, nivel, preset...; ver encoder_args)."""
        self._set_output(key, lambda: FFmpegOutput(self.fmt, url, self.ffmpeg, "stream", video_kbps, audio_kbps,
                                                   extra, self.encoder, options))

    def start_record(self, path, video_kbps=12000, audio_kbps=192, extra=()):
        self._set_output("record", lambda: FFmpegOutput(self.fmt, str(path), self.ffmpeg, "record",
                                                        video_kbps, audio_kbps, extra, self.encoder))

    def start_ndi(self, name="TopoPro Engine"):
        self._set_output("ndi", lambda: NdiOutput(self.fmt, name))

    def set_audio_monitor(self, enabled):
        try:
            self._set_output("audio", AudioMonitor if enabled else None)
        except Exception as exc:
            log.warning("Sin salida de audio local: %s", exc)

    def stop_output(self, key):
        self._set_output(key, None)

    def snapshot(self, path=None, number=None):
        """Pide una captura PNG del programa (o de la entrada `number`) a resolución completa.
        Se hace en el próximo cuadro y se guarda en otro hilo; devuelve la ruta del archivo."""
        with self.lock:
            item = self.inputs.get(number) if number is not None else None
            if number is not None and item is None:
                raise ValueError(f"no existe la entrada {number}")
            path = Path(path) if path else new_snapshot_path(item.title if item is not None else "programa")
            self._snapshots.append((path, number))
        return path

    def _take_snapshots(self, mixer, requests):
        """Hilo de render: lee cada captura pedida y la guarda en otro hilo (comprimir PNG tarda)."""
        for path, draw in requests:
            data = mixer.render_still(None if draw is False else [draw] if draw is not None else [])
            threading.Thread(target=self._save_snapshot, args=(path, data), daemon=True).start()

    def _save_snapshot(self, path, data):
        try:
            save_png(path, data, self.fmt.width, self.fmt.height)
            log.info("Captura guardada: %s", path)
        except Exception as exc:
            log.warning("No se pudo guardar la captura %s: %s", path, exc)

    def output_status(self, key):
        output = self.outputs.get(key)
        return output.status if output is not None else None

    def output_uptime(self, key):
        """Segundos desde que se encendió la salida (None si está apagada o no lleva la cuenta)."""
        started = getattr(self.outputs.get(key), "started", None)
        return time.monotonic() - started if started is not None else None

    def set_screen(self, index):
        """Salida a pantalla completa en el monitor `index` (None la cierra)."""
        def apply():
            with self.lock:
                window, self._screen = self._screen, None
            if window is not None:
                window.destroy()
            self.screen_index = None
            screens = QGuiApplication.screens()
            if index is None or not 0 <= index < len(screens):
                return
            window = _ScreenWindow(self)
            window.setFormat(self._surface_format)
            window.setScreen(screens[index])
            window.setGeometry(screens[index].geometry())
            window.show()
            self.screen_index = index
            with self.lock:
                self._screen = window
        gui_call(apply)
        self._changed()

    # ---- render ----
    def _run(self):
        import moderngl
        context = QOpenGLContext()
        context.setFormat(self._surface_format)
        if not context.create() or not context.makeCurrent(self._offscreen):
            log.error("No se pudo crear el contexto OpenGL 3.3; el motor no puede renderizar.")
            return
        mixer = Mixer(moderngl.create_context(), self.fmt)
        log.info("Render %s en %s", self.fmt.name, mixer.ctx.info.get("GL_RENDERER"))
        period = 1.0 / float(self.fmt.fps)
        deadline = time.perf_counter()
        stamp, counted, busy, worst = deadline, 0, 0.0, 0.0
        tick = sample_pos = 0
        logged = 0.0
        try:
            with RealtimeThread("Playback"):
                while self._running:
                    count = self.fmt.samples(tick)
                    started = time.perf_counter()
                    self.heartbeat = started
                    try:
                        self._tick(mixer, context, tick, sample_pos, count)
                    except Exception:
                        # Nunca se duerme acá: el cuadro siguiente sale a horario aunque este falle.
                        self.render_errors += 1
                        if started - logged > 10.0:
                            logged = started
                            log.exception("Error en el render (%d en total)", self.render_errors)
                    tick += 1
                    sample_pos += count
                    counted += 1
                    now = time.perf_counter()
                    busy += now - started
                    worst = max(worst, now - started)
                    if now - stamp >= 1.0:
                        self.fps_actual = counted / (now - stamp)
                        self.tick_ms, self.tick_ms_max = busy / counted * 1000.0, worst * 1000.0
                        stamp, counted, busy, worst = now, 0, 0.0, 0.0
                    deadline += period
                    delay = deadline - now
                    if delay > 0:
                        time.sleep(delay)
                    elif delay < -0.5:      # muy atrasado: se resincroniza en vez de correr para alcanzar
                        self.late += 1
                        log.warning("Render atrasado %.0f ms: se resincroniza (%d veces)", -delay * 1000, self.late)
                        deadline = now
        finally:
            context.doneCurrent()

    def _watch(self):
        """Vigilante: si el render deja de dar señales, deja en el log dónde quedó trabado."""
        import sys
        import traceback
        reported = False
        while self._running:
            time.sleep(0.5)
            beat = self.heartbeat
            stuck = beat and time.perf_counter() - beat > 2.0
            if stuck and not reported:
                reported = True
                frame = sys._current_frames().get(self._thread.ident) if self._thread else None
                where = "".join(traceback.format_stack(frame)) if frame is not None else "(sin datos)"
                log.error("El render no avanza hace más de 2 s. Está en:\n%s", where)
            elif not stuck and reported:
                reported = False
                log.warning("El render volvió a avanzar")

    def _tick(self, mixer, context, tick, sample_pos, count):
        sources = []        # (entrada, peso) de lo que suena: se mezcla en el master y en sus buses
        with self.lock:
            inputs = list(self.inputs.values())
            for item in inputs:
                item.tick(count, tick)
            program_draws = []
            if self._trans:
                outgoing, elapsed, total, effect = self._trans
                progress = min(1.0, (elapsed + 1) / total)
                program_draws += transition_draws(effect, progress, outgoing.draw() if outgoing is not None else None,
                                                  self.program.draw() if self.program is not None else None)
                sources += [(outgoing, 1.0 - progress), (self.program, progress)]
                self._trans[1] += 1
                if self._trans[1] >= total:
                    self._trans = None
                    self._leave(outgoing)
            elif self.program is not None:
                program_draws.append(self.program.draw())
                sources.append((self.program, 1.0))
            step =1.0 / max(1.0, OVERLAY_FADE_SECONDS * float(self.fmt.fps))
            for overlay in self.overlays:
                item = overlay["input"]
                if item is None:
                    continue
                if overlay["opacity"] < overlay["target"]:
                    overlay["opacity"] = min(overlay["target"], overlay["opacity"] + step)
                elif overlay["opacity"] > overlay["target"]:
                    overlay["opacity"] = max(overlay["target"], overlay["opacity"] - step)
                    if overlay["opacity"] <= 0.0:
                        overlay["input"] = None
                        self._leave(item)
                        self._changed()
                        continue
                program_draws.append(item.draw(overlay["opacity"]))
                if item is not self.program:
                    sources.append((item, overlay["opacity"]))
            # Audio "siempre al aire" (vMix: Audio Auto apagado): suena aunque la entrada no se vea.
            heard = set()
            for root in [outgoing if self._trans else None, self.program] + [o["input"] for o in self.overlays]:
                if root is not None:
                    heard.add(root)
                    heard.update(root.family())
            for item in inputs:
                if not item.audio_auto and item not in heard:
                    sources.append((item, 1.0))
            audio, mixes = self._mix(count, sources)     # el stinger, más abajo, va solo al master
            # La L achica el programa junto con sus overlays (logo, clima, hora, títulos): acompañan al
            # video y nunca tapan la publicidad. Los stingers quedan a pantalla completa.
            try:
                program_draws = self._apply_lbar(count, program_draws)
            except Exception:
                log.exception("Error en la L de publicidad: se saca")
                self.lbar_on, self._lbar_anim, self._lbar_box = False, None, FULL_BOX
            if self._sting:
                try:
                    self._run_stinger(count, program_draws, audio)
                except Exception:
                    # Un stinger roto no puede trabar el corte: se termina y la entrada pasa igual.
                    log.exception("Error en el stinger: se corta directo")
                    sting, self._sting = self._sting, None
                    incoming = sting.get("incoming")
                    if incoming is not None and self.inputs.get(incoming.number) is incoming:
                        self.preview = incoming
                        self.transition(0)
                    if sting.get("advance") is not None:
                        sting["advance"].next_item()
                    _close_later(sting["producer"])
            preview_draws = [self.preview.draw()] if self.preview is not None else []
            thumbs = [(i.number, i.draw()) for i in inputs] if tick % 5 == 0 and self.show_thumbs else None
            if self.fade_to_black:
                program_draws = []
                audio[:] = 0.0
                mixes = {}
            self._finish_buses(audio, mixes)
            self.master_volume = step_fade(self, "_master_fade", self.master_volume)
            audio *= 0.0 if self.master_muted else self.master_volume
            outputs = list(self.outputs.items())
            routes = dict(self.output_audio)
            screen = self._screen
            # Capturas: False = el programa; si no, el dibujo de la entrada (None si ya no dibuja nada).
            snapshots, self._snapshots = self._snapshots, []
            snapshots = [(path, False if number is None else
                          (self.inputs[number].draw() if number in self.inputs else None))
                         for path, number in snapshots]

        mixer.render_program([d for d in program_draws if d is not None])
        if snapshots:
            self._take_snapshots(mixer, snapshots)
        np.clip(audio, -1.0, 1.0, out=audio)
        self.vu = peak_db(audio)
        silence = None

        def sound_for(key, mixed):
            """Audio de la salida `key`: el master o el bus que eligió (silencio si nadie lo usa)."""
            nonlocal silence
            bus = routes.get(key)
            if bus is None:
                return mixed[MASTER]
            if bus in mixed:
                return mixed[bus]
            if silence is None:
                silence = np.zeros_like(audio)
            return silence

        mixed = dict(mixes, **{MASTER: audio})
        video_outputs = [(key, o) for key, o in outputs if o.needs_nv12]
        if video_outputs:
            # La imagen se lee un tick después (sin frenar el render): su audio viaja con ella.
            nv12 = mixer.read_nv12_async()
            pending, self._pending_out = self._pending_out, (tick, sample_pos, mixed)
            if nv12 is not None and pending is not None:
                for key, output in video_outputs:
                    output.send(pending[0], pending[1], nv12, sound_for(key, pending[2]))
        elif self._pending_out is not None:
            mixer.reset_nv12_async()
            self._pending_out = None
        for key, output in outputs:
            if not output.needs_nv12:
                output.send(tick, sample_pos, None, sound_for(key, mixed))
        image = mixer.render_monitors([d for d in preview_draws if d is not None])
        if image is not None:
            self.monitor_image = (image, MONITOR_SIZE[0] * 2, MONITOR_SIZE[1])
        if self.on_monitor is not None:
            self.on_monitor(tick)
        if thumbs is not None:
            blank = Draw(None)
            image = mixer.render_thumbs([d or blank for _, d in thumbs])
            numbers, self._thumb_numbers = self._thumb_numbers, [n for n, _ in thumbs]
            if image is not None and numbers is not None:
                self.thumbs = (image, numbers)
        if screen is not None and screen.isExposed():
            if context.makeCurrent(screen):
                mixer.present(screen.width(), screen.height())
                context.swapBuffers(screen)
            context.makeCurrent(self._offscreen)
        mixer.end_tick()

    # ---- sesión ----
    def to_config(self):
        with self.lock:
            return [item.to_config() for _, item in sorted(self.inputs.items())]

    def load_inputs(self, entries):
        for entry in entries or []:
            try:
                item = self.add_input(entry.get("kind", "video"), entry.get("source", ""), entry.get("title"),
                                      entry.get("items"), bool(entry.get("loop")), key=entry.get("key"))
                item.set_zoom_pan(float(entry.get("zoom", 1.0)), float(entry.get("pan_x", 0.0)),
                                  float(entry.get("pan_y", 0.0)))
                item.volume = float(entry.get("volume", 1.0))
                item.muted = bool(entry.get("muted", False))
                item.chroma.update(entry.get("chroma") or {})
                item.layers = [dict(layer) for layer in entry.get("layers") or []]
                item.list_effect = entry.get("list_effect", "cut")
                item.list_ms = int(entry.get("list_ms", 1000))
                item.set_video_only(entry.get("video_only", False))
                item.auto_play = bool(entry.get("auto_play", True))
                item.auto_pause = bool(entry.get("auto_pause", True))
                item.auto_restart = bool(entry.get("auto_restart", False))
                item.set_delays(entry.get("video_delay_ms", 0), entry.get("audio_delay_ms", 0))
                item.triggers = [dict(t) for t in entry.get("triggers") or [] if isinstance(t, dict)]
                item.set_gain(entry.get("gain_db", 0.0))
                item.set_balance(entry.get("balance", 0.0))
                item.audio_auto = bool(entry.get("audio_auto", True))
                if "buses" in entry:
                    item.buses = parse_buses(entry["buses"])
                if entry.get("crop"):
                    item.set_crop(entry["crop"])
                item.cc = normal_cc(entry.get("cc"))
                if item.can_mark:
                    if entry.get("mark_in") or entry.get("mark_out") is not None:
                        item.set_marks(entry.get("mark_in") or 0.0, entry.get("mark_out"))
                        item.producer.seek(item.mark_in)    # ya abrió desde 0: arranca en la entrada
                    item.set_rate(entry.get("rate", 1.0))
            except Exception as exc:
                log.warning("No se pudo restaurar la entrada %s: %s", entry.get("title"), exc)
