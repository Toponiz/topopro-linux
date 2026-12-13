"""Interfaz de TopoPro Engine: monitores de preview y programa, entradas y salidas."""
from __future__ import annotations

import math
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QImage, QIntValidator, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea, QSlider, QSpinBox, QTableWidget, QTableWidgetItem,
    QTabWidget, QVBoxLayout, QWidget,
)

from topopro_brand import asset_path, qt_fit_to_screen, qt_logo, qt_style

from . import ENGINE_VERSION
from .config import save_config
from .core import FORMATS
from .engine import (AUDIO_OUTPUTS, BUSES, CC_DEFAULT, EFFECTS, LAYOUTS, LBAR_POSITIONS, LBAR_SIZE_RANGE, MASTER, MAX_DELAY_MS,
                     MAX_GAIN_DB, SELF_INPUT, STINGERS, TRIGGER_EVENTS, lbar_box, normal_cc)
from .datasources import DATA_FILTER_EXTENSIONS, EXCEL_EXTENSIONS, DataSource, excel_tables
from .presets import PRESET_DIR, open_preset, save_preset
from .http_api import parse_allow, start_streams, stream_keys
from .i18n import status_text, tr
from .mixer import MONITOR_SIZE, THUMB_COLUMNS, THUMB_SIZE
from .ndi_input import NDI_PREFIX, list_ndi_sources
from .outputs import (ASPECTS, DEFAULT_PRESET, ENCODERS, LEVELS, NDI_NOTICE, NDI_URL, PRESETS, PROFILES,
                      encoder_works, new_recording_path, resolve_encoder)
from .producers import CAPTURE_PREFIX, list_capture_devices
from .stinger_dialog import StingerDialog
from .stinger_maker import CUT_MS
from .web_dialog import WebDialog

# Paleta compartida con TopoPro Switch.
BG = "#07111F"; PANEL = "#0E1B2D"; PANEL_2 = "#13233A"; BORDER = "#263950"; TEXT = "#F1F5F9"
MUTED = "#9FB0C3"; CYAN = "#18C8F4"; GREEN = "#25DB72"; RED = "#FF4B55"; YELLOW = "#F6C344"

VIDEO_FILTER = (tr("Video y audio") + " (*.mp4 *.mov *.mxf *.mkv *.avi *.ts *.m2ts *.mpg *.mpeg *.webm *.wmv *.flv"
                " *.mp3 *.wav *.aac *.m4a);;" + tr("Todos") + " (*.*)")
IMAGE_FILTER = tr("Imágenes") + " (*.png *.jpg *.jpeg *.bmp *.tga *.tif *.tiff *.webp);;" + tr("Todos") + " (*.*)"
TITLE_FILTER = tr("Títulos HTML") + " (*.html *.htm);;" + tr("Todos") + " (*.*)"
STINGER_FILTER = tr("Video con transparencia") + " (*.mov);;" + tr("Todos") + " (*.*)"
KIND_LABELS = {"video": tr("VIDEO"), "list": tr("LISTA"), "image": tr("IMAGEN"), "color": tr("COLOR"),
               "title": tr("TÍTULO"), "web": tr("WEB"), "multi": tr("COMPOSICIÓN")}
LAYER_ROWS = 6
RATE_CHOICES = (25, 50, 75, 100, 125, 150, 200)     # velocidades del clip en preview, en %


def spin_arrows():
    """Flechas de los campos numéricos dibujadas una vez (las hojas de estilo de Qt solo toman
    imágenes de archivo). Al doble de tamaño: se ven nítidas al achicarlas."""
    folder = Path(tempfile.gettempdir()) / "topopro_engine_ui"
    folder.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, color in (("", TEXT), ("_off", "#4A5D73"), ("_on", "#07111F")):
        for way, points in (("up", ((3, 10), (10, 3), (17, 10))), ("down", ((3, 2), (10, 9), (17, 2)))):
            image = QImage(20, 12, QImage.Format_ARGB32_Premultiplied)
            image.fill(Qt.transparent)
            painter = QPainter(image)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(QColor(color), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPolyline([QPointF(x, y) for x, y in points])
            painter.end()
            path = folder / f"{way}{name}.png"
            image.save(str(path))
            paths[way + name] = path.as_posix()
    return paths


def clock(seconds):
    seconds = max(0, int(seconds or 0))
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def times_text(item):
    """Transcurrido / duración / restante de una entrada que se reproduce (vacío si no tiene duración)."""
    if item is None or not item.can_play or not item.duration:
        return ""
    return f"{clock(item.position)}  /  {clock(item.duration)}  /  -{clock(item.duration - item.position)}"


def ending(item, seconds=10):
    """La entrada corre y le quedan `seconds` o menos (aviso en rojo, como en vMix)."""
    return bool(item is not None and item.can_play and item.playing and item.duration
                and item.duration - item.position <= seconds)


class MonitorView(QWidget):
    """Monitor 16:9: barra de título, imagen y barra de tiempos, todo del ancho de la imagen
    (como en vMix), sin marco vacío alrededor aunque el espacio disponible sea más cuadrado."""
    HEADER, FOOTER = 28, 34
    framed = Signal(int)    # alto dibujado (título + imagen + tiempos): la columna del medio lo copia

    def __init__(self, title, color):
        super().__init__()
        self._title, self._color = title, QColor(color)
        self._image, self._source, self.caption = None, QRect(), ""
        self.times = ""                 # "transcurrido / duración / restante"; vacío = sin barra de tiempos
        self.warn = False               # quedan pocos segundos: la barra de tiempos se pone roja
        self.buttons = []               # botones de transporte, a la derecha de la barra de tiempos
        self.setMinimumSize(320, 180 + self.HEADER + self.FOOTER)

    def add_button(self, text, tip, handler):
        button = QPushButton(text, self); button.setObjectName("monitorButton")
        button.setToolTip(tip); button.setFocusPolicy(Qt.NoFocus); button.clicked.connect(handler)
        self.buttons.append(button)
        return button

    def _frame(self):
        """Rectángulo de la imagen 16:9 (la barra de título va arriba y la de tiempos abajo)."""
        scale = min(self.width() / 16, (self.height() - self.HEADER - self.FOOTER) / 9)
        width, height = int(16 * scale), int(9 * scale)
        return QRect((self.width() - width) // 2, self.HEADER, width, height)

    def resizeEvent(self, event):
        target = self._frame()
        size = self.FOOTER - 8
        x = target.right() - 4 - len(self.buttons) * (size + 4)
        for button in self.buttons:
            button.setGeometry(x + 4, target.bottom() + 5, size, size)
            x += size + 4
        super().resizeEvent(event)
        self.framed.emit(self.HEADER + target.height() + self.FOOTER)

    def set_image(self, image, source):
        self._image, self._source = image, source
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        target = self._frame()
        left, top, width, height = target.x(), 0, target.width(), target.height()
        painter.fillRect(QRect(left, top, width, self.HEADER), self._color)
        font = painter.font(); font.setBold(True); font.setPointSize(10); painter.setFont(font)
        painter.setPen(QColor("#07111F"))
        title = QRect(left + 10, top, width - 20, self.HEADER)
        painter.drawText(title, Qt.AlignVCenter | Qt.AlignLeft, self._title)
        caption = painter.fontMetrics().elidedText(self.caption, Qt.ElideRight,
                                                   max(0, width - 40 - painter.fontMetrics().horizontalAdvance(self._title)))
        painter.drawText(title, Qt.AlignVCenter | Qt.AlignRight, caption)
        painter.fillRect(target, QColor("#02060C"))
        if self._image is not None:
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawImage(target, self._image, self._source)
        footer = QRect(left, target.bottom() + 1, width, self.FOOTER)
        painter.fillRect(footer, QColor(RED if self.warn else "#030912"))
        if self.times:
            font = QFont("Consolas"); font.setBold(True); font.setPointSize(13); painter.setFont(font)
            painter.setPen(QColor(TEXT))
            space = len(self.buttons) * (self.FOOTER - 4) + 8       # que el texto no quede bajo los botones
            painter.drawText(footer.adjusted(0, 0, -space, 0), Qt.AlignCenter, self.times)
        painter.setPen(QPen(self._color, 2))
        painter.drawRect(QRect(left, top, width, self.HEADER + height + self.FOOTER).adjusted(1, 1, -1, -1))


class MonitorColumn(QFrame):
    """Columna de transiciones entre los monitores: termina a la altura de la imagen de los
    monitores (no hasta abajo de la fila, donde ellos ya no dibujan nada)."""

    def __init__(self):
        super().__init__()
        self._height = 0

    def follow(self, height):
        if height != self._height:
            self._height = height
            self.updateGeometry()

    def sizeHint(self):
        hint = super().sizeHint()
        return hint.expandedTo(QSize(hint.width(), self._height)) if self._height else hint


class VuMeter(QWidget):
    def __init__(self, width=34, height=90):
        super().__init__()
        self._levels = (-60.0, -60.0)
        self.setFixedWidth(width)
        self.setMinimumHeight(height)

    def set_levels(self, levels):
        if levels != self._levels:
            self._levels = levels
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#08111D"))
        bar = (self.width() - 6) // 2
        for index, level in enumerate(self._levels):
            x = 2 + index * (bar + 2)
            fraction = (max(-60.0, min(0.0, level)) + 60.0) / 60.0
            height = int((self.height() - 4) * fraction)
            color = QColor("#FF3B4D" if level >= -6 else "#F3C63F" if level >= -12 else "#25DB72")
            painter.fillRect(x, 2, bar, self.height() - 4, QColor("#0E1B2D"))
            painter.fillRect(x, self.height() - 2 - height, bar, height, color)


class Thumb(QWidget):
    clicked = Signal()
    double_clicked = Signal()

    def __init__(self):
        super().__init__()
        self._image, self._source = None, QRect()
        self.setFixedSize(*THUMB_SIZE)
        self.setCursor(Qt.PointingHandCursor)

    def set_image(self, image, source):
        self._image, self._source = image, source
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#02060C"))
        if self._image is not None:
            painter.drawImage(self.rect(), self._image, self._source)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.double_clicked.emit()


class InputTile(QFrame):
    """Una entrada: clic la manda a preview, doble clic la pone al aire por corte."""

    def __init__(self, window, item):
        super().__init__()
        self.window_, self.number = window, item.number
        self.setObjectName("tile")
        self.setFixedWidth(THUMB_SIZE[0] + 14)
        layout = QVBoxLayout(self); layout.setContentsMargins(6, 5, 6, 6); layout.setSpacing(4)
        self.header = QLabel(); self.header.setObjectName("tileTitle")
        layout.addWidget(self.header)
        self.thumb = Thumb()
        self.thumb.clicked.connect(lambda: window.engine.set_preview(self.number))
        self.thumb.double_clicked.connect(lambda: window.engine.take(self.number))
        layout.addWidget(self.thumb)
        self.kind = QLabel(); self.kind.setObjectName("tileKind")
        layout.addWidget(self.kind)
        row = QHBoxLayout(); row.setSpacing(3)
        self.play = QPushButton("▶"); self.play.setObjectName("mini")
        self.play.clicked.connect(self._toggle_play)
        row.addWidget(self.play)
        self.overlay_buttons = []
        for slot in range(4):   # el motor tiene 8 overlays; del 5 al 8 se manejan por API
            button = QPushButton(str(slot + 1)); button.setObjectName("mini")
            button.setToolTip(tr("Overlay {n}: superpone esta entrada sobre el programa", n=slot + 1))
            button.clicked.connect(lambda _=False, s=slot: self._toggle_overlay(s))
            row.addWidget(button)
            self.overlay_buttons.append(button)
        close = QPushButton("✕"); close.setObjectName("mini"); close.setToolTip(tr("Quitar la entrada"))
        close.clicked.connect(lambda: window.remove_input(self.number))
        row.addWidget(close)
        layout.addLayout(row)
        self.thumb.setVisible(not window.config["input_list"])

    # En la vista de lista no hay miniatura: el clic y el doble clic valen sobre toda la entrada.
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.window_.engine.set_preview(self.number)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.window_.engine.take(self.number)

    def _item(self):
        return self.window_.engine.inputs.get(self.number)

    def _toggle_play(self):
        item = self._item()
        if item is not None and item.can_play:
            item.playing = not item.playing

    def _toggle_overlay(self, slot):
        engine = self.window_.engine
        active = engine.overlay_slot(self.number) == slot
        engine.set_overlay(slot, None if active else self.number)

    def refresh(self):
        engine, item = self.window_.engine, self._item()
        if item is None:
            return
        state = "program" if engine.program is item else "preview" if engine.preview is item else ""
        if self.property("bus") != state:
            self.setProperty("bus", state)
            self.style().unpolish(self); self.style().polish(self)
        self.header.setText(f"{item.number}  {item.title}")
        self.header.setToolTip(item.source)
        detail = KIND_LABELS[item.kind]
        if item.kind == "list":
            detail += f"  {item.index + 1}/{len(item.items)}" if item.items else "  " + tr("vacía")
        if item.error:
            detail = tr("ERROR") + ": " + tr(item.error)
        elif item.can_play and item.duration:
            detail += f"  {clock(item.position)} / {clock(item.duration)}"
        self.kind.setText(detail)
        self.kind.setStyleSheet(f"color:{RED}" if item.error else "")
        self.play.setText("⏸" if item.playing else "▶")
        self.play.setEnabled(item.can_play)
        active = engine.overlay_slot(self.number)
        for slot, button in enumerate(self.overlay_buttons):
            name = "miniOn" if slot == active else "mini"
            if button.objectName() != name:
                button.setObjectName(name)
                button.style().unpolish(button); button.style().polish(button)


class AudioStrip(QFrame):
    """Canal del mezclador de audio: vúmetro (ya con volumen y mute), volumen y mute de una entrada."""
    KINDS = ("video", "list", "multi")      # las que pueden traer audio

    def __init__(self, window, item):
        super().__init__()
        self.window_, self.number = window, item.number
        self.setObjectName("tile")
        self.setFixedWidth(74)
        layout = QVBoxLayout(self); layout.setContentsMargins(5, 4, 5, 5); layout.setSpacing(3)
        self.header = QLabel(); self.header.setObjectName("tileTitle"); self.header.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.header)
        row = QHBoxLayout(); row.setSpacing(4)
        self.vu = VuMeter(18, 60); row.addWidget(self.vu)
        self.volume = QSlider(Qt.Vertical); self.volume.setRange(0, 150)
        self.volume.setToolTip(tr("Volumen (100 = original)"))
        self.volume.valueChanged.connect(self._set_volume)
        row.addWidget(self.volume)
        layout.addLayout(row, 1)
        self.mute = QPushButton("M"); self.mute.setObjectName("mute"); self.mute.setCheckable(True)
        self.mute.setToolTip(tr("Silenciar la entrada"))
        self.mute.clicked.connect(self._set_mute)
        layout.addWidget(self.mute)

    def _item(self):
        return self.window_.engine.inputs.get(self.number)

    def _set_volume(self, value):
        item = self._item()
        if item is not None:
            item.volume = value / 100.0
            self.volume.setToolTip(f"{tr('Volumen (100 = original)')}: {value}")

    def _set_mute(self, on):
        item = self._item()
        if item is not None:
            item.muted = on

    def refresh(self):
        engine, item = self.window_.engine, self._item()
        if item is None:
            return
        state = "program" if engine.program is item else "preview" if engine.preview is item else ""
        if self.property("bus") != state:
            self.setProperty("bus", state)
            self.style().unpolish(self); self.style().polish(self)
        self.header.setText(str(item.number))
        self.setToolTip(f"{item.number}  {item.title}")
        self.vu.set_levels(item.vu)
        if not self.volume.isSliderDown() and self.volume.value() != round(item.volume * 100):
            self.volume.blockSignals(True); self.volume.setValue(round(item.volume * 100)); self.volume.blockSignals(False)
        if self.mute.isChecked() != item.muted:
            self.mute.setChecked(item.muted)
        name = "muteOn" if item.muted else "mute"
        if self.mute.objectName() != name:
            self.mute.setObjectName(name)
            self.mute.style().unpolish(self.mute); self.mute.style().polish(self.mute)


def polish_as(widget, name):
    """Cambia el objectName (el estilo) solo si hace falta: repintar el estilo cuesta."""
    if widget.objectName() != name:
        widget.setObjectName(name)
        widget.style().unpolish(widget); widget.style().polish(widget)


class BusStrip(QFrame):
    """Canal del mezclador para el master ("M") o un bus A..G: vúmetro, volumen, silencio y, en los
    buses, "→M" (el bus también suena en el master)."""

    def __init__(self, window, name):
        super().__init__()
        self.window_, self.name = window, name
        self.setObjectName("tile")
        self.setProperty("bus", "program" if name == MASTER else "")
        self.setFixedWidth(74)
        layout = QVBoxLayout(self); layout.setContentsMargins(5, 4, 5, 5); layout.setSpacing(3)
        header = QLabel("MASTER" if name == MASTER else f"BUS {name}")
        header.setObjectName("tileTitle"); header.setAlignment(Qt.AlignCenter)
        layout.addWidget(header)
        row = QHBoxLayout(); row.setSpacing(4)
        self.vu = VuMeter(18, 60); row.addWidget(self.vu)
        self.volume = QSlider(Qt.Vertical); self.volume.setRange(0, 150)
        self.volume.setToolTip(tr("Volumen maestro") if name == MASTER else tr("Volumen del bus {name}", name=name))
        self.volume.valueChanged.connect(self._set_volume)
        row.addWidget(self.volume)
        layout.addLayout(row, 1)
        buttons = QHBoxLayout(); buttons.setSpacing(3)
        self.mute = QPushButton("M"); self.mute.setObjectName("mute"); self.mute.setCheckable(True)
        self.mute.setToolTip(tr("Silenciar el audio del programa (todas las salidas)") if name == MASTER
                             else tr("Silenciar el bus {name}", name=name))
        self.mute.clicked.connect(self._set_mute)
        buttons.addWidget(self.mute)
        self.send = None
        if name != MASTER:
            self.send = QPushButton("→M"); self.send.setObjectName("mini"); self.send.setCheckable(True)
            self.send.setToolTip(tr("El bus {name} también suena en el master", name=name))
            self.send.clicked.connect(self._set_send)
            buttons.addWidget(self.send)
        layout.addLayout(buttons)

    def _bus(self):
        return None if self.name == MASTER else self.window_.engine.buses[self.name]

    def _set_volume(self, value):
        engine, bus = self.window_.engine, self._bus()
        if bus is None:
            engine.master_volume = value / 100.0
        else:
            bus._fade, bus.volume = None, value / 100.0      # mover el volumen corta un fundido en curso

    def _set_mute(self, on):
        bus = self._bus()
        if bus is None:
            self.window_.engine.master_muted = on
        else:
            bus.muted = on

    def _set_send(self, on):
        self._bus().send = on

    def refresh(self):
        engine, bus = self.window_.engine, self._bus()
        volume, muted, vu = (engine.master_volume, engine.master_muted, engine.vu) if bus is None \
            else (bus.volume, bus.muted, bus.vu)
        self.vu.set_levels(vu)
        # También los cambian la API y sus fundidos.
        if not self.volume.isSliderDown() and self.volume.value() != round(volume * 100):
            self.volume.blockSignals(True); self.volume.setValue(round(volume * 100)); self.volume.blockSignals(False)
        if self.mute.isChecked() != muted:
            self.mute.setChecked(muted)
        polish_as(self.mute, "muteOn" if muted else "mute")
        if self.send is not None:
            if self.send.isChecked() != bus.send:
                self.send.setChecked(bus.send)
            polish_as(self.send, "miniOn" if bus.send else "mini")


class ListDialog(QDialog):
    """Editor de una entrada tipo lista: orden por arrastre, doble clic salta al ítem."""

    def __init__(self, parent, item):
        super().__init__(parent)
        self.item = item
        self.setWindowTitle(tr("Lista - {title}", title=item.title))
        self.resize(560, 420)
        layout = QVBoxLayout(self)
        self.view = QListWidget()
        self.view.setDragDropMode(QAbstractItemView.InternalMove)
        self.view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.view.itemDoubleClicked.connect(self._jump)
        layout.addWidget(self.view)
        for path in item.items:
            self._append(path)
        row = QHBoxLayout()
        add = QPushButton(tr("＋ Agregar archivos")); add.clicked.connect(self._add); row.addWidget(add)
        remove = QPushButton(tr("Quitar")); remove.clicked.connect(self._remove); row.addWidget(remove)
        row.addStretch()
        self.loop = QCheckBox(tr("Repetir la lista")); self.loop.setChecked(item.loop); row.addWidget(self.loop)
        layout.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Paso de un video al siguiente")))
        self.effect = QComboBox()
        self.effect.addItem(tr("Corte"), "cut")
        for key, label in EFFECTS.items():
            self.effect.addItem(tr(label), key)
        self.effect.setCurrentIndex(max(0, self.effect.findData(item.list_effect)))
        row.addWidget(self.effect, 1)
        self.effect_ms = QSpinBox(); self.effect_ms.setRange(100, 5000); self.effect_ms.setSingleStep(100)
        self.effect_ms.setSuffix(" ms"); self.effect_ms.setValue(int(item.list_ms))
        self.effect_ms.setToolTip(tr("Duración de la transición; empieza ese tiempo antes de que termine el video"))
        row.addWidget(self.effect_ms)
        self.effect.currentIndexChanged.connect(lambda _: self.effect_ms.setEnabled(self.effect.currentData() != "cut"))
        self.effect_ms.setEnabled(item.list_effect != "cut")
        layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _append(self, path):
        self.view.addItem(Path(path).name)
        self.view.item(self.view.count() - 1).setData(Qt.UserRole, path)
        self.view.item(self.view.count() - 1).setToolTip(path)

    def _add(self):
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Agregar a la lista"), "", VIDEO_FILTER)
        for path in paths:
            self._append(path)

    def _remove(self):
        for entry in self.view.selectedItems():
            self.view.takeItem(self.view.row(entry))

    def _jump(self, entry):
        self.apply()
        self.item.jump(self.view.row(entry))

    def paths(self):
        return [self.view.item(row).data(Qt.UserRole) for row in range(self.view.count())]

    def apply(self):
        with self.item.engine.lock:
            if self.paths() != self.item.items:
                self.item.set_items(self.paths())
            self.item.set_loop(self.loop.isChecked())
            self.item.list_effect = self.effect.currentData()
            self.item.list_ms = self.effect_ms.value()

    def accept(self):
        self.apply()
        super().accept()


def input_box(engine, selected=None, skip=None, empty=None):
    """Lista desplegable con las entradas del motor; el dato de cada una es su key."""
    box = QComboBox()
    if empty:
        box.addItem(empty, "")
    with engine.lock:
        items = [item for _, item in sorted(engine.inputs.items()) if item is not skip]
    for item in items:
        box.addItem(f"{item.number}  {item.title}", item.key)
    box.setCurrentIndex(max(0, box.findData(selected or "")))
    return box


def percent_box(value, low=-100, high=200):
    box = QSpinBox(); box.setRange(low, high); box.setSuffix(" %"); box.setValue(round(value * 100))
    return box


class MultiDialog(QDialog):
    """Composición por capas (pantalla dividida, PiP): la capa 1 queda atrás de todas."""

    def __init__(self, parent, engine, item=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Pantalla dividida / PiP"))
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.title = QLineEdit(item.title if item is not None else tr("Composición"))
        form.addRow(tr("Nombre"), self.title)
        self.preset = QComboBox(); self.preset.addItem(tr("Elegir una disposición..."))
        for name in LAYOUTS:
            self.preset.addItem(tr(name), name)
        self.preset.activated.connect(self._apply_preset)
        form.addRow(tr("Disposición"), self.preset)
        layout.addLayout(form)
        grid = QGridLayout(); grid.setHorizontalSpacing(6)
        for column, text in enumerate(("Capa", "Entrada", "X", "Y", "Ancho", "Alto", "Encuadre")):
            grid.addWidget(QLabel(tr(text)), 0, column)
        layers = list(item.layers) if item is not None else []
        self.rows = []
        for index in range(LAYER_ROWS):
            layer = layers[index] if index < len(layers) else {}
            box = layer.get("box", (0.0, 0.0, 1.0, 1.0))
            on = QCheckBox(str(index + 1)); on.setChecked(layer.get("on", True)); on.setToolTip(tr("Capa visible"))
            source = input_box(engine, layer.get("input"), skip=item, empty=tr("(sin entrada)"))
            numbers = [percent_box(box[0]), percent_box(box[1]), percent_box(box[2], 0), percent_box(box[3], 0)]
            cover = QComboBox(); cover.addItem(tr("Rellenar (recorta)"), True); cover.addItem(tr("Entera (con bandas)"), False)
            cover.setCurrentIndex(0 if layer.get("cover", True) else 1)
            for column, widget in enumerate([on, source] + numbers + [cover]):
                grid.addWidget(widget, index + 1, column)
            self.rows.append((on, source, numbers, cover))
        layout.addLayout(grid)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _apply_preset(self, index):
        boxes = LAYOUTS.get(self.preset.itemData(index))
        if boxes is None:
            return
        for row, (on, source, numbers, cover) in enumerate(self.rows):
            used = row < len(boxes)
            on.setChecked(used)
            if not used:
                source.setCurrentIndex(0)
                continue
            for widget, value in zip(numbers, boxes[row]):
                widget.setValue(round(value * 100))
            cover.setCurrentIndex(0)

    def layers(self):
        return [{"input": source.currentData(), "box": [widget.value() / 100.0 for widget in numbers],
                 "cover": bool(cover.currentData()), "on": on.isChecked()}
                for on, source, numbers, cover in self.rows if source.currentData()]


class ChromaDialog(QDialog):
    """Chroma key de una entrada; los cambios se ven al instante y Cancelar los deshace."""

    def __init__(self, parent, item):
        super().__init__(parent)
        self.item, self._before = item, dict(item.chroma)
        self.setWindowTitle(tr("Chroma key - {title}", title=item.title))
        form = QFormLayout(self)
        self.on = QCheckBox(tr("Activar")); self.on.setChecked(bool(item.chroma.get("on")))
        self.on.toggled.connect(self._apply)
        form.addRow("", self.on)
        self.color = QPushButton(); self.color.clicked.connect(self._pick)
        self._color = str(item.chroma.get("color", "#00FF00"))
        form.addRow(tr("Color clave"), self.color)
        self.sliders = {}
        for key, label, top in (("tolerance", "Tolerancia", 60), ("soft", "Suavizado del borde", 50), ("spill", "Quitar reflejo", 100)):
            slider = QSlider(Qt.Horizontal); slider.setRange(0, top); slider.setMinimumWidth(260)
            slider.setValue(round(float(item.chroma.get(key, 0.0)) * 100))
            slider.valueChanged.connect(self._apply)
            form.addRow(tr(label), slider)
            self.sliders[key] = slider
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self._apply()

    def _pick(self):
        color = QColorDialog.getColor(QColor(self._color), self, tr("Color clave"))
        if color.isValid():
            self._color = color.name().upper()
            self._apply()

    def _apply(self, *_):
        self.color.setText(self._color)
        self.color.setStyleSheet(f"background:{self._color};color:#07111F")
        self.item.chroma = dict({key: slider.value() / 100.0 for key, slider in self.sliders.items()},
                                on=self.on.isChecked(), color=self._color)

    def reject(self):
        self.item.chroma = self._before
        super().reject()


class ColourDialog(QDialog):
    """Corrección de color y recorte de una entrada; los cambios se ven al instante y Cancelar los
    deshace. Ganancia, gamma y lift se mueven en los tres canales a la vez (por canal: la API)."""
    # clave → (texto, mínimo, máximo, escala del deslizador)
    SLIDERS = {"hue": ("Tono (grados)", -180, 180, 1.0), "saturation": ("Saturación", -100, 100, 100.0),
               "gain": ("Ganancia (brillo)", 0, 300, 100.0), "gamma": ("Gamma (medios tonos)", 10, 300, 100.0),
               "lift": ("Lift (negros)", -50, 50, 100.0)}
    SIDES = (("Izquierda", 0), ("Arriba", 1), ("Derecha", 2), ("Abajo", 3))

    def __init__(self, parent, item):
        super().__init__(parent)
        self.item, self._before = item, (dict(item.cc), tuple(item.crop))
        self.setWindowTitle(tr("Color y recorte - {title}", title=item.title))
        form = QFormLayout(self)
        self.sliders, self.labels, self._touched = {}, {}, set()
        for key, (label, low, high, scale) in self.SLIDERS.items():
            value = item.cc[key]
            value = sum(value) / 3.0 if isinstance(value, list) else value
            row = QHBoxLayout()
            slider = QSlider(Qt.Horizontal); slider.setRange(low, high); slider.setMinimumWidth(260)
            slider.setValue(round(value * scale))
            slider.valueChanged.connect(lambda _=0, k=key: self._apply(k))
            shown = QLabel(); shown.setMinimumWidth(44)
            row.addWidget(slider, 1); row.addWidget(shown)
            form.addRow(tr(label), row)
            self.sliders[key], self.labels[key] = slider, shown
        self.crop = []
        for label, side in self.SIDES:
            box = QSpinBox(); box.setRange(0, 95); box.setSuffix(" %")
            box.setValue(round((item.crop[side] if side < 2 else 1.0 - item.crop[side]) * 100))
            box.valueChanged.connect(lambda _=0: self._apply())
            form.addRow(tr("Recorte: {side}", side=tr(label)), box)
            self.crop.append(box)
        reset = QPushButton(tr("Volver a lo original")); reset.clicked.connect(self._reset)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        buttons.addButton(reset, QDialogButtonBox.ResetRole)
        form.addRow(buttons)
        self._show_values()

    def _show_values(self):
        for key, (_, _, _, scale) in self.SLIDERS.items():
            value = self.sliders[key].value() / scale
            self.labels[key].setText(f"{value:+.0f}°" if key == "hue" else f"{value:.2f}")

    def _apply(self, key=None):
        if key is not None:
            self._touched.add(key)
        cc = dict(self.item.cc)
        for name in self._touched:        # lo que no se tocó queda como estaba (incluso por canal)
            value = self.sliders[name].value() / self.SLIDERS[name][3]
            cc[name] = [value] * 3 if isinstance(CC_DEFAULT[name], list) else value
        left, top, right, bottom = (box.value() / 100.0 for box in self.crop)
        with self.item.engine.lock:
            self.item.cc = normal_cc(cc)
            try:
                self.item.set_crop((left, top, 1.0 - right, 1.0 - bottom))
            except ValueError:
                pass                       # no deja nada visible: queda el recorte anterior
        self._show_values()

    def _reset(self):
        for key, slider in self.sliders.items():
            default = CC_DEFAULT[key]
            slider.setValue(round((default[0] if isinstance(default, list) else default) * self.SLIDERS[key][3]))
        for box in self.crop:
            box.setValue(0)

    def reject(self):
        with self.item.engine.lock:
            self.item.cc, self.item.crop = self._before
        super().reject()


class DataDialog(QDialog):
    """Fuentes de datos: cada planilla (CSV o una hoja de Excel), su fila actual, el avance
    automático y los vínculos columna → campo de un título. Los cambios rigen enseguida."""

    def __init__(self, parent, engine, data):
        super().__init__(parent)
        self.engine, self.data = engine, data
        self.setWindowTitle(tr("Fuentes de datos"))
        self.resize(980, 560)
        self._filling = False
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        self.list = QListWidget(); self.list.setMinimumWidth(220)
        self.list.currentRowChanged.connect(lambda _: self._show())
        left.addWidget(self.list, 1)
        add = QPushButton(tr("＋ Agregar planilla...")); add.clicked.connect(self._add); left.addWidget(add)
        remove = QPushButton(tr("Quitar")); remove.clicked.connect(self._remove); left.addWidget(remove)
        root.addLayout(left)

        right = QVBoxLayout()
        form = QFormLayout()
        self.name = QLineEdit(); self.name.editingFinished.connect(self._rename)
        form.addRow(tr("Nombre (el que usa la API)"), self.name)
        self.path = QLabel(); self.path.setObjectName("muted"); self.path.setWordWrap(True)
        form.addRow(tr("Archivo"), self.path)
        self.table = QComboBox(); self.table.activated.connect(lambda _: self._set_table())
        form.addRow(tr("Hoja"), self.table)
        rows = QHBoxLayout()
        previous = QPushButton("◀"); previous.clicked.connect(lambda: self._step(-1)); rows.addWidget(previous)
        self.row = QSpinBox(); self.row.setMinimum(1); self.row.valueChanged.connect(self._select)
        rows.addWidget(self.row)
        self.count = QLabel(); rows.addWidget(self.count)
        following = QPushButton("▶"); following.clicked.connect(lambda: self._step(1)); rows.addWidget(following)
        rows.addStretch()
        form.addRow(tr("Fila"), rows)
        auto = QHBoxLayout()
        self.interval = QSpinBox(); self.interval.setRange(0, 3600); self.interval.setSuffix(tr(" s"))
        self.interval.setSpecialValueText(tr("No")); self.interval.valueChanged.connect(self._set_interval)
        auto.addWidget(self.interval)
        self.play = QPushButton(tr("▶ Avanzar solo")); self.play.setCheckable(True)
        self.play.clicked.connect(lambda on: self.data.set_playing(self._source(), on) if self._source() else None)
        auto.addWidget(self.play); auto.addStretch()
        form.addRow(tr("Avance automático cada"), auto)
        self.error = QLabel(); self.error.setStyleSheet(f"color:{RED}")
        form.addRow("", self.error)
        right.addLayout(form)
        right.addWidget(QLabel(tr("Fila actual")))
        self.values = QTableWidget(0, 2); self.values.setHorizontalHeaderLabels([tr("Columna"), tr("Valor")])
        self.values.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.values.verticalHeader().setVisible(False); self.values.setEditTriggers(QAbstractItemView.NoEditTriggers)
        right.addWidget(self.values, 1)
        right.addWidget(QLabel(tr("Vínculos: qué columna va a qué campo (id del elemento) de qué título")))
        self.links = QTableWidget(0, 3); self.links.setHorizontalHeaderLabels([tr("Título"), tr("Campo"), tr("Columna")])
        self.links.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.links.verticalHeader().setVisible(False)
        right.addWidget(self.links, 1)
        buttons = QHBoxLayout()
        add_link = QPushButton(tr("＋ Agregar vínculo")); add_link.clicked.connect(lambda: self._add_link({}))
        buttons.addWidget(add_link)
        remove_link = QPushButton(tr("Quitar vínculo")); remove_link.clicked.connect(self._remove_link)
        buttons.addWidget(remove_link)
        buttons.addStretch()
        close = QPushButton(tr("Cerrar")); close.clicked.connect(self.accept); buttons.addWidget(close)
        right.addLayout(buttons)
        root.addLayout(right, 1)
        self._fill_list()

    def _source(self):
        index = self.list.currentRow()
        return self.data.sources[index] if 0 <= index < len(self.data.sources) else None

    def _fill_list(self, select=None):
        self.list.blockSignals(True)
        self.list.clear()
        for source in self.data.sources:
            self.list.addItem(source.label)
        self.list.blockSignals(False)
        self.list.setCurrentRow(select if select is not None else (0 if self.data.sources else -1))
        self._show()

    def _show(self):
        source = self._source()
        self._filling = True
        try:
            for widget in (self.name, self.table, self.row, self.interval, self.play, self.links, self.values):
                widget.setEnabled(source is not None)
            self.values.setRowCount(0)
            self.links.setRowCount(0)
            if source is None:
                self.name.clear(); self.path.clear(); self.count.clear(); self.error.clear(); self.table.clear()
                return
            self.name.setText(source.name)
            self.path.setText(source.path)
            self.table.clear()
            tables = []
            if Path(source.path).suffix.lower() in EXCEL_EXTENSIONS:
                try:
                    tables = excel_tables(source.path)
                except Exception:
                    pass
            self.table.addItems(tables)
            self.table.setCurrentIndex(max(0, tables.index(source.table)) if source.table in tables else 0)
            self.table.setEnabled(len(tables) > 1)
            self.row.setMaximum(max(1, len(source.rows)))
            self.row.setValue(source.row + 1)
            self.count.setText(tr("de {n}", n=len(source.rows)))
            self.interval.setValue(round(source.interval))
            self.play.setChecked(source.playing)
            self.error.setText(tr(source.error) if source.error else "")
            self._show_values(source)
            for binding in source.bindings:
                self._add_link(binding)
        finally:
            self._filling = False

    def _show_values(self, source):
        values = source.current()
        self.values.setRowCount(0)
        for column in source.columns:
            row = self.values.rowCount()
            self.values.insertRow(row)
            self.values.setItem(row, 0, QTableWidgetItem(column))
            self.values.setItem(row, 1, QTableWidgetItem(values.get(column, "")))

    def _add(self):
        extensions = " ".join(f"*{e}" for e in DATA_FILTER_EXTENSIONS)
        path, _ = QFileDialog.getOpenFileName(self, tr("Planilla"), "", f"{tr('Planillas')} ({extensions});;{tr('Todos')} (*.*)")
        if not path:
            return
        base = Path(path).stem
        name, number = base, 2
        while self.data.find(name) is not None:
            name, number = f"{base} {number}", number + 1
        table = ""
        if Path(path).suffix.lower() in EXCEL_EXTENSIONS:
            try:
                table = (excel_tables(path) or [""])[0]
            except Exception as exc:
                QMessageBox.warning(self, "TopoPro Engine", tr("No se pudo abrir la planilla: {error}", error=exc))
                return
        self.data.add(DataSource(name, path, table))
        self._fill_list(len(self.data.sources) - 1)

    def _remove(self):
        source = self._source()
        if source is not None:
            self.data.remove(source)
            self._fill_list()

    def _rename(self):
        source = self._source()
        name = self.name.text().strip()
        if source is None or self._filling or not name or name == source.name:
            return
        if self.data.find(name, source.table) not in (None, source):
            QMessageBox.warning(self, "TopoPro Engine", tr("Ya hay una fuente con ese nombre."))
            self.name.setText(source.name)
            return
        source.name = name
        self.list.currentItem().setText(source.label)

    def _set_table(self):
        source = self._source()
        if source is None or self._filling:
            return
        source.table, source.row = self.table.currentText(), 0
        source.reload(force=True)
        self.list.currentItem().setText(source.label)
        self._show()

    def _select(self, value):
        source = self._source()
        if source is None or self._filling or not source.rows:
            return
        self.data.select(source, value - 1)
        self._show_values(source)

    def _step(self, delta):
        source = self._source()
        if source is not None and source.rows:
            self.data.step(source, delta)
            self._show()

    def _set_interval(self, value):
        source = self._source()
        if source is not None and not self._filling:
            source.interval = float(value)

    def _add_link(self, binding):
        source = self._source()
        if source is None:
            return
        row = self.links.rowCount()
        self.links.insertRow(row)
        title = QComboBox()
        with self.engine.lock:
            titles = [item for _, item in sorted(self.engine.inputs.items()) if item.kind == "title"]
        for item in titles:
            title.addItem(f"{item.number}  {item.title}", item.key)
        if binding.get("input") and title.findData(binding["input"]) < 0:
            title.addItem(binding.get("title") or binding["input"], binding["input"])   # ya no está: se conserva
        title.setCurrentIndex(max(0, title.findData(binding.get("input", ""))))
        field = QLineEdit(binding.get("field", "")); field.setPlaceholderText(tr("id del elemento"))
        column = QComboBox(); column.addItems(source.columns)
        column.setCurrentIndex(max(0, column.findText(binding.get("column", ""))))
        for index, widget in enumerate((title, field, column)):
            self.links.setCellWidget(row, index, widget)
        title.currentIndexChanged.connect(lambda _: self._store_links())
        field.editingFinished.connect(self._store_links)
        column.currentIndexChanged.connect(lambda _: self._store_links())
        if not self._filling:
            self._store_links()

    def _remove_link(self):
        row = self.links.currentRow()
        if row >= 0:
            self.links.removeRow(row)
            self._store_links()

    def _store_links(self):
        source = self._source()
        if source is None or self._filling:
            return
        links = []
        for row in range(self.links.rowCount()):
            title, field, column = (self.links.cellWidget(row, c) for c in range(3))
            if title.currentData() and field.text().strip() and column.currentText():
                links.append({"input": title.currentData(), "title": title.currentText().split("  ", 1)[-1],
                              "field": field.text().strip(), "column": column.currentText()})
        source.bindings = links
        self.data.apply(source)             # que se vea enseguida con la fila actual


# Funciones habituales para un disparador; el campo es editable: vale cualquier función de la API.
TRIGGER_FUNCTIONS = ("Cut", "Fade", "Transition1", "Transition2", "Transition3", "Transition4", "Stinger1",
                     "Stinger2", "PreviewInput", "Play", "Pause", "Restart", "NextItem", "OverlayInput1In",
                     "OverlayInput1Out", "OverlayInput2In", "OverlayInput2Out", "LBarIn", "LBarOut", "AudioOn",
                     "AudioOff", "SnapshotInput", "Snapshot", "StartRecording", "StopRecording", "ScriptStart",
                     "ScriptStop", "AudioBusOn", "AudioBusOff", "SetBusAVolumeFade", "SetDynamicInput1",
                     "SetDynamicValue1")


class InputOptionsDialog(QDialog):
    """Opciones de una entrada: qué hace al salir al aire, retardos y disparadores."""

    def __init__(self, parent, engine, item):
        super().__init__(parent)
        self.engine, self.item = engine, item
        self.setWindowTitle(tr("Opciones de la entrada - {title}", title=item.title))
        self.resize(860, 0)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.auto_play = QCheckBox(tr("Reproducir al salir al aire (programa u overlay)"))
        self.auto_pause = QCheckBox(tr("Pausar al dejar el aire"))
        self.auto_restart = QCheckBox(tr("Empezar desde el principio cada vez que sale al aire"))
        for box, on in ((self.auto_play, item.auto_play), (self.auto_pause, item.auto_pause),
                        (self.auto_restart, item.auto_restart)):
            box.setChecked(on)
            form.addRow("", box)
        self.video_delay, self.audio_delay = QSpinBox(), QSpinBox()
        for box, value, step in ((self.video_delay, item.video_delay_ms, 40), (self.audio_delay, item.audio_delay_ms, 10)):
            box.setRange(0, MAX_DELAY_MS); box.setSingleStep(step); box.setSuffix(" ms")
            box.setSpecialValueText(tr("Sin retardo")); box.setValue(int(value))
        form.addRow(tr("Retardo de la imagen"), self.video_delay)
        form.addRow(tr("Retardo del audio"), self.audio_delay)
        note = QLabel(tr("Para emparejar una cámara o un NDI cuyo audio y video llegan desfasados: se atrasa\n"
                         "lo que llega antes."))
        note.setObjectName("muted")
        form.addRow("", note)
        self.gain = QSpinBox(); self.gain.setRange(0, int(MAX_GAIN_DB)); self.gain.setSuffix(" dB")
        self.gain.setValue(round(item.gain_db))
        form.addRow(tr("Ganancia del audio"), self.gain)
        balance = QHBoxLayout()
        self.balance = QSlider(Qt.Horizontal); self.balance.setRange(-100, 100); self.balance.setValue(round(item.balance * 100))
        self.balance_label = QLabel()
        self.balance.valueChanged.connect(self._show_balance)
        self._show_balance(self.balance.value())
        center = QPushButton(tr("Centro")); center.clicked.connect(lambda: self.balance.setValue(0))
        balance.addWidget(QLabel(tr("I"))); balance.addWidget(self.balance, 1); balance.addWidget(QLabel(tr("D")))
        balance.addWidget(self.balance_label); balance.addWidget(center)
        form.addRow(tr("Balance"), balance)
        self.audio_always = QCheckBox(tr("Audio siempre al aire (suena aunque la entrada no esté en programa)"))
        self.audio_always.setChecked(not item.audio_auto)
        form.addRow("", self.audio_always)
        buses = QHBoxLayout()
        self.bus_boxes = {}
        for name in MASTER + BUSES:
            box = QCheckBox("Master" if name == MASTER else name); box.setChecked(name in item.buses)
            buses.addWidget(box)
            self.bus_boxes[name] = box
        buses.addStretch()
        form.addRow(tr("Buses de audio"), buses)
        note = QLabel(tr("Master es el audio del programa. Los buses A a G son mezclas aparte: en Configurar → Audio\n"
                         "cada salida (stream, grabación, NDI, monitor) elige si sale con el master o con un bus."))
        note.setObjectName("muted")
        form.addRow("", note)
        layout.addLayout(form)

        caption = QLabel(tr("Disparadores: cuando pasa algo con esta entrada, el motor ejecuta una función de la API"))
        layout.addWidget(caption)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels([tr("Cuando"), tr("Función"), tr("Entrada"), tr("Valor"), tr("Segundos")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setMinimumHeight(200)
        layout.addWidget(self.table)
        for trigger in item.triggers:
            self._add_row(trigger)
        row = QHBoxLayout()
        add = QPushButton(tr("＋ Agregar disparador")); add.clicked.connect(lambda: self._add_row({})); row.addWidget(add)
        remove = QPushButton(tr("Quitar")); remove.clicked.connect(self._remove_row); row.addWidget(remove)
        row.addStretch()
        layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _add_row(self, trigger):
        row = self.table.rowCount()
        self.table.insertRow(row)
        event = QComboBox()
        for key, label in TRIGGER_EVENTS.items():
            event.addItem(tr(label), key)
        event.setCurrentIndex(max(0, event.findData(trigger.get("event", "completion"))))
        function = QComboBox(); function.setEditable(True); function.addItems(TRIGGER_FUNCTIONS)
        function.setCurrentText(str(trigger.get("function", "Cut")))
        target = input_box(self.engine, trigger.get("input", ""), empty=tr("(ninguna: preview / programa)"))
        target.insertItem(1, tr("(esta misma entrada)"), SELF_INPUT)
        for slot in range(1, 5):
            target.insertItem(1 + slot, tr("(entrada dinámica {n})", n=slot), f"Dynamic{slot}")
        target.setCurrentIndex(max(0, target.findData(trigger.get("input", ""))))
        value = QLineEdit(str(trigger.get("value", ""))); value.setPlaceholderText(tr("opcional"))
        seconds = QSpinBox(); seconds.setRange(1, 3600); seconds.setSuffix(" s")
        seconds.setValue(int(trigger.get("seconds") or 10))
        seconds.setEnabled(event.currentData() == "remaining")
        event.currentIndexChanged.connect(lambda _=0, e=event, s=seconds: s.setEnabled(e.currentData() == "remaining"))
        for column, widget in enumerate((event, function, target, value, seconds)):
            self.table.setCellWidget(row, column, widget)

    def _show_balance(self, value):
        self.balance_label.setText(tr("centro") if value == 0 else f"{abs(value)} % {tr('izq.') if value < 0 else tr('der.')}")

    def _remove_row(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)

    def triggers(self):
        found = []
        for row in range(self.table.rowCount()):
            event, function, target, value, seconds = (self.table.cellWidget(row, c) for c in range(5))
            name = function.currentText().strip()
            if not name:
                continue
            entry = {"event": event.currentData(), "function": name, "input": target.currentData() or "",
                     "value": value.text().strip()}
            if entry["event"] == "remaining":
                entry["seconds"] = seconds.value()
            found.append(entry)
        return found

    def accept(self):
        item = self.item
        with self.engine.lock:
            item.auto_play, item.auto_pause = self.auto_play.isChecked(), self.auto_pause.isChecked()
            item.auto_restart = self.auto_restart.isChecked()
            item.set_delays(self.video_delay.value(), self.audio_delay.value())
            item.set_gain(self.gain.value())
            item.set_balance(self.balance.value() / 100.0)
            item.audio_auto = not self.audio_always.isChecked()
            if not item.audio_auto and item.can_play:
                item.playing = True     # suena siempre: tiene que estar corriendo
            item.triggers = self.triggers()
            item.buses = {name for name, box in self.bus_boxes.items() if box.isChecked()}
            self.engine._changed()
        super().accept()


class SetDialog(QDialog):
    """Set virtual: imagen de fondo, cámara con chroma key encima y, si hay, una imagen de frente."""

    def __init__(self, parent, engine):
        super().__init__(parent)
        self.setWindowTitle(tr("Set virtual"))
        self.resize(560, 0)
        form = QFormLayout(self)
        self.title = QLineEdit(tr("Set virtual"))
        form.addRow(tr("Nombre"), self.title)
        self.back = self._file_row(form, tr("Fondo del set (imagen)"))
        self.camera = input_box(engine)
        form.addRow(tr("Cámara o video con fondo verde"), self.camera)
        self.front = self._file_row(form, tr("Frente, opcional (PNG con transparencia)"))
        row = QHBoxLayout()
        self.numbers = [percent_box(0.0), percent_box(0.0), percent_box(1.0, 0), percent_box(1.0, 0)]
        for label, widget in zip(("X", "Y", "Ancho", "Alto"), self.numbers):
            row.addWidget(QLabel(tr(label))); row.addWidget(widget)
        form.addRow(tr("Ubicación de la cámara"), row)
        self.chroma = QCheckBox(tr("Activar el chroma key en la cámara (verde; se ajusta después con el botón Chroma)"))
        self.chroma.setChecked(True)
        form.addRow("", self.chroma)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _file_row(self, form, label):
        row = QHBoxLayout()
        edit = QLineEdit(); row.addWidget(edit, 1)
        browse = QPushButton("..."); row.addWidget(browse)
        browse.clicked.connect(lambda: edit.setText(QFileDialog.getOpenFileName(self, label, "", IMAGE_FILTER)[0] or edit.text()))
        form.addRow(label, row)
        return edit

    def accept(self):
        if not Path(self.back.text().strip()).is_file() or not self.camera.currentData():
            QMessageBox.warning(self, "TopoPro Engine", tr("Hacen falta la imagen de fondo y una entrada para la cámara."))
            return
        super().accept()


LBAR_FILTER = (tr("Imagen o video") + " (*.png *.jpg *.jpeg *.bmp *.webp *.mp4 *.mov *.mkv *.avi *.webm *.mxf);;"
               + tr("Todos") + " (*.*)")


class LBarPreview(QWidget):
    """Dibujo de cómo queda la pantalla: la L de publicidad y el video achicado."""

    def __init__(self):
        super().__init__()
        self.position, self.size = "br", 0.75
        self.setFixedSize(256, 144)

    def paintEvent(self, event):
        painter = QPainter(self)
        width, height = self.width(), self.height()
        painter.fillRect(0, 0, width, height, QColor(YELLOW))
        x, y, w, h = lbar_box(self.position, self.size)
        box = QRect(round(x * width), round(y * height), round(w * width), round(h * height))
        painter.fillRect(box, QColor(PANEL_2))
        painter.setPen(QPen(QColor(CYAN), 2))
        painter.drawRect(box.adjusted(1, 1, -1, -1))
        painter.setPen(QColor(TEXT))
        painter.drawText(box, Qt.AlignCenter, tr("VIDEO"))
        painter.setPen(QColor("#07111F"))
        free = QRect(0 if x > 0 else box.right(), 0, width - box.width(), height)     # brazo vertical de la L
        font = painter.font(); font.setBold(True); painter.setFont(font)
        painter.drawText(free if free.width() > 20 else QRect(0, 0, width, height),
                         Qt.AlignCenter | Qt.TextWordWrap, tr("PUBLI"))


class LBarDialog(QDialog):
    """Publicidad, ubicación, tamaño y animación de la L."""

    def __init__(self, parent, lbar):
        super().__init__(parent)
        self.setWindowTitle(tr("L de publicidad"))
        self.resize(560, 0)
        form = QFormLayout(self)
        row = QHBoxLayout()
        self.source = QLineEdit(lbar["source"]); row.addWidget(self.source, 1)
        browse = QPushButton("..."); row.addWidget(browse)
        browse.clicked.connect(lambda: self.source.setText(QFileDialog.getOpenFileName(
            self, tr("Publicidad de la L"), self.source.text(), LBAR_FILTER)[0] or self.source.text()))
        form.addRow(tr("Publicidad (imagen o video)"), row)
        self.position = QComboBox()
        for key, label in LBAR_POSITIONS.items():
            self.position.addItem(tr(label), key)
        self.position.setCurrentIndex(max(0, self.position.findData(lbar["position"])))
        form.addRow(tr("Dónde va la L"), self.position)
        self.size = QSpinBox(); self.size.setRange(round(LBAR_SIZE_RANGE[0] * 100), round(LBAR_SIZE_RANGE[1] * 100))
        self.size.setSuffix(" %"); self.size.setValue(round(lbar["size"] * 100))
        form.addRow(tr("Tamaño del video"), self.size)
        self.ms = QSpinBox(); self.ms.setRange(0, 5000); self.ms.setSingleStep(100); self.ms.setSuffix(" ms")
        self.ms.setSpecialValueText(tr("Corte")); self.ms.setValue(int(lbar["ms"]))
        form.addRow(tr("Animación de entrada y salida"), self.ms)
        self.preview = LBarPreview()
        form.addRow("", self.preview)
        note = QLabel(tr("Diseñá la publicidad a pantalla completa (por ejemplo 1920x1080): el video del\n"
                         "programa tapa la esquina opuesta a la L. Un video de publicidad se repite solo."))
        note.setObjectName("muted")
        form.addRow(note)
        self.position.currentIndexChanged.connect(self._update_preview)
        self.size.valueChanged.connect(self._update_preview)
        self._update_preview()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _update_preview(self, *_):
        self.preview.position, self.preview.size = self.position.currentData(), self.size.value() / 100.0
        self.preview.update()

    def accept(self):
        path = self.source.text().strip()
        if path and "://" not in path and not Path(path).is_file():
            QMessageBox.warning(self, "TopoPro Engine", tr("No se encontró el archivo de la publicidad."))
            return
        super().accept()

    def values(self):
        return dict(source=self.source.text().strip(), position=self.position.currentData(),
                    size=self.size.value() / 100.0, ms=self.ms.value())


class SettingsDialog(QDialog):
    RESTART_KEYS = ("format", "api", "tcp_port")     # lo demás se aplica sin reiniciar

    VIDEO_KBPS = (500, 1000, 1500, 2500, 3500, 4500, 6000, 8000, 10000, 15000, 20000)
    AUDIO_KBPS = (64, 96, 128, 160, 192, 256, 320)

    def __init__(self, parent, config, ffmpeg):
        super().__init__(parent)
        self._ffmpeg = ffmpeg
        self.setWindowTitle(tr("Salidas y configuración"))
        self.resize(580, 0)
        stream = config["stream"]
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        page = QWidget(); form = QFormLayout(page); tabs.addTab(page, tr("Calidad del stream"))
        self.url = QLineEdit(stream["url"])
        self.url.setPlaceholderText(tr("srt://ip:puerto   rtmp://servidor/app/clave   rtmps://...   udp://ip:puerto?pkt_size=1316"))
        form.addRow(tr("Destino del stream"), self.url)
        self.key = self._key_box(stream.get("key", ""))
        form.addRow(tr("Clave del stream"), self.key)
        self.video = self._rate_box(self.VIDEO_KBPS, stream["video_kbps"], 80000)
        form.addRow(tr("Bitrate de video (kbps)"), self.video)
        size = QHBoxLayout()
        self.width_, self.height_ = QSpinBox(), QSpinBox()
        for box, limit, value in ((self.width_, 7680, stream["width"]), (self.height_, 4320, stream["height"])):
            box.setRange(0, limit); box.setSingleStep(2); box.setSpecialValueText(tr("Original")); box.setValue(int(value or 0))
        size.addWidget(self.width_, 1); size.addWidget(QLabel("X")); size.addWidget(self.height_, 1)
        form.addRow(tr("Tamaño de codificación"), size)
        self.audio = self._rate_box(self.AUDIO_KBPS, stream["audio_kbps"], 512)
        form.addRow(tr("Bitrate de audio (kbps)"), self.audio)
        self.encoder = QComboBox()
        for key, label in ENCODERS.items():
            self.encoder.addItem(label, key)
        self.encoder.setCurrentIndex(self.encoder.findData(resolve_encoder(ffmpeg, config["encoder"])))
        form.addRow(tr("Codificador de video (H264)"), self.encoder)
        self.profile = self._choice_box(PROFILES, stream["profile"])
        form.addRow(tr("Perfil"), self.profile)
        self.level = self._choice_box(LEVELS, stream["level"])
        form.addRow(tr("Nivel"), self.level)
        self.preset = QComboBox()
        self._fill_presets(stream["preset"])
        self.encoder.currentIndexChanged.connect(lambda _: self._fill_presets())
        form.addRow(tr("Preset"), self.preset)
        self.aspect = self._choice_box(ASPECTS, stream["aspect"])
        self.aspect.setToolTip(tr("Recorta el programa, centrado, a la proporción elegida"))
        form.addRow(tr("Proporción / recorte"), self.aspect)
        self.keyframe = QSpinBox(); self.keyframe.setRange(1, 10); self.keyframe.setSuffix(tr(" segundos"))
        self.keyframe.setValue(int(stream["keyframe_seconds"] or 2))
        form.addRow(tr("Cuadro clave cada"), self.keyframe)
        self.threads = QSpinBox(); self.threads.setRange(0, 64); self.threads.setSpecialValueText(tr("Auto"))
        self.threads.setValue(int(stream["threads"] or 0))
        form.addRow(tr("Hilos"), self.threads)
        checks = QHBoxLayout()
        self.strict_cbr = QCheckBox(tr("CBR estricto")); self.strict_cbr.setChecked(bool(stream["strict_cbr"]))
        self.strict_cbr.setToolTip(tr("Rellena el flujo para que el bitrate no baje del pedido"))
        self.nal_cbr = QCheckBox(tr("NAL CBR")); self.nal_cbr.setChecked(bool(stream["nal_cbr"]))
        self.nal_cbr.setToolTip(tr("Señaliza el flujo como CBR (HRD); lo piden algunos servidores y enlaces SRT/UDP"))
        self.aligned = QCheckBox(tr("Cuadros clave alineados")); self.aligned.setChecked(bool(stream["keyframe_aligned"]))
        self.aligned.setToolTip(tr("Cuadros clave a intervalo fijo, sin agregar otros en los cambios de escena"))
        for check in (self.strict_cbr, self.nal_cbr, self.aligned):
            checks.addWidget(check)
        checks.addStretch()
        form.addRow("", checks)
        self.extra = QLineEdit(stream["extra"])
        self.extra.setPlaceholderText(tr("opcional; si incluye -c:v, reemplaza al codificador elegido"))
        form.addRow(tr("Parámetros FFmpeg"), self.extra)
        extra_note = QLabel(tr("Destinos adicionales: salen a la vez con el botón STREAM, con la misma calidad."))
        extra_note.setObjectName("muted")
        form.addRow(extra_note)
        self.extra_streams = []
        for index, entry in enumerate(config["streams_extra"]):
            row = QHBoxLayout()
            url = QLineEdit(entry["url"]); url.setPlaceholderText(tr("vacío = no se usa")); row.addWidget(url, 3)
            key = self._key_box(entry["key"]); row.addWidget(key, 2)
            form.addRow(tr("Stream {n} (URL y clave)", n=index + 2), row)
            self.extra_streams.append((url, key))

        page = QWidget(); form = QFormLayout(page); tabs.addTab(page, tr("Transiciones"))
        note = QLabel(tr("Los botones 1 a 4 del centro (y Transition1..4 de la API)."))
        note.setObjectName("muted")
        form.addRow(note)
        self.transitions = []
        for index, entry in enumerate(config["transitions"]):
            row = QHBoxLayout()
            effect = QComboBox()
            effect.addItem(tr("Corte"), "cut")
            for key, label in EFFECTS.items():
                effect.addItem(tr(label), key)
            effect.setCurrentIndex(max(0, effect.findData(entry["effect"])))
            ms = QSpinBox(); ms.setRange(0, 10000); ms.setSingleStep(100); ms.setSuffix(" ms"); ms.setValue(int(entry["ms"]))
            effect.currentIndexChanged.connect(lambda _=0, e=effect, m=ms: m.setEnabled(e.currentData() != "cut"))
            ms.setEnabled(effect.currentData() != "cut")
            row.addWidget(effect, 1); row.addWidget(ms)
            form.addRow(tr("Transición {n}", n=index + 1), row)
            self.transitions.append((effect, ms))

        page = QWidget(); form = QFormLayout(page); tabs.addTab(page, tr("Motor"))
        self.ndi = QLineEdit(config["ndi_name"])
        form.addRow(tr("Nombre NDI®"), self.ndi)
        notice = QLabel(f'{tr(NDI_NOTICE)} {tr("Más información y descarga del NDI Runtime:")} '
                        f'<a href="{NDI_URL}" style="color:{CYAN}">{NDI_URL}</a>')
        notice.setOpenExternalLinks(True); notice.setWordWrap(True); notice.setObjectName("muted")
        form.addRow("", notice)
        self.format = QComboBox(); self.format.addItems(list(FORMATS)); self.format.setCurrentText(config["format"])
        form.addRow(tr("Formato de video"), self.format)
        self.api = QLineEdit(config["api"])
        self.api.setPlaceholderText(tr("127.0.0.1:8088   (0.0.0.0:8088 = todas las placas de red)"))
        form.addRow(tr("API HTTP, IP:puerto"), self.api)
        self.tcp_port = QSpinBox(); self.tcp_port.setRange(0, 65535); self.tcp_port.setValue(int(config["tcp_port"]))
        self.tcp_port.setSpecialValueText(tr("Apagada"))
        self.tcp_port.setToolTip(tr("0 = apagada. La de vMix (SUBSCRIBE TALLY, ACTS, XML, FUNCTION); usa la misma IP que la API HTTP."))
        form.addRow(tr("Puerto de la API TCP"), self.tcp_port)
        self.api_allow = QLineEdit(config.get("api_allow", "local"))
        self.api_allow.setPlaceholderText(tr("local = esta PC y la red local   * = cualquiera   o IPs: 192.168.1.20, 10.0.0.0/24"))
        self.api_allow.setToolTip(tr("Quién puede manejar el motor por la API. Esta PC siempre puede."))
        form.addRow(tr("Quién puede usar la API"), self.api_allow)
        self.api_password = QLineEdit(config.get("api_password", ""))
        self.api_password.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        self.api_password.setPlaceholderText(tr("vacía = sin contraseña"))
        self.api_password.setToolTip(tr("Con contraseña, cada llamada tiene que traer &Password=... (o usuario y clave del\n"
                                        "navegador). El Playout y las demás herramientas tienen que tenerla configurada."))
        form.addRow(tr("Contraseña de la API"), self.api_password)

        page = QWidget(); form = QFormLayout(page); tabs.addTab(page, tr("Audio"))
        note = QLabel(tr("De dónde sale el audio de cada salida: el master (el programa) o un bus A a G.\n"
                         "Qué entradas van a cada bus se elige en Opciones de cada entrada."))
        note.setObjectName("muted")
        form.addRow(note)
        self.output_audio = {}
        routes = config.get("output_audio") or {}
        for key, label in AUDIO_OUTPUTS.items():
            box = QComboBox()
            box.addItem("Master", MASTER)
            for name in BUSES:
                box.addItem(f"Bus {name}", name)
            box.setCurrentIndex(max(0, box.findData(routes.get(key, MASTER))))
            form.addRow(tr(label), box)
            self.output_audio[key] = box

        page = QWidget(); form = QFormLayout(page); self.stinger_tab = tabs.addTab(page, tr("Stingers"))
        self.tabs = tabs
        note = QLabel(tr("Video con transparencia (MOV ProRes 4444 o Animation). El corte es el momento en que\n"
                         "la animación tapa la pantalla: ahí el motor cambia de entrada por debajo.\n"
                         "Con \"Crear...\" armás uno con tu logo, tu texto y tus colores."))
        form.addRow(note)
        self.stingers = []
        for slot, entry in enumerate(config["stingers"]):
            row = QHBoxLayout()
            path = QLineEdit(entry["path"]); row.addWidget(path, 1)
            browse = QPushButton("..."); row.addWidget(browse)
            browse.clicked.connect(lambda _=False, e=path: e.setText(
                QFileDialog.getOpenFileName(self, tr("Video del stinger"), e.text(), STINGER_FILTER)[0] or e.text()))
            make = QPushButton(tr("Crear...")); make.setToolTip(tr("Armar este stinger con tu logo, texto y colores"))
            row.addWidget(make)
            cut = QSpinBox(); cut.setRange(0, 20000); cut.setSingleStep(50); cut.setPrefix(tr("corte a ")); cut.setSuffix(" ms")
            cut.setValue(int(entry["cut_ms"])); row.addWidget(cut)
            make.clicked.connect(lambda _=False, s=slot, e=path, c=cut: self._make_stinger(s, e, c, config["format"]))
            form.addRow(tr("Stinger {n}", n=slot + 1), row)
            self.stingers.append((path, cut))

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _make_stinger(self, slot, path, cut, video_format):
        dialog = StingerDialog(self, slot, path.text().strip(), video_format)
        if dialog.exec() and dialog.output:
            path.setText(dialog.output)
            cut.setValue(CUT_MS)

    @staticmethod
    def _key_box(value):
        """Clave del stream: oculta mientras no se edita (se ve en pantalla al compartirla)."""
        box = QLineEdit(value); box.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        box.setPlaceholderText(tr("opcional: se agrega al final de la URL"))
        return box

    @staticmethod
    def _rate_box(values, current, limit):
        """Lista de bitrates habituales; también se puede escribir otro valor."""
        box = QComboBox(); box.setEditable(True)
        box.addItems([str(value) for value in values])
        box.setValidator(QIntValidator(1, limit))
        box.setCurrentText(str(current))
        return box

    @staticmethod
    def _rate(box, values, limit):
        text = box.currentText().strip()
        return max(values[0], min(limit, int(text))) if text.isdigit() else values[0]

    @staticmethod
    def _choice_box(values, current):
        box = QComboBox()
        for value in values:
            box.addItem({"auto": tr("Auto"), "original": tr("Original")}.get(value, value.capitalize()), value)
        box.setCurrentIndex(max(0, box.findData(current)))
        return box

    def _fill_presets(self, current=None):
        """Los presets son propios de cada codificador: P1-P7 en NVENC, veryfast... en x264."""
        encoder = self.encoder.currentData()
        current = self.preset.currentData() if current is None else current
        default = DEFAULT_PRESET[encoder]
        self.preset.clear()
        self.preset.addItem(f"{tr('Auto')} ({default})" if default else tr("Auto"), "")
        for name in PRESETS[encoder]:
            self.preset.addItem(name.upper() if encoder == "nvenc" else name, name)
        self.preset.setCurrentIndex(max(0, self.preset.findData(current)))

    def accept(self):
        try:
            parse_allow(self.api_allow.text())
        except ValueError:
            QMessageBox.warning(self, "TopoPro Engine",
                                tr("No se entiende la lista de quién puede usar la API.\n"
                                   "Usá local, * o IPs y redes separadas por comas (192.168.1.20, 10.0.0.0/24)."))
            return
        choice = self.encoder.currentData()
        if self._ffmpeg and not encoder_works(self._ffmpeg, choice):
            QMessageBox.warning(self, "TopoPro Engine",
                                tr("Esta PC no pudo abrir el codificador {name}.\n"
                                   "Revisá la placa de video y sus drivers, o elegí otro.", name=ENCODERS[choice]))
            return
        super().accept()

    def store(self, config):
        """Guarda los valores; devuelve True si alguno necesita reiniciar el motor."""
        before = [config[key] for key in self.RESTART_KEYS]
        config["encoder"] = self.encoder.currentData()
        config["stream"] = dict(
            config["stream"], url=self.url.text().strip(), key=self.key.text().strip(), extra=self.extra.text().strip(),
            video_kbps=self._rate(self.video, self.VIDEO_KBPS, 80000),
            audio_kbps=self._rate(self.audio, self.AUDIO_KBPS, 512),
            width=self.width_.value(), height=self.height_.value(), aspect=self.aspect.currentData(),
            profile=self.profile.currentData(), level=self.level.currentData(), preset=self.preset.currentData(),
            keyframe_seconds=self.keyframe.value(), threads=self.threads.value(),
            strict_cbr=self.strict_cbr.isChecked(), nal_cbr=self.nal_cbr.isChecked(),
            keyframe_aligned=self.aligned.isChecked())
        config["ndi_name"] = self.ndi.text().strip() or "TopoPro Engine"
        config["format"] = self.format.currentText()
        config["api"] = self.api.text().strip() or "127.0.0.1:8088"
        config["tcp_port"] = self.tcp_port.value()
        config["api_allow"] = self.api_allow.text().strip() or "local"
        config["api_password"] = self.api_password.text()
        config["stingers"] = [{"path": path.text().strip(), "cut_ms": cut.value()} for path, cut in self.stingers]
        config["streams_extra"] = [{"url": url.text().strip(), "key": key.text().strip()}
                                   for url, key in self.extra_streams]
        config["output_audio"] = {key: box.currentData() for key, box in self.output_audio.items()
                                  if box.currentData() != MASTER}
        # Se cambian en el lugar: el motor usa esta misma lista.
        for entry, (effect, ms) in zip(config["transitions"], self.transitions):
            entry.update(effect=effect.currentData(), ms=ms.value())
        return before != [config[key] for key in self.RESTART_KEYS]


class MainWindow(QMainWindow):
    monitor_ready = Signal()    # hay una imagen nueva de preview/programa
    OUT_LABELS = {"stream": "STREAM", "record": "● REC"}    # salidas que muestran cuánto llevan en el aire

    def __init__(self, engine, config, server_status, data=None):
        super().__init__()
        self.engine, self.config = engine, config
        self.data = data            # fuentes de datos (las de la API)
        self.tiles = {}
        self._web_dialogs = {}      # ventanas "Interactuar" abiertas, por key de la entrada
        self._revision = -1
        self._images = (None, None)
        self._seeking = False
        self.setWindowTitle(f"TopoPro Engine {ENGINE_VERSION}")
        icon = next((p for p in (asset_path("engine"), asset_path("suite")) if p.is_file()), None)
        if icon:
            self.setWindowIcon(QIcon(str(icon)))
        self.setStyleSheet(self.stylesheet() + qt_style("engine"))
        self._build(server_status)
        qt_fit_to_screen(self, 1380, 860)
        self.timer = QTimer(self); self.timer.timeout.connect(self.refresh); self.timer.start(40)
        # Los monitores se pintan con cada cuadro del motor (hasta 30 por segundo) y no con el
        # temporizador: uno de 40 ms en Windows salta cada 47 y la imagen se ve a los saltos.
        self._monitor_every = max(1, math.ceil(float(engine.fmt.fps) / 30 - 0.01))
        self._monitor_waiting = False
        self.monitor_ready.connect(self._show_monitors)
        engine.on_monitor = self._monitor_tick

    # ---- armado ----
    def _build(self, server_status):
        central = QWidget(); root = QVBoxLayout(central); root.setContentsMargins(14, 8, 14, 8); root.setSpacing(8)
        self.setCentralWidget(central)

        top = QHBoxLayout()
        qt_logo(top, "engine" if asset_path("engine").is_file() else "suite")
        name = QLabel("TOPOPRO ENGINE"); name.setObjectName("appTitle"); top.addWidget(name, 0, Qt.AlignVCenter)
        top.addStretch()
        self.status = QLabel(); self.status.setObjectName("statusDisplay"); top.addWidget(self.status)
        self._server_status = server_status
        root.addLayout(top)

        monitors = QHBoxLayout(); monitors.setSpacing(10)
        self.preview_view = MonitorView(tr("PREVIEW"), GREEN)
        self.program_view = MonitorView(tr("PROGRAMA"), RED)
        for view, run in ((self.preview_view, self._with_preview), (self.program_view, self._with_program)):
            view.add_button("⏮", tr("Reiniciar"), lambda _=False, r=run: r(lambda i: i.restart()))
            view.play = view.add_button("▶", tr("Reproducir / pausa"), lambda _=False, r=run: r(self._toggle))
            view.next = view.add_button("⏭", tr("Siguiente de la lista (con su transición)"),
                                        lambda _=False, r=run: r(lambda i: i.next_item(i.list_effect, i.list_ms)))
        monitors.addWidget(self.preview_view, 1)
        middle = MonitorColumn(); middle.setObjectName("panel"); middle.setProperty("column", True); middle.setFixedWidth(150)
        self.preview_view.framed.connect(middle.follow)
        # Columna compacta: con los controles de la L, a 8 px y vúmetro de 90 la ventana no entraba
        # en una pantalla de 1080 (aparecía la barra de desplazamiento).
        column = QVBoxLayout(middle); column.setSpacing(4); column.setContentsMargins(8, 8, 8, 8)
        cut = QPushButton(tr("CORTE")); cut.setObjectName("cut"); cut.clicked.connect(self.engine.cut); column.addWidget(cut)
        fade = QPushButton(tr("FUNDIDO")); fade.setObjectName("fade"); fade.clicked.connect(self._fade); column.addWidget(fade)
        self.fade_ms = QSpinBox(); self.fade_ms.setRange(100, 5000); self.fade_ms.setSingleStep(100)
        self.fade_ms.setSuffix(" ms"); self.fade_ms.setValue(int(self.config["fade_ms"])); column.addWidget(self.fade_ms)
        # Botones de transición 1 a 4 (efecto y duración se eligen en Configurar → Transiciones).
        grid = QGridLayout(); grid.setSpacing(4)
        self.transition_buttons = []
        for index in range(len(self.engine.transitions)):
            button = QPushButton(); button.setObjectName("stinger")
            button.clicked.connect(lambda _=False, i=index: self.engine.run_transition(i))
            grid.addWidget(button, index // 2, index % 2)
            self.transition_buttons.append(button)
        column.addLayout(grid)
        self._label_transitions()
        grid = QGridLayout(); grid.setSpacing(4)
        self.stinger_buttons = []
        for slot in range(STINGERS):
            button = QPushButton(f"ST {slot + 1}"); button.setObjectName("stinger")
            button.clicked.connect(lambda _=False, s=slot: self._stinger(s))
            grid.addWidget(button, slot // 2, slot % 2)
            self.stinger_buttons.append(button)
        column.addLayout(grid)
        self._label_stingers()
        caption = QLabel(tr("L PUBLICIDAD")); caption.setObjectName("muted"); caption.setAlignment(Qt.AlignCenter)
        column.addWidget(caption)
        corners = QGridLayout(); corners.setSpacing(4)
        self.lbar_corners = {}
        for key, arrow, cell in (("tl", "◤", (0, 0)), ("tr", "◥", (0, 1)), ("bl", "◣", (1, 0)), ("br", "◢", (1, 1))):
            button = QPushButton(arrow); button.setObjectName("corner"); button.setCheckable(True)
            button.setToolTip(tr("La L va {where}", where=tr(LBAR_POSITIONS[key]).lower()))
            button.clicked.connect(lambda _=False, k=key: self._lbar_position(k))
            corners.addWidget(button, *cell)
            self.lbar_corners[key] = button
        column.addLayout(corners)
        row = QHBoxLayout(); row.setSpacing(4)
        self.lbar_button = QPushButton(tr("L")); self.lbar_button.setObjectName("lbar")
        self.lbar_button.clicked.connect(self._toggle_lbar)
        row.addWidget(self.lbar_button, 1)
        setup = QPushButton("⚙"); setup.setObjectName("corner"); setup.setToolTip(tr("Configurar la L: publicidad, tamaño y animación"))
        setup.clicked.connect(self._edit_lbar)
        row.addWidget(setup)
        column.addLayout(row)
        column.addStretch(1)        # el master está en el mezclador de la derecha, como canal MASTER
        # Arriba y con el alto de los monitores (MonitorColumn.sizeHint): con AlignTop el layout le da
        # su alto preferido, no toda la fila.
        monitors.addWidget(middle, 0, Qt.AlignTop)
        monitors.addWidget(self.program_view, 1)
        root.addLayout(monitors, 1)

        transport = QFrame(); transport.setObjectName("panel")
        row = QHBoxLayout(transport); row.setContentsMargins(10, 6, 10, 6)
        self.selected = QLabel(tr("Sin entrada en preview")); self.selected.setObjectName("selected"); self.selected.setMinimumWidth(220)
        row.addWidget(self.selected)
        restart = QPushButton("⏮"); restart.setToolTip(tr("Volver al inicio")); restart.clicked.connect(lambda: self._with_preview(lambda i: i.restart()))
        row.addWidget(restart)
        self.play = QPushButton("▶"); self.play.clicked.connect(lambda: self._with_preview(self._toggle))
        row.addWidget(self.play)
        self.position = QSlider(Qt.Horizontal); self.position.setRange(0, 1000)
        self.position.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.position.sliderReleased.connect(self._seek)
        row.addWidget(self.position, 1)
        self.time = QLabel("00:00:00 / 00:00:00"); self.time.setObjectName("time"); row.addWidget(self.time)
        # Puntos de entrada y salida del clip en preview: clic marca la posición actual, clic derecho
        # lo borra. Y la velocidad (fuera de 100 %, sin sonido).
        self.mark_buttons = []
        for text, which in (("[ In", "in"), ("Out ]", "out")):
            button = QPushButton(text); button.setContextMenuPolicy(Qt.CustomContextMenu)
            button.clicked.connect(lambda _=False, w=which: self._mark(w, True))
            button.customContextMenuRequested.connect(lambda _=None, w=which: self._mark(w, False))
            row.addWidget(button)
            self.mark_buttons.append(button)
        self.rate = QComboBox(); self.rate.setToolTip(tr("Velocidad del clip (fuera de 100 % va sin sonido)"))
        for percent in RATE_CHOICES:
            self.rate.addItem(f"{percent} %", percent / 100.0)
        self.rate.activated.connect(lambda _: self._with_preview(lambda i: self._set_rate(i, self.rate.currentData())))
        row.addWidget(self.rate)
        self.loop = QCheckBox(tr("Repetir")); self.loop.clicked.connect(lambda on: self._with_preview(lambda i: i.set_loop(on)))
        row.addWidget(self.loop)
        self.edit_list = QPushButton(tr("Editar lista")); self.edit_list.clicked.connect(lambda: self._edit_list()); row.addWidget(self.edit_list)
        self.chroma = QPushButton(tr("Chroma")); self.chroma.setToolTip(tr("Chroma key de la entrada en preview"))
        self.chroma.clicked.connect(self._edit_chroma); row.addWidget(self.chroma)
        self.colour = QPushButton(tr("Color")); self.colour.setToolTip(tr("Corrección de color y recorte de la entrada en preview"))
        self.colour.clicked.connect(self._edit_colour); row.addWidget(self.colour)
        self.options = QPushButton(tr("Opciones"))
        self.options.setToolTip(tr("Opciones de la entrada en preview: al aire, retardos y disparadores"))
        self.options.clicked.connect(lambda: self._edit_options(self.engine.preview))
        row.addWidget(self.options)
        self.mute = QPushButton("🔊"); self.mute.setCheckable(True)
        self.mute.clicked.connect(lambda on: self._with_preview(lambda i: setattr(i, "muted", on)))
        row.addWidget(self.mute)
        self.volume = QSlider(Qt.Horizontal); self.volume.setRange(0, 150); self.volume.setFixedWidth(110)
        self.volume.valueChanged.connect(lambda v: self._with_preview(lambda i: setattr(i, "volume", v / 100.0)))
        row.addWidget(self.volume)
        root.addWidget(transport)

        scroll = QScrollArea(); scroll.setObjectName("inputs"); scroll.setWidgetResizable(True)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setContextMenuPolicy(Qt.CustomContextMenu)
        scroll.customContextMenuRequested.connect(self._inputs_menu)
        self.inputs_scroll = scroll
        holder = QWidget(); holder.setObjectName("inputsHolder")
        self.strip = QHBoxLayout(holder); self.strip.setContentsMargins(8, 8, 8, 8); self.strip.setSpacing(8)
        self.strip.addStretch()
        scroll.setWidget(holder)
        lower = QHBoxLayout(); lower.setSpacing(10)
        lower.addWidget(scroll, 1, Qt.AlignBottom)     # en la vista de lista es más baja que el mezclador
        mixer = QScrollArea(); mixer.setObjectName("inputs"); mixer.setWidgetResizable(True)
        mixer.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff); mixer.setFixedHeight(196)
        mixer.setToolTip(tr("Mezclador de audio"))
        holder = QWidget(); holder.setObjectName("inputsHolder")
        self.mixer_strip = QHBoxLayout(holder); self.mixer_strip.setContentsMargins(6, 6, 6, 6); self.mixer_strip.setSpacing(6)
        self.mixer_strip.addStretch()
        mixer.setWidget(holder)
        self.mixer_scroll, self.audio_strips, self.bus_strips = mixer, {}, {}
        self.master_strip = BusStrip(self, MASTER)
        self.mixer_strip.insertWidget(0, self.master_strip)
        lower.addWidget(mixer)
        root.addLayout(lower)
        self.set_input_list(self.config["input_list"])

        bottom = QHBoxLayout(); bottom.setSpacing(8)
        add = QPushButton(tr("＋ Agregar entrada")); add.setObjectName("primary")
        menu = QMenu(add)
        menu.addAction(tr("Video"), self.add_video)
        menu.addAction(tr("Lista de videos"), self.add_list)
        menu.addAction(tr("Imagen"), self.add_image)
        menu.addAction(tr("Título (archivo HTML)"), self.add_title_file)
        menu.addAction(tr("Navegador web (URL): ticker y títulos"), self.add_title_url)
        menu.addAction(tr("Página web (YouTube y cualquier sitio, con audio)"), self.add_web)
        menu.addAction(tr("Stream (URL)"), self.add_stream_input)
        menu.addAction(tr("Cámara o capturadora"), self.add_camera)
        menu.addAction(tr("NDI® (fuente de la red)"), self.add_ndi)
        menu.addAction(tr("Color"), self.add_color)
        menu.addSeparator()
        menu.addAction(tr("Pantalla dividida / PiP"), self.add_multi)
        menu.addAction(tr("Set virtual"), self.add_set)
        add.setMenu(menu)
        bottom.addWidget(add)
        shows = QPushButton(tr("Shows"))
        shows.setToolTip(tr("Guardar o abrir un show: todas las entradas, transiciones, stingers y la L"))
        menu = QMenu(shows)
        menu.addAction(tr("Guardar show..."), self.save_show)
        menu.addAction(tr("Abrir show..."), self.open_show)
        menu.addAction(tr("Abrir el último show"), lambda: self.open_show(self.config.get("last_preset") or None))
        shows.setMenu(menu)
        bottom.addWidget(shows)
        data = QPushButton(tr("Datos"))
        data.setToolTip(tr("Fuentes de datos: una planilla CSV o Excel que llena los títulos fila por fila"))
        data.clicked.connect(self._edit_data)
        data.setEnabled(self.data is not None)
        bottom.addWidget(data)
        bottom.addStretch()
        self.snapshot_button = QPushButton(tr("📷 Captura"))
        self.snapshot_button.setToolTip(tr("Guarda el programa en PNG (Imágenes\\TopoPro Engine)"))
        self.snapshot_button.clicked.connect(lambda: self._snapshot(None))
        bottom.addWidget(self.snapshot_button)
        bottom.addWidget(QLabel(tr("SALIDAS")))
        self.screen_box = QComboBox(); self.screen_box.setToolTip(tr("Salida a pantalla completa (Esc la cierra)"))
        self._fill_screens()
        self.screen_box.activated.connect(lambda index: self.engine.set_screen(index - 1 if index > 0 else None))
        bottom.addWidget(self.screen_box)
        self.out_buttons = {}
        for key, label, handler in (("stream", self.OUT_LABELS["stream"], self._toggle_stream),
                                    ("record", self.OUT_LABELS["record"], self._toggle_record),
                                    ("ndi", "NDI", self._toggle_ndi), ("audio", tr("AUDIO"), self._toggle_audio)):
            button = QPushButton(label); button.setObjectName("outOff"); button.clicked.connect(handler)
            if key in self.OUT_LABELS:
                button.setMinimumWidth(160)     # que el contador no haga saltar la fila
            bottom.addWidget(button)
            self.out_buttons[key] = button
        settings = QPushButton(tr("⚙ Configurar")); settings.clicked.connect(self.open_settings); bottom.addWidget(settings)
        root.addLayout(bottom)

    def _inputs_menu(self, position):
        menu = QMenu(self)
        widget = self.inputs_scroll.childAt(position)
        while widget is not None and not isinstance(widget, InputTile):
            widget = widget.parentWidget()
        item = self.engine.inputs.get(widget.number) if widget is not None else None
        if item is not None:
            menu.addAction(tr("Opciones de la entrada (al aire, retardos, disparadores)..."),
                           lambda: self._edit_options(item))
            menu.addAction(tr("Captura de esta entrada (PNG)"), lambda: self._snapshot(item.number))
        if item is not None and item.kind in ("list", "multi", "web"):
            label = {"multi": tr("Editar capas..."), "list": tr("Editar lista..."), "web": tr("Interactuar...")}
            menu.addAction(label[item.kind], lambda: self._edit_list(item))
        if item is not None:
            menu.addSeparator()
        action = menu.addAction(tr("Ver las entradas como lista (sin miniaturas, menos consumo)"))
        action.setCheckable(True); action.setChecked(self.config["input_list"])
        action.triggered.connect(self.set_input_list)
        menu.exec(self.inputs_scroll.mapToGlobal(position))

    def set_input_list(self, enabled):
        """Vista de lista: entradas sin miniatura, y el motor deja de dibujarlas."""
        self.config["input_list"] = bool(enabled)
        self.engine.show_thumbs = not enabled
        self.inputs_scroll.setFixedHeight(104 if enabled else 196)
        for tile in self.tiles.values():
            tile.thumb.setVisible(not enabled)

    def _fill_screens(self):
        self.screen_box.clear()
        self.screen_box.addItem(tr("Pantalla: apagada"))
        for index, screen in enumerate(QGuiApplication.screens()):
            size = screen.geometry()
            self.screen_box.addItem(tr("Pantalla {n} ({w}x{h})", n=index + 1, w=size.width(), h=size.height()))

    # ---- acciones ----
    def _mark(self, which, on):
        """Marca (on) o borra el punto de entrada o salida del clip en preview."""
        item = self.engine.preview
        if item is None or not item.can_mark:
            return
        here = item.position if on else None
        try:
            with self.engine.lock:
                if which == "in":
                    item.set_marks(mark_in=here if on else 0.0)
                else:
                    item.set_marks(mark_out=here)
                self.engine._changed()
        except ValueError as exc:
            QMessageBox.warning(self, "TopoPro Engine", tr(str(exc)))

    @staticmethod
    def _set_rate(item, rate):
        if item.can_mark:
            item.set_rate(rate)

    def _with_preview(self, action):
        with self.engine.lock:
            if self.engine.preview is not None:
                action(self.engine.preview)

    def _with_program(self, action):
        with self.engine.lock:
            if self.engine.program is not None:
                action(self.engine.program)

    @staticmethod
    def _toggle(item):
        if item.can_play:
            item.playing = not item.playing

    def _fade(self):
        self.config["fade_ms"] = self.fade_ms.value()
        self.engine.fade(self.fade_ms.value())

    def _label_transitions(self):
        short = {"cut": "CORTE", "fade": "FUNDE", "wipe": "BARRE", "slide": "DESLIZA", "zoom": "ZOOM"}
        for index, (button, entry) in enumerate(zip(self.transition_buttons, self.engine.transitions)):
            effect = entry.get("effect", "fade")
            button.setText(f"{index + 1} {tr(short.get(effect.split('_')[0], effect.upper()))}")
            label = tr("Corte") if effect == "cut" else f"{tr(EFFECTS.get(effect, effect))}, {entry.get('ms', 0)} ms"
            button.setToolTip(tr("Transición {n}: {what} (se cambia en Configurar)", n=index + 1, what=label))

    def _stinger(self, slot):
        if self.config["stingers"][slot]["path"]:
            self.engine.stinger(slot)
        else:
            self.open_settings(stingers=True)

    def _label_stingers(self):
        for button, entry in zip(self.stinger_buttons, self.config["stingers"]):
            name = Path(entry["path"]).name
            button.setToolTip(tr("Stinger: {name}, corte a {ms} ms", name=name, ms=entry["cut_ms"]) if name
                              else tr("Sin video: clic para elegirlo"))
            button.setProperty("empty", not name)
            button.style().unpolish(button); button.style().polish(button)

    # ---- L de publicidad ----
    def _toggle_lbar(self):
        engine = self.engine
        if not engine.lbar_on and not engine.lbar["source"] and not self._edit_lbar():
            return
        if not engine.toggle_lbar():
            QMessageBox.warning(self, "TopoPro Engine", tr("Elegí primero la publicidad de la L (botón ⚙)."))
        elif engine.lbar_on and engine.lbar_error:
            QMessageBox.warning(self, "TopoPro Engine",
                                tr("No se pudo abrir la publicidad:\n{error}", error=engine.lbar_error))

    def _lbar_position(self, key):
        self.engine.set_lbar(position=key)
        self.save()

    def _edit_lbar(self):
        """Ventana de la L; devuelve True si se aceptó."""
        dialog = LBarDialog(self, self.engine.lbar)
        if not dialog.exec():
            return False
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.engine.set_lbar(**dialog.values())
        finally:
            QApplication.restoreOverrideCursor()
        self.save()
        return True

    def _refresh_lbar(self):
        engine = self.engine
        lbar = engine.lbar
        name = Path(lbar["source"]).name
        on, empty = engine.lbar_on, not name
        for prop, value in (("on", on), ("empty", empty)):
            if self.lbar_button.property(prop) != value:
                self.lbar_button.setProperty(prop, value)
                self.lbar_button.style().unpolish(self.lbar_button); self.lbar_button.style().polish(self.lbar_button)
        tip = tr("Sin publicidad: clic para elegirla") if empty else \
            tr("{state} · {name} · video al {size} %", state=tr("Al aire: clic para sacarla") if on
               else tr("Clic para ponerla al aire"), name=name, size=round(lbar["size"] * 100))
        if engine.lbar_error:
            tip += "\n" + tr("No se pudo abrir la publicidad:\n{error}", error=engine.lbar_error)
        if self.lbar_button.toolTip() != tip:
            self.lbar_button.setToolTip(tip)
        for key, button in self.lbar_corners.items():
            if button.isChecked() != (lbar["position"] == key):
                button.setChecked(lbar["position"] == key)

    def save_show(self):
        PRESET_DIR.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(self, tr("Guardar show"), str(PRESET_DIR), tr("Show") + " (*.json)")
        if path:
            try:
                save_preset(self.engine, self.config, path)
            except OSError as exc:
                QMessageBox.warning(self, "TopoPro Engine", str(exc))
            self.save()

    def open_show(self, path=None):
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, tr("Abrir show"), str(PRESET_DIR), tr("Show") + " (*.json)")
            if not path:
                return
        elif not Path(path).is_file():
            QMessageBox.warning(self, "TopoPro Engine", tr("No se encontró el show {path}.", path=path))
            return
        if self.engine.program is not None and QMessageBox.question(
                self, "TopoPro Engine", tr("Abrir el show reemplaza todas las entradas, también la que está al aire.\n"
                                           "¿Seguir?")) != QMessageBox.Yes:
            return
        try:
            open_preset(self.engine, self.config, path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "TopoPro Engine", str(exc))
            return
        self._label_stingers()
        self._label_transitions()
        self.save()

    def _edit_options(self, item):
        if item is None:
            return
        if InputOptionsDialog(self, self.engine, item).exec():
            self.save()

    def _snapshot(self, number):
        try:
            path = self.engine.snapshot(None, number)
        except ValueError as exc:
            QMessageBox.warning(self, "TopoPro Engine", str(exc))
            return
        self.snapshot_button.setText(tr("📷 Guardada"))
        self.snapshot_button.setToolTip(str(path))
        QTimer.singleShot(2000, lambda: self.snapshot_button.setText(tr("📷 Captura")))

    def _edit_data(self):
        DataDialog(self, self.engine, self.data).exec()
        self.save()

    def _edit_colour(self):
        item = self.engine.preview
        if item is not None:
            ColourDialog(self, item).exec()

    def _edit_chroma(self):
        item = self.engine.preview
        if item is not None and item.kind != "multi":
            ChromaDialog(self, item).exec()
            self.save()

    def _seek(self):
        self._seeking = False
        item = self.engine.preview
        if item is not None and item.duration:
            item.seek(self.position.value() / 1000.0 * item.duration)

    def _edit_list(self, item=None):
        item = item or self.engine.preview
        if item is not None and item.kind == "list":
            ListDialog(self, item).exec()
            self.save()
        elif item is not None and item.kind == "multi":
            dialog = MultiDialog(self, self.engine, item)
            if dialog.exec():
                with self.engine.lock:
                    item.title, item.layers = dialog.title.text().strip() or item.title, dialog.layers()
                    self.engine._changed()
                self.save()
        elif item is not None and item.kind == "web":
            self._interact(item)

    def _interact(self, item):
        """Ventana para manejar la página; no bloquea: se puede seguir operando con ella abierta."""
        dialog = self._web_dialogs.get(item.key)
        if dialog is None or not dialog.isVisible():
            dialog = self._web_dialogs[item.key] = WebDialog(self, item, self.save)
            dialog.setAttribute(Qt.WA_DeleteOnClose)
            dialog.destroyed.connect(lambda _=None, key=item.key: self._web_dialogs.pop(key, None))
        dialog.show(); dialog.raise_(); dialog.activateWindow()

    def add_web(self):
        url, ok = QInputDialog.getText(self, tr("Página web"),
                                       tr("Dirección de la página (por ejemplo, un video de YouTube):"))
        url = url.strip()
        if not ok or not url:
            return
        title = QUrl.fromUserInput(url).host().removeprefix("www.") or url
        item = self._add("web", url, title=title)
        if item is not None:
            self._interact(item)

    def _add(self, kind, source, **options):
        item = None
        try:
            item = self.engine.add_input(kind, source, **options)
        except Exception as exc:
            QMessageBox.warning(self, "TopoPro Engine", tr("No se pudo agregar la entrada:\n{error}", error=exc))
        self.save()
        return item

    def add_camera(self):
        video, audio = list_capture_devices(self.engine.ffmpeg)
        if not video:
            QMessageBox.information(self, "TopoPro Engine", tr("No se encontró ninguna cámara ni capturadora en esta PC."))
            return
        name, ok = QInputDialog.getItem(self, tr("Cámara o capturadora"), tr("Dispositivo de video:"), video, 0, False)
        if not ok:
            return
        sound, ok = QInputDialog.getItem(self, tr("Cámara o capturadora"), tr("Audio:"), [tr("(sin audio)")] + audio, 0, False)
        if ok:
            source = f"{CAPTURE_PREFIX}video={name}" + (f":audio={sound}" if sound in audio else "")
            self._add("video", source, title=name)

    def add_ndi(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            names = list_ndi_sources()
        except Exception as exc:
            QMessageBox.warning(self, "TopoPro Engine", f"NDI: {exc}")
            return
        finally:
            QApplication.restoreOverrideCursor()
        if names is None:
            box = QMessageBox(QMessageBox.Information, "TopoPro Engine",
                              tr("Para recibir NDI hay que instalar el NDI Runtime (o NDI Tools), gratis desde") +
                              f' <a href="{NDI_URL}">{NDI_URL}</a>.<br><br>{tr(NDI_NOTICE)}', parent=self)
            box.setTextFormat(Qt.RichText)
            box.exec()
            return
        name, ok = QInputDialog.getItem(self, tr("Entrada NDI®"), tr("Fuente NDI (o escribí su nombre):"),
                                        names or [""], 0, True)
        if ok and name.strip():
            self._add("video", f"{NDI_PREFIX}{name.strip()}", title=name.strip())

    def add_multi(self):
        dialog = MultiDialog(self, self.engine)
        if dialog.exec():
            item = self._add("multi", "", title=dialog.title.text().strip() or tr("Composición"))
            if item is not None:
                item.layers = dialog.layers()
                self.save()

    def add_set(self):
        dialog = SetDialog(self, self.engine)
        if not dialog.exec():
            return
        engine = self.engine
        camera = engine.by_key(dialog.camera.currentData())
        layers = []
        for path, box in ((dialog.back.text().strip(), None), ("", [w.value() / 100.0 for w in dialog.numbers]),
                          (dialog.front.text().strip(), None)):
            if box is not None:
                member = camera
            elif Path(path).is_file():
                member = engine.find_input(path) or self._add("image", path)
            else:
                member = None
            if member is not None:
                layers.append({"input": member.key, "box": box or [0.0, 0.0, 1.0, 1.0], "cover": box is None, "on": True})
        if camera is not None and dialog.chroma.isChecked():
            camera.chroma["on"] = True
        item = self._add("multi", "", title=dialog.title.text().strip() or tr("Set virtual"))
        if item is not None:
            item.layers = layers
            self.save()

    def add_video(self):
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Agregar video"), "", VIDEO_FILTER)
        for path in paths:
            self._add("video", path)

    def add_list(self):
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Videos de la lista"), "", VIDEO_FILTER)
        if paths:
            self._add("list", "lista", title=tr("Lista"), items=paths)

    def add_image(self):
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Agregar imagen"), "", IMAGE_FILTER)
        for path in paths:
            self._add("image", path)

    def add_title_file(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Agregar título"), "", TITLE_FILTER)
        if path:
            self._add("title", path)

    def add_title_url(self):
        url, ok = QInputDialog.getText(self, tr("Título / ticker"), tr("URL de la página (por ejemplo, la del ticker de TopoPro Titles):"))
        if ok and url.strip():
            self._add("title", url.strip(), title=url.strip().split("//")[-1])

    def add_stream_input(self):
        url, ok = QInputDialog.getText(self, tr("Stream de entrada"), tr("URL (srt://, udp://, rtmp://, http://...):"))
        if ok and url.strip():
            self._add("video", url.strip(), title=url.strip())

    def add_color(self):
        color = QColorDialog.getColor(QColor("#000000"), self, tr("Color"))
        if color.isValid():
            self._add("color", color.name().upper())

    def remove_input(self, number):
        self.engine.remove_input(number)
        self.save()

    def _active_streams(self):
        return [key for key in stream_keys(self.config) if self.engine.output_status(key) is not None]

    def _toggle_stream(self):
        """El botón STREAM maneja los 3 destinos juntos: apaga los que estén, o prende los configurados."""
        active = self._active_streams()
        if active:
            for key in active:
                self.engine.stop_output(key)
            return
        if not start_streams(self.engine, self.config):
            self.open_settings()
            start_streams(self.engine, self.config)

    def _stream_status(self):
        """Estado combinado de los streams para el botón: error si alguno falla."""
        states = [(key, self.engine.output_status(key)) for key in self._active_streams()]
        if not states:
            return None, None
        failing = [status for _, status in states if status.startswith("error")]
        uptime = self.engine.output_uptime(states[0][0])
        if len(states) == 1:
            return states[0][1], uptime
        detail = "\n".join(f"{tr('Stream')} {stream_keys(self.config).index(key) + 1}: {status_text(status)}"
                           for key, status in states)
        return (failing[0] + "\n" + detail if failing else detail), uptime

    def _toggle_record(self):
        if self.engine.output_status("record") is not None:
            self.engine.stop_output("record")
            return
        self.engine.start_record(new_recording_path())

    def _toggle_ndi(self):
        if self.engine.output_status("ndi") is not None:
            self.engine.stop_output("ndi")
        else:
            self.engine.start_ndi(self.config["ndi_name"])

    def _toggle_audio(self):
        enabled = self.engine.output_status("audio") is None
        self.engine.set_audio_monitor(enabled)
        self.config["audio_monitor"] = enabled

    def open_settings(self, stingers=False):
        self.config["output_audio"] = dict(self.engine.output_audio)    # la API lo puede haber cambiado
        dialog = SettingsDialog(self, self.config, self.engine.ffmpeg)
        if stingers:
            dialog.tabs.setCurrentIndex(dialog.stinger_tab)
        if not dialog.exec():
            return
        needs_restart = dialog.store(self.config)
        self.engine.encoder = self.config["encoder"]
        with self.engine.lock:
            self.engine.output_audio.clear()
            self.engine.load_output_audio(self.config["output_audio"])
        for slot, entry in enumerate(self.config["stingers"]):
            self.engine.set_stinger(slot, entry["path"], entry["cut_ms"])
        self._label_stingers()
        self._label_transitions()
        self.save()
        if needs_restart:
            answer = QMessageBox.question(
                self, "TopoPro Engine",
                tr("Para aplicar el cambio hay que reiniciar el motor.\n"
                   "La salida al aire se corta unos segundos y vuelve con las mismas entradas;\n"
                   "el stream y la grabación hay que iniciarlos de nuevo.\n\n¿Reiniciar ahora?"))
            if answer == QMessageBox.Yes:
                self.restart()

    def restart(self):
        """Lanza otro motor con la configuración nueva y cierra este."""
        command = [sys.executable, "--restarted"] if getattr(sys, "frozen", False) \
            else [sys.executable, sys.argv[0], "--restarted"]
        # Sin esto el ejecutable de un solo archivo hereda la carpeta temporal del que se cierra.
        environment = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
        subprocess.Popen(command, env=environment, close_fds=True,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        self.close()

    def save(self):
        self.config["inputs"] = self.engine.to_config()
        self.config["lbar"] = dict(self.engine.lbar)
        self.config["buses"] = self.engine.buses_config()
        self.config["output_audio"] = dict(self.engine.output_audio)
        if self.data is not None:
            self.config["data_sources"] = self.data.to_config()
        try:
            save_config(self.config)
        except OSError:
            pass

    def _monitor_tick(self, tick):
        """Hilo de render. Si la interfaz no pintó la anterior, no se le acumula otra."""
        if tick % self._monitor_every == 0 and not self._monitor_waiting:
            self._monitor_waiting = True
            self.monitor_ready.emit()

    def _show_monitors(self):
        self._monitor_waiting = False
        monitor = self.engine.monitor_image
        if monitor is not None and monitor is not self._images[0]:
            width, height = MONITOR_SIZE
            image = QImage(monitor[0], monitor[1], monitor[2], monitor[1] * 4, QImage.Format_RGBA8888)
            self.preview_view.set_image(image, QRect(0, 0, width, height))
            self.program_view.set_image(image, QRect(width, 0, width, height))
            self._images = (monitor, self._images[1])

    def closeEvent(self, event):
        """La X cierra el motor entero: las páginas de títulos y la salida a pantalla
        son ventanas propias y, si no, el proceso quedaría vivo en segundo plano."""
        self.engine.on_monitor = None
        self.save()
        super().closeEvent(event)
        QApplication.instance().quit()
        watchdog = threading.Timer(8.0, os._exit, [0])     # por si alguna salida no termina de cerrar
        watchdog.daemon = True
        watchdog.start()

    # ---- refresco ----
    def _rebuild(self):
        engine = self.engine
        with engine.lock:
            items = [item for _, item in sorted(engine.inputs.items())]
        for number in [n for n in self.tiles if n not in engine.inputs]:
            self.tiles.pop(number).deleteLater()
        for position, item in enumerate(items):
            tile = self.tiles.get(item.number)
            if tile is None:
                tile = self.tiles[item.number] = InputTile(self, item)
            self.strip.insertWidget(position, tile)
        audible = [item for item in items if item.kind in AudioStrip.KINDS]
        for number in [n for n in self.audio_strips if n not in {i.number for i in audible}]:
            self.audio_strips.pop(number).deleteLater()
        for position, item in enumerate(audible):
            strip = self.audio_strips.get(item.number)
            if strip is None:
                strip = self.audio_strips[item.number] = AudioStrip(self, item)
            self.mixer_strip.insertWidget(position, strip)
        # Después de las entradas, los buses que se usan y al final el MASTER.
        buses = engine.buses_in_use()
        for name in [n for n in self.bus_strips if n not in buses]:
            self.bus_strips.pop(name).deleteLater()
        for position, name in enumerate(buses, len(audible)):
            strip = self.bus_strips.get(name)
            if strip is None:
                strip = self.bus_strips[name] = BusStrip(self, name)
            self.mixer_strip.insertWidget(position, strip)
        self.mixer_strip.insertWidget(len(audible) + len(buses), self.master_strip)
        channels = len(audible) + len(buses) + 1
        self.mixer_scroll.setFixedWidth(min(channels, 6) * 80 + 14)    # más de 6 canales: barra de desplazamiento

    def refresh(self):
        engine = self.engine
        if engine.revision != self._revision:
            self._revision = engine.revision
            self._rebuild()
            self._label_transitions()
        thumbs = engine.thumbs
        if thumbs is not None and thumbs is not self._images[1]:
            tw, th = THUMB_SIZE
            atlas = QImage(thumbs[0], tw * THUMB_COLUMNS, len(thumbs[0]) // (tw * THUMB_COLUMNS * 4),
                           tw * THUMB_COLUMNS * 4, QImage.Format_RGBA8888)
            for index, number in enumerate(thumbs[1]):
                tile = self.tiles.get(number)
                if tile is not None:
                    tile.thumb.set_image(atlas, QRect((index % THUMB_COLUMNS) * tw, (index // THUMB_COLUMNS) * th, tw, th))
        self._images = (self._images[0], thumbs)
        for tile in self.tiles.values():
            tile.refresh()
        for strip in list(self.audio_strips.values()) + list(self.bus_strips.values()) + [self.master_strip]:
            strip.refresh()
        for view, item in ((self.preview_view, engine.preview), (self.program_view, engine.program)):
            caption, times = (item.title if item is not None else ""), times_text(item)
            warn = view is self.program_view and ending(item)
            if (view.caption, view.times, view.warn) != (caption, times, warn):
                view.caption, view.times, view.warn = caption, times, warn
                view.update()
            playable = item is not None and item.can_play
            view.play.setEnabled(playable)
            view.play.setText("⏸" if playable and item.playing else "▶")
            view.buttons[0].setEnabled(playable)
            view.next.setEnabled(item is not None and item.has_next)
        self._refresh_transport(engine.preview)
        self._refresh_lbar()
        for key, button in self.out_buttons.items():
            if key == "stream":
                status, uptime = self._stream_status()
            else:
                status = engine.output_status(key)
                uptime = engine.output_uptime(key) if status is not None else None
            name = "outOff" if status is None else "outError" if status.startswith("error") else "outOn"
            tip = status_text(status) if key != "stream" or status is None or "\n" not in status else status
            if key == "ndi":
                tip = f"{tr('Salida NDI® del programa.')} {tip}\n{tr(NDI_NOTICE)} {NDI_URL}"
            button.setToolTip(tip)
            if key in self.OUT_LABELS:
                text = self.OUT_LABELS[key] + (f"  {clock(uptime)}" if uptime is not None else "")
                if button.text() != text:
                    button.setText(text)
            if button.objectName() != name:
                button.setObjectName(name)
                button.style().unpolish(button); button.style().polish(button)
        wanted = 0 if engine.screen_index is None else engine.screen_index + 1
        if self.screen_box.currentIndex() != wanted and not self.screen_box.view().isVisible():
            self.screen_box.setCurrentIndex(wanted)
        # Cuadro: tiempo promedio y peor de armar un cuadro (tiene que quedar por debajo del período).
        self.status.setText(f"{engine.fmt.name}   {engine.fps_actual:5.1f} fps   "
                            f"{tr('cuadro')} {engine.tick_ms:4.1f}/{engine.tick_ms_max:4.1f} ms   "
                            f"{tr('atrasos')} {engine.late}   {self._server_status}")

    def _refresh_transport(self, item):
        playable = item is not None and item.can_play
        for widget in (self.play, self.position, self.loop):
            widget.setEnabled(playable)
        markable = item is not None and item.can_mark
        for button, mark in zip(self.mark_buttons, (item.mark_in if markable else 0.0,
                                                    item.mark_out if markable else None)):
            button.setEnabled(markable)
            is_set = markable and (mark is not None and mark > 0.0)
            button.setToolTip(tr("Marcado en {time} (clic derecho: borrar)", time=clock(mark)) if is_set
                              else tr("Marcar acá (la posición actual)"))
            if button.property("on") != is_set:
                button.setProperty("on", is_set)
                button.style().unpolish(button); button.style().polish(button)
        self.rate.setEnabled(markable)
        rate = item.rate if markable else 1.0
        index = self.rate.findData(rate)
        if index < 0:                       # una velocidad que llegó por la API y no está en la lista
            self.rate.addItem(f"{rate * 100:g} %", rate)
            index = self.rate.count() - 1
        if self.rate.currentIndex() != index and not self.rate.view().isVisible():
            self.rate.setCurrentIndex(index)
        self.edit_list.setVisible(item is not None and item.kind in ("list", "multi", "web"))
        if item is not None:
            self.edit_list.setText({"multi": tr("Editar capas"), "web": tr("Interactuar")}.get(item.kind, tr("Editar lista")))
        self.chroma.setEnabled(item is not None and item.kind != "multi")
        self.options.setEnabled(item is not None)
        self.colour.setEnabled(item is not None)
        colour_on = item is not None and (item.cc != CC_DEFAULT or tuple(item.crop) != (0.0, 0.0, 1.0, 1.0))
        if self.colour.property("on") != colour_on:      # resaltado como Chroma cuando hay cambios
            self.colour.setProperty("on", colour_on)
            self.colour.style().unpolish(self.colour); self.colour.style().polish(self.colour)
        chroma_on = item is not None and bool(item.chroma.get("on"))
        if self.chroma.property("on") != chroma_on:
            self.chroma.setProperty("on", chroma_on)
            self.chroma.style().unpolish(self.chroma); self.chroma.style().polish(self.chroma)
        if item is None:
            self.selected.setText(tr("Sin entrada en preview"))
            return
        self.selected.setText(f"{item.number}  {item.title}")
        self.play.setText("⏸" if item.playing else "▶")
        self.loop.setChecked(item.loop)
        self.mute.setChecked(item.muted)
        self.mute.setText("🔇" if item.muted else "🔊")
        if not self.volume.isSliderDown():
            self.volume.blockSignals(True); self.volume.setValue(round(item.volume * 100)); self.volume.blockSignals(False)
        duration = item.duration or 0
        self.time.setText(f"{clock(item.position)} / {clock(duration)}")
        if not self._seeking and not self.position.isSliderDown():
            self.position.setValue(round(item.position / duration * 1000) if duration else 0)

    @staticmethod
    def stylesheet():
        arrows = spin_arrows()
        return f"""
        QMainWindow,QDialog{{background:{BG}}} QWidget{{color:{TEXT}}} QLabel{{color:{TEXT}}}
        QLabel#appTitle{{font-size:20px;font-weight:900;letter-spacing:2px}}
        QLabel#statusDisplay{{background:#030912;color:#DDE7F1;border:1px solid #31455F;border-radius:7px;padding:9px 14px;font-family:'Consolas';font-weight:700}}
        QFrame#panel{{background:{PANEL};border:1px solid {BORDER};border-radius:7px}}
        QLabel#selected{{font-weight:800}} QLabel#time{{font-family:'Consolas';color:#DDE7F1}}
        QPushButton{{background:{PANEL_2};color:{TEXT};border:1px solid #3A5068;border-radius:7px;padding:8px 12px;font-weight:800}}
        QPushButton:hover{{border-color:{CYAN};background:#172D48}} QPushButton:disabled{{color:#5B6B7C}}
        QPushButton#cut{{background:{RED};color:white;border:2px solid #FF939A;font-size:15px;min-height:38px}}
        QPushButton#fade{{background:#3E5165;color:white;border:1px solid #6D8194;font-size:13px;min-height:30px}}
        QPushButton#stinger{{background:#3B2F63;color:white;border:1px solid #7C6BC4;padding:6px 2px;font-size:12px}}
        QPushButton#stinger[empty="true"]{{background:{PANEL_2};color:{MUTED};border:1px dashed #3A5068}}
        QPushButton[on="true"]{{background:{GREEN};color:#07111F;border:2px solid #8BFFAD}}
        QPushButton#lbar{{background:#5A4A12;color:white;border:1px solid #B8962E;font-size:13px;min-height:30px}}
        QPushButton#lbar[empty="true"]{{background:{PANEL_2};color:{MUTED};border:1px dashed #3A5068}}
        QPushButton#lbar[on="true"]{{background:{YELLOW};color:#07111F;border:2px solid #FFE08A}}
        QPushButton#corner{{padding:2px;min-height:22px;font-size:14px;border-radius:4px}}
        QFrame#panel[column="true"] QPushButton{{padding-top:4px;padding-bottom:4px}}
        QFrame#panel[column="true"] QPushButton#cut{{min-height:30px}}
        QFrame#panel[column="true"] QPushButton#fade,QFrame#panel[column="true"] QPushButton#lbar{{min-height:24px}}
        QFrame#panel[column="true"] QPushButton#corner{{min-height:18px;padding:1px}}
        QPushButton#corner:checked{{background:#4A3F12;color:{YELLOW};border:1px solid {YELLOW}}}
        QPushButton#primary{{background:{CYAN};color:#07111F;border:1px solid {CYAN}}}
        QPushButton#primary::menu-indicator{{image:none}}
        QPushButton#outOn{{background:{GREEN};color:#07111F;border:2px solid #8BFFAD}}
        QPushButton#outError{{background:#4C1D29;color:white;border:2px solid {RED}}}
        QPushButton#mini,QPushButton#miniOn{{padding:2px;min-width:20px;max-width:24px;min-height:22px;font-size:11px;border-radius:4px}}
        QPushButton#miniOn{{background:{GREEN};color:#07111F;border:2px solid #8BFFAD}}
        QPushButton#mute,QPushButton#muteOn{{padding:2px;min-height:22px;font-size:11px;font-weight:900;border-radius:4px}}
        QPushButton#muteOn{{background:{RED};color:white;border:2px solid #FF939A}}
        QPushButton#monitorButton{{background:#1A2B42;color:{TEXT};border:1px solid #3B5170;border-radius:4px;padding:0;font-size:13px}}
        QPushButton#monitorButton:hover{{background:#25405F}} QPushButton#monitorButton:disabled{{color:#4A5D73;background:#0E1B2D}}
        QScrollArea#inputs{{background:{PANEL};border:1px solid {BORDER};border-radius:7px}} QWidget#inputsHolder{{background:{PANEL}}}
        QFrame#tile{{background:{PANEL_2};border:2px solid {BORDER};border-radius:7px}}
        QFrame#tile[bus="preview"]{{border:2px solid {GREEN}}} QFrame#tile[bus="program"]{{border:2px solid {RED}}}
        QLabel#tileTitle{{font-weight:800;font-size:11px}} QLabel#tileKind{{color:{MUTED};font-size:10px}}
        QLineEdit,QSpinBox,QComboBox{{background:#091525;color:{TEXT};border:1px solid #31455F;border-radius:5px;padding:6px}}
        QSpinBox{{padding-right:30px}} QSpinBox:focus,QLineEdit:focus,QComboBox:focus{{border-color:{CYAN}}}
        QSpinBox::up-button,QSpinBox::down-button{{subcontrol-origin:border;width:24px;background:#13233A;
            border-left:1px solid #31455F}}
        QSpinBox::up-button{{subcontrol-position:top right;border-top-right-radius:5px;border-bottom:1px solid #263950}}
        QSpinBox::down-button{{subcontrol-position:bottom right;border-bottom-right-radius:5px}}
        QSpinBox::up-button:hover,QSpinBox::down-button:hover{{background:#1D3654}}
        QSpinBox::up-button:pressed,QSpinBox::down-button:pressed{{background:{CYAN}}}
        QSpinBox::up-arrow{{image:url("{arrows['up']}");width:10px;height:6px}}
        QSpinBox::down-arrow{{image:url("{arrows['down']}");width:10px;height:6px}}
        QSpinBox::up-arrow:disabled,QSpinBox::up-arrow:off{{image:url("{arrows['up_off']}")}}
        QSpinBox::down-arrow:disabled,QSpinBox::down-arrow:off{{image:url("{arrows['down_off']}")}}
        QSpinBox::up-arrow:pressed{{image:url("{arrows['up_on']}")}} QSpinBox::down-arrow:pressed{{image:url("{arrows['down_on']}")}}
        QComboBox QAbstractItemView,QMenu,QListWidget{{background:#091525;color:{TEXT};selection-background-color:#354452;border:1px solid #31455F}}
        QCheckBox{{color:{TEXT}}}
        QTabWidget::pane{{background:{PANEL};border:1px solid {BORDER};border-radius:7px}}
        QTabBar::tab{{background:{PANEL_2};color:{MUTED};border:1px solid {BORDER};padding:8px 16px;font-weight:800}}
        QTabBar::tab:selected{{background:{PANEL};color:{TEXT};border-bottom:2px solid {CYAN}}}
        QSlider::groove:horizontal{{height:6px;background:#02060C;border:1px solid {BORDER};border-radius:3px}}
        QSlider::sub-page:horizontal{{background:{CYAN};border-radius:3px}}
        QSlider::handle:horizontal{{width:14px;margin:-6px 0;background:#DCE2E7;border:1px solid #778A9B;border-radius:7px}}
        QSlider::groove:vertical{{width:8px;background:#02060C;border:1px solid {BORDER};border-radius:4px}}
        QSlider::add-page:vertical{{background:{CYAN};border-radius:4px}}
        QSlider::handle:vertical{{height:16px;margin:0 -6px;background:#DCE2E7;border:1px solid #778A9B;border-radius:6px}}
        """
