"""Entrada de títulos: una página HTML con fondo transparente (ticker, zócalos, plantillas).

El audio: la página está muda hacia la placa de sonido. Un script toma el sonido de cada
<video>/<audio> que se reproduce (una publicidad con sonido dentro del ticker, por ejemplo), lo
pasa por un AudioContext a 48 kHz y lo manda al motor en bloques. Una página que nunca hace
sonar nada no cuesta nada: el script no arranca y la entrada no entrega audio.
"""
from __future__ import annotations

import base64
import json
import logging
import math
import threading
import time
from collections import deque

import numpy as np
import shiboken6
from PySide6.QtCore import QObject, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QImage
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineScript, QWebEngineSettings
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtWebEngineWidgets import QWebEngineView

from .core import SAMPLE_RATE, AudioFifo, RgbaFrame

log = logging.getLogger("engine.html")

AUDIO_LIMIT = SAMPLE_RATE // 4      # más de 250 ms en espera: se descarta lo viejo (no se acumula retardo)
AUDIO_KEEP = SAMPLE_RATE // 12      # ...y se deja este colchón
# Una página que anima sin parar (ticker, logo en video, clima) y casi no corre JavaScript deja
# basura de estilos que Chromium recién limpia cuando le falta memoria: el ticker llegó a 1,6 GB en
# 11 horas. Una limpieza cada 30 s lo deja en ~100 MB y tarda ~9 ms, en el proceso de la página.
GC_INTERVAL_MS = 30_000
_GC = "typeof gc === 'function' && gc()"

# Mundo propio para los scripts del motor: la página no los ve ni los puede pisar.
_WORLD = QWebEngineScript.ApplicationWorld


class _Invoker(QObject):
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda job: job(), Qt.QueuedConnection)


_invoker = None


def init_gui():
    """Llamar una vez desde el hilo de la interfaz, con la QApplication ya creada."""
    global _invoker
    _invoker = _Invoker()


def gui_call(fn, wait=True, timeout=10.0):
    """Ejecuta `fn` en el hilo de la interfaz (los objetos Qt solo se tocan ahí)."""
    if QThread.currentThread() is QApplication.instance().thread():
        return fn()
    done = threading.Event()
    box = {}

    def job():
        try:
            box["value"] = fn()
        except Exception as exc:
            box["error"] = exc
        done.set()

    _invoker.call.emit(job)
    if not wait:
        return None
    if not done.wait(timeout):
        raise TimeoutError("la interfaz no respondió")
    if "error" in box:
        raise box["error"]
    return box.get("value")


_STEP_MARK = "\x01topopro-step"

# Se inyecta en cada página. Las animaciones hechas con requestAnimationFrame (el ticker) dejan
# de seguir el reloj del navegador: avanzan un paso cuando el motor lo pide, y cada paso vale
# exactamente lo que dura un cuadro del canal. Así el movimiento es parejo aunque una captura
# se atrase, porque la página no sigue de largo mientras tanto. Cada paso queda quieto al menos
# 30 ms (dos cuadros del navegador) para que la captura lo tome entero.
_STEPPER = """(function () {
  if (window.__topoStep) return;
  var realFrame = window.requestAnimationFrame.bind(window);
  var callbacks = [], nextId = 1, pending = 0, stepMs = 1000 / 30, clock = 0, lastStep = -1000;
  window.requestAnimationFrame = function (fn) { callbacks.push([nextId, fn]); return nextId++; };
  window.cancelAnimationFrame = function (id) {
    callbacks = callbacks.filter(function (entry) { return entry[0] !== id; });
  };
  window.__topoStep = function (count, ms) { stepMs = ms; pending = Math.min(pending + count, 2); };
  function loop(now) {
    realFrame(loop);
    if (!pending || !callbacks.length || now - lastStep < 30) return;
    pending--; lastStep = now;
    clock = clock ? clock + stepMs : now;
    var run = callbacks; callbacks = [];
    for (var i = 0; i < run.length; i++) { try { run[i][1](clock); } catch (error) { console.error(error); } }
    console.log('%s');
  }
  realFrame(loop);
})();""" % _STEP_MARK.replace("\x01", "\\u0001")


_AUDIO_MARK = "\x01topopro-audio "

_AUDIO_TAP = """(function () {
  if (window.__topoAudio) return;
  window.__topoAudio = true;
  var MARK = %s, ctx = null, bus = null, hooked = new WeakSet();
  function start() {
    if (ctx) return true;
    try { ctx = new AudioContext({ sampleRate: 48000 }); } catch (error) { return false; }
    bus = ctx.createGain();
    var tap = ctx.createScriptProcessor(4096, 2, 2), silent = ctx.createGain();
    silent.gain.value = 0;                      // el grafo tiene que terminar en la salida para correr
    bus.connect(tap); tap.connect(silent); silent.connect(ctx.destination);
    tap.onaudioprocess = function (event) {
      var left = event.inputBuffer.getChannelData(0), right = event.inputBuffer.getChannelData(1);
      var count = left.length, pcm = new Int16Array(count * 2), loud = false;
      for (var i = 0; i < count; i++) {
        var l = Math.max(-1, Math.min(1, left[i])), r = Math.max(-1, Math.min(1, right[i]));
        pcm[2 * i] = l * 32767; pcm[2 * i + 1] = r * 32767;
        if (l || r) loud = true;
      }
      if (!loud) return;                        // en silencio no se manda nada
      var bytes = new Uint8Array(pcm.buffer), text = '';
      for (var j = 0; j < bytes.length; j += 0x8000) {
        text += String.fromCharCode.apply(null, bytes.subarray(j, j + 0x8000));
      }
      console.log(MARK + btoa(text));
    };
    return true;
  }
  function hook(element) {
    if (!(element instanceof HTMLMediaElement) || hooked.has(element) || !start()) return;
    hooked.add(element);
    try { ctx.createMediaElementSource(element).connect(bus); } catch (error) { console.warn(error); }
    if (ctx.state !== 'running') ctx.resume();
  }
  ['play', 'playing'].forEach(function (name) {
    document.addEventListener(name, function (event) { hook(event.target); }, true);
  });
})();""" % repr(_AUDIO_MARK).replace("\\x01", "\\u0001")


def _script(name, source, subframes):
    script = QWebEngineScript()
    script.setName(name)
    script.setSourceCode(source)
    script.setInjectionPoint(QWebEngineScript.DocumentCreation)
    script.setWorldId(_WORLD)
    script.setRunsOnSubFrames(subframes)
    return script


class _Page(QWebEnginePage):
    stepped = Signal()      # la página avanzó un paso de animación
    audio = Signal(str)     # bloque de audio de la página (PCM s16 estéreo en base64)

    def javaScriptConsoleMessage(self, level, message, line, source):
        if message == _STEP_MARK:
            self.stepped.emit()
        elif message.startswith(_AUDIO_MARK):
            self.audio.emit(message[len(_AUDIO_MARK):])
        else:
            super().javaScriptConsoleMessage(level, message, line, source)


class HtmlProducer:
    """Renderiza la página fuera de pantalla y entrega el último cuadro capturado."""
    live = True
    loop = False
    ended = False
    duration = None
    position = 0.0
    error = None

    MAX_CAPTURE_FPS = 30    # capturas por segundo como máximo (cada una ocupa a la interfaz unos 5 ms)
    STEP_CAPTURE_MS = 20    # espera entre el paso de la página y su captura: lo que tarda en dibujarse
    TRANSPARENT = True      # títulos: fondo transparente para superponerlos
    STEPPED = True          # títulos: las animaciones avanzan al ritmo del canal

    def __init__(self, url, width, height, fps=25):
        self.path = url
        self._size = (width, height)
        self._fps = float(fps)
        self._tick_div = max(1, math.ceil(self._fps / self.MAX_CAPTURE_FPS - 0.01))   # cuadros del canal por paso
        self._stepped = 0.0             # último paso avisado por la página (0: no anima por pasos)
        self._owed = 0                  # pasos todavía no pedidos a la página
        self._advancing = False
        self._step_due = False          # hay un paso avisado sin capturar
        self._step_shown = False        # ...y ya se dibujó, con una captura anterior todavía en espera
        self._frame = None
        self._loaded = False
        self._queued_js = []
        self._view = None
        self._quick = None              # donde Qt dibuja la página; avisa cada cuadro nuevo
        self._surface_lost = False      # se reemplazó y ya se pidió engancharse a la nueva
        self._queue = deque(maxlen=6)   # capturas todavía no mostradas
        self._credit = 0.0
        self._page_period = 1 / 60      # tiempo entre cuadros de la página, medido
        self._window = [0, 0.0, 0.0]    # medición en curso: cuadros, tiempo, último aviso
        self._captured = 0.0            # momento de la última captura
        self._ticks = 0
        self._pending = False
        self._grabbing = False
        self._audio_lock = threading.Lock()
        self._fifo = AudioFifo()
        self._pos = 0
        self._heard = False             # la página ya hizo sonar algo
        gui_call(lambda: self._create(url))

    def _every(self):
        """Cada cuántos cuadros de la página se captura uno."""
        return max(1, round(1 / (self._page_period * min(self._fps, self.MAX_CAPTURE_FPS))))

    def _create(self, url):
        width, height = self._size
        view = QWebEngineView()
        page = _Page(view)
        page.stepped.connect(self._page_stepped)
        if self.STEPPED:
            script = QWebEngineScript()
            script.setSourceCode(_STEPPER)
            script.setInjectionPoint(QWebEngineScript.DocumentCreation)
            script.setWorldId(QWebEngineScript.MainWorld)
            page.scripts().insert(script)
        view.setPage(page)
        self._step_timer = QTimer(view)     # preciso: uno común en Windows se atrasa hasta 15 ms
        self._step_timer.setTimerType(Qt.PreciseTimer)
        self._step_timer.setSingleShot(True)
        self._step_timer.timeout.connect(self._capture_step)
        gc_timer = QTimer(view)
        gc_timer.timeout.connect(lambda: page.runJavaScript(_GC, _WORLD))
        gc_timer.start(GC_INTERVAL_MS)
        view.setAttribute(Qt.WA_DontShowOnScreen, True)
        if self.TRANSPARENT:
            view.setAttribute(Qt.WA_TranslucentBackground, True)
            view.setStyleSheet("background: transparent")
            view.page().setBackgroundColor(Qt.transparent)
        # Por la placa de sonido nunca suena: el de una página web entra a la mezcla por otro camino.
        view.page().setAudioMuted(True)
        self._setup_audio(page)
        self._setup_page(view, page)
        view.resize(width, height)
        view.loadFinished.connect(self._on_loaded)
        view.setUrl(QUrl.fromUserInput(url))
        view.show()
        self._view = view
        self._attach_surface()

    def _setup_audio(self, page):
        # Que un video con sonido arranque sin clic (si no, el ticker de Titles lo saca mudo).
        # app.py ya lo pide con una bandera de Chromium, pero no la agrega si QTWEBENGINE_CHROMIUM_FLAGS
        # viene puesta de afuera. Igual nunca suena por la placa: la vista está muda.
        page.settings().setAttribute(QWebEngineSettings.PlaybackRequiresUserGesture, False)
        page.audio.connect(self._page_audio)
        page.scripts().insert(_script("topopro-audio", _AUDIO_TAP, True))     # también en iframes

    def _setup_page(self, view, page):
        """Para que las subclases agreguen lo suyo antes de cargar la página."""

    def _page_audio(self, text):
        try:
            pcm = np.frombuffer(base64.b64decode(text), np.int16).reshape(-1, 2)
        except ValueError:
            return
        with self._audio_lock:
            self._fifo.push(max(self._fifo.end, self._pos), pcm.astype(np.float32) / 32768.0)
            self._heard = True

    def _take_audio(self, count):
        """El audio de la página para este cuadro. None mientras nunca sonó nada (casi todos
        los títulos): así una página muda no le suma trabajo a la mezcla."""
        with self._audio_lock:
            if not self._heard:
                return None
            if self._fifo.end - self._pos > AUDIO_LIMIT:
                self._pos = self._fifo.end - AUDIO_KEEP
            audio = self._fifo.take(self._pos, count)
            self._pos += count
        return audio

    def _attach_surface(self):
        """Engancha la captura a la superficie donde Qt dibuja la página. Al navegar a otro sitio
        (YouTube lo hace solo) Chromium la reemplaza por una nueva y la vieja se borra: si no se
        vuelve a enganchar, la entrada queda congelada en el último cuadro."""
        quick = self._view.findChild(QQuickWidget) if self._view is not None else None
        if quick is not None and quick.quickWindow() is not None:
            self._quick = quick
            quick.quickWindow().afterRendering.connect(self._page_rendered, Qt.DirectConnection)
        else:
            self._quick = None
        self._surface_lost = False

    def _surface_alive(self):
        return self._quick is None or shiboken6.isValid(self._quick)

    def _page_rendered(self):
        """La página dibujó un cuadro nuevo: se captura ese, al compás de la propia página.
        Capturar a destiempo (por reloj) a veces agarra el mismo cuadro dos veces y a veces
        saltea uno, y el título se mueve a los saltitos."""
        if self._grabbing or self._view is None:    # la captura también hace dibujar a Qt
            return
        now = time.perf_counter()
        window = self._window
        if now - window[2] < 0.05:
            window[0] += 1
            window[1] += now - window[2]
            if window[0] >= 120:
                self._page_period = window[1] / window[0]
                window[0], window[1] = 0, 0.0
        else:
            window[0], window[1] = 0, 0.0           # la página estuvo quieta: se mide de nuevo
        window[2] = now
        if now - self._stepped < 0.25:      # anima por pasos: se captura el dibujo que trae cada paso
            if self._step_due:
                if self._pending:           # la captura anterior todavía no salió: va a tomar este paso
                    self._step_shown = True
                else:
                    self._capture_step()
            return
        self._stepped = 0.0
        # Por tiempo y no contando cuadros: si la página saltea uno, el ritmo de captura no se corre.
        if now - self._captured >= (self._every() - 0.5) * self._page_period and not self._pending:
            self._captured = now
            self._pending = True
            QTimer.singleShot(0, self._grab)        # fuera del dibujo de Qt

    def _page_stepped(self):
        self._stepped = time.perf_counter()
        self._step_due = True
        self._step_timer.start(self.STEP_CAPTURE_MS)    # por si el dibujo llegó antes que el aviso

    def _capture_step(self):
        if self._step_due and not self._pending:
            self._step_due = False
            self._step_timer.stop()
            self._pending = True
            QTimer.singleShot(0, self._grab)            # fuera del dibujo de Qt

    def _advance(self):
        self._advancing = False
        owed, self._owed = self._owed, 0
        if owed and self._loaded and self._view is not None:
            step_ms = 1000.0 * self._tick_div / self._fps
            self._view.page().runJavaScript(f"window.__topoStep && __topoStep({owed}, {step_ms:.5f})")

    def _on_loaded(self, ok):
        if not ok:
            self.error = "no se pudo cargar la página"
            log.warning("No se pudo cargar %s", self.path)
        self._loaded = True
        queued, self._queued_js = self._queued_js, []
        for script in queued:
            self._view.page().runJavaScript(script)

    def _grab(self):
        self._pending = False
        if self._view is None:
            return
        if self._step_shown:        # esta captura ya trae el paso siguiente: no hace falta otra
            self._step_shown = self._step_due = False
            self._step_timer.stop()
        if not self._surface_alive():
            self._attach_surface()
        if self._quick is not None:
            self._grabbing = True
            try:
                image = self._quick.grabFramebuffer()
            finally:
                self._grabbing = False
            if image.isNull():
                return
            if image.format() != QImage.Format_RGBA8888_Premultiplied:
                image = image.convertToFormat(QImage.Format_RGBA8888_Premultiplied)
            bgra = False
        else:
            image = QImage(*self._size, QImage.Format_ARGB32_Premultiplied)
            image.fill(Qt.transparent)
            self._view.render(image, renderFlags=QWidget.RenderFlag.DrawChildren)
            bgra = True
        self._queue.append(RgbaFrame(bytes(image.constBits()), image.width(), image.height(),
                                     image.bytesPerLine() // 4, premultiplied=True, bgra=bgra))

    @property
    def ready(self):
        return self._frame is not None or bool(self._queue)

    def receive(self, count, advance=True):
        queue = self._queue
        self._ticks += 1
        due = self._ticks % self._tick_div == 0
        if not self._surface_lost and (not self._surface_alive() or (self._quick is None and self._ticks % 30 == 0)):
            # La superficie vieja ya no avisa cuadros nuevos (o la nueva todavía no estaba):
            # se busca en la interfaz.
            self._surface_lost = True
            _invoker.call.emit(self._attach_surface)
        if self._quick is None:
            # Sin aviso de la página, la captura la pide el motor en cada cuadro (un temporizador
            # de la interfaz no sirve: en Windows uno de 33 ms dispara cada 47).
            if due and not self._pending:
                self._pending = True
                _invoker.call.emit(self._grab)
            if queue:
                self._frame = queue.pop()
                queue.clear()
            return self._frame, self._take_audio(count)
        if due:     # el motor marca el paso de las animaciones de la página
            self._owed += 1
            if not self._advancing:
                self._advancing = True
                _invoker.call.emit(self._advance)
        # Las capturas se muestran al ritmo en que llegan (las que entran por cada cuadro del
        # canal), dejando una en espera: así una que llega un poco tarde no se nota.
        if self._stepped:
            self._credit += 1 / self._tick_div
        else:
            self._credit += 1 / (self._page_period * self._every() * self._fps)
        if not queue:
            self._credit = 0.0
        while self._credit >= 1.0 and queue:
            self._frame = queue.popleft()
            self._credit -= 1.0
        if len(queue) > 3:      # se juntaron de más: se alcanza a la página
            self._frame = queue.pop()
            queue.clear()
        return self._frame, self._take_audio(count)

    def remaining(self):
        return None

    def seek(self, seconds):
        gui_call(lambda: self._view.reload(), wait=False)

    def navigate(self, url):
        """Carga otra dirección en la misma entrada (BrowserNavigate de la API)."""
        self.path = url
        gui_call(lambda: self._view is not None and self._view.setUrl(QUrl.fromUserInput(url)), wait=False)

    def run_js(self, script):
        def job():
            if self._loaded:
                self._view.page().runJavaScript(script)
            else:
                self._queued_js.append(script)
        gui_call(job, wait=False)

    def invoke(self, function, *args):
        """Llama a una función de la plantilla (update, play, stop, next...) si existe."""
        params = ", ".join(json.dumps(a) for a in args)
        self.run_js(f"if (typeof {function} === 'function') {function}({params});")

    def close(self):
        def job():
            view, self._view = self._view, None
            if view is not None:
                view.close()
                view.deleteLater()
        gui_call(job, wait=False)
