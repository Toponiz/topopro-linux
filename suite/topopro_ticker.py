"""Motor de TopoPro Titles: ticker de noticias para vMix.

Autónomo: no usa TopoPro Core ni TopoPro Cloud. Baja titulares RSS directo
de cada medio y escribe una página local (ticker.html + ticker_data.js) que
vMix carga como input "Web Browser". Sólo biblioteca estándar.
"""
from __future__ import annotations

import hashlib
import html
import http.client
import json
import mimetypes
import os
import random
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import topopro_verses

APP_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro"
TITLES_DIR = APP_DIR / "Titles"
CONFIG_FILE = TITLES_DIR / "titles_config.json"
CACHE_FILE = TITLES_DIR / "headlines_cache.json"
WEATHER_CACHE_FILE = TITLES_DIR / "weather_cache.json"
VMIX_PAGE_FILE = TITLES_DIR / "vmix_page_version.txt"
PAGE_FILE = TITLES_DIR / "ticker.html"
DATA_FILE = TITLES_DIR / "ticker_data.js"
LOGO_DIR = TITLES_DIR / "logo"
AGENT_CONFIG_FILE = APP_DIR / "Agent" / "agent_config.json"
PLAYOUT_STATUS_FILE = APP_DIR / "Agent" / "playout_status.json"   # lo escribe Playout en esta PC
BREAK_STATUS_FILE = APP_DIR / "Agent" / "break_status.json"       # lo escribe TopoPro Break mientras tiene una tanda al aire
SUITE_CONFIG_FILE = APP_DIR / "config.json"   # config compartido: ahí deja Playout la dirección de vMix
LIVE_SCHEDULE_FILE = APP_DIR / "programaciones" / "topopro_live_schedule.json"   # respaldo: la que viaja en la programación
SERVE_PORTS = range(8770, 8780)   # para entregarle la página a un vMix que corre en otra PC

DEFAULT_VMIX_URL = "http://127.0.0.1:8088/api/"
FILL_INPUTS = ("musica_relleno", "musica_fondo")   # inputs del relleno manual de Playout (en minúsculas)
DEFAULT_INPUT_NAME = "TopoPro Noticias"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) TopoProTitles/1.0"
MAX_FEED_BYTES = 3_000_000
MAX_HEADLINE_CHARS = 220
LANGUAGES = ("es", "en", "pt")

# Lo que el navegador de vMix muestra tal cual, y lo que hay que pasar antes a PNG.
LOGO_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".apng", ".svg", ".bmp", ".avif"}
LOGO_VIDEO_EXT = {".webm", ".mp4", ".m4v", ".ogv"}
LOGO_CONVERT_EXT = {".tga", ".tif", ".tiff", ".ico"}
LOGO_POSITIONS = ("bar_left", "bar_right", "above_left", "above_right", "free")
MAX_SEQUENCE_FRAMES = 900

DEFAULT_LOGO = {
    "enabled": False,
    "kind": "",              # image | video | sequence
    "dir": "",               # carpeta relativa a Titles, ej. logo/20261004_221500
    "files": [],
    "name": "",
    "position": "bar_left",
    "height": 64,            # px sobre el lienzo de 1920x1080
    "margin": 24,
    "x": 60,                 # posición libre: esquina superior izquierda en el lienzo
    "y": 60,
    "fps": 25,               # sólo secuencias
    "loop": True,
    "opacity": 100,          # 0-100, todo el logo
}

WEATHER_POSITIONS = ("bar", "free")
DEFAULT_WEATHER = {
    "enabled": False,
    "city": "",
    "lat": None,
    "lon": None,
    "units": "c",            # c | f
    "lang": "es",            # idioma del texto ("Parcialmente nublado")
    "position": "free",
    "x": 1560,
    "y": 60,
    "size": 54,              # px de la temperatura en posición libre
    "opacity": 92,           # 0-100, fondo del recuadro en posición libre
    "animated": True,        # icono en movimiento y entrada suave
    "show_city": True,
    "show_condition": True,
    "manual": False,         # cargado a mano: no consulta internet
    "manual_temp": 20,
    "manual_condition": "clear",
    "cities": [],            # más ciudades, cada una en su recuadro libre: su clima y/o su hora (DEFAULT_WEATHER_CITY)
    "cities_rotate": False,  # en vez de un recuadro por ciudad, uno solo que va pasando de una a otra
    "rotate_seconds": 8,     # cuánto queda cada ciudad
    "rotate_x": 1560,
    "rotate_y": 200,
}
# Otras ciudades: usan el tamaño, la opacidad, la unidad, el idioma y la animación del clima principal.
MAX_WEATHER_CITIES = 12
DEFAULT_WEATHER_CITY = {
    "id": "",
    "city": "",              # el nombre que sale en pantalla (se puede cambiar)
    "lat": None,
    "lon": None,
    "tz": "",                # zona horaria IANA (America/Argentina/Buenos_Aires) para su hora local
    "show_weather": True,
    "show_time": True,
    "x": 1560,
    "y": 200,
}
WEATHER_CITIES_CACHE_FILE = TITLES_DIR / "weather_cities_cache.json"
# Estado elegido a mano -> código WMO equivalente
WEATHER_MANUAL_CODES = {"clear": 0, "mostly_clear": 1, "partly": 2, "overcast": 3, "fog": 45, "drizzle": 51,
                        "rain": 61, "showers": 80, "snow": 71, "storm": 95}
FEED_FILE_EXT = {".txt", ".xml", ".rss"}

TITLE_PRESETS = ("classic", "stripe", "minimal", "inline")
TITLE_ANIMATIONS = ("slide", "fade", "wipe", "none")
TITLE_MODES = ("auto", "always")
TITLE_ANCHORS = ("end", "start")      # "a continuación": contado desde el final o desde el inicio
TITLE_TYPES = ("PELICULA", "VIVO")     # una tanda no lleva título
# Lo que puede ser distinto entre "estás viendo" y "a continuación"
TITLE_LOOK_KEYS = ("preset", "font", "name_size", "phrase_size", "name_fg", "name_bg", "phrase_fg", "phrase_bg",
                   "accent", "opacity", "x", "y", "phrase_below")
DEFAULT_TITLE = {
    "enabled": False,
    "preset": "classic",
    "x": 80,
    "y": 800,
    "show_now": True,                  # programa al aire
    "show_next": False,                # programa siguiente
    "now_phrases": ["Estás viendo"],   # se usan de a una, rotando
    "next_phrases": ["A continuación"],
    "same_phrases": ["Ya volvemos con"],   # cuando después de la tanda sigue el mismo programa; vacío = no se anuncia
    "custom_name": "",                 # vacío = nombre del archivo al aire
    "phrase_below": True,
    "max_chars": 42,
    "uppercase": True,
    "mode": "auto",                    # auto: al empezar el programa | always: fijo
    "delay": 10,                       # segundos desde que empieza
    "duration": 10,
    "repeat_minutes": 0,               # 0 = una sola vez
    "next_anchor": "end",              # el siguiente se anuncia N segundos antes de que termine
    "next_delay": 30,
    "next_duration": 10,
    "after_break": False,              # también al volver de la tanda
    "animation": "slide",
    "font": "Segoe UI",
    "name_size": 56,
    "phrase_size": 28,
    "name_fg": "#ffffff",
    "name_bg": "#101419",
    "phrase_fg": "#101419",
    "phrase_bg": "#f3b400",
    "accent": "#d81f26",
    "opacity": 92,
    "next_same_look": True,            # "a continuación" con el mismo diseño y lugar que "estás viendo"
    "next_look": {},                   # su diseño propio (se completa al normalizar)
}

# ---- títulos libres: los arma el operador, salen a mano o a tantos segundos del comienzo del bloque.
# Cada estilo es un dato que leen igual la página y la vista previa de la app: un contenedor ("box")
# y dos renglones ("l1" grande, "l2" chico). Medidas en múltiplos del tamaño de letra de cada parte.
# Colores por rol: bg (fondo, con opacidad), accent (destacado), text (texto) y text2 (texto sobre destacado).
FREE_PRESETS = {
    "classic":   {"dir": "column", "first": 1, "align": "flex-start",
                  "l1": {"bg": "bg", "fg": "text", "pad": [0.22, 0.5], "accent": "left", "accent_w": 0.16},
                  "l2": {"bg": "accent", "fg": "text2", "pad": [0.25, 0.7]}},
    "stripe":    {"dir": "column", "first": 1, "align": "flex-start",
                  "box": {"bg": "bg", "pad": [0.25, 0.5], "accent": "left", "accent_w": 0.2},
                  "l1": {"fg": "text"}, "l2": {"fg": "accent"}},
    "minimal":   {"dir": "column", "first": 1, "align": "flex-start",
                  "l1": {"fg": "text", "shadow": True, "pad": [0.05, 0], "accent": "bottom", "accent_w": 0.1},
                  "l2": {"fg": "accent", "shadow": True, "pad": [0.15, 0]}},
    "inline":    {"dir": "row", "first": 2, "align": "stretch",
                  "l1": {"bg": "bg", "fg": "text", "pad": [0.2, 0.5]},
                  "l2": {"bg": "accent", "fg": "text2", "pad": [0, 0.7]}},
    "news":      {"dir": "column", "first": 2, "align": "flex-start",
                  "l1": {"bg": "bg", "fg": "text", "pad": [0.25, 0.5], "accent": "bottom", "accent_w": 0.08},
                  "l2": {"bg": "accent", "fg": "text2", "pad": [0.2, 0.6]}},
    "pill":      {"dir": "row", "first": 1, "align": "center", "gap": 0.4,
                  "box": {"bg": "bg", "pad": [0.2, 0.6], "radius": 9},
                  "l1": {"fg": "text"}, "l2": {"fg": "accent"}},
    "boxed":     {"dir": "column", "first": 1, "align": "center",
                  "box": {"bg": "bg", "pad": [0.35, 0.8], "radius": 0.25, "accent": "top", "accent_w": 0.1},
                  "l1": {"fg": "text"}, "l2": {"fg": "accent"}},
    "split":     {"dir": "column", "first": 1, "align": "flex-start",
                  "l1": {"bg": "accent", "fg": "text2", "pad": [0.2, 0.5]},
                  "l2": {"bg": "bg", "fg": "text", "pad": [0.25, 0.7]}},
    "light":     {"dir": "column", "first": 1, "align": "flex-start",
                  "l1": {"bg": "text", "fg": "bg", "pad": [0.22, 0.5], "accent": "left", "accent_w": 0.16},
                  "l2": {"bg": "bg", "fg": "text", "pad": [0.25, 0.7]}},
    "tag":       {"dir": "row", "first": 2, "align": "center", "gap": 0.3,
                  "l1": {"fg": "text", "shadow": True},
                  "l2": {"bg": "accent", "fg": "text2", "pad": [0.15, 0.45], "radius": 0.3}},
    "underline": {"dir": "column", "first": 2, "align": "flex-start",
                  "box": {"pad": [0, 0], "accent": "bottom", "accent_w": 0.08},
                  "l1": {"fg": "text", "shadow": True, "pad": [0.02, 0]}, "l2": {"fg": "accent", "shadow": True}},
    "side":      {"dir": "column", "first": 1, "align": "flex-end",
                  "box": {"bg": "bg", "pad": [0.25, 0.5], "accent": "right", "accent_w": 0.2},
                  "l1": {"fg": "text"}, "l2": {"fg": "accent"}},
    "rounded":   {"dir": "column", "first": 1, "align": "flex-start", "gap": 0.15,
                  "box": {"bg": "bg", "pad": [0.3, 0.6], "radius": 0.3},
                  "l1": {"fg": "text"}, "l2": {"bg": "accent", "fg": "text2", "pad": [0.1, 0.4], "radius": 0.3}},
    # Franja de arriba con los cinco colores del logo de TopoPro Suite ("accent_colors" reemplaza al destacado).
    "suite":     {"dir": "column", "first": 1, "align": "flex-start",
                  "box": {"bg": "bg", "pad": [0.3, 0.6], "radius": 0.2, "accent": "top", "accent_w": 0.1,
                          "accent_colors": ["#fc3a36", "#f9ad01", "#01e3b5", "#7c20fb", "#77d720"]},
                  "l1": {"fg": "text"}, "l2": {"fg": "accent"}},
}
FREE_COLOR_KEYS = ("bg", "accent", "text", "text2")
MAX_FREE_ITEMS = 80
MAX_FREE_SCHEDULE = 60
DEFAULT_FREE_ITEM = {
    "id": "",
    "name": "",                        # cómo aparece en la lista (vacío = el renglón 1)
    "line1": "",
    "line2": "",
    "preset": "classic",
    "font": "Segoe UI",
    "size1": 54,
    "size2": 28,
    "bg": "#101419",
    "accent": "#f3b400",
    "text": "#ffffff",
    "text2": "#101419",
    "opacity": 92,
    "x": 80,
    "y": 780,
    "uppercase": False,
    "animation": "slide",
    "duration": 8,                     # segundos en pantalla; 0 = queda hasta sacarlo
}
DEFAULT_FREE = {
    "schedule_enabled": False,
    "items": [
        dict(DEFAULT_FREE_ITEM, id="ejemplo1", name="Zócalo invitado", line1="Nombre Apellido", line2="Cargo o función"),
        dict(DEFAULT_FREE_ITEM, id="ejemplo2", name="Redes", line1="@tucanal", line2="Seguinos en redes", preset="tag"),
    ],
    # Cada entrada: qué título, a cuántos segundos del comienzo del bloque, cuánto dura
    # (0 = lo del título) y, opcional, sólo si el programa al aire contiene ese texto.
    "schedule": [],
}
# Publicidad en L: la pone el motor de TopoPro (LBarIn/LBarOut por su API); Titles decide cuándo.
LBAR_POSITIONS = ("br", "bl", "tr", "tl")   # dónde va la L; el programa se achica a la esquina opuesta
LBAR_MODES = ("block", "clock")             # block: a mm:ss del bloque al aire | clock: a una hora del día
LBAR_FILE_EXT = LOGO_IMAGE_EXT | LOGO_VIDEO_EXT | {".mov", ".mkv", ".avi", ".mxf", ".mpg", ".ts", ".tga", ".tif", ".tiff"}
MAX_LBAR_ITEMS = 80
MAX_LBAR_SCHEDULE = 120
DEFAULT_LBAR_ITEM = {
    "id": "",
    "name": "",          # cómo aparece en la lista (vacío = el nombre del archivo)
    "source": "",        # imagen o video de la publicidad, con la ruta que abre el motor
    "position": "br",
    "size": 75,          # tamaño del programa en % mientras está la L (40-95)
    "ms": 800,           # animación de entrada y de salida
    "duration": 15,      # segundos al aire
}
DEFAULT_LBAR = {
    "schedule_enabled": False,
    "items": [],
    # Cada entrada: qué publicidad y cuándo. mode "block": a "at" segundos del comienzo del bloque al
    # aire, y sólo si el programa contiene "match". mode "clock": a la hora "at" (segundos desde
    # medianoche) los días "days" (0 = lunes; vacío = todos). duration 0 = la de la publicidad.
    "schedule": [],
}
# Publicidad con video: un cuadro propio de la página (no pisa el ticker ni los títulos libres) con un clip
# o una imagen y, si se quiere, dos renglones con los mismos estilos de los títulos libres. Titles decide
# cuándo sale (a mano, programada o en rotación); la página la hace entrar, pasar el clip y salir.
ADS_DIR = TITLES_DIR / "ads"
AD_MEDIA_EXT = LOGO_VIDEO_EXT | LOGO_IMAGE_EXT   # lo que puede quedar guardado en ads/
# Lo que se puede elegir. Todo video se pasa a WebM (VP9 + Opus) al importarlo: el navegador del
# motor de TopoPro (QtWebEngine) no trae H.264/AAC y un MP4 común no se ve; WebM sale en todos lados.
AD_SOURCE_EXT = AD_MEDIA_EXT | {".mov", ".mkv", ".avi", ".mxf", ".mpg", ".mpeg", ".ts", ".wmv", ".flv"}
AD_LAYOUTS = ("lower_left", "lower_right", "box", "video")   # zócalo con el video a la izquierda o a la derecha,
                                                            # cuadro (video arriba, texto abajo) o sólo el video
AD_ORDERS = ("sequence", "random")
AD_IMAGE_SECONDS = 10      # una imagen con duración 0 queda esto
MAX_AD_ITEMS = 80
MAX_AD_SCHEDULE = 120
DEFAULT_AD_ITEM = dict(DEFAULT_FREE_ITEM, **{
    "media": "",         # archivo dentro de ads/ (lo copia Titles; la página sólo lee de ahí)
    "media_name": "",    # nombre original, para mostrar
    "kind": "",          # video | image
    "layout": "lower_left",
    "line1": "", "line2": "",
    "size1": 46, "size2": 28,
    "x": 80, "y": 700,
    "width": 480,        # ancho del video en px sobre el lienzo de 1920x1080; el alto sale de la proporción
    "audio": False,      # con el sonido del clip (sale por el input Web Browser de vMix)
    "volume": 100,
    "duration": 0,       # segundos en pantalla; 0 = una pasada del video (una imagen: AD_IMAGE_SECONDS)
    "repeat": False,     # vuelve a salir sola: queda "gap" segundos sin aparecer y entra otra vez
    "gap": 60,
    "times": 0,          # cuántas veces sale en total con repetir; 0 = hasta sacarla
    "rotate": True,      # entra en la rotación automática
})
DEFAULT_ADS = {
    "schedule_enabled": False,
    "items": [],
    # Como la publicidad en L: mode "block" a "at" segundos del comienzo del bloque (si el programa contiene
    # "match"), mode "clock" a la hora "at" los días "days". duration 0 = la del anuncio.
    "schedule": [],
    # Rotación: cada "every" minutos sale el siguiente anuncio tildado, en orden o al azar.
    "rotation": {"enabled": False, "every": 10, "order": "sequence"},
}
# Zoom: la página dibuja un fondo propio (imagen o video del operador), un recuadro con contenido
# (imagen, secuencia que se pasa con flechas, video o texto/versículo) y deja un hueco transparente;
# Titles achica el input al aire con SetZoom/SetPanX/SetPanY (vMix, TopoPro Engine y el puente OBS)
# hasta ese hueco. La página tapa lo que sobra, así el hueco puede tener cualquier forma.
ZOOM_DIR = TITLES_DIR / "zoom"
ZOOM_DATA_FILE = TITLES_DIR / "zoom_data.js"
ZOOM_KINDS = ("image", "sequence", "video", "text", "input")   # input: un input del mezclador en vivo
# Empalme: al terminar un capítulo, Playout cambia N s antes; el que termina queda en el recuadro de la
# cámara y lo que sigue en el de contenido (los dos en overlays arriba de la página), cruzando el sonido.
HANDOFF_FILE = TITLES_DIR / "zoom_empalme.json"   # lo lee Playout: si Titles no lo renueva, no hay empalme
HANDOFF_ITEM = "__empalme__"
# La L en vMix (que no tiene LBarIn): la página la dibuja con la capa del zoom (la publicidad de fondo
# y un hueco) y Titles achica el programa hasta el hueco. Los archivos van a lbar/ para que la página los lea.
LBAR_ITEM = "__lbar__"
LBAR_DIR = TITLES_DIR / "lbar"
HANDOFF_LEAD = 1.5        # segundos antes del cambio de Playout en que se arman los recuadros
ZOOM_FITS = ("fill", "fit")          # fill: el programa llena el hueco (se recorta) | fit: entra entero
ZOOM_IMAGE_EXT = LOGO_IMAGE_EXT
ZOOM_SOURCE_EXT = ZOOM_IMAGE_EXT | AD_SOURCE_EXT
MAX_ZOOM_ITEMS = 80
MAX_ZOOM_SCHEDULE = 120
MAX_ZOOM_FILES = 300
DEFAULT_ZOOM_ITEM = {
    "id": "",
    "name": "",
    "kind": "image",
    "files": [],          # dentro de zoom/ (los copia Titles); una secuencia tiene varios, en orden
    "source_name": "",    # nombre original, para mostrar
    "ref": "",            # texto/versículo: la cita (Génesis 1:1 (RVR))
    "text": "",
    "audio": True,        # video: con su sonido
    "loop": True,         # video: vuelve a empezar
    "input": "",          # input: nombre del input del mezclador (otra cámara, la PC de las diapositivas…)
    "duration": 60,       # segundos al aire cuando sale por la programación (fila con duración 0)
}
DEFAULT_ZOOM = {
    "background": "", "background_kind": "", "background_name": "",
    # Recuadros sobre el lienzo de 1920x1080, como en el diseño de iglesia: contenido a la izquierda,
    # cámara a la derecha.
    "content": {"x": 70, "y": 145, "w": 1060, "h": 600},
    "program": {"x": 1170, "y": 145, "w": 680, "h": 600},
    "fit": "fill",
    "ms": 700,            # animación de entrada y salida
    "radius": 6,          # esquinas de los recuadros
    "hide_graphics": True,   # con el zoom no se ven el ticker, el logo ni el clima de Titles
    "font": "Segoe UI",
    "text_size": 58,
    "text_fg": "#ffffff",
    "ref_fg": "#ffffff",
    "box_bg": "#000000",
    "box_opacity": 0,     # fondo del recuadro de contenido (0 = se ve el fondo propio)
    "handoff": False,     # empalme al terminar un capítulo
    "handoff_seconds": 30,
    # Overlays donde van los inputs del zoom (contenido "input" y empalme): por encima del de Titles.
    "content_overlay": 6,
    "camera_overlay": 7,
    # Automático: los dos overlays justo arriba del de Titles (vMix dibuja arriba el de número más alto).
    # Si quedaran debajo, el fondo de la página los taparía y sólo se vería el fondo.
    "overlays_auto": True,
    "schedule_enabled": False,
    "items": [],
    "schedule": [],
}
# Placa de pronóstico: el día ("JUEVES") y una tarjeta por ciudad elegida con su máxima, mínima, estado,
# humedad y viento (y una foto, si se le pone), sobre un fondo propio (imagen o video, con o sin sonido).
# De a 6 tarjetas: si hay más ciudades, pasa a las siguientes con una transición. Titles decide cuándo sale
# (a mano: unos segundos o hasta sacarla; programada: en el bloque, a una hora o de una hora a otra).
WXBOARD_DIR = TITLES_DIR / "pronostico"   # fondo y fotos de las ciudades (los copia Titles; la página lee de ahí)
WXBOARD_CACHE_FILE = TITLES_DIR / "pronostico_cache.json"
WXBOARD_STATE_FILE = TITLES_DIR / "pronostico_state.js"   # al aire o no: la página lo lee seguido
WXBOARD_MODES = ("block", "clock", "range")   # range: desde la hora "at" hasta la hora "until" (puede pasar la medianoche)
WXBOARD_SHOW = ("seconds", "permanent")       # "Al aire" a mano: unos segundos o hasta Sacar
WXBOARD_PHOTO_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".avif"}
MAX_WXBOARD_CITIES = 36
MAX_WXBOARD_SCHEDULE = 60
WXBOARD_PER_PAGE = 6
WXBOARD_DAYS = 7          # Open-Meteo da el pronóstico de hoy y los 6 días siguientes
# Franja de color de cada tarjeta, en orden (la séptima vuelve a la primera)
WXBOARD_STRIPES = ["#1a8fd8", "#3fb34f", "#8e44ad", "#f39c12", "#d81f26", "#16a085"]
DEFAULT_WXBOARD_CITY = {"id": "", "city": "", "lat": None, "lon": None, "photo": "", "photo_name": ""}
DEFAULT_WXBOARD = {
    "enabled": False,
    "ticker": False,         # el pronóstico de las ciudades también corre en el ticker
    "ticker_label": "",      # vacío = "PRONÓSTICO"
    "cities": [],
    "day": 0,                # 0 = hoy, 1 = mañana… (hasta 6)
    "title": "",             # vacío = el nombre del día ("JUEVES")
    "refresh_minutes": 30,   # cada cuánto se vuelve a leer el pronóstico
    "show_mode": "seconds",
    "seconds": 20,
    "page_seconds": 10,      # con más de 6 ciudades: cuánto queda cada página
    "ms": 700,               # fundido de entrada y salida
    "show_condition": True,
    "show_humidity": True,
    "show_wind": True,
    "font": "Segoe UI",
    "title_size": 72,
    "card_bg": "#ffffff",
    "card_text": "#14202c",
    "title_bg": "#123a73",
    "title_text": "#ffffff",
    "max_color": "#d81f26",
    "min_color": "#1f5fbf",
    "card_opacity": 96,
    "box": {"x": 120, "y": 60, "w": 1680, "h": 960},   # dónde va la placa en el lienzo de 1920x1080
    "background": "", "background_kind": "", "background_name": "",   # imagen o video de fondo
    "audio": False,          # con el sonido del video de fondo
    "volume": 100,
    "hide_graphics": True,   # con la placa no se ven el ticker, el logo ni el clima de Titles
    "schedule_enabled": False,
    # Cada fila: mode "block" a "at" segundos del comienzo del bloque (si el programa contiene "match"),
    # "clock" a la hora "at" los días "days", ambas por "duration" segundos (0 = los de "seconds");
    # "range" desde la hora "at" hasta la hora "until" los días "days".
    "schedule": [],
}
WEEKDAYS = (("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"),
            ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
            ("Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo"))
WXBOARD_LABELS = {"max": ("Máxima", "High", "Máxima"), "min": ("Mínima", "Low", "Mínima"),
                  "humidity": ("Humedad", "Humidity", "Umidade"), "wind": ("Viento", "Wind", "Vento")}
WXBOARD_TICKER_LABEL = ("PRONÓSTICO", "FORECAST", "PREVISÃO")   # rótulo del pronóstico en el ticker
# Bolsa: cotizaciones (índices, acciones, divisas, cripto y materias primas de Yahoo Finance; los dólares de
# Argentina de DolarAPI) en una placa como la del pronóstico (de a 6, con su fondo, con o sin sonido, a mano o
# programada) y/o en el ticker. Las dos son gratis y sin clave.
MARKETS_DIR = TITLES_DIR / "bolsa"
MARKETS_CACHE_FILE = TITLES_DIR / "bolsa_cache.json"
MARKETS_STATE_FILE = TITLES_DIR / "bolsa_state.js"
MAX_MARKET_ITEMS = 36
MARKET_BATCH = 20          # símbolos por consulta a Yahoo
DOLLAR_PREFIX = "DOLAR:"   # "DOLAR:blue": la cotización "blue" de DolarAPI (compra y venta)
MARKET_GROUPS = ("indices", "dolar_ar", "fx", "crypto", "commodities", "stocks")
# (símbolo, nombre en pantalla (uno, o es/en/pt), grupo): lo que se elige de la lista; también se puede
# escribir cualquier símbolo de Yahoo Finance.
MARKET_CATALOG = [
    ("^MERV", "MERVAL", "indices"), ("^GSPC", "S&P 500", "indices"), ("^DJI", "Dow Jones", "indices"),
    ("^IXIC", "Nasdaq", "indices"), ("^BVSP", "Bovespa", "indices"), ("^MXX", "IPC México", "indices"),
    ("^IPSA", "S&P IPSA", "indices"), ("^FTSE", "FTSE 100", "indices"), ("^GDAXI", "DAX", "indices"),
    ("^IBEX", "IBEX 35", "indices"), ("^N225", "Nikkei 225", "indices"), ("^STOXX50E", "Euro Stoxx 50", "indices"),
    ("DOLAR:oficial", ("Dólar oficial", "Official dollar", "Dólar oficial"), "dolar_ar"),
    ("DOLAR:blue", ("Dólar blue", "Blue dollar", "Dólar blue"), "dolar_ar"),
    ("DOLAR:bolsa", ("Dólar MEP", "MEP dollar", "Dólar MEP"), "dolar_ar"),
    ("DOLAR:contadoconliqui", ("Dólar CCL", "CCL dollar", "Dólar CCL"), "dolar_ar"),
    ("DOLAR:mayorista", ("Dólar mayorista", "Wholesale dollar", "Dólar atacado"), "dolar_ar"),
    ("DOLAR:cripto", ("Dólar cripto", "Crypto dollar", "Dólar cripto"), "dolar_ar"),
    ("DOLAR:tarjeta", ("Dólar tarjeta", "Card dollar", "Dólar cartão"), "dolar_ar"),
    ("EURUSD=X", "EUR / USD", "fx"), ("USDBRL=X", "USD / BRL", "fx"), ("USDMXN=X", "USD / MXN", "fx"),
    ("USDCLP=X", "USD / CLP", "fx"), ("USDCOP=X", "USD / COP", "fx"), ("USDPEN=X", "USD / PEN", "fx"),
    ("USDUYU=X", "USD / UYU", "fx"), ("USDARS=X", "USD / ARS", "fx"), ("GBPUSD=X", "GBP / USD", "fx"),
    ("USDJPY=X", "USD / JPY", "fx"),
    ("BTC-USD", "Bitcoin", "crypto"), ("ETH-USD", "Ethereum", "crypto"), ("USDT-USD", "Tether", "crypto"),
    ("SOL-USD", "Solana", "crypto"),
    ("GC=F", ("Oro", "Gold", "Ouro"), "commodities"), ("SI=F", ("Plata", "Silver", "Prata"), "commodities"),
    ("CL=F", ("Petróleo WTI", "WTI crude", "Petróleo WTI"), "commodities"),
    ("BZ=F", ("Petróleo Brent", "Brent crude", "Petróleo Brent"), "commodities"),
    ("ZS=F", ("Soja", "Soybeans", "Soja"), "commodities"), ("ZC=F", ("Maíz", "Corn", "Milho"), "commodities"),
    ("ZW=F", ("Trigo", "Wheat", "Trigo"), "commodities"), ("HG=F", ("Cobre", "Copper", "Cobre"), "commodities"),
    ("AAPL", "Apple", "stocks"), ("MSFT", "Microsoft", "stocks"), ("NVDA", "Nvidia", "stocks"), ("AMZN", "Amazon", "stocks"),
    ("GOOGL", "Alphabet", "stocks"), ("TSLA", "Tesla", "stocks"), ("META", "Meta", "stocks"), ("MELI", "Mercado Libre", "stocks"),
    ("YPF", "YPF", "stocks"), ("GGAL", "Galicia", "stocks"), ("PAM", "Pampa Energía", "stocks"), ("PBR", "Petrobras", "stocks"),
    ("VALE", "Vale", "stocks"), ("ITUB", "Itaú", "stocks"), ("AMX", "América Móvil", "stocks"),
]
MARKET_LABELS = {"title": ("MERCADOS", "MARKETS", "MERCADOS"), "buy": ("Compra", "Buy", "Compra"),
                 "sell": ("Venta", "Sell", "Venda"),
                 "indices": ("Índice", "Index", "Índice"), "dolar_ar": ("Dólar", "Dollar", "Dólar"), "fx": ("Divisa", "Currency", "Moeda"),
                 "crypto": ("Cripto", "Crypto", "Cripto"), "commodities": ("Materia prima", "Commodity", "Commodity"),
                 "stocks": ("Acción", "Stock", "Ação")}
DEFAULT_MARKET_ITEM = {"id": "", "symbol": "", "name": ""}
DEFAULT_MARKETS = {
    "enabled": False,        # la placa de cotizaciones
    "ticker": False,         # las cotizaciones también corren en el ticker
    "ticker_label": "",      # vacío = "MERCADOS"
    "items": [],
    "title": "",             # vacío = "MERCADOS"
    "refresh_minutes": 10,
    "show_mode": "seconds",
    "seconds": 20,
    "page_seconds": 10,
    "ms": 700,
    "show_detail": True,     # la línea chica: compra y venta del dólar, o qué es (índice, acción…)
    "font": "Segoe UI",
    "title_size": 72,
    "card_bg": "#ffffff",
    "card_text": "#14202c",
    "title_bg": "#0b2545",
    "title_text": "#ffffff",
    "up_color": "#14a44d",
    "down_color": "#d81f26",
    "card_opacity": 96,
    "box": {"x": 120, "y": 60, "w": 1680, "h": 960},
    "background": "", "background_kind": "", "background_name": "",
    "audio": False,
    "volume": 100,
    "hide_graphics": True,
    "schedule_enabled": False,
    "schedule": [],
}
MAX_FILE_HEADLINES = 200

# Códigos WMO que devuelve Open-Meteo -> (grupo, icono de día, icono de noche)
WEATHER_GROUPS = {
    0: ("clear", "sun", "moon"), 1: ("mostly_clear", "sun", "moon"), 2: ("partly", "partly", "partly_night"), 3: ("overcast", "cloud", "cloud"),
    45: ("fog", "fog", "fog"), 48: ("fog", "fog", "fog"),
    51: ("drizzle", "rain", "rain"), 53: ("drizzle", "rain", "rain"), 55: ("drizzle", "rain", "rain"), 56: ("drizzle", "rain", "rain"), 57: ("drizzle", "rain", "rain"),
    61: ("rain", "rain", "rain"), 63: ("rain", "rain", "rain"), 65: ("rain", "rain", "rain"), 66: ("rain", "rain", "rain"), 67: ("rain", "rain", "rain"),
    71: ("snow", "snow", "snow"), 73: ("snow", "snow", "snow"), 75: ("snow", "snow", "snow"), 77: ("snow", "snow", "snow"),
    80: ("showers", "rain", "rain"), 81: ("showers", "rain", "rain"), 82: ("showers", "rain", "rain"),
    85: ("snow", "snow", "snow"), 86: ("snow", "snow", "snow"),
    95: ("storm", "storm", "storm"), 96: ("storm", "storm", "storm"), 99: ("storm", "storm", "storm"),
}
WEATHER_TEXT = {
    "clear": ("Despejado", "Clear", "Céu limpo"), "mostly_clear": ("Mayormente despejado", "Mostly clear", "Predomínio de sol"),
    "partly": ("Parcialmente nublado", "Partly cloudy", "Parcialmente nublado"), "overcast": ("Nublado", "Overcast", "Nublado"),
    "fog": ("Niebla", "Fog", "Nevoeiro"), "drizzle": ("Llovizna", "Drizzle", "Garoa"), "rain": ("Lluvia", "Rain", "Chuva"),
    "showers": ("Chaparrones", "Showers", "Pancadas de chuva"), "snow": ("Nieve", "Snow", "Neve"), "storm": ("Tormenta", "Thunderstorm", "Tempestade"),
}

DEFAULT_FEEDS = [
    {"name": "BBC Mundo", "lang": "es", "url": "https://feeds.bbci.co.uk/mundo/rss.xml", "enabled": True},
    {"name": "DW Español", "lang": "es", "url": "https://rss.dw.com/rdf/rss-sp-all", "enabled": True},
    {"name": "France 24 Español", "lang": "es", "url": "https://www.france24.com/es/rss", "enabled": True},
    {"name": "El País Internacional", "lang": "es", "url": "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/section/internacional/portada", "enabled": False},
    {"name": "BBC World", "lang": "en", "url": "https://feeds.bbci.co.uk/news/world/rss.xml", "enabled": True},
    {"name": "Al Jazeera", "lang": "en", "url": "https://www.aljazeera.com/xml/rss/all.xml", "enabled": True},
    {"name": "The Guardian World", "lang": "en", "url": "https://www.theguardian.com/world/rss", "enabled": False},
    {"name": "NPR World", "lang": "en", "url": "https://feeds.npr.org/1004/rss.xml", "enabled": False},
    {"name": "BBC News Brasil", "lang": "pt", "url": "https://feeds.bbci.co.uk/portuguese/rss.xml", "enabled": True},
    {"name": "G1 Mundo", "lang": "pt", "url": "https://g1.globo.com/rss/g1/mundo/", "enabled": True},
    {"name": "RFI Brasil", "lang": "pt", "url": "https://www.rfi.fr/br/rss", "enabled": True},
    {"name": "RTP Mundo", "lang": "pt", "url": "https://www.rtp.pt/noticias/rss/mundo", "enabled": False},
    {"name": "DW Brasil", "lang": "pt", "url": "https://rss.dw.com/rdf/rss-br-top", "enabled": False},
]

DEFAULT_STYLE = {
    "label": "MUNDO",
    "label_bg": "#d81f26",
    "label_fg": "#ffffff",
    "bar_bg": "#101419",
    "bar_opacity": 92,       # 0-100
    "text_fg": "#ffffff",
    "source_fg": "#f3b400",
    "font": "Segoe UI",
    "font_size": 34,         # px sobre un lienzo de 1920x1080
    "bar_height": 64,
    "margin_bottom": 0,
    "speed": 120,            # px por segundo
    "separator": "•",
    "show_source": True,
    "show_clock": True,
    "clock_position": "bar",  # bar: dentro de la barra | free: suelto, sale aunque no haya barra
    "clock_x": 1640,
    "clock_y": 170,
    "clock_size": 54,
    "clock_opacity": 92,
    "clock_rotate": False,        # el reloj va pasando por la hora de las otras ciudades (las de la pestaña Clima)
    "clock_rotate_seconds": 6,
    "clock_zones": [],            # horas de otros lugares para el reloj, sin clima: [{"label", "tz"}]
    "uppercase": False,
    # Diseño propio del cliente: una imagen o un video (PNG, o MOV/WebM con transparencia) que reemplaza el color
    # de la barra. "bar": se estira a la barra. "frame": es la pantalla entera (1920x1080, el zócalo armado en
    # Photoshop o After Effects) y el texto corre en el rectángulo "text_box".
    "skin": "", "skin_kind": "", "skin_name": "",
    "skin_mode": "bar",
    "text_box": {"x": 0, "y": 1016, "w": 1920, "h": 64},
}
CLOCK_POSITIONS = ("bar", "free")
SKIN_MODES = ("bar", "frame")
SKIN_DIR = TITLES_DIR / "ticker_skin"

MAX_VERSES = 150
MAX_VERSE_LISTS = 30
MAX_VERSE_SCHEDULE = 60
VERSE_MODES = ("range", "block")   # range: de la hora "at" a la hora "until" | block: mientras está al aire un programa
DEFAULT_VERSE = {
    "enabled": False,
    "source": "builtin",     # builtin: la lista incluida | el id de una de las listas propias
    "lang": "es",            # idioma de la lista incluida
    # Listas propias separadas (versículos, efemérides, datos curiosos…): [{"id", "name", "text"}].
    # text: una por línea, "Juan 3:16 | Porque de tal manera..."
    "lists": [],
    # Programación: [{"item" (builtin o id de lista), "mode", "at", "until", "days", "match"}]. Mientras una fila
    # está en su horario sale esa lista aunque "Mostrar versículos" esté apagado; fuera de horario, lo de siempre.
    "schedule_enabled": False,
    "schedule": [],
    "interval": 25,          # duración: segundos que queda cada versículo en pantalla
    "pause": 0,              # segundos sin nada entre uno y el siguiente (0 = seguidos)
    "shuffle": False,
    "show_ref": True,
    "animated": True,        # fundido al cambiar de versículo
    "x": 80,
    "y": 80,
    "width": 760,
    "size": 34,
    "opacity": 92,
}

DEFAULT_CONFIG = {
    "vmix_url": "",
    "lista": 1,              # lista del Playout por la que salen los gráficos (1-4)
    "input_name": DEFAULT_INPUT_NAME,
    "overlay": 4,
    "auto_add_input": True,
    "keep_on_air": True,     # si Playout apaga el overlay (cambio de programa, tanda), Titles lo repone
    "on_air": False,         # el operador lo puso al aire (Mostrar) y todavía no lo ocultó
    "refresh_minutes": 10,
    "max_per_feed": 6,
    "max_total": 40,
    "custom_messages": [],
    "feeds": DEFAULT_FEEDS,
    "style": DEFAULT_STYLE,
    "logo": DEFAULT_LOGO,
    "weather": DEFAULT_WEATHER,
    "title": DEFAULT_TITLE,
    "verse": DEFAULT_VERSE,
    "free": DEFAULT_FREE,
    "lbar": DEFAULT_LBAR,
    "ads": DEFAULT_ADS,
    "zoom": DEFAULT_ZOOM,
    "wxboard": DEFAULT_WXBOARD,
    "markets": DEFAULT_MARKETS,
}


def use_folder(folder: Path, input_name: str, ports: range, overlay: int | None = None) -> None:
    """Otro programa (TopoPro Sports) usa este motor con sus propias cosas: su carpeta (configuración,
    logo, publicidad, zoom, página), su input de vMix y sus puertos. Así no toca nada de Titles y los dos
    pueden estar abiertos a la vez. Se llama una sola vez, antes de cargar la configuración."""
    global TITLES_DIR, CONFIG_FILE, CACHE_FILE, WEATHER_CACHE_FILE, VMIX_PAGE_FILE, PAGE_FILE, DATA_FILE, LOGO_DIR
    global WEATHER_CITIES_CACHE_FILE, ADS_DIR, ZOOM_DIR, ZOOM_DATA_FILE, HANDOFF_FILE, LBAR_DIR, WXBOARD_DIR
    global WXBOARD_CACHE_FILE, WXBOARD_STATE_FILE, MARKETS_DIR, MARKETS_CACHE_FILE, MARKETS_STATE_FILE, SKIN_DIR
    global SERVE_PORTS, DEFAULT_INPUT_NAME
    TITLES_DIR = Path(folder)
    CONFIG_FILE = TITLES_DIR / "titles_config.json"
    CACHE_FILE = TITLES_DIR / "headlines_cache.json"
    WEATHER_CACHE_FILE = TITLES_DIR / "weather_cache.json"
    VMIX_PAGE_FILE = TITLES_DIR / "vmix_page_version.txt"
    PAGE_FILE = TITLES_DIR / "ticker.html"
    DATA_FILE = TITLES_DIR / "ticker_data.js"
    LOGO_DIR = TITLES_DIR / "logo"
    WEATHER_CITIES_CACHE_FILE = TITLES_DIR / "weather_cities_cache.json"
    ADS_DIR = TITLES_DIR / "ads"
    ZOOM_DIR = TITLES_DIR / "zoom"
    ZOOM_DATA_FILE = TITLES_DIR / "zoom_data.js"
    HANDOFF_FILE = TITLES_DIR / "zoom_empalme.json"
    LBAR_DIR = TITLES_DIR / "lbar"
    WXBOARD_DIR = TITLES_DIR / "pronostico"
    WXBOARD_CACHE_FILE = TITLES_DIR / "pronostico_cache.json"
    WXBOARD_STATE_FILE = TITLES_DIR / "pronostico_state.js"
    MARKETS_DIR = TITLES_DIR / "bolsa"
    MARKETS_CACHE_FILE = TITLES_DIR / "bolsa_cache.json"
    MARKETS_STATE_FILE = TITLES_DIR / "bolsa_state.js"
    SKIN_DIR = TITLES_DIR / "ticker_skin"
    SERVE_PORTS = ports
    DEFAULT_INPUT_NAME = input_name
    DEFAULT_CONFIG["input_name"] = input_name
    if overlay is not None:
        DEFAULT_CONFIG["overlay"] = overlay
    if not CONFIG_FILE.is_file():
        # Arranca vacío: sin noticias, sin reloj ni clima (eso es de Titles). Sólo logo, L, publicidad y zoom.
        config = deepcopy(DEFAULT_CONFIG)
        config["feeds"] = [dict(feed, enabled=False) for feed in config["feeds"]]
        config["style"] = dict(config["style"], show_clock=False)
        save_config(config)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=path.parent)
    try:
        # mkstemp crea el archivo sólo para su dueño (0600). En Linux el Engine corre con otro usuario y tiene
        # que poder leer estas páginas: mismos permisos que un archivo común.
        if os.name != "nt":
            os.chmod(temp_name, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        # vMix puede tener el archivo abierto justo en este instante.
        for attempt in range(5):
            try:
                os.replace(temp_name, path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.15)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def _color(value: Any, default: str) -> str:
    value = str(value or "").strip()
    return value.lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", value) else default


def normalize_config(raw: Any) -> dict[str, Any]:
    """Config siempre completa y con valores válidos, venga lo que venga del disco."""
    raw = raw if isinstance(raw, dict) else {}
    config = deepcopy(DEFAULT_CONFIG)
    config["vmix_url"] = str(raw.get("vmix_url") or "").strip()
    config["lista"] = _int(raw.get("lista"), 1, 1, 4)
    config["input_name"] = str(raw.get("input_name") or DEFAULT_INPUT_NAME).strip() or DEFAULT_INPUT_NAME
    config["overlay"] = _int(raw.get("overlay"), 4, 1, 8)
    config["auto_add_input"] = bool(raw.get("auto_add_input", True))
    config["keep_on_air"] = bool(raw.get("keep_on_air", True))
    config["on_air"] = bool(raw.get("on_air", False))
    config["refresh_minutes"] = _int(raw.get("refresh_minutes"), 10, 2, 240)
    config["max_per_feed"] = _int(raw.get("max_per_feed"), 6, 1, 30)
    config["max_total"] = _int(raw.get("max_total"), 40, 1, 200)
    messages = raw.get("custom_messages")
    if isinstance(messages, list):
        config["custom_messages"] = [clean_headline(m) for m in messages if clean_headline(m)]
    feeds = raw.get("feeds")
    if isinstance(feeds, list):
        config["feeds"] = []
        for feed in feeds:
            if not isinstance(feed, dict):
                continue
            url = str(feed.get("url") or "").strip()
            local = feed_file(url)
            if not local and not url.lower().startswith(("http://", "https://")):
                continue
            lang = str(feed.get("lang") or "es").lower()
            config["feeds"].append({
                "name": str(feed.get("name") or (local.name if local else urllib.parse.urlparse(url).netloc)).strip(),
                "lang": lang if lang in LANGUAGES else "es",
                "url": url,
                "enabled": bool(feed.get("enabled", True)),
            })
    style_raw = raw.get("style") if isinstance(raw.get("style"), dict) else {}
    style = config["style"]
    style["label"] = str(style_raw.get("label", style["label"]))[:40]
    for key in ("label_bg", "label_fg", "bar_bg", "text_fg", "source_fg"):
        style[key] = _color(style_raw.get(key), style[key])
    style["bar_opacity"] = _int(style_raw.get("bar_opacity"), 92, 0, 100)
    style["font"] = re.sub(r"[^\w \-]", "", str(style_raw.get("font") or style["font"]))[:60] or "Segoe UI"
    style["font_size"] = _int(style_raw.get("font_size"), 34, 14, 90)
    style["bar_height"] = _int(style_raw.get("bar_height"), 64, 30, 200)
    style["margin_bottom"] = _int(style_raw.get("margin_bottom"), 0, 0, 400)
    style["speed"] = _int(style_raw.get("speed"), 120, 20, 600)
    style["separator"] = str(style_raw.get("separator", style["separator"]))[:6]
    for key in ("show_source", "show_clock", "uppercase", "clock_rotate"):
        style[key] = bool(style_raw.get(key, style[key]))
    style["clock_rotate_seconds"] = _int(style_raw.get("clock_rotate_seconds"), 6, 2, 600)
    style["clock_zones"] = []
    for zone in style_raw.get("clock_zones") if isinstance(style_raw.get("clock_zones"), list) else []:
        tz = str(zone.get("tz") or "") if isinstance(zone, dict) else ""
        if re.fullmatch(r"[A-Za-z][\w\-+]*(/[\w\-+]+){0,2}", tz):
            style["clock_zones"].append({"label": clean_headline(zone.get("label"))[:60], "tz": tz})
        if len(style["clock_zones"]) >= MAX_WEATHER_CITIES:
            break
    position = str(style_raw.get("clock_position") or "")
    style["clock_position"] = position if position in CLOCK_POSITIONS else "bar"
    style["clock_x"] = _int(style_raw.get("clock_x"), 1640, 0, 1900)
    style["clock_y"] = _int(style_raw.get("clock_y"), 170, 0, 1060)
    style["clock_size"] = _int(style_raw.get("clock_size"), 54, 14, 300)
    style["clock_opacity"] = _int(style_raw.get("clock_opacity"), 92, 0, 100)
    style["skin"] = _wxboard_file(style_raw.get("skin"), WXBOARD_PHOTO_EXT | {".webm"})
    kind = str(style_raw.get("skin_kind") or "")
    style["skin_kind"] = kind if style["skin"] and kind in ("image", "video") else ""
    style["skin_name"] = _free_text(style_raw.get("skin_name"), 120) if style["skin"] else ""
    mode = str(style_raw.get("skin_mode") or "")
    style["skin_mode"] = mode if mode in SKIN_MODES else "bar"
    style["text_box"] = _rect(style_raw.get("text_box"), DEFAULT_STYLE["text_box"])
    config["logo"] = normalize_logo(raw.get("logo"))
    config["weather"] = normalize_weather(raw.get("weather"))
    config["title"] = normalize_title(raw.get("title"))
    config["verse"] = normalize_verse(raw.get("verse"))
    config["free"] = normalize_free(raw.get("free"))
    config["lbar"] = normalize_lbar(raw.get("lbar"))
    config["ads"] = normalize_ads(raw.get("ads"))
    config["zoom"] = normalize_zoom(raw.get("zoom"))
    config["wxboard"] = normalize_wxboard(raw.get("wxboard"))
    config["markets"] = normalize_markets(raw.get("markets"))
    zoom_overlays(config)
    return config


def zoom_overlays(config: dict[str, Any]) -> bool:
    """Con "automático", el contenido y la cámara del zoom van en los dos overlays justo arriba del de
    Titles. Devuelve False si no entran arriba (Titles en el 7 o el 8): quedan los elegidos a mano."""
    zoom, base = config["zoom"], config["overlay"]
    if zoom["overlays_auto"] and base <= 6:
        zoom["content_overlay"], zoom["camera_overlay"] = base + 1, base + 2
    return min(zoom["content_overlay"], zoom["camera_overlay"]) > base


def _free_text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def normalize_free_item(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    item = deepcopy(DEFAULT_FREE_ITEM)
    item["id"] = re.sub(r"[^\w\-]", "", str(raw.get("id") or ""))[:32] or uuid.uuid4().hex[:10]
    item["name"] = _free_text(raw.get("name"), 60)
    item["line1"] = _free_text(raw.get("line1"), 120)
    item["line2"] = _free_text(raw.get("line2"), 160)
    preset = str(raw.get("preset") or "")
    item["preset"] = preset if preset in FREE_PRESETS else "classic"
    item["font"] = re.sub(r"[^\w \-]", "", str(raw.get("font") or item["font"]))[:60] or "Segoe UI"
    item["size1"] = _int(raw.get("size1"), 54, 14, 200)
    item["size2"] = _int(raw.get("size2"), 28, 10, 140)
    for key in FREE_COLOR_KEYS:
        item[key] = _color(raw.get(key), item[key])
    item["opacity"] = _int(raw.get("opacity"), 92, 0, 100)
    item["x"] = _int(raw.get("x"), 80, 0, 1900)
    item["y"] = _int(raw.get("y"), 780, 0, 1060)
    item["uppercase"] = bool(raw.get("uppercase", False))
    animation = str(raw.get("animation") or "")
    item["animation"] = animation if animation in TITLE_ANIMATIONS else "slide"
    item["duration"] = _int(raw.get("duration"), 8, 0, 3600)
    return item


def parse_offset(value: Any) -> int | None:
    """Segundos desde "90", "1:30" o "1:02:30". None si no se entiende."""
    parts = str(value if value is not None else "").strip().split(":")
    if not 1 <= len(parts) <= 3 or not all(part.strip().isdigit() for part in parts):
        return None
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + int(part)
    return seconds


def format_offset(seconds: int) -> str:
    hours, rest = divmod(int(seconds), 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60:02d}:{rest % 60:02d}"


def normalize_free(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    free = {"schedule_enabled": bool(raw.get("schedule_enabled", False))}
    items = raw.get("items")
    if isinstance(items, list):
        free["items"], seen = [], set()
        for entry in items[:MAX_FREE_ITEMS]:
            item = normalize_free_item(entry)
            if item["id"] in seen:
                item["id"] = uuid.uuid4().hex[:10]
            seen.add(item["id"])
            free["items"].append(item)
    else:
        free["items"] = deepcopy(DEFAULT_FREE["items"])
    ids = {item["id"] for item in free["items"]}
    free["schedule"] = []
    for entry in raw.get("schedule") if isinstance(raw.get("schedule"), list) else []:
        if not isinstance(entry, dict) or str(entry.get("item") or "") not in ids:
            continue
        at = parse_offset(entry.get("at"))
        free["schedule"].append({"item": str(entry["item"]), "at": min(at, 86400) if at is not None else 0,
                                 "duration": _int(entry.get("duration"), 0, 0, 3600),
                                 "match": _free_text(entry.get("match"), 80)})
        if len(free["schedule"]) >= MAX_FREE_SCHEDULE:
            break
    return free


def parse_clock(value: Any) -> int | None:
    """Segundos desde medianoche desde "14", "14:30" o "14:30:15". None si no es una hora válida."""
    parts = str(value if value is not None else "").strip().split(":")
    if not 1 <= len(parts) <= 3 or not all(part.strip().isdigit() for part in parts):
        return None
    hours, minutes, seconds = (int(part) for part in parts + ["0"] * (3 - len(parts)))
    if hours > 23 or minutes > 59 or seconds > 59:
        return None
    return hours * 3600 + minutes * 60 + seconds


def format_clock(seconds: int) -> str:
    seconds = int(seconds) % 86400
    return f"{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def normalize_lbar_item(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    item = deepcopy(DEFAULT_LBAR_ITEM)
    item["id"] = re.sub(r"[^\w\-]", "", str(raw.get("id") or ""))[:32] or uuid.uuid4().hex[:10]
    item["name"] = _free_text(raw.get("name"), 60)
    item["source"] = str(raw.get("source") or "").strip()[:500]
    position = str(raw.get("position") or "")
    item["position"] = position if position in LBAR_POSITIONS else "br"
    item["size"] = _int(raw.get("size"), 75, 40, 95)
    item["ms"] = _int(raw.get("ms"), 800, 0, 5000)
    item["duration"] = _int(raw.get("duration"), 15, 1, 3600)
    return item


def normalize_lbar(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    lbar = {"schedule_enabled": bool(raw.get("schedule_enabled", False)), "items": [], "schedule": []}
    seen: set[str] = set()
    entries = [entry for entry in raw.get("items") if isinstance(entry, dict)] if isinstance(raw.get("items"), list) else []
    for entry in entries[:MAX_LBAR_ITEMS]:
        item = normalize_lbar_item(entry)
        if item["id"] in seen:
            item["id"] = uuid.uuid4().hex[:10]
        seen.add(item["id"])
        lbar["items"].append(item)
    lbar["schedule"] = normalize_schedule(raw.get("schedule"), seen, MAX_LBAR_SCHEDULE)
    return lbar


def normalize_schedule(raw: Any, ids: set[str], limit: int) -> list[dict[str, Any]]:
    """Filas de programación (la de la L, la de la publicidad con video y la del zoom son iguales)."""
    schedule: list[dict[str, Any]] = []
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict) or str(entry.get("item") or "") not in ids:
            continue
        mode = str(entry.get("mode") or "")
        mode = mode if mode in LBAR_MODES else "block"
        days = entry.get("days") if isinstance(entry.get("days"), list) else []
        schedule.append({"item": str(entry["item"]), "mode": mode,
                         "at": _int(entry.get("at"), 0, 0, 86399 if mode == "clock" else 86400),
                         "days": sorted({day for day in days if type(day) is int and 0 <= day <= 6}),
                         "duration": _int(entry.get("duration"), 0, 0, 3600),
                         "match": _free_text(entry.get("match"), 80)})
        if len(schedule) >= limit:
            break
    return schedule


def _rect(raw: Any, default: dict[str, int]) -> dict[str, int]:
    """Recuadro dentro del lienzo de 1920x1080."""
    raw = raw if isinstance(raw, dict) else {}
    x = _int(raw.get("x"), default["x"], 0, 1880)
    y = _int(raw.get("y"), default["y"], 0, 1040)
    # El tamaño por defecto también se recorta: con x o y corridos, no se sale del lienzo.
    return {"x": x, "y": y, "w": _int(raw.get("w"), min(default["w"], 1920 - x), 40, 1920 - x),
            "h": _int(raw.get("h"), min(default["h"], 1080 - y), 40, 1080 - y)}


def _zoom_file(value: Any) -> str:
    """Sólo nombres de archivo dentro de zoom/ (la página no lee nada de afuera)."""
    name = str(value or "")
    return name if re.fullmatch(r"[\w\-]+\.\w{2,5}", name) else ""


def normalize_zoom_item(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    item = deepcopy(DEFAULT_ZOOM_ITEM)
    item["id"] = re.sub(r"[^\w\-]", "", str(raw.get("id") or ""))[:32] or uuid.uuid4().hex[:10]
    item["name"] = _free_text(raw.get("name"), 60)
    kind = str(raw.get("kind") or "")
    item["kind"] = kind if kind in ZOOM_KINDS else "image"
    files = raw.get("files") if isinstance(raw.get("files"), list) else []
    item["files"] = [name for name in (_zoom_file(f) for f in files[:MAX_ZOOM_FILES]) if name]
    if item["kind"] in ("image", "video"):
        item["files"] = item["files"][:1]
    item["source_name"] = _free_text(raw.get("source_name"), 120)
    item["ref"] = _free_text(raw.get("ref"), 80)
    item["text"] = " ".join(str(raw.get("text") or "").split())[:900]
    item["audio"] = bool(raw.get("audio", True))
    item["loop"] = bool(raw.get("loop", True))
    item["input"] = _free_text(raw.get("input"), 120)
    item["duration"] = _int(raw.get("duration"), 60, 1, 7200)
    return item


def normalize_zoom(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    zoom = deepcopy(DEFAULT_ZOOM)
    zoom["background"] = _zoom_file(raw.get("background"))
    kind = str(raw.get("background_kind") or "")
    zoom["background_kind"] = kind if zoom["background"] and kind in ("image", "video") else ""
    zoom["background_name"] = _free_text(raw.get("background_name"), 120) if zoom["background"] else ""
    zoom["content"] = _rect(raw.get("content"), DEFAULT_ZOOM["content"])
    zoom["program"] = _rect(raw.get("program"), DEFAULT_ZOOM["program"])
    fit = str(raw.get("fit") or "")
    zoom["fit"] = fit if fit in ZOOM_FITS else "fill"
    zoom["ms"] = _int(raw.get("ms"), 700, 0, 5000)
    zoom["radius"] = _int(raw.get("radius"), 6, 0, 80)
    zoom["hide_graphics"] = bool(raw.get("hide_graphics", True))
    zoom["font"] = re.sub(r"[^\w \-]", "", str(raw.get("font") or "Segoe UI"))[:60] or "Segoe UI"
    zoom["text_size"] = _int(raw.get("text_size"), 58, 16, 200)
    for key in ("text_fg", "ref_fg", "box_bg"):
        zoom[key] = _color(raw.get(key), DEFAULT_ZOOM[key])
    zoom["box_opacity"] = _int(raw.get("box_opacity"), 0, 0, 100)
    zoom["handoff"] = bool(raw.get("handoff", False))
    zoom["handoff_seconds"] = _int(raw.get("handoff_seconds"), 30, 5, 120)
    zoom["content_overlay"] = _int(raw.get("content_overlay"), 6, 1, 8)
    zoom["camera_overlay"] = _int(raw.get("camera_overlay"), 7, 1, 8)
    if zoom["camera_overlay"] == zoom["content_overlay"]:
        zoom["camera_overlay"] = zoom["content_overlay"] % 8 + 1
    zoom["overlays_auto"] = bool(raw.get("overlays_auto", True))
    zoom["schedule_enabled"] = bool(raw.get("schedule_enabled", False))
    seen: set[str] = set()
    entries = [entry for entry in raw.get("items") if isinstance(entry, dict)] if isinstance(raw.get("items"), list) else []
    for entry in entries[:MAX_ZOOM_ITEMS]:
        item = normalize_zoom_item(entry)
        if item["id"] in seen:
            item["id"] = uuid.uuid4().hex[:10]
        seen.add(item["id"])
        zoom["items"].append(item)
    zoom["schedule"] = normalize_schedule(raw.get("schedule"), seen, MAX_ZOOM_SCHEDULE)
    return zoom


def normalize_ad_item(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    # Texto, estilo, colores, posición y animación: lo mismo que un título libre.
    item = deepcopy(DEFAULT_AD_ITEM)
    item.update(normalize_free_item(dict({key: DEFAULT_AD_ITEM[key] for key in DEFAULT_FREE_ITEM}, **raw)))
    media = str(raw.get("media") or "")
    # Sólo un nombre simple dentro de ads/: nada de rutas ajenas en la página.
    if re.fullmatch(r"[\w\-]+\.\w+", media) and Path(media).suffix.lower() in AD_MEDIA_EXT:
        item["media"] = media
        item["kind"] = "video" if Path(media).suffix.lower() in LOGO_VIDEO_EXT else "image"
        item["media_name"] = _free_text(raw.get("media_name"), 120)
    layout = str(raw.get("layout") or "")
    item["layout"] = layout if layout in AD_LAYOUTS else "lower_left"
    item["width"] = _int(raw.get("width"), 480, 80, 1920)
    item["audio"] = bool(raw.get("audio", False))
    item["volume"] = _int(raw.get("volume"), 100, 0, 100)
    item["duration"] = _int(raw.get("duration"), 0, 0, 3600)
    item["repeat"] = bool(raw.get("repeat", False))
    item["gap"] = _int(raw.get("gap"), 60, 0, 86400)
    item["times"] = _int(raw.get("times"), 0, 0, 999)
    item["rotate"] = bool(raw.get("rotate", True))
    return item


def normalize_ads(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    ads = {"schedule_enabled": bool(raw.get("schedule_enabled", False)), "items": [], "schedule": []}
    seen: set[str] = set()
    entries = [entry for entry in raw.get("items") if isinstance(entry, dict)] if isinstance(raw.get("items"), list) else []
    for entry in entries[:MAX_AD_ITEMS]:
        item = normalize_ad_item(entry)
        if item["id"] in seen:
            item["id"] = uuid.uuid4().hex[:10]
        seen.add(item["id"])
        ads["items"].append(item)
    # La programación es la misma que la de la L.
    ads["schedule"] = normalize_lbar({"items": [{"id": item_id} for item_id in seen],
                                      "schedule": raw.get("schedule")})["schedule"][:MAX_AD_SCHEDULE]
    rotation = raw.get("rotation") if isinstance(raw.get("rotation"), dict) else {}
    order = str(rotation.get("order") or "")
    ads["rotation"] = {"enabled": bool(rotation.get("enabled", False)), "every": _int(rotation.get("every"), 10, 1, 240),
                       "order": order if order in AD_ORDERS else "sequence"}
    return ads


def _wxboard_file(value: Any, extensions: set[str]) -> str:
    """Sólo nombres de archivo dentro de la carpeta de la placa (pronostico/ o bolsa/): la página no lee nada de afuera."""
    name = str(value or "")
    return name if re.fullmatch(r"[\w\-]+\.\w{2,5}", name) and Path(name).suffix.lower() in extensions else ""


def normalize_wxboard_city(raw: Any) -> dict[str, Any] | None:
    """Una ciudad de la placa; None si no tiene un lugar válido."""
    if not isinstance(raw, dict):
        return None
    try:
        lat, lon = float(raw.get("lat")), float(raw.get("lon"))
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    city = deepcopy(DEFAULT_WXBOARD_CITY)
    city["id"] = re.sub(r"[^\w\-]", "", str(raw.get("id") or ""))[:32] or uuid.uuid4().hex[:10]
    city["city"] = clean_headline(raw.get("city"))[:40]
    city["lat"], city["lon"] = round(lat, 4), round(lon, 4)
    city["photo"] = _wxboard_file(raw.get("photo"), WXBOARD_PHOTO_EXT)
    city["photo_name"] = _free_text(raw.get("photo_name"), 120) if city["photo"] else ""
    return city


def normalize_wxboard(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    board = _normalize_board(raw, DEFAULT_WXBOARD, ("ticker", "show_condition", "show_humidity", "show_wind"), (5, 240))
    board["ticker_label"] = _free_text(raw.get("ticker_label"), 30)
    seen: set[str] = set()
    for entry in raw.get("cities") if isinstance(raw.get("cities"), list) else []:
        city = normalize_wxboard_city(entry)
        if city is None:
            continue
        if city["id"] in seen:
            city["id"] = uuid.uuid4().hex[:10]
        seen.add(city["id"])
        board["cities"].append(city)
        if len(board["cities"]) >= MAX_WXBOARD_CITIES:
            break
    board["day"] = _int(raw.get("day"), 0, 0, WXBOARD_DAYS - 1)
    return board


def normalize_market_item(raw: Any) -> dict[str, Any] | None:
    """Una cotización de la lista; None si el símbolo no sirve."""
    if not isinstance(raw, dict):
        return None
    symbol = str(raw.get("symbol") or "").strip()
    symbol = DOLLAR_PREFIX + symbol[len(DOLLAR_PREFIX):].lower() if symbol.upper().startswith(DOLLAR_PREFIX) else symbol.upper()
    if not re.fullmatch(r"DOLAR:[a-z]{2,24}|[A-Z0-9\^][A-Z0-9\^\.\-=]{0,23}", symbol):
        return None
    item = deepcopy(DEFAULT_MARKET_ITEM)
    item["id"] = re.sub(r"[^\w\-]", "", str(raw.get("id") or ""))[:32] or uuid.uuid4().hex[:10]
    item["symbol"] = symbol
    item["name"] = clean_headline(raw.get("name"))[:40]
    return item


def normalize_markets(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    board = _normalize_board(raw, DEFAULT_MARKETS, ("ticker", "show_detail"), (1, 240))
    seen: set[str] = set()
    for entry in raw.get("items") if isinstance(raw.get("items"), list) else []:
        item = normalize_market_item(entry)
        if item is None:
            continue
        if item["id"] in seen:
            item["id"] = uuid.uuid4().hex[:10]
        seen.add(item["id"])
        board["items"].append(item)
        if len(board["items"]) >= MAX_MARKET_ITEMS:
            break
    board["ticker_label"] = _free_text(raw.get("ticker_label"), 30)
    return board


def _normalize_board(raw: dict[str, Any], defaults: dict[str, Any], flags: tuple[str, ...],
                     refresh: tuple[int, int]) -> dict[str, Any]:
    """Lo que tienen las dos placas (pronóstico y bolsa): salida, diseño, fondo y programación. Las listas propias
    (ciudades, cotizaciones) quedan vacías para que las llene quien llama."""
    board = deepcopy(defaults)
    board["enabled"] = bool(raw.get("enabled", False))
    board["title"] = _free_text(raw.get("title"), 60)
    board["refresh_minutes"] = _int(raw.get("refresh_minutes"), defaults["refresh_minutes"], *refresh)
    show = str(raw.get("show_mode") or "")
    board["show_mode"] = show if show in WXBOARD_SHOW else "seconds"
    board["seconds"] = _int(raw.get("seconds"), 20, 3, 3600)
    board["page_seconds"] = _int(raw.get("page_seconds"), 10, 3, 120)
    board["ms"] = _int(raw.get("ms"), 700, 0, 5000)
    for key in flags + ("audio", "hide_graphics"):
        board[key] = bool(raw.get(key, defaults[key]))
    board["font"] = re.sub(r"[^\w \-]", "", str(raw.get("font") or "Segoe UI"))[:60] or "Segoe UI"
    board["title_size"] = _int(raw.get("title_size"), 72, 0, 200)
    for key in [key for key, value in defaults.items() if isinstance(value, str) and value.startswith("#")]:
        board[key] = _color(raw.get(key), defaults[key])
    board["card_opacity"] = _int(raw.get("card_opacity"), 96, 0, 100)
    board["box"] = _rect(raw.get("box"), defaults["box"])
    board["background"] = _wxboard_file(raw.get("background"), WXBOARD_PHOTO_EXT | {".webm"})
    kind = str(raw.get("background_kind") or "")
    board["background_kind"] = kind if board["background"] and kind in ("image", "video") else ""
    board["background_name"] = _free_text(raw.get("background_name"), 120) if board["background"] else ""
    board["volume"] = _int(raw.get("volume"), 100, 0, 100)
    board["schedule_enabled"] = bool(raw.get("schedule_enabled", False))
    for entry in raw.get("schedule") if isinstance(raw.get("schedule"), list) else []:
        if not isinstance(entry, dict):
            continue
        mode = str(entry.get("mode") or "")
        mode = mode if mode in WXBOARD_MODES else "block"
        days = entry.get("days") if isinstance(entry.get("days"), list) else []
        board["schedule"].append({"mode": mode, "at": _int(entry.get("at"), 0, 0, 86400 if mode == "block" else 86399),
                                  "until": _int(entry.get("until"), 0, 0, 86399),
                                  "days": sorted({day for day in days if type(day) is int and 0 <= day <= 6}),
                                  "duration": _int(entry.get("duration"), 0, 0, 14400),
                                  "match": _free_text(entry.get("match"), 80)})
        if len(board["schedule"]) >= MAX_WXBOARD_SCHEDULE:
            break
    return board


def normalize_verse(raw: Any) -> dict[str, Any]:
    verse = deepcopy(DEFAULT_VERSE)
    if not isinstance(raw, dict):
        return verse
    for key in ("enabled", "shuffle", "show_ref", "animated"):
        verse[key] = bool(raw.get(key, verse[key]))
    lang = str(raw.get("lang") or "es").lower()
    verse["lang"] = lang if lang in LANGUAGES else "es"
    lists = raw.get("lists") if isinstance(raw.get("lists"), list) else []
    if not lists and str(raw.get("own_text") or "").strip():
        # Config de antes: una sola lista propia. Pasa a ser la primera de las listas.
        lists = [{"id": "own", "name": "", "text": raw["own_text"]}]
    seen: set[str] = set()
    for entry in lists:
        if not isinstance(entry, dict):
            continue
        item_id = re.sub(r"[^\w\-]", "", str(entry.get("id") or ""))[:32]
        if not item_id or item_id in seen or item_id == "builtin":
            item_id = uuid.uuid4().hex[:10]
        seen.add(item_id)
        verse["lists"].append({"id": item_id, "name": _free_text(entry.get("name"), 60), "text": str(entry.get("text") or "")[:60000]})
        if len(verse["lists"]) >= MAX_VERSE_LISTS:
            break
    source = str(raw.get("source") or "")
    if source == "own" and verse["lists"]:   # config de antes
        source = verse["lists"][0]["id"]
    sources = {"builtin"} | {item["id"] for item in verse["lists"]}
    verse["source"] = source if source in sources else "builtin"
    verse["schedule_enabled"] = bool(raw.get("schedule_enabled", False))
    for entry in raw.get("schedule") if isinstance(raw.get("schedule"), list) else []:
        if not isinstance(entry, dict):
            continue
        item = str(entry.get("item") or "")
        if item == "own" and verse["lists"]:   # config de antes
            item = verse["lists"][0]["id"]
        if item not in sources:
            continue
        mode = str(entry.get("mode") or "")
        mode = mode if mode in VERSE_MODES else "range"
        days = entry.get("days") if isinstance(entry.get("days"), list) else []
        verse["schedule"].append({"item": item, "mode": mode, "at": _int(entry.get("at"), 0, 0, 86399),
                                  "until": _int(entry.get("until"), 0, 0, 86399),
                                  "days": sorted({day for day in days if type(day) is int and 0 <= day <= 6}),
                                  "match": _free_text(entry.get("match"), 80)})
        if len(verse["schedule"]) >= MAX_VERSE_SCHEDULE:
            break
    verse["interval"] = _int(raw.get("interval"), 25, 5, 3600)
    verse["pause"] = _int(raw.get("pause"), 0, 0, 7200)
    verse["x"] = _int(raw.get("x"), 80, 0, 1900)
    verse["y"] = _int(raw.get("y"), 80, 0, 1060)
    verse["width"] = _int(raw.get("width"), 760, 200, 1900)
    verse["size"] = _int(raw.get("size"), 34, 14, 120)
    verse["opacity"] = _int(raw.get("opacity"), 92, 0, 100)
    return verse


def _phrases(value: Any, default: list[str]) -> list[str]:
    if not isinstance(value, list):
        return list(default)
    return [clean_headline(item)[:60] for item in value if clean_headline(item)][:12]


def normalize_title(raw: Any) -> dict[str, Any]:
    title = deepcopy(DEFAULT_TITLE)
    if not isinstance(raw, dict):
        raw = {}
    for key in ("enabled", "show_now", "show_next", "phrase_below", "uppercase", "after_break"):
        title[key] = bool(raw.get(key, title[key]))
    for key, options in (("preset", TITLE_PRESETS), ("animation", TITLE_ANIMATIONS), ("mode", TITLE_MODES)):
        value = str(raw.get(key) or "")
        title[key] = value if value in options else title[key]
    title["now_phrases"] = _phrases(raw.get("now_phrases"), title["now_phrases"])
    title["next_phrases"] = _phrases(raw.get("next_phrases"), title["next_phrases"])
    title["same_phrases"] = _phrases(raw.get("same_phrases"), title["same_phrases"])
    title["custom_name"] = clean_headline(raw.get("custom_name"))[:80]
    title["x"] = _int(raw.get("x"), 80, 0, 1900)
    title["y"] = _int(raw.get("y"), 800, 0, 1060)
    title["max_chars"] = _int(raw.get("max_chars"), 42, 8, 80)
    title["delay"] = _int(raw.get("delay"), 10, 0, 3600)
    title["duration"] = _int(raw.get("duration"), 10, 2, 600)
    title["repeat_minutes"] = _int(raw.get("repeat_minutes"), 0, 0, 240)
    anchor = str(raw.get("next_anchor") or "")
    title["next_anchor"] = anchor if anchor in TITLE_ANCHORS else "end"
    title["next_delay"] = _int(raw.get("next_delay"), 30, 0, 3600)
    title["next_duration"] = _int(raw.get("next_duration"), 10, 2, 600)
    title["font"] = re.sub(r"[^\w \-]", "", str(raw.get("font") or title["font"]))[:60] or "Segoe UI"
    title["name_size"] = _int(raw.get("name_size"), 56, 16, 160)
    title["phrase_size"] = _int(raw.get("phrase_size"), 28, 10, 120)
    for key in ("name_fg", "name_bg", "phrase_fg", "phrase_bg", "accent"):
        title[key] = _color(raw.get(key), title[key])
    title["opacity"] = _int(raw.get("opacity"), 92, 0, 100)
    title["next_same_look"] = bool(raw.get("next_same_look", True))
    title["next_look"] = normalize_title_look(raw.get("next_look"), title)
    return title


def normalize_title_look(raw: Any, base: dict[str, Any]) -> dict[str, Any]:
    """Diseño propio de una tarjeta; lo que falte o esté mal se toma de base."""
    raw = raw if isinstance(raw, dict) else {}
    look = {key: base[key] for key in TITLE_LOOK_KEYS}
    preset = str(raw.get("preset") or "")
    look["preset"] = preset if preset in TITLE_PRESETS else base["preset"]
    look["font"] = re.sub(r"[^\w \-]", "", str(raw.get("font") or base["font"]))[:60] or "Segoe UI"
    look["name_size"] = _int(raw.get("name_size"), base["name_size"], 16, 160)
    look["phrase_size"] = _int(raw.get("phrase_size"), base["phrase_size"], 10, 120)
    for key in ("name_fg", "name_bg", "phrase_fg", "phrase_bg", "accent"):
        look[key] = _color(raw.get(key), base[key])
    look["opacity"] = _int(raw.get("opacity"), base["opacity"], 0, 100)
    look["x"] = _int(raw.get("x"), base["x"], 0, 1900)
    look["y"] = _int(raw.get("y"), base["y"], 0, 1060)
    look["phrase_below"] = bool(raw.get("phrase_below", base["phrase_below"]))
    return look


def normalize_weather(raw: Any) -> dict[str, Any]:
    weather = deepcopy(DEFAULT_WEATHER)
    if not isinstance(raw, dict):
        return weather
    try:
        lat, lon = float(raw.get("lat")), float(raw.get("lon"))
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            weather.update(lat=round(lat, 4), lon=round(lon, 4), city=clean_headline(raw.get("city"))[:60])
    except (TypeError, ValueError):
        pass
    weather["manual"] = bool(raw.get("manual"))
    weather["manual_temp"] = _int(raw.get("manual_temp"), 20, -90, 140)
    condition = str(raw.get("manual_condition") or "")
    weather["manual_condition"] = condition if condition in WEATHER_MANUAL_CODES else "clear"
    if weather["lat"] is None:
        weather["city"] = clean_headline(raw.get("city"))[:60]   # a mano no hace falta buscar la ciudad
    weather["enabled"] = bool(raw.get("enabled")) and (weather["manual"] or weather["lat"] is not None)
    weather["units"] = "f" if str(raw.get("units")).lower() == "f" else "c"
    lang = str(raw.get("lang") or "es").lower()
    weather["lang"] = lang if lang in LANGUAGES else "es"
    position = str(raw.get("position") or "")
    weather["position"] = position if position in WEATHER_POSITIONS else "free"
    weather["x"] = _int(raw.get("x"), 1560, 0, 1900)
    weather["y"] = _int(raw.get("y"), 60, 0, 1060)
    weather["size"] = _int(raw.get("size"), 54, 20, 160)
    weather["opacity"] = _int(raw.get("opacity"), 92, 0, 100)
    weather["animated"] = bool(raw.get("animated", True))
    for key in ("show_city", "show_condition"):
        weather[key] = bool(raw.get(key, True))
    weather["cities"], seen = [], set()
    for entry in raw.get("cities") if isinstance(raw.get("cities"), list) else []:
        city = normalize_weather_city(entry)
        if city is None:
            continue
        if city["id"] in seen:
            city["id"] = uuid.uuid4().hex[:10]
        seen.add(city["id"])
        weather["cities"].append(city)
        if len(weather["cities"]) >= MAX_WEATHER_CITIES:
            break
    weather["cities_rotate"] = bool(raw.get("cities_rotate", False))
    weather["rotate_seconds"] = _int(raw.get("rotate_seconds"), 8, 3, 600)
    weather["rotate_x"] = _int(raw.get("rotate_x"), 1560, 0, 1900)
    weather["rotate_y"] = _int(raw.get("rotate_y"), 200, 0, 1060)
    return weather


def normalize_weather_city(raw: Any) -> dict[str, Any] | None:
    """Una ciudad más (clima y/o hora). None si no tiene lugar: sin coordenadas no hay clima ni zona horaria."""
    if not isinstance(raw, dict):
        return None
    city = deepcopy(DEFAULT_WEATHER_CITY)
    try:
        lat, lon = float(raw.get("lat")), float(raw.get("lon"))
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    city.update(lat=round(lat, 4), lon=round(lon, 4))
    city["id"] = re.sub(r"[^\w\-]", "", str(raw.get("id") or ""))[:32] or uuid.uuid4().hex[:10]
    city["city"] = clean_headline(raw.get("city"))[:60]
    tz = str(raw.get("tz") or "")
    city["tz"] = tz if re.fullmatch(r"[A-Za-z][\w\-+]*(/[\w\-+]+){0,2}", tz) else ""
    city["show_weather"] = bool(raw.get("show_weather", True))
    city["show_time"] = bool(raw.get("show_time", True))
    city["x"] = _int(raw.get("x"), 1560, 0, 1900)
    city["y"] = _int(raw.get("y"), 200, 0, 1060)
    return city


def normalize_logo(raw: Any) -> dict[str, Any]:
    logo = deepcopy(DEFAULT_LOGO)
    if not isinstance(raw, dict):
        return logo
    folder, files = str(raw.get("dir") or ""), raw.get("files")
    # Sólo nombres simples dentro de nuestra carpeta: nada de rutas ajenas en la página.
    if raw.get("kind") in ("image", "video", "sequence") and re.fullmatch(r"logo/[\w\-]+", folder) and isinstance(files, list):
        files = [f for f in files if isinstance(f, str) and re.fullmatch(r"[\w\-]+\.\w+", f)][:MAX_SEQUENCE_FRAMES]
        if files:
            logo.update(kind=raw["kind"], dir=folder, files=files, name=str(raw.get("name") or "")[:120])
    logo["enabled"] = bool(raw.get("enabled")) and bool(logo["files"])
    position = str(raw.get("position") or "")
    logo["position"] = position if position in LOGO_POSITIONS else "bar_left"
    logo["height"] = _int(raw.get("height"), 64, 16, 600)
    logo["margin"] = _int(raw.get("margin"), 24, 0, 400)
    logo["x"] = _int(raw.get("x"), 60, 0, 1900)
    logo["y"] = _int(raw.get("y"), 60, 0, 1060)
    logo["fps"] = _int(raw.get("fps"), 25, 1, 60)
    logo["loop"] = bool(raw.get("loop", True))
    logo["opacity"] = _int(raw.get("opacity"), 100, 0, 100)
    return logo


def load_config() -> dict[str, Any]:
    try:
        return normalize_config(json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig")))
    except Exception:
        return normalize_config({})


def save_config(config: dict[str, Any]) -> None:
    _atomic_write(CONFIG_FILE, json.dumps(normalize_config(config), ensure_ascii=False, indent=2))


def suite_vmix_url() -> str:
    """Dirección de vMix que ya usa la suite: la que se cargó en Playout; si todavía
    no hay, la que viaja en la programación en vivo, y por último la de Core."""
    for source in (SUITE_CONFIG_FILE, LIVE_SCHEDULE_FILE):
        try:
            url = str(json.loads(source.read_text(encoding="utf-8-sig")).get("vmix_url") or "").strip()
            if url:
                return url
        except Exception:
            pass
    try:
        raw = json.loads(AGENT_CONFIG_FILE.read_text(encoding="utf-8"))
        return f"http://{raw.get('vmix_host') or '127.0.0.1'}:{int(raw.get('vmix_port') or 8088)}/api/"
    except Exception:
        return DEFAULT_VMIX_URL


MULTILISTA_FILE = APP_DIR / "multilista.json"   # lo escribe Playout: vMix/OBS y salida de las listas 2-4
OBS_LIST_PORTS = {2: 8192, 3: 8193, 4: 8194}    # TopoPro OBS Bridge propio de cada lista (como en Playout)


def playout_lists() -> dict[int, dict[str, Any]]:
    """Las listas 2-4 del Playout tal como están guardadas: {numero: datos}."""
    try:
        data = json.loads(MULTILISTA_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}
    found = {}
    for item in data.get("listas", []) if isinstance(data, dict) else []:
        if isinstance(item, dict) and item.get("numero") in OBS_LIST_PORTS:
            found[item["numero"]] = item
    return found


def list_names() -> dict[int, str]:
    """Nombre de cada lista (1-4) como se ve en Playout."""
    names = {n: f"LISTA {n}" for n in (1, 2, 3, 4)}
    try:
        data = json.loads(MULTILISTA_FILE.read_text(encoding="utf-8"))
        if str(data.get("nombre_lista1") or "").strip():
            names[1] = str(data["nombre_lista1"]).strip()
    except Exception:
        pass
    for number, item in playout_lists().items():
        if str(item.get("nombre") or "").strip():
            names[number] = str(item["nombre"]).strip()
    return names


def list_url(number: int) -> str:
    """vMix (u OBS, por su puente) de una lista 2-4; vacío = el mismo de la lista 1."""
    item = playout_lists().get(number) or {}
    if item.get("motor") == "obs":
        return f"http://127.0.0.1:{OBS_LIST_PORTS[number]}/api/"
    return str(item.get("url") or "").strip()


def list_mixer_problem(number: int) -> str:
    """Por qué la lista 2-4 no tiene dónde mostrar los gráficos ("" = tiene su
    propio vMix / Engine / OBS y hay que ver si responde).
    "no_list": no está en el Playout (o está oculta); "no_mixer": no tiene mezclador
    propio y caería en el vMix de la lista 1."""
    if number == 1:
        return ""
    item = playout_lists().get(number)
    if not item or item.get("visible", True) is False:
        return "no_list"
    if item.get("motor") != "obs" and not str(item.get("url") or "").strip():
        return "no_mixer"
    return ""


def list_shares_vmix_output(number: int) -> str:
    """Si la lista sale por la Salida 2-4 del MISMO vMix que la lista 1 devuelve esa salida
    ("output2"...): ahí los overlays de vMix sólo se ven en Programa (la lista 1)."""
    if number == 1:
        return ""
    item = playout_lists().get(number) or {}
    if item.get("motor") == "obs" or str(item.get("url") or "").strip():
        return ""
    destino = str(item.get("destino") or "")
    return destino if destino.startswith("output") else ""


def vmix_url(config: dict[str, Any]) -> str:
    """URL propia de Titles; si está vacía, la de vMix que ya configuró la suite.
    Con una lista 2-4 elegida, la del vMix u OBS de esa lista."""
    lista = int(config.get("lista") or 1)
    url = list_url(lista) if lista > 1 else ""
    if not url:
        url = str(config.get("vmix_url") or "").strip()
    if not url:
        url = suite_vmix_url()
    if "://" not in url:
        url = "http://" + url
    return url if url.lower().endswith("/api/") else url.rstrip("/") + "/api/"


# ---------------------------------------------------------------- noticias

def clean_headline(value: Any) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = " ".join(html.unescape(text).split())
    if len(text) > MAX_HEADLINE_CHARS:
        text = text[:MAX_HEADLINE_CHARS - 1].rsplit(" ", 1)[0] + "…"
    return text


def _local(tag: Any) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def parse_feed(data: bytes, limit: int = 6) -> list[str]:
    """Titulares de RSS 2.0, RSS 1.0 (RDF) o Atom, en el orden del feed."""
    root = ET.fromstring(data)
    titles: list[str] = []
    for node in root.iter():
        if _local(node.tag) not in ("item", "entry"):
            continue
        for child in node:
            if _local(child.tag) == "title":
                title = clean_headline("".join(child.itertext()))
                if title and title not in titles:
                    titles.append(title)
                break
        if len(titles) >= limit:
            break
    return titles


def feed_file(url: Any) -> Path | None:
    """Una fuente también puede ser un archivo de esta PC: .txt (un titular por
    línea) o .xml/.rss. Sirve para cargar noticias a mano o sin internet."""
    url = str(url or "").strip()
    if not url or "://" in url:
        return None
    path = Path(url)
    return path if path.is_absolute() and path.suffix.lower() in FEED_FILE_EXT else None


def read_feed_file(path: Path) -> list[str]:
    """Todos los titulares del archivo (no se recortan a "titulares por fuente":
    lo que el operador escribió sale completo). Se relee en cada actualización."""
    if path.stat().st_size > MAX_FEED_BYTES:
        raise ValueError("El archivo es demasiado grande")
    data = path.read_bytes()
    if path.suffix.lower() != ".txt":
        return parse_feed(data, MAX_FILE_HEADLINES)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")   # Bloc de notas viejo
    titles: list[str] = []
    for line in text.splitlines():
        title = clean_headline(line)
        if title and not title.startswith("#") and title not in titles:
            titles.append(title)
    return titles[:MAX_FILE_HEADLINES]


def fetch_feed(url: str, limit: int = 6, timeout: float = 8.0) -> list[str]:
    local = feed_file(url)
    if local:
        return read_feed_file(local)
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError("URL de feed inválida")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml, text/xml, */*"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read(MAX_FEED_BYTES + 1)
    if len(data) > MAX_FEED_BYTES:
        raise ValueError("El feed es demasiado grande")
    return parse_feed(data, limit)


def interleave(groups: list[list[dict[str, str]]], max_total: int) -> list[dict[str, str]]:
    """Un titular de cada fuente por vuelta, así se mezclan medios e idiomas."""
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for index in range(max((len(g) for g in groups), default=0)):
        for group in groups:
            if index < len(group):
                key = group[index]["text"].casefold()
                if key not in seen:
                    seen.add(key)
                    result.append(group[index])
                    if len(result) >= max_total:
                        return result
    return result


def collect_headlines(config: dict[str, Any], fetch=fetch_feed) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    """Devuelve (titulares, informe por fuente). Una fuente caída no frena al resto."""
    feeds = [f for f in config["feeds"] if f.get("enabled")]
    limit = config["max_per_feed"]

    def work(feed):
        try:
            return feed, fetch(feed["url"], limit), ""
        except Exception as exc:
            return feed, [], str(exc) or exc.__class__.__name__

    if feeds:
        with ThreadPoolExecutor(max_workers=min(6, len(feeds))) as pool:
            results = list(pool.map(work, feeds))
    else:
        results = []
    groups, report = [], []
    for feed, titles, error in results:
        groups.append([{"text": t, "source": feed["name"], "lang": feed["lang"]} for t in titles])
        report.append({"name": feed["name"], "lang": feed["lang"], "count": len(titles), "error": error})
    return interleave(groups, config["max_total"]), report


def load_cache() -> list[dict[str, str]]:
    try:
        items = json.loads(CACHE_FILE.read_text(encoding="utf-8"))["items"]
        return [i for i in items if isinstance(i, dict) and i.get("text")]
    except Exception:
        return []


# ------------------------------------------------------------------- clima
# Open-Meteo: gratis y sin clave. La app le pregunta directo; no pasa por ningún servidor propio.

OPEN_METEO_HOSTS = ("api.open-meteo.com", "geocoding-api.open-meteo.com")


def _certificate_failed(exc: Exception) -> bool:
    reason = getattr(exc, "reason", exc)
    return isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(reason)


def _get_json(url: str, timeout: float = 8.0) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read(MAX_FEED_BYTES).decode("utf-8"))
    except urllib.error.URLError as exc:
        # Un antivirus que revisa HTTPS (el Escudo Web de Avast, por ejemplo) a veces entrega un certificado
        # vencido. Open-Meteo responde igual por HTTP y son datos públicos del clima: se pide así.
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in OPEN_METEO_HOSTS or not _certificate_failed(exc):
            raise
    plain = urllib.request.Request(urllib.parse.urlunsplit(parts._replace(scheme="http")), headers=request.headers)
    with urllib.request.urlopen(plain, timeout=timeout) as response:
        return json.loads(response.read(MAX_FEED_BYTES).decode("utf-8"))


def search_city(query: str, lang: str = "es", get=_get_json) -> list[dict[str, Any]]:
    """Ciudades que coinciden con lo que escribió el operador."""
    query = " ".join(str(query).split())
    if len(query) < 2:
        return []
    params = urllib.parse.urlencode({"name": query, "count": 8, "language": lang if lang in LANGUAGES else "es", "format": "json"})
    results = (get("https://geocoding-api.open-meteo.com/v1/search?" + params) or {}).get("results") or []
    cities = []
    for item in results:
        try:
            place = ", ".join(part for part in (item.get("admin1"), item.get("country")) if part)
            cities.append({"city": str(item["name"]), "label": f"{item['name']} ({place})" if place else str(item["name"]),
                           "lat": float(item["latitude"]), "lon": float(item["longitude"]), "tz": str(item.get("timezone") or "")})
        except (KeyError, TypeError, ValueError):
            continue
    return cities


def fetch_weather(lat: float, lon: float, units: str = "c", get=_get_json) -> dict[str, Any]:
    params = urllib.parse.urlencode({"latitude": lat, "longitude": lon, "current": "temperature_2m,weather_code,is_day",
                                     "temperature_unit": "fahrenheit" if units == "f" else "celsius", "timezone": "auto"})
    current = get("https://api.open-meteo.com/v1/forecast?" + params)["current"]
    return {"temp": float(current["temperature_2m"]), "code": int(current["weather_code"]), "is_day": bool(current.get("is_day", 1))}


def _weather_key(weather: dict[str, Any]) -> list[Any]:
    return [weather["lat"], weather["lon"], weather["units"]]


def load_weather(config: dict[str, Any]) -> dict[str, Any] | None:
    """Último clima guardado, sólo si es de la misma ciudad y unidad."""
    try:
        cached = json.loads(WEATHER_CACHE_FILE.read_text(encoding="utf-8"))
        return cached["data"] if cached["key"] == _weather_key(config["weather"]) else None
    except Exception:
        return None


def manual_weather(config: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Clima cargado a mano. De noche (20 a 7 h) usa el icono nocturno."""
    weather = config["weather"]
    hour = (now or datetime.now()).hour
    return {"temp": float(weather["manual_temp"]), "code": WEATHER_MANUAL_CODES[weather["manual_condition"]], "is_day": 7 <= hour < 20}


def stored_weather(config: dict[str, Any]) -> dict[str, Any] | None:
    """Lo que se puede mostrar sin consultar internet: el manual o el último guardado."""
    weather = config["weather"]
    if not weather["enabled"]:
        return None
    return manual_weather(config) if weather["manual"] else load_weather(config)


def current_weather(config: dict[str, Any], fetch=fetch_weather) -> dict[str, Any] | None:
    """Clima actual; sin internet devuelve el último guardado."""
    weather = config["weather"]
    if not weather["enabled"]:
        return None
    if weather["manual"]:
        return manual_weather(config)
    try:
        data = fetch(weather["lat"], weather["lon"], weather["units"])
    except Exception:
        return load_weather(config)
    _atomic_write(WEATHER_CACHE_FILE, json.dumps({"key": _weather_key(weather), "data": data}))
    return data


def weather_view(code: int, is_day: bool, lang: str = "es") -> tuple[str, str]:
    """(icono, texto) para un código WMO."""
    group, day_icon, night_icon = WEATHER_GROUPS.get(int(code), ("overcast", "cloud", "cloud"))
    return (day_icon if is_day else night_icon), WEATHER_TEXT[group][LANGUAGES.index(lang) if lang in LANGUAGES else 0]


# Cada parte del icono lleva una clase (w-...) para que la página pueda animarla:
# el sol gira, las nubes se mecen, la lluvia y la nieve caen, el rayo destella.
# La vista previa de la app ignora esas clases y lo dibuja quieto.
_CLOUD = '<path class="w-drift" d="M19 50h28a11 11 0 0 0 1.5-21.9 15 15 0 0 0-28.9-3.6A12.8 12.8 0 0 0 19 50z" fill="{c}"/>'
_SMALL_CLOUD = '<path class="w-drift" d="M21 44h26a10 10 0 0 0 1.4-19.9 13.6 13.6 0 0 0-26.3-3.3A11.6 11.6 0 0 0 21 44z" fill="{c}"/>'
_RAYS = "".join(f'<line x1="32" y1="6" x2="32" y2="12" transform="rotate({a} 32 32)"/>' for a in range(0, 360, 45))
_MOON = '<path class="w-glow" d="M41 8a22 22 0 1 0 15 33A18 18 0 0 1 41 8z" fill="{c}"/>'
WEATHER_ICONS = {
    "sun": '<circle class="w-glow" cx="32" cy="32" r="12" fill="#ffc93c"/><g class="w-spin" stroke="#ffc93c" stroke-width="4" stroke-linecap="round">' + _RAYS + '</g>',
    "moon": _MOON,
    "cloud": _CLOUD,
    # El giro va en un grupo interior: así no pisa el desplazamiento del grupo de afuera.
    "partly": '<circle class="w-glow" cx="23" cy="21" r="10" fill="#ffc93c"/><g transform="translate(-9 -11)"><g class="w-spin" stroke="#ffc93c" stroke-width="3.5" stroke-linecap="round">' + _RAYS + '</g></g>' + _CLOUD,
    "partly_night": '<g transform="translate(-6 -4) scale(.62)">' + _MOON + '</g>' + _CLOUD,
    "rain": _SMALL_CLOUD + '<g class="w-rain" stroke="#6ec6ff" stroke-width="4" stroke-linecap="round"><line x1="24" y1="50" x2="21" y2="58"/><line x1="34" y1="50" x2="31" y2="58"/><line x1="44" y1="50" x2="41" y2="58"/></g>',
    "storm": _SMALL_CLOUD + '<path class="w-flash" d="M35 44l-9 11h7l-3 8 10-12h-7l3-7z" fill="#ffc93c"/>',
    "snow": _SMALL_CLOUD + '<g class="w-snow" fill="#bfe6ff"><circle cx="23" cy="53" r="3"/><circle cx="34" cy="57" r="3"/><circle cx="45" cy="53" r="3"/></g>',
    "fog": '<g class="w-fog" stroke="{c}" stroke-width="5" stroke-linecap="round"><line x1="12" y1="22" x2="52" y2="22"/><line x1="8" y1="34" x2="56" y2="34"/><line x1="14" y1="46" x2="50" y2="46"/></g>',
}


def weather_svg(icon: str, color: str = "#ffffff") -> str:
    """Icono como SVG. Lo dibujan igual la página y la vista previa de la app."""
    body = WEATHER_ICONS.get(icon, WEATHER_ICONS["cloud"]).replace("{c}", _color(color, "#ffffff"))
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">' + body + "</svg>"


def weather_payload(config: dict[str, Any], data: dict[str, Any] | None) -> dict[str, Any] | None:
    weather = config["weather"]
    if not weather["enabled"] or not data:
        return None
    icon, text = weather_view(data["code"], data["is_day"], weather["lang"])
    return {"temp": f"{round(data['temp'])}°", "city": weather["city"] if weather["show_city"] else "",
            "text": text if weather["show_condition"] else "", "svg": weather_svg(icon, config["style"]["text_fg"]),
            "position": weather["position"], "x": weather["x"], "y": weather["y"], "size": weather["size"], "opacity": weather["opacity"],
            "animated": weather["animated"]}


# Clima de las otras ciudades: "lat,lon,unidad" -> último dato. En memoria y en un archivo (sin internet queda el último).
_CITY_WEATHER: dict[str, dict[str, Any]] | None = None


def _city_key(city: dict[str, Any], units: str) -> str:
    return f"{city['lat']},{city['lon']},{units}"


def load_cities_weather() -> dict[str, dict[str, Any]]:
    global _CITY_WEATHER
    if _CITY_WEATHER is None:
        try:
            cached = json.loads(WEATHER_CITIES_CACHE_FILE.read_text(encoding="utf-8"))
            _CITY_WEATHER = {str(k): v for k, v in cached.items() if isinstance(v, dict)} if isinstance(cached, dict) else {}
        except Exception:
            _CITY_WEATHER = {}
    return _CITY_WEATHER


def refresh_cities(config: dict[str, Any], fetch=fetch_weather) -> int:
    """Pide el clima de las otras ciudades que lo muestran. Devuelve cuántas respondieron;
    las que fallan conservan el último dato."""
    global _CITY_WEATHER
    weather = config["weather"]
    cache, fresh, ok = load_cities_weather(), {}, 0
    for city in weather["cities"]:
        if not city["show_weather"]:
            continue
        key = _city_key(city, weather["units"])
        try:
            fresh[key] = fetch(city["lat"], city["lon"], weather["units"])
            ok += 1
        except Exception:
            if key in cache:
                fresh[key] = cache[key]
    if fresh != cache:
        _CITY_WEATHER = fresh   # sólo quedan las ciudades que siguen en la lista
        try:
            _atomic_write(WEATHER_CITIES_CACHE_FILE, json.dumps(fresh))
        except OSError:
            pass
    return ok


def clock_payload(config: dict[str, Any]) -> dict[str, Any] | None:
    """Reloj que va cambiando: primero la hora de acá (con el nombre de la ciudad del clima principal)
    y después las horas de otros lugares de Diseño; si no hay, las ciudades de Clima con "Hora" tildada.
    None: reloj común."""
    style, weather = config["style"], config["weather"]
    zones = list(style["clock_zones"]) or [{"label": city["city"], "tz": city["tz"]}
                                           for city in weather["cities"] if city["show_time"] and city["tz"]]
    if not (style["show_clock"] and style["clock_rotate"] and zones):
        return None
    return {"every": style["clock_rotate_seconds"], "zones": [{"label": weather["city"], "tz": ""}] + zones}


def cities_payload(config: dict[str, Any]) -> dict[str, Any] | None:
    """Recuadros de las otras ciudades: cada uno con su clima (si hay dato) y/o su hora local."""
    weather, style = config["weather"], config["style"]
    cache, items = load_cities_weather(), []
    for city in weather["cities"]:
        entry = {"id": city["id"], "city": city["city"], "x": city["x"], "y": city["y"],
                 "time": city["show_time"], "tz": city["tz"], "temp": "", "svg": "", "text": ""}
        data = cache.get(_city_key(city, weather["units"])) if city["show_weather"] else None
        if data:
            icon, text = weather_view(data["code"], data["is_day"], weather["lang"])
            entry.update(temp=f"{round(data['temp'])}°", svg=weather_svg(icon, style["text_fg"]),
                         text=text if weather["show_condition"] else "")
        if entry["temp"] or entry["time"]:
            items.append(entry)
    if not items:
        return None
    return {"items": items, "size": weather["size"], "opacity": weather["opacity"], "animated": weather["animated"],
            "rotate": weather["cities_rotate"], "every": weather["rotate_seconds"], "x": weather["rotate_x"], "y": weather["rotate_y"]}


# ------------------------------------------------- placa de pronóstico
# Usa la unidad y el idioma del clima principal. El pronóstico de todas las ciudades se pide a Open-Meteo de
# a muchas por consulta (máxima, mínima, estado, humedad media y viento máximo de cada día).

def _get_json_slow(url: str) -> Any:
    """Una consulta con muchos lugares puede tardar más que la de una ciudad."""
    return _get_json(url, timeout=15.0)


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def fetch_forecast_many(points: list[tuple[float, float]], units: str = "c", get=_get_json_slow) -> list[list[dict[str, Any]]]:
    """Pronóstico de los próximos días de varios lugares en una sola consulta: por lugar, una lista de días
    {"date", "code", "max", "min", "humidity", "wind"} (Open-Meteo devuelve una lista, en el mismo orden)."""
    if not points:
        return []
    params = urllib.parse.urlencode({"latitude": ",".join(f"{lat:.4f}" for lat, _lon in points),
                                     "longitude": ",".join(f"{lon:.4f}" for _lat, lon in points),
                                     "daily": "weather_code,temperature_2m_max,temperature_2m_min,relative_humidity_2m_mean,wind_speed_10m_max",
                                     "forecast_days": WXBOARD_DAYS, "timezone": "auto",
                                     "temperature_unit": "fahrenheit" if units == "f" else "celsius",
                                     "wind_speed_unit": "mph" if units == "f" else "kmh"})
    answer = get("https://api.open-meteo.com/v1/forecast?" + params)
    answer = answer if isinstance(answer, list) else [answer]
    if len(answer) != len(points):
        raise ValueError("Open-Meteo devolvió otra cantidad de lugares")
    places = []
    for item in answer:
        daily = item["daily"]
        days = []
        for i, date in enumerate(daily["time"]):
            def value(name):
                values = daily.get(name) or []
                return _number(values[i]) if i < len(values) else None
            code = value("weather_code")
            days.append({"date": str(date), "code": int(code) if code is not None else None, "max": value("temperature_2m_max"),
                         "min": value("temperature_2m_min"), "humidity": value("relative_humidity_2m_mean"),
                         "wind": value("wind_speed_10m_max")})
        places.append(days)
    return places


def _wxboard_place(city: dict[str, Any]) -> str:
    return f"{city['lat']},{city['lon']}"


def load_wxboard_forecast(config: dict[str, Any]) -> tuple[dict[str, list[dict[str, Any]]], str]:
    """(pronóstico por lugar "lat,lon", cuándo se leyó) de la última lectura con la misma unidad."""
    try:
        cached = json.loads(WXBOARD_CACHE_FILE.read_text(encoding="utf-8"))
        if cached["units"] == config["weather"]["units"] and isinstance(cached["data"], dict):
            return cached["data"], str(cached.get("updated") or "")
    except Exception:
        pass
    return {}, ""


WXBOARD_ERROR = ""   # por qué falló la última lectura (vacío si anduvo), para mostrarlo en Titles
WXBOARD_BATCH = 100  # lugares por consulta a Open-Meteo


def refresh_wxboard(config: dict[str, Any], fetch=fetch_forecast_many, retry_wait: float = 3.0) -> int:
    """Lee el pronóstico de las ciudades de la placa, de a WXBOARD_BATCH por consulta. Devuelve cuántas
    respondieron; si falla (se reintenta una vez) queda la lectura anterior, devuelve 0 y el motivo queda
    en WXBOARD_ERROR."""
    global WXBOARD_ERROR
    places = list(dict.fromkeys(_wxboard_place(city) for city in config["wxboard"]["cities"]))
    answers: list[list[dict[str, Any]]] = []
    for start in range(0, len(places), WXBOARD_BATCH):
        points = [tuple(float(part) for part in place.split(",")) for place in places[start:start + WXBOARD_BATCH]]
        for attempt in range(2):
            try:
                answers += fetch(points, config["weather"]["units"])
                break
            except Exception as exc:
                WXBOARD_ERROR = (f"{exc.__class__.__name__}: {exc}" if str(exc) else exc.__class__.__name__)[:160]
                if attempt:
                    return 0
                time.sleep(retry_wait)
    WXBOARD_ERROR = ""
    data = dict(zip(places, answers))
    _atomic_write(WXBOARD_CACHE_FILE, json.dumps({"units": config["weather"]["units"],
                                                  "updated": datetime.now().isoformat(timespec="seconds"), "data": data}))
    return len(data)


def wxboard_date(config: dict[str, Any], today: datetime | None = None) -> str:
    """Fecha (AAAA-MM-DD) del día que muestra la placa."""
    return ((today or datetime.now()) + timedelta(days=config["wxboard"]["day"])).strftime("%Y-%m-%d")


def wxboard_title(config: dict[str, Any], today: datetime | None = None) -> str:
    """El título de la placa: el que escribió el operador o el nombre del día ("JUEVES")."""
    board, lang = config["wxboard"], config["weather"]["lang"]
    if board["title"]:
        return board["title"]
    day = datetime.strptime(wxboard_date(config, today), "%Y-%m-%d").weekday()
    return WEEKDAYS[LANGUAGES.index(lang) if lang in LANGUAGES else 0][day].upper()


def wxboard_cards(config: dict[str, Any], today: datetime | None = None) -> list[dict[str, Any]]:
    """Una tarjeta por ciudad con el pronóstico del día elegido (sin dato: los números quedan vacíos)."""
    board, weather = config["wxboard"], config["weather"]
    data, _updated = load_wxboard_forecast(config)
    date = wxboard_date(config, today)
    cards = []
    for index, city in enumerate(board["cities"]):
        day = next((day for day in data.get(_wxboard_place(city)) or [] if day.get("date") == date), None) or {}
        icon, text = weather_view(day["code"], True, weather["lang"]) if day.get("code") is not None else ("", "")
        cards.append({"id": city["id"], "name": city["city"], "stripe": WXBOARD_STRIPES[index % len(WXBOARD_STRIPES)],
                      "photo": "pronostico/" + city["photo"] if city["photo"] else "",
                      "svg": weather_svg(icon, "#a9b6c3") if icon else "", "text": text if board["show_condition"] else "",
                      "max": f"{round(day['max'])}°" if day.get("max") is not None else "",
                      "min": f"{round(day['min'])}°" if day.get("min") is not None else "",
                      "humidity": f"{round(day['humidity'])}%" if board["show_humidity"] and day.get("humidity") is not None else "",
                      "wind": (f"{round(day['wind'])} {'mph' if weather['units'] == 'f' else 'km/h'}"
                               if board["show_wind"] and day.get("wind") is not None else "")})
    return cards


def _import_media(source: Path, folder: Path, ffmpeg: str | None = None) -> dict[str, str]:
    """Copia una imagen o un video a la carpeta de la página. Un video que no es WebM se convierte (hace falta
    ffmpeg; la suite lo trae en bin). Devuelve {"media", "kind", "media_name"}."""
    source = Path(source)
    extension = source.suffix.lower()
    if extension not in AD_SOURCE_EXT:
        raise ValueError(f"Formato no compatible: {extension or source.name}")
    folder.mkdir(parents=True, exist_ok=True)
    stem = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    if extension in LOGO_IMAGE_EXT:
        name = stem + extension
        shutil.copyfile(source, folder / name)
        return {"media": name, "kind": "image", "media_name": source.name}
    name = stem + ".webm"
    if extension == ".webm":
        shutil.copyfile(source, folder / name)
    else:
        ffmpeg = ffmpeg if ffmpeg is not None else find_ffmpeg()
        if not ffmpeg:
            raise ValueError("Falta ffmpeg (bin\\ffmpeg.exe de la suite) para pasar el video a WebM")
        convert_to_webm(source, folder / name, ffmpeg)
    return {"media": name, "kind": "video", "media_name": source.name}


def import_wxboard_background(source: Path, ffmpeg: str | None = None) -> dict[str, str]:
    """El fondo de la placa: una imagen o un video (con su sonido, si se quiere)."""
    media = _import_media(source, WXBOARD_DIR, ffmpeg)
    if media["kind"] == "image" and Path(media["media"]).suffix.lower() not in WXBOARD_PHOTO_EXT:
        raise ValueError(f"Formato no compatible: {Path(source).suffix}")
    return {"background": media["media"], "background_kind": media["kind"], "background_name": media["media_name"]}


def import_wxboard_photo(source: Path) -> dict[str, str]:
    """La foto de una ciudad (una imagen)."""
    if Path(source).suffix.lower() not in WXBOARD_PHOTO_EXT:
        raise ValueError(f"Formato no compatible: {Path(source).suffix or Path(source).name}")
    media = _import_media(source, WXBOARD_DIR)
    return {"photo": media["media"], "photo_name": media["media_name"]}


def prune_wxboard_media(config: dict[str, Any]) -> None:
    """Borra de pronostico/ lo que ya no usan ni el fondo ni las fotos."""
    board = config["wxboard"]
    used = {board["background"]} | {city["photo"] for city in board["cities"]}
    try:
        files = list(WXBOARD_DIR.iterdir())
    except OSError:
        return
    for path in files:
        if path.is_file() and path.name not in used:
            try:
                path.unlink()
            except OSError:
                pass   # el navegador puede tenerlo abierto: queda para la próxima


def wxboard_due(config: dict[str, Any], program: dict[str, Any] | None, now: datetime | None = None) -> dict[str, Any] | None:
    return board_due(config["wxboard"], program, now)


def board_due(board: dict[str, Any], program: dict[str, Any] | None, now: datetime | None = None) -> dict[str, Any] | None:
    """La salida programada de una placa (pronóstico o bolsa) que corresponde ahora: {"key", "start", "until"}
    (timestamps) o None. Si se pisan dos, gana la que empezó último."""
    if not (board["enabled"] and board["schedule_enabled"]):
        return None
    now = now or datetime.now()
    stamp = now.timestamp()
    program = program or {}
    name = clean_program_name(program.get("now"), 200).casefold()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    best = None
    for entry in board["schedule"]:
        if entry["mode"] == "block":
            if not program.get("key") or not program.get("started_ms"):
                continue
            if entry["match"] and entry["match"].casefold() not in name:
                continue
            starts, tag = [program["started_ms"] / 1000 + entry["at"]], str(program["key"])
        else:
            # Ayer también: una que arrancó antes de medianoche puede seguir al aire.
            days = [midnight - timedelta(days=back) for back in (1, 0)]
            starts = [(day + timedelta(seconds=entry["at"])).timestamp() for day in days
                      if not entry["days"] or day.weekday() in entry["days"]]
            tag = ""
        if entry["mode"] == "range":
            length = (entry["until"] - entry["at"]) % 86400   # de 22:00 a 02:00 pasa la medianoche
        else:
            length = entry["duration"] or board["seconds"]
        for start in starts:
            if length and start <= stamp < start + length and (best is None or start > best["start"]):
                best = {"key": f"{entry['mode']}|{entry['at']}|{entry['until']}|{int(start)}|{tag}", "start": start, "until": start + length}
    return best


_BOARD_ON: dict[str, dict[str, Any] | None] = {"wxboard": None, "markets": None}


def set_board_on(kind: str, state: dict[str, Any] | None) -> bool:
    """Lo que Titles quiere al aire en la placa "wxboard" o "markets": {"key", "until"} (until None = hasta
    sacarla) o None. Devuelve True si cambió (hay que reescribir su archivo de estado con write_board_state)."""
    state = {"key": str(state["key"]), "until": state.get("until")} if state else None
    if state == _BOARD_ON[kind]:
        return False
    _BOARD_ON[kind] = state
    return True


def write_board_state(kind: str) -> dict[str, Any]:
    """Si la placa está al aire va en un archivo chico aparte, que la página lee seguido: entra y sale en el
    momento, sin esperar la próxima lectura de ticker_data.js. El fin lo decide Titles (no la hora de la PC
    de vMix, que puede no coincidir)."""
    current = _BOARD_ON[kind]
    state = {"on": bool(current), "key": current["key"] if current else ""}
    path, name = (WXBOARD_STATE_FILE, "TOPOPRO_WXBOARD") if kind == "wxboard" else (MARKETS_STATE_FILE, "TOPOPRO_MKBOARD")
    _atomic_write(path, f"window.{name}=" + json.dumps(state, ensure_ascii=True) + ";\n")
    return state


def set_wxboard_on(state: dict[str, Any] | None) -> bool:
    return set_board_on("wxboard", state)


def write_wxboard_state() -> dict[str, Any]:
    return write_board_state("wxboard")


def wxboard_payload(config: dict[str, Any]) -> dict[str, Any] | None:
    board, lang = config["wxboard"], config["weather"]["lang"]
    if not board["enabled"]:
        return None
    index = LANGUAGES.index(lang) if lang in LANGUAGES else 0
    payload = {key: board[key] for key in ("font", "title_size", "card_bg", "card_text", "title_bg", "title_text", "max_color",
                                           "min_color", "card_opacity", "box", "audio", "volume", "hide_graphics", "ms",
                                           "page_seconds")}
    payload.update(kind="forecast", title=wxboard_title(config), cards=wxboard_cards(config), per_page=WXBOARD_PER_PAGE,
                   labels={key: names[index] for key, names in WXBOARD_LABELS.items()},
                   bg={"src": "pronostico/" + board["background"], "kind": board["background_kind"]} if board["background"] else None)
    return payload


# ----------------------------------------------------------------- bolsa

def fetch_yahoo_quotes(symbols: list[str], get=_get_json_slow) -> dict[str, dict[str, Any]]:
    """Precio y variación del día de varios símbolos de Yahoo Finance en una consulta: {símbolo: {"price",
    "change"}} (change en %, None si no se sabe). Los que Yahoo no conoce no vienen."""
    if not symbols:
        return {}
    params = urllib.parse.urlencode({"symbols": ",".join(symbols), "range": "1d", "interval": "1d"})
    answer = get("https://query1.finance.yahoo.com/v8/finance/spark?" + params)
    if not isinstance(answer, dict):
        raise ValueError("Yahoo respondió algo inesperado")
    quotes = {}
    for symbol in symbols:
        item = answer.get(symbol)
        if not isinstance(item, dict):
            continue
        closes = [value for value in (item.get("close") or []) if _number(value) is not None]
        price = _number(item.get("fulldayPrice"))
        price = price if price is not None else (float(closes[-1]) if closes else None)
        if price is None:
            continue
        change = _number(item.get("fulldayChangePercent"))
        previous = _number(item.get("chartPreviousClose"))
        if change is None and previous:
            change = (price - previous) / previous * 100
        quotes[symbol] = {"price": price, "change": change}
    return quotes


def fetch_dollars(get=_get_json) -> dict[str, dict[str, Any]]:
    """Los dólares de Argentina (DolarAPI): {"DOLAR:blue": {"price" (venta), "change": None, "buy", "sell"}}."""
    answer = get("https://dolarapi.com/v1/dolares")
    if not isinstance(answer, list):
        raise ValueError("DolarAPI respondió algo inesperado")
    quotes = {}
    for item in answer:
        house = str(item.get("casa") or "").lower() if isinstance(item, dict) else ""
        buy, sell = _number(item.get("compra")) if house else None, _number(item.get("venta")) if house else None
        if house and sell is not None:
            quotes[DOLLAR_PREFIX + house] = {"price": sell, "change": None, "buy": buy, "sell": sell}
    return quotes


def load_markets_quotes() -> tuple[dict[str, dict[str, Any]], str]:
    """(cotización por símbolo, cuándo se leyó) de la última lectura."""
    try:
        cached = json.loads(MARKETS_CACHE_FILE.read_text(encoding="utf-8"))
        if isinstance(cached["data"], dict):
            return cached["data"], str(cached.get("updated") or "")
    except Exception:
        pass
    return {}, ""


MARKETS_ERROR = ""   # por qué falló la última lectura (vacío si anduvo), para mostrarlo en Titles


def refresh_markets(config: dict[str, Any], yahoo=fetch_yahoo_quotes, dollars=fetch_dollars, retry_wait: float = 3.0) -> int:
    """Lee las cotizaciones de la lista (Yahoo de a MARKET_BATCH, y DolarAPI si hay dólares). Devuelve cuántas
    respondieron; lo que falla (se reintenta una vez) queda con la lectura anterior y el motivo en MARKETS_ERROR."""
    global MARKETS_ERROR
    symbols = list(dict.fromkeys(item["symbol"] for item in config["markets"]["items"]))
    plain = [symbol for symbol in symbols if not symbol.startswith(DOLLAR_PREFIX)]
    jobs = [lambda chunk=plain[start:start + MARKET_BATCH]: yahoo(chunk) for start in range(0, len(plain), MARKET_BATCH)]
    if len(plain) < len(symbols):
        jobs.append(dollars)
    data, _updated = load_markets_quotes()
    errors, read = [], 0
    for job in jobs:
        for attempt in range(2):
            try:
                fresh = job()
            except Exception as exc:
                if attempt:
                    errors.append((f"{exc.__class__.__name__}: {exc}" if str(exc) else exc.__class__.__name__)[:160])
                    break
                time.sleep(retry_wait)
                continue
            fresh = {symbol: quote for symbol, quote in fresh.items() if symbol in symbols}
            data.update(fresh)
            read += len(fresh)
            break
    MARKETS_ERROR = errors[0] if errors else ""
    if read:
        _atomic_write(MARKETS_CACHE_FILE, json.dumps({"updated": datetime.now().isoformat(timespec="seconds"), "data": data}))
    return read


def _lang_index(config: dict[str, Any]) -> int:
    lang = config["weather"]["lang"]
    return LANGUAGES.index(lang) if lang in LANGUAGES else 0


def format_number(value: float, lang: str, decimals: int) -> str:
    """1234567.891 -> "1.234.567,89" (es, pt) o "1,234,567.89" (en)."""
    text = f"{value:,.{decimals}f}"
    return text if lang == "en" else text.replace(",", "\0").replace(".", ",").replace("\0", ".")


def _price_decimals(value: float, group: str = "") -> int:
    value = abs(value)
    if group == "fx" and value < 100:
        return 4   # las divisas se miran al cuarto decimal (EUR/USD 1,0834)
    return 0 if value >= 100000 else 2 if value >= 1 else 4


def market_catalog_name(symbol: str, lang_index: int = 0) -> str:
    """El nombre de la lista para ese símbolo (o el símbolo, si no está en la lista)."""
    for known, name, _group in MARKET_CATALOG:
        if known == symbol:
            return name[lang_index] if isinstance(name, tuple) else name
    return symbol[len(DOLLAR_PREFIX):].capitalize() if symbol.startswith(DOLLAR_PREFIX) else symbol


def _market_group(symbol: str) -> str:
    if symbol.startswith(DOLLAR_PREFIX):
        return "dolar_ar"
    return next((group for known, _name, group in MARKET_CATALOG if known == symbol), "")


def market_quotes(config: dict[str, Any]) -> list[dict[str, Any]]:
    """Cada cotización de la lista lista para mostrar: {"id", "name", "price", "change", "dir" (up/down/flat),
    "detail"}; sin lectura, el precio queda vacío."""
    board, lang = config["markets"], config["weather"]["lang"]
    index = _lang_index(config)
    data, _updated = load_markets_quotes()
    quotes = []
    for item in board["items"]:
        quote = data.get(item["symbol"]) or {}
        price, change = _number(quote.get("price")), _number(quote.get("change"))
        dollar = item["symbol"].startswith(DOLLAR_PREFIX)
        group = _market_group(item["symbol"]) or ("fx" if item["symbol"].endswith("=X") else "")

        def money(value):
            return format_number(value, lang, 0 if dollar and value == int(value) else 2 if dollar else _price_decimals(value, group))
        direction = "flat" if change is None or abs(change) < 0.005 else "up" if change > 0 else "down"
        detail = ""
        if board["show_detail"]:
            buy = _number(quote.get("buy"))
            if dollar and buy is not None and price is not None:
                detail = f"{MARKET_LABELS['buy'][index]} {money(buy)} · {MARKET_LABELS['sell'][index]} {money(price)}"
            elif _market_group(item["symbol"]):
                detail = MARKET_LABELS[_market_group(item["symbol"])][index]
        quotes.append({"id": item["id"], "name": item["name"] or market_catalog_name(item["symbol"], index),
                       "price": money(price) if price is not None else "",
                       "change": (f"{'▲' if direction == 'up' else '▼' if direction == 'down' else '='} "
                                  f"{format_number(abs(change), lang, 2)} %") if change is not None else "",
                       "dir": direction, "detail": detail})
    return quotes


def markets_title(config: dict[str, Any]) -> str:
    return config["markets"]["title"] or MARKET_LABELS["title"][_lang_index(config)]


def markets_cards(config: dict[str, Any]) -> list[dict[str, Any]]:
    """Una tarjeta por cotización: la franja del color de la variación (sube, baja, igual)."""
    board = config["markets"]
    colors = {"up": board["up_color"], "down": board["down_color"], "flat": "#8a96a3"}
    return [dict(quote, stripe=colors[quote["dir"]], color=colors[quote["dir"]]) for quote in market_quotes(config)]


def markets_ticker_item(config: dict[str, Any]) -> dict[str, Any] | None:
    """Las cotizaciones como un elemento del ticker ("MERCADOS  MERVAL 2.848.945 ▲ 0,73 %  …"), si se pidió."""
    board = config["markets"]
    if not board["ticker"]:
        return None
    colors = {"up": board["up_color"], "down": board["down_color"], "flat": config["style"]["text_fg"]}
    quotes = [{"text": f"{quote['name']} {quote['price']}", "change": quote["change"], "color": colors[quote["dir"]]}
              for quote in market_quotes(config) if quote["price"]]
    if not quotes:
        return None
    return {"text": "", "source": board["ticker_label"] or MARKET_LABELS["title"][_lang_index(config)], "quotes": quotes}


def wxboard_ticker_item(config: dict[str, Any], today: datetime | None = None) -> dict[str, Any] | None:
    """El pronóstico como un elemento del ticker ("PRONÓSTICO  Córdoba Soleado 31° / 18°  Rosario …"), si se pidió.
    Usa las ciudades y el día de la placa de Pronóstico."""
    board = config["wxboard"]
    if not board["ticker"]:
        return None
    quotes = []
    for card in wxboard_cards(config, today):
        temps = " / ".join(value for value in (card["max"], card["min"]) if value)
        if not temps:
            continue   # todavía sin lectura para esa ciudad
        quotes.append({"text": " ".join(part for part in (card["name"], card["text"]) if part),
                       "change": temps, "color": board["max_color"]})
    if not quotes:
        return None
    return {"text": "", "source": board["ticker_label"] or WXBOARD_TICKER_LABEL[_lang_index(config)], "quotes": quotes}


def import_markets_background(source: Path, ffmpeg: str | None = None) -> dict[str, str]:
    """El fondo de la placa de bolsa: una imagen o un video (con su sonido, si se quiere)."""
    media = _import_media(source, MARKETS_DIR, ffmpeg)
    if media["kind"] == "image" and Path(media["media"]).suffix.lower() not in WXBOARD_PHOTO_EXT:
        raise ValueError(f"Formato no compatible: {Path(source).suffix}")
    return {"background": media["media"], "background_kind": media["kind"], "background_name": media["media_name"]}


def import_ticker_skin(source: Path, ffmpeg: str | None = None) -> dict[str, str]:
    """El diseño propio del ticker: una imagen o un video (un MOV o WebM con transparencia la conserva)."""
    media = _import_media(source, SKIN_DIR, ffmpeg)
    if media["kind"] == "image" and Path(media["media"]).suffix.lower() not in WXBOARD_PHOTO_EXT:
        raise ValueError(f"Formato no compatible: {Path(source).suffix}")
    return {"skin": media["media"], "skin_kind": media["kind"], "skin_name": media["media_name"]}


def prune_ticker_skin(config: dict[str, Any]) -> None:
    """Borra de ticker_skin/ lo que ya no usa el diseño."""
    try:
        files = list(SKIN_DIR.iterdir())
    except OSError:
        return
    for path in files:
        if path.is_file() and path.name != config["style"]["skin"]:
            try:
                path.unlink()
            except OSError:
                pass


def prune_markets_media(config: dict[str, Any]) -> None:
    """Borra de bolsa/ lo que ya no usa el fondo."""
    try:
        files = list(MARKETS_DIR.iterdir())
    except OSError:
        return
    for path in files:
        if path.is_file() and path.name != config["markets"]["background"]:
            try:
                path.unlink()
            except OSError:
                pass


def markets_due(config: dict[str, Any], program: dict[str, Any] | None, now: datetime | None = None) -> dict[str, Any] | None:
    return board_due(config["markets"], program, now)


def markets_payload(config: dict[str, Any]) -> dict[str, Any] | None:
    board = config["markets"]
    if not board["enabled"]:
        return None
    payload = {key: board[key] for key in ("font", "title_size", "card_bg", "card_text", "title_bg", "title_text", "up_color",
                                           "down_color", "card_opacity", "box", "audio", "volume", "hide_graphics", "ms",
                                           "page_seconds")}
    payload.update(kind="markets", title=markets_title(config), cards=markets_cards(config), per_page=WXBOARD_PER_PAGE,
                   bg={"src": "bolsa/" + board["background"], "kind": board["background_kind"]} if board["background"] else None)
    return payload


# ----------------------------------------------------------------- títulos

def clean_program_name(name: Any, max_chars: int = 42) -> str:
    """Nombre de archivo -> texto de título, con el mismo criterio que Schedule:
    sin carpeta ni extensión, sin marcas de PARTE N ni (CONTINÚA)."""
    value = str(name or "").replace("\\", "/").rsplit("/", 1)[-1]
    if re.search(r"\.\w{2,5}$", value):
        value = value.rsplit(".", 1)[0]
    value = re.sub(r"\s*\|\s*\d{2}:\d{2}:\d{2}\s+PARTE\s+\d+\s*$", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+PARTE\s+\d+\s*$", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\s*\(CONTINÚA\)\s*$", "", value, flags=re.IGNORECASE)
    value = " ".join(value.replace("_", " ").split())
    if len(value) > max_chars:
        value = value[:max_chars - 1].rstrip() + "…"
    return value


_LAST_START: tuple[str, int] = ("", 0)
# Filas que el generador de Schedule pone en vez de cortar un programa (schedule_generator.WEATHER_MAP_NAMES):
# mientras Playout emite una, el mapa de clima está al aire. No llevan título ni se anuncian.
WXMAP_ROW_NAMES = ("mapa de clima", "weather map", "mapa do tempo")


def is_wxmap_row(item: dict[str, Any] | None) -> bool:
    item = item or {}
    return (str(item.get("tipo") or "").upper() in TITLE_TYPES
            and str(item.get("nombre") or "").strip().casefold() in WXMAP_ROW_NAMES)


ACTIVE_LIST = 1   # lista del Playout que sigue Titles (la fija la ventana con set_active_list)


def set_active_list(number: int) -> None:
    global ACTIVE_LIST
    ACTIVE_LIST = number if number in (1, 2, 3, 4) else 1


def playout_status_file() -> Path:
    """Estado de Playout de la lista que sigue Titles (las 2-4 las escribe la multilista)."""
    if ACTIVE_LIST == 1:
        return PLAYOUT_STATUS_FILE
    return PLAYOUT_STATUS_FILE.with_name(f"playout_status_lista{ACTIVE_LIST}.json")


# Cada lista del Playout tiene su propio Titles (logo, diseño, títulos, programaciones…) en su
# carpeta, con su input y sus puertos: corre en su propio proceso y las cuatro salen a la vez.
BASE_TITLES_DIR = TITLES_DIR
LIST_PORTS = {2: range(8740, 8750), 3: range(8750, 8760), 4: range(8730, 8740)}   # la 1 sigue en 8770-8779
_LIST_SKIP = {"lista2", "lista3", "lista4", "ui"}


def list_folder(number: int) -> Path:
    return BASE_TITLES_DIR if number == 1 else BASE_TITLES_DIR / f"lista{number}"


def list_input_name(number: int) -> str:
    return DEFAULT_INPUT_NAME if number == 1 else f"{DEFAULT_INPUT_NAME} L{number}"


def list_exists(number: int) -> bool:
    return (list_folder(number) / "titles_config.json").is_file()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def create_list(number: int, on_air: bool = False) -> Path:
    """La primera vez, la lista arranca como copia de la lista 1 (con su propio input)."""
    folder = list_folder(number)
    if number == 1 or list_exists(number):
        return folder
    folder.mkdir(parents=True, exist_ok=True)
    for item in BASE_TITLES_DIR.iterdir():
        if item.name in _LIST_SKIP or item.suffix == ".tmp":
            continue
        try:
            if item.is_dir():
                shutil.copytree(item, folder / item.name, dirs_exist_ok=True)
            elif item.name != "titles_config.json":
                shutil.copy2(item, folder / item.name)
        except OSError:
            pass
    raw = _read_json(BASE_TITLES_DIR / "titles_config.json")
    if raw.get("input_name") in (None, "", DEFAULT_INPUT_NAME):
        raw["input_name"] = list_input_name(number)
    raw.update(lista=number, on_air=on_air, vmix_url="")
    _atomic_write(folder / "titles_config.json", json.dumps(normalize_config(raw), ensure_ascii=False, indent=2))
    return folder


def split_old_list_choice() -> None:
    """Antes había un solo Titles con "SALE POR: LISTA N". Si quedó eligiendo otra lista, lo
    que el operador armó pasa a esa lista (al aire si estaba) y la lista 1 vuelve a ser la 1."""
    path = BASE_TITLES_DIR / "titles_config.json"
    raw = _read_json(path)
    number = raw.get("lista")
    if not isinstance(number, int) or number == 1:
        return
    if number in (2, 3, 4):
        create_list(number, on_air=bool(raw.get("on_air")))
    raw.update(lista=1, on_air=False)
    _atomic_write(path, json.dumps(normalize_config(raw), ensure_ascii=False, indent=2))


def use_list(number: int) -> None:
    """Este proceso es el Titles de esa lista (se llama una vez, antes de cargar la configuración)."""
    if number in (2, 3, 4):
        create_list(number)
        use_folder(list_folder(number), list_input_name(number), LIST_PORTS[number])
    else:
        number = 1
        split_old_list_choice()
    set_active_list(number)


def read_playout(now: datetime | None = None, max_age: float = 20.0) -> dict[str, Any] | None:
    """Programa al aire y siguiente según Playout, o None si Playout no está
    emitiendo. Lee un archivo local; no hay red de por medio."""
    global _LAST_START
    try:
        status = json.loads(playout_status_file().read_text(encoding="utf-8"))
        updated = datetime.fromisoformat(status["updated_at"])
    except Exception:
        return None
    now = now or datetime.now()
    if status.get("estado_motor") != "AL_AIRE" or abs((now - updated).total_seconds()) > max_age:
        return None
    current, following = status.get("current_item") or {}, status.get("next_item") or {}
    # Relleno manual sin gráficos: como una tanda (Titles no repone su overlay ni anuncia nada).
    relleno_sin_graficos = status.get("relleno_al_aire") and not status.get("relleno_graficos", True)
    if relleno_sin_graficos or str(current.get("tipo") or "").upper() not in TITLE_TYPES:
        return {"key": "", "now": "", "next": "", "started_ms": 0, "ends_ms": 0, "resumed": False}
    key = f"{current.get('id')}|{current.get('nombre')}|{current.get('seek')}"
    started = int((updated.timestamp() - int(status.get("transcurrido") or 0)) * 1000)
    # "transcurrido" viene en segundos enteros: sin esto el inicio bailaría un segundo en cada lectura.
    if _LAST_START[0] == key and abs(_LAST_START[1] - started) < 3000:
        started = _LAST_START[1]
    _LAST_START = (key, started)
    duration = int(status.get("duracion") or 0)   # segundos del tramo al aire
    now_name = str(current.get("nombre") or current.get("path") or "")
    # Si lo que sigue es una tanda, se anuncia el programa o vivo que viene después (Playout lo informa en next_program).
    upcoming = status.get("next_program") or following
    next_name = str(upcoming.get("nombre") or "") if str(upcoming.get("tipo") or "").upper() in TITLE_TYPES else ""
    if is_wxmap_row(upcoming):
        next_name = ""
    # Después de la tanda puede seguir este mismo programa (otro tramo): se anuncia con otra frase.
    same = bool(next_name) and clean_program_name(next_name, 200).casefold() == clean_program_name(now_name, 200).casefold()
    return {"key": key, "now": now_name,
            "next": next_name, "next_same": same,
            "started_ms": started, "ends_ms": started + duration * 1000 if duration > 0 else 0,
            "resumed": int(current.get("seek") or 0) > 0,
            # Mapa de clima del generador: sigue al aire mientras la fila siguiente también sea de mapa.
            "wxmap_row": is_wxmap_row(current), "wxmap_next": is_wxmap_row(following)}


PROGRAM_CHANGE_BEFORE_MS = 3000    # antes del final del tramo
PROGRAM_CHANGE_AFTER_MS = 15000    # después: el estado de Playout llega unos segundos tarde


def program_changing(program: dict[str, Any] | None, now: datetime | None = None) -> bool:
    """True cerca del final del tramo que informa Playout: el cambio (a una tanda, por ejemplo)
    está por llegar o ya pasó y el estado todavía no lo dice. Ahí Titles no repone el ticker
    ni tira la L, porque lo haría sobre lo que Playout ya está sacando."""
    ends = (program or {}).get("ends_ms") or 0
    if not ends:
        return False
    now_ms = (now or datetime.now()).timestamp() * 1000
    return ends - PROGRAM_CHANGE_BEFORE_MS <= now_ms <= ends + PROGRAM_CHANGE_AFTER_MS


_PROGRAM: dict[str, Any] | None = None
_TITLE_TRIGGER = ""


def break_on_air(now: datetime | None = None, max_age: float = 10.0) -> bool:
    """True mientras TopoPro Break tiene una tanda al aire. Break renueva el archivo
    cada segundo: uno viejo (Break cerrado a mitad de tanda) no cuenta."""
    try:
        status = json.loads(BREAK_STATUS_FILE.read_text(encoding="utf-8"))
        updated = datetime.fromisoformat(status["updated_at"])
    except Exception:
        return False
    try:
        lista = int(status.get("lista") or 1)
    except (TypeError, ValueError):
        lista = 1
    if lista != ACTIVE_LIST:
        return False   # la tanda es de otra lista: no frena los gráficos de ésta
    return bool(status.get("al_aire")) and abs(((now or datetime.now()) - updated).total_seconds()) <= max_age


def set_program(program: dict[str, Any] | None) -> bool:
    """Guarda qué hay al aire; devuelve True si cambió (hay que reescribir la salida)."""
    global _PROGRAM
    if program == _PROGRAM:
        return False
    _PROGRAM = program
    return True


def trigger_title() -> None:
    """El operador pidió mostrar el título ahora."""
    global _TITLE_TRIGGER
    _TITLE_TRIGGER = datetime.now().isoformat()


def title_payload(config: dict[str, Any], program: dict[str, Any] | None) -> dict[str, Any] | None:
    title = config["title"]
    if not title["enabled"]:
        return None
    program = program or {}
    custom = title["custom_name"]
    now_name = custom or clean_program_name(program.get("now"), title["max_chars"])
    next_name = clean_program_name(program.get("next"), title["max_chars"])
    payload = {key: title[key] for key in ("preset", "x", "y", "phrase_below", "uppercase", "mode", "delay", "duration", "animation",
                                           "font", "name_size", "phrase_size", "name_fg", "name_bg", "phrase_fg", "phrase_bg",
                                           "accent", "opacity", "now_phrases", "next_phrases",
                                           "next_anchor", "next_delay", "next_duration")}
    if program.get("next_same"):
        # "A continuación" no corresponde si vuelve lo mismo: va "Ya volvemos con", o nada si no hay frases.
        payload["next_phrases"] = title["same_phrases"]
        if not title["same_phrases"]:
            next_name = ""
    payload.update(repeat=title["repeat_minutes"], now=now_name if title["show_now"] else "", next=next_name if title["show_next"] else "",
                   key=(f"fijo:{custom}|" if custom else "") + str(program.get("key") or ""), started=int(program.get("started_ms") or 0),
                   ends=int(program.get("ends_ms") or 0),
                   skip=bool(program.get("resumed")) and not title["after_break"] and not custom, trigger=_TITLE_TRIGGER,
                   show_now=title["show_now"], show_next=title["show_next"],
                   next_look=None if title["next_same_look"] else dict(title["next_look"]))
    return payload


_FREE_FIRE: dict[str, str] | None = None
_FREE_HIDE = ""
# Pueden estar varios al aire a la vez: la página recibe las últimas órdenes (cada una con su token) y
# hace las que todavía no vio. Así dos títulos tirados entre una lectura y la siguiente salen los dos.
MAX_PAGE_EVENTS = 40
_FREE_EVENTS: list[dict[str, Any]] = []


def _page_event(events: list[dict[str, Any]], **data: Any) -> str:
    token = datetime.now().isoformat() + uuid.uuid4().hex[:6]
    events.append(dict(data, token=token))
    del events[:-MAX_PAGE_EVENTS]
    return token


def fire_free(item_id: str) -> None:
    """El operador tiró un título libre al aire. Los otros que estén en pantalla siguen; si ese mismo ya
    estaba, vuelve a entrar."""
    global _FREE_FIRE
    _FREE_FIRE = {"id": str(item_id), "token": _page_event(_FREE_EVENTS, action="fire", id=str(item_id))}


def hide_free(item_id: str = "") -> None:
    """El operador sacó un título libre (sin id: todos los que estaban en pantalla)."""
    global _FREE_HIDE
    _FREE_HIDE = _page_event(_FREE_EVENTS, action="hide", id=str(item_id or ""))


def free_schedule_for(config: dict[str, Any], program: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Las entradas de la programación que corresponden al bloque al aire."""
    free = config["free"]
    program = program or {}
    if not free["schedule_enabled"] or not program.get("key") or not program.get("started_ms"):
        return []
    name = clean_program_name(program.get("now"), 200).casefold()
    return [entry for entry in free["schedule"] if not entry["match"] or entry["match"].casefold() in name]


def free_payload(config: dict[str, Any], program: dict[str, Any] | None) -> dict[str, Any]:
    program = program or {}
    return {"items": {item["id"]: item for item in config["free"]["items"]},
            "schedule": free_schedule_for(config, program),
            "key": str(program.get("key") or ""), "started": int(program.get("started_ms") or 0),
            "ends": int(program.get("ends_ms") or 0), "fire": _FREE_FIRE, "hide": _FREE_HIDE, "events": list(_FREE_EVENTS)}


# ------------------------------------------------------- publicidad en L

def lbar_label(item: dict[str, Any]) -> str:
    return item["name"] or Path(item["source"]).stem or item["source"]


def lbar_due(config: dict[str, Any], program: dict[str, Any] | None, now: datetime | None = None) -> dict[str, Any] | None:
    """La publicidad en L que la programación quiere al aire ahora, o None.

    Devuelve {"key", "item", "start", "until"} (timestamps). key distingue cada salida: la misma
    fila mañana, o en otro bloque, es otra. Si se pisan dos, gana la que empezó último."""
    return schedule_due(config["lbar"], program, now, lambda item: bool(item["source"]))


def schedule_due(section: dict[str, Any], program: dict[str, Any] | None, now: datetime | None,
                 usable) -> dict[str, Any] | None:
    """Lo que una programación (la de la L o la del zoom) quiere al aire ahora; ver lbar_due."""
    if not section["schedule_enabled"]:
        return None
    now = now or datetime.now()
    stamp = now.timestamp()
    items = {item["id"]: item for item in section["items"]}
    program = program or {}
    name = clean_program_name(program.get("now"), 200).casefold()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    best = None
    for entry in section["schedule"]:
        item = items.get(entry["item"])
        if item is None or not usable(item):
            continue
        if entry["mode"] == "block":
            if not program.get("key") or not program.get("started_ms"):
                continue
            if entry["match"] and entry["match"].casefold() not in name:
                continue
            starts = [program["started_ms"] / 1000 + entry["at"]]
            tag = program["key"]
        else:
            # Ayer también: una que arrancó antes de medianoche puede seguir al aire.
            days = [midnight - timedelta(days=back) for back in (1, 0)]
            starts = [(day + timedelta(seconds=entry["at"])).timestamp() for day in days
                      if not entry["days"] or day.weekday() in entry["days"]]
            tag = ""
        length = entry["duration"] or item["duration"]
        for start in starts:
            if start <= stamp < start + length and (best is None or start > best["start"]):
                best = {"key": f"{entry['mode']}|{item['id']}|{entry['at']}|{int(start)}|{tag}",
                        "item": item, "start": start, "until": start + length}
    return best


def lbar_params(item: dict[str, Any], remote: bool = False) -> dict[str, Any]:
    """Parámetros de LBarIn para el motor: archivo, esquina de la L, tamaño del programa y animación.
    Si el motor está en otra PC, el archivo va por la carpeta compartida (\\\\IP\\compartida\\...)."""
    source = item["source"]
    if remote and "://" not in source:
        from topopro_red import ruta_red
        source = ruta_red(source)
    return {"Value": source, "Position": item["position"], "Size": item["size"], "Duration": item["ms"]}


def lbar_rect(item: dict[str, Any]) -> dict[str, int]:
    """Recuadro del programa con la L puesta (en 1920x1080): achicado hacia la esquina contraria a la L,
    igual que lo hacen el motor de TopoPro y el puente de OBS."""
    size = max(40, min(95, int(item["size"]))) / 100
    w, h = round(1920 * size), round(1080 * size)
    return {"x": 1920 - w if item["position"] in ("bl", "tl") else 0,
            "y": 1080 - h if item["position"] in ("tr", "tl") else 0, "w": w, "h": h}


def stage_lbar_media(source: str, ffmpeg: str | None = None) -> dict[str, str]:
    """Deja la publicidad de la L en lbar/ para que la página de vMix la muestre: las imágenes que el
    navegador abre, tal cual; los videos a WebM y las demás imágenes (TGA, TIFF) a PNG. El nombre sale
    del archivo y su fecha: la misma publicidad no se vuelve a convertir. Devuelve {"src", "kind"}."""
    path = Path(source)
    stat = path.stat()
    stem = hashlib.sha1(f"{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}".encode("utf-8")).hexdigest()[:16]
    suffix = path.suffix.lower()
    if suffix in LOGO_IMAGE_EXT:
        kind, target = "image", LBAR_DIR / (stem + suffix)
    elif suffix in AD_SOURCE_EXT:
        kind, target = "video", LBAR_DIR / (stem + ".webm")
    else:
        kind, target = "image", LBAR_DIR / (stem + ".png")
    if not target.is_file():
        LBAR_DIR.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name("tmp_" + target.name)
        if suffix in LOGO_IMAGE_EXT or suffix == ".webm":
            shutil.copyfile(path, temporary)
        else:
            ffmpeg = ffmpeg if ffmpeg is not None else find_ffmpeg()
            if not ffmpeg:
                raise ValueError("Falta ffmpeg (bin\\ffmpeg.exe de la suite) para preparar la publicidad en L")
            if kind == "video":
                convert_to_webm(path, temporary, ffmpeg)
            else:
                subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(path), "-frames:v", "1", "-f", "image2",
                                "-c:v", "png", str(temporary)], check=True, capture_output=True, timeout=120,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        os.replace(temporary, target)
    # Sólo queda la que está al aire (y la anterior, por si la página todavía la está soltando).
    keep = {target.name}
    olds = sorted((f for f in LBAR_DIR.iterdir() if f.is_file() and f.name not in keep),
                  key=lambda f: f.stat().st_mtime, reverse=True)
    for old in olds[1:]:
        try:
            old.unlink()
        except OSError:
            pass
    os.utime(target)
    return {"src": "lbar/" + target.name, "kind": kind}


# -------------------------------------------------------------------- zoom

def zoom_label(item: dict[str, Any]) -> str:
    return item["name"] or item["ref"] or item["input"] or Path(item["source_name"]).stem or item["text"][:40]


def zoom_usable(item: dict[str, Any]) -> bool:
    if item["kind"] == "text":
        return bool(item["text"])
    if item["kind"] == "input":
        return bool(item["input"])
    return bool(item["files"])


def zoom_due(config: dict[str, Any], program: dict[str, Any] | None, now: datetime | None = None) -> dict[str, Any] | None:
    """El contenido de zoom que la programación quiere al aire ahora (como lbar_due)."""
    return schedule_due(config["zoom"], program, now, zoom_usable)


def zoom_frame(rect: dict[str, int], fit: str = "fill") -> tuple[float, float, float]:
    """(zoom, pan x, pan y) que lleva el programa al hueco, con la convención de vMix: zoom 1 = pantalla
    completa; pan ±1 corre el centro media pantalla (pan y positivo = hacia arriba)."""
    scale = (max if fit == "fill" else min)(rect["w"] / 1920, rect["h"] / 1080)
    center_x, center_y = rect["x"] + rect["w"] / 2, rect["y"] + rect["h"] / 2
    return round(scale, 4), round((center_x - 960) / 960, 4), round((540 - center_y) / 540, 4)


FULL_FRAME = (1.0, 0.0, 0.0)


def zoom_steps(start: tuple[float, float, float], end: tuple[float, float, float], ms: int,
               frame_ms: int = 40) -> list[tuple[float, float, float]]:
    """Cuadros intermedios de la animación (entra y sale suave); el último es end."""
    count = max(1, int(ms / frame_ms))
    frames = []
    for step in range(1, count + 1):
        t = step / count
        t = t * t * (3 - 2 * t)
        frames.append(tuple(round(a + (b - a) * t, 4) for a, b in zip(start, end)))
    return frames


def set_input_frame(vmix: "VMix", input_key: str, frame: tuple[float, float, float],
                    previous: tuple[float, float, float] | None = None) -> None:
    """Zoom y paneo del input; con previous, sólo lo que cambió (menos órdenes por cuadro). Las del mismo
    cuadro van juntas (ver VMix.functions) para que vMix no aplique el zoom y el paneo en cuadros distintos."""
    set_frame = getattr(vmix, "set_frame", None)
    if set_frame is not None:
        set_frame(input_key, frame, previous)
        return
    for name, value, before in zip(("SetZoom", "SetPanX", "SetPanY"), frame, previous or (None, None, None)):
        if before is None or f"{value:.4f}" != f"{before:.4f}":
            vmix.function(name, Input=input_key, Value=f"{value:.4f}")


def zoom_animate(vmix: "VMix", input_key: str, start: tuple[float, float, float], end: tuple[float, float, float],
                 ms: int, sleep=time.sleep, frame_ms: int = 20, clock=time.monotonic) -> None:
    """Lleva el input de un cuadro al otro en ms (0 = directo). Cada cuadro sale del reloj: si vMix
    tarda en contestar se saltea uno en vez de estirar la animación (así no va a los saltos)."""
    if ms <= 0:
        set_input_frame(vmix, input_key, end)
        return
    begin, sent = clock(), None
    while True:
        tick = clock()
        t = min(1.0, (tick - begin) * 1000 / ms)
        eased = t * t * (3 - 2 * t)  # entra y sale suave
        frame = tuple(round(a + (b - a) * eased, 4) for a, b in zip(start, end))
        set_input_frame(vmix, input_key, frame, sent)
        sent = frame
        if t >= 1.0:
            return
        sleep(max(0.0, tick + frame_ms / 1000 - clock()))


def enable_page_audio(config: dict[str, Any]) -> None:
    """vMix crea el input Web Browser con el sonido apagado: la publicidad con sonido se veía en
    el input pero no salía al aire. Lo prende y lo manda al Master (en OBS ya suena solo)."""
    vmix = VMix(vmix_url(config))
    vmix.function("AudioOn", Input=config["input_name"])
    for name, extra in (("AudioAutoOff", {}), ("AudioBusOn", {"Value": "M"})):
        try:
            vmix.function(name, Input=config["input_name"], **extra)
        except RuntimeError:
            pass   # el puente de OBS no las tiene: ahí la fuente del navegador ya suena


def zoom_target(state: dict[str, Any], config: dict[str, Any]) -> str | None:
    """El input al aire que achica el zoom (no el de la página de Titles)."""
    active = state.get("active")
    if not active or active["title"].casefold() == config["input_name"].casefold():
        return None
    return active["key"] or active["number"] or None


def import_zoom_media(sources: list[Path], ffmpeg: str | None = None) -> dict[str, Any]:
    """Copia a zoom/ lo que eligió el operador: una imagen, varias (o una carpeta) como secuencia,
    o un video (pasado a WebM, como la publicidad con video). Devuelve kind/files/source_name."""
    sources = [Path(s) for s in sources]
    if len(sources) == 1 and sources[0].is_dir():
        folder = sources[0]
        sources = sorted((f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in ZOOM_IMAGE_EXT),
                         key=lambda f: natural_key(f.name))
        if not sources:
            raise ValueError("La carpeta no tiene imágenes compatibles")
        name = folder.name
    else:
        sources = sorted(sources, key=lambda f: natural_key(f.name))
        name = sources[0].name if len(sources) == 1 else sources[0].parent.name
    if not sources:
        raise ValueError("No se eligió ningún archivo")
    if len(sources) > MAX_ZOOM_FILES:
        raise ValueError(f"Son {len(sources)} imágenes; el máximo es {MAX_ZOOM_FILES}")
    ZOOM_DIR.mkdir(parents=True, exist_ok=True)
    stem = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    if len(sources) == 1 and sources[0].suffix.lower() not in ZOOM_IMAGE_EXT:
        source = sources[0]
        if source.suffix.lower() not in AD_SOURCE_EXT:
            raise ValueError(f"Formato no compatible: {source.suffix or source.name}")
        target = stem + ".webm"
        if source.suffix.lower() == ".webm":
            shutil.copyfile(source, ZOOM_DIR / target)
        else:
            ffmpeg = ffmpeg if ffmpeg is not None else find_ffmpeg()
            if not ffmpeg:
                raise ValueError("Falta ffmpeg (bin\\ffmpeg.exe de la suite) para pasar el video a WebM")
            convert_to_webm(source, ZOOM_DIR / target, ffmpeg)
        return {"kind": "video", "files": [target], "source_name": name}
    if any(s.suffix.lower() not in ZOOM_IMAGE_EXT for s in sources):
        raise ValueError("Una secuencia sólo puede tener imágenes")
    files = []
    for index, source in enumerate(sources):
        target = f"{stem}_{index:04d}{source.suffix.lower()}"
        shutil.copyfile(source, ZOOM_DIR / target)
        files.append(target)
    return {"kind": "sequence" if len(files) > 1 else "image", "files": files, "source_name": name}


def import_zoom_background(source: Path, ffmpeg: str | None = None) -> dict[str, str]:
    """El fondo propio del zoom: una imagen (PNG/JPG de 1920x1080) o un video."""
    media = import_zoom_media([Path(source)], ffmpeg)
    if media["kind"] == "sequence":
        raise ValueError("El fondo es una sola imagen o un video")
    return {"background": media["files"][0], "background_kind": media["kind"], "background_name": media["source_name"]}


def prune_zoom_media(config: dict[str, Any]) -> None:
    """Borra de zoom/ lo que ya no usa ningún contenido ni el fondo."""
    zoom = config["zoom"]
    used = {name for item in zoom["items"] for name in item["files"]} | {zoom["background"]}
    try:
        files = list(ZOOM_DIR.iterdir())
    except OSError:
        return
    for path in files:
        if path.is_file() and path.name not in used:
            try:
                path.unlink()
            except OSError:
                pass


def zoom_payload(config: dict[str, Any], state: dict[str, Any] | None) -> dict[str, Any]:
    """Lo que lee la página para el zoom. state: {"on", "item", "index"} o None (fuera del aire)."""
    zoom = config["zoom"]
    items = {item["id"]: item for item in zoom["items"]}
    handoff = bool(state and state.get("on") and state.get("item") == HANDOFF_ITEM)
    item = items.get((state or {}).get("item"))
    on = bool(state and state.get("on") and (item or handoff))
    payload = {key: zoom[key] for key in ("content", "program", "ms", "radius", "hide_graphics", "font", "text_size",
                                          "text_fg", "ref_fg", "box_bg", "box_opacity")}
    payload.update(on=on, background={"src": "zoom/" + zoom["background"], "kind": zoom["background_kind"]} if zoom["background"] else None,
                   # En el empalme los dos van en overlays arriba de la página: sólo el fondo, sin hueco.
                   hole=not handoff)
    lbar = None
    if state and state.get("lbar"):
        # Al aire, o saliendo: al sacar la L la página se va con SU fondo y SU hueco. Antes, al salir, tomaba el
        # fondo y el recuadro del zoom y se veía un cuadro del zoom mientras se desvanecía.
        if (state.get("on") and state.get("item") == LBAR_ITEM) or not state.get("on"):
            lbar = state["lbar"]
    if lbar:
        # La L en vMix: la publicidad de fondo y el hueco del programa en su esquina, sin recuadro de contenido.
        # Los gráficos de la página (ticker, logo, clima) no se pueden achicar con el programa: se ocultan.
        payload.update(on=bool(state.get("on")), program=dict(lbar["rect"]), content={"x": 0, "y": 0, "w": 0, "h": 0}, radius=0,
                       ms=int(lbar["ms"]), hide_graphics=True, background={"src": lbar["src"], "kind": lbar["kind"]},
                       hole=True, index=0,
                       item={"id": LBAR_ITEM, "kind": "lbar", "src": [], "ref": "", "text": "", "audio": False, "loop": False})
        return payload
    if handoff:
        payload["item"] = {"id": HANDOFF_ITEM, "kind": "handoff", "src": [], "ref": "", "text": "", "audio": False, "loop": False}
        payload["index"] = 0
    elif on and item["kind"] == "input":
        # El input lo pone el mezclador (overlay arriba de la página): el recuadro queda vacío.
        payload["item"] = {"id": item["id"], "kind": "input", "src": [], "ref": "", "text": "", "audio": False, "loop": False}
        payload["index"] = 0
    elif on:
        count = len(item["files"]) if item["kind"] == "sequence" else 1
        payload["item"] = {"id": item["id"], "kind": item["kind"], "src": ["zoom/" + name for name in item["files"]],
                           "ref": item["ref"], "text": item["text"], "audio": item["audio"], "loop": item["loop"]}
        payload["index"] = max(0, min(int(state.get("index") or 0), count - 1))
    return payload


def write_handoff(config: dict[str, Any], now: float | None = None) -> None:
    """Le dice a Playout si el empalme está activo. Titles lo renueva mientras está abierto:
    si se cierra, Playout deja de adelantar el cambio (y no se pierden los créditos)."""
    zoom = config["zoom"]
    # El empalme es de la lista 1 de Playout: con otra lista elegida, Titles no está en ese vMix.
    enabled = zoom["handoff"] and int(config.get("lista") or 1) == 1
    _atomic_write(HANDOFF_FILE, json.dumps({"enabled": enabled, "seconds": zoom["handoff_seconds"],
                                            "updated": round(now or time.time(), 1)}))


def read_handoff(now: float | None = None, max_age: float = 5.0) -> dict[str, Any] | None:
    """El empalme que se acerca según Playout: {"segundos", "cambio", "saliente", "entrante", ...} o None."""
    if ACTIVE_LIST != 1:
        return None
    try:
        data = json.loads(PLAYOUT_STATUS_FILE.read_text(encoding="utf-8"))
        updated = datetime.fromisoformat(str(data.get("updated_at"))).timestamp()
    except (OSError, ValueError, TypeError):
        return None
    info = data.get("empalme")
    if not isinstance(info, dict) or (now or time.time()) - updated > max_age:
        return None
    try:
        return {"segundos": int(info["segundos"]), "cambio": float(info["cambio"]), "item": info.get("item"),
                "saliente": str(info.get("saliente") or ""), "entrante": str(info.get("entrante") or ""),
                "entrante_nombre": str(info.get("entrante_nombre") or "")}
    except (KeyError, TypeError, ValueError):
        return None


def find_input_key(state: dict[str, Any], name: str) -> str | None:
    """Key de un input por su nombre (o el nombre del archivo, sin carpeta), como lo carga Playout."""
    wanted = {name.casefold(), Path(name.replace("\\", "/")).name.casefold()}
    wanted.discard("")
    for item in state.get("inputs") or []:
        title = item["title"].casefold()
        if title in wanted or Path(title).stem in {Path(w).stem for w in wanted}:
            return item["key"] or item["number"]
    return None


def overlay_input(vmix: "VMix", number: int, input_key: str, frame: tuple[float, float, float]) -> None:
    """Pone un input en un overlay, ya ubicado (zoom y paneo) en su recuadro."""
    set_input_frame(vmix, input_key, frame)
    vmix.function(f"OverlayInput{number}In", Input=input_key)


def write_zoom(config: dict[str, Any], state: dict[str, Any] | None) -> dict[str, Any]:
    """Escribe zoom_data.js (la página lo lee cada 300 ms: las flechas se ven enseguida)."""
    payload = zoom_payload(config, state)
    _atomic_write(ZOOM_DATA_FILE, "window.TOPOPRO_ZOOM=" + json.dumps(payload, ensure_ascii=True) + ";\n")
    return payload


# ------------------------------------------------- publicidad con video

def ad_label(item: dict[str, Any]) -> str:
    return item["name"] or item["line1"] or Path(item["media_name"]).stem or item["media_name"]


def find_ffmpeg() -> str:
    """El ffmpeg de la suite (bin junto al programa o la instalación) o el del PATH."""
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    for candidate in (base / "bin" / "ffmpeg.exe", base / "ffmpeg.exe",
                      Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "TopoPro" / "bin" / "ffmpeg.exe"):
        if candidate.is_file():
            return str(candidate)
    return shutil.which("ffmpeg") or ""


def _has_alpha(source: Path, ffmpeg: str) -> bool:
    """True si el video trae transparencia (p. ej. un MOV ProRes 4444 o QuickTime Animation)."""
    ffprobe = Path(ffmpeg).with_name("ffprobe" + Path(ffmpeg).suffix)
    if not ffprobe.is_file():
        return False
    try:
        result = subprocess.run([str(ffprobe), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=pix_fmt",
                                 "-of", "default=nw=1:nk=1", str(source)], capture_output=True, text=True, timeout=30,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return False
    pix_fmt = result.stdout.strip().lower()
    return pix_fmt.startswith(("yuva", "rgba", "argb", "bgra", "abgr", "gbrap", "ya")) or pix_fmt == "pal8"


def convert_to_webm(source: Path, target: Path, ffmpeg: str) -> None:
    """Pasa un video a WebM VP9 + Opus (con alfa si el original la trae)."""
    alpha = _has_alpha(source, ffmpeg)
    command = [ffmpeg, "-y", "-v", "error", "-i", str(source), "-map", "0:v:0", "-map", "0:a:0?",
               "-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-deadline", "good", "-cpu-used", "4", "-row-mt", "1",
               "-pix_fmt", "yuva420p" if alpha else "yuv420p"]
    if alpha:
        command += ["-auto-alt-ref", "0"]
    command += ["-c:a", "libopus", "-b:a", "128k", str(target)]
    result = subprocess.run(command, capture_output=True, text=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode or not target.is_file() or not target.stat().st_size:
        try:
            target.unlink()
        except OSError:
            pass
        detail = (result.stderr or "").strip().splitlines()
        raise ValueError(f"ffmpeg no pudo convertir {source.name}: {detail[-1] if detail else result.returncode}")


def import_ad_media(source: Path, ffmpeg: str | None = None) -> dict[str, str]:
    """Copia el clip (o la imagen) a la carpeta de la página y devuelve media/kind/media_name.
    Un video que no es WebM se convierte (hace falta ffmpeg; la suite lo trae en bin)."""
    return _import_media(source, ADS_DIR, ffmpeg)


def prune_ad_media(config: dict[str, Any]) -> None:
    """Borra los clips que ya no usa ningún anuncio. vMix puede tener abierto uno: si no se deja, queda."""
    used = {item["media"] for item in config["ads"]["items"] if item["media"]}
    try:
        files = list(ADS_DIR.iterdir())
    except OSError:
        return
    for path in files:
        if path.is_file() and path.name not in used:
            try:
                path.unlink()
            except OSError:
                pass


_AD_PLAY: dict[str, Any] | None = None
_AD_HIDE = ""
_AD_EVENTS: list[dict[str, Any]] = []   # como los títulos libres: varios anuncios pueden estar al aire a la vez


def play_ad(item_id: str, seconds: int = 0, repeat: bool = True, replace: list[str] | tuple = ()) -> None:
    """Pide a la página que saque un anuncio. seconds 0 = su duración; repeat: respeta su "repetir".
    Los que estén al aire siguen, salvo los de "replace" (la rotación saca al anterior)."""
    global _AD_PLAY
    play = {"id": str(item_id), "seconds": int(seconds or 0), "repeat": bool(repeat),
            "replace": [str(other) for other in replace if other and str(other) != str(item_id)]}
    play["token"] = _page_event(_AD_EVENTS, action="play", **play)
    _AD_PLAY = play


def hide_ad(item_ids: list[str] | tuple | None = None) -> None:
    """Saca esos anuncios; sin ids, todos los que estén al aire."""
    global _AD_HIDE
    _AD_HIDE = _page_event(_AD_EVENTS, action="hide", ids=[str(item_id) for item_id in item_ids or ()])


def ads_payload(config: dict[str, Any]) -> dict[str, Any]:
    items = {item["id"]: dict(item, src="ads/" + item["media"]) for item in config["ads"]["items"] if item["media"]}
    return {"items": items, "play": _AD_PLAY, "hide": _AD_HIDE, "events": list(_AD_EVENTS)}


class AdPlanner:
    """Decide cuándo sale cada publicidad con video: a mano, por la programación (como la L) o en
    rotación. tick() se llama cada segundo y devuelve qué hacer ({"play": ...} o {"hide": True, "ids": [...]};
    sin "ids" son todos); la página hace el resto (entra, pasa el clip, sale y, si el anuncio repite, vuelve
    a entrar). Pueden estar varios al aire a la vez: uno nuevo no saca a los otros.

    Durante una tanda no sale nada programado ni de la rotación (la rotación espera a que termine);
    lo que se tira a mano sale igual."""

    GRACE = 20   # una salida programada que se pasó por menos de esto (la app estaba ocupada) sale igual

    def __init__(self, rng: Any = None):
        self.rng = rng or random.Random()
        self.played: dict[str, float] = {}   # salida programada -> cuándo tocaba (no se repite)
        self.manual: list[dict[str, Any]] = []   # los tirados a mano, en orden
        self.next_rotation: float | None = None
        self.rotation_index = 0
        self.last_rotated: str | None = None
        # Lo que puso al aire la programación o la rotación -> bloque al que pertenece (None: no depende del
        # bloque). Al cambiar de bloque salen los suyos; en una tanda, todos.
        self.auto: dict[str, str | None] = {}

    def fire(self, item_id: str) -> None:
        self.manual = [play for play in self.manual if play["id"] != str(item_id)]
        self.manual.append({"id": str(item_id), "seconds": 0, "repeat": True})

    def hide(self, item_id: str | None = None) -> dict[str, Any]:
        if item_id is None:
            self.manual, self.auto = [], {}
            return {"hide": True}
        item_id = str(item_id)
        self.manual = [play for play in self.manual if play["id"] != item_id]
        self.auto.pop(item_id, None)
        return {"hide": True, "ids": [item_id]}

    @staticmethod
    def pool(config: dict[str, Any]) -> list[dict[str, Any]]:
        return [item for item in config["ads"]["items"] if item["media"]]

    def due(self, config: dict[str, Any], program: dict[str, Any] | None, now: float):
        """(clave, fila, anuncio) de la salida programada que empieza ahora, o None."""
        ads = config["ads"]
        if not ads["schedule_enabled"]:
            return None
        items = {item["id"]: item for item in self.pool(config)}
        program = program or {}
        name = clean_program_name(program.get("now"), 200).casefold()
        moment = datetime.fromtimestamp(now)
        midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)
        for entry in ads["schedule"]:
            item = items.get(entry["item"])
            if item is None:
                continue
            if entry["mode"] == "block":
                if not program.get("key") or not program.get("started_ms"):
                    continue
                if entry["match"] and entry["match"].casefold() not in name:
                    continue
                starts, tag = [program["started_ms"] / 1000 + entry["at"]], str(program["key"])
            else:
                days = [midnight - timedelta(days=back) for back in (1, 0)]
                starts = [(day + timedelta(seconds=entry["at"])).timestamp() for day in days
                          if not entry["days"] or day.weekday() in entry["days"]]
                tag = ""
            for start in starts:
                key = f"{entry['mode']}|{item['id']}|{entry['at']}|{int(start)}|{tag}"
                if start <= now < start + self.GRACE and key not in self.played:
                    return key, entry, item
        return None

    def tick(self, config: dict[str, Any], program: dict[str, Any] | None, now: float, paused: bool = False) -> dict[str, Any] | None:
        self.played = {key: when for key, when in self.played.items() if when > now - 2 * 86400}
        if self.manual:
            play = self.manual.pop(0)
            self.auto.pop(play["id"], None)   # ahora es del operador: ni la tanda ni el cambio de bloque lo sacan
            return {"play": play}
        rotation = config["ads"]["rotation"]
        pool = [item for item in self.pool(config) if item["rotate"]]
        if not rotation["enabled"] or not pool:
            self.next_rotation = None
        elif self.next_rotation is None:
            self.next_rotation = now   # recién encendida: la primera sale ya
        due = self.due(config, program, now)
        if paused:
            if due:
                self.played[due[0]] = now   # la que tocaba durante la tanda se pierde
            if self.auto:
                ids, self.auto = list(self.auto), {}
                return {"hide": True, "ids": ids}
            return None
        block = str((program or {}).get("key") or "")
        stale = [item_id for item_id, owner in self.auto.items() if owner is not None and owner != block]
        if stale:
            for item_id in stale:
                del self.auto[item_id]
            return {"hide": True, "ids": stale}
        if due:
            key, entry, item = due
            self.played[key] = now
            self.auto[item["id"]] = block if entry["mode"] == "block" else None
            if self.next_rotation is not None:
                self.next_rotation = now + rotation["every"] * 60   # la rotación no la pisa
            return {"play": {"id": item["id"], "seconds": entry["duration"], "repeat": True}}
        if self.next_rotation is not None and now >= self.next_rotation:
            if rotation["order"] == "random":
                choices = [item for item in pool if item["id"] != self.last_rotated] or pool
                item = self.rng.choice(choices)
            else:
                item = pool[self.rotation_index % len(pool)]
                self.rotation_index += 1
            # La rotación es de a uno: el anterior, si sigue al aire, deja el lugar al que entra.
            previous = self.last_rotated if self.last_rotated != item["id"] and self.last_rotated in self.auto else None
            if previous:
                del self.auto[previous]
            self.last_rotated = item["id"]
            self.next_rotation = now + rotation["every"] * 60
            self.auto[item["id"]] = None
            play = {"id": item["id"], "seconds": 0, "repeat": False}
            if previous:
                play["replace"] = [previous]
            return {"play": play}
        return None


# -------------------------------------------------------------- versículos

def parse_verses(text: Any) -> list[dict[str, str]]:
    """Lista propia del operador. Una por línea: "Cita | Texto" (la cita es opcional).
    Las líneas que empiezan con # no salen."""
    verses: list[dict[str, str]] = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        ref, separator, body = line.partition("|")
        if not separator:
            ref, body = "", line
        body = " ".join(re.sub(r"<[^>]+>", " ", html.unescape(body)).split())[:600]
        ref = " ".join(re.sub(r"<[^>]+>", " ", html.unescape(ref)).split())[:60]
        if body:
            verses.append({"ref": ref, "text": body})
        if len(verses) >= MAX_VERSES:
            break
    return verses


def builtin_verses(lang: str) -> list[dict[str, str]]:
    return [{"ref": ref, "text": text} for ref, text in topopro_verses.VERSES.get(lang, topopro_verses.VERSES["es"])]


def verse_list(config: dict[str, Any]) -> dict[str, str] | None:
    """La lista propia que está elegida para salir (None si sale la incluida)."""
    verse = config["verse"]
    return next((item for item in verse["lists"] if item["id"] == verse["source"]), None)


def verse_items(config: dict[str, Any], source: str | None = None) -> list[dict[str, str]]:
    """Lo que tiene una lista (sin source, la elegida en "Sale al aire")."""
    verse = config["verse"]
    source = source or verse["source"]
    if source == "builtin":
        return builtin_verses(verse["lang"])
    own = next((item for item in verse["lists"] if item["id"] == source), None)
    return parse_verses(own["text"]) if own else []


def verse_due(config: dict[str, Any], program: dict[str, Any] | None, now: datetime | None = None) -> dict[str, Any] | None:
    """La lista que la programación quiere al aire ahora: {"key", "source", "start", "until"} o None.
    until es None en "mientras está el programa" (sale cuando cambia). Si se pisan dos, gana la que empezó último."""
    verse = config["verse"]
    if not verse["schedule_enabled"]:
        return None
    now = now or datetime.now()
    stamp = now.timestamp()
    program = program or {}
    name = clean_program_name(program.get("now"), 200).casefold()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    best = None
    for entry in verse["schedule"]:
        if entry["mode"] == "block":
            if not program.get("key") or not name or (entry["match"] and entry["match"].casefold() not in name):
                continue
            start = (program.get("started_ms") or 0) / 1000 or stamp
            candidates = [(start, None, str(program["key"]))]
        else:
            # Ayer también: de 22:00 a 02:00 pasa la medianoche. Desde = hasta: el día entero.
            length = (entry["until"] - entry["at"]) % 86400 or 86400
            days = [midnight - timedelta(days=back) for back in (1, 0)]
            candidates = [(start, start + length, "") for start in
                          ((day + timedelta(seconds=entry["at"])).timestamp() for day in days
                           if not entry["days"] or day.weekday() in entry["days"])]
        for start, until, tag in candidates:
            if start <= stamp and (until is None or stamp < until) and (best is None or start > best["start"]):
                best = {"key": f"{entry['mode']}|{entry['item']}|{entry['at']}|{int(start)}|{tag}",
                        "source": entry["item"], "start": start, "until": until}
    return best


_VERSE_SCHEDULED: dict[str, Any] | None = None


def set_verse_scheduled(due: dict[str, Any] | None) -> bool:
    """La salida programada que Titles quiere al aire ({"key", "source"} o None).
    Devuelve True si cambió (hay que reescribir la salida con write_output)."""
    global _VERSE_SCHEDULED
    state = {"key": str(due["key"]), "source": str(due["source"])} if due else None
    if state == _VERSE_SCHEDULED:
        return False
    _VERSE_SCHEDULED = state
    return True


def builtin_verses_text(lang: str) -> str:
    """La lista incluida en el mismo formato que la propia, para copiarla y editarla."""
    return "\n".join(f"{item['ref']} | {item['text']}" for item in builtin_verses(lang))


def verse_payload(config: dict[str, Any]) -> dict[str, Any] | None:
    verse, style = config["verse"], config["style"]
    if _VERSE_SCHEDULED:   # en el horario de una fila de la programación sale esa lista
        items = verse_items(config, _VERSE_SCHEDULED["source"])
    else:
        items = verse_items(config) if verse["enabled"] else []
    if not items:
        return None
    payload = {key: verse[key] for key in ("interval", "pause", "shuffle", "show_ref", "animated", "x", "y", "width", "size", "opacity")}
    # Mismos colores y letra que la barra: lleva los suyos para no depender de ella en la página.
    payload.update(items=items, bg=style["bar_bg"], fg=style["text_fg"], ref_fg=style["source_fg"], accent=style["label_bg"], font=style["font"])
    return payload


# -------------------------------------------------------------------- logo

def natural_key(name: str) -> list[Any]:
    """logo_2.png antes que logo_10.png."""
    return [int(part) if part.isdigit() else part.casefold() for part in re.split(r"(\d+)", name)]


def logo_sources(sources: list[Path]) -> tuple[str, list[Path], str]:
    """Clasifica lo que eligió el operador: (tipo, archivos en orden, nombre visible)."""
    sources = [Path(s) for s in sources]
    stills = LOGO_IMAGE_EXT | LOGO_CONVERT_EXT
    if len(sources) == 1 and sources[0].is_dir():
        frames = sorted((f for f in sources[0].iterdir() if f.is_file() and f.suffix.lower() in stills), key=lambda f: natural_key(f.name))
        if not frames:
            raise ValueError("La carpeta no tiene imágenes compatibles")
        name = sources[0].name
    elif len(sources) == 1:
        extension = sources[0].suffix.lower()
        if extension in LOGO_VIDEO_EXT:
            return "video", sources, sources[0].name
        if extension not in stills:
            raise ValueError(f"Formato no compatible: {extension or sources[0].name}")
        frames, name = sources, sources[0].name
    else:
        if not sources or any(s.suffix.lower() not in stills for s in sources):
            raise ValueError("Una secuencia sólo puede tener imágenes")
        frames = sorted(sources, key=lambda f: natural_key(f.name))
        name = frames[0].parent.name
    if len(frames) > MAX_SEQUENCE_FRAMES:
        raise ValueError(f"La secuencia tiene {len(frames)} cuadros; el máximo es {MAX_SEQUENCE_FRAMES}")
    return ("sequence" if len(frames) > 1 else "image"), frames, name


def import_logo(sources: list[Path], convert=None) -> dict[str, Any]:
    """Copia el logo a la carpeta del ticker (la página sólo lee de ahí) y
    devuelve kind/dir/files/name. convert(origen, destino_png) -> bool pasa a
    PNG los formatos que el navegador no abre (TGA, TIFF, ICO)."""
    kind, files, name = logo_sources(sources)
    folder = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    target = LOGO_DIR / folder
    target.mkdir(parents=True, exist_ok=True)
    names = []
    try:
        for index, source in enumerate(files):
            extension = source.suffix.lower()
            stem = f"{index:05d}" if kind == "sequence" else "logo"
            if extension in LOGO_CONVERT_EXT:
                if convert is None or not convert(source, target / (stem + ".png")):
                    raise ValueError(f"No se pudo convertir {source.name}")
                extension = ".png"
            else:
                shutil.copyfile(source, target / (stem + extension))
            names.append(stem + extension)
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise
    # Sólo se guarda el logo actual. vMix puede tener abierto el anterior: si no se deja borrar, queda.
    for old in LOGO_DIR.iterdir():
        if old.is_dir() and old != target:
            shutil.rmtree(old, ignore_errors=True)
    return {"kind": kind, "dir": f"logo/{folder}", "files": names, "name": name}


def logo_first_file(logo: dict[str, Any]) -> Path | None:
    return TITLES_DIR / logo["dir"] / logo["files"][0] if logo.get("files") else None


# ------------------------------------------------------------------ salida

def build_payload(config: dict[str, Any], headlines: list[dict[str, str]], weather: dict[str, Any] | None = None) -> dict[str, Any]:
    items = [{"text": m, "source": ""} for m in config.get("custom_messages", [])]
    items += [{"text": h["text"], "source": h.get("source", "")} for h in headlines]
    # Todo corre junto en la misma vuelta: primero la bolsa y el pronóstico (una vez por vuelta cada uno),
    # después los mensajes propios y los titulares de las fuentes RSS (alternando entre fuentes).
    extras = [item for item in (markets_ticker_item(config), wxboard_ticker_item(config)) if item]
    items[:0] = extras
    logo = config.get("logo") or {}
    return {"updated": datetime.now().isoformat(timespec="seconds"), "page": PAGE_VERSION, "apply": _APPLY_TOKEN,
            "style": dict(config["style"]), "items": items,
            "logo": {k: logo[k] for k in ("kind", "dir", "files", "position", "height", "margin", "x", "y", "fps", "loop", "opacity")} if logo.get("enabled") else None,
            "weather": weather_payload(config, weather), "cities": cities_payload(config), "clock": clock_payload(config), "title": title_payload(config, _PROGRAM),
            "verse": verse_payload(config), "free": free_payload(config, _PROGRAM), "ads": ads_payload(config),
            "wxboard": wxboard_payload(config), "markets": markets_payload(config)}


# Cambia cada vez que el operador hace algo (elige fuentes, toca Actualizar, edita).
# La página aplica esos cambios en el acto; las actualizaciones automáticas, en
# cambio, esperan a que termine la vuelta para no cortar un titular al aire.
_APPLY_TOKEN = datetime.now().isoformat()


def write_output(config: dict[str, Any], headlines: list[dict[str, str]], weather: dict[str, Any] | None = None,
                 apply_now: bool = False) -> dict[str, Any]:
    """Escribe los datos que lee la página; la página se regenera si cambió."""
    global _APPLY_TOKEN
    if apply_now:
        _APPLY_TOKEN = datetime.now().isoformat()
    payload = build_payload(config, headlines, weather or stored_weather(config))
    # ensure_ascii deja el archivo en ASCII puro: ningún titular puede romper el script.
    # Primero la página: los datos anuncian su versión y una página vieja se recarga al verla.
    try:
        current = PAGE_FILE.read_text(encoding="utf-8")
    except OSError:
        current = ""
    if current != PAGE_HTML:
        _atomic_write(PAGE_FILE, PAGE_HTML)
    _atomic_write(DATA_FILE, "window.TOPOPRO_TICKER=" + json.dumps(payload, ensure_ascii=True) + ";\n")
    return payload


def only_enabled(config: dict[str, Any], headlines: list[dict[str, str]]) -> list[dict[str, str]]:
    """Saca los titulares de fuentes que el operador destildó o quitó."""
    names = {feed["name"] for feed in config["feeds"] if feed.get("enabled")}
    return [h for h in headlines if h.get("source") in names]


def refresh(config: dict[str, Any], fetch=fetch_feed, weather_fetch=fetch_weather, apply_now: bool = False) -> dict[str, Any]:
    """Baja noticias y actualiza la salida. Sin red conserva los últimos titulares
    de las fuentes que siguen tildadas; sin fuentes tildadas no queda ninguno."""
    headlines, report = collect_headlines(config, fetch)
    stale = False
    if headlines:
        _atomic_write(CACHE_FILE, json.dumps({"updated": datetime.now().isoformat(timespec="seconds"), "items": headlines}, ensure_ascii=False))
    elif report:
        headlines = only_enabled(config, load_cache())
        stale = bool(headlines)
    weather = current_weather(config, weather_fetch)
    refresh_cities(config, weather_fetch)
    write_output(config, headlines, weather, apply_now)
    return {"headlines": headlines, "report": report, "stale": stale, "weather": weather}


def page_url(preview: bool = False) -> str:
    return PAGE_FILE.as_uri() + ("?preview=1" if preview else "")


# ------------------------------------------------- vMix en otra computadora
# Un vMix remoto no puede abrir un archivo de esta PC: ahí la página se la
# entrega la propia app por la red local. No interviene Core ni Cloud.

class _PageHandler(BaseHTTPRequestHandler):
    """Entrega sólo la página, sus datos, el logo y los clips de publicidad. Nada más de esta PC."""

    def do_GET(self):
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path).lstrip("/")
        if re.fullmatch(r"(ads|zoom|lbar|pronostico|bolsa|ticker_skin)/[\w\-]+\.\w+", path):
            self.send_media(TITLES_DIR / path)
            return
        data = None
        if path in ("ticker.html", "ticker_data.js", "zoom_data.js", "pronostico_state.js", "bolsa_state.js") or re.fullmatch(r"logo/[\w\-]+/[\w\-]+\.\w+", path):
            try:
                data = (TITLES_DIR / path).read_bytes()
            except OSError:
                data = None
        if data is None:
            self.send_error(404)
            return
        kind = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8"}.get(
            os.path.splitext(path)[1].lower()) or mimetypes.guess_type(path)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=3600" if path.startswith("logo/") else "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_media(self, path: Path) -> None:
        """Un clip puede pesar mucho: se manda por partes y respeta Range (el navegador pide
        pedazos para empezar rápido y para volver al principio cuando repite)."""
        try:
            size = path.stat().st_size
            handle = path.open("rb")
        except OSError:
            self.send_error(404)
            return
        with handle:
            start, end = 0, size - 1
            wanted = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
            if wanted and (wanted.group(1) or wanted.group(2)):
                if wanted.group(1):
                    start = int(wanted.group(1))
                    end = min(int(wanted.group(2)), size - 1) if wanted.group(2) else size - 1
                else:   # "bytes=-N": los últimos N
                    start = max(0, size - int(wanted.group(2)))
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(200)
            kind = {".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm", ".ogv": "video/ogg"}.get(path.suffix.lower())
            self.send_header("Content-Type", kind or mimetypes.guess_type(path.name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "max-age=3600")
            self.end_headers()
            handle.seek(start)
            remaining = end - start + 1
            try:
                while remaining > 0:
                    chunk = handle.read(min(256 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (ConnectionError, OSError):
                pass   # el navegador cortó (pidió otro pedazo): es normal

    def log_message(self, *_args):
        pass


_SERVER: ThreadingHTTPServer | None = None


def start_server() -> int:
    """Arranca (una sola vez) el servidor de la página y devuelve su puerto."""
    global _SERVER
    if _SERVER is not None:
        return _SERVER.server_address[1]
    for port in SERVE_PORTS:
        try:
            server = ThreadingHTTPServer(("0.0.0.0", port), _PageHandler)
        except OSError:
            continue
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True, name="titles-page").start()
        _SERVER = server
        return port
    raise OSError("No hay un puerto libre (8770 a 8779) para entregar la página a vMix")


def server_port() -> int:
    return _SERVER.server_address[1] if _SERVER is not None else 0


def vmix_host(config: dict[str, Any]) -> str:
    return (urllib.parse.urlparse(vmix_url(config)).hostname or "127.0.0.1").lower()


def vmix_is_remote(config: dict[str, Any]) -> bool:
    return vmix_host(config) not in ("127.0.0.1", "localhost", "::1")


def lan_ip(host: str) -> str:
    """IP de esta PC en la red por la que se llega a host."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect((host, 9))   # UDP: no manda nada, sólo elige la interfaz
            return probe.getsockname()[0]
    except OSError:
        return socket.gethostbyname(socket.gethostname())


def vmix_page_url(config: dict[str, Any]) -> str:
    """Dirección que tiene que abrir vMix: el archivo si está en esta PC, o por red si está en otra."""
    if vmix_is_remote(config) and server_port():
        return f"http://{lan_ip(vmix_host(config))}:{server_port()}/ticker.html"
    return page_url()


# -------------------------------------------------------------------- vMix

class VMix:
    def __init__(self, url: str, timeout: float = 2.5):
        self.url = url
        self.timeout = timeout
        self._conn: http.client.HTTPConnection | None = None   # una sola conexión: las animaciones van fluidas

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
        self._tcp_close()

    def __del__(self) -> None:
        self.close()

    def _get(self, params: dict[str, Any] | None = None) -> bytes:
        parts = urllib.parse.urlsplit(self.url)
        query = "&".join(q for q in (parts.query, urllib.parse.urlencode(params) if params else "") if q)
        path = (parts.path or "/") + ("?" + query if query else "")
        while True:
            reused = self._conn is not None
            if self._conn is None:
                kind = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
                self._conn = kind(parts.hostname or "127.0.0.1", parts.port, timeout=self.timeout)
            try:
                self._conn.request("GET", path)
                response = self._conn.getresponse()
                body = response.read()
            except (OSError, http.client.HTTPException) as exc:
                self._conn.close()
                self._conn = None
                if reused:
                    continue   # vMix cerró la conexión que quedó abierta: una vez más con una nueva
                raise ConnectionError(f"sin conexión con {self.url}") from exc
            if response.status >= 400:
                # vMix contesta 500 cuando el input o la función no existen.
                raise RuntimeError(f"vMix rechazó la orden (HTTP {response.status})")
            return body

    def inputs(self) -> list[dict[str, str]]:
        root = ET.fromstring(self._get())
        return [{
            "number": str(node.get("number") or ""),
            "key": str(node.get("key") or ""),
            "title": str(node.get("title") or node.get("shortTitle") or ""),
            "type": str(node.get("type") or ""),
        } for node in root.findall("./inputs/input")]

    def state(self) -> dict[str, Any]:
        """Inputs y, además, el título del que está al aire."""
        root = ET.fromstring(self._get())
        inputs = [{
            "number": str(node.get("number") or ""),
            "key": str(node.get("key") or ""),
            "title": str(node.get("title") or node.get("shortTitle") or ""),
            "type": str(node.get("type") or ""),
        } for node in root.findall("./inputs/input")]
        active = next((i for i in inputs if i["number"] == str(root.findtext("active") or "")), None)
        overlays = {str(node.get("number") or ""): str(node.text or "").strip() for node in root.findall("./overlays/overlay")}
        # El motor de TopoPro (<topopro>) y el puente de OBS (edición "TopoPro …") tienen LBarIn; vMix no.
        native_lbar = root.tag.lower() != "vmix" or str(root.findtext("edition") or "").startswith("TopoPro")
        return {"inputs": inputs, "active": active, "overlays": overlays, "native_lbar": native_lbar}

    def function(self, name: str, **params: Any) -> None:
        self._get({"Function": name, **params})

    def functions(self, calls: list[tuple[str, dict[str, Any]]]) -> None:
        """Varias órdenes que tienen que verse en el MISMO cuadro (zoom + paneo X + paneo Y de una animación).
        Por HTTP van una por una y vMix a veces aplica el zoom en un cuadro y el paneo en el siguiente: la
        animación salta. Con vMix van juntas, en un solo envío, por su API TCP (puerto 8099). Si no hay (puente
        de OBS, motor de TopoPro), por HTTP como siempre."""
        if not calls:
            return
        sock = self._tcp_socket()
        if sock is not None:
            try:
                sock.sendall("".join(f"FUNCTION {name} {urllib.parse.urlencode(params)}\r\n"
                                     for name, params in calls).encode("utf-8"))
                replies, errors = 0, []
                while replies < len(calls):
                    while b"\r\n" not in self._tcp_buffer:
                        chunk = sock.recv(4096)
                        if not chunk:
                            raise OSError("vMix cerró la conexión TCP")
                        self._tcp_buffer += chunk
                    line, self._tcp_buffer = self._tcp_buffer.split(b"\r\n", 1)
                    if line.startswith(b"FUNCTION "):
                        replies += 1
                        if not line.startswith(b"FUNCTION OK"):
                            errors.append(line.decode("utf-8", "replace"))
                if errors:
                    raise RuntimeError("vMix rechazó la orden: " + errors[0][:120])
                return
            except OSError:
                self._tcp_close()
                self._tcp_off = True
        for name, params in calls:
            self.function(name, **params)

    _tcp: socket.socket | None = None
    _tcp_off = False          # no hay API TCP (o falló): por HTTP
    _tcp_buffer = b""
    _kind: str | None = None  # "vmix", "obs" (el puente de TopoPro) u "other" (el motor de TopoPro)

    def mixer_kind(self) -> str:
        """Qué hay del otro lado, según su estado (se pregunta una vez por conexión)."""
        if self._kind is None:
            root = ET.fromstring(self._get())
            edition = str(root.findtext("edition") or "")
            self._kind = ("obs" if edition.startswith("TopoPro OBS") else "other") if (
                root.tag.lower() != "vmix" or edition.startswith("TopoPro")) else "vmix"
        return self._kind

    def set_frame(self, input_key: str, frame: tuple[float, float, float],
                  previous: tuple[float, float, float] | None = None) -> None:
        """Zoom y paneo de un cuadro de animación, en una sola entrega (ver set_input_frame)."""
        values = [f"{v:.4f}" for v in frame]
        if previous is not None and values == [f"{v:.4f}" for v in previous]:
            return
        try:
            kind = self.mixer_kind()
        except (ET.ParseError, RuntimeError):
            kind = "other"
        if kind == "obs":
            self.function("SetZoomPan", Input=input_key, Value=",".join(values))
            return
        self.functions([(name, {"Input": input_key, "Value": value})
                        for name, value, before in zip(("SetZoom", "SetPanX", "SetPanY"), values,
                                                       [f"{v:.4f}" for v in previous] if previous else (None,) * 3)
                        if value != before])

    def _tcp_socket(self) -> socket.socket | None:
        if self._tcp is not None or self._tcp_off:
            return self._tcp
        parts = urllib.parse.urlsplit(self.url)
        try:
            # Sólo vMix tiene la API TCP (el puente de OBS y el motor contestan otra cosa).
            if self.mixer_kind() != "vmix":
                raise OSError("no es vMix")
            sock = socket.create_connection((parts.hostname or "127.0.0.1", VMIX_TCP_PORT), timeout=min(self.timeout, 1.0))
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(self.timeout)
            self._tcp, self._tcp_buffer = sock, b""
        except (OSError, ET.ParseError, RuntimeError, ConnectionError):
            self._tcp_off = True
        return self._tcp

    def _tcp_close(self) -> None:
        if self._tcp is not None:
            try:
                self._tcp.close()
            except OSError:
                pass
            self._tcp = None


VMIX_TCP_PORT = 8099


def program_from_vmix(active: dict[str, str] | None, input_name: str, started_ms: int) -> dict[str, Any] | None:
    """Sin Playout: el nombre sale del input que vMix tiene al aire. En una lista
    de video el título es "Lista - archivo.mp4" y se usa sólo el archivo."""
    if not active or active["title"].casefold() == input_name.casefold():
        return None
    if active["title"].split(" - ", 1)[0].strip().casefold() in FILL_INPUTS:
        return None   # el relleno manual de Playout no es un programa: su tema no va como título
    name = active["title"]
    if active["type"].lower() == "videolist":
        if " - " not in name:
            return None   # la lista está vacía o detenida
        name = name.split(" - ", 1)[1]
    elif active["type"].lower() not in ("video", "image", "audiofile", "stream", "capture"):
        return None       # un color, un título o un navegador no son un programa
    return {"key": "vmix:" + name, "now": name, "next": "", "started_ms": started_ms, "ends_ms": 0, "resumed": False}


def ticker_on_air(state: dict[str, Any], config: dict[str, Any]) -> bool:
    """True si el input del ticker está puesto en su overlay."""
    ours = find_input(state["inputs"], config["input_name"])
    return bool(ours) and state.get("overlays", {}).get(str(config["overlay"])) == ours["number"]


def find_input(inputs: list[dict[str, str]], name: str) -> dict[str, str] | None:
    wanted = name.casefold()
    return next((i for i in inputs if i["title"].casefold() == wanted), None)


def ensure_input(config: dict[str, Any], wait_seconds: float = 6.0, sleep=time.sleep) -> str:
    """Crea en vMix el input Web Browser del ticker si todavía no existe.
    Devuelve "exists" o "created". Nunca crea un segundo input con el mismo nombre."""
    vmix = VMix(vmix_url(config))
    before = vmix.inputs()
    if find_input(before, config["input_name"]):
        return "exists"
    if not PAGE_FILE.is_file():
        write_output(config, load_cache())
    known = {i["key"] for i in before}
    # "Browser|URL" no figura en la referencia de vMix pero las versiones actuales lo aceptan.
    vmix.function("AddInput", Value="Browser|" + vmix_page_url(config))
    waited = 0.0
    while waited < wait_seconds:
        sleep(0.5)
        waited += 0.5
        created = [i for i in vmix.inputs() if i["key"] and i["key"] not in known]
        if created:
            vmix.function("SetInputName", Input=created[-1]["key"], Value=config["input_name"])
            mark_vmix_page_current(config)
            return "created"
    raise RuntimeError("vMix no creó el input Web Browser; agregalo a mano con Copiar URL")


def show_ticker(config: dict[str, Any]) -> None:
    if config.get("auto_add_input", True):
        ensure_input(config)
    VMix(vmix_url(config)).function(f"OverlayInput{config['overlay']}In", Input=config["input_name"])


def hide_ticker(config: dict[str, Any]) -> None:
    VMix(vmix_url(config)).function(f"OverlayInput{config['overlay']}Out")


def page_marker(config: dict[str, Any]) -> str:
    """Qué debería tener cargado vMix: versión de la página y dirección (y a qué vMix,
    si se eligió otra lista: al cambiar de lista se revisa la página del vMix nuevo)."""
    marker = PAGE_VERSION + "|" + vmix_page_url(config)
    if int(config.get("lista") or 1) > 1:
        marker += "|" + vmix_url(config)
    return marker


def vmix_page_outdated(config: dict[str, Any]) -> bool:
    """True si vMix puede tener cargada otra versión de la página o una dirección
    que ya no sirve (por ejemplo el archivo local cuando vMix pasó a otra PC)."""
    try:
        return VMIX_PAGE_FILE.read_text(encoding="utf-8").strip() != page_marker(config)
    except OSError:
        return True


def mark_vmix_page_current(config: dict[str, Any]) -> None:
    _atomic_write(VMIX_PAGE_FILE, page_marker(config))


def reload_input(config: dict[str, Any]) -> None:
    """Vuelve a cargar el ticker en vMix con la dirección correcta (parpadea un instante si está al aire)."""
    if not PAGE_FILE.is_file() or PAGE_FILE.read_text(encoding="utf-8") != PAGE_HTML:
        write_output(config, load_cache())
    VMix(vmix_url(config)).function("BrowserNavigate", Input=config["input_name"], Value=vmix_page_url(config))
    mark_vmix_page_current(config)


def load_page_in_input(config: dict[str, Any], input_key: str) -> None:
    """Apunta un input Web Browser existente al ticker y le pone el nombre configurado."""
    vmix = VMix(vmix_url(config))
    vmix.function("BrowserNavigate", Input=input_key, Value=vmix_page_url(config))
    mark_vmix_page_current(config)
    vmix.function("SetInputName", Input=input_key, Value=config["input_name"])


# ------------------------------------------------------------------ página

PAGE_HTML = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>TopoPro Noticias</title>
<style>
  html, body { margin: 0; height: 100%; overflow: hidden; background: transparent; }
  body.preview { background: #080b0f; }
  body.preview #stage { background: #2b3440 linear-gradient(135deg, #3a4656 25%, transparent 25%, transparent 75%, #3a4656 75%) 0 0 / 80px 80px; }
  #stage { position: absolute; left: 0; bottom: 0; width: 1920px; height: 1080px; transform-origin: 0 100%; }
  #bar { position: absolute; left: 0; right: 0; display: none; align-items: stretch; isolation: isolate; }
  #bar > .skin { position: absolute; display: block; z-index: -1; object-fit: fill; pointer-events: none; }
  #label { flex: none; display: flex; align-items: center; padding: 0 28px; font-weight: 800; letter-spacing: 1px; white-space: nowrap; }
  #viewport { flex: 1; position: relative; overflow: hidden; }
  #track { position: absolute; left: 0; top: 0; height: 100%; display: flex; align-items: center; white-space: nowrap; will-change: transform; }
  .item { display: inline-flex; align-items: center; font-weight: 600; }
  .source { font-weight: 800; margin-right: 14px; }
  .sep { margin: 0 26px; opacity: .75; }
  #logo { display: none; flex: none; align-items: center; }
  #logo.inbar { padding: 0 18px; }
  #logo.float { position: absolute; }
  #logo img, #logo video, #logo canvas { display: block; height: 100%; width: auto; }
  #verse { position: absolute; display: none; flex-direction: column; box-sizing: border-box; border-radius: 12px; line-height: 1.28; }
  #verse .text { display: block; font-weight: 600; white-space: normal; }
  #verse .ref { display: block; font-weight: 800; }
  #title { position: absolute; display: none; white-space: nowrap; line-height: 1.15; will-change: transform, opacity; }
  #title .name { font-weight: 800; display: flex; align-items: center; }
  #title .phrase { font-weight: 700; display: flex; align-items: center; }
  #weather { display: none; align-items: center; white-space: nowrap; }
  #weather.inbar { flex: none; padding: 0 22px; }
  #weather.free { position: absolute; border-radius: 12px; }
  /* .wx: el clima principal y los recuadros de las otras ciudades (clima y/o hora). */
  .wcity { position: absolute; display: flex; align-items: center; white-space: nowrap; border-radius: 12px; }
  .wx .ico { display: block; flex: none; }
  .wx .ico svg { display: block; width: 100%; height: 100%; }
  .wx .temp { font-weight: 800; font-variant-numeric: tabular-nums; }
  .wx .info { display: flex; flex-direction: column; justify-content: center; }
  .wx .city { font-weight: 800; }
  .wx .cond { font-weight: 600; opacity: .88; }
  .wx .when { font-weight: 800; font-variant-numeric: tabular-nums; }
  /* Clima animado: sólo con la clase "anim" (se apaga desde la app). */
  .wx.anim .w-spin { animation: w-spin 16s linear infinite; transform-origin: 32px 32px; }
  .wx.anim .w-drift { animation: w-drift 4.5s ease-in-out infinite alternate; }
  .wx.anim .w-glow { animation: w-glow 3.5s ease-in-out infinite alternate; }
  .wx.anim .w-rain line { animation: w-fall 1.1s linear infinite; }
  .wx.anim .w-snow circle { animation: w-fall 2.6s linear infinite; }
  .wx.anim .w-rain line:nth-child(2), .wx.anim .w-snow circle:nth-child(2) { animation-delay: -.4s; }
  .wx.anim .w-rain line:nth-child(3), .wx.anim .w-snow circle:nth-child(3) { animation-delay: -.8s; }
  .wx.anim .w-flash { animation: w-flash 3.4s linear infinite; }
  .wx.anim .w-fog line { animation: w-drift 3.8s ease-in-out infinite alternate; }
  .wx.anim .w-fog line:nth-child(2) { animation-direction: alternate-reverse; }
  @keyframes w-spin { to { transform: rotate(360deg); } }
  @keyframes w-drift { from { transform: translateX(-2.5px); } to { transform: translateX(2.5px); } }
  @keyframes w-glow { from { opacity: .78; } to { opacity: 1; } }
  @keyframes w-fall { 0% { transform: translateY(-5px); opacity: 0; } 25% { opacity: 1; } 80% { opacity: 1; } 100% { transform: translateY(6px); opacity: 0; } }
  @keyframes w-flash { 0%, 84%, 100% { opacity: .25; } 86% { opacity: 1; } 89% { opacity: .3; } 92% { opacity: 1; } 96% { opacity: .4; } }
  @keyframes w-in { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: none; } }
  #clock { flex: none; display: flex; align-items: center; padding: 0 26px; font-weight: 800; font-variant-numeric: tabular-nums; }
  /* Títulos libres y publicidad: un recuadro por cada uno al aire (pueden estar varios a la vez). */
  #cities, #free, #ad { position: absolute; left: 0; top: 0; }
  .freebox, .adbox { position: absolute; display: none; white-space: nowrap; line-height: 1.15; will-change: transform, opacity; }
  .freebox .fl, .adbox .fl { display: flex; align-items: center; }
  .adbox .media { display: block; flex: none; height: auto; }
  #clockfree { position: absolute; display: none; align-items: center; border-radius: 12px; white-space: nowrap; line-height: 1; font-weight: 800; font-variant-numeric: tabular-nums; }
  /* Zoom: fondo propio con un hueco para el programa (que el mezclador achica) y un recuadro de contenido. */
  #zoom { position: absolute; left: 0; top: 0; width: 1920px; height: 1080px; display: none; opacity: 0; }
  #zbgwrap { position: absolute; left: 0; top: 0; width: 1920px; height: 1080px; }
  #zbgwrap .zbg { position: absolute; left: 0; top: 0; width: 1920px; height: 1080px; object-fit: cover; }
  #zcontent { position: absolute; overflow: hidden; box-sizing: border-box; }
  #zcontent img, #zcontent video { position: absolute; left: 0; top: 0; width: 100%; height: 100%; object-fit: contain; transition: opacity .35s ease; }
  #zcontent .ztext { position: absolute; inset: 0; display: flex; flex-direction: column; justify-content: center; box-sizing: border-box;
                     padding: 5% 7%; text-align: center; line-height: 1.25; font-weight: 700; white-space: normal; transition: opacity .35s ease; }
  #zcontent .zref { display: block; font-weight: 800; font-size: .62em; margin-top: .5em; text-align: right; }
  #stage.zooming > :not(#zoom) { visibility: hidden; }
  /* Placa de pronóstico: fondo propio (imagen o video), el día arriba y de a 6 tarjetas por ciudad. */
  /* La capa queda armada y dibujada (invisible) antes de salir: si se dibuja recién al entrar, el navegador de
     vMix/OBS muestra partes en baja resolución durante el fundido. "will-change" hace que la dibuje igual con opacidad 0. */
  .blayer { position: absolute; left: 0; top: 0; width: 1920px; height: 1080px; display: none; opacity: 0; overflow: hidden; will-change: opacity; }
  .blayer .bbg { position: absolute; left: 0; top: 0; width: 1920px; height: 1080px; object-fit: cover; }
  .blayer .bboard { position: absolute; display: flex; flex-direction: column; }
  .blayer .btitle { flex: none; align-self: stretch; text-align: center; font-weight: 900; letter-spacing: .04em; border-radius: .18em;
                     padding: .08em .5em; margin-bottom: .3em; box-shadow: 0 .08em .3em rgba(0,0,0,.35); white-space: nowrap; }
  .blayer.entering .btitle { animation: b-drop .6s ease both; }
  .blayer .bgrid { flex: 1; display: grid; gap: 2.2% 2.4%; min-height: 0; }
  .blayer .bslot { position: relative; min-width: 0; min-height: 0; }
  .blayer .bcard { position: absolute; inset: 0; display: flex; border-radius: .45em; overflow: hidden;
                    box-shadow: 0 .12em .45em rgba(0,0,0,.35); opacity: 0; transform: translateX(-6%);
                    transition: opacity .45s ease, transform .55s cubic-bezier(.2,.8,.2,1); will-change: transform, opacity; }
  .blayer .bcard.reset { transition: none; }
  .blayer .bcard.in { opacity: 1; transform: none; }
  .blayer .bcard.out { opacity: 0; transform: translateX(6%); }
  .blayer .bstripe { flex: none; width: .32em; }
  .blayer .bmain { flex: 1.25; min-width: 0; display: flex; flex-direction: column; justify-content: center; padding: .3em .45em; }
  .blayer .bname { font-weight: 900; font-size: 1.15em; line-height: 1.05; text-transform: uppercase; white-space: nowrap;
                    overflow: hidden; text-overflow: ellipsis; }
  .blayer .bsky { display: flex; align-items: center; gap: .3em; margin-top: .2em; }
  .blayer .bico { flex: none; width: 1.7em; height: 1.7em; }
  .blayer .bico svg { display: block; width: 100%; height: 100%; }
  .blayer .btext { font-weight: 700; font-size: .55em; text-transform: uppercase; line-height: 1.15; overflow: hidden;
                    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
  .blayer .bextra { display: flex; gap: .8em; margin-top: .3em; font-weight: 700; font-size: .5em; white-space: nowrap; opacity: .85; }
  .blayer .btemps { flex: none; width: 2.6em; display: flex; flex-direction: column; justify-content: center; align-items: center;
                     border-left: .04em solid rgba(0,0,0,.12); }
  .blayer .btemp { font-weight: 900; font-size: 1.45em; line-height: 1; font-variant-numeric: tabular-nums; }
  .blayer .blabel { font-weight: 800; font-size: .36em; text-transform: uppercase; letter-spacing: .05em; margin-bottom: .35em; }
  .blayer .bphoto { flex: .9; min-width: 0; background-size: cover; background-position: center;
                     -webkit-mask-image: linear-gradient(90deg, transparent 0, #000 22%); mask-image: linear-gradient(90deg, transparent 0, #000 22%); }
  @keyframes b-drop { from { opacity: 0; transform: translateY(-40%); } to { opacity: 1; transform: none; } }
  /* Tarjeta de bolsa: el nombre y qué es a la izquierda; el precio y la variación (con su color) a la derecha. */
  .blayer .bquote { flex: none; min-width: 5.6em; max-width: 58%; box-sizing: border-box; display: flex; flex-direction: column; justify-content: center; align-items: flex-end;
                    padding: 0 .55em 0 .3em; border-left: .04em solid rgba(0,0,0,.12); }
  .blayer .bprice { font-weight: 900; font-size: 1.3em; line-height: 1; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .blayer .bchange { font-weight: 900; font-size: .72em; margin-top: .25em; white-space: nowrap; font-variant-numeric: tabular-nums; }
  .blayer .bdetail { font-weight: 700; font-size: .5em; margin-top: .35em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; opacity: .8;
                     text-transform: uppercase; letter-spacing: .03em; }
  #stage.boarding > :not(.blayer) { visibility: hidden; }
  .item .quote { margin-right: 1.1em; }
  .item .qchg { font-weight: 800; margin-left: .35em; }
</style>
</head>
<body>
<div id="stage"><div id="zoom"><div id="zbgwrap"></div><div id="zcontent"></div></div><div id="bar"><div id="label"></div><div id="viewport"><div id="track"></div></div><div id="clock"></div></div><div id="logo"></div><div id="weather"></div><div id="cities"></div><div id="clockfree"></div><div id="title"></div><div id="free"></div><div id="ad"></div><div id="verse"></div><div id="wxboard" class="blayer"></div><div id="mkboard" class="blayer"></div></div>
<script>
(function () {
  var stage = document.getElementById('stage'), bar = document.getElementById('bar');
  var label = document.getElementById('label'), viewport = document.getElementById('viewport');
  var track = document.getElementById('track'), clock = document.getElementById('clock');
  var logoBox = document.getElementById('logo'), clockFree = document.getElementById('clockfree');
  var data = null, pending = null, signature = '', styleSignature = '';
  var logo = null, logoSignature = 'null', sequenceTimer = null;
  var weatherBox = document.getElementById('weather'), weather = null, weatherSignature = 'null', weatherShown = false;
  var x = 30, setWidth = 0, lastTime = 0, applyToken;
  var titleBox = document.getElementById('title'), T = null, titleSignature = 'null';
  var verseBox = document.getElementById('verse'), V = null, verseSignature = 'null', verseTimer = null, verseIndex = 0;
  var verseText = null, verseRef = null;
  var titleKey = null, titleTrigger = null, nameEl = null, phraseEl = null;
  var phraseIndex = { now: 0, next: 0 };
  if (/[?&]preview=1/.test(location.search)) document.body.className = 'preview';

  var PAGE = '__PAGE_VERSION__';
  // El cuadro de 1920x1080 entra siempre entero, también si la ventana no es 16:9.
  function fit() {
    var k = Math.min(window.innerWidth / 1920, window.innerHeight / 1080) || 0;
    stage.style.transform = 'scale(' + k + ')';
    stage.style.left = ((window.innerWidth - 1920 * k) / 2) + 'px';
  }
  window.addEventListener('resize', fit); fit();

  function rgba(hex, opacity) {
    var n = parseInt(String(hex).slice(1), 16);
    return 'rgba(' + (n >> 16 & 255) + ',' + (n >> 8 & 255) + ',' + (n & 255) + ',' + (opacity / 100) + ')';
  }

  function applyStyle(s) {
    var frame = !!s.skin && s.skin_mode === 'frame', tb = s.text_box;
    if (frame) {   // el diseño es la pantalla entera: el texto corre en el rectángulo que marcó el operador
      bar.style.left = tb.x + 'px'; bar.style.top = tb.y + 'px'; bar.style.width = tb.w + 'px'; bar.style.height = tb.h + 'px';
      bar.style.right = bar.style.bottom = 'auto';
    } else {
      bar.style.left = bar.style.right = '0'; bar.style.top = 'auto'; bar.style.width = '';
      bar.style.height = s.bar_height + 'px';
      bar.style.bottom = s.margin_bottom + 'px';
    }
    // Con diseño propio, el color de la barra no va: el fondo es la imagen o el video del cliente.
    bar.style.background = s.skin ? 'transparent' : rgba(s.bar_bg, s.bar_opacity);
    placeSkin(s, frame);
    bar.style.color = s.text_fg;
    bar.style.fontFamily = "'" + s.font + "', 'Segoe UI', Arial, sans-serif";
    bar.style.fontSize = s.font_size + 'px';
    bar.style.textTransform = s.uppercase ? 'uppercase' : 'none';
    label.textContent = s.label;
    label.style.display = s.label ? 'flex' : 'none';
    label.style.background = s.label_bg;
    label.style.color = s.label_fg;
    // Reloj suelto: va fuera de la barra, así sale aunque no haya titulares.
    var freeClock = s.show_clock && s.clock_position === 'free';
    clock.style.display = s.show_clock && !freeClock ? 'flex' : 'none';
    clock.style.background = 'transparent';   // dentro de la barra: el fondo es el de la barra (con su opacidad)
    clockFree.style.display = freeClock ? 'flex' : 'none';
    clockFree.style.left = s.clock_x + 'px'; clockFree.style.top = s.clock_y + 'px';
    clockFree.style.background = rgba(s.bar_bg, s.clock_opacity);
    clockFree.style.color = s.text_fg;
    clockFree.style.fontFamily = bar.style.fontFamily;
    clockFree.style.fontSize = s.clock_size + 'px';
    clockFree.style.padding = (s.clock_size * 0.3) + 'px ' + (s.clock_size * 0.45) + 'px';
  }

  // Diseño propio del ticker (imagen o video), detrás del texto. Va dentro de la barra: se ve sólo con ella.
  // "bar": del tamaño de la barra; "frame": la pantalla entera, corrida para que coincida con el lienzo.
  var skinEl = null;
  function placeSkin(s, frame) {
    var src = s.skin ? 'ticker_skin/' + s.skin : '';
    if (skinEl && skinEl.getAttribute('data-src') !== src) { skinEl.remove(); skinEl = null; }
    if (!src) return;
    if (!skinEl) {   // el mismo archivo queda: un video no vuelve a empezar con cada cambio de diseño
      skinEl = document.createElement(s.skin_kind === 'video' ? 'video' : 'img');
      skinEl.className = 'skin';
      if (s.skin_kind === 'video') { skinEl.muted = true; skinEl.loop = true; skinEl.autoplay = true; skinEl.playsInline = true; }
      skinEl.src = src; skinEl.setAttribute('data-src', src);
      bar.insertBefore(skinEl, bar.firstChild);
      if (skinEl.play) { var playing = skinEl.play(); if (playing && playing.catch) playing.catch(function () {}); }
    }
    var tb = s.text_box;
    skinEl.style.left = frame ? -tb.x + 'px' : '0'; skinEl.style.top = frame ? -tb.y + 'px' : '0';
    skinEl.style.width = frame ? '1920px' : '100%'; skinEl.style.height = frame ? '1080px' : '100%';
  }

  function appendSet() {
    data.items.forEach(function (item) {
      var el = document.createElement('span'); el.className = 'item';
      if (data.style.show_source && item.source) {
        var src = document.createElement('span'); src.className = 'source';
        src.style.color = data.style.source_fg; src.textContent = item.source; el.appendChild(src);
      }
      if (item.quotes) item.quotes.forEach(function (q) {   // cotizaciones de la pestaña Bolsa
        var quote = span('quote', q.text, el);
        if (q.change) span('qchg', q.change, quote).style.color = q.color;
      });
      else el.appendChild(document.createTextNode(item.text));
      var sep = document.createElement('span'); sep.className = 'sep';
      sep.style.color = data.style.source_fg; sep.textContent = data.style.separator || ' ';
      el.appendChild(sep);
      track.appendChild(el);
    });
  }

  function build() {
    track.textContent = ''; setWidth = 0;
    if (!data || !data.items.length) { bar.style.display = 'none'; return; }
    bar.style.display = 'flex';
    appendSet(); setWidth = track.scrollWidth;
    if (!setWidth) return;
    var copies = Math.ceil(viewport.clientWidth / setWidth) + 1;
    for (var i = 1; i < copies; i++) appendSet();
    if (-x >= setWidth) x = 0;
  }

  function buildLogo() {
    if (sequenceTimer) { clearInterval(sequenceTimer); sequenceTimer = null; }
    logoBox.textContent = '';
    if (!logo) return;
    var base = logo.dir + '/';
    if (logo.kind === 'video') {
      var video = document.createElement('video');
      video.muted = true; video.autoplay = true; video.loop = !!logo.loop; video.playsInline = true;
      video.onloadeddata = build; video.src = base + logo.files[0];
      logoBox.appendChild(video);
    } else if (logo.kind === 'sequence') {
      var canvas = document.createElement('canvas'), ctx = canvas.getContext('2d');
      var frames = [], ready = 0, index = 0, current = logo;
      logoBox.appendChild(canvas);
      current.files.forEach(function (name, i) {
        var image = new Image();
        image.onload = function () {
          ready++;
          if (i === 0) { canvas.width = image.naturalWidth; canvas.height = image.naturalHeight; ctx.drawImage(image, 0, 0); build(); }
        };
        image.onerror = function () { ready++; };
        image.src = base + name; frames.push(image);
      });
      sequenceTimer = setInterval(function () {
        if (ready < frames.length) return;   // arranca cuando están todos: sin saltos
        index++;
        if (index >= frames.length) {
          if (!current.loop) { clearInterval(sequenceTimer); sequenceTimer = null; return; }
          index = 0;
        }
        if (!frames[index].naturalWidth) return;
        ctx.clearRect(0, 0, canvas.width, canvas.height); ctx.drawImage(frames[index], 0, 0);
      }, 1000 / current.fps);
    } else {
      var img = document.createElement('img');
      img.onload = build; img.src = base + logo.files[0];
      logoBox.appendChild(img);
    }
  }

  function placeLogo() {
    if (!logo || !data) { logoBox.style.display = 'none'; return; }
    var s = data.style, right = /right$/.test(logo.position);
    logoBox.style.display = 'flex';
    logoBox.style.height = logo.height + 'px';
    logoBox.style.opacity = logo.opacity / 100;
    logoBox.style.left = logoBox.style.right = logoBox.style.top = logoBox.style.bottom = '';
    logoBox.style.alignSelf = '';
    if (logo.position === 'free') {
      // Suelto: en cualquier punto del cuadro, sin relación con la barra.
      logoBox.className = 'float';
      stage.appendChild(logoBox);
      logoBox.style.left = logo.x + 'px'; logoBox.style.top = logo.y + 'px';
    } else if (logo.position.indexOf('bar_') === 0) {
      // Dentro de la barra; si es más alto que ella, crece hacia arriba.
      logoBox.className = 'inbar';
      logoBox.style.alignSelf = logo.height <= s.bar_height ? 'center' : 'flex-end';
      if (right) bar.appendChild(logoBox); else bar.insertBefore(logoBox, bar.firstChild);
    } else {
      logoBox.className = 'float';
      stage.appendChild(logoBox);
      logoBox.style[right ? 'right' : 'left'] = logo.margin + 'px';
      logoBox.style.bottom = (s.margin_bottom + s.bar_height + logo.margin) + 'px';
    }
  }

  function span(className, text, parent) {
    var el = document.createElement('span'); el.className = className; el.textContent = text; parent.appendChild(el);
    return el;
  }

  function placeWeather() {
    weatherBox.textContent = '';
    if (!weather || !data) { weatherBox.style.display = 'none'; weatherShown = false; return; }
    var s = data.style, w = weather, inBar = w.position === 'bar', size = inBar ? s.font_size : w.size;
    if (!weatherShown && w.animated) {
      // Recién aparece: entra suave. En las actualizaciones siguientes (cambia la temperatura) no se repite.
      weatherBox.style.animation = 'none'; void weatherBox.offsetWidth; weatherBox.style.animation = 'w-in .7s ease both';
    }
    weatherShown = true;
    weatherBox.style.display = 'flex';
    weatherBox.style.color = s.text_fg;
    weatherBox.style.fontFamily = bar.style.fontFamily;
    weatherBox.style.fontSize = size + 'px';
    weatherBox.style.left = weatherBox.style.top = weatherBox.style.padding = '';
    var ico = document.createElement('span'); ico.className = 'ico';
    ico.innerHTML = w.svg;   // lo genera la app, no viene de internet
    ico.style.width = ico.style.height = (size * (inBar ? 1.15 : 1.1)) + 'px';
    weatherBox.appendChild(ico);
    var temp = span('temp', w.temp, weatherBox);
    if (inBar) {
      weatherBox.className = 'wx inbar' + (w.animated ? ' anim' : '');
      weatherBox.style.background = 'transparent';   // dentro de la barra: el fondo es el de la barra
      temp.style.marginLeft = '10px';
      if (w.city) { var city = span('city', w.city, weatherBox); city.style.marginLeft = '12px'; city.style.color = s.source_fg; }
      bar.insertBefore(weatherBox, clock);
    } else {
      weatherBox.className = 'wx free' + (w.animated ? ' anim' : '');
      weatherBox.style.background = rgba(s.bar_bg, w.opacity);
      weatherBox.style.padding = (size * 0.35) + 'px';
      weatherBox.style.left = w.x + 'px'; weatherBox.style.top = w.y + 'px';
      temp.style.marginLeft = (size * 0.25) + 'px';
      if (w.city || w.text) {
        var info = document.createElement('span'); info.className = 'info'; info.style.marginLeft = (size * 0.3) + 'px';
        if (w.city) { var name = span('city', w.city, info); name.style.fontSize = (size * 0.42) + 'px'; name.style.color = s.source_fg; }
        if (w.text) span('cond', w.text, info).style.fontSize = (size * 0.36) + 'px';
        weatherBox.appendChild(info);
      }
      stage.appendChild(weatherBox);
    }
  }

  // ---- otras ciudades: cada una en su recuadro, con su clima y/o su hora local (zona horaria propia).
  var citiesBox = document.getElementById('cities'), C = null, citiesSignature = 'null', zoneFormats = {};
  var citiesTimer = null, citiesIndex = 0;

  function zoneTime(tz, d) {
    if (tz && zoneFormats[tz] !== false) {
      try {
        var f = zoneFormats[tz] || (zoneFormats[tz] = new Intl.DateTimeFormat('en-GB', { timeZone: tz, hour: '2-digit', minute: '2-digit', hour12: false }));
        return f.format(d).replace(/^24/, '00');
      } catch (e) { zoneFormats[tz] = false; }   // zona desconocida para este navegador: la hora de la PC
    }
    return ('0' + d.getHours()).slice(-2) + ':' + ('0' + d.getMinutes()).slice(-2);
  }

  function placeCities(s) {
    if (citiesTimer) { clearInterval(citiesTimer); citiesTimer = null; }
    citiesBox.textContent = '';
    if (!C) return;
    var size = C.size, now = new Date(), boxes = [], rotate = C.rotate && C.items.length > 1;
    C.items.forEach(function (c) {
      var box = document.createElement('div'), st = box.style;
      box.className = 'wx wcity' + (C.animated ? ' anim' : '');
      // Rotando: todas en el mismo lugar y se ve una por vez.
      st.left = (C.rotate ? C.x : c.x) + 'px'; st.top = (C.rotate ? C.y : c.y) + 'px'; st.padding = (size * 0.35) + 'px';
      st.background = rgba(s.bar_bg, C.opacity); st.color = s.text_fg;
      st.fontFamily = "'" + s.font + "', 'Segoe UI', Arial, sans-serif"; st.fontSize = size + 'px';
      if (rotate) { st.transition = C.animated ? 'opacity .6s ease, transform .6s ease' : 'none'; st.opacity = '0'; st.transform = 'translateY(14px)'; }
      else if (C.animated) st.animation = 'w-in .7s ease both';
      boxes.push(box);
      if (c.temp) {
        var ico = document.createElement('span'); ico.className = 'ico';
        ico.innerHTML = c.svg;   // lo genera la app, no viene de internet
        ico.style.width = ico.style.height = (size * 1.1) + 'px';
        box.appendChild(ico);
        span('temp', c.temp, box).style.marginLeft = (size * 0.25) + 'px';
      } else {
        span('temp when', zoneTime(c.tz, now), box).setAttribute('data-tz', c.tz);   // sólo la hora: va grande
      }
      var info = document.createElement('span'); info.className = 'info'; info.style.marginLeft = (size * 0.3) + 'px';
      if (c.city) { var name = span('city', c.city, info); name.style.fontSize = (size * 0.42) + 'px'; name.style.color = s.source_fg; }
      if (c.temp && (c.time || c.text)) {
        var line = document.createElement('span'); line.className = 'cond'; line.style.fontSize = (size * 0.36) + 'px';
        if (c.time) span('when', zoneTime(c.tz, now), line).setAttribute('data-tz', c.tz);
        if (c.text) line.appendChild(document.createTextNode((c.time ? '  ·  ' : '') + c.text));
        info.appendChild(line);
      }
      if (info.childNodes.length) box.appendChild(info);
      citiesBox.appendChild(box);
    });
    if (!rotate) return;
    // Una sale (sube y se desvanece) y entra la siguiente. Un retoque de diseño no vuelve a la primera.
    function show(i, on) {
      var st = boxes[i].style;
      st.opacity = on ? '1' : '0'; st.transform = on ? 'none' : (on === false ? 'translateY(-14px)' : 'translateY(14px)');
    }
    citiesIndex = citiesIndex % boxes.length;
    void citiesBox.offsetWidth; show(citiesIndex, true);
    citiesTimer = setInterval(function () {
      var old = citiesIndex;
      citiesIndex = (citiesIndex + 1) % boxes.length;
      show(old, false);
      boxes[citiesIndex].style.transition = 'none'; show(citiesIndex, null); void boxes[citiesIndex].offsetWidth;
      boxes[citiesIndex].style.transition = C.animated ? 'opacity .6s ease, transform .6s ease' : 'none';
      show(citiesIndex, true);
    }, C.every * 1000);
  }

  function citiesTick(d) {
    var times = citiesBox.querySelectorAll('[data-tz]');
    for (var i = 0; i < times.length; i++) times[i].textContent = zoneTime(times[i].getAttribute('data-tz'), d);
  }

  // ---- título del programa: la página maneja sola cuándo entra y cuándo sale.
  // Hay dos tarjetas con horario propio: 'now' (estás viendo) y 'next' (a continuación).
  var titlePlan = [], titleShowTimers = [], titlePlayed = {}, titleShown = null, titleMode = '', titleLoopSig = '';
  function plan(fn, ms) { titlePlan.push(setTimeout(fn, ms)); }
  function clearPlan() { titlePlan.forEach(clearTimeout); titlePlan = []; }
  function showLater(fn, ms) { titleShowTimers.push(setTimeout(fn, ms)); }
  function clearShow() { titleShowTimers.forEach(clearTimeout); titleShowTimers = []; }

  function titleHide(instant) {
    var a = T ? T.animation : 'none';
    titleBox.style.transition = (instant || a === 'none') ? 'none' : 'opacity .45s ease, transform .45s ease, clip-path .5s ease';
    titleBox.style.opacity = a === 'wipe' ? '1' : '0';
    titleBox.style.transform = a === 'slide' ? 'translateX(-70px)' : 'none';
    titleBox.style.clipPath = a === 'wipe' ? 'inset(-40px 100% -40px -40px)' : 'inset(-40px -40px -40px -40px)';
    titleShown = null;
  }

  function titleFill(card) {
    phraseEl.textContent = card.phrase; phraseEl.style.display = card.phrase ? 'flex' : 'none';
    nameEl.textContent = card.name;
  }

  function titleShow(card) {
    titleBuild(card.kind);   // está oculta: puede cambiar de diseño y de lugar sin que se note
    titleFill(card); titleShown = card;
    void titleBox.offsetWidth;   // que el navegador registre el estado oculto antes de animar
    titleBox.style.transition = T.animation === 'none' ? 'none' : 'opacity .45s ease, transform .45s ease, clip-path .5s ease';
    titleBox.style.opacity = '1'; titleBox.style.transform = 'none'; titleBox.style.clipPath = 'inset(-40px -40px -40px -40px)';
  }

  function titleCard(kind) {
    var name = kind === 'now' ? T.now : T.next;
    if (!name) return null;
    var list = kind === 'now' ? T.now_phrases : T.next_phrases;
    return { kind: kind, name: name, phrase: list.length ? list[phraseIndex[kind]++ % list.length] : '' };
  }

  // Una tarjeta entra, queda "ms" y sale. Si había otra en pantalla, la reemplaza.
  function titlePlay(kind, ms, then) {
    var card = titleCard(kind);
    if (!card) { if (then) then(); return; }
    clearShow(); titleHide();
    showLater(function () {
      titleShow(card);
      showLater(function () { titleHide(); if (then) showLater(then, 700); }, Math.max(1500, ms));
    }, 600);
  }

  function titleLoop() {   // modo "siempre visible"
    var kinds = ['now', 'next'].filter(function (kind) { return kind === 'now' ? T.now : T.next; }), index = 0;
    clearShow();
    if (!kinds.length) { titleHide(); return; }
    if (kinds.length === 1) {
      var only = titleCard(kinds[0]);
      titleHide(true); showLater(function () { titleShow(only); }, 60);
      return;
    }
    (function step() {
      var kind = kinds[index++ % kinds.length];
      titlePlay(kind, (kind === 'now' ? T.duration : T.next_duration) * 1000, step);
    })();
  }

  // Programa algo para una hora exacta, una sola vez por programa aunque los datos se reescriban.
  function once(id, when, grace, fn) {
    if (titlePlayed[id]) return;
    var wait = when - Date.now();
    if (wait < -grace) return;
    plan(function () { if (titlePlayed[id]) return; titlePlayed[id] = 1; fn(); }, Math.max(0, wait));
  }

  function titleSchedule() {
    clearPlan();
    if (!T.key) return;
    var now = Date.now();
    if (T.now && !T.skip && T.started) {
      // Estás viendo: N segundos después de empezar, y opcionalmente cada tantos minutos.
      var first = T.started + T.delay * 1000, when = first, every = T.repeat * 60000;
      if (every > 0 && now > first + 5000) when = first + Math.ceil((now - first - 5000) / every) * every;
      if (!T.ends || when + 2000 < T.ends) once('now|' + when, when, 5000, function () {
        titlePlay('now', T.duration * 1000);
        if (every > 0) plan(titleSchedule, 6000);
      });
    }
    if (T.next) {
      if (T.next_anchor === 'end') {
        // A continuación: N segundos antes de que termine. Si la página llega tarde, lo muestra por lo que quede.
        if (T.ends) {
          var start = Math.max(T.ends - T.next_delay * 1000, now);
          if (T.ends - start > 2600) once('next|' + T.ends, start, 1000, function () {
            titlePlay('next', Math.min(T.next_duration * 1000, T.ends - Date.now() - 1200));
          });
        }
      } else if (T.started) {
        var at = T.started + T.next_delay * 1000;
        once('next|' + at, at, 5000, function () { titlePlay('next', T.next_duration * 1000); });
      }
    }
  }

  // Arma la tarjeta con el diseño que le toca: "a continuación" puede tener uno propio.
  function titleBuild(kind) {
    var L = (kind === 'next' && T.next_look) ? T.next_look : T;
    var s = titleBox.style, N = L.name_size, P = L.phrase_size, back = rgba(L.name_bg, L.opacity), inline = L.preset === 'inline';
    titleBox.textContent = '';
    nameEl = span('name', '', titleBox); phraseEl = span('phrase', '', titleBox);
    s.display = 'flex'; s.left = L.x + 'px'; s.top = L.y + 'px';
    s.fontFamily = "'" + L.font + "', 'Segoe UI', Arial, sans-serif";
    s.textTransform = T.uppercase ? 'uppercase' : 'none';
    s.flexDirection = inline ? 'row-reverse' : (L.phrase_below ? 'column' : 'column-reverse');
    s.alignItems = inline ? 'stretch' : 'flex-start';
    s.background = ''; s.borderLeft = ''; s.padding = '';
    nameEl.style.fontSize = N + 'px'; nameEl.style.color = L.name_fg;
    phraseEl.style.fontSize = P + 'px';
    if (L.preset === 'stripe') {
      s.background = back; s.borderLeft = Math.round(N * 0.2) + 'px solid ' + L.accent; s.padding = (N * 0.25) + 'px ' + (N * 0.5) + 'px';
      phraseEl.style.color = L.phrase_bg;
    } else if (L.preset === 'minimal') {
      nameEl.style.textShadow = phraseEl.style.textShadow = '0 3px 14px rgba(0,0,0,.8)';
      nameEl.style.borderBottom = Math.max(4, Math.round(N * 0.1)) + 'px solid ' + L.accent; nameEl.style.paddingBottom = (N * 0.1) + 'px';
      phraseEl.style.color = L.phrase_bg; phraseEl.style.margin = (P * 0.15) + 'px 0';
    } else if (inline) {
      nameEl.style.background = back; nameEl.style.padding = (N * 0.2) + 'px ' + (N * 0.5) + 'px';
      phraseEl.style.background = L.phrase_bg; phraseEl.style.color = L.phrase_fg; phraseEl.style.padding = '0 ' + (P * 0.7) + 'px';
    } else {
      nameEl.style.background = back; nameEl.style.padding = (N * 0.22) + 'px ' + (N * 0.5) + 'px';
      nameEl.style.borderLeft = Math.round(N * 0.16) + 'px solid ' + L.accent;
      phraseEl.style.background = L.phrase_bg; phraseEl.style.color = L.phrase_fg; phraseEl.style.padding = (P * 0.25) + 'px ' + (P * 0.7) + 'px';
    }
  }

  function placeTitle() {
    if (!T) { clearPlan(); clearShow(); titleBox.style.display = 'none'; titleKey = null; titleShown = null; titleMode = ''; return; }
    var showing = titleShown, first = titleTrigger === null;
    var keyChanged = T.key !== titleKey, triggered = !first && T.trigger !== titleTrigger, modeChanged = T.mode !== titleMode;
    titleKey = T.key; titleTrigger = T.trigger; titleMode = T.mode;
    titleBuild(showing ? showing.kind : 'now');
    if (showing) titleFill(showing); else titleHide(true);
    if (keyChanged) titlePlayed = {};
    if (T.mode === 'always') {
      clearPlan();
      var loopSig = [T.now, T.next, T.duration, T.next_duration].join('|');
      if (modeChanged || loopSig !== titleLoopSig) { titleLoopSig = loopSig; titleLoop(); }
      return;
    }
    titleLoopSig = '';
    if (keyChanged || modeChanged) { clearShow(); titleHide(); }   // programa nuevo: lo que estaba en pantalla ya no corresponde
    if (triggered) titlePlay('now', T.duration * 1000, function () { titlePlay('next', T.next_duration * 1000); });
    titleSchedule();   // sólo agenda lo que todavía no salió
  }

  // ---- títulos libres: salen cuando el operador los tira o a tantos segundos del comienzo del bloque.
  var FREE_PRESETS = __FREE_PRESETS__;
  // Puede haber varios a la vez: cada uno tiene su recuadro dentro de #free (id del título -> {box, timers, anim, shown}).
  var freeLayer = document.getElementById('free'), F = null, freeSignature = 'null', freeKey = null;
  var freeSeen = null, freeOn = {};
  var freePlan = [], freePlayed = {};

  function freeColor(item, role, text) {
    if (!role) return '';
    return role === 'bg' && !text ? rgba(item.bg, item.opacity) : item[role];   // la opacidad es sólo del fondo
  }

  function freeDecorate(el, part, item, size) {
    // Mismo armado que la vista previa de la app: relleno, fondo, borde destacado y radio.
    var pad = part.pad || [0, 0], st = el.style;
    st.padding = (pad[0] * size) + 'px ' + (pad[1] * size) + 'px';
    st.background = freeColor(item, part.bg);
    if (part.accent) {
      var side = part.accent.charAt(0).toUpperCase() + part.accent.slice(1), w = Math.max(2, Math.round(part.accent_w * size));
      st['border' + side] = w + 'px solid ' + item.accent;
      if (part.accent_colors) {
        // Varios colores en partes iguales: el borde queda transparente y la franja se pinta encima, respetando el radio.
        var n = part.accent_colors.length, vertical = side === 'Left' || side === 'Right';
        var stops = part.accent_colors.map(function (c, i) { return c + ' ' + (i * 100 / n) + '% ' + ((i + 1) * 100 / n) + '%'; });
        st['border' + side + 'Color'] = 'transparent';
        st.background = 'linear-gradient(' + (vertical ? '180deg' : '90deg') + ', ' + stops.join(', ') + ') ' + part.accent + ' / ' +
          (vertical ? w + 'px 100%' : '100% ' + w + 'px') + ' no-repeat border-box, ' + (st.background || 'transparent');
      }
    }
    if (part.radius) st.borderRadius = (part.radius * size) + 'px';
  }

  // Los dos renglones con su estilo, dentro de "box". También lo usa la publicidad con video.
  function freeCard(box, item) {
    var P = FREE_PRESETS[item.preset] || FREE_PRESETS.classic, s = box.style;
    box.textContent = ''; box.removeAttribute('style');
    s.display = 'flex';
    s.fontFamily = "'" + item.font + "', 'Segoe UI', Arial, sans-serif";
    s.textTransform = item.uppercase ? 'uppercase' : 'none';
    s.flexDirection = P.dir; s.alignItems = P.align; s.gap = ((P.gap || 0) * item.size1) + 'px';
    if (P.box) freeDecorate(box, P.box, item, item.size1);
    var lines = [[item.line1, P.l1, item.size1, 800], [item.line2, P.l2, item.size2, 700]];
    if (P.first === 2) lines.reverse();
    lines.forEach(function (line) {
      if (!line[0]) return;
      var el = span('fl', line[0], box);
      el.style.fontSize = line[2] + 'px'; el.style.fontWeight = line[3]; el.style.color = freeColor(item, line[1].fg, true);
      if (line[1].shadow) el.style.textShadow = '0 3px 14px rgba(0,0,0,.8)';
      freeDecorate(el, line[1], item, line[2]);
    });
  }

  function freeRender(box, item) {
    freeCard(box, item);
    box.style.left = item.x + 'px'; box.style.top = item.y + 'px';
  }

  function freeHide(e, instant) {
    var a = e.anim, st = e.box.style;
    st.transition = (instant || a === 'none') ? 'none' : 'opacity .45s ease, transform .45s ease, clip-path .5s ease';
    st.opacity = a === 'wipe' ? '1' : '0';
    st.transform = a === 'slide' ? 'translateX(-70px)' : 'none';
    st.clipPath = a === 'wipe' ? 'inset(-40px 100% -40px -40px)' : 'inset(-40px -40px -40px -40px)';
    e.shown = false;
  }

  function freeClear(e) { e.timers.forEach(clearTimeout); e.timers = []; }

  // Sale con su animación y después se quita su recuadro.
  function freeOut(id) {
    var e = freeOn[id];
    if (!e) return;
    freeClear(e); freeHide(e);
    e.timers.push(setTimeout(function () { e.box.remove(); if (freeOn[id] === e) delete freeOn[id]; }, 700));
  }

  function freeOutAll() { Object.keys(freeOn).forEach(freeOut); }

  // Entra, queda "seconds" (0 = hasta que lo saquen) y sale. Los otros títulos en pantalla siguen;
  // si este mismo ya estaba, sale y vuelve a entrar.
  function freePlay(id, seconds) {
    var item = F && F.items[id];
    if (!item || !(item.line1 || item.line2)) return;
    var e = freeOn[id];
    if (!e) {
      var box = document.createElement('div'); box.className = 'freebox'; freeLayer.appendChild(box);
      e = freeOn[id] = { box: box, timers: [], anim: 'none', shown: false };
    }
    var wait = e.shown ? 600 : 0;
    freeClear(e); if (e.shown) freeHide(e);
    e.timers.push(setTimeout(function () {
      var st = e.box.style;
      e.anim = item.animation;
      freeRender(e.box, item); freeHide(e, true); void e.box.offsetWidth;
      st.transition = e.anim === 'none' ? 'none' : 'opacity .45s ease, transform .45s ease, clip-path .5s ease';
      st.opacity = '1'; st.transform = 'none'; st.clipPath = 'inset(-40px -40px -40px -40px)';
      e.shown = true;
      if (seconds > 0) e.timers.push(setTimeout(function () { freeOut(id); }, Math.max(1500, seconds * 1000)));
    }, wait));
  }

  function freeSchedule() {
    freePlan.forEach(clearTimeout); freePlan = [];
    if (!F.key || !F.started) return;
    var now = Date.now();
    F.schedule.forEach(function (entry, i) {
      var item = F.items[entry.item], when = F.started + entry.at * 1000, id = F.key + '|' + i + '|' + when;
      if (!item || freePlayed[id] || when - now < -5000) return;
      if (F.ends && when + 2000 >= F.ends) return;   // el bloque termina antes
      freePlan.push(setTimeout(function () {
        if (freePlayed[id]) return;
        freePlayed[id] = 1;
        freePlay(entry.item, entry.duration || item.duration);
      }, Math.max(0, when - now)));
    });
  }

  function placeFree() {
    if (!F) {
      freePlan.forEach(clearTimeout); freePlan = [];
      Object.keys(freeOn).forEach(function (id) { freeClear(freeOn[id]); freeOn[id].box.remove(); });
      freeOn = {}; return;
    }
    // Órdenes del operador que esta página todavía no hizo (al abrirla, las viejas no se repiten).
    var first = freeSeen === null, seen = {}, fired = {};
    if (F.key !== freeKey) { freeKey = F.key; freePlayed = {}; }
    (F.events || []).forEach(function (ev) {
      if (!first && !freeSeen[ev.token]) {
        if (ev.action === 'fire') { fired[ev.id] = 1; freePlay(ev.id, (F.items[ev.id] || {}).duration || 0); }
        else if (ev.id) freeOut(ev.id);
        else freeOutAll();
      }
      seen[ev.token] = 1;
    });
    freeSeen = seen;
    Object.keys(freeOn).forEach(function (id) {   // lo editaron mientras está al aire
      if (!fired[id] && freeOn[id].shown && F.items[id]) freeRender(freeOn[id].box, F.items[id]);
    });
    freeSchedule();   // sólo agenda lo que todavía no salió en este bloque
  }

  // ---- publicidad con video: Titles dice cuándo sale; acá entra, pasa el clip, sale y, si repite, vuelve.
  // Pueden estar varios a la vez: cada salida ("run") tiene su recuadro dentro de #ad (id del anuncio -> run).
  var adLayer = document.getElementById('ad'), A = null, adSignature = 'null';
  var adSeen = null, adRuns = {};

  function adClear(run) { run.timers.forEach(clearTimeout); run.timers = []; }
  function adLater(run, fn, ms) { run.timers.push(setTimeout(fn, ms)); }
  function adLive(run) { return adRuns[run.id] === run; }

  function adStopMedia(run) {
    var media = run.box.querySelector('video');
    if (media) { media.pause(); media.removeAttribute('src'); media.load(); }
  }

  function adHide(run, instant) {
    var a = run.item.animation, st = run.box.style;
    st.transition = (instant || a === 'none') ? 'none' : 'opacity .45s ease, transform .45s ease, clip-path .5s ease';
    st.opacity = a === 'wipe' ? '1' : '0';
    st.transform = a === 'slide' ? 'translateX(-70px)' : 'none';
    st.clipPath = a === 'wipe' ? 'inset(-40px 100% -40px -40px)' : 'inset(-40px -40px -40px -40px)';
  }

  // Sale con su animación; después se para el clip y se quita el recuadro.
  function adDrop(run) {
    if (adLive(run)) delete adRuns[run.id];
    adClear(run); adHide(run);
    setTimeout(function () { adStopMedia(run); run.box.remove(); }, 700);
  }

  function adOut(id) { if (adRuns[id]) adDrop(adRuns[id]); }
  function adOutAll() { Object.keys(adRuns).forEach(adOut); }

  // Zócalo (video a un lado, texto al otro), cuadro (video arriba, texto abajo) o sólo el video.
  function adRender(run) {
    var item = run.item, adBox = run.box;
    adBox.textContent = ''; adBox.removeAttribute('style');
    var s = adBox.style, row = item.layout === 'lower_left' || item.layout === 'lower_right';
    s.display = 'flex'; s.left = item.x + 'px'; s.top = item.y + 'px';
    s.flexDirection = item.layout === 'lower_right' ? 'row-reverse' : (row ? 'row' : 'column');
    s.alignItems = row ? 'center' : 'flex-start';
    var media = document.createElement(item.kind === 'video' ? 'video' : 'img');
    media.className = 'media'; media.style.width = item.width + 'px';
    adBox.appendChild(media);
    if (item.layout !== 'video' && (item.line1 || item.line2)) {
      var text = document.createElement('div'); adBox.appendChild(text);
      freeCard(text, item);
      if (!row) { text.style.boxSizing = 'border-box'; text.style.minWidth = item.width + 'px'; }   // cuadro: al menos el ancho del video
    }
    return media;
  }

  // Una aparición: entra cuando el clip ya se puede ver, queda "seconds" (0 = lo que dura el clip; el
  // video hace loop si se le dio más tiempo) y sale. Si el anuncio repite, espera "gap" y vuelve.
  function adShow(run) {
    var item = run.item, done = false, started = false, adBox = run.box;
    var seconds = run.seconds || item.duration || (item.kind === 'video' ? 0 : 10);
    adClear(run); adStopMedia(run);
    var media = adRender(run); adHide(run, true); void adBox.offsetWidth;
    function finish() {
      if (done || !adLive(run)) return;
      done = true; run.shown++;
      if (run.repeat && item.repeat && (!item.times || run.shown < item.times)) {
        adHide(run); adLater(run, function () { adStopMedia(run); }, 700);
        adLater(run, function () { if (adLive(run)) adShow(run); }, Math.max(1000, item.gap * 1000));
      } else adDrop(run);
    }
    function start() {
      if (started || !adLive(run)) return;
      started = true;
      if (item.kind === 'video') {
        var playing = media.play();
        // Si el navegador no deja que suene, sale muda antes que no salir.
        if (playing && playing.catch) playing.catch(function () { media.muted = true; media.play(); });
      }
      adBox.style.transition = item.animation === 'none' ? 'none' : 'opacity .45s ease, transform .45s ease, clip-path .5s ease';
      adBox.style.opacity = '1'; adBox.style.transform = 'none'; adBox.style.clipPath = 'inset(-40px -40px -40px -40px)';
      adLater(run, finish, seconds > 0 ? Math.max(1500, seconds * 1000) : 600000);   // 0: lo cierra el fin del clip
    }
    if (item.kind === 'video') {
      media.muted = !item.audio; media.volume = item.volume / 100; media.playsInline = true; media.preload = 'auto';
      media.loop = seconds > 0;
      media.onended = function () { if (!media.loop) finish(); };
      media.oncanplay = start;
      media.onerror = function () { adLater(run, finish, 1000); };
    } else {
      media.onload = start;
    }
    adLater(run, start, 5000);   // por red puede tardar: a los 5 s entra igual
    media.src = item.src;
  }

  // Los otros anuncios en pantalla siguen (salvo los de "replace"); si este mismo ya estaba, sale y vuelve a entrar.
  function adPlay(play) {
    (play.replace || []).forEach(function (id) { if (id !== play.id) adOut(id); });
    var item = A && A.items[play.id];
    if (!item) return;
    var wait = adRuns[play.id] ? 600 : 0;
    adOut(play.id);
    var box = document.createElement('div'); box.className = 'adbox'; adLayer.appendChild(box);
    var run = adRuns[play.id] = { id: play.id, item: item, seconds: play.seconds, repeat: play.repeat, shown: 0, timers: [], box: box };
    adLater(run, function () { if (adLive(run)) adShow(run); }, wait);
  }

  function placeAds() {
    if (!A) { adOutAll(); return; }
    // Órdenes de Titles que esta página todavía no hizo (al abrirla, las viejas no se repiten).
    var first = adSeen === null, seen = {};
    (A.events || []).forEach(function (ev) {
      if (!first && !adSeen[ev.token]) {
        if (ev.action === 'play') adPlay(ev);
        else if (ev.ids && ev.ids.length) ev.ids.forEach(adOut);
        else adOutAll();
      }
      seen[ev.token] = 1;
    });
    adSeen = seen;
    Object.keys(adRuns).forEach(function (id) {   // lo editaron: vale desde la próxima aparición
      if (A.items[id]) adRuns[id].item = A.items[id];
    });
  }

  // ---- versículos: un recuadro que va cambiando de texto cada tantos segundos
  function verseFill() {
    var item = V.items[verseIndex % V.items.length];
    verseText.textContent = item.text; verseRef.textContent = item.ref;
    verseRef.style.display = (V.show_ref && item.ref) ? 'block' : 'none';
  }

  function verseNext() {
    if (V.shuffle && V.items.length > 2) {
      var pick;
      do { pick = Math.floor(Math.random() * V.items.length); } while (pick === verseIndex % V.items.length);
      verseIndex = pick;
    } else verseIndex++;
    verseFill();
  }

  function placeVerse() {
    if (verseTimer) { clearTimeout(verseTimer); verseTimer = null; }
    if (!V || !V.items.length) { verseBox.style.display = 'none'; return; }
    var s = verseBox.style, S = V.size;
    verseBox.textContent = '';
    verseText = span('text', '', verseBox); verseRef = span('ref', '', verseBox);
    s.display = 'flex'; s.left = V.x + 'px'; s.top = V.y + 'px'; s.width = V.width + 'px';
    s.padding = (S * 0.55) + 'px ' + (S * 0.7) + 'px';
    s.background = rgba(V.bg, V.opacity); s.color = V.fg;
    s.borderLeft = Math.round(S * 0.22) + 'px solid ' + V.accent;
    s.fontFamily = "'" + V.font + "', 'Segoe UI', Arial, sans-serif"; s.fontSize = S + 'px';
    s.transition = V.animated ? 'opacity .6s ease' : 'none'; s.opacity = '1';
    verseRef.style.color = V.ref_fg; verseRef.style.fontSize = (S * 0.62) + 'px'; verseRef.style.marginTop = (S * 0.3) + 'px';
    verseIndex = verseIndex % V.items.length;   // un retoque de diseño no vuelve al primero
    verseFill();
    verseCycle();
  }

  // Cada versículo queda "interval" segundos; después sale, pasa la pausa (si hay) y entra el siguiente.
  function verseCycle() {
    verseTimer = setTimeout(function () {
      if (!V) return;
      if (V.items.length < 2 && !V.pause) { verseCycle(); return; }   // uno solo y sin pausa: queda fijo
      verseBox.style.opacity = '0';
      verseTimer = setTimeout(function () {
        if (!V) return;
        verseNext(); verseBox.style.opacity = '1';
        verseCycle();
      }, (V.animated ? 650 : 0) + V.pause * 1000);
    }, V.interval * 1000);
  }

  function apply(next) {
    if (!next || !next.items || !next.style) return;
    if (next.page && next.page !== PAGE && window.name !== 'reload-' + next.page) {
      // La app se actualizó: esta página quedó vieja. Una sola recarga por versión.
      window.name = 'reload-' + next.page; location.reload(); return;
    }
    var titleSig = JSON.stringify(next.title || null);
    if (titleSig !== titleSignature) { titleSignature = titleSig; T = next.title || null; placeTitle(); }
    var verseSig = JSON.stringify(next.verse || null);
    if (verseSig !== verseSignature) { verseSignature = verseSig; V = next.verse || null; placeVerse(); }
    var freeSig = JSON.stringify(next.free || null);
    if (freeSig !== freeSignature) { freeSignature = freeSig; F = next.free || null; placeFree(); }
    var adSig = JSON.stringify(next.ads || null);
    if (adSig !== adSignature) { adSignature = adSig; A = next.ads || null; placeAds(); }
    wxBoard.set(next.wxboard || null);
    mkBoard.set(next.markets || null);
    var clockSig = JSON.stringify(next.clock || null);
    if (clockSig !== JSON.stringify(CL)) { CL = next.clock || null; tick(); }
    var citiesSig = JSON.stringify([next.cities || null, next.style]);
    if (citiesSig !== citiesSignature) { citiesSignature = citiesSig; C = next.cities || null; placeCities(next.style); }
    var sig = JSON.stringify([next.style, next.items, next.logo || null, next.weather || null]);
    // "apply" cambia cuando el operador hizo algo en la app: eso no espera a que termine la vuelta.
    var force = next.apply !== applyToken; applyToken = next.apply;
    if (sig === signature) {
      if (force && pending) { data = pending; pending = null; x = 30; build(); }
      return;
    }
    signature = sig;
    var styleSig = JSON.stringify(next.style), logoSig = JSON.stringify(next.logo || null);
    var logoChanged = logoSig !== logoSignature;
    if (logoChanged) { logoSignature = logoSig; logo = next.logo || null; }
    var weatherSig = JSON.stringify(next.weather || null), weatherChanged = weatherSig !== weatherSignature;
    if (weatherChanged) { weatherSignature = weatherSig; weather = next.weather || null; }
    if (!data || !data.items.length || styleSig !== styleSignature) {
      // Primer dato o cambio de diseño: se aplica ya. Sólo titulares: al terminar la vuelta.
      styleSignature = styleSig; data = next; pending = null; applyStyle(next.style);
      if (logoChanged) buildLogo();
      placeLogo(); placeWeather(); build();
    } else {
      if (logoChanged) { buildLogo(); placeLogo(); }
      if (weatherChanged) placeWeather();
      if (logoChanged || weatherChanged) build();
      if (JSON.stringify(next.items) !== JSON.stringify(data.items)) {
        if (force) { data = next; pending = null; x = 30; build(); } else pending = next;
      }
    }
  }

  function load() {
    var s = document.createElement('script');
    s.src = 'ticker_data.js?t=' + Date.now();
    s.onload = function () { s.remove(); apply(window.TOPOPRO_TICKER); };
    s.onerror = function () { s.remove(); };
    document.head.appendChild(s);
  }

  function frame(now) {
    var dt = lastTime ? Math.min(0.1, (now - lastTime) / 1000) : 0; lastTime = now;
    if (data && setWidth) {
      x -= data.style.speed * dt;
      if (-x >= setWidth) {
        x += setWidth;
        if (pending) { data = pending; pending = null; x = 0; build(); }
      }
      track.style.transform = 'translate3d(' + x + 'px,0,0)';
    }
    requestAnimationFrame(frame);
  }

  // Reloj que va cambiando (CL): la hora de acá y la de cada ciudad, con su nombre al lado. Todas las
  // páginas abiertas muestran la misma zona al mismo tiempo porque sale de la hora, no de un contador.
  var CL = null, clockZone = -1;
  function tick() {
    var d = new Date();
    if (CL && CL.zones.length) {
      var i = Math.floor(d.getTime() / (CL.every * 1000)) % CL.zones.length, z = CL.zones[i];
      [clock, clockFree].forEach(function (el) {
        el.textContent = zoneTime(z.tz, d);
        if (z.label) {
          var name = span('zone', z.label, el);
          name.style.fontSize = '.48em'; name.style.marginLeft = '.45em'; name.style.color = data ? data.style.source_fg : '';
        }
        if (i !== clockZone) { el.style.animation = 'none'; void el.offsetWidth; el.style.animation = 'w-in .5s ease both'; }
      });
      clockZone = i;
    } else {
      clock.textContent = clockFree.textContent = ('0' + d.getHours()).slice(-2) + ':' + ('0' + d.getMinutes()).slice(-2);
      if (clockZone !== -1) { clock.style.animation = clockFree.style.animation = ''; clockZone = -1; }
    }
    citiesTick(d);
  }

  // ---- zoom: fondo propio, recuadro de contenido y hueco para el programa
  var zoomBox = document.getElementById('zoom'), zoomWrap = document.getElementById('zbgwrap'), zoomContent = document.getElementById('zcontent');
  var Z = null, zoomOn = false, zoomLayoutSig = '', zoomBgSig = '', zoomItemSig = '', zoomIndex = -1, zoomOffTimer = null, zoomPreload = null;

  function zoomLayout() {
    var c = Z.content, p = Z.program, s = zoomContent.style;
    s.left = c.x + 'px'; s.top = c.y + 'px'; s.width = c.w + 'px'; s.height = c.h + 'px';
    s.borderRadius = Z.radius + 'px'; s.background = rgba(Z.box_bg, Z.box_opacity);
    s.fontFamily = "'" + Z.font + "', 'Segoe UI', Arial, sans-serif"; s.fontSize = Z.text_size + 'px'; s.color = Z.text_fg;
    // El fondo tapa todo menos el hueco del programa (evenodd: el segundo rectángulo resta).
    // En el empalme no hay hueco: los dos van en overlays del mezclador, arriba de la página.
    zoomWrap.style.clipPath = Z.hole === false ? 'none'
      : "path(evenodd, 'M0 0H1920V1080H0Z M" + p.x + ' ' + p.y + 'H' + (p.x + p.w) + 'V' + (p.y + p.h) + 'H' + p.x + "Z')";
  }

  function zoomBackground(bg) {
    zoomWrap.textContent = '';
    if (!bg) return;
    var el = document.createElement(bg.kind === 'video' ? 'video' : 'img');
    el.className = 'zbg';
    if (bg.kind === 'video') { el.muted = true; el.loop = true; el.playsInline = true; el.autoplay = true; }
    el.src = bg.src;
    zoomWrap.appendChild(el);
    if (bg.kind === 'video') { var p = el.play(); if (p && p.catch) p.catch(function () {}); }
  }

  function zoomStopMedia() {
    var videos = zoomContent.querySelectorAll('video');
    for (var i = 0; i < videos.length; i++) { videos[i].pause(); videos[i].removeAttribute('src'); videos[i].load(); }
  }

  // Una imagen nueva entra encima de la anterior cuando ya cargó: el cambio con flecha no parpadea.
  function zoomSlide(src) {
    var old = zoomContent.querySelectorAll('img'), img = document.createElement('img');
    img.style.opacity = '0';
    img.onload = function () {
      img.style.opacity = '1';
      setTimeout(function () { for (var i = 0; i < old.length; i++) old[i].remove(); }, 400);
    };
    img.onerror = img.onload;
    img.src = src;
    zoomContent.appendChild(img);
  }

  function zoomFill(item, index) {
    if (item.kind === 'sequence') {
      zoomSlide(item.src[index]);
      var next = item.src[index + 1];
      if (next) { zoomPreload = new Image(); zoomPreload.src = next; }   // la siguiente ya queda en memoria
      return;
    }
    zoomStopMedia(); zoomContent.textContent = '';
    if (item.kind === 'input' || item.kind === 'handoff' || item.kind === 'lbar') return;   // el mezclador / sólo el fondo
    if (item.kind === 'image') { zoomSlide(item.src[0]); return; }
    if (item.kind === 'video') {
      var v = document.createElement('video');
      v.muted = !item.audio; v.loop = item.loop; v.playsInline = true; v.preload = 'auto'; v.src = item.src[0];
      zoomContent.appendChild(v);
      var playing = v.play();
      // Si el navegador no deja que suene, sale muda antes que no salir.
      if (playing && playing.catch) playing.catch(function () { v.muted = true; v.play(); });
      return;
    }
    var box = span('ztext', '', zoomContent), text = span('', item.text, box);
    text.style.display = 'block';
    if (item.ref) { var ref = span('zref', item.ref, box); ref.style.color = Z.ref_fg; }
  }

  function applyZoom(next) {
    if (!next) return;
    Z = next;
    var layoutSig = JSON.stringify([Z.content, Z.program, Z.radius, Z.font, Z.text_size, Z.text_fg, Z.ref_fg, Z.box_bg, Z.box_opacity, Z.hole]);
    if (layoutSig !== zoomLayoutSig) { zoomLayoutSig = layoutSig; zoomLayout(); }
    var bgSig = JSON.stringify(Z.background || null);
    if (bgSig !== zoomBgSig) { zoomBgSig = bgSig; zoomBackground(Z.background); }
    var ms = Z.ms;
    if (!Z.on) {
      if (zoomOn) {
        zoomOn = false;
        zoomBox.style.transition = 'opacity ' + ms + 'ms ease'; zoomBox.style.opacity = '0';
        zoomOffTimer = setTimeout(function () {
          zoomBox.style.display = 'none'; zoomStopMedia(); zoomContent.textContent = '';
          zoomItemSig = ''; zoomIndex = -1; stage.classList.remove('zooming');
        }, ms);
      }
      return;
    }
    if (zoomOffTimer) { clearTimeout(zoomOffTimer); zoomOffTimer = null; }
    var itemSig = JSON.stringify(Z.item);
    if (itemSig !== zoomItemSig) {
      zoomItemSig = itemSig; zoomIndex = Z.index;
      if (Z.item.kind === 'sequence') { zoomStopMedia(); zoomContent.textContent = ''; }
      zoomFill(Z.item, Z.index);
    } else if (Z.index !== zoomIndex) {
      zoomIndex = Z.index; zoomFill(Z.item, Z.index);
    }
    stage.classList.toggle('zooming', !!Z.hide_graphics);
    if (!zoomOn) {
      zoomOn = true;
      zoomBox.style.transition = 'none'; zoomBox.style.display = 'block'; zoomBox.style.opacity = '0'; void zoomBox.offsetWidth;
      zoomBox.style.transition = 'opacity ' + ms + 'ms ease'; zoomBox.style.opacity = '1';
    }
  }

  function loadZoom() {
    var s = document.createElement('script');
    s.src = 'zoom_data.js?t=' + Date.now();
    s.onload = function () { s.remove(); applyZoom(window.TOPOPRO_ZOOM); };
    s.onerror = function () { s.remove(); };
    document.head.appendChild(s);
  }

  // ---- placas (pronóstico y bolsa): el diseño llega con ticker_data.js; si están al aire, con su archivo de
  // estado (pronostico_state.js, bolsa_state.js), que se lee seguido. Cada una en su capa.
  var boards = [];

  function updateBoarding() {
    stage.classList.toggle('boarding', boards.some(function (b) { return b.hiding(); }));
  }

  function forecastCard(B, c) {
    var card = document.createElement('div'), main, sky, extra, temps;
    span('bstripe', '', card).style.background = c.stripe;
    main = span('bmain', '', card);
    span('bname', c.name, main);
    sky = span('bsky', '', main);
    if (c.svg) { var ico = span('bico', '', sky); ico.innerHTML = c.svg; }
    if (c.text) span('btext', c.text, sky);
    if (c.humidity || c.wind) {
      extra = span('bextra', '', main);
      if (c.humidity) span('', B.labels.humidity + ' ' + c.humidity, extra);
      if (c.wind) span('', B.labels.wind + ' ' + c.wind, extra);
    }
    temps = span('btemps', '', card);
    var high = span('btemp', c.max || '--', temps); high.style.color = B.max_color;
    span('blabel', B.labels.max, temps).style.color = B.max_color;
    var low = span('btemp', c.min || '--', temps); low.style.color = B.min_color;
    span('blabel', B.labels.min, temps).style.color = B.min_color;
    if (c.photo) span('bphoto', '', card).style.backgroundImage = "url('" + c.photo + "')";
    return card;
  }

  function marketCard(B, c) {
    var card = document.createElement('div'), main, quote;
    span('bstripe', '', card).style.background = c.stripe;
    main = span('bmain', '', card);
    span('bname', c.name, main);
    if (c.detail) span('bdetail', c.detail, main);
    quote = span('bquote', '', card);
    span('bprice', c.price || '--', quote);
    if (c.change) span('bchange', c.change, quote).style.color = c.color;
    return card;
  }

  function makeBoard(id, stateFile, stateName) {
    var box = document.getElementById(id), B = null, signature = 'null', BS = null, on = false;
    var offTimer = null, pageTimer = null, page = 0, bg = null, grid = null, gridPage = -1;

    function place() {
      if (pageTimer) { clearInterval(pageTimer); pageTimer = null; }
      // El mismo fondo queda (un video sacado de la página se detiene): una lectura nueva no lo corta.
      var keep = bg && B && B.bg && bg.getAttribute('data-src') === B.bg.src ? bg : null;
      Array.prototype.slice.call(box.childNodes).forEach(function (node) { if (node !== keep) node.remove(); });
      bg = keep; grid = null; gridPage = -1;
      if (!B) { show(false); if (!on) box.style.display = 'none'; return; }
      if (keep && keep.tagName === 'VIDEO') { keep.muted = !B.audio; keep.volume = B.volume / 100; }
      if (B.bg && !keep) {
        bg = document.createElement(B.bg.kind === 'video' ? 'video' : 'img');
        bg.className = 'bbg';
        if (B.bg.kind === 'video') {
          bg.loop = true; bg.playsInline = true; bg.preload = 'auto';
          bg.muted = !B.audio; bg.volume = B.volume / 100;
        }
        bg.src = B.bg.src; bg.setAttribute('data-src', B.bg.src);
        box.appendChild(bg);
      }
      var b = B.box, board = document.createElement('div');
      board.className = 'bboard';
      board.style.left = b.x + 'px'; board.style.top = b.y + 'px'; board.style.width = b.w + 'px'; board.style.height = b.h + 'px';
      board.style.fontFamily = "'" + B.font + "', 'Segoe UI', Arial, sans-serif";
      box.appendChild(board);
      if (B.title && B.title_size) {
        var title = span('btitle', B.title, board);
        title.style.fontSize = B.title_size + 'px'; title.style.background = B.title_bg; title.style.color = B.title_text;
      }
      grid = document.createElement('div'); grid.className = 'bgrid'; board.appendChild(grid);
      if (page * B.per_page >= B.cards.length) page = 0;
      fill(false);
      if (on) { if (!keep) media(true); cycle(); }
      else { box.style.transition = 'none'; box.style.opacity = '0'; box.style.display = 'block'; }   // armada e invisible
      show(!!(BS && BS.on));
    }

    function card(c) {
      var el = B.kind === 'markets' ? marketCard(B, c) : forecastCard(B, c);
      el.className = 'bcard';
      el.style.background = rgba(B.card_bg, B.card_opacity); el.style.color = B.card_text;
      return el;
    }

    // Pone las tarjetas de la página de ahora: hasta 6, en dos columnas (con 3 o menos en total, una; la última
    // página usa la misma grilla que las otras) y las hace entrar una tras otra.
    function fill(animate) {
      var cards = B.cards.slice(page * B.per_page, page * B.per_page + B.per_page), cols = B.cards.length > 3 ? 2 : 1;
      var rows = Math.max(1, Math.ceil(cards.length / cols));
      grid.textContent = ''; gridPage = page;
      grid.style.gridTemplateColumns = 'repeat(' + cols + ', 1fr)';
      grid.style.gridTemplateRows = 'repeat(' + Math.max(rows, 3) + ', 1fr)';
      var slotH = (B.box.h - (B.title && B.title_size ? B.title_size * 1.6 : 0)) / Math.max(rows, 3);
      cards.forEach(function (c, i) {
        var slot = document.createElement('div'), el = card(c);
        slot.className = 'bslot'; slot.style.fontSize = Math.round(slotH * 0.2) + 'px';   // todo en la tarjeta se mide en em
        slot.appendChild(el); grid.appendChild(slot);
        el.style.transitionDelay = (animate || on ? i * 90 : 0) + 'ms';
        void el.offsetWidth;
        el.classList.add('in');
      });
    }

    // Al salir al aire, las tarjetas que ya están dibujadas vuelven a entrar escalonadas (no se arman de nuevo).
    function replay() {
      var cards = grid.querySelectorAll('.bcard'), i;
      for (i = 0; i < cards.length; i++) {
        cards[i].classList.add('reset'); cards[i].classList.remove('in', 'out');
        cards[i].style.transitionDelay = (i * 90) + 'ms';
      }
      void grid.offsetWidth;
      for (i = 0; i < cards.length; i++) { cards[i].classList.remove('reset'); cards[i].classList.add('in'); }
    }

    // Más de 6: cada "page_seconds" salen las tarjetas (también escalonadas) y entran las siguientes.
    function cycle() {
      if (pageTimer) { clearInterval(pageTimer); pageTimer = null; }
      if (!B || B.cards.length <= B.per_page) return;
      pageTimer = setInterval(function () {
        var pages = Math.ceil(B.cards.length / B.per_page), cards = grid.querySelectorAll('.bcard');
        for (var i = 0; i < cards.length; i++) { cards[i].style.transitionDelay = (i * 70) + 'ms'; cards[i].classList.remove('in'); cards[i].classList.add('out'); }
        setTimeout(function () {
          if (!B || !grid) return;
          page = (page + 1) % pages;
          fill(true);
        }, 550 + cards.length * 70);
      }, B.page_seconds * 1000);
    }

    function media(play) {
      if (!bg || bg.tagName !== 'VIDEO') return;
      if (play) {
        if (bg.currentTime) bg.currentTime = 0;
        var playing = bg.play();
        // Si el navegador no deja que suene, sale mudo antes que no salir.
        if (playing && playing.catch) playing.catch(function () { bg.muted = true; bg.play(); });
      } else { bg.pause(); bg.currentTime = 0; }   // el primer cuadro queda listo para la próxima salida
    }

    function show(next) {
      var ms = B ? B.ms : 0;
      if (next && B) {
        if (offTimer) { clearTimeout(offTimer); offTimer = null; }
        if (on) { updateBoarding(); return; }
        on = true; page = 0;
        updateBoarding();
        box.classList.add('entering');
        box.style.transition = 'none'; box.style.display = 'block'; box.style.opacity = '0'; void box.offsetWidth;
        if (grid && gridPage === 0) replay(); else fill(true);
        box.style.transition = 'opacity ' + ms + 'ms ease'; box.style.opacity = '1';
        setTimeout(function () { if (on) box.classList.remove('entering'); }, ms + 800);
        media(true);
        cycle();
        return;
      }
      if (!on) { updateBoarding(); return; }
      on = false;
      updateBoarding();
      if (pageTimer) { clearInterval(pageTimer); pageTimer = null; }
      box.style.transition = 'opacity ' + ms + 'ms ease'; box.style.opacity = '0';
      offTimer = setTimeout(function () {
        offTimer = null; box.classList.remove('entering'); media(false);
        // Queda armada (invisible) con la primera página, lista para la próxima salida.
        page = 0;
        if (B && grid) { if (gridPage !== 0) fill(false); } else box.style.display = 'none';
      }, ms);
    }

    function loadState() {
      var s = document.createElement('script');
      s.src = stateFile + '?t=' + Date.now();
      s.onload = function () {
        s.remove();
        var next = window[stateName] || null;
        if (JSON.stringify(next) !== JSON.stringify(BS)) { BS = next; show(!!(BS && BS.on)); }
      };
      s.onerror = function () { s.remove(); };
      document.head.appendChild(s);
    }

    var self = {
      set: function (next) {
        var sig = JSON.stringify(next);
        if (sig !== signature) { signature = sig; B = next; place(); }
      },
      hiding: function () { return !!(on && B && B.hide_graphics); }
    };
    boards.push(self);
    loadState(); setInterval(loadState, 400);
    return self;
  }

  var wxBoard = makeBoard('wxboard', 'pronostico_state.js', 'TOPOPRO_WXBOARD');
  var mkBoard = makeBoard('mkboard', 'bolsa_state.js', 'TOPOPRO_MKBOARD');
  loadZoom(); setInterval(loadZoom, 300);   // las flechas de Titles se ven enseguida
  load(); setInterval(load, 3000);   // archivo local: leerlo seguido no cuesta nada
  tick(); setInterval(tick, 1000);
  requestAnimationFrame(frame);
})();
</script>
</body>
</html>
"""
PAGE_HTML = PAGE_HTML.replace("__FREE_PRESETS__", json.dumps(FREE_PRESETS))
PAGE_VERSION = hashlib.sha1(PAGE_HTML.encode("utf-8")).hexdigest()[:10]
PAGE_HTML = PAGE_HTML.replace("__PAGE_VERSION__", PAGE_VERSION)
