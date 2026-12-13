"""
TopoPro - Titles V0.2
Creador de ticker de noticias para vMix. Autónomo: no usa Core ni Cloud.
"""
from __future__ import annotations

import re
import sys
import time
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QByteArray, QEvent, QObject, QProcess, QThread, QTimer, QUrl, Signal, QRectF, QSize, QPointF
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont, QFontMetricsF, QIcon, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QCloseEvent)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QFontComboBox, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
    QAbstractItemView, QHeaderView, QPushButton, QSizePolicy, QStackedWidget, QSystemTrayIcon, QTableWidget, QTabWidget,
    QVBoxLayout, QWidget,
)

import topopro_ticker as engine
from topopro_brand import PALETTES, asset_path, qt_fit_to_screen, qt_style
from topopro_i18n import current_language, make_translator

APP_NAME = "TopoPro - Titles"
SINGLE_INSTANCE = "TopoProTitles"   # nombre del canal local con el que se detecta otra instancia
APP_VERSION = "0.14"


def instance_name(number):
    """Cada lista del Playout es un Titles aparte (su proceso), con su propio canal local."""
    return SINGLE_INSTANCE if number == 1 else f"{SINGLE_INSTANCE}_L{number}"


def send_to_list(number, message):
    """Le manda un mensaje ("show <geometría>", "ping", "quit") al Titles de esa lista, si está abierto."""
    probe = QLocalSocket()
    probe.connectToServer(instance_name(number))
    if not probe.waitForConnected(400):
        return False
    probe.write(message)
    probe.waitForBytesWritten(400)
    probe.waitForDisconnected(1500)   # el otro corta cuando ya lo leyó (si salimos antes, se puede perder)
    return True


def launch_list(number, *extra):
    if getattr(sys, "frozen", False):
        program, args = sys.executable, []
    else:
        program, args = sys.executable, [str(Path(sys.argv[0]).resolve())]
    QProcess.startDetached(program, args + ["--lista", str(number), *extra])


def arg_value(name):
    if name in sys.argv:
        index = sys.argv.index(name)
        if index + 1 < len(sys.argv):
            return sys.argv[index + 1]
    return ""


ACCENT = PALETTES["titles"]
BG = "#0d1116"; PANEL = "#151b23"; FIELD = "#0f151c"; BORDER = "#27323e"; FIELD_BORDER = "#33414f"
TEXT = "#eef3f7"; MUTED = "#93a4b7"; GREEN = "#25db72"; RED = "#ff5964"

TRANSLATIONS = {
    "es": {
        "sources": "Fuentes de noticias", "add": "Agregar", "remove": "Quitar", "own_messages": "Mensajes propios",
        "own_hint": "Uno por línea. Salen antes de las noticias.",
        "update": "Actualización", "every": "Actualizar cada", "minutes": " min", "per_source": "Titulares por fuente", "max_total": "Máximo en pantalla",
        "preview": "Vista previa", "preview_note": "Muestra fija de ejemplo", "tab_design": "Diseño", "tab_logo": "Logo", "tab_vmix": "vMix",
        "group_label": "RÓTULO", "group_bar": "BARRA", "group_text": "TEXTO", "group_clock": "RELOJ", "clock_pos_bar": "En la barra",
        "label": "Texto", "background": "Fondo", "color": "Color", "source_fg": "Medio y separador", "opacity": "Opacidad", "font": "Tipografía",
        "size": "Tamaño", "height": "Alto", "margin": "Margen inferior", "speed": "Velocidad", "separator": "Separador",
        "show_source": "Mostrar el medio", "show_clock": "Mostrar reloj", "uppercase": "Todo en mayúsculas",
        "logo_enable": "Mostrar logo", "logo_file": "Archivo…", "logo_sequence": "Secuencia (carpeta)…", "logo_none": "Sin logo cargado",
        "logo_position": "Posición", "pos_bar_left": "En la barra, a la izquierda", "pos_bar_right": "En la barra, a la derecha",
        "pos_above_left": "Sobre la barra, a la izquierda", "pos_above_right": "Sobre la barra, a la derecha",
        "tab_weather": "Clima", "weather_enable": "Mostrar clima", "tab_title": "Títulos",
        "group_content": "CONTENIDO",
        "group_timing": "APARICIÓN",
        "group_look": "DISEÑO",
        "title_enable": "Mostrar títulos",
        "title_now": "Programa al aire",
        "title_next": "Programa siguiente",
        "title_phrases_ph": "Frases separadas por |",
        "title_custom": "Texto fijo",
        "title_custom_ph": "Vacío = nombre del archivo al aire",
        "title_max": "Largo máximo",
        "title_mode": "Aparece",
        "mode_auto": "Al empezar el programa",
        "mode_always": "Siempre visible",
        "title_delay": "Espera",
        "title_duration": "Duración",
        "title_repeat": "Repetir cada",
        "title_after_break": "También al volver de la tanda",
        "title_animation": "Animación",
        "anim_slide": "Deslizar",
        "anim_fade": "Fundido",
        "anim_wipe": "Barrido",
        "anim_none": "Sin animación",
        "title_show_now": "Mostrar ahora",
        "title_preset": "Estilo",
        "preset_classic": "Clásico (dos franjas)",
        "preset_stripe": "Recuadro con franja",
        "preset_minimal": "Minimalista (sin fondo)",
        "preset_inline": "En una línea",
        "title_name": "Nombre",
        "title_phrase": "Frase",
        "title_accent": "Acento",
        "title_sizes": "Tamaños",
        "title_phrase_below": "Frase debajo del nombre",
        "title_hint": "El nombre sale del programa que Playout tiene al aire; si Playout no está emitiendo, del input activo de vMix. Cada frase de la lista se usa de a una, rotando.\nPara ubicarlo, activá \"Cuadro completo\" y arrastralo en la vista previa. En \"Recuadro con franja\" y \"Minimalista\" la frase usa su color de fondo como color de letra.",
        "title_sample": "Nombre del programa",
        "title_on_air": "Al aire: {name}",
        "title_then": "Sigue: {name}",
        "title_no_program": "Sin programa al aire (se muestra un ejemplo)",
        "title_shown": "Título enviado al aire",
        "group_now": "ESTÁS VIENDO",
        "group_next": "A CONTINUACIÓN",
        "anchor_end": "Antes de que termine",
        "anchor_start": "Después de que empieza",
        "title_seconds": "Segundos",
        "title_show_mode": "Modo",
        "keep_on_air": "Mantener al aire: reponerlo si Playout lo apaga",
        "status_restored": "Ticker repuesto al aire",
        "title_upper_short": "Mayúsculas", "title_below_short": "Frase abajo",
        "look_of": "Diseño de",
        "look_now": "Estás viendo",
        "look_next": "A continuación",
        "same_look": "Mismo diseño",
        "title_same": "Mismo programa", "title_same_tip": "Cuando después de la tanda sigue el mismo programa. Frases separadas por |. Vacío = no anunciar nada.",
        "tab_verse": "Versículos",
        "verse_enable": "Mostrar versículos",
        "verse_builtin": "Lista incluida",
        "verse_own": "Lista propia",
        "verse_own_ph": "Uno por línea:   Juan 3:16 | Porque de tal manera amó Dios al mundo…\nLa cita es opcional:   El 25 de mayo de 1810 se formó la Primera Junta.",
        "verse_copy": "Copiar la incluida a una lista nueva", "verse_copy_name": "Versículos",
        "verse_on_air": "Sale al aire", "verse_lists": "Mis listas", "verse_list_name_ph": "Nombre: Efemérides, Datos curiosos…",
        "verse_new": "Nueva", "verse_dup": "Duplicar", "verse_delete": "Borrar", "verse_unnamed": "Lista {n}",
        "verse_delete_ask": "¿Borrar la lista \"{name}\"? Se pierde todo lo que tiene escrito.",
        "verse_fired": "Al aire: {name}", "verse_hidden": "Versículos fuera del aire",
        "verse_lists_page": "Listas", "verse_col_list": "Lista",
        "verse_mode_range": "De una hora a otra", "verse_mode_block": "Mientras está el programa",
        "verse_sched_until": "Programado: {name} · hasta {time}", "verse_sched_block": "Programado: {name} · mientras dure el programa",
        "verse_sched_hint": "De una hora a otra: sale esa lista desde y hasta esa hora, los días marcados (ninguno = todos; de 22:00 a 02:00 pasa "
                            "la medianoche). Mientras está el programa: todo el bloque cuyo nombre contiene el texto (vacío = cualquiera), según "
                            "Playout o el input al aire en vMix. En su horario sale aunque \"Mostrar versículos\" esté apagado; fuera de horario, "
                            "lo de siempre. Si se pisan dos, gana la que empezó último. En las tandas no sale. Al aire ahora y Sacar pasan por encima.",
        "verse_not_on_air": "Lista elegida, pero Titles no está al aire en vMix: tocá Mostrar al aire para verla.",
        "verse_interval": "Duración", "verse_interval_tip": "Segundos que queda cada versículo en pantalla.", "verse_pause": "Pausa", "verse_pause_tip": "Segundos sin nada en pantalla entre un versículo y el siguiente. 0 = uno detrás del otro.",
        "verse_width": "Ancho",
        "verse_show_ref": "Mostrar la cita",
        "verse_shuffle": "Al azar",
        "verse_count": "{name} · {count} en la lista",
        "verse_none": "La lista elegida está vacía",
        "verse_hint": "La lista incluida trae 50 versículos: Reina-Valera 1909 en español, King James en inglés y Bíblia Livre en portugués. "
                      "En Mis listas armás las tuyas por separado (otra traducción, efemérides, datos curiosos…): cada una se edita sola y "
                      "en \"Sale al aire\" elegís cuál se muestra. Usa los colores y la letra de la barra. Se ubica arrastrándolo en Cuadro completo.",
        "weather_search_ph": "Buscar ciudad…", "weather_search": "Buscar",
        "weather_none": "Sin ciudad elegida", "weather_not_found": "No se encontró esa ciudad", "weather_wait": "Consultando el clima…", "weather_fail": "No se pudo obtener el clima (Open-Meteo no respondió)",
        "weather_name": "Nombre en pantalla", "weather_units": "Unidades", "weather_lang": "Idioma del texto",
        "pos_bar": "En la barra, junto al reloj", "pos_free": "Libre (se arrastra en la vista previa)",
        "weather_animated": "Animado", "weather_animated_tip": "El icono se mueve (el sol gira, la lluvia cae, la nube se mece) y el recuadro entra suave. Se ve en vMix y en Abrir en navegador; la vista previa de la app es fija.",
        "weather_show_city": "Mostrar ciudad", "weather_show_cond": "Mostrar estado", "full_frame": "Cuadro completo",
        "weather_hint": "Datos de Open-Meteo, directo desde esta PC. Se actualiza junto con las noticias.\n"
                        "En posición libre, activá \"Cuadro completo\" y arrastralo con el mouse en la vista previa.",
        "logo_margin": "Separación", "logo_fps": "Cuadros por segundo", "logo_loop": "Repetir en bucle",
        "logo_formats": "Imagen: PNG, JPG, SVG, BMP, TGA, TIFF.  Animado: GIF, WebP, APNG o video WebM (con transparencia).\n"
                        "Secuencia: una carpeta de imágenes numeradas (PNG, JPG, WebP, TGA, TIFF), hasta {max} cuadros.",
        "logo_importing": "Importando logo…", "logo_ready": "Logo cargado: {name}",
        "kind_image": "Imagen", "kind_video": "Video", "kind_sequence": "Secuencia de {count} cuadros",
        "pick_logo": "Elegir logo (varias imágenes = secuencia)", "pick_folder": "Elegir carpeta con la secuencia", "logo_filter": "Logos",
        "api": "API de vMix", "api_hint": "vacío = la de la suite", "input_name": "Nombre del input", "overlay": "Overlay",
        "browser_input": "Input Web Browser", "refresh_inputs": "Buscar", "load_in_input": "Cargar ticker en este input", "copy_url": "Copiar URL",
        "open_browser": "Abrir en navegador", "auto_add": "Agregar el input a vMix automáticamente",
        "howto": "Si no se crea solo: en vMix, Add Input → Web Browser → pegá la URL → 1920x1080, elegilo acá y tocá \"Cargar ticker\".\n"
                 "Programado: en Schedule, Subtareas → \"Ticker de noticias\".",
        "show": "Mostrar al aire", "hide": "Ocultar", "refresh_now": "Actualizar noticias", "save": "Guardar",
        "vmix_on": "vMix conectado", "vmix_off": "vMix sin conexión",
        "vmix_no_list": "Lista sin usar en Playout", "vmix_no_mixer": "Sin mezclador propio (cargá su vMix/Engine en Playout)",
        "list_out": "LISTA:", "list_out_tip": "Cada lista del Playout tiene su propio Titles: logo, diseño, títulos, versículos, publicidad, zoom y programaciones,\nque salen por su vMix u OBS siguiendo su programa al aire. Elegí cuál ver y editar; las demás siguen funcionando.",
        "list_now": "Los gráficos salen por {name}",
        "list_same_vmix": "{name} sale por la Salida {out} del mismo vMix que la lista 1: los overlays de vMix sólo se ven en Programa",
        "status_ready": "Listo", "status_refreshing": "Bajando noticias…", "status_updated": "{count} titulares · actualizado {time}",
        "status_stale": "Sin internet: se mantienen {count} titulares anteriores", "status_empty": "Ninguna fuente respondió y no hay titulares guardados",
        "status_saved": "Configuración guardada", "status_shown": "Ticker al aire en overlay {overlay}", "status_hidden": "Ticker oculto",
        "status_vmix_error": "vMix: {error}", "status_loaded": "Ticker cargado en el input", "status_created": "Input \"{name}\" creado en vMix",
        "status_copied": "URL copiada", "no_input": "Elegí primero un input Web Browser de la lista.",
        "new_source": "Nueva fuente RSS", "name": "Nombre", "url": "URL del RSS o archivo", "browse": "Archivo…", "pick_feed": "Elegir archivo de noticias", "feed_filter": "Noticias (*.txt *.xml *.rss)",
        "feed_hint": "También puede ser un archivo de esta PC: .txt con un titular por línea, o .xml / .rss.\nSe vuelve a leer en cada actualización, así que alcanza con editarlo y guardar.",
        "weather_manual": "Cargar a mano (sin internet)", "weather_temp": "Temperatura", "weather_state": "Estado", "language": "Idioma", "cancel": "Cancelar",
        "bad_url": "Poné una URL que empiece con http:// o https://, o elegí un archivo .txt, .xml o .rss", "pick_color": "Elegir color", "program": "PROGRAMA",
        "tray_open": "Abrir", "tray_quit": "Salir", "tray_running": "TopoPro Titles sigue actualizando las noticias en segundo plano.",
        "sample": ["Titular de ejemplo para ver cómo queda el zócalo", "Segundo titular de muestra", "Tercer titular de muestra"],
    },
    "en": {
        "sources": "News sources", "add": "Add", "remove": "Remove", "own_messages": "Own messages",
        "own_hint": "One per line. Shown before the news.",
        "update": "Updates", "every": "Refresh every", "minutes": " min", "per_source": "Headlines per source", "max_total": "Maximum on screen",
        "preview": "Preview", "preview_note": "Static sample", "tab_design": "Design", "tab_logo": "Logo", "tab_vmix": "vMix",
        "group_label": "LABEL", "group_bar": "BAR", "group_text": "TEXT", "group_clock": "CLOCK", "clock_pos_bar": "In the bar",
        "label": "Text", "background": "Background", "color": "Color", "source_fg": "Outlet and separator", "opacity": "Opacity", "font": "Font",
        "size": "Size", "height": "Height", "margin": "Bottom margin", "speed": "Speed", "separator": "Separator",
        "show_source": "Show the outlet", "show_clock": "Show clock", "uppercase": "All uppercase",
        "logo_enable": "Show logo", "logo_file": "File…", "logo_sequence": "Sequence (folder)…", "logo_none": "No logo loaded",
        "logo_position": "Position", "pos_bar_left": "In the bar, left", "pos_bar_right": "In the bar, right",
        "pos_above_left": "Above the bar, left", "pos_above_right": "Above the bar, right",
        "tab_weather": "Weather", "weather_enable": "Show weather", "tab_title": "Titles",
        "group_content": "CONTENT",
        "group_timing": "TIMING",
        "group_look": "LOOK",
        "title_enable": "Show titles",
        "title_now": "Program on air",
        "title_next": "Next program",
        "title_phrases_ph": "Phrases separated by |",
        "title_custom": "Fixed text",
        "title_custom_ph": "Empty = name of the file on air",
        "title_max": "Max length",
        "title_mode": "Appears",
        "mode_auto": "When the program starts",
        "mode_always": "Always visible",
        "title_delay": "Delay",
        "title_duration": "Duration",
        "title_repeat": "Repeat every",
        "title_after_break": "Also after a break",
        "title_animation": "Animation",
        "anim_slide": "Slide",
        "anim_fade": "Fade",
        "anim_wipe": "Wipe",
        "anim_none": "None",
        "title_show_now": "Show now",
        "title_preset": "Style",
        "preset_classic": "Classic (two bands)",
        "preset_stripe": "Box with stripe",
        "preset_minimal": "Minimal (no background)",
        "preset_inline": "Single line",
        "title_name": "Name",
        "title_phrase": "Phrase",
        "title_accent": "Accent",
        "title_sizes": "Sizes",
        "title_phrase_below": "Phrase below the name",
        "title_hint": "The name comes from the program Playout has on air; if Playout is not playing, from the active vMix input. Phrases in the list are used one at a time, in rotation.\nTo place it, turn on \"Full frame\" and drag it in the preview. In \"Box with stripe\" and \"Minimal\" the phrase uses its background colour as text colour.",
        "title_sample": "Program name",
        "title_on_air": "On air: {name}",
        "title_then": "Next: {name}",
        "title_no_program": "No program on air (showing a sample)",
        "title_shown": "Title sent to air",
        "group_now": "NOW PLAYING",
        "group_next": "COMING UP",
        "anchor_end": "Before it ends",
        "anchor_start": "After it starts",
        "title_seconds": "Seconds",
        "title_show_mode": "Mode",
        "keep_on_air": "Keep on air: put it back if Playout turns it off",
        "status_restored": "Ticker put back on air",
        "title_upper_short": "Uppercase", "title_below_short": "Phrase below",
        "look_of": "Design of",
        "look_now": "Now playing",
        "look_next": "Coming up",
        "same_look": "Same design",
        "title_same": "Same program", "title_same_tip": "When the same program continues after the break. Phrases separated by |. Empty = announce nothing.",
        "tab_verse": "Verses",
        "verse_enable": "Show verses",
        "verse_builtin": "Built-in list",
        "verse_own": "Own list",
        "verse_own_ph": "One per line:   John 3:16 | For God so loved the world…\nThe reference is optional:   On 20 July 1969 Apollo 11 landed on the Moon.",
        "verse_copy": "Copy the built-in list to a new list", "verse_copy_name": "Verses",
        "verse_on_air": "On air", "verse_lists": "My lists", "verse_list_name_ph": "Name: On this day, Fun facts…",
        "verse_new": "New", "verse_dup": "Duplicate", "verse_delete": "Delete", "verse_unnamed": "List {n}",
        "verse_delete_ask": "Delete the list \"{name}\"? Everything written in it will be lost.",
        "verse_fired": "On air: {name}", "verse_hidden": "Verses off air",
        "verse_lists_page": "Lists", "verse_col_list": "List",
        "verse_mode_range": "From one time to another", "verse_mode_block": "While the program is on",
        "verse_sched_until": "Scheduled: {name} · until {time}", "verse_sched_block": "Scheduled: {name} · while the program lasts",
        "verse_sched_hint": "From one time to another: that list is shown from and until those times, on the checked days (none = every day; "
                            "22:00 to 02:00 crosses midnight). While the program is on: the whole block whose name contains the text (empty = any), "
                            "as reported by Playout or the vMix input on air. In its slot it is shown even if \"Show verses\" is off; outside it, "
                            "the usual. If two overlap, the one that started last wins. Not shown during breaks. On air now and Take off override it.",
        "verse_not_on_air": "List set, but Titles is not on air in vMix: press Show on air to see it.",
        "verse_interval": "Duration", "verse_interval_tip": "Seconds each verse stays on screen.", "verse_pause": "Pause", "verse_pause_tip": "Seconds with nothing on screen between one verse and the next. 0 = back to back.",
        "verse_width": "Width",
        "verse_show_ref": "Show the reference",
        "verse_shuffle": "Shuffle",
        "verse_count": "{name} · {count} in the list",
        "verse_none": "The chosen list is empty",
        "verse_hint": "The built-in list has 50 verses: Reina-Valera 1909 in Spanish, King James in English and Bíblia Livre in Portuguese. "
                      "In My lists you build your own, each one separate (another translation, on this day, fun facts…): each is edited on its own and "
                      "\"On air\" picks which one is shown. It uses the bar colours and font. Place it by dragging in Full frame.",
        "weather_search_ph": "Search city…", "weather_search": "Search",
        "weather_none": "No city selected", "weather_not_found": "City not found", "weather_wait": "Getting the weather…", "weather_fail": "Could not get the weather (Open-Meteo did not answer)",
        "weather_name": "Name on screen", "weather_units": "Units", "weather_lang": "Text language",
        "pos_bar": "In the bar, next to the clock", "pos_free": "Free (drag it in the preview)",
        "weather_animated": "Animated", "weather_animated_tip": "The icon moves (the sun spins, rain falls, the cloud sways) and the box eases in. Visible in vMix and in Open in browser; the preview in the app is static.",
        "weather_show_city": "Show city", "weather_show_cond": "Show condition", "full_frame": "Full frame",
        "weather_hint": "Data from Open-Meteo, straight from this PC. Refreshed together with the news.\n"
                        "In free position, turn on \"Full frame\" and drag it with the mouse in the preview.",
        "logo_margin": "Spacing", "logo_fps": "Frames per second", "logo_loop": "Loop",
        "logo_formats": "Image: PNG, JPG, SVG, BMP, TGA, TIFF.  Animated: GIF, WebP, APNG or WebM video (with transparency).\n"
                        "Sequence: a folder of numbered images (PNG, JPG, WebP, TGA, TIFF), up to {max} frames.",
        "logo_importing": "Importing logo…", "logo_ready": "Logo loaded: {name}",
        "kind_image": "Image", "kind_video": "Video", "kind_sequence": "Sequence of {count} frames",
        "pick_logo": "Pick logo (several images = sequence)", "pick_folder": "Pick the sequence folder", "logo_filter": "Logos",
        "api": "vMix API", "api_hint": "empty = the suite's", "input_name": "Input name", "overlay": "Overlay",
        "browser_input": "Web Browser input", "refresh_inputs": "Find", "load_in_input": "Load ticker into this input", "copy_url": "Copy URL",
        "open_browser": "Open in browser", "auto_add": "Add the input to vMix automatically",
        "howto": "If it is not created automatically: in vMix, Add Input → Web Browser → paste the URL → 1920x1080, pick it here and press \"Load ticker\".\n"
                 "Scheduled: in Schedule, Subtasks → \"News ticker\".",
        "show": "Show on air", "hide": "Hide", "refresh_now": "Refresh news", "save": "Save",
        "vmix_on": "vMix connected", "vmix_off": "vMix offline",
        "vmix_no_list": "List not used in Playout", "vmix_no_mixer": "No mixer of its own (set its vMix/Engine in Playout)",
        "list_out": "LIST:", "list_out_tip": "Each Playout list has its own Titles: logo, design, titles, verses, ads, zoom and schedules,\ngoing out on its vMix or OBS and following its program on air. Pick which one to see and edit; the others keep running.",
        "list_now": "Graphics now go out on {name}",
        "list_same_vmix": "{name} goes out on Output {out} of the same vMix as list 1: vMix overlays only show on Program",
        "status_ready": "Ready", "status_refreshing": "Fetching news…", "status_updated": "{count} headlines · updated {time}",
        "status_stale": "No internet: keeping {count} previous headlines", "status_empty": "No source answered and there are no saved headlines",
        "status_saved": "Settings saved", "status_shown": "Ticker on air on overlay {overlay}", "status_hidden": "Ticker hidden",
        "status_vmix_error": "vMix: {error}", "status_loaded": "Ticker loaded into the input", "status_created": "Input \"{name}\" created in vMix",
        "status_copied": "URL copied", "no_input": "Pick a Web Browser input from the list first.",
        "new_source": "New RSS source", "name": "Name", "url": "RSS URL or file", "browse": "File…", "pick_feed": "Pick a news file", "feed_filter": "News (*.txt *.xml *.rss)",
        "feed_hint": "It can also be a file on this PC: .txt with one headline per line, or .xml / .rss.\nIt is read again on every refresh, so just edit it and save.",
        "weather_manual": "Enter by hand (no internet)", "weather_temp": "Temperature", "weather_state": "Condition", "language": "Language", "cancel": "Cancel",
        "bad_url": "Enter a URL starting with http:// or https://, or pick a .txt, .xml or .rss file", "pick_color": "Pick color", "program": "PROGRAM",
        "tray_open": "Open", "tray_quit": "Quit", "tray_running": "TopoPro Titles keeps refreshing the news in the background.",
        "sample": ["Sample headline to see how the ticker looks", "Second sample headline", "Third sample headline"],
    },
    "pt": {
        "sources": "Fontes de notícias", "add": "Adicionar", "remove": "Remover", "own_messages": "Mensagens próprias",
        "own_hint": "Uma por linha. Saem antes das notícias.",
        "update": "Atualização", "every": "Atualizar a cada", "minutes": " min", "per_source": "Manchetes por fonte", "max_total": "Máximo na tela",
        "preview": "Pré-visualização", "preview_note": "Amostra fixa de exemplo", "tab_design": "Design", "tab_logo": "Logo", "tab_vmix": "vMix",
        "group_label": "RÓTULO", "group_bar": "BARRA", "group_text": "TEXTO", "group_clock": "RELÓGIO", "clock_pos_bar": "Na barra",
        "label": "Texto", "background": "Fundo", "color": "Cor", "source_fg": "Veículo e separador", "opacity": "Opacidade", "font": "Tipografia",
        "size": "Tamanho", "height": "Altura", "margin": "Margem inferior", "speed": "Velocidade", "separator": "Separador",
        "show_source": "Mostrar o veículo", "show_clock": "Mostrar relógio", "uppercase": "Tudo em maiúsculas",
        "logo_enable": "Mostrar logo", "logo_file": "Arquivo…", "logo_sequence": "Sequência (pasta)…", "logo_none": "Nenhum logo carregado",
        "logo_position": "Posição", "pos_bar_left": "Na barra, à esquerda", "pos_bar_right": "Na barra, à direita",
        "pos_above_left": "Acima da barra, à esquerda", "pos_above_right": "Acima da barra, à direita",
        "tab_weather": "Clima", "weather_enable": "Mostrar clima", "tab_title": "Títulos",
        "group_content": "CONTEÚDO",
        "group_timing": "EXIBIÇÃO",
        "group_look": "DESIGN",
        "title_enable": "Mostrar títulos",
        "title_now": "Programa no ar",
        "title_next": "Próximo programa",
        "title_phrases_ph": "Frases separadas por |",
        "title_custom": "Texto fixo",
        "title_custom_ph": "Vazio = nome do arquivo no ar",
        "title_max": "Tamanho máximo",
        "title_mode": "Aparece",
        "mode_auto": "Ao começar o programa",
        "mode_always": "Sempre visível",
        "title_delay": "Espera",
        "title_duration": "Duração",
        "title_repeat": "Repetir a cada",
        "title_after_break": "Também ao voltar do intervalo",
        "title_animation": "Animação",
        "anim_slide": "Deslizar",
        "anim_fade": "Fade",
        "anim_wipe": "Varredura",
        "anim_none": "Sem animação",
        "title_show_now": "Mostrar agora",
        "title_preset": "Estilo",
        "preset_classic": "Clássico (duas faixas)",
        "preset_stripe": "Caixa com faixa",
        "preset_minimal": "Minimalista (sem fundo)",
        "preset_inline": "Em uma linha",
        "title_name": "Nome",
        "title_phrase": "Frase",
        "title_accent": "Destaque",
        "title_sizes": "Tamanhos",
        "title_phrase_below": "Frase abaixo do nome",
        "title_hint": "O nome vem do programa que o Playout tem no ar; se o Playout não está emitindo, da entrada ativa do vMix. Cada frase da lista é usada uma por vez, em rodízio.\nPara posicionar, ative \"Quadro completo\" e arraste na pré-visualização. Em \"Caixa com faixa\" e \"Minimalista\" a frase usa a cor de fundo como cor do texto.",
        "title_sample": "Nome do programa",
        "title_on_air": "No ar: {name}",
        "title_then": "A seguir: {name}",
        "title_no_program": "Sem programa no ar (mostrando um exemplo)",
        "title_shown": "Título enviado ao ar",
        "group_now": "VOCÊ ESTÁ VENDO",
        "group_next": "A SEGUIR",
        "anchor_end": "Antes de terminar",
        "anchor_start": "Depois que começa",
        "title_seconds": "Segundos",
        "title_show_mode": "Modo",
        "keep_on_air": "Manter no ar: recolocar se o Playout desligar",
        "status_restored": "Ticker recolocado no ar",
        "title_upper_short": "Maiúsculas", "title_below_short": "Frase abaixo",
        "look_of": "Design de",
        "look_now": "Você está vendo",
        "look_next": "A seguir",
        "same_look": "Mesmo design",
        "title_same": "Mesmo programa", "title_same_tip": "Quando o mesmo programa continua depois do intervalo. Frases separadas por |. Vazio = não anunciar nada.",
        "tab_verse": "Versículos",
        "verse_enable": "Mostrar versículos",
        "verse_builtin": "Lista incluída",
        "verse_own": "Lista própria",
        "verse_own_ph": "Um por linha:   João 3:16 | Porque Deus amou ao mundo de tal maneira…\nA referência é opcional:   Em 7 de setembro de 1822 foi proclamada a Independência.",
        "verse_copy": "Copiar a incluída para uma lista nova", "verse_copy_name": "Versículos",
        "verse_on_air": "Vai ao ar", "verse_lists": "Minhas listas", "verse_list_name_ph": "Nome: Efemérides, Curiosidades…",
        "verse_new": "Nova", "verse_dup": "Duplicar", "verse_delete": "Apagar", "verse_unnamed": "Lista {n}",
        "verse_delete_ask": "Apagar a lista \"{name}\"? Tudo o que está escrito nela será perdido.",
        "verse_fired": "No ar: {name}", "verse_hidden": "Versículos fora do ar",
        "verse_lists_page": "Listas", "verse_col_list": "Lista",
        "verse_mode_range": "De um horário a outro", "verse_mode_block": "Enquanto o programa está no ar",
        "verse_sched_until": "Programado: {name} · até {time}", "verse_sched_block": "Programado: {name} · enquanto durar o programa",
        "verse_sched_hint": "De um horário a outro: essa lista aparece desde e até esses horários, nos dias marcados (nenhum = todos; de 22:00 a "
                            "02:00 passa da meia-noite). Enquanto o programa está no ar: o bloco inteiro cujo nome contém o texto (vazio = qualquer), "
                            "segundo o Playout ou a entrada no ar no vMix. No seu horário aparece mesmo com \"Mostrar versículos\" desligado; fora "
                            "dele, o de sempre. Se dois se sobrepõem, vale o que começou por último. Não aparece nos intervalos. No ar agora e "
                            "Tirar passam por cima.",
        "verse_not_on_air": "Lista pronta, mas o Titles não está no ar no vMix: toque em Mostrar no ar para vê-la.",
        "verse_interval": "Duração", "verse_interval_tip": "Segundos que cada versículo fica na tela.", "verse_pause": "Pausa", "verse_pause_tip": "Segundos sem nada na tela entre um versículo e o seguinte. 0 = um atrás do outro.",
        "verse_width": "Largura",
        "verse_show_ref": "Mostrar a referência",
        "verse_shuffle": "Aleatório",
        "verse_count": "{name} · {count} na lista",
        "verse_none": "A lista escolhida está vazia",
        "verse_hint": "A lista incluída traz 50 versículos: Reina-Valera 1909 em espanhol, King James em inglês e Bíblia Livre em português. "
                      "Em Minhas listas você monta as suas separadas (outra tradução, efemérides, curiosidades…): cada uma se edita sozinha e "
                      "em \"Vai ao ar\" você escolhe qual aparece. Usa as cores e a fonte da barra. Posicione arrastando em Quadro completo.",
        "weather_search_ph": "Buscar cidade…", "weather_search": "Buscar",
        "weather_none": "Nenhuma cidade escolhida", "weather_not_found": "Cidade não encontrada", "weather_wait": "Consultando o clima…", "weather_fail": "Não foi possível obter o clima (Open-Meteo não respondeu)",
        "weather_name": "Nome na tela", "weather_units": "Unidades", "weather_lang": "Idioma do texto",
        "pos_bar": "Na barra, ao lado do relógio", "pos_free": "Livre (arraste na pré-visualização)",
        "weather_animated": "Animado", "weather_animated_tip": "O ícone se move (o sol gira, a chuva cai, a nuvem balança) e a caixa entra suavemente. Aparece no vMix e em Abrir no navegador; a pré-visualização do app é fixa.",
        "weather_show_city": "Mostrar cidade", "weather_show_cond": "Mostrar condição", "full_frame": "Quadro completo",
        "weather_hint": "Dados do Open-Meteo, direto deste PC. Atualiza junto com as notícias.\n"
                        "Na posição livre, ative \"Quadro completo\" e arraste com o mouse na pré-visualização.",
        "logo_margin": "Espaçamento", "logo_fps": "Quadros por segundo", "logo_loop": "Repetir em loop",
        "logo_formats": "Imagem: PNG, JPG, SVG, BMP, TGA, TIFF.  Animado: GIF, WebP, APNG ou vídeo WebM (com transparência).\n"
                        "Sequência: uma pasta de imagens numeradas (PNG, JPG, WebP, TGA, TIFF), até {max} quadros.",
        "logo_importing": "Importando logo…", "logo_ready": "Logo carregado: {name}",
        "kind_image": "Imagem", "kind_video": "Vídeo", "kind_sequence": "Sequência de {count} quadros",
        "pick_logo": "Escolher logo (várias imagens = sequência)", "pick_folder": "Escolher a pasta da sequência", "logo_filter": "Logos",
        "api": "API do vMix", "api_hint": "vazio = a da suíte", "input_name": "Nome da entrada", "overlay": "Overlay",
        "browser_input": "Entrada Web Browser", "refresh_inputs": "Buscar", "load_in_input": "Carregar ticker nesta entrada", "copy_url": "Copiar URL",
        "open_browser": "Abrir no navegador", "auto_add": "Adicionar a entrada ao vMix automaticamente",
        "howto": "Se não for criada sozinha: no vMix, Add Input → Web Browser → cole a URL → 1920x1080, escolha aqui e toque em \"Carregar ticker\".\n"
                 "Programado: no Schedule, Subtarefas → \"Ticker de notícias\".",
        "show": "Mostrar no ar", "hide": "Ocultar", "refresh_now": "Atualizar notícias", "save": "Salvar",
        "vmix_on": "vMix conectado", "vmix_off": "vMix sem conexão",
        "vmix_no_list": "Lista não usada no Playout", "vmix_no_mixer": "Sem mixer próprio (configure seu vMix/Engine no Playout)",
        "list_out": "LISTA:", "list_out_tip": "Cada lista do Playout tem seu próprio Titles: logo, design, títulos, versículos, publicidade, zoom e programações,\nque saem pelo seu vMix ou OBS seguindo seu programa no ar. Escolha qual ver e editar; as outras continuam funcionando.",
        "list_now": "Os gráficos saem por {name}",
        "list_same_vmix": "{name} sai pela Saída {out} do mesmo vMix da lista 1: os overlays do vMix só aparecem no Programa",
        "status_ready": "Pronto", "status_refreshing": "Baixando notícias…", "status_updated": "{count} manchetes · atualizado {time}",
        "status_stale": "Sem internet: mantendo {count} manchetes anteriores", "status_empty": "Nenhuma fonte respondeu e não há manchetes salvas",
        "status_saved": "Configuração salva", "status_shown": "Ticker no ar no overlay {overlay}", "status_hidden": "Ticker oculto",
        "status_vmix_error": "vMix: {error}", "status_loaded": "Ticker carregado na entrada", "status_created": "Entrada \"{name}\" criada no vMix",
        "status_copied": "URL copiada", "no_input": "Escolha primeiro uma entrada Web Browser da lista.",
        "new_source": "Nova fonte RSS", "name": "Nome", "url": "URL do RSS ou arquivo", "browse": "Arquivo…", "pick_feed": "Escolher arquivo de notícias", "feed_filter": "Notícias (*.txt *.xml *.rss)",
        "feed_hint": "Também pode ser um arquivo deste PC: .txt com uma manchete por linha, ou .xml / .rss.\nÉ lido de novo a cada atualização, basta editar e salvar.",
        "weather_manual": "Informar manualmente (sem internet)", "weather_temp": "Temperatura", "weather_state": "Condição", "language": "Idioma", "cancel": "Cancelar",
        "bad_url": "Informe uma URL que comece com http:// ou https://, ou escolha um arquivo .txt, .xml ou .rss", "pick_color": "Escolher cor", "program": "PROGRAMA",
        "tray_open": "Abrir", "tray_quit": "Sair", "tray_running": "O TopoPro Titles continua atualizando as notícias em segundo plano.",
        "sample": ["Manchete de exemplo para ver como fica o ticker", "Segunda manchete de exemplo", "Terceira manchete de exemplo"],
    },
}
# Pestaña de títulos libres.
TRANSLATIONS["es"].update({
    "tab_free": "Títulos libres", "free_library": "Biblioteca", "free_schedule": "Programación",
    "free_new": "Nuevo", "free_dup": "Duplicar", "free_delete": "Borrar", "free_fire": "▶  Al aire ahora", "free_out": "■  Sacar",
    "free_new_name": "Título nuevo", "free_name": "Nombre en la lista", "free_line1": "Renglón 1", "free_line2": "Renglón 2",
    "free_line1_ph": "Texto principal", "free_line2_ph": "Texto secundario (opcional)",
    "free_duration": "Duración", "free_hold": "Fijo", "free_hold_tip": "0 = queda en pantalla hasta tocar Sacar o tirar otro título.",
    "free_colors": "Colores", "free_c_bg": "Fondo", "free_c_accent": "Destacado", "free_c_text": "Texto", "free_c_text2": "Texto sobre el destacado", "free_upper": "Mayúsculas",
    "free_text_group": "TEXTO", "free_look_group": "DISEÑO",
    "free_fired": "Título libre al aire: {name}", "free_hidden": "Título libre fuera del aire",
    "free_not_on_air": "Título enviado, pero Titles no está al aire en vMix: tocá Mostrar al aire para verlo.",
    "free_none": "Elegí o creá un título en la biblioteca.", "free_delete_ask": "¿Borrar \"{name}\"? También sale de la programación.",
    "free_sched_enable": "Usar la programación",
    "free_sched_hint": "Cada título sale a ese tiempo contado desde que empieza el bloque (cada tramo entre tandas) que informa Playout, o el input al aire en vMix. "
                       "Duración 0 = la del título. \"Sólo si contiene\" vacío = en todos los bloques.",
    "free_col_title": "Título", "free_col_at": "Desde el inicio", "free_col_duration": "Duración", "free_col_match": "Sólo si el programa contiene",
    "free_add_row": "Agregar", "free_remove_row": "Quitar", "free_block": "Bloque al aire: {name} · empezó {time}",
    "free_no_block": "Sin bloque al aire (Playout detenido y nada en vMix): la programación espera.",
    "free_preset_classic": "Clásico (dos franjas)", "free_preset_stripe": "Recuadro con franja", "free_preset_minimal": "Minimalista",
    "free_preset_inline": "En una línea", "free_preset_news": "Noticiero", "free_preset_pill": "Píldora",
    "free_preset_boxed": "Recuadro centrado", "free_preset_split": "Dos tonos", "free_preset_light": "Claro",
    "free_preset_tag": "Etiqueta", "free_preset_underline": "Subrayado", "free_preset_side": "Lateral derecho",
    "free_preset_rounded": "Redondeado", "free_preset_suite": "TopoPro Suite",
})
TRANSLATIONS["en"].update({
    "tab_free": "Free titles", "free_library": "Library", "free_schedule": "Schedule",
    "free_new": "New", "free_dup": "Duplicate", "free_delete": "Delete", "free_fire": "▶  On air now", "free_out": "■  Take off",
    "free_new_name": "New title", "free_name": "Name in the list", "free_line1": "Line 1", "free_line2": "Line 2",
    "free_line1_ph": "Main text", "free_line2_ph": "Secondary text (optional)",
    "free_duration": "Duration", "free_hold": "Hold", "free_hold_tip": "0 = stays on screen until you press Take off or fire another title.",
    "free_colors": "Colors", "free_c_bg": "Background", "free_c_accent": "Accent", "free_c_text": "Text", "free_c_text2": "Text on the accent", "free_upper": "Uppercase",
    "free_text_group": "TEXT", "free_look_group": "DESIGN",
    "free_fired": "Free title on air: {name}", "free_hidden": "Free title off air",
    "free_not_on_air": "Title sent, but Titles is not on air in vMix: press Show on air to see it.",
    "free_none": "Pick or create a title in the library.", "free_delete_ask": "Delete \"{name}\"? It is also removed from the schedule.",
    "free_sched_enable": "Use the schedule",
    "free_sched_hint": "Each title goes on air at that time counted from the start of the block (each part between breaks) reported by Playout, or the vMix input on air. "
                       "Duration 0 = the title's own. Empty \"Only if it contains\" = every block.",
    "free_col_title": "Title", "free_col_at": "From the start", "free_col_duration": "Duration", "free_col_match": "Only if the program contains",
    "free_add_row": "Add", "free_remove_row": "Remove", "free_block": "Block on air: {name} · started {time}",
    "free_no_block": "No block on air (Playout stopped and nothing in vMix): the schedule waits.",
    "free_preset_classic": "Classic (two bands)", "free_preset_stripe": "Box with stripe", "free_preset_minimal": "Minimal",
    "free_preset_inline": "Single line", "free_preset_news": "Newscast", "free_preset_pill": "Pill",
    "free_preset_boxed": "Centered box", "free_preset_split": "Two tones", "free_preset_light": "Light",
    "free_preset_tag": "Tag", "free_preset_underline": "Underline", "free_preset_side": "Right side",
    "free_preset_rounded": "Rounded", "free_preset_suite": "TopoPro Suite",
})
TRANSLATIONS["pt"].update({
    "tab_free": "Títulos livres", "free_library": "Biblioteca", "free_schedule": "Programação",
    "free_new": "Novo", "free_dup": "Duplicar", "free_delete": "Apagar", "free_fire": "▶  No ar agora", "free_out": "■  Tirar",
    "free_new_name": "Novo título", "free_name": "Nome na lista", "free_line1": "Linha 1", "free_line2": "Linha 2",
    "free_line1_ph": "Texto principal", "free_line2_ph": "Texto secundário (opcional)",
    "free_duration": "Duração", "free_hold": "Fixo", "free_hold_tip": "0 = fica na tela até tocar Tirar ou chamar outro título.",
    "free_colors": "Cores", "free_c_bg": "Fundo", "free_c_accent": "Destaque", "free_c_text": "Texto", "free_c_text2": "Texto sobre o destaque", "free_upper": "Maiúsculas",
    "free_text_group": "TEXTO", "free_look_group": "DESIGN",
    "free_fired": "Título livre no ar: {name}", "free_hidden": "Título livre fora do ar",
    "free_not_on_air": "Título enviado, mas o Titles não está no ar no vMix: toque em Mostrar no ar para vê-lo.",
    "free_none": "Escolha ou crie um título na biblioteca.", "free_delete_ask": "Apagar \"{name}\"? Também sai da programação.",
    "free_sched_enable": "Usar a programação",
    "free_sched_hint": "Cada título entra nesse tempo contado desde o início do bloco (cada trecho entre intervalos) informado pelo Playout, ou a entrada no ar no vMix. "
                       "Duração 0 = a do título. \"Só se contém\" vazio = em todos os blocos.",
    "free_col_title": "Título", "free_col_at": "Desde o início", "free_col_duration": "Duração", "free_col_match": "Só se o programa contém",
    "free_add_row": "Adicionar", "free_remove_row": "Remover", "free_block": "Bloco no ar: {name} · começou {time}",
    "free_no_block": "Nenhum bloco no ar (Playout parado e nada no vMix): a programação espera.",
    "free_preset_classic": "Clássico (duas faixas)", "free_preset_stripe": "Caixa com faixa", "free_preset_minimal": "Minimalista",
    "free_preset_inline": "Em uma linha", "free_preset_news": "Telejornal", "free_preset_pill": "Pílula",
    "free_preset_boxed": "Caixa centralizada", "free_preset_split": "Dois tons", "free_preset_light": "Claro",
    "free_preset_tag": "Etiqueta", "free_preset_underline": "Sublinhado", "free_preset_side": "Lateral direita",
    "free_preset_rounded": "Arredondado", "free_preset_suite": "TopoPro Suite",
})
# Pestaña de publicidad en L (la pone el motor de TopoPro; Titles decide cuándo).
TRANSLATIONS["es"].update({
    "tab_lbar": "Publicidad en L", "lbar_new_name": "Publicidad nueva", "lbar_group_spot": "PUBLICIDAD", "lbar_group_l": "LA L",
    "lbar_file": "Archivo", "lbar_pick": "Elegir…", "lbar_file_ph": "Imagen o video de la L (PNG, MOV con alfa, MP4…)",
    "lbar_pick_title": "Elegir la publicidad en L", "lbar_filter": "Imágenes y videos",
    "lbar_position": "Esquina de la L", "lbar_pos_br": "Abajo a la derecha", "lbar_pos_bl": "Abajo a la izquierda",
    "lbar_pos_tr": "Arriba a la derecha", "lbar_pos_tl": "Arriba a la izquierda",
    "lbar_size": "Tamaño del programa", "lbar_size_tip": "Cuánto se achica el programa mientras está la L (40 % a 95 %).",
    "lbar_ms": "Animación", "lbar_duration": "Duración", "lbar_program": "PROGRAMA", "lbar_ad": "PUBLICIDAD",
    "lbar_col_spot": "Publicidad", "lbar_col_mode": "Cuándo", "lbar_col_at": "Momento", "lbar_col_days": "Días",
    "lbar_col_duration": "Duración", "lbar_col_match": "Programa contiene",
    "lbar_mode_block": "En el bloque", "lbar_mode_clock": "Hora del día",
    "lbar_days": "LMXJVSD", "lbar_day_names": "lunes|martes|miércoles|jueves|viernes|sábado|domingo",
    "lbar_sched_hint": "En el bloque: a ese tiempo (mm:ss) desde que empieza cada bloque que informa Playout o el input al aire en vMix; "
                       "\"Programa contiene\" vacío = en todos. Hora del día: a esa hora (hh:mm:ss) los días marcados; ninguno marcado = todos. "
                       "Duración 0 = la de la publicidad. Durante una tanda la L no sale. La pone el motor de TopoPro (vMix no tiene L).",
    "lbar_on": "L al aire: {name}", "lbar_off": "L fuera del aire", "lbar_failed": "L: {error}",
    "lbar_none": "Elegí una publicidad con archivo en la biblioteca.", "lbar_missing": "No existe el archivo de la L: {path}",
    "lbar_delete_ask": "¿Borrar \"{name}\"? También sale de la programación.",
    "lbar_state_on": "L al aire: {name} · hasta {time}", "lbar_state_off": "Sin L al aire", "lbar_state_break": "Tanda al aire: la L espera",
})
TRANSLATIONS["en"].update({
    "tab_lbar": "L-bar ads", "lbar_new_name": "New ad", "lbar_group_spot": "AD", "lbar_group_l": "THE L",
    "lbar_file": "File", "lbar_pick": "Choose…", "lbar_file_ph": "Image or video for the L (PNG, MOV with alpha, MP4…)",
    "lbar_pick_title": "Choose the L-bar ad", "lbar_filter": "Images and videos",
    "lbar_position": "L corner", "lbar_pos_br": "Bottom right", "lbar_pos_bl": "Bottom left",
    "lbar_pos_tr": "Top right", "lbar_pos_tl": "Top left",
    "lbar_size": "Program size", "lbar_size_tip": "How much the program shrinks while the L is on (40 % to 95 %).",
    "lbar_ms": "Animation", "lbar_duration": "Duration", "lbar_program": "PROGRAM", "lbar_ad": "AD",
    "lbar_col_spot": "Ad", "lbar_col_mode": "When", "lbar_col_at": "Time", "lbar_col_days": "Days",
    "lbar_col_duration": "Duration", "lbar_col_match": "Program contains",
    "lbar_mode_block": "In the block", "lbar_mode_clock": "Time of day",
    "lbar_days": "MTWTFSS", "lbar_day_names": "Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday",
    "lbar_sched_hint": "In the block: at that time (mm:ss) from the start of each block reported by Playout or the vMix input on air; "
                       "empty \"Program contains\" = every block. Time of day: at that time (hh:mm:ss) on the marked days; none marked = every day. "
                       "Duration 0 = the ad's own. The L never goes on air during a break. The TopoPro engine plays it (vMix has no L).",
    "lbar_on": "L on air: {name}", "lbar_off": "L off air", "lbar_failed": "L: {error}",
    "lbar_none": "Pick an ad with a file in the library.", "lbar_missing": "The L file does not exist: {path}",
    "lbar_delete_ask": "Delete \"{name}\"? It is also removed from the schedule.",
    "lbar_state_on": "L on air: {name} · until {time}", "lbar_state_off": "No L on air", "lbar_state_break": "Break on air: the L waits",
})
TRANSLATIONS["pt"].update({
    "tab_lbar": "Publicidade em L", "lbar_new_name": "Nova publicidade", "lbar_group_spot": "PUBLICIDADE", "lbar_group_l": "O L",
    "lbar_file": "Arquivo", "lbar_pick": "Escolher…", "lbar_file_ph": "Imagem ou vídeo do L (PNG, MOV com alfa, MP4…)",
    "lbar_pick_title": "Escolher a publicidade em L", "lbar_filter": "Imagens e vídeos",
    "lbar_position": "Canto do L", "lbar_pos_br": "Embaixo à direita", "lbar_pos_bl": "Embaixo à esquerda",
    "lbar_pos_tr": "Em cima à direita", "lbar_pos_tl": "Em cima à esquerda",
    "lbar_size": "Tamanho do programa", "lbar_size_tip": "Quanto o programa diminui enquanto o L está no ar (40 % a 95 %).",
    "lbar_ms": "Animação", "lbar_duration": "Duração", "lbar_program": "PROGRAMA", "lbar_ad": "PUBLICIDADE",
    "lbar_col_spot": "Publicidade", "lbar_col_mode": "Quando", "lbar_col_at": "Momento", "lbar_col_days": "Dias",
    "lbar_col_duration": "Duração", "lbar_col_match": "Programa contém",
    "lbar_mode_block": "No bloco", "lbar_mode_clock": "Hora do dia",
    "lbar_days": "STQQSSD", "lbar_day_names": "segunda|terça|quarta|quinta|sexta|sábado|domingo",
    "lbar_sched_hint": "No bloco: nesse tempo (mm:ss) desde o início de cada bloco informado pelo Playout ou a entrada no ar no vMix; "
                       "\"Programa contém\" vazio = em todos. Hora do dia: nessa hora (hh:mm:ss) nos dias marcados; nenhum marcado = todos. "
                       "Duração 0 = a da publicidade. Durante um intervalo o L não entra. Quem o coloca é o motor do TopoPro (o vMix não tem L).",
    "lbar_on": "L no ar: {name}", "lbar_off": "L fora do ar", "lbar_failed": "L: {error}",
    "lbar_none": "Escolha uma publicidade com arquivo na biblioteca.", "lbar_missing": "O arquivo do L não existe: {path}",
    "lbar_delete_ask": "Apagar \"{name}\"? Também sai da programação.",
    "lbar_state_on": "L no ar: {name} · até {time}", "lbar_state_off": "Sem L no ar", "lbar_state_break": "Intervalo no ar: o L espera",
})
# Pestaña de publicidad con video (un cuadro de la página, por encima del programa y sin cortar el ticker).
TRANSLATIONS["es"].update({
    "tab_ads": "Publicidad", "ads_new_name": "Anuncio nuevo",
    "ads_group_content": "ANUNCIO", "ads_group_look": "DISEÑO", "ads_group_out": "SALIDA",
    "ads_file": "Video o imagen", "ads_pick": "Elegir…", "ads_no_file": "Sin archivo", "ads_pick_title": "Elegir el video del anuncio",
    "ads_filter": "Videos e imágenes", "ads_copying": "Copiando {name} (los videos se pasan a WebM, puede tardar)…", "ads_import_failed": "No se pudo copiar el archivo: {error}",
    "ads_layout": "Forma", "ads_layout_lower_left": "Zócalo: video a la izquierda", "ads_layout_lower_right": "Zócalo: video a la derecha",
    "ads_layout_box": "Cuadro: video arriba, texto abajo", "ads_layout_video": "Sólo el video",
    "ads_width": "Ancho del video", "ads_width_tip": "Agranda o achica el video; el alto sale solo.",
    "ads_duration": "Duración", "ads_duration_tip": "0 = lo que dura el clip (una pasada). Con más tiempo, el video hace loop.",
    "ads_audio": "Con sonido", "ads_volume": "Volumen", "ads_repeat": "Repetir", "ads_gap": "Intervalo sin aparecer",
    "ads_times": "Veces", "ads_times_tip": "Cuántas veces sale en total al repetir. 0 = hasta sacarla.",
    "ads_rotate": "Entra en la rotación",
    "ads_rotation": "Rotación automática", "ads_every": "Cada", "ads_order": "Orden",
    "ads_order_sequence": "En orden", "ads_order_random": "Al azar",
    "ads_sched_hint": "Rotación: cada tantos minutos sale el siguiente anuncio con \"Entra en la rotación\" tildado, en orden o al azar "
                      "(una vez cada uno). Programación: igual que la L (en el bloque a mm:ss, o a una hora del día los días marcados); "
                      "duración 0 = la del anuncio, y si el anuncio tiene \"Repetir\" vuelve a salir solo. Durante una tanda no sale "
                      "nada programado y la rotación espera; lo que se tira a mano sale igual. Se ve sólo con el ticker al aire.",
    "ads_fired": "Publicidad al aire: {name}", "ads_hidden": "Publicidad fuera del aire",
    "ads_none": "Elegí un anuncio con video o imagen.", "ads_delete_ask": "¿Borrar \"{name}\"? También sale de la programación.",
    "ads_state_last": "Última: {name} · {time}", "ads_state_next": "Próxima rotación {time}", "ads_state_off": "Sin publicidad",
    "ads_state_break": "Tanda al aire: la publicidad espera",
})
TRANSLATIONS["en"].update({
    "tab_ads": "Video ads", "ads_new_name": "New ad",
    "ads_group_content": "AD", "ads_group_look": "DESIGN", "ads_group_out": "PLAYOUT",
    "ads_file": "Video or image", "ads_pick": "Choose…", "ads_no_file": "No file", "ads_pick_title": "Choose the ad video",
    "ads_filter": "Videos and images", "ads_copying": "Copying {name} (videos are converted to WebM, it may take a while)…", "ads_import_failed": "The file could not be copied: {error}",
    "ads_layout": "Shape", "ads_layout_lower_left": "Lower third: video on the left", "ads_layout_lower_right": "Lower third: video on the right",
    "ads_layout_box": "Box: video on top, text below", "ads_layout_video": "Video only",
    "ads_width": "Video width", "ads_width_tip": "Makes the video bigger or smaller; the height follows.",
    "ads_duration": "Duration", "ads_duration_tip": "0 = the clip's length (one pass). With more time the video loops.",
    "ads_audio": "With sound", "ads_volume": "Volume", "ads_repeat": "Repeat", "ads_gap": "Time off screen",
    "ads_times": "Times", "ads_times_tip": "How many times it shows in total when repeating. 0 = until taken out.",
    "ads_rotate": "Part of the rotation",
    "ads_rotation": "Automatic rotation", "ads_every": "Every", "ads_order": "Order",
    "ads_order_sequence": "In order", "ads_order_random": "Random",
    "ads_sched_hint": "Rotation: every so many minutes the next ad with \"Part of the rotation\" ticked goes on, in order or at random "
                      "(once each). Schedule: like the L (in the block at mm:ss, or at a time of day on the marked days); duration 0 = "
                      "the ad's own, and an ad with \"Repeat\" comes back on its own. During a break nothing scheduled goes on and the "
                      "rotation waits; what you fire by hand goes on anyway. It only shows with the ticker on air.",
    "ads_fired": "Ad on air: {name}", "ads_hidden": "Ad off air",
    "ads_none": "Pick an ad with a video or image.", "ads_delete_ask": "Delete \"{name}\"? It is also removed from the schedule.",
    "ads_state_last": "Last: {name} · {time}", "ads_state_next": "Next rotation {time}", "ads_state_off": "No ads",
    "ads_state_break": "Break on air: ads wait",
})
TRANSLATIONS["pt"].update({
    "tab_ads": "Publicidade", "ads_new_name": "Novo anúncio",
    "ads_group_content": "ANÚNCIO", "ads_group_look": "DESIGN", "ads_group_out": "SAÍDA",
    "ads_file": "Vídeo ou imagem", "ads_pick": "Escolher…", "ads_no_file": "Sem arquivo", "ads_pick_title": "Escolher o vídeo do anúncio",
    "ads_filter": "Vídeos e imagens", "ads_copying": "Copiando {name} (vídeos são convertidos para WebM, pode demorar)…", "ads_import_failed": "Não foi possível copiar o arquivo: {error}",
    "ads_layout": "Forma", "ads_layout_lower_left": "Rodapé: vídeo à esquerda", "ads_layout_lower_right": "Rodapé: vídeo à direita",
    "ads_layout_box": "Quadro: vídeo em cima, texto embaixo", "ads_layout_video": "Só o vídeo",
    "ads_width": "Largura do vídeo", "ads_width_tip": "Aumenta ou diminui o vídeo; a altura acompanha.",
    "ads_duration": "Duração", "ads_duration_tip": "0 = o que dura o clipe (uma passada). Com mais tempo, o vídeo repete em loop.",
    "ads_audio": "Com som", "ads_volume": "Volume", "ads_repeat": "Repetir", "ads_gap": "Intervalo fora da tela",
    "ads_times": "Vezes", "ads_times_tip": "Quantas vezes entra no total ao repetir. 0 = até tirar.",
    "ads_rotate": "Entra na rotação",
    "ads_rotation": "Rotação automática", "ads_every": "A cada", "ads_order": "Ordem",
    "ads_order_sequence": "Em ordem", "ads_order_random": "Aleatória",
    "ads_sched_hint": "Rotação: a cada tantos minutos entra o próximo anúncio com \"Entra na rotação\" marcado, em ordem ou aleatório "
                      "(uma vez cada). Programação: igual ao L (no bloco em mm:ss, ou numa hora do dia nos dias marcados); duração 0 = "
                      "a do anúncio, e se o anúncio tem \"Repetir\" volta sozinho. Durante um intervalo nada programado entra e a rotação "
                      "espera; o que se lança à mão entra mesmo assim. Só aparece com o ticker no ar.",
    "ads_fired": "Publicidade no ar: {name}", "ads_hidden": "Publicidade fora do ar",
    "ads_none": "Escolha um anúncio com vídeo ou imagem.", "ads_delete_ask": "Apagar \"{name}\"? Também sai da programação.",
    "ads_state_last": "Última: {name} · {time}", "ads_state_next": "Próxima rotação {time}", "ads_state_off": "Sem publicidade",
    "ads_state_break": "Intervalo no ar: a publicidade espera",
})
# Varios a la vez: más ciudades (clima y hora) y títulos libres / publicidad que no se pisan.
TRANSLATIONS["es"].update({
    "weather_main": "Clima actual", "cities_page": "Más ciudades (clima y hora)",
    "wxb_ticker": "Pasar el pronóstico en el ticker", "wxb_ticker_label": "Rótulo en el ticker",
    "cities_rotate": "Un solo recuadro que va cambiando", "cities_every": "Cada",
    "clock_rotate": "Hora de las ciudades",
    "clock_rotate_tip": "El reloj va cambiando cada tantos segundos: la hora de acá y la de cada lugar de OTRAS HORAS (abajo), "
                        "con su nombre al lado. Si esa lista está vacía, usa las ciudades con \"Hora\" tildada en Clima → Más ciudades.",
    "group_zones": "OTRAS HORAS", "zones_search_ph": "Ciudad o país (Madrid, Tokio, México…)", "zones_none": "Sin otras horas",
    "zones_tip": "Las horas por las que pasa el reloj. Sólo la hora: no hace falta el clima.", "zones_found": "Elegí el lugar y tocá Agregar",
    "cities_rotate_tip": "En vez de un recuadro por ciudad, uno solo en X / Y que pasa de una ciudad a la otra (clima y hora) cada tantos segundos.",
    "cities_group": "MÁS CIUDADES  ·  CLIMA Y HORA", "cities_search_ph": "Buscar una ciudad para agregar…", "cities_add": "Agregar",
    "cities_remove": "Quitar", "cities_col_name": "Nombre en pantalla", "cities_col_weather": "Clima", "cities_col_time": "Hora",
    "cities_full": "Ya hay {n} ciudades: quitá una para agregar otra.", "cities_added": "Ciudad agregada: {name}",
    "cities_hint": "Cada ciudad sale en su propio recuadro libre (arrastralo en el cuadro completo o cambiá X / Y), con su clima, "
                   "su hora local o las dos. Usan el tamaño, la opacidad, la unidad y el idioma del clima de arriba, "
                   "y salen aunque el clima principal esté apagado. Con \"Un solo recuadro que va cambiando\" van todas en el mismo lugar, una tras otra.",
    "free_out_one": "■  Sacar este", "free_out_all": "■  Sacar todos",
    "free_hold_tip": "0 = queda en pantalla hasta sacarlo. Tirar otro título no lo saca: pueden estar varios a la vez.",
    "free_hidden_one": "Título libre fuera del aire: {name}", "ads_hidden_one": "Publicidad fuera del aire: {name}",
    "free_fire_all": "▶  Todos al aire", "free_fired_all": "{n} al aire a la vez", "ads_fired_all": "{n} publicidades al aire a la vez",
    "zoom_overlays_auto": "Automático",
    "zoom_overlays_auto_tip": "Usa los dos overlays justo arriba del de Titles (pestaña vMix). Tienen que estar arriba: si no, el fondo "
                              "del zoom los tapa y sólo se ve el fondo.",
    "zoom_overlays_below": "Estos overlays están debajo del de Titles ({n}): el fondo del zoom los va a tapar. "
                           "Usá números mayores que {n} o tildá Automático.",
})
TRANSLATIONS["en"].update({
    "weather_main": "Current weather", "cities_page": "More cities (weather and time)",
    "wxb_ticker": "Run the forecast in the ticker", "wxb_ticker_label": "Label in the ticker",
    "cities_rotate": "One box that keeps changing", "cities_every": "Every",
    "clock_rotate": "Cities' time",
    "clock_rotate_tip": "The clock changes every few seconds: the time here and the time of each place in OTHER TIMES (below), "
                        "with its name next to it. If that list is empty, it uses the cities with \"Time\" ticked in Weather → More cities.",
    "group_zones": "OTHER TIMES", "zones_search_ph": "City or country (Madrid, Tokyo, Mexico…)", "zones_none": "No other times",
    "zones_tip": "The times the clock goes through. Time only: no weather needed.", "zones_found": "Pick the place and press Add",
    "cities_rotate_tip": "Instead of one box per city, a single box at X / Y that moves from one city to the next (weather and time) every few seconds.",
    "cities_group": "MORE CITIES  ·  WEATHER AND TIME", "cities_search_ph": "Search a city to add…", "cities_add": "Add",
    "cities_remove": "Remove", "cities_col_name": "Name on screen", "cities_col_weather": "Weather", "cities_col_time": "Time",
    "cities_full": "There are already {n} cities: remove one to add another.", "cities_added": "City added: {name}",
    "cities_hint": "Each city gets its own free box (drag it in the full frame or change X / Y), with its weather, its local time "
                   "or both. They use the size, opacity, unit and language of the weather above, and show even with the main weather off. With \"One box that keeps changing\" they all share one place, one after another.",
    "free_out_one": "■  Take this off", "free_out_all": "■  Take all off",
    "free_hold_tip": "0 = stays on screen until taken off. Firing another title does not remove it: several can be on air at once.",
    "free_hidden_one": "Free title off air: {name}", "ads_hidden_one": "Ad off air: {name}",
    "free_fire_all": "▶  All on air", "free_fired_all": "{n} on air at once", "ads_fired_all": "{n} ads on air at once",
    "zoom_overlays_auto": "Automatic",
    "zoom_overlays_auto_tip": "Uses the two overlays right above the Titles one (vMix tab). They must be above it: otherwise the zoom "
                              "background covers them and only the background shows.",
    "zoom_overlays_below": "These overlays are below the Titles one ({n}): the zoom background will cover them. "
                           "Use numbers higher than {n} or tick Automatic.",
})
TRANSLATIONS["pt"].update({
    "weather_main": "Clima atual", "cities_page": "Mais cidades (clima e hora)",
    "wxb_ticker": "Passar a previsão no ticker", "wxb_ticker_label": "Rótulo no ticker",
    "cities_rotate": "Um só quadro que vai mudando", "cities_every": "A cada",
    "clock_rotate": "Hora das cidades",
    "clock_rotate_tip": "O relógio vai mudando a cada tantos segundos: a hora daqui e a de cada lugar de OUTRAS HORAS (abaixo), "
                        "com o nome ao lado. Se essa lista estiver vazia, usa as cidades com \"Hora\" marcada em Clima → Mais cidades.",
    "group_zones": "OUTRAS HORAS", "zones_search_ph": "Cidade ou país (Madri, Tóquio, México…)", "zones_none": "Sem outras horas",
    "zones_tip": "As horas pelas quais o relógio passa. Só a hora: não precisa do clima.", "zones_found": "Escolha o lugar e toque em Adicionar",
    "cities_rotate_tip": "Em vez de um quadro por cidade, um só em X / Y que passa de uma cidade para a outra (clima e hora) a cada tantos segundos.",
    "cities_group": "MAIS CIDADES  ·  CLIMA E HORA", "cities_search_ph": "Buscar uma cidade para adicionar…", "cities_add": "Adicionar",
    "cities_remove": "Remover", "cities_col_name": "Nome na tela", "cities_col_weather": "Clima", "cities_col_time": "Hora",
    "cities_full": "Já há {n} cidades: remova uma para adicionar outra.", "cities_added": "Cidade adicionada: {name}",
    "cities_hint": "Cada cidade sai no seu próprio quadro livre (arraste no quadro completo ou mude X / Y), com o clima, a hora "
                   "local ou os dois. Usam o tamanho, a opacidade, a unidade e o idioma do clima acima, e aparecem mesmo com o clima principal desligado. Com \"Um só quadro que vai mudando\" ficam todas no mesmo lugar, uma depois da outra.",
    "free_out_one": "■  Tirar este", "free_out_all": "■  Tirar todos",
    "free_hold_tip": "0 = fica na tela até ser tirado. Lançar outro título não o tira: vários podem estar no ar ao mesmo tempo.",
    "free_hidden_one": "Título livre fora do ar: {name}", "ads_hidden_one": "Publicidade fora do ar: {name}",
    "free_fire_all": "▶  Todos no ar", "free_fired_all": "{n} no ar ao mesmo tempo", "ads_fired_all": "{n} publicidades no ar ao mesmo tempo",
    "zoom_overlays_auto": "Automático",
    "zoom_overlays_auto_tip": "Usa os dois overlays logo acima do de Titles (aba vMix). Precisam ficar acima: senão o fundo do zoom "
                              "os cobre e só aparece o fundo.",
    "zoom_overlays_below": "Estes overlays estão abaixo do de Titles ({n}): o fundo do zoom vai cobri-los. "
                           "Use números maiores que {n} ou marque Automático.",
})
# Pestaña de zoom: fondo propio, contenido al costado y el programa achicado.
TRANSLATIONS["es"].update({
    "tab_zoom": "Zoom", "zoom_design": "Diseño", "zoom_add_files": "Imágenes / video…", "zoom_add_text": "Texto",
    "zoom_new_text": "Texto nuevo", "zoom_pick_title": "Elegir una imagen, varias (secuencia) o un video", "zoom_filter": "Imágenes y videos",
    "zoom_kind_image": "Imagen", "zoom_kind_sequence": "Secuencia de {n} imágenes", "zoom_kind_video": "Video", "zoom_kind_text": "Texto",
    "zoom_group_content": "CONTENIDO", "zoom_group_boxes": "RECUADROS", "zoom_group_look": "FONDO Y TEXTO",
    "zoom_source": "Archivo", "zoom_replace": "Cambiar…", "zoom_ref": "Cita", "zoom_ref_ph": "Génesis 1:1 (RVR)", "zoom_text": "Texto",
    "zoom_verse_pick": "Tomar de los versículos…", "zoom_audio": "Con sonido", "zoom_loop": "Repetir",
    "zoom_duration": "Duración programada", "zoom_background": "Fondo", "zoom_bg_pick": "Elegir…", "zoom_bg_remove": "Quitar",
    "zoom_bg_none": "Sin fondo", "zoom_bg_title": "Elegir el fondo (imagen de 1920x1080 o video)",
    "zoom_box_content": "Contenido (x, y, ancho, alto)", "zoom_box_program": "Cámara (x, y, ancho, alto)",
    "zoom_fit": "La cámara", "zoom_fit_fill": "Llena el recuadro (recorta)", "zoom_fit_fit": "Entera",
    "zoom_ms": "Animación", "zoom_radius": "Esquinas", "zoom_hide": "Ocultar ticker, logo y clima de Titles",
    "zoom_font": "Letra", "zoom_text_size": "Tamaño del texto", "zoom_colors": "Texto / cita / recuadro", "zoom_box_opacity": "Fondo del recuadro",
    "zoom_counter": "{i} / {n}", "zoom_on": "Zoom al aire: {name}", "zoom_off": "Zoom fuera del aire", "zoom_failed": "Zoom: {error}",
    "zoom_none": "Elegí un contenido de la biblioteca.", "zoom_copying": "Copiando {name}…", "zoom_import_failed": "No se pudo cargar: {error}",
    "zoom_delete_ask": "¿Borrar \"{name}\"? También sale de la programación.",
    "zoom_state_on": "Al aire: {name}", "zoom_state_off": "Sin zoom", "zoom_state_break": "Tanda al aire: el zoom programado espera",
    "zoom_no_input": "Zoom al aire, pero no hay un input al aire para achicar.",
    "zoom_keys_hint": "Con el zoom al aire, las flechas ← → del teclado pasan las imágenes (si no estás escribiendo en un campo).",
    "zoom_sched_hint": "Igual que la L: en el bloque a ese tiempo (mm:ss) desde que empieza, o a una hora del día los días marcados. "
                       "Duración 0 = la del contenido. Durante una tanda el zoom programado no sale. "
                       "Funciona con vMix, TopoPro Engine y OBS: Titles achica el input al aire hasta el recuadro de la cámara.",
    "zoom_preview_content": "CONTENIDO", "zoom_preview_program": "CÁMARA",
    "zoom_add_input": "Input", "zoom_kind_input": "Input del mezclador", "zoom_input": "Input",
    "zoom_input_ph": "Nombre del input (otra cámara, la PC de las diapositivas…)",
    "zoom_group_handoff": "EMPALME AL TERMINAR UN CAPÍTULO", "zoom_handoff": "Empalme con zoom",
    "zoom_handoff_seconds": "Duración del empalme", "zoom_overlays": "Overlays (contenido / cámara)",
    "zoom_handoff_hint": "Cuando termina un archivo y sigue cualquier cosa que no sea una tanda, Playout cambia antes: el que termina "
                         "se achica al recuadro de la cámara y lo que sigue entra en el de contenido; el sonido cruza en ese tiempo. "
                         "Los overlays tienen que estar por encima del de Titles.",
    "zoom_handoff_on": "Empalme: {name} termina en su recuadro", "zoom_handoff_done": "Empalme terminado",
    "zoom_handoff_missing": "Empalme: no se encontró en el mezclador lo que sigue ({name})",
})
TRANSLATIONS["en"].update({
    "tab_zoom": "Zoom", "zoom_design": "Design", "zoom_add_files": "Images / video…", "zoom_add_text": "Text",
    "zoom_new_text": "New text", "zoom_pick_title": "Choose one image, several (sequence) or a video", "zoom_filter": "Images and videos",
    "zoom_kind_image": "Image", "zoom_kind_sequence": "Sequence of {n} images", "zoom_kind_video": "Video", "zoom_kind_text": "Text",
    "zoom_group_content": "CONTENT", "zoom_group_boxes": "BOXES", "zoom_group_look": "BACKGROUND AND TEXT",
    "zoom_source": "File", "zoom_replace": "Change…", "zoom_ref": "Reference", "zoom_ref_ph": "Genesis 1:1 (KJV)", "zoom_text": "Text",
    "zoom_verse_pick": "Take from the verses…", "zoom_audio": "With sound", "zoom_loop": "Loop",
    "zoom_duration": "Scheduled duration", "zoom_background": "Background", "zoom_bg_pick": "Choose…", "zoom_bg_remove": "Remove",
    "zoom_bg_none": "No background", "zoom_bg_title": "Choose the background (1920x1080 image or video)",
    "zoom_box_content": "Content (x, y, width, height)", "zoom_box_program": "Camera (x, y, width, height)",
    "zoom_fit": "The camera", "zoom_fit_fill": "Fills the box (cropped)", "zoom_fit_fit": "Whole",
    "zoom_ms": "Animation", "zoom_radius": "Corners", "zoom_hide": "Hide the Titles ticker, logo and weather",
    "zoom_font": "Font", "zoom_text_size": "Text size", "zoom_colors": "Text / reference / box", "zoom_box_opacity": "Box background",
    "zoom_counter": "{i} / {n}", "zoom_on": "Zoom on air: {name}", "zoom_off": "Zoom off air", "zoom_failed": "Zoom: {error}",
    "zoom_none": "Pick content from the library.", "zoom_copying": "Copying {name}…", "zoom_import_failed": "Could not load it: {error}",
    "zoom_delete_ask": "Delete \"{name}\"? It is also removed from the schedule.",
    "zoom_state_on": "On air: {name}", "zoom_state_off": "No zoom", "zoom_state_break": "Break on air: the scheduled zoom waits",
    "zoom_no_input": "Zoom on air, but there is no input on air to shrink.",
    "zoom_keys_hint": "With the zoom on air, the ← → arrow keys change the image (unless you are typing in a field).",
    "zoom_sched_hint": "Like the L: in the block at that time (mm:ss) from its start, or at a time of day on the marked days. "
                       "Duration 0 = the content's own. The scheduled zoom never goes on air during a break. "
                       "Works with vMix, TopoPro Engine and OBS: Titles shrinks the input on air to the camera box.",
    "zoom_preview_content": "CONTENT", "zoom_preview_program": "CAMERA",
    "zoom_add_input": "Input", "zoom_kind_input": "Mixer input", "zoom_input": "Input",
    "zoom_input_ph": "Input name (another camera, the slides computer…)",
    "zoom_group_handoff": "HANDOFF WHEN AN EPISODE ENDS", "zoom_handoff": "Zoom handoff",
    "zoom_handoff_seconds": "Handoff length", "zoom_overlays": "Overlays (content / camera)",
    "zoom_handoff_hint": "When a file ends and anything but a break follows, Playout changes earlier: the ending one shrinks into "
                         "the camera box and what follows enters the content box; the sound crosses over in that time. "
                         "The overlays must be above the Titles one.",
    "zoom_handoff_on": "Handoff: {name} ends in its box", "zoom_handoff_done": "Handoff finished",
    "zoom_handoff_missing": "Handoff: what follows was not found in the mixer ({name})",
})
TRANSLATIONS["pt"].update({
    "tab_zoom": "Zoom", "zoom_design": "Design", "zoom_add_files": "Imagens / vídeo…", "zoom_add_text": "Texto",
    "zoom_new_text": "Novo texto", "zoom_pick_title": "Escolher uma imagem, várias (sequência) ou um vídeo", "zoom_filter": "Imagens e vídeos",
    "zoom_kind_image": "Imagem", "zoom_kind_sequence": "Sequência de {n} imagens", "zoom_kind_video": "Vídeo", "zoom_kind_text": "Texto",
    "zoom_group_content": "CONTEÚDO", "zoom_group_boxes": "QUADROS", "zoom_group_look": "FUNDO E TEXTO",
    "zoom_source": "Arquivo", "zoom_replace": "Trocar…", "zoom_ref": "Citação", "zoom_ref_ph": "Gênesis 1:1", "zoom_text": "Texto",
    "zoom_verse_pick": "Pegar dos versículos…", "zoom_audio": "Com som", "zoom_loop": "Repetir",
    "zoom_duration": "Duração programada", "zoom_background": "Fundo", "zoom_bg_pick": "Escolher…", "zoom_bg_remove": "Tirar",
    "zoom_bg_none": "Sem fundo", "zoom_bg_title": "Escolher o fundo (imagem de 1920x1080 ou vídeo)",
    "zoom_box_content": "Conteúdo (x, y, largura, altura)", "zoom_box_program": "Câmera (x, y, largura, altura)",
    "zoom_fit": "A câmera", "zoom_fit_fill": "Preenche o quadro (corta)", "zoom_fit_fit": "Inteira",
    "zoom_ms": "Animação", "zoom_radius": "Cantos", "zoom_hide": "Ocultar ticker, logo e clima do Titles",
    "zoom_font": "Fonte", "zoom_text_size": "Tamanho do texto", "zoom_colors": "Texto / citação / quadro", "zoom_box_opacity": "Fundo do quadro",
    "zoom_counter": "{i} / {n}", "zoom_on": "Zoom no ar: {name}", "zoom_off": "Zoom fora do ar", "zoom_failed": "Zoom: {error}",
    "zoom_none": "Escolha um conteúdo da biblioteca.", "zoom_copying": "Copiando {name}…", "zoom_import_failed": "Não foi possível carregar: {error}",
    "zoom_delete_ask": "Apagar \"{name}\"? Também sai da programação.",
    "zoom_state_on": "No ar: {name}", "zoom_state_off": "Sem zoom", "zoom_state_break": "Intervalo no ar: o zoom programado espera",
    "zoom_no_input": "Zoom no ar, mas não há uma entrada no ar para reduzir.",
    "zoom_keys_hint": "Com o zoom no ar, as setas ← → do teclado passam as imagens (se você não estiver digitando num campo).",
    "zoom_sched_hint": "Como a L: no bloco nesse tempo (mm:ss) desde o início, ou num horário nos dias marcados. "
                       "Duração 0 = a do conteúdo. Durante um intervalo o zoom programado não entra. "
                       "Funciona com vMix, TopoPro Engine e OBS: o Titles reduz a entrada no ar até o quadro da câmera.",
    "zoom_preview_content": "CONTEÚDO", "zoom_preview_program": "CÂMERA",
    "zoom_add_input": "Entrada", "zoom_kind_input": "Entrada do mixer", "zoom_input": "Entrada",
    "zoom_input_ph": "Nome da entrada (outra câmera, o PC dos slides…)",
    "zoom_group_handoff": "TRANSIÇÃO AO TERMINAR UM CAPÍTULO", "zoom_handoff": "Transição com zoom",
    "zoom_handoff_seconds": "Duração da transição", "zoom_overlays": "Overlays (conteúdo / câmera)",
    "zoom_handoff_hint": "Quando um arquivo termina e vem qualquer coisa que não seja um intervalo, o Playout troca antes: o que termina "
                         "vai para o quadro da câmera e o que vem entra no de conteúdo; o som cruza nesse tempo. "
                         "Os overlays precisam estar acima do Titles.",
    "zoom_handoff_on": "Transição: {name} termina no seu quadro", "zoom_handoff_done": "Transição terminada",
    "zoom_handoff_missing": "Transição: o que vem não foi encontrado no mixer ({name})",
})
# Pestaña de la placa de pronóstico.
TRANSLATIONS["es"].update({
    "tab_wxboard": "Pronóstico", "wxb_page_board": "Placa", "wxb_page_design": "Diseño",
    "wxb_enable": "Usar la placa de pronóstico", "wxb_group_cities": "CIUDADES", "wxb_group_board": "PLACA",
    "wxb_group_look": "DISEÑO", "wxb_group_bg": "FONDO",
    "wxb_search_ph": "Buscar ciudad…", "wxb_add": "Agregar", "wxb_remove": "Quitar", "wxb_up": "▲", "wxb_down": "▼",
    "wxb_photo": "Foto…", "wxb_no_photo": "Sin foto", "wxb_photo_title": "Elegir la foto de la ciudad",
    "wxb_cities_hint": "Se ven de a 6; con más, la placa pasa a las siguientes 6 con una transición. Doble clic en una para cambiarle el nombre.",
    "wxb_cities_full": "Como mucho {n} ciudades", "wxb_added": "Agregada: {name}", "wxb_no_cities": "Agregá al menos una ciudad",
    "wxb_day": "Día", "wxb_today": "Hoy ({day})", "wxb_tomorrow": "Mañana ({day})",
    "wxb_refresh": "Leer el pronóstico cada", "wxb_refresh_now": "Leer ahora", "wxb_reading": "Leyendo el pronóstico…",
    "wxb_read": "{n} ciudades · leído a las {time}", "wxb_read_none": "Todavía sin leer",
    "wxb_read_fail": "No se pudo leer el pronóstico ({error}): queda la lectura anterior",
    "wxb_title": "Título", "wxb_title_ph": "Vacío = el día ({title})", "wxb_sizes": "Tamaño del título",
    "wxb_font": "Letra", "wxb_colors": "Colores", "wxb_color_names": "Título (fondo)|Título (letra)|Tarjeta|Texto|Máxima|Mínima",
    "wxb_card_opacity": "Opacidad de las tarjetas", "wxb_box": "Lugar (x, y, ancho, alto)",
    "wxb_show_condition": "Estado del cielo", "wxb_show_humidity": "Humedad", "wxb_show_wind": "Viento",
    "wxb_page_seconds": "Cada página", "wxb_page_tip": "Con más de 6 ciudades: segundos que queda cada grupo de 6 antes de pasar al siguiente.",
    "wxb_hide": "Ocultar ticker, logo y clima",
    "wxb_bg": "Fondo", "wxb_bg_pick": "Elegir…", "wxb_bg_remove": "Quitar", "wxb_bg_none": "Sin fondo",
    "wxb_bg_title": "Elegir el fondo (imagen de 1920x1080 o video)", "wxb_media_filter": "Imágenes y videos",
    "wxb_bg_copying": "Copiando {name}…", "wxb_import_failed": "No se pudo cargar: {error}",
    "wxb_audio": "Con sonido", "wxb_volume": "Volumen",
    "wxb_show_seconds": "Durante", "wxb_show_permanent": "Hasta sacarla", "wxb_show_tip": "Cómo queda al aire con «Al aire ahora».",
    "wxb_state_on": "Al aire", "wxb_state_until": "Al aire hasta las {time}",
    "wxb_state_off": "Placa fuera del aire", "wxb_state_break": "Tanda al aire: la placa programada espera",
    "wxb_on": "Placa de pronóstico al aire", "wxb_off": "Placa de pronóstico fuera del aire",
    "wxb_disabled": "Activá «Usar la placa de pronóstico» en la pestaña Pronóstico",
    "wxb_mode_range": "De una hora a otra",
    "wxb_col_mode": "Cuándo", "wxb_col_at": "Desde", "wxb_col_until": "Hasta", "wxb_col_duration": "Duración",
    "wxb_col_days": "Días", "wxb_col_match": "Programa contiene",
    "wxb_sched_hint": "En el bloque: a ese tiempo (mm:ss) desde que empieza, si el programa contiene el texto. Hora del día: a esa hora "
                      "los días marcados (ninguno = todos). En los dos, duración 0 = los segundos de «Durante». De una hora a otra: "
                      "queda al aire desde «Desde» hasta «Hasta» (puede pasar la medianoche). Durante una tanda la placa programada no "
                      "sale; la que se pone a mano, sí.",
    "wxb_hint": "Sale en la misma página de Titles (el input Web Browser), así que Titles tiene que estar al aire. El pronóstico es "
                "de Open-Meteo (gratis, sin clave) y usa la unidad y el idioma de la pestaña Clima.",
    "wxb_preview_page": "Página {i} de {n} · clic para ver la siguiente",
})
TRANSLATIONS["en"].update({
    "tab_wxboard": "Forecast", "wxb_page_board": "Board", "wxb_page_design": "Design",
    "wxb_enable": "Use the forecast board", "wxb_group_cities": "CITIES", "wxb_group_board": "BOARD",
    "wxb_group_look": "DESIGN", "wxb_group_bg": "BACKGROUND",
    "wxb_search_ph": "Search city…", "wxb_add": "Add", "wxb_remove": "Remove", "wxb_up": "▲", "wxb_down": "▼",
    "wxb_photo": "Photo…", "wxb_no_photo": "No photo", "wxb_photo_title": "Choose the city photo",
    "wxb_cities_hint": "Shown 6 at a time; with more, the board moves on to the next 6 with a transition. Double click one to rename it.",
    "wxb_cities_full": "At most {n} cities", "wxb_added": "Added: {name}", "wxb_no_cities": "Add at least one city",
    "wxb_day": "Day", "wxb_today": "Today ({day})", "wxb_tomorrow": "Tomorrow ({day})",
    "wxb_refresh": "Read the forecast every", "wxb_refresh_now": "Read now", "wxb_reading": "Reading the forecast…",
    "wxb_read": "{n} cities · read at {time}", "wxb_read_none": "Not read yet",
    "wxb_read_fail": "Could not read the forecast ({error}): the previous reading stays",
    "wxb_title": "Title", "wxb_title_ph": "Empty = the day ({title})", "wxb_sizes": "Title size",
    "wxb_font": "Font", "wxb_colors": "Colors", "wxb_color_names": "Title (background)|Title (text)|Card|Text|High|Low",
    "wxb_card_opacity": "Card opacity", "wxb_box": "Place (x, y, width, height)",
    "wxb_show_condition": "Sky", "wxb_show_humidity": "Humidity", "wxb_show_wind": "Wind",
    "wxb_page_seconds": "Each page", "wxb_page_tip": "With more than 6 cities: seconds each group of 6 stays before the next one.",
    "wxb_hide": "Hide ticker, logo and weather",
    "wxb_bg": "Background", "wxb_bg_pick": "Choose…", "wxb_bg_remove": "Remove", "wxb_bg_none": "No background",
    "wxb_bg_title": "Choose the background (1920x1080 image or video)", "wxb_media_filter": "Images and videos",
    "wxb_bg_copying": "Copying {name}…", "wxb_import_failed": "Could not load it: {error}",
    "wxb_audio": "With sound", "wxb_volume": "Volume",
    "wxb_show_seconds": "For", "wxb_show_permanent": "Until taken off", "wxb_show_tip": "How it stays on air with \"On air now\".",
    "wxb_state_on": "On air", "wxb_state_until": "On air until {time}",
    "wxb_state_off": "Board off air", "wxb_state_break": "Break on air: the scheduled board waits",
    "wxb_on": "Forecast board on air", "wxb_off": "Forecast board off air",
    "wxb_disabled": "Turn on \"Use the forecast board\" in the Forecast tab",
    "wxb_mode_range": "From one time to another",
    "wxb_col_mode": "When", "wxb_col_at": "From", "wxb_col_until": "Until", "wxb_col_duration": "Duration",
    "wxb_col_days": "Days", "wxb_col_match": "Program contains",
    "wxb_sched_hint": "In the block: at that time (mm:ss) from its start, if the program contains the text. Time of day: at that time "
                      "on the marked days (none = every day). In both, duration 0 = the seconds of \"For\". From one time to another: "
                      "on air from \"From\" until \"Until\" (it can cross midnight). The scheduled board never goes on air during a "
                      "break; the one put on air by hand does.",
    "wxb_hint": "It is shown in the same Titles page (the Web Browser input), so Titles must be on air. The forecast comes from "
                "Open-Meteo (free, no key) and uses the unit and language of the Weather tab.",
    "wxb_preview_page": "Page {i} of {n} · click to see the next one",
})
TRANSLATIONS["pt"].update({
    "tab_wxboard": "Previsão", "wxb_page_board": "Placa", "wxb_page_design": "Design",
    "wxb_enable": "Usar a placa de previsão", "wxb_group_cities": "CIDADES", "wxb_group_board": "PLACA",
    "wxb_group_look": "DESIGN", "wxb_group_bg": "FUNDO",
    "wxb_search_ph": "Buscar cidade…", "wxb_add": "Adicionar", "wxb_remove": "Tirar", "wxb_up": "▲", "wxb_down": "▼",
    "wxb_photo": "Foto…", "wxb_no_photo": "Sem foto", "wxb_photo_title": "Escolher a foto da cidade",
    "wxb_cities_hint": "Aparecem de 6 em 6; com mais, a placa passa para as 6 seguintes com uma transição. Clique duplo numa para renomeá-la.",
    "wxb_cities_full": "No máximo {n} cidades", "wxb_added": "Adicionada: {name}", "wxb_no_cities": "Adicione pelo menos uma cidade",
    "wxb_day": "Dia", "wxb_today": "Hoje ({day})", "wxb_tomorrow": "Amanhã ({day})",
    "wxb_refresh": "Ler a previsão a cada", "wxb_refresh_now": "Ler agora", "wxb_reading": "Lendo a previsão…",
    "wxb_read": "{n} cidades · lido às {time}", "wxb_read_none": "Ainda não lido",
    "wxb_read_fail": "Não foi possível ler a previsão ({error}): fica a leitura anterior",
    "wxb_title": "Título", "wxb_title_ph": "Vazio = o dia ({title})", "wxb_sizes": "Tamanho do título",
    "wxb_font": "Fonte", "wxb_colors": "Cores", "wxb_color_names": "Título (fundo)|Título (letra)|Cartão|Texto|Máxima|Mínima",
    "wxb_card_opacity": "Opacidade dos cartões", "wxb_box": "Lugar (x, y, largura, altura)",
    "wxb_show_condition": "Céu", "wxb_show_humidity": "Umidade", "wxb_show_wind": "Vento",
    "wxb_page_seconds": "Cada página", "wxb_page_tip": "Com mais de 6 cidades: segundos que cada grupo de 6 fica antes do seguinte.",
    "wxb_hide": "Ocultar ticker, logo e clima",
    "wxb_bg": "Fundo", "wxb_bg_pick": "Escolher…", "wxb_bg_remove": "Tirar", "wxb_bg_none": "Sem fundo",
    "wxb_bg_title": "Escolher o fundo (imagem de 1920x1080 ou vídeo)", "wxb_media_filter": "Imagens e vídeos",
    "wxb_bg_copying": "Copiando {name}…", "wxb_import_failed": "Não foi possível carregar: {error}",
    "wxb_audio": "Com som", "wxb_volume": "Volume",
    "wxb_show_seconds": "Durante", "wxb_show_permanent": "Até tirar", "wxb_show_tip": "Como fica no ar com «No ar agora».",
    "wxb_state_on": "No ar", "wxb_state_until": "No ar até as {time}",
    "wxb_state_off": "Placa fora do ar", "wxb_state_break": "Intervalo no ar: a placa programada espera",
    "wxb_on": "Placa de previsão no ar", "wxb_off": "Placa de previsão fora do ar",
    "wxb_disabled": "Ative «Usar a placa de previsão» na aba Previsão",
    "wxb_mode_range": "De um horário a outro",
    "wxb_col_mode": "Quando", "wxb_col_at": "De", "wxb_col_until": "Até", "wxb_col_duration": "Duração",
    "wxb_col_days": "Dias", "wxb_col_match": "Programa contém",
    "wxb_sched_hint": "No bloco: nesse tempo (mm:ss) desde o início, se o programa contém o texto. Hora do dia: nesse horário nos dias "
                      "marcados (nenhum = todos). Nos dois, duração 0 = os segundos de «Durante». De um horário a outro: fica no ar de "
                      "«De» até «Até» (pode passar da meia-noite). Durante um intervalo a placa programada não entra; a colocada à mão, sim.",
    "wxb_hint": "Aparece na mesma página do Titles (a entrada Web Browser), então o Titles precisa estar no ar. A previsão vem do "
                "Open-Meteo (grátis, sem chave) e usa a unidade e o idioma da aba Clima.",
    "wxb_preview_page": "Página {i} de {n} · clique para ver a seguinte",
})
# Pestaña Bolsa (lo que comparte con el pronóstico usa los textos wxb_*).
TRANSLATIONS["es"].update({
    "tab_markets": "Bolsa", "mkt_page_quotes": "Cotizaciones", "mkt_group_list": "COTIZACIONES", "mkt_group_out": "SALIDA",
    "mkt_grp_indices": "Índices", "mkt_grp_dolar_ar": "Dólar (Argentina)", "mkt_grp_fx": "Divisas", "mkt_grp_crypto": "Cripto",
    "mkt_grp_commodities": "Materias primas", "mkt_grp_stocks": "Acciones",
    "mkt_symbol_ph": "Otro símbolo de Yahoo Finance (ej. KO, ^RUT, EURARS=X)",
    "mkt_bad_symbol": "«{symbol}» no es un símbolo válido", "mkt_full": "Como mucho {n} cotizaciones",
    "mkt_list_hint": "Se ven de a 6; con más, la placa pasa a las siguientes 6 con una transición. Doble clic en una para cambiarle el nombre.",
    "mkt_enable": "Usar la placa de cotizaciones", "mkt_ticker": "Mostrar las cotizaciones en el ticker",
    "mkt_ticker_label": "Rótulo en el ticker", "mkt_refresh": "Leer las cotizaciones cada",
    "mkt_reading": "Leyendo las cotizaciones…", "mkt_read": "{n} cotizaciones · leído a las {time}",
    "mkt_read_fail": "No se pudieron leer todas las cotizaciones ({error}): queda la lectura anterior",
    "mkt_no_items": "Agregá al menos una cotización", "mkt_detail": "Línea chica: compra y venta del dólar, o qué es",
    "mkt_hint": "Índices, acciones, divisas, cripto y materias primas salen de Yahoo Finance; los dólares de Argentina, de DolarAPI "
                "(gratis, sin clave; pueden venir con unos minutos de demora). La placa sale en la misma página de Titles, así que "
                "Titles tiene que estar al aire. El idioma es el de la pestaña Clima.",
    "mkt_color_names": "Título (fondo)|Título (letra)|Tarjeta|Texto|Sube|Baja", "mkt_title_ph": "Vacío = {title}",
    "mkt_on": "Placa de bolsa al aire", "mkt_off": "Placa de bolsa fuera del aire",
    "mkt_disabled": "Activá la placa o el ticker de cotizaciones en la pestaña Bolsa",
})
TRANSLATIONS["en"].update({
    "tab_markets": "Markets", "mkt_page_quotes": "Quotes", "mkt_group_list": "QUOTES", "mkt_group_out": "OUTPUT",
    "mkt_grp_indices": "Indices", "mkt_grp_dolar_ar": "Dollar (Argentina)", "mkt_grp_fx": "Currencies", "mkt_grp_crypto": "Crypto",
    "mkt_grp_commodities": "Commodities", "mkt_grp_stocks": "Stocks",
    "mkt_symbol_ph": "Another Yahoo Finance symbol (e.g. KO, ^RUT, EURARS=X)",
    "mkt_bad_symbol": "\"{symbol}\" is not a valid symbol", "mkt_full": "At most {n} quotes",
    "mkt_list_hint": "Shown 6 at a time; with more, the board moves on to the next 6 with a transition. Double click one to rename it.",
    "mkt_enable": "Use the quotes board", "mkt_ticker": "Show the quotes in the ticker",
    "mkt_ticker_label": "Label in the ticker", "mkt_refresh": "Read the quotes every",
    "mkt_reading": "Reading the quotes…", "mkt_read": "{n} quotes · read at {time}",
    "mkt_read_fail": "Could not read every quote ({error}): the previous reading stays",
    "mkt_no_items": "Add at least one quote", "mkt_detail": "Small line: dollar buy and sell, or what it is",
    "mkt_hint": "Indices, stocks, currencies, crypto and commodities come from Yahoo Finance; Argentina's dollars from DolarAPI "
                "(free, no key; they may be a few minutes late). The board is shown in the same Titles page, so Titles must be "
                "on air. The language is the one in the Weather tab.",
    "mkt_color_names": "Title (background)|Title (text)|Card|Text|Up|Down", "mkt_title_ph": "Empty = {title}",
    "mkt_on": "Markets board on air", "mkt_off": "Markets board off air",
    "mkt_disabled": "Turn on the quotes board or ticker in the Markets tab",
})
TRANSLATIONS["pt"].update({
    "tab_markets": "Bolsa", "mkt_page_quotes": "Cotações", "mkt_group_list": "COTAÇÕES", "mkt_group_out": "SAÍDA",
    "mkt_grp_indices": "Índices", "mkt_grp_dolar_ar": "Dólar (Argentina)", "mkt_grp_fx": "Moedas", "mkt_grp_crypto": "Cripto",
    "mkt_grp_commodities": "Commodities", "mkt_grp_stocks": "Ações",
    "mkt_symbol_ph": "Outro símbolo do Yahoo Finance (ex. KO, ^RUT, EURBRL=X)",
    "mkt_bad_symbol": "«{symbol}» não é um símbolo válido", "mkt_full": "No máximo {n} cotações",
    "mkt_list_hint": "Aparecem de 6 em 6; com mais, a placa passa para as 6 seguintes com uma transição. Clique duplo numa para renomeá-la.",
    "mkt_enable": "Usar a placa de cotações", "mkt_ticker": "Mostrar as cotações no ticker",
    "mkt_ticker_label": "Rótulo no ticker", "mkt_refresh": "Ler as cotações a cada",
    "mkt_reading": "Lendo as cotações…", "mkt_read": "{n} cotações · lido às {time}",
    "mkt_read_fail": "Não foi possível ler todas as cotações ({error}): fica a leitura anterior",
    "mkt_no_items": "Adicione pelo menos uma cotação", "mkt_detail": "Linha pequena: compra e venda do dólar, ou o que é",
    "mkt_hint": "Índices, ações, moedas, cripto e commodities vêm do Yahoo Finance; os dólares da Argentina, do DolarAPI "
                "(grátis, sem chave; podem ter alguns minutos de atraso). A placa aparece na mesma página do Titles, então o "
                "Titles precisa estar no ar. O idioma é o da aba Clima.",
    "mkt_color_names": "Título (fundo)|Título (letra)|Cartão|Texto|Sobe|Desce", "mkt_title_ph": "Vazio = {title}",
    "mkt_on": "Placa da bolsa no ar", "mkt_off": "Placa da bolsa fora do ar",
    "mkt_disabled": "Ative a placa ou o ticker de cotações na aba Bolsa",
})
# Diseño propio del ticker (pestaña Diseño).
TRANSLATIONS["es"].update({
    "group_skin": "DISEÑO PROPIO", "skin_none": "Sin diseño propio (color de la barra)",
    "skin_title": "Elegir el diseño del ticker (imagen o video; PNG o MOV/WebM con transparencia)",
    "skin_mode_bar": "Fondo de la barra", "skin_mode_frame": "Pantalla completa (1920×1080)", "skin_box": "Texto en (x, y, ancho, alto)",
    "skin_hint": "Cargá una imagen o un video con el diseño que quieras. «Fondo de la barra» lo estira al tamaño de la barra "
                 "(alto y margen de arriba). «Pantalla completa» es el zócalo entero armado en 1920×1080: marcá en qué rectángulo "
                 "corre el texto. Con diseño propio la barra no lleva color; el rótulo sigue saliendo (dejalo vacío si ya está "
                 "en el diseño).",
})
TRANSLATIONS["en"].update({
    "group_skin": "OWN DESIGN", "skin_none": "No own design (bar color)",
    "skin_title": "Choose the ticker design (image or video; PNG or MOV/WebM with transparency)",
    "skin_mode_bar": "Bar background", "skin_mode_frame": "Full screen (1920×1080)", "skin_box": "Text at (x, y, width, height)",
    "skin_hint": "Load an image or a video with any design. \"Bar background\" stretches it to the bar (height and margin above). "
                 "\"Full screen\" is the whole lower third made at 1920×1080: mark the rectangle where the text runs. With an own "
                 "design the bar has no color; the label still shows (leave it empty if it is already in the design).",
})
TRANSLATIONS["pt"].update({
    "group_skin": "DESIGN PRÓPRIO", "skin_none": "Sem design próprio (cor da barra)",
    "skin_title": "Escolher o design do ticker (imagem ou vídeo; PNG ou MOV/WebM com transparência)",
    "skin_mode_bar": "Fundo da barra", "skin_mode_frame": "Tela cheia (1920×1080)", "skin_box": "Texto em (x, y, largura, altura)",
    "skin_hint": "Carregue uma imagem ou um vídeo com o design que quiser. «Fundo da barra» estica até o tamanho da barra "
                 "(altura e margem acima). «Tela cheia» é a tarja inteira feita em 1920×1080: marque o retângulo onde o texto "
                 "corre. Com design próprio a barra fica sem cor; o rótulo continua aparecendo (deixe-o vazio se já está no design).",
})
tr = make_translator(TRANSLATIONS)


def convert_to_png(source, target):
    """Formatos que el navegador no abre (TGA, TIFF, ICO): Qt los pasa a PNG."""
    image = QImage(str(source))
    return not image.isNull() and image.save(str(target), "PNG")


def ui_icons():
    """Dibuja los dos iconitos que la hoja de estilos necesita como archivo."""
    folder = engine.TITLES_DIR / "ui"
    folder.mkdir(parents=True, exist_ok=True)
    shapes = {
        "check": ("#101419", [(3.5, 8.5), (6.8, 11.6), (12.6, 4.8)]),
        "down": (MUTED, [(3.5, 6), (8, 10.5), (12.5, 6)]),
    }
    for name, (color, points) in shapes.items():
        pixmap = QPixmap(16, 16)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(color), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))
        painter.end()
        pixmap.save(str(folder / f"{name}.png"), "PNG")
    return folder.as_posix()


class Task(QThread):
    """Corre una función fuera del hilo de la interfaz (red, vMix, copias)."""
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as exc:
            self.failed.emit(str(exc) or exc.__class__.__name__)


class Stepper(QFrame):
    """Número con botones − / + propios. No usa QSpinBox: con hoja de estilos y la
    pantalla de Windows escalada (125 %, 150 %) su campo interno quedaba de 1 px
    de ancho y el número no se veía."""
    valueChanged = Signal(int)

    def __init__(self, low, high, suffix="", step=1, narrow=False):
        super().__init__()
        self.setObjectName("stepper")
        self.setFixedHeight(34)
        self.low, self.high, self.suffix, self.step = int(low), int(high), suffix, max(1, int(step))
        self.number = int(low)
        row = QHBoxLayout(self); row.setContentsMargins(1, 1, 1, 1); row.setSpacing(0)
        self.edit = QLineEdit(); self.edit.setAlignment(Qt.AlignCenter); self.edit.setMinimumWidth(34)
        self.edit.editingFinished.connect(self.commit)
        self.edit.installEventFilter(self)
        for label, direction in (("−", -1), ("+", 1)):
            button = QPushButton(label); button.setObjectName("step"); button.setFixedWidth(22 if narrow else 30); button.setFocusPolicy(Qt.NoFocus)
            button.setAutoRepeat(True); button.setAutoRepeatDelay(350); button.setAutoRepeatInterval(60)
            button.clicked.connect(lambda _=False, d=direction: self.setValue(self.number + d * self.step))
            row.addWidget(button)
            if direction < 0:
                row.addWidget(self.edit, 1)
        self.show_number()

    def show_number(self):
        self.edit.setText(f"{self.number}{self.suffix}")

    def value(self):
        return self.number

    def setValue(self, value):
        value = max(self.low, min(self.high, int(value)))
        changed = value != self.number
        self.number = value
        self.show_number()
        if changed:
            self.valueChanged.emit(value)

    def commit(self):
        """Lo que se tipeó a mano: se toma el primer número; si no hay, vuelve el anterior."""
        found = re.search(r"-?\d+", self.edit.text())
        self.setValue(int(found.group()) if found else self.number)

    def eventFilter(self, watched, event):
        if watched is self.edit and event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Up, Qt.Key_Down):
            self.setValue(self.number + (self.step if event.key() == Qt.Key_Up else -self.step))
            return True
        return super().eventFilter(watched, event)


class Toggle(QCheckBox):
    """Interruptor con texto, dibujado a mano para que se vea igual en cualquier Windows."""

    def __init__(self, text=""):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self):
        return QSize(52 + self.fontMetrics().horizontalAdvance(self.text()), 28)

    def minimumSizeHint(self):
        return self.sizeHint()

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        track = QRectF(0, (self.height() - 20) / 2, 38, 20)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ACCENT if self.isChecked() else "#3a4756"))
        p.setOpacity(1.0 if self.isEnabled() else 0.45)
        p.drawRoundedRect(track, 10, 10)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(track.right() - 18 if self.isChecked() else track.left() + 2, track.top() + 2, 16, 16))
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(48, 0, self.width() - 48, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        p.end()


class ColorButton(QPushButton):
    """Muestra la muestra de color y su código."""
    changed = Signal()

    def __init__(self, color, compact=False):
        super().__init__()
        self.color = color
        self.compact = compact   # sólo la muestra, sin el código: para ponerlos de a dos
        self.setFixedHeight(34); self.setMinimumWidth(48 if compact else 108)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self.pick)

    def set_color(self, color):
        self.color = color
        self.update()

    def pick(self):
        chosen = QColorDialog.getColor(QColor(self.color), self.window(), tr("pick_color"))
        if chosen.isValid():
            self.set_color(chosen.name())
            self.changed.emit()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(ACCENT if self.underMouse() else FIELD_BORDER), 1))
        p.setBrush(QColor(FIELD))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 6, 6)
        p.setPen(QPen(QColor(255, 255, 255, 60), 1))
        p.setBrush(QColor(self.color))
        p.drawRoundedRect(QRectF(7, 7, self.width() - 14 if self.compact else 20, self.height() - 14), 4, 4)
        if self.compact:
            p.end()
            return
        p.setPen(QColor(TEXT))
        p.setFont(QFont("Consolas", 10))
        p.drawText(QRectF(36, 0, self.width() - 40, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.color.upper())
        p.end()


class DayPicker(QWidget):
    """Siete botones, de lunes a domingo. Ninguno marcado = todos los días."""
    changed = Signal()

    def __init__(self, days=()):
        super().__init__()
        row = QHBoxLayout(self); row.setContentsMargins(4, 0, 4, 0); row.setSpacing(2)
        names = tr("lbar_day_names").split("|")
        self.buttons = []
        for index, letter in enumerate(tr("lbar_days")):
            button = QPushButton(letter); button.setObjectName("day"); button.setCheckable(True)
            button.setChecked(index in days); button.setToolTip(names[index] if index < len(names) else "")
            button.toggled.connect(lambda _on: self.changed.emit())
            row.addWidget(button); self.buttons.append(button)

    def days(self):
        return [index for index, button in enumerate(self.buttons) if button.isChecked()]


class LBarPreview(QWidget):
    """Dibujo de la L: la publicidad de fondo y el programa achicado en la esquina opuesta."""

    def __init__(self):
        super().__init__()
        self.position, self.size = "br", 75
        self.setFixedSize(224, 126)

    def set_layout(self, position, size):
        self.position, self.size = position, size
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        frame = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(QColor(FIELD_BORDER), 1)); p.setBrush(QColor(ACCENT))
        p.drawRoundedRect(frame, 6, 6)
        scale = self.size / 100
        # Igual que el motor: la L va en la esquina pedida y el programa queda pegado a la opuesta.
        x = 0.0 if self.position.endswith("r") else 1.0 - scale
        y = 0.0 if self.position.startswith("b") else 1.0 - scale
        box = QRectF(frame.x() + x * frame.width(), frame.y() + y * frame.height(), scale * frame.width(), scale * frame.height())
        p.setPen(Qt.NoPen); p.setBrush(QColor("#2b3947")); p.drawRect(box)
        font = QFont("Segoe UI", 8); font.setBold(True); p.setFont(font)
        p.setPen(QColor(TEXT)); p.drawText(box, Qt.AlignCenter, tr("lbar_program"))
        arm = QRectF(frame.x(), box.bottom(), frame.width(), frame.bottom() - box.bottom()) if self.position.startswith("b") \
            else QRectF(frame.x(), frame.y(), frame.width(), box.top() - frame.y())
        p.setPen(QColor("#101419")); p.drawText(arm, Qt.AlignCenter, tr("lbar_ad"))
        p.end()


class ZoomPreview(QWidget):
    """Dibujo del zoom: el fondo propio, el recuadro de contenido y el hueco de la cámara."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 180)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.zoom = deepcopy(engine.DEFAULT_ZOOM)
        self.item = None
        self.background = QPixmap()
        self.background_key = None
        self.content = QPixmap()
        self.content_key = None

    def heightForWidth(self, width):
        return width * 9 // 16

    def hasHeightForWidth(self):
        return True

    @staticmethod
    def pixmap(name):
        return QPixmap(str(engine.ZOOM_DIR / name)) if name else QPixmap()

    def set_data(self, zoom, item, index=0):
        self.zoom, self.item = zoom, item
        key = (zoom["background"], zoom["background_kind"])
        if key != self.background_key:
            self.background_key = key
            self.background = self.pixmap(zoom["background"]) if zoom["background_kind"] == "image" else QPixmap()
        files = item["files"] if item and item["kind"] in ("image", "sequence") else []
        name = files[min(index, len(files) - 1)] if files else ""
        if name != self.content_key:
            self.content_key = name
            self.content = self.pixmap(name)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.SmoothPixmapTransform)
        width = min(self.width(), self.height() * 16 / 9)
        k = width / 1920
        frame = QRectF((self.width() - width) / 2, (self.height() - 1080 * k) / 2, width, 1080 * k)

        def box(rect):
            return QRectF(frame.x() + rect["x"] * k, frame.y() + rect["y"] * k, rect["w"] * k, rect["h"] * k)
        z = self.zoom
        program, content = box(z["program"]), box(z["content"])
        p.fillRect(frame, QColor("#2b3440"))
        # El hueco de la cámara: el programa (cuadriculado) se ve a través del fondo.
        p.save(); p.setClipRect(program)
        p.fillRect(program, QColor("#3a4656"))
        p.setPen(QColor(TEXT)); p.setFont(QFont("Segoe UI", 9, QFont.Bold))
        p.drawText(program, Qt.AlignCenter, tr("zoom_preview_program"))
        p.restore()
        path = QPainterPath(); path.addRect(frame); path.addRect(program); path.setFillRule(Qt.OddEvenFill)
        p.save(); p.setClipPath(path)
        if not self.background.isNull():
            p.drawPixmap(frame, self.background, QRectF(self.background.rect()))
        elif z["background_kind"] == "video":
            p.fillRect(frame, QColor("#1d2733"))
        p.restore()
        radius = z["radius"] * k
        p.setPen(Qt.NoPen); p.setBrush(QColor(z["box_bg"]) if z["box_opacity"] else Qt.NoBrush)
        if z["box_opacity"]:
            color = QColor(z["box_bg"]); color.setAlpha(round(255 * z["box_opacity"] / 100)); p.setBrush(color)
            p.drawRoundedRect(content, radius, radius)
        item = self.item
        if item and item["kind"] == "text":
            font = QFont(z["font"]); font.setPixelSize(max(6, round(z["text_size"] * k))); font.setBold(True)
            p.setFont(font); p.setPen(QColor(z["text_fg"]))
            p.drawText(content.adjusted(content.width() * .07, 0, -content.width() * .07, 0), Qt.AlignCenter | Qt.TextWordWrap,
                       item["text"] + (f"\n{item['ref']}" if item["ref"] else ""))
        elif not self.content.isNull():
            scaled = self.content.size().scaled(content.size().toSize(), Qt.KeepAspectRatio)
            target = QRectF(content.x() + (content.width() - scaled.width()) / 2, content.y() + (content.height() - scaled.height()) / 2,
                            scaled.width(), scaled.height())
            p.drawPixmap(target, self.content, QRectF(self.content.rect()))
        else:
            p.setPen(QPen(QColor(MUTED), 1, Qt.DashLine)); p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(content, radius, radius)
            p.setFont(QFont("Segoe UI", 9, QFont.Bold))
            label = tr("zoom_kind_video") if item and item["kind"] == "video" else tr("zoom_preview_content")
            p.drawText(content, Qt.AlignCenter, label)
        p.end()


class BoardPreview(QWidget):
    """La placa de pronóstico como sale al aire (cuadro de 1920x1080 a escala): el fondo, el día y una página de
    tarjetas. Con más de 6 ciudades, un clic pasa a la página siguiente."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 180)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.payload = None
        self.page = 0
        self.background = QPixmap()
        self.background_key = None
        self.photos: dict = {}
        self.icons: dict = {}

    def heightForWidth(self, width):
        return width * 9 // 16

    def hasHeightForWidth(self):
        return True

    def set_data(self, payload):
        self.payload = payload
        bg = (payload or {}).get("bg")
        key = bg["src"] if bg and bg["kind"] == "image" else None
        if key != self.background_key:
            self.background_key = key
            self.background = QPixmap(str(engine.TITLES_DIR / key)) if key else QPixmap()
        if payload and self.page * payload["per_page"] >= len(payload["cards"]):
            self.page = 0
        self.update()

    def photo(self, src):
        if src not in self.photos:
            self.photos[src] = QPixmap(str(engine.TITLES_DIR / src))
        return self.photos[src]

    def icon(self, svg):
        if svg not in self.icons:
            self.icons[svg] = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        return self.icons[svg]

    def mousePressEvent(self, _event):
        if self.payload and len(self.payload["cards"]) > self.payload["per_page"]:
            self.page = (self.page + 1) % -(-len(self.payload["cards"]) // self.payload["per_page"])
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.SmoothPixmapTransform)
        width = min(self.width(), self.height() * 16 / 9)
        k = width / 1920
        frame = QRectF((self.width() - width) / 2, (self.height() - 1080 * k) / 2, width, 1080 * k)
        B = self.payload
        if not self.background.isNull():
            p.drawPixmap(frame, self.background, QRectF(self.background.rect()))
        else:
            gradient = QLinearGradient(frame.topLeft(), frame.bottomRight())
            gradient.setColorAt(0, QColor("#16365f")); gradient.setColorAt(1, QColor("#0b1626"))
            p.fillRect(frame, gradient)
            if B and B["bg"] and B["bg"]["kind"] == "video":
                p.setPen(QColor(MUTED)); p.setFont(QFont("Segoe UI", 8))
                p.drawText(frame.adjusted(8, 6, -8, -6), Qt.AlignRight | Qt.AlignTop, tr("zoom_kind_video"))
        if not B:
            p.end()
            return
        box = B["box"]
        area = QRectF(frame.x() + box["x"] * k, frame.y() + box["y"] * k, box["w"] * k, box["h"] * k)
        top = area.y()
        if B["title"] and B["title_size"]:
            size = B["title_size"] * k
            bar = QRectF(area.x(), top, area.width(), size * 1.3)
            p.setPen(Qt.NoPen); p.setBrush(QColor(B["title_bg"])); p.drawRoundedRect(bar, size * 0.18, size * 0.18)
            font = QFont(B["font"]); font.setPixelSize(max(6, round(size))); font.setBold(True); font.setWeight(QFont.Black)
            p.setFont(font); p.setPen(QColor(B["title_text"])); p.drawText(bar, Qt.AlignCenter, B["title"])
            top = bar.bottom() + size * 0.3
        per_page = B["per_page"]
        cards = B["cards"][self.page * per_page:(self.page + 1) * per_page]
        if cards:
            cols = 2 if len(B["cards"]) > 3 else 1   # la última página, con la misma grilla que las otras
            rows = max(3, -(-len(cards) // cols))
            gap_x, gap_y = area.width() * 0.024, (area.bottom() - top) * 0.022
            cell_w = (area.width() - gap_x * (cols - 1)) / cols
            cell_h = (area.bottom() - top - gap_y * (rows - 1)) / rows
            for index, card in enumerate(cards):
                row, col = (index // cols, index % cols)
                self.draw_card(p, QRectF(area.x() + col * (cell_w + gap_x), top + row * (cell_h + gap_y), cell_w, cell_h), card)
        pages = -(-len(B["cards"]) // per_page)
        if pages > 1:
            p.setPen(QColor(TEXT)); p.setFont(QFont("Segoe UI", 8))
            p.drawText(frame.adjusted(8, 6, -8, -6), Qt.AlignLeft | Qt.AlignBottom, tr("wxb_preview_page", i=self.page + 1, n=pages))
        p.end()

    def draw_card(self, p, rect, card):
        B = self.payload
        em = rect.height() * 0.2   # como la página: todo en la tarjeta se mide en em
        radius = em * 0.45
        back = QColor(B["card_bg"]); back.setAlpha(round(255 * B["card_opacity"] / 100))
        path = QPainterPath(); path.addRoundedRect(rect, radius, radius)
        p.save(); p.setClipPath(path)
        p.fillRect(rect, back)
        p.fillRect(QRectF(rect.x(), rect.y(), em * 0.32, rect.height()), QColor(card["stripe"]))
        if B.get("kind") == "markets":
            self.draw_quote(p, rect, card, em)
            p.restore()
            return
        temps_w = em * 2.6
        photo_w = rect.width() * 0.3 if card["photo"] else 0
        if photo_w:
            pixmap = self.photo(card["photo"])
            if not pixmap.isNull():
                target = QRectF(rect.right() - photo_w, rect.y(), photo_w, rect.height())
                scaled = pixmap.size().scaled(target.size().toSize(), Qt.KeepAspectRatioByExpanding)
                source = QRectF((scaled.width() - target.width()) / 2 * pixmap.width() / scaled.width(),
                                (scaled.height() - target.height()) / 2 * pixmap.height() / scaled.height(),
                                target.width() * pixmap.width() / scaled.width(), target.height() * pixmap.height() / scaled.height())
                p.drawPixmap(target, pixmap, source)
        temps = QRectF(rect.right() - photo_w - temps_w, rect.y(), temps_w, rect.height())
        main = QRectF(rect.x() + em * 0.32 + em * 0.45, rect.y(), temps.x() - rect.x() - em * 0.9, rect.height())
        text_color = QColor(B["card_text"])
        name = QFont(B["font"]); name.setPixelSize(max(5, round(em * 1.15))); name.setBold(True); name.setWeight(QFont.Black)
        small = QFont(B["font"]); small.setPixelSize(max(4, round(em * 0.55))); small.setBold(True)
        p.setPen(text_color); p.setFont(name)
        p.drawText(QRectF(main.x(), main.y() + rect.height() * 0.12, main.width(), em * 1.3), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetricsF(name).elidedText(card["name"].upper(), Qt.ElideRight, main.width()))
        sky_y = main.y() + rect.height() * 0.12 + em * 1.4
        left = main.x()
        if card["svg"]:
            self.icon(card["svg"]).render(p, QRectF(left, sky_y, em * 1.5, em * 1.5))
            left += em * 1.7
        if card["text"]:
            p.setFont(small); p.drawText(QRectF(left, sky_y, main.right() - left, em * 1.5), Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap,
                                         card["text"].upper())
        extra = "   ".join(part for part in (f"{B['labels']['humidity']} {card['humidity']}" if card["humidity"] else "",
                                             f"{B['labels']['wind']} {card['wind']}" if card["wind"] else "") if part)
        if extra:
            p.setFont(small); p.drawText(QRectF(main.x(), sky_y + em * 1.6, main.width(), em * 0.8), Qt.AlignLeft | Qt.AlignVCenter, extra)
        p.setPen(QPen(QColor(0, 0, 0, 30), max(1.0, em * 0.04))); p.drawLine(temps.topLeft() + QPointF(0, em * 0.4), temps.bottomLeft() - QPointF(0, em * 0.4))
        big = QFont(B["font"]); big.setPixelSize(max(5, round(em * 1.45))); big.setBold(True); big.setWeight(QFont.Black)
        label = QFont(B["font"]); label.setPixelSize(max(4, round(em * 0.36))); label.setBold(True)
        half = temps.height() / 2
        for i, (value, caption, color) in enumerate(((card["max"], B["labels"]["max"], B["max_color"]),
                                                     (card["min"], B["labels"]["min"], B["min_color"]))):
            block = QRectF(temps.x(), temps.y() + i * half, temps.width(), half)
            p.setPen(QColor(color))
            p.setFont(big); p.drawText(QRectF(block.x(), block.y(), block.width(), block.height() * 0.72), Qt.AlignHCenter | Qt.AlignBottom, value or "--")
            p.setFont(label); p.drawText(QRectF(block.x(), block.y() + block.height() * 0.72, block.width(), block.height() * 0.28),
                                         Qt.AlignHCenter | Qt.AlignTop, caption.upper())
        p.restore()

    def draw_quote(self, p, rect, card, em):
        """Tarjeta de bolsa: nombre y qué es a la izquierda; precio y variación (con su color) a la derecha."""
        B = self.payload
        big = QFont(B["font"]); big.setPixelSize(max(5, round(em * 1.3))); big.setBold(True); big.setWeight(QFont.Black)
        change = QFont(B["font"]); change.setPixelSize(max(4, round(em * 0.72))); change.setBold(True); change.setWeight(QFont.Black)
        price = card["price"] or "--"
        quote_w = min(rect.width() * 0.58, max(QFontMetricsF(big).horizontalAdvance(price),
                                               QFontMetricsF(change).horizontalAdvance(card["change"])) + em * 0.85)
        quote = QRectF(rect.right() - quote_w, rect.y(), quote_w - em * 0.55, rect.height())
        p.setPen(QPen(QColor(0, 0, 0, 30), max(1.0, em * 0.04)))
        p.drawLine(QPointF(rect.right() - quote_w, rect.y() + em * 0.4), QPointF(rect.right() - quote_w, rect.bottom() - em * 0.4))
        middle = rect.center().y()
        p.setPen(QColor(B["card_text"])); p.setFont(big)
        p.drawText(QRectF(quote.x(), rect.y(), quote.width(), middle - rect.y() + em * 0.25), Qt.AlignRight | Qt.AlignBottom, price)
        if card["change"]:
            p.setPen(QColor(card["color"])); p.setFont(change)
            p.drawText(QRectF(quote.x(), middle + em * 0.3, quote.width(), em), Qt.AlignRight | Qt.AlignTop, card["change"])
        main = QRectF(rect.x() + em * 0.77, rect.y(), rect.width() - quote_w - em * 1.1, rect.height())
        name = QFont(B["font"]); name.setPixelSize(max(5, round(em * 1.15))); name.setBold(True); name.setWeight(QFont.Black)
        p.setPen(QColor(B["card_text"])); p.setFont(name)
        top = middle - em * (0.75 if card["detail"] else 0.65)
        p.drawText(QRectF(main.x(), top, main.width(), em * 1.3), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetricsF(name).elidedText(card["name"].upper(), Qt.ElideRight, main.width()))
        if card["detail"]:
            small = QFont(B["font"]); small.setPixelSize(max(4, round(em * 0.5))); small.setBold(True)
            color = QColor(B["card_text"]); color.setAlpha(205)
            p.setPen(color); p.setFont(small)
            p.drawText(QRectF(main.x(), top + em * 1.35, main.width(), em * 0.8), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetricsF(small).elidedText(card["detail"].upper(), Qt.ElideRight, main.width()))


class ZoomKeys(QObject):
    """Flechas ← → del teclado para pasar las imágenes del zoom, si no se está escribiendo."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window

    def eventFilter(self, watched, event):
        if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Left, Qt.Key_Right) and not event.modifiers():
            focus = QApplication.focusWidget()
            typing = isinstance(focus, (QLineEdit, QPlainTextEdit, QComboBox))
            if not typing and self.window.isActiveWindow() and self.window.zoom_can_step():
                self.window.zoom_step(1 if event.key() == Qt.Key_Right else -1)
                return True
        return False


class TickerPreview(QWidget):
    """Muestra fija de cómo queda la salida. No es un navegador: se dibuja todo
    en coordenadas del lienzo de 1920x1080 y se escala a la ventana.
    Normal: a todo el ancho, mostrando la parte de abajo (el texto se lee).
    Cuadro completo: el cuadro entero; ahí el logo y el clima libres se arrastran."""
    moved = Signal(str, int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.style_data = dict(engine.DEFAULT_STYLE)
        self.items: list[dict[str, str]] = []
        self.logo = None
        self.logo_path = ""
        self.logo_pixmap = QPixmap()
        self.weather = None
        self.weather_svg = ""
        self.weather_icon = None
        self.title = None
        self.verse = None
        self.cities = None   # recuadros de las otras ciudades (clima y/o hora)
        self.clock = None    # reloj que va cambiando por las ciudades
        self.city_icons: dict[str, QSvgRenderer] = {}
        self.free = None   # título libre elegido, mientras se ve su pestaña
        self.ad = None     # anuncio con video elegido, mientras se ve su pestaña
        self.ad_path = ""
        self.ad_pixmap = QPixmap()
        self.full = False
        self.hit: dict[str, QRectF] = {}   # elementos libres -> rectángulo en el lienzo
        self.drag = None
        self.setMinimumSize(480, 150)
        self.setMouseTracking(True)

    def set_full(self, full):
        self.full = bool(full)
        self.update()

    def set_data(self, style, items, logo, weather, title=None, verse=None, free=None, ad=None, cities=None, clock=None):
        self.style_data, self.items, self.logo, self.weather, self.title = dict(style), list(items), logo, weather, title
        self.verse, self.free, self.ad, self.cities, self.clock = verse, free, ad, cities, clock
        image = engine.ADS_DIR / ad["media"] if ad and ad["kind"] == "image" else None
        if str(image or "") != self.ad_path:
            self.ad_path = str(image or "")
            self.ad_pixmap = QPixmap(self.ad_path) if image else QPixmap()
        path = engine.logo_first_file(logo) if logo and logo["kind"] != "video" else None
        if str(path or "") != self.logo_path:
            self.logo_path = str(path or "")
            self.logo_pixmap = QPixmap(self.logo_path) if path else QPixmap()
        svg = weather["svg"] if weather else ""
        if svg != self.weather_svg:
            self.weather_svg = svg
            self.weather_icon = QSvgRenderer(QByteArray(svg.encode("utf-8"))) if svg else None
        self.update()

    # ---- geometría
    def view(self):
        """(escala, x, y) del lienzo dentro del widget."""
        if self.full:
            scale = min(self.width() / 1920, self.height() / 1080)
            return scale, (self.width() - 1920 * scale) / 2, (self.height() - 1080 * scale) / 2
        scale = self.width() / 1920
        return scale, 0.0, self.height() - 1080 * scale

    def to_canvas(self, pos):
        scale, x, y = self.view()
        return QPointF((pos.x() - x) / scale, (pos.y() - y) / scale)

    def mousePressEvent(self, event):
        point = self.to_canvas(event.position())
        for kind, rect in reversed(list(self.hit.items())):   # lo último dibujado está arriba
            if rect.contains(point):
                self.drag = (kind, point - rect.topLeft(), rect.size())
                self.setCursor(Qt.ClosedHandCursor)
                return

    def mouseMoveEvent(self, event):
        point = self.to_canvas(event.position())
        if self.drag:
            kind, offset, size = self.drag
            x = max(0.0, min(1920 - size.width(), point.x() - offset.x()))
            y = max(0.0, min(1080 - size.height(), point.y() - offset.y()))
            self.moved.emit(kind, int(round(x)), int(round(y)))
        else:
            self.setCursor(Qt.OpenHandCursor if any(rect.contains(point) for rect in self.hit.values()) else Qt.ArrowCursor)

    def mouseReleaseEvent(self, _event):
        self.drag = None
        self.setCursor(Qt.ArrowCursor)

    # ---- dibujo
    def fonts(self, size, uppercase=False):
        font = QFont(self.style_data["font"]); font.setPixelSize(max(6, int(size))); font.setWeight(QFont.DemiBold)
        bold = QFont(font); bold.setWeight(QFont.ExtraBold)
        if uppercase:
            font.setCapitalization(QFont.AllUppercase); bold.setCapitalization(QFont.AllUppercase)
        return font, bold

    def logo_size(self):
        """El video se dibuja como un marcador 16:9."""
        height = float(self.logo["height"])
        ratio = self.logo_pixmap.width() / self.logo_pixmap.height() if not self.logo_pixmap.isNull() else 16 / 9
        return height * ratio, height

    def draw_logo(self, p, rect):
        if not self.logo_pixmap.isNull():
            p.setOpacity(self.logo["opacity"] / 100)
            p.drawPixmap(rect, self.logo_pixmap, QRectF(self.logo_pixmap.rect()))
            p.setOpacity(1.0)
            return
        p.setPen(QPen(QColor(255, 255, 255, 140), 3, Qt.DashLine)); p.setBrush(QColor(255, 255, 255, 28))
        p.drawRoundedRect(rect, 10, 10)
        font = QFont("Segoe UI"); font.setPixelSize(max(10, int(rect.height() * 0.4)))
        p.setPen(QColor(255, 255, 255, 200)); p.setFont(font)
        p.drawText(rect, Qt.AlignCenter, "▶")

    def draw_handle(self, p, rect):
        """Marca lo que se puede arrastrar."""
        if not self.full:
            return
        p.setPen(QPen(QColor(ACCENT), 4, Qt.DashLine)); p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect.adjusted(-6, -6, 6, 6), 12, 12)

    def weather_free_rect(self):
        w, s = self.weather, self.style_data
        size = float(w["size"])
        _font, bold = self.fonts(size)
        city_font, _b = self.fonts(size * 0.42); city_font.setWeight(QFont.ExtraBold)
        cond_font, _b = self.fonts(size * 0.36)
        info = max(QFontMetricsF(city_font).horizontalAdvance(w["city"]) if w["city"] else 0.0,
                   QFontMetricsF(cond_font).horizontalAdvance(w["text"]) if w["text"] else 0.0)
        pad, icon = size * 0.35, size * 1.1
        width = pad + icon + size * 0.25 + QFontMetricsF(bold).horizontalAdvance(w["temp"]) + (size * 0.3 + info if info else 0) + pad
        return QRectF(w["x"], w["y"], width, icon + 2 * pad), bold, city_font, cond_font

    def draw_weather_free(self, p):
        w, s = self.weather, self.style_data
        rect, bold, city_font, cond_font = self.weather_free_rect()
        size = float(w["size"]); pad, icon = size * 0.35, size * 1.1
        color = QColor(s["bar_bg"]); color.setAlphaF(w["opacity"] / 100)
        p.setPen(Qt.NoPen); p.setBrush(color)
        p.drawRoundedRect(rect, 12, 12)
        x = rect.left() + pad
        if self.weather_icon:
            self.weather_icon.render(p, QRectF(x, rect.top() + pad, icon, icon))
        x += icon + size * 0.25
        p.setFont(bold); p.setPen(QColor(s["text_fg"]))
        temp_w = QFontMetricsF(bold).horizontalAdvance(w["temp"])
        p.drawText(QRectF(x, rect.top(), temp_w + 4, rect.height()), Qt.AlignVCenter | Qt.AlignLeft, w["temp"])
        x += temp_w + size * 0.3
        lines = [(w["city"], city_font, s["source_fg"]), (w["text"], cond_font, s["text_fg"])]
        lines = [line for line in lines if line[0]]
        heights = [QFontMetricsF(font).height() for _t, font, _c in lines]
        y = rect.center().y() - sum(heights) / 2
        for (text, font, text_color), line_h in zip(lines, heights):
            p.setFont(font); p.setPen(QColor(text_color))
            p.drawText(QRectF(x, y, rect.right() - x, line_h), Qt.AlignVCenter | Qt.AlignLeft, text)
            y += line_h
        self.hit["weather"] = rect
        self.draw_handle(p, rect)

    @staticmethod
    def zone_time(tz):
        """Hora local de esa zona; si esta PC no la conoce, la propia (la página usa la del navegador)."""
        try:
            from zoneinfo import ZoneInfo
            return datetime.now(ZoneInfo(tz)).strftime("%H:%M")
        except Exception:
            return datetime.now().strftime("%H:%M")

    def draw_cities(self, p):
        """Igual que en la página: clima (icono y temperatura) con el nombre y la hora al lado,
        o sólo la hora en grande con el nombre."""
        c, s = self.cities, self.style_data
        size = float(c["size"]); pad, icon = size * 0.35, size * 1.1
        _font, bold = self.fonts(size)
        city_font, _b = self.fonts(size * 0.42); city_font.setWeight(QFont.ExtraBold)
        line_font, _b = self.fonts(size * 0.36)
        background = QColor(s["bar_bg"]); background.setAlphaF(c["opacity"] / 100)
        items = c["items"]
        if c["rotate"]:
            # Un solo recuadro: la ciudad que toca ahora, en el lugar de la rotación.
            item = items[int(time.time() // c["every"]) % len(items)]
            items = [dict(item, id="", x=c["x"], y=c["y"])]
        for item in items:
            when = self.zone_time(item["tz"]) if item["time"] else ""
            big = item["temp"] or when
            line = "  ·  ".join(part for part in (when, item["text"]) if part) if item["temp"] else ""
            lines = [(text, font, color) for text, font, color in
                     ((item["city"], city_font, s["source_fg"]), (line, line_font, s["text_fg"])) if text]
            info = max((QFontMetricsF(font).horizontalAdvance(text) for text, font, _c in lines), default=0.0)
            lead = icon + size * 0.25 if item["temp"] else 0.0
            big_w = QFontMetricsF(bold).horizontalAdvance(big)
            height = (icon if item["temp"] else QFontMetricsF(bold).height()) + 2 * pad
            rect = QRectF(item["x"], item["y"], pad + lead + big_w + (size * 0.3 + info if info else 0) + pad, height)
            p.setPen(Qt.NoPen); p.setBrush(background)
            p.drawRoundedRect(rect, 12, 12)
            x = rect.left() + pad
            if item["temp"]:
                if item["svg"] not in self.city_icons:
                    self.city_icons[item["svg"]] = QSvgRenderer(QByteArray(item["svg"].encode("utf-8")))
                self.city_icons[item["svg"]].render(p, QRectF(x, rect.top() + pad, icon, icon))
                x += lead
            p.setFont(bold); p.setPen(QColor(s["text_fg"]))
            p.drawText(QRectF(x, rect.top(), big_w + 4, rect.height()), Qt.AlignVCenter | Qt.AlignLeft, big)
            x += big_w + size * 0.3
            heights = [QFontMetricsF(font).height() for _t, font, _c in lines]
            y = rect.center().y() - sum(heights) / 2
            for (text, font, color), line_h in zip(lines, heights):
                p.setFont(font); p.setPen(QColor(color))
                p.drawText(QRectF(x, y, rect.right() - x, line_h), Qt.AlignVCenter | Qt.AlignLeft, text)
                y += line_h
            self.hit[("city:" + item["id"]) if item["id"] else "cities_rotate"] = rect
            self.draw_handle(p, rect)

    def clock_now(self):
        """(hora, nombre) que muestra ahora el reloj; con el reloj que va cambiando, la de la zona que toca."""
        if not self.clock:
            return datetime.now().strftime("%H:%M"), ""
        zones = self.clock["zones"]
        zone = zones[int(time.time() // self.clock["every"]) % len(zones)]
        return (self.zone_time(zone["tz"]) if zone["tz"] else datetime.now().strftime("%H:%M")), zone["label"]

    def clock_width(self, bold, size):
        text, label = self.clock_now()
        _f, small = self.fonts(size * 0.48)
        return QFontMetricsF(bold).horizontalAdvance(text) + (size * 0.45 + QFontMetricsF(small).horizontalAdvance(label) if label else 0)

    def draw_clock_text(self, p, rect, bold, size):
        """La hora en grande y, si hay, el nombre de la ciudad chico al lado; centrados en rect."""
        s = self.style_data
        text, label = self.clock_now()
        _f, small = self.fonts(size * 0.48)
        x = rect.center().x() - self.clock_width(bold, size) / 2
        width = QFontMetricsF(bold).horizontalAdvance(text)
        p.setFont(bold); p.setPen(QColor(s["text_fg"]))
        p.drawText(QRectF(x, rect.top(), width + 4, rect.height()), Qt.AlignVCenter | Qt.AlignLeft, text)
        if label:
            p.setFont(small); p.setPen(QColor(s["source_fg"]))
            p.drawText(QRectF(x + width + size * 0.45, rect.top(), rect.right() - x, rect.height()), Qt.AlignVCenter | Qt.AlignLeft, label)

    def skin_pixmap(self, s):
        """La imagen del diseño propio (un video queda vacío); se lee una vez por archivo."""
        key = s["skin"] if s["skin_kind"] == "image" else ""
        if getattr(self, "_skin_key", None) != key:
            self._skin_key = key
            self._skin = QPixmap(str(engine.SKIN_DIR / key)) if key else QPixmap()
        return self._skin

    def draw_clock_free(self, p):
        s = self.style_data
        size = float(s["clock_size"])
        _font, bold = self.fonts(size)
        rect = QRectF(s["clock_x"], s["clock_y"], self.clock_width(bold, size) + size * 0.9, size * 1.6)
        color = QColor(s["bar_bg"]); color.setAlphaF(s["clock_opacity"] / 100)
        p.setPen(Qt.NoPen); p.setBrush(color)
        p.drawRoundedRect(rect, 12, 12)
        self.draw_clock_text(p, rect, bold, size)
        self.hit["clock"] = rect
        self.draw_handle(p, rect)

    def paintEvent(self, _event):
        s = self.style_data
        self.hit = {}
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#080b0f"))
        scale, origin_x, origin_y = self.view()
        p.translate(origin_x, origin_y)
        p.scale(scale, scale)
        frame = QRectF(0, 0, 1920, 1080)
        p.setClipRect(frame)
        gradient = QLinearGradient(0, 0, 1920, 1080)
        gradient.setColorAt(0, QColor("#34485d")); gradient.setColorAt(1, QColor("#1a232d"))
        p.fillRect(frame, gradient)

        frame_skin = bool(s["skin"]) and s["skin_mode"] == "frame"
        if frame_skin:   # diseño de pantalla entera: el texto va en el rectángulo marcado
            box = s["text_box"]
            bar = QRectF(box["x"], box["y"], box["w"], box["h"])
        else:
            bar = QRectF(0, 1080 - s["margin_bottom"] - s["bar_height"], 1920, float(s["bar_height"]))
        bar_h = bar.height()
        visible_top = max(0.0, -origin_y / scale)
        title = QFont("Segoe UI"); title.setPixelSize(120 if self.full else 70); title.setWeight(QFont.Black)
        p.setPen(QColor(255, 255, 255, 34)); p.setFont(title)
        p.drawText(QRectF(0, visible_top, 1920, max(0.0, bar.top() - visible_top)), Qt.AlignCenter, tr("program"))

        if s["skin"]:
            skin = self.skin_pixmap(s)
            if not skin.isNull():
                p.drawPixmap(frame if frame_skin else bar, skin, QRectF(skin.rect()))
            else:   # un video: en la vista previa, el lugar que ocupa
                p.setPen(QPen(QColor(MUTED), 2, Qt.DashLine)); p.setBrush(Qt.NoBrush)
                p.drawRect(bar)
        else:
            bar_color = QColor(s["bar_bg"]); bar_color.setAlphaF(s["bar_opacity"] / 100)
            p.fillRect(bar, bar_color)
        font, bold = self.fonts(s["font_size"], s["uppercase"])
        metrics, bold_metrics = QFontMetricsF(font), QFontMetricsF(bold)

        left, right = bar.left(), bar.right()
        logo_rect = None
        if self.logo:
            logo_w, logo_h = self.logo_size()
            position, margin, pad = self.logo["position"], self.logo["margin"], 18
            if position == "free":
                logo_rect = QRectF(self.logo["x"], self.logo["y"], logo_w, logo_h)
                self.hit["logo"] = logo_rect
            elif position.startswith("bar_"):
                # Igual que en la página: centrado si entra en la barra, si no crece hacia arriba.
                top = bar.top() + (bar_h - logo_h) / 2 if logo_h <= bar_h else bar.bottom() - logo_h
                if position == "bar_left":
                    logo_rect = QRectF(left + pad, top, logo_w, logo_h); left += logo_w + 2 * pad
                else:
                    logo_rect = QRectF(right - pad - logo_w, top, logo_w, logo_h); right -= logo_w + 2 * pad
            else:
                x = margin if position == "above_left" else 1920 - margin - logo_w
                logo_rect = QRectF(x, bar.top() - margin - logo_h, logo_w, logo_h)
        if s["label"]:
            label_w = bold_metrics.horizontalAdvance(s["label"]) + 56
            label_rect = QRectF(left, bar.top(), label_w, bar_h)
            p.fillRect(label_rect, QColor(s["label_bg"]))
            p.setPen(QColor(s["label_fg"])); p.setFont(bold)
            p.drawText(label_rect, Qt.AlignCenter, s["label"])
            left += label_w
        if s["show_clock"] and s["clock_position"] == "bar":
            clock_w = self.clock_width(bold, s["font_size"]) + 52
            clock_rect = QRectF(right - clock_w, bar.top(), clock_w, bar_h)
            self.draw_clock_text(p, clock_rect, bold, s["font_size"])
            right -= clock_w
        if self.weather and self.weather["position"] == "bar":
            w = self.weather
            _f, plain_bold = self.fonts(s["font_size"])
            plain_metrics = QFontMetricsF(plain_bold)
            icon = s["font_size"] * 1.15
            temp_w = plain_metrics.horizontalAdvance(w["temp"])
            city_w = plain_metrics.horizontalAdvance(w["city"]) + 12 if w["city"] else 0
            width = 22 + icon + 10 + temp_w + city_w + 22
            rect = QRectF(right - width, bar.top(), width, bar_h)
            if self.weather_icon:
                self.weather_icon.render(p, QRectF(rect.left() + 22, bar.center().y() - icon / 2, icon, icon))
            x = rect.left() + 22 + icon + 10
            p.setFont(plain_bold); p.setPen(QColor(s["text_fg"]))
            p.drawText(QRectF(x, bar.top(), temp_w + 4, bar_h), Qt.AlignVCenter | Qt.AlignLeft, w["temp"])
            if w["city"]:
                p.setPen(QColor(s["source_fg"]))
                p.drawText(QRectF(x + temp_w + 12, bar.top(), city_w, bar_h), Qt.AlignVCenter | Qt.AlignLeft, w["city"])
            right -= width

        p.save()
        p.setClipRect(QRectF(left, bar.top(), max(0.0, right - left), bar_h), Qt.IntersectClip)
        x = left + 24
        for item in self.items or [{"text": text, "source": "TopoPro"} for text in tr("sample")]:
            if x > right:
                break
            if s["show_source"] and item.get("source"):
                p.setFont(bold); p.setPen(QColor(s["source_fg"]))
                w = bold_metrics.horizontalAdvance(item["source"])
                p.drawText(QRectF(x, bar.top(), w + 2, bar_h), Qt.AlignVCenter | Qt.AlignLeft, item["source"])
                x += w + 14
            p.setFont(font); p.setPen(QColor(s["text_fg"]))
            w = metrics.horizontalAdvance(item["text"])
            p.drawText(QRectF(x, bar.top(), w + 2, bar_h), Qt.AlignVCenter | Qt.AlignLeft, item["text"])
            x += w + 26
            separator = s["separator"] or " "
            p.setPen(QColor(s["source_fg"]))
            w = metrics.horizontalAdvance(separator)
            p.drawText(QRectF(x, bar.top(), w + 2, bar_h), Qt.AlignVCenter | Qt.AlignLeft, separator)
            x += w + 26
        p.restore()
        if logo_rect is not None:
            self.draw_logo(p, logo_rect)
            if "logo" in self.hit:
                self.draw_handle(p, logo_rect)
        if self.weather and self.weather["position"] == "free":
            self.draw_weather_free(p)
        if self.cities:
            self.draw_cities(p)
        if s["show_clock"] and s["clock_position"] == "free":
            self.draw_clock_free(p)
        if self.title:
            self.draw_titles(p)
        if self.verse:
            self.draw_verse(p)
        if self.free and (self.free["line1"] or self.free["line2"]):
            self.draw_free(p)
        if self.ad:
            self.draw_ad(p)
        p.end()

    def draw_free(self, p):
        bounds = self.free_card(p, self.free, self.free["x"], self.free["y"])
        self.hit["free"] = bounds
        self.draw_handle(p, bounds)

    def free_card(self, p, item, x, y, paint=True):
        """Título libre con el mismo armado que la página: contenedor y dos renglones,
        según la receta del estilo en engine.FREE_PRESETS. Devuelve lo que ocupa;
        con paint=False sólo mide."""
        spec = engine.FREE_PRESETS.get(item["preset"], engine.FREE_PRESETS["classic"])
        N = float(item["size1"])

        def color(role, text=False):
            value = QColor(item[role])
            if role == "bg" and not text:
                value.setAlphaF(item["opacity"] / 100)   # la opacidad es sólo del fondo
            return value

        def edges(part, size):
            """Grosor del borde destacado: (arriba, derecha, abajo, izquierda)."""
            side = part.get("accent")
            width = max(2, round(part.get("accent_w", 0) * size)) if side else 0
            return tuple(width if side == name else 0 for name in ("top", "right", "bottom", "left"))

        def fill(rect, part, size):
            radius = min(part.get("radius", 0) * size, rect.height() / 2, rect.width() / 2)
            path = QPainterPath(); path.addRoundedRect(rect, radius, radius)
            p.save(); p.setClipPath(path, Qt.IntersectClip)
            if part.get("bg"):
                p.fillRect(rect, color(part["bg"]))
            top, right, bottom, left = edges(part, size)
            colors = [QColor(c) for c in part.get("accent_colors") or [item["accent"]]]
            for band in (QRectF(rect.left(), rect.top(), rect.width(), top), QRectF(rect.right() - right, rect.top(), right, rect.height()),
                         QRectF(rect.left(), rect.bottom() - bottom, rect.width(), bottom), QRectF(rect.left(), rect.top(), left, rect.height())):
                if band.width() > 0 and band.height() > 0:
                    # varios colores: partes iguales a lo largo de la franja, como en la página
                    along = band.width() > band.height()
                    step = (band.width() if along else band.height()) / len(colors)
                    for i, accent in enumerate(colors):
                        p.fillRect(QRectF(band.left() + i * step, band.top(), step, band.height()) if along
                                   else QRectF(band.left(), band.top() + i * step, band.width(), step), accent)
            p.restore()

        lines = []
        for text, part, size, weight in ((item["line1"], spec["l1"], N, QFont.ExtraBold),
                                         (item["line2"], spec["l2"], float(item["size2"]), QFont.Bold)):
            if not text:
                continue
            font = QFont(item["font"]); font.setPixelSize(int(size)); font.setWeight(weight)
            if item["uppercase"]:
                font.setCapitalization(QFont.AllUppercase)
            pad_v, pad_h = (value * size for value in part.get("pad", (0, 0)))
            top, right, bottom, left = edges(part, size)
            lines.append({"text": text, "part": part, "size": size, "font": font, "pad_h": pad_h, "edges": (top, right, bottom, left),
                          "w": QFontMetricsF(font).horizontalAdvance(text) + 2 * pad_h + left + right,
                          "h": size * 1.15 + 2 * pad_v + top + bottom})
        if spec["first"] == 2:
            lines.reverse()
        row, align, gap = spec["dir"] == "row", spec["align"], spec.get("gap", 0) * N
        sizes = [line["w"] for line in lines] if row else [line["h"] for line in lines]
        across = [line["h"] for line in lines] if row else [line["w"] for line in lines]
        along_total, across_max = sum(sizes) + gap * (len(lines) - 1), max(across)
        inner_w, inner_h = (along_total, across_max) if row else (across_max, along_total)
        box = spec.get("box") or {}
        box_v, box_h = (value * N for value in box.get("pad", (0, 0)))
        top, right, bottom, left = edges(box, N)
        bounds = QRectF(x, y, inner_w + 2 * box_h + left + right, inner_h + 2 * box_v + top + bottom)
        if not paint:
            return bounds
        fill(bounds, box, N)
        x0, y0, position = bounds.left() + left + box_h, bounds.top() + top + box_v, 0.0
        for line in lines:
            if row:
                height = inner_h if align == "stretch" else line["h"]
                rect = QRectF(x0 + position, y0 + (inner_h - height) / 2, line["w"], height)
                position += line["w"] + gap
            else:
                offset = {"center": (inner_w - line["w"]) / 2, "flex-end": inner_w - line["w"]}.get(align, 0.0)
                rect = QRectF(x0 + offset, y0 + position, line["w"], line["h"])
                position += line["h"] + gap
            fill(rect, line["part"], line["size"])
            e_top, e_right, e_bottom, e_left = line["edges"]
            text_rect = QRectF(rect.left() + e_left + line["pad_h"], rect.top() + e_top, line["w"], rect.height() - e_top - e_bottom)
            p.setFont(line["font"])
            if line["part"].get("shadow"):
                p.setPen(QColor(0, 0, 0, 170)); p.drawText(text_rect.translated(0, 3), Qt.AlignVCenter | Qt.AlignLeft, line["text"])
            p.setPen(color(line["part"]["fg"], text=True))
            p.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, line["text"])
        return bounds

    def draw_ad(self, p):
        """Anuncio con video, armado como en la página: el video (un marcador 16:9, o la
        imagen) y, según la forma, los renglones al lado o debajo."""
        item = self.ad
        width = float(item["width"])
        ratio = self.ad_pixmap.height() / self.ad_pixmap.width() if not self.ad_pixmap.isNull() else 9 / 16
        media = QRectF(item["x"], item["y"], width, width * ratio)
        has_text = item["layout"] != "video" and bool(item["line1"] or item["line2"])
        text = self.free_card(p, item, 0, 0, paint=False) if has_text else QRectF()
        if item["layout"] in ("lower_left", "lower_right"):
            height = max(media.height(), text.height())
            media.moveTop(item["y"] + (height - media.height()) / 2)
            text_x = item["x"] + (media.width() if item["layout"] == "lower_left" else 0)
            if item["layout"] == "lower_right":
                media.moveLeft(item["x"] + text.width())
            text_pos = QPointF(text_x, item["y"] + (height - text.height()) / 2)
        else:
            text_pos = QPointF(item["x"], media.bottom())
        if self.ad_pixmap.isNull():
            p.setPen(QPen(QColor(255, 255, 255, 140), 3, Qt.DashLine)); p.setBrush(QColor(0, 0, 0, 120))
            p.drawRect(media)
            font = QFont("Segoe UI"); font.setPixelSize(max(10, int(media.height() * 0.3)))
            p.setPen(QColor(255, 255, 255, 200)); p.setFont(font)
            p.drawText(media, Qt.AlignCenter, "▶")
        else:
            p.drawPixmap(media, self.ad_pixmap, QRectF(self.ad_pixmap.rect()))
        bounds = QRectF(media)
        if has_text:
            box = self.free_card(p, item, text_pos.x(), text_pos.y())
            bounds = bounds.united(box)
        self.hit["ad"] = bounds
        self.draw_handle(p, bounds)

    def draw_verse(self, p):
        """El primer versículo de la lista, con el mismo armado que la página."""
        v = self.verse
        item = v["items"][0]
        S = float(v["size"])
        stripe, pad_v, pad_h = round(S * 0.22), S * 0.55, S * 0.7
        text_font = QFont(v["font"]); text_font.setPixelSize(int(S)); text_font.setWeight(QFont.DemiBold)
        ref_font = QFont(v["font"]); ref_font.setPixelSize(max(6, int(S * 0.62))); ref_font.setWeight(QFont.ExtraBold)
        inner = max(40.0, v["width"] - stripe - 2 * pad_h)
        flags = Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop
        text_h = QFontMetricsF(text_font).boundingRect(QRectF(0, 0, inner, 10000), flags, item["text"]).height()
        show_ref = v["show_ref"] and bool(item["ref"])
        ref_h = QFontMetricsF(ref_font).height() + S * 0.3 if show_ref else 0.0
        bounds = QRectF(v["x"], v["y"], v["width"], 2 * pad_v + text_h + ref_h)
        back = QColor(v["bg"]); back.setAlphaF(v["opacity"] / 100)
        p.setPen(Qt.NoPen); p.setBrush(back)
        p.drawRoundedRect(bounds, 12, 12)
        p.fillRect(QRectF(bounds.left(), bounds.top(), stripe, bounds.height()), QColor(v["accent"]))
        left = bounds.left() + stripe + pad_h
        p.setFont(text_font); p.setPen(QColor(v["fg"]))
        p.drawText(QRectF(left, bounds.top() + pad_v, inner, text_h + 4), flags, item["text"])
        if show_ref:
            p.setFont(ref_font); p.setPen(QColor(v["ref_fg"]))
            p.drawText(QRectF(left, bounds.top() + pad_v + text_h + S * 0.3, inner, ref_h), Qt.AlignLeft | Qt.AlignTop, item["ref"])
        self.hit["verse"] = bounds
        self.draw_handle(p, bounds)

    def draw_titles(self, p):
        """Acá las tarjetas se ven siempre; al aire entran y salen según la pestaña Títulos.
        Si "a continuación" tiene diseño propio se dibujan las dos, cada una en su lugar."""
        t = self.title

        def first(phrases):
            return phrases[0] if phrases else ""
        own = t.get("next_look")
        if t["show_now"] or not t["show_next"]:
            self.draw_title(p, t, t["now"] or tr("title_sample"), first(t["now_phrases"]), "title")
        if t["show_next"] and (own or not t["show_now"]):
            look = dict(t, **own) if own else t
            self.draw_title(p, look, t["next"] or tr("title_next"), first(t["next_phrases"]), "title_next" if own else "title")

    def draw_title(self, p, t, name, phrase, hit_key):
        """Mismo armado que la página para los cuatro estilos."""
        N, P = float(t["name_size"]), float(t["phrase_size"])
        name_font = QFont(t["font"]); name_font.setPixelSize(int(N)); name_font.setWeight(QFont.ExtraBold)
        phrase_font = QFont(t["font"]); phrase_font.setPixelSize(int(P)); phrase_font.setWeight(QFont.Bold)
        if t["uppercase"]:
            name_font.setCapitalization(QFont.AllUppercase); phrase_font.setCapitalization(QFont.AllUppercase)
        name_w = QFontMetricsF(name_font).horizontalAdvance(name)
        phrase_w = QFontMetricsF(phrase_font).horizontalAdvance(phrase) if phrase else 0.0
        name_h, phrase_h = N * 1.15, P * 1.15
        back = QColor(t["name_bg"]); back.setAlphaF(t["opacity"] / 100)
        x, y = float(t["x"]), float(t["y"])
        p.setPen(Qt.NoPen)

        def write(rect, font, color, value, shadow=False):
            p.setFont(font)
            if shadow:
                p.setPen(QColor(0, 0, 0, 170)); p.drawText(rect.translated(0, 3), Qt.AlignVCenter | Qt.AlignLeft, value)
            p.setPen(QColor(color)); p.drawText(rect, Qt.AlignVCenter | Qt.AlignLeft, value)
            p.setPen(Qt.NoPen)

        preset = t["preset"]
        if preset == "stripe":
            stripe, pad_v, pad_h = round(N * 0.2), N * 0.25, N * 0.5
            bounds = QRectF(x, y, stripe + 2 * pad_h + max(name_w, phrase_w), 2 * pad_v + name_h + (phrase_h if phrase else 0))
            p.fillRect(bounds, back); p.fillRect(QRectF(x, y, stripe, bounds.height()), QColor(t["accent"]))
            lines = [(name, name_font, t["name_fg"], name_h)] + ([(phrase, phrase_font, t["phrase_bg"], phrase_h)] if phrase else [])
            top = y + pad_v
            for value, font, color, height in (lines if t["phrase_below"] else lines[::-1]):
                write(QRectF(x + stripe + pad_h, top, bounds.width(), height), font, color, value)
                top += height
        elif preset == "minimal":
            bar = max(4, round(N * 0.1))
            name_block, phrase_block = name_h + N * 0.1 + bar, (phrase_h + P * 0.3 if phrase else 0)
            bounds = QRectF(x, y, max(name_w, phrase_w), name_block + phrase_block)
            name_top = y if t["phrase_below"] else y + phrase_block
            phrase_top = y + name_block if t["phrase_below"] else y
            write(QRectF(x, name_top, name_w + 4, name_h), name_font, t["name_fg"], name, shadow=True)
            p.fillRect(QRectF(x, name_top + name_h + N * 0.1, name_w, bar), QColor(t["accent"]))
            if phrase:
                write(QRectF(x, phrase_top + P * 0.15, phrase_w + 4, phrase_h), phrase_font, t["phrase_bg"], phrase, shadow=True)
        elif preset == "inline":
            height = name_h + N * 0.4
            tag_w = phrase_w + P * 1.4 if phrase else 0.0
            bounds = QRectF(x, y, tag_w + name_w + N, height)
            if phrase:
                p.fillRect(QRectF(x, y, tag_w, height), QColor(t["phrase_bg"]))
                write(QRectF(x + P * 0.7, y, phrase_w + 4, height), phrase_font, t["phrase_fg"], phrase)
            p.fillRect(QRectF(x + tag_w, y, name_w + N, height), back)
            write(QRectF(x + tag_w + N * 0.5, y, name_w + 4, height), name_font, t["name_fg"], name)
        else:
            stripe = round(N * 0.16)
            name_box = QRectF(0, 0, stripe + name_w + N, name_h + N * 0.44)
            phrase_box = QRectF(0, 0, phrase_w + P * 1.4, phrase_h + P * 0.5) if phrase else QRectF()
            name_top = y if t["phrase_below"] else y + phrase_box.height()
            phrase_top = y + name_box.height() if t["phrase_below"] else y
            bounds = QRectF(x, y, max(name_box.width(), phrase_box.width()), name_box.height() + phrase_box.height())
            p.fillRect(QRectF(x, name_top, name_box.width(), name_box.height()), back)
            p.fillRect(QRectF(x, name_top, stripe, name_box.height()), QColor(t["accent"]))
            write(QRectF(x + stripe + N * 0.5, name_top, name_w + 4, name_box.height()), name_font, t["name_fg"], name)
            if phrase:
                p.fillRect(QRectF(x, phrase_top, phrase_box.width(), phrase_box.height()), QColor(t["phrase_bg"]))
                write(QRectF(x + P * 0.7, phrase_top, phrase_w + 4, phrase_box.height()), phrase_font, t["phrase_fg"], phrase)
        self.hit[hit_key] = bounds
        self.draw_handle(p, bounds)


class FrameWindow(QWidget):
    """Ventana aparte con el cuadro completo, grande, para ubicar con el mouse
    el logo, el clima y el título. Dentro de la app no hay alto para eso."""
    closed = Signal()

    def __init__(self, parent):
        super().__init__(parent, Qt.Window)
        self.setWindowTitle(f"{APP_NAME} · {tr('full_frame')}")
        self.setStyleSheet("background:#080b0f;")
        layout = QVBoxLayout(self); layout.setContentsMargins(0, 0, 0, 0)
        self.preview = TickerPreview(); self.preview.set_full(True); layout.addWidget(self.preview)
        self.resize(1120, 630)

    def closeEvent(self, event):
        self.closed.emit()
        super().closeEvent(event)


class FeedDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(tr("new_source")); self.setModal(True); self.setMinimumWidth(540)
        layout = QVBoxLayout(self); layout.setContentsMargins(20, 20, 20, 18); layout.setSpacing(16)
        form = QFormLayout(); form.setVerticalSpacing(10); form.setHorizontalSpacing(14)
        self.name_entry = QLineEdit(); self.url_entry = QLineEdit(); self.url_entry.setPlaceholderText("https://…/rss.xml")
        self.lang_combo = QComboBox()
        for code, label in (("es", "Español"), ("en", "English"), ("pt", "Português")):
            self.lang_combo.addItem(label, code)
        browse = QPushButton(tr("browse")); browse.clicked.connect(self.browse)
        source = QHBoxLayout(); source.setSpacing(8); source.addWidget(self.url_entry, 1); source.addWidget(browse)
        form.addRow(tr("name"), self.name_entry); form.addRow(tr("url"), source); form.addRow(tr("language"), self.lang_combo)
        layout.addLayout(form)
        hint = QLabel(tr("feed_hint")); hint.setObjectName("hint"); hint.setWordWrap(True); layout.addWidget(hint)
        row = QHBoxLayout(); row.addStretch()
        cancel = QPushButton(tr("cancel")); cancel.clicked.connect(self.reject); row.addWidget(cancel)
        ok = QPushButton(tr("add")); ok.setObjectName("primary"); ok.setDefault(True); ok.clicked.connect(self.check); row.addWidget(ok)
        layout.addLayout(row)

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("pick_feed"), "", tr("feed_filter"))
        if path:
            self.url_entry.setText(str(Path(path)))
            if not self.name_entry.text().strip():
                self.name_entry.setText(Path(path).stem)

    def check(self):
        url = self.url_entry.text().strip()
        if not engine.feed_file(url) and not url.lower().startswith(("http://", "https://")):
            QMessageBox.warning(self, tr("new_source"), tr("bad_url"))
            return
        self.accept()

    def feed(self):
        url = self.url_entry.text().strip()
        local = engine.feed_file(url)
        return {"name": self.name_entry.text().strip() or (local.stem if local else QUrl(url).host()), "lang": self.lang_combo.currentData(), "url": url, "enabled": True}


class TopoProTitles(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.setWindowIcon(QIcon(str(asset_path("titles"))))
        self.config = engine.load_config()
        self.config["lista"] = engine.ACTIVE_LIST   # este proceso es el Titles de esa lista
        self.update_title()
        self.headlines = engine.load_cache()
        self.logo_media = {key: self.config["logo"][key] for key in ("kind", "dir", "files", "name")}
        self.weather_place = {key: self.config["weather"][key] for key in ("city", "lat", "lon")}
        self.weather = engine.stored_weather(self.config)
        self.weather_key = self.weather_request_key(self.config) if self.weather else None
        self.tasks: set[Task] = set()
        self.refreshing = False
        self.loading = True
        self.quitting = False
        self.tray_notified = False
        self.vmix_connected = None
        self.vmix_busy = False
        self.vmix_inputs: list[dict[str, str]] = []
        self.vmix_program = None   # lo que vMix tiene al aire, por si Playout no está emitiendo
        # Diseño de cada tarjeta; los controles de la pestaña muestran el de look_target.
        self.title_looks = {"now": {key: self.config["title"][key] for key in engine.TITLE_LOOK_KEYS},
                            "next": dict(self.config["title"]["next_look"])}
        self.look_target = "now"
        self.on_air = self.config["on_air"]   # el operador lo quiere al aire
        self.playout_program = None
        self.restoring = False
        self.reload_tried = False
        # Publicidad en L: qué le pidió Titles al motor y qué tiró el operador a mano.
        self.lbar_on_key = None      # salida que Titles puso al aire (None = Titles no tiene una L puesta)
        self.lbar_shown = None       # {"name", "until"} de la que está al aire
        self.lbar_manual = None      # {"key", "item", "until"} tirada con Al aire ahora
        self.lbar_skip = None        # salida programada que el operador sacó: no vuelve a entrar
        self.lbar_busy = False
        self.lbar_retry_at = 0.0
        self.mixer_native_lbar = True  # el mezclador tiene LBarIn (motor de TopoPro, puente OBS); vMix no
        self.lbar_emulated = None      # la L de vMix: {"key", "src", "kind", "rect", "ms"} (la dibuja la página)
        # Publicidad con video: Titles decide cuándo sale; la página la pasa.
        self.ad_planner = engine.AdPlanner()
        self.ad_last = None          # {"name", "time"} de la última que se mandó a la página
        # Zoom: qué muestra la página y qué input achicó Titles en el mezclador.
        self.zoom_state = {"on": False, "item": None, "index": 0}
        self.zoom_on_key = None      # salida al aire (manual o de la programación); None = sin zoom
        self.zoom_manual = None      # {"key", "item"} tirado con Al aire ahora (queda hasta Sacar)
        self.zoom_skip = None        # salida programada que el operador sacó
        self.zoom_input = None       # input que Titles tiene achicado
        self.zoom_frame_sent = None
        self.zoom_ms_on_air = None   # animación del que está puesto (la L tiene la suya): se usa también al sacarlo
        self.zoom_busy = False
        self.zoom_resync = False
        self.zoom_content_key = None   # input del mezclador que Titles puso en el recuadro de contenido
        self.handoff = None            # empalme en curso: {"info", "saliente", "entrante", "name"}
        self.handoff_armed = None      # cambio de Playout para el que ya se programó el empalme
        self.handoff_written = 0.0     # última vez que se le avisó a Playout (lo renueva cada pocos segundos)
        # Placa de pronóstico: lo tirado a mano, la salida programada que el operador sacó y la lectura.
        self.wxb_manual = None         # {"key", "until"} (until None = hasta Sacar)
        self.wxb_skip = None
        self.wxb_row = None            # filas "Mapa de clima" de Playout al aire: {"key", "until"}
        self.wxb_busy = False
        self.wxb_read_key = None       # unidad y ciudades de la última lectura
        self.wxb_next_read = 0.0
        # Bolsa: lo mismo para la placa de cotizaciones (y su lectura, que también usa el ticker).
        self.mkt_manual = None
        self.mkt_skip = None
        self.mkt_busy = False
        self.mkt_read_key = None
        self.mkt_next_read = 0.0

        # Guardado diferido: cada cambio de diseño llega solo a vMix sin tocar nada.
        self.apply_timer = QTimer(self); self.apply_timer.setSingleShot(True); self.apply_timer.setInterval(600)
        self.apply_timer.timeout.connect(self.apply_changes)
        # La actualización periódica no interrumpe el titular que está pasando; la que pide el operador, sí.
        self.refresh_timer = QTimer(self); self.refresh_timer.timeout.connect(lambda: self.refresh_news(now=False))
        self.feeds_timer = QTimer(self); self.feeds_timer.setSingleShot(True); self.feeds_timer.setInterval(700)
        self.feeds_timer.timeout.connect(lambda: self.refresh_news())
        self.last_feeds_key = self.feeds_key(self.config)
        self.refresh_again = False
        self.vmix_timer = QTimer(self); self.vmix_timer.setInterval(5000); self.vmix_timer.timeout.connect(self.poll_vmix)

        self.setStyleSheet(qt_style("titles") + self.stylesheet(ui_icons()))
        self.build_ui()
        self.fill_from_config()
        self.loading = False
        qt_fit_to_screen(self, 1240, 820)
        self.update_preview()
        self.show_list_warning()
        self.build_tray()
        self.restart_refresh_timer()
        self.vmix_timer.start()
        self.program_timer = QTimer(self); self.program_timer.setInterval(1000); self.program_timer.timeout.connect(self.poll_program)
        self.program_timer.start()
        QTimer.singleShot(300, self.refresh_news)
        QTimer.singleShot(500, self.poll_vmix)
        QTimer.singleShot(800, self.convert_old_ads)
        self.zoom_keys = ZoomKeys(self)
        QApplication.instance().installEventFilter(self.zoom_keys)
        self.write_zoom_state()   # si Titles se cerró con el zoom al aire, la página no lo deja puesto
        engine.set_wxboard_on(None)
        self.write_wxboard_state()   # lo mismo con la placa de pronóstico
        engine.set_board_on("markets", None)
        self.write_markets_state()   # y con la de bolsa

    # ------------------------------------------------------------ interfaz
    def build_ui(self):
        central = QWidget(); central.setObjectName("root"); self.setCentralWidget(central)
        root = QVBoxLayout(central); root.setContentsMargins(20, 18, 20, 18); root.setSpacing(14)
        root.addLayout(self.build_header())
        body = QHBoxLayout(); body.setSpacing(14)
        body.addWidget(self.build_left())
        body.addLayout(self.build_right(), 1)
        root.addLayout(body, 1)
        root.addLayout(self.build_actions())

    def build_header(self):
        row = QHBoxLayout(); row.setSpacing(12)
        logo = QLabel(); logo.setObjectName("brandLogo"); logo.setFixedSize(52, 52); logo.setAlignment(Qt.AlignCenter)
        logo.setPixmap(QPixmap(str(asset_path("titles"))).scaled(44, 44, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        row.addWidget(logo)
        title = QLabel("TopoPro"); title.setObjectName("title"); row.addWidget(title)
        subtitle = QLabel("TITLES"); subtitle.setObjectName("subtitle"); row.addWidget(subtitle)
        row.addStretch()
        self.status = QLabel(tr("status_ready")); self.status.setObjectName("status"); row.addWidget(self.status)
        # Por qué lista del Playout salen los gráficos: su vMix u OBS y su programa al aire.
        row.addWidget(self.field(tr("list_out")))
        self.list_combo = QComboBox(); self.list_combo.setToolTip(tr("list_out_tip"))
        for number, name in engine.list_names().items():
            self.list_combo.addItem(name, number)
        self.list_combo.setMinimumWidth(150)
        self.list_combo.currentIndexChanged.connect(self.list_changed)
        row.addWidget(self.list_combo)
        self.vmix_pill = QLabel(); self.vmix_pill.setObjectName("pill"); row.addWidget(self.vmix_pill)
        self.set_vmix_state(False)
        return row

    @staticmethod
    def card(title, note=""):
        frame = QFrame(); frame.setObjectName("card")
        layout = QVBoxLayout(frame); layout.setContentsMargins(16, 14, 16, 16); layout.setSpacing(10)
        head = QHBoxLayout(); head.setSpacing(10)
        label = QLabel(title); label.setObjectName("cardTitle"); head.addWidget(label)
        if note:
            hint = QLabel(note); hint.setObjectName("hint"); head.addWidget(hint)
        head.addStretch()
        layout.addLayout(head)
        return frame, layout, head

    @staticmethod
    def form():
        form = QFormLayout(); form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        form.setHorizontalSpacing(14); form.setVerticalSpacing(8); form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        return form

    @staticmethod
    def field(text):
        label = QLabel(text); label.setObjectName("field")
        return label

    @staticmethod
    def compact(combo):
        """Que el combo no fuerce el ancho de la ventana por su opción más larga."""
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(10)
        return combo

    def stepper(self, low, high, suffix="", step=1, narrow=False):
        widget = Stepper(low, high, suffix, step, narrow)
        widget.valueChanged.connect(self.changed)
        return widget

    def toggle(self, text):
        widget = Toggle(text)
        widget.toggled.connect(self.changed)
        return widget

    def build_left(self):
        column = QWidget(); column.setFixedWidth(318)
        layout = QVBoxLayout(column); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(14)

        card, box, head = self.card(tr("sources"))
        add = QPushButton(tr("add")); add.setObjectName("small"); add.clicked.connect(self.add_feed); head.addWidget(add)
        remove = QPushButton(tr("remove")); remove.setObjectName("small"); remove.clicked.connect(self.remove_feed); head.addWidget(remove)
        self.feed_list = QListWidget(); self.feed_list.itemChanged.connect(self.changed); box.addWidget(self.feed_list)
        layout.addWidget(card, 1)

        card, box, _ = self.card(tr("own_messages"))
        self.messages_edit = QPlainTextEdit(); self.messages_edit.setFixedHeight(76); self.messages_edit.setPlaceholderText(tr("own_hint"))
        self.messages_edit.textChanged.connect(self.changed); box.addWidget(self.messages_edit)
        layout.addWidget(card)

        card, box, _ = self.card(tr("update"))
        form = self.form()
        self.refresh_spin = self.stepper(2, 240, tr("minutes")); form.addRow(self.field(tr("every")), self.refresh_spin)
        self.per_feed_spin = self.stepper(1, 30); form.addRow(self.field(tr("per_source")), self.per_feed_spin)
        self.max_total_spin = self.stepper(1, 200, step=5); form.addRow(self.field(tr("max_total")), self.max_total_spin)
        box.addLayout(form)
        layout.addWidget(card)
        return column

    def build_right(self):
        layout = QVBoxLayout(); layout.setSpacing(14)
        card, box, head = self.card(tr("preview"), tr("preview_note"))
        browser = QPushButton(tr("open_browser")); browser.setObjectName("small"); browser.clicked.connect(self.open_browser); head.addWidget(browser)
        self.full_button = QPushButton(tr("full_frame")); self.full_button.setObjectName("small"); self.full_button.setCheckable(True)
        head.insertWidget(head.count() - 1, self.full_button)
        self.preview = TickerPreview(); box.addWidget(self.preview, 1)
        self.frame_window = None
        self.full_button.toggled.connect(self.toggle_frame)
        self.preview.moved.connect(self.element_moved)
        layout.addWidget(card, 1)

        self.tabs = QTabWidget(); self.tabs.setDocumentMode(False)
        self.tabs.addTab(self.build_design_tab(), tr("tab_design"))
        self.tabs.addTab(self.build_logo_tab(), tr("tab_logo"))
        self.tabs.addTab(self.build_title_tab(), tr("tab_title"))
        self.tabs.addTab(self.build_verse_tab(), tr("tab_verse"))
        self.free_page = self.build_free_tab()
        self.tabs.addTab(self.free_page, tr("tab_free"))
        self.tabs.addTab(self.build_lbar_tab(), tr("tab_lbar"))
        self.ads_page = self.build_ads_tab()
        self.tabs.addTab(self.ads_page, tr("tab_ads"))
        self.tabs.addTab(self.build_zoom_tab(), tr("tab_zoom"))
        self.tabs.addTab(self.build_wxboard_tab(), tr("tab_wxboard"))
        self.tabs.addTab(self.build_markets_tab(), tr("tab_markets"))
        self.tabs.addTab(self.build_vmix_tab(), tr("tab_vmix"))
        # El título libre y el anuncio con video se ven sólo en su pestaña.
        self.tabs.currentChanged.connect(lambda _index: self.update_preview())
        layout.addWidget(self.tabs)
        return layout

    def group(self, title):
        column = QVBoxLayout(); column.setSpacing(8)
        label = QLabel(title); label.setObjectName("group"); column.addWidget(label)
        form = self.form(); column.addLayout(form); column.addStretch()
        return column, form

    def build_design_tab(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(18, 16, 18, 16); layout.setSpacing(14)
        self.color_buttons = {key: ColorButton(engine.DEFAULT_STYLE[key]) for key in ("label_bg", "label_fg", "bar_bg", "text_fg", "source_fg")}
        for button in self.color_buttons.values():
            button.changed.connect(self.changed)
        columns = QHBoxLayout(); columns.setSpacing(22)

        column, form = self.group(tr("group_label"))
        self.label_entry = QLineEdit(); self.label_entry.setMaxLength(40); self.label_entry.textChanged.connect(self.changed)
        form.addRow(self.field(tr("label")), self.label_entry)
        form.addRow(self.field(tr("background")), self.color_buttons["label_bg"])
        form.addRow(self.field(tr("color")), self.color_buttons["label_fg"])
        columns.addLayout(column, 1)

        column, form = self.group(tr("group_bar"))
        self.height_spin = self.stepper(30, 200, " px", 2); self.margin_spin = self.stepper(0, 400, " px", 4)
        self.opacity_spin = self.stepper(0, 100, " %", 5); self.speed_spin = self.stepper(20, 600, " px/s", 10)
        form.addRow(self.field(tr("background")), self.color_buttons["bar_bg"])
        form.addRow(self.field(tr("opacity")), self.opacity_spin)
        form.addRow(self.field(tr("height")), self.height_spin)
        form.addRow(self.field(tr("margin")), self.margin_spin)
        form.addRow(self.field(tr("speed")), self.speed_spin)
        columns.addLayout(column, 1)

        column, form = self.group(tr("group_text"))
        self.font_combo = QFontComboBox(); self.compact(self.font_combo); self.font_combo.currentFontChanged.connect(self.changed)
        self.size_spin = self.stepper(14, 90, " px")
        self.separator_entry = QLineEdit(); self.separator_entry.setMaxLength(6); self.separator_entry.textChanged.connect(self.changed)
        form.addRow(self.field(tr("font")), self.font_combo)
        form.addRow(self.field(tr("size")), self.size_spin)
        form.addRow(self.field(tr("color")), self.color_buttons["text_fg"])
        form.addRow(self.field(tr("source_fg")), self.color_buttons["source_fg"])
        form.addRow(self.field(tr("separator")), self.separator_entry)
        columns.addLayout(column, 1)
        layout.addLayout(columns)

        toggles = QHBoxLayout(); toggles.setSpacing(28)
        self.source_check = self.toggle(tr("show_source")); self.clock_check = self.toggle(tr("show_clock")); self.upper_check = self.toggle(tr("uppercase"))
        for widget in (self.source_check, self.clock_check, self.upper_check):
            toggles.addWidget(widget)
        self.clock_check.toggled.connect(self.update_clock_controls)
        # Reloj que va cambiando por la hora de las ciudades de la pestaña Clima.
        self.clock_rotate = self.toggle(tr("clock_rotate")); self.clock_rotate.setToolTip(tr("clock_rotate_tip"))
        self.clock_rotate.toggled.connect(self.update_clock_controls)
        self.clock_rotate_seconds = self.stepper(2, 600, " s", 1, narrow=True); self.clock_rotate_seconds.setToolTip(tr("clock_rotate_tip"))
        toggles.addWidget(self.clock_rotate); toggles.addWidget(self.clock_rotate_seconds)
        # El reloj va en una fila: una cuarta columna no entra en el ancho de la ventana.
        clock_row = QHBoxLayout(); clock_row.setSpacing(12)
        heading = QLabel(tr("group_clock")); heading.setObjectName("group"); clock_row.addWidget(heading)
        self.clock_position = self.compact(QComboBox())
        for position in engine.CLOCK_POSITIONS:
            self.clock_position.addItem(tr("clock_pos_bar" if position == "bar" else "pos_free"), position)
        self.clock_position.currentIndexChanged.connect(self.position_changed)
        self.clock_x = self.stepper(0, 1900, " px", 4, narrow=True); self.clock_y = self.stepper(0, 1060, " px", 4, narrow=True)
        self.clock_size = self.stepper(14, 300, " px", 2, narrow=True); self.clock_opacity = self.stepper(0, 100, " %", 5, narrow=True)
        clock_row.addWidget(self.clock_position, 2)
        clock_row.addWidget(self.field("X  /  Y")); clock_row.addWidget(self.pair(self.clock_x, self.clock_y), 3)
        clock_row.addWidget(self.field(tr("size") + "  /  " + tr("opacity"))); clock_row.addWidget(self.pair(self.clock_size, self.clock_opacity), 3)
        toggles.addStretch()
        layout.addLayout(toggles)
        layout.addLayout(clock_row)
        # Horas de otros lugares para el reloj que va cambiando (no hace falta el clima).
        zones_row = QHBoxLayout(); zones_row.setSpacing(8)
        heading = QLabel(tr("group_zones")); heading.setObjectName("group"); zones_row.addWidget(heading)
        self.zone_search = QLineEdit(); self.zone_search.setPlaceholderText(tr("zones_search_ph"))
        self.zone_search.returnPressed.connect(self.search_zone); zones_row.addWidget(self.zone_search, 2)
        search = QPushButton(tr("weather_search")); search.setObjectName("small"); search.clicked.connect(self.search_zone); zones_row.addWidget(search)
        self.zone_results = self.compact(QComboBox()); self.zone_results.setVisible(False); zones_row.addWidget(self.zone_results, 2)
        add = QPushButton(tr("cities_add")); add.setObjectName("small"); add.clicked.connect(self.add_zone); zones_row.addWidget(add)
        self.zone_list = self.compact(QComboBox()); self.zone_list.setToolTip(tr("zones_tip")); zones_row.addWidget(self.zone_list, 2)
        remove = QPushButton(tr("cities_remove")); remove.setObjectName("small"); remove.clicked.connect(self.remove_zone); zones_row.addWidget(remove)
        layout.addLayout(zones_row)
        # Diseño propio del cliente: una imagen o un video en lugar del color de la barra, o la pantalla entera.
        self.skin_media = {"skin": "", "skin_kind": "", "skin_name": ""}
        skin_row = QHBoxLayout(); skin_row.setSpacing(8)
        heading = QLabel(tr("group_skin")); heading.setObjectName("group"); skin_row.addWidget(heading)
        self.skin_label = QLabel(tr("skin_none")); self.skin_label.setObjectName("hint")
        self.skin_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred); skin_row.addWidget(self.skin_label, 2)
        pick = QPushButton(tr("wxb_bg_pick")); pick.setObjectName("small"); pick.clicked.connect(self.pick_skin); skin_row.addWidget(pick)
        self.skin_remove = QPushButton(tr("wxb_bg_remove")); self.skin_remove.setObjectName("small")
        self.skin_remove.clicked.connect(self.remove_skin); skin_row.addWidget(self.skin_remove)
        self.skin_mode = self.compact(QComboBox())
        for mode in engine.SKIN_MODES:
            self.skin_mode.addItem(tr("skin_mode_" + mode), mode)
        self.skin_mode.currentIndexChanged.connect(self.changed)
        self.skin_mode.currentIndexChanged.connect(self.update_skin_controls)
        skin_row.addWidget(self.skin_mode, 2)
        skin_row.addWidget(self.field(tr("skin_box")))
        self.skin_box = {}
        for part, low, high in (("x", 0, 1880), ("y", 0, 1040), ("w", 40, 1920), ("h", 40, 1080)):
            self.skin_box[part] = self.stepper(low, high, "", 2, narrow=True)
            skin_row.addWidget(self.skin_box[part], 1)
        layout.addLayout(skin_row)
        hint = QLabel(tr("skin_hint")); hint.setObjectName("hint"); hint.setWordWrap(True); layout.addWidget(hint)
        layout.addStretch()
        return page

    def pick_skin(self):
        patterns = " ".join("*" + extension for extension in sorted(engine.WXBOARD_PHOTO_EXT | engine.AD_SOURCE_EXT - engine.LOGO_IMAGE_EXT))
        path, _ = QFileDialog.getOpenFileName(self, tr("skin_title"), "", f"{tr('wxb_media_filter')} ({patterns})")
        if not path:
            return
        self.set_status(tr("wxb_bg_copying", name=Path(path).name))

        def done(media):
            self.skin_media = media
            self.changed()
            self.update_skin_controls()
            engine.prune_ticker_skin(self.config)
            self.set_status(tr("status_ready"))
        self.run_task(lambda: engine.import_ticker_skin(Path(path)), done,
                      lambda error: self.set_status(tr("wxb_import_failed", error=error[:110]), error=True))

    def remove_skin(self):
        self.skin_media = {"skin": "", "skin_kind": "", "skin_name": ""}
        self.changed()
        self.update_skin_controls()
        engine.prune_ticker_skin(self.config)

    def update_skin_controls(self, *_args):
        """Sin diseño propio no hay modo; el rectángulo del texto, sólo con la pantalla entera. El color y la
        opacidad de la barra no cuentan con un diseño puesto."""
        has_skin = bool(self.skin_media["skin"])
        self.skin_label.setText(self.skin_media["skin_name"] or tr("skin_none"))
        self.skin_remove.setEnabled(has_skin); self.skin_mode.setEnabled(has_skin)
        frame = has_skin and self.skin_mode.currentData() == "frame"
        for stepper in self.skin_box.values():
            stepper.setEnabled(frame)
        self.color_buttons["bar_bg"].setEnabled(not has_skin); self.opacity_spin.setEnabled(not has_skin)
        self.height_spin.setEnabled(not frame); self.margin_spin.setEnabled(not frame)

    def fill_zones(self, zones):
        self.zone_list.clear()
        for zone in zones:
            self.zone_list.addItem(self.zone_text(zone), zone)
        if not zones:
            self.zone_list.addItem(tr("zones_none"), None)

    @staticmethod
    def zone_text(zone):
        return f"{zone['label']}  ·  {TopoProTitles.zone_now(zone['tz'])}"

    @staticmethod
    def zone_now(tz):
        return TickerPreview.zone_time(tz)

    def collect_zones(self):
        return [self.zone_list.itemData(i) for i in range(self.zone_list.count()) if self.zone_list.itemData(i)]

    def search_zone(self):
        query = self.zone_search.text().strip()
        if len(query) < 2:
            return
        language = self.weather_lang.currentData()
        self.set_status(tr("weather_wait"))

        def found(cities):
            cities = [city for city in cities if city.get("tz")]
            self.zone_results.clear()
            self.zone_results.setVisible(bool(cities))
            if not cities:
                self.set_status(tr("weather_not_found"), error=True)
                return
            for city in cities:
                self.zone_results.addItem(city["label"], city)
            self.set_status(tr("zones_found"))
        self.run_task(lambda: engine.search_city(query, language), found)

    def add_zone(self):
        city = self.zone_results.currentData() if self.zone_results.count() else None
        if not city:
            self.search_zone()
            return
        zones = self.collect_zones()
        if len(zones) >= engine.MAX_WEATHER_CITIES:
            self.set_status(tr("cities_full", n=engine.MAX_WEATHER_CITIES), error=True)
            return
        zones.append({"label": city["city"], "tz": city["tz"]})
        self.fill_zones(zones)
        self.zone_list.setCurrentIndex(len(zones) - 1)
        if self.clock_check.isChecked() and not self.clock_rotate.isChecked():
            self.clock_rotate.setChecked(True)   # para eso la agregó: que el reloj empiece a pasar por las horas
        self.changed()
        self.set_status(tr("cities_added", name=city["city"]))

    def remove_zone(self):
        index = self.zone_list.currentIndex()
        if self.zone_list.itemData(index) is None:
            return
        zones = self.collect_zones()
        del zones[index]
        self.fill_zones(zones)
        self.changed()

    def build_logo_tab(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(18, 16, 18, 16); layout.setSpacing(14)
        columns = QHBoxLayout(); columns.setSpacing(22)

        left = QVBoxLayout(); left.setSpacing(10)
        self.logo_check = self.toggle(tr("logo_enable")); left.addWidget(self.logo_check)
        self.logo_info = QLabel(tr("logo_none")); self.logo_info.setObjectName("value"); self.logo_info.setWordWrap(True); left.addWidget(self.logo_info)
        buttons = QHBoxLayout(); buttons.setSpacing(8)
        file_button = QPushButton(tr("logo_file")); file_button.clicked.connect(self.pick_logo_files); buttons.addWidget(file_button)
        folder_button = QPushButton(tr("logo_sequence")); folder_button.clicked.connect(self.pick_logo_folder); buttons.addWidget(folder_button)
        self.logo_remove = QPushButton(tr("remove")); self.logo_remove.clicked.connect(self.remove_logo); buttons.addWidget(self.logo_remove)
        buttons.addStretch()
        left.addLayout(buttons)
        left.addStretch()
        columns.addLayout(left, 1)

        form = self.form()
        self.logo_position = self.compact(QComboBox())
        for position in engine.LOGO_POSITIONS:
            self.logo_position.addItem(tr("pos_" + position), position)
        self.logo_position.currentIndexChanged.connect(self.position_changed)
        self.logo_height = self.stepper(16, 600, " px", 2); self.logo_margin = self.stepper(0, 400, " px", 2); self.logo_fps = self.stepper(1, 60, " fps")
        self.logo_x = self.stepper(0, 1900, " px", 4); self.logo_y = self.stepper(0, 1060, " px", 4)
        self.logo_loop = self.toggle(tr("logo_loop"))
        form.addRow(self.field(tr("logo_position")), self.logo_position)
        form.addRow(self.field("X  /  Y"), self.pair(self.logo_x, self.logo_y))
        self.logo_opacity = self.stepper(0, 100, " %", 5)
        form.addRow(self.field(tr("height") + "  /  " + tr("opacity")), self.pair(self.logo_height, self.logo_opacity))
        form.addRow(self.field(tr("logo_margin")), self.logo_margin)
        form.addRow(self.field(tr("logo_fps")), self.logo_fps)
        form.addRow(self.field(""), self.logo_loop)
        columns.addLayout(form, 1)
        layout.addLayout(columns)
        hint = QLabel(tr("logo_formats", max=engine.MAX_SEQUENCE_FRAMES)); hint.setObjectName("hint"); hint.setWordWrap(True); layout.addWidget(hint)
        layout.addStretch()
        return page

    @staticmethod
    def pair(first, second):
        box = QWidget(); row = QHBoxLayout(box); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(8)
        row.addWidget(first, 1); row.addWidget(second, 1)
        return box

    def build_weather_tab(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(18, 14, 18, 14); layout.setSpacing(10)
        top = QHBoxLayout(); top.setSpacing(8)
        stack = QStackedWidget()
        for index, key in enumerate(("weather_main", "cities_page")):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setCheckable(True); button.setAutoExclusive(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda _=False, i=index: stack.setCurrentIndex(i))
            top.addWidget(button)
        top.addStretch()
        layout.addLayout(top)
        stack.addWidget(self.build_weather_main())
        stack.addWidget(self.build_cities())
        layout.addWidget(stack, 1)
        return page

    def build_weather_main(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(14)
        columns = QHBoxLayout(); columns.setSpacing(22)

        left = QVBoxLayout(); left.setSpacing(10)
        self.weather_check = self.toggle(tr("weather_enable"))
        self.weather_animated = self.toggle(tr("weather_animated")); self.weather_animated.setToolTip(tr("weather_animated_tip"))
        first = QHBoxLayout(); first.setSpacing(22); first.addWidget(self.weather_check); first.addWidget(self.weather_animated); first.addStretch()
        left.addLayout(first)
        row = QHBoxLayout(); row.setSpacing(8)
        self.city_search = QLineEdit(); self.city_search.setPlaceholderText(tr("weather_search_ph")); self.city_search.returnPressed.connect(self.search_city)
        row.addWidget(self.city_search, 1)
        search = QPushButton(tr("weather_search")); search.clicked.connect(self.search_city); row.addWidget(search)
        left.addLayout(row)
        self.city_results = self.compact(QComboBox()); self.city_results.setVisible(False); self.city_results.activated.connect(self.city_chosen)
        left.addWidget(self.city_results)
        self.weather_info = QLabel(tr("weather_none")); self.weather_info.setObjectName("value"); left.addWidget(self.weather_info)
        self.weather_manual = Toggle(tr("weather_manual")); self.weather_manual.toggled.connect(self.manual_toggled); left.addWidget(self.weather_manual)
        self.manual_temp = self.stepper(-90, 140, "°")
        self.manual_condition = self.compact(QComboBox())
        language = engine.LANGUAGES.index(current_language())
        for group in engine.WEATHER_MANUAL_CODES:
            self.manual_condition.addItem(engine.WEATHER_TEXT[group][language], group)
        self.manual_condition.currentIndexChanged.connect(self.changed)
        left.addWidget(self.pair(self.manual_temp, self.manual_condition))
        toggles = QHBoxLayout(); toggles.setSpacing(22)
        self.weather_city_check = self.toggle(tr("weather_show_city")); self.weather_cond_check = self.toggle(tr("weather_show_cond"))
        toggles.addWidget(self.weather_city_check); toggles.addWidget(self.weather_cond_check); toggles.addStretch()
        left.addLayout(toggles)
        left.addStretch()
        columns.addLayout(left, 1)

        form = self.form()
        self.weather_name = QLineEdit(); self.weather_name.setMaxLength(60); self.weather_name.textChanged.connect(self.changed)
        self.weather_position = self.compact(QComboBox())
        for position in engine.WEATHER_POSITIONS:
            self.weather_position.addItem(tr("pos_" + position), position)
        self.weather_position.currentIndexChanged.connect(self.position_changed)
        self.weather_x = self.stepper(0, 1900, " px", 4); self.weather_y = self.stepper(0, 1060, " px", 4)
        self.weather_size = self.stepper(20, 160, " px", 2)
        self.weather_units = self.compact(QComboBox()); self.weather_units.addItem("°C", "c"); self.weather_units.addItem("°F", "f")
        self.weather_lang = self.compact(QComboBox())
        for code, label in (("es", "Español"), ("en", "English"), ("pt", "Português")):
            self.weather_lang.addItem(label, code)
        self.weather_units.currentIndexChanged.connect(self.changed); self.weather_lang.currentIndexChanged.connect(self.changed)
        form.addRow(self.field(tr("weather_name")), self.weather_name)
        form.addRow(self.field(tr("logo_position")), self.weather_position)
        form.addRow(self.field("X  /  Y"), self.pair(self.weather_x, self.weather_y))
        self.weather_opacity = self.stepper(0, 100, " %", 5)
        form.addRow(self.field(tr("size") + "  /  " + tr("opacity")), self.pair(self.weather_size, self.weather_opacity))
        self.weather_units.setToolTip(tr("weather_units")); self.weather_lang.setToolTip(tr("weather_lang"))
        form.addRow(self.field(tr("weather_units")), self.pair(self.weather_units, self.weather_lang))
        columns.addLayout(form, 1)
        layout.addLayout(columns)
        hint = QLabel(tr("weather_hint")); hint.setObjectName("hint"); hint.setWordWrap(True); layout.addWidget(hint)
        layout.addStretch()
        return page

    def build_cities(self):
        """Más ciudades: cada una en su recuadro con su clima y/o su hora local."""
        self.city_rows: list[dict] = []   # por fila de la tabla: el lugar (id, lat, lon, tz) y sus controles
        self.cities_key = None
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(8)
        row = QHBoxLayout(); row.setSpacing(8)
        self.cities_search = QLineEdit(); self.cities_search.setPlaceholderText(tr("cities_search_ph"))
        self.cities_search.returnPressed.connect(self.search_more_city)
        row.addWidget(self.cities_search, 1)
        search = QPushButton(tr("weather_search")); search.setObjectName("small"); search.clicked.connect(self.search_more_city); row.addWidget(search)
        self.cities_results = self.compact(QComboBox()); self.cities_results.setVisible(False); row.addWidget(self.cities_results, 1)
        add = QPushButton(tr("cities_add")); add.setObjectName("small"); add.clicked.connect(self.add_city); row.addWidget(add)
        remove = QPushButton(tr("cities_remove")); remove.setObjectName("small"); remove.clicked.connect(self.remove_city); row.addWidget(remove)
        layout.addLayout(row)
        rotate = QHBoxLayout(); rotate.setSpacing(8)
        self.cities_rotate = self.toggle(tr("cities_rotate")); self.cities_rotate.setToolTip(tr("cities_rotate_tip"))
        self.cities_rotate.toggled.connect(self.update_cities_controls)
        self.rotate_seconds = self.stepper(3, 600, " s", 1, narrow=True)
        self.rotate_x = self.stepper(0, 1900, "", 4, narrow=True); self.rotate_y = self.stepper(0, 1060, "", 4, narrow=True)
        rotate.addWidget(self.cities_rotate); rotate.addSpacing(8)
        rotate.addWidget(self.field(tr("cities_every"))); rotate.addWidget(self.rotate_seconds); rotate.addSpacing(8)
        rotate.addWidget(self.field("X  /  Y")); rotate.addWidget(self.rotate_x); rotate.addWidget(self.rotate_y)
        rotate.addStretch()
        layout.addLayout(rotate)
        table = self.cities_table = QTableWidget(0, 5)
        table.setHorizontalHeaderLabels([tr("cities_col_name"), tr("cities_col_weather"), tr("cities_col_time"), "X", "Y"])
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(40)
        table.setSelectionBehavior(QAbstractItemView.SelectRows); table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)   # que la tabla no agrande la pestaña
        table.setMinimumHeight(96)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column, width in ((1, 84), (2, 84), (3, 116), (4, 116)):
            header.setSectionResizeMode(column, QHeaderView.Fixed); table.setColumnWidth(column, width)
        layout.addWidget(table, 1)
        hint = QLabel(tr("cities_hint")); hint.setObjectName("hint"); hint.setWordWrap(True); layout.addWidget(hint)
        return page

    def add_city_row(self, city):
        table, row = self.cities_table, self.cities_table.rowCount()
        table.insertRow(row)
        name = QLineEdit(city["city"]); name.setMaxLength(60); name.textChanged.connect(self.changed)
        controls = {"place": {key: city[key] for key in ("id", "lat", "lon", "tz")}, "name": name,
                    "weather": self.toggle(""), "time": self.toggle(""),
                    "x": self.stepper(0, 1900, "", 4, narrow=True), "y": self.stepper(0, 1060, "", 4, narrow=True)}
        was_loading, self.loading = self.loading, True
        controls["weather"].setChecked(city["show_weather"]); controls["time"].setChecked(city["show_time"])
        controls["x"].setValue(city["x"]); controls["y"].setValue(city["y"])
        self.loading = was_loading
        table.setCellWidget(row, 0, name)
        for column, key in ((1, "weather"), (2, "time")):
            cell = QWidget(); box = QHBoxLayout(cell); box.setContentsMargins(0, 0, 0, 0)
            box.addWidget(controls[key], 0, Qt.AlignCenter)
            table.setCellWidget(row, column, cell)
        table.setCellWidget(row, 3, controls["x"]); table.setCellWidget(row, 4, controls["y"])
        self.city_rows.append(controls)
        self.update_cities_controls()

    def update_cities_controls(self, *_args):
        """Rotando hay un solo lugar (el de arriba); el X / Y de cada fila no cuenta."""
        rotate = self.cities_rotate.isChecked()
        for widget in (self.rotate_seconds, self.rotate_x, self.rotate_y):
            widget.setEnabled(rotate)
        for row in self.city_rows:
            row["x"].setEnabled(not rotate); row["y"].setEnabled(not rotate)

    def fill_cities(self, weather):
        self.cities_table.setRowCount(0)
        self.city_rows = []
        for city in weather["cities"]:
            self.add_city_row(city)
        was_loading, self.loading = self.loading, True
        self.cities_rotate.setChecked(weather["cities_rotate"]); self.rotate_seconds.setValue(weather["rotate_seconds"])
        self.rotate_x.setValue(weather["rotate_x"]); self.rotate_y.setValue(weather["rotate_y"])
        self.loading = was_loading
        self.update_cities_controls()

    def collect_cities(self):
        return [dict(row["place"], city=row["name"].text(), show_weather=row["weather"].isChecked(), show_time=row["time"].isChecked(),
                     x=row["x"].value(), y=row["y"].value()) for row in self.city_rows]

    def search_more_city(self):
        query = self.cities_search.text().strip()
        if len(query) < 2:
            return
        language = self.weather_lang.currentData()
        self.set_status(tr("weather_wait"))

        def found(cities):
            self.cities_results.clear()
            self.cities_results.setVisible(bool(cities))
            if not cities:
                self.set_status(tr("weather_not_found"), error=True)
                return
            for city in cities:
                self.cities_results.addItem(city["label"], city)
            self.set_status(tr("status_ready"))
        self.run_task(lambda: engine.search_city(query, language), found)

    def add_city(self):
        city = self.cities_results.currentData() if self.cities_results.count() else None
        if not city:
            self.search_more_city()
            return
        if len(self.city_rows) >= engine.MAX_WEATHER_CITIES:
            self.set_status(tr("cities_full", n=engine.MAX_WEATHER_CITIES), error=True)
            return
        # Cada una nueva, un poco más abajo que la anterior, para que no queden encimadas.
        last = self.city_rows[-1] if self.city_rows else None
        x, y = (last["x"].value(), min(1000, last["y"].value() + 110)) if last else (self.weather_x.value(), min(1000, self.weather_y.value() + 120))
        self.add_city_row(engine.normalize_weather_city(dict(city, id="", x=x, y=y)))
        self.cities_table.selectRow(len(self.city_rows) - 1)
        self.full_button.setChecked(True)   # se ubica arrastrándola en el cuadro completo
        self.changed()
        self.set_status(tr("cities_added", name=city["city"]))

    def remove_city(self):
        row = self.cities_table.currentRow()
        if not 0 <= row < len(self.city_rows):
            return
        self.cities_table.removeRow(row)
        del self.city_rows[row]
        self.changed()

    @staticmethod
    def cities_request_key(config):
        weather = config["weather"]
        return tuple((city["lat"], city["lon"]) for city in weather["cities"] if city["show_weather"]), weather["units"]

    def fetch_cities_if_needed(self):
        """Pide el clima de las otras ciudades cuando se agrega una, se quita o cambia la unidad."""
        key = self.cities_request_key(self.config)
        if key == self.cities_key:
            return
        self.cities_key = key
        if not key[0]:
            return
        config = self.config

        def ready(_count):
            self.update_preview()
            self.apply_timer.start()
        self.run_task(lambda: engine.refresh_cities(config), ready)

    def build_title_tab(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(18, 14, 18, 14); layout.setSpacing(10)
        top = QHBoxLayout(); top.setSpacing(16)
        self.title_check = self.toggle(tr("title_enable")); top.addWidget(self.title_check)
        self.title_info = QLabel(""); self.title_info.setObjectName("hint"); top.addWidget(self.title_info, 1)
        self.title_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # que un nombre largo no ensanche la ventana
        top.addWidget(self.field(tr("look_of")))
        self.look_combo = self.compact(QComboBox()); self.look_combo.addItem(tr("look_now"), "now"); self.look_combo.addItem(tr("look_next"), "next")
        self.look_combo.currentIndexChanged.connect(self.look_target_changed); top.addWidget(self.look_combo)
        self.same_look = Toggle(tr("same_look")); self.same_look.toggled.connect(self.same_look_toggled); top.addWidget(self.same_look)
        show_now = QPushButton(tr("title_show_now")); show_now.setObjectName("small"); show_now.clicked.connect(self.show_title_now); top.addWidget(show_now)
        layout.addLayout(top)
        columns = QHBoxLayout(); columns.setSpacing(16)

        def line(placeholder="", limit=200):
            entry = QLineEdit(); entry.setMaxLength(limit); entry.setPlaceholderText(placeholder); entry.textChanged.connect(self.changed)
            return entry

        def combo(prefix, options):
            box = self.compact(QComboBox())
            for option in options:
                box.addItem(tr(prefix + option), option)
            box.currentIndexChanged.connect(self.changed)
            return box

        # Cada tarjeta tiene su propio horario: una al empezar, la otra al terminar.
        column, form = self.group(tr("group_now"))
        self.title_now_check = self.toggle(""); self.title_now_check.setToolTip(tr("title_now"))
        self.title_now_phrases = line(tr("title_phrases_ph"))
        self.title_delay = self.stepper(0, 3600, " s", 1, narrow=True); self.title_duration = self.stepper(2, 600, " s", 1, narrow=True)
        self.title_repeat = self.stepper(0, 240, tr("minutes"), 1, narrow=True)
        self.title_after_break = self.toggle(tr("title_after_break"))
        self.title_custom = line(tr("title_custom_ph"), 80)
        self.title_max = self.stepper(8, 80, "", 2, narrow=True)
        self.title_upper = self.toggle(tr("title_upper_short"))
        form.addRow(self.title_now_check, self.title_now_phrases)
        form.addRow(self.field(tr("title_delay")), self.title_delay)
        form.addRow(self.field(tr("title_duration")), self.title_duration)
        form.addRow(self.field(tr("title_repeat")), self.title_repeat)
        form.addRow(self.title_after_break)
        form.addRow(self.field(tr("title_custom")), self.title_custom)
        form.addRow(self.field(tr("title_max")), self.title_max)
        columns.addLayout(column, 5)

        column, form = self.group(tr("group_next"))
        self.title_next_check = self.toggle(""); self.title_next_check.setToolTip(tr("title_next"))
        self.title_next_phrases = line(tr("title_phrases_ph"))
        self.title_next_anchor = combo("anchor_", engine.TITLE_ANCHORS)
        self.title_next_delay = self.stepper(0, 3600, " s", 5, narrow=True); self.title_next_duration = self.stepper(2, 600, " s", 1, narrow=True)
        self.title_mode = combo("mode_", engine.TITLE_MODES)
        self.title_animation = combo("anim_", engine.TITLE_ANIMATIONS)
        self.title_below = self.toggle(tr("title_below_short")); self.title_below.setToolTip(tr("title_phrase_below"))
        form.addRow(self.title_next_check, self.title_next_phrases)
        form.addRow(self.field(tr("title_mode")), self.title_next_anchor)
        def narrow_label(text):   # dos renglones: que no ensanche la columna
            label = self.field(text); label.setWordWrap(True); label.setFixedWidth(74)
            return label
        self.title_same_phrases = line("Ya volvemos con")
        for widget in (self.title_same_phrases,):
            widget.setToolTip(tr("title_same_tip"))
        self.title_next_delay.setToolTip(tr("title_seconds")); self.title_next_duration.setToolTip(tr("title_duration"))
        form.addRow(narrow_label(tr("title_same")), self.title_same_phrases)
        form.addRow(narrow_label(tr("title_seconds") + " / " + tr("title_duration")), self.pair(self.title_next_delay, self.title_next_duration))
        form.addRow(self.field(tr("title_show_mode")), self.title_mode)
        form.addRow(self.field(tr("title_animation")), self.title_animation)
        form.addRow(self.pair(self.title_upper, self.title_below))
        columns.addLayout(column, 5)

        column, form = self.group(tr("group_look"))
        self.title_preset = combo("preset_", engine.TITLE_PRESETS)
        self.title_font = QFontComboBox(); self.compact(self.title_font); self.title_font.currentFontChanged.connect(self.changed)
        self.title_name_size = self.stepper(16, 160, "", 2, narrow=True); self.title_phrase_size = self.stepper(10, 120, "", 2, narrow=True)
        self.title_colors = {key: ColorButton(engine.DEFAULT_TITLE[key], compact=True) for key in ("name_fg", "name_bg", "phrase_fg", "phrase_bg", "accent")}
        for button in self.title_colors.values():
            button.changed.connect(self.changed)
        self.title_opacity = self.stepper(0, 100, " %", 5, narrow=True)
        self.title_x = self.stepper(0, 1900, "", 4, narrow=True); self.title_y = self.stepper(0, 1060, "", 4, narrow=True)
        form.addRow(self.field(tr("title_preset")), self.title_preset)
        form.addRow(self.field(tr("font")), self.title_font)
        form.addRow(self.field(tr("title_sizes")), self.pair(self.title_name_size, self.title_phrase_size))
        form.addRow(self.field(tr("title_name")), self.pair(self.title_colors["name_fg"], self.title_colors["name_bg"]))
        form.addRow(self.field(tr("title_phrase")), self.pair(self.title_colors["phrase_fg"], self.title_colors["phrase_bg"]))
        form.addRow(self.field(tr("title_accent")), self.pair(self.title_colors["accent"], self.title_opacity))
        form.addRow(self.field("X  /  Y"), self.pair(self.title_x, self.title_y))
        columns.addLayout(column, 5)
        layout.addLayout(columns)
        for widget in (self.title_check, self.title_info):
            widget.setToolTip(tr("title_hint"))
        layout.addStretch()
        self.title_tips = {"name_fg": tr("title_name") + ": " + tr("color"), "name_bg": tr("title_name") + ": " + tr("background"),
                           "phrase_fg": tr("title_phrase") + ": " + tr("color"), "phrase_bg": tr("title_phrase") + ": " + tr("background"),
                           "accent": tr("title_accent")}
        return page

    def build_verse_tab(self):
        self.verse_lists: list[dict] = []
        self.verse_skip = None   # la salida programada que el operador sacó: no vuelve a entrar
        page = QWidget(); outer = QVBoxLayout(page); outer.setContentsMargins(18, 14, 18, 14); outer.setSpacing(10)
        top = QHBoxLayout(); top.setSpacing(8)
        self.verse_stack = QStackedWidget()
        for index, key in enumerate(("verse_lists_page", "free_schedule")):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setCheckable(True); button.setAutoExclusive(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda _=False, i=index: self.verse_stack.setCurrentIndex(i))
            top.addWidget(button)
        top.addSpacing(8)
        self.verse_check = self.toggle(tr("verse_enable")); top.addWidget(self.verse_check)
        self.verse_info = QLabel(""); self.verse_info.setObjectName("hint"); top.addWidget(self.verse_info, 1)
        self.verse_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # que un nombre largo no ensanche la ventana
        fire = QPushButton(tr("free_fire")); fire.setObjectName("freeFire"); fire.clicked.connect(self.fire_verse); top.addWidget(fire)
        out = QPushButton(tr("free_out")); out.setObjectName("freeOut"); out.clicked.connect(self.hide_verse); top.addWidget(out)
        outer.addLayout(top)
        lists_page = QWidget(); layout = QVBoxLayout(lists_page); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(12)
        self.verse_stack.addWidget(lists_page)
        self.verse_stack.addWidget(self.build_verse_schedule())
        outer.addWidget(self.verse_stack, 1)
        columns = QHBoxLayout(); columns.setSpacing(22)

        left = QVBoxLayout(); left.setSpacing(10)
        row = QHBoxLayout(); row.setSpacing(8)
        self.verse_source = self.compact(QComboBox())   # la incluida o una de las listas propias
        self.verse_lang = self.compact(QComboBox())
        for code, label in (("es", "Español"), ("en", "English"), ("pt", "Português")):
            self.verse_lang.addItem(label, code)
        self.verse_source.currentIndexChanged.connect(self.changed); self.verse_lang.currentIndexChanged.connect(self.changed)
        row.addWidget(self.field(tr("verse_on_air"))); row.addWidget(self.verse_source, 2); row.addWidget(self.verse_lang, 1)
        left.addLayout(row)

        # Mis listas: cada una se arma y se edita por separado, como los títulos libres.
        library = QHBoxLayout(); library.setSpacing(10)
        box = QVBoxLayout(); box.setSpacing(6)
        box.addWidget(self.field(tr("verse_lists")))
        self.verse_list = QListWidget(); self.verse_list.setFixedWidth(170)
        self.verse_list.currentRowChanged.connect(self.verse_row_changed)
        box.addWidget(self.verse_list, 1)
        buttons = QHBoxLayout(); buttons.setSpacing(4)
        for key, slot in (("verse_new", self.verse_new), ("verse_dup", self.verse_duplicate), ("verse_delete", self.verse_delete)):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setStyleSheet("padding:0 6px;")
            button.clicked.connect(slot); buttons.addWidget(button)
        box.addLayout(buttons)
        library.addLayout(box)
        self.verse_editor = QWidget(); editor = QVBoxLayout(self.verse_editor); editor.setContentsMargins(0, 0, 0, 0); editor.setSpacing(6)
        self.verse_name = QLineEdit(); self.verse_name.setMaxLength(60); self.verse_name.setPlaceholderText(tr("verse_list_name_ph"))
        self.verse_name.textChanged.connect(self.changed)
        self.verse_own = QPlainTextEdit(); self.verse_own.setPlaceholderText(tr("verse_own_ph")); self.verse_own.setMinimumHeight(80)
        self.verse_own.textChanged.connect(self.changed)
        editor.addWidget(self.verse_name); editor.addWidget(self.verse_own, 1)
        library.addWidget(self.verse_editor, 1)
        left.addLayout(library, 1)
        copy = QPushButton(tr("verse_copy")); copy.clicked.connect(self.copy_builtin_verses)
        copy.setObjectName("small")
        row = QHBoxLayout(); row.addWidget(copy); row.addStretch()
        left.addLayout(row)
        columns.addLayout(left, 3)

        form = self.form()
        self.verse_interval = self.stepper(5, 3600, " s", 5)
        self.verse_width = self.stepper(200, 1900, " px", 20)
        self.verse_size = self.stepper(14, 120, " px", 2, narrow=True); self.verse_opacity = self.stepper(0, 100, " %", 5, narrow=True)
        self.verse_x = self.stepper(0, 1900, "", 4, narrow=True); self.verse_y = self.stepper(0, 1060, "", 4, narrow=True)
        self.verse_ref = self.toggle(tr("verse_show_ref")); self.verse_animated = self.toggle(tr("weather_animated")); self.verse_shuffle = self.toggle(tr("verse_shuffle"))
        self.verse_pause = self.stepper(0, 7200, " s", 5)
        self.verse_interval.setToolTip(tr("verse_interval_tip")); self.verse_pause.setToolTip(tr("verse_pause_tip"))
        form.addRow(self.field(tr("verse_interval")), self.verse_interval)
        form.addRow(self.field(tr("verse_pause")), self.verse_pause)
        form.addRow(self.field(tr("verse_width")), self.verse_width)
        form.addRow(self.field(tr("size")), self.pair(self.verse_size, self.verse_opacity))
        self.verse_size.setToolTip(tr("size")); self.verse_opacity.setToolTip(tr("opacity"))
        form.addRow(self.field("X  /  Y"), self.pair(self.verse_x, self.verse_y))
        # De a dos por renglón: los tres juntos ensanchaban la ventana.
        form.addRow(self.pair(self.verse_ref, self.verse_animated))
        form.addRow(self.verse_shuffle)
        right = QVBoxLayout(); right.setSpacing(10)
        right.addLayout(form); right.addStretch()
        columns.addLayout(right, 2)
        layout.addLayout(columns, 1)
        hint = QLabel(tr("verse_hint")); hint.setObjectName("hint"); hint.setWordWrap(True); layout.addWidget(hint)
        return page

    def build_verse_schedule(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(8)
        top = QHBoxLayout(); top.setSpacing(8)
        self.verse_sched_check = self.toggle(tr("free_sched_enable")); top.addWidget(self.verse_sched_check)
        top.addStretch()
        add = QPushButton(tr("free_add_row")); add.setObjectName("small"); add.clicked.connect(self.verse_add_row); top.addWidget(add)
        remove = QPushButton(tr("free_remove_row")); remove.setObjectName("small"); remove.clicked.connect(self.verse_remove_row); top.addWidget(remove)
        layout.addLayout(top)
        table = self.verse_table = QTableWidget(0, 6)
        table.setHorizontalHeaderLabels([tr("verse_col_list")] + [tr("wxb_col_" + key) for key in ("mode", "at", "until", "days", "match")])
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(40)
        table.setSelectionBehavior(QAbstractItemView.SelectRows); table.setSelectionMode(QAbstractItemView.SingleSelection)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch); header.setSectionResizeMode(5, QHeaderView.Stretch)
        for column, width in ((1, 170), (2, 90), (3, 90), (4, 186)):
            header.setSectionResizeMode(column, QHeaderView.Fixed); table.setColumnWidth(column, width)
        layout.addWidget(table, 1)
        hint = QLabel(tr("verse_sched_hint")); hint.setObjectName("hint"); hint.setWordWrap(True); layout.addWidget(hint)
        return page

    def verse_sources(self):
        """(id, nombre) de lo que puede salir: la incluida y cada lista propia."""
        return [("builtin", tr("verse_builtin"))] + [(item["id"], self.verse_label(item)) for item in self.verse_lists]

    def add_verse_row(self, entry):
        table, row = self.verse_table, self.verse_table.rowCount()
        table.insertRow(row)
        source = self.compact(QComboBox())
        for item_id, label in self.verse_sources():
            source.addItem(label, item_id)
        source.setCurrentIndex(max(0, source.findData(entry["item"])))
        source.currentIndexChanged.connect(self.changed)
        mode = self.compact(QComboBox()); mode.setMinimumContentsLength(8)
        for key in engine.VERSE_MODES:
            mode.addItem(tr("verse_mode_" + key), key)
        mode.setCurrentIndex(max(0, mode.findData(entry["mode"])))
        at = QLineEdit(); at.setAlignment(Qt.AlignCenter); at.setProperty("seconds", entry["at"]); at.setPlaceholderText("hh:mm")
        until = QLineEdit(); until.setAlignment(Qt.AlignCenter); until.setProperty("seconds", entry["until"]); until.setPlaceholderText("hh:mm")
        days = DayPicker(entry["days"]); days.changed.connect(self.changed)
        match = QLineEdit(entry["match"]); match.setMaxLength(80); match.textChanged.connect(self.changed)
        for column, widget in enumerate((source, mode, at, until, days, match)):
            table.setCellWidget(row, column, widget)
        at.editingFinished.connect(lambda: self.wxboard_time_done(at, clock=True))
        until.editingFinished.connect(lambda: self.wxboard_time_done(until, clock=True))
        mode.currentIndexChanged.connect(lambda _index: self.verse_mode_changed(mode, at, until, days, match))
        self.verse_mode_changed(mode, at, until, days, match, notify=False)

    def verse_mode_changed(self, mode, at, until, days, match, notify=True):
        """De una hora a otra: desde, hasta y los días. Mientras está un programa: el texto que tiene que contener."""
        clock = mode.currentData() == "range"
        for field in (at, until):
            field.setEnabled(clock)
            field.setText(engine.format_clock(int(field.property("seconds") or 0)) if clock else "")
        days.setEnabled(clock); match.setEnabled(not clock)
        if notify:
            self.changed()

    def read_verse_table(self):
        schedule = []
        for row in range(self.verse_table.rowCount()):
            source, mode, at, until, days, match = (self.verse_table.cellWidget(row, column) for column in range(6))
            if source is None or source.currentData() is None:
                continue
            schedule.append({"item": source.currentData(), "mode": mode.currentData(), "at": int(at.property("seconds") or 0),
                             "until": int(until.property("seconds") or 0), "days": days.days(), "match": match.text()})
        return schedule

    def fill_verse_table(self, schedule):
        self.verse_table.setRowCount(0)
        for entry in schedule:
            self.add_verse_row(entry)

    def refresh_verse_table_sources(self):
        """Las listas cambiaron (nueva, nombre, borrada): cada fila ofrece las de ahora y conserva la suya;
        la fila de una lista borrada se va."""
        was_loading, self.loading = self.loading, True
        sources = self.verse_sources()
        for row in reversed(range(self.verse_table.rowCount())):
            combo = self.verse_table.cellWidget(row, 0)
            current = combo.currentData()
            if current not in [item_id for item_id, _label in sources]:
                self.verse_table.removeRow(row)
                continue
            combo.clear()
            for item_id, label in sources:
                combo.addItem(label, item_id)
            combo.setCurrentIndex(combo.findData(current))
        self.loading = was_loading

    def verse_add_row(self):
        if self.verse_table.rowCount() >= engine.MAX_VERSE_SCHEDULE:
            return
        item = self.current_verse_list()
        self.add_verse_row({"item": item["id"] if item else "builtin", "mode": "range", "at": 8 * 3600, "until": 12 * 3600,
                            "days": [], "match": ""})
        self.verse_table.selectRow(self.verse_table.rowCount() - 1)
        self.changed()

    def verse_remove_row(self):
        row = self.verse_table.currentRow()
        if row >= 0:
            self.verse_table.removeRow(row)
            self.changed()

    def tick_verse(self):
        """Cada segundo: si una fila de la programación está en su horario, sale su lista; si no, lo de siempre.
        Durante una tanda (de Playout o de Break) la programada no sale."""
        playout = self.playout_program
        paused = engine.break_on_air() or (playout is not None and not playout["now"])
        due = None if paused else engine.verse_due(self.config, playout or self.vmix_program)
        if due and due["key"] == self.verse_skip:
            due = None
        if engine.set_verse_scheduled(due):
            try:
                engine.write_output(self.config, self.headlines, self.weather)
            except OSError as exc:
                self.set_status(str(exc), error=True)
            self.update_preview()
        self.verse_due = due
        self.update_verse_controls()

    def copy_builtin_verses(self):
        """Pasa la lista incluida a una lista propia nueva, para sacar, agregar o cambiar versículos, y la pone al aire."""
        if len(self.verse_lists) >= engine.MAX_VERSE_LISTS:
            return
        item = self.verse_insert({"name": tr("verse_copy_name"), "text": engine.builtin_verses_text(self.verse_lang.currentData())})
        self.verse_source.setCurrentIndex(self.verse_source.findData(item["id"]))

    def verse_label(self, item):
        return item["name"] or tr("verse_unnamed", n=self.verse_lists.index(item) + 1)

    def current_verse_list(self):
        row = self.verse_list.currentRow()
        return self.verse_lists[row] if 0 <= row < len(self.verse_lists) else None

    def read_verse_editor(self):
        """Pasa lo que muestra el editor a la lista elegida en Mis listas (sólo a esa)."""
        item = self.current_verse_list()
        if item is None:
            return
        item.update(name=self.verse_name.text().strip(), text=self.verse_own.toPlainText())
        label = self.verse_label(item)
        if self.verse_list.currentItem() and self.verse_list.currentItem().text() != label:
            self.verse_list.currentItem().setText(label)
            index = self.verse_source.findData(item["id"])
            if index >= 0:
                self.verse_source.setItemText(index, label)
            self.refresh_verse_table_sources()

    def load_verse_editor(self):
        item = self.current_verse_list()
        self.verse_editor.setEnabled(item is not None)
        was_loading, self.loading = self.loading, True
        self.verse_name.setText(item["name"] if item else "")
        self.verse_own.setPlainText(item["text"] if item else "")
        self.loading = was_loading

    def fill_verse_sources(self, source):
        """El combo de lo que sale al aire: la incluida y cada lista propia."""
        was_loading, self.loading = self.loading, True
        self.verse_source.clear()
        self.verse_source.addItem(tr("verse_builtin"), "builtin")
        for item in self.verse_lists:
            self.verse_source.addItem(self.verse_label(item), item["id"])
        self.verse_source.setCurrentIndex(max(0, self.verse_source.findData(source)))
        self.loading = was_loading

    def fill_verse(self, verse):
        """Mis listas y lo que sale al aire, desde la config."""
        self.verse_lists = deepcopy(verse["lists"])
        was_loading, self.loading = self.loading, True
        self.verse_list.clear()
        for item in self.verse_lists:
            self.verse_list.addItem(self.verse_label(item))
        ids = [item["id"] for item in self.verse_lists]
        self.verse_list.setCurrentRow(ids.index(verse["source"]) if verse["source"] in ids else (0 if ids else -1))
        self.fill_verse_sources(verse["source"])
        self.loading = was_loading
        self.load_verse_editor()

    def collect_verse_lists(self):
        if not self.loading:
            self.read_verse_editor()
        return deepcopy(self.verse_lists)

    def verse_row_changed(self, _row):
        if self.loading:
            return
        self.load_verse_editor()

    def verse_insert(self, item):
        """Suma una lista a Mis listas, la elige para editarla y la ofrece en "Sale al aire"."""
        item = engine.normalize_verse({"lists": [item]})["lists"][0]   # le da su id
        self.verse_lists.append(item)
        was_loading, self.loading = self.loading, True
        self.verse_list.addItem(self.verse_label(item))
        self.verse_source.addItem(self.verse_label(item), item["id"])
        self.verse_list.setCurrentRow(len(self.verse_lists) - 1)
        self.loading = was_loading
        self.refresh_verse_table_sources()
        self.load_verse_editor()
        self.changed()
        self.verse_name.setFocus(); self.verse_name.selectAll()
        return item

    def verse_new(self):
        if len(self.verse_lists) < engine.MAX_VERSE_LISTS:
            self.verse_insert({"name": "", "text": ""})

    def verse_duplicate(self):
        item = self.current_verse_list()
        if item is not None and len(self.verse_lists) < engine.MAX_VERSE_LISTS:
            self.verse_insert({"name": self.verse_label(item) + " (2)", "text": item["text"]})

    def verse_delete(self):
        item = self.current_verse_list()
        if item is None:
            return
        answer = QMessageBox.question(self, tr("tab_verse"), tr("verse_delete_ask", name=self.verse_label(item)))
        if answer != QMessageBox.Yes:
            return
        source = self.verse_source.currentData()
        row = self.verse_list.currentRow()
        del self.verse_lists[row]
        self.loading = True
        self.verse_list.clear()
        for other in self.verse_lists:   # los nombres "Lista N" se corren
            self.verse_list.addItem(self.verse_label(other))
        self.verse_list.setCurrentRow(min(row, len(self.verse_lists) - 1))
        # Si estaba al aire, vuelve a salir la incluida.
        self.fill_verse_sources("builtin" if source == item["id"] else source)
        self.loading = False
        self.refresh_verse_table_sources()   # sus filas de la programación se van con ella
        self.load_verse_editor()
        self.changed()

    def fire_verse(self):
        """Pone al aire ya la lista elegida en Mis listas (sin listas propias, lo que diga "Sale al aire")."""
        item = self.current_verse_list()
        was_loading, self.loading = self.loading, True
        if item is not None:
            self.verse_source.setCurrentIndex(self.verse_source.findData(item["id"]))
        self.verse_check.setChecked(True)
        self.loading = was_loading
        self.apply_timer.stop()
        self.config = self.collect()
        self.update_verse_controls()
        if not engine.verse_items(self.config):
            self.set_status(tr("verse_none"), error=True)
            return
        self.skip_scheduled_verse()   # lo que tira el operador pasa por encima de la programación
        self.apply_changes()
        name = self.verse_source.currentText() if item else engine.topopro_verses.TRANSLATIONS[self.config["verse"]["lang"]]
        self.set_status(tr("verse_fired", name=name) if self.on_air else tr("verse_not_on_air"), error=not self.on_air)

    def hide_verse(self):
        """Saca los versículos: los puestos a mano y la salida programada de ahora (ésa no vuelve a entrar)."""
        was_loading, self.loading = self.loading, True
        self.verse_check.setChecked(False)
        self.loading = was_loading
        self.apply_timer.stop()
        self.config = self.collect()
        self.skip_scheduled_verse()
        self.apply_changes()
        self.set_status(tr("verse_hidden"))

    def skip_scheduled_verse(self):
        due = engine.verse_due(self.config, self.playout_program or self.vmix_program)
        self.verse_skip = due["key"] if due else None
        engine.set_verse_scheduled(None)
        self.verse_due = None

    def update_verse_controls(self):
        own = engine.verse_list(self.config)
        self.verse_lang.setEnabled(own is None)
        due = getattr(self, "verse_due", None)
        if due:
            name = dict(self.verse_sources()).get(due["source"], "")
            until = datetime.fromtimestamp(due["until"]).strftime("%H:%M") if due["until"] else ""
            text = tr("verse_sched_until", name=name, time=until) if until else tr("verse_sched_block", name=name)
        else:
            count = len(engine.verse_items(self.config))
            name = self.verse_source.currentText() if own else engine.topopro_verses.TRANSLATIONS[self.config["verse"]["lang"]]
            text = tr("verse_count", count=count, name=name) if count else tr("verse_none")
        if self.verse_info.text() != text:
            self.verse_info.setText(text)

    # ------------------------------------------------------- títulos libres
    def build_free_tab(self):
        self.free_items: list[dict] = []
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(18, 14, 18, 14); layout.setSpacing(10)
        top = QHBoxLayout(); top.setSpacing(8)
        self.free_stack = QStackedWidget()
        for index, key in enumerate(("free_library", "free_schedule")):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setCheckable(True); button.setAutoExclusive(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda _=False, i=index: self.free_stack.setCurrentIndex(i))
            top.addWidget(button)
        self.free_block_info = QLabel(""); self.free_block_info.setObjectName("hint")
        self.free_block_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # que un nombre largo no ensanche la ventana
        top.addSpacing(8); top.addWidget(self.free_block_info, 1)
        fire = QPushButton(tr("free_fire")); fire.setObjectName("freeFire"); fire.clicked.connect(self.fire_free_title); top.addWidget(fire)
        fire_all = QPushButton(tr("free_fire_all")); fire_all.setObjectName("freeFire"); fire_all.clicked.connect(self.fire_all_free); top.addWidget(fire_all)
        out = QPushButton(tr("free_out_one")); out.setObjectName("freeOut"); out.clicked.connect(self.hide_free_title); top.addWidget(out)
        out_all = QPushButton(tr("free_out_all")); out_all.setObjectName("freeOut"); out_all.clicked.connect(self.hide_all_free); top.addWidget(out_all)
        layout.addLayout(top)
        self.free_stack.addWidget(self.build_free_library())
        self.free_stack.addWidget(self.build_free_schedule())
        layout.addWidget(self.free_stack, 1)
        return page

    def build_free_library(self):
        page = QWidget(); columns = QHBoxLayout(page); columns.setContentsMargins(0, 0, 0, 0); columns.setSpacing(16)
        left = QWidget(); left.setFixedWidth(190)
        box = QVBoxLayout(left); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(6)
        self.free_list = QListWidget(); self.free_list.currentRowChanged.connect(self.free_row_changed)
        self.free_list.itemDoubleClicked.connect(lambda _item: self.fire_free_title())
        box.addWidget(self.free_list, 1)
        row = QHBoxLayout(); row.setSpacing(4)
        for key, slot in (("free_new", self.free_new), ("free_dup", self.free_duplicate), ("free_delete", self.free_delete)):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setStyleSheet("padding:0 6px;")
            button.clicked.connect(slot); row.addWidget(button)
        box.addLayout(row)
        columns.addWidget(left)

        self.free_editor = QWidget(); editor = QHBoxLayout(self.free_editor); editor.setContentsMargins(0, 0, 0, 0); editor.setSpacing(16)

        def line(placeholder="", limit=120):
            entry = QLineEdit(); entry.setMaxLength(limit); entry.setPlaceholderText(placeholder); entry.textChanged.connect(self.changed)
            return entry

        column, form = self.group(tr("free_text_group"))
        self.free_name = line(tr("free_new_name"), 60)
        self.free_line1 = line(tr("free_line1_ph")); self.free_line2 = line(tr("free_line2_ph"), 160)
        self.free_preset = self.compact(QComboBox())
        for preset in engine.FREE_PRESETS:
            self.free_preset.addItem(tr("free_preset_" + preset), preset)
        self.free_preset.currentIndexChanged.connect(self.changed)
        self.free_animation = self.compact(QComboBox())
        for animation in engine.TITLE_ANIMATIONS:
            self.free_animation.addItem(tr("anim_" + animation), animation)
        self.free_animation.currentIndexChanged.connect(self.changed)
        self.free_duration = self.stepper(0, 3600, " s", 1, narrow=True); self.free_duration.setToolTip(tr("free_hold_tip"))
        self.free_upper = self.toggle(tr("free_upper"))
        form.addRow(self.field(tr("free_name")), self.free_name)
        form.addRow(self.field(tr("free_line1")), self.free_line1)
        form.addRow(self.field(tr("free_line2")), self.free_line2)
        form.addRow(self.field(tr("title_preset")), self.free_preset)
        form.addRow(self.field(tr("title_animation")), self.free_animation)
        form.addRow(self.field(tr("free_duration")), self.free_duration)
        editor.addLayout(column, 5)

        column, form = self.group(tr("free_look_group"))
        self.free_font = QFontComboBox(); self.compact(self.free_font); self.free_font.currentFontChanged.connect(self.changed)
        self.free_size1 = self.stepper(14, 200, "", 2, narrow=True); self.free_size2 = self.stepper(10, 140, "", 2, narrow=True)
        self.free_colors = {key: ColorButton(engine.DEFAULT_FREE_ITEM[key], compact=True) for key in engine.FREE_COLOR_KEYS}
        for button in self.free_colors.values():
            button.changed.connect(self.changed)
        self.free_opacity = self.stepper(0, 100, " %", 5, narrow=True)
        self.free_x = self.stepper(0, 1900, "", 4, narrow=True); self.free_y = self.stepper(0, 1060, "", 4, narrow=True)
        form.addRow(self.field(tr("font")), self.free_font)
        form.addRow(self.field(tr("title_sizes")), self.pair(self.free_size1, self.free_size2))
        # Los cuatro colores en un renglón; qué es cada uno, en el globo de ayuda.
        colors = QWidget(); row = QHBoxLayout(colors); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(6)
        tips = {key: tr("free_c_" + key) for key in self.free_colors}
        for key, button in self.free_colors.items():
            button.setToolTip(tips[key]); row.addWidget(button, 1)
        form.addRow(self.field(tr("free_colors")), colors)
        form.addRow(self.field(tr("opacity")), self.pair(self.free_opacity, self.free_upper))
        form.addRow(self.field("X  /  Y"), self.pair(self.free_x, self.free_y))
        editor.addLayout(column, 5)
        columns.addWidget(self.free_editor, 1)
        return page

    def build_free_schedule(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(8)
        top = QHBoxLayout(); top.setSpacing(8)
        self.free_sched_check = self.toggle(tr("free_sched_enable")); top.addWidget(self.free_sched_check)
        top.addStretch()
        add = QPushButton(tr("free_add_row")); add.setObjectName("small"); add.clicked.connect(self.free_add_row); top.addWidget(add)
        remove = QPushButton(tr("free_remove_row")); remove.setObjectName("small"); remove.clicked.connect(self.free_remove_row); top.addWidget(remove)
        layout.addLayout(top)
        self.free_table = QTableWidget(0, 4)
        self.free_table.setHorizontalHeaderLabels([tr("free_col_title"), tr("free_col_at"), tr("free_col_duration"), tr("free_col_match")])
        self.free_table.verticalHeader().setVisible(False)
        self.free_table.verticalHeader().setDefaultSectionSize(40)
        self.free_table.setSelectionBehavior(QAbstractItemView.SelectRows); self.free_table.setSelectionMode(QAbstractItemView.SingleSelection)
        header = self.free_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch); header.setSectionResizeMode(3, QHeaderView.Stretch)
        for column, width in ((1, 120), (2, 130)):
            header.setSectionResizeMode(column, QHeaderView.Fixed); self.free_table.setColumnWidth(column, width)
        layout.addWidget(self.free_table, 1)
        hint = QLabel(tr("free_sched_hint")); hint.setObjectName("hint"); hint.setWordWrap(True); layout.addWidget(hint)
        return page

    def free_label(self, item):
        return item["name"] or item["line1"] or item["line2"] or tr("free_new_name")

    def current_free(self):
        row = self.free_list.currentRow()
        return self.free_items[row] if 0 <= row < len(self.free_items) else None

    def read_free_editor(self):
        """Pasa lo que muestra el editor al título elegido de la biblioteca."""
        item = self.current_free()
        if item is None:
            return
        item.update(name=self.free_name.text(), line1=self.free_line1.text(), line2=self.free_line2.text(),
                    preset=self.free_preset.currentData(), animation=self.free_animation.currentData(), duration=self.free_duration.value(),
                    uppercase=self.free_upper.isChecked(), font=self.free_font.currentFont().family(),
                    size1=self.free_size1.value(), size2=self.free_size2.value(), opacity=self.free_opacity.value(),
                    x=self.free_x.value(), y=self.free_y.value(), **{key: button.color for key, button in self.free_colors.items()})
        item.update(engine.normalize_free_item(item))
        label = self.free_label(item)
        if self.free_list.currentItem() and self.free_list.currentItem().text() != label:
            self.free_list.currentItem().setText(label)
            for row in range(self.free_table.rowCount()):   # el nombre también cambia en la programación
                combo = self.free_table.cellWidget(row, 0)
                index = combo.findData(item["id"]) if combo else -1
                if index >= 0:
                    combo.setItemText(index, label)

    def load_free_editor(self):
        item = self.current_free()
        self.free_editor.setEnabled(item is not None)
        if item is None:
            return
        was_loading, self.loading = self.loading, True
        self.free_name.setText(item["name"]); self.free_line1.setText(item["line1"]); self.free_line2.setText(item["line2"])
        self.free_preset.setCurrentIndex(self.free_preset.findData(item["preset"]))
        self.free_animation.setCurrentIndex(self.free_animation.findData(item["animation"]))
        self.free_duration.setValue(item["duration"]); self.free_upper.setChecked(item["uppercase"])
        self.free_font.setCurrentFont(QFont(item["font"]))
        self.free_size1.setValue(item["size1"]); self.free_size2.setValue(item["size2"]); self.free_opacity.setValue(item["opacity"])
        self.free_x.setValue(item["x"]); self.free_y.setValue(item["y"])
        for key, button in self.free_colors.items():
            button.set_color(item[key])
        self.loading = was_loading

    def fill_free(self, free):
        """Biblioteca y programación desde la config."""
        self.free_items = deepcopy(free["items"])
        was_loading, self.loading = self.loading, True
        self.free_list.clear()
        for item in self.free_items:
            self.free_list.addItem(self.free_label(item))
        self.free_list.setCurrentRow(0 if self.free_items else -1)
        self.free_sched_check.setChecked(free["schedule_enabled"])
        self.fill_free_table(free["schedule"])
        self.loading = was_loading
        self.load_free_editor()

    def fill_free_table(self, schedule):
        self.free_table.setRowCount(0)
        for entry in schedule:
            self.add_free_table_row(entry)

    def add_free_table_row(self, entry):
        row = self.free_table.rowCount()
        self.free_table.insertRow(row)
        combo = self.compact(QComboBox())
        for item in self.free_items:
            combo.addItem(self.free_label(item), item["id"])
        combo.setCurrentIndex(max(0, combo.findData(entry["item"])))
        combo.currentIndexChanged.connect(self.changed)
        at = QLineEdit(engine.format_offset(entry["at"])); at.setAlignment(Qt.AlignCenter); at.setPlaceholderText("mm:ss")
        at.editingFinished.connect(lambda field=at: self.free_offset_done(field))
        duration = self.stepper(0, 3600, " s", 1, narrow=True); duration.setValue(entry["duration"])
        match = QLineEdit(entry["match"]); match.setMaxLength(80); match.textChanged.connect(self.changed)
        for column, widget in enumerate((combo, at, duration, match)):
            self.free_table.setCellWidget(row, column, widget)

    def free_offset_done(self, field):
        """Deja el tiempo escrito como mm:ss (o h:mm:ss); si no se entiende, vuelve a 00:00."""
        seconds = engine.parse_offset(field.text())
        field.setText(engine.format_offset(seconds or 0))
        self.changed()

    def read_free_table(self):
        schedule = []
        for row in range(self.free_table.rowCount()):
            combo, at, duration, match = (self.free_table.cellWidget(row, column) for column in range(4))
            if combo is None or combo.currentData() is None:
                continue
            schedule.append({"item": combo.currentData(), "at": engine.parse_offset(at.text()) or 0,
                             "duration": duration.value(), "match": match.text()})
        return schedule

    def collect_free(self):
        if not self.loading:
            self.read_free_editor()
        return {"schedule_enabled": self.free_sched_check.isChecked(), "items": deepcopy(self.free_items),
                "schedule": self.read_free_table()}

    def free_row_changed(self, _row):
        if self.loading:
            return
        self.load_free_editor()
        self.update_preview()

    def free_insert(self, item):
        """Suma un título a la biblioteca, lo elige y lo ofrece en la programación."""
        item = engine.normalize_free_item(item)
        self.free_items.append(item)
        self.loading = True
        self.free_list.addItem(self.free_label(item))
        for row in range(self.free_table.rowCount()):
            self.free_table.cellWidget(row, 0).addItem(self.free_label(item), item["id"])
        self.loading = False
        self.free_list.setCurrentRow(len(self.free_items) - 1)
        self.changed()
        self.free_line1.setFocus(); self.free_line1.selectAll()

    def free_new(self):
        if len(self.free_items) >= engine.MAX_FREE_ITEMS:
            return
        base = dict(self.current_free() or engine.DEFAULT_FREE_ITEM)   # el nuevo arranca con el diseño del elegido
        base.update(id="", name="", line1=tr("free_new_name"), line2="")
        self.free_insert(base)

    def free_duplicate(self):
        item = self.current_free()
        if item is None or len(self.free_items) >= engine.MAX_FREE_ITEMS:
            return
        self.free_insert(dict(item, id="", name=self.free_label(item) + " (2)"))

    def free_delete(self):
        item = self.current_free()
        if item is None:
            return
        answer = QMessageBox.question(self, tr("tab_free"), tr("free_delete_ask", name=self.free_label(item)))
        if answer != QMessageBox.Yes:
            return
        row = self.free_list.currentRow()
        schedule = [entry for entry in self.read_free_table() if entry["item"] != item["id"]]
        del self.free_items[row]
        self.loading = True
        self.free_list.takeItem(row)
        self.fill_free_table(schedule)
        self.free_list.setCurrentRow(min(row, len(self.free_items) - 1))
        self.loading = False
        self.load_free_editor()
        self.changed()

    def free_add_row(self):
        if not self.free_items or self.free_table.rowCount() >= engine.MAX_FREE_SCHEDULE:
            return
        item = self.current_free() or self.free_items[0]
        self.add_free_table_row({"item": item["id"], "at": 0, "duration": 0, "match": ""})
        self.free_table.selectRow(self.free_table.rowCount() - 1)
        self.changed()

    def free_remove_row(self):
        row = self.free_table.currentRow()
        if row < 0:
            return
        self.free_table.removeRow(row)
        self.changed()

    def update_free_controls(self):
        program = getattr(self, "playout_program", None) or self.vmix_program or {}
        if program.get("now") and program.get("started_ms"):
            started = datetime.fromtimestamp(program["started_ms"] / 1000).strftime("%H:%M:%S")
            text = tr("free_block", name=engine.clean_program_name(program["now"], 60), time=started)
        else:
            text = tr("free_no_block")
        self.free_block_info.setText(text)

    def fire_free_title(self):
        item = self.current_free()
        if item is None or not (item["line1"] or item["line2"]):
            self.set_status(tr("free_none"), error=True)
            return
        self.apply_timer.stop()
        self.config = self.collect()
        engine.fire_free(item["id"])
        self.apply_changes()
        self.set_status(tr("free_fired", name=self.free_label(item)) if self.on_air else tr("free_not_on_air"), error=not self.on_air)

    def hide_free_title(self):
        """Saca el título elegido en la biblioteca; los otros que estén al aire siguen."""
        item = self.current_free()
        if item is None:
            return
        self.apply_timer.stop()
        self.config = self.collect()
        engine.hide_free(item["id"])
        self.apply_changes()
        self.set_status(tr("free_hidden_one", name=self.free_label(item)))

    def fire_all_free(self):
        """Todos los títulos de la biblioteca que tienen texto, al aire de una."""
        self.apply_timer.stop()
        self.config = self.collect()
        items = [item for item in self.free_items if item["line1"] or item["line2"]]
        if not items:
            self.set_status(tr("free_none"), error=True)
            return
        for item in items:
            engine.fire_free(item["id"])
        self.apply_changes()
        self.set_status(tr("free_fired_all", n=len(items)) if self.on_air else tr("free_not_on_air"), error=not self.on_air)

    def hide_all_free(self):
        self.apply_timer.stop()
        self.config = self.collect()
        engine.hide_free()
        self.apply_changes()
        self.set_status(tr("free_hidden"))

    # ------------------------------------------------------------ publicidad en L
    def build_lbar_tab(self):
        self.lbar_items: list[dict] = []
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(18, 14, 18, 14); layout.setSpacing(10)
        top = QHBoxLayout(); top.setSpacing(8)
        self.lbar_stack = QStackedWidget()
        for index, key in enumerate(("free_library", "free_schedule")):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setCheckable(True); button.setAutoExclusive(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda _=False, i=index: self.lbar_stack.setCurrentIndex(i))
            top.addWidget(button)
        self.lbar_info = QLabel(tr("lbar_state_off")); self.lbar_info.setObjectName("hint")
        self.lbar_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # que un nombre largo no ensanche la ventana
        top.addSpacing(8); top.addWidget(self.lbar_info, 1)
        fire = QPushButton(tr("free_fire")); fire.setObjectName("freeFire"); fire.clicked.connect(self.fire_lbar); top.addWidget(fire)
        out = QPushButton(tr("free_out")); out.setObjectName("freeOut"); out.clicked.connect(self.hide_lbar); top.addWidget(out)
        layout.addLayout(top)
        self.lbar_stack.addWidget(self.build_lbar_library())
        self.lbar_stack.addWidget(self.build_lbar_schedule())
        layout.addWidget(self.lbar_stack, 1)
        return page

    def build_lbar_library(self):
        page = QWidget(); columns = QHBoxLayout(page); columns.setContentsMargins(0, 0, 0, 0); columns.setSpacing(16)
        left = QWidget(); left.setFixedWidth(190)
        box = QVBoxLayout(left); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(6)
        self.lbar_list = QListWidget(); self.lbar_list.currentRowChanged.connect(self.lbar_row_changed)
        self.lbar_list.itemDoubleClicked.connect(lambda _item: self.fire_lbar())
        box.addWidget(self.lbar_list, 1)
        row = QHBoxLayout(); row.setSpacing(4)
        for key, slot in (("free_new", self.lbar_new), ("free_dup", self.lbar_duplicate), ("free_delete", self.lbar_delete)):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setStyleSheet("padding:0 6px;")
            button.clicked.connect(slot); row.addWidget(button)
        box.addLayout(row)
        columns.addWidget(left)

        self.lbar_editor = QWidget(); editor = QHBoxLayout(self.lbar_editor); editor.setContentsMargins(0, 0, 0, 0); editor.setSpacing(16)
        column, form = self.group(tr("lbar_group_spot"))
        self.lbar_name = QLineEdit(); self.lbar_name.setMaxLength(60); self.lbar_name.setPlaceholderText(tr("lbar_new_name"))
        self.lbar_name.textChanged.connect(self.changed)
        self.lbar_source = QLineEdit(); self.lbar_source.setPlaceholderText(tr("lbar_file_ph")); self.lbar_source.editingFinished.connect(self.changed)
        pick = QPushButton(tr("lbar_pick")); pick.setObjectName("small"); pick.clicked.connect(self.lbar_pick_file)
        source = QWidget(); line = QHBoxLayout(source); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(6)
        line.addWidget(self.lbar_source, 1); line.addWidget(pick)
        self.lbar_duration = self.stepper(1, 3600, " s", 1, narrow=True)
        form.addRow(self.field(tr("free_name")), self.lbar_name)
        form.addRow(self.field(tr("lbar_file")), source)
        form.addRow(self.field(tr("lbar_duration")), self.lbar_duration)
        editor.addLayout(column, 5)

        column, form = self.group(tr("lbar_group_l"))
        self.lbar_position = self.compact(QComboBox())
        for position in engine.LBAR_POSITIONS:
            self.lbar_position.addItem(tr("lbar_pos_" + position), position)
        self.lbar_position.currentIndexChanged.connect(self.changed)
        self.lbar_size = self.stepper(40, 95, " %", 5, narrow=True); self.lbar_size.setToolTip(tr("lbar_size_tip"))
        self.lbar_ms = self.stepper(0, 5000, " ms", 100, narrow=True)
        form.addRow(self.field(tr("lbar_position")), self.lbar_position)
        form.addRow(self.field(tr("lbar_size")), self.lbar_size)
        form.addRow(self.field(tr("lbar_ms")), self.lbar_ms)
        self.lbar_preview = LBarPreview()
        column.insertWidget(column.count() - 1, self.lbar_preview)   # antes del estiramiento del grupo
        editor.addLayout(column, 5)
        columns.addWidget(self.lbar_editor, 1)
        return page

    def build_lbar_schedule(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(8)
        top = QHBoxLayout(); top.setSpacing(8)
        self.lbar_sched_check = self.toggle(tr("free_sched_enable")); top.addWidget(self.lbar_sched_check)
        top.addStretch()
        add = QPushButton(tr("free_add_row")); add.setObjectName("small"); add.clicked.connect(self.lbar_add_row); top.addWidget(add)
        remove = QPushButton(tr("free_remove_row")); remove.setObjectName("small"); remove.clicked.connect(self.lbar_remove_row); top.addWidget(remove)
        layout.addLayout(top)
        self.lbar_table = self.schedule_table()
        layout.addWidget(self.lbar_table, 1)
        hint = QLabel(tr("lbar_sched_hint")); hint.setObjectName("hint"); hint.setWordWrap(True); layout.addWidget(hint)
        return page

    @staticmethod
    def schedule_table():
        table = QTableWidget(0, 6)
        table.setHorizontalHeaderLabels([tr("lbar_col_" + key) for key in ("spot", "mode", "at", "days", "duration", "match")])
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(40)
        table.setSelectionBehavior(QAbstractItemView.SelectRows); table.setSelectionMode(QAbstractItemView.SingleSelection)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch); header.setSectionResizeMode(5, QHeaderView.Stretch)
        for column, width in ((1, 136), (2, 104), (3, 186), (4, 116)):
            header.setSectionResizeMode(column, QHeaderView.Fixed); table.setColumnWidth(column, width)
        return table

    def lbar_label(self, item):
        return engine.lbar_label(item) or tr("lbar_new_name")

    def current_lbar(self):
        row = self.lbar_list.currentRow()
        return self.lbar_items[row] if 0 <= row < len(self.lbar_items) else None

    def read_lbar_editor(self):
        """Pasa lo que muestra el editor a la publicidad elegida de la biblioteca."""
        item = self.current_lbar()
        if item is None:
            return
        item.update(name=self.lbar_name.text(), source=self.lbar_source.text(), position=self.lbar_position.currentData(),
                    size=self.lbar_size.value(), ms=self.lbar_ms.value(), duration=self.lbar_duration.value())
        item.update(engine.normalize_lbar_item(item))
        self.lbar_preview.set_layout(item["position"], item["size"])
        label = self.lbar_label(item)
        if self.lbar_list.currentItem() and self.lbar_list.currentItem().text() != label:
            self.lbar_list.currentItem().setText(label)
            for row in range(self.lbar_table.rowCount()):   # el nombre también cambia en la programación
                combo = self.lbar_table.cellWidget(row, 0)
                index = combo.findData(item["id"]) if combo else -1
                if index >= 0:
                    combo.setItemText(index, label)

    def load_lbar_editor(self):
        item = self.current_lbar()
        self.lbar_editor.setEnabled(item is not None)
        if item is None:
            return
        was_loading, self.loading = self.loading, True
        self.lbar_name.setText(item["name"]); self.lbar_source.setText(item["source"])
        self.lbar_position.setCurrentIndex(self.lbar_position.findData(item["position"]))
        self.lbar_size.setValue(item["size"]); self.lbar_ms.setValue(item["ms"]); self.lbar_duration.setValue(item["duration"])
        self.lbar_preview.set_layout(item["position"], item["size"])
        self.loading = was_loading

    def fill_lbar(self, lbar):
        """Biblioteca y programación de la L desde la config."""
        self.lbar_items = deepcopy(lbar["items"])
        was_loading, self.loading = self.loading, True
        self.lbar_list.clear()
        for item in self.lbar_items:
            self.lbar_list.addItem(self.lbar_label(item))
        self.lbar_list.setCurrentRow(0 if self.lbar_items else -1)
        self.lbar_sched_check.setChecked(lbar["schedule_enabled"])
        self.fill_lbar_table(lbar["schedule"])
        self.loading = was_loading
        self.load_lbar_editor()

    def fill_lbar_table(self, schedule):
        self.lbar_table.setRowCount(0)
        for entry in schedule:
            self.add_lbar_table_row(entry)

    def add_lbar_table_row(self, entry):
        self.add_schedule_row(self.lbar_table, self.lbar_items, self.lbar_label, entry)

    def add_schedule_row(self, table, items, label, entry):
        """Una fila de programación (la de la L y la de la publicidad con video son iguales)."""
        row = table.rowCount()
        table.insertRow(row)
        spot = self.compact(QComboBox())
        for item in items:
            spot.addItem(label(item), item["id"])
        spot.setCurrentIndex(max(0, spot.findData(entry["item"])))
        spot.currentIndexChanged.connect(self.changed)
        mode = self.compact(QComboBox()); mode.setMinimumContentsLength(6)
        for key in engine.LBAR_MODES:
            mode.addItem(tr("lbar_mode_" + key), key)
        mode.setCurrentIndex(max(0, mode.findData(entry["mode"])))
        at = QLineEdit(); at.setAlignment(Qt.AlignCenter); at.setProperty("seconds", entry["at"])
        days = DayPicker(entry["days"]); days.changed.connect(self.changed)
        duration = self.stepper(0, 3600, " s", 1, narrow=True); duration.setValue(entry["duration"])
        match = QLineEdit(entry["match"]); match.setMaxLength(80); match.textChanged.connect(self.changed)
        for column, widget in enumerate((spot, mode, at, days, duration, match)):
            table.setCellWidget(row, column, widget)
        at.editingFinished.connect(lambda: self.lbar_at_done(mode, at))
        mode.currentIndexChanged.connect(lambda _index: self.lbar_mode_changed(mode, at, days, match))
        self.lbar_mode_changed(mode, at, days, match, notify=False)

    def lbar_mode_changed(self, mode, at, days, match, notify=True):
        """En el bloque el momento es mm:ss y vale el filtro por programa; a una hora, hh:mm:ss y los días."""
        clock = mode.currentData() == "clock"
        seconds = min(int(at.property("seconds") or 0), 86399 if clock else 86400)
        at.setProperty("seconds", seconds)
        at.setText(engine.format_clock(seconds) if clock else engine.format_offset(seconds))
        at.setPlaceholderText("hh:mm:ss" if clock else "mm:ss")
        days.setEnabled(clock); match.setEnabled(not clock)
        if notify:
            self.changed()

    def lbar_at_done(self, mode, at):
        """Deja el momento escrito bien formado; si no se entiende, queda el anterior."""
        clock = mode.currentData() == "clock"
        seconds = (engine.parse_clock if clock else engine.parse_offset)(at.text())
        at.setProperty("seconds", min(seconds, 86400) if seconds is not None else int(at.property("seconds") or 0))
        at.setText(engine.format_clock(at.property("seconds")) if clock else engine.format_offset(at.property("seconds")))
        self.changed()

    def read_lbar_table(self):
        return self.read_schedule_table(self.lbar_table)

    @staticmethod
    def read_schedule_table(table):
        schedule = []
        for row in range(table.rowCount()):
            spot, mode, at, days, duration, match = (table.cellWidget(row, column) for column in range(6))
            if spot is None or spot.currentData() is None:
                continue
            schedule.append({"item": spot.currentData(), "mode": mode.currentData(), "at": int(at.property("seconds") or 0),
                             "days": days.days(), "duration": duration.value(), "match": match.text()})
        return schedule

    def collect_lbar(self):
        if not self.loading:
            self.read_lbar_editor()
        return {"schedule_enabled": self.lbar_sched_check.isChecked(), "items": deepcopy(self.lbar_items),
                "schedule": self.read_lbar_table()}

    def lbar_row_changed(self, _row):
        if not self.loading:
            self.load_lbar_editor()

    def lbar_insert(self, item):
        """Suma una publicidad a la biblioteca, la elige y la ofrece en la programación."""
        item = engine.normalize_lbar_item(item)
        self.lbar_items.append(item)
        self.loading = True
        self.lbar_list.addItem(self.lbar_label(item))
        for row in range(self.lbar_table.rowCount()):
            self.lbar_table.cellWidget(row, 0).addItem(self.lbar_label(item), item["id"])
        self.loading = False
        self.lbar_list.setCurrentRow(len(self.lbar_items) - 1)
        self.changed()

    def lbar_new(self):
        if len(self.lbar_items) >= engine.MAX_LBAR_ITEMS:
            return
        base = dict(self.current_lbar() or engine.DEFAULT_LBAR_ITEM)   # la nueva arranca con la L de la elegida
        base.update(id="", name="", source="")
        self.lbar_insert(base)
        self.lbar_pick_file()

    def lbar_duplicate(self):
        item = self.current_lbar()
        if item is None or len(self.lbar_items) >= engine.MAX_LBAR_ITEMS:
            return
        self.lbar_insert(dict(item, id="", name=self.lbar_label(item) + " (2)"))

    def lbar_delete(self):
        item = self.current_lbar()
        if item is None:
            return
        answer = QMessageBox.question(self, tr("tab_lbar"), tr("lbar_delete_ask", name=self.lbar_label(item)))
        if answer != QMessageBox.Yes:
            return
        row = self.lbar_list.currentRow()
        schedule = [entry for entry in self.read_lbar_table() if entry["item"] != item["id"]]
        del self.lbar_items[row]
        self.loading = True
        self.lbar_list.takeItem(row)
        self.fill_lbar_table(schedule)
        self.lbar_list.setCurrentRow(min(row, len(self.lbar_items) - 1))
        self.loading = False
        self.load_lbar_editor()
        self.changed()

    def lbar_pick_file(self):
        item = self.current_lbar()
        if item is None:
            return
        patterns = " ".join("*" + extension for extension in sorted(engine.LBAR_FILE_EXT))
        start = str(Path(item["source"]).parent) if item["source"] else ""
        path, _ = QFileDialog.getOpenFileName(self, tr("lbar_pick_title"), start, f"{tr('lbar_filter')} ({patterns})")
        if path:
            self.lbar_source.setText(str(Path(path)))
            self.changed()

    def lbar_add_row(self):
        if not self.lbar_items or self.lbar_table.rowCount() >= engine.MAX_LBAR_SCHEDULE:
            return
        item = self.current_lbar() or self.lbar_items[0]
        self.add_lbar_table_row({"item": item["id"], "mode": "block", "at": 0, "days": [], "duration": 0, "match": ""})
        self.lbar_table.selectRow(self.lbar_table.rowCount() - 1)
        self.changed()

    def lbar_remove_row(self):
        row = self.lbar_table.currentRow()
        if row < 0:
            return
        self.lbar_table.removeRow(row)
        self.changed()

    def update_lbar_info(self, paused=False):
        if self.lbar_shown:
            until = datetime.fromtimestamp(self.lbar_shown["until"]).strftime("%H:%M:%S")
            text = tr("lbar_state_on", name=self.lbar_shown["name"], time=until)
        else:
            text = tr("lbar_state_break" if paused else "lbar_state_off")
        if self.lbar_info.text() != text:
            self.lbar_info.setText(text)

    def fire_lbar(self):
        """El operador pone ya la publicidad elegida, por su duración, por encima de la programación."""
        self.apply_timer.stop()
        self.config = self.collect()
        item = self.current_lbar()
        if item is None or not item["source"]:
            self.set_status(tr("lbar_none"), error=True)
            return
        now = time.time()
        self.lbar_manual = {"key": f"manual|{item['id']}|{now}", "item": dict(item), "start": now, "until": now + item["duration"]}
        self.lbar_retry_at = 0.0
        self.apply_changes()
        self.tick_lbar()

    def hide_lbar(self):
        """El operador saca la L: la tirada a mano o la programada (ésa no vuelve a entrar en esta salida)."""
        self.lbar_manual = None
        due = engine.lbar_due(self.config, self.playout_program or self.vmix_program)
        self.lbar_skip = due["key"] if due else None
        self.lbar_retry_at = 0.0
        if not self.lbar_busy:   # si hay una orden en camino, el próximo segundo la corrige
            self.send_lbar(None)

    def tick_lbar(self):
        """Cada segundo: pone o saca la L en el motor según la programación o lo que tiró el operador.
        Durante una tanda (de Playout o de Break) la programada no entra; la tirada a mano, sí."""
        now = time.time()
        if self.lbar_manual and now >= self.lbar_manual["until"]:
            self.lbar_manual = None
        playout = self.playout_program
        # Cerca del cambio de Playout tampoco: entraría sobre lo que ya sale (y sobre la tanda).
        paused = (engine.break_on_air() or (playout is not None and not playout["now"])
                  or engine.program_changing(playout))
        due = None if paused else engine.lbar_due(self.config, playout or self.vmix_program)
        if due and due["key"] == self.lbar_skip:
            due = None
        due = self.lbar_manual or due
        if self.lbar_shown and now >= self.lbar_shown["until"] + 2:
            self.lbar_shown = None   # la salida ya terminó aunque el motor no haya contestado al sacarla
        self.update_lbar_info(paused)
        key = due["key"] if due else None
        if self.lbar_busy or key == self.lbar_on_key or now < self.lbar_retry_at:
            return
        self.send_lbar(due)

    def send_lbar(self, due):
        """LBarIn o LBarOut al motor de TopoPro, por la misma API que vMix. En vMix (no tiene LBarIn)
        la L la dibuja la página y Titles achica el programa, como en el zoom."""
        config, item = self.config, (due["item"] if due else None)
        source = item["source"] if item else ""
        if not self.mixer_native_lbar or (item is None and self.lbar_emulated):
            return self.send_lbar_page(due)
        if item and "://" not in source and not Path(source).is_file():
            self.lbar_retry_at = time.time() + 10
            self.set_status(tr("lbar_missing", path=source), error=True)
            if self.lbar_on_key is not None:
                self.send_lbar(None)   # no queda al aire la anterior pasada de su horario
            return
        self.lbar_busy = True

        def work():
            vmix = engine.VMix(engine.vmix_url(config), timeout=2.0)
            if item is None:
                vmix.function("LBarOut")
            else:
                vmix.function("LBarIn", **engine.lbar_params(item, engine.vmix_is_remote(config)))

        def done(_result):
            self.lbar_busy, self.lbar_retry_at = False, 0.0
            self.lbar_on_key = due["key"] if due else None
            self.lbar_shown = {"name": self.lbar_label(item), "until": due["until"]} if item else None
            self.set_status(tr("lbar_on", name=self.lbar_label(item)) if item else tr("lbar_off"))
            self.update_lbar_info()

        def failed(error):
            self.lbar_busy = False
            self.lbar_retry_at = time.time() + 10
            self.set_status(tr("lbar_failed", error=error[:100]), error=True)
        self.run_task(work, done, failed)

    def send_lbar_page(self, due):
        """La L en vMix: la publicidad pasa a lbar/ (un video a WebM, la primera vez puede tardar) y la capa
        del zoom de la página la muestra con el hueco del programa; tick_zoom achica el programa hasta ahí."""
        item = due["item"] if due else None
        source = item["source"] if item else ""
        if item and not Path(source).is_file():
            self.lbar_retry_at = time.time() + 10
            self.set_status(tr("lbar_missing", path=source), error=True)
            if self.lbar_on_key is not None:
                self.send_lbar_page(None)
            return
        self.lbar_busy = True

        def done(media):
            self.lbar_busy, self.lbar_retry_at = False, 0.0
            self.lbar_on_key = due["key"] if due else None
            self.lbar_shown = {"name": self.lbar_label(item), "until": due["until"]} if item else None
            self.lbar_emulated = ({"key": "lbar|" + due["key"], "src": media["src"], "kind": media["kind"],
                                   "rect": engine.lbar_rect(item), "ms": item["ms"]} if item else None)
            self.set_status(tr("lbar_on", name=self.lbar_label(item)) if item else tr("lbar_off"))
            self.update_lbar_info()
            self.tick_zoom()

        def failed(error):
            self.lbar_busy = False
            self.lbar_retry_at = time.time() + 10
            self.set_status(tr("lbar_failed", error=error[:100]), error=True)
        self.run_task(lambda: engine.stage_lbar_media(source) if item else None, done, failed)

    # --------------------------------------------------------------- zoom
    def build_zoom_tab(self):
        self.zoom_items: list[dict] = []
        self.zoom_media = {"background": "", "background_kind": "", "background_name": ""}
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(18, 14, 18, 14); layout.setSpacing(10)
        top = QHBoxLayout(); top.setSpacing(8)
        self.zoom_stack = QStackedWidget()
        for index, key in enumerate(("free_library", "zoom_design", "free_schedule")):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setCheckable(True); button.setAutoExclusive(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda _=False, i=index: self.zoom_stack.setCurrentIndex(i))
            top.addWidget(button)
        self.zoom_info = QLabel(tr("zoom_state_off")); self.zoom_info.setObjectName("hint")
        self.zoom_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        top.addSpacing(8); top.addWidget(self.zoom_info, 1)
        self.zoom_prev = QPushButton("◀"); self.zoom_prev.setObjectName("small"); self.zoom_prev.clicked.connect(lambda: self.zoom_step(-1))
        self.zoom_count = QLabel(""); self.zoom_count.setObjectName("hint"); self.zoom_count.setMinimumWidth(56); self.zoom_count.setAlignment(Qt.AlignCenter)
        self.zoom_next = QPushButton("▶"); self.zoom_next.setObjectName("small"); self.zoom_next.clicked.connect(lambda: self.zoom_step(1))
        for widget in (self.zoom_prev, self.zoom_count, self.zoom_next):
            top.addWidget(widget)
        fire = QPushButton(tr("free_fire")); fire.setObjectName("freeFire"); fire.clicked.connect(self.fire_zoom); top.addWidget(fire)
        out = QPushButton(tr("free_out")); out.setObjectName("freeOut"); out.clicked.connect(self.hide_zoom); top.addWidget(out)
        layout.addLayout(top)
        self.zoom_stack.addWidget(self.build_zoom_library())
        self.zoom_stack.addWidget(self.build_zoom_design())
        self.zoom_stack.addWidget(self.build_zoom_schedule())
        layout.addWidget(self.zoom_stack, 1)
        return page

    def build_zoom_library(self):
        page = QWidget(); columns = QHBoxLayout(page); columns.setContentsMargins(0, 0, 0, 0); columns.setSpacing(16)
        left = QWidget(); left.setFixedWidth(210)
        box = QVBoxLayout(left); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(6)
        self.zoom_list = QListWidget(); self.zoom_list.currentRowChanged.connect(self.zoom_row_changed)
        self.zoom_list.itemDoubleClicked.connect(lambda _item: self.fire_zoom())
        box.addWidget(self.zoom_list, 1)
        for keys in ((("zoom_add_files", self.zoom_add_files), ("zoom_add_text", self.zoom_add_text), ("zoom_add_input", self.zoom_add_input)),
                     (("free_dup", self.zoom_duplicate), ("free_delete", self.zoom_delete))):
            row = QHBoxLayout(); row.setSpacing(4)
            for key, slot in keys:
                button = QPushButton(tr(key)); button.setObjectName("small"); button.setStyleSheet("padding:0 6px;")
                button.clicked.connect(slot); row.addWidget(button)
            box.addLayout(row)
        columns.addWidget(left)

        self.zoom_editor = QWidget(); editor = QVBoxLayout(self.zoom_editor); editor.setContentsMargins(0, 0, 0, 0); editor.setSpacing(8)
        column, form = self.group(tr("zoom_group_content"))
        self.zoom_form = form
        self.zoom_name = QLineEdit(); self.zoom_name.setMaxLength(60); self.zoom_name.textChanged.connect(self.changed)
        form.addRow(self.field(tr("free_name")), self.zoom_name)
        self.zoom_source = QLabel(""); self.zoom_source.setObjectName("hint")
        self.zoom_source.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        replace = QPushButton(tr("zoom_replace")); replace.setObjectName("small"); replace.clicked.connect(self.zoom_replace_files)
        source = QWidget(); line = QHBoxLayout(source); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(6)
        line.addWidget(self.zoom_source, 1); line.addWidget(replace)
        self.zoom_source_row = source
        form.addRow(self.field(tr("zoom_source")), source)
        self.zoom_input_combo = self.compact(QComboBox()); self.zoom_input_combo.setEditable(True)
        self.zoom_input_combo.lineEdit().setPlaceholderText(tr("zoom_input_ph"))
        self.zoom_input_combo.currentTextChanged.connect(self.changed)
        form.addRow(self.field(tr("zoom_input")), self.zoom_input_combo)
        self.zoom_verse = self.compact(QComboBox()); self.zoom_verse.activated.connect(self.zoom_verse_picked)
        form.addRow(self.field(""), self.zoom_verse)
        self.zoom_ref = QLineEdit(); self.zoom_ref.setMaxLength(80); self.zoom_ref.setPlaceholderText(tr("zoom_ref_ph"))
        self.zoom_ref.textChanged.connect(self.changed)
        form.addRow(self.field(tr("zoom_ref")), self.zoom_ref)
        self.zoom_text = QPlainTextEdit(); self.zoom_text.setFixedHeight(84); self.zoom_text.textChanged.connect(self.changed)
        form.addRow(self.field(tr("zoom_text")), self.zoom_text)
        media = QWidget(); line = QHBoxLayout(media); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(14)
        self.zoom_audio = self.toggle(tr("zoom_audio")); self.zoom_loop = self.toggle(tr("zoom_loop"))
        line.addWidget(self.zoom_audio); line.addWidget(self.zoom_loop); line.addStretch()
        self.zoom_media_row = media
        form.addRow(self.field(""), media)
        self.zoom_duration = self.stepper(1, 7200, " s", 5, narrow=True)
        form.addRow(self.field(tr("zoom_duration")), self.zoom_duration)
        hint = QLabel(tr("zoom_keys_hint")); hint.setObjectName("hint"); hint.setWordWrap(True)
        column.insertWidget(column.count() - 1, hint)
        editor.addLayout(column, 1)
        columns.addWidget(self.zoom_editor, 3)
        self.zoom_preview = ZoomPreview()
        columns.addWidget(self.zoom_preview, 4)
        return page

    def build_zoom_design(self):
        page = QWidget(); columns = QHBoxLayout(page); columns.setContentsMargins(0, 0, 0, 0); columns.setSpacing(16)
        column, form = self.group(tr("zoom_group_boxes"))
        self.zoom_rects = {}
        for key, label in (("content", "zoom_box_content"), ("program", "zoom_box_program")):
            row = QWidget(); line = QHBoxLayout(row); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(4)
            steppers = {}
            for part, high in (("x", 1880), ("y", 1040), ("w", 1920), ("h", 1080)):
                steppers[part] = self.stepper(0 if part in "xy" else 40, high, "", 5, narrow=True)
                line.addWidget(steppers[part])
            self.zoom_rects[key] = steppers
            form.addRow(self.field(tr(label)), row)
        self.zoom_fit = self.compact(QComboBox())
        for key in engine.ZOOM_FITS:
            self.zoom_fit.addItem(tr("zoom_fit_" + key), key)
        self.zoom_fit.currentIndexChanged.connect(self.changed)
        form.addRow(self.field(tr("zoom_fit")), self.zoom_fit)
        self.zoom_ms = self.stepper(0, 5000, " ms", 100, narrow=True); form.addRow(self.field(tr("zoom_ms")), self.zoom_ms)
        self.zoom_radius = self.stepper(0, 80, " px", 2, narrow=True); form.addRow(self.field(tr("zoom_radius")), self.zoom_radius)
        self.zoom_hide = self.toggle(tr("zoom_hide")); form.addRow(self.field(""), self.zoom_hide)
        label = QLabel(tr("zoom_group_handoff")); label.setObjectName("group")
        column.insertWidget(column.count() - 1, label)
        handoff = self.form()
        self.zoom_handoff = self.toggle(tr("zoom_handoff")); handoff.addRow(self.field(""), self.zoom_handoff)
        self.zoom_handoff_seconds = self.stepper(5, 120, " s", 5, narrow=True)
        handoff.addRow(self.field(tr("zoom_handoff_seconds")), self.zoom_handoff_seconds)
        row = QWidget(); line = QHBoxLayout(row); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(4)
        self.zoom_content_overlay = self.stepper(1, 8, "", 1, narrow=True)
        self.zoom_camera_overlay = self.stepper(1, 8, "", 1, narrow=True)
        self.zoom_overlays_auto = self.toggle(tr("zoom_overlays_auto")); self.zoom_overlays_auto.setToolTip(tr("zoom_overlays_auto_tip"))
        line.addWidget(self.zoom_overlays_auto); line.addWidget(self.zoom_content_overlay); line.addWidget(self.zoom_camera_overlay)
        handoff.addRow(self.field(tr("zoom_overlays")), row)
        column.insertLayout(column.count() - 1, handoff)
        # Si los overlays quedan debajo del de Titles, el aviso va en lugar de la ayuda (no suma alto a la pestaña).
        self.zoom_handoff_hint = hint = QLabel(tr("zoom_handoff_hint")); hint.setObjectName("hint"); hint.setWordWrap(True)
        column.insertWidget(column.count() - 1, hint)
        columns.addLayout(column, 5)

        column, form = self.group(tr("zoom_group_look"))
        self.zoom_bg_label = QLabel(tr("zoom_bg_none")); self.zoom_bg_label.setObjectName("hint")
        self.zoom_bg_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        pick = QPushButton(tr("zoom_bg_pick")); pick.setObjectName("small"); pick.clicked.connect(self.zoom_pick_background)
        remove = QPushButton(tr("zoom_bg_remove")); remove.setObjectName("small"); remove.clicked.connect(self.zoom_remove_background)
        row = QWidget(); line = QHBoxLayout(row); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(6)
        line.addWidget(self.zoom_bg_label, 1); line.addWidget(pick); line.addWidget(remove)
        form.addRow(self.field(tr("zoom_background")), row)
        self.zoom_font = QFontComboBox(); self.zoom_font.currentFontChanged.connect(self.changed)
        form.addRow(self.field(tr("zoom_font")), self.zoom_font)
        self.zoom_text_size = self.stepper(16, 200, " px", 2, narrow=True)
        form.addRow(self.field(tr("zoom_text_size")), self.zoom_text_size)
        self.zoom_colors = {key: ColorButton(engine.DEFAULT_ZOOM[key], compact=True) for key in ("text_fg", "ref_fg", "box_bg")}
        row = QWidget(); line = QHBoxLayout(row); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(6)
        for button in self.zoom_colors.values():
            button.changed.connect(self.changed); line.addWidget(button)
        form.addRow(self.field(tr("zoom_colors")), row)
        self.zoom_box_opacity = self.stepper(0, 100, " %", 5, narrow=True)
        form.addRow(self.field(tr("zoom_box_opacity")), self.zoom_box_opacity)
        columns.addLayout(column, 5)
        self.zoom_design_preview = ZoomPreview()
        columns.addWidget(self.zoom_design_preview, 4)
        return page

    def build_zoom_schedule(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(8)
        top = QHBoxLayout(); top.setSpacing(8)
        self.zoom_sched_check = self.toggle(tr("free_sched_enable")); top.addWidget(self.zoom_sched_check)
        top.addStretch()
        add = QPushButton(tr("free_add_row")); add.setObjectName("small"); add.clicked.connect(self.zoom_add_row); top.addWidget(add)
        remove = QPushButton(tr("free_remove_row")); remove.setObjectName("small"); remove.clicked.connect(self.zoom_remove_row); top.addWidget(remove)
        layout.addLayout(top)
        self.zoom_table = self.schedule_table()
        layout.addWidget(self.zoom_table, 1)
        hint = QLabel(tr("zoom_sched_hint")); hint.setObjectName("hint"); hint.setWordWrap(True); layout.addWidget(hint)
        return page

    def zoom_label(self, item):
        return engine.zoom_label(item) or tr("zoom_new_text")

    def current_zoom(self):
        row = self.zoom_list.currentRow()
        return self.zoom_items[row] if 0 <= row < len(self.zoom_items) else None

    def zoom_kind_text(self, item):
        if item["kind"] == "sequence":
            return tr("zoom_kind_sequence", n=len(item["files"]))
        return tr("zoom_kind_" + item["kind"]) + (f" · {item['source_name']}" if item["source_name"] else "")

    def read_zoom_editor(self):
        item = self.current_zoom()
        if item is None:
            return
        item.update(name=self.zoom_name.text(), ref=self.zoom_ref.text(), text=self.zoom_text.toPlainText(),
                    audio=self.zoom_audio.isChecked(), loop=self.zoom_loop.isChecked(), duration=self.zoom_duration.value())
        if item["kind"] == "input":
            item["input"] = self.zoom_input_combo.currentText().strip()
        item.update(engine.normalize_zoom_item(item))
        self.relabel_zoom(item)

    def relabel_zoom(self, item):
        label = self.zoom_label(item)
        row = next((i for i, other in enumerate(self.zoom_items) if other is item), -1)
        if row >= 0 and self.zoom_list.item(row) and self.zoom_list.item(row).text() != label:
            self.zoom_list.item(row).setText(label)
            for table_row in range(self.zoom_table.rowCount()):   # el nombre también cambia en la programación
                combo = self.zoom_table.cellWidget(table_row, 0)
                index = combo.findData(item["id"]) if combo else -1
                if index >= 0:
                    combo.setItemText(index, label)

    def load_zoom_editor(self):
        item = self.current_zoom()
        self.zoom_editor.setEnabled(item is not None)
        if item is None:
            return
        was_loading, self.loading = self.loading, True
        text = item["kind"] == "text"
        self.zoom_name.setText(item["name"]); self.zoom_ref.setText(item["ref"]); self.zoom_text.setPlainText(item["text"])
        self.zoom_audio.setChecked(item["audio"]); self.zoom_loop.setChecked(item["loop"]); self.zoom_duration.setValue(item["duration"])
        self.zoom_source.setText(self.zoom_kind_text(item))
        live = item["kind"] == "input"
        for widget in (self.zoom_ref, self.zoom_text, self.zoom_verse):
            self.zoom_form.setRowVisible(widget, text)
        self.zoom_form.setRowVisible(self.zoom_source_row, not text and not live)
        self.zoom_form.setRowVisible(self.zoom_media_row, item["kind"] == "video")
        self.zoom_form.setRowVisible(self.zoom_input_combo, live)
        if live:
            self.zoom_input_combo.clear()
            self.zoom_input_combo.addItems([i["title"] for i in self.vmix_inputs if i["title"].casefold() != self.config["input_name"].casefold()])
            self.zoom_input_combo.setCurrentText(item["input"])
        if text:
            self.fill_zoom_verses()
        self.loading = was_loading
        self.update_zoom_preview()

    def fill_zoom_verses(self):
        self.zoom_verse.clear()
        self.zoom_verse.addItem(tr("zoom_verse_pick"), None)
        for verse in engine.verse_items(self.config) or engine.builtin_verses(current_language()):
            self.zoom_verse.addItem(f"{verse['ref']} — {verse['text'][:60]}", verse)

    def zoom_verse_picked(self, index):
        verse = self.zoom_verse.itemData(index)
        if not verse:
            return
        self.zoom_ref.setText(verse["ref"]); self.zoom_text.setPlainText(verse["text"])
        self.zoom_verse.setCurrentIndex(0)

    def fill_zoom(self, zoom):
        self.zoom_items = deepcopy(zoom["items"])
        self.zoom_media = {key: zoom[key] for key in ("background", "background_kind", "background_name")}
        was_loading, self.loading = self.loading, True
        self.zoom_list.clear()
        for item in self.zoom_items:
            self.zoom_list.addItem(self.zoom_label(item))
        self.zoom_list.setCurrentRow(0 if self.zoom_items else -1)
        for key, steppers in self.zoom_rects.items():
            for part, stepper in steppers.items():
                stepper.setValue(zoom[key][part])
        self.zoom_fit.setCurrentIndex(self.zoom_fit.findData(zoom["fit"]))
        self.zoom_ms.setValue(zoom["ms"]); self.zoom_radius.setValue(zoom["radius"]); self.zoom_hide.setChecked(zoom["hide_graphics"])
        self.zoom_font.setCurrentFont(QFont(zoom["font"])); self.zoom_text_size.setValue(zoom["text_size"])
        for key, button in self.zoom_colors.items():
            button.set_color(zoom[key])
        self.zoom_box_opacity.setValue(zoom["box_opacity"])
        self.zoom_handoff.setChecked(zoom["handoff"]); self.zoom_handoff_seconds.setValue(zoom["handoff_seconds"])
        self.zoom_content_overlay.setValue(zoom["content_overlay"]); self.zoom_camera_overlay.setValue(zoom["camera_overlay"])
        self.zoom_overlays_auto.setChecked(zoom["overlays_auto"])
        self.zoom_bg_label.setText(zoom["background_name"] or tr("zoom_bg_none"))
        self.zoom_sched_check.setChecked(zoom["schedule_enabled"])
        self.zoom_table.setRowCount(0)
        for entry in zoom["schedule"]:
            self.add_schedule_row(self.zoom_table, self.zoom_items, self.zoom_label, entry)
        self.loading = was_loading
        self.load_zoom_editor()

    def update_zoom_overlays(self):
        """En automático muestra los overlays que va a usar; avisa si quedarían debajo del de Titles."""
        zoom, base = self.config["zoom"], self.config["overlay"]
        auto = self.zoom_overlays_auto.isChecked() and base <= 6
        was_loading, self.loading = self.loading, True
        self.zoom_content_overlay.setValue(zoom["content_overlay"]); self.zoom_camera_overlay.setValue(zoom["camera_overlay"])
        self.loading = was_loading
        self.zoom_content_overlay.setEnabled(not auto); self.zoom_camera_overlay.setEnabled(not auto)
        self.zoom_overlays_below = min(zoom["content_overlay"], zoom["camera_overlay"]) <= base
        self.zoom_handoff_hint.setText(tr("zoom_overlays_below", n=base) if self.zoom_overlays_below else tr("zoom_handoff_hint"))
        self.zoom_handoff_hint.setStyleSheet("color:#ff6b6b;" if self.zoom_overlays_below else "")

    def collect_zoom(self):
        if not self.loading:
            self.read_zoom_editor()
        zoom = dict(self.zoom_media)
        for key, steppers in self.zoom_rects.items():
            zoom[key] = {part: stepper.value() for part, stepper in steppers.items()}
        zoom.update(fit=self.zoom_fit.currentData(), ms=self.zoom_ms.value(), radius=self.zoom_radius.value(),
                    hide_graphics=self.zoom_hide.isChecked(), font=self.zoom_font.currentFont().family(),
                    text_size=self.zoom_text_size.value(), box_opacity=self.zoom_box_opacity.value(),
                    handoff=self.zoom_handoff.isChecked(), handoff_seconds=self.zoom_handoff_seconds.value(),
                    content_overlay=self.zoom_content_overlay.value(), camera_overlay=self.zoom_camera_overlay.value(),
                    overlays_auto=self.zoom_overlays_auto.isChecked(),
                    schedule_enabled=self.zoom_sched_check.isChecked(), items=deepcopy(self.zoom_items),
                    schedule=self.read_schedule_table(self.zoom_table))
        zoom.update({key: button.color for key, button in self.zoom_colors.items()})
        return zoom

    def zoom_row_changed(self, _row):
        if not self.loading:
            self.load_zoom_editor()

    def zoom_insert(self, item):
        if len(self.zoom_items) >= engine.MAX_ZOOM_ITEMS:
            return None
        item = engine.normalize_zoom_item(item)
        self.zoom_items.append(item)
        self.loading = True
        self.zoom_list.addItem(self.zoom_label(item))
        for row in range(self.zoom_table.rowCount()):
            self.zoom_table.cellWidget(row, 0).addItem(self.zoom_label(item), item["id"])
        self.loading = False
        self.zoom_list.setCurrentRow(len(self.zoom_items) - 1)
        self.changed()
        return item

    def zoom_pick_paths(self):
        patterns = " ".join("*" + extension for extension in sorted(engine.ZOOM_SOURCE_EXT))
        paths, _ = QFileDialog.getOpenFileNames(self, tr("zoom_pick_title"), "", f"{tr('zoom_filter')} ({patterns})")
        return [Path(path) for path in paths]

    def zoom_add_files(self):
        paths = self.zoom_pick_paths()
        if paths:
            self.import_zoom_files(None, paths)

    def zoom_replace_files(self):
        item = self.current_zoom()
        paths = self.zoom_pick_paths() if item else []
        if paths:
            self.import_zoom_files(item, paths)

    def import_zoom_files(self, item, paths):
        """Copia a la carpeta de la página; un video se pasa a WebM (puede tardar)."""
        self.set_status(tr("zoom_copying", name=paths[0].name if len(paths) == 1 else paths[0].parent.name))

        def done(media):
            target = item
            if target is None:
                target = self.zoom_insert(dict(media, name=""))
            elif any(other is target for other in self.zoom_items):
                target.update(media)
                target.update(engine.normalize_zoom_item(target))
                self.relabel_zoom(target)
                if target is self.current_zoom():
                    self.load_zoom_editor()
                self.changed()
            self.set_status(tr("status_saved"))
            self.prune_zoom()
        self.run_task(lambda: engine.import_zoom_media(paths), done,
                      lambda error: self.set_status(tr("zoom_import_failed", error=error[:100]), error=True))

    def zoom_add_text(self):
        verses = engine.verse_items(self.config) or engine.builtin_verses(current_language())
        first = verses[0] if verses else {"ref": "", "text": ""}
        self.zoom_insert({"kind": "text", "ref": first["ref"], "text": first["text"]})

    def zoom_add_input(self):
        """Un input del mezclador en vivo para el recuadro de contenido (otra cámara, la PC de las diapositivas…)."""
        names = [i["title"] for i in self.vmix_inputs if i["title"].casefold() != self.config["input_name"].casefold()]
        self.zoom_insert({"kind": "input", "input": names[0] if names else ""})

    def zoom_duplicate(self):
        item = self.current_zoom()
        if item is not None:
            self.zoom_insert(dict(item, id="", name=self.zoom_label(item) + " (2)"))

    def zoom_delete(self):
        item = self.current_zoom()
        if item is None:
            return
        if QMessageBox.question(self, tr("tab_zoom"), tr("zoom_delete_ask", name=self.zoom_label(item))) != QMessageBox.Yes:
            return
        row = self.zoom_list.currentRow()
        schedule = [entry for entry in self.read_schedule_table(self.zoom_table) if entry["item"] != item["id"]]
        del self.zoom_items[row]
        self.loading = True
        self.zoom_list.takeItem(row)
        self.zoom_table.setRowCount(0)
        for entry in schedule:
            self.add_schedule_row(self.zoom_table, self.zoom_items, self.zoom_label, entry)
        self.zoom_list.setCurrentRow(min(row, len(self.zoom_items) - 1))
        self.loading = False
        self.load_zoom_editor()
        if self.zoom_state["item"] == item["id"]:
            self.hide_zoom()
        self.changed()
        self.prune_zoom()

    def zoom_pick_background(self):
        patterns = " ".join("*" + extension for extension in sorted(engine.ZOOM_SOURCE_EXT))
        path, _ = QFileDialog.getOpenFileName(self, tr("zoom_bg_title"), "", f"{tr('zoom_filter')} ({patterns})")
        if not path:
            return
        self.set_status(tr("zoom_copying", name=Path(path).name))

        def done(media):
            self.zoom_media = media
            self.zoom_bg_label.setText(media["background_name"])
            self.changed()
            self.set_status(tr("status_saved"))
            self.prune_zoom()
        self.run_task(lambda: engine.import_zoom_background(Path(path)), done,
                      lambda error: self.set_status(tr("zoom_import_failed", error=error[:100]), error=True))

    def zoom_remove_background(self):
        self.zoom_media = {"background": "", "background_kind": "", "background_name": ""}
        self.zoom_bg_label.setText(tr("zoom_bg_none"))
        self.changed()
        self.prune_zoom()

    def prune_zoom(self):
        config = self.collect()
        self.run_task(lambda: engine.prune_zoom_media(config), lambda _result: None, lambda _error: None)

    def zoom_add_row(self):
        if not self.zoom_items or self.zoom_table.rowCount() >= engine.MAX_ZOOM_SCHEDULE:
            return
        item = self.current_zoom() or self.zoom_items[0]
        self.add_schedule_row(self.zoom_table, self.zoom_items, self.zoom_label,
                              {"item": item["id"], "mode": "block", "at": 0, "days": [], "duration": 0, "match": ""})
        self.zoom_table.selectRow(self.zoom_table.rowCount() - 1)
        self.changed()

    def zoom_remove_row(self):
        row = self.zoom_table.currentRow()
        if row >= 0:
            self.zoom_table.removeRow(row)
            self.changed()

    # Al aire: la página (fondo y contenido) y el mezclador (el programa achicado).
    def zoom_item_on_air(self):
        return next((item for item in self.config["zoom"]["items"] if item["id"] == self.zoom_state["item"]), None)

    def update_zoom_preview(self):
        if not hasattr(self, "zoom_preview"):
            return
        on_air = self.zoom_item_on_air() if self.zoom_state["on"] else None
        shown = self.current_zoom()
        index = self.zoom_state["index"] if on_air and shown and on_air["id"] == shown["id"] else 0
        self.zoom_preview.set_data(self.config["zoom"], shown, index)
        self.zoom_design_preview.set_data(self.config["zoom"], on_air or shown, self.zoom_state["index"] if on_air else 0)
        sequence = on_air is not None and on_air["kind"] == "sequence"
        self.zoom_count.setText(tr("zoom_counter", i=self.zoom_state["index"] + 1, n=len(on_air["files"])) if sequence else "")
        self.zoom_prev.setEnabled(sequence); self.zoom_next.setEnabled(sequence)
        text = tr("zoom_state_on", name=self.zoom_label(on_air)) if on_air else tr("zoom_state_off")
        if self.zoom_info.text() != text:
            self.zoom_info.setText(text)

    def write_zoom_state(self):
        try:
            engine.write_zoom(self.config, self.zoom_state)
        except OSError as exc:
            self.set_status(str(exc), error=True)
        self.update_zoom_preview()

    def zoom_can_step(self):
        item = self.zoom_item_on_air() if self.zoom_state["on"] else None
        return item is not None and item["kind"] == "sequence"

    def zoom_step(self, direction):
        """Flecha: imagen siguiente o anterior de la secuencia al aire."""
        item = self.zoom_item_on_air() if self.zoom_state["on"] else None
        if item is None or item["kind"] != "sequence":
            return
        index = max(0, min(len(item["files"]) - 1, self.zoom_state["index"] + direction))
        if index != self.zoom_state["index"]:
            self.zoom_state["index"] = index
            self.write_zoom_state()

    def fire_zoom(self):
        """El operador pone ya el contenido elegido; queda hasta Sacar (por encima de la programación)."""
        if self.handoff:
            return   # durante el empalme manda Playout
        self.apply_timer.stop()
        self.config = self.collect()
        self.apply_changes()
        item = self.current_zoom()
        if item is None or not engine.zoom_usable(item):
            self.set_status(tr("zoom_none"), error=True)
            return
        self.zoom_manual = {"key": f"manual|{item['id']}|{time.time()}", "item": dict(item)}
        self.tick_zoom()

    def hide_zoom(self):
        """El operador saca el zoom: el tirado a mano o el programado (ése no vuelve en esta salida)."""
        if self.handoff:
            self.handoff_finish()   # termina el empalme ya: lo que sigue a pantalla completa
            return
        self.zoom_manual = None
        due = engine.zoom_due(self.config, self.playout_program or self.vmix_program)
        self.zoom_skip = due["key"] if due else None
        self.zoom_go(None)

    def tick_zoom(self):
        """Cada segundo: qué zoom corresponde (a mano o programado) y, si está al aire, que el
        mezclador tenga achicado el input que está al aire ahora (Playout pudo haber cambiado)."""
        self.handoff_heartbeat()
        if self.handoff or self.handoff_check():
            return   # el empalme tiene prioridad sobre el zoom a mano y el programado
        playout = self.playout_program
        paused = engine.break_on_air() or (playout is not None and not playout["now"])
        due = None if paused else engine.zoom_due(self.config, playout or self.vmix_program)
        if due and due["key"] == self.zoom_skip:
            due = None
        due = self.zoom_manual or due
        if due is None and self.lbar_emulated:
            # La L de vMix usa la misma capa que el zoom; si hay un zoom, el zoom gana.
            due = {"key": self.lbar_emulated["key"], "item": {"id": engine.LBAR_ITEM}}
        key = due["key"] if due else None
        if key != self.zoom_on_key:
            self.zoom_go(due)
        elif self.zoom_state["on"]:
            self.sync_zoom_mixer()
        if paused and not self.zoom_state["on"] and self.zoom_info.text() != tr("zoom_state_break") and self.config["zoom"]["schedule_enabled"]:
            self.zoom_info.setText(tr("zoom_state_break"))

    def zoom_go(self, due):
        """Pone (due) o saca (None) el zoom: la página ya, el mezclador en segundo plano."""
        self.zoom_on_key = due["key"] if due else None
        if due:
            same = self.zoom_state["on"] and self.zoom_state["item"] == due["item"]["id"]
            self.zoom_state = {"on": True, "item": due["item"]["id"], "index": self.zoom_state["index"] if same else 0}
            if due["item"]["id"] == engine.LBAR_ITEM:
                self.zoom_state["lbar"] = dict(self.lbar_emulated)   # el estado de la L ya lo muestra send_lbar_page
            else:
                self.set_status(tr("zoom_on", name=self.zoom_label(due["item"])))
        else:
            if not self.zoom_state["on"]:
                return
            was_lbar = self.zoom_state["item"] == engine.LBAR_ITEM
            previous_lbar = self.zoom_state.get("lbar")
            self.zoom_state = {"on": False, "item": None, "index": 0}
            if was_lbar and previous_lbar:
                # La página sale con el fondo y el hueco de la L (no con los del zoom).
                self.zoom_state["lbar"] = previous_lbar
            if not was_lbar:
                self.set_status(tr("zoom_off"))
        self.write_zoom_state()
        self.sync_zoom_mixer()

    def sync_zoom_mixer(self):
        """Que el mezclador coincida con la página: con el zoom, el input al aire achicado hasta el
        recuadro de la cámara (animado al entrar); sin zoom, de vuelta a pantalla completa."""
        if self.handoff:
            return
        if self.zoom_busy:
            self.zoom_resync = True
            return
        self.zoom_busy = True
        config, want, current, sent = self.config, self.zoom_state["on"], self.zoom_input, self.zoom_frame_sent
        zoom = config["zoom"]
        lbar = self.zoom_state.get("lbar") if want else None
        # La L de vMix: el programa va al hueco de la L, con la animación de la L (también al salir).
        frame = engine.zoom_frame(lbar["rect"], "fill") if lbar else engine.zoom_frame(zoom["program"], zoom["fit"])
        if want:
            self.zoom_ms_on_air = lbar["ms"] if lbar else zoom["ms"]
        ms = zoom["ms"] if self.zoom_ms_on_air is None else self.zoom_ms_on_air
        item = self.zoom_item_on_air() if want else None
        content_name = item["input"] if item and item["kind"] == "input" else ""
        content_now = self.zoom_content_key
        content_frame = engine.zoom_frame(zoom["content"], "fit")

        def content_off(vmix):
            if content_now:
                vmix.function(f"OverlayInput{zoom['content_overlay']}Out")
                try:
                    engine.set_input_frame(vmix, content_now, engine.FULL_FRAME)
                except (RuntimeError, ConnectionError):
                    pass

        def work():
            vmix = engine.VMix(engine.vmix_url(config), timeout=2.0)
            if not want:
                content_off(vmix)
                if current:
                    engine.zoom_animate(vmix, current, sent or frame, engine.FULL_FRAME, ms)
                return None, None, None
            state = vmix.state()
            # Recuadro de contenido con un input en vivo: va en su overlay, arriba de la página.
            content_key = engine.find_input_key(state, content_name) if content_name else None
            if content_key != content_now:
                content_off(vmix)
                if content_key:
                    engine.overlay_input(vmix, zoom["content_overlay"], content_key, content_frame)
            elif content_key and frame != sent:
                engine.set_input_frame(vmix, content_key, content_frame)
            if not engine.ticker_on_air(state, config):
                engine.show_ticker(config)   # la página del zoom es la de Titles: tiene que estar en su overlay
            if item and item["kind"] == "video" and item["audio"] and content_now is None and current is None:
                engine.enable_page_audio(config)   # el sonido del video sale por la página
            target = engine.zoom_target(state, config)
            if current and current != target:
                try:
                    engine.set_input_frame(vmix, current, engine.FULL_FRAME)   # el anterior vuelve a su tamaño
                except (RuntimeError, ConnectionError):
                    pass   # Playout ya lo borró
            if target and target != current:
                # Recién entra el zoom: animado. Cambió el programa con el zoom puesto: directo.
                engine.zoom_animate(vmix, target, engine.FULL_FRAME, frame, ms if current is None else 0)
            elif target and frame != sent:
                engine.set_input_frame(vmix, target, frame)   # cambiaron los recuadros
            return target, frame if target else None, content_key

        def done(result):
            target, applied, content_key = result
            self.zoom_busy = False
            self.zoom_input, self.zoom_frame_sent, self.zoom_content_key = target, applied, content_key
            if want and target is None:
                self.set_status(tr("zoom_no_input"), error=True)
            if self.zoom_resync:
                self.zoom_resync = False
                self.sync_zoom_mixer()

        def failed(error):
            self.zoom_busy = False
            self.set_status(tr("zoom_failed", error=error[:100]), error=True)
            if self.zoom_resync:
                self.zoom_resync = False
                QTimer.singleShot(1000, self.sync_zoom_mixer)
        self.run_task(work, done, failed)

    # Empalme: Playout cambia N s antes; Titles arma los recuadros un instante antes del cambio.
    def handoff_heartbeat(self):
        """Le renueva a Playout el aviso de que el empalme está activo (o no). Si Titles se cierra,
        el aviso vence y Playout vuelve al cambio normal."""
        now = time.time()
        if now - self.handoff_written >= 5:
            self.handoff_written = now
            try:
                engine.write_handoff(self.config, now)
            except OSError:
                pass

    def handoff_check(self):
        """Si Playout anuncia un empalme, lo programa para HANDOFF_LEAD s antes del cambio."""
        if not self.config["zoom"]["handoff"]:
            return False
        info = engine.read_handoff()
        if info is None:
            return False
        wait = info["cambio"] - time.time() - engine.HANDOFF_LEAD
        key = (info["item"], round(info["cambio"]))
        if wait <= 0.25 and info["cambio"] - time.time() > -2:
            self.handoff_start()
            return True
        if wait < 1.3 and self.handoff_armed != key:
            self.handoff_armed = key   # el segundo de Titles es grueso: el inicio va con su propio timer
            QTimer.singleShot(max(0, int(wait * 1000)), self.handoff_start)
        return False

    def handoff_start(self):
        if self.handoff:
            return
        info = engine.read_handoff()
        if info is None or not self.config["zoom"]["handoff"]:
            return
        config, zoom = self.config, self.config["zoom"]
        self.zoom_manual = None
        self.handoff = {"info": info, "saliente": None, "entrante": None, "name": info["entrante_nombre"]}
        # Si había un zoom (a mano o programado), el empalme lo reemplaza.
        previous, previous_content = self.zoom_input, self.zoom_content_key
        self.zoom_input = self.zoom_content_key = self.zoom_frame_sent = None
        self.zoom_on_key = "handoff"
        self.zoom_state = {"on": True, "item": engine.HANDOFF_ITEM, "index": 0}
        self.write_zoom_state()
        self.set_status(tr("zoom_handoff_on", name=engine.clean_program_name(info["entrante_nombre"]) or "…"))

        def work():
            vmix = engine.VMix(engine.vmix_url(config), timeout=2.0)
            if previous_content:
                vmix.function(f"OverlayInput{zoom['content_overlay']}Out")
            state = vmix.state()
            if not engine.ticker_on_air(state, config):
                engine.show_ticker(config)
            saliente = info["saliente"] or engine.zoom_target(state, config)
            entrante = info["entrante"] or engine.find_input_key(state, info["entrante_nombre"])
            for key in (previous, previous_content):
                if key and key not in (saliente, entrante):
                    engine.set_input_frame(vmix, key, engine.FULL_FRAME)
            if entrante:
                # Lo que sigue, quieto en su primer cuadro y sin sonido: Playout le da Play en el cambio.
                vmix.function("SetVolume", Input=entrante, Value="0")
                engine.overlay_input(vmix, zoom["content_overlay"], entrante, engine.zoom_frame(zoom["content"], "fit"))
            if saliente:
                # El que termina entra al overlay a pantalla completa (no se nota) y se achica a su recuadro.
                engine.overlay_input(vmix, zoom["camera_overlay"], saliente, engine.FULL_FRAME)
                engine.zoom_animate(vmix, saliente, engine.FULL_FRAME, engine.zoom_frame(zoom["program"], "fit"), zoom["ms"])
            return saliente, entrante

        def done(result):
            if not self.handoff:
                return
            self.handoff["saliente"], self.handoff["entrante"] = result
            if not result[1]:
                self.set_status(tr("zoom_handoff_missing", name=info["entrante_nombre"]), error=True)
            now = time.time()
            QTimer.singleShot(max(0, int((info["cambio"] - now) * 1000)), self.handoff_crossfade)
            QTimer.singleShot(max(0, int((info["cambio"] + info["segundos"] - now) * 1000)), self.handoff_finish)

        def failed(error):
            self.set_status(tr("zoom_failed", error=error[:100]), error=True)
            self.handoff_finish()
        self.run_task(work, done, failed)

    def handoff_crossfade(self):
        """En el cambio de Playout: el sonido del que termina baja y el de lo que sigue sube."""
        handoff = self.handoff
        if not handoff:
            return
        config, ms = self.config, handoff["info"]["segundos"] * 1000

        def work():
            vmix = engine.VMix(engine.vmix_url(config), timeout=2.0)
            if handoff["saliente"]:
                vmix.function("SetVolumeFade", Input=handoff["saliente"], Value=f"0,{ms}")
            if handoff["entrante"]:
                vmix.function("SetVolumeFade", Input=handoff["entrante"], Value=f"100,{ms}")
        self.run_task(work, lambda _r: None, lambda error: self.set_status(tr("zoom_failed", error=error[:100]), error=True))

    def handoff_finish(self):
        """Termina el empalme: el que terminó se va y lo que sigue crece a pantalla completa."""
        handoff, self.handoff = self.handoff, None
        if not handoff:
            return
        config, zoom = self.config, self.config["zoom"]
        self.zoom_state = {"on": False, "item": None, "index": 0}
        self.zoom_on_key = None
        self.write_zoom_state()   # la página se va con la misma animación con que crece lo que sigue

        def work():
            vmix = engine.VMix(engine.vmix_url(config), timeout=2.0)
            vmix.function(f"OverlayInput{zoom['camera_overlay']}Out")
            entrante, saliente = handoff["entrante"], handoff["saliente"]
            if entrante:
                engine.zoom_animate(vmix, entrante, engine.zoom_frame(zoom["content"], "fit"), engine.FULL_FRAME, zoom["ms"])
                vmix.function(f"OverlayInput{zoom['content_overlay']}Out")   # ya es el programa, a pantalla completa
                vmix.function("SetVolume", Input=entrante, Value="100")
            if saliente:
                try:   # Playout lo borra enseguida; por si queda, vuelve a su tamaño y volumen
                    engine.set_input_frame(vmix, saliente, engine.FULL_FRAME)
                    vmix.function("SetVolume", Input=saliente, Value="100")
                except (RuntimeError, ConnectionError):
                    pass
        self.run_task(work, lambda _r: self.set_status(tr("zoom_handoff_done")),
                      lambda error: self.set_status(tr("zoom_failed", error=error[:100]), error=True))

    def zoom_shutdown(self):
        """Al cerrar Titles: el programa vuelve a pantalla completa y la página saca el zoom."""
        handoff = self.handoff
        if handoff:
            self.handoff = None
            zoom, vmix = self.config["zoom"], engine.VMix(engine.vmix_url(self.config), timeout=1.5)
            for function in (f"OverlayInput{zoom['camera_overlay']}Out", f"OverlayInput{zoom['content_overlay']}Out"):
                try:
                    vmix.function(function)
                except (RuntimeError, ConnectionError):
                    pass
            for key in (handoff["entrante"], handoff["saliente"]):
                if key:
                    try:
                        engine.set_input_frame(vmix, key, engine.FULL_FRAME)
                        vmix.function("SetVolume", Input=key, Value="100")
                    except (RuntimeError, ConnectionError):
                        pass
        try:   # Playout deja de adelantar el cambio
            engine.write_handoff(dict(self.config, zoom=dict(self.config["zoom"], handoff=False)))
        except OSError:
            pass
        if self.zoom_input:
            try:
                engine.set_input_frame(engine.VMix(engine.vmix_url(self.config), timeout=1.5), self.zoom_input, engine.FULL_FRAME)
            except (RuntimeError, ConnectionError):
                pass
        self.zoom_state = {"on": False, "item": None, "index": 0}
        try:
            engine.write_zoom(self.config, self.zoom_state)
        except OSError:
            pass

    # ------------------------------------------------------- publicidad con video
    def build_ads_tab(self):
        self.ad_items: list[dict] = []
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(18, 14, 18, 14); layout.setSpacing(10)
        top = QHBoxLayout(); top.setSpacing(8)
        self.ad_stack = QStackedWidget()
        for index, key in enumerate(("free_library", "free_schedule")):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setCheckable(True); button.setAutoExclusive(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda _=False, i=index: self.ad_stack.setCurrentIndex(i))
            top.addWidget(button)
        self.ad_info = QLabel(tr("ads_state_off")); self.ad_info.setObjectName("hint")
        self.ad_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        top.addSpacing(8); top.addWidget(self.ad_info, 1)
        fire = QPushButton(tr("free_fire")); fire.setObjectName("freeFire"); fire.clicked.connect(self.fire_ad); top.addWidget(fire)
        fire_all = QPushButton(tr("free_fire_all")); fire_all.setObjectName("freeFire"); fire_all.clicked.connect(self.fire_all_ads); top.addWidget(fire_all)
        out = QPushButton(tr("free_out_one")); out.setObjectName("freeOut"); out.clicked.connect(self.hide_ad); top.addWidget(out)
        out_all = QPushButton(tr("free_out_all")); out_all.setObjectName("freeOut"); out_all.clicked.connect(self.hide_all_ads); top.addWidget(out_all)
        layout.addLayout(top)
        self.ad_stack.addWidget(self.build_ads_library())
        self.ad_stack.addWidget(self.build_ads_schedule())
        layout.addWidget(self.ad_stack, 1)
        return page

    def build_ads_library(self):
        page = QWidget(); columns = QHBoxLayout(page); columns.setContentsMargins(0, 0, 0, 0); columns.setSpacing(16)
        left = QWidget(); left.setFixedWidth(190)
        box = QVBoxLayout(left); box.setContentsMargins(0, 0, 0, 0); box.setSpacing(6)
        self.ad_list = QListWidget(); self.ad_list.currentRowChanged.connect(self.ad_row_changed)
        self.ad_list.itemDoubleClicked.connect(lambda _item: self.fire_ad())
        box.addWidget(self.ad_list, 1)
        row = QHBoxLayout(); row.setSpacing(4)
        for key, slot in (("free_new", self.ad_new), ("free_dup", self.ad_duplicate), ("free_delete", self.ad_delete)):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setStyleSheet("padding:0 6px;")
            button.clicked.connect(slot); row.addWidget(button)
        box.addLayout(row)
        columns.addWidget(left)

        self.ad_editor = QWidget(); editor = QHBoxLayout(self.ad_editor); editor.setContentsMargins(0, 0, 0, 0); editor.setSpacing(16)

        def line(placeholder="", limit=120):
            entry = QLineEdit(); entry.setMaxLength(limit); entry.setPlaceholderText(placeholder); entry.textChanged.connect(self.changed)
            return entry

        column, form = self.group(tr("ads_group_content"))
        self.ad_name = line(tr("ads_new_name"), 60)
        self.ad_file = QLabel(tr("ads_no_file")); self.ad_file.setObjectName("hint")
        self.ad_file.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        pick = QPushButton(tr("ads_pick")); pick.setObjectName("small"); pick.clicked.connect(self.ad_pick_file)
        source = QWidget(); source_row = QHBoxLayout(source); source_row.setContentsMargins(0, 0, 0, 0); source_row.setSpacing(6)
        source_row.addWidget(self.ad_file, 1); source_row.addWidget(pick)
        self.ad_layout = self.compact(QComboBox())
        for layout_key in engine.AD_LAYOUTS:
            self.ad_layout.addItem(tr("ads_layout_" + layout_key), layout_key)
        self.ad_layout.currentIndexChanged.connect(self.changed)
        self.ad_line1 = line(tr("free_line1_ph")); self.ad_line2 = line(tr("free_line2_ph"), 160)
        self.ad_preset = self.compact(QComboBox())
        for preset in engine.FREE_PRESETS:
            self.ad_preset.addItem(tr("free_preset_" + preset), preset)
        self.ad_preset.currentIndexChanged.connect(self.changed)
        form.addRow(self.field(tr("free_name")), self.ad_name)
        form.addRow(self.field(tr("ads_file")), source)
        form.addRow(self.field(tr("ads_layout")), self.ad_layout)
        form.addRow(self.field(tr("free_line1")), self.ad_line1)
        form.addRow(self.field(tr("free_line2")), self.ad_line2)
        form.addRow(self.field(tr("title_preset")), self.ad_preset)
        editor.addLayout(column, 5)

        column, form = self.group(tr("ads_group_look"))
        self.ad_font = QFontComboBox(); self.compact(self.ad_font); self.ad_font.currentFontChanged.connect(self.changed)
        self.ad_size1 = self.stepper(14, 200, "", 2, narrow=True); self.ad_size2 = self.stepper(10, 140, "", 2, narrow=True)
        self.ad_colors = {key: ColorButton(engine.DEFAULT_AD_ITEM[key], compact=True) for key in engine.FREE_COLOR_KEYS}
        colors = QWidget(); color_row = QHBoxLayout(colors); color_row.setContentsMargins(0, 0, 0, 0); color_row.setSpacing(6)
        for key, button in self.ad_colors.items():
            button.changed.connect(self.changed); button.setToolTip(tr("free_c_" + key)); color_row.addWidget(button, 1)
        self.ad_opacity = self.stepper(0, 100, " %", 5, narrow=True)
        self.ad_upper = self.toggle(tr("free_upper"))
        self.ad_width = self.stepper(80, 1920, " px", 20, narrow=True); self.ad_width.setToolTip(tr("ads_width_tip"))
        self.ad_x = self.stepper(0, 1900, "", 4, narrow=True); self.ad_y = self.stepper(0, 1060, "", 4, narrow=True)
        self.ad_animation = self.compact(QComboBox())
        for animation in engine.TITLE_ANIMATIONS:
            self.ad_animation.addItem(tr("anim_" + animation), animation)
        self.ad_animation.currentIndexChanged.connect(self.changed)
        form.addRow(self.field(tr("font")), self.ad_font)
        form.addRow(self.field(tr("title_sizes")), self.pair(self.ad_size1, self.ad_size2))
        form.addRow(self.field(tr("free_colors")), colors)
        form.addRow(self.field(tr("opacity")), self.pair(self.ad_opacity, self.ad_upper))
        form.addRow(self.field(tr("ads_width")), self.ad_width)
        form.addRow(self.field("X  /  Y"), self.pair(self.ad_x, self.ad_y))
        form.addRow(self.field(tr("title_animation")), self.ad_animation)
        editor.addLayout(column, 5)

        column, form = self.group(tr("ads_group_out"))
        self.ad_duration = self.stepper(0, 3600, " s", 1, narrow=True); self.ad_duration.setToolTip(tr("ads_duration_tip"))
        self.ad_audio = self.toggle(tr("ads_audio"))
        self.ad_volume = self.stepper(0, 100, " %", 5, narrow=True)
        self.ad_repeat = self.toggle(tr("ads_repeat"))
        self.ad_gap = self.stepper(0, 86400, " s", 5, narrow=True)
        self.ad_times = self.stepper(0, 999, "", 1, narrow=True); self.ad_times.setToolTip(tr("ads_times_tip"))
        self.ad_rotate = self.toggle(tr("ads_rotate"))
        for widget in (self.ad_audio, self.ad_repeat):
            widget.toggled.connect(self.update_ad_controls)
        form.addRow(self.field(tr("ads_duration")), self.ad_duration)
        form.addRow(self.field(tr("ads_volume")), self.pair(self.ad_audio, self.ad_volume))
        form.addRow(self.field(tr("ads_gap")), self.pair(self.ad_repeat, self.ad_gap))
        form.addRow(self.field(tr("ads_times")), self.ad_times)
        form.addRow(self.field(""), self.ad_rotate)
        editor.addLayout(column, 4)
        columns.addWidget(self.ad_editor, 1)
        return page

    def build_ads_schedule(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(8)
        top = QHBoxLayout(); top.setSpacing(8)
        self.ad_rotation_check = self.toggle(tr("ads_rotation")); top.addWidget(self.ad_rotation_check)
        top.addWidget(self.field(tr("ads_every")))
        self.ad_every = self.stepper(1, 240, tr("minutes"), 1, narrow=True); top.addWidget(self.ad_every)
        self.ad_order = self.compact(QComboBox()); self.ad_order.setMinimumContentsLength(7)
        for order in engine.AD_ORDERS:
            self.ad_order.addItem(tr("ads_order_" + order), order)
        self.ad_order.currentIndexChanged.connect(self.changed); top.addWidget(self.ad_order)
        top.addSpacing(16)
        self.ad_sched_check = self.toggle(tr("free_sched_enable")); top.addWidget(self.ad_sched_check)
        top.addStretch()
        add = QPushButton(tr("free_add_row")); add.setObjectName("small"); add.clicked.connect(self.ad_add_row); top.addWidget(add)
        remove = QPushButton(tr("free_remove_row")); remove.setObjectName("small"); remove.clicked.connect(self.ad_remove_row); top.addWidget(remove)
        layout.addLayout(top)
        self.ad_table = self.schedule_table()
        layout.addWidget(self.ad_table, 1)
        hint = QLabel(tr("ads_sched_hint")); hint.setObjectName("hint"); hint.setWordWrap(True); layout.addWidget(hint)
        return page

    def ad_label(self, item):
        return engine.ad_label(item) or tr("ads_new_name")

    def current_ad(self):
        row = self.ad_list.currentRow()
        return self.ad_items[row] if 0 <= row < len(self.ad_items) else None

    def read_ad_editor(self):
        """Pasa lo que muestra el editor al anuncio elegido de la biblioteca."""
        item = self.current_ad()
        if item is None:
            return
        item.update(name=self.ad_name.text(), layout=self.ad_layout.currentData(), line1=self.ad_line1.text(), line2=self.ad_line2.text(),
                    preset=self.ad_preset.currentData(), font=self.ad_font.currentFont().family(),
                    size1=self.ad_size1.value(), size2=self.ad_size2.value(), opacity=self.ad_opacity.value(),
                    uppercase=self.ad_upper.isChecked(), width=self.ad_width.value(), x=self.ad_x.value(), y=self.ad_y.value(),
                    animation=self.ad_animation.currentData(), duration=self.ad_duration.value(), audio=self.ad_audio.isChecked(),
                    volume=self.ad_volume.value(), repeat=self.ad_repeat.isChecked(), gap=self.ad_gap.value(),
                    times=self.ad_times.value(), rotate=self.ad_rotate.isChecked(),
                    **{key: button.color for key, button in self.ad_colors.items()})
        item.update(engine.normalize_ad_item(item))
        self.relabel_ad(item)

    def relabel_ad(self, item):
        label = self.ad_label(item)
        row = self.ad_items.index(item)
        if self.ad_list.item(row) and self.ad_list.item(row).text() != label:
            self.ad_list.item(row).setText(label)
            for table_row in range(self.ad_table.rowCount()):   # el nombre también cambia en la programación
                combo = self.ad_table.cellWidget(table_row, 0)
                index = combo.findData(item["id"]) if combo else -1
                if index >= 0:
                    combo.setItemText(index, label)

    def load_ad_editor(self):
        item = self.current_ad()
        self.ad_editor.setEnabled(item is not None)
        if item is None:
            return
        was_loading, self.loading = self.loading, True
        self.ad_name.setText(item["name"]); self.ad_line1.setText(item["line1"]); self.ad_line2.setText(item["line2"])
        self.ad_file.setText(item["media_name"] or tr("ads_no_file")); self.ad_file.setToolTip(item["media_name"])
        for combo, key in ((self.ad_layout, "layout"), (self.ad_preset, "preset"), (self.ad_animation, "animation")):
            combo.setCurrentIndex(combo.findData(item[key]))
        self.ad_font.setCurrentFont(QFont(item["font"]))
        self.ad_size1.setValue(item["size1"]); self.ad_size2.setValue(item["size2"]); self.ad_opacity.setValue(item["opacity"])
        self.ad_upper.setChecked(item["uppercase"]); self.ad_width.setValue(item["width"])
        self.ad_x.setValue(item["x"]); self.ad_y.setValue(item["y"])
        for key, button in self.ad_colors.items():
            button.set_color(item[key])
        self.ad_duration.setValue(item["duration"]); self.ad_audio.setChecked(item["audio"]); self.ad_volume.setValue(item["volume"])
        self.ad_repeat.setChecked(item["repeat"]); self.ad_gap.setValue(item["gap"]); self.ad_times.setValue(item["times"])
        self.ad_rotate.setChecked(item["rotate"])
        self.loading = was_loading
        self.update_ad_controls()

    def update_ad_controls(self, *_args):
        self.ad_volume.setEnabled(self.ad_audio.isChecked())
        self.ad_gap.setEnabled(self.ad_repeat.isChecked()); self.ad_times.setEnabled(self.ad_repeat.isChecked())

    def fill_ads(self, ads):
        """Biblioteca, programación y rotación de la publicidad con video desde la config."""
        self.ad_items = deepcopy(ads["items"])
        was_loading, self.loading = self.loading, True
        self.ad_list.clear()
        for item in self.ad_items:
            self.ad_list.addItem(self.ad_label(item))
        self.ad_list.setCurrentRow(0 if self.ad_items else -1)
        self.ad_sched_check.setChecked(ads["schedule_enabled"])
        self.ad_table.setRowCount(0)
        for entry in ads["schedule"]:
            self.add_schedule_row(self.ad_table, self.ad_items, self.ad_label, entry)
        rotation = ads["rotation"]
        self.ad_rotation_check.setChecked(rotation["enabled"]); self.ad_every.setValue(rotation["every"])
        self.ad_order.setCurrentIndex(self.ad_order.findData(rotation["order"]))
        self.loading = was_loading
        self.load_ad_editor()

    def collect_ads(self):
        if not self.loading:
            self.read_ad_editor()
        return {"schedule_enabled": self.ad_sched_check.isChecked(), "items": deepcopy(self.ad_items),
                "schedule": self.read_schedule_table(self.ad_table),
                "rotation": {"enabled": self.ad_rotation_check.isChecked(), "every": self.ad_every.value(),
                             "order": self.ad_order.currentData()}}

    def ad_row_changed(self, _row):
        if self.loading:
            return
        self.load_ad_editor()
        self.update_preview()

    def ad_insert(self, item):
        """Suma un anuncio a la biblioteca, lo elige y lo ofrece en la programación."""
        item = engine.normalize_ad_item(item)
        self.ad_items.append(item)
        self.loading = True
        self.ad_list.addItem(self.ad_label(item))
        for row in range(self.ad_table.rowCount()):
            self.ad_table.cellWidget(row, 0).addItem(self.ad_label(item), item["id"])
        self.loading = False
        self.ad_list.setCurrentRow(len(self.ad_items) - 1)
        self.changed()

    def ad_new(self):
        if len(self.ad_items) >= engine.MAX_AD_ITEMS:
            return
        base = dict(self.current_ad() or engine.DEFAULT_AD_ITEM)   # el nuevo arranca con el diseño del elegido
        base.update(id="", name="", media="", media_name="", kind="", line1="", line2="")
        self.ad_insert(base)
        self.ad_pick_file()

    def ad_duplicate(self):
        item = self.current_ad()
        if item is None or len(self.ad_items) >= engine.MAX_AD_ITEMS:
            return
        self.ad_insert(dict(item, id="", name=self.ad_label(item) + " (2)"))

    def ad_delete(self):
        item = self.current_ad()
        if item is None:
            return
        answer = QMessageBox.question(self, tr("tab_ads"), tr("ads_delete_ask", name=self.ad_label(item)))
        if answer != QMessageBox.Yes:
            return
        row = self.ad_list.currentRow()
        schedule = [entry for entry in self.read_schedule_table(self.ad_table) if entry["item"] != item["id"]]
        del self.ad_items[row]
        self.loading = True
        self.ad_list.takeItem(row)
        self.ad_table.setRowCount(0)
        for entry in schedule:
            self.add_schedule_row(self.ad_table, self.ad_items, self.ad_label, entry)
        self.ad_list.setCurrentRow(min(row, len(self.ad_items) - 1))
        self.loading = False
        self.load_ad_editor()
        self.changed()
        self.prune_ads()

    def ad_pick_file(self):
        item = self.current_ad()
        if item is None:
            return
        patterns = " ".join("*" + extension for extension in sorted(engine.AD_SOURCE_EXT))
        path, _ = QFileDialog.getOpenFileName(self, tr("ads_pick_title"), "", f"{tr('ads_filter')} ({patterns})")
        if not path:
            return
        self.set_status(tr("ads_copying", name=Path(path).name))
        self.import_ad_file(item, Path(path))

    def import_ad_file(self, item, path):
        """Copia el archivo a la carpeta de la página; un video se pasa a WebM (puede tardar)."""

        def done(media):
            if not any(ad is item for ad in self.ad_items):
                return   # lo borraron mientras se copiaba
            item.update(media)
            item.update(engine.normalize_ad_item(item))
            self.relabel_ad(item)
            if item is self.current_ad():
                self.load_ad_editor()
            self.changed()
            self.set_status(tr("status_saved"))
            self.prune_ads()
        # Un clip grande tarda en copiarse: no se congela la ventana.
        self.run_task(lambda: engine.import_ad_media(Path(path)), done,
                      lambda error: self.set_status(tr("ads_import_failed", error=error[:100]), error=True))

    def convert_old_ads(self):
        """Los anuncios cargados antes en MP4 no se ven en el motor de TopoPro: se pasan a WebM solos."""
        for item in self.ad_items:
            if item["kind"] == "video" and not item["media"].lower().endswith(".webm"):
                path = engine.ADS_DIR / item["media"]
                if path.is_file():
                    self.set_status(tr("ads_copying", name=item["media_name"] or item["media"]))
                    self.import_ad_file(item, path)

    def prune_ads(self):
        config = self.collect()
        self.run_task(lambda: engine.prune_ad_media(config), lambda _result: None, lambda _error: None)

    def ad_add_row(self):
        if not self.ad_items or self.ad_table.rowCount() >= engine.MAX_AD_SCHEDULE:
            return
        item = self.current_ad() or self.ad_items[0]
        self.add_schedule_row(self.ad_table, self.ad_items, self.ad_label,
                              {"item": item["id"], "mode": "block", "at": 0, "days": [], "duration": 0, "match": ""})
        self.ad_table.selectRow(self.ad_table.rowCount() - 1)
        self.changed()

    def ad_remove_row(self):
        row = self.ad_table.currentRow()
        if row < 0:
            return
        self.ad_table.removeRow(row)
        self.changed()

    def fire_ad(self):
        """El operador saca ya el anuncio elegido (también durante una tanda)."""
        self.apply_timer.stop()
        self.config = self.collect()
        item = self.current_ad()
        if item is None or not item["media"]:
            self.set_status(tr("ads_none"), error=True)
            return
        self.ad_planner.fire(item["id"])
        self.apply_changes()
        self.tick_ads()

    def hide_ad(self):
        """Saca el anuncio elegido en la biblioteca; los otros que estén al aire siguen."""
        item = self.current_ad()
        if item is not None:
            self.send_ad(self.ad_planner.hide(item["id"]))

    def fire_all_ads(self):
        """Todos los anuncios que tienen video o imagen, al aire de una (también durante una tanda)."""
        self.apply_timer.stop()
        self.config = self.collect()
        items = [item for item in self.ad_items if item["media"]]
        if not items:
            self.set_status(tr("ads_none"), error=True)
            return
        for item in items:
            self.ad_planner.fire(item["id"])
        self.apply_changes()
        while self.ad_planner.manual:   # todos ahora, no uno por segundo
            self.tick_ads()
        if self.on_air:
            self.set_status(tr("ads_fired_all", n=len(items)))

    def hide_all_ads(self):
        self.send_ad(self.ad_planner.hide())

    def tick_ads(self):
        """Cada segundo: el planificador decide si sale un anuncio (a mano, programado o en rotación)."""
        playout = self.playout_program
        paused = engine.break_on_air() or (playout is not None and not playout["now"])
        action = self.ad_planner.tick(self.config, playout or self.vmix_program, time.time(), paused)
        if action:
            self.send_ad(action)
        self.update_ad_info(paused)

    def send_ad(self, action):
        if "play" in action:
            play = action["play"]
            engine.play_ad(play["id"], play["seconds"], play["repeat"], play.get("replace", ()))
            item = next((ad for ad in self.config["ads"]["items"] if ad["id"] == play["id"]), None)
            if item and item["audio"]:
                config = self.config
                self.run_task(lambda: engine.enable_page_audio(config), lambda _r: None, self.vmix_failed)
            name = self.ad_label(item) if item else play["id"]
            self.ad_last = {"name": name, "time": datetime.now().strftime("%H:%M:%S")}
            self.set_status(tr("ads_fired", name=name) if self.on_air else tr("free_not_on_air"), error=not self.on_air)
        else:
            ids = action.get("ids")
            engine.hide_ad(ids)
            if ids:
                names = {ad["id"]: self.ad_label(ad) for ad in self.config["ads"]["items"]}
                self.set_status(tr("ads_hidden_one", name=", ".join(names.get(item_id, item_id) for item_id in ids)))
            else:
                self.set_status(tr("ads_hidden"))
        try:
            engine.write_output(self.config, self.headlines, self.weather)
        except OSError as exc:
            self.set_status(str(exc), error=True)
        self.update_ad_info()

    def update_ad_info(self, paused=False):
        parts = []
        if paused:
            parts.append(tr("ads_state_break"))
        elif self.ad_last:
            parts.append(tr("ads_state_last", **self.ad_last))
        if self.ad_planner.next_rotation is not None:
            parts.append(tr("ads_state_next", time=datetime.fromtimestamp(self.ad_planner.next_rotation).strftime("%H:%M:%S")))
        text = "   ·   ".join(parts) or tr("ads_state_off")
        if self.ad_info.text() != text:
            self.ad_info.setText(text)

    # ------------------------------------------------- placa de pronóstico
    def build_wxboard_tab(self):
        self.wxb_media = {"background": "", "background_kind": "", "background_name": ""}
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(18, 14, 18, 14); layout.setSpacing(10)
        top = QHBoxLayout(); top.setSpacing(8)
        self.wxb_stack = QStackedWidget()
        # Clima y Pronóstico van juntos en esta pestaña: la placa (con su diseño y programación) y, además, el clima
        # actual en pantalla y las otras ciudades (lo que antes era la pestaña Clima).
        for index, key in enumerate(("wxb_page_board", "wxb_page_design", "free_schedule", "weather_main", "cities_page")):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setCheckable(True); button.setAutoExclusive(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda _=False, i=index: self.wxb_stack.setCurrentIndex(i))
            top.addWidget(button)
        self.wxb_info = QLabel(tr("wxb_state_off")); self.wxb_info.setObjectName("hint")
        self.wxb_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        top.addSpacing(8); top.addWidget(self.wxb_info, 1)
        self.wxb_show_mode = self.compact(QComboBox()); self.wxb_show_mode.setMinimumContentsLength(7)
        for key in engine.WXBOARD_SHOW:
            self.wxb_show_mode.addItem(tr("wxb_show_" + key), key)
        self.wxb_show_mode.setToolTip(tr("wxb_show_tip"))
        self.wxb_show_mode.currentIndexChanged.connect(self.changed)
        self.wxb_show_mode.currentIndexChanged.connect(self.update_wxboard_controls)
        self.wxb_seconds = self.stepper(3, 3600, " s", 5, narrow=True); self.wxb_seconds.setToolTip(tr("wxb_show_tip"))
        top.addWidget(self.wxb_show_mode); top.addWidget(self.wxb_seconds)
        fire = QPushButton(tr("free_fire")); fire.setObjectName("freeFire"); fire.clicked.connect(self.fire_wxboard); top.addWidget(fire)
        out = QPushButton(tr("free_out")); out.setObjectName("freeOut"); out.clicked.connect(self.hide_wxboard); top.addWidget(out)
        layout.addLayout(top)
        body = QHBoxLayout(); body.setSpacing(16)
        self.wxb_stack.addWidget(self.build_wxboard_board())
        self.wxb_stack.addWidget(self.build_wxboard_design())
        self.wxb_stack.addWidget(self.build_wxboard_schedule())
        self.wxb_stack.addWidget(self.build_weather_main())
        self.wxb_stack.addWidget(self.build_cities())
        body.addWidget(self.wxb_stack, 5)
        self.wxb_preview = BoardPreview()
        body.addWidget(self.wxb_preview, 4)
        # El clima actual y las ciudades se ven en la vista previa de arriba: ahí la de la placa sobra.
        self.wxb_stack.currentChanged.connect(lambda index: self.wxb_preview.setVisible(index < 3))
        layout.addLayout(body, 1)
        return page

    def build_wxboard_board(self):
        page = QWidget(); columns = QHBoxLayout(page); columns.setContentsMargins(0, 0, 0, 0); columns.setSpacing(16)
        cities = QVBoxLayout(); cities.setSpacing(6)
        label = QLabel(tr("wxb_group_cities")); label.setObjectName("group"); cities.addWidget(label)
        row = QHBoxLayout(); row.setSpacing(6)
        self.wxb_search = QLineEdit(); self.wxb_search.setPlaceholderText(tr("wxb_search_ph")); self.wxb_search.returnPressed.connect(self.wxboard_search)
        row.addWidget(self.wxb_search, 1)
        search = QPushButton(tr("weather_search")); search.setObjectName("small"); search.clicked.connect(self.wxboard_search); row.addWidget(search)
        cities.addLayout(row)
        row = QHBoxLayout(); row.setSpacing(6)
        self.wxb_results = self.compact(QComboBox()); self.wxb_results.setVisible(False); row.addWidget(self.wxb_results, 1)
        add = QPushButton(tr("wxb_add")); add.setObjectName("small"); add.clicked.connect(self.wxboard_add_city); row.addWidget(add)
        cities.addLayout(row)
        self.wxb_list = QListWidget(); self.wxb_list.itemChanged.connect(self.wxboard_renamed)
        self.wxb_list.currentRowChanged.connect(lambda _row: self.update_wxboard_controls())
        cities.addWidget(self.wxb_list, 1)
        row = QHBoxLayout(); row.setSpacing(4)
        for key, slot in (("wxb_up", lambda: self.wxboard_move(-1)), ("wxb_down", lambda: self.wxboard_move(1)),
                          ("wxb_photo", self.wxboard_pick_photo), ("wxb_no_photo", self.wxboard_remove_photo),
                          ("wxb_remove", self.wxboard_remove_city)):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setStyleSheet("padding:0 6px;")
            button.clicked.connect(slot); row.addWidget(button)
        row.addStretch()
        cities.addLayout(row)
        hint = QLabel(tr("wxb_cities_hint")); hint.setObjectName("hint"); hint.setWordWrap(True); cities.addWidget(hint)
        columns.addLayout(cities, 3)

        column, form = self.group(tr("wxb_group_board"))
        self.wxb_check = self.toggle(tr("wxb_enable")); form.addRow(self.field(""), self.wxb_check)
        self.wxb_ticker = self.toggle(tr("wxb_ticker")); form.addRow(self.field(""), self.wxb_ticker)
        self.wxb_ticker.toggled.connect(self.update_wxboard_controls)
        self.wxb_ticker_label = QLineEdit(); self.wxb_ticker_label.setMaxLength(30); self.wxb_ticker_label.textChanged.connect(self.changed)
        form.addRow(self.field(tr("wxb_ticker_label")), self.wxb_ticker_label)
        self.wxb_day = self.compact(QComboBox())
        self.wxb_day.currentIndexChanged.connect(self.changed)
        form.addRow(self.field(tr("wxb_day")), self.wxb_day)
        row = QWidget(); line = QHBoxLayout(row); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(6)
        self.wxb_refresh = self.stepper(5, 240, tr("minutes"), 5, narrow=True)
        read = QPushButton(tr("wxb_refresh_now")); read.setObjectName("small"); read.clicked.connect(lambda: self.read_wxboard(force=True))
        line.addWidget(self.wxb_refresh, 1); line.addWidget(read)
        form.addRow(self.field(tr("wxb_refresh")), row)
        self.wxb_read_info = QLabel(tr("wxb_read_none")); self.wxb_read_info.setObjectName("hint")
        self.wxb_read_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        form.addRow(self.field(""), self.wxb_read_info)
        self.wxb_page_seconds = self.stepper(3, 120, " s", 1, narrow=True); self.wxb_page_seconds.setToolTip(tr("wxb_page_tip"))
        form.addRow(self.field(tr("wxb_page_seconds")), self.wxb_page_seconds)
        self.wxb_condition = self.toggle(tr("wxb_show_condition")); self.wxb_humidity = self.toggle(tr("wxb_show_humidity"))
        self.wxb_wind = self.toggle(tr("wxb_show_wind"))
        form.addRow(self.field(""), self.pair(self.wxb_condition, self.wxb_humidity))
        form.addRow(self.field(""), self.wxb_wind)
        hint = QLabel(tr("wxb_hint")); hint.setObjectName("hint"); hint.setWordWrap(True)
        column.insertWidget(column.count() - 1, hint)
        columns.addLayout(column, 3)
        return page

    def build_wxboard_design(self):
        page, self.wxb_design = self.build_board_design(
            engine.DEFAULT_WXBOARD, ("title_bg", "title_text", "card_bg", "card_text", "max_color", "min_color"),
            tr("wxb_color_names"), self.wxboard_pick_background, self.wxboard_remove_background, self.update_wxboard_controls)
        self.wxb_audio, self.wxb_volume = self.wxb_design["audio"], self.wxb_design["volume"]
        return page

    def build_board_design(self, defaults, color_keys, color_names, pick_background, remove_background, audio_toggled):
        """Diseño y fondo de una placa (pronóstico o bolsa): devuelve la página y sus controles por nombre."""
        w = {}
        page = QWidget(); columns = QHBoxLayout(page); columns.setContentsMargins(0, 0, 0, 0); columns.setSpacing(16)
        column, form = self.group(tr("wxb_group_look"))
        w["title"] = QLineEdit(); w["title"].setMaxLength(60); w["title"].textChanged.connect(self.changed)
        form.addRow(self.field(tr("wxb_title")), w["title"])
        w["title_size"] = self.stepper(0, 200, " px", 2, narrow=True)
        form.addRow(self.field(tr("wxb_sizes")), w["title_size"])
        w["font"] = QFontComboBox(); self.compact(w["font"]); w["font"].currentFontChanged.connect(self.changed)
        form.addRow(self.field(tr("wxb_font")), w["font"])
        names = color_names.split("|")
        w["colors"] = {}
        row = QWidget(); line = QHBoxLayout(row); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(4)
        for index, key in enumerate(color_keys):
            button = ColorButton(defaults[key], compact=True); button.setMinimumWidth(30)
            button.setToolTip(names[index] if index < len(names) else key)
            button.changed.connect(self.changed); line.addWidget(button)
            w["colors"][key] = button
        form.addRow(self.field(tr("wxb_colors")), row)
        w["card_opacity"] = self.stepper(0, 100, " %", 5, narrow=True)
        form.addRow(self.field(tr("wxb_card_opacity")), w["card_opacity"])
        row = QWidget(); line = QHBoxLayout(row); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(4)
        w["box"] = {}
        for part, low, high in (("x", 0, 1880), ("y", 0, 1040), ("w", 40, 1920), ("h", 40, 1080)):
            w["box"][part] = self.stepper(low, high, "", 10, narrow=True)
            line.addWidget(w["box"][part])
        form.addRow(self.field(tr("wxb_box")), row)
        w["hide"] = self.toggle(tr("wxb_hide")); form.addRow(self.field(""), w["hide"])
        columns.addLayout(column, 3)

        column, form = self.group(tr("wxb_group_bg"))
        w["bg_label"] = QLabel(tr("wxb_bg_none")); w["bg_label"].setObjectName("hint")
        w["bg_label"].setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        form.addRow(self.field(tr("wxb_bg")), w["bg_label"])
        row = QWidget(); line = QHBoxLayout(row); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(6)
        pick = QPushButton(tr("wxb_bg_pick")); pick.setObjectName("small"); pick.clicked.connect(pick_background)
        w["bg_remove"] = QPushButton(tr("wxb_bg_remove")); w["bg_remove"].setObjectName("small")
        w["bg_remove"].clicked.connect(remove_background)
        line.addWidget(pick); line.addWidget(w["bg_remove"]); line.addStretch()
        form.addRow(self.field(""), row)
        w["audio"] = self.toggle(tr("wxb_audio")); w["audio"].toggled.connect(audio_toggled)
        w["volume"] = self.stepper(0, 100, " %", 5, narrow=True)
        form.addRow(self.field(""), w["audio"])
        form.addRow(self.field(tr("wxb_volume")), w["volume"])
        columns.addLayout(column, 2)
        return page, w

    @staticmethod
    def collect_board_design(w, media):
        board = {key: button.color for key, button in w["colors"].items()}
        board.update(media, title=w["title"].text(), font=w["font"].currentFont().family(), title_size=w["title_size"].value(),
                     card_opacity=w["card_opacity"].value(), box={part: stepper.value() for part, stepper in w["box"].items()},
                     audio=w["audio"].isChecked(), volume=w["volume"].value(), hide_graphics=w["hide"].isChecked())
        return board

    @staticmethod
    def fill_board_design(w, board):
        w["title"].setText(board["title"]); w["title_size"].setValue(board["title_size"])
        w["font"].setCurrentFont(QFont(board["font"]))
        for key, button in w["colors"].items():
            button.set_color(board[key])
        w["card_opacity"].setValue(board["card_opacity"])
        for part, stepper in w["box"].items():
            stepper.setValue(board["box"][part])
        w["audio"].setChecked(board["audio"]); w["volume"].setValue(board["volume"]); w["hide"].setChecked(board["hide_graphics"])

    @staticmethod
    def update_board_media(w, media):
        """El nombre del fondo; el sonido sólo con un video."""
        w["bg_label"].setText(media["background_name"] or tr("wxb_bg_none"))
        w["bg_remove"].setEnabled(bool(media["background"]))
        video = media["background_kind"] == "video"
        w["audio"].setEnabled(video); w["volume"].setEnabled(video and w["audio"].isChecked())

    def build_wxboard_schedule(self):
        page, self.wxb_sched_check, self.wxb_table = self.build_board_schedule(self.wxboard_add_row, self.wxboard_remove_row)
        return page

    def build_board_schedule(self, add_row, remove_row):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(8)
        top = QHBoxLayout(); top.setSpacing(8)
        check = self.toggle(tr("free_sched_enable")); top.addWidget(check)
        top.addStretch()
        add = QPushButton(tr("free_add_row")); add.setObjectName("small"); add.clicked.connect(add_row); top.addWidget(add)
        remove = QPushButton(tr("free_remove_row")); remove.setObjectName("small"); remove.clicked.connect(remove_row); top.addWidget(remove)
        layout.addLayout(top)
        table = QTableWidget(0, 6)
        table.setHorizontalHeaderLabels([tr("wxb_col_" + key) for key in ("mode", "at", "until", "duration", "days", "match")])
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(40)
        table.setSelectionBehavior(QAbstractItemView.SelectRows); table.setSelectionMode(QAbstractItemView.SingleSelection)
        header = table.horizontalHeader()
        header.setSectionResizeMode(5, QHeaderView.Stretch)
        for column, width in ((0, 150), (1, 96), (2, 96), (3, 112), (4, 186)):
            header.setSectionResizeMode(column, QHeaderView.Fixed); table.setColumnWidth(column, width)
        layout.addWidget(table, 1)
        hint = QLabel(tr("wxb_sched_hint")); hint.setObjectName("hint"); hint.setWordWrap(True); layout.addWidget(hint)
        return page, check, table

    def add_wxboard_row(self, entry, table=None):
        table = table or self.wxb_table
        row = table.rowCount()
        table.insertRow(row)
        mode = self.compact(QComboBox()); mode.setMinimumContentsLength(8)
        for key in engine.WXBOARD_MODES:
            mode.addItem(tr("wxb_mode_range") if key == "range" else tr("lbar_mode_" + key), key)
        mode.setCurrentIndex(max(0, mode.findData(entry["mode"])))
        at = QLineEdit(); at.setAlignment(Qt.AlignCenter); at.setProperty("seconds", entry["at"])
        until = QLineEdit(); until.setAlignment(Qt.AlignCenter); until.setProperty("seconds", entry["until"]); until.setPlaceholderText("hh:mm")
        duration = self.stepper(0, 14400, " s", 5, narrow=True); duration.setValue(entry["duration"])
        days = DayPicker(entry["days"]); days.changed.connect(self.changed)
        match = QLineEdit(entry["match"]); match.setMaxLength(80); match.textChanged.connect(self.changed)
        for column, widget in enumerate((mode, at, until, duration, days, match)):
            table.setCellWidget(row, column, widget)
        at.editingFinished.connect(lambda: self.wxboard_time_done(at, clock=mode.currentData() != "block"))
        until.editingFinished.connect(lambda: self.wxboard_time_done(until, clock=True))
        mode.currentIndexChanged.connect(lambda _index: self.wxboard_mode_changed(mode, at, until, duration, days, match))
        self.wxboard_mode_changed(mode, at, until, duration, days, match, notify=False)

    def wxboard_mode_changed(self, mode, at, until, duration, days, match, notify=True):
        """En el bloque el momento es mm:ss y vale el filtro por programa; a una hora, hh:mm:ss y los días;
        de una hora a otra, desde y hasta (sin duración)."""
        kind = mode.currentData()
        clock = kind != "block"
        seconds = min(int(at.property("seconds") or 0), 86399 if clock else 86400)
        at.setProperty("seconds", seconds)
        at.setText(engine.format_clock(seconds) if clock else engine.format_offset(seconds))
        at.setPlaceholderText("hh:mm" if clock else "mm:ss")
        until.setText(engine.format_clock(int(until.property("seconds") or 0)) if kind == "range" else "")
        until.setEnabled(kind == "range"); duration.setEnabled(kind != "range")
        days.setEnabled(clock); match.setEnabled(not clock)
        if notify:
            self.changed()

    def wxboard_time_done(self, field, clock):
        """Deja la hora o el tiempo bien escrito; si no se entiende, queda el anterior."""
        seconds = (engine.parse_clock if clock else engine.parse_offset)(field.text())
        field.setProperty("seconds", min(seconds, 86400) if seconds is not None else int(field.property("seconds") or 0))
        if field.isEnabled():
            field.setText(engine.format_clock(field.property("seconds")) if clock else engine.format_offset(field.property("seconds")))
        self.changed()

    def read_wxboard_table(self, table=None):
        table = table or self.wxb_table
        schedule = []
        for row in range(table.rowCount()):
            mode, at, until, duration, days, match = (table.cellWidget(row, column) for column in range(6))
            if mode is None:
                continue
            schedule.append({"mode": mode.currentData(), "at": int(at.property("seconds") or 0), "until": int(until.property("seconds") or 0),
                             "duration": duration.value(), "days": days.days(), "match": match.text()})
        return schedule

    def wxboard_add_row(self, _checked=False, table=None):
        table = table or self.wxb_table
        if table.rowCount() >= engine.MAX_WXBOARD_SCHEDULE:
            return
        self.add_wxboard_row({"mode": "clock", "at": 12 * 3600, "until": 13 * 3600, "duration": 0, "days": [], "match": ""}, table)
        table.selectRow(table.rowCount() - 1)
        self.changed()

    def wxboard_remove_row(self, _checked=False, table=None):
        table = table or self.wxb_table
        row = table.currentRow()
        if row >= 0:
            table.removeRow(row)
            self.changed()

    # -- ciudades
    def wxboard_cities(self):
        cities = []
        for row in range(self.wxb_list.count()):
            item = self.wxb_list.item(row)
            cities.append(dict(item.data(Qt.UserRole), city=item.text().strip()))
        return cities

    def wxboard_city_item(self, city):
        item = QListWidgetItem(city["city"])
        item.setFlags(item.flags() | Qt.ItemIsEditable)
        item.setData(Qt.UserRole, dict(city))
        item.setToolTip(city["photo_name"] or "")
        return item

    def fill_wxboard_cities(self, cities):
        was_loading, self.loading = self.loading, True
        self.wxb_list.clear()
        for city in cities:
            self.wxb_list.addItem(self.wxboard_city_item(city))
        self.loading = was_loading

    def wxboard_renamed(self, _item):
        if not self.loading:
            self.changed()

    def wxboard_search(self):
        query = self.wxb_search.text().strip()
        if len(query) < 2:
            return
        language = self.weather_lang.currentData()
        self.set_status(tr("weather_wait"))

        def found(cities):
            self.wxb_results.clear()
            self.wxb_results.setVisible(bool(cities))
            if not cities:
                self.set_status(tr("weather_not_found"), error=True)
                return
            for city in cities:
                self.wxb_results.addItem(city["label"], city)
            self.set_status(tr("status_ready"))
        self.run_task(lambda: engine.search_city(query, language), found)

    def wxboard_add_city(self):
        city = self.wxb_results.currentData() if self.wxb_results.count() else None
        if not city:
            self.wxboard_search()
            return
        if self.wxb_list.count() >= engine.MAX_WXBOARD_CITIES:
            self.set_status(tr("wxb_cities_full", n=engine.MAX_WXBOARD_CITIES), error=True)
            return
        self.loading = True
        self.wxb_list.addItem(self.wxboard_city_item(engine.normalize_wxboard_city(dict(city, id=""))))
        self.loading = False
        self.wxb_list.setCurrentRow(self.wxb_list.count() - 1)
        self.changed()
        self.set_status(tr("wxb_added", name=city["city"]))

    def wxboard_remove_city(self):
        row = self.wxb_list.currentRow()
        if row < 0:
            return
        self.wxb_list.takeItem(row)
        self.changed()
        engine.prune_wxboard_media(self.config)

    def wxboard_move(self, step):
        row = self.wxb_list.currentRow()
        if row < 0 or not 0 <= row + step < self.wxb_list.count():
            return
        self.loading = True
        item = self.wxb_list.takeItem(row)
        self.wxb_list.insertItem(row + step, item)
        self.loading = False
        self.wxb_list.setCurrentRow(row + step)
        self.changed()

    def wxboard_pick_photo(self):
        item = self.wxb_list.currentItem()
        if item is None:
            return
        patterns = " ".join("*" + extension for extension in sorted(engine.WXBOARD_PHOTO_EXT))
        path, _ = QFileDialog.getOpenFileName(self, tr("wxb_photo_title"), "", f"{tr('wxb_media_filter')} ({patterns})")
        if not path:
            return

        def done(media):
            city = dict(item.data(Qt.UserRole), **media)
            self.loading = True
            item.setData(Qt.UserRole, city); item.setToolTip(city["photo_name"])
            self.loading = False
            self.changed()
            engine.prune_wxboard_media(self.config)
        self.run_task(lambda: engine.import_wxboard_photo(Path(path)), done,
                      lambda error: self.set_status(tr("wxb_import_failed", error=error[:100]), error=True))

    def wxboard_remove_photo(self):
        item = self.wxb_list.currentItem()
        if item is None:
            return
        self.loading = True
        item.setData(Qt.UserRole, dict(item.data(Qt.UserRole), photo="", photo_name="")); item.setToolTip("")
        self.loading = False
        self.changed()
        engine.prune_wxboard_media(self.config)

    # -- fondo
    def wxboard_pick_background(self):
        patterns = " ".join("*" + extension for extension in sorted(engine.WXBOARD_PHOTO_EXT | engine.AD_SOURCE_EXT - engine.LOGO_IMAGE_EXT))
        path, _ = QFileDialog.getOpenFileName(self, tr("wxb_bg_title"), "", f"{tr('wxb_media_filter')} ({patterns})")
        if not path:
            return
        self.set_status(tr("wxb_bg_copying", name=Path(path).name))

        def done(media):
            self.wxb_media = media
            self.changed()
            self.update_wxboard_controls()
            engine.prune_wxboard_media(self.config)
            self.set_status(tr("status_ready"))
        self.run_task(lambda: engine.import_wxboard_background(Path(path)), done,
                      lambda error: self.set_status(tr("wxb_import_failed", error=error[:110]), error=True))

    def wxboard_remove_background(self):
        self.wxb_media = {"background": "", "background_kind": "", "background_name": ""}
        self.changed()
        self.update_wxboard_controls()
        engine.prune_wxboard_media(self.config)

    # -- config
    def collect_wxboard(self):
        board = self.collect_board_design(self.wxb_design, self.wxb_media)
        board.update(enabled=self.wxb_check.isChecked(), ticker=self.wxb_ticker.isChecked(),
                     ticker_label=self.wxb_ticker_label.text(), cities=self.wxboard_cities(),
                     day=max(0, self.wxb_day.currentIndex()), refresh_minutes=self.wxb_refresh.value(),
                     show_mode=self.wxb_show_mode.currentData(), seconds=self.wxb_seconds.value(), page_seconds=self.wxb_page_seconds.value(),
                     show_condition=self.wxb_condition.isChecked(), show_humidity=self.wxb_humidity.isChecked(),
                     show_wind=self.wxb_wind.isChecked(),
                     schedule_enabled=self.wxb_sched_check.isChecked(), schedule=self.read_wxboard_table())
        return board

    def fill_wxboard(self, board):
        was_loading, self.loading = self.loading, True
        self.wxb_media = {key: board[key] for key in ("background", "background_kind", "background_name")}
        self.wxb_check.setChecked(board["enabled"])
        self.wxb_ticker.setChecked(board["ticker"]); self.wxb_ticker_label.setText(board["ticker_label"])
        self.fill_wxboard_cities(board["cities"])
        self.fill_wxboard_days(board["day"])
        self.fill_board_design(self.wxb_design, board)
        self.wxb_refresh.setValue(board["refresh_minutes"])
        self.wxb_show_mode.setCurrentIndex(max(0, self.wxb_show_mode.findData(board["show_mode"])))
        self.wxb_seconds.setValue(board["seconds"]); self.wxb_page_seconds.setValue(board["page_seconds"])
        self.wxb_condition.setChecked(board["show_condition"]); self.wxb_humidity.setChecked(board["show_humidity"])
        self.wxb_wind.setChecked(board["show_wind"])
        self.wxb_sched_check.setChecked(board["schedule_enabled"])
        self.wxb_table.setRowCount(0)
        for entry in board["schedule"]:
            self.add_wxboard_row(entry)
        self.loading = was_loading
        self.update_wxboard_controls()

    def fill_wxboard_days(self, day=None):
        """Hoy, mañana y los días siguientes, con su nombre (la lista cambia a medianoche)."""
        day = self.wxb_day.currentIndex() if day is None else day
        names = engine.WEEKDAYS[engine.LANGUAGES.index(current_language())]
        today = datetime.now()
        labels = []
        for offset in range(engine.WXBOARD_DAYS):
            name = names[(today.weekday() + offset) % 7]
            labels.append(tr("wxb_today", day=name) if offset == 0 else tr("wxb_tomorrow", day=name) if offset == 1 else name)
        if [self.wxb_day.itemText(i) for i in range(self.wxb_day.count())] == labels:
            return
        was_loading, self.loading = self.loading, True
        self.wxb_day.clear(); self.wxb_day.addItems(labels)
        self.wxb_day.setCurrentIndex(max(0, min(day, engine.WXBOARD_DAYS - 1)))
        self.loading = was_loading

    def update_wxboard_controls(self, *_args):
        self.update_board_media(self.wxb_design, self.wxb_media)
        self.wxb_seconds.setEnabled(self.wxb_show_mode.currentData() == "seconds")
        self.wxb_page_seconds.setEnabled(self.wxb_list.count() > engine.WXBOARD_PER_PAGE)
        self.wxb_ticker_label.setEnabled(self.wxb_ticker.isChecked())
        self.wxb_ticker_label.setPlaceholderText(engine.WXBOARD_TICKER_LABEL[engine._lang_index(self.config)])
        self.wxb_design["title"].setPlaceholderText(tr("wxb_title_ph", title=engine.wxboard_title(dict(self.config, wxboard=dict(self.config["wxboard"], title="")))))
        data, updated = engine.load_wxboard_forecast(self.config)
        if data and updated:
            self.wxb_read_info.setText(tr("wxb_read", n=len(data), time=updated[11:16]))
        else:
            self.wxb_read_info.setText(tr("wxb_read_none"))

    # -- lectura y salida
    @staticmethod
    def wxboard_wanted_read(config):
        """Qué lectura corresponde: la unidad y las ciudades (al agregar una hay que leer de nuevo)."""
        return config["weather"]["units"], tuple((city["lat"], city["lon"]) for city in config["wxboard"]["cities"])

    def read_wxboard(self, force=False):
        """Lee el pronóstico de las ciudades (en otro hilo). Sin internet queda la lectura anterior."""
        config = self.config
        # Se lee si lo usa la placa o el ticker.
        if self.wxb_busy or not (config["wxboard"]["enabled"] or config["wxboard"]["ticker"]):
            return
        if not config["wxboard"]["cities"]:
            if force:
                self.set_status(tr("wxb_no_cities"), error=True)
            return
        self.wxb_busy = True
        key = self.wxboard_wanted_read(config)
        if force:
            self.set_status(tr("wxb_reading"))

        def done(count):
            self.wxb_busy = False
            self.wxb_read_key = key
            wait = config["wxboard"]["refresh_minutes"] * 60
            self.wxb_next_read = time.time() + (wait if count else min(wait, 120))   # si falló, se reintenta en 2 min
            self.update_wxboard_controls()
            self.update_preview()
            try:
                engine.write_output(self.config, self.headlines, self.weather)
            except OSError:
                pass
            if force or not count:
                self.set_status(self.wxb_read_info.text() if count else tr("wxb_read_fail", error=engine.WXBOARD_ERROR or "?"),
                                error=not count)

        def failed(error):
            self.wxb_busy = False
            self.wxb_read_key = key   # si no, el próximo segundo lo volvería a intentar
            self.wxb_next_read = time.time() + 120
            self.set_status(error[:110], error=True)
        self.run_task(lambda: engine.refresh_wxboard(config), done, failed)

    def write_wxboard_state(self):
        try:
            engine.write_wxboard_state()
        except OSError as exc:
            self.set_status(str(exc), error=True)

    def fire_wxboard(self):
        """El operador pone la placa ya: unos segundos o hasta Sacar, por encima de la programación."""
        self.apply_timer.stop()
        self.config = self.collect()
        self.apply_changes()
        board = self.config["wxboard"]
        if not board["enabled"]:
            self.set_status(tr("wxb_disabled"), error=True)
            return
        if not board["cities"]:
            self.set_status(tr("wxb_no_cities"), error=True)
            return
        now = time.time()
        until = now + board["seconds"] if board["show_mode"] == "seconds" else None
        self.wxb_manual = {"key": f"manual|{now}", "until": until}
        self.tick_wxboard()

    def hide_wxboard(self):
        """El operador saca la placa: la puesta a mano o la programada (ésa no vuelve a entrar en esta salida)."""
        self.wxb_manual = None
        due = self.wxb_row or engine.wxboard_due(self.config, self.playout_program or self.vmix_program)
        self.wxb_skip = due["key"] if due else None
        self.tick_wxboard()

    def tick_wxboard(self):
        """Cada segundo: lee el pronóstico cuando toca y pone o saca la placa según lo que tiró el operador o la
        programación. Durante una tanda (de Playout o de Break) la programada no sale; la puesta a mano, sí."""
        config, now = self.config, time.time()
        board = config["wxboard"]
        self.fill_wxboard_days()
        if (board["enabled"] or board["ticker"]) and not self.wxb_busy:
            if self.wxboard_wanted_read(config) != self.wxb_read_key or now >= self.wxb_next_read:
                self.read_wxboard()
        if self.wxb_manual and (not board["enabled"] or (self.wxb_manual["until"] and now >= self.wxb_manual["until"])):
            self.wxb_manual = None
        playout = self.playout_program
        paused = engine.break_on_air() or (playout is not None and not playout["now"])
        due = None if paused else engine.wxboard_due(config, playout or self.vmix_program)
        if playout and playout.get("wxmap_row") and board["enabled"] and not paused:
            # Fila "Mapa de clima" del generador de Schedule: la placa queda mientras dure, y las filas seguidas
            # son una sola salida (misma clave: no vuelve a entrar en cada una).
            until = None if playout.get("wxmap_next") or not playout["ends_ms"] else playout["ends_ms"] / 1000
            key = self.wxb_row["key"] if self.wxb_row else f"schedule-row|{playout['key']}"
            self.wxb_row = {"key": key, "until": until}
            if not until or now < until:
                due = self.wxb_row
        else:
            self.wxb_row = None
        if due and due["key"] == self.wxb_skip:
            due = None
        current = self.wxb_manual or due
        if engine.set_wxboard_on(current):
            self.write_wxboard_state()
            self.set_status(tr("wxb_on") if current else tr("wxb_off"))
            if current and board["audio"] and board["background_kind"] == "video":
                # vMix crea el input Web Browser mudo: el sonido del fondo no saldría al aire.
                self.run_task(lambda: engine.enable_page_audio(config), lambda _r: None, self.vmix_failed)
        self.update_wxboard_info(current, paused)

    def update_wxboard_info(self, current, paused=False):
        if current and current.get("until"):
            text = tr("wxb_state_until", time=datetime.fromtimestamp(current["until"]).strftime("%H:%M:%S"))
        elif current:
            text = tr("wxb_state_on")
        else:
            text = tr("wxb_state_break" if paused and self.config["wxboard"]["schedule_enabled"] else "wxb_state_off")
        if self.wxb_info.text() != text:
            self.wxb_info.setText(text)

    # ------------------------------------------------------------------ bolsa
    def build_markets_tab(self):
        """Cotizaciones en una placa (como la del pronóstico: de a 6, con su fondo, a mano o programada) y/o en el ticker."""
        self.mkt_media = {"background": "", "background_kind": "", "background_name": ""}
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(18, 14, 18, 14); layout.setSpacing(10)
        top = QHBoxLayout(); top.setSpacing(8)
        self.mkt_stack = QStackedWidget()
        for index, key in enumerate(("mkt_page_quotes", "wxb_page_design", "free_schedule")):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setCheckable(True); button.setAutoExclusive(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda _=False, i=index: self.mkt_stack.setCurrentIndex(i))
            top.addWidget(button)
        self.mkt_info = QLabel(tr("wxb_state_off")); self.mkt_info.setObjectName("hint")
        self.mkt_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        top.addSpacing(8); top.addWidget(self.mkt_info, 1)
        self.mkt_show_mode = self.compact(QComboBox()); self.mkt_show_mode.setMinimumContentsLength(7)
        for key in engine.WXBOARD_SHOW:
            self.mkt_show_mode.addItem(tr("wxb_show_" + key), key)
        self.mkt_show_mode.setToolTip(tr("wxb_show_tip"))
        self.mkt_show_mode.currentIndexChanged.connect(self.changed)
        self.mkt_show_mode.currentIndexChanged.connect(self.update_markets_controls)
        self.mkt_seconds = self.stepper(3, 3600, " s", 5, narrow=True); self.mkt_seconds.setToolTip(tr("wxb_show_tip"))
        top.addWidget(self.mkt_show_mode); top.addWidget(self.mkt_seconds)
        fire = QPushButton(tr("free_fire")); fire.setObjectName("freeFire"); fire.clicked.connect(self.fire_markets); top.addWidget(fire)
        out = QPushButton(tr("free_out")); out.setObjectName("freeOut"); out.clicked.connect(self.hide_markets); top.addWidget(out)
        layout.addLayout(top)
        body = QHBoxLayout(); body.setSpacing(16)
        self.mkt_stack.addWidget(self.build_markets_list())
        design, self.mkt_design = self.build_board_design(
            engine.DEFAULT_MARKETS, ("title_bg", "title_text", "card_bg", "card_text", "up_color", "down_color"),
            tr("mkt_color_names"), self.markets_pick_background, self.markets_remove_background, self.update_markets_controls)
        self.mkt_stack.addWidget(design)
        schedule, self.mkt_sched_check, self.mkt_table = self.build_board_schedule(
            lambda: self.wxboard_add_row(table=self.mkt_table), lambda: self.wxboard_remove_row(table=self.mkt_table))
        self.mkt_stack.addWidget(schedule)
        body.addWidget(self.mkt_stack, 5)
        self.mkt_preview = BoardPreview()
        body.addWidget(self.mkt_preview, 4)
        layout.addLayout(body, 1)
        return page

    def build_markets_list(self):
        page = QWidget(); columns = QHBoxLayout(page); columns.setContentsMargins(0, 0, 0, 0); columns.setSpacing(16)
        quotes = QVBoxLayout(); quotes.setSpacing(6)
        label = QLabel(tr("mkt_group_list")); label.setObjectName("group"); quotes.addWidget(label)
        row = QHBoxLayout(); row.setSpacing(6)
        self.mkt_catalog = self.compact(QComboBox()); self.mkt_catalog.setMaxVisibleItems(20)
        language = engine.LANGUAGES.index(current_language())
        group = None
        for symbol, _name, kind in engine.MARKET_CATALOG:
            if kind != group:
                if group is not None:
                    self.mkt_catalog.insertSeparator(self.mkt_catalog.count())
                group = kind
            self.mkt_catalog.addItem(f"{tr('mkt_grp_' + kind)} · {engine.market_catalog_name(symbol, language)}", symbol)
        row.addWidget(self.mkt_catalog, 1)
        add = QPushButton(tr("wxb_add")); add.setObjectName("small"); add.clicked.connect(lambda: self.markets_add(self.mkt_catalog.currentData()))
        row.addWidget(add)
        quotes.addLayout(row)
        row = QHBoxLayout(); row.setSpacing(6)
        self.mkt_symbol = QLineEdit(); self.mkt_symbol.setPlaceholderText(tr("mkt_symbol_ph")); self.mkt_symbol.setMaxLength(24)
        self.mkt_symbol.returnPressed.connect(lambda: self.markets_add(self.mkt_symbol.text()))
        row.addWidget(self.mkt_symbol, 1)
        add = QPushButton(tr("wxb_add")); add.setObjectName("small"); add.clicked.connect(lambda: self.markets_add(self.mkt_symbol.text()))
        row.addWidget(add)
        quotes.addLayout(row)
        self.mkt_list = QListWidget(); self.mkt_list.itemChanged.connect(self.wxboard_renamed)
        quotes.addWidget(self.mkt_list, 1)
        row = QHBoxLayout(); row.setSpacing(4)
        for key, slot in (("wxb_up", lambda: self.markets_move(-1)), ("wxb_down", lambda: self.markets_move(1)),
                          ("wxb_remove", self.markets_remove)):
            button = QPushButton(tr(key)); button.setObjectName("small"); button.setStyleSheet("padding:0 6px;")
            button.clicked.connect(slot); row.addWidget(button)
        row.addStretch()
        quotes.addLayout(row)
        hint = QLabel(tr("mkt_list_hint")); hint.setObjectName("hint"); hint.setWordWrap(True); quotes.addWidget(hint)
        columns.addLayout(quotes, 3)

        column, form = self.group(tr("mkt_group_out"))
        self.mkt_check = self.toggle(tr("mkt_enable")); form.addRow(self.field(""), self.mkt_check)
        self.mkt_ticker = self.toggle(tr("mkt_ticker")); form.addRow(self.field(""), self.mkt_ticker)
        self.mkt_ticker_label = QLineEdit(); self.mkt_ticker_label.setMaxLength(30); self.mkt_ticker_label.textChanged.connect(self.changed)
        form.addRow(self.field(tr("mkt_ticker_label")), self.mkt_ticker_label)
        row = QWidget(); line = QHBoxLayout(row); line.setContentsMargins(0, 0, 0, 0); line.setSpacing(6)
        self.mkt_refresh = self.stepper(1, 240, tr("minutes"), 1, narrow=True)
        read = QPushButton(tr("wxb_refresh_now")); read.setObjectName("small"); read.clicked.connect(lambda: self.read_markets(force=True))
        line.addWidget(self.mkt_refresh, 1); line.addWidget(read)
        form.addRow(self.field(tr("mkt_refresh")), row)
        self.mkt_read_info = QLabel(tr("wxb_read_none")); self.mkt_read_info.setObjectName("hint")
        self.mkt_read_info.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        form.addRow(self.field(""), self.mkt_read_info)
        self.mkt_page_seconds = self.stepper(3, 120, " s", 1, narrow=True); self.mkt_page_seconds.setToolTip(tr("wxb_page_tip"))
        form.addRow(self.field(tr("wxb_page_seconds")), self.mkt_page_seconds)
        self.mkt_detail = self.toggle(tr("mkt_detail")); form.addRow(self.field(""), self.mkt_detail)
        hint = QLabel(tr("mkt_hint")); hint.setObjectName("hint"); hint.setWordWrap(True)
        column.insertWidget(column.count() - 1, hint)
        columns.addLayout(column, 3)
        return page

    # -- lista
    def markets_item(self, item):
        default = engine.market_catalog_name(item["symbol"], engine.LANGUAGES.index(current_language()))
        entry = QListWidgetItem(item["name"] or default)
        entry.setFlags(entry.flags() | Qt.ItemIsEditable)
        entry.setData(Qt.UserRole, dict(item, default=default))
        entry.setToolTip(item["symbol"])
        return entry

    def markets_items(self):
        items = []
        for row in range(self.mkt_list.count()):
            entry = self.mkt_list.item(row)
            data = dict(entry.data(Qt.UserRole))
            name = entry.text().strip()
            items.append({"id": data["id"], "symbol": data["symbol"], "name": "" if name == data.pop("default") else name})
        return items

    def markets_add(self, symbol):
        item = engine.normalize_market_item({"symbol": symbol or ""})
        if item is None:
            if (symbol or "").strip():
                self.set_status(tr("mkt_bad_symbol", symbol=symbol.strip()), error=True)
            return
        if self.mkt_list.count() >= engine.MAX_MARKET_ITEMS:
            self.set_status(tr("mkt_full", n=engine.MAX_MARKET_ITEMS), error=True)
            return
        self.loading = True
        entry = self.markets_item(item)
        self.mkt_list.addItem(entry)
        self.loading = False
        self.mkt_list.setCurrentRow(self.mkt_list.count() - 1)
        if symbol == self.mkt_symbol.text():
            self.mkt_symbol.clear()
        self.changed()
        self.set_status(tr("wxb_added", name=entry.text()))

    def markets_remove(self):
        row = self.mkt_list.currentRow()
        if row >= 0:
            self.mkt_list.takeItem(row)
            self.changed()

    def markets_move(self, step):
        row = self.mkt_list.currentRow()
        if row < 0 or not 0 <= row + step < self.mkt_list.count():
            return
        self.loading = True
        entry = self.mkt_list.takeItem(row)
        self.mkt_list.insertItem(row + step, entry)
        self.loading = False
        self.mkt_list.setCurrentRow(row + step)
        self.changed()

    # -- fondo
    def markets_pick_background(self):
        patterns = " ".join("*" + extension for extension in sorted(engine.WXBOARD_PHOTO_EXT | engine.AD_SOURCE_EXT - engine.LOGO_IMAGE_EXT))
        path, _ = QFileDialog.getOpenFileName(self, tr("wxb_bg_title"), "", f"{tr('wxb_media_filter')} ({patterns})")
        if not path:
            return
        self.set_status(tr("wxb_bg_copying", name=Path(path).name))

        def done(media):
            self.mkt_media = media
            self.changed()
            self.update_markets_controls()
            engine.prune_markets_media(self.config)
            self.set_status(tr("status_ready"))
        self.run_task(lambda: engine.import_markets_background(Path(path)), done,
                      lambda error: self.set_status(tr("wxb_import_failed", error=error[:110]), error=True))

    def markets_remove_background(self):
        self.mkt_media = {"background": "", "background_kind": "", "background_name": ""}
        self.changed()
        self.update_markets_controls()
        engine.prune_markets_media(self.config)

    # -- config
    def collect_markets(self):
        board = self.collect_board_design(self.mkt_design, self.mkt_media)
        board.update(enabled=self.mkt_check.isChecked(), ticker=self.mkt_ticker.isChecked(), ticker_label=self.mkt_ticker_label.text(),
                     items=self.markets_items(), refresh_minutes=self.mkt_refresh.value(), show_mode=self.mkt_show_mode.currentData(),
                     seconds=self.mkt_seconds.value(), page_seconds=self.mkt_page_seconds.value(), show_detail=self.mkt_detail.isChecked(),
                     schedule_enabled=self.mkt_sched_check.isChecked(), schedule=self.read_wxboard_table(self.mkt_table))
        return board

    def fill_markets(self, board):
        was_loading, self.loading = self.loading, True
        self.mkt_media = {key: board[key] for key in ("background", "background_kind", "background_name")}
        self.mkt_check.setChecked(board["enabled"]); self.mkt_ticker.setChecked(board["ticker"])
        self.mkt_ticker_label.setText(board["ticker_label"])
        self.mkt_list.clear()
        for item in board["items"]:
            self.mkt_list.addItem(self.markets_item(item))
        self.fill_board_design(self.mkt_design, board)
        self.mkt_refresh.setValue(board["refresh_minutes"])
        self.mkt_show_mode.setCurrentIndex(max(0, self.mkt_show_mode.findData(board["show_mode"])))
        self.mkt_seconds.setValue(board["seconds"]); self.mkt_page_seconds.setValue(board["page_seconds"])
        self.mkt_detail.setChecked(board["show_detail"])
        self.mkt_sched_check.setChecked(board["schedule_enabled"])
        self.mkt_table.setRowCount(0)
        for entry in board["schedule"]:
            self.add_wxboard_row(entry, self.mkt_table)
        self.loading = was_loading
        self.update_markets_controls()

    def update_markets_controls(self, *_args):
        self.update_board_media(self.mkt_design, self.mkt_media)
        self.mkt_seconds.setEnabled(self.mkt_show_mode.currentData() == "seconds")
        self.mkt_page_seconds.setEnabled(self.mkt_list.count() > engine.WXBOARD_PER_PAGE)
        self.mkt_ticker_label.setEnabled(self.mkt_ticker.isChecked())
        default = engine.MARKET_LABELS["title"][engine.LANGUAGES.index(self.config["weather"]["lang"])]
        self.mkt_design["title"].setPlaceholderText(tr("mkt_title_ph", title=default))
        self.mkt_ticker_label.setPlaceholderText(default)
        data, updated = engine.load_markets_quotes()
        symbols = {item["symbol"] for item in self.config["markets"]["items"]}
        count = len(symbols & set(data))
        self.mkt_read_info.setText(tr("mkt_read", n=count, time=updated[11:16]) if count and updated else tr("wxb_read_none"))

    # -- lectura y salida
    @staticmethod
    def markets_wanted_read(config):
        return tuple(item["symbol"] for item in config["markets"]["items"])

    def read_markets(self, force=False):
        """Lee las cotizaciones (en otro hilo) si las usa la placa o el ticker. Sin internet queda la lectura anterior."""
        config = self.config
        board = config["markets"]
        if self.mkt_busy or not (board["enabled"] or board["ticker"]):
            if force and not self.mkt_busy:
                self.set_status(tr("mkt_disabled"), error=True)
            return
        if not board["items"]:
            if force:
                self.set_status(tr("mkt_no_items"), error=True)
            return
        self.mkt_busy = True
        key = self.markets_wanted_read(config)
        if force:
            self.set_status(tr("mkt_reading"))

        def done(count):
            self.mkt_busy = False
            self.mkt_read_key = key
            wait = config["markets"]["refresh_minutes"] * 60
            self.mkt_next_read = time.time() + (wait if count else min(wait, 120))
            self.update_markets_controls()
            self.update_preview()
            try:
                engine.write_output(self.config, self.headlines, self.weather)
            except OSError:
                pass
            if force or not count or engine.MARKETS_ERROR:
                error = engine.MARKETS_ERROR
                self.set_status(tr("mkt_read_fail", error=error) if error else self.mkt_read_info.text(), error=bool(error))

        def failed(error):
            self.mkt_busy = False
            self.mkt_read_key = key
            self.mkt_next_read = time.time() + 120
            self.set_status(error[:110], error=True)
        self.run_task(lambda: engine.refresh_markets(config), done, failed)

    def write_markets_state(self):
        try:
            engine.write_board_state("markets")
        except OSError as exc:
            self.set_status(str(exc), error=True)

    def fire_markets(self):
        """El operador pone la placa de bolsa ya: unos segundos o hasta Sacar, por encima de la programación."""
        self.apply_timer.stop()
        self.config = self.collect()
        self.apply_changes()
        board = self.config["markets"]
        if not board["enabled"]:
            self.set_status(tr("mkt_disabled"), error=True)
            return
        if not board["items"]:
            self.set_status(tr("mkt_no_items"), error=True)
            return
        now = time.time()
        self.mkt_manual = {"key": f"manual|{now}", "until": now + board["seconds"] if board["show_mode"] == "seconds" else None}
        self.tick_markets()

    def hide_markets(self):
        self.mkt_manual = None
        due = engine.markets_due(self.config, self.playout_program or self.vmix_program)
        self.mkt_skip = due["key"] if due else None
        self.tick_markets()

    def tick_markets(self):
        """Cada segundo: lee cuando toca y pone o saca la placa (como la del pronóstico; en una tanda la
        programada no sale)."""
        config, now = self.config, time.time()
        board = config["markets"]
        if (board["enabled"] or board["ticker"]) and not self.mkt_busy:
            if self.markets_wanted_read(config) != self.mkt_read_key or now >= self.mkt_next_read:
                self.read_markets()
        if self.mkt_manual and (not board["enabled"] or (self.mkt_manual["until"] and now >= self.mkt_manual["until"])):
            self.mkt_manual = None
        playout = self.playout_program
        paused = engine.break_on_air() or (playout is not None and not playout["now"])
        due = None if paused else engine.markets_due(config, playout or self.vmix_program)
        if due and due["key"] == self.mkt_skip:
            due = None
        current = self.mkt_manual or due
        if engine.set_board_on("markets", current):
            self.write_markets_state()
            self.set_status(tr("mkt_on") if current else tr("mkt_off"))
            if current and board["audio"] and board["background_kind"] == "video":
                self.run_task(lambda: engine.enable_page_audio(config), lambda _r: None, self.vmix_failed)
        if current and current.get("until"):
            text = tr("wxb_state_until", time=datetime.fromtimestamp(current["until"]).strftime("%H:%M:%S"))
        elif current:
            text = tr("wxb_state_on")
        else:
            text = tr("wxb_state_break" if paused and board["schedule_enabled"] else "wxb_state_off")
        if self.mkt_info.text() != text:
            self.mkt_info.setText(text)

    def build_vmix_tab(self):
        page = QWidget(); layout = QVBoxLayout(page); layout.setContentsMargins(18, 16, 18, 16); layout.setSpacing(14)
        columns = QHBoxLayout(); columns.setSpacing(22)
        form = self.form()
        self.url_entry = QLineEdit(); self.url_entry.setPlaceholderText(f"{engine.suite_vmix_url()}   ({tr('api_hint')})")
        self.url_entry.editingFinished.connect(self.changed)
        self.input_name_entry = QLineEdit(); self.input_name_entry.editingFinished.connect(self.changed)
        self.overlay_spin = self.stepper(1, 8)
        form.addRow(self.field(tr("api")), self.url_entry)
        form.addRow(self.field(tr("input_name")), self.input_name_entry)
        form.addRow(self.field(tr("overlay")), self.overlay_spin)
        columns.addLayout(form, 1)

        right = QVBoxLayout(); right.setSpacing(10)
        self.auto_add_check = self.toggle(tr("auto_add")); right.addWidget(self.auto_add_check)
        self.keep_check = self.toggle(tr("keep_on_air")); right.addWidget(self.keep_check)
        row = QHBoxLayout(); row.setSpacing(8)
        row.addWidget(self.field(tr("browser_input")))
        self.input_combo = self.compact(QComboBox()); row.addWidget(self.input_combo, 1)
        right.addLayout(row)
        row = QHBoxLayout(); row.setSpacing(8)
        load = QPushButton(tr("load_in_input")); load.clicked.connect(self.load_in_input); row.addWidget(load)
        copy = QPushButton(tr("copy_url")); copy.clicked.connect(self.copy_url); row.addWidget(copy)
        row.addStretch()
        right.addLayout(row)
        right.addStretch()
        columns.addLayout(right, 1)
        layout.addLayout(columns)
        hint = QLabel(tr("howto")); hint.setObjectName("hint"); hint.setWordWrap(True); layout.addWidget(hint)
        layout.addStretch()
        return page

    def build_actions(self):
        row = QHBoxLayout(); row.setSpacing(10)
        self.show_button = QPushButton("●  " + tr("show")); self.show_button.setObjectName("onair"); self.show_button.clicked.connect(self.show_on_air); row.addWidget(self.show_button)
        self.hide_button = QPushButton(tr("hide")); self.hide_button.setObjectName("offair"); self.hide_button.clicked.connect(self.hide_on_air); row.addWidget(self.hide_button)
        row.addStretch()
        self.refresh_button = QPushButton(tr("refresh_now")); self.refresh_button.clicked.connect(lambda: self.refresh_news()); row.addWidget(self.refresh_button)
        save = QPushButton(tr("save")); save.setObjectName("primary"); save.clicked.connect(self.save_now); row.addWidget(save)
        return row

    def build_tray(self):
        self.tray = None
        if engine.ACTIVE_LIST != 1 or not QSystemTrayIcon.isSystemTrayAvailable():
            return   # las listas 2-4 se manejan desde la ventana de la lista 1 (un solo ícono)
        self.tray = QSystemTrayIcon(QIcon(str(asset_path("titles"))), self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu()
        for text, slot in ((tr("tray_open"), self.restore), (tr("show"), self.show_on_air), (tr("hide"), self.hide_on_air), (tr("tray_quit"), self.quit)):
            action = QAction(text, self); action.triggered.connect(slot); menu.addAction(action)
        self.tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.restore() if reason == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    # -------------------------------------------------------------- config
    def fill_from_config(self):
        config, style, logo = self.config, self.config["style"], self.config["logo"]
        self.feed_list.clear()
        for feed in config["feeds"]:
            self.add_feed_item(feed)
        self.messages_edit.setPlainText("\n".join(config["custom_messages"]))
        self.refresh_spin.setValue(config["refresh_minutes"]); self.per_feed_spin.setValue(config["max_per_feed"]); self.max_total_spin.setValue(config["max_total"])
        self.label_entry.setText(style["label"]); self.font_combo.setCurrentFont(QFont(style["font"])); self.separator_entry.setText(style["separator"])
        for key, button in self.color_buttons.items():
            button.set_color(style[key])
        self.size_spin.setValue(style["font_size"]); self.height_spin.setValue(style["bar_height"]); self.margin_spin.setValue(style["margin_bottom"])
        self.speed_spin.setValue(style["speed"]); self.opacity_spin.setValue(style["bar_opacity"])
        self.source_check.setChecked(style["show_source"]); self.clock_check.setChecked(style["show_clock"]); self.upper_check.setChecked(style["uppercase"])
        self.clock_position.setCurrentIndex(engine.CLOCK_POSITIONS.index(style["clock_position"]))
        self.clock_x.setValue(style["clock_x"]); self.clock_y.setValue(style["clock_y"])
        self.clock_size.setValue(style["clock_size"]); self.clock_opacity.setValue(style["clock_opacity"])
        self.clock_rotate.setChecked(style["clock_rotate"]); self.clock_rotate_seconds.setValue(style["clock_rotate_seconds"])
        self.fill_zones(style["clock_zones"])
        self.skin_media = {key: style[key] for key in ("skin", "skin_kind", "skin_name")}
        self.skin_mode.setCurrentIndex(max(0, self.skin_mode.findData(style["skin_mode"])))
        for part, stepper in self.skin_box.items():
            stepper.setValue(style["text_box"][part])
        self.update_skin_controls()
        self.url_entry.setText(config["vmix_url"]); self.input_name_entry.setText(config["input_name"]); self.overlay_spin.setValue(config["overlay"])
        self.list_combo.setCurrentIndex(max(0, self.list_combo.findData(engine.ACTIVE_LIST)))
        self.auto_add_check.setChecked(config["auto_add_input"]); self.keep_check.setChecked(config["keep_on_air"])
        self.logo_check.setChecked(logo["enabled"]); self.logo_position.setCurrentIndex(engine.LOGO_POSITIONS.index(logo["position"]))
        self.logo_height.setValue(logo["height"]); self.logo_margin.setValue(logo["margin"]); self.logo_fps.setValue(logo["fps"]); self.logo_loop.setChecked(logo["loop"])
        self.logo_x.setValue(logo["x"]); self.logo_y.setValue(logo["y"]); self.logo_opacity.setValue(logo["opacity"])
        weather = config["weather"]
        self.weather_check.setChecked(weather["enabled"]); self.weather_name.setText(weather["city"])
        self.weather_position.setCurrentIndex(engine.WEATHER_POSITIONS.index(weather["position"]))
        self.weather_x.setValue(weather["x"]); self.weather_y.setValue(weather["y"]); self.weather_size.setValue(weather["size"])
        self.weather_opacity.setValue(weather["opacity"])
        self.weather_units.setCurrentIndex(self.weather_units.findData(weather["units"]))
        # Sin clima configurado todavía, el texto sale en el idioma de la suite.
        self.weather_lang.setCurrentIndex(self.weather_lang.findData(weather["lang"] if weather["lat"] is not None else current_language()))
        self.weather_city_check.setChecked(weather["show_city"]); self.weather_cond_check.setChecked(weather["show_condition"])
        self.weather_animated.setChecked(weather["animated"])
        self.weather_manual.setChecked(weather["manual"]); self.manual_temp.setValue(weather["manual_temp"])
        self.manual_condition.setCurrentIndex(self.manual_condition.findData(weather["manual_condition"]))
        self.fill_cities(weather)
        title = config["title"]
        self.title_check.setChecked(title["enabled"])
        self.title_now_check.setChecked(title["show_now"]); self.title_now_phrases.setText(" | ".join(title["now_phrases"]))
        self.title_next_check.setChecked(title["show_next"]); self.title_next_phrases.setText(" | ".join(title["next_phrases"]))
        self.title_same_phrases.setText(" | ".join(title["same_phrases"]))
        self.title_custom.setText(title["custom_name"]); self.title_max.setValue(title["max_chars"]); self.title_upper.setChecked(title["uppercase"])
        for combo, key in ((self.title_mode, "mode"), (self.title_animation, "animation"), (self.title_preset, "preset")):
            combo.setCurrentIndex(combo.findData(title[key]))
        self.title_delay.setValue(title["delay"]); self.title_duration.setValue(title["duration"]); self.title_repeat.setValue(title["repeat_minutes"])
        self.title_next_anchor.setCurrentIndex(self.title_next_anchor.findData(title["next_anchor"]))
        self.title_next_delay.setValue(title["next_delay"]); self.title_next_duration.setValue(title["next_duration"])
        self.title_after_break.setChecked(title["after_break"]); self.title_font.setCurrentFont(QFont(title["font"]))
        self.title_name_size.setValue(title["name_size"]); self.title_phrase_size.setValue(title["phrase_size"])
        for key, button in self.title_colors.items():
            button.set_color(title[key]); button.setToolTip(f"{self.title_tips[key]}  {title[key].upper()}")
        self.title_opacity.setValue(title["opacity"]); self.title_x.setValue(title["x"]); self.title_y.setValue(title["y"])
        self.title_below.setChecked(title["phrase_below"])
        self.same_look.setChecked(title["next_same_look"]); self.look_combo.setCurrentIndex(0)
        verse = config["verse"]
        self.verse_check.setChecked(verse["enabled"]); self.fill_verse(verse)
        self.verse_sched_check.setChecked(verse["schedule_enabled"]); self.fill_verse_table(verse["schedule"])
        self.verse_lang.setCurrentIndex(self.verse_lang.findData(verse["lang"]))
        self.verse_interval.setValue(verse["interval"]); self.verse_pause.setValue(verse["pause"]); self.verse_width.setValue(verse["width"]); self.verse_size.setValue(verse["size"])
        self.verse_opacity.setValue(verse["opacity"]); self.verse_x.setValue(verse["x"]); self.verse_y.setValue(verse["y"])
        self.verse_ref.setChecked(verse["show_ref"]); self.verse_animated.setChecked(verse["animated"]); self.verse_shuffle.setChecked(verse["shuffle"])
        self.fill_free(config["free"])
        self.fill_lbar(config["lbar"])
        self.fill_ads(config["ads"])
        self.fill_zoom(config["zoom"])
        self.fill_wxboard(config["wxboard"])
        self.fill_markets(config["markets"])
        self.update_logo_controls()
        self.update_weather_controls()
        self.update_clock_controls()
        self.update_title_controls()
        self.update_verse_controls()
        self.update_free_controls()
        self.update_zoom_overlays()

    def add_feed_item(self, feed):
        item = QListWidgetItem(self.feed_text(feed))
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Checked if feed.get("enabled") else Qt.Unchecked)
        item.setData(Qt.UserRole, dict(feed)); item.setToolTip(feed["url"])
        self.feed_list.addItem(item)

    @staticmethod
    def feed_text(feed, suffix=""):
        return f"{feed['lang'].upper()}   {feed['name']}{suffix}"

    def collect(self):
        feeds = []
        for row in range(self.feed_list.count()):
            item = self.feed_list.item(row)
            feed = dict(item.data(Qt.UserRole)); feed["enabled"] = item.checkState() == Qt.Checked
            feeds.append(feed)
        style = {key: button.color for key, button in self.color_buttons.items()}
        style.update(label=self.label_entry.text(), font=self.font_combo.currentFont().family(), separator=self.separator_entry.text(),
                     font_size=self.size_spin.value(), bar_height=self.height_spin.value(), margin_bottom=self.margin_spin.value(),
                     speed=self.speed_spin.value(), bar_opacity=self.opacity_spin.value(), show_source=self.source_check.isChecked(),
                     show_clock=self.clock_check.isChecked(), uppercase=self.upper_check.isChecked(),
                     clock_position=self.clock_position.currentData(), clock_x=self.clock_x.value(), clock_y=self.clock_y.value(),
                     clock_size=self.clock_size.value(), clock_opacity=self.clock_opacity.value(),
                     clock_rotate=self.clock_rotate.isChecked(), clock_rotate_seconds=self.clock_rotate_seconds.value(),
                     clock_zones=self.collect_zones())
        style.update(self.skin_media, skin_mode=self.skin_mode.currentData(),
                     text_box={part: stepper.value() for part, stepper in self.skin_box.items()})
        logo = dict(self.logo_media, enabled=self.logo_check.isChecked(), position=self.logo_position.currentData(),
                    height=self.logo_height.value(), margin=self.logo_margin.value(), fps=self.logo_fps.value(), loop=self.logo_loop.isChecked(),
                    x=self.logo_x.value(), y=self.logo_y.value(), opacity=self.logo_opacity.value())
        weather = dict(self.weather_place, city=self.weather_name.text(), enabled=self.weather_check.isChecked(),
                       units=self.weather_units.currentData(), lang=self.weather_lang.currentData(), position=self.weather_position.currentData(),
                       x=self.weather_x.value(), y=self.weather_y.value(), size=self.weather_size.value(), opacity=self.weather_opacity.value(),
                       show_city=self.weather_city_check.isChecked(), show_condition=self.weather_cond_check.isChecked(),
                       animated=self.weather_animated.isChecked(),
                       manual=self.weather_manual.isChecked(), manual_temp=self.manual_temp.value(), manual_condition=self.manual_condition.currentData(),
                       cities=self.collect_cities(), cities_rotate=self.cities_rotate.isChecked(),
                       rotate_seconds=self.rotate_seconds.value(), rotate_x=self.rotate_x.value(), rotate_y=self.rotate_y.value())
        return engine.normalize_config({
            "vmix_url": self.url_entry.text(), "lista": engine.ACTIVE_LIST,
            "input_name": self.input_name_entry.text(), "overlay": self.overlay_spin.value(),
            "auto_add_input": self.auto_add_check.isChecked(), "keep_on_air": self.keep_check.isChecked(), "on_air": self.on_air,
            "refresh_minutes": self.refresh_spin.value(), "max_per_feed": self.per_feed_spin.value(), "max_total": self.max_total_spin.value(),
            "custom_messages": self.messages_edit.toPlainText().splitlines(), "feeds": feeds, "style": style, "logo": logo, "weather": weather, "title": self.collect_title(),
            "verse": dict(enabled=self.verse_check.isChecked(), source=self.verse_source.currentData(), lang=self.verse_lang.currentData(),
                          lists=self.collect_verse_lists(), schedule_enabled=self.verse_sched_check.isChecked(),
                          schedule=self.read_verse_table(), interval=self.verse_interval.value(), pause=self.verse_pause.value(), width=self.verse_width.value(),
                          size=self.verse_size.value(), opacity=self.verse_opacity.value(), x=self.verse_x.value(), y=self.verse_y.value(),
                          show_ref=self.verse_ref.isChecked(), animated=self.verse_animated.isChecked(), shuffle=self.verse_shuffle.isChecked()),
            "free": self.collect_free(),
            "lbar": self.collect_lbar(),
            "ads": self.collect_ads(),
            "zoom": self.collect_zoom(),
            "wxboard": self.collect_wxboard(),
            "markets": self.collect_markets(),
        })

    def read_look(self):
        """Diseño que muestran ahora los controles."""
        look = {key: button.color for key, button in self.title_colors.items()}
        look.update(preset=self.title_preset.currentData(), font=self.title_font.currentFont().family(),
                    name_size=self.title_name_size.value(), phrase_size=self.title_phrase_size.value(),
                    opacity=self.title_opacity.value(), x=self.title_x.value(), y=self.title_y.value(), phrase_below=self.title_below.isChecked())
        return look

    def show_look(self, look):
        """Pone en los controles el diseño de una tarjeta, sin disparar un guardado."""
        loading, self.loading = self.loading, True
        self.title_preset.setCurrentIndex(self.title_preset.findData(look["preset"])); self.title_font.setCurrentFont(QFont(look["font"]))
        self.title_name_size.setValue(look["name_size"]); self.title_phrase_size.setValue(look["phrase_size"])
        for key, button in self.title_colors.items():
            button.set_color(look[key])
        self.title_opacity.setValue(look["opacity"]); self.title_x.setValue(look["x"]); self.title_y.setValue(look["y"])
        self.title_below.setChecked(look["phrase_below"])
        self.loading = loading

    def look_target_changed(self, *_args):
        if self.loading:
            return
        self.title_looks[self.look_target] = self.read_look()
        self.look_target = self.look_combo.currentData()
        self.show_look(self.title_looks[self.look_target])
        self.update_title_controls()

    def same_look_toggled(self, same):
        if self.loading:
            return
        self.title_looks[self.look_target] = self.read_look()
        if same:
            self.look_target = "now"
            self.loading = True
            self.look_combo.setCurrentIndex(0)
            self.loading = False
            self.show_look(self.title_looks["now"])
        else:
            now, following = self.title_looks["now"], self.title_looks["next"]
            if (following["x"], following["y"]) == (now["x"], now["y"]):
                # Recién separadas quedarían una encima de la otra: la segunda sube un poco.
                following["y"] = now["y"] - 170 if now["y"] >= 170 else now["y"] + 170
        self.changed()

    def collect_title(self):
        def phrases(entry):
            return [part.strip() for part in entry.text().split("|") if part.strip()]
        self.title_looks[self.look_target] = self.read_look()
        title = dict(self.title_looks["now"])
        title.update(enabled=self.title_check.isChecked(), show_now=self.title_now_check.isChecked(), show_next=self.title_next_check.isChecked(),
                     now_phrases=phrases(self.title_now_phrases), next_phrases=phrases(self.title_next_phrases),
                     same_phrases=phrases(self.title_same_phrases),
                     custom_name=self.title_custom.text(), max_chars=self.title_max.value(), uppercase=self.title_upper.isChecked(),
                     mode=self.title_mode.currentData(), delay=self.title_delay.value(), duration=self.title_duration.value(),
                     repeat_minutes=self.title_repeat.value(), after_break=self.title_after_break.isChecked(),
                     next_anchor=self.title_next_anchor.currentData(), next_delay=self.title_next_delay.value(),
                     next_duration=self.title_next_duration.value(), animation=self.title_animation.currentData(),
                     next_same_look=self.same_look.isChecked(), next_look=dict(self.title_looks["next"]))
        return title

    def update_title_controls(self):
        auto = self.title_mode.currentData() == "auto"
        for widget in (self.title_delay, self.title_repeat, self.title_after_break, self.title_next_anchor, self.title_next_delay):
            widget.setEnabled(auto)
        self.title_now_phrases.setEnabled(self.title_now_check.isChecked())
        self.title_next_phrases.setEnabled(self.title_next_check.isChecked())
        self.title_same_phrases.setEnabled(self.title_next_check.isChecked())
        self.title_below.setEnabled(self.title_preset.currentData() != "inline")
        self.look_combo.setEnabled(not self.same_look.isChecked())
        program = engine._PROGRAM or {}
        limit = self.title_max.value()
        parts = [tr("title_on_air", name=engine.clean_program_name(program["now"], limit))] if program.get("now") else []
        if program.get("next"):
            parts.append(tr("title_then", name=engine.clean_program_name(program["next"], limit)))
        self.title_info.setText("   ·   ".join(parts) or tr("title_no_program"))
        for key, button in self.title_colors.items():
            button.setToolTip(f"{self.title_tips[key]}  {button.color.upper()}")

    def poll_program(self):
        """Cada segundo: qué programa hay al aire. Si cambió, se reescribe la salida
        (sin tocar el ticker) y la página decide cuándo entra el título."""
        playout = engine.read_playout()
        if playout and playout["now"] and (not self.playout_program or playout["key"] != self.playout_program["key"]):
            # Empezó un programa: Playout acaba de apagar los overlays. Se repone enseguida
            # para que el título de inicio llegue a salir.
            QTimer.singleShot(1200, self.restore_on_air)
        self.playout_program = playout
        if engine.ACTIVE_LIST != 1:
            self.follow_list_break(playout)
        self.tick_lbar()
        self.tick_ads()
        self.tick_zoom()
        self.tick_wxboard()
        self.tick_markets()
        self.tick_verse()
        wanted =self.config["title"]["enabled"] or self.config["free"]["schedule_enabled"]
        program = (playout or self.vmix_program) if wanted else None
        if program and program.get("wxmap_row"):
            program = None   # el mapa de clima no lleva título
        self.update_free_controls()
        if not engine.set_program(program):
            return
        self.update_title_controls()
        self.update_preview()
        try:
            engine.write_output(self.config, self.headlines, self.weather)
        except OSError:
            pass

    def follow_list_break(self, playout):
        """Listas 2-4: el Playout de la lista 1 apaga los overlays en la tanda, el de las otras no.
        Acá lo hace Titles: saca su overlay mientras la lista pasa una tanda y lo repone al volver."""
        in_break = playout is not None and not playout["now"]
        if in_break and self.on_air and not getattr(self, "list_break_hidden", False):
            self.list_break_hidden = True
            config = self.config
            self.run_task(lambda: engine.hide_ticker(config), lambda _r: None, lambda _e: None)
        elif not in_break and getattr(self, "list_break_hidden", False):
            self.list_break_hidden = False
            QTimer.singleShot(1200, self.restore_on_air)

    def restore_on_air(self, state=None):
        """Si el operador lo dejó al aire y Playout lo apagó, lo vuelve a poner.
        Durante una tanda no: ahí Playout lo quiere apagado. Tampoco durante una tanda
        de TopoPro Break, que la saca por encima del programa que Playout informa."""
        playout = self.playout_program
        if not (self.on_air and self.config["keep_on_air"] and playout and playout["now"]) or self.restoring:
            return
        if engine.break_on_air():
            return
        if engine.program_changing(playout):
            return   # Playout está pasando a otra cosa (una tanda): lo apagó a propósito
        if state is not None and engine.ticker_on_air(state, self.config):
            return
        self.restoring = True
        config = self.config

        def finished(restored):
            self.restoring = False
            if restored:
                self.set_status(tr("status_restored"))

        def work():
            vmix = engine.VMix(engine.vmix_url(config), timeout=1.5)
            if engine.ticker_on_air(vmix.state(), config):
                return False
            engine.show_ticker(config)
            return True
        self.run_task(work, finished, lambda _error: finished(False))

    def show_title_now(self):
        engine.trigger_title()
        self.save_now()
        self.set_status(tr("title_shown"))

    def changed(self, *_args):
        if self.loading:
            return
        self.config = self.collect()
        self.update_title_controls()
        self.update_verse_controls()
        self.update_zoom_overlays()
        self.update_wxboard_controls()
        self.update_markets_controls()
        self.fetch_weather_if_needed()
        self.fetch_cities_if_needed()
        key = self.feeds_key(self.config)
        if key != self.last_feeds_key:
            # Cambió qué fuentes salen: lo destildado desaparece ya y se vuelve a bajar el resto.
            self.last_feeds_key = key
            self.headlines = engine.only_enabled(self.config, self.headlines)
            self.feeds_timer.start()
        self.update_preview()
        self.apply_timer.start()
        if self.zoom_state["on"] and not self.handoff:
            # Con el zoom al aire, un cambio de diseño (recuadros, fondo) se ve en el acto.
            self.write_zoom_state()
            self.sync_zoom_mixer()

    @staticmethod
    def feeds_key(config):
        return ([(feed["url"], feed["name"], feed["enabled"]) for feed in config["feeds"]], config["max_per_feed"], config["max_total"])

    def position_changed(self, *_args):
        """Al pasar algo a posición libre se muestra el cuadro entero, que es donde se arrastra."""
        if self.loading:
            return
        self.update_logo_controls()
        self.update_weather_controls()
        self.update_clock_controls()
        if self.sender().currentData() == "free":
            self.full_button.setChecked(True)
        self.changed()

    def element_moved(self, kind, x, y):
        """El operador arrastró el logo, el clima o el reloj en la vista previa."""
        if kind in ("title", "title_next"):
            target = "next" if kind == "title_next" else "now"
            if target != self.look_target:
                # Arrastró la tarjeta que no está en los controles: se guarda directo en su diseño.
                self.title_looks[target].update(x=x, y=y)
                self.changed()
                return
            kind = "title"
        if kind.startswith("city:"):
            row = next((row for row in self.city_rows if row["place"]["id"] == kind[5:]), None)
            if row is None:
                return
            self.loading = True
            row["x"].setValue(x); row["y"].setValue(y)
            self.loading = False
            self.changed()
            return
        self.loading = True
        first, second = {"logo": (self.logo_x, self.logo_y), "weather": (self.weather_x, self.weather_y),
                         "cities_rotate": (self.rotate_x, self.rotate_y),
                         "clock": (self.clock_x, self.clock_y), "free": (self.free_x, self.free_y), "ad": (self.ad_x, self.ad_y),
                         "title": (self.title_x, self.title_y), "verse": (self.verse_x, self.verse_y)}[kind]
        first.setValue(x); second.setValue(y)
        self.loading = False
        self.changed()

    def update_preview(self):
        payload = engine.build_payload(self.config, self.headlines, self.weather)
        free = self.current_free() if self.tabs.currentWidget() is self.free_page else None
        ad = self.current_ad() if self.tabs.currentWidget() is self.ads_page else None
        for preview in [self.preview] + ([self.frame_window.preview] if self.frame_window else []):
            preview.set_data(payload["style"], payload["items"], payload["logo"], payload["weather"], payload["title"], payload["verse"],
                             free, ad, payload["cities"], payload["clock"])
        self.update_zoom_preview()
        self.wxb_preview.set_data(payload["wxboard"])
        self.mkt_preview.set_data(payload["markets"])

    def toggle_frame(self, on):
        """Abre o cierra la ventana del cuadro completo."""
        if on and self.frame_window is None:
            self.frame_window = FrameWindow(self)
            self.frame_window.preview.moved.connect(self.element_moved)
            self.frame_window.closed.connect(lambda: self.full_button.setChecked(False))
            self.update_preview()
        if self.frame_window:
            self.frame_window.setVisible(on)
            if on:
                self.frame_window.raise_()

    def apply_changes(self):
        try:
            engine.save_config(self.config)
            engine.write_output(self.config, self.headlines, self.weather, apply_now=True)
        except OSError as exc:
            self.set_status(str(exc), error=True)
            return
        self.restart_refresh_timer()

    def save_now(self):
        self.apply_timer.stop()
        self.config = self.collect()
        self.apply_changes()
        self.set_status(tr("status_saved"))

    def restart_refresh_timer(self):
        interval = self.config["refresh_minutes"] * 60_000
        if self.refresh_timer.interval() != interval or not self.refresh_timer.isActive():
            self.refresh_timer.start(interval)

    def set_status(self, text, error=False):
        self.status.setText(text)
        self.status.setStyleSheet(f"color:{RED if error else MUTED};")

    def list_changed(self, _index=None):
        """Cada lista es un Titles aparte que sigue corriendo: elegir otra muestra la suya
        (la abre si hace falta) en el mismo lugar, y ésta queda trabajando escondida."""
        number = self.list_combo.currentData() or 1
        if getattr(self, "loading", False) or number == engine.ACTIVE_LIST:
            return
        self.loading = True   # el selector de esta ventana sigue mostrando su lista
        self.list_combo.setCurrentIndex(max(0, self.list_combo.findData(engine.ACTIVE_LIST)))
        self.loading = False
        self.open_list(number)

    def open_list(self, number):
        try:
            engine.save_config(self.collect())
        except OSError:
            pass
        geometry = bytes(self.saveGeometry().toHex()).decode()
        if send_to_list(number, f"show {geometry}".encode()):
            self.hide()
        else:
            launch_list(number, "--geom", geometry)
            QTimer.singleShot(1500, self.hide)   # mientras arranca, que no quede la pantalla vacía

    def show_list_warning(self):
        shared = engine.list_shares_vmix_output(engine.ACTIVE_LIST) if engine.ACTIVE_LIST > 1 else ""
        if shared:
            self.set_status(tr("list_same_vmix", name=engine.list_names().get(engine.ACTIVE_LIST, ""), out=shared[-1]), error=True)

    def update_title(self):
        name = engine.list_names().get(engine.ACTIVE_LIST, f"LISTA {engine.ACTIVE_LIST}")
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION} · {name}")

    def refresh_list_names(self):
        """Los nombres se editan en Playout: se actualizan sin cambiar la elegida."""
        for number, name in engine.list_names().items():
            index = self.list_combo.findData(number)
            if index >= 0 and self.list_combo.itemText(index) != name:
                self.list_combo.setItemText(index, name)
        self.update_title()

    def set_vmix_state(self, connected):
        # Lista 2-4 sin mezclador propio (o que no está en Playout): roja aunque el vMix
        # de la lista 1 conteste, porque ahí los gráficos de esta lista no se ven.
        problem = engine.list_mixer_problem(engine.ACTIVE_LIST)
        if problem:
            text, color = tr("vmix_" + problem), "#ff5252"
        else:
            text, color = tr("vmix_on" if connected else "vmix_off"), (GREEN if connected else "#ff5252")
        self.vmix_pill.setText(f"<span style='color:{color}'>●</span>&nbsp;&nbsp;{text}")
        self.vmix_pill.setToolTip(text)

    def run_task(self, fn, on_done, on_failed=None):
        task = Task(fn, self)
        self.tasks.add(task)
        task.done.connect(on_done)
        task.failed.connect(on_failed or (lambda error: self.set_status(error[:110], error=True)))
        task.finished.connect(lambda t=task: (self.tasks.discard(t), t.deleteLater()))
        task.start()

    def vmix_failed(self, error):
        self.set_status(tr("status_vmix_error", error=error[:90]), error=True)

    # ------------------------------------------------------------ fuentes
    def add_feed(self):
        dialog = FeedDialog(self)
        if dialog.exec() == QDialog.Accepted:
            self.add_feed_item(dialog.feed())
            self.changed()

    def remove_feed(self):
        row = self.feed_list.currentRow()
        if row >= 0:
            self.feed_list.takeItem(row)
            self.changed()

    def refresh_news(self, now=True):
        """now: lo pidió el operador, así que la página lo muestra en el acto."""
        if self.refreshing:
            self.refresh_again = self.refresh_again or now   # cambió algo mientras bajaba: se repite al terminar
            return
        self.refreshing = True
        self.refresh_button.setEnabled(False)
        self.set_status(tr("status_refreshing"))
        config = self.collect()
        self.run_task(lambda: engine.refresh(config, apply_now=now), self.news_ready, self.news_failed)

    def news_ready(self, result):
        self.refreshing = False
        self.refresh_button.setEnabled(True)
        if self.refresh_again:
            self.refresh_again = False
            QTimer.singleShot(0, lambda: self.refresh_news())
        # Si destildó algo mientras bajaba, eso no vuelve a aparecer.
        self.headlines = engine.only_enabled(self.config, result["headlines"])
        if result["weather"] is not None or not self.config["weather"]["enabled"]:
            self.weather = result["weather"]
            self.weather_key = self.weather_request_key(self.config) if self.weather else self.weather_key
        self.update_weather_controls()
        self.update_preview()
        reports = {report["name"]: report for report in result["report"]}
        self.feed_list.blockSignals(True)
        for row in range(self.feed_list.count()):
            item = self.feed_list.item(row); feed = item.data(Qt.UserRole); report = reports.get(feed["name"])
            suffix = ""
            if report:
                suffix = "   ⚠" if report["error"] else f"   ·   {report['count']}"
                item.setToolTip(feed["url"] + ("\n" + report["error"] if report["error"] else ""))
            item.setText(self.feed_text(feed, suffix))
        self.feed_list.blockSignals(False)
        count = len(self.headlines)
        if result["stale"]:
            self.set_status(tr("status_stale", count=count), error=True)
        elif not count and result["report"]:
            self.set_status(tr("status_empty"), error=True)
        else:
            self.set_status(tr("status_updated", count=count, time=datetime.now().strftime("%H:%M")))

    def news_failed(self, error):
        self.refresh_again = False
        self.refreshing = False
        self.refresh_button.setEnabled(True)
        self.set_status(error, error=True)

    # --------------------------------------------------------------- logo
    def update_clock_controls(self, *_args):
        self.clock_position.setEnabled(self.clock_check.isChecked())
        free = self.clock_check.isChecked() and self.clock_position.currentData() == "free"
        for widget in (self.clock_x, self.clock_y, self.clock_size, self.clock_opacity):
            widget.setEnabled(free)
        self.clock_rotate.setEnabled(self.clock_check.isChecked())
        self.clock_rotate_seconds.setEnabled(self.clock_check.isChecked() and self.clock_rotate.isChecked())

    def update_logo_controls(self):
        media = self.logo_media
        if not media["files"]:
            text = tr("logo_none")
        else:
            kind = tr("kind_sequence", count=len(media["files"])) if media["kind"] == "sequence" else tr("kind_" + media["kind"])
            text = f"{media['name']}\n{kind}"
        self.logo_info.setText(text)
        self.logo_check.setEnabled(bool(media["files"]))
        self.logo_remove.setEnabled(bool(media["files"]))
        self.logo_fps.setEnabled(media["kind"] == "sequence")
        self.logo_loop.setEnabled(media["kind"] in ("sequence", "video"))
        position = self.logo_position.currentData()
        self.logo_x.setEnabled(position == "free"); self.logo_y.setEnabled(position == "free")
        self.logo_margin.setEnabled(position.startswith("above_"))

    # -------------------------------------------------------------- clima
    @staticmethod
    def weather_request_key(config):
        weather = config["weather"]
        if not weather["enabled"]:
            return None
        if weather["manual"]:
            return ("manual", weather["manual_temp"], weather["manual_condition"])
        return (weather["lat"], weather["lon"], weather["units"])

    def manual_toggled(self, on):
        """A mano no hace falta ciudad ni internet: se activa el clima de una."""
        if self.loading:
            return
        if on:
            self.loading = True
            self.weather_check.setEnabled(True)
            self.weather_check.setChecked(True)
            self.loading = False
        self.changed()

    def update_weather_controls(self):
        place = self.weather_place
        manual = self.weather_manual.isChecked()
        self.weather_check.setEnabled(manual or place["lat"] is not None)
        self.manual_temp.setEnabled(manual); self.manual_condition.setEnabled(manual)
        free = self.weather_position.currentData() == "free"
        for widget in (self.weather_x, self.weather_y, self.weather_size, self.weather_opacity, self.weather_cond_check):
            widget.setEnabled(free)
        if place["lat"] is None and not manual:
            text = tr("weather_none")
        elif self.weather and self.weather_check.isChecked():
            _icon, condition = engine.weather_view(self.weather["code"], self.weather["is_day"], self.weather_lang.currentData())
            text = f"{self.weather_name.text() or place['city']}   ·   {round(self.weather['temp'])}°   {condition}"
        else:
            text = self.weather_name.text() or place["city"]
        self.weather_info.setText(text)

    def fetch_weather_if_needed(self):
        """Pide el clima cuando cambia la ciudad, la unidad o se activa; no en cada retoque de diseño."""
        key = self.weather_request_key(self.config)
        if key == self.weather_key:
            self.update_weather_controls()
            return
        self.weather_key = key
        self.weather = None
        self.update_weather_controls()
        if key is None:
            return
        config = self.config
        if config["weather"]["manual"]:
            self.weather = engine.manual_weather(config)
            self.update_weather_controls()
            return
        self.set_status(tr("weather_wait"))

        def ready(data):
            if self.weather_request_key(self.config) != key:
                return   # el operador ya eligió otra cosa
            self.weather = data
            self.update_weather_controls()
            self.update_preview()
            self.apply_timer.start()
            self.set_status(self.weather_info.text() if data else tr("weather_fail"), error=not data)
        self.run_task(lambda: engine.current_weather(config), ready)

    def search_city(self):
        query = self.city_search.text().strip()
        if len(query) < 2:
            return
        language = self.weather_lang.currentData()
        self.set_status(tr("weather_wait"))
        self.run_task(lambda: engine.search_city(query, language), self.cities_found)

    def cities_found(self, cities):
        self.city_results.clear()
        self.city_results.setVisible(bool(cities))
        if not cities:
            self.set_status(tr("weather_not_found"), error=True)
            return
        for city in cities:
            self.city_results.addItem(city["label"], city)
        self.city_chosen(0)

    def city_chosen(self, index):
        city = self.city_results.itemData(index)
        if not city:
            return
        self.weather_place = {"city": city["city"], "lat": city["lat"], "lon": city["lon"]}
        self.loading = True
        self.weather_name.setText(city["city"])
        self.weather_check.setEnabled(True)
        self.weather_check.setChecked(True)
        self.loading = False
        self.changed()

    def pick_logo_files(self):
        extensions = sorted(engine.LOGO_IMAGE_EXT | engine.LOGO_VIDEO_EXT | engine.LOGO_CONVERT_EXT)
        pattern = " ".join("*" + extension for extension in extensions)
        paths, _ = QFileDialog.getOpenFileNames(self, tr("pick_logo"), "", f"{tr('logo_filter')} ({pattern})")
        if paths:
            self.import_logo([Path(path) for path in paths])

    def pick_logo_folder(self):
        folder = QFileDialog.getExistingDirectory(self, tr("pick_folder"))
        if folder:
            self.import_logo([Path(folder)])

    def import_logo(self, sources):
        self.set_status(tr("logo_importing"))
        self.run_task(lambda: engine.import_logo(sources, convert_to_png), self.logo_imported)

    def logo_imported(self, media):
        self.logo_media = media
        self.loading = True
        self.update_logo_controls()
        self.logo_check.setChecked(True)
        self.loading = False
        self.changed()
        self.set_status(tr("logo_ready", name=media["name"]))

    def remove_logo(self):
        self.logo_media = {"kind": "", "dir": "", "files": [], "name": ""}
        self.loading = True
        self.logo_check.setChecked(False)
        self.update_logo_controls()
        self.loading = False
        self.changed()

    # --------------------------------------------------------------- vMix
    def poll_vmix(self):
        """Cada 5 s: estado de conexión, lista de inputs y alta del input del ticker."""
        if self.vmix_busy:
            return
        self.refresh_list_names()
        if engine.vmix_is_remote(self.config) and not engine.server_port():
            # vMix está en otra PC: no puede abrir un archivo de ésta, hay que entregarle la página por red.
            try:
                engine.start_server()
            except OSError as exc:
                self.set_status(str(exc), error=True)
        self.vmix_busy = True
        config = self.collect()
        self.run_task(lambda: engine.VMix(engine.vmix_url(config), timeout=1.5).state(), self.vmix_answered, self.vmix_silent)

    def vmix_silent(self, _error):
        self.vmix_program = None
        self.vmix_busy = False
        self.vmix_connected = False
        self.set_vmix_state(False)

    def vmix_answered(self, state):
        inputs = state["inputs"]
        candidate = engine.program_from_vmix(state["active"], self.config["input_name"], int(time.time() * 1000))
        if candidate is None or not self.vmix_program or candidate["key"] != self.vmix_program["key"]:
            self.vmix_program = candidate   # si es el mismo programa se conserva la hora en que empezó
        self.vmix_busy = False
        self.mixer_native_lbar = state.get("native_lbar", True)
        just_connected = not self.vmix_connected
        self.vmix_connected = True
        self.set_vmix_state(True)
        self.restore_on_air(state)
        if inputs != self.vmix_inputs:
            self.vmix_inputs = inputs
            self.fill_input_combo()
        exists = engine.find_input(inputs, self.config["input_name"])
        if exists and engine.vmix_page_outdated(self.config) and self.reload_tried != engine.page_marker(self.config):
            # vMix tiene cargada otra versión de la página, o una dirección que ya no sirve: se corrige una vez.
            self.reload_tried = engine.page_marker(self.config)
            config = self.config
            self.run_task(lambda: engine.reload_input(config), lambda _r: self.set_status(tr("status_loaded")), self.vmix_failed)
        # Sólo al conectar: si el operador borra el input a propósito, no se lo vuelve a crear.
        if just_connected and self.config["auto_add_input"] and not engine.find_input(inputs, self.config["input_name"]):
            config = self.config

            def created(outcome):
                if outcome == "created":
                    self.set_status(tr("status_created", name=config["input_name"]))
                    self.poll_vmix()
            self.run_task(lambda: engine.ensure_input(config), created, self.vmix_failed)

    def fill_input_combo(self):
        current = self.input_combo.currentData()
        browsers = [i for i in self.vmix_inputs if "browser" in i["type"].lower()] or self.vmix_inputs
        self.input_combo.clear()
        wanted = self.config["input_name"].casefold()
        for index, item in enumerate(browsers):
            key = item["key"] or item["number"]
            self.input_combo.addItem(f"{item['number']} · {item['title']}", key)
            if key == current or (not current and item["title"].casefold() == wanted):
                self.input_combo.setCurrentIndex(index)

    def load_in_input(self):
        key = self.input_combo.currentData()
        if not key:
            QMessageBox.information(self, tr("tab_vmix"), tr("no_input"))
            return
        self.save_now()
        config = self.config
        self.run_task(lambda: engine.load_page_in_input(config, key), lambda _r: (self.set_status(tr("status_loaded")), self.poll_vmix()), self.vmix_failed)

    def show_on_air(self):
        self.on_air = True
        self.save_now()
        config = self.config
        self.run_task(lambda: engine.show_ticker(config), lambda _r: self.set_status(tr("status_shown", overlay=config["overlay"])), self.vmix_failed)

    def hide_on_air(self):
        self.on_air = False   # si no, Titles lo repondría solo
        self.save_now()
        config = self.collect()
        self.run_task(lambda: engine.hide_ticker(config), lambda _r: self.set_status(tr("status_hidden")), self.vmix_failed)

    def copy_url(self):
        self.save_now()
        QApplication.clipboard().setText(engine.vmix_page_url(self.config))
        self.set_status(tr("status_copied"))

    def open_browser(self):
        self.save_now()
        QDesktopServices.openUrl(QUrl(engine.page_url(preview=True)))

    # ------------------------------------------------------------ ventana
    def restore(self):
        self.showNormal(); self.raise_(); self.activateWindow()

    def quit(self):
        self.quitting = True
        if self.isVisible():
            self.close()
        else:   # escondida (o nunca mostrada, como las listas 2-4): close() no siempre avisa
            self.closeEvent(QCloseEvent())

    def closeEvent(self, event):
        if engine.ACTIVE_LIST != 1 and not self.quitting:
            # Las listas 2-4 siguen trabajando: al cerrar, se vuelve a la lista 1.
            event.ignore()
            self.open_list(1)
            return
        if self.tray and not self.quitting:
            # Sigue vivo en la bandeja para que el ticker programado tenga noticias frescas.
            event.ignore()
            self.hide()
            if not self.tray_notified:
                self.tray_notified = True
                self.tray.showMessage(APP_NAME, tr("tray_running"), QSystemTrayIcon.Information, 4000)
            return
        self.apply_timer.stop(); self.refresh_timer.stop(); self.vmix_timer.stop(); self.program_timer.stop()
        try:
            engine.save_config(self.collect())
        except OSError:
            pass
        self.zoom_shutdown()
        if self.frame_window:
            self.frame_window.hide()
        for task in list(self.tasks):
            task.wait(3000)
        if self.tray:
            self.tray.hide()
        if engine.ACTIVE_LIST == 1 and getattr(self, "is_list_app", False):
            for number in (2, 3, 4):   # Salir cierra los Titles de todas las listas
                send_to_list(number, b"quit")
        event.accept()
        QApplication.quit()

    @staticmethod
    def stylesheet(icons):
        return f"""
        QMainWindow, QWidget#root, QDialog {{ background:{BG}; }}
        QWidget {{ color:{TEXT}; font-family:'Segoe UI'; font-size:13px; }}
        QLabel {{ background:transparent; }}
        QLabel#brandLogo {{ background:#f7f8fa; border-radius:10px; }}
        QLabel#title {{ font-size:24px; font-weight:800; }}
        QLabel#subtitle {{ color:{ACCENT}; font-size:13px; font-weight:800; letter-spacing:3px; padding-top:7px; }}
        QLabel#status {{ color:{MUTED}; font-size:12px; padding-right:6px; }}
        QLabel#pill {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:15px; padding:6px 14px; font-size:12px; font-weight:600; }}
        QFrame#card {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:12px; }}
        QLabel#cardTitle {{ font-size:14px; font-weight:700; }}
        QLabel#group {{ color:{ACCENT}; font-size:11px; font-weight:800; letter-spacing:1.5px; padding-bottom:2px; }}
        QLabel#field {{ color:{MUTED}; }}
        QLabel#hint {{ color:#6f8296; font-size:12px; }}
        QLabel#value {{ background:{FIELD}; border:1px solid {FIELD_BORDER}; border-radius:6px; padding:9px 12px; min-height:34px; }}

        QLineEdit, QComboBox {{ background:{FIELD}; color:{TEXT}; border:1px solid {FIELD_BORDER}; border-radius:6px; padding:0 10px; min-height:32px; max-height:32px; selection-background-color:{ACCENT}; selection-color:#101419; }}
        QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{ border-color:{ACCENT}; }}
        QComboBox::drop-down {{ border:none; width:28px; }}
        QComboBox::down-arrow {{ image:url({icons}/down.png); width:14px; height:14px; }}
        QComboBox QAbstractItemView {{ background:{FIELD}; color:{TEXT}; border:1px solid {FIELD_BORDER}; outline:0; selection-background-color:#2b3947; selection-color:{TEXT}; }}
        QPlainTextEdit {{ background:{FIELD}; color:{TEXT}; border:1px solid {FIELD_BORDER}; border-radius:6px; padding:6px 8px; }}

        QFrame#stepper {{ background:{FIELD}; border:1px solid {FIELD_BORDER}; border-radius:6px; }}
        QFrame#stepper QLineEdit {{ background:transparent; border:none; padding:0; margin:0; min-height:0px; max-height:16777215px; color:{TEXT}; }}
        QFrame#stepper QLineEdit:disabled {{ color:#5d6c7b; }}
        QPushButton#step {{ background:transparent; border:none; border-radius:5px; color:{MUTED}; font-size:17px; font-weight:600; padding:0; min-height:0; }}
        QPushButton#step:hover {{ background:#22303d; color:{TEXT}; }}
        QPushButton#step:pressed {{ background:{ACCENT}; color:#101419; }}
        QPushButton#step:disabled {{ color:#44515e; }}

        QPushButton {{ background:#1f2a35; color:{TEXT}; border:1px solid {FIELD_BORDER}; border-radius:6px; padding:0 16px; min-height:32px; font-weight:600; }}
        QPushButton:hover {{ background:#293744; border-color:#465869; }}
        QPushButton:pressed {{ background:#18222b; }}
        QPushButton:disabled {{ color:#5d6c7b; border-color:{BORDER}; background:#171f28; }}
        QPushButton#small {{ min-height:26px; padding:0 12px; font-size:12px; }}
        QPushButton#small:checked {{ background:{ACCENT}; color:#101419; border-color:{ACCENT}; }}
        QPushButton#primary {{ background:{ACCENT}; color:#101419; border:1px solid {ACCENT}; font-weight:700; min-width:96px; }}
        QPushButton#primary:hover {{ background:#ff9142; border-color:#ff9142; }}
        QPushButton#onair {{ background:{GREEN}; color:#07111f; border:1px solid {GREEN}; font-weight:800; min-width:170px; min-height:38px; }}
        QPushButton#onair:hover {{ background:#4be88c; border-color:#4be88c; }}
        QPushButton#offair {{ background:transparent; color:{TEXT}; border:1px solid {RED}; min-width:110px; min-height:38px; }}
        QPushButton#offair:hover {{ background:#3a1c22; }}
        QPushButton#freeFire {{ background:{GREEN}; color:#07111f; border:1px solid {GREEN}; font-weight:800; min-height:28px; padding:0 14px; }}
        QPushButton#freeFire:hover {{ background:#4be88c; border-color:#4be88c; }}
        QPushButton#freeOut {{ background:transparent; color:{TEXT}; border:1px solid {RED}; min-height:28px; padding:0 14px; }}
        QPushButton#freeOut:hover {{ background:#3a1c22; }}
        QPushButton#day {{ min-width:22px; max-width:22px; min-height:24px; max-height:24px; padding:0; font-size:11px; border-radius:4px; }}
        QPushButton#day:checked {{ background:{ACCENT}; color:#101419; border-color:{ACCENT}; }}
        QPushButton#day:checked:disabled {{ background:#3a4756; color:#93a4b7; border-color:#3a4756; }}

        QTableWidget {{ background:{FIELD}; color:{TEXT}; border:1px solid {FIELD_BORDER}; border-radius:6px; gridline-color:{BORDER}; outline:0; }}
        QTableWidget::item:selected {{ background:#22303d; color:{TEXT}; }}
        QHeaderView::section {{ background:{PANEL}; color:{MUTED}; border:none; border-bottom:1px solid {BORDER}; padding:6px 8px; font-weight:700; }}
        QTableCornerButton::section {{ background:{PANEL}; border:none; }}

        QListWidget {{ background:{FIELD}; color:{TEXT}; border:1px solid {FIELD_BORDER}; border-radius:6px; padding:4px; outline:0; }}
        QListWidget::item {{ padding:6px 4px; border-radius:4px; }}
        QListWidget::item:selected {{ background:#22303d; color:{TEXT}; }}
        QListWidget::indicator {{ width:16px; height:16px; border:1px solid #4a5a6a; border-radius:4px; background:{BG}; margin-right:6px; }}
        QListWidget::indicator:checked {{ background:{ACCENT}; border-color:{ACCENT}; image:url({icons}/check.png); }}

        QTabWidget::pane {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:12px; border-top-left-radius:0; top:-1px; }}
        QTabBar::tab {{ background:transparent; color:{MUTED}; padding:9px 22px; font-weight:700; border:1px solid transparent; border-bottom:none; border-top-left-radius:8px; border-top-right-radius:8px; margin-right:2px; }}
        QTabBar::tab:hover {{ color:{TEXT}; }}
        QTabBar::tab:selected {{ background:{PANEL}; color:{ACCENT}; border-color:{BORDER}; border-bottom:2px solid {PANEL}; }}

        QScrollBar:vertical {{ background:transparent; width:10px; margin:2px; }}
        QScrollBar::handle:vertical {{ background:#33414f; border-radius:4px; min-height:28px; }}
        QScrollBar::handle:vertical:hover {{ background:#465869; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height:0; width:0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; }}
        QMenu {{ background:{PANEL}; border:1px solid {BORDER}; padding:4px; }}
        QMenu::item {{ padding:7px 22px; border-radius:4px; }} QMenu::item:selected {{ background:#22303d; }}
        QToolTip {{ background:{PANEL}; color:{TEXT}; border:1px solid {BORDER}; padding:5px; }}
        """


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setFont(QFont("Segoe UI", 10))
    app.setQuitOnLastWindowClosed(False)
    # --lista N: el Titles de esa lista del Playout (sin nada, la lista 1).
    try:
        number = int(arg_value("--lista") or 1)
    except ValueError:
        number = 1
    number = number if number in (1, 2, 3, 4) else 1
    geometry = arg_value("--geom")
    # Una sola instancia por lista: si ya hay otra (quizá escondida), se le pide
    # que muestre su ventana. Dos a la vez se pisarían la salida del ticker.
    name = instance_name(number)
    probe = QLocalSocket()
    probe.connectToServer(name)
    if probe.waitForConnected(500):
        probe.write(f"show {geometry}".encode() if geometry else b"show")
        probe.waitForBytesWritten(500)
        sys.exit(0)
    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.listen(name)
    engine.use_list(number)
    window = TopoProTitles()
    window.is_list_app = True
    import topopro_glass
    topopro_glass.apply(window, ACCENT)   # aspecto glass

    def bring_up(hex_geometry=""):
        if hex_geometry:
            window.restoreGeometry(QByteArray.fromHex(hex_geometry.encode()))
            window.show(); window.raise_(); window.activateWindow()
        else:
            window.restore()

    def another_instance():
        connection = server.nextPendingConnection()
        if not connection:
            return
        if not connection.bytesAvailable():
            connection.waitForReadyRead(300)
        message = bytes(connection.readAll()).decode("ascii", "ignore").strip()
        connection.close()
        if message == "quit":
            window.quit()
        elif message == "ping":
            pass
        else:
            bring_up(message[5:] if message.startswith("show ") else "")
    server.newConnection.connect(another_instance)
    if number == 1:
        # Las listas que ya tienen su Titles arrancan también, trabajando escondidas.
        for other in (2, 3, 4):
            if engine.list_exists(other) and not send_to_list(other, b"ping"):
                launch_list(other, "--minimized")
    # --minimized: arranca en la bandeja (para el inicio de Windows); las listas 2-4, escondidas.
    if "--minimized" in sys.argv and (window.tray or number != 1):
        window.tray_notified = True
    elif geometry:
        bring_up(geometry)
    else:
        window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
