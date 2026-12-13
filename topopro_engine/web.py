"""Entrada "Página web": cualquier sitio (YouTube incluido) con su audio en la mezcla.

A diferencia de un título, la página tiene fondo propio, corre con el reloj normal del
navegador, puede pasar a pantalla completa y se maneja con el mouse y el teclado desde la
ventana "Interactuar".

El audio: la página está muda hacia la placa de sonido. Un script toma el sonido de cada
<video>/<audio> que se reproduce, lo pasa por un AudioContext a 48 kHz y lo manda al motor en
bloques. Los medios de otro sitio servidos sin permiso (CORS) llegan en silencio: es una regla
del navegador. YouTube y la mayoría de los reproductores no tienen ese problema.
"""
from __future__ import annotations

import logging

from PySide6.QtWebEngineCore import QWebEngineSettings

from .html import _WORLD, HtmlProducer, _script, gui_call

log = logging.getLogger("engine.web")


# "Solo el video": el <video> más grande de la página ocupa todo el cuadro, sobre negro. Se
# repite cada medio segundo porque los reproductores cambian el elemento (YouTube, al pasar al
# video siguiente).
_VIDEO_ONLY = """(function () {
  if (window.__topoVideoOnly) return;
  var style = null, chosen = null;
  function biggest() {
    var best = null, area = 0;
    document.querySelectorAll('video').forEach(function (video) {
      var box = video.getBoundingClientRect(), size = box.width * box.height;
      if (size > area || (video === chosen && size >= area)) { best = video; area = size; }
    });
    return best;
  }
  function apply() {
    if (!window.__topoVideoOnlyOn) {
      if (style) { style.remove(); style = null; }
      if (chosen) { chosen.classList.remove('__topo-video'); chosen = null; }
      return;
    }
    var video = biggest();
    if (video !== chosen) {
      if (chosen) chosen.classList.remove('__topo-video');
      chosen = video;
      if (chosen) chosen.classList.add('__topo-video');
    }
    if (!style) {
      style = document.createElement('style');
      style.textContent = 'html, body { background: #000 !important; overflow: hidden !important; }' +
        'body * { visibility: hidden !important; }' +
        'video.__topo-video { visibility: visible !important; position: fixed !important; left: 0 !important;' +
        ' top: 0 !important; width: 100vw !important; height: 100vh !important; max-width: none !important;' +
        ' max-height: none !important; object-fit: contain !important; background: #000 !important;' +
        ' z-index: 2147483647 !important; transform: none !important; }';
      (document.head || document.documentElement).appendChild(style);
    }
  }
  window.__topoVideoOnly = function (on) { window.__topoVideoOnlyOn = on; apply(); };
  setInterval(apply, 500);
})();"""


class WebProducer(HtmlProducer):
    """Página web a tamaño de canal, opaca, con su audio."""
    TRANSPARENT = False
    STEPPED = False

    def __init__(self, url, width, height, fps=25, video_only=False):
        self.video_only = bool(video_only)
        super().__init__(url, width, height, fps)

    # ---- armado (hilo de la interfaz) ----
    def _setup_page(self, view, page):
        settings = page.settings()
        settings.setAttribute(QWebEngineSettings.FullScreenSupportEnabled, True)
        # La vista ya mide lo que el canal: "pantalla completa" es que el elemento la ocupe entera.
        page.fullScreenRequested.connect(lambda request: request.accept())
        page.loadFinished.connect(lambda ok: self._apply_video_only())
        page.scripts().insert(_script("topopro-video-only", _VIDEO_ONLY, False))

    def _apply_video_only(self):
        if self._view is not None:
            self._view.page().runJavaScript(
                f"window.__topoVideoOnly && __topoVideoOnly({'true' if self.video_only else 'false'})", _WORLD)

    # ---- control desde la interfaz ----
    @property
    def view(self):
        return self._view

    def set_video_only(self, on):
        self.video_only = bool(on)
        gui_call(self._apply_video_only, wait=False)

    def current_url(self):
        return self._view.url().toString() if self._view is not None else self.path
