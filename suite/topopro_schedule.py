import json
import copy
import random
import shutil
import subprocess
import os
from topopro_red import ruta_local
import re
import sys
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from generator_theme import (ACCENT, BG, BORDER, CARD, FIELD, MUTED, TEXT, WARNING,
                             dark_entry, dark_option, setup_styles)
from topopro_widgets import ajustar_a_pantalla, area_desplazable

APP_TITLE = "TopoPro - Schedule"
APP_VERSION = "5.20.3"
DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

LANG_CONFIG_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro"
LANG_CONFIG_FILE = LANG_CONFIG_DIR / "config.json"
TRANSLATIONS = {'es': {'language': 'Idioma', 'movie': 'PELÍCULA', 'break': 'TANDA', 'live': 'VIVO', 'new': 'Nuevo', 'open': 'Abrir', 'save': 'Guardar', 'export_excel': 'Exportar Excel', 'add_file': 'Agregar archivo', 'add_live': 'Agregar VIVO', 'new_manual': 'Nuevo manual', 'move_overflow': 'Pasar exceso al día siguiente', 'edit_selected': 'Editar seleccionado', 'change_type': 'Cambiar tipo de seleccionados:', 'delete_selected': 'Eliminar seleccionado', 'scheduled_day': 'Día', 'type': 'Tipo', 'name': 'Nombre', 'start_time': 'Hora inicio', 'duration': 'Duración', 'file_path': 'Ruta de archivo', 'vmix_input': 'Input vMix', 'browse': 'Examinar', 'cancel': 'Cancelar', 'language_changed': 'Idioma cambiado. Reiniciá TopoPro Schedule para aplicarlo.'}, 'en': {'language': 'Language', 'movie': 'MOVIE', 'break': 'BREAK', 'live': 'LIVE', 'new': 'New', 'open': 'Open', 'save': 'Save', 'export_excel': 'Export Excel', 'add_file': 'Add file', 'add_live': 'Add LIVE', 'new_manual': 'New manual', 'move_overflow': 'Move overflow to next day', 'edit_selected': 'Edit selected', 'change_type': 'Change selected type:', 'delete_selected': 'Delete selected', 'scheduled_day': 'Day', 'type': 'Type', 'name': 'Name', 'start_time': 'Start time', 'duration': 'Duration', 'file_path': 'File path', 'vmix_input': 'vMix input', 'browse': 'Browse', 'cancel': 'Cancel', 'language_changed': 'Language changed. Restart TopoPro Schedule to apply it.'}, 'pt': {'language': 'Idioma', 'movie': 'FILME', 'break': 'INTERVALO', 'live': 'AO VIVO', 'new': 'Novo', 'open': 'Abrir', 'save': 'Salvar', 'export_excel': 'Exportar Excel', 'add_file': 'Adicionar arquivo', 'add_live': 'Adicionar AO VIVO', 'new_manual': 'Novo manual', 'move_overflow': 'Mover excesso para o próximo dia', 'edit_selected': 'Editar selecionado', 'change_type': 'Alterar tipo dos selecionados:', 'delete_selected': 'Excluir selecionado', 'scheduled_day': 'Dia', 'type': 'Tipo', 'name': 'Nome', 'start_time': 'Hora de início', 'duration': 'Duração', 'file_path': 'Caminho do arquivo', 'vmix_input': 'Input vMix', 'browse': 'Procurar', 'cancel': 'Cancelar', 'language_changed': 'Idioma alterado. Reinicie o TopoPro Schedule para aplicar.'}}

TRANSLATIONS["es"].update({"programming":"Programación","refresh_inputs":"Actualizar entradas","generate_schedule":"Generar programación","library_events":"BIBLIOTECA / EVENTOS","start":"Inicio","path":"Ruta"})
TRANSLATIONS["en"].update({"programming":"Programming","refresh_inputs":"Refresh inputs","generate_schedule":"Generate schedule","library_events":"LIBRARY / EVENTS","start":"Start","path":"Path"})
TRANSLATIONS["pt"].update({"programming":"Programação","refresh_inputs":"Atualizar entradas","generate_schedule":"Gerar programação","library_events":"BIBLIOTECA / EVENTOS","start":"Início","path":"Caminho"})
TRANSLATIONS["es"].update({"add_file":"Agregar PELÍCULA","add_break":"Agregar TANDA"})
TRANSLATIONS["en"].update({"add_file":"Add MOVIE","add_break":"Add BREAK"})
TRANSLATIONS["pt"].update({"add_file":"Adicionar FILME","add_break":"Adicionar INTERVALO"})
TRANSLATIONS["es"].update({"status_ready":"Listo"})
TRANSLATIONS["en"].update({"status_ready":"Ready"})
TRANSLATIONS["pt"].update({"status_ready":"Pronto"})
TRANSLATIONS["es"].update({
    "subtasks_title": "Subtareas — {name}", "col_action": "Acción", "col_relative_start": "Inicio relativo",
    "col_duration": "Duración", "col_overlay": "Overlay", "col_input_function": "Input / Función",
    "col_behavior": "Comportamiento", "behavior_repeat_block": "Repetir en cada bloque",
    "behavior_post_break": "Post TANDA", "behavior_block_only": "Solo bloque",
    "add": "Agregar", "edit": "Editar", "delete": "Eliminar", "close": "Cerrar",
    "browse_file_title": "Seleccionar archivo local o de red",
    "extra_params_hint": "Parámetros extra: una línea por parámetro, por ejemplo:\nMix=0\nValue=Hola\nInput=Nombre alternativo",
})
TRANSLATIONS["en"].update({
    "subtasks_title": "Subtasks — {name}", "col_action": "Action", "col_relative_start": "Relative start",
    "col_duration": "Duration", "col_overlay": "Overlay", "col_input_function": "Input / Function",
    "col_behavior": "Behavior", "behavior_repeat_block": "Repeat every block",
    "behavior_post_break": "After break", "behavior_block_only": "This block only",
    "add": "Add", "edit": "Edit", "delete": "Delete", "close": "Close",
    "browse_file_title": "Select local or network file",
    "extra_params_hint": "Extra parameters: one line per parameter, for example:\nMix=0\nValue=Hello\nInput=Alternate name",
})
TRANSLATIONS["pt"].update({
    "subtasks_title": "Subtarefas — {name}", "col_action": "Ação", "col_relative_start": "Início relativo",
    "col_duration": "Duração", "col_overlay": "Overlay", "col_input_function": "Input / Função",
    "col_behavior": "Comportamento", "behavior_repeat_block": "Repetir em cada bloco",
    "behavior_post_break": "Após o intervalo", "behavior_block_only": "Somente este bloco",
    "add": "Adicionar", "edit": "Editar", "delete": "Excluir", "close": "Fechar",
    "browse_file_title": "Selecionar arquivo local ou de rede",
    "extra_params_hint": "Parâmetros extras: uma linha por parâmetro, por exemplo:\nMix=0\nValue=Olá\nInput=Nome alternativo",
})

DAY_TRANSLATIONS = {
    "es": dict(zip(DAYS, DAYS)),
    "en": dict(zip(DAYS, ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])),
    "pt": dict(zip(DAYS, ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo"])),
}

def load_language():
    try:
        value = json.loads(LANG_CONFIG_FILE.read_text(encoding="utf-8")).get("language", "es")
        return value if value in TRANSLATIONS else "es"
    except Exception:
        return "es"

CURRENT_LANGUAGE = load_language()


def suite_vmix_url():
    """Dirección de vMix que se cargó en Playout (config compartido de la suite)."""
    try:
        url = str(json.loads(LANG_CONFIG_FILE.read_text(encoding="utf-8")).get("vmix_url") or "").strip()
    except Exception:
        return ""
    if not url:
        return ""
    if "://" not in url:
        url = "http://" + url
    return url if url.lower().endswith("/api/") else url.rstrip("/") + "/api/"

def tr(key):
    return TRANSLATIONS.get(CURRENT_LANGUAGE, TRANSLATIONS["es"]).get(key, key)

def trf(key, **kwargs):
    try:
        return tr(key).format(**kwargs)
    except Exception:
        return tr(key)

def tx(es, en, pt):
    """Texto armado en el lugar (avisos, errores, menús) en el idioma elegido."""
    return {"es": es, "en": en, "pt": pt}.get(CURRENT_LANGUAGE, es)

def visible_day(day):
    return DAY_TRANSLATIONS.get(CURRENT_LANGUAGE, DAY_TRANSLATIONS["es"]).get(day, day)

def internal_day(day):
    for labels in DAY_TRANSLATIONS.values():
        for canonical, visible in labels.items():
            if str(day).casefold() == str(visible).casefold():
                return canonical
    return day

def save_language(language):
    global CURRENT_LANGUAGE
    language = language if language in TRANSLATIONS else "es"
    LANG_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    data = {}
    try:
        data = json.loads(LANG_CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    data["language"] = language
    LANG_CONFIG_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    CURRENT_LANGUAGE = language

TYPE_KEYS={"PELICULA":"movie","TANDA":"break","VIVO":"live"}
def visible_type(value): return tr(TYPE_KEYS.get(str(value).upper(), str(value)))
def internal_type(value):
    value=str(value or "").strip().upper()
    for internal,key in TYPE_KEYS.items():
        for data in TRANSLATIONS.values():
            if value==str(data.get(key,"" )).upper(): return internal
    return value

MEDIA_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".mxf", ".mpg", ".mpeg", ".ts", ".m2ts", ".wmv", ".webm"}

def resource_path(relative_path: str) -> str:
    """Ruta de recursos compatible con ejecución normal y PyInstaller."""
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

def app_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent

PROGRAMACIONES_DIR = Path(
    os.environ.get("PROGRAMDATA", str(Path.home()))
) / "TopoPro" / "programaciones"
PROGRAMACIONES_DIR.mkdir(parents=True, exist_ok=True)

LIVE_SYNC_FILE = PROGRAMACIONES_DIR / "topopro_live_schedule.json"
NEXT_SYNC_FILE = PROGRAMACIONES_DIR / "topopro_next_schedule.json"


def items_de_payload(data, listas=None):
    """Elementos de un archivo de Schedule: "days" es la lista 1 y "listas" las 2-4.
    Con `listas`, sólo los de esas listas."""
    grupos = [(1, data.get("days") or {})]
    grupos += [(clean_lista(numero), dias or {}) for numero, dias in (data.get("listas") or {}).items()]
    loaded = []
    for lista, days in grupos:
        if listas is not None and lista not in listas:
            continue
        for day, rows in days.items():
            for row in rows or []:
                loaded.append(ScheduleItem(
                    row.get("id") or str(uuid.uuid4()),
                    row.get("dia") or day,
                    hms_to_seconds(row.get("hora_inicio", "00:00:00")),
                    int(row.get("duracion") or 10),
                    str(row.get("tipo") or "PELICULA").upper(),
                    str(row.get("nombre") or tx("Sin nombre", "Untitled", "Sem nome")),
                    normalize_path(row.get("path", "")),
                    str(row.get("vmix_input") or ""),
                    int(row.get("seek") or 0),
                    subtasks=copy.deepcopy(row.get("subtasks") or []),
                    metadata=copy.deepcopy(row.get("metadata") or {}),
                    transition=clean_transition(row.get("transicion")),
                    transition_ms=clean_transition_ms(row.get("transicion_ms")),
                    lista=lista,
                ))
    return loaded


def queue_sync_file(posicion):
    """Mismo esquema de nombres que usa Playout para la cola más allá de
    'próxima' (posición 1). Posición 2, 3, 4..."""
    return PROGRAMACIONES_DIR / f"topopro_queue_schedule_{posicion}.json"

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    DND_AVAILABLE = True
except Exception:
    DND_AVAILABLE = False
    DND_FILES = None
    TkinterDnD = None

try:
    from openpyxl import Workbook
    OPENPYXL_AVAILABLE = True
except Exception:
    OPENPYXL_AVAILABLE = False


def clean_program_name(name):
    """
    Limpia el nombre para usarlo en títulos de vMix.
    Quita extensión, marcas de división, PARTE N y CONTINÚA.
    """
    value = os.path.splitext(os.path.basename(str(name or "")))[0]

    value = re.sub(
        r"\s*\|\s*\d{2}:\d{2}:\d{2}\s+PARTE\s+\d+\s*$",
        "",
        value,
        flags=re.IGNORECASE
    )
    value = re.sub(
        r"\s+PARTE\s+\d+\s*$",
        "",
        value,
        flags=re.IGNORECASE
    )
    value = re.sub(
        r"\s*\(CONTINÚA\)\s*$",
        "",
        value,
        flags=re.IGNORECASE
    )

    return value.strip()


def normalize_path(path: str) -> str:
    path = str(path or "").strip().strip('"')
    if not path:
        return ""
    if path.startswith("\\\\"):
        return path
    return os.path.normpath(path)


def seconds_to_hms(seconds: int) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def hms_to_seconds(text: str) -> int:
    """
    Convierte HH:MM o HH:MM:SS a segundos.

    Las horas pueden superar 23 porque una programación puede continuar
    después de medianoche, por ejemplo 24:15:00 o 27:30:00.
    """
    parts = (text or "").strip().split(":")
    if len(parts) == 2:
        parts.append("00")
    if len(parts) != 3:
        raise ValueError(tx("Usá HH:MM o HH:MM:SS", "Use HH:MM or HH:MM:SS", "Use HH:MM ou HH:MM:SS"))

    try:
        h, m, s = [int(x) for x in parts]
    except Exception:
        raise ValueError(tx("La hora contiene valores inválidos", "The time contains invalid values",
                            "A hora contém valores inválidos"))

    if h < 0 or not (0 <= m <= 59 and 0 <= s <= 59):
        raise ValueError(tx("Hora fuera de rango", "Time out of range", "Hora fora do intervalo"))

    return h * 3600 + m * 60 + s


def _valid_ffprobe(candidate) -> str:
    if not candidate or not Path(candidate).is_file():
        return ""
    try:
        result = subprocess.run(
            [str(candidate), "-version"], capture_output=True, text=True,
            timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return str(candidate) if result.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def find_ffprobe() -> str:
    """Busca y valida ffprobe, priorizando la copia oficial de bin."""
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    candidates = [
        base / "bin" / "ffprobe.exe",
        base / "bin" / "ffprobe",
        base / "ffprobe.exe",
        base / "ffprobe",
        base / "ffmpeg" / "bin" / "ffprobe.exe",
        base / "ffmpeg" / "bin" / "ffprobe",
    ]
    for candidate in candidates:
        checked = _valid_ffprobe(candidate)
        if checked:
            return checked
    return _valid_ffprobe(shutil.which("ffprobe") or shutil.which("ffprobe.exe"))


def read_media_metadata(path: str) -> dict:
    """Lee duración, resolución, fps, códecs y bitrate mediante ffprobe."""
    ffprobe = find_ffprobe()
    if not ffprobe:
        raise RuntimeError(tx(
            "No se encontró ffprobe. Copiá ffprobe.exe junto a Schedule "
            "o instalá FFmpeg y agregalo al PATH.",
            "ffprobe was not found. Copy ffprobe.exe next to Schedule "
            "or install FFmpeg and add it to the PATH.",
            "ffprobe não foi encontrado. Copie ffprobe.exe junto ao Schedule "
            "ou instale o FFmpeg e adicione-o ao PATH.",
        ))

    command = [
        ffprobe,
        "-v", "error",
        "-show_entries",
        "format=duration,size,bit_rate,format_name:"
        "stream=index,codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,channels,sample_rate",
        "-of", "json",
        path,
    ]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=45,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or tx("Error desconocido", "Unknown error", "Erro desconhecido")).strip()
        raise RuntimeError(detail)

    data = json.loads(result.stdout or "{}")
    format_data = data.get("format") or {}
    streams = data.get("streams") or []
    duration_seconds = max(1, int(round(float(format_data.get("duration") or 0))))
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})

    def parse_rate(value):
        value = str(value or "0/0")
        try:
            numerator, denominator = value.split("/", 1)
            denominator = float(denominator)
            return round(float(numerator) / denominator, 3) if denominator else 0
        except Exception:
            return 0

    fps = parse_rate(video.get("avg_frame_rate") or video.get("r_frame_rate"))
    size_bytes = int(float(format_data.get("size") or 0))
    bitrate = int(float(format_data.get("bit_rate") or 0))

    return {
        "duration": duration_seconds,
        "duration_hms": seconds_to_hms(duration_seconds),
        "format": str(format_data.get("format_name") or ""),
        "size_bytes": size_bytes,
        "size_mb": round(size_bytes / (1024 * 1024), 2) if size_bytes else 0,
        "bitrate": bitrate,
        "bitrate_mbps": round(bitrate / 1_000_000, 3) if bitrate else 0,
        "video_codec": str(video.get("codec_name") or ""),
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "fps": fps,
        "audio_codec": str(audio.get("codec_name") or ""),
        "audio_channels": int(audio.get("channels") or 0),
        "audio_sample_rate": int(audio.get("sample_rate") or 0),
    }


def collect_media_files(path: str) -> list:
    """Devuelve archivos multimedia. Si es carpeta, recorre subcarpetas."""
    normalized = normalize_path(path)
    if os.path.isfile(normalized):
        return [normalized] if Path(normalized).suffix.lower() in MEDIA_EXTENSIONS else []
    if os.path.isdir(normalized):
        files = []
        for root, dirs, names in os.walk(normalized):
            dirs.sort(key=str.lower)
            for name in sorted(names, key=str.lower):
                full = os.path.join(root, name)
                if Path(name).suffix.lower() in MEDIA_EXTENSIONS:
                    files.append(normalize_path(full))
        return files
    return []


# Transición con la que el elemento SALE AL AIRE (compartida con el generador).
from topopro_transitions import (TRANSITION_LABELS, TRANSITIONS, DEFAULT_TRANSITION_MS,  # noqa: E402
                                 clean_transition, clean_transition_ms)

# Listas del Playout (estilo AirClient): la 1 es la grilla principal de siempre;
# la 2, 3 y 4 salen en paralelo, cada una por su propia salida de vMix.
LISTAS = (1, 2, 3, 4)
LISTA_COLORES = {1: "#3498db", 2: "#e67e22", 3: "#2ecc71", 4: "#e84393"}


def lista_label(numero):
    return tx(f"LISTA {numero}", f"LIST {numero}", f"LISTA {numero}")


def lista_from_label(texto):
    digitos = "".join(c for c in str(texto) if c.isdigit())
    return clean_lista(digitos)


def clean_lista(valor):
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return 1
    return numero if numero in LISTAS else 1


@dataclass
class ScheduleItem:
    id: str
    day: str
    start_seconds: int
    duration: int
    item_type: str
    name: str
    path: str = ""
    vmix_input: str = ""
    seek: int = 0
    subtasks: list = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    transition: str = "Cut"
    transition_ms: int = DEFAULT_TRANSITION_MS
    # Lista del Playout donde sale (1 = la grilla principal; 2-4 = listas extra).
    lista: int = 1

    @property
    def start_time(self):
        return seconds_to_hms(self.start_seconds)

    @property
    def end_seconds(self):
        return self.start_seconds + max(1, self.duration)


class ItemDialog(tk.Toplevel):
    def __init__(self, parent, item=None, default_day="Lunes", default_start=0, vmix_inputs=None, default_lista=1):
        super().__init__(parent)
        self.title(tx("Editar elemento", "Edit item", "Editar item") if item else tx("Nuevo elemento", "New item", "Novo item"))
        self.geometry("520x520")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result = None
        self.additional_results = []
        self.item = item
        self.vmix_inputs = list(vmix_inputs or [])
        bg = "#171c27"
        self.configure(bg=bg)
        frame = tk.Frame(self, bg=bg, padx=18, pady=18)
        frame.pack(fill="both", expand=True)

        fields = [tr("scheduled_day"), tr("type"), tr("name"), tr("start_time"), tr("duration"), tr("file_path"), tr("vmix_input"), "Seek", tx("Transición / ms", "Transition / ms", "Transição / ms"),
                  tx("Lista del Playout", "Playout list", "Lista do Playout")]
        for row, label in enumerate(fields):
            tk.Label(frame, text=label, bg=bg, fg="white", anchor="w").grid(row=row, column=0, sticky="w", pady=7)

        self.var_day = tk.StringVar(value=visible_day(item.day if item else default_day))
        self.var_type = tk.StringVar(value=visible_type(item.item_type if item else "PELICULA"))
        self.var_name = tk.StringVar(value=item.name if item else "")
        self.var_start = tk.StringVar(value=item.start_time if item else seconds_to_hms(default_start))
        self.var_duration = tk.StringVar(value=seconds_to_hms(item.duration if item else 1800))
        self.var_path = tk.StringVar(value=item.path if item else "")
        self.var_input = tk.StringVar(value=item.vmix_input if item else "")
        self.var_seek = tk.StringVar(value=str(item.seek if item else 0))
        self.var_transition = tk.StringVar(value=TRANSITION_LABELS[item.transition if item else "Cut"])
        self.var_transition_ms = tk.StringVar(value=str(item.transition_ms if item else DEFAULT_TRANSITION_MS))

        if self.var_input.get().strip() and self.var_input.get().strip() not in self.vmix_inputs:
            self.vmix_inputs.append(self.var_input.get().strip())

        ttk.Combobox(frame, textvariable=self.var_day, values=[visible_day(day) for day in DAYS], state="readonly").grid(row=0, column=1, columnspan=2, sticky="ew")
        ttk.Combobox(frame, textvariable=self.var_type, values=[tr("movie"), tr("break"), tr("live")], state="readonly").grid(row=1, column=1, columnspan=2, sticky="ew")
        tk.Entry(frame, textvariable=self.var_name).grid(row=2, column=1, columnspan=2, sticky="ew")
        tk.Entry(frame, textvariable=self.var_start).grid(row=3, column=1, sticky="ew")
        tk.Entry(frame, textvariable=self.var_duration).grid(row=4, column=1, sticky="ew")
        tk.Entry(frame, textvariable=self.var_path).grid(row=5, column=1, sticky="ew")
        tk.Button(frame, text=tr("browse"), command=self.browse_file).grid(row=5, column=2, padx=(6, 0))
        self.combo_vmix_input = ttk.Combobox(
            frame,
            textvariable=self.var_input,
            values=self.vmix_inputs,
            state="readonly"
        )
        self.combo_vmix_input.grid(
            row=6,
            column=1,
            columnspan=2,
            sticky="ew"
        )
        tk.Entry(frame, textvariable=self.var_seek).grid(row=7, column=1, sticky="ew")
        ttk.Combobox(frame, textvariable=self.var_transition, values=list(TRANSITION_LABELS.values()), state="readonly").grid(row=8, column=1, sticky="ew")
        tk.Entry(frame, textvariable=self.var_transition_ms, width=7).grid(row=8, column=2, padx=(6, 0), sticky="ew")
        self.var_lista = tk.StringVar(value=lista_label(item.lista if item else default_lista))
        ttk.Combobox(frame, textvariable=self.var_lista, values=[lista_label(n) for n in LISTAS],
                     state="readonly").grid(row=9, column=1, columnspan=2, sticky="ew")
        tk.Label(frame, text=tx("PELICULA/TANDA usan Ruta. VIVO usa Input vMix.\nLa transición se usa al entrar este elemento al aire.",
                                "MOVIE/BREAK use Path. LIVE uses vMix input.\nThe transition is used when this item goes on air.",
                                "FILME/INTERVALO usam Caminho. AO VIVO usa Input vMix.\nA transição é usada quando este item entra no ar."), bg=bg, fg="#a8b3c7", justify="left").grid(row=10, column=0, columnspan=3, sticky="w", pady=(12, 5))

        buttons = tk.Frame(frame, bg=bg)
        buttons.grid(row=11, column=0, columnspan=3, pady=(20, 0))
        tk.Button(buttons, text=tr("save"), bg="#2ecc71", fg="#11141a", width=14, command=self.save).pack(side="left", padx=6)
        tk.Button(buttons, text=tr("cancel"), bg="#c0392b", fg="white", width=14, command=self.destroy).pack(side="left", padx=6)
        frame.columnconfigure(1, weight=1)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Return>", lambda _e: self.save())

    def browse_file(self):
        path = filedialog.askopenfilename(parent=self, title=tr("browse_file_title"))
        if path:
            self.var_path.set(normalize_path(path))
            if not self.var_name.get().strip():
                self.var_name.set(Path(path).stem)

    def save(self):
        try:
            start = hms_to_seconds(self.var_start.get())
            duration = hms_to_seconds(self.var_duration.get())
            seek = int(self.var_seek.get() or 0)
            item_type = internal_type(self.var_type.get())
            name = self.var_name.get().strip()
            path = normalize_path(self.var_path.get())
            vmix_input = self.var_input.get().strip()
            transition_ms = int(self.var_transition_ms.get() or 0)
            if not 0 <= transition_ms <= 10000:
                raise ValueError(tx("La duración de la transición debe estar entre 0 y 10000 ms",
                                    "The transition duration must be between 0 and 10000 ms",
                                    "A duração da transição deve estar entre 0 e 10000 ms"))
            if duration <= 0:
                raise ValueError(tx("La duración debe ser mayor que cero", "The duration must be greater than zero",
                                    "A duração deve ser maior que zero"))
            if not name:
                raise ValueError(tx("Ingresá un nombre", "Enter a name", "Digite um nome"))
            if item_type in ("PELICULA", "TANDA") and not path:
                raise ValueError(tx("Seleccioná una ruta de archivo", "Select a file path", "Selecione um caminho de arquivo"))
            if item_type == "VIVO" and not vmix_input:
                raise ValueError(tx(
                    "Elegí un input de vMix.\n"
                    "Si la lista está vacía, cerrá esta ventana y tocá "
                    f"'{tr('refresh_inputs')}' en Schedule.",
                    "Choose a vMix input.\n"
                    "If the list is empty, close this window and press "
                    f"'{tr('refresh_inputs')}' in Schedule.",
                    "Escolha uma entrada do vMix.\n"
                    "Se a lista estiver vazia, feche esta janela e toque em "
                    f"'{tr('refresh_inputs')}' no Schedule.",
                ))
            self.result = ScheduleItem(
                id=self.item.id if self.item else str(uuid.uuid4()), day=internal_day(self.var_day.get()),
                start_seconds=start, duration=duration, item_type=item_type, name=name,
                path=path, vmix_input=vmix_input, seek=max(0, seek),
                subtasks=list(self.item.subtasks) if self.item else [],
                metadata=dict(self.item.metadata) if self.item else {},
                transition=clean_transition(self.var_transition.get()), transition_ms=transition_ms,
                lista=lista_from_label(self.var_lista.get())
            )
            self.destroy()
        except Exception as exc:
            messagebox.showerror(tx("Datos inválidos", "Invalid data", "Dados inválidos"), str(exc), parent=self)


class SubtaskDialog(tk.Toplevel):
    ACTIONS = [
        "MOSTRAR_EN_OVERLAY",
        "GRABAR",
        "AUDIO_ON",
        "AUDIO_OFF",
    ]

    def __init__(self, parent, vmix_inputs=None, vmix_fields=None, vmix_field_values=None, subtask=None, preset_action=None, item_name=""):
        super().__init__(parent)
        self.title(tx("Editar subtarea", "Edit subtask", "Editar subtarefa") if subtask
                   else tx("Agregar subtarea", "Add subtask", "Adicionar subtarefa"))
        ajustar_a_pantalla(self, 680, 700, 600, 420)
        self.transient(parent)
        self.grab_set()
        self.result = None
        self.additional_results = []
        self.subtask = subtask or {}
        self.vmix_inputs = list(vmix_inputs or [])
        self.vmix_fields = dict(vmix_fields or {})
        self.vmix_field_values = dict(vmix_field_values or {})
        self.item_name = item_name

        bg = "#171c27"
        fg = "#ffffff"
        self.configure(bg=bg)

        # Formulario desplazable; Guardar/Cancelar quedan fuera, siempre a la vista.
        canvas, area = area_desplazable(self, bg)
        buttons = tk.Frame(self, bg=bg)
        buttons.pack(side="bottom", pady=(8, 14), before=canvas)
        frame = tk.Frame(area, bg=bg, padx=18, pady=18)
        frame.pack(fill="both", expand=True)

        self.var_action = tk.StringVar(
            value=preset_action or self.subtask.get("accion", "MOSTRAR_EN_OVERLAY")
        )
        self.var_seek = tk.StringVar(value=seconds_to_hms(int(self.subtask.get("seek", 0))))
        self.var_duration = tk.StringVar(
            value=seconds_to_hms(int(self.subtask.get("duracion", 10)))
        )
        self.var_overlay = tk.StringVar(value=str(self.subtask.get("overlay", 2)))
        self.var_input = tk.StringVar(value=str(self.subtask.get("input", "")))
        self.var_function = tk.StringVar(value=str(self.subtask.get("funcion", "")))
        default_selected = str(self.subtask.get("selected_name", ""))
        default_value = str(self.subtask.get("value", ""))

        self.var_selected_name = tk.StringVar(value=default_selected)
        self.var_value = tk.StringVar(value=default_value)

        self.var_selected_name_2 = tk.StringVar(
            value=str(self.subtask.get("selected_name_2", ""))
        )
        self.var_value_2 = tk.StringVar(
            value=str(self.subtask.get("value_2", ""))
        )
        self.var_params = tk.StringVar(
            value=str(self.subtask.get("parametros_texto", ""))
        )
        comportamiento_guardado = str(
            self.subtask.get("comportamiento") or ""
        ).strip().lower()
        if not comportamiento_guardado:
            if self.subtask.get("repetir_en_cada_bloque"):
                comportamiento_guardado = "repetir"
            elif self.subtask.get("persistente"):
                comportamiento_guardado = "post_tanda"
            else:
                comportamiento_guardado = "solo"

        self.var_behavior = tk.StringVar(value=comportamiento_guardado)

        rows = [
            (tx("Acción", "Action", "Ação"), self.var_action),
            (tx("Seek / inicio", "Seek / start", "Seek / início"), self.var_seek),
            (tx("Duración", "Duration", "Duração"), self.var_duration),
            ("Overlay", self.var_overlay),
            (tx("Input vMix", "vMix input", "Input vMix"), self.var_input),
            (tx("Función personalizada", "Custom function", "Função personalizada"), self.var_function),
            (tx("Campo detectado 1", "Detected field 1", "Campo detectado 1"), self.var_selected_name),
            (tx("Texto para campo 1", "Text for field 1", "Texto para o campo 1"), self.var_value),
            (tx("Campo detectado 2", "Detected field 2", "Campo detectado 2"), self.var_selected_name_2),
            (tx("Texto para campo 2", "Text for field 2", "Texto para o campo 2"), self.var_value_2),
            (tx("Parámetros extra", "Extra parameters", "Parâmetros extras"), self.var_params),
        ]

        self.field_rows = {}

        for row, (label, var) in enumerate(rows):
            label_widget = tk.Label(
                frame, text=label, bg=bg, fg=fg, anchor="w"
            )
            label_widget.grid(row=row, column=0, sticky="w", pady=7)

            if row == 0:
                widget = ttk.Combobox(
                    frame, textvariable=var, values=self.ACTIONS,
                    state="readonly", width=42
                )
                widget.bind(
                    "<<ComboboxSelected>>",
                    lambda _e: self.refresh_action_form()
                )
            elif row == 3:
                widget = ttk.Combobox(
                    frame, textvariable=var,
                    values=[str(i) for i in range(1, 9)],
                    state="readonly", width=42
                )
            elif row == 4:
                widget = ttk.Combobox(
                    frame, textvariable=var,
                    values=self.vmix_inputs, width=42
                )
                self.input_combo = widget
                widget.bind("<<ComboboxSelected>>", self.on_input_selected)
            elif row in (6, 8):
                widget = ttk.Combobox(
                    frame, textvariable=var,
                    values=[], width=42
                )
                if row == 6:
                    self.field_combo_1 = widget
                else:
                    self.field_combo_2 = widget
            else:
                widget = tk.Entry(frame, textvariable=var, width=45)

            widget.grid(row=row, column=1, sticky="ew")
            self.field_rows[row] = (label_widget, widget)

        self.behavior_frame = tk.LabelFrame(
            frame,
            text=tx("Comportamiento del Title", "Title behavior", "Comportamento do Title"),
            bg=bg, fg=fg, bd=1, relief="groove", padx=10, pady=6
        )
        self.behavior_frame.grid(
            row=11, column=0, columnspan=2, sticky="ew", pady=(10, 4)
        )

        for text, value in (
            (tx("Solo este bloque", "This block only", "Só este bloco"), "solo"),
            (tx("Mantener después de la TANDA", "Keep after the BREAK", "Manter depois do INTERVALO"), "post_tanda"),
            (tx("Repetir en cada bloque", "Repeat in every block", "Repetir em cada bloco"), "repetir"),
        ):
            tk.Radiobutton(
                self.behavior_frame,
                text=text,
                variable=self.var_behavior,
                value=value,
                bg=bg, fg=fg, selectcolor="#252d3d",
                activebackground=bg, activeforeground=fg,
            ).pack(anchor="w", pady=2)

        tk.Label(
            frame,
            text=tr("extra_params_hint"),
            bg=bg, fg="#a8b3c7", justify="left"
        ).grid(row=12, column=0, columnspan=2, sticky="w", pady=(8, 4))

        self.hint = tk.Label(
            frame, text="", bg="#11141a", fg="#00e676",
            justify="left", anchor="w", padx=10, pady=10
        )
        self.hint.grid(row=13, column=0, columnspan=2, sticky="ew", pady=8)

        tk.Button(
            buttons, text=tr("save"), bg="#2ecc71", fg="#11141a",
            width=16, command=self.save
        ).pack(side="left", padx=6)
        tk.Button(
            buttons, text=tr("cancel"), bg="#c0392b", fg="white",
            width=16, command=self.destroy
        ).pack(side="left", padx=6)

        frame.columnconfigure(1, weight=1)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.refresh_action_form()
        self.on_input_selected()

    def set_field_visible(self, row, visible):
        widgets = self.field_rows.get(row)
        if not widgets:
            return

        label_widget, input_widget = widgets

        if visible:
            label_widget.grid()
            input_widget.grid()
        else:
            label_widget.grid_remove()
            input_widget.grid_remove()

    def refresh_action_form(self):
        """
        Muestra únicamente los datos necesarios para cada acción.
        """
        action = self.var_action.get().strip().upper()

        allowed_actions = {
            "MOSTRAR_EN_OVERLAY",
            "GRABAR",
            "AUDIO_ON",
            "AUDIO_OFF",
        }

        if action not in allowed_actions:
            action = "MOSTRAR_EN_OVERLAY"
            self.var_action.set(action)

        visible_rows = {0}

        if action == "MOSTRAR_EN_OVERLAY":
            # Seek, duración, Overlay, input y textos detectados.
            visible_rows.update({1, 2, 3, 4, 6, 7, 8, 9})
        elif action in ("GRABAR", "AUDIO_ON", "AUDIO_OFF"):
            # Tal como pidió el operador: únicamente duración y seek.
            visible_rows.update({1, 2})
        else:
            visible_rows.update({1, 2})

        for row in self.field_rows:
            self.set_field_visible(row, row in visible_rows)

        if action == "MOSTRAR_EN_OVERLAY":
            self.behavior_frame.grid()
        else:
            self.behavior_frame.grid_remove()

        self.refresh_hint()

    def on_input_selected(self, _event=None):
        input_name = self.var_input.get().strip()
        fields = list(self.vmix_fields.get(input_name, []))
        field_values = dict(self.vmix_field_values.get(input_name, {}))

        # Compatibilidad con archivos guardados que tengan solamente el nombre.
        if not fields and " - " in input_name:
            plain_name = input_name.split(" - ", 1)[1]
            fields = list(self.vmix_fields.get(plain_name, []))
            field_values = dict(
                self.vmix_field_values.get(plain_name, {})
            )

        self.field_combo_1["values"] = fields
        self.field_combo_2["values"] = fields

        if not fields:
            self.var_selected_name.set("")
            self.var_selected_name_2.set("")
            self.var_value.set("")
            self.var_value_2.set("")
            return

        clean_name = clean_program_name(self.item_name)
        lower_map = {field.lower(): field for field in fields}

        headline = lower_map.get("headline.text")
        description = lower_map.get("description.text")
        ticker = lower_map.get("ticker1.text")
        time_field = lower_map.get("time.text")

        if headline:
            self.var_selected_name.set(headline)
            self.var_value.set(clean_name)

            if description:
                self.var_selected_name_2.set(description)
                current_description = field_values.get(description, "").strip()
                self.var_value_2.set(
                    current_description or "Estas Viendo"
                )
            else:
                self.var_selected_name_2.set("")
                self.var_value_2.set("")

        elif ticker:
            self.var_selected_name.set(ticker)
            current_ticker = field_values.get(ticker, "").strip()
            self.var_value.set(current_ticker or clean_name)
            self.var_selected_name_2.set("")
            self.var_value_2.set("")

        elif time_field:
            self.var_selected_name.set(time_field)

            # Para relojes se usa exactamente el formato actual del GT Title.
            # Ejemplo: {0:hh:mm tt}
            current_time_format = field_values.get(time_field, "").strip()
            self.var_value.set(current_time_format or "{0:HH:mm:ss}")

            self.var_selected_name_2.set("")
            self.var_value_2.set("")

        else:
            first_field = fields[0]
            self.var_selected_name.set(first_field)
            self.var_value.set(
                field_values.get(first_field, "").strip()
            )

            if len(fields) > 1:
                second_field = fields[1]
                self.var_selected_name_2.set(second_field)
                self.var_value_2.set(
                    field_values.get(second_field, "").strip()
                )
            else:
                self.var_selected_name_2.set("")
                self.var_value_2.set("")

        self.refresh_hint()

    def refresh_hint(self):
        action = self.var_action.get()
        hints = {
            "MOSTRAR_EN_OVERLAY": tx(
                "Elegí Seek, Duración, Overlay e Input vMix. "
                "Si el input tiene campos de texto, aparecen automáticamente.",
                "Choose Seek, Duration, Overlay and vMix input. "
                "If the input has text fields, they appear automatically.",
                "Escolha Seek, Duração, Overlay e Input vMix. "
                "Se a entrada tiver campos de texto, eles aparecem automaticamente.",
            ),
            "GRABAR": tx(
                "Usa solamente Seek y Duración. "
                "Inicia y detiene la grabación automáticamente.",
                "Uses only Seek and Duration. "
                "Starts and stops recording automatically.",
                "Usa somente Seek e Duração. "
                "Inicia e para a gravação automaticamente.",
            ),
            "AUDIO_ON": tx("Usa solamente Seek y Duración.", "Uses only Seek and Duration.", "Usa somente Seek e Duração."),
            "AUDIO_OFF": tx("Usa solamente Seek y Duración.", "Uses only Seek and Duration.", "Usa somente Seek e Duração."),
        }
        self.hint.config(text=hints.get(action, ""))

    def parse_extra_params(self):
        result = {}
        raw = self.var_params.get().strip()
        if not raw:
            return result
        for line in raw.replace(";", "\n").splitlines():
            line = line.strip()
            if not line:
                continue
            if "=" not in line:
                raise ValueError(tx(f"Parámetro inválido: {line}. Usá Clave=Valor", f"Invalid parameter: {line}. Use Key=Value",
                                    f"Parâmetro inválido: {line}. Use Chave=Valor"))
            key, value = line.split("=", 1)
            key = key.strip()
            if not key:
                raise ValueError(tx("Hay un parámetro sin nombre", "There is a parameter without a name", "Há um parâmetro sem nome"))
            result[key] = value.strip()
        return result

    def save(self):
        try:
            action = self.var_action.get().strip().upper()

            if action not in {
                "MOSTRAR_EN_OVERLAY",
                "GRABAR",
                "AUDIO_ON",
                "AUDIO_OFF",
            }:
                messagebox.showerror(
                    tx("Acción no permitida", "Action not allowed", "Ação não permitida"),
                    tx("Solo están disponibles Overlay ON, Grabar, Audio ON y Audio OFF.",
                       "Only Overlay ON, Record, Audio ON and Audio OFF are available.",
                       "Só estão disponíveis Overlay ON, Gravar, Audio ON e Audio OFF.")
                )
                return
            seek = hms_to_seconds(self.var_seek.get())
            duration = hms_to_seconds(self.var_duration.get())
            overlay = int(self.var_overlay.get() or 0)
            input_name = self.var_input.get().strip()
            function = self.var_function.get().strip()
            selected_name = self.var_selected_name.get().strip()
            value = self.var_value.get()
            selected_name_2 = self.var_selected_name_2.get().strip()
            value_2 = self.var_value_2.get()
            params = self.parse_extra_params()

            falta_input = tx("Elegí o escribí un input de vMix", "Choose or type a vMix input", "Escolha ou digite uma entrada do vMix")
            overlay_fuera = tx("El Overlay debe estar entre 1 y 8", "The Overlay must be between 1 and 8", "O Overlay deve estar entre 1 e 8")
            if action == "MOSTRAR_EN_OVERLAY":
                if not input_name:
                    raise ValueError(falta_input)
                if not 1 <= overlay <= 8:
                    raise ValueError(overlay_fuera)
            elif action == "OCULTAR_OVERLAY":
                if not 1 <= overlay <= 8:
                    raise ValueError(overlay_fuera)
            elif action in ("AUDIO_ON", "AUDIO_OFF", "PLAY", "PAUSE", "STOP"):
                if not input_name:
                    raise ValueError(falta_input)
            elif action == "SET_TEXT":
                if not input_name or not selected_name:
                    raise ValueError(tx("SET_TEXT necesita Input y SelectedName", "SET_TEXT needs Input and SelectedName",
                                        "SET_TEXT precisa de Input e SelectedName"))
            elif action == "COMANDO_PERSONALIZADO":
                if not function:
                    raise ValueError(tx("Ingresá la función personalizada de vMix", "Enter the custom vMix function",
                                        "Digite a função personalizada do vMix"))

            if action in ("GRABAR", "AUDIO_ON", "AUDIO_OFF"):
                overlay = 0
                input_name = ""
                function = ""
                selected_name = ""
                value = ""
                selected_name_2 = ""
                value_2 = ""
                params = {}

            self.result = {
                "id": self.subtask.get("id") or str(uuid.uuid4()),
                "accion": action,
                "seek": seek,
                "duracion": duration,
                "overlay": overlay,
                "input": input_name,
                "funcion": function,
                "selected_name": selected_name,
                "value": value,
                "parametros": params,
                "parametros_texto": self.var_params.get().strip(),
                "comportamiento": self.var_behavior.get(),
                "persistente": self.var_behavior.get() == "post_tanda",
                "repetir_en_cada_bloque": self.var_behavior.get() == "repetir",
                "selected_name_2": selected_name_2,
                "value_2": value_2,
            }

            # Si el input de Overlay tiene campos GT Title detectados,
            # se crean subtareas SET_TEXT que TopoPro Playout ya reconoce.
            if action == "MOSTRAR_EN_OVERLAY" and selected_name:
                self.additional_results.append({
                    "id": str(uuid.uuid4()),
                    "accion": "SET_TEXT",
                    "seek": seek,
                    "duracion": 0,
                    "overlay": overlay,
                    "input": input_name,
                    "funcion": "",
                    "selected_name": selected_name,
                    "value": value,
                    "parametros": {},
                    "parametros_texto": "",
                    "comportamiento": self.var_behavior.get(),
                    "persistente": self.var_behavior.get() == "post_tanda",
                    "repetir_en_cada_bloque": False,
                })

            if action in ("MOSTRAR_EN_OVERLAY", "SET_TEXT") and selected_name_2:
                self.additional_results.append({
                    "id": str(uuid.uuid4()),
                    "accion": "SET_TEXT",
                    "seek": seek,
                    "duracion": duration,
                    "overlay": overlay,
                    "input": input_name,
                    "funcion": "",
                    "selected_name": selected_name_2,
                    "value": value_2 or ("Estas Viendo" if selected_name_2.lower() == "description.text" else ""),
                    "parametros": {},
                    "parametros_texto": "",
                    "comportamiento": self.var_behavior.get(),
                    "persistente": self.var_behavior.get() == "post_tanda",
                    "repetir_en_cada_bloque": False,
                })

            self.destroy()
        except Exception as exc:
            messagebox.showerror(tx("Subtarea inválida", "Invalid subtask", "Subtarefa inválida"), str(exc), parent=self)


def news_ticker_preset(vmix_inputs):
    """Subtarea inicial para el ticker de TopoPro Titles: usa el input y el
    overlay que el operador configuró ahí (o los predeterminados)."""
    try:
        from topopro_ticker import load_config
        config = load_config()
        name, overlay = config["input_name"], config["overlay"]
    except Exception:
        name, overlay = "TopoPro Noticias", 4
    # Schedule lista los inputs como "3 - Nombre"; se elige ese si vMix ya lo tiene.
    match = next(
        (v for v in vmix_inputs if re.sub(r"^\s*\d+\s*-\s*", "", v).strip().lower() == name.lower()),
        name,
    )
    return {"accion": "MOSTRAR_EN_OVERLAY", "input": match, "overlay": overlay, "seek": 0, "duracion": 60}


class SubtaskManager(tk.Toplevel):
    NEWS_TICKER_LABEL = {"es": "Ticker de noticias", "en": "News ticker", "pt": "Ticker de notícias"}

    def __init__(self, parent, item, vmix_inputs, vmix_fields, vmix_field_values, on_change):
        super().__init__(parent)
        self.title(trf("subtasks_title", name=item.name))
        self.geometry("940x430")
        self.transient(parent)
        self.item = item
        self.vmix_inputs = vmix_inputs
        self.vmix_fields = vmix_fields
        self.vmix_field_values = vmix_field_values
        self.on_change = on_change
        self.configure(bg="#171c27")

        self.tree = ttk.Treeview(
            self,
            columns=("accion", "inicio", "duracion", "overlay", "input", "persistente"),
            show="headings"
        )
        for col, label, width in [
            ("accion", tr("col_action"), 190),
            ("inicio", tr("col_relative_start"), 110),
            ("duracion", tr("col_duration"), 100),
            ("overlay", tr("col_overlay"), 70),
            ("input", tr("col_input_function"), 260),
            ("persistente", tr("col_behavior"), 155),
        ]:
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width, anchor="center")
        self.tree.pack(fill="both", expand=True, padx=10, pady=10)
        self.tree.bind("<Double-1>", lambda _e: self.edit_selected())

        buttons = tk.Frame(self, bg="#171c27")
        buttons.pack(fill="x", padx=10, pady=(0, 10))
        tk.Button(
            buttons, text=tr("add"), bg="#27ae60", fg="white",
            command=self.add
        ).pack(side="left", padx=4)
        tk.Button(
            buttons, text="+ " + self.NEWS_TICKER_LABEL.get(CURRENT_LANGUAGE, self.NEWS_TICKER_LABEL["es"]),
            bg="#ff7a1a", fg="#11141a", command=self.add_news_ticker
        ).pack(side="left", padx=4)
        tk.Button(
            buttons, text=tr("edit"), bg="#f39c12", fg="#11141a",
            command=self.edit_selected
        ).pack(side="left", padx=4)
        tk.Button(
            buttons, text=tr("delete"), bg="#c0392b", fg="white",
            command=self.delete_selected
        ).pack(side="left", padx=4)
        tk.Button(
            buttons, text=tr("close"), command=self.destroy
        ).pack(side="right", padx=4)

        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for sub in sorted(self.item.subtasks, key=lambda x: int(x.get("seek", 0))):
            info = sub.get("input") or sub.get("funcion") or ""
            self.tree.insert(
                "", "end", iid=sub["id"],
                values=(
                    sub.get("accion", ""),
                    seconds_to_hms(int(sub.get("seek", 0))),
                    seconds_to_hms(int(sub.get("duracion", 0))),
                    sub.get("overlay", ""),
                    info,
                    (
                        tr("behavior_repeat_block")
                        if sub.get("repetir_en_cada_bloque")
                        else (tr("behavior_post_break") if sub.get("persistente") else tr("behavior_block_only"))
                    ),
                )
            )

    def add(self):
        dialog = SubtaskDialog(self, self.vmix_inputs, self.vmix_fields, self.vmix_field_values, item_name=self.item.name)
        self.wait_window(dialog)
        if dialog.result:
            self.item.subtasks.append(dialog.result)
            self.item.subtasks.extend(dialog.additional_results)
            self.refresh()
            self.on_change()

    def add_news_ticker(self):
        """Atajo: MOSTRAR_EN_OVERLAY ya apuntado al input de TopoPro Titles.
        Playout lo emite como cualquier otro overlay; no hay acción nueva."""
        preset = news_ticker_preset(self.vmix_inputs)
        dialog = SubtaskDialog(self, self.vmix_inputs, self.vmix_fields, self.vmix_field_values, subtask=preset, item_name=self.item.name)
        dialog.title(self.NEWS_TICKER_LABEL.get(CURRENT_LANGUAGE, self.NEWS_TICKER_LABEL["es"]))
        self.wait_window(dialog)
        if dialog.result:
            self.item.subtasks.append(dialog.result)
            self.item.subtasks.extend(dialog.additional_results)
            self.refresh()
            self.on_change()

    def edit_selected(self):
        selected = self.tree.selection()
        if not selected:
            return
        sub = next((x for x in self.item.subtasks if x.get("id") == selected[0]), None)
        if not sub:
            return
        dialog = SubtaskDialog(self, self.vmix_inputs, self.vmix_fields, self.vmix_field_values, subtask=sub, item_name=self.item.name)
        self.wait_window(dialog)
        if dialog.result:
            idx = self.item.subtasks.index(sub)
            self.item.subtasks[idx] = dialog.result
            self.refresh()
            self.on_change()

    def delete_selected(self):
        selected = self.tree.selection()
        if not selected:
            return
        self.item.subtasks = [
            x for x in self.item.subtasks if x.get("id") != selected[0]
        ]
        self.refresh()
        self.on_change()


class ScheduleApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"{APP_TITLE} {APP_VERSION}")

        # Icono de ventana y barra de tareas igual al de TopoPro Playout.
        try:
            logo_path = resource_path("assets/topopro_schedule.png")
            if os.path.exists(logo_path):
                self._window_icon = tk.PhotoImage(file=logo_path)
                self.root.iconphoto(True, self._window_icon)
        except Exception as exc:
            print(f"No se pudo cargar Logo6.png como icono: {exc}")
        self.root.geometry("1280x820")
        self.root.minsize(980, 650)
        self.root.configure(bg="#11141a")
        self.items = []
        self.current_file = None

        # La programación abierta normalmente es la activa.
        # Al pulsar NUEVO pasa a ser la próxima semana.
        self.schedule_mode = "active"
        self.next_activation_date = None

        self.canvas_item_map = {}
        self.drag_state = None
        self.pixels_per_hour = 120
        self.snap_minutes = 5

        # Configuración de vMix. Debe existir antes de construir la interfaz.
        self.vmix_inputs = []
        self.vmix_input_records = []
        self.generated_draft_pending = False
        self.pending_series_progress = []
        self.vmix_fields = {}
        self.vmix_field_values = {}
        self.vmix_url = suite_vmix_url() or "http://127.0.0.1:8088/api/"
        self.suite_vmix_seen = suite_vmix_url()
        self.vmix_loaded_from = ""     # dirección de la que ya se leyeron los inputs
        self.vmix_loaded_at = 0.0
        self.vmix_downloading = False

        self.colors = {"PELICULA": "#2980b9", "TANDA": "#e67e22", "VIVO": "#c0392b"}
        self.build_ui()
        self.refresh_all()
        self.root.after(800, self.follow_suite_vmix)


    def build_ui(self):
        self.root.configure(bg=BG)
        setup_styles(self.root)
        header = tk.Frame(self.root, bg=BG, padx=18, pady=14)
        header.pack(fill="x")
        from topopro_brand import tk_glass, tk_logo
        tk_logo(header, "schedule")
        tk_glass(self.root)   # oscuros sueltos (fuera del tema) → paleta glass
        brand = tk.Frame(header, bg=BG); brand.pack(side="left")
        tk.Label(brand, text="TOPOPRO / SCHEDULE", bg=BG, fg=ACCENT,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(brand, text=tr("programming"), bg=BG, fg=TEXT,
                 font=("Segoe UI Semibold", 20)).pack(anchor="w")
        header_actions = tk.Frame(header, bg=BG); header_actions.pack(side="right")
        ttk.Button(header_actions, text=tr("new"), command=self.new_schedule,
                   style="Quiet.TP.TButton").pack(side="left", padx=4)
        ttk.Button(header_actions, text=tr("open"), command=self.open_schedule,
                   style="Purple.TP.TButton").pack(side="left", padx=4)
        ttk.Button(header_actions, text=tr("save"), command=self.save_schedule,
                   style="Primary.TP.TButton").pack(side="left", padx=4)

        top = tk.Frame(self.root, bg=CARD, padx=18, pady=12,
                       highlightbackground=BORDER, highlightthickness=1)
        top.pack(fill="x", padx=18, pady=(0, 10))
        tk.Label(top, text=tr("scheduled_day").upper(), bg=CARD, fg=MUTED,
                 font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 7))
        self.var_day = tk.StringVar(value=DAYS[0])
        self.var_day_display = tk.StringVar(value=visible_day(DAYS[0]))
        day_combo = dark_option(top, self.var_day_display, [visible_day(day) for day in DAYS], width=14)
        day_combo.pack(side="left", padx=(0, 18))
        self.var_day_display.trace_add("write", lambda *_: self.var_day.set(internal_day(self.var_day_display.get())))
        self.var_day.trace_add("write", lambda *_: self.var_day_display.set(visible_day(self.var_day.get())) if self.var_day_display.get() != visible_day(self.var_day.get()) else None)
        self.var_day.trace_add("write", lambda *_: self.refresh_all())
        # Lista del Playout que se está editando: la grilla muestra sólo esa.
        tk.Label(top, text=tx("LISTA", "LIST", "LISTA"), bg=CARD, fg=MUTED,
                 font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 7))
        self.var_lista = tk.IntVar(value=1)
        self.lista_buttons = {}
        for numero in LISTAS:
            boton = tk.Button(top, text=str(numero), width=3, relief="flat", bd=0, cursor="hand2",
                              font=("Segoe UI", 10, "bold"), command=lambda n=numero: self.select_lista(n))
            boton.pack(side="left", padx=(0, 3), ipady=6)
            self.lista_buttons[numero] = boton
        tk.Frame(top, bg=CARD, width=15).pack(side="left")
        self.paint_lista_buttons()
        tk.Label(top, text="VMIX", bg=CARD, fg=MUTED,
                 font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 7))
        self.var_vmix_url = tk.StringVar(value=self.vmix_url)
        dark_entry(top, self.var_vmix_url, width=28).pack(side="left", padx=(0, 7), ipady=9)
        ttk.Button(top, text=tr("refresh_inputs"), command=self.fetch_vmix_inputs,
                   style="TP.TButton").pack(side="left")
        ttk.Button(top, text=tr("generate_schedule"), command=self.open_generator,
                   style="Primary.TP.TButton").pack(side="right")

        body = tk.PanedWindow(self.root, orient="horizontal", sashwidth=6, bg=BG,
                              bd=0, relief="flat", sashrelief="flat")
        body.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        left = tk.Frame(body, bg=CARD, width=330, highlightbackground=BORDER, highlightthickness=1)
        body.add(left, minsize=290)
        tk.Label(left, text=tr("library_events"), bg=CARD, fg=TEXT,
                 font=("Segoe UI", 11, "bold")).pack(fill="x", padx=14, pady=(16, 10))
        ttk.Button(left, text=tr("add_file"), command=lambda: self.add_files("PELICULA"),
                   style="Blue.TP.TButton").pack(fill="x", padx=12, pady=3)
        ttk.Button(left, text=tr("add_break"), command=lambda: self.add_files("TANDA"),
                   style="Warning.TP.TButton").pack(fill="x", padx=12, pady=3)
        ttk.Button(left, text=tr("add_live"), command=self.add_live,
                   style="Danger.TP.TButton").pack(fill="x", padx=12, pady=3)
        ttk.Button(left, text=tr("new_manual"), command=self.add_manual,
                   style="Purple.TP.TButton").pack(fill="x", padx=12, pady=3)
        ttk.Button(left, text=tr("move_overflow"), command=self.move_overflow_to_next_day,
                   style="Warning.TP.TButton").pack(fill="x", padx=12, pady=(7, 3))

        # Acciones críticas siempre visibles en la parte inferior, incluso en
        # pantallas con poca altura.
        quick_types = tk.Frame(left, bg=CARD)
        quick_types.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        tk.Button(
            quick_types, text=tr("break"), bg=WARNING, fg="#ffffff",
            activebackground="#35526e", relief="flat", font=("Segoe UI", 11, "bold"),
            command=lambda: self.change_selected_type("TANDA")
        ).pack(fill="x", pady=(0, 5), ipady=7)
        tk.Button(
            quick_types, text=tr("movie"), bg="#2980b9", fg="white",
            activebackground="#3498db", relief="flat", font=("Segoe UI", 11, "bold"),
            command=lambda: self.change_selected_type("PELICULA")
        ).pack(fill="x", ipady=7)

        self.library = ttk.Treeview(left, columns=("tipo", "inicio", "duracion", "subtareas", "estado"),
                                    show="headings", height=19, selectmode="extended", style="TP.Treeview")
        for col, title, width in [("tipo", tr("type"), 72), ("inicio", tr("start"), 70), ("duracion", tr("duration"), 72), ("estado", tr("path"), 70)]:
            self.library.heading(col, text=title)
            self.library.column(col, width=width, anchor="center")
        self.library.pack(fill="both", expand=True, padx=12, pady=10)
        self.library.bind("<Double-1>", self.edit_selected)
        self.library.bind("<Delete>", lambda _e: self.delete_selected())
        self.library.bind("<Button-3>", self.library_right_click)
        ttk.Button(left, text=tr("edit_selected"), command=self.edit_selected,
                   style="Warning.TP.TButton").pack(fill="x", padx=12, pady=3)
        tk.Label(
            left,
            text=tr("change_type"),
            bg=CARD,
            fg=MUTED,
            anchor="w"
        ).pack(fill="x", padx=8, pady=(8, 2))

        type_buttons = tk.Frame(left, bg=CARD)
        type_buttons.pack(fill="x", padx=12, pady=2)

        ttk.Button(type_buttons, text=tr("movie"), style="Blue.TP.TButton",
                   command=lambda: self.change_selected_type("PELICULA")).pack(side="left", fill="x", expand=True, padx=(0, 2))

        ttk.Button(type_buttons, text=tr("break"), style="Warning.TP.TButton",
                   command=lambda: self.change_selected_type("TANDA")).pack(side="left", fill="x", expand=True, padx=2)

        ttk.Button(left, text=tr("delete_selected"), command=self.delete_selected,
                   style="Danger.TP.TButton").pack(fill="x", padx=12, pady=(3, 8))
        tk.Label(left, text=(tx("Arrastrá videos desde el Explorador.", "Drag videos from Explorer.", "Arraste vídeos do Explorer.")
                             if DND_AVAILABLE else
                             tx("Arrastre externo opcional:\npip install tkinterdnd2", "Optional external drag and drop:\npip install tkinterdnd2",
                                "Arrastar externo opcional:\npip install tkinterdnd2")),
                 bg=CARD, fg=MUTED, justify="left").pack(fill="x", padx=14, pady=8)

        right = tk.Frame(body, bg=FIELD, highlightbackground=BORDER, highlightthickness=1)
        body.add(right, minsize=650)
        self.canvas = tk.Canvas(right, bg=BG, highlightthickness=0)
        ybar = ttk.Scrollbar(right, orient="vertical", command=self.canvas.yview)
        xbar = ttk.Scrollbar(right, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        ybar.grid(row=0, column=1, sticky="ns")
        xbar.grid(row=1, column=0, sticky="ew")
        right.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)
        self.canvas.bind("<Double-1>", self.canvas_double_click)
        self.canvas.bind("<ButtonPress-1>", self.canvas_press)
        self.canvas.bind("<B1-Motion>", self.canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self.canvas_release)
        self.canvas.bind("<Button-3>", self.canvas_right_click)
        if DND_AVAILABLE:
            self.canvas.drop_target_register(DND_FILES)
            self.canvas.dnd_bind("<<Drop>>", self.external_drop)

        status = tk.Frame(self.root, bg=CARD, pady=7)
        status.pack(fill="x")
        self.lbl_status = tk.Label(status, text=tr("status_ready"), bg=CARD, fg=MUTED, anchor="w")
        self.lbl_status.pack(fill="x", padx=18)


    def change_zoom(self, _event=None):
        self.draw_timeline()

    def change_snap(self, _event=None):
        self.snap_minutes = 5

    def set_status(self, text):
        self.lbl_status.config(text=text)

    def current_lista(self):
        return clean_lista(self.var_lista.get()) if hasattr(self, "var_lista") else 1

    def in_lane(self, item, day, lista=None):
        """Mismo día y misma lista del Playout: cada lista es una grilla aparte
        (pueden superponerse horarios entre listas distintas)."""
        return item.day == day and item.lista == (self.current_lista() if lista is None else lista)

    def select_lista(self, numero):
        self.var_lista.set(clean_lista(numero))
        self.paint_lista_buttons()
        self.refresh_all()
        self.set_status(tx(f"Editando {lista_label(numero)} del Playout", f"Editing Playout {lista_label(numero)}",
                           f"Editando {lista_label(numero)} do Playout"))

    def paint_lista_buttons(self):
        actual = self.current_lista()
        for numero, boton in self.lista_buttons.items():
            color = LISTA_COLORES[numero]
            boton.config(bg=color if numero == actual else FIELD, fg="white" if numero == actual else color,
                         activebackground=color, activeforeground="white")

    def get_day_items(self):
        return sorted([x for x in self.items if self.in_lane(x, self.var_day.get())], key=lambda x: (x.start_seconds, x.id))

    def refresh_all(self):
        self.refresh_library()
        self.draw_timeline()

    def refresh_library(self):
        for row in self.library.get_children():
            self.library.delete(row)
        for item in self.get_day_items():
            state = item.vmix_input if item.item_type == "VIVO" else ("OK" if os.path.exists(item.path) else "FALTA")
            self.library.insert("", "end", iid=item.id, values=(visible_type(item.item_type), item.start_time, seconds_to_hms(item.duration), len(item.subtasks), state))

    def next_day_name(self, day):
        try:
            index = DAYS.index(day)
        except ValueError:
            return DAYS[0]
        return DAYS[(index + 1) % len(DAYS)]

    def move_overflow_to_next_day(self):
        """
        Corta la programación en 24:00:00.

        - La parte del archivo que entra en el día actual queda hasta 24:00:00.
        - Lo que falta continúa al día siguiente desde 00:00:00.
        - Para PELÍCULA/TANDA se aumenta SEEK para continuar desde el punto exacto.
        - Para VIVO se mantiene el mismo input de vMix.
        """
        current_day = self.var_day.get()
        next_day = self.next_day_name(current_day)
        day_limit = 24 * 3600

        current_items = sorted(
            [item for item in self.items if self.in_lane(item, current_day)],
            key=lambda item: item.start_seconds
        )

        if not current_items:
            messagebox.showinfo(
                tx("Cambio de día", "Day change", "Mudança de dia"),
                tx(f"No hay programación cargada para {visible_day(current_day)}.",
                   f"There is no schedule loaded for {visible_day(current_day)}.",
                   f"Não há programação carregada para {visible_day(current_day)}.")
            )
            return

        overflow_items = []
        changed = False

        for item in current_items:
            actual_end = item.start_seconds + max(1, int(item.duration))

            # Elemento completamente posterior a las 24 horas.
            if item.start_seconds >= day_limit:
                item.day = next_day
                item.start_seconds -= day_limit
                overflow_items.append(item)
                changed = True
                continue

            # Elemento que cruza medianoche.
            if actual_end > day_limit:
                duration_today = day_limit - item.start_seconds
                remaining = actual_end - day_limit

                continuation_name = item.name
                if not continuation_name.endswith(" (CONTINÚA)"):
                    continuation_name += " (CONTINÚA)"

                continuation_seek = int(item.seek or 0)
                if item.item_type in ("PELICULA", "TANDA"):
                    continuation_seek += duration_today

                continuation_metadata = copy.deepcopy(item.metadata)
                continuation_metadata["continuation_of"] = item.id
                continuation_metadata["continued_from_day"] = current_day

                continuation = ScheduleItem(
                    id=str(uuid.uuid4()),
                    day=next_day,
                    start_seconds=0,
                    duration=remaining,
                    item_type=item.item_type,
                    name=continuation_name,
                    path=item.path,
                    vmix_input=item.vmix_input,
                    seek=continuation_seek,
                    subtasks=[],
                    metadata=continuation_metadata,
                    lista=item.lista
                )

                item.duration = max(1, duration_today)

                # La continuación es un elemento nuevo: debe agregarse
                # a la programación general para que aparezca al cambiar
                # al día siguiente.
                self.items.append(continuation)
                overflow_items.append(continuation)
                changed = True

        if not changed:
            messagebox.showinfo(
                tx("Cambio de día", "Day change", "Mudança de dia"),
                tx("La programación no supera las 24:00:00.", "The schedule does not go past 24:00:00.",
                   "A programação não passa das 24:00:00.")
            )
            return

        # Elementos que ya existían en el día siguiente.
        existing_next = sorted(
            [
                item for item in self.items
                if self.in_lane(item, next_day) and item not in overflow_items
            ],
            key=lambda item: item.start_seconds
        )

        # Ordenar lo trasladado conservando su orden original.
        overflow_items.sort(key=lambda item: item.start_seconds)

        cursor = 0
        for item in overflow_items:
            item.day = next_day
            item.start_seconds = cursor
            cursor += max(1, int(item.duration))

        # Los elementos existentes mantienen su horario cuando no chocan.
        # Si chocan con la continuación, se desplazan automáticamente.
        for item in existing_next:
            if item.start_seconds < cursor:
                item.start_seconds = cursor
            cursor = item.start_seconds + max(1, int(item.duration))

        # Mostrar automáticamente el día siguiente para confirmar
        # visualmente que la continuación quedó cargada.
        self.var_day.set(next_day)
        self.refresh_all()

        hoy, manana = visible_day(current_day), visible_day(next_day)
        messagebox.showinfo(
            tx("Cambio de día realizado", "Day change done", "Mudança de dia concluída"),
            tx(f"El exceso de {hoy} pasó a {manana}.\n\n"
               "El corte se hizo en 23:59:59 / 24:00:00.\n"
               "La continuación comienza a las 00:00:00.\n\n"
               f"Ahora estás viendo {manana}.",
               f"The overflow from {hoy} moved to {manana}.\n\n"
               "The cut was made at 23:59:59 / 24:00:00.\n"
               "The continuation starts at 00:00:00.\n\n"
               f"You are now viewing {manana}.",
               f"O excesso de {hoy} passou para {manana}.\n\n"
               "O corte foi feito em 23:59:59 / 24:00:00.\n"
               "A continuação começa às 00:00:00.\n\n"
               f"Agora você está vendo {manana}.")
        )

        self.set_status(tx(f"Exceso de {hoy} trasladado a {manana} desde 00:00:00.",
                           f"Overflow from {hoy} moved to {manana} from 00:00:00.",
                           f"Excesso de {hoy} transferido para {manana} a partir de 00:00:00."))

    def draw_timeline(self):
        self.canvas.delete("all")
        self.canvas_item_map.clear()

        width = max(900, self.canvas.winfo_width() - 30)
        left_margin = 24
        right_margin = 24
        top_summary = 102
        block_height = 34
        block_gap = 6
        day_limit = 24 * 3600

        day_items = self.get_day_items()
        item_count = len(day_items)
        total_seconds = sum(max(0, int(item.duration)) for item in day_items)
        remaining_seconds = max(0, day_limit - total_seconds)

        if day_items:
            first_start = min(item.start_seconds for item in day_items)
            end_of_program = max(item.end_seconds for item in day_items)
        else:
            first_start = 0
            end_of_program = 0

        exceeded_seconds = max(0, end_of_program - day_limit)

        # Resumen superior. A la derecha, qué lista del Playout se está viendo.
        lista = self.current_lista()
        self.canvas.create_text(
            width - right_margin,
            18,
            text=f"● {lista_label(lista)}",
            fill=LISTA_COLORES[lista],
            anchor="ne",
            font=("Segoe UI", 14, "bold")
        )
        self.canvas.create_text(
            left_margin,
            18,
            text=f"ITEMS: {item_count}",
            fill="#00e5a8",
            anchor="nw",
            font=("Segoe UI", 13, "bold")
        )

        self.canvas.create_text(
            left_margin + 190,
            18,
            text=f"TOTAL: {seconds_to_hms(total_seconds)}",
            fill="#f39c12",
            anchor="nw",
            font=("Segoe UI", 13, "bold")
        )

        if exceeded_seconds > 0:
            self.canvas.create_text(
                left_margin + 450,
                18,
                text=tx("EXCEDIDO", "EXCEEDED", "EXCEDIDO") + f": {seconds_to_hms(exceeded_seconds)}",
                fill="#ff4d4d",
                anchor="nw",
                font=("Segoe UI", 13, "bold")
            )

            self.canvas.create_text(
                left_margin,
                48,
                text=tx("⚠ SE EXCEDIÓ EL HORARIO DEL DÍA (24:00:00)", "⚠ THE DAY'S SCHEDULE WAS EXCEEDED (24:00:00)",
                        "⚠ O HORÁRIO DO DIA FOI EXCEDIDO (24:00:00)"),
                fill="#ff4d4d",
                anchor="nw",
                font=("Segoe UI", 12, "bold")
            )

        if day_items:
            info_y = 72 if exceeded_seconds > 0 else 48
            self.canvas.create_text(
                left_margin,
                info_y,
                text=(
                    tx("INICIO", "START", "INÍCIO") + f": {seconds_to_hms(first_start)}   "
                    + tx("FIN ESTIMADO", "ESTIMATED END", "FIM ESTIMADO") + f": {seconds_to_hms(end_of_program)}"
                ),
                fill="#9fb0c5",
                anchor="nw",
                font=("Segoe UI", 10, "bold")
            )

        # Separador.
        self.canvas.create_line(
            left_margin,
            top_summary - 8,
            width - right_margin,
            top_summary - 8,
            fill="#3a4352",
            width=2
        )

        y = top_summary

        # Los elementos se muestran siempre uno debajo del otro.
        # Cuando un elemento comienza o termina después de 24:00:00,
        # se dibuja en rojo para identificar el exceso.
        for index, item in enumerate(day_items, start=1):
            y1 = y
            y2 = y1 + block_height

            is_over_limit = item.start_seconds >= day_limit or item.end_seconds > day_limit

            if is_over_limit:
                fill_color = "#b71c1c"
                outline_color = "#ff6b6b"
                text_color = "#ffffff"
            else:
                fill_color = self.colors.get(item.item_type, "#7f8c8d")
                outline_color = "white"
                text_color = "white"

            rect = self.canvas.create_rectangle(
                left_margin,
                y1,
                width - right_margin,
                y2,
                fill=fill_color,
                outline=outline_color,
                width=2 if is_over_limit else 1,
                tags=("schedule_item", item.id)
            )

            warning_text = "  " + tx("⚠ FUERA DEL DÍA", "⚠ OUTSIDE THE DAY", "⚠ FORA DO DIA") if is_over_limit else ""

            label_text = (
                f"{index:03d}   "
                f"{item.start_time}   "
                f"{visible_type(item.item_type)} | {item.name}"
                f"{warning_text}"
            )

            text_id = self.canvas.create_text(
                left_margin + 12,
                y1 + 8,
                text=label_text,
                fill=text_color,
                anchor="nw",
                font=("Segoe UI", 9, "bold"),
                tags=("schedule_item", item.id)
            )

            self.canvas_item_map[rect] = item.id
            self.canvas_item_map[text_id] = item.id

            y = y2 + block_gap

        total_height = max(self.canvas.winfo_height(), y + 40)

        self.canvas.configure(
            scrollregion=(0, 0, width, total_height)
        )

    def y_to_seconds(self, y):
        raw = max(0, min(86399, int((self.canvas.canvasy(y) - 20) / self.pixels_per_hour * 3600)))
        snap = self.snap_minutes * 60
        return max(0, min(86400 - snap, round(raw / snap) * snap))

    def find_item(self, item_id):
        return next((x for x in self.items if x.id == item_id), None)

    def item_id_at_event(self, event):
        found = self.canvas.find_withtag("current")
        return self.canvas_item_map.get(found[0]) if found else None

    def canvas_double_click(self, event):
        item_id = self.item_id_at_event(event)
        self.open_item_dialog(self.find_item(item_id)) if item_id else self.open_item_dialog(default_start=self.y_to_seconds(event.y))

    def resequence_day_items(self, ordered_items, first_start=None):
        """
        Recalcula automáticamente todos los horarios del día según el orden
        de los bloques, manteniendo la hora inicial del primer elemento.
        """
        if not ordered_items:
            return

        if first_start is None:
            first_start = ordered_items[0].start_seconds

        cursor = max(0, int(first_start))

        for item in ordered_items:
            item.start_seconds = cursor
            cursor += max(0, int(item.duration))

    def draw_drag_effect(self, pointer_y):
        """
        Dibuja un bloque flotante y una línea de inserción mientras se arrastra.
        Es solamente un efecto visual; el orden y los horarios se recalculan
        con la lógica existente.
        """
        if not self.drag_state:
            return

        item = self.find_item(self.drag_state["item_id"])
        if not item:
            return

        width = max(900, self.canvas.winfo_width() - 30)
        left_margin = 24
        right_margin = 24
        top_summary = 78
        row_height = 40
        block_height = 34

        target_index = self.drag_state["target_index"]
        insertion_y = top_summary + target_index * row_height

        # Línea amarilla que indica dónde quedará insertado.
        self.canvas.create_line(
            left_margin,
            insertion_y,
            width - right_margin,
            insertion_y,
            fill="#ffd54f",
            width=4,
            tags=("drag_effect",)
        )

        # Bloque flotante que sigue el puntero.
        ghost_y1 = max(top_summary, pointer_y - block_height / 2)
        ghost_y2 = ghost_y1 + block_height

        self.canvas.create_rectangle(
            left_margin + 12,
            ghost_y1,
            width - right_margin - 12,
            ghost_y2,
            fill=self.colors.get(item.item_type, "#7f8c8d"),
            outline="#ffd54f",
            width=3,
            dash=(6, 3),
            stipple="gray50",
            tags=("drag_effect",)
        )

        self.canvas.create_text(
            left_margin + 24,
            ghost_y1 + 8,
            text=f"MOVIENDO: {item.item_type} | {item.name}",
            fill="white",
            anchor="nw",
            font=("Segoe UI", 9, "bold"),
            tags=("drag_effect",)
        )

        self.canvas.tag_raise("drag_effect")

    def canvas_press(self, event):
        item_id = self.item_id_at_event(event)
        if not item_id:
            self.drag_state = None
            return

        day_items = self.get_day_items()
        original_ids = [item.id for item in day_items]

        try:
            original_index = original_ids.index(item_id)
        except ValueError:
            self.drag_state = None
            return

        canvas_y = self.canvas.canvasy(event.y)

        self.drag_state = {
            "item_id": item_id,
            "original_index": original_index,
            "target_index": original_index,
            # Orden y horarios originales se conservan durante todo el arrastre.
            "original_ids": list(original_ids),
            "current_ids": list(original_ids),
            "original_starts": {
                item.id: int(item.start_seconds)
                for item in day_items
            },
            "first_start": day_items[0].start_seconds if day_items else 0,
            "pointer_y": canvas_y,
        }

        self.canvas.configure(cursor="fleur")
        self.draw_drag_effect(canvas_y)

    def canvas_drag(self, event):
        """
        Durante el movimiento solamente actualiza la posición visual.
        El orden y los horarios se aplican al soltar el botón del mouse.
        Esto evita que refresh_all reconstruya el Canvas en pleno arrastre
        y corte el evento de movimiento.
        """
        if not self.drag_state:
            return

        day_items = self.get_day_items()
        if not day_items:
            return

        canvas_y = self.canvas.canvasy(event.y)
        self.drag_state["pointer_y"] = canvas_y

        # Debe coincidir con draw_timeline().
        top_summary = 102
        row_height = 40

        target_index = int((canvas_y - top_summary) // row_height)
        target_index = max(0, min(len(day_items) - 1, target_index))
        self.drag_state["target_index"] = target_index

        self.canvas.delete("drag_effect")
        self.draw_drag_effect(canvas_y)

    def canvas_release(self, _event):
        if not self.drag_state:
            return

        state = self.drag_state
        moved_item = self.find_item(state["item_id"])
        old_index = state["original_index"]
        new_index = state["target_index"]

        self.canvas.delete("drag_effect")
        self.canvas.configure(cursor="")
        self.drag_state = None

        if not moved_item or old_index == new_index:
            self.refresh_all()
            return

        dragged_id = state["item_id"]
        ordered_ids = [
            item_id
            for item_id in state["original_ids"]
            if item_id != dragged_id
        ]
        ordered_ids.insert(new_index, dragged_id)

        ordered_items = [
            self.find_item(item_id)
            for item_id in ordered_ids
        ]
        ordered_items = [
            item for item in ordered_items
            if item is not None
        ]

        original_starts = state["original_starts"]

        # Los elementos que quedan arriba conservan exactamente su horario.
        for index, item in enumerate(ordered_items):
            if index < new_index:
                item.start_seconds = original_starts.get(
                    item.id,
                    item.start_seconds
                )

        # El elemento movido comienza justo después del que queda arriba.
        if new_index > 0:
            previous_item = ordered_items[new_index - 1]
            cursor = previous_item.start_seconds + max(
                1,
                int(previous_item.duration)
            )
        else:
            cursor = int(state["first_start"])

        # El movido y todo lo que queda debajo se recalculan en cadena.
        for item in ordered_items[new_index:]:
            item.start_seconds = cursor
            cursor += max(1, int(item.duration))

        self.refresh_all()
        self.set_status(tx(
            f"{moved_item.name} fue movido de la posición "
            f"{old_index + 1} a la {new_index + 1}. "
            "Los elementos superiores conservaron su horario.",
            f"{moved_item.name} was moved from position "
            f"{old_index + 1} to {new_index + 1}. "
            "The items above kept their times.",
            f"{moved_item.name} foi movido da posição "
            f"{old_index + 1} para a {new_index + 1}. "
            "Os itens acima mantiveram seu horário.",
        ))

    def find_topopro_studio(self) -> Path | None:
        """
        Busca TopoPro Studio junto a Schedule.
        Funciona tanto compilado como ejecutando los scripts Python.
        """
        base = app_base_dir()

        executable_names = [
            "TopoPro Studio.exe",
            "TopoPro_Studio.exe",
            "TopoProStudio.exe",
            "TopoPro - Studio.exe",
        ]
        for name in executable_names:
            candidate = base / name
            if candidate.exists():
                return candidate

        script_names = [
            "TopoProStudio_V0_11_ABRIR_ARCHIVO_ARGUMENTO.py",
            "TopoProStudio.py",
            "TopoPro_Studio.py",
        ]
        for name in script_names:
            candidate = base / name
            if candidate.exists():
                return candidate

        return None

    def open_item_in_studio(self, item):
        if item is None:
            return

        titulo = tx("Abrir en Studio", "Open in Studio", "Abrir no Studio")
        if item.item_type == "VIVO":
            messagebox.showwarning(
                titulo,
                tx("Los elementos VIVO no tienen un archivo de video.", "LIVE items have no video file.",
                   "Os itens AO VIVO não têm arquivo de vídeo.")
            )
            return

        media_path = Path(str(item.path or "")).expanduser()
        if not media_path.exists() or not media_path.is_file():
            messagebox.showerror(
                titulo,
                tx("No se encontró el archivo:", "File not found:", "Arquivo não encontrado:") + f"\n\n{media_path}"
            )
            return

        studio_path = self.find_topopro_studio()
        if studio_path is None:
            messagebox.showerror(
                tx("TopoPro Studio no encontrado", "TopoPro Studio not found", "TopoPro Studio não encontrado"),
                tx("Copiá 'TopoPro Studio.exe' en la misma carpeta que TopoPro Schedule.exe.",
                   "Copy 'TopoPro Studio.exe' into the same folder as TopoPro Schedule.exe.",
                   "Copie 'TopoPro Studio.exe' na mesma pasta que TopoPro Schedule.exe.")
            )
            return

        try:
            if studio_path.suffix.lower() == ".py":
                subprocess.Popen(
                    [sys.executable, str(studio_path), str(media_path)],
                    cwd=str(app_base_dir())
                )
            else:
                subprocess.Popen(
                    [str(studio_path), str(media_path)],
                    cwd=str(app_base_dir())
                )

            self.set_status(
                tx("Abierto en TopoPro Studio", "Opened in TopoPro Studio", "Aberto no TopoPro Studio") + f": {media_path.name}"
            )

        except Exception as exc:
            messagebox.showerror(
                titulo,
                tx("No se pudo abrir TopoPro Studio:", "Could not open TopoPro Studio:",
                   "Não foi possível abrir o TopoPro Studio:") + f"\n\n{exc}"
            )

    def canvas_right_click(self, event):
        item_id = self.item_id_at_event(event)
        if not item_id:
            return
        item = self.find_item(item_id)
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(
            label=tx("Editar elemento", "Edit item", "Editar item"),
            command=lambda: self.open_item_dialog(item)
        )

        if item.item_type != "VIVO" and str(item.path or "").strip():
            menu.add_command(
                label=tx("Abrir en TopoPro Studio", "Open in TopoPro Studio", "Abrir no TopoPro Studio"),
                command=lambda: self.open_item_in_studio(item)
            )

        submenu = tk.Menu(menu, tearoff=0)
        presets = [
            ("Overlay ON", "MOSTRAR_EN_OVERLAY"),
            (tx("Grabar", "Record", "Gravar"), "GRABAR"),
            ("Audio ON", "AUDIO_ON"),
            ("Audio OFF", "AUDIO_OFF"),
        ]
        for label, action in presets:
            submenu.add_command(
                label=label,
                command=lambda a=action: self.add_subtask(item, a)
            )

        menu.add_cascade(label=tx("Agregar subtarea", "Add subtask", "Adicionar subtarefa"), menu=submenu)
        menu.add_command(
            label=tx("Ver / editar subtareas", "View / edit subtasks", "Ver / editar subtarefas") + f" ({len(item.subtasks)})",
            command=lambda: self.manage_subtasks(item)
        )
        menu.add_separator()

        divide_menu = tk.Menu(menu, tearoff=0)
        for part_count in range(2, 11):
            divide_menu.add_command(
                label=tx(f"Dividir en {part_count} partes", f"Split into {part_count} parts", f"Dividir em {part_count} partes"),
                command=lambda count=part_count: self.divide_item(item, count)
            )

        divide_menu.add_separator()
        divide_menu.add_command(
            label=tx("Manual por duración de bloque...", "Manual by block duration...", "Manual por duração de bloco..."),
            command=lambda: self.divide_item_manual(item)
        )

        menu.add_cascade(label=tx("Dividir", "Split", "Dividir"), menu=divide_menu)
        menu.add_command(label=tx("Duplicar", "Duplicate", "Duplicar"), command=lambda: self.duplicate_item(item))
        menu.add_command(label=tx("Eliminar", "Delete", "Excluir"), command=lambda: self.delete_item(item_id))
        menu.tk_popup(event.x_root, event.y_root)

    def follow_suite_vmix(self):
        """Sigue la dirección de vMix cargada en Playout y trae los inputs solo:
        al abrir, cuando vMix empieza a responder y cada tanto por si se agregó alguno."""
        try:
            url = suite_vmix_url()
            if url and url != self.suite_vmix_seen:
                self.suite_vmix_seen = url
                self.var_vmix_url.set(url)
            target = self.var_vmix_url.get().strip()
            stale = target != self.vmix_loaded_from or datetime.now().timestamp() - self.vmix_loaded_at > 20
            if target and stale and not self.vmix_downloading:
                self.vmix_downloading = True
                threading.Thread(target=self._download_vmix_state, args=(target,), daemon=True).start()
        finally:
            self.root.after(4000, self.follow_suite_vmix)

    def _download_vmix_state(self, url):
        # Fuera de la interfaz: con vMix apagado esto tarda y no tiene que trabar la ventana.
        try:
            with urllib.request.urlopen(url, timeout=3) as response:
                content = response.read()
        except Exception:
            content = None
        self.root.after(0, self._vmix_state_downloaded, url, content)

    def _vmix_state_downloaded(self, url, content):
        self.vmix_downloading = False
        if content is not None:
            self.fetch_vmix_inputs(silent=True, content=content, url=url)

    def fetch_vmix_inputs(self, silent=False, content=None, url=None):
        url = url or self.var_vmix_url.get().strip()
        if not url:
            if not silent:
                messagebox.showerror("vMix", tx("Ingresá la URL de la API de vMix", "Enter the vMix API URL", "Digite a URL da API do vMix"))
            return
        try:
            if content is None:
                with urllib.request.urlopen(url, timeout=4) as response:
                    content = response.read()
            root_xml = ET.fromstring(content)
            names = []
            records = []
            fields_map = {}
            values_map = {}

            for input_node in root_xml.findall(".//inputs/input"):
                title = (
                    input_node.get("title")
                    or input_node.get("shortTitle")
                    or input_node.get("key")
                    or (input_node.text or "").strip()
                )
                number = input_node.get("number")

                if not title:
                    continue

                # En el desplegable se muestra una sola opción por input.
                display = f"{number} - {title}" if number else title
                names.append(display)
                records.append(dict(number=number or "", title=title, key=input_node.get("key", ""), type=input_node.get("type", "")))

                detected_fields = []
                detected_values = {}

                # vMix expone los campos de títulos como:
                # <text name="Time.Text">{0:hh:mm tt}</text>
                for text_node in input_node.findall(".//text"):
                    field_name = (
                        text_node.get("name")
                        or text_node.get("title")
                        or text_node.get("key")
                    )

                    if not field_name:
                        continue

                    detected_fields.append(field_name)
                    detected_values[field_name] = (
                        text_node.text or ""
                    ).strip()

                # Respaldo para otras variantes del XML.
                for node in input_node.iter():
                    candidate = node.get("name")
                    if (
                        candidate
                        and candidate.lower().endswith(".text")
                        and candidate not in detected_fields
                    ):
                        detected_fields.append(candidate)
                        detected_values[candidate] = (
                            node.text or ""
                        ).strip()

                detected_fields = list(dict.fromkeys(detected_fields))
                # Las plantillas de títulos listan estos campos al elegir el input.
                records[-1]["fields"] = detected_fields

                # Display para el combo y título simple como alias interno.
                fields_map[display] = detected_fields
                fields_map[title] = detected_fields
                values_map[display] = detected_values
                values_map[title] = detected_values

            self.vmix_inputs = list(dict.fromkeys(names))
            self.vmix_input_records = records
            self.vmix_fields = fields_map
            self.vmix_field_values = values_map
            self.vmix_url = url
            changed = url != self.vmix_loaded_from
            self.vmix_loaded_from = url
            self.vmix_loaded_at = datetime.now().timestamp()
            if not silent or changed:
                n = len(self.vmix_inputs)
                self.set_status(tx(f"vMix: {n} inputs cargados", f"vMix: {n} inputs loaded", f"vMix: {n} entradas carregadas"))
            if not silent:
                messagebox.showinfo(
                    "vMix",
                    tx(f"Se cargaron {len(self.vmix_inputs)} opciones de input y sus campos de texto disponibles.",
                       f"{len(self.vmix_inputs)} input options and their available text fields were loaded.",
                       f"Foram carregadas {len(self.vmix_inputs)} opções de entrada e seus campos de texto disponíveis.")
                )
        except Exception as exc:
            if not silent:
                messagebox.showerror(
                    "vMix",
                    tx("No se pudieron leer los inputs:", "Could not read the inputs:", "Não foi possível ler as entradas:") + f"\n{exc}"
                )

    def add_subtask(self, item, preset_action=None):
        if not item:
            return

        dialog = SubtaskDialog(
            self.root,
            vmix_inputs=self.vmix_inputs,
            vmix_fields=self.vmix_fields,
            vmix_field_values=self.vmix_field_values,
            preset_action=preset_action,
            item_name=item.name
        )
        self.root.wait_window(dialog)

        if dialog.result:
            item.subtasks.append(dialog.result)
            item.subtasks.extend(dialog.additional_results)
            self.refresh_all()

            added_count = 1 + len(dialog.additional_results)
            self.set_status(tx(
                f"{added_count} subtarea(s) agregadas a {item.name}.",
                f"{added_count} subtask(s) added to {item.name}.",
                f"{added_count} subtarefa(s) adicionadas a {item.name}.",
            ))

    def manage_subtasks(self, item):
        if item:
            SubtaskManager(
                self.root, item, self.vmix_inputs, self.vmix_fields, self.vmix_field_values, self.refresh_all
            )

    def clone_subtasks_for_part(self, subtasks):
        copied = []
        for sub in subtasks:
            new_sub = dict(sub)
            new_sub["id"] = str(uuid.uuid4())
            new_sub["parametros"] = dict(sub.get("parametros") or {})
            copied.append(new_sub)
        return copied

    def divide_item(self, item, part_count):
        """
        Reemplaza un archivo por entre 2 y 10 partes consecutivas.

        El operador elige la duración de cada parte. Las primeras partes
        usan esa duración y la última toma automáticamente el resto.
        Cada parte conserva ruta, tipo, input y metadata, aumentando SEEK
        para continuar desde el punto correcto del archivo original.
        """
        if not item:
            return

        if item.item_type == "VIVO":
            messagebox.showwarning(
                tx("Dividir", "Split", "Dividir"),
                tx("La función Dividir está disponible para PELÍCULA y TANDA.\n"
                   "Los eventos VIVO se programan como eventos independientes.",
                   "Split is available for MOVIE and BREAK.\n"
                   "LIVE events are scheduled as separate events.",
                   "A função Dividir está disponível para FILME e INTERVALO.\n"
                   "Os eventos AO VIVO são programados como eventos independentes.")
            )
            return

        total_duration = max(1, int(item.duration))
        suggested = max(1, total_duration // part_count)
        total = seconds_to_hms(total_duration)

        entered = simpledialog.askstring(
            tx("Dividir archivo", "Split file", "Dividir arquivo"),
            tx(
                f"Archivo: {item.name}\n"
                f"Duración total: {total}\n"
                f"Cantidad de partes: {part_count}\n\n"
                "Ingresá la duración de cada parte.\n"
                "Formato: HH:MM:SS\n\n"
                "La última parte tomará automáticamente el tiempo restante.",
                f"File: {item.name}\n"
                f"Total duration: {total}\n"
                f"Number of parts: {part_count}\n\n"
                "Enter the duration of each part.\n"
                "Format: HH:MM:SS\n\n"
                "The last part automatically takes the remaining time.",
                f"Arquivo: {item.name}\n"
                f"Duração total: {total}\n"
                f"Quantidade de partes: {part_count}\n\n"
                "Digite a duração de cada parte.\n"
                "Formato: HH:MM:SS\n\n"
                "A última parte ficará automaticamente com o tempo restante.",
            ),
            initialvalue=seconds_to_hms(suggested),
            parent=self.root
        )

        if entered is None:
            return

        try:
            part_duration = hms_to_seconds(entered.strip())
        except Exception:
            messagebox.showerror(
                tx("Duración inválida", "Invalid duration", "Duração inválida"),
                tx("Ingresá la duración con formato HH:MM:SS.\nEjemplo para 15 minutos: 00:15:00",
                   "Enter the duration as HH:MM:SS.\nExample for 15 minutes: 00:15:00",
                   "Digite a duração no formato HH:MM:SS.\nExemplo para 15 minutos: 00:15:00")
            )
            return

        if part_duration <= 0:
            messagebox.showerror(
                tx("Duración inválida", "Invalid duration", "Duração inválida"),
                tx("La duración de cada parte debe ser mayor que cero.", "Each part must be longer than zero.",
                   "A duração de cada parte deve ser maior que zero.")
            )
            return

        minimum_required = part_duration * (part_count - 1)

        if minimum_required >= total_duration:
            parte = seconds_to_hms(part_duration)
            messagebox.showerror(
                tx("No se puede dividir", "Cannot split", "Não é possível dividir"),
                tx(f"Con {part_count} partes de {parte}, no queda tiempo para la última parte.\n\nDuración total: {total}",
                   f"With {part_count} parts of {parte}, there is no time left for the last part.\n\nTotal duration: {total}",
                   f"Com {part_count} partes de {parte}, não sobra tempo para a última parte.\n\nDuração total: {total}")
            )
            return

        day_items = self.get_day_items()
        try:
            original_index = day_items.index(item)
        except ValueError:
            return

        first_day_start = day_items[0].start_seconds if day_items else item.start_seconds
        base_seek = max(0, int(item.seek or 0))
        source_offset = 0
        parts = []

        for index in range(part_count):
            if index < part_count - 1:
                duration = part_duration
            else:
                duration = total_duration - source_offset

            relative_label = seconds_to_hms(source_offset)

            part = ScheduleItem(
                id=str(uuid.uuid4()),
                day=item.day,
                lista=item.lista,
                start_seconds=item.start_seconds,
                duration=max(1, duration),
                item_type=item.item_type,
                name=f"{item.name} | {relative_label} PARTE {index + 1}",
                path=item.path,
                vmix_input=item.vmix_input,
                seek=base_seek + source_offset,
                subtasks=self.clone_subtasks_for_part(item.subtasks),
                metadata=dict(item.metadata),
                transition=item.transition,
                transition_ms=item.transition_ms,
            )

            part.metadata["divided_from"] = item.id
            part.metadata["part_number"] = index + 1
            part.metadata["part_count"] = part_count
            part.metadata["relative_start"] = source_offset

            parts.append(part)
            source_offset += duration

        # Reemplazar el elemento original por sus partes manteniendo
        # exactamente su posición dentro de la programación.
        ordered = list(day_items)
        ordered[original_index:original_index + 1] = parts

        self.items = [
            existing
            for existing in self.items
            if existing.id != item.id
        ]
        self.items.extend(parts)

        self.resequence_day_items(
            ordered,
            first_start=first_day_start
        )

        self.refresh_all()

        details = "\n".join(
            (
                tx("Parte", "Part", "Parte") + f" {idx + 1}: "
                f"{seconds_to_hms(part.metadata['relative_start'])} → "
                f"{seconds_to_hms(part.metadata['relative_start'] + part.duration)}"
            )
            for idx, part in enumerate(parts)
        )

        messagebox.showinfo(
            tx("Archivo dividido", "File split", "Arquivo dividido"),
            tx(f"Se dividió en {part_count} partes.\n\n{details}\n\n"
               "Los horarios de la programación se recalcularon automáticamente.",
               f"It was split into {part_count} parts.\n\n{details}\n\n"
               "The schedule times were recalculated automatically.",
               f"Foi dividido em {part_count} partes.\n\n{details}\n\n"
               "Os horários da programação foram recalculados automaticamente.")
        )

        self.set_status(tx(f"{item.name} dividido en {part_count} partes.", f"{item.name} split into {part_count} parts.",
                           f"{item.name} dividido em {part_count} partes."))

    def divide_item_manual(self, item):
        """
        Divide automáticamente el elemento usando una duración elegida
        por el operador. Se generan todos los bloques completos posibles
        y, si queda un resto, se crea una última parte con ese tiempo.
        """
        if not item:
            return

        if item.item_type == "VIVO":
            messagebox.showwarning(
                tx("Dividir", "Split", "Dividir"),
                tx("La división manual está disponible para PELÍCULA y TANDA.\n"
                   "Los eventos VIVO se programan como eventos independientes.",
                   "Manual split is available for MOVIE and BREAK.\n"
                   "LIVE events are scheduled as separate events.",
                   "A divisão manual está disponível para FILME e INTERVALO.\n"
                   "Os eventos AO VIVO são programados como eventos independentes.")
            )
            return

        total_duration = max(1, int(item.duration))
        total = seconds_to_hms(total_duration)

        entered = simpledialog.askstring(
            tx("División manual", "Manual split", "Divisão manual"),
            tx(
                f"Archivo: {item.name}\n"
                f"Duración total: {total}\n\n"
                "Ingresá la duración que querés para cada bloque.\n"
                "Formato: HH:MM:SS\n\n"
                "Schedule calculará automáticamente cuántas partes crear.\n"
                "Si sobra tiempo, la última parte tendrá una duración menor.",
                f"File: {item.name}\n"
                f"Total duration: {total}\n\n"
                "Enter the duration you want for each block.\n"
                "Format: HH:MM:SS\n\n"
                "Schedule will work out how many parts to create.\n"
                "If there is time left over, the last part will be shorter.",
                f"Arquivo: {item.name}\n"
                f"Duração total: {total}\n\n"
                "Digite a duração que você quer para cada bloco.\n"
                "Formato: HH:MM:SS\n\n"
                "O Schedule calculará automaticamente quantas partes criar.\n"
                "Se sobrar tempo, a última parte terá uma duração menor.",
            ),
            initialvalue="00:15:00",
            parent=self.root
        )

        if entered is None:
            return

        try:
            block_duration = hms_to_seconds(entered.strip())
        except Exception:
            messagebox.showerror(
                tx("Duración inválida", "Invalid duration", "Duração inválida"),
                tx("Ingresá la duración con formato HH:MM:SS.\nEjemplo para 15 minutos: 00:15:00",
                   "Enter the duration as HH:MM:SS.\nExample for 15 minutes: 00:15:00",
                   "Digite a duração no formato HH:MM:SS.\nExemplo para 15 minutos: 00:15:00")
            )
            return

        if block_duration <= 0:
            messagebox.showerror(
                tx("Duración inválida", "Invalid duration", "Duração inválida"),
                tx("La duración de cada bloque debe ser mayor que cero.", "Each block must be longer than zero.",
                   "A duração de cada bloco deve ser maior que zero.")
            )
            return

        if block_duration >= total_duration:
            messagebox.showerror(
                tx("No se puede dividir", "Cannot split", "Não é possível dividir"),
                tx(f"La duración del bloque debe ser menor que la duración total.\n\nDuración total: {total}",
                   f"The block duration must be shorter than the total duration.\n\nTotal duration: {total}",
                   f"A duração do bloco deve ser menor que a duração total.\n\nDuração total: {total}")
            )
            return

        full_parts, remainder = divmod(total_duration, block_duration)
        part_count = full_parts + (1 if remainder else 0)

        if part_count < 2:
            messagebox.showerror(
                tx("No se puede dividir", "Cannot split", "Não é possível dividir"),
                tx("La duración elegida no genera al menos dos partes.", "The chosen duration does not produce at least two parts.",
                   "A duração escolhida não gera pelo menos duas partes.")
            )
            return

        day_items = self.get_day_items()
        try:
            original_index = day_items.index(item)
        except ValueError:
            return

        first_day_start = (
            day_items[0].start_seconds
            if day_items
            else item.start_seconds
        )
        base_seek = max(0, int(item.seek or 0))
        source_offset = 0
        parts = []

        for index in range(part_count):
            if index < full_parts:
                duration = block_duration
            else:
                duration = remainder

            # Cuando no hay resto, todas las partes son completas.
            if duration <= 0:
                continue

            relative_label = seconds_to_hms(source_offset)

            part = ScheduleItem(
                id=str(uuid.uuid4()),
                day=item.day,
                lista=item.lista,
                start_seconds=item.start_seconds,
                duration=max(1, duration),
                item_type=item.item_type,
                name=f"{item.name} | {relative_label} PARTE {index + 1}",
                path=item.path,
                vmix_input=item.vmix_input,
                seek=base_seek + source_offset,
                subtasks=self.clone_subtasks_for_part(item.subtasks),
                metadata=dict(item.metadata),
                transition=item.transition,
                transition_ms=item.transition_ms,
            )

            part.metadata["divided_from"] = item.id
            part.metadata["part_number"] = index + 1
            part.metadata["part_count"] = part_count
            part.metadata["relative_start"] = source_offset
            part.metadata["manual_block_duration"] = block_duration

            parts.append(part)
            source_offset += duration

        ordered = list(day_items)
        ordered[original_index:original_index + 1] = parts

        self.items = [
            existing
            for existing in self.items
            if existing.id != item.id
        ]
        self.items.extend(parts)

        self.resequence_day_items(
            ordered,
            first_start=first_day_start
        )

        self.refresh_all()

        details = "\n".join(
            (
                tx("Parte", "Part", "Parte") + f" {idx + 1}: "
                f"{seconds_to_hms(part.metadata['relative_start'])} → "
                f"{seconds_to_hms(part.metadata['relative_start'] + part.duration)} "
                f"({seconds_to_hms(part.duration)})"
            )
            for idx, part in enumerate(parts)
        )

        bloque = seconds_to_hms(block_duration)
        messagebox.showinfo(
            tx("Archivo dividido", "File split", "Arquivo dividido"),
            tx(f"Duración elegida por bloque: {bloque}\nPartes generadas: {len(parts)}\n\n{details}\n\n"
               "Los horarios posteriores se recalcularon automáticamente.",
               f"Chosen duration per block: {bloque}\nParts created: {len(parts)}\n\n{details}\n\n"
               "The following times were recalculated automatically.",
               f"Duração escolhida por bloco: {bloque}\nPartes geradas: {len(parts)}\n\n{details}\n\n"
               "Os horários seguintes foram recalculados automaticamente.")
        )

        self.set_status(tx(f"{item.name} dividido manualmente en {len(parts)} partes.",
                           f"{item.name} split manually into {len(parts)} parts.",
                           f"{item.name} dividido manualmente em {len(parts)} partes."))

    def duplicate_item(self, item):
        if not item:
            return
        copied_subtasks = []
        for sub in item.subtasks:
            new_sub = dict(sub)
            new_sub["id"] = str(uuid.uuid4())
            new_sub["parametros"] = dict(sub.get("parametros") or {})
            copied_subtasks.append(new_sub)
        new_item = ScheduleItem(
            id=str(uuid.uuid4()),
            day=item.day,
            lista=item.lista,
            start_seconds=min(24 * 3600 - item.duration, item.end_seconds),
            duration=item.duration,
            item_type=item.item_type,
            name=f"{item.name} copia",
            path=item.path,
            vmix_input=item.vmix_input,
            seek=item.seek,
            subtasks=copied_subtasks,
            metadata=dict(item.metadata),
            transition=item.transition,
            transition_ms=item.transition_ms,
        )
        self.items.append(new_item)
        self.refresh_all()

    def has_overlap(self, target):
        return any(x.id != target.id and x.day == target.day and x.lista == target.lista and target.start_seconds < x.end_seconds and target.end_seconds > x.start_seconds for x in self.items)

    def add_files(self, forced_type="PELICULA"):
        paths = filedialog.askopenfilenames(
            title=tx("Seleccionar archivos locales o de red", "Select local or network files", "Selecionar arquivos locais ou de rede"),
            filetypes=[(tx("Videos", "Videos", "Vídeos"), " ".join(f"*{ext}" for ext in sorted(MEDIA_EXTENSIONS))),
                       (tx("Todos", "All", "Todos"), "*.*")]
        )
        if paths:
            self.import_media_paths(list(paths), forced_type=forced_type)

    def add_folder(self):
        folder = filedialog.askdirectory(
            title=tx("Seleccionar carpeta local o de red", "Select local or network folder", "Selecionar pasta local ou de rede")
        )
        if not folder:
            return

        decision = messagebox.askyesnocancel(
            tx("Orden de la carpeta", "Folder order", "Ordem da pasta"),
            tx("¿Querés MEZCLAR todos los videos encontrados?\n\n"
               "SÍ: mezcla todos los videos de la carpeta y sus subcarpetas.\n"
               "NO: mantiene el orden por carpeta, subcarpeta y nombre.\n"
               "CANCELAR: no importa nada.",
               "Do you want to SHUFFLE all the videos found?\n\n"
               "YES: shuffles all the videos in the folder and its subfolders.\n"
               "NO: keeps the order by folder, subfolder and name.\n"
               "CANCEL: imports nothing.",
               "Quer MISTURAR todos os vídeos encontrados?\n\n"
               "SIM: mistura todos os vídeos da pasta e das subpastas.\n"
               "NÃO: mantém a ordem por pasta, subpasta e nome.\n"
               "CANCELAR: não importa nada."),
            parent=self.root
        )

        if decision is None:
            return

        self.import_media_paths(
            [folder],
            shuffle_media=bool(decision)
        )

    def import_media_paths(self, raw_paths, requested_start=None, shuffle_media=False, forced_type=None):
        all_files = []
        for raw in raw_paths:
            all_files.extend(collect_media_files(raw))

        all_files = list(dict.fromkeys(all_files))

        # Si se eligió mezclar, combina en una sola lista todos los archivos
        # encontrados en la carpeta, sus subcarpetas y archivos sueltos.
        if shuffle_media:
            random.shuffle(all_files)

        if not all_files:
            messagebox.showwarning(
                "Metadata",
                tx("No se encontraron archivos multimedia compatibles.", "No compatible media files were found.",
                   "Não foram encontrados arquivos de mídia compatíveis.")
            )
            return

        day_name = self.var_day.get()
        existing_day_items = [
            item for item in self.items
            if self.in_lane(item, day_name)
        ]

        if not existing_day_items:
            initial_text = simpledialog.askstring(
                tx("Hora de inicio", "Start time", "Hora de início"),
                tx("Ingresá la hora de inicio del primer archivo\nFormato: HH:MM:SS",
                   "Enter the start time of the first file\nFormat: HH:MM:SS",
                   "Digite a hora de início do primeiro arquivo\nFormato: HH:MM:SS"),
                initialvalue="00:00:00",
                parent=self.root
            )

            if initial_text is None:
                return

            try:
                start = hms_to_seconds(initial_text.strip())
            except Exception:
                messagebox.showerror(
                    tx("Hora inválida", "Invalid time", "Hora inválida"),
                    tx("Usá el formato HH:MM:SS.\nEjemplo: 17:30:00", "Use the HH:MM:SS format.\nExample: 17:30:00",
                       "Use o formato HH:MM:SS.\nExemplo: 17:30:00")
                )
                return
        else:
            # Cuando ya hay programación, los nuevos archivos se agregan
            # automáticamente al final del último elemento.
            start = self.next_free_time(day_name)
        total_seconds = 0
        imported = 0
        failed = []

        progress = tk.Toplevel(self.root)
        progress.title(tx("Leyendo metadata", "Reading metadata", "Lendo metadados"))
        progress.geometry("560x150")
        progress.transient(self.root)
        progress.grab_set()
        progress.configure(bg="#171c27")
        label = tk.Label(
            progress, text="", bg="#171c27", fg="white",
            justify="left", wraplength=520
        )
        label.pack(fill="x", padx=20, pady=(20, 10))
        bar = ttk.Progressbar(progress, maximum=len(all_files), mode="determinate")
        bar.pack(fill="x", padx=20, pady=8)
        progress.update()

        try:
            for index, path in enumerate(all_files, start=1):
                label.config(
                    text=tx(f"Leyendo {index} de {len(all_files)}:", f"Reading {index} of {len(all_files)}:",
                            f"Lendo {index} de {len(all_files)}:") + f"\n{path}"
                )
                bar["value"] = index - 1
                progress.update()

                try:
                    metadata = read_media_metadata(path)
                    duration = int(metadata["duration"])
                except Exception as exc:
                    metadata = {"error": str(exc)}
                    duration = 1800
                    failed.append(f"{Path(path).name}: {exc}")

                item_type = forced_type or (
                    "TANDA"
                    if "public" in Path(path).stem.lower()
                    or "tanda" in Path(path).stem.lower()
                    else "PELICULA"
                )
                item = ScheduleItem(
                    id=str(uuid.uuid4()),
                    day=self.var_day.get(),
                    start_seconds=start,
                    duration=duration,
                    item_type=item_type,
                    name=Path(path).stem,
                    path=normalize_path(path),
                    metadata=metadata,
                    lista=self.current_lista(),
                )
                self.items.append(item)
                imported += 1
                total_seconds += duration
                start = min(86400 - 1, start + duration)
                bar["value"] = index
                progress.update()
        finally:
            progress.destroy()

        self.refresh_all()
        order_mode = (
            tx("MEZCLADOS entre carpeta y subcarpetas", "SHUFFLED across folder and subfolders",
               "MISTURADOS entre pasta e subpastas")
            if shuffle_media
            else tx("ORDENADOS por carpeta, subcarpeta y nombre", "SORTED by folder, subfolder and name",
                    "ORDENADOS por pasta, subpasta e nome")
        )

        total = seconds_to_hms(total_seconds)
        summary = tx(
            f"Archivos agregados: {imported}\nDuración total: {total}\nOrden: {order_mode}",
            f"Files added: {imported}\nTotal duration: {total}\nOrder: {order_mode}",
            f"Arquivos adicionados: {imported}\nDuração total: {total}\nOrdem: {order_mode}",
        )
        if failed:
            summary += tx(
                f"\n\nNo se pudo leer la metadata de {len(failed)} archivo(s). Se asignaron 30 minutos provisoriamente.\n\n",
                f"\n\nCould not read the metadata of {len(failed)} file(s). 30 minutes were assigned for now.\n\n",
                f"\n\nNão foi possível ler os metadados de {len(failed)} arquivo(s). Foram atribuídos 30 minutos provisoriamente.\n\n",
            ) + "\n".join(failed[:8])
            if len(failed) > 8:
                summary += tx(f"\n... y {len(failed) - 8} más.", f"\n... and {len(failed) - 8} more.", f"\n... e mais {len(failed) - 8}.")

        self.set_status(
            tx(f"{imported} archivo(s)", f"{imported} file(s)", f"{imported} arquivo(s)") + f" | Total: {total} | {order_mode}"
        )
        messagebox.showinfo(tx("Importación terminada", "Import finished", "Importação concluída"), summary)

    def show_selected_metadata(self):
        selection = self.library.selection()
        if not selection:
            messagebox.showwarning("Metadata", tx("Seleccioná un archivo.", "Select a file.", "Selecione um arquivo."))
            return
        item = self.find_item(selection[0])
        if not item or item.item_type == "VIVO":
            messagebox.showinfo("Metadata", tx("El elemento seleccionado no es un archivo.", "The selected item is not a file.",
                                               "O item selecionado não é um arquivo."))
            return

        try:
            metadata = read_media_metadata(item.path)
            item.metadata = metadata
            item.duration = int(metadata["duration"])
            self.refresh_all()
        except Exception as exc:
            messagebox.showerror("Metadata", tx("No se pudo leer:", "Could not read it:", "Não foi possível ler:") + f"\n{exc}")
            return

        sin_dato = tx("No informado", "Not reported", "Não informado")
        resolution = (
            f"{metadata.get('width', 0)}x{metadata.get('height', 0)}"
            if metadata.get("width") and metadata.get("height")
            else tx("No informada", "Not reported", "Não informada")
        )
        etiquetas = tx(
            ("Archivo", "Ruta", "Duración", "Resolución", "Canales de audio", "Tamaño", "Formato"),
            ("File", "Path", "Duration", "Resolution", "Audio channels", "Size", "Format"),
            ("Arquivo", "Caminho", "Duração", "Resolução", "Canais de áudio", "Tamanho", "Formato"),
        )
        detail = (
            f"{etiquetas[0]}: {item.name}\n"
            f"{etiquetas[1]}: {item.path}\n\n"
            f"{etiquetas[2]}: {metadata.get('duration_hms', '')}\n"
            f"{etiquetas[3]}: {resolution}\n"
            f"FPS: {metadata.get('fps') or sin_dato}\n"
            f"Video: {metadata.get('video_codec') or sin_dato}\n"
            f"Audio: {metadata.get('audio_codec') or sin_dato}\n"
            f"{etiquetas[4]}: {metadata.get('audio_channels') or sin_dato}\n"
            f"Bitrate: {metadata.get('bitrate_mbps') or 0} Mbps\n"
            f"{etiquetas[5]}: {metadata.get('size_mb') or 0} MB\n"
            f"{etiquetas[6]}: {metadata.get('format') or sin_dato}"
        )
        messagebox.showinfo(tx("Metadata del archivo", "File metadata", "Metadados do arquivo"), detail)

    def add_live(self):
        default_input = self.vmix_inputs[0] if self.vmix_inputs else ""

        item = ScheduleItem(
            str(uuid.uuid4()),
            self.var_day.get(),
            self.next_free_time(self.var_day.get()),
            3600,
            "VIVO",
            tx("Vivo", "Live", "Ao vivo"),
            vmix_input=default_input,
            lista=self.current_lista()
        )
        self.open_item_dialog(item, is_new=True)

    def add_manual(self):
        self.open_item_dialog(default_start=self.next_free_time(self.var_day.get()))

    def next_free_time(self, day, requested_start=None):
        """
        Busca el próximo horario libre del día.

        Si el usuario arrastra sobre una zona ocupada, mueve automáticamente
        el contenido al final del bloque existente. Si arrastra varios archivos,
        se colocan consecutivamente usando su duración real.
        """
        day_items = sorted(
            [x for x in self.items if self.in_lane(x, day)],
            key=lambda x: (x.start_seconds, x.end_seconds)
        )

        if requested_start is None:
            return day_items[-1].end_seconds if day_items else 0

        candidate = max(0, int(requested_start))

        while True:
            conflict = next(
                (
                    item for item in day_items
                    if item.start_seconds <= candidate < item.end_seconds
                ),
                None
            )
            if conflict is None:
                break
            candidate = conflict.end_seconds

        return min(candidate, 24 * 3600 - 1)


    def open_item_dialog(self, item=None, default_start=0, is_new=False):
        # Guardar el orden original antes de abrir la edición. De esta forma,
        # al cambiar la hora o duración de un evento podemos correr en cadena
        # todos los eventos posteriores sin alterar su orden.
        original_day = item.day if item else None
        original_lista = item.lista if item else None
        original_order = []
        original_position = None

        if item and not is_new:
            original_order = sorted(
                [candidate for candidate in self.items if self.in_lane(candidate, item.day, item.lista)],
                key=lambda candidate: (candidate.start_seconds, candidate.id)
            )
            try:
                original_position = next(
                    index for index, candidate in enumerate(original_order)
                    if candidate.id == item.id
                )
            except StopIteration:
                original_position = None

        dialog = ItemDialog(
            self.root,
            None if is_new else item,
            item.day if item else self.var_day.get(),
            item.start_seconds if item else default_start,
            vmix_inputs=self.vmix_inputs,
            default_lista=item.lista if item else self.current_lista()
        )
        if is_new and item:
            dialog.var_type.set(item.item_type); dialog.var_name.set(item.name); dialog.var_start.set(item.start_time); dialog.var_duration.set(seconds_to_hms(item.duration)); dialog.var_input.set(item.vmix_input)
        self.root.wait_window(dialog)
        if not dialog.result:
            return

        if item and not is_new:
            self.items[self.items.index(item)] = dialog.result

            # Si el elemento sigue en el mismo día, conservar el orden que tenía
            # y recalcular desde ese elemento hasta el final del día.
            if (
                original_day == dialog.result.day
                and original_lista == dialog.result.lista
                and original_position is not None
            ):
                later_ids = [
                    candidate.id
                    for candidate in original_order[original_position + 1:]
                ]

                later_items = []
                for candidate_id in later_ids:
                    candidate = self.find_item(candidate_id)
                    if candidate is not None and self.in_lane(candidate, dialog.result.day, dialog.result.lista):
                        later_items.append(candidate)

                affected_items = [dialog.result] + later_items
                self.resequence_day_items(
                    affected_items,
                    first_start=dialog.result.start_seconds
                )

                self.set_status(tx(
                    f"Horarios recalculados desde {dialog.result.name}: {dialog.result.start_time}",
                    f"Times recalculated from {dialog.result.name}: {dialog.result.start_time}",
                    f"Horários recalculados a partir de {dialog.result.name}: {dialog.result.start_time}",
                ))
        else:
            self.items.append(dialog.result)

        self.refresh_all()

        # Para elementos nuevos o movidos a otro día se mantiene la validación
        # tradicional. En una edición en cadena no corresponde advertir una
        # superposición porque los horarios posteriores ya fueron recalculados.
        if (
            (not item or is_new or original_day != dialog.result.day or original_lista != dialog.result.lista)
            and self.has_overlap(dialog.result)
        ):
            messagebox.showwarning(
                tx("Superposición", "Overlap", "Sobreposição"),
                tx(f"{dialog.result.name} se superpone con otro elemento.", f"{dialog.result.name} overlaps another item.",
                   f"{dialog.result.name} se sobrepõe a outro item.")
            )

    def edit_selected(self, _event=None):
        selection = list(self.library.selection())
        if not selection:
            return

        if len(selection) > 1:
            messagebox.showinfo(
                tx("Selección múltiple", "Multiple selection", "Seleção múltipla"),
                tx(f"Para cambiar varios elementos usá los botones {tr('movie')} o {tr('break')}.",
                   f"To change several items use the {tr('movie')} or {tr('break')} buttons.",
                   f"Para alterar vários itens use os botões {tr('movie')} ou {tr('break')}.")
            )
            return

        self.open_item_dialog(self.find_item(selection[0]))

    def change_selected_type(self, new_type):
        # PELÍCULA y TANDA son contenidos basados en archivos y pueden
        # intercambiarse. VIVO es otro tipo de evento y se crea/edita aparte.
        if new_type == "VIVO":
            messagebox.showwarning(
                tx("Cambio no permitido", "Change not allowed", "Alteração não permitida"),
                tx("No se puede convertir una PELÍCULA o TANDA a VIVO.\nVIVO se crea como un evento independiente.",
                   "A MOVIE or BREAK cannot be turned into LIVE.\nLIVE is created as a separate event.",
                   "Não é possível converter um FILME ou INTERVALO em AO VIVO.\nAO VIVO é criado como um evento independente.")
            )
            return

        selection = list(self.library.selection())
        if not selection:
            messagebox.showwarning(
                tx("Cambiar tipo", "Change type", "Alterar tipo"),
                tx("Seleccioná uno o más elementos usando Ctrl o Shift.", "Select one or more items using Ctrl or Shift.",
                   "Selecione um ou mais itens usando Ctrl ou Shift.")
            )
            return

        changed = 0
        skipped = []

        for item_id in selection:
            item = self.find_item(item_id)
            if not item:
                continue

            if new_type == "VIVO" and not item.vmix_input:
                value = simpledialog.askstring(
                    tx("Input vMix", "vMix input", "Input vMix"),
                    tx("Ingresá el input de vMix para:", "Enter the vMix input for:", "Digite a entrada do vMix para:") + f"\n{item.name}",
                    parent=self.root
                )
                if value is None or not value.strip():
                    skipped.append(item.name)
                    continue
                item.vmix_input = value.strip()

            item.item_type = new_type
            changed += 1

        self.refresh_all()

        if changed:
            tipo = visible_type(new_type)
            self.set_status(tx(f"{changed} elemento(s) cambiados a {tipo}.", f"{changed} item(s) changed to {tipo}.",
                               f"{changed} item(ns) alterados para {tipo}."))

        if skipped:
            messagebox.showwarning(
                tx("Cambio incompleto", "Incomplete change", "Alteração incompleta"),
                tx("No se cambiaron estos elementos porque falta el input de vMix:",
                   "These items were not changed because the vMix input is missing:",
                   "Estes itens não foram alterados porque falta a entrada do vMix:")
                + "\n\n" + "\n".join(skipped[:12])
            )

    def change_selected_transition(self, transition):
        items = [self.find_item(item_id) for item_id in self.library.selection()]
        items = [item for item in items if item]
        for item in items:
            item.transition = clean_transition(transition)
        self.refresh_all()
        if items:
            etiqueta = TRANSITION_LABELS[clean_transition(transition)]
            self.set_status(tx(f"{len(items)} elemento(s) entran con {etiqueta}.", f"{len(items)} item(s) enter with {etiqueta}.",
                               f"{len(items)} item(ns) entram com {etiqueta}."))

    def change_selected_transition_ms(self):
        items = [self.find_item(item_id) for item_id in self.library.selection()]
        items = [item for item in items if item]
        if not items:
            return
        value = simpledialog.askinteger(
            tx("Duración de transición", "Transition duration", "Duração da transição"),
            tx("Duración en milisegundos (0 a 10000):", "Duration in milliseconds (0 to 10000):", "Duração em milissegundos (0 a 10000):"),
            initialvalue=items[0].transition_ms,
            minvalue=0, maxvalue=10000,
            parent=self.root
        )
        if value is None:
            return
        for item in items:
            item.transition_ms = value
        self.refresh_all()
        self.set_status(tx(f"{len(items)} elemento(s) con transición de {value} ms.", f"{len(items)} item(s) with a {value} ms transition.",
                           f"{len(items)} item(ns) com transição de {value} ms."))

    def library_right_click(self, event):
        row_id = self.library.identify_row(event.y)

        if row_id and row_id not in self.library.selection():
            self.library.selection_set(row_id)

        selection = list(self.library.selection())
        if not selection:
            return

        menu = tk.Menu(self.root, tearoff=0)

        change_menu = tk.Menu(menu, tearoff=0)
        change_menu.add_command(
            label=tr("movie"),
            command=lambda: self.change_selected_type("PELICULA")
        )
        change_menu.add_command(
            label=tr("break"),
            command=lambda: self.change_selected_type("TANDA")
        )
        menu.add_cascade(
            label=f"{tr('change_type').rstrip(':')} ({len(selection)})",
            menu=change_menu
        )

        transition_menu = tk.Menu(menu, tearoff=0)
        for transition, transition_label in TRANSITION_LABELS.items():
            transition_menu.add_command(
                label=transition_label,
                command=lambda t=transition: self.change_selected_transition(t)
            )
        transition_menu.add_separator()
        transition_menu.add_command(
            label=tx("Duración (ms)...", "Duration (ms)...", "Duração (ms)..."),
            command=self.change_selected_transition_ms
        )
        menu.add_cascade(
            label=tx("Transición de entrada", "Entry transition", "Transição de entrada") + f" ({len(selection)})",
            menu=transition_menu
        )

        if len(selection) == 1:
            item = self.find_item(selection[0])
            menu.add_command(
                label=tx("Editar", "Edit", "Editar"),
                command=lambda: self.open_item_dialog(item)
            )

            if item.item_type != "VIVO" and str(item.path or "").strip():
                menu.add_command(
                    label=tx("Abrir en TopoPro Studio", "Open in TopoPro Studio", "Abrir no TopoPro Studio"),
                    command=lambda: self.open_item_in_studio(item)
                )

            menu.add_command(
                label=tx("Ver subtareas", "View subtasks", "Ver subtarefas"),
                command=lambda: self.manage_subtasks(item)
            )

        menu.add_separator()
        menu.add_command(
            label=tx("Eliminar", "Delete", "Excluir") + f" ({len(selection)})",
            command=self.delete_selected
        )
        menu.tk_popup(event.x_root, event.y_root)

    def delete_selected(self):
        selection = list(self.library.selection())
        if not selection:
            return

        if len(selection) == 1:
            self.delete_item(selection[0])
            return

        n = len(selection)
        if not messagebox.askyesno(
            tx("Eliminar", "Delete", "Excluir"),
            tx(f"¿Eliminar los {n} elementos seleccionados?", f"Delete the {n} selected items?", f"Excluir os {n} itens selecionados?")
        ):
            return

        selected_ids = set(selection)
        self.items = [
            item for item in self.items
            if item.id not in selected_ids
        ]
        self.refresh_all()
        self.set_status(tx(f"Se eliminaron {n} elementos.", f"{n} items were deleted.", f"{n} itens foram excluídos."))

    def delete_item(self, item_id):
        item = self.find_item(item_id)
        if item and messagebox.askyesno(tx("Eliminar", "Delete", "Excluir"),
                                        tx(f"¿Eliminar {item.name}?", f"Delete {item.name}?", f"Excluir {item.name}?")):
            self.items = [x for x in self.items if x.id != item_id]
            self.refresh_all()

    def external_drop(self, event):
        paths = list(self.root.tk.splitlist(event.data))
        if not paths:
            return

        # tkinterdnd2 no siempre entrega event.y.
        # Normalmente entrega coordenadas absolutas x_root / y_root.
        # Las convertimos a coordenadas locales del Canvas.
        try:
            if hasattr(event, "y"):
                local_y = int(event.y)
            elif hasattr(event, "y_root"):
                local_y = int(event.y_root) - int(self.canvas.winfo_rooty())
            else:
                pointer_y = int(self.root.winfo_pointery())
                local_y = pointer_y - int(self.canvas.winfo_rooty())
        except Exception:
            local_y = 0

        # En la vista por lista la posición vertical del arrastre no define
        # el horario. El primer archivo pide una hora de inicio y los demás
        # se agregan consecutivamente.
        requested_start = None

        has_folder = any(
            os.path.isdir(normalize_path(path))
            for path in paths
        )
        shuffle_media = False

        if has_folder:
            decision = messagebox.askyesnocancel(
                tx("Orden del arrastre", "Drop order", "Ordem do arrasto"),
                tx("El arrastre contiene una carpeta.\n\n"
                   "¿Querés MEZCLAR todos los videos de las carpetas, "
                   "subcarpetas y archivos sueltos?\n\n"
                   "SÍ: mezcla todo en una sola lista aleatoria.\n"
                   "NO: conserva el orden por carpeta y nombre.\n"
                   "CANCELAR: no importa nada.",
                   "The drop contains a folder.\n\n"
                   "Do you want to SHUFFLE all the videos from the folders, "
                   "subfolders and loose files?\n\n"
                   "YES: shuffles everything into one random list.\n"
                   "NO: keeps the order by folder and name.\n"
                   "CANCEL: imports nothing.",
                   "O arrasto contém uma pasta.\n\n"
                   "Quer MISTURAR todos os vídeos das pastas, "
                   "subpastas e arquivos soltos?\n\n"
                   "SIM: mistura tudo em uma única lista aleatória.\n"
                   "NÃO: mantém a ordem por pasta e nome.\n"
                   "CANCELAR: não importa nada."),
                parent=self.root
            )

            if decision is None:
                return

            shuffle_media = bool(decision)

        self.import_media_paths(
            paths,
            requested_start=requested_start,
            shuffle_media=shuffle_media
        )

    def open_generator(self):
        try:
            from schedule_generator import ScheduleGeneratorDialog
            # Read settings before constructing Tk widgets so malformed settings do not
            # leave a half-initialized dialog behind.
            from generator_storage import load_settings
            load_settings()
            dialog = ScheduleGeneratorDialog(self.root, self.var_vmix_url.get().strip(),
                self.vmix_input_records if self.var_vmix_url.get().strip() == self.vmix_url else [],
                on_apply=self.accept_generated_schedule,
                on_apply_month=self.publish_month_batch)
            dialog.transient(self.root)
            self.root.wait_window(dialog)
        except Exception as exc:
            messagebox.showerror(tx("Generador", "Generator", "Gerador"), str(exc), parent=self.root)

    def accept_generated_schedule(self, data, mode):
        if mode not in {"next", "active"}:
            raise ValueError(tx("Destino de programación inválido.", "Invalid schedule target.", "Destino de programação inválido."))
        if data.get("format") != "topopro-schedule" or data.get("version") != 3:
            raise ValueError(tx("Formato de propuesta inválido.", "Invalid proposal format.", "Formato de proposta inválido."))
        # La propuesta va a la lista elegida en los botones LISTA 1-4.
        destino = self.current_lista()
        loaded = []
        for day in DAYS:
            rows = data.get("days", {}).get(day)
            if not isinstance(rows, list) or not rows:
                raise ValueError(tx(f"Falta la programación de {visible_day(day)}.", f"The schedule for {visible_day(day)} is missing.",
                                    f"Falta a programação de {visible_day(day)}."))
            cursor = 0
            for row in rows:
                role = str((row.get('metadata') or {}).get('content_role') or '')
                # La procedencia manda sobre cualquier clasificación accidental:
                # todo lo generado desde Publicidad/Tandas es siempre TANDA.
                if role in {'advertising', 'event_break', 'break_opening', 'break_closing'}:
                    row['tipo'] = 'TANDA'
                start, duration = hms_to_seconds(row['hora_inicio']), int(row['duracion'])
                if start != cursor or duration <= 0:
                    raise ValueError(tx(f"Horarios incompletos o superpuestos en {visible_day(day)}.",
                                        f"Incomplete or overlapping times on {visible_day(day)}.",
                                        f"Horários incompletos ou sobrepostos em {visible_day(day)}."))
                cursor += duration
                if row['tipo'] not in {'PELICULA', 'TANDA', 'VIVO'}:
                    raise ValueError(tx('Tipo de elemento inválido.', 'Invalid item type.', 'Tipo de item inválido.'))
                if row['tipo'] == 'VIVO' and not row.get('vmix_input'):
                    raise ValueError(tx('Hay un vivo sin entrada vMix.', 'There is a live item without a vMix input.',
                                        'Há um item ao vivo sem entrada do vMix.'))
                if row['tipo'] != 'VIVO' and not row.get('path'):
                    raise ValueError(tx('Hay un archivo sin ruta.', 'There is a file without a path.', 'Há um arquivo sem caminho.'))
                loaded.append(ScheduleItem(id=row['id'], day=day, start_seconds=start,
                    duration=duration, item_type=row['tipo'], name=row['nombre'],
                    path=row.get('path', ''), vmix_input=row.get('vmix_input', ''),
                    seek=int(row.get('seek', 0)), subtasks=copy.deepcopy(row.get('subtasks', [])),
                    metadata=copy.deepcopy(row.get('metadata', {})),
                    transition=clean_transition(row.get('transicion')),
                    transition_ms=clean_transition_ms(row.get('transicion_ms')), lista=destino))
            if cursor != 86400:
                raise ValueError(tx(f"{visible_day(day)} no completa las 24 horas.", f"{visible_day(day)} does not fill 24 hours.",
                                    f"{visible_day(day)} não completa as 24 horas."))
        guardar = tr("save")
        if not messagebox.askyesno(tx("Cargar propuesta en el editor", "Load proposal into the editor", "Carregar proposta no editor"),
                tx(f"La propuesta va a la LISTA {destino} (las demás listas no se tocan).\n\n",
                   f"The proposal goes to LIST {destino} (the other lists are not touched).\n\n",
                   f"A proposta vai para a LISTA {destino} (as outras listas não são alteradas).\n\n") +
                tx("Se reemplazará la semana abierta en el editor. Si tiene elementos, se guardará una copia de respaldo.\n\n"
                   f"Esto NO publica ni modifica la programación al aire. Revisá la propuesta y luego pulsá {guardar}.\n\n¿Continuar?",
                   "The week open in the editor will be replaced. If it has items, a backup copy will be saved.\n\n"
                   f"This does NOT publish or change the schedule on air. Review the proposal and then press {guardar}.\n\nContinue?",
                   "A semana aberta no editor será substituída. Se tiver itens, será salva uma cópia de segurança.\n\n"
                   f"Isto NÃO publica nem altera a programação no ar. Revise a proposta e depois toque em {guardar}.\n\nContinuar?"),
                parent=self.root):
            return False
        from generator_storage import backup_draft
        if self.items:
            backup_draft(self.payload())  # If the backup fails, the editor stays untouched.
        # Se reemplaza sólo la lista elegida; las otras listas se conservan.
        self.items = [item for item in self.items if item.lista != destino] + loaded
        if destino == 1 or not self.pending_series_progress:
            self.pending_series_progress = copy.deepcopy(data.get('series_progress') or [])
        self.current_file = None
        self.schedule_mode = mode
        self.next_activation_date = self.calculate_next_monday() if mode == 'next' else None
        # Las otras listas ya publicadas en ese destino se traen al editor: se ven y se conservan.
        self.completar_otras_listas()
        self.generated_draft_pending = True
        self.var_day.set(DAYS[0])
        self.refresh_all()
        modo, guardar = self.schedule_mode_name(), tr("save")
        self.set_status(tx(f"PROPUESTA SIN PUBLICAR · {modo} · Revisá y pulsá {guardar}",
                           f"UNPUBLISHED PROPOSAL · {modo} · Review and press {guardar}",
                           f"PROPOSTA NÃO PUBLICADA · {modo} · Revise e toque em {guardar}"))
        return True

    def publish_month_batch(self, semanas):
        """semanas: [{'semana':1,'payload':{...}}, ...] de 'Generar varias
        semanas'. La semana 1 se carga como propuesta de siempre (revisar y
        Guardar). Las semanas 2 en adelante NO pasan por el editor: se
        publican directo a la cola (posiciones 2, 3, 4...), con una sola
        confirmación acá. Devuelve True si se aplicó algo."""
        if not semanas:
            return False
        if not self.accept_generated_schedule(semanas[0]['payload'], "next"):
            return False  # el usuario no confirmó ni cargar la semana 1
        resto = semanas[1:]
        if not resto:
            return True
        lista = self.current_lista()
        if lista != 1:
            # Las semanas en cola son de la grilla principal: no se pisan con otra lista.
            messagebox.showinfo(
                tx("Varias semanas", "Several weeks", "Várias semanas"),
                tx(f"Se cargó la semana 1 en la LISTA {lista}. Las semanas en cola sólo existen para la LISTA 1, "
                   f"así que las otras {len(resto)} no se pusieron en cola.",
                   f"Week 1 was loaded into LIST {lista}. Queued weeks only exist for LIST 1, "
                   f"so the other {len(resto)} were not queued.",
                   f"A semana 1 foi carregada na LISTA {lista}. As semanas na fila só existem para a LISTA 1, "
                   f"então as outras {len(resto)} não foram para a fila."),
                parent=self.root)
            return True
        try:
            base_monday = self.calculate_next_monday() + timedelta(days=7)
            from generator_storage import backup_published
            for offset, item in enumerate(resto):
                posicion = offset + 2
                activation = base_monday + timedelta(days=7 * offset)
                payload = {
                    "format": "topopro-schedule", "version": 3,
                    "created_at": datetime.now().isoformat(timespec="seconds"),
                    "schedule_mode": f"queue{posicion}",
                    "activation_date": activation.isoformat(),
                    "vmix_url": self.var_vmix_url.get().strip(),
                    "series_progress": copy.deepcopy(item['payload'].get('series_progress', [])),
                    "days": item['payload']['days'],
                }
                target = queue_sync_file(posicion)
                backup_published(target)
                tmp = target.with_suffix(".json.tmp")
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(payload, fh, ensure_ascii=False, indent=2)
                    fh.flush(); os.fsync(fh.fileno())
                os.replace(tmp, target)
        except Exception as exc:
            messagebox.showerror(tx("Publicar semanas en cola", "Publish queued weeks", "Publicar semanas na fila"), str(exc), parent=self.root)
            return True  # la semana 1 sí se cargó; el resto quedó a medias
        messagebox.showinfo(
            tx("Publicado", "Published", "Publicado"),
            tx(f"Semana 1 cargada para revisar y publicar. {len(resto)} semana(s) más "
               "quedaron en cola, listas para activarse automáticamente una tras otra.",
               f"Week 1 loaded to review and publish. {len(resto)} more week(s) "
               "are queued, ready to activate automatically one after another.",
               f"Semana 1 carregada para revisar e publicar. Mais {len(resto)} semana(s) "
               "ficaram na fila, prontas para ativar automaticamente uma após a outra."),
            parent=self.root)
        return True

    def calculate_next_monday(self):
        today = datetime.now().date()
        days_ahead = (7 - today.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7
        return today + timedelta(days=days_ahead)

    def schedule_mode_name(self):
        if self.schedule_mode == "active":
            return tx("SEMANA ACTIVA", "ACTIVE WEEK", "SEMANA ATIVA")
        if self.schedule_mode == "next":
            return tx("PRÓXIMA SEMANA", "NEXT WEEK", "PRÓXIMA SEMANA")
        if str(self.schedule_mode).startswith("queue"):
            posicion = self.schedule_mode[5:]
            return tx(f"EN COLA (posición {posicion})", f"QUEUED (position {posicion})", f"NA FILA (posição {posicion})")
        return self.schedule_mode

    def new_schedule(self):
        if self.items and not messagebox.askyesno(
            tr("new"),
            tx("¿Descartar la programación no guardada?", "Discard the unsaved schedule?", "Descartar a programação não salva?")
        ):
            return

        activation = self.calculate_next_monday()
        fecha = activation.strftime('%d/%m/%Y')
        guardar = tr("save")
        if not messagebox.askyesno(
            tx("Próximo Schedule", "Next Schedule", "Próximo Schedule"),
            tx("Vas a trabajar en el PRÓXIMO SCHEDULE.\n\n"
               f"Se activará automáticamente el {fecha} a las 00:00, después del domingo.\n\n"
               f"{guardar} actualizará solamente la próxima semana y no tocará "
               "la programación que está al aire.\n\n¿Continuar?",
               "You are going to work on the NEXT SCHEDULE.\n\n"
               f"It will activate automatically on {fecha} at 00:00, after Sunday.\n\n"
               f"{guardar} will only update next week and will not touch "
               "the schedule on air.\n\nContinue?",
               "Você vai trabalhar no PRÓXIMO SCHEDULE.\n\n"
               f"Ele será ativado automaticamente em {fecha} às 00:00, depois do domingo.\n\n"
               f"{guardar} vai atualizar somente a próxima semana e não vai mexer "
               "na programação que está no ar.\n\nContinuar?")
        ):
            return

        self.items = []
        self.current_file = None
        self.generated_draft_pending = False
        self.pending_series_progress = []
        self.schedule_mode = "next"
        self.next_activation_date = activation
        self.refresh_all()
        self.set_status(tx(
            f"TRABAJANDO EN PRÓXIMA SEMANA · activación {fecha} 00:00",
            f"WORKING ON NEXT WEEK · activation {fecha} 00:00",
            f"TRABALHANDO NA PRÓXIMA SEMANA · ativação {fecha} 00:00",
        ))

    def payload(self):
        return {
            "format": "topopro-schedule",
            "version": 3,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "schedule_mode": self.schedule_mode,
            "activation_date": (
                self.next_activation_date.isoformat()
                if self.next_activation_date else None
            ),
            "vmix_url": self.var_vmix_url.get().strip(),
            "series_progress": copy.deepcopy(getattr(self, 'pending_series_progress', [])),
            # "days" es la LISTA 1 (la grilla principal): así Titles, Switch,
            # Core y los demás que leen este archivo siguen viendo lo mismo.
            "days": self.payload_days(1),
            # Listas 2-4 del Playout (salen en paralelo). Sólo las que tienen algo.
            "listas": {
                str(numero): self.payload_days(numero)
                for numero in LISTAS[1:]
                if any(candidate.lista == numero for candidate in self.items)
            },
        }

    def payload_days(self, lista):
        return {
            day: [
                {
                    "id": item.id,
                    "dia": item.day,
                    "lista": item.lista,
                    "hora_inicio": item.start_time,
                    "tipo": item.item_type,
                    "nombre": item.name,
                    # Ruta de esta PC (D:\...): Playout la pasa a \\IP\compartida\... sólo si el mezclador está en otra PC.
                    "path": ruta_local(item.path),
                    "duracion": item.duration,
                    "seek": item.seek,
                    "vmix_input": item.vmix_input,
                    "subtasks": copy.deepcopy(item.subtasks),
                    "metadata": copy.deepcopy(item.metadata),
                    # Cut es lo predeterminado: sólo se guarda si se eligió otra.
                    **({"transicion": item.transition, "transicion_ms": item.transition_ms}
                       if item.transition != "Cut" else {}),
                }
                for item in sorted(
                    [candidate for candidate in self.items if self.in_lane(candidate, day, lista)],
                    key=lambda candidate: candidate.start_seconds
                )
            ]
            for day in DAYS
        }

    def archivo_destino(self):
        if self.schedule_mode == "active":
            return LIVE_SYNC_FILE
        if self.schedule_mode == "next":
            return NEXT_SYNC_FILE
        if str(self.schedule_mode).startswith("queue"):
            return queue_sync_file(int(self.schedule_mode[5:]))
        raise ValueError(tx("Destino de programación inválido", "Invalid schedule target", "Destino de programação inválido")
                         + f": {self.schedule_mode}")

    def completar_otras_listas(self):
        """Cada Guardar reemplaza la semana entera de su destino. Las listas que
        no están en el editor se traen de lo ya publicado ahí, para que armar
        una lista no borre las otras. Devuelve las listas que se trajeron."""
        try:
            target = self.archivo_destino()
            if not target.is_file():
                return []
            with open(target, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if data.get("format") != "topopro-schedule":
                return []
        except Exception:
            return []
        en_editor = {item.lista for item in self.items}
        faltan = [n for n in LISTAS if n not in en_editor]
        traidos = items_de_payload(data, set(faltan))
        ids = {item.id for item in self.items}
        traidos = [item for item in traidos if item.id not in ids]
        self.items.extend(traidos)
        return sorted({item.lista for item in traidos})

    def publish_to_playout(self, payload):
        """
        Publica solamente cuando se pulsa Guardar.
        La semana activa y la próxima usan archivos separados.
        """
        target = self.archivo_destino()
        from generator_storage import backup_published
        backup_published(target)
        temporary = target.with_suffix(".json.tmp")

        with open(temporary, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())

        os.replace(temporary, target)
        return target

    def save_schedule(self):
        """
        Guarda directamente en ProgramData sin pedir ubicación.
        - Programación activa -> topopro_live_schedule.json
        - Próxima programación -> topopro_next_schedule.json
        """
        try:
            modo = self.schedule_mode_name()
            if self.generated_draft_pending and not messagebox.askyesno(
                tx("Publicar propuesta revisada", "Publish reviewed proposal", "Publicar proposta revisada"),
                tx(f"¿Guardar y publicar como {modo}?\nSe reemplazará la programación de ese destino.",
                   f"Save and publish as {modo}?\nThe schedule for that target will be replaced.",
                   f"Salvar e publicar como {modo}?\nA programação desse destino será substituída."),
                parent=self.root):
                return
            self.completar_otras_listas()   # no borrar las listas que no se tocaron
            payload = self.payload()
            target = self.publish_to_playout(payload)
            if getattr(self, 'pending_series_progress', []):
                from generator_storage import commit_series_progress
                commit_series_progress(self.pending_series_progress)
            self.current_file = str(target)
            self.generated_draft_pending = False
            self.pending_series_progress = []

            updated_at = datetime.now().strftime("%H:%M:%S")
            mode_name = self.schedule_mode_name()
            activation_text = ""

            if self.schedule_mode == "next" and self.next_activation_date:
                activation_text = (
                    "\n" + tx("Activación automática", "Automatic activation", "Ativação automática")
                    + f": {self.next_activation_date.strftime('%d/%m/%Y')} 00:00"
                )

            self.set_status(tx(
                f"Guardado automático: {target} | {mode_name} actualizada: {updated_at}",
                f"Autosaved: {target} | {mode_name} updated: {updated_at}",
                f"Salvo automaticamente: {target} | {mode_name} atualizada: {updated_at}",
            ))

            messagebox.showinfo(
                tx("Guardado y sincronizado", "Saved and synced", "Salvo e sincronizado"),
                tx("Schedule guardado correctamente.\n\n"
                   f"Destino: {mode_name}\nActualizado: {updated_at}{activation_text}\nArchivo:\n{target}",
                   "Schedule saved successfully.\n\n"
                   f"Target: {mode_name}\nUpdated: {updated_at}{activation_text}\nFile:\n{target}",
                   "Schedule salvo com sucesso.\n\n"
                   f"Destino: {mode_name}\nAtualizado: {updated_at}{activation_text}\nArquivo:\n{target}")
            )

        except Exception as exc:
            messagebox.showerror(
                tx("Error al guardar", "Error while saving", "Erro ao salvar"),
                tx("No se pudo guardar o sincronizar:", "Could not save or sync:", "Não foi possível salvar ou sincronizar:") + f"\n{exc}"
            )
    def open_schedule(self):
        path = filedialog.askopenfilename(title=tx("Abrir Schedule", "Open Schedule", "Abrir Schedule"),
                                          filetypes=[("TopoPro Schedule JSON", "*.json"), (tx("Todos", "All", "Todos"), "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if data.get("format") != "topopro-schedule":
                raise ValueError(tx("El archivo no es un Schedule válido", "The file is not a valid Schedule",
                                    "O arquivo não é um Schedule válido"))

            loaded_mode = str(data.get("schedule_mode") or "active").lower()
            self.schedule_mode = "next" if loaded_mode == "next" else "active"
            self.next_activation_date = None

            if self.schedule_mode == "next":
                try:
                    self.next_activation_date = datetime.strptime(
                        str(data.get("activation_date") or ""),
                        "%Y-%m-%d"
                    ).date()
                except Exception:
                    self.next_activation_date = self.calculate_next_monday()

            loaded = items_de_payload(data)
            self.items = loaded
            self.pending_series_progress = copy.deepcopy(data.get('series_progress') or [])
            self.generated_draft_pending = False
            self.current_file = path
            self.refresh_all()
            n, modo = len(loaded), self.schedule_mode_name()
            self.set_status(tx(f"Abierto: {path} | {n} elemento(s) | {modo}", f"Opened: {path} | {n} item(s) | {modo}",
                               f"Aberto: {path} | {n} item(ns) | {modo}"))
        except Exception as exc:
            messagebox.showerror(tx("Error", "Error", "Erro"),
                                 tx("No se pudo abrir:", "Could not open it:", "Não foi possível abrir:") + f"\n{exc}")

    def export_excel(self):
        if not OPENPYXL_AVAILABLE:
            messagebox.showerror(tr("export_excel"), tx("Falta openpyxl.\nInstalalo con:\npip install openpyxl",
                                                        "openpyxl is missing.\nInstall it with:\npip install openpyxl",
                                                        "Falta o openpyxl.\nInstale com:\npip install openpyxl"))
            return
        try:
            dia_guardar = internal_day(self.combo_dia.get())
        except Exception:
            dia_guardar = "schedule"
        nombre_seguro = str(dia_guardar).strip().lower().replace(" ", "_") or "schedule"
        path = filedialog.asksaveasfilename(
            title=tr("export_excel"), defaultextension=".xlsx", initialfile=f"{nombre_seguro}.xlsx",
            filetypes=[("Excel", "*.xlsx")])
        if not path:
            return
        wb = Workbook(); ws = wb.active; ws.title = "Schedule"
        ws.append(["Día", "Hora Inicio", "Tipo", "Nombre", "Ruta", "Duración", "Seek", "Input vMix"])
        for day in DAYS:
            for item in sorted([x for x in self.items if x.day == day], key=lambda x: x.start_seconds):
                ws.append([item.day, item.start_time, item.item_type, item.name, item.path, item.duration, item.seek, item.vmix_input])
        wb.save(path)
        messagebox.showinfo(tr("export_excel"), tx("Excel generado correctamente.", "Excel file created successfully.",
                                                   "Excel gerado com sucesso."))


def main():
    root = TkinterDnD.Tk() if DND_AVAILABLE else tk.Tk()
    app = ScheduleApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

# >>> TopoPro build metadata >>>
# Metadatos de build. No modificar: el arranque valida integridad.
try:
    from topopro_watermark import _KEEP as _TP_BUILD, build_profile as _tp_profile  # noqa
except Exception:  # pragma: no cover
    _TP_BUILD = None
    _tp_profile = None
_TP_RENDER_PROFILE = "13e1a47e614e6f366d41094c683741a5"  # perfil de render por defecto
# <<< TopoPro build metadata <<<
