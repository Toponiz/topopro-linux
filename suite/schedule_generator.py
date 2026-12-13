"""Generador semanal compatible con TopoPro Schedule JSON versión 3."""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import subprocess
import sys
import uuid
import threading
import queue
import time
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from generator_storage import GENERATOR_DIR, SETTINGS_FILE, load_settings, atomic_json
from generator_theme import (setup_styles, dark_check, dark_entry, dark_spinbox, fit_to_screen, BG, CARD,
                             FIELD, BORDER, TEXT, MUTED, ACCENT)
from schedule_setup import (LibraryDialog, LivesDialog, FixedMoviesDialog, SeriesDialog,
                            duration_seconds, duration_text, duration_value,
                            is_auto_breaks, event_break_plan, break_list, series_slots)
from schedule_breaks import manual_span, nth_break, plan_breaks
from subtask_templates import default_templates, apply_templates, TemplatesDialog
from topopro_transitions import TRANSITION_LABELS, DEFAULT_TRANSITION_MS, clean_transition, clean_transition_ms
from topopro_widgets import area_desplazable


DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
MEDIA_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".mxf", ".mpg", ".mpeg", ".ts", ".m2ts", ".wmv", ".webm"}

LANG_FILE = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro" / "config.json"
GENERATOR_TEXTS = {
    "es": {
        "title":"Generar programación", "subtitle":"Armá tu semana. Revisala en el editor antes de publicar.",
        "steps":"01  Configurar    /    02  Generar    /    03  Revisar", "folders":"Contenido y carpetas",
        "folders_sub":"Agregá archivos locales o rutas compartidas de tu red.", "programs":"Programas y películas",
        "ads":"Tandas y publicidades", "fillers":"Relleno de bloques", "add":"+ Agregar", "library":"Biblioteca de carpetas",
        "analysis_tool":"Herramienta de análisis · ffprobe (detección automática)", "browse":"Buscar", "week":"Estructura de la semana",
        "week_sub":"Definí los bloques y el destino de la propuesta.", "program_min":"Programa · min o mm:ss", "ad_min":"Tanda · min o mm:ss",
        "save_target":"Destino al guardar", "next_week":"Próxima semana", "active_week":"Semana activa",
        "lives":"{n} vivo(s) configurado(s)", "configure_lives":"Configurar vivos", "fixed":"{n} película(s) fijada(s)",
        "fixed_movies":"Películas fijadas", "series":"{n} serie(s) programada(s)", "scheduled_series":"Series programadas", "templates":"Plantillas de títulos y subtareas", "summary":"Resumen semanal",
        "preview":"7 días  ·  Vista previa sin publicar", "day":"DÍA", "items":"ELEMENTOS", "programs_col":"PROGRAMAS",
        "ads_col":"TANDAS", "lives_col":"VIVOS", "start":"INICIO", "end":"FIN",
        "empty":"Tu semana aparecerá acá después de analizar los archivos.", "ready":"Listo para comenzar. Configurá tus carpetas y generá una propuesta.",
        "generate":"1. Analizar y generar", "cancel":"Cancelar", "subtasks":"Ver subtareas", "load_editor":"2. Cargar en el editor  →",
        "no_media":"No se encontraron archivos utilizables en todas las categorías.",
        "generate_month":"Generar varias semanas", "weeks_prompt_title":"Varias semanas",
        "weeks_prompt_message":"¿Cuántas semanas querés generar? (1 mes = 4)",
        "month_done":"Listo: {weeks} semana(s) generadas. La semana 1 ya está cargada en el editor para revisar y publicar.",
        "month_export_title":"Elegí dónde guardar las semanas 2 en adelante",
        "month_exported":"Semana 1 cargada en el editor. Las demás se guardaron como Excel en: {folder}",
        "month_export_skip":"Semana 1 cargada en el editor. No se guardaron las demás (eran la única semana pedida).",
        "publish_batch_title":"Publicar varias semanas",
        "publish_batch_message":"La semana 1 se carga para revisar y publicar como siempre. Las demás se pueden publicar directo en la cola de Playout, sin pasar por el editor.\n\n¿Publicar así, o preferís solo exportarlas a Excel para revisarlas antes?\n\nSí = publicar en cola. No = solo exportar a Excel.",
        "break_open":"Apertura de cada tanda (opcional)", "break_close":"Cierre de cada tanda (opcional)",
        "choose_file":"Elegir", "clear":"Quitar",
        "transitions":"Transiciones de entrada", "tr_program":"Programas", "tr_ads":"Avisos",
        "tr_bumpers":"Apertura / cierre", "tr_live":"Vivos",
        "music":"Relleno musical", "music_enable":"Llenar los tiempos libres con clips musicales y tandas",
        "music_hint":"Clips enteros, sin cortes. Programas y Relleno pueden quedar vacías.",
        "music_dir":"Clips musicales", "music_block":"Clips entre tandas · min o mm:ss",
        "music_order":"Orden de los clips", "order_alpha":"Numerado / alfabético",
        "order_shuffle":"Mezclado sin repetir artista", "artist_gap":"Sin repetir artista en los últimos",
        "clips":"clips",
        "no_media_music":"Con el relleno musical activo hacen falta clips musicales y tandas utilizables.",
        "bad_durations":"Las duraciones deben ser positivas (minutos o mm:ss).",
        "grid_auto":"Calcular tandas automáticamente (bloques de grilla)", "grid_slot":"Bloque de grilla · min o mm:ss", "grid_breaks":"Tandas por bloque", "grid_min":"Tanda mínima (opcional)", "grid_max":"Tanda máxima (opcional)", "grid_hint":"Cada programa ocupa su bloque y TopoPro reparte las tandas al segundo. Lo que pase la tanda máxima se completa con relleno.",
        "weather_fill":"No cortar programas: rellenar con el mapa de clima",
        "weather_fill_hint":"Si un programa no llega a terminar antes de un evento fijado o de la medianoche, no se empieza: ese tiempo sale con el mapa de clima de Titles (con un video de relleno de fondo).",
    },
    "en": {
        "title":"Generate schedule", "subtitle":"Build your week. Review it in the editor before publishing.",
        "steps":"01  Configure    /    02  Generate    /    03  Review", "folders":"Content and folders",
        "folders_sub":"Add local files or shared network paths.", "programs":"Programs and movies", "ads":"Breaks and commercials",
        "fillers":"Block fillers", "add":"+ Add", "library":"Folder library", "analysis_tool":"Analysis tool · ffprobe (automatic detection)",
        "browse":"Browse", "week":"Week structure", "week_sub":"Define the blocks and proposal destination.",
        "program_min":"Program · min or mm:ss", "ad_min":"Break · min or mm:ss", "save_target":"Save destination", "next_week":"Next week",
        "active_week":"Active week", "lives":"{n} live event(s) configured", "configure_lives":"Configure live events",
        "fixed":"{n} fixed movie(s)", "fixed_movies":"Fixed movies", "series":"{n} scheduled series", "scheduled_series":"Scheduled series", "templates":"Title and subtask templates",
        "summary":"Weekly summary", "preview":"7 days  ·  Unpublished preview", "day":"DAY", "items":"ITEMS",
        "programs_col":"PROGRAMS", "ads_col":"BREAKS", "lives_col":"LIVE", "start":"START", "end":"END",
        "empty":"Your week will appear here after the files are analyzed.", "ready":"Ready. Configure the folders and generate a proposal.",
        "generate":"1. Analyze and generate", "cancel":"Cancel", "subtasks":"View subtasks", "load_editor":"2. Load in editor  →",
        "no_media":"No usable files were found in all required categories.",
        "generate_month":"Generate several weeks", "weeks_prompt_title":"Several weeks",
        "weeks_prompt_message":"How many weeks do you want to generate? (1 month = 4)",
        "month_done":"Done: {weeks} week(s) generated. Week 1 is already loaded in the editor to review and publish.",
        "month_export_title":"Choose where to save weeks 2 onward",
        "month_exported":"Week 1 loaded in the editor. The rest were saved as Excel files in: {folder}",
        "month_export_skip":"Week 1 loaded in the editor. Nothing else to save (only one week was requested).",
        "publish_batch_title":"Publish several weeks",
        "publish_batch_message":"Week 1 loads for review and publishing as usual. The rest can be published straight to Playout's queue, skipping the editor.\n\nPublish that way, or would you rather just export them to Excel to review first?\n\nYes = publish to queue. No = export to Excel only.",
        "break_open":"Opening of every break (optional)", "break_close":"Closing of every break (optional)",
        "choose_file":"Choose", "clear":"Remove",
        "transitions":"Entry transitions", "tr_program":"Programs", "tr_ads":"Commercials",
        "tr_bumpers":"Break open / close", "tr_live":"Live",
        "music":"Music fill", "music_enable":"Fill the free time with music clips and breaks",
        "music_hint":"Whole clips, never cut. Programs and Fillers can stay empty.",
        "music_dir":"Music clips", "music_block":"Clips between breaks · min or mm:ss",
        "music_order":"Clip order", "order_alpha":"Numbered / alphabetical",
        "order_shuffle":"Shuffled, no repeated artist", "artist_gap":"No repeated artist within the last",
        "clips":"clips",
        "no_media_music":"With music fill on, usable music clips and breaks are required.",
        "bad_durations":"Durations must be positive (minutes or mm:ss).",
        "grid_auto":"Calculate breaks automatically (grid blocks)", "grid_slot":"Grid block · min or mm:ss", "grid_breaks":"Breaks per block", "grid_min":"Minimum break (optional)", "grid_max":"Maximum break (optional)", "grid_hint":"Each program takes its own block and TopoPro splits the breaks to the second. Anything over the maximum break is filled with filler.",
        "weather_fill":"Never cut programs: fill with the weather map",
        "weather_fill_hint":"If a program can't finish before a fixed event or midnight, it doesn't start: that time goes to the Titles weather map (with a filler video underneath).",
    },
    "pt": {
        "title":"Gerar programação", "subtitle":"Monte sua semana. Revise no editor antes de publicar.",
        "steps":"01  Configurar    /    02  Gerar    /    03  Revisar", "folders":"Conteúdo e pastas",
        "folders_sub":"Adicione arquivos locais ou caminhos compartilhados da rede.", "programs":"Programas e filmes",
        "ads":"Intervalos e publicidades", "fillers":"Preenchimento de blocos", "add":"+ Adicionar", "library":"Biblioteca de pastas",
        "analysis_tool":"Ferramenta de análise · ffprobe (detecção automática)", "browse":"Procurar", "week":"Estrutura da semana",
        "week_sub":"Defina os blocos e o destino da proposta.", "program_min":"Programa · min ou mm:ss", "ad_min":"Intervalo · min ou mm:ss",
        "save_target":"Destino ao salvar", "next_week":"Próxima semana", "active_week":"Semana ativa",
        "lives":"{n} evento(s) ao vivo configurado(s)", "configure_lives":"Configurar ao vivo", "fixed":"{n} filme(s) fixado(s)",
        "fixed_movies":"Filmes fixados", "series":"{n} série(s) programada(s)", "scheduled_series":"Séries programadas", "templates":"Modelos de títulos e subtarefas", "summary":"Resumo semanal",
        "preview":"7 dias  ·  Prévia não publicada", "day":"DIA", "items":"ITENS", "programs_col":"PROGRAMAS",
        "ads_col":"INTERVALOS", "lives_col":"AO VIVO", "start":"INÍCIO", "end":"FIM",
        "empty":"Sua semana aparecerá aqui após analisar os arquivos.", "ready":"Pronto. Configure as pastas e gere uma proposta.",
        "generate":"1. Analisar e gerar", "cancel":"Cancelar", "subtasks":"Ver subtarefas", "load_editor":"2. Carregar no editor  →",
        "no_media":"Não foram encontrados arquivos utilizáveis em todas as categorias.",
        "generate_month":"Gerar várias semanas", "weeks_prompt_title":"Várias semanas",
        "weeks_prompt_message":"Quantas semanas você quer gerar? (1 mês = 4)",
        "month_done":"Pronto: {weeks} semana(s) geradas. A semana 1 já está carregada no editor para revisar e publicar.",
        "month_export_title":"Escolha onde salvar as semanas 2 em diante",
        "month_exported":"Semana 1 carregada no editor. As demais foram salvas como Excel em: {folder}",
        "month_export_skip":"Semana 1 carregada no editor. Nada mais para salvar (só uma semana foi pedida).",
        "publish_batch_title":"Publicar várias semanas",
        "publish_batch_message":"A semana 1 é carregada para revisar e publicar como sempre. As demais podem ser publicadas direto na fila do Playout, sem passar pelo editor.\n\nPublicar assim, ou prefere só exportar para Excel para revisar antes?\n\nSim = publicar na fila. Não = só exportar para Excel.",
        "break_open":"Abertura de cada intervalo (opcional)", "break_close":"Encerramento de cada intervalo (opcional)",
        "choose_file":"Escolher", "clear":"Remover",
        "transitions":"Transições de entrada", "tr_program":"Programas", "tr_ads":"Anúncios",
        "tr_bumpers":"Abertura / encerramento", "tr_live":"Ao vivo",
        "music":"Preenchimento musical", "music_enable":"Preencher o tempo livre com clipes musicais e intervalos",
        "music_hint":"Clipes inteiros, sem cortes. Programas e Preenchimento podem ficar vazias.",
        "music_dir":"Clipes musicais", "music_block":"Clipes entre intervalos · min ou mm:ss",
        "music_order":"Ordem dos clipes", "order_alpha":"Numerada / alfabética",
        "order_shuffle":"Misturada sem repetir artista", "artist_gap":"Sem repetir artista nos últimos",
        "clips":"clipes",
        "no_media_music":"Com o preenchimento musical ativo são necessários clipes musicais e intervalos utilizáveis.",
        "bad_durations":"As durações devem ser positivas (minutos ou mm:ss).",
        "grid_auto":"Calcular intervalos automaticamente (blocos da grade)", "grid_slot":"Bloco da grade · min ou mm:ss", "grid_breaks":"Intervalos por bloco", "grid_min":"Intervalo mínimo (opcional)", "grid_max":"Intervalo máximo (opcional)", "grid_hint":"Cada programa ocupa seu bloco e o TopoPro distribui os intervalos ao segundo. O que passar do intervalo máximo é completado com preenchimento.",
        "weather_fill":"Não cortar programas: preencher com o mapa do tempo",
        "weather_fill_hint":"Se um programa não consegue terminar antes de um evento fixado ou da meia-noite, ele não começa: esse tempo vai para o mapa do tempo do Titles (com um vídeo de preenchimento ao fundo).",
    },
}

def generator_language():
    try:
        value = json.loads(LANG_FILE.read_text(encoding="utf-8")).get("language", "es")
        return value if value in GENERATOR_TEXTS else "es"
    except Exception:
        return "es"

GENERATOR_LANGUAGE = generator_language()

def gt(key, **values):
    return GENERATOR_TEXTS[GENERATOR_LANGUAGE].get(key, key).format(**values)

def gm(es, en, pt):
    """Mensaje armado en el momento (errores, avisos, progreso) en el idioma de la suite."""
    return {"es": es, "en": en, "pt": pt}.get(GENERATOR_LANGUAGE, es)

DAY_LABELS = {
    "es": dict(zip(DAYS, DAYS)),
    "en": dict(zip(DAYS, ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])),
    "pt": dict(zip(DAYS, ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo"])),
}

def display_day(day):
    return DAY_LABELS[GENERATOR_LANGUAGE].get(day, day)
def load_generator_settings() -> dict:
    return load_settings()


def save_generator_settings(values: dict) -> None:
    atomic_json(SETTINGS_FILE, values)


def hms_to_seconds(value: str) -> int:
    parts = value.strip().split(":")
    if len(parts) == 2:
        parts.append("00")
    if len(parts) != 3:
        raise ValueError(gm("Usá HH:MM o HH:MM:SS.", "Use HH:MM or HH:MM:SS.", "Use HH:MM ou HH:MM:SS."))
    h, m, s = (int(part) for part in parts)
    if h < 0 or not 0 <= m <= 59 or not 0 <= s <= 59:
        raise ValueError(gm("Horario inválido.", "Invalid time.", "Horário inválido."))
    return h * 3600 + m * 60 + s


def seconds_to_hms(value: int) -> str:
    value = max(0, int(value))
    h, rem = divmod(value, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _valid_ffprobe(candidate) -> str:
    """Valida la copia antes de usarla; evita WinError 193 por archivos viejos."""
    if not candidate:
        return ""
    path = Path(candidate)
    if not path.is_file():
        return ""
    try:
        result = subprocess.run(
            [str(path), "-version"], capture_output=True, text=True,
            timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return str(path) if result.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def find_ffprobe(explicit: str = "") -> str:
    checked = _valid_ffprobe(explicit)
    if checked:
        return checked
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    candidates = [
        base / "bin" / "ffprobe.exe",
        base / "bin" / "ffprobe",
        base / "ffprobe.exe", base / "ffprobe",
        base / "ffmpeg" / "bin" / "ffprobe.exe",
        base.parent / "ffmpeg" / "bin" / "ffprobe.exe",
        base.parent / "bin" / "ffprobe.exe",
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "TopoPro" / "bin" / "ffprobe.exe",
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "TopoPro" / "ffmpeg" / "bin" / "ffprobe.exe",
    ]
    for candidate in candidates:
        checked = _valid_ffprobe(candidate)
        if checked:
            return checked
    return _valid_ffprobe(shutil.which("ffprobe") or shutil.which("ffprobe.exe"))


class AnalysisCancelled(Exception):
    pass


def check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise AnalysisCancelled()


TAG_KEYS = {"artist": ("artist", "album_artist", "albumartist", "performer"), "title": ("title",)}


def media_tags(info: dict) -> dict:
    """Artista y título de las etiquetas del archivo (las de sus propiedades), si las tiene."""
    found = {}
    sources = [(info.get("format") or {}).get("tags") or {}]
    sources += [stream.get("tags") or {} for stream in info.get("streams") or []]
    for wanted, keys in TAG_KEYS.items():
        for tags in sources:
            lowered = {str(key).lower(): str(value) for key, value in tags.items()}
            value = next((" ".join(lowered[key].split()) for key in keys if lowered.get(key, "").strip()), "")
            if value:
                found[wanted] = value
                break
    return found


def probe_duration(path: Path, ffprobe: str, cancel=None, tags=None) -> int:
    """Duración en segundos. Si se pasa `tags` (un dict), en la misma lectura deja
    ahí el artista y el título que tenga el archivo en sus etiquetas."""
    check_cancel(cancel)
    entries = "format=duration:format_tags:stream_tags" if tags is not None else "format=duration"
    process = subprocess.Popen(
        [ffprobe, "-v", "error", "-show_entries", entries, "-of", "json", str(path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    started = time.monotonic()
    try:
        while True:
            check_cancel(cancel)
            if time.monotonic() - started > 45:
                raise RuntimeError(gm("ffprobe superó 45 segundos; revisá el archivo o la red",
                                       "ffprobe took over 45 seconds; check the file or the network",
                                       "o ffprobe passou de 45 segundos; verifique o arquivo ou a rede"))
            try:
                stdout, stderr = process.communicate(timeout=0.1)
                break
            except subprocess.TimeoutExpired:
                continue
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
    if process.returncode != 0:
        raise RuntimeError((stderr or gm("No se pudo leer la duración", "Could not read the duration",
                                         "Não foi possível ler a duração")).strip())
    info = json.loads(stdout or "{}")
    duration = int(round(float((info.get("format") or {}).get("duration") or 0)))
    if duration <= 0:
        raise RuntimeError(gm("Duración inválida", "Invalid duration", "Duração inválida"))
    if tags is not None:
        tags.update(media_tags(info))
    return duration


@dataclass
class Media:
    path: str
    name: str
    duration: int
    artist: str = ""     # etiquetas del archivo (vacías si no las tiene)
    title: str = ""


def scan_media(folder: str, ffprobe: str, cancel=None, progress=None) -> tuple[list[Media], list[str]]:
    report = progress or (lambda message: None)
    check_cancel(cancel)
    report(gm(f"Buscando archivos en: {folder}", f"Looking for files in: {folder}", f"Procurando arquivos em: {folder}"))
    root = Path(folder)
    if not root.is_dir():
        raise ValueError(gm(f"La carpeta no existe o no es accesible: {folder}",
                             f"The folder does not exist or cannot be accessed: {folder}",
                             f"A pasta não existe ou não está acessível: {folder}"))
    files, errors = [], []
    def walk_error(error):
        errors.append(gm(f"No se pudo leer una carpeta: {error}", f"Could not read a folder: {error}",
                          f"Não foi possível ler uma pasta: {error}"))
    for directory, _, names in os.walk(root, onerror=walk_error):
        check_cancel(cancel)
        report(gm(f"Explorando: {directory}", f"Exploring: {directory}", f"Explorando: {directory}"))
        for name in names:
            if Path(name).suffix.lower() in MEDIA_EXTENSIONS:
                files.append(Path(directory) / name)
    files.sort(key=lambda path: str(path).lower())
    media = []
    for index, path in enumerate(files, 1):
        check_cancel(cancel)
        report(gm(f"Analizando {index}/{len(files)}: {path}", f"Analyzing {index}/{len(files)}: {path}",
                   f"Analisando {index}/{len(files)}: {path}"))
        try:
            tags = {}
            duration = probe_duration(path, ffprobe, cancel, tags)
            media.append(Media(str(path), path.stem, duration, tags.get("artist", ""), tags.get("title", "")))
        except AnalysisCancelled:
            raise
        except Exception as exc:
            errors.append(f"{path.name}: {exc}")
    check_cancel(cancel)
    return media, errors


def scan_media_folders(value: str, ffprobe: str, cancel=None, progress=None) -> tuple[list[Media], list[str]]:
    folders = list(dict.fromkeys(part.strip() for part in value.split("|") if part.strip()))
    if not folders:
        raise ValueError(gm("No seleccionaste ninguna carpeta.", "No folder was selected.", "Nenhuma pasta foi selecionada."))
    all_media, all_errors = [], []
    for folder in folders:
        check_cancel(cancel)
        media, errors = scan_media(folder, ffprobe, cancel, progress)
        all_media.extend(media)
        all_errors.extend(errors)
    return all_media, all_errors


def _resolve_request_media(request, cancel, progress):
    """Todo lo que hace falta antes de poder llamar a build_week/build_month:
    escanear carpetas, calcular duraciones reales, resolver tandas de cada
    evento. Separado de analyze_request para que generar varias semanas
    (build_month) no tenga que repetir ni divergir de esta lógica."""
    ffprobe = find_ffprobe(request['ffprobe'])
    if not ffprobe:
        raise ValueError(gm("No encontré ffprobe.exe. Seleccionalo desde la carpeta de TopoPro/FFmpeg.",
                             "ffprobe.exe was not found. Select it from the TopoPro/FFmpeg folder.",
                             "ffprobe.exe não foi encontrado. Selecione-o na pasta do TopoPro/FFmpeg."))
    music_mode = bool(request.get('music_enabled'))
    music, music_errors = [], []
    if music_mode:
        # Relleno musical: los huecos entre eventos fijados se llenan con clips y
        # tandas, así que Programas y Relleno no hacen falta (ni se escanean).
        content, content_errors, fillers, filler_errors = [], [], [], []
        if str(request.get('music_dir') or '').strip():
            music, music_errors = scan_media_folders(request['music_dir'], ffprobe, cancel, progress)
    else:
        content, content_errors = scan_media_folders(request['content_dir'], ffprobe, cancel, progress)
        fillers, filler_errors = scan_media_folders(request['filler_dir'], ffprobe, cancel, progress)
    ads, ad_errors = scan_media_folders(request['ads_dir'], ffprobe, cancel, progress)
    if music_mode and (not music or not ads):
        missing = []
        if not music:
            missing.append(f"{gt('music_dir')}: {request.get('music_dir') or '—'}")
        if not ads:
            missing.append(f"{gt('ads')}: {request['ads_dir']}")
        details = (music_errors + ad_errors)[:5]
        message = gt("no_media_music") + "\n\n" + "\n".join(missing)
        if details:
            message += "\n\n" + "\n".join(details)
        raise ValueError(message)
    if not music_mode and (not content or not ads or not fillers):
        missing = []
        if not content:
            missing.append(f"{gt('programs')}: {request['content_dir']}")
        if not ads:
            missing.append(f"{gt('ads')}: {request['ads_dir']}")
        if not fillers:
            missing.append(f"{gt('fillers')}: {request['filler_dir']}")
        details = (content_errors + ad_errors + filler_errors)[:5]
        message = gt("no_media") + "\n\n" + "\n".join(missing)
        if details:
            message += "\n\n" + "\n".join(details)
        raise ValueError(message)
    event_errors = []
    lives = deepcopy(request['lives'])
    fixed_movies = deepcopy(request.get('fixed_movies') or [])
    scheduled_series = deepcopy(request.get('scheduled_series') or [])
    ad_cache = {}
    for event in lives + fixed_movies + scheduled_series:
        check_cancel(cancel)
        if event.get('has_breaks'):
            folder = str(event.get('ads_dir') or '').strip()
            if not folder:
                raise ValueError(gm(f"{event.get('name') or 'Evento'}: seleccioná la carpeta de tandas.",
                                     f"{event.get('name') or 'Event'}: select the breaks folder.",
                                     f"{event.get('name') or 'Evento'}: selecione a pasta de intervalos."))
            if folder not in ad_cache:
                ad_cache[folder] = scan_media_folders(folder, ffprobe, cancel, progress)
            event['_ads_media'], errors = ad_cache[folder]
            event_errors.extend(errors)
            if not event['_ads_media']:
                raise ValueError(gm(f"{event.get('name') or 'Evento'}: la carpeta de tandas no tiene archivos utilizables.",
                                     f"{event.get('name') or 'Event'}: the breaks folder has no usable files.",
                                     f"{event.get('name') or 'Evento'}: a pasta de intervalos não tem arquivos utilizáveis."))
        else:
            event['_ads_media'] = []
    for event in fixed_movies:
        path = Path(str(event.get('path') or ''))
        if not path.is_file():
            raise ValueError(gm(f"Película fijada no accesible: {path}", f"Fixed movie not accessible: {path}",
                                 f"Filme fixado não acessível: {path}"))
        progress(gm(f"Analizando película fijada: {path.name}", f"Analyzing fixed movie: {path.name}",
                     f"Analisando filme fixado: {path.name}"))
        event['duration'] = probe_duration(path, ffprobe, cancel)
        event['name'] = str(event.get('name') or path.stem)
    for serie in scheduled_series:
        folder = str(serie.get('folder') or '').strip()
        episodes, errors = scan_media(folder, ffprobe, cancel, progress)
        event_errors.extend(errors)
        if not episodes:
            raise ValueError(gm(f"Serie sin capítulos utilizables: {serie.get('name') or folder}",
                                 f"Series with no usable episodes: {serie.get('name') or folder}",
                                 f"Série sem episódios utilizáveis: {serie.get('name') or folder}"))
        serie['_episodes'] = episodes
        serie['name'] = str(serie.get('name') or Path(folder).name)
    bumpers = []
    for key, caption in (("ads_open", gm("Apertura de tanda", "Break opening", "Abertura do intervalo")),
                         ("ads_close", gm("Cierre de tanda", "Break closing", "Encerramento do intervalo"))):
        text = str(request.get(key) or "").strip()
        if not text:
            bumpers.append(None)
            continue
        path = Path(text)
        if not path.is_file():
            raise ValueError(gm(f"{caption}: no se encuentra el archivo {path}", f"{caption}: file not found {path}",
                                 f"{caption}: arquivo não encontrado {path}"))
        progress(gm(f"Analizando {caption.lower()}: {path.name}", f"Analyzing {caption.lower()}: {path.name}",
                     f"Analisando {caption.lower()}: {path.name}"))
        bumpers.append(Media(path=str(path), name=path.stem, duration=probe_duration(path, ffprobe, cancel)))
    errors = content_errors + ad_errors + filler_errors + music_errors + event_errors
    return content, ads, fillers, lives, fixed_movies, scheduled_series, errors, tuple(bumpers), music


def _music_options(request, music) -> dict:
    """Argumentos de build_week/build_month para el relleno musical (vacío si no está activo)."""
    if not request.get('music_enabled'):
        return {}
    return dict(music=music, music_seconds=duration_seconds(request.get('music_block'), 15),
                music_order=str(request.get('music_order') or 'alpha'),
                artist_gap=int(request.get('artist_gap') if request.get('artist_gap') is not None else 3))


def grid_auto_options(request) -> dict | None:
    """Pedido → opciones de la grilla automática (None si el tilde está apagado)."""
    if not request.get('grid_auto'):
        return None
    try:
        breaks = int(str(request.get('grid_breaks') if request.get('grid_breaks') not in (None, '') else 3).strip())
    except ValueError:
        raise ValueError(gm("La cantidad de tandas tiene que ser un número entero.",
                            "The number of breaks must be a whole number.",
                            "A quantidade de intervalos deve ser um número inteiro."))
    return {"slot": duration_seconds(request.get('grid_slot'), 60), "breaks": breaks,
            "min_break": duration_seconds(request.get('grid_min'), 0),
            "max_break": duration_seconds(request.get('grid_max'), 0)}


def _request_seconds(request) -> tuple[int, int]:
    return duration_seconds(request['content_minutes'], 24), duration_seconds(request['ad_minutes'], 3)


def analyze_request(request, cancel, progress):
    """Worker only: no Tk access and no writes/publication."""
    content, ads, fillers, lives, fixed_movies, scheduled_series, errors, bumpers, music = \
        _resolve_request_media(request, cancel, progress)
    check_cancel(cancel)
    progress(gm("Generando los siete días y sus subtareas…", "Generating the seven days and their subtasks…",
                 "Gerando os sete dias e suas subtarefas…"))
    content_seconds, ad_seconds = _request_seconds(request)
    payload = build_week(content, ads, content_seconds, ad_seconds,
                         lives, request['vmix_url'], fillers, fixed_movies, scheduled_series,
                         break_bumpers=bumpers, grid_auto=grid_auto_options(request),
                         weather_fill=bool(request.get('weather_fill')), **_music_options(request, music))
    apply_transitions(payload, request.get('transitions'))
    check_cancel(cancel)
    payload, warnings = apply_templates(payload, request['templates'])
    check_cancel(cancel)
    return payload, errors + warnings


def analyze_month_request(request, weeks, cancel, progress):
    """Igual que analyze_request, pero genera varias semanas seguidas con
    build_month. No aplica plantillas de título (eso queda para cuando cada
    semana se publique de verdad, semana por semana, desde el editor)."""
    content, ads, fillers, lives, fixed_movies, scheduled_series, errors, bumpers, music = \
        _resolve_request_media(request, cancel, progress)
    check_cancel(cancel)
    progress(gm(f"Generando {weeks} semana(s)…", f"Generating {weeks} week(s)…", f"Gerando {weeks} semana(s)…"))
    content_seconds, ad_seconds = _request_seconds(request)
    semanas = build_month(weeks, content, ads, content_seconds, ad_seconds,
                          lives, request['vmix_url'], fillers, fixed_movies, scheduled_series,
                          break_bumpers=bumpers, grid_auto=grid_auto_options(request),
                          weather_fill=bool(request.get('weather_fill')), **_music_options(request, music))
    for semana in semanas:
        apply_transitions(semana["payload"], request.get('transitions'))
    check_cancel(cancel)
    return semanas, errors


def analysis_worker(request, cancel, results, progress):
    try:
        payload, warnings = analyze_request(request, cancel, progress)
        check_cancel(cancel)
        results.put(('done', (payload, warnings)))
    except AnalysisCancelled:
        results.put(('cancelled', None))
    except Exception as exc:
        results.put(('error', str(exc)))


def month_worker(request, weeks, cancel, results, progress):
    try:
        semanas, errors = analyze_month_request(request, weeks, cancel, progress)
        check_cancel(cancel)
        results.put(('done', (semanas, errors)))
    except AnalysisCancelled:
        results.put(('cancelled', None))
    except Exception as exc:
        results.put(('error', str(exc)))


def _bumper_row(media: Media, day: str, start: int, role: str) -> dict:
    """Pieza fija de una tanda ("Inicio/Fin de espacio publicitario"): siempre entera."""
    return {
        "id": str(uuid.uuid4()), "dia": day,
        "hora_inicio": seconds_to_hms(start), "tipo": "TANDA",
        "nombre": media.name, "path": media.path,
        "duracion": media.duration, "seek": 0, "vmix_input": "",
        "subtasks": [], "metadata": {"source_duration": media.duration, "content_role": role,
                                     "generated_by": "TopoPro Schedule V5.21"},
    }


class MediaStream:
    """Recorre archivos y conserva el seek para continuar sin cortes físicos."""
    def __init__(self, media: list[Media], bumpers: tuple | None = None):
        if not media:
            raise ValueError(gm("No se encontraron archivos utilizables.", "No usable files were found.",
                                 "Não foram encontrados arquivos utilizáveis."))
        self.media = media
        self.index = 0
        self.offset = 0
        # (apertura, cierre): piezas fijas al comienzo y al final de cada TANDA (Media o None).
        self.bumpers = bumpers or (None, None)

    def consume(self, seconds: int, day: str, start: int, item_type: str,
                content_role: str = "") -> tuple[list[dict], int]:
        opening, closing = self.bumpers
        if item_type != "TANDA" or not (opening or closing):
            return self._consume(seconds, day, start, item_type, content_role)
        # Las piezas fijas salen del mismo tiempo de la tanda: la grilla no se corre.
        # Si la tanda es más corta que las piezas, se emite sin ellas.
        reserved = sum(piece.duration for piece in (opening, closing) if piece)
        if reserved >= int(seconds):
            return self._consume(seconds, day, start, item_type, content_role)
        rows, cursor = [], start
        if opening:
            rows.append(_bumper_row(opening, day, cursor, "break_opening"))
            cursor += opening.duration
        ads, cursor = self._consume(int(seconds) - reserved, day, cursor, item_type, content_role)
        rows.extend(ads)
        if closing:
            rows.append(_bumper_row(closing, day, cursor, "break_closing"))
            cursor += closing.duration
        return rows, cursor

    def _consume(self, seconds: int, day: str, start: int, item_type: str,
                 content_role: str = "") -> tuple[list[dict], int]:
        rows = []
        remaining = max(0, int(seconds))
        cursor = start
        if item_type == "TANDA" and self.offset:
            # Una tanda nunca arranca por la mitad de un aviso: si el bloque
            # anterior lo dejó cortado, este empieza con el archivo siguiente.
            self.index = (self.index + 1) % len(self.media)
            self.offset = 0
        while remaining > 0:
            current = self.media[self.index]
            available = current.duration - self.offset
            if available <= 0:
                self.index = (self.index + 1) % len(self.media)
                self.offset = 0
                continue
            take = min(remaining, available)
            rows.append({
                "id": str(uuid.uuid4()), "dia": day,
                "hora_inicio": seconds_to_hms(cursor), "tipo": item_type,
                "nombre": current.name, "path": current.path,
                "duracion": take, "seek": self.offset, "vmix_input": "",
                "subtasks": [], "metadata": {"source_duration": current.duration, "generated_by": "TopoPro Schedule V5.20.4"},
            })
            if content_role:
                rows[-1]["metadata"]["content_role"] = content_role
            cursor += take
            remaining -= take
            self.offset += take
            if self.offset >= current.duration:
                self.index = (self.index + 1) % len(self.media)
                self.offset = 0
        return rows, cursor

    def current(self) -> Media:
        """El archivo que sigue (salteando los de duración cero), sin consumirlo."""
        while self.media[self.index].duration - self.offset <= 0:
            self.index = (self.index + 1) % len(self.media)
            self.offset = 0
        return self.media[self.index]

    def consume_program_block(self, seconds: int, day: str, start: int,
                              filler_stream: "MediaStream") -> tuple[list[dict], int]:
        """Emite una sola película y completa el sobrante sólo con relleno."""
        remaining = max(0, int(seconds))
        cursor = start
        while self.media[self.index].duration - self.offset <= 0:
            self.index = (self.index + 1) % len(self.media)
            self.offset = 0
        current = self.media[self.index]
        take = min(remaining, current.duration - self.offset)
        rows = [{
            "id": str(uuid.uuid4()), "dia": day,
            "hora_inicio": seconds_to_hms(cursor), "tipo": "PELICULA",
            "nombre": current.name, "path": current.path,
            "duracion": take, "seek": self.offset, "vmix_input": "",
            "subtasks": [], "metadata": {
                "source_duration": current.duration,
                "generated_by": "TopoPro Schedule V5.20.4",
                "content_role": "program",
            },
        }]
        cursor += take
        remaining -= take
        self.offset += take
        if self.offset >= current.duration:
            self.index = (self.index + 1) % len(self.media)
            self.offset = 0
        if remaining > 0:
            # Siempre desde el arranque del archivo de relleno: si este
            # stream ya se usó antes en otro bloque, no seguimos desde donde
            # había quedado (eso producía seeks como 1200s en relleno).
            filler_stream.offset = 0
            filler_rows, cursor = filler_stream.consume(
                remaining, day, cursor, "PELICULA", content_role="filler")
            rows.extend(filler_rows)
        return rows, cursor


    def consume_planned_slot(self, room: int, day: str, start: int, ad_stream: "MediaStream",
                             filler_stream: "MediaStream", auto: dict) -> tuple[list[dict], int]:
        """Grilla general en modo automático: un bloque de grilla con el programa
        actual y sus tandas calculadas al segundo (plan_breaks). Un programa más
        largo que el bloque sigue en el bloque siguiente (seek)."""
        slot = min(int(auto["slot"]), int(room))
        while self.media[self.index].duration - self.offset <= 0:
            self.index = (self.index + 1) % len(self.media)
            self.offset = 0
        current = self.media[self.index]
        try:
            plan = plan_breaks(current.duration - self.offset, slot, auto["breaks"],
                               auto.get("min_break", 0), auto.get("max_break", 0), "split")
        except ValueError:
            # Hueco demasiado corto para tandas (por ejemplo antes de un evento fijado).
            filler_stream.offset = 0
            return filler_stream.consume(slot, day, start, "PELICULA", content_role="filler")
        block, rows, cursor = plan.slots[0], [], start
        for index, take in enumerate(block.parts):
            rows.append({
                "id": str(uuid.uuid4()), "dia": day,
                "hora_inicio": seconds_to_hms(cursor), "tipo": "PELICULA",
                "nombre": current.name, "path": current.path,
                "duracion": take, "seek": self.offset, "vmix_input": "",
                "subtasks": [], "metadata": {"source_duration": current.duration,
                                             "generated_by": "TopoPro Schedule V5.21", "content_role": "program"},
            })
            cursor += take
            self.offset += take
            if index < len(block.breaks):
                generated, cursor = ad_stream.consume(block.breaks[index], day, cursor, "TANDA",
                                                      content_role="advertising")
                rows.extend(generated)
        if self.offset >= current.duration:
            self.index = (self.index + 1) % len(self.media)
            self.offset = 0
        if block.fill:
            filler_stream.offset = 0
            generated, cursor = filler_stream.consume(block.fill, day, cursor, "PELICULA", content_role="filler")
            rows.extend(generated)
        return rows, start + slot


# Nombre de las filas del mapa de clima: Titles pone el mapa al aire mientras Playout
# emite una fila con uno de estos nombres (topopro_ticker.WXMAP_ROW_NAMES, los mismos).
WEATHER_MAP_NAMES = ("Mapa de clima", "Weather map", "Mapa do tempo")


def weather_map_rows(filler_stream: MediaStream, seconds: int, day: str, start: int) -> tuple[list[dict], int]:
    """`seconds` de mapa de clima: un video de relleno de fondo, en filas con el nombre que Titles reconoce."""
    filler_stream.offset = 0
    rows, cursor = filler_stream.consume(seconds, day, start, "PELICULA", content_role="weather_map")
    for row in rows:
        row["metadata"]["background"] = row["nombre"]
        row["nombre"] = gm(*WEATHER_MAP_NAMES)
    return rows, cursor


def weather_map_slot(room: int, day: str, start: int, ad_stream: MediaStream, filler_stream: MediaStream,
                     auto: dict, ad_seconds: int) -> tuple[list[dict], int]:
    """Grilla automática: un bloque de grilla de mapa de clima con sus tandas, como un programa."""
    slot = min(int(auto["slot"]), int(room))
    each = auto.get("max_break") or auto.get("min_break") or ad_seconds
    try:
        block = plan_breaks(slot - auto["breaks"] * each, slot, auto["breaks"],
                            auto.get("min_break", 0), auto.get("max_break", 0), "split").slots[0]
    except ValueError:
        # Hueco demasiado corto para tandas: todo mapa.
        return weather_map_rows(filler_stream, slot, day, start)
    rows, cursor = [], start
    for index, take in enumerate(block.parts):
        generated, cursor = weather_map_rows(filler_stream, take, day, cursor)
        rows.extend(generated)
        if index < len(block.breaks):
            generated, cursor = ad_stream.consume(block.breaks[index], day, cursor, "TANDA",
                                                  content_role="advertising")
            rows.extend(generated)
    if block.fill:
        generated, cursor = weather_map_rows(filler_stream, block.fill, day, cursor)
        rows.extend(generated)
    return rows, start + slot


def program_span(content_stream: MediaStream, content_seconds: int, ad_seconds: int, grid_auto: dict | None) -> int:
    """Segundos que tarda en salir entero (con sus tandas) el programa que sigue, si arranca desde el
    principio; 0 si ya está empezado o no se puede calcular (entonces se sigue como siempre)."""
    if content_stream.offset:
        return 0
    duration = int(content_stream.current().duration)
    if grid_auto:
        try:
            return plan_breaks(duration, grid_auto["slot"], grid_auto["breaks"], grid_auto.get("min_break", 0),
                               grid_auto.get("max_break", 0), "split").span
        except ValueError:
            return 0
    parts = -(-duration // max(1, int(content_seconds)))
    return duration + (parts - 1) * int(ad_seconds)


MUSIC_ORDERS = ("alpha", "shuffle")
_SPACED_DASH = re.compile(r"\s+[-–—]\s+")
_ANY_DASH = re.compile(r"\s*[-–—]\s*")


def clip_artist(media: Media) -> str:
    """Artista de la etiqueta del archivo; si no tiene, de "Artista - Tema"; sin guion, la subcarpeta inmediata."""
    if str(media.artist or "").strip():
        return str(media.artist).strip().casefold()
    stem = media.name or Path(media.path).stem
    parts = _SPACED_DASH.split(stem) if _SPACED_DASH.search(stem) else _ANY_DASH.split(stem)
    parts = [part.strip() for part in parts if part.strip()]
    while len(parts) > 2 and parts[0].isdigit():      # "01 - Artista - Tema"
        parts.pop(0)
    if len(parts) >= 2:
        artist = re.sub(r"^\d+[\s._)]+", "", parts[0]).strip() or parts[0]
    else:
        artist = Path(media.path).parent.name
    return artist.casefold()


class ClipStream:
    """Clips musicales enteros: nunca se cortan ni se repiten antes de usar todos.

    `order`: "alpha" respeta el orden numerado/alfabético del escaneo; "shuffle"
    mezcla y evita repetir artista dentro de los últimos `artist_gap` clips."""
    DP_WINDOW = 1800        # el último tramo se encaja exacto con suma de subconjuntos
    CANDIDATES = 48

    def __init__(self, media: list[Media], order: str = "alpha", artist_gap: int = 3, seed=None):
        self.media = [item for item in media if int(item.duration) > 0]
        if not self.media:
            raise ValueError(gm("La carpeta de clips musicales no tiene archivos utilizables.",
                                 "The music clips folder has no usable files.",
                                 "A pasta de clipes musicais não tem arquivos utilizáveis."))
        self.order = order if order in MUSIC_ORDERS else "alpha"
        self.artist_gap = max(0, int(artist_gap)) if self.order == "shuffle" else 0
        self.random = random.Random(seed)
        self.artists = {item.path: clip_artist(item) for item in self.media}
        self.recent: list[str] = []
        self.unused: list[Media] = []
        self._refill()

    def _refill(self):
        self.unused = list(self.media)
        if self.order == "shuffle":
            self.random.shuffle(self.unused)

    def _blocked(self) -> set:
        return set(self.recent[-self.artist_gap:]) if self.artist_gap else set()

    def _pending_by_artist(self) -> dict:
        pending = {}
        for item in self.unused:
            artist = self.artists[item.path]
            pending[artist] = pending.get(artist, 0) + 1
        return pending

    def next_fitting(self, max_seconds: int) -> Media | None:
        """Primer clip que entra en `max_seconds`, sin pasarse nunca."""
        if not self.unused:
            self._refill()
        fitting = [item for item in self.unused if item.duration <= max_seconds]
        if not fitting:
            return None
        blocked = self._blocked()
        eligible = [item for item in fitting if self.artists[item.path] not in blocked]
        if eligible:
            if not self.artist_gap:
                return eligible[0]
            # Primero el artista al que más temas le quedan en la vuelta: así
            # el final de la vuelta no queda con varios temas del mismo artista.
            pending = self._pending_by_artist()
            return max(eligible, key=lambda item: pending[self.artists[item.path]])
        if any(self.artists[item.path] not in blocked for item in self.unused):
            return None     # hay temas permitidos, sólo que no entran: no se relaja la regla
        last = self.recent[-1:] if self.recent else []
        # Con pocos artistas la regla no se puede cumplir: al menos no repetir el anterior.
        return next((item for item in fitting if self.artists[item.path] not in last), fitting[0])

    def play(self, item: Media) -> Media:
        self.unused.remove(item)
        self.recent.append(self.artists[item.path])
        del self.recent[:-max(self.artist_gap, 1)]
        if not self.unused:
            self._refill()
        return item

    def _arrange(self, subset: list[Media]) -> list[Media] | None:
        """Ordena el subconjunto sin repetir artista en los últimos N; None si no se puede."""
        if not self.artist_gap:
            return list(subset)
        history, left, ordered = list(self.recent), list(subset), []
        while left:
            blocked = set(history[-self.artist_gap:])
            options = [item for item in left if self.artists[item.path] not in blocked]
            if not options:
                return None
            count = {}
            for item in left:
                count[self.artists[item.path]] = count.get(self.artists[item.path], 0) + 1
            item = max(options, key=lambda option: count[self.artists[option.path]])
            left.remove(item)
            ordered.append(item)
            history.append(self.artists[item.path])
        return ordered

    def _best_subset(self, target: int) -> list[Media]:
        """Mochila (como CatalogoRelleno.elegir_para) pero exacta: la mayor suma
        que no se pasa de `target`, en un orden que respete la regla de artista."""
        if not self.artist_gap:
            return self._subset_sum([item for item in self.unused if item.duration <= target]
                                    [:self.CANDIDATES], target)
        pending = self._pending_by_artist()
        pool = sorted(self.unused, key=lambda item: -pending[self.artists[item.path]])
        blocked, best = self._blocked(), []
        # Primero se prueba permitiendo varios temas por artista (si después se
        # pueden intercalar); si no, uno por artista y ninguno de los recientes.
        for cap, allow_blocked in ((3, True), (2, True), (1, False)):
            per_artist, candidates = {}, []
            for item in pool:
                artist = self.artists[item.path]
                if item.duration > target or per_artist.get(artist, 0) >= cap:
                    continue
                if artist in blocked and not allow_blocked:
                    continue
                per_artist[artist] = per_artist.get(artist, 0) + 1
                candidates.append(item)
                if len(candidates) >= self.CANDIDATES:
                    break
            ordered = self._arrange(self._subset_sum(candidates, target))
            if ordered is not None and sum(i.duration for i in ordered) > sum(i.duration for i in best):
                best = ordered
                if sum(i.duration for i in best) == target:
                    break
        return best

    @staticmethod
    def _subset_sum(candidates: list[Media], target: int) -> list[Media]:
        if not candidates or target <= 0:
            return []
        mask = (1 << (target + 1)) - 1
        reach = [1]
        for item in candidates:
            reach.append((reach[-1] | (reach[-1] << item.duration)) & mask)
        total = reach[-1].bit_length() - 1
        chosen = []
        for index in range(len(candidates) - 1, -1, -1):
            if not (reach[index] >> total) & 1:
                chosen.append(candidates[index])
                total -= candidates[index].duration
        return chosen[::-1]

    def fill(self, target: int) -> list[Media]:
        """Clips enteros que suman lo más posible sin pasarse de `target`."""
        chosen, left = [], max(0, int(target))
        while left > 0:
            if left > self.DP_WINDOW:
                item = self.next_fitting(left)
                if item is None:
                    break
                chosen.append(self.play(item))
                left -= item.duration
                continue
            if sum(item.duration for item in self.unused) <= left:
                # Lo que queda de la vuelta entra entero: se usa todo y arranca otra.
                pending = len(self.unused)
                for _ in range(pending):
                    item = self.next_fitting(left)
                    if item is None:
                        return chosen
                    chosen.append(self.play(item))
                    left -= item.duration
                continue
            subset = self._best_subset(left)
            if not subset:
                break
            for item in subset:
                chosen.append(self.play(item))
                left -= item.duration
            break
        return chosen


def _clip_row(media: Media, day: str, start: int, artist: str) -> dict:
    return {
        "id": str(uuid.uuid4()), "dia": day,
        "hora_inicio": seconds_to_hms(start), "tipo": "PELICULA",
        "nombre": media.name, "path": media.path,
        "duracion": media.duration, "seek": 0, "vmix_input": "",
        "subtasks": [], "metadata": {"source_duration": media.duration, "content_role": "music_clip",
                                     "artist": artist, "generated_by": "TopoPro Schedule V5.21",
                                     # tal cual las etiquetas del archivo: las usan los títulos
                                     "artist_tag": media.artist, "title_tag": media.title},
    }


def fill_music_gap(day: str, start: int, end: int, clips: ClipStream, ad_stream: MediaStream,
                   block_seconds: int, ad_seconds: int) -> tuple[list[dict], int]:
    """Llena [start, end) con clips enteros y tandas, terminando justo en `end`.

    Cada bloque suma clips hasta pasar `block_seconds` (termina con el tema que
    está sonando) y sigue una tanda de `ad_seconds`. El último tramo se elige
    para que entre sin pasarse y lo que sobre lo absorbe la tanda final."""
    rows, cursor = [], start
    block_seconds, ad_seconds = max(1, int(block_seconds)), max(1, int(ad_seconds))
    while cursor < end:
        remaining = end - cursor
        if remaining - ad_seconds > block_seconds * 5 // 4:
            # Si ya no entran dos bloques enteros, los dos últimos se reparten a medias.
            target = min(block_seconds, (remaining - 2 * ad_seconds) // 2)
            # Después de este bloque tiene que quedar un último tramo de al menos
            # medio bloque más su tanda, para que nunca queden dos tandas juntas.
            limit = end - 2 * ad_seconds - target // 2
            played = 0
            while played < target:
                item = clips.next_fitting(limit - cursor)
                if item is None:
                    break
                clips.play(item)
                rows.append(_clip_row(item, day, cursor, clips.artists[item.path]))
                cursor += item.duration
                played += item.duration
            if played:
                generated, cursor = ad_stream.consume(ad_seconds, day, cursor, "TANDA", "advertising")
                rows.extend(generated)
                continue
        for item in clips.fill(remaining - ad_seconds):
            rows.append(_clip_row(item, day, cursor, clips.artists[item.path]))
            cursor += item.duration
        if cursor < end:
            generated, cursor = ad_stream.consume(end - cursor, day, cursor, "TANDA", "advertising")
            rows.extend(generated)
    return rows, cursor


# Grupos de contenido a los que el generador les asigna una transición de entrada.
TRANSITION_GROUPS = ("program", "ads", "bumpers", "live")


def transition_group(row: dict) -> str:
    role = str((row.get("metadata") or {}).get("content_role") or "")
    if row.get("tipo") == "VIVO":
        return "live"
    if role in ("break_opening", "break_closing"):
        return "bumpers"
    return "ads" if row.get("tipo") == "TANDA" else "program"


def apply_transitions(payload: dict, transitions: dict | None) -> dict:
    """Pone en cada fila la transición elegida para su grupo; Corte no se escribe."""
    for rows in payload.get("days", {}).values():
        for row in rows:
            chosen = (transitions or {}).get(transition_group(row)) or ("Cut", DEFAULT_TRANSITION_MS)
            name, ms = clean_transition(chosen[0]), clean_transition_ms(chosen[1])
            row.pop("transicion", None)
            row.pop("transicion_ms", None)
            if name != "Cut":
                row["transicion"], row["transicion_ms"] = name, ms
    return payload


def _event_break_list(event: dict) -> list[int]:
    """Tandas del modo manual: una duración fija o una por tanda ("3:48 / 3:47")."""
    return break_list(event.get("ad_minutes") or 3)


def _event_break_values(event: dict) -> tuple[bool, int, int]:
    enabled = bool(event.get("has_breaks"))
    block = duration_seconds(event.get("block_minutes") or 24)
    advert = min(_event_break_list(event))
    if enabled and (block <= 0 or advert <= 0):
        raise ValueError(gm(f"{event.get('name') or 'Evento'}: bloque y tanda deben ser mayores que cero.",
                             f"{event.get('name') or 'Event'}: block and break must be greater than zero.",
                             f"{event.get('name') or 'Evento'}: bloco e intervalo devem ser maiores que zero."))
    return enabled, block, advert


def _fixed_movie_span(event: dict) -> int:
    duration = int(event.get("duration") or 0)
    if duration <= 0:
        raise ValueError(gm(f"Duración inválida en {event.get('name') or 'película fijada'}.",
                             f"Invalid duration in {event.get('name') or 'fixed movie'}.",
                             f"Duração inválida em {event.get('name') or 'filme fixado'}."))
    if is_auto_breaks(event):
        return event_break_plan(event, duration).span
    enabled, block, advert = _event_break_values(event)
    return manual_span(duration, block, _event_break_list(event)) if enabled else duration


def _episode_slots(serie: dict) -> list:
    """Bloque de cada capítulo del día: la franja Inicio–Fin repartida (series
    nuevas) o el bloque de grilla configurado (series sin Fin)."""
    slots = series_slots(serie)
    count = len(serie.get('_selected_episodes') or [])
    return [slots[index] if slots else None for index in range(count)]


def _series_span(serie: dict) -> int:
    episodes = serie['_selected_episodes']
    if is_auto_breaks(serie):
        return sum(event_break_plan(serie, episode.duration, slot).span
                   for episode, slot in zip(episodes, _episode_slots(serie)))
    enabled, block, advert = _event_break_values(serie)
    if enabled and serie.get("cut_inside"):
        return sum(manual_span(episode.duration, block, _event_break_list(serie)) for episode in episodes)
    return sum(episode.duration for episode in episodes)


def _event_ads(event: dict) -> MediaStream:
    media = event.get("_ads_media") or []
    if not media:
        raise ValueError(gm(f"{event.get('name') or 'Evento'}: faltan tandas utilizables.",
                             f"{event.get('name') or 'Event'}: usable breaks are missing.",
                             f"{event.get('name') or 'Evento'}: faltam intervalos utilizáveis."))
    return MediaStream(media, event.get("_bumpers"))


def _emit_live(day: str, event: dict, start: int, end: int) -> tuple[list[dict], int]:
    rows, cursor = [], start
    enabled, block, advert = _event_break_values(event)
    ads_stream = _event_ads(event) if enabled else None
    name = event.get("name") or f"Vivo - {event['input']}"
    adverts, cut = _event_break_list(event), 0
    while cursor < end:
        take = end - cursor if not enabled else min(block, end - cursor)
        rows.append({
            "id": str(uuid.uuid4()), "dia": day, "hora_inicio": seconds_to_hms(cursor),
            "tipo": "VIVO", "nombre": name, "path": "", "duracion": take,
            "seek": 0, "vmix_input": event["input"], "subtasks": [],
            "metadata": {"generated_by": "TopoPro Schedule V5.21", "content_role": "fixed_live"},
        })
        cursor += take
        if enabled and cursor < end:
            tanda = min(nth_break(adverts, cut), end - cursor)
            generated, cursor = ads_stream.consume(tanda, day, cursor, "TANDA", "event_break")
            rows.extend(generated)
            cut += 1
    return rows, cursor


def _content_row(day: str, cursor: int, name: str, path: str, take: int, seek: int, metadata: dict) -> dict:
    return {
        "id": str(uuid.uuid4()), "dia": day, "hora_inicio": seconds_to_hms(cursor),
        "tipo": "PELICULA", "nombre": name, "path": path,
        "duracion": take, "seek": seek, "vmix_input": "", "subtasks": [],
        "metadata": {"generated_by": "TopoPro Schedule V5.21", **metadata},
    }


def _emit_cut_file(day: str, cursor: int, name: str, path: str, duration: int, block: int, adverts: list[int],
                   ads_stream, metadata: dict) -> tuple[list[dict], int]:
    """Modo manual: tramos de `block` con una tanda entre cada uno (fija o una por tanda)."""
    rows, seek, remaining, cut = [], 0, int(duration), 0
    while remaining > 0:
        take = remaining if ads_stream is None else min(block, remaining)
        rows.append(_content_row(day, cursor, name, path, take, seek, metadata))
        cursor += take
        seek += take
        remaining -= take
        if ads_stream is not None and remaining > 0:
            generated, cursor = ads_stream.consume(nth_break(adverts, cut), day, cursor, "TANDA", "event_break")
            rows.extend(generated)
            cut += 1
    return rows, cursor


def _emit_planned_file(day: str, cursor: int, name: str, path: str, plan, ads_stream, filler_stream,
                       metadata: dict) -> tuple[list[dict], int]:
    """Modo automático: emite los bloques calculados por plan_breaks.
    Cada bloque cierra justo; el sobrante (tandas topeadas) va a relleno."""
    rows, seek = [], 0
    for number, slot in enumerate(plan.slots, 1):
        slot_end = cursor + slot.length
        meta = dict(metadata)
        if len(plan.slots) > 1:
            meta["slot_part"] = f"{number}/{len(plan.slots)}"
        for index, take in enumerate(slot.parts):
            rows.append(_content_row(day, cursor, name, path, take, seek, meta))
            cursor += take
            seek += take
            if index < len(slot.breaks):
                generated, cursor = ads_stream.consume(slot.breaks[index], day, cursor, "TANDA", "event_break")
                rows.extend(generated)
        if slot.fill:
            if filler_stream is not None:
                filler_stream.offset = 0
                generated, cursor = filler_stream.consume(slot.fill, day, cursor, "PELICULA", content_role="filler")
            else:
                generated, cursor = ads_stream.consume(slot.fill, day, cursor, "TANDA", "slot_fill")
            rows.extend(generated)
        cursor = slot_end
    return rows, cursor


def _emit_fixed_movie(day: str, event: dict, start: int, filler_stream=None) -> tuple[list[dict], int]:
    metadata = {"source_duration": int(event["duration"]), "content_role": "fixed_movie"}
    if is_auto_breaks(event):
        return _emit_planned_file(day, start, event["name"], event["path"],
                                  event_break_plan(event, int(event["duration"])),
                                  _event_ads(event), filler_stream, metadata)
    enabled, block, advert = _event_break_values(event)
    return _emit_cut_file(day, start, event["name"], event["path"], int(event["duration"]),
                          block, _event_break_list(event), _event_ads(event) if enabled else None, metadata)


def _emit_series(day: str, event: dict, start: int, filler_stream=None) -> tuple[list[dict], int]:
    rows, cursor = [], start
    enabled, block, advert = _event_break_values(event)
    ads_stream = _event_ads(event) if enabled else None
    episodes = event.get('_selected_episodes') or []
    auto = is_auto_breaks(event)
    slots = _episode_slots(event)
    accumulated = cut = 0
    for index, episode in enumerate(episodes):
        name = f"{event.get('name')} · {episode.name}"
        metadata = {"source_duration": episode.duration, "content_role": "fixed_series",
                    "series_name": event.get('name'), "repeat": bool(event.get('_is_repeat'))}
        if auto or (enabled and event.get("cut_inside")):
            # Tandas dentro de cada capítulo: cada uno ocupa su(s) propio(s) bloque(s).
            if auto:
                generated, cursor = _emit_planned_file(day, cursor, name, episode.path,
                                                       event_break_plan(event, episode.duration, slots[index]),
                                                       ads_stream, filler_stream, metadata)
            else:
                generated, cursor = _emit_cut_file(day, cursor, name, episode.path, episode.duration,
                                                   block, _event_break_list(event), ads_stream, metadata)
            rows.extend(generated)
            continue
        rows.append(_content_row(day, cursor, name, episode.path, episode.duration, 0, metadata))
        cursor += episode.duration
        accumulated += episode.duration
        # Tanda entre capítulos, no a mitad de uno: se corta después de
        # completar el capítulo actual, apenas se junta el bloque configurado.
        if enabled and accumulated >= block and index < len(episodes) - 1:
            generated, cursor = ads_stream.consume(nth_break(_event_break_list(event), cut), day, cursor,
                                                   "TANDA", "event_break")
            rows.extend(generated)
            accumulated = 0
            cut += 1
    return rows, cursor


def build_month(weeks: int, content: list[Media], ads: list[Media], content_seconds: int, ad_seconds: int,
                 lives: list[dict], vmix_url: str, fillers: list[Media] | None = None,
                 fixed_movies: list[dict] | None = None,
                 scheduled_series: list[dict] | None = None,
                 break_bumpers: tuple | None = None,
                 music: list[Media] | None = None, music_seconds: int | None = None,
                 music_order: str = "alpha", artist_gap: int = 3, music_seed=None,
                 grid_auto: dict | None = None, weather_fill: bool = False) -> list[dict]:
    """Genera varias semanas seguidas en un solo llamado, haciendo avanzar el
    progreso de las series entre una semana y la siguiente — lo mismo que
    pasaría generando semana por semana a mano y guardando cada vez, pero
    de una sola vez. Playout solo sabe de 7 días (Lunes...Domingo), no de
    calendario: por eso esto devuelve una lista de semanas independientes
    para revisar/exportar, no "un mes" que Playout pueda cargar de un tirón.
    Las corrientes de contenido y tandas SÍ continúan de una semana a la
    siguiente (no se reinician), igual que harían generando una por una.
    """
    if weeks < 1:
        raise ValueError(gm("La cantidad de semanas tiene que ser 1 o más.", "The number of weeks must be 1 or more.",
                             "A quantidade de semanas deve ser 1 ou mais."))
    if music:
        streams = (None, MediaStream(ads, break_bumpers), None,
                   ClipStream(music, music_order, artist_gap, music_seed))
    else:
        streams = (MediaStream(content), MediaStream(ads, break_bumpers), MediaStream(fillers or []))
    series_for_week = deepcopy(scheduled_series or [])
    semanas = []
    for numero in range(1, weeks + 1):
        payload = build_week(
            content, ads, content_seconds, ad_seconds, lives, vmix_url, fillers,
            fixed_movies, series_for_week,
            _streams=streams,
            break_bumpers=break_bumpers,
            music=music, music_seconds=music_seconds,
            grid_auto=grid_auto, weather_fill=weather_fill,
        )
        semanas.append({"semana": numero, "payload": payload})
        # Lo que build_week calculó como "próximo episodio" de cada serie
        # pasa a ser el punto de partida de la semana que sigue.
        progreso = {p["index"]: p["next_episode"] for p in payload.get("series_progress", [])}
        for indice, serie in enumerate(series_for_week):
            if indice in progreso:
                serie["next_episode"] = progreso[indice]
    return semanas


def payload_to_excel(payload: dict, path):
    """Mismo formato de columnas que ya usa Schedule para exportar un día,
    aplicado a una semana entera (para las semanas 2+ de build_month, que
    todavía no se pueden publicar en vivo y quedan como referencia)."""
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = "Schedule"
    ws.append(["Día", "Hora Inicio", "Tipo", "Nombre", "Ruta", "Duración", "Seek", "Input vMix"])
    for day in DAYS:
        for row in payload.get("days", {}).get(day, []):
            ws.append([day, row.get("hora_inicio"), row.get("tipo"), row.get("nombre"),
                      row.get("path", ""), row.get("duracion"), row.get("seek", 0), row.get("vmix_input", "")])
    wb.save(path)


def build_week(content: list[Media], ads: list[Media], content_seconds: int, ad_seconds: int,
               lives: list[dict], vmix_url: str, fillers: list[Media] | None = None,
               fixed_movies: list[dict] | None = None,
               scheduled_series: list[dict] | None = None,
               _streams: tuple | None = None,
               break_bumpers: tuple | None = None,
               music: list[Media] | None = None, music_seconds: int | None = None,
               music_order: str = "alpha", artist_gap: int = 3, music_seed=None,
               grid_auto: dict | None = None, weather_fill: bool = False) -> dict:
    """`break_bumpers`: (apertura, cierre) fijos en cada TANDA, Media o None cada uno.

    `grid_auto` ({slot, breaks, min_break, max_break} en segundos): la grilla
    general se arma en bloques que cierran justo, en vez de programa/tanda fijos.

    `weather_fill`: un programa que no llega a terminar antes del próximo evento
    fijado (o de la medianoche) no se empieza; ese tiempo va al mapa de clima.

    Con `music` (relleno musical) los tiempos libres entre eventos fijados se
    llenan con clips enteros y tandas; programas y relleno pueden faltar."""
    music_seconds = int(music_seconds or content_seconds)
    if not 0 < content_seconds <= 86400 or not 0 < ad_seconds <= 86400 or not 0 < music_seconds <= 86400:
        raise ValueError(gm("Las duraciones de bloque deben ser mayores que cero.", "Block durations must be greater than zero.",
                             "As durações de bloco devem ser maiores que zero."))
    if not music and not fillers:
        raise ValueError(gm("La carpeta de relleno debe contener al menos un archivo utilizable.",
                             "The filler folder must contain at least one usable file.",
                             "A pasta de preenchimento deve conter pelo menos um arquivo utilizável."))
    # _streams: uso interno de build_month, para que el contenido y las
    # tandas sigan rotando de una semana a la siguiente en vez de reiniciar.
    if _streams is not None:
        content_stream, ad_stream, filler_stream, *rest = _streams
        clip_stream = rest[0] if rest else None
    elif music:
        content_stream = filler_stream = None
        ad_stream = MediaStream(ads, break_bumpers)
        clip_stream = ClipStream(music, music_order, artist_gap, music_seed)
    else:
        content_stream, ad_stream, filler_stream = MediaStream(content), MediaStream(ads, break_bumpers), MediaStream(fillers)
        clip_stream = None
    # Las tandas de vivos, películas fijadas y series llevan las mismas piezas fijas.
    lives = [{**live, "_bumpers": break_bumpers} for live in lives]
    fixed_movies = [{**movie, "_bumpers": break_bumpers} for movie in fixed_movies or []]
    scheduled_series = [{**serie, "_bumpers": break_bumpers} for serie in scheduled_series or []]
    days = {}
    series_by_day = {day: [] for day in DAYS}
    series_progress = []
    for series_index, serie in enumerate(scheduled_series or []):
        episodes = list(serie.get('_episodes') or [])
        if not episodes:
            continue
        index = max(0, int(serie.get('next_episode') or 0))
        count = max(1, int(serie.get('episodes_per_day') or 1))
        loop = bool(serie.get('loop', True))
        for day in DAYS:
            if day not in serie.get('days', []):
                continue
            selected = []
            for _ in range(count):
                if index >= len(episodes):
                    if loop:index = 0
                    else:break
                selected.append(episodes[index]);index += 1
            if not selected:
                continue
            primary = {**serie, '_selected_episodes': selected, '_is_repeat': False,
                       '_series_index': series_index}
            series_by_day[day].append(primary)
            repeat = str(serie.get('repeat_start') or '').strip()
            if repeat:
                series_by_day[day].append({**primary, 'start': repeat, '_is_repeat': True,
                                           '_base_start': primary.get('start')})
        series_progress.append({'index': series_index, 'folder': serie.get('folder', ''),
                                'name': serie.get('name', ''), 'next_episode': index})
    for day in DAYS:
        rows, cursor = [], 0
        day_events=[]
        for live in lives:
            if day in live.get("days", []):
                start,end=hms_to_seconds(live["start"]),hms_to_seconds(live["end"])
                if not 0 <= start < end <= 86400:raise ValueError(gm(f"Horario inválido en {live.get('name','Vivo')}.", f"Invalid time in {live.get('name','Live')}.", f"Horário inválido em {live.get('name','Ao vivo')}."))
                day_events.append((start,end,"live",live))
        for movie in fixed_movies or []:
            if day in movie.get("days", []):
                start = hms_to_seconds(movie["start"])
                end = start + _fixed_movie_span(movie)
                if not 0 <= start < end <= 86400:
                    raise ValueError(gm(f"La película fijada {movie.get('name','')} termina fuera del día {display_day(day)}.",
                                         f"The fixed movie {movie.get('name','')} ends outside {display_day(day)}.",
                                         f"O filme fixado {movie.get('name','')} termina fora do dia {display_day(day)}."))
                day_events.append((start,end,"movie",movie))
        for serie in series_by_day[day]:
            start = hms_to_seconds(serie['start'])
            end = start + _series_span(serie)
            if not 0 <= start < end <= 86400:
                raise ValueError(gm(f"La serie {serie.get('name','')} termina fuera del día {display_day(day)}.",
                                     f"The series {serie.get('name','')} ends outside {display_day(day)}.",
                                     f"A série {serie.get('name','')} termina fora do dia {display_day(day)}."))
            day_events.append((start,end,"series",serie))
        day_events.sort(key=lambda x:x[0])
        for index in range(1,len(day_events)):
            if day_events[index][0] < day_events[index-1][1]:
                raise ValueError(gm(f"Hay eventos fijados superpuestos el {display_day(day)}: {day_events[index-1][3].get('name')} / {day_events[index][3].get('name')}.",
                                     f"Fixed events overlap on {display_day(day)}: {day_events[index-1][3].get('name')} / {day_events[index][3].get('name')}.",
                                     f"Há eventos fixados sobrepostos em {display_day(day)}: {day_events[index-1][3].get('name')} / {day_events[index][3].get('name')}."))
        event_index=0
        while cursor < 86400:
            if event_index < len(day_events) and cursor == day_events[event_index][0]:
                event_start,event_end,event_kind,event=day_events[event_index]
                if event_kind == "live":
                    generated, cursor = _emit_live(day, event, event_start, event_end)
                elif event_kind == "movie":
                    generated, cursor = _emit_fixed_movie(day, event, event_start, filler_stream)
                else:
                    generated, cursor = _emit_series(day, event, event_start, filler_stream)
                rows.extend(generated)
                event_index+=1
                continue
            window_end=day_events[event_index][0] if event_index < len(day_events) else 86400
            if clip_stream is not None:
                generated, cursor = fill_music_gap(day, cursor, window_end, clip_stream, ad_stream,
                                                   music_seconds, ad_seconds)
                rows.extend(generated)
                continue
            weather_gap = False
            if weather_fill:
                # Sólo si el programa entraría entero en el hueco completo: uno que no entra
                # nunca se sigue cortando como siempre, en vez de dejar todo el hueco con el mapa.
                window_start = day_events[event_index-1][1] if event_index else 0
                span = program_span(content_stream, content_seconds, ad_seconds, grid_auto)
                weather_gap = 0 < span <= window_end - window_start and cursor + span > window_end
            if grid_auto:
                if weather_gap:
                    generated, cursor = weather_map_slot(window_end - cursor, day, cursor, ad_stream,
                                                         filler_stream, grid_auto, ad_seconds)
                else:
                    generated, cursor = content_stream.consume_planned_slot(
                        window_end - cursor, day, cursor, ad_stream, filler_stream, grid_auto)
                rows.extend(generated)
                continue
            block = min(content_seconds, window_end - cursor)
            if block > 0:
                if weather_gap:
                    generated, cursor = weather_map_rows(filler_stream, block, day, cursor)
                else:
                    generated, cursor = content_stream.consume_program_block(block, day, cursor, filler_stream)
                rows.extend(generated)
            if cursor >= window_end:
                continue
            tanda = min(ad_seconds, window_end - cursor)
            if tanda > 0:
                generated, cursor = ad_stream.consume(
                    tanda, day, cursor, "TANDA", content_role="advertising")
                rows.extend(generated)
        days[day] = rows
    return {
        "format": "topopro-schedule", "version": 3,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "schedule_mode": "next", "activation_date": None,
        "vmix_url": vmix_url, "days": days, "series_progress": series_progress,
    }


class ScheduleGeneratorDialog(tk.Toplevel):
    def __init__(self, parent, vmix_url: str, vmix_inputs: list[dict], defaults: dict | None = None, on_apply=None, on_apply_month=None):
        super().__init__(parent)
        self.title(gm("TopoPro Schedule · Generador de Schedule V5.21", "TopoPro Schedule · Schedule Generator V5.21",
                       "TopoPro Schedule · Gerador de Schedule V5.21"))
        fit_to_screen(self, 1180, 940, 1020, 600)
        self.configure(bg=BG)
        self.vmix_url = vmix_url
        self.on_apply = on_apply
        self.on_apply_month = on_apply_month
        saved = load_generator_settings()
        defaults = {**saved, **(defaults or {})}
        self.payload = None
        self.content_dir = tk.StringVar(value=str(defaults.get("content_dir") or ""))
        self.ads_dir = tk.StringVar(value=str(defaults.get("ads_dir") or ""))
        self.filler_dir = tk.StringVar(value=str(defaults.get("filler_dir") or ""))
        self.ads_open = tk.StringVar(value=str(defaults.get("ads_open") or ""))
        self.ads_close = tk.StringVar(value=str(defaults.get("ads_close") or ""))
        self.ffprobe_path = tk.StringVar()
        saved_transitions = defaults.get("transitions") or {}
        self.transition_vars = {}       # grupo → (nombre visible, ms)
        for group in TRANSITION_GROUPS:
            name, ms = (saved_transitions.get(group) or ("Cut", DEFAULT_TRANSITION_MS))[:2]
            self.transition_vars[group] = (tk.StringVar(value=TRANSITION_LABELS[clean_transition(name)]),
                                           tk.IntVar(value=clean_transition_ms(ms)))
        def saved_duration(key, fallback):
            try:
                return duration_text(duration_seconds(defaults.get(key) or fallback))
            except (TypeError, ValueError):
                return str(fallback)
        # Minutos enteros (configuraciones viejas) o mm:ss.
        self.content_minutes = tk.StringVar(value=saved_duration("content_minutes", 24))
        self.ad_minutes = tk.StringVar(value=saved_duration("ad_minutes", 3))
        # Grilla general automática: bloques de grilla con N tandas calculadas al segundo.
        self.grid_auto = tk.BooleanVar(value=bool(defaults.get("grid_auto")))
        self.grid_slot = tk.StringVar(value=saved_duration("grid_slot", 60))
        self.grid_breaks = tk.StringVar(value=str(defaults.get("grid_breaks") if defaults.get("grid_breaks") not in (None, "") else 3))
        self.grid_min = tk.StringVar(value=str(defaults.get("grid_min") or ""))
        self.grid_max = tk.StringVar(value=str(defaults.get("grid_max") if "grid_max" in defaults else "5"))
        self.weather_fill = tk.BooleanVar(value=bool(defaults.get("weather_fill")))
        self.music_enabled = tk.BooleanVar(value=bool(defaults.get("music_enabled")))
        self.music_dir = tk.StringVar(value=str(defaults.get("music_dir") or ""))
        self.music_block = tk.StringVar(value=saved_duration("music_block", 15))
        self.music_order = tk.StringVar(value=str(defaults.get("music_order") or "alpha")
                                        if defaults.get("music_order") in MUSIC_ORDERS else "alpha")
        self.artist_gap = tk.IntVar(value=int(defaults.get("artist_gap") if defaults.get("artist_gap") is not None else 3))
        self.live_start = tk.StringVar(value=str(defaults.get("live_start") or "20:00:00"))
        self.live_end = tk.StringVar(value=str(defaults.get("live_end") or "21:00:00"))
        values = [f"{item['number']} - {item['title']}" for item in vmix_inputs]
        default_live = next((value for value in values if "estudio 1" in value.lower()), values[0] if values else "Estudio 1")
        requested_live = str(defaults.get("live_input") or "").lower()
        if requested_live:
            default_live = next((value for value in values if requested_live in value.lower()), str(defaults.get("live_input")))
        self.live_input = tk.StringVar(value=default_live)
        self.mode = tk.StringVar(value=str(defaults.get("mode") or "next"))
        self.libraries = list(defaults.get("libraries") or [])
        self.lives = list(defaults.get("lives") or [])
        self.fixed_movies = list(defaults.get("fixed_movies") or [])
        self.scheduled_series = list(defaults.get("scheduled_series") or [])
        self.templates = defaults.get("subtask_templates", default_templates())
        self.vmix_inputs = list(vmix_inputs)
        self.input_values = values
        self.poll_id = None
        self.busy = False
        self.cancel_event = threading.Event()
        self.analysis_progress = queue.Queue(maxsize=1)
        self.analysis_results = queue.Queue()
        self.saved_widget_states = []
        self._build(values)
        self.protocol("WM_DELETE_WINDOW", self.close_dialog)
        for variable in (self.content_dir, self.ads_dir, self.filler_dir, self.ads_open, self.ads_close,
                         self.content_minutes, self.ad_minutes,
                         self.grid_auto, self.grid_slot, self.grid_breaks, self.grid_min, self.grid_max,
                         self.weather_fill, self.music_enabled, self.music_dir, self.music_block, self.music_order, self.artist_gap,
                         *(var for pair in self.transition_vars.values() for var in pair)):
            variable.trace_add('write', lambda *_: self.invalidate())
        if defaults.get("open_templates"):
            self.after(100, self.open_templates)
        if defaults.get("auto_generate"):
            self.after(350, self.generate)

    def label(self, parent, text, **kw):
        return tk.Label(parent, text=text, bg=parent.cget("bg"), fg=kw.pop("fg", "#f4f7fb"), font=("Segoe UI", kw.pop("size", 10), "bold" if kw.pop("bold", False) else "normal"), **kw)

    def _folder_row(self, parent, row, title, variable, file=False):
        self.label(parent, title, fg="#9eafc2").grid(row=row, column=0, sticky="w", pady=5)
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", padx=8, pady=5)
        if file:
            command = lambda: variable.set(filedialog.askopenfilename(title=title, filetypes=[("ffprobe", "ffprobe.exe"), ("Todos", "*.*")]) or variable.get())
            button_text = "BUSCAR"
        else:
            def command():
                selected = filedialog.askdirectory(title=title)
                if selected and selected not in variable.get().split("|"):
                    variable.set(" | ".join(filter(None, (variable.get().strip(), selected))))
            button_text = "AGREGAR"
        ttk.Button(parent, text=button_text, command=command).grid(row=row, column=2, pady=5)

    def _build(self, input_values):
        setup_styles(self)
        def label(parent, text, size=10, bold=False, color=TEXT):
            return tk.Label(parent,text=text,bg=parent.cget('bg'),fg=color,
                font=('Segoe UI',size,'bold' if bold else 'normal'),anchor='w')
        def card(parent, title, subtitle):
            frame=tk.Frame(parent,bg=CARD,highlightbackground=BORDER,highlightthickness=1,padx=18,pady=14)
            label(frame,title,12,True).pack(anchor='w')
            label(frame,subtitle,9,color=MUTED).pack(anchor='w',pady=(3,12))
            return frame
        # Todo menos la barra de botones vive en un área desplazable: en
        # pantallas grandes entra entero (sin barra), en chicas se desplaza
        # con la rueda del mouse y los botones de abajo siguen a la vista.
        canvas,area=area_desplazable(self,BG)
        header=tk.Frame(area,bg=BG)
        header.pack(fill='x',padx=26,pady=(16,10))
        brand=tk.Frame(header,bg=BG);brand.pack(side='left')
        label(brand,'TOPOPRO  /  SCHEDULE',9,True,ACCENT).pack(anchor='w')
        label(brand,gt('title'),24,True).pack(anchor='w',pady=(5,3))
        label(brand,gt('subtitle'),10,color=MUTED).pack(anchor='w')
        label(header,gt('steps'),10,color=MUTED).pack(side='right',anchor='n',pady=12)

        body=tk.Frame(area,bg=BG);body.pack(fill='x',padx=26)
        body.columnconfigure(0,weight=3);body.columnconfigure(1,weight=2)
        sources=card(body,gt('folders'),gt('folders_sub'))
        sources.grid(row=0,column=0,sticky='nsew',padx=(0,14))
        for title, var in [(gt('programs'),self.content_dir),(gt('ads'),self.ads_dir),
                           (gt('fillers'),self.filler_dir)]:
            label(sources,title,10,True).pack(anchor='w',pady=(3,6))
            row=tk.Frame(sources,bg=CARD);row.pack(fill='x',pady=(0,8))
            dark_entry(row, var).pack(side='left', fill='x', expand=True, ipady=9)
            def choose(variable=var):
                path=filedialog.askdirectory(parent=self,title=gm('Seleccionar carpeta','Select folder','Selecionar pasta'))
                if path and path not in [p.strip() for p in variable.get().split('|')]:
                    variable.set(' | '.join(filter(None,(variable.get().strip(),path))))
            ttk.Button(row,text=gt('add'),command=choose,style='TP.TButton').pack(side='left',padx=(8,0))
            if var is self.filler_dir:
                # En vez de cortar un programa al llegar a un evento fijado o a la medianoche: mapa de clima.
                dark_check(sources,gt('weather_fill'),self.weather_fill).pack(anchor='w')
                hint=label(sources,gt('weather_fill_hint'),9,color=MUTED)
                hint.configure(wraplength=560,justify='left');hint.pack(anchor='w',pady=(2,8))
            if var is self.ads_dir:
                # Piezas fijas de cada tanda: "Inicio / Fin de espacio publicitario".
                for caption, piece in ((gt('break_open'), self.ads_open), (gt('break_close'), self.ads_close)):
                    label(sources,caption,9,color=MUTED).pack(anchor='w',pady=(0,4))
                    row=tk.Frame(sources,bg=CARD);row.pack(fill='x',pady=(0,8))
                    dark_entry(row, piece).pack(side='left', fill='x', expand=True, ipady=7)
                    def choose_piece(variable=piece, title=caption):
                        path=filedialog.askopenfilename(parent=self,title=title,filetypes=[
                            ('Video',' '.join('*'+e for e in sorted(MEDIA_EXTENSIONS))),('Todos','*.*')])
                        if path:variable.set(path)
                    ttk.Button(row,text=gt('choose_file'),command=choose_piece,style='TP.TButton').pack(side='left',padx=(8,0))
                    ttk.Button(row,text=gt('clear'),command=lambda variable=piece: variable.set(''),
                               style='Quiet.TP.TButton').pack(side='left',padx=(6,0))
        ttk.Button(sources,text=gt('library'),command=self.open_library,style='Quiet.TP.TButton').pack(anchor='w',pady=(0,10))
        # Relleno musical: clips enteros + tandas en los tiempos libres entre eventos fijados.
        label(sources,gt('music'),10,True).pack(anchor='w',pady=(3,4))
        dark_check(sources,gt('music_enable'),self.music_enabled).pack(anchor='w')
        label(sources,gt('music_hint'),9,color=MUTED).pack(anchor='w',pady=(2,6))
        label(sources,gt('music_dir'),9,color=MUTED).pack(anchor='w',pady=(0,4))
        row=tk.Frame(sources,bg=CARD);row.pack(fill='x',pady=(0,8))
        dark_entry(row, self.music_dir).pack(side='left', fill='x', expand=True, ipady=7)
        def choose_music():
            path=filedialog.askdirectory(parent=self,title=gt('music_dir'))
            if path and path not in [p.strip() for p in self.music_dir.get().split('|')]:
                self.music_dir.set(' | '.join(filter(None,(self.music_dir.get().strip(),path))))
        ttk.Button(row,text=gt('add'),command=choose_music,style='TP.TButton').pack(side='left',padx=(8,0))
        music_row=tk.Frame(sources,bg=CARD);music_row.pack(fill='x',pady=(0,6))
        label(music_row,gt('music_block'),9,color=MUTED).pack(side='left')
        dark_entry(music_row, self.music_block, width=7).pack(side='left', padx=(6,14), ipady=5)
        label(music_row,gt('artist_gap'),9,color=MUTED).pack(side='left')
        dark_spinbox(music_row, self.artist_gap, 0, 20, width=4).pack(side='left', padx=(6,4), ipady=5)
        label(music_row,gt('clips'),9,color=MUTED).pack(side='left')
        order_row=tk.Frame(sources,bg=CARD);order_row.pack(fill='x',pady=(0,10))
        label(order_row,gt('music_order'),9,color=MUTED).pack(side='left',padx=(0,8))
        for value in MUSIC_ORDERS:
            ttk.Radiobutton(order_row,text=gt('order_'+value),variable=self.music_order,value=value,
                            style='TP.TRadiobutton').pack(side='left',padx=(0,8))
        label(sources,gt('analysis_tool'),9,color=MUTED).pack(anchor='w',pady=(0,5))
        row=tk.Frame(sources,bg=CARD);row.pack(fill='x')
        dark_entry(row, self.ffprobe_path).pack(side='left', fill='x', expand=True, ipady=9)
        def choose_probe():
            path=filedialog.askopenfilename(parent=self,title=gm('Seleccionar ffprobe','Select ffprobe','Selecionar ffprobe'),
                                          filetypes=[('ffprobe','ffprobe.exe'),(gm('Todos','All','Todos'),'*.*')])
            if path:self.ffprobe_path.set(path)
        ttk.Button(row,text=gt('browse'),command=choose_probe,style='TP.TButton').pack(side='left',padx=(8,0))

        timing=card(body,gt('week'),gt('week_sub'))
        timing.grid(row=0,column=1,sticky='nsew')
        auto_toggle=dark_check(timing,gt('grid_auto'),self.grid_auto);auto_toggle.pack(anchor='w',pady=(0,8))
        holder=tk.Frame(timing,bg=CARD);holder.pack(fill='x',pady=(0,14))
        durations=tk.Frame(holder,bg=CARD)
        for caption,var in [(gt('program_min'),self.content_minutes),(gt('ad_min'),self.ad_minutes)]:
            col=tk.Frame(durations,bg=CARD);col.pack(side='left',fill='x',expand=True,padx=(0,12))
            label(col,caption,10,True).pack(anchor='w',pady=(0,6))
            dark_entry(col, var, width=9).pack(fill='x', ipady=7)
        grid_frame=tk.Frame(holder,bg=CARD)
        for index,(caption,var) in enumerate([(gt('grid_slot'),self.grid_slot),(gt('grid_breaks'),self.grid_breaks),
                                              (gt('grid_min'),self.grid_min),(gt('grid_max'),self.grid_max)]):
            col=tk.Frame(grid_frame,bg=CARD);col.grid(row=index//2,column=index%2,sticky='ew',padx=(0,12),pady=(0,8))
            label(col,caption,10,True).pack(anchor='w',pady=(0,6))
            dark_entry(col, var, width=9).pack(fill='x', ipady=7)
        grid_frame.columnconfigure(0,weight=1);grid_frame.columnconfigure(1,weight=1)
        hint=label(grid_frame,gt('grid_hint'),9,color=MUTED);hint.configure(wraplength=460,justify='left')
        hint.grid(row=2,column=0,columnspan=2,sticky='w')
        def toggle_grid():
            if self.grid_auto.get():durations.pack_forget();grid_frame.pack(fill='x')
            else:grid_frame.pack_forget();durations.pack(fill='x')
        auto_toggle.configure(command=toggle_grid);toggle_grid()
        label(timing,gt('save_target'),10,True).pack(anchor='w',pady=(0,6))
        modes=tk.Frame(timing,bg=CARD);modes.pack(fill='x')
        ttk.Radiobutton(modes,text=gt('next_week'),variable=self.mode,value='next',style='TP.TRadiobutton').pack(side='left',fill='x',expand=True,padx=(0,6))
        ttk.Radiobutton(modes,text=gt('active_week'),variable=self.mode,value='active',style='TP.TRadiobutton').pack(side='left',fill='x',expand=True)
        live=tk.Frame(timing,bg=CARD);live.pack(fill='x',pady=(16,8))
        self.live_summary=label(live,gt('lives',n=len(self.lives)),10,color=MUTED)
        self.live_summary.pack(side='left')
        ttk.Button(live,text=gt('configure_lives'),command=self.open_lives,style='TP.TButton').pack(side='right')
        fixed=tk.Frame(timing,bg=CARD);fixed.pack(fill='x',pady=(0,8))
        self.fixed_summary=label(fixed,gt('fixed',n=len(self.fixed_movies)),10,color=MUTED)
        self.fixed_summary.pack(side='left')
        ttk.Button(fixed,text=gt('fixed_movies'),command=self.open_fixed_movies,style='TP.TButton').pack(side='right')
        series=tk.Frame(timing,bg=CARD);series.pack(fill='x',pady=(0,8))
        self.series_summary=label(series,gt('series',n=len(self.scheduled_series)),10,color=MUTED)
        self.series_summary.pack(side='left')
        ttk.Button(series,text=gt('scheduled_series'),command=self.open_series,style='TP.TButton').pack(side='right')
        ttk.Button(timing,text=gt('templates'),command=self.open_templates,style='TP.TButton').pack(fill='x')
        label(timing,gt('transitions'),10,True).pack(anchor='w',pady=(14,6))
        grid=tk.Frame(timing,bg=CARD);grid.pack(fill='x')
        grid.columnconfigure(1,weight=1)
        for row_index,group in enumerate(TRANSITION_GROUPS):
            name_var,ms_var=self.transition_vars[group]
            label(grid,gt('tr_'+group),9,color=MUTED).grid(row=row_index,column=0,sticky='w',padx=(0,8),pady=3)
            ttk.Combobox(grid,textvariable=name_var,values=list(TRANSITION_LABELS.values()),
                         state='readonly',width=14).grid(row=row_index,column=1,sticky='ew',pady=3)
            dark_spinbox(grid,ms_var,0,10000,width=6).grid(row=row_index,column=2,padx=(6,0),pady=3)
            label(grid,'ms',9,color=MUTED).grid(row=row_index,column=3,padx=(4,0))

        overview=tk.Frame(area,bg=BG);overview.pack(fill='x',padx=26,pady=(12,8))
        label(overview,gt('summary'),13,True).pack(side='left')
        self.summary_count=label(overview,gt('preview'),9,color=MUTED)
        self.summary_count.pack(side='right')
        table_frame=tk.Frame(area,bg=CARD,highlightbackground=BORDER,highlightthickness=1)
        table_frame.pack(fill='both',expand=True,padx=26)
        columns=('día','items','peliculas','tandas','vivos','inicio','fin')
        self.tree=ttk.Treeview(table_frame,columns=columns,show='headings',height=2,style='TP.Treeview')  # alto mínimo; con lugar disponible se estira
        for name,caption,width in zip(columns,(gt('day'),gt('items'),gt('programs_col'),gt('ads_col'),gt('lives_col'),gt('start'),gt('end')),(150,100,110,90,90,110,110)):
            self.tree.heading(name,text=caption);self.tree.column(name,width=width,anchor='w' if name=='día' else 'center',minwidth=65)
        scrollbar=ttk.Scrollbar(table_frame,orient='vertical',command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right',fill='y');self.tree.pack(fill='both',expand=True)
        self.tree.tag_configure('alternate',background='#172335')
        self.empty_hint=label(table_frame,gt('empty'),11,color=MUTED)
        self.empty_hint.place(relx=0.5,rely=0.55,anchor='center')

        self.analysis_bar=ttk.Progressbar(self,mode='indeterminate',style='TP.Horizontal.TProgressbar')
        self.status=label(self,gt('ready'),9,color=MUTED)
        self.status.configure(wraplength=1050,justify='left',height=2)
        # Botones, estado y barra se ubican antes que el área desplazable:
        # si falta alto se achica el área, nunca los botones de abajo.
        footer=tk.Frame(self,bg='#101a28',padx=26,pady=14);footer.pack(fill='x',side='bottom',before=canvas)
        self.status.pack(fill='x',side='bottom',padx=26,pady=(0,8),before=canvas)
        self.analysis_bar.pack(fill='x',side='bottom',padx=26,pady=(12,6),before=canvas)
        self.generate_button=ttk.Button(footer,text=gt('generate'),command=self.generate,style='Primary.TP.TButton')
        self.generate_button.pack(side='left')
        self.cancel_button=ttk.Button(footer,text=gt('cancel'),command=self.cancel_analysis,state='disabled',style='Quiet.TP.TButton')
        self.cancel_button.pack(side='left',padx=10)
        self.generate_month_button=ttk.Button(footer,text=gt('generate_month'),command=self.generate_month,style='TP.TButton')
        self.generate_month_button.pack(side='left',padx=(0,10))
        ttk.Button(footer,text=gt('subtasks'),command=self.review_subtasks,style='TP.TButton').pack(side='left')
        self.publish_button=ttk.Button(footer,text=gt('load_editor'),command=self.apply_to_editor,state='disabled',style='Next.TP.TButton')
        self.publish_button.pack(side='right')

    def invalidate(self):
        self.payload = None
        self.empty_hint.place(relx=0.5,rely=0.55,anchor='center')
        self.summary_count.configure(text=gt('preview'))
        self.publish_button.configure(state="disabled")
        for child in self.tree.get_children():
            self.tree.delete(child)
        self.status.configure(text=gm("Configuración modificada: generá otra propuesta.",
                                      "Settings changed: generate a new proposal.",
                                      "Configuração alterada: gere outra proposta."))

    def open_templates(self):
        TemplatesDialog(self, self.templates, self.templates_saved,
                        self.vmix_inputs)

    def templates_saved(self, templates):
        self.templates = templates
        self.invalidate()
        self.persist_settings()

    def review_subtasks(self):
        if not self.payload:
            messagebox.showinfo(gm("Propuesta", "Proposal", "Proposta"),
                                gm("Primero generá la propuesta.", "Generate the proposal first.", "Gere a proposta primeiro."), parent=self)
            return
        window = tk.Toplevel(self)
        window.title(gm("Subtareas generadas · Sólo lectura", "Generated subtasks · Read only", "Subtarefas geradas · Somente leitura"))
        window.geometry("950x500")
        frame = ttk.Frame(window)
        frame.pack(fill="both", expand=True)
        view = ttk.Treeview(frame, columns=("day", "time", "name", "action", "delay", "duration", "input", "text", "description"), show="headings")
        for col, label in zip(view['columns'], gm(("Día", "Hora", "Elemento", "Acción", "Inicio s", "Duración s", "Input", "Headline", "Description"),
                                              ("Day", "Time", "Item", "Action", "Start s", "Duration s", "Input", "Headline", "Description"),
                                              ("Dia", "Hora", "Item", "Ação", "Início s", "Duração s", "Input", "Headline", "Description"))):
            view.heading(col, text=label)
            view.column(col, width=110)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=view.yview)
        view.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=view.xview)
        view.configure(xscrollcommand=horizontal.set)
        horizontal.pack(side="bottom", fill="x")
        view.pack(fill="both", expand=True)
        for day, rows in self.payload['days'].items():
            for row in rows:
                for sub in row['subtasks']:
                    view.insert("", "end", values=(day, row['hora_inicio'], row['nombre'], sub['accion'], sub['seek'], sub['duracion'], sub['input'], sub['value'], sub.get('value_2', '')))

    def open_library(self):
        LibraryDialog(self, self.libraries, self.library_saved)

    def library_saved(self, libraries):
        self.invalidate()
        self.libraries = libraries
        programs = [x["path"] for x in libraries if x.get("type") == "PROGRAMAS"]
        ads = [x["path"] for x in libraries if x.get("type") == "TANDAS"]
        fillers = [x["path"] for x in libraries if x.get("type") == "RELLENO"]
        music = [x["path"] for x in libraries if x.get("type") == "MUSICA"]
        self.content_dir.set(" | ".join(programs))
        self.ads_dir.set(" | ".join(ads))
        self.filler_dir.set(" | ".join(fillers))
        if music:
            self.music_dir.set(" | ".join(music))
        self.persist_settings()

    def open_lives(self):
        LivesDialog(self, self.lives, self.input_values, self.lives_saved)

    def lives_saved(self, lives):
        self.invalidate()
        self.lives = lives
        self.live_summary.configure(text=gt('lives', n=len(lives)))
        self.persist_settings()

    def open_fixed_movies(self):
        FixedMoviesDialog(self, self.fixed_movies, self.fixed_movies_saved)

    def fixed_movies_saved(self, movies):
        self.invalidate()
        self.fixed_movies = movies
        self.fixed_summary.configure(text=gt('fixed', n=len(movies)))
        self.persist_settings()

    def open_series(self):
        SeriesDialog(self, self.scheduled_series, self.series_saved)

    def series_saved(self, series):
        self.invalidate()
        self.scheduled_series = series
        self.series_summary.configure(text=gt('series', n=len(series)))
        self.persist_settings()

    def chosen_transitions(self):
        """{grupo: [función, ms]} tal como está en pantalla."""
        chosen = {}
        for group, (name_var, ms_var) in self.transition_vars.items():
            try:
                ms = ms_var.get()
            except tk.TclError:          # campo vacío o con letras
                ms = DEFAULT_TRANSITION_MS
            chosen[group] = [clean_transition(name_var.get()), clean_transition_ms(ms)]
        return chosen

    def _duration_setting(self, variable, fallback):
        """Se guarda como entero si son minutos justos, para que lo lean versiones viejas."""
        try:
            return duration_value(duration_seconds(variable.get(), fallback))
        except ValueError:
            return fallback

    def _artist_gap(self):
        try:
            return max(0, int(self.artist_gap.get()))
        except (tk.TclError, ValueError):
            return 3

    def music_request(self):
        """Parte del pedido de generación que corresponde al relleno musical."""
        return dict(music_enabled=bool(self.music_enabled.get()), music_dir=self.music_dir.get().strip(),
                    music_block=self.music_block.get().strip(), music_order=self.music_order.get(),
                    artist_gap=self._artist_gap())

    def grid_request(self):
        """Parte del pedido de generación que corresponde a la grilla automática."""
        return dict(grid_auto=bool(self.grid_auto.get()), grid_slot=self.grid_slot.get().strip(),
                    grid_breaks=self.grid_breaks.get().strip(), grid_min=self.grid_min.get().strip(),
                    grid_max=self.grid_max.get().strip(), weather_fill=bool(self.weather_fill.get()))

    @staticmethod
    def check_request_durations(request):
        auto = grid_auto_options(request)
        if auto:
            # Mismas validaciones que el cálculo real (bloque, cantidad, mínimo/máximo).
            plan_breaks(1, auto["slot"], auto["breaks"], auto["min_break"], auto["max_break"])
        values = [duration_seconds(request['content_minutes'], 24), duration_seconds(request['ad_minutes'], 3)]
        if request.get('music_enabled'):
            values.append(duration_seconds(request.get('music_block'), 15))
        if any(value <= 0 for value in values):
            raise ValueError(gt('bad_durations'))

    def persist_settings(self):
        save_generator_settings({"content_dir": self.content_dir.get(), "ads_dir": self.ads_dir.get(),
                                 "filler_dir": self.filler_dir.get(),
                                 "ads_open": self.ads_open.get(), "ads_close": self.ads_close.get(),
                                 "transitions": self.chosen_transitions(),
                                 "content_minutes": self._duration_setting(self.content_minutes, 24),
                                 "ad_minutes": self._duration_setting(self.ad_minutes, 3),
                                 **self.grid_request(),
                                 "music_enabled": bool(self.music_enabled.get()), "music_dir": self.music_dir.get(),
                                 "music_block": self._duration_setting(self.music_block, 15),
                                 "music_order": self.music_order.get(), "artist_gap": self._artist_gap(),
                                 "live_start": self.live_start.get(), "live_end": self.live_end.get(),
                                 "live_input": self.live_input.get(), "mode": self.mode.get(),
                                 "libraries": self.libraries, "lives": self.lives,
                                 "fixed_movies": self.fixed_movies,
                                 "scheduled_series": self.scheduled_series,
                                 "subtask_templates": self.templates})

    def set_busy(self, busy):
        self.busy = busy
        if busy:
            self.analysis_bar.start(12)
            self.saved_widget_states = []
            def disable(parent):
                for widget in parent.winfo_children():
                    if widget is self.cancel_button:
                        continue
                    if isinstance(widget, (ttk.Button, ttk.Entry, ttk.Combobox, ttk.Spinbox,
                                           ttk.Radiobutton, tk.Entry, tk.Spinbox, tk.Checkbutton)):
                        self.saved_widget_states.append((widget, widget.cget('state')))
                        widget.configure(state='disabled')
                    disable(widget)
            disable(self)
            self.cancel_button.configure(state='normal')
        else:
            self.analysis_bar.stop()
            self.analysis_bar.configure(value=0)
            for widget, state in self.saved_widget_states:
                widget.configure(state=state)
            self.saved_widget_states = []
            self.cancel_button.configure(state='disabled')
            self.publish_button.configure(state='normal' if self.payload else 'disabled')

    def close_dialog(self):
        self.cancel_event.set()
        if self.poll_id is not None:
            self.after_cancel(self.poll_id)
            self.poll_id = None
        # The daemon worker never accesses widgets or writes files after closing.
        self.destroy()

    def cancel_analysis(self):
        self.cancel_event.set()
        self.cancel_button.configure(state='disabled')
        self.status.configure(text=gm('Cancelando… Si Windows está esperando a la red, puede demorar. Podés cerrar esta ventana.',
                                      'Cancelling… If Windows is waiting for the network it may take a while. You can close this window.',
                                      'Cancelando… Se o Windows estiver aguardando a rede, pode demorar. Você pode fechar esta janela.'))

    def generate(self):
        if self.busy:
            return
        try:
            request = dict(content_dir=self.content_dir.get().strip(), ads_dir=self.ads_dir.get().strip(),
                filler_dir=self.filler_dir.get().strip(),
                ffprobe=self.ffprobe_path.get().strip(), content_minutes=self.content_minutes.get(),
                ad_minutes=self.ad_minutes.get(), lives=deepcopy(self.lives),
                fixed_movies=deepcopy(self.fixed_movies), templates=deepcopy(self.templates),
                scheduled_series=deepcopy(self.scheduled_series),
                ads_open=self.ads_open.get().strip(), ads_close=self.ads_close.get().strip(),
                transitions=self.chosen_transitions(),
                vmix_url=self.vmix_url, **self.grid_request(), **self.music_request())
            self.check_request_durations(request)
            self.persist_settings()
        except Exception as exc:
            messagebox.showerror(gm('Generador', 'Generator', 'Gerador'), str(exc), parent=self)
            return
        self.invalidate()
        self.cancel_event = threading.Event()
        self.analysis_results = queue.Queue()
        self.analysis_progress = queue.Queue(maxsize=1)
        self.set_busy(True)
        self.status.configure(text=gm('Iniciando análisis en segundo plano…', 'Starting analysis in the background…',
                                      'Iniciando análise em segundo plano…'), fg='#20c7e8', wraplength=990)
        progress_queue = self.analysis_progress
        def progress(message):
            # Keep only the latest update; large folders cannot flood the UI queue.
            try:
                progress_queue.get_nowait()
            except queue.Empty:
                pass
            try:
                progress_queue.put_nowait(message)
            except queue.Full:
                pass
        threading.Thread(target=analysis_worker,
            args=(request, self.cancel_event, self.analysis_results, progress), daemon=True).start()
        self.poll_id = self.after(100, self.poll_analysis)

    def poll_analysis(self):
        if not self.winfo_exists():
            return
        try:
            progress = self.analysis_progress.get_nowait()
            if not self.cancel_event.is_set():
                self.status.configure(text=progress)
        except queue.Empty:
            pass
        try:
            kind, value = self.analysis_results.get_nowait()
        except queue.Empty:
            self.poll_id = self.after(100, self.poll_analysis)
            return
        if self.cancel_event.is_set():
            kind = 'cancelled'
        try:
            if kind == 'cancelled':
                self.status.configure(text=gm('Análisis cancelado. No se cargó ni publicó ninguna propuesta.',
                                              'Analysis cancelled. No proposal was loaded or published.',
                                              'Análise cancelada. Nenhuma proposta foi carregada nem publicada.'))
            elif kind == 'error':
                self.status.configure(text=gm('No se pudo generar la programación.', 'The schedule could not be generated.',
                                              'Não foi possível gerar a programação.'), fg='#ff6577')
                messagebox.showerror(gm('Generador', 'Generator', 'Gerador'), value, parent=self)
            else:
                payload, warnings = value
                self._show_payload_in_editor(payload, warnings)
        except Exception as exc:
            self.payload = None
            messagebox.showerror(gm('Generador', 'Generator', 'Gerador'), str(exc), parent=self)
        finally:
            self.set_busy(False)

    def _show_payload_in_editor(self, payload, warnings):
        """Carga una semana generada en el editor: es la misma propuesta de
        siempre, sin publicar todavía. La usan tanto una generación normal
        como la semana 1 de 'Generar varias semanas'."""
        atomic_json(GENERATOR_DIR / 'draft_schedule.json', payload)
        self.payload = payload
        self.empty_hint.place_forget()
        total = sum(map(len, payload['days'].values()))
        self.summary_count.configure(text=gm(f"{total} elementos  ·  Sin publicar", f"{total} items  ·  Not published",
                                             f"{total} itens  ·  Não publicado"))
        for day in DAYS:
            rows = payload['days'][day]
            counts = {kind: sum(row['tipo'] == kind for row in rows) for kind in ('PELICULA', 'TANDA', 'VIVO')}
            end = max((hms_to_seconds(row['hora_inicio']) + row['duracion'] for row in rows), default=0)
            self.tree.insert('', 'end', tags=('alternate',) if DAYS.index(day) % 2 else (), values=(display_day(day), len(rows), counts['PELICULA'], counts['TANDA'], counts['VIVO'], rows[0]['hora_inicio'] if rows else '—', seconds_to_hms(end)))
        self.status.configure(text=gm(f"Propuesta lista: {sum(map(len, payload['days'].values()))} elementos · {len(warnings)} aviso(s).",
                                          f"Proposal ready: {sum(map(len, payload['days'].values()))} items · {len(warnings)} warning(s).",
                                          f"Proposta pronta: {sum(map(len, payload['days'].values()))} itens · {len(warnings)} aviso(s)."), fg='#35d07f')
        if warnings:
            messagebox.showwarning(gm('Avisos de generación', 'Generation warnings', 'Avisos de geração'), '\n'.join(warnings[:15]), parent=self)

    def generate_month(self):
        if self.busy:
            return
        weeks = simpledialog.askinteger(gt('weeks_prompt_title'), gt('weeks_prompt_message'),
                                        initialvalue=4, minvalue=1, maxvalue=12, parent=self)
        if not weeks:
            return  # canceló el diálogo
        try:
            request = dict(content_dir=self.content_dir.get().strip(), ads_dir=self.ads_dir.get().strip(),
                filler_dir=self.filler_dir.get().strip(),
                ffprobe=self.ffprobe_path.get().strip(), content_minutes=self.content_minutes.get(),
                ad_minutes=self.ad_minutes.get(), lives=deepcopy(self.lives),
                fixed_movies=deepcopy(self.fixed_movies), scheduled_series=deepcopy(self.scheduled_series),
                ads_open=self.ads_open.get().strip(), ads_close=self.ads_close.get().strip(),
                transitions=self.chosen_transitions(),
                vmix_url=self.vmix_url, **self.grid_request(), **self.music_request())
            self.check_request_durations(request)
            self.persist_settings()
        except Exception as exc:
            messagebox.showerror(gm('Generador', 'Generator', 'Gerador'), str(exc), parent=self)
            return
        self.invalidate()
        self.pending_weeks = weeks
        self.cancel_event = threading.Event()
        self.analysis_results = queue.Queue()
        self.analysis_progress = queue.Queue(maxsize=1)
        self.set_busy(True)
        self.status.configure(text=gm('Iniciando análisis en segundo plano…', 'Starting analysis in the background…',
                                      'Iniciando análise em segundo plano…'), fg='#20c7e8', wraplength=990)
        progress_queue = self.analysis_progress
        def progress(message):
            try:
                progress_queue.get_nowait()
            except queue.Empty:
                pass
            try:
                progress_queue.put_nowait(message)
            except queue.Full:
                pass
        threading.Thread(target=month_worker,
            args=(request, weeks, self.cancel_event, self.analysis_results, progress), daemon=True).start()
        self.poll_id = self.after(100, self.poll_month_analysis)

    def poll_month_analysis(self):
        if not self.winfo_exists():
            return
        try:
            progress = self.analysis_progress.get_nowait()
            if not self.cancel_event.is_set():
                self.status.configure(text=progress)
        except queue.Empty:
            pass
        try:
            kind, value = self.analysis_results.get_nowait()
        except queue.Empty:
            self.poll_id = self.after(100, self.poll_month_analysis)
            return
        if self.cancel_event.is_set():
            kind = 'cancelled'
        try:
            if kind == 'cancelled':
                self.status.configure(text=gm('Análisis cancelado. No se cargó ni publicó ninguna propuesta.',
                                              'Analysis cancelled. No proposal was loaded or published.',
                                              'Análise cancelada. Nenhuma proposta foi carregada nem publicada.'))
            elif kind == 'error':
                self.status.configure(text=gm('No se pudo generar la programación.', 'The schedule could not be generated.',
                                              'Não foi possível gerar a programação.'), fg='#ff6577')
                messagebox.showerror(gm('Generador', 'Generator', 'Gerador'), value, parent=self)
            else:
                semanas, errors = value
                if (len(semanas) > 1 and self.on_apply_month
                        and messagebox.askyesno(gt('publish_batch_title'), gt('publish_batch_message'), parent=self)):
                    if self.on_apply_month(semanas):
                        self.destroy()
                        return
                    # El usuario revisó y no confirmó: queda la propuesta
                    # de la semana 1 cargada igual, como generación normal.
                self._show_payload_in_editor(semanas[0]['payload'], errors)
                if len(semanas) > 1:
                    folder = filedialog.askdirectory(parent=self, title=gt('month_export_title'))
                    if folder:
                        for item in semanas[1:]:
                            payload_to_excel(item['payload'], str(Path(folder) / gm(f"Semana {item['semana']}.xlsx", f"Week {item['semana']}.xlsx", f"Semana {item['semana']}.xlsx")))
                        self.status.configure(text=gt('month_exported', folder=folder), fg='#35d07f')
                    else:
                        self.status.configure(text=gt('month_done', weeks=len(semanas)), fg='#35d07f')
                else:
                    self.status.configure(text=gt('month_export_skip'), fg='#35d07f')
        except Exception as exc:
            self.payload = None
            messagebox.showerror(gm('Generador', 'Generator', 'Gerador'), str(exc), parent=self)
        finally:
            self.set_busy(False)

    def apply_to_editor(self):
        if not self.payload:
            return
        try:
            if self.on_apply is None:
                raise ValueError(gm("Abrí el generador desde TopoPro Schedule.", "Open the generator from TopoPro Schedule.",
                                     "Abra o gerador a partir do TopoPro Schedule."))
            if self.on_apply(self.payload, self.mode.get()):
                self.destroy()
        except Exception as exc:
            messagebox.showerror(gm("Cargar propuesta", "Load proposal", "Carregar proposta"), str(exc), parent=self)
