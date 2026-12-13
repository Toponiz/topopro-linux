"""Entrada NDI®: busca fuentes en la red y recibe su video y audio con el NDI Runtime.

NDI® es una marca registrada de Vizrt NDI AB (https://ndi.video). El motor no trae
el SDK ni el Runtime: usa el Runtime que el usuario instala desde ndi.video.
"""
from __future__ import annotations

import ctypes
import logging
import threading
import time

import numpy as np

from .core import SAMPLE_RATE, AudioFifo, DriftControl, RgbaFrame, stretch
from .outputs import _NdiVideoFrame, find_ndi_library

log = logging.getLogger("engine.ndi")

NDI_PREFIX = "ndi://"           # ndi://NOMBRE-PC (Fuente)
MISSING_RUNTIME = "falta instalar NDI Runtime / NDI Tools (https://ndi.video)"
AUDIO_TARGET = 0.06     # colchón de audio en espera (segundos)
AUDIO_BAND = 0.03       # diferencia con el colchón que se tolera sin corregir
AUDIO_JUMP = 0.3        # más de esto en espera: se salta al colchón de una vez


class _FindCreate(ctypes.Structure):
    _fields_ = [("show_local_sources", ctypes.c_bool), ("p_groups", ctypes.c_char_p),
                ("p_extra_ips", ctypes.c_char_p)]


class _Source(ctypes.Structure):
    _fields_ = [("p_ndi_name", ctypes.c_char_p), ("p_url_address", ctypes.c_char_p)]


class _RecvCreate(ctypes.Structure):
    _fields_ = [("source_to_connect_to", _Source), ("color_format", ctypes.c_int),
                ("bandwidth", ctypes.c_int), ("allow_video_fields", ctypes.c_bool),
                ("p_ndi_recv_name", ctypes.c_char_p)]


class _AudioFrame(ctypes.Structure):
    _fields_ = [("sample_rate", ctypes.c_int), ("no_channels", ctypes.c_int), ("no_samples", ctypes.c_int),
                ("timecode", ctypes.c_int64), ("p_data", ctypes.c_void_p),
                ("channel_stride_in_bytes", ctypes.c_int), ("p_metadata", ctypes.c_char_p),
                ("timestamp", ctypes.c_int64)]


_RGBX_RGBA = 2
_BANDWIDTH_HIGHEST = 100
_FRAME_VIDEO, _FRAME_AUDIO, _FRAME_ERROR = 1, 2, 4

_lib = None
_lib_lock = threading.Lock()


def load_library():
    """El NDI Runtime ya inicializado, o None si no está instalado."""
    global _lib
    with _lib_lock:
        if _lib is None:
            path = find_ndi_library()
            if not path:
                return None
            lib = ctypes.CDLL(path)
            lib.NDIlib_find_create_v2.restype = ctypes.c_void_p
            lib.NDIlib_find_create_v2.argtypes = [ctypes.POINTER(_FindCreate)]
            lib.NDIlib_find_wait_for_sources.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            lib.NDIlib_find_get_current_sources.restype = ctypes.POINTER(_Source)
            lib.NDIlib_find_get_current_sources.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
            lib.NDIlib_find_destroy.argtypes = [ctypes.c_void_p]
            lib.NDIlib_recv_create_v3.restype = ctypes.c_void_p
            lib.NDIlib_recv_create_v3.argtypes = [ctypes.POINTER(_RecvCreate)]
            lib.NDIlib_recv_capture_v2.argtypes = [ctypes.c_void_p, ctypes.POINTER(_NdiVideoFrame),
                                                   ctypes.POINTER(_AudioFrame), ctypes.c_void_p, ctypes.c_uint32]
            lib.NDIlib_recv_free_video_v2.argtypes = [ctypes.c_void_p, ctypes.POINTER(_NdiVideoFrame)]
            lib.NDIlib_recv_free_audio_v2.argtypes = [ctypes.c_void_p, ctypes.POINTER(_AudioFrame)]
            lib.NDIlib_recv_destroy.argtypes = [ctypes.c_void_p]
            if not lib.NDIlib_initialize():
                raise RuntimeError("la CPU no es compatible con NDI")
            _lib = lib
        return _lib


def list_ndi_sources(wait_seconds=3.0):
    """Nombres de las fuentes NDI visibles en la red; None si falta el Runtime."""
    lib = load_library()
    if lib is None:
        return None
    finder = lib.NDIlib_find_create_v2(ctypes.byref(_FindCreate(True, None, None)))
    if not finder:
        return []
    try:
        names, deadline = [], time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            lib.NDIlib_find_wait_for_sources(finder, 500)
            count = ctypes.c_uint32(0)
            sources = lib.NDIlib_find_get_current_sources(finder, ctypes.byref(count))
            names = [sources[i].p_ndi_name.decode("utf-8", "replace") for i in range(count.value)]
        return sorted(names)
    finally:
        lib.NDIlib_find_destroy(finder)


class NdiProducer:
    """Fuente NDI en vivo: muestra el último cuadro recibido y entrega su audio a 48 kHz estéreo."""
    live = True
    duration = None
    position = 0.0
    ended = False

    def __init__(self, source):
        self.path = str(source)
        self.name = self.path[len(NDI_PREFIX):] if self.path.startswith(NDI_PREFIX) else self.path
        self.loop = False
        self.error = None
        self._lock = threading.Lock()
        self._frame = None
        self._fifo = AudioFifo()
        self._pos = 0
        self._drift = DriftControl(AUDIO_TARGET, AUDIO_BAND, AUDIO_JUMP)
        self._stop = threading.Event()
        threading.Thread(target=self._run, daemon=True, name="ndi-recv").start()

    # ---- lado del motor ----
    @property
    def ready(self):
        return self._frame is not None

    def receive(self, count, advance=True):
        with self._lock:
            # El reloj de la fuente no es el del motor: se corrige de a poco, sin chasquidos.
            take = self._drift.amount((self._fifo.end - self._pos) / SAMPLE_RATE, count)
            if take is None:
                self._pos, take = self._fifo.end - int(AUDIO_TARGET * SAMPLE_RATE), count
            audio = stretch(self._fifo.take(self._pos, take), count)
            self._pos += take
            return self._frame, audio if advance else None

    def remaining(self):
        return None

    def seek(self, seconds):
        pass

    def close(self):
        self._stop.set()

    # ---- hilo de recepción ----
    def _run(self):
        try:
            lib = load_library()
        except Exception as exc:
            lib, self.error = None, str(exc)
        if lib is None:
            self.error = self.error or MISSING_RUNTIME
            log.warning("NDI: %s", self.error)
            return
        settings = _RecvCreate(_Source(self.name.encode("utf-8"), None), _RGBX_RGBA, _BANDWIDTH_HIGHEST,
                               False, b"TopoPro Engine")
        receiver = lib.NDIlib_recv_create_v3(ctypes.byref(settings))
        if not receiver:
            self.error = "no se pudo crear el receptor NDI"
            log.warning("NDI: %s (%s)", self.error, self.name)
            return
        video, audio = _NdiVideoFrame(), _AudioFrame()
        try:
            while not self._stop.is_set():
                kind = lib.NDIlib_recv_capture_v2(receiver, ctypes.byref(video), ctypes.byref(audio), None, 500)
                if kind == _FRAME_VIDEO:
                    try:
                        self._take_video(video)
                    finally:
                        lib.NDIlib_recv_free_video_v2(receiver, ctypes.byref(video))
                elif kind == _FRAME_AUDIO:
                    try:
                        self._take_audio(audio)
                    finally:
                        lib.NDIlib_recv_free_audio_v2(receiver, ctypes.byref(audio))
                elif kind == _FRAME_ERROR:
                    self.error = "se perdió la conexión con la fuente NDI"
                    time.sleep(0.5)
        finally:
            lib.NDIlib_recv_destroy(receiver)

    def _take_video(self, frame):
        stride = frame.line_stride_in_bytes or frame.xres * 4
        if not frame.p_data or frame.xres <= 0 or frame.yres <= 0 or stride % 4:
            return
        raw = ctypes.string_at(frame.p_data, stride * frame.yres)
        data = np.frombuffer(raw, np.uint8)
        with self._lock:
            self._frame = RgbaFrame(data, frame.xres, frame.yres, stride // 4)
            self.error = None

    def _take_audio(self, frame):
        channels, samples = frame.no_channels, frame.no_samples
        if not frame.p_data or channels <= 0 or samples <= 0:
            return
        stride = frame.channel_stride_in_bytes // 4 or samples
        planar = np.ctypeslib.as_array(ctypes.cast(frame.p_data, ctypes.POINTER(ctypes.c_float)),
                                       shape=(channels * stride,)).reshape(channels, stride)[:, :samples]
        stereo = np.stack([planar[0], planar[1 if channels > 1 else 0]], axis=1).astype(np.float32)
        if frame.sample_rate and frame.sample_rate != SAMPLE_RATE:
            length = max(1, round(samples * SAMPLE_RATE / frame.sample_rate))
            where = np.linspace(0, samples - 1, length)
            stereo = np.stack([np.interp(where, np.arange(samples), stereo[:, c]) for c in (0, 1)],
                              axis=1).astype(np.float32)
        with self._lock:
            self._fifo.push(max(self._fifo.end, self._pos), stereo)
