"""Identidad visual común; no modifica motores, datos ni controles de emisión."""
from pathlib import Path
import sys

PALETTES = {"playout": "#ff3b3b", "schedule": "#f3b400", "studio": "#9346ff", "switch": "#83c913", "core": "#00cda5", "analyzer": "#19c5e5", "director": "#ff2d7a", "titles": "#ff7a1a", "break": "#16b05a", "flash": "#ffc400", "sports": "#2f8cff", "subtitles": "#7c6cff", "engine": "#2f80ff"}


def configure_supported(widget, **options):
    """ttk.Entry hereda tk.Entry pero no admite sus opciones de cursor/color."""
    supported = set(widget.keys())
    filtered = {key: value for key, value in options.items() if key in supported}
    if filtered:
        widget.configure(**filtered)


def asset_path(module):
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / ("topopro_" + module + ".png")


# Paleta "glass" para Tkinter: los mismos tonos que los programas Qt de la suite
# (violeta-noche, paneles de vidrio, bordes claros). Tkinter no tiene
# transparencias ni esquinas redondeadas: estos son los colores que tendría el
# vidrio sobre el fondo de color.
TK_GLASS = {"base": "#110d26", "panel": "#1e1a3c", "raised": "#2a2552", "hover": "#3d3675",
            "field": "#0d0a1f", "edge": "#3a3468", "text": "#f2f0ff", "muted": "#a9a3cf", "select": "#4a3f9a"}
# Oscuros neutros de los programas Tkinter → su equivalente glass.
TK_NEUTRAL = {"#11141a": "base", "#101419": "base", "#0b0f14": "base", "#0d1116": "base", "#08111d": "field",
              "#1a1f2c": "panel", "#171e26": "panel", "#171c27": "panel", "#151c24": "panel", "#151b23": "panel",
              "#252d3d": "raised", "#24303c": "raised", "#2b3440": "raised", "#354452": "hover",
              "#111820": "field", "#364452": "edge", "#27323e": "edge", "#33414f": "edge"}
_TK_OPTIONS = ("background", "activebackground", "highlightbackground", "disabledbackground",
               "readonlybackground", "selectcolor", "troughcolor", "buttonbackground")


def tk_glass(root):
    """Cambia los oscuros neutros de una ventana Tkinter por la paleta glass,
    también en los widgets que se crean después (se corrige cada widget la
    primera vez que se muestra). No cambia el tema ttk ni ningún otro color."""
    def fix(widget):
        try:
            keys = widget.keys()
        except Exception:
            return
        for option in _TK_OPTIONS:
            if option in keys:
                try:
                    value = str(widget.cget(option)).lower()
                except Exception:
                    continue
                role = TK_NEUTRAL.get(value)
                if role:
                    try:
                        widget.configure(**{option: TK_GLASS[role]})
                    except Exception:
                        pass

    def walk(widget):
        fix(widget)
        for child in widget.winfo_children():
            walk(child)
    walk(root)
    root.bind_all("<Map>", lambda e: fix(e.widget), add="+")


def apply_tk(root, module):
    import tkinter as tk
    from tkinter import ttk
    g = TK_GLASS
    accent = PALETTES[module]
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=("Segoe UI", 10), background=g["panel"], foreground=g["text"])
    style.configure("Treeview", background=g["panel"], fieldbackground=g["panel"], foreground=g["text"], rowheight=32, borderwidth=0)
    style.configure("Treeview.Heading", background=g["raised"], foreground=g["text"], font=("Segoe UI", 10, "bold"), padding=(10, 8))
    style.map("Treeview", background=[("selected", g["select"])], foreground=[("selected", "#ffffff")])
    style.configure("TCombobox", fieldbackground=g["field"], background=g["raised"], foreground=g["text"], padding=6, arrowcolor=accent)
    style.map("TCombobox", fieldbackground=[("readonly", g["field"])], foreground=[("readonly", g["text"])])
    style.configure("TButton", background=g["raised"], foreground=g["text"], padding=(12, 8), borderwidth=0)
    style.map("TButton", background=[("active", g["hover"])])
    root.option_add("*TCombobox*Listbox.background", g["panel"])
    root.option_add("*TCombobox*Listbox.foreground", g["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", accent)

    def walk(widget):
        if isinstance(widget, (tk.Entry, tk.Text)):
            configure_supported(widget, background=g["field"], foreground=g["text"], insertbackground=accent, relief="flat", highlightthickness=1, highlightbackground=g["edge"], highlightcolor=accent)
        if isinstance(widget, tk.Button):
            configure_supported(widget, relief="flat", borderwidth=0, activebackground=g["hover"], activeforeground="#ffffff", cursor="hand2")
        for child in widget.winfo_children():
            walk(child)
    walk(root)
    tk_glass(root)
    root.configure(background=g["base"])
    path = asset_path(module)
    if path.is_file():
        image = tk.PhotoImage(file=str(path))
        root._topopro_icon = image
        root.iconphoto(True, image)


def tk_logo(panel, module):
    import tkinter as tk
    path = asset_path(module)
    if not path.is_file():
        return
    image = tk.PhotoImage(file=str(path))
    ratio = max(1, (max(image.width(), image.height()) + 63) // 64)
    panel._brand_logo = image.subsample(ratio, ratio)
    label = tk.Label(panel, image=panel._brand_logo, background="#f7f8fa", padx=4, pady=4)
    children = panel.pack_slaves()
    options = {"side": "left", "padx": (12, 8), "pady": 8}
    if children:
        options["before"] = children[0]
    label.pack(**options)


def qt_style(module):
    accent = PALETTES[module]
    return """
    QMainWindow { background:#101419; }
    QWidget { font-family:'Segoe UI'; font-size:12px; }
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit { background:#111820; color:#eef3f7; border:1px solid #364452; border-radius:6px; padding:7px; }
    QLineEdit:focus, QComboBox:focus { border-color:ACCENT; }
    QPushButton { border-radius:7px; padding:9px 14px; }
    QPushButton#primary { background:ACCENT; color:#101419; border:1px solid ACCENT; }
    QTabBar::tab:selected { color:ACCENT; border-bottom:2px solid ACCENT; }
    QLabel#subtitle { color:ACCENT; }
    QHeaderView::section { background:#24303c; color:#eef3f7; padding:9px; border:0; }
    QTableWidget { background:#151c24; alternate-background-color:#1d2731; color:#eef3f7; gridline-color:#303b47; selection-background-color:#354452; }
    """.replace("ACCENT", accent)


def qt_fit_to_screen(window, width, height, available=None):
    """Tamaño inicial que nunca supera el área útil de la pantalla (sin la
    barra de tareas) y ventana centrada. El contenido queda dentro de un área
    desplazable: en una pantalla más chica que el mínimo del diseño aparecen
    barras de desplazamiento en vez de quedar controles fuera de la vista."""
    from PySide6.QtWidgets import QFrame, QScrollArea
    central = window.centralWidget()
    if central is not None and not isinstance(central, QScrollArea):
        central = window.takeCentralWidget()  # sin esto, setCentralWidget lo destruiría
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setWidget(central)
        # Sin fondo propio: se sigue viendo el fondo oscuro de la ventana.
        area.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        area.viewport().setAutoFillBackground(False)
        central.setAutoFillBackground(False)
        for bar, size in ((area.verticalScrollBar(), "width"), (area.horizontalScrollBar(), "height")):
            bar.setStyleSheet(
                f"QScrollBar {{ background:#0e1218; {size}:12px; margin:0; }}"
                "QScrollBar::handle { background:#3a4658; border-radius:5px; min-height:30px; min-width:30px; }"
                "QScrollBar::handle:hover { background:#506079; }"
                "QScrollBar::add-line, QScrollBar::sub-line { width:0; height:0; }"
                "QScrollBar::add-page, QScrollBar::sub-page { background:transparent; }")
        window.setCentralWidget(area)
    if available is None:
        available = window.screen().availableGeometry()
    width = min(width, available.width() - 16)
    height = min(height, available.height() - 48)  # 48: barra de título y bordes
    window.setMinimumSize(min(640, width), min(420, height))
    window.resize(width, height)
    window.move(available.x() + (available.width() - width) // 2,
                available.y() + max(0, (available.height() - 48 - height) // 2))


def qt_logo(layout, module):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QLabel
    path = asset_path(module)
    if not path.is_file():
        return
    label = QLabel()
    label.setPixmap(QPixmap(str(path)).scaled(76, 76, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    label.setStyleSheet("background:#f7f8fa;border-radius:10px;padding:6px;")
    layout.addWidget(label)
