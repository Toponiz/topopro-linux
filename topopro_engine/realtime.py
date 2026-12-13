"""Prioridades de Windows para lo que no puede atrasarse (render y salidas).

Lo mismo que hacen los mezcladores comerciales: el proceso un escalón por encima de lo normal,
los hilos críticos en prioridad máxima y registrados en el servicio multimedia de Windows
(MMCSS), y el temporizador del sistema a 1 ms. En otros sistemas no hace nada.
"""
from __future__ import annotations

import ctypes
import logging
import sys

log = logging.getLogger("engine.realtime")

_WINDOWS = sys.platform == "win32"
_ABOVE_NORMAL_PRIORITY_CLASS = 0x8000
_THREAD_PRIORITY_HIGHEST = 2


def raise_process_priority():
    """Proceso en "por encima de lo normal": gana frente a otros programas sin ahogar a Windows."""
    if not _WINDOWS:
        return False
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    ok = bool(kernel32.SetPriorityClass(ctypes.c_void_p(kernel32.GetCurrentProcess()), _ABOVE_NORMAL_PRIORITY_CLASS))
    if not ok:
        log.warning("No se pudo subir la prioridad del proceso")
    return ok


class RealtimeThread:
    """Usar con `with` dentro del hilo: prioridad máxima + MMCSS mientras dura el bloque."""

    def __init__(self, task="Playback"):
        self.task = task
        self._mmcss = None
        self._timer = False

    def __enter__(self):
        if not _WINDOWS:
            return self
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentThread.restype = ctypes.c_void_p
        if not kernel32.SetThreadPriority(ctypes.c_void_p(kernel32.GetCurrentThread()), _THREAD_PRIORITY_HIGHEST):
            log.warning("No se pudo subir la prioridad del hilo %s", self.task)
        try:
            avrt = ctypes.windll.avrt
            avrt.AvSetMmThreadCharacteristicsW.restype = ctypes.c_void_p
            index = ctypes.c_ulong(0)
            self._mmcss = avrt.AvSetMmThreadCharacteristicsW(self.task, ctypes.byref(index)) or None
        except (OSError, AttributeError):
            self._mmcss = None
        if self._mmcss is None:
            log.warning("MMCSS no disponible: el hilo sigue solo con prioridad alta")
        try:
            self._timer = ctypes.windll.winmm.timeBeginPeriod(1) == 0
        except (OSError, AttributeError):
            self._timer = False
        return self

    def __exit__(self, *exc):
        if not _WINDOWS:
            return False
        if self._mmcss is not None:
            ctypes.windll.avrt.AvRevertMmThreadCharacteristics(ctypes.c_void_p(self._mmcss))
        if self._timer:
            ctypes.windll.winmm.timeEndPeriod(1)
        return False
