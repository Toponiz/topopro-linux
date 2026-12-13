"""Ventana para armar un stinger con el logo propio: estilo, logo, texto, colores y vista previa."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QProgressBar, QPushButton, QSlider, QVBoxLayout,
)

from .config import ENGINE_DIR
from .i18n import tr
from .stinger_maker import PANELS, SECONDS, STYLES, Renderer, clean, load_recipe, logo_colors

LOGO_FILTER = tr("Imágenes") + " (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff);;" + tr("Todos") + " (*.*)"
PREVIEW = (480, 270)
PROGRAM = "#2b5d8a"             # fondo de la vista previa: lo que estaría al aire


class StingerDialog(QDialog):
    def __init__(self, parent, slot, current_path, video_format):
        super().__init__(parent)
        self.setWindowTitle(tr("Stinger {n} con tu logo", n=slot + 1))
        self.slot, self.format = slot, video_format
        self.output = ""
        self._renderer, self._process, self._target = None, None, None
        recipe = load_recipe(current_path) if current_path else clean({})

        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.style = QComboBox()
        for key, label in STYLES.items():
            self.style.addItem(tr(label), key)
        self.style.setCurrentIndex(self.style.findData(recipe["style"]))
        form.addRow(tr("Estilo"), self.style)

        row = QHBoxLayout()
        self.logo = QLineEdit(recipe["logo"]); self.logo.setPlaceholderText(tr("Logo de TopoPro"))
        self.logo.setToolTip(tr("Mejor un PNG con fondo transparente"))
        browse = QPushButton("..."); browse.clicked.connect(self._pick_logo)
        row.addWidget(self.logo, 1); row.addWidget(browse)
        form.addRow(tr("Logo"), row)

        row = QHBoxLayout()
        self.text = QLineEdit(recipe["text"]); self.text.setPlaceholderText(tr("vacío: solo el logo"))
        self.accent = QLineEdit(recipe["accent"]); self.accent.setPlaceholderText(tr("en el color 3"))
        row.addWidget(self.text, 2); row.addWidget(self.accent, 1)
        form.addRow(tr("Texto / destacado"), row)

        row = QHBoxLayout()
        self.colors = []
        for color in recipe["colors"]:
            button = self._swatch(color); row.addWidget(button); self.colors.append(button)
        from_logo = QPushButton(tr("Tomar del logo")); from_logo.clicked.connect(self._colors_from_logo)
        row.addWidget(from_logo); row.addStretch()
        form.addRow(tr("Colores"), row)

        row = QHBoxLayout()
        self.panel = self._swatch(recipe["panel"]); row.addWidget(self.panel)
        self.sound = QCheckBox(tr("Con sonido")); self.sound.setChecked(recipe["sound"]); row.addSpacing(20); row.addWidget(self.sound)
        row.addStretch()
        form.addRow(tr("Fondo del panel"), row)

        self.preview = QLabel(); self.preview.setFixedSize(*PREVIEW); self.preview.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.preview, 0, Qt.AlignHCenter)
        row = QHBoxLayout()
        self.play = QPushButton("▶"); self.play.setFixedWidth(40); self.play.clicked.connect(self._play)
        self.time = QSlider(Qt.Horizontal); self.time.setRange(0, 100); self.time.setValue(50)
        self.time.valueChanged.connect(lambda _: self._draw())
        row.addWidget(self.play); row.addWidget(self.time, 1)
        layout.addLayout(row)
        self.bar = QProgressBar(); self.bar.hide()
        layout.addWidget(self.bar)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.create = self.buttons.addButton(tr("Crear stinger"), QDialogButtonBox.AcceptRole)
        self.buttons.accepted.connect(self._start); self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self._player = QTimer(self); self._player.timeout.connect(self._step)
        self._poller = QTimer(self); self._poller.timeout.connect(self._poll)
        self._dirty = QTimer(self); self._dirty.setSingleShot(True); self._dirty.timeout.connect(self._rebuild)
        self.style.currentIndexChanged.connect(self._style_changed)
        for edit in (self.logo, self.text, self.accent):
            edit.textChanged.connect(lambda _: self._dirty.start(300))
        self._rebuild()

    # ---- receta ----
    def recipe(self):
        return clean({"style": self.style.currentData(), "logo": self.logo.text().strip(),
                      "text": self.text.text(), "accent": self.accent.text(),
                      "colors": [b.property("color") for b in self.colors], "panel": self.panel.property("color"),
                      "sound": self.sound.isChecked()})

    def _swatch(self, color):
        button = QPushButton(); button.setFixedSize(34, 26)
        self._paint_swatch(button, color)
        button.clicked.connect(lambda: self._choose(button))
        return button

    @staticmethod
    def _paint_swatch(button, color):
        button.setProperty("color", color)
        button.setStyleSheet(f"QPushButton{{background:{color};border:1px solid #3A5068;border-radius:4px;padding:0}}")

    def _choose(self, button):
        color = QColorDialog.getColor(QColor(button.property("color")), self, tr("Color"))
        if color.isValid():
            self._paint_swatch(button, color.name())
            self._rebuild()

    def _pick_logo(self):
        path = QFileDialog.getOpenFileName(self, tr("Logo"), self.logo.text(), LOGO_FILTER)[0]
        if path:
            self.logo.setText(path)
            self._colors_from_logo()

    def _colors_from_logo(self):
        try:
            colors = logo_colors(self.logo.text().strip())
        except OSError:
            QMessageBox.warning(self, "TopoPro Engine", tr("No se pudo abrir el logo."))
            return
        for button, color in zip(self.colors, colors):
            self._paint_swatch(button, color)
        self._rebuild()

    def _style_changed(self):
        # El panel acompaña al estilo mientras no se haya elegido otro color.
        if self.panel.property("color") in PANELS.values():
            self._paint_swatch(self.panel, PANELS[self.style.currentData()])
        self._rebuild()

    # ---- vista previa ----
    def _rebuild(self):
        try:
            self._renderer = Renderer(self.recipe(), *PREVIEW, ss=1)
        except OSError:
            self._renderer = None              # logo que no abre: se avisa en la vista previa
        self._draw()

    def _draw(self):
        canvas = QPixmap(*PREVIEW); canvas.fill(QColor(PROGRAM))
        painter = QPainter(canvas)
        if self._renderer is None:
            painter.setPen(QColor("white")); painter.drawText(canvas.rect(), Qt.AlignCenter, tr("No se puede abrir el logo"))
        else:
            frame = self._renderer.frame(self.time.value() / 100 * SECONDS)
            data = frame.tobytes()             # QImage no copia: los bytes tienen que vivir mientras se pinta
            painter.drawImage(0, 0, QImage(data, frame.width, frame.height, QImage.Format_RGBA8888))
        painter.end()
        self.preview.setPixmap(canvas)

    def _play(self):
        self.time.setValue(0)
        self._player.start(40)

    def _step(self):
        if self.time.value() >= 100:
            self._player.stop()
            return
        self.time.setValue(min(100, self.time.value() + 3))

    # ---- generación ----
    def _start(self):
        recipe = self.recipe()
        if self._renderer is None:
            QMessageBox.warning(self, "TopoPro Engine", tr("No se pudo abrir el logo elegido."))
            return
        folder = ENGINE_DIR / "stingers"
        folder.mkdir(parents=True, exist_ok=True)
        # Nombre nuevo cada vez: el video anterior puede estar abierto por el motor.
        self._target = folder / f"stinger_{self.slot + 1}_{datetime.now():%Y%m%d_%H%M%S}.mov"
        recipe_file = self._target.with_name(self._target.stem + ".receta.json")
        recipe_file.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
        base = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(sys.argv[0]).resolve())]
        command = base + ["--make-stinger", str(recipe_file), str(self._target), "--format", self.format]
        # Prioridad baja y sin ventana: el aire no se entera.
        flags = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._process = subprocess.Popen(command, env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"),
                                         creationflags=flags, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for widget in (self.style, self.logo, self.text, self.accent, self.sound, self.create, *self.colors, self.panel):
            widget.setEnabled(False)
        self.bar.setRange(0, 0); self.bar.show()
        self._poller.start(200)

    def _progress_file(self):
        return Path(str(self._target) + ".progreso")

    def _poll(self):
        try:
            status = self._progress_file().read_text(encoding="utf-8").strip()
        except OSError:
            status = ""
        parts = status.split()
        if len(parts) == 2 and all(p.isdigit() for p in parts):
            self.bar.setRange(0, int(parts[1])); self.bar.setValue(int(parts[0]))
        if self._process.poll() is None:
            return
        self._poller.stop()
        self._cleanup()
        if self._process.returncode == 0 and self._target.is_file():
            self.output = str(self._target)
            self.accept()
            return
        message = status[len("error "):] if status.startswith("error ") else tr("el generador se cerró sin terminar")
        QMessageBox.warning(self, "TopoPro Engine", tr("No se pudo crear el stinger:\n{error}", error=message))
        for widget in (self.style, self.logo, self.text, self.accent, self.sound, self.create, *self.colors, self.panel):
            widget.setEnabled(True)
        self.bar.hide()

    def _cleanup(self):
        stem = self._target.stem
        # Si se canceló a mitad de camino también quedan los archivos .parcial del generador.
        for leftover in (self._progress_file(), self._target.with_name(stem + ".receta.json"),
                         self._target.with_name(stem + ".parcial.mov"), self._target.with_name(stem + ".parcial.wav")):
            try:
                leftover.unlink(missing_ok=True)
            except OSError:
                pass

    def reject(self):
        if self._process is not None and self._process.poll() is None:
            self._process.kill()
            self._process.wait()
            self._poller.stop()
            self._cleanup()
        super().reject()
