"""Salidas del programa: streaming/grabación (FFmpeg), NDI, pantalla y monitor de audio."""
from __future__ import annotations

import ctypes
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from .core import SAMPLE_RATE, DriftControl, stretch
from .realtime import RealtimeThread

log = logging.getLogger("engine.output")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_FAILURE_WORDS = ("failed", "error", "invalid", "cannot", "unable", "refused")


def find_ffmpeg():
    """Mismo criterio que Studio y Analyzer: junto al ejecutable, en bin/ o en el PATH."""
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
    # base.parent: esta copia del motor vive en una subcarpeta y usa el bin/ de la suite.
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"     # en Linux, el del sistema (apt install ffmpeg)
    for candidate in (base / name, base / "bin" / name, base.parent / "bin" / name):
        if candidate.is_file():
            return str(candidate)
    return shutil.which("ffmpeg")


def new_recording_path():
    folder = Path.home() / "Videos" / "TopoPro Engine"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / time.strftime("grabacion_%Y%m%d_%H%M%S.mp4")


def new_snapshot_path(label="programa"):
    folder = Path.home() / "Pictures" / "TopoPro Engine"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S") + f"_{int(time.time() * 1000) % 1000:03d}"
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in label)[:40] or "captura"
    return folder / f"captura_{safe}_{stamp}.png"


def save_png(path, data, width, height):
    """Guarda una captura RGBA premultiplicada (como sale de la GPU) en PNG con alfa normal."""
    from PIL import Image
    pixels = np.frombuffer(data, np.uint8).reshape(height, width, 4).astype(np.float32)
    alpha = pixels[..., 3:4]
    pixels[..., :3] = np.where(alpha > 0, pixels[..., :3] * 255.0 / np.maximum(alpha, 1.0), 0.0)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.clip(pixels + 0.5, 0, 255).astype(np.uint8), "RGBA").save(str(path))


ENCODERS = {"x264": "CPU (x264)", "nvenc": "GPU NVIDIA (NVENC)", "amf": "GPU AMD (AMF)"}
if sys.platform.startswith("linux"):
    # Chip de video Intel (o AMD) por VAAPI: libera al procesador de comprimir el stream.
    ENCODERS["vaapi"] = "GPU Intel (VAAPI)"
_CODECS = {"x264": "libx264", "nvenc": "h264_nvenc", "amf": "h264_amf", "vaapi": "h264_vaapi"}
_working = {}
_working_lock = threading.Lock()


def vaapi_device():
    """El primer dispositivo de render de la placa de video (/dev/dri/renderD128), o None."""
    try:
        found = sorted(p for p in Path("/dev/dri").iterdir() if p.name.startswith("renderD"))
    except OSError:
        return None
    return str(found[0]) if found else None


def _vaapi_args(filters=""):
    """Sube los cuadros (NV12) a la placa: los filtros de recorte y escala van antes, en la CPU."""
    return ["-vaapi_device", vaapi_device() or "/dev/dri/renderD128",
            "-vf", (filters + "," if filters else "") + "format=nv12,hwupload"]


_LIBVA_FORCED = os.environ.get("LIBVA_DRIVER_NAME")     # si el que instala lo fijó, se respeta
_vaapi_setups = {}


def _vaapi_setup(ffmpeg, width, height, fps):
    """(driver, modo de control de kbps) con el que el chip comprime a ese tamaño, o None.

    Intel tiene dos drivers VAAPI y en Debian el nuevo (iHD) no controla los kbps en los chips
    de 2016-2018 (Wyse 5070, NUC viejos): abre, pero falla en cuanto se le pide un -b:v. El
    clásico (i965) sí. Por eso se prueba con kbps de verdad, al tamaño real, con los dos drivers."""
    key = (width, height, round(float(fps), 3))
    with _working_lock:
        if key in _vaapi_setups:
            return _vaapi_setups[key]
        found = None
        if vaapi_device() is not None:
            base = {k: v for k, v in os.environ.items() if k != "LIBVA_DRIVER_NAME"}
            drivers = [_LIBVA_FORCED] if _LIBVA_FORCED else [None, "i965"]
            for driver in drivers:
                env = dict(base, LIBVA_DRIVER_NAME=driver) if driver else base
                for mode, maxrate in (("CBR", "2000k"), ("VBR", "3000k")):
                    try:
                        result = subprocess.run(
                            [ffmpeg, "-v", "error", "-f", "lavfi", "-i", f"color=s={width}x{height}:r={float(fps):g}:d=0.5"]
                            + _vaapi_args()
                            + ["-c:v", "h264_vaapi", "-rc_mode", mode, "-b:v", "2000k", "-maxrate", maxrate,
                               "-bufsize", "4000k", "-g", "50", "-f", "null", "-"],
                            capture_output=True, timeout=20, creationflags=_NO_WINDOW, env=env)
                    except Exception:
                        continue
                    if result.returncode == 0:
                        found = (driver, mode)
                        break
                    log.debug("VAAPI %s/%s no sirve: %s", driver or "por defecto", mode,
                              result.stderr.decode("utf-8", "replace").strip()[-200:])
                if found:
                    break
            if found:
                log.info("Placa de video (VAAPI) a %dx%d: driver %s, kbps %s", width, height,
                         found[0] or "por defecto", found[1])
            else:
                log.warning("La placa de video no puede comprimir %dx%d con kbps fijos: se usa la CPU", width, height)
        _vaapi_setups[key] = found
        return found


def encoder_works(ffmpeg, encoder):
    """Prueba real de codificación: que el encoder figure en la lista no alcanza
    (un driver viejo o una placa de otra marca lo listan y después fallan al abrirlo)."""
    if encoder == "vaapi":
        return _vaapi_setup(ffmpeg, 854, 480, 25) is not None
    with _working_lock:
        if encoder not in _working:
            try:
                result = subprocess.run(
                    [ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=s=256x256:r=25:d=0.2",
                     "-c:v", _CODECS[encoder], "-f", "null", "-"],
                    capture_output=True, timeout=20, creationflags=_NO_WINDOW)
                _working[encoder] = result.returncode == 0
            except Exception:
                _working[encoder] = False
        return _working[encoder]


def resolve_encoder(ffmpeg, encoder):
    """El codificador elegido; "auto" usa la placa de video si esta PC tiene una que sirva
    (NVIDIA y, en Linux, Intel por VAAPI) y si no la CPU."""
    if encoder in ENCODERS:
        return encoder
    if ffmpeg:
        for candidate in ("nvenc", "vaapi"):
            if candidate in ENCODERS and encoder_works(ffmpeg, candidate):
                return candidate
    return "x264"


def safe_label(target):
    """El destino para el log, sin la clave del stream (lo que va después de la app en RTMP)."""
    text = str(target)
    scheme, sep, rest = text.partition("://")
    if not sep or scheme.lower() not in ("rtmp", "rtmps"):
        return text
    parts = rest.split("/")
    return f"{scheme}://" + "/".join(parts[:2] + (["****"] if len(parts) > 2 else []))


def stream_format(target):
    scheme = target.split("://", 1)[0].lower() if "://" in target else ""
    if scheme in ("rtmp", "rtmps"):
        return "flv"
    if scheme in ("srt", "udp", "rtp"):
        return "rtp_mpegts" if scheme == "rtp" else "mpegts"
    return None


# Calidad del stream (como "Streaming Quality" de vMix). "auto" / "" deja el valor del codificador.
PROFILES = ("auto", "baseline", "main", "high")
LEVELS = ("auto", "3.1", "4.0", "4.1", "4.2", "5.0", "5.1", "5.2")
PRESETS = {"x264": ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow"),
           "nvenc": ("p1", "p2", "p3", "p4", "p5", "p6", "p7"),
           "amf": ("speed", "balanced", "quality"), "vaapi": ()}
DEFAULT_PRESET = {"x264": "veryfast", "nvenc": "p4", "amf": None, "vaapi": None}
if sys.platform.startswith("linux"):
    # Servidores chicos (mini PC, nube): superfast gasta casi la mitad de CPU que veryfast y a 480p/720p
    # con los kbps de un stream la diferencia de imagen casi no se ve. Se puede elegir otro en la configuración.
    DEFAULT_PRESET["x264"] = "superfast"
ASPECTS = {"original": None, "16:9": 16 / 9, "4:3": 4 / 3, "1:1": 1.0, "9:16": 9 / 16}


# Tope de cada nivel H.264: macrobloques por segundo y por cuadro.
_LEVEL_LIMITS = {"3.1": (108000, 3600), "4.0": (245760, 8192), "4.1": (245760, 8192), "4.2": (522240, 8704),
                 "5.0": (589824, 22080), "5.1": (983040, 36864), "5.2": (2073600, 36864)}


def fit_level(level, width, height, fps):
    """El nivel pedido, o el primero más alto que admite ese tamaño y esos cuadros por segundo
    (1080p50/60 necesita 4.2: con uno menor el codificador no abre)."""
    blocks = ((width + 15) // 16) * ((height + 15) // 16)
    for name in LEVELS[max(1, LEVELS.index(level)):]:
        rate, size = _LEVEL_LIMITS[name]
        if blocks <= size and blocks * float(fps) <= rate:
            return name
    return "auto"


def video_filters(fmt, options):
    """Recorte centrado a la proporción pedida y escalado al tamaño de codificación.
    Devuelve los filtros y el tamaño final."""
    width, height = fmt.width, fmt.height
    filters = []
    ratio = ASPECTS.get(options.get("aspect"))
    if ratio and abs(ratio - width / height) > 0.01:
        if ratio < width / height:
            width = round(height * ratio / 2) * 2
        else:
            height = round(width / ratio / 2) * 2
        filters.append(f"crop={width}:{height}")
    wanted = (int(options.get("width") or 0) // 2 * 2, int(options.get("height") or 0) // 2 * 2)
    if min(wanted) > 0 and wanted != (width, height):
        filters.append(f"scale={wanted[0]}:{wanted[1]}")
        width, height = wanted
    return ",".join(filters), width, height


def encoder_args(ffmpeg, fmt, target, video_kbps=6000, audio_kbps=192, extra=(), encoder="auto", options=None):
    """Argumentos de FFmpeg; lo que el usuario pase en `extra` reemplaza al valor por defecto."""
    extra = list(extra)
    options = options or {}
    args = []
    filters, width, height = video_filters(fmt, options)
    gop = str(max(1, round(float(fmt.fps) * float(options.get("keyframe_seconds") or 2))))
    if not any(a in ("-c:v", "-codec:v", "-vcodec") for a in extra):
        rate = f"{video_kbps}k"
        choice = resolve_encoder(ffmpeg, encoder)
        setup = None
        if choice == "vaapi":
            setup = _vaapi_setup(ffmpeg, width, height, fmt.fps) if ffmpeg else None
            if setup is None:
                choice = "x264"         # el chip no puede a este tamaño: mejor CPU que un stream muerto
            elif setup[0]:
                os.environ["LIBVA_DRIVER_NAME"] = setup[0]      # lo hereda el ffmpeg de la salida
            elif not _LIBVA_FORCED:
                os.environ.pop("LIBVA_DRIVER_NAME", None)
        preset = options.get("preset") if options.get("preset") in PRESETS[choice] else DEFAULT_PRESET[choice]
        strict, nal, aligned = (bool(options.get(k)) for k in ("strict_cbr", "nal_cbr", "keyframe_aligned"))
        if choice == "nvenc":
            args += ["-c:v", "h264_nvenc", "-preset", preset, "-rc", "cbr", "-b:v", rate, "-g", gop]
            args += ["-cbr_padding", "1"] if strict else []
            args += ["-no-scenecut", "1"] if aligned else []
        elif choice == "amf":
            args += ["-c:v", "h264_amf", "-usage", "transcoding"] + (["-quality", preset] if preset else [])
            args += ["-rc", "cbr", "-b:v", rate, "-maxrate", rate, "-bufsize", rate, "-g", gop]
            args += ["-filler_data", "1"] if strict else []
            args += ["-enforce_hrd", "1"] if nal else []
        elif choice == "vaapi":
            user_filters = any(a in ("-vf", "-filter:v", "-filter_complex") for a in extra)
            args += _vaapi_args(filters) if not user_filters else _vaapi_args()[:2]
            filters = ""        # ya van en el -vf de arriba
            if setup[1] == "CBR":
                args += ["-c:v", "h264_vaapi", "-rc_mode", "CBR", "-b:v", rate, "-maxrate", rate,
                         "-bufsize", rate if strict or nal else f"{video_kbps * 2}k", "-g", gop]
            else:
                # VBR con techo: el máximo tiene que ser mayor que el promedio o el driver no abre.
                args += ["-c:v", "h264_vaapi", "-rc_mode", "VBR", "-b:v", rate, "-maxrate", f"{video_kbps * 3 // 2}k",
                         "-bufsize", f"{video_kbps * 2}k", "-g", gop]
        else:
            # Sin -tune zerolatency: obliga a x264 a codificar por franjas, mucho más lento a 50/60 fps.
            args += ["-c:v", "libx264", "-preset", preset, "-pix_fmt", "yuv420p", "-b:v", rate, "-maxrate", rate,
                     "-bufsize", rate if strict or nal else f"{video_kbps * 2}k", "-g", gop]
            args += ["-minrate", rate] if strict else []
            args += ["-nal-hrd", "cbr"] if nal else []
            args += ["-keyint_min", gop, "-sc_threshold", "0"] if aligned else []
        profile, level, threads = options.get("profile"), options.get("level"), int(options.get("threads") or 0)
        if profile in PROFILES[1:]:
            args += ["-profile:v", "constrained_baseline" if (choice, profile) in (("amf", "baseline"), ("vaapi", "baseline"))
                     else profile]
        if level in LEVELS[1:]:
            fitted = fit_level(level, width, height, fmt.fps)
            if fitted != level:
                log.warning("El nivel %s no alcanza para %dx%d a %.4g fps: se usa %s", level, width, height,
                            float(fmt.fps), fitted)
            args += ["-level:v", fitted] if fitted != "auto" else []
        if threads > 0:
            args += ["-threads", str(threads)]
    if filters and not any(a in ("-vf", "-filter:v", "-filter_complex") for a in extra):
        args += ["-vf", filters]
    if not any(a in ("-c:a", "-codec:a", "-acodec") for a in extra):
        args += ["-c:a", "aac", "-b:a", f"{audio_kbps}k"]
    args += extra
    container = stream_format(target)
    if container and "-f" not in extra:
        args += ["-f", container]
    return args


# Colchón del stream: un servidor RTMP o la ruta hasta él se traban unos segundos en horas pico
# (también le pasa a vMix con el mismo servidor). Con 1 segundo de cola esos cortes se vuelven
# cuadros perdidos; con este colchón se esperan y después FFmpeg los manda de corrido, porque
# lee la cola sin pausa. Se mide en memoria: a 1080p30 son unos 4 segundos, a 1080p60 unos 2.
STREAM_BUFFER_BYTES = 384 * 1024 * 1024


def stream_queue_frames(fmt):
    frame_bytes = fmt.width * fmt.height * 3 // 2           # NV12
    return max(round(float(fmt.fps)), STREAM_BUFFER_BYTES // frame_bytes)


class _QueuedOutput:
    """Base de las salidas con hilo propio: el render nunca espera a una salida lenta."""
    needs_nv12 = True

    def __init__(self, fmt, name, queue_frames=None):
        self.fmt = fmt
        self.name = name
        self.status = "iniciando"
        self.dropped = 0
        self.started = time.monotonic()     # para el contador "en el aire" (no se reinicia al reconectar)
        self._queue = queue.Queue(maxsize=queue_frames or max(8, round(float(fmt.fps))))
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run_realtime, daemon=True, name=name)
        self._thread.start()

    def _run_realtime(self):
        with RealtimeThread("Playback"):     # la salida tampoco puede esperar su turno
            self._run()

    def send(self, tick, sample_pos, nv12, audio):
        try:
            self._queue.put_nowait((tick, sample_pos, nv12, audio))
        except queue.Full:
            self.dropped += 1

    def close(self):
        self._stop.set()
        self._thread.join(timeout=8)

    def _next(self, timeout=0.5):
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None


class FFmpegOutput(_QueuedOutput):
    """Streaming (srt, rtmp, rtmps, udp, rtp...) o grabación a archivo.

    Video NV12 y audio PCM viajan multiplexados en NUT por la entrada estándar de
    un proceso FFmpeg, que codifica y envía. Un stream caído se reintenta solo.
    """

    def __init__(self, fmt, target, ffmpeg, kind="stream", video_kbps=6000, audio_kbps=192, extra=(),
                 encoder="auto", options=None):
        self.target = target
        self.label = safe_label(target)     # lo que va al log: sin la clave del stream
        self.kind = kind
        self._ffmpeg = ffmpeg
        self._settings = (video_kbps, audio_kbps, tuple(extra), encoder, dict(options or {}))
        self._errors = deque(maxlen=12)
        self._progress = {}             # último informe de -progress de FFmpeg
        super().__init__(fmt, f"{kind}:{self.label}", stream_queue_frames(fmt) if kind == "stream" else None)

    def _run(self):
        while not self._stop.is_set():
            try:
                self._session()
            except Exception as exc:
                # La causa suele ser la primera línea con un error; la última es solo la consecuencia.
                errors = list(self._errors)
                detail = next((line for line in errors if any(word in line.lower() for word in _FAILURE_WORDS)),
                              errors[-1] if errors else str(exc))
                self.status = f"error: {detail}"
                log.warning("Salida %s: %s", self.label, detail)
            if self.kind != "stream" or self._stop.is_set():
                break
            self._stop.wait(3.0)
        if not self.status.startswith("error"):
            self.status = "detenido"

    def _session(self):
        if not self._ffmpeg:
            raise RuntimeError("no se encontró ffmpeg.exe")
        fmt = self.fmt
        video_kbps, audio_kbps, extra, encoder, options = self._settings
        self._errors.clear()
        self._progress = {}
        command = [self._ffmpeg, "-hide_banner", "-loglevel", "warning", "-stats_period", "5", "-progress", "pipe:2",
                   "-y", "-f", "nut", "-i", "pipe:0"]
        command += encoder_args(self._ffmpeg, fmt, self.target, video_kbps, audio_kbps, extra, encoder, options)
        command.append(self.target)
        manual = any(a in ("-c:v", "-codec:v", "-vcodec") for a in extra)
        used = next((key for key, codec in _CODECS.items() if codec in command), "x264")
        log.info("Codificador de video: %s", "el de Parámetros FFmpeg" if manual else ENCODERS.get(used, used))
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                                   creationflags=_NO_WINDOW)
        threading.Thread(target=self._read_errors, args=(process,), daemon=True).start()
        container = None
        try:
            # Con el búfer por defecto (32 kB) cada cuadro sale en unos 100 pedacitos, y cada uno
            # tiene que esperar turno frente al render y la captura de títulos: con el motor
            # cargado la salida se atrasa y pierde cuadros. Con un búfer del tamaño del cuadro
            # sale de una sola vez.
            container = av.open(process.stdin, "w", format="nut",
                                buffer_size=fmt.width * fmt.height * 3 // 2 + 65536)
            video = container.add_stream("rawvideo", rate=fmt.fps)
            video.width, video.height, video.pix_fmt = fmt.width, fmt.height, "nv12"
            audio = container.add_stream("pcm_s16le", rate=SAMPLE_RATE)
            audio.layout = "stereo"
            first = None
            reported, warned = self.dropped, 0.0
            diagnosis = _Diagnosis(self, video_kbps + audio_kbps)
            while not self._stop.is_set():
                diagnosis.maybe_log()
                item = self._next()
                if item is None:
                    if process.poll() is not None:
                        raise RuntimeError("FFmpeg terminó")
                    continue
                started = time.perf_counter()
                diagnosis.queue_peak = max(diagnosis.queue_peak, self._queue.qsize() + 1)
                tick, sample_pos, nv12, samples = item
                if first is None:
                    first = (tick, sample_pos)
                frame = av.VideoFrame.from_ndarray(
                    np.frombuffer(nv12, np.uint8).reshape(fmt.height * 3 // 2, fmt.width), format="nv12")
                frame.pts = tick - first[0]
                frame.time_base = 1 / Fraction(fmt.fps)
                pcm = (samples * 32767.0).astype(np.int16).reshape(1, -1)
                block = av.AudioFrame.from_ndarray(pcm, format="s16", layout="stereo")
                block.sample_rate = SAMPLE_RATE
                block.pts = sample_pos - first[1]
                block.time_base = Fraction(1, SAMPLE_RATE)
                prepared = time.perf_counter()
                # mux escribe en la tubería de FFmpeg: si tarda, es FFmpeg el que no está leyendo.
                for packet in video.encode(frame):
                    container.mux(packet)
                for packet in audio.encode(block):
                    container.mux(packet)
                diagnosis.add(prepared - started, time.perf_counter() - prepared)
                self.status = "activo" if not self.dropped else f"activo, {self.dropped} cuadros perdidos"
                if self.dropped != reported and time.monotonic() - warned > 5.0:
                    # La cola se llena cuando FFmpeg no da abasto (CPU) o la red no deja salir el bitrate.
                    log.warning("Salida %s: %d cuadros perdidos (codificación o red lentas)", self.label, self.dropped)
                    reported, warned = self.dropped, time.monotonic()
        finally:
            for closer in ((container.close if container else None), process.stdin.close):
                try:
                    closer and closer()
                except Exception:
                    pass
            try:
                process.wait(timeout=6)
            except subprocess.TimeoutExpired:
                process.kill()

    def _read_errors(self, process):
        progress = {}
        for line in process.stderr:
            text = line.decode("utf-8", "replace").strip()
            key, sep, value = text.partition("=")
            if sep and _PROGRESS_KEY.fullmatch(key) and " " not in value:
                progress[key] = value
                if key == "progress":           # cierra un informe completo
                    progress["at"] = time.monotonic()
                    self._progress, progress = progress, {}
            elif text:
                self._errors.append(text)
                log.debug("ffmpeg: %s", text)


_PROGRESS_KEY = re.compile(r"[a-z0-9_]+")


class _Diagnosis:
    """Resumen periódico de una salida para saber por qué se pierden cuadros.

    Separa el tiempo que el hilo de la salida pasa preparando cada cuadro (CPU de esta PC)
    del que pasa esperando que FFmpeg lea la tubería (FFmpeg frenado por el codificador o por
    la red), y suma lo que FFmpeg informa que salió de verdad en ese intervalo.
    """
    EVERY = 60.0            # con cuadros perdidos
    QUIET_EVERY = 600.0     # sin pérdidas, para tener con qué comparar

    def __init__(self, output, expected_kbps):
        self.output, self.expected_kbps = output, expected_kbps
        self.frame_seconds = 1.0 / float(output.fmt.fps)
        self._reset(time.monotonic(), output.dropped)
        self._ffmpeg_before = (self._start, 0, 0)     # FFmpeg recién arrancado: nada escrito todavía

    def _reset(self, now, dropped):
        self._start, self._dropped = now, dropped
        self._ffmpeg_before = self._ffmpeg_now()
        self.frames, self.prepare, self.blocked, self.blocked_peak, self.queue_peak = 0, 0.0, 0.0, 0.0, 0

    def add(self, prepare, blocked):
        self.frames += 1
        self.prepare += prepare
        self.blocked += blocked
        self.blocked_peak = max(self.blocked_peak, blocked)

    def maybe_log(self):
        now = time.monotonic()
        lost = self.output.dropped - self._dropped
        if now - self._start < (self.EVERY if lost else self.QUIET_EVERY):
            return
        window = now - self._start
        sent, speed = self._ffmpeg_window()
        prepare_ms = self.prepare / self.frames * 1000 if self.frames else 0.0
        blocked_share = self.blocked / window
        short = sent != "?" and float(sent) < self.expected_kbps * 0.85
        if lost and blocked_share > 0.2 and short:
            cause = f"la red o el servidor no aceptan el bitrate: salieron {sent} de {self.expected_kbps} kbps"
        elif lost and blocked_share > 0.2:
            cause = "FFmpeg no lee a tiempo: la red/servidor se trabó o el codificador no da abasto"
        elif lost and prepare_ms > self.frame_seconds * 1000 * 0.6:
            cause = "esta PC tarda en preparar cada cuadro (CPU ocupada)"
        elif lost:
            cause = "cortes breves; sin una causa dominante en el intervalo"
        else:
            cause = "sin pérdidas"
        log.info("Diagnóstico %s: %d perdidos en %.0f s | esperando a FFmpeg %.1f s (%.0f %%, máx %.2f s) | "
                 "preparación %.1f ms/cuadro | cola máx %d/%d | FFmpeg: salida %s kbps (pedido %d), velocidad %s | %s",
                 self.output.label, lost, window, self.blocked, blocked_share * 100, self.blocked_peak, prepare_ms,
                 self.queue_peak, self.output._queue.maxsize, sent, self.expected_kbps, speed, cause)
        failures = [line for line in self.output._errors if any(word in line.lower() for word in _FAILURE_WORDS)]
        if lost and failures:
            log.info("Último error de FFmpeg: %s", failures[-1])
        self._reset(now, self.output.dropped)

    def _ffmpeg_now(self):
        report = self.output._progress
        try:
            return report["at"], int(report["total_size"]), int(report["out_time_us"])
        except (KeyError, ValueError):
            return None

    def _ffmpeg_window(self):
        """kbps realmente escritos y velocidad (1.00x = tiempo real) desde el resumen anterior."""
        before, current = self._ffmpeg_before, self._ffmpeg_now()
        if before is None or current is None or current[0] <= before[0]:
            return "?", "?"
        elapsed = current[0] - before[0]
        kbps = (current[1] - before[1]) * 8 / 1000 / elapsed
        speed = (current[2] - before[2]) / 1_000_000 / elapsed
        return f"{kbps:.0f}", f"{speed:.2f}x"


# ---------------------------------------------------------------- NDI
class _NdiSendCreate(ctypes.Structure):
    _fields_ = [("p_ndi_name", ctypes.c_char_p), ("p_groups", ctypes.c_char_p),
                ("clock_video", ctypes.c_bool), ("clock_audio", ctypes.c_bool)]


class _NdiVideoFrame(ctypes.Structure):
    _fields_ = [("xres", ctypes.c_int), ("yres", ctypes.c_int), ("FourCC", ctypes.c_uint32),
                ("frame_rate_N", ctypes.c_int), ("frame_rate_D", ctypes.c_int),
                ("picture_aspect_ratio", ctypes.c_float), ("frame_format_type", ctypes.c_int),
                ("timecode", ctypes.c_int64), ("p_data", ctypes.c_void_p),
                ("line_stride_in_bytes", ctypes.c_int), ("p_metadata", ctypes.c_char_p),
                ("timestamp", ctypes.c_int64)]


class _NdiAudioFrame(ctypes.Structure):
    _fields_ = [("sample_rate", ctypes.c_int), ("no_channels", ctypes.c_int), ("no_samples", ctypes.c_int),
                ("timecode", ctypes.c_int64), ("p_data", ctypes.c_void_p)]


NDI_NOTICE = "NDI® es una marca registrada de Vizrt NDI AB."
NDI_URL = "https://ndi.video"

_NDI_NV12 = 0x3231564E            # 'NV12'
_NDI_PROGRESSIVE = 1
_NDI_SYNTHESIZE = 0x7FFFFFFFFFFFFFFF


def find_ndi_library():
    if os.name != "nt":
        # Linux: libndi.so del NDI SDK (instalar_engine_debian.sh explica cómo ponerla).
        folders = [os.environ.get("NDI_RUNTIME_DIR_V6"), os.environ.get("NDI_RUNTIME_DIR_V5"),
                   "/usr/local/lib", "/usr/lib", "/usr/lib/x86_64-linux-gnu", "/opt/ndi/lib"]
        for folder in filter(None, folders):
            for name in ("libndi.so.6", "libndi.so.5", "libndi.so"):
                if (Path(folder) / name).is_file():
                    return str(Path(folder) / name)
        return None
    for variable in ("NDI_RUNTIME_DIR_V6", "NDI_RUNTIME_DIR_V5", "NDI_RUNTIME_DIR_V4", "NDI_RUNTIME_DIR_V3"):
        folder = os.environ.get(variable)
        if folder and (Path(folder) / "Processing.NDI.Lib.x64.dll").is_file():
            return str(Path(folder) / "Processing.NDI.Lib.x64.dll")
    return None


class NdiOutput(_QueuedOutput):
    def __init__(self, fmt, name="TopoPro Engine"):
        self.source_name = name
        super().__init__(fmt, f"ndi:{name}")

    def _run(self):
        path = find_ndi_library()
        if not path:
            self.status = f"error: falta instalar NDI Runtime / NDI Tools ({NDI_URL})"
            log.warning("NDI: no está instalado el NDI Runtime en esta PC.")
            return
        try:
            lib = ctypes.CDLL(path)
            lib.NDIlib_send_create.restype = ctypes.c_void_p
            lib.NDIlib_send_create.argtypes = [ctypes.POINTER(_NdiSendCreate)]
            lib.NDIlib_send_send_video_v2.argtypes = [ctypes.c_void_p, ctypes.POINTER(_NdiVideoFrame)]
            lib.NDIlib_util_send_send_audio_interleaved_32f.argtypes = [ctypes.c_void_p, ctypes.POINTER(_NdiAudioFrame)]
            lib.NDIlib_send_destroy.argtypes = [ctypes.c_void_p]
            if not lib.NDIlib_initialize():
                raise RuntimeError("la CPU no es compatible con NDI")
            sender = lib.NDIlib_send_create(ctypes.byref(
                _NdiSendCreate(self.source_name.encode("utf-8"), None, False, False)))
            if not sender:
                raise RuntimeError("no se pudo crear el emisor NDI")
        except Exception as exc:
            self.status = f"error: {exc}"
            log.warning("NDI: %s", exc)
            return
        fmt = self.fmt
        self.status = "activo"
        try:
            while not self._stop.is_set():
                item = self._next()
                if item is None:
                    continue
                _, _, nv12, samples = item
                data = (ctypes.c_char * len(nv12)).from_buffer_copy(nv12)
                lib.NDIlib_send_send_video_v2(sender, ctypes.byref(_NdiVideoFrame(
                    fmt.width, fmt.height, _NDI_NV12, fmt.fps.numerator, fmt.fps.denominator,
                    fmt.width / fmt.height, _NDI_PROGRESSIVE, _NDI_SYNTHESIZE,
                    ctypes.cast(data, ctypes.c_void_p), fmt.width, None, 0)))
                pcm = np.ascontiguousarray(samples, np.float32)
                lib.NDIlib_util_send_send_audio_interleaved_32f(sender, ctypes.byref(_NdiAudioFrame(
                    SAMPLE_RATE, 2, len(pcm), _NDI_SYNTHESIZE, pcm.ctypes.data_as(ctypes.c_void_p))))
        finally:
            lib.NDIlib_send_destroy(sender)
            self.status = "detenido"


# ---------------------------------------------------------------- audio local
class AudioMonitor:
    """Audio del programa por la placa de sonido (acompaña a la salida de pantalla)."""
    needs_nv12 = False
    name = "audio"
    TARGET = SAMPLE_RATE * 60 // 1000     # colchón de 60 ms
    LIMIT = SAMPLE_RATE * 250 // 1000

    def __init__(self):
        import sounddevice
        self.status = "activo"
        self._lock = threading.Lock()
        self._chunks = deque()
        self._buffered = 0
        self._primed = False
        self._drift = DriftControl(self.TARGET / SAMPLE_RATE, self.TARGET / SAMPLE_RATE / 3, self.LIMIT / SAMPLE_RATE)
        self._stream = sounddevice.OutputStream(samplerate=SAMPLE_RATE, channels=2, dtype="float32",
                                                callback=self._callback)
        self._stream.start()

    def send(self, tick, sample_pos, nv12, audio):
        with self._lock:
            # El reloj de la placa no es el del motor: el bloque se achica o se estira apenas para
            # que el colchón se mantenga, sin cortes. Solo si se pasa del límite se recorta.
            if self._primed:
                wanted = self._drift.amount(self._buffered / SAMPLE_RATE, len(audio))
                if wanted is not None and wanted != len(audio):
                    audio = stretch(audio, max(1, 2 * len(audio) - wanted))
            self._chunks.append(audio)
            self._buffered += len(audio)
            while self._buffered > self.LIMIT and len(self._chunks) > 1:
                self._buffered -= len(self._chunks.popleft())

    def _callback(self, out, frames, when, status):
        out.fill(0.0)
        with self._lock:
            if not self._primed:
                if self._buffered < self.TARGET:
                    return
                self._primed = True
            filled = 0
            while filled < frames and self._chunks:
                chunk = self._chunks[0]
                used = min(len(chunk), frames - filled)
                out[filled:filled + used] = chunk[:used]
                filled += used
                self._buffered -= used
                if used == len(chunk):
                    self._chunks.popleft()
                else:
                    self._chunks[0] = chunk[used:]
            if filled < frames:
                self._primed = False

    def close(self):
        try:
            self._stream.stop()
            self._stream.close()
        except Exception:
            pass
        self.status = "detenido"
