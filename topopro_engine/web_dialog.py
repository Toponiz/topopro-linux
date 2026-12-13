"""Ventana "Interactuar" de una entrada Página web: la página que sale al aire, manejable con
mouse y teclado (aceptar cookies, elegir un video, darle play, pantalla completa...)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent, QPainter, QWheelEvent
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from .i18n import tr


class _PageView(QWidget):
    """Muestra el último cuadro de la página y le reenvía lo que se hace encima."""

    def __init__(self, producer):
        super().__init__()
        self.producer = producer
        self.setMouseTracking(True)                 # los reproductores muestran sus controles al pasar el mouse
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(640, 360)

    def _area(self):
        width, height = self.producer._size
        scale = min(self.width() / width, self.height() / height)
        w, h = int(width * scale), int(height * scale)
        return QRect((self.width() - w) // 2, (self.height() - h) // 2, w, h)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#02060C"))
        frame = self.producer._frame
        if frame is None:
            return
        bgra = frame.spec[3]
        image = QImage(frame.data, frame.width, frame.height, frame.spec[1] * 4,
                       QImage.Format_ARGB32_Premultiplied if bgra else QImage.Format_RGBA8888_Premultiplied)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawImage(self._area(), image)

    # ---- reenvío a la página ----
    def _target(self):
        view = self.producer.view
        if view is None:
            return None
        return view.focusProxy() or view

    def _map(self, position):
        area = self._area()
        width, height = self.producer._size
        return QPointF((position.x() - area.x()) * width / max(1, area.width()),
                       (position.y() - area.y()) * height / max(1, area.height()))

    def _send(self, event):
        target = self._target()
        if target is not None:
            target.setFocus()
            QApplication.sendEvent(target, event)

    def _mouse(self, event):
        where = self._map(event.position())
        self._send(QMouseEvent(event.type(), where, where, event.button(), event.buttons(), event.modifiers()))

    mousePressEvent = mouseReleaseEvent = mouseDoubleClickEvent = mouseMoveEvent = _mouse

    def wheelEvent(self, event):
        where = self._map(event.position())
        self._send(QWheelEvent(where, where, event.pixelDelta(), event.angleDelta(), event.buttons(),
                               event.modifiers(), event.phase(), event.inverted()))

    def _key(self, event):
        self._send(QKeyEvent(event.type(), event.key(), event.modifiers(), event.text(),
                             event.isAutoRepeat(), event.count()))

    keyPressEvent = keyReleaseEvent = _key

    def focusNextPrevChild(self, forward):
        return False                                # Tab va a la página, no salta al resto de la ventana


class WebDialog(QDialog):
    def __init__(self, parent, item, on_change):
        super().__init__(parent)
        self.item, self._on_change = item, on_change
        producer = item.producer
        self.setWindowTitle(tr("Interactuar - {title}", title=item.title))
        self.resize(1000, 640)
        layout = QVBoxLayout(self)

        row = QHBoxLayout()
        for text, tip, action in (("◀", tr("Atrás"), lambda: producer.view.back()),
                                  ("▶", tr("Adelante"), lambda: producer.view.forward()),
                                  ("⟳", tr("Recargar"), lambda: producer.view.reload())):
            button = QPushButton(text); button.setToolTip(tip); button.setFocusPolicy(Qt.NoFocus)
            button.clicked.connect(action); row.addWidget(button)
        self.url = QLineEdit(producer.current_url())
        self.url.returnPressed.connect(self._go)
        row.addWidget(self.url, 1)
        go = QPushButton(tr("Ir")); go.clicked.connect(self._go); row.addWidget(go)
        layout.addLayout(row)

        row = QHBoxLayout()
        self.video_only = QCheckBox(tr("Solo el video (ocupa todo el cuadro, sin el resto de la página)"))
        self.video_only.setChecked(item.video_only)
        self.video_only.setFocusPolicy(Qt.NoFocus)
        self.video_only.toggled.connect(self._video_only)
        row.addWidget(self.video_only)
        row.addStretch()
        layout.addLayout(row)

        self.page = _PageView(producer)
        layout.addWidget(self.page, 1)
        hint = QLabel(tr("Lo que hacés acá le pasa a la página que sale al aire: clic, rueda y teclado "
                         "funcionan como en un navegador. El botón de pantalla completa del reproductor "
                         "también sirve."))
        hint.setWordWrap(True); hint.setObjectName("muted")
        layout.addWidget(hint)

        self._timer = QTimer(self); self._timer.timeout.connect(self._refresh); self._timer.start(40)
        self.page.setFocus()

    def _go(self):
        url = self.url.text().strip()
        if url:
            self.item.source = url
            self.item.producer.navigate(url)
            self._on_change()
            self.page.setFocus()

    def _video_only(self, on):
        self.item.set_video_only(on)
        self._on_change()
        self.page.setFocus()

    def _refresh(self):
        if self.item.producer is None or self.item.producer.view is None:
            self.close()                            # se quitó la entrada
            return
        self.page.update()
        if not self.url.hasFocus():
            current = self.item.producer.current_url()
            if current and current != self.url.text():
                self.url.setText(current)

    def done(self, result):
        # La entrada guarda la página en la que quedó (si se navegó con clics, la próxima vez abre esa).
        producer = self.item.producer
        if producer is not None and producer.view is not None:
            current = producer.current_url()
            if current and current != self.item.source:
                self.item.source = current
                self._on_change()
        self._timer.stop()
        super().done(result)

    def event(self, event):
        # Esc es de la página (salir de pantalla completa), no cierra la ventana.
        if event.type() == QEvent.ShortcutOverride and getattr(event, "key", lambda: None)() == Qt.Key_Escape:
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.page.keyPressEvent(event)
            return
        super().keyPressEvent(event)
