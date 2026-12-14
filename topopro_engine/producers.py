"""Productores: decodifican una fuente y entregan un cuadro y su audio por tick."""
from __future__ import annotations

import gc
import logging
import os
import re
import subprocess
import threading
import time
from collections import deque
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

from .core import SAMPLE_RATE, AudioFifo, ColorFrame, DriftControl, RgbaFrame, YuvFrame, stretch

log = logging.getLogger("engine.producer")

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tga", ".tif", ".tiff", ".webp", ".gif"}
MAX_FRAMES = 8          # cuadros decodificados en espera (archivos)
IDLE_FRAMES = 2         # en espera mientras la entrada no corre (no está al aire): arranca igual al instante
MAX_LIVE_FRAMES = 60    # tope para fuentes en vivo; al pasarlo se descarta lo viejo
AUDIO_AHEAD = SAMPLE_RATE // 4   # audio que tiene que haber leído por delante de la reproducción
MAX_FRAMES_AUDIO = 80   # tope de cuadros en espera mientras se busca ese audio...
AUDIO_WAIT_BYTES = 128 * 1024 * 1024    # ...y de memoria: 80 cuadros RGBA de 1080p serían 660 MB
# Hilos de cada decodificador según lo que pesa el video (ancho x alto x cuadros por segundo). Cada
# hilo guarda sus propios cuadros: con uno por núcleo, un stinger ProRes 1080p ocupaba ~290 MB solo
# por estar precargado. Con 2 hilos ese mismo archivo se decodifica a 120 cuadros/s (necesita 30).
DECODER_THREADS = ((1.0, 2), (2.0, 3), (4.0, 4))    # (hasta N veces 1080p30, hilos); más que eso: 6
LIVE_TARGET = 0.2       # colchón de una fuente en vivo: absorbe la llegada a tirones de la red
LIVE_BAND = 0.1         # diferencia con el colchón que se tolera sin corregir
LIVE_JUMP = 1.0         # adelanto a partir del cual se salta de golpe en vez de corregir de a poco
CAPTURE_PREFIX = "dshow://"     # cámara o capturadora: dshow://video=Nombre[:audio=Nombre]
STALL_SECONDS = 4.0     # fuente en vivo sin datos nuevos este tiempo: se considera caída
OPEN_GRACE = 15.0       # lo que puede tardar en abrir una conexión (el timeout de red es de 10 s)
LIVE_READ_TIMEOUT = 4.0     # segundos sin datos que cortan una lectura en vivo
RETRY_DELAYS = (1.0, 2.0, 5.0, 10.0)    # espera entre reintentos; después sigue cada 10 s
GRAPHS_BEFORE_COLLECT = 16  # filtros de PyAV soltados antes de liberarlos con una limpieza de memoria


LINUX = os.name != "nt"


def linux_capture_devices():
    """Linux: [(/dev/videoN, nombre)] de las capturadoras (V4L2). Cada placa crea varios
    /dev/video; el de captura es el de índice 0."""
    found = []
    for node in sorted(Path("/sys/class/video4linux").glob("video*"),
                       key=lambda p: int(re.sub(r"\D", "", p.name) or 0)):
        try:
            if (node / "index").read_text().strip() not in ("", "0"):
                continue
            name = (node / "name").read_text().strip()
        except OSError:
            name = node.name
        found.append((f"/dev/{node.name}", name))
    return found


def list_capture_devices(ffmpeg):
    """Cámaras, capturadoras y entradas de audio de esta PC: ([video], [audio])."""
    if LINUX:
        # Audio de capturadora todavía no en Linux: el sonido va por SRT/RTMP/NDI o por archivo.
        return [path for path, _ in linux_capture_devices()], []
    found = {"video": [], "audio": []}
    if not ffmpeg:
        return [], []
    try:
        result = subprocess.run([ffmpeg, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                                capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        return [], []
    for line in result.stderr.decode("utf-8", "replace").splitlines():
        match = re.search(r'"(.+)" \((video|audio)\)', line)
        if match and match.group(1) not in found[match.group(2)]:
            found[match.group(2)].append(match.group(1))
    return found["video"], found["audio"]


# "  vcodec=mjpeg  min s=1920x1080 fps=30 max s=1920x1080 fps=30" / "  pixel_format=yuyv422  min s=... fps=5 ..."
_FORMAT_LINE = re.compile(r"(vcodec|pixel_format)=(\S+)\s+min s=(\d+)x(\d+) fps=([\d.]+)\s+max s=(\d+)x(\d+) fps=([\d.]+)")
_capture_formats_cache = {}


def parse_capture_formats(text):
    """Formatos que ofrece una cámara o capturadora (salida de ffmpeg -list_options true):
    [{"kind": "vcodec"|"pixel_format", "value", "width", "height", "min_fps", "max_fps"}]."""
    formats = []
    for match in _FORMAT_LINE.finditer(text):
        kind, value, w1, h1, f1, w2, h2, f2 = match.groups()
        entry = {"kind": kind, "value": value, "width": int(w2), "height": int(h2),
                 "min_fps": float(f1), "max_fps": float(f2)}
        if entry not in formats:
            formats.append(entry)
    return formats


# "[video4linux2,v4l2 @ 0x..] Compressed:       mjpeg :          Motion-JPEG : 1920x1080 1280x720"
_V4L2_LINE = re.compile(r"(Compressed|Raw)\s*:\s*(\S+)\s*:.*?:[ \t]*((?:\d+x\d+[ \t]*)+)$", re.M)


def parse_v4l2_formats(text):
    """Formatos de una capturadora V4L2 (ffmpeg -f v4l2 -list_formats all). V4L2 no dice los
    cuadros por segundo en esa lista: lo comprimido se toma hasta 60 y lo crudo de más de 480p,
    hasta 10 (lo que suele dar el USB), así se prefiere MJPEG a tamaño grande."""
    formats = []
    for kind, value, sizes in _V4L2_LINE.findall(text):
        for size in sizes.split():
            width, height = (int(v) for v in size.split("x"))
            fast = kind == "Compressed" or width * height <= 640 * 480
            entry = {"kind": "vcodec" if kind == "Compressed" else "pixel_format", "value": value,
                     "width": width, "height": height, "min_fps": 1.0, "max_fps": 60.0 if fast else 10.0}
            if entry not in formats:
                formats.append(entry)
    return formats


def list_capture_formats(ffmpeg, device):
    """Formatos de video de un dispositivo DirectShow (se consulta una vez por dispositivo)."""
    if not ffmpeg or not device:
        return []
    if device in _capture_formats_cache:
        return _capture_formats_cache[device]
    try:
        if LINUX:
            result = subprocess.run([ffmpeg, "-hide_banner", "-f", "v4l2", "-list_formats", "all", "-i", device],
                                    capture_output=True, timeout=15)
            formats = parse_v4l2_formats(result.stderr.decode("utf-8", "replace"))
        else:
            result = subprocess.run([ffmpeg, "-hide_banner", "-f", "dshow", "-list_options", "true", "-i", f"video={device}"],
                                    capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            formats = parse_capture_formats(result.stderr.decode("utf-8", "replace"))
    except Exception:
        return []
    if formats:
        _capture_formats_cache[device] = formats
    return formats


def choose_capture_format(formats, width, height, fps):
    """El formato de captura que mejor sirve al canal (width x height a fps cuadros).

    Sin pedir formato, DirectShow abre el que la capturadora tenga por defecto: muchas dan 1080p
    sin comprimir (YUY2) a 5 o 10 cuadros por segundo por el ancho de banda del USB, y la imagen
    sale a saltos ("robótica"), mientras que en MJPEG o a 720p sí dan 30/60. Se elige, en orden:
    que llegue a los cuadros del canal, el tamaño del canal (o el más cercano), los cuadros, y
    entre iguales sin comprimir antes que MJPEG (menos trabajo y sin pérdida)."""
    if not formats:
        return None
    def size_gap(f):
        return abs(f["width"] * f["height"] - width * height)

    fast = [f for f in formats if f["max_fps"] >= fps * 0.98]
    if fast:
        best = min(fast, key=lambda f: (size_gap(f), f["kind"] != "pixel_format"))
    else:       # ninguno llega: el que más cuadros dé, y de esos el de tamaño más cercano
        best = min(formats, key=lambda f: (-f["max_fps"], size_gap(f), f["kind"] != "pixel_format"))
    rate = fps if best["min_fps"] - 0.01 <= fps <= best["max_fps"] + 0.01 else best["max_fps"]
    options = {"video_size": f"{best['width']}x{best['height']}", "framerate": f"{rate:g}"}
    options["vcodec" if best["kind"] == "vcodec" else "pixel_format"] = best["value"]
    return options


class AudioConverter:
    """Pasa el audio a 48 kHz estéreo float, como av.AudioResampler pero con un filtro de un
    solo hilo: el de PyAV arranca un grupo de hilos por remuestreador que, por un ciclo de
    referencias, queda vivo después de cerrar cada archivo o conexión (unos 12 por vez)."""

    def __init__(self):
        self._graph = None
        self._key = None

    def resample(self, frame):
        key = (frame.format.name, frame.layout.name, frame.sample_rate)
        if key != self._key:
            graph = av.filter.Graph()
            _single_thread(graph)
            nodes = [graph.add_abuffer(sample_rate=frame.sample_rate, format=frame.format.name,
                                       layout=frame.layout.name, channels=len(frame.layout.channels),
                                       time_base=frame.time_base),
                     graph.add("aresample", str(SAMPLE_RATE)),
                     graph.add("aformat", "sample_fmts=flt:channel_layouts=stereo"),
                     graph.add("abuffersink")]
            for a, b in zip(nodes, nodes[1:]):
                a.link_to(b)
            graph.configure()
            self._graph, self._key = graph, key
        self._graph.push(frame)
        chunks = []
        while True:
            try:
                chunks.append(self._graph.pull())
            except (BlockingIOError, EOFError, av.error.FFmpegError):
                return chunks


def decoder_threads(width, height, fps):
    """Hilos del decodificador según el peso del video, medido en "1080p a 30 cuadros"."""
    load = (width or 1920) * (height or 1080) * (fps or 30.0) / (1920 * 1080 * 30.0)
    return next((threads for limit, threads in DECODER_THREADS if load <= limit + 0.01), 6)


def _single_thread(graph):
    """Filtro sin hilos propios. PyAV viejo (el 14 de Debian, que usa el FFmpeg del sistema) no
    tiene la opción: ahí el filtro queda con los hilos de fábrica, que también anda."""
    try:
        graph.threads = 1
    except AttributeError:
        pass


_hw = {"checked": False, "accel": None, "logged": False}


def _hwaccel():
    """Linux: decodificar los videos en el chip de video (VAAPI: Intel/AMD) en vez de la CPU.
    Los cuadros vuelven a memoria ya decodificados (NV12), así que lo demás no cambia. Si el
    chip no puede con un archivo (perfil raro, 10 bits...), FFmpeg sigue por software.
    TOPOPRO_DECODIFICAR_PLACA=0 en /etc/default/topopro-engine lo apaga."""
    if not _hw["checked"]:
        _hw["checked"] = True
        if LINUX and os.environ.get("TOPOPRO_DECODIFICAR_PLACA", "1") != "0":
            try:
                from av.codec.hwaccel import HWAccel, hwdevices_available
                devices = sorted(p for p in Path("/dev/dri").glob("renderD*"))
                if "vaapi" in hwdevices_available() and devices:
                    _hw["accel"] = HWAccel(device_type="vaapi", device=str(devices[0]),
                                           allow_software_fallback=True)
                else:
                    log.info("Sin decodificación por placa de video (VAAPI no disponible)")
            except Exception as exc:
                log.info("Sin decodificación por placa de video: %s", exc)
    return _hw["accel"]


def _protocol_options(path):
    """Opciones de FFmpeg según el protocolo. UDP: puerto compartido (al reconectar, la conexión
    nueva abre aunque la vieja todavía no lo soltó: medido, vuelve en 0,3 s en vez de 2 s) y un
    desborde momentáneo del búfer no corta la conexión."""
    if path.lower().startswith("udp://"):
        return {"reuse": "1", "overrun_nonfatal": "1", "fifo_size": "100000"}
    return None


def _relay_command(ffmpeg, url):
    """ffmpeg recibe la señal (p. ej. SRT, que el FFmpeg que trae PyAV no tiene) y la pasa tal cual,
    sin recodificar, en MPEG-TS por la salida estándar: el motor la lee de ahí como de un archivo."""
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-fflags", "+nobuffer",
            "-i", url, "-map", "0", "-c", "copy", "-f", "mpegts", "pipe:1"]


class _PipeReader:
    """La salida de ffmpeg vista sólo para leer: sin seek, PyAV no intenta moverse en un caño (falla)."""

    def __init__(self, stream):
        self._stream = stream

    def read(self, size=-1):
        return self._stream.read(size)


def _hide_secrets(text):
    return re.sub(r"(passphrase|passwd|password)=[^&\s]+", r"\1=******", str(text))


def _attached_picture(stream):
    try:
        return bool(stream.disposition & av.stream.Disposition.attached_pic)
    except Exception:
        return False


class FFmpegProducer:
    """Archivo o URL decodificado en un hilo propio.

    La línea de tiempo de reproducción es la cantidad de muestras de audio ya
    entregadas; cada cuadro y cada bloque de audio se ubica en esa línea por su
    marca de tiempo, de modo que video y audio quedan sincronizados aunque el
    archivo tenga otra cadencia que el canal.
    """

    def __init__(self, path, loop=False, live=False, start=0.0, capture=None):
        self.path = str(path)
        # Cámara o capturadora: (ffmpeg, ancho, alto, cuadros del canal) para pedirle el formato justo.
        self.capture = capture
        self.loop = loop
        self.live = live
        self.duration = None
        self.fps = 25.0
        self.error = None
        self.ended = False
        self._cond = threading.Condition()
        self._frames = deque()          # (línea de tiempo, tiempo de archivo, cuadro)
        self._fifo = AudioFifo()
        self._pos = 0                   # muestras entregadas
        self._current = None
        self._file_time = 0.0
        self._file_start = 0.0
        self._audio_offset = 0.0        # si el archivo no abre, receive() igual tiene que poder correr
        self._show_first = True
        self._opened = False
        self._has_video = False
        self._has_audio = False
        self._eof = False
        self._parked = False
        self._end_tl = None
        self._seek_req = start if start > 0 else None
        self._stop = False
        self._drift = DriftControl(LIVE_TARGET, LIVE_BAND, LIVE_JUMP)
        self._graph = None
        self._resampler = None
        self._retired = 0               # filtros soltados desde la última limpieza de memoria
        self._idle = True               # nadie lo está reproduciendo: decodifica solo IDLE_FRAMES por adelantado
        self._frame_bytes = 0           # tamaño de un cuadro decodificado (para el tope de memoria)
        self.received = 0               # bloques que llegaron de la fuente: si no cambia, la fuente está trabada
        # Puntos de entrada y salida (MarkIn/MarkOut de vMix), en segundos del archivo: el clip
        # empieza, termina y vuelve a empezar (en loop) ahí. mark_out None = hasta el final.
        self.mark_in = max(0.0, float(start))
        self.mark_out = None
        self._past_out = False          # el decodificador ya llegó al punto de salida
        # Velocidad (SetRate de vMix): 1 = normal. Fuera de 1 el clip va sin sonido, como una repetición.
        self.rate = 1.0
        self._thread = threading.Thread(target=self._run, daemon=True, name="decode")
        self._thread.start()

    # ---- lado del motor (hilo de render) ----
    def receive(self, count, advance=True):
        with self._cond:
            if self._show_first and self._frames:
                _, self._file_time, self._current = self._frames[0]
                self._show_first = False
            if self._idle == advance:
                self._idle = not advance
                self._cond.notify_all()         # empezó a correr: que decodifique su colchón completo
            if not advance or not self._opened:
                return self._current, None
            timeline = self._pos / SAMPLE_RATE
            take = count if self.live or self.rate == 1.0 else max(1, round(count * self.rate))
            if self.live:
                take = self._live_amount(timeline, count)
                timeline = self._pos / SAMPLE_RATE
            if self._has_video:
                if not self._frames and not self._eof:
                    return self._current, None      # sin datos: se espera sin perder sincronía
                while self._frames and self._frames[0][0] <= timeline + 1e-4:
                    _, self._file_time, self._current = self._frames.popleft()
            elif self._fifo.end <= self._pos and not self._eof:
                return self._current, None
            else:
                self._file_time = self._file_start + self._audio_offset + timeline
            audio = self._fifo.take(self._pos, take)
            if take != count and not self.live:
                audio = np.zeros((count, 2), np.float32)    # acelerado o en cámara lenta: sin sonido
            else:
                audio = stretch(audio, count)
            self._pos += take
            if self._eof and not self._frames and self._end_tl is not None \
                    and self._pos / SAMPLE_RATE >= self._end_tl - 1e-3:
                self.ended = True
            self._cond.notify_all()
            return self._current, audio

    def _live_amount(self, timeline, count):
        """Muestras a consumir en este cuadro para que la fuente en vivo no acumule retardo ni se
        quede sin datos (su reloj no es el del motor). Con el candado tomado."""
        if self._has_video:
            if not self._frames:
                return count
            newest = self._frames[-1][0]
        else:
            newest = self._fifo.end / SAMPLE_RATE
        take = self._drift.amount(newest - timeline, count)
        if take is None:
            # Muy adelantada (por ejemplo, al reconectar): se salta al colchón de una vez.
            self._pos = max(self._pos, int((newest - LIVE_TARGET) * SAMPLE_RATE))
            return count
        return take

    @property
    def ready(self):
        return self._current is not None or bool(self._frames)

    @property
    def position(self):
        return max(0.0, self._file_time - self._file_start)

    def remaining(self):
        """Segundos reales que faltan para el final (o el punto de salida), a la velocidad actual."""
        if self.loop or self.live or not self.duration:
            return None
        end = min(self.duration, self.mark_out) if self.mark_out is not None else self.duration
        return max(0.0, end - self.position) / self.rate

    def set_marks(self, mark_in, mark_out):
        """Puntos de entrada y salida en segundos del archivo (mark_out None = hasta el final)."""
        with self._cond:
            self.mark_in, self.mark_out = max(0.0, float(mark_in)), mark_out
            self._cond.notify_all()

    def seek(self, seconds):
        with self._cond:
            self._seek_req = max(0.0, float(seconds))
            self._show_first = True
            # Ya no está terminado: si no, el cuadro siguiente (antes de que el hilo de decodificación
            # atienda el pedido) lo vería en el final, lo pausaría y repetiría el "al terminar".
            self.ended = self._eof = False
            self._end_tl = None
            self._cond.notify_all()

    def close(self):
        with self._cond:
            self._stop = True
            self._cond.notify_all()
        self._stop_relay()

    _relay = None           # ffmpeg que recibe la señal cuando PyAV no tiene el protocolo (SRT)
    relay_error = None

    def _stop_relay(self):
        """Cierra el ffmpeg intermediario: suelta el puerto (un SRT en escucha) y destraba la lectura."""
        relay, self._relay = self._relay, None
        if relay is not None and relay.poll() is None:
            try:
                relay.kill()
            except OSError:
                pass

    def _open_relay(self):
        from .outputs import find_ffmpeg
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            raise RuntimeError("para recibir esta señal hace falta ffmpeg (en Linux: apt install ffmpeg)")
        relay = subprocess.Popen(_relay_command(ffmpeg, self.path), stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._relay = relay
        if self._stop:                 # se cerró mientras arrancaba
            self._stop_relay()
            raise RuntimeError("cerrado")

        def errors():
            for line in relay.stderr:
                text = line.decode("utf-8", "replace").strip()
                if text:
                    self.relay_error = _hide_secrets(text)
                    log.warning("Entrada %s: %s", _hide_secrets(self.path), self.relay_error)
        threading.Thread(target=errors, daemon=True, name="relay-errores").start()
        log.info("Entrada %s: se recibe por ffmpeg (el FFmpeg de PyAV no tiene ese protocolo)", _hide_secrets(self.path))
        return av.open(_PipeReader(relay.stdout), format="mpegts")

    # ---- hilo de decodificación ----
    def _run(self):
        container = None
        try:
            container = self._open()
            self._decode(container)
        except Exception as exc:
            # El tiempo de espera de una lectura en vivo llega como "Immediate exit requested".
            self.error = ("no llegan datos" if "Immediate exit requested" in str(exc)
                          else str(exc) or type(exc).__name__)
            if self.relay_error:            # lo que dijo ffmpeg explica mejor (p. ej. clave de SRT equivocada)
                self.error = self.relay_error
            log.warning("No se pudo reproducir %s: %s", _hide_secrets(self.path), self.error)
        finally:
            if container is not None:
                try:
                    container.close()
                except Exception:
                    pass
            self._stop_relay()
            with self._cond:
                self._eof = True
                self._opened = True
                if self._end_tl is None:
                    self._end_tl = self._pos / SAMPLE_RATE

    def _open(self):
        if self.path.startswith(CAPTURE_PREFIX):
            container = self._open_capture(self.path[len(CAPTURE_PREFIX):])
        else:
            # En vivo: hasta 10 s para abrir, y 4 s sin datos en una lectura la cortan. Así una
            # conexión trabada suelta pronto el puerto que necesita la reconexión.
            try:
                container = None
                accel = _hwaccel()
                if accel is not None:
                    try:
                        container = av.open(self.path, timeout=(10, LIVE_READ_TIMEOUT) if self.live else None,
                                            options=_protocol_options(self.path), hwaccel=accel)
                    except av.error.ProtocolNotFoundError:
                        raise
                    except Exception as exc:
                        log.warning("No se pudo abrir %s con la placa de video (%s): se usa la CPU",
                                    _hide_secrets(self.path), exc)
                if container is None:
                    container = av.open(self.path, timeout=(10, LIVE_READ_TIMEOUT) if self.live else None,
                                        options=_protocol_options(self.path))
            except av.error.ProtocolNotFoundError:
                if "://" not in self.path:
                    raise
                container = self._open_relay()
        video = next((s for s in container.streams.video if not _attached_picture(s)), None)
        audio = next(iter(container.streams.audio), None)
        if video is None and audio is None:
            raise ValueError("el archivo no tiene video ni audio")
        if video is not None:
            rate = video.average_rate or video.guessed_rate
            if rate:
                self.fps = float(rate)
            video.thread_type = "AUTO"
            video.codec_context.thread_count = decoder_threads(video.codec_context.width,
                                                               video.codec_context.height, self.fps)
            if getattr(video.codec_context, "is_hwaccel", False) and not _hw["logged"]:
                _hw["logged"] = True
                log.info("Los videos se decodifican en la placa de video (VAAPI)")
        self._frame_dur = 1.0 / self.fps
        self._streams = [s for s in (video, audio) if s is not None]
        self._stream_tb = video.time_base if video is not None else None
        self.duration = container.duration / 1_000_000 if container.duration else None
        self._file_start = (container.start_time or 0) / 1_000_000
        self._audio_offset = 0.0
        with self._cond:
            self._has_video = video is not None
            self._has_audio = audio is not None
            self._opened = True
        return container

    def _open_capture(self, device):
        """Abre la cámara o capturadora pidiéndole el formato que mejor sirve al canal; si el
        dispositivo no lo acepta, la abre con el que tenga por defecto."""
        if LINUX:
            return self._open_v4l2(device)
        base = {"rtbufsize": "256M"}
        chosen = None
        if self.capture:
            ffmpeg, width, height, fps = self.capture
            name = device.split(":audio=")[0]
            name = name[len("video="):] if name.startswith("video=") else None
            chosen = choose_capture_format(list_capture_formats(ffmpeg, name), width, height, fps)
        if chosen:
            try:
                container = av.open(device, format="dshow", options={**base, **chosen})
                log.info("Captura %s: %s", device, " ".join(f"{k}={v}" for k, v in chosen.items()))
                return container
            except Exception as exc:
                log.warning("La captura %s no aceptó %s (%s): se abre con su formato por defecto", device, chosen, exc)
        return av.open(device, format="dshow", options=base)

    def _open_v4l2(self, device):
        """Linux: dshow://video=/dev/video0 (la misma forma que en Windows, así Switch y la API
        no cambian). El audio de la capturadora todavía no se toma."""
        path = device.split(":audio=")[0]
        path = path[len("video="):] if path.startswith("video=") else path
        if ":audio=" in device:
            log.info("Captura %s: el audio de capturadora todavía no se toma en Linux", path)
        chosen = None
        if self.capture:
            ffmpeg, width, height, fps = self.capture
            chosen = choose_capture_format(list_capture_formats(ffmpeg, path), width, height, fps)
        if chosen:
            options = {"video_size": chosen["video_size"], "framerate": chosen["framerate"],
                       "input_format": chosen.get("vcodec") or chosen.get("pixel_format")}
            try:
                container = av.open(path, format="v4l2", options=options)
                log.info("Captura %s: %s", path, " ".join(f"{k}={v}" for k, v in options.items()))
                return container
            except Exception as exc:
                log.warning("La captura %s no aceptó %s (%s): se abre con su formato por defecto", path, options, exc)
        return av.open(path, format="v4l2")

    def _full(self):
        if self.live:
            return False
        if self._has_video:
            if len(self._frames) < (IDLE_FRAMES if self._idle else MAX_FRAMES):
                return False
            # En muchos archivos el audio viene en tandas (0,3 s o más) detrás del video: si la
            # lectura frena apenas se junta el video, el audio de ese momento todavía no se leyó
            # y sale un hueco de silencio (chasquido). Se sigue leyendo hasta tenerlo por delante,
            # también en espera (para que arranque sin silencio), con un tope en memoria.
            limit = MAX_FRAMES_AUDIO
            if self._frame_bytes:
                limit = max(MAX_FRAMES, min(MAX_FRAMES_AUDIO, AUDIO_WAIT_BYTES // self._frame_bytes))
            return (not self._has_audio or self._fifo.end - self._pos >= AUDIO_AHEAD
                    or len(self._frames) >= limit)
        return self._fifo.end - self._pos > SAMPLE_RATE

    def _decode(self, container):
        self._begin(container, None, 0.0)
        while True:
            with self._cond:
                while not self._stop and self._seek_req is None and (self._parked or self._full()):
                    self._cond.wait(0.25)
                if self._stop:
                    return
                request, self._seek_req = self._seek_req, None
                if request is not None:
                    self._frames.clear()
                    self._fifo.clear(self._pos)
                    self._eof = self._parked = self.ended = False
                    self._end_tl = None
                    base = self._pos / SAMPLE_RATE
            if request is not None:
                self._begin(container, self._file_start + request, base)
                continue
            try:
                packet = next(self._demux)
            except StopIteration:
                self._finish(container)
                continue
            try:
                for frame in packet.decode():
                    self._handle(frame)
            except av.error.InvalidDataError:
                continue
            if self._past_out:
                self._finish(container)     # llegó al punto de salida: como el final del archivo

    def _begin(self, container, target, base):
        """Empieza un tramo: `target` (tiempo de archivo) queda en `base` de la línea de tiempo."""
        if target is not None:
            container.seek(int(target * 1_000_000), backward=True, any_frame=False)
        self._drop_before = target if target is not None else float("-inf")
        self._audio_offset = (target - self._file_start - base) if target is not None else -base
        self._ref = None
        self._pending = []
        self._retire_graph()
        self._graph_key = None
        # El remuestreador se reutiliza en cada vuelta y en cada salto (recrearlo dejaba un filtro
        # de PyAV vivo por vuelta); si cambia el formato del audio, él mismo arma otro filtro.
        if self._resampler is None:
            self._resampler = AudioConverter()
        self._demux = container.demux(self._streams)
        self._past_out = False
        self._base = base
        self._last_tl = None
        self._last_ft = None

    def _finish(self, container):
        if self._graph is not None:
            try:
                self._graph.push(None)
                for out in self._pull():
                    self._push_video(out)
            except Exception:
                pass
        if self._has_video:
            end = self._base if self._last_tl is None else self._last_tl + self._frame_dur
        else:
            end = self._fifo.end / SAMPLE_RATE
        if self.loop and not self.live and end - self._base > 0.01:
            self._begin(container, self._file_start + self.mark_in, end)     # el loop vuelve al punto de entrada
            return
        with self._cond:
            self._eof = self._parked = True
            self._end_tl = end

    def _handle(self, frame):
        if isinstance(frame, av.VideoFrame):
            if not self._has_video:
                return
            if frame.time is not None and frame.time < self._drop_before - self._frame_dur / 2:
                return
            for out in self._filter(frame):
                self._push_video(out)
        else:
            for chunk in self._resampler.resample(frame):
                when = chunk.time if chunk.pts is not None else None
                self._push_audio(when, chunk.to_ndarray().reshape(-1, 2))

    def _filter(self, frame):
        """Desentrelaza si hace falta y deja el cuadro en yuv420p o rgba.

        Un video progresivo que ya viene en yuv420p (lo normal en MP4/H.264) pasa directo: cada
        filtro de PyAV queda en un ciclo de referencias que solo se libera con una limpieza
        completa de memoria, y el desentrelazador arranca hilos propios."""
        key = (frame.width, frame.height, frame.format.name)
        if key != self._graph_key:
            fmt = frame.format
            rgb = fmt.is_rgb or "pal" in fmt.name or any(c.is_alpha for c in fmt.components)
            self._retire_graph()
            self._graph_key = key
            if not rgb and fmt.name == "yuv420p" and not frame.interlaced_frame:
                return [frame]
            graph = av.filter.Graph()
            _single_thread(graph)   # sin hilos propios del filtro: ya corre en el de decodificación
            nodes = [graph.add_buffer(width=frame.width, height=frame.height, format=fmt,
                                      time_base=frame.time_base or self._stream_tb or Fraction(1, 1000))]
            # NV12 progresivo (lo que devuelve la placa de video): solo cambia el orden de los
            # planos; el desentrelazador sobra y en un procesador chico cuesta.
            if not rgb and not (fmt.name == "nv12" and not frame.interlaced_frame):
                nodes.append(graph.add("yadif", "mode=0:deint=1"))
            nodes.append(graph.add("format", "pix_fmts=" + ("rgba" if rgb else "yuv420p")))
            nodes.append(graph.add("buffersink"))
            for a, b in zip(nodes, nodes[1:]):
                a.link_to(b)
            graph.configure()
            self._graph = graph
        if self._graph is None:
            return [frame]
        self._graph.push(frame)
        return self._pull()

    def _retire_graph(self):
        """Suelta el filtro y el remuestreador viejos. Como quedan en un ciclo de referencias, cada
        tanto se los libera con una limpieza de memoria: en este hilo, nunca en el del render."""
        if self._graph is not None:
            self._retired += 1
            self._graph = None
        if self._retired >= GRAPHS_BEFORE_COLLECT:
            self._retired = 0
            started = time.perf_counter()
            gc.collect()
            spent = (time.perf_counter() - started) * 1000
            if spent > 20:
                log.info("Limpieza de memoria tras %d filtros: %.0f ms", GRAPHS_BEFORE_COLLECT, spent)

    def _pull(self):
        frames = []
        while True:
            try:
                frames.append(self._graph.pull())
            except (BlockingIOError, EOFError, av.error.FFmpegError):
                return frames

    def _out_point(self):
        """Tiempo de archivo del punto de salida, o None."""
        return None if self.mark_out is None or self.live else self._file_start + self.mark_out

    def _push_video(self, out):
        file_time = out.time
        if file_time is None:
            file_time = self._file_start if self._last_ft is None else self._last_ft + self._frame_dur
        out_point = self._out_point()
        if out_point is not None and file_time >= out_point - self._frame_dur / 2:
            self._past_out = True
            return
        if self._ref is None:
            self._ref = file_time
            pending, self._pending = self._pending, []
            for when, data in pending:
                self._push_audio(when, data)
        timeline = self._base + (file_time - self._ref)
        frame = RgbaFrame(out.planes[0], out.width, out.height, out.planes[0].line_size // 4, keep=out) \
            if out.format.name == "rgba" else YuvFrame(out)
        pixels = out.width * out.height
        self._frame_bytes = pixels * 4 if out.format.name == "rgba" else pixels * 3 // 2
        self._last_tl, self._last_ft = timeline, file_time
        with self._cond:
            if self.live and len(self._frames) >= MAX_LIVE_FRAMES:
                self._frames.popleft()
            self._frames.append((timeline, file_time, frame))
            self.received += 1

    def _push_audio(self, when, data):
        out_point = self._out_point()
        if out_point is not None and when is not None:
            keep = round((out_point - when) * SAMPLE_RATE)      # lo que pasa del punto de salida no suena
            if keep <= 0:
                if not self._has_video:
                    self._past_out = True       # sin video, el audio marca la salida
                return
            data = data[:keep]
        if self._ref is None:
            if self._has_video:
                if len(self._pending) < 500:
                    self._pending.append((when, data))
                return
            self._ref = max(when, self._drop_before) if when is not None else 0.0
        base_pos = round(self._base * SAMPLE_RATE)
        pos = self._fifo.end if when is None else round((self._base + when - self._ref) * SAMPLE_RATE)
        if pos < base_pos:
            if base_pos - pos >= len(data):
                return
            data = data[base_pos - pos:]
            pos = base_pos
        with self._cond:
            self._fifo.push(pos, data)
            self.received += 1


class ReconnectingProducer:
    """Fuente en vivo (stream o cámara) que se reconecta sola.

    Si la fuente da error, termina o deja de mandar datos, al aire queda su último cuadro (con
    silencio) mientras se prueba otra conexión, cada vez con más espera. La conexión nueva
    reemplaza a la vieja recién cuando ya trae datos: el reintento nunca se ve en negro.
    """
    live = True
    loop = False
    duration = None
    ended = False       # una fuente en vivo no termina: se cae y se reconecta
    position = 0.0

    def __init__(self, path, factory=None, clock=time.monotonic):
        self.path = str(path)
        self._factory = factory or (lambda: FFmpegProducer(self.path, live=True))
        self._clock = clock
        self._lock = threading.Lock()
        self._frame = None
        self._lost = None           # motivo de la caída, mientras se reconecta
        self._attempt = 0
        self._candidate = None
        self._candidate_started = 0.0
        self._next_try = 0.0
        self._closed = False
        self._use(self._factory())

    def _use(self, producer):
        self._inner = producer
        self._seen = producer.received
        self._progress = self._clock()
        self._has_data = False

    @property
    def error(self):
        if self._lost is None:
            return None
        return f"sin señal ({self._lost}), reconectando: intento {self._attempt}"

    @property
    def reconnecting(self):
        return self._lost is not None

    @property
    def ready(self):
        return self._frame is not None or self._inner.ready

    def receive(self, count, advance=True):
        with self._lock:
            now = self._clock()
            inner = self._inner
            if inner.received != self._seen:
                self._seen, self._progress, self._has_data = inner.received, now, True
            if self._lost is None:
                reason = self._failure(inner, now)
                if reason is not None:
                    self._lost, self._attempt, self._next_try = reason, 0, now
                    log.warning("Fuente en vivo caída (%s): %s; se reconecta sola", reason, _hide_secrets(self.path))
                    # Se cierra ya: una conexión trabada puede tener tomado el puerto (UDP, SRT en
                    # escucha) que necesita la nueva. Al aire queda el último cuadro guardado.
                    _close_in_background(inner)
            if self._lost is not None:
                self._service(now)
            inner, lost = self._inner, self._lost
        if lost is not None:
            return self._frame, None
        frame, audio = inner.receive(count, advance)
        if frame is not None:
            self._frame = frame
        return self._frame, audio

    def _failure(self, inner, now):
        if inner.error:
            return inner.error
        if inner.ended:
            return "la transmisión terminó"
        if now - self._progress > (STALL_SECONDS if self._has_data else OPEN_GRACE):
            return "no llegan datos"
        return None

    def _service(self, now):
        """Avanza la reconexión (con el candado tomado)."""
        candidate = self._candidate
        if candidate is not None:
            if candidate.received > 0 and (candidate.ready or not candidate._has_video):
                old = self._inner
                self._candidate, self._lost = None, None
                self._use(candidate)
                _close_in_background(old)
                log.info("Fuente en vivo reconectada al intento %d: %s", self._attempt, _hide_secrets(self.path))
            elif candidate.error or candidate.ended or now - self._candidate_started > OPEN_GRACE:
                self._candidate = None
                _close_in_background(candidate)
                self._next_try = now + RETRY_DELAYS[min(self._attempt, len(RETRY_DELAYS)) - 1]
        elif now >= self._next_try and not self._closed:
            self._attempt += 1
            self._candidate, self._candidate_started = self._factory(), now

    def remaining(self):
        return None

    def seek(self, seconds):
        pass

    def close(self):
        with self._lock:
            self._closed = True
            producers = [self._inner, self._candidate]
            self._candidate = None
        for producer in producers:
            if producer is not None:
                producer.close()


def _close_in_background(producer):
    threading.Thread(target=producer.close, daemon=True).start()


class ImageProducer:
    """Imagen fija (con canal alfa si lo tiene)."""
    live = False
    loop = False
    ended = False
    duration = None
    position = 0.0
    ready = True

    def __init__(self, path):
        self.path = str(path)
        self.error = None
        self._frame = None
        try:
            with av.open(self.path) as container:
                decoded = next(container.decode(video=0)).reformat(format="rgba")
            plane = decoded.planes[0]
            self._frame = RgbaFrame(plane, decoded.width, decoded.height, plane.line_size // 4, keep=decoded)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
            log.warning("No se pudo abrir la imagen %s: %s", self.path, self.error)

    def receive(self, count, advance=True):
        return self._frame, None

    def remaining(self):
        return None

    def seek(self, seconds):
        pass

    def close(self):
        pass


class ColorProducer(ImageProducer):
    def __init__(self, color):
        self.path = color
        self.error = None
        self._frame = ColorFrame(*parse_color(color))


def parse_color(text):
    """'#RRGGBB' o '#AARRGGBB' → (r, g, b, a) en 0..1."""
    digits = text.lstrip("#")
    if len(digits) == 6:
        digits = "FF" + digits
    if len(digits) != 8:
        raise ValueError(f"color inválido: {text}")
    a, r, g, b = (int(digits[i:i + 2], 16) / 255.0 for i in (0, 2, 4, 6))
    return r, g, b, a
