"""Aspecto "glass" compartido (TopoPro Subtitles, TopoPro Sports): un fondo
oscuro con manchas de color grandes y difuminadas, que se ve a través de los
paneles translúcidos de cada programa. Cada programa elige sus colores.

Qt en Windows 10 no puede desenfocar lo que hay detrás de la ventana: el
efecto vidrio se logra con este fondo propio y paneles rgba() por encima."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget

# Vidrio: valores para hojas de estilo (QColor no entiende rgba(), por eso van como texto).
GLASS = "rgba(255,255,255,0.07)"
GLASS_HI = "rgba(255,255,255,0.13)"
GLASS_HOVER = "rgba(255,255,255,0.22)"
EDGE = "rgba(255,255,255,0.16)"
FIELD = "rgba(10,8,30,0.38)"
SCREEN = "rgba(6,4,20,0.55)"


class GlassBackground(QWidget):
    """blobs: (x, y, radio, color, alfa) con x/y/radio relativos al tamaño.
    base: tres colores del degradé de fondo (arriba-izq, medio, abajo-der)."""

    def __init__(self, blobs, base=("#140f2e", "#0d0b22", "#0a1426"), parent=None):
        super().__init__(parent)
        self.blobs, self.base = blobs, base
        self._cache = None      # el fondo dibujado una vez por tamaño: los hijos que se repintan
                                # seguido (monitores de video) no recalculan los degradés

    def paintEvent(self, event):
        ratio = self.devicePixelRatioF()
        if self._cache is None or self._cache.size() != self.size() * ratio:
            self._cache = QPixmap(self.size() * ratio)
            self._cache.setDevicePixelRatio(ratio)
            p = QPainter(self._cache)
            self._paint(p)
            p.end()
        p = QPainter(self)
        p.drawPixmap(QRectF(event.rect()), self._cache, QRectF(QPointF(event.rect().topLeft()) * ratio,
                                                        QSizeF(event.rect().size()) * ratio))

    def _paint(self, p):
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, w, h)
        for stop, color in zip((0, 0.55, 1), self.base):
            g.setColorAt(stop, QColor(color))
        p.fillRect(self.rect(), g)
        size = max(w, h)
        for fx, fy, fr, color, alpha in self.blobs:
            c = QColor(color)
            r = QRadialGradient(QPointF(fx * w, fy * h), fr * size)
            c.setAlpha(alpha)
            r.setColorAt(0, c)
            c.setAlpha(alpha // 3)
            r.setColorAt(0.45, c)
            c.setAlpha(0)
            r.setColorAt(1, c)
            p.fillRect(self.rect(), r)


def arrow_icons(color: str = "#f5f3ff") -> dict:
    """Flechas finas (SVG) para listas y números: {"ARROW_DOWN": ruta, "ARROW_UP": ruta}.
    Los triángulos hechos con bordes de CSS no los dibuja Qt en esos controles."""
    folder = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro" / "ui"
    shapes = {"ARROW_DOWN": "M2 4.5 L6 8.5 L10 4.5", "ARROW_UP": "M2 7.5 L6 3.5 L10 7.5"}
    paths = {}
    for key, d in shapes.items():
        path = folder / f"{key.lower()}_{color.lstrip('#')}.svg"
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">'
               f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" '
               f'stroke-linejoin="round"/></svg>')
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if not path.is_file() or path.read_text(encoding="utf-8") != svg:
                path.write_text(svg, encoding="utf-8")
            paths[key] = path.as_posix()
        except OSError:
            paths[key] = ""
    return paths


def with_icons(qss: str, color: str = "#f5f3ff") -> str:
    """Reemplaza url(ARROW_DOWN)/url(ARROW_UP) de una hoja de estilo por los archivos."""
    for key, path in arrow_icons(color).items():
        qss = qss.replace(f"url({key})", f"url('{path}')" if path else "none")
    return qss


# ------------------------------------------------------------------ capa genérica
# Para los programas que ya tienen su hoja de estilo oscura (Titles, Studio,
# Switch, Analyzer, Flash): en vez de reescribirla, se traduce. Cada color de
# fondo oscuro pasa a vidrio según para qué se usa (ventana → transparente,
# campos → vidrio oscuro, botones → vidrio claro, paneles → vidrio), los bordes
# oscuros a borde claro translúcido, los redondeos crecen y los fondos del
# color de acento pasan a degradé. Los oscuros con color (verde de previo,
# rojo de programa…) quedan como vidrio de ese mismo color.

import re

SOLID_POPUP = "#1b1834"
_HEX = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_FIELDS = ("QLineEdit", "QComboBox", "QSpinBox", "QDoubleSpinBox", "QTextEdit", "QPlainTextEdit", "QListWidget",
           "QListView", "QTableWidget", "QTableView", "QTreeWidget", "QTreeView", "QDateEdit", "QTimeEdit")
_WINDOWS = ("QMainWindow", "QDialog", "#root", "#central")


def _qcolor(hexcode: str) -> QColor:
    if len(hexcode) == 4:
        hexcode = "#" + "".join(ch * 2 for ch in hexcode[1:])
    return QColor(hexcode)


def _is_dark(c: QColor) -> bool:
    return c.valueF() <= 0.36


def _tinted(c: QColor, alpha: float) -> str:
    """Vidrio del mismo tono que un oscuro con color."""
    t = QColor.fromHsvF(c.hsvHueF() if c.hsvHueF() >= 0 else 0, min(1.0, c.hsvSaturationF() * 0.9),
                        max(0.45, min(0.9, c.valueF() * 2.4)))
    return f"rgba({t.red()},{t.green()},{t.blue()},{alpha})"


def _neutral(c: QColor) -> bool:
    return c.hsvSaturationF() < 0.5 or c.valueF() < 0.13


def gradient(accent: str) -> str:
    c = QColor(accent)
    h = c.hsvHueF() if c.hsvHueF() >= 0 else 0.6
    second = QColor.fromHsvF((h + 0.10) % 1.0, max(0.45, c.hsvSaturationF() * 0.85), min(1.0, c.valueF() * 1.05 + 0.05))
    return f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {c.name()}, stop:1 {second.name()})"


def _role(selector: str) -> str:
    sel = selector.replace(" ", "")
    if "QToolTip" in sel or "QMenu" in sel or ("QComboBox" in sel and "QAbstractItemView" in sel):
        return "popup"
    if any(w in sel for w in _WINDOWS) or re.search(r"(^|,)QWidget($|,)", sel):
        return "window"
    if "QPushButton" in sel or "QToolButton" in sel:
        return "hover" if (":hover" in sel or ":pressed" in sel) else "button"
    if any(f in sel for f in _FIELDS):
        return "field"
    return "panel"


def _glass_value(c: QColor, role: str) -> str:
    if role == "popup":
        return SOLID_POPUP
    if not _neutral(c):
        return _tinted(c, {"window": 0.0, "field": 0.30, "button": 0.38, "hover": 0.5}.get(role, 0.28))
    if role == "window":
        return "transparent"
    if role == "field":
        return FIELD
    if role == "button":
        return GLASS_HI if c.valueF() < 0.24 else GLASS_HOVER
    if role == "hover":
        return GLASS_HOVER
    return SCREEN if c.valueF() < 0.05 else GLASS


def _radius(match) -> str:
    n = int(match.group(2))
    return f"{match.group(1)}{min(18, round(n * 1.7)) if n >= 3 else n}px"


def _declarations(body: str, role: str, accent: str) -> str:
    out = []
    for decl in body.split(";"):
        if ":" not in decl:
            out.append(decl)
            continue
        prop, value = decl.split(":", 1)
        name = prop.strip().lower()
        if name in ("background", "background-color") and _HEX.search(value):
            hexcode = _HEX.search(value).group(0)
            c = _qcolor(hexcode)
            if QColor(accent).name() == c.name() and role not in ("popup", "window"):
                value = value.replace(hexcode, gradient(accent))
            elif _is_dark(c):
                value = value.replace(hexcode, _glass_value(c, role))
        elif name.startswith("border") and "radius" not in name:
            for m in set(_HEX.findall(value)):
                c = _qcolor("#" + m)
                if _is_dark(c) and _neutral(c):
                    value = value.replace("#" + m, EDGE)
        elif name in ("gridline-color", "alternate-background-color"):
            value = _HEX.sub("rgba(255,255,255,0.05)", value)
        out.append(f"{prop}:{value}")
    body = ";".join(out)
    return re.sub(r"(border(?:-top-left|-top-right|-bottom-left|-bottom-right)?-radius\s*:\s*)(\d+)px", _radius, body)


def glassify(qss: str, accent: str, inline_role: str = "") -> str:
    """Traduce una hoja de estilo oscura al aspecto glass. inline_role: para
    las hojas sin selector (setStyleSheet("background:…") de un widget)."""
    if not qss:
        return qss
    if "{" not in qss:
        return _declarations(qss, inline_role or "panel", accent)
    return _RULE.sub(lambda m: m.group(1) + "{" + _declarations(m.group(2), _role(m.group(1)), accent) + "}", qss)


def extras(accent: str) -> str:
    """Lo que se agrega al final: pestañas píldora, barras finas, ventanas
    emergentes con fondo sólido (no pueden ser transparentes)."""
    g = gradient(accent)
    c = QColor(accent)
    ink = "#1a1400" if (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) > 150 else "white"
    return with_icons(f"""
    QDialog, QMessageBox, QInputDialog, QColorDialog, QFileDialog {{ background:{SOLID_POPUP}; }}
    QMenu {{ background:{SOLID_POPUP}; border:1px solid {EDGE}; border-radius:10px; padding:4px; }}
    QMenu::item:selected {{ background:{accent}; border-radius:6px; }}
    QToolTip {{ background:{SOLID_POPUP}; color:#f5f3ff; border:1px solid {EDGE}; border-radius:8px; padding:6px; }}
    QComboBox QAbstractItemView {{ background:{SOLID_POPUP}; border:1px solid {EDGE}; }}
    QTabWidget::pane {{ background:{GLASS}; border:1px solid {EDGE}; border-radius:18px; top:-1px; }}
    QTabBar {{ qproperty-drawBase:0; }}
    QTabBar::tab {{ background:{GLASS}; border:1px solid {EDGE}; border-radius:14px; padding:7px 14px;
                   margin:0 4px 8px 0; font-weight:700; }}
    QTabBar::tab:selected {{ background:{g}; color:{ink}; border-color:rgba(255,255,255,0.35); }}
    QTabBar::tab:hover:!selected {{ background:{GLASS_HI}; }}
    QHeaderView {{ background:transparent; border:0; }}
    QScrollArea {{ background:transparent; border:none; }}
    QScrollBar:vertical {{ background:transparent; width:10px; margin:3px; }}
    QScrollBar:horizontal {{ background:transparent; height:10px; margin:3px; }}
    QScrollBar::handle {{ background:rgba(255,255,255,0.22); border-radius:4px; min-height:28px; min-width:28px; }}
    QScrollBar::handle:hover {{ background:rgba(255,255,255,0.35); }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ width:0; height:0; background:transparent; }}
    QProgressBar::chunk {{ background:{g}; border-radius:4px; }}
    """)


def blobs_for(accent: str) -> tuple:
    """Manchas de fondo a partir del color del programa (más un violeta y un celeste)."""
    c = QColor(accent)
    h = c.hsvHueF() if c.hsvHueF() >= 0 else 0.6
    near = QColor.fromHsvF((h + 0.10) % 1.0, 0.75, 1.0).name()
    return ((0.10, 0.08, 0.55, accent, 140), (0.95, 0.15, 0.45, "#7c6cff", 110),
            (0.75, 0.98, 0.60, near, 95), (0.02, 0.90, 0.35, "#3dd6ff", 60))


def apply(window, accent: str, wrap: bool = True) -> None:
    """Pasa una ventana Qt ya armada al aspecto glass: fondo de color detrás
    del contenido, su hoja de estilo traducida y las hojas propias de cada widget."""
    from PySide6.QtWidgets import QVBoxLayout
    window.setStyleSheet(glassify(window.styleSheet(), accent) + extras(accent))
    for child in window.findChildren(QWidget):
        own = child.styleSheet()
        if own:
            role = "button" if child.inherits("QAbstractButton") else \
                "field" if child.inherits("QLineEdit") or child.inherits("QAbstractItemView") else "panel"
            child.setStyleSheet(glassify(own, accent, role))
    central = window.centralWidget() if hasattr(window, "centralWidget") else None
    if wrap and central is not None and not isinstance(central, GlassBackground):
        central = window.takeCentralWidget()
        back = GlassBackground(blobs_for(accent))
        lay = QVBoxLayout(back)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(central)
        window.setCentralWidget(back)
