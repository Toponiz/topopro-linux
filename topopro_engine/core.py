"""Tipos base del motor: formatos de video, cuadros y cola de audio."""
from __future__ import annotations

import itertools
import math
from collections import deque
from dataclasses import dataclass, replace
from fractions import Fraction

import numpy as np

SAMPLE_RATE = 48000


@dataclass(frozen=True)
class VideoFormat:
    name: str
    width: int
    height: int
    fps: Fraction

    def samples(self, tick: int) -> int:
        """Muestras de audio del cuadro `tick` (cadencia exacta, sirve para 29.97/59.94)."""
        num, den = self.fps.numerator, self.fps.denominator
        return (tick + 1) * SAMPLE_RATE * den // num - tick * SAMPLE_RATE * den // num


FORMATS = {f.name: f for f in (
    # SD panorámico (854x480, 16:9): para equipos chicos o conexiones lentas.
    VideoFormat("480p25", 854, 480, Fraction(25)),
    VideoFormat("720p25", 1280, 720, Fraction(25)),
    VideoFormat("720p50", 1280, 720, Fraction(50)),
    VideoFormat("720p5994", 1280, 720, Fraction(60000, 1001)),
    VideoFormat("1080p25", 1920, 1080, Fraction(25)),
    VideoFormat("1080p2997", 1920, 1080, Fraction(30000, 1001)),
    VideoFormat("1080p30", 1920, 1080, Fraction(30)),
    VideoFormat("1080p50", 1920, 1080, Fraction(50)),
    VideoFormat("1080p5994", 1920, 1080, Fraction(60000, 1001)),
    VideoFormat("1080p60", 1920, 1080, Fraction(60)),
)}
DEFAULT_FORMAT = "1080p25"

_uid = itertools.count(1)


class YuvFrame:
    """Cuadro YUV 4:2:0 de 8 bits tal como sale de FFmpeg; se sube sin copiar."""
    kind = "yuv"

    def __init__(self, av_frame):
        self.uid = next(_uid)
        self.av = av_frame
        self.width, self.height = av_frame.width, av_frame.height
        luma, chroma = av_frame.planes[0], av_frame.planes[1]
        self.spec = ("yuv", luma.line_size, luma.height, chroma.line_size, chroma.height)
        self.scale0 = _uv_scale(self.width, luma.line_size)
        self.scale1 = _uv_scale((self.width + 1) // 2, chroma.line_size)
        self.matrix = "709" if self.height >= 720 else "601"

    def planes(self):
        return self.av.planes[:3]


class RgbaFrame:
    """Cuadro de 4 canales: RGBA sin premultiplicar (imágenes) o BGRA premultiplicado (HTML)."""
    kind = "rgba"

    def __init__(self, data, width, height, stride_px=None, premultiplied=False, bgra=False, keep=None):
        self.uid = next(_uid)
        self.data = data
        self.width, self.height = width, height
        stride_px = stride_px or width
        self.premultiplied = premultiplied
        self.spec = ("rgba", stride_px, height, bgra)
        self.scale0 = _uv_scale(width, stride_px)
        self._keep = keep


class ColorFrame:
    kind = "color"

    def __init__(self, r, g, b, a=1.0):
        self.uid = next(_uid)
        self.color = (r, g, b, a)
        self.width = self.height = 1


def _uv_scale(width, stride):
    # El relleno de línea de FFmpeg queda fuera del área muestreada.
    return 1.0 if stride == width else (width - 0.5) / stride


@dataclass
class Draw:
    frame: object
    opacity: float = 1.0
    fill: tuple = (0.0, 0.0, 1.0, 1.0)   # x, y, escala x, escala y (0..1 del cuadro)
    crop: tuple = (0.0, 0.0, 1.0, 1.0)   # izquierda, arriba, derecha, abajo
    clip: tuple = (0.0, 0.0, 1.0, 1.0)   # zona del cuadro de salida donde se ve (barridos)
    key: tuple = None                    # chroma: (r, g, b, tolerancia, suavizado, derrame)
    cc: tuple = None                     # corrección de color para el shader (ver engine.cc_uniforms)
    children: list = None                # capas de una composición; se dibujan juntas y luego como una sola
    group: object = None                 # identificador de la composición dentro del tick


def place(draw, rect):
    """Lleva un dibujo pensado para el cuadro entero al rectángulo `rect` (x, y, ancho, alto)."""
    x, y, w, h = rect
    fx, fy, fw, fh = draw.fill
    return replace(draw, fill=(x + fx * w, y + fy * h, fw * w, fh * h))


def box_layout(ratio, box, cover):
    """Ubica una fuente dentro de una caja sin deformarla.

    `ratio` es la proporción de la fuente relativa a la del canal (1 = la misma).
    Devuelve (fill, crop): con `cover` la fuente llena la caja y se recorta lo que
    sobra; sin él entra entera y quedan bandas.
    """
    x, y, w, h = box
    if w <= 0 or h <= 0:
        return (x, y, 0.0, 0.0), (0.0, 0.0, 1.0, 1.0)
    relative = ratio / (w / h)
    if (relative > 1.0) == cover:
        fw, fh = w * relative, h
    else:
        fw, fh = w, h / relative
    fx, fy = x + (w - fw) / 2.0, y + (h - fh) / 2.0
    crop = (max(0.0, (x - fx) / fw), max(0.0, (y - fy) / fh),
            min(1.0, (x + w - fx) / fw), min(1.0, (y + h - fy) / fh))
    return (fx, fy, fw, fh), crop


class AudioFifo:
    """Cola de audio estéreo float32 direccionada por posición absoluta de muestra.

    El productor ubica cada bloque según su marca de tiempo, así un hueco en el
    archivo se vuelve silencio y un solapamiento se recorta: el audio nunca se
    corre respecto del video.
    """
    TOLERANCE = 960  # 20 ms: diferencias menores se consideran continuas

    def __init__(self):
        self._chunks = deque()
        self.start = 0
        self.end = 0

    def clear(self, pos=0):
        self._chunks.clear()
        self.start = self.end = pos

    def push(self, pos, data):
        gap = pos - self.end
        if gap > self.TOLERANCE:
            if self._chunks:
                self._chunks.append(np.zeros((gap, 2), np.float32))
            else:
                self.start = pos
            self.end = pos
        elif gap < -self.TOLERANCE:
            data = data[-gap:]
        if len(data):
            self._chunks.append(data)
            self.end += len(data)

    def take(self, pos, count):
        out = np.zeros((count, 2), np.float32)
        while self._chunks and self.start + len(self._chunks[0]) <= pos:
            self.start += len(self._chunks.popleft())
        if self._chunks and self.start < pos:
            self._chunks[0] = self._chunks[0][pos - self.start:]
            self.start = pos
        offset = max(0, self.start - pos)
        while offset < count and self._chunks:
            chunk = self._chunks[0]
            used = min(len(chunk), count - offset)
            out[offset:offset + used] = chunk[:used]
            offset += used
            self.start += used
            if used == len(chunk):
                self._chunks.popleft()
            else:
                self._chunks[0] = chunk[used:]
        if not self._chunks:
            self.start = self.end
        return out


class DriftControl:
    """Mantiene una cola en vivo cerca de su colchón sin saltos ni chasquidos.

    El reloj de una fuente en vivo (stream, cámara, NDI, placa de sonido) nunca coincide exacto
    con el del motor: lo que hay en espera crece o se vacía de a poco. En vez de saltar o cortar,
    se consume un poco más o un poco menos de audio por cuadro (como máximo STEP) y ese bloque se
    estira al tamaño del cuadro: un cambio de tono de décimas de por ciento no se oye. Solo una
    diferencia enorme (`jump`) se corrige de golpe.
    """
    STEP = 0.004    # 0,4 %: alcanza de sobra para la deriva de cualquier reloj real

    def __init__(self, target, band, jump):
        self.target, self.band, self.jump = target, band, jump     # segundos
        self._correcting = False

    def amount(self, lead, count):
        """Muestras a consumir para entregar `count`, según lo que hay en espera (`lead`, en
        segundos). None: la cola está tan adelantada que conviene ir directo al colchón."""
        if lead > self.jump:
            self._correcting = False
            return None
        error = lead - self.target
        # Histéresis: empieza a corregir fuera de la banda y sigue hasta acercarse al colchón.
        if abs(error) > self.band:
            self._correcting = True
        elif abs(error) < self.band / 3:
            self._correcting = False
        if not self._correcting:
            return count
        step = max(1, round(count * self.STEP))
        return count + step if error > 0 else max(1, count - step)


def stretch(audio, count):
    """Lleva un bloque estéreo a `count` muestras (interpolación lineal)."""
    if audio is None or len(audio) == count:
        return audio
    if len(audio) < 2:
        return np.zeros((count, 2), np.float32)
    where = np.linspace(0.0, len(audio) - 1, count)
    index = np.arange(len(audio))
    return np.stack([np.interp(where, index, audio[:, c]) for c in (0, 1)], axis=1).astype(np.float32)


class MediaDelay:
    """Retardo de imagen y de audio de una entrada, para emparejar fuentes desfasadas
    (una cámara cuyo audio llega por otro lado, un NDI con la imagen atrasada...)."""

    def __init__(self):
        self._frames = deque()
        self._audio = None

    def video(self, frame, ticks):
        """El cuadro de hace `ticks` cuadros (mientras se llena, el más viejo que haya)."""
        if ticks <= 0:
            self._frames.clear()
            return frame
        if frame is not None:
            self._frames.append(frame)
        while len(self._frames) > ticks + 1:
            self._frames.popleft()
        return self._frames[0] if self._frames else frame

    def audio(self, block, samples):
        """El bloque atrasado `samples` muestras (al principio, silencio)."""
        if samples <= 0:
            self._audio = None
            return block
        if block is None:
            return None
        held = self._audio if self._audio is not None else np.zeros((0, 2), np.float32)
        if len(held) < samples:         # recién activado o se alargó el retardo: se agrega silencio
            held = np.concatenate([np.zeros((samples - len(held), 2), np.float32), held])
        elif len(held) > samples:       # se acortó: se descarta lo más viejo
            held = held[len(held) - samples:]
        joined = np.concatenate([held, block])
        self._audio = joined[len(block):]
        return joined[:len(block)]


def peak_db(samples):
    """Pico por canal en dBFS (piso -60)."""
    if samples is None or not len(samples):
        return (-60.0, -60.0)
    peaks = np.abs(samples).max(axis=0)
    return tuple(max(-60.0, 20.0 * math.log10(float(p))) if p > 1e-6 else -60.0 for p in peaks)
