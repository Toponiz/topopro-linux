import csv
import shutil
import tkinter as tk
from topopro_brand import apply_tk, tk_logo

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    DND_AVAILABLE = True
except Exception:
    DND_AVAILABLE = False
    DND_FILES = None
    TkinterDnD = None
from topopro_widgets import FlowFrame, ToggleSwitch, ajustar_a_pantalla
import topopro_musica_fondo as musica_fondo
import topopro_redundancy as redundancia
import topopro_multilista as multilista
import topopro_reemplazo as reemplazo
import topopro_asrun as asrun
import topopro_alertas as alertas
import topopro_informes as informes
from topopro_red import ruta_para
import json
from tkinter import ttk, messagebox, filedialog, simpledialog
import tkinter.font as tkfont
import requests
import sqlite3
import threading
import queue
import random
import time
import pandas as pd
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
import os
import re
import sys
import subprocess
import urllib.parse
import traceback
import ctypes
from pathlib import Path

# --- FUNCIÓN PARA EXEs ---
def resource_path(relative_path):
    """ Obtiene la ruta absoluta al recurso, funciona para dev y para PyInstaller """
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

def _ffprobe_valido(candidato):
    if not candidato or not Path(candidato).is_file():
        return ""
    try:
        r = subprocess.run([str(candidato), "-version"], capture_output=True, timeout=8,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return str(candidato) if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def find_ffprobe():
    """Misma búsqueda que el resto de la suite: primero la copia de bin
    que trae el instalador, después el PATH."""
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    candidatos = [base / "bin" / "ffprobe.exe", base / "bin" / "ffprobe",
                  base / "ffprobe.exe", base / "ffprobe"]
    for c in candidatos:
        ok = _ffprobe_valido(c)
        if ok:
            return ok
    return _ffprobe_valido(shutil.which("ffprobe") or shutil.which("ffprobe.exe"))


DEFAULT_VMIX_URL = "http://127.0.0.1:8088/api/"
TITLE_INPUT = "Title 6- Top Deck.gtzip" 
TICKER_INPUT = "Ticker 1 - Bottom.gtzip"
BLACK_INPUT = "Negro"
PRELOAD_BEFORE_SECONDS = 300
PRELOAD_RETRY_SECONDS = 15
# En la entrada y la salida de tanda el siguiente se precarga a los 1,5 s.
PRECARGA_BORDE_TANDA_SEGUNDOS = 1.5
# Margen después de la transición antes de borrar el input que salió del aire.
BORRAR_INPUT_DESPUES_SEGUNDOS = 5
# Si un ítem sale más atrasado que esto respecto de su hora (grilla empujada a
# propósito por una tanda manual, extender vivo, etc.) no se lo corta por
# horario: dura lo que dura, como antes.
TOLERANCIA_CORTE_HORARIO_SEGUNDOS = 20

# Transiciones de entrada que se pueden elegir en Schedule (funciones de TopoPro Engine).
TRANSICIONES_VMIX = ("Cut", "Fade", "Wipe", "WipeReverse", "VerticalWipe", "VerticalWipeReverse",
                     "Slide", "SlideReverse", "VerticalSlide", "VerticalSlideReverse", "Zoom",
                     "Stinger1", "Stinger2", "Stinger3", "Stinger4")


def normalizar_transicion(tipo, duracion_ms):
    tipo = str(tipo or "").strip()
    tipo = next((t for t in TRANSICIONES_VMIX if t.lower() == tipo.lower()), "Cut")
    try:
        duracion_ms = max(0, min(10000, int(duracion_ms)))
    except (TypeError, ValueError):
        duracion_ms = 1000
    if duracion_ms == 0 and not tipo.startswith("Stinger"):
        tipo = "Cut"
    return tipo, duracion_ms

# VALORES INICIALES POR DEFECTO DEL LOGO
LOGO_ZOOM = "0.737"
LOGO_PAN_X = "0.8173599"
LOGO_PAN_Y = "0.5401928"

# --- DATOS ESCRIBIBLES DE TOPOPRO ---
# Los ejecutables instalados viven normalmente en Program Files, donde una
# aplicación estándar no debe intentar crear/modificar su base de datos.
# Por eso la base y el registro se guardan en ProgramData.
DATA_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_NAME = str(DATA_DIR / "playout_pro.db")
LOG_FILE = str(DATA_DIR / "registro_emision.txt")
# Keys de los inputs de archivo que creó el Playout: al arrancar se borran
# los que hayan quedado de una ejecución anterior.
PLAYOUT_INPUTS_FILE = DATA_DIR / "playout_inputs.json"

LOCAL_BREAK_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro" / "LocalBreak"
LOCAL_BREAK_COMMAND_FILE = LOCAL_BREAK_DIR / "local_break_command.json"


LANG_CONFIG_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro"
LANG_CONFIG_FILE = LANG_CONFIG_DIR / "config.json"

TRANSLATIONS = {
    "es": {
        "waiting": "Esperando inicio...",
        "type": "Tipo:", "name": "Nombre:", "duration": "Duración (s):",
        "start_time": "Hora inicio (HH:MM:SS):", "seek": "Seek / Delay (s):",
        "search": "📂 Buscar", "add_main": "➕ AGREGAR PRINCIPAL",
        "optional_headline": "Headline Opcional:", "optional_description": "Description Opcional:",
        "record": "🔴 GRABAR", "free": "➕ LIBRE",
        "scheduled_day": "📅 DÍA PROGRAMADO:", "open_schedule": "📅 ABRIR SCHEDULE",
        "open_switch": "🎚 ABRIR SWITCH", "open_titles": "🖼 ABRIR TITLES", "delete": "❌ ELIMINAR",
        "remove_day": "🗑️ REMOVER TODO DÍA", "skip": "⏭️ SALTAR",
        "stop": "🛑 STOP", "live_button": "🔴 VIVO", "monitor": "📋 MONITOR",
        "monitor_started": "Monitor de actividad iniciado.",
        "lb_file_missing": "LOCAL BREAK: archivo de tanda inexistente: {ruta}",
        "lb_listadd_failed": "LOCAL BREAK: ListAdd falló: {detalle}",
        "lb_vmix_rejected": "LOCAL BREAK: vMix rechazó el archivo: {respuesta}",
        "lb_select_not_confirmed": "LOCAL BREAK: SelectIndex no fue confirmado por vMix.",
        "lb_preload_confirmed": "LOCAL BREAK: precarga confirmada por vMix desde {motivo}: {nombre} | {ruta}",
        "lb_preload_failed": "LOCAL BREAK: no se pudo precargar la tanda: {error}",
        "lb_entry_ignored": "LOCAL BREAK: entrada ignorada; ya estaba activo ({trigger}).",
        "lb_no_break": "LOCAL BREAK: no existe ninguna TANDA en la programación.",
        "lb_entry": "LOCAL BREAK: entrada por {trigger}. Se dispara TANDA '{nombre}'.",
        "lb_secure_reload": "LOCAL BREAK: recarga segura activada; la tanda se recargará al salir al aire.",
        "lb_exit_ignored": "LOCAL BREAK: salida ignorada; no estaba activo ({trigger}).",
        "lb_no_return": "LOCAL BREAK: no se encontró ningún VIVO ni punto de retorno.",
        "lb_exit": "LOCAL BREAK: salida por {trigger}. Retorno a '{nombre}'.",
        "schedule_opened": "Schedule abierto: {target}",
        "schedule_already_open": "Se intentó abrir Schedule, pero ya estaba en ejecución.",
        "next_schedule_error": "Error leyendo próximo Schedule: {error}",
        "next_week_activated": "La próxima semana se activó automáticamente.",
        "next_week_activation_failed": "No se pudo activar la próxima semana: {error}",
        "schedule_watch_error": "Error observando Schedule: {error}",
        "overlay_config_loaded_error": "No se pudo cargar la configuración de overlays: {error}",
        "overlay_config_saved": "Configuración de overlays posteriores a la tanda guardada.",
        "overlay_config_save_error": "No se pudo guardar la configuración de overlays: {error}",
        "start_restart": "🚀 INICIAR / REINICIAR", "language": "Idioma:",
        "language_changed": "Idioma cambiado. Reiniciá TopoPro Playout para aplicarlo.",
        "movie": "PELÍCULA", "break": "TANDA", "live": "VIVO",
        "monday": "Lunes", "tuesday": "Martes", "wednesday": "Miércoles",
        "thursday": "Jueves", "friday": "Viernes", "saturday": "Sábado", "sunday": "Domingo",
        "status": "Estado", "emission": "Emisión", "start_col": "Hora Inicio",
        "duration_col": "Duración", "pending": "PENDIENTE", "missing": "FALTA",
    },
    "en": {
        "waiting": "Waiting to start...",
        "type": "Type:", "name": "Name:", "duration": "Duration (s):",
        "start_time": "Start time (HH:MM:SS):", "seek": "Seek / Delay (s):",
        "search": "📂 Browse", "add_main": "➕ ADD MAIN",
        "optional_headline": "Optional Headline:", "optional_description": "Optional Description:",
        "record": "🔴 RECORD", "free": "➕ CUSTOM",
        "scheduled_day": "📅 SCHEDULED DAY:", "open_schedule": "📅 OPEN SCHEDULE",
        "open_switch": "🎚 OPEN SWITCH", "open_titles": "🖼 OPEN TITLES", "delete": "❌ DELETE",
        "remove_day": "🗑️ REMOVE WHOLE DAY", "skip": "⏭️ SKIP",
        "stop": "🛑 STOP", "live_button": "🔴 LIVE", "monitor": "📋 MONITOR",
        "monitor_started": "Activity monitor started.",
        "lb_file_missing": "LOCAL BREAK: break file not found: {ruta}",
        "lb_listadd_failed": "LOCAL BREAK: ListAdd failed: {detalle}",
        "lb_vmix_rejected": "LOCAL BREAK: vMix rejected the file: {respuesta}",
        "lb_select_not_confirmed": "LOCAL BREAK: SelectIndex was not confirmed by vMix.",
        "lb_preload_confirmed": "LOCAL BREAK: preload confirmed by vMix from {motivo}: {nombre} | {ruta}",
        "lb_preload_failed": "LOCAL BREAK: could not preload the break: {error}",
        "lb_entry_ignored": "LOCAL BREAK: entry ignored; break was already active ({trigger}).",
        "lb_no_break": "LOCAL BREAK: no BREAK exists in the schedule.",
        "lb_entry": "LOCAL BREAK: entry by {trigger}. BREAK '{nombre}' is triggered.",
        "lb_secure_reload": "LOCAL BREAK: safe reload enabled; the break will be reloaded when it goes on air.",
        "lb_exit_ignored": "LOCAL BREAK: exit ignored; break was not active ({trigger}).",
        "lb_no_return": "LOCAL BREAK: no LIVE event or return point was found.",
        "lb_exit": "LOCAL BREAK: exit by {trigger}. Returning to '{nombre}'.",
        "schedule_opened": "Schedule opened: {target}",
        "schedule_already_open": "Tried to open Schedule, but it was already running.",
        "next_schedule_error": "Error reading next Schedule: {error}",
        "next_week_activated": "Next week activated automatically.",
        "next_week_activation_failed": "Could not activate next week: {error}",
        "schedule_watch_error": "Error monitoring Schedule: {error}",
        "overlay_config_loaded_error": "Could not load post-break overlay configuration: {error}",
        "overlay_config_saved": "Post-break overlay configuration saved.",
        "overlay_config_save_error": "Could not save post-break overlay configuration: {error}",
        "start_restart": "🚀 START / RESTART", "language": "Language:",
        "language_changed": "Language changed. Restart TopoPro Playout to apply it.",
        "movie": "MOVIE", "break": "BREAK", "live": "LIVE",
        "monday": "Monday", "tuesday": "Tuesday", "wednesday": "Wednesday",
        "thursday": "Thursday", "friday": "Friday", "saturday": "Saturday", "sunday": "Sunday",
        "status": "Status", "emission": "On Air", "start_col": "Start Time",
        "duration_col": "Duration", "pending": "PENDING", "missing": "MISSING",
    },
    "pt": {
        "waiting": "Aguardando início...",
        "type": "Tipo:", "name": "Nome:", "duration": "Duração (s):",
        "start_time": "Hora de início (HH:MM:SS):", "seek": "Seek / Delay (s):",
        "search": "📂 Procurar", "add_main": "➕ ADICIONAR PRINCIPAL",
        "optional_headline": "Headline opcional:", "optional_description": "Descrição opcional:",
        "record": "🔴 GRAVAR", "free": "➕ LIVRE",
        "scheduled_day": "📅 DIA PROGRAMADO:", "open_schedule": "📅 ABRIR SCHEDULE",
        "open_switch": "🎚 ABRIR SWITCH", "open_titles": "🖼 ABRIR TITLES", "delete": "❌ EXCLUIR",
        "remove_day": "🗑️ REMOVER TODO O DIA", "skip": "⏭️ PULAR",
        "stop": "🛑 PARAR", "live_button": "🔴 AO VIVO", "monitor": "📋 MONITOR",
        "monitor_started": "Monitor de atividade iniciado.",
        "lb_file_missing": "LOCAL BREAK: arquivo de intervalo não encontrado: {ruta}",
        "lb_listadd_failed": "LOCAL BREAK: falha no ListAdd: {detalle}",
        "lb_vmix_rejected": "LOCAL BREAK: o vMix rejeitou o arquivo: {respuesta}",
        "lb_select_not_confirmed": "LOCAL BREAK: SelectIndex não foi confirmado pelo vMix.",
        "lb_preload_confirmed": "LOCAL BREAK: pré-carregamento confirmado pelo vMix desde {motivo}: {nombre} | {ruta}",
        "lb_preload_failed": "LOCAL BREAK: não foi possível pré-carregar o intervalo: {error}",
        "lb_entry_ignored": "LOCAL BREAK: entrada ignorada; o intervalo já estava ativo ({trigger}).",
        "lb_no_break": "LOCAL BREAK: não existe nenhum INTERVALO na programação.",
        "lb_entry": "LOCAL BREAK: entrada por {trigger}. INTERVALO '{nombre}' disparado.",
        "lb_secure_reload": "LOCAL BREAK: recarga segura ativada; o intervalo será recarregado ao entrar no ar.",
        "lb_exit_ignored": "LOCAL BREAK: saída ignorada; o intervalo não estava ativo ({trigger}).",
        "lb_no_return": "LOCAL BREAK: nenhum AO VIVO ou ponto de retorno foi encontrado.",
        "lb_exit": "LOCAL BREAK: saída por {trigger}. Retorno para '{nombre}'.",
        "schedule_opened": "Schedule aberto: {target}",
        "schedule_already_open": "Tentativa de abrir o Schedule, mas ele já estava em execução.",
        "next_schedule_error": "Erro ao ler o próximo Schedule: {error}",
        "next_week_activated": "Próxima semana ativada automaticamente.",
        "next_week_activation_failed": "Não foi possível ativar a próxima semana: {error}",
        "schedule_watch_error": "Erro ao monitorar o Schedule: {error}",
        "overlay_config_loaded_error": "Não foi possível carregar a configuração de overlays após o intervalo: {error}",
        "overlay_config_saved": "Configuração de overlays após o intervalo salva.",
        "overlay_config_save_error": "Não foi possível salvar a configuração de overlays após o intervalo: {error}",
        "start_restart": "🚀 INICIAR / REINICIAR", "language": "Idioma:",
        "language_changed": "Idioma alterado. Reinicie o TopoPro Playout para aplicar.",
        "movie": "FILME", "break": "INTERVALO", "live": "AO VIVO",
        "monday": "Segunda-feira", "tuesday": "Terça-feira", "wednesday": "Quarta-feira",
        "thursday": "Quinta-feira", "friday": "Sexta-feira", "saturday": "Sábado", "sunday": "Domingo",
        "status": "Estado", "emission": "No ar", "start_col": "Hora de início",
        "duration_col": "Duração", "pending": "PENDENTE", "missing": "AUSENTE",
    },
}

TRANSLATIONS["es"].update({
    "monitor_window_title": "TopoPro - Monitor de actividad", "monitor_title": "📋 MONITOR DE ACTIVIDAD",
    "monitor_active": "● ACTIVO", "monitor_save": "GUARDAR LOG", "monitor_clear": "LIMPIAR",
    "monitor_save_title": "Guardar registro de TopoPro", "text_file": "Archivo de texto",
    "monitor_saved": "Registro guardado correctamente.", "monitor_save_error": "No se pudo guardar el registro:\n{error}",
    "level_alert": "ALERTA", "core_missing": "Core remoto: falta TopoProCore.exe junto a Playout o en la carpeta Core.",
    "core_start_requested": "Inicio del Core remoto solicitado.",
    "core_start_failed": "No se pudo iniciar TopoProCore.exe. Revisá permisos e instalación.",
    "director_label": "TopoPro Director", "director_on": "Director activado.",
    "director_off": "Director desactivado: no vigilará ni aportará relleno.",
    "director_missing": "No se encontró TopoProDirector.exe junto a Playout. Reinstalá la suite.",
    "obs_label": "OBS", "obs_on": "OBS activado: TopoPro OBS Bridge corre en segundo plano.",
    "obs_off": "OBS desactivado: se cerró TopoPro OBS Bridge.",
    "obs_missing": "No se encontró TopoPro_OBS_Bridge.exe junto a Playout. Reinstalá la suite con el componente OBS Bridge.",
    "obs_ready": "OBS Bridge listo y conectado a OBS.",
    "obs_waiting": "OBS Bridge activo, esperando a OBS: abrilo y activá su servidor WebSocket.",
    "obs_port_busy": "La dirección de vMix la atiende otro programa ({name}): cerrá vMix o TopoPro Engine para usar OBS.",
    "obs_no_answer": "OBS Bridge no respondió. Revisá el registro: {path}",
    "obs_state_save_error": "OBS: no se pudo guardar el estado ({error})",
    "vmix_url_bad": "URL de vMix inválida: {url}. Ejemplo: http://127.0.0.1:8088/api/ (puerto 1-65535).",
    "obs_restarted": "OBS Bridge reiniciado para atender en la nueva URL de vMix.",
    "obs_mirror_active": "La redundancia (Espejo) está activa y ya maneja OBS con sus propios puentes: el interruptor OBS no hace falta. Para usar sólo OBS, desactivá la redundancia o poné OBS como motor principal.",
    "empalme_inicio": "Empalme con zoom: {nombre} termina en su recuadro durante {n} s.",
    "empalme_estira": "Empalme: {nombre} sigue {n} s más (su archivo los tiene): la grilla queda exacta.",
    "empalme_adelanta": "Empalme: {nombre} no tiene {n} s de sobra: la grilla queda {n} s adelantada.",
    "day_synced": "Día sincronizado con el reloj: {day}.",
    "queue_shifted": "Cola de semanas: se corrió {n} semana(s) — la que seguía ya quedó como próxima.",
    "queue_suffix": " (+{n} en cola)",
    "manual_break_standalone": "Tanda manual directo a vMix (Playout sin nada al aire): {names}.",
    "manual_break_standalone_end": "Tanda manual terminada: vuelve a lo que estaba antes.",
    "manual_break_queued": "Tanda manual en cola detrás de la que está al aire: {names}.",
    "manual_break_load_failed": "Tanda manual: vMix no pudo cargar {name}; se saltea.",
    "manual_break_thrown": "Tanda manual al aire: {name}. Vuelve sola a lo que estaba al aire al terminar.",
    "manual_break_title": "Tanda manual",
    "manual_break_no_folder": "Configurá primero la carpeta de tandas manuales.",
    "manual_break_empty": "No hay videos utilizables en esa carpeta.",
    "manual_break_pick_folder": "Elegir carpeta de tandas",
    "manual_break_throw": "Tirar tandas seleccionadas ahora",
    "manual_break_button": "🎬 TANDA MANUAL",
    "manual_break_thrown_many": "Tandas manuales al aire: {n} seguidas ({names}). Vuelve sola a lo que estaba al aire al terminar.",
    "manual_break_multi_hint": "Arrastrá a la cola o hacé doble clic. Ctrl o Shift + clic para elegir varias.",
    "manual_break_queue": "Cola para tirar", "manual_break_queue_total": "{n} tandas · {total}",
    "manual_break_queue_empty": "Arrastrá tandas acá",
    "manual_break_queue_hint": "Salen en este orden y vuelve sola al vivo. Arrastrá para reordenar; también podés soltar archivos del Explorador.",
    "manual_break_queue_hint_no_dnd": "Salen en este orden y vuelve sola al vivo. Arrastrá para reordenar.",
    "manual_break_to_queue": "Agregar a la cola  ▶", "manual_break_remove": "Quitar", "manual_break_clear": "Vaciar",
    "manual_break_dragging": "{n} tandas",
    "nav_title": "Panel de navegación", "nav_quick": "Acceso rápido", "nav_this_pc": "Este equipo",
    "nav_network": "Red", "nav_go": "Ir", "nav_loading": "Cargando…",
    "nav_network_empty": "(nada visible: escribí \\\\equipo\\carpeta arriba)",
    "nav_desktop": "Escritorio", "nav_documents": "Documentos", "nav_downloads": "Descargas", "nav_videos": "Videos",
    "manual_break_scanning": "Buscando tandas disponibles…",
    "manual_break_folders": "Carpetas de tandas (locales o de red)",
    "manual_break_add_folder": "+ Agregar carpeta",
    "manual_break_remove_folder": "Quitar seleccionada",
    "manual_break_available": "Tandas disponibles",
    "manual_break_add_file": "+ Agregar archivo suelto",
    "manual_break_refresh": "Actualizar",
    "manual_break_report": "Ver informe de tandas",
    "manual_break_status_live": "AL AIRE: PROGRAMACIÓN",
    "manual_break_status_on_air": "AL AIRE: {name}",
    "manual_break_dnd_hint": "Arrastrá archivos acá para agregarlos.\n(Opcional: pip install tkinterdnd2)",
    "manual_break_pick_file": "Elegir archivo de tanda",
    "manual_break_report_title": "Informe de tandas emitidas",
    "manual_break_report_empty": "Todavía no se emitió ninguna tanda manual.",
    "manual_break_report_save": "Guardar una copia…",
    "manual_break_report_saved": "Informe guardado en: {path}",
    "col_date": "Fecha", "col_time": "Hora", "col_day": "Día", "col_name": "Nombre",
    "col_duration_sec": "Duración (seg)", "col_folder": "Carpeta",
    "extend_live_label": "Extender vivo",
    "extend_live_not_live": "Extender vivo: solo se puede activar mientras el item actual es un VIVO.",
    "extend_live_on": "Extender vivo ACTIVADO: no va a cortar por tiempo hasta que lo apagues.",
    "extend_live_off": "Extender vivo apagado: recalculando con el reloj dónde debería estar la programación ahora.",
    "lb_read_error": "Local Break: error leyendo comando: {error}",
    "remote_read_error": "Remote: error leyendo comando: {error}",
    "remote_command_received": "Remote: comando {action} recibido desde el celular.",
    "remote_command_ignored": "Remote: comando {action} ignorado; no corresponde al estado actual del motor.",
    "remote_filler_none": "Remote: no hay relleno configurado (ni lista manual ni carpeta de Director).",
    "remote_filler_empty": "Remote: no se encontraron archivos de relleno en {carpeta}.",
    "director_state_save_error": "Director: no se pudo guardar el estado ({error})",
    "config_update_error": "Error actualizando configuración: {error}",
    "input_resolve_error": "No se pudo resolver input '{original}': {error}",
    "switch_opened": "TopoPro - Switch abierto: {target}",
    "recovery_subtask_restored": "[RECUPERACIÓN] {accion} restaurada en {segundos}s del evento actual",
    "recovery_current_event": "[RECUPERACIÓN] Evento actual: {nombre} | transcurrido {transcurrido}",
    "schedule_synced": "Schedule sincronizado: {hora} ({motivo})",
    "schedule_sync_error": "No se pudo sincronizar Schedule: {error}",
    "overlay_on_debug": "Overlay {overlay} ON | Input guardado: {guardado} | Input resuelto: {resuelto} | HTTP: {http}",
    "subtask_error": "Error en subtarea {tipo}: {error}",
    "logo_selected_ready": "Logo vMix seleccionado y preparado para el inicio: {logo}",
    "overlay_read_error_before_break": "No se pudo leer overlays antes de TANDA: {error}. Se usarán los persistentes conocidos.",
    "break_overlays_off": "TANDA: overlays apagados; guardados: {detalle}",
    "post_break_overlay_restored": "POST TANDA: Overlay {numero} restaurado y protegido.",
    "weekly_preload": "PRECARGA SEMANAL {dia_actual} -> {dia_candidato}: {nombre}",
    "day_limit_ignored_rows": "LÍMITE DEL DÍA: se ignoran las filas desde {hora} porque pertenecen al día siguiente.",
    "safe_start_black": "INICIO SEGURO: NEGRO en Output y se borraron los inputs anteriores del Playout.",
    "safe_start_error": "Error preparando inicio seguro: {error}",
    "vmix_input_created": "vMix: se creó la entrada '{nombre}' porque no existía.",
    "vmix_input_create_failed": "vMix: no se pudo crear la entrada '{nombre}'. Creala a mano en vMix.",
    "preload_offair_error": "No se pudo asegurar la precarga fuera de salida: {error}",
    "force_black_error": "Error forzando NEGRO: {error}",
    "list_initialized": "Lista inicializada con: {nombre}",
    "preload_skipped_missing": "PRECARGA OMITIDA: falta el archivo siguiente '{nombre}' | {ruta}",
    "preload_from": "PRECARGA DESDE {origen}: {nombre} | {ruta}",
    "origin_file": "ARCHIVO", "origin_live": "VIVO",
    "missing_file_alert_detail": "ARCHIVO FALTANTE: '{nombre}'. Se emite NEGRO durante su duración programada y se mantienen los overlays activos.",
    "using_preloaded_file": "Usando archivo precargado: {nombre}",
    "input_not_created": "vMix no creó el input del archivo.",
    "input_load_failed": "NO SE PUDO CARGAR '{nombre}': vMix no creó el input. Se emite NEGRO durante su duración programada.",
    "preload_input_failed": "PRECARGA FALLIDA: vMix no creó el input de '{nombre}' | {ruta}. Se cargará al salir al aire.",
    "watchdog_stalled": "VIGILANTE: '{nombre}' quedó detenido en vMix (estado {estado}). Se reanuda en {pos}s.",
    "watchdog_ended": "VIGILANTE: '{nombre}' terminó en vMix antes de lo programado (el archivo es más corto que su duración en la grilla).",
    "watchdog_gave_up": "VIGILANTE: no se pudo recuperar '{nombre}' tras {intentos} intentos. Revisar el archivo / la red.",
    "operator_skip_requested": "Operador solicitó SALTAR el elemento actual.",
    "stop_requested": "STOP solicitado: se detiene el playout y se envía NEGRO.",
    "vmix_function_error": "Error vMix {funcion}: {error}",
    "reason_sunday_activation": "activación automática después del domingo",
    "reason_first_detection_or_save": "primera detección o guardado en Schedule",
    "reason_schedule_saved": "guardado en Schedule",
    "none_to_restore": "ninguno para restaurar",
    "action_record": "Grabar", "action_subtask_generic": "Subtarea",
    "watching_now": "ESTÁS VIENDO: {name}", "waiting_start_at": "Esperando inicio: {time}",
    "playout_stopped_black": "PLAYOUT DETENIDO / NEGRO", "day_schedule_finished": "PROGRAMACIÓN DEL DÍA FINALIZADA",
    "missing_file_black": "ARCHIVO FALTANTE / NEGRO: {name}",
    "replacement_on_air": "REEMPLAZO DIRECTOR (falta {name})",
    "replacement_log": "DIRECTOR: '{nombre}' falta o no se puede abrir; se reemplaza con {n} video(s) de la carpeta de relleno ({seg}s).",
    "replacement_none": "DIRECTOR no tiene relleno para '{nombre}' (carpeta vacía o sin respuesta): se emite NEGRO.",
    "phone_alerts": "Avisar al celular si una lista se detiene, pierde su mezclador o Director reemplaza algo",
    "btn_reports": "📊 INFORMES",
    "day_finished_waiting_midnight": "PROGRAMACIÓN DEL DÍA FINALIZADA / ESPERANDO MEDIANOCHE",
    "next_day_no_schedule": "DÍA SIGUIENTE SIN PROGRAMACIÓN",
    "next_not_loaded": "PRÓXIMO: no cargado", "next_ready": "PRÓXIMO: LISTO · {date}",
    "next_error": "PRÓXIMO: error", "next_activated": "PRÓXIMO: ACTIVADO",
    "status_pending": "PENDIENTE", "status_waiting_item": "ESPERANDO",
    "status_aired": "EMITIDO", "status_on_air": "AL AIRE",
})
TRANSLATIONS["en"].update({
    "monitor_window_title": "TopoPro - Activity Monitor", "monitor_title": "📋 ACTIVITY MONITOR",
    "monitor_active": "● ACTIVE", "monitor_save": "SAVE LOG", "monitor_clear": "CLEAR",
    "monitor_save_title": "Save TopoPro log", "text_file": "Text file",
    "monitor_saved": "Log saved successfully.", "monitor_save_error": "The log could not be saved:\n{error}",
    "level_alert": "ALERT", "core_missing": "Remote Core: TopoProCore.exe is missing beside Playout or in the Core folder.",
    "core_start_requested": "Remote Core startup requested.",
    "core_start_failed": "TopoProCore.exe could not be started. Check permissions and installation.",
    "director_label": "TopoPro Director", "director_on": "Director enabled.",
    "director_off": "Director disabled: it will not monitor or provide filler.",
    "director_missing": "TopoProDirector.exe was not found beside Playout. Reinstall the suite.",
    "obs_label": "OBS", "obs_on": "OBS enabled: TopoPro OBS Bridge is running in the background.",
    "obs_off": "OBS disabled: TopoPro OBS Bridge was closed.",
    "obs_missing": "TopoPro_OBS_Bridge.exe was not found beside Playout. Reinstall the suite with the OBS Bridge component.",
    "obs_ready": "OBS Bridge ready and connected to OBS.",
    "obs_waiting": "OBS Bridge running, waiting for OBS: open it and enable its WebSocket server.",
    "obs_port_busy": "Another program ({name}) is answering at the vMix address: close vMix or TopoPro Engine to use OBS.",
    "obs_no_answer": "OBS Bridge did not answer. Check its log: {path}",
    "obs_state_save_error": "OBS: couldn't save state ({error})",
    "vmix_url_bad": "Invalid vMix URL: {url}. Example: http://127.0.0.1:8088/api/ (port 1-65535).",
    "obs_restarted": "OBS Bridge restarted to answer at the new vMix URL.",
    "obs_mirror_active": "Redundancy (Mirror) is active and already drives OBS with its own bridges: the OBS switch isn't needed. To use OBS alone, turn redundancy off or set OBS as the main engine.",
    "empalme_inicio": "Zoom handoff: {nombre} ends in its box for {n} s.",
    "empalme_estira": "Handoff: {nombre} runs {n} s longer (its file has them): the schedule stays exact.",
    "empalme_adelanta": "Handoff: {nombre} has no {n} spare seconds: the schedule is now {n} s early.",
    "day_synced": "Day synced with the clock: {day}.",
    "queue_shifted": "Week queue: {n} week(s) moved up — the next one in line is now queued as 'next'.",
    "queue_suffix": " (+{n} queued)",
    "manual_break_standalone": "Manual break straight to vMix (nothing on air in Playout): {names}.",
    "manual_break_standalone_end": "Manual break finished: back to what was on before.",
    "manual_break_queued": "Manual break queued after the one on air: {names}.",
    "manual_break_load_failed": "Manual break: vMix could not load {name}; skipped.",
    "manual_break_thrown": "Manual break on air: {name}. It returns to what was on air when it ends.",
    "manual_break_title": "Manual break",
    "manual_break_no_folder": "Set the manual breaks folder first.",
    "manual_break_empty": "No usable videos in that folder.",
    "manual_break_pick_folder": "Choose breaks folder",
    "manual_break_throw": "Throw selected breaks now",
    "manual_break_button": "🎬 MANUAL BREAK",
    "manual_break_thrown_many": "Manual breaks on air: {n} in a row ({names}). It returns to what was on air when they end.",
    "manual_break_multi_hint": "Drag to the queue or double-click. Ctrl or Shift + click to pick several.",
    "manual_break_queue": "Queue to throw", "manual_break_queue_total": "{n} breaks · {total}",
    "manual_break_queue_empty": "Drag breaks here",
    "manual_break_queue_hint": "They play in this order, then it returns to live. Drag to reorder; you can also drop files from Explorer.",
    "manual_break_queue_hint_no_dnd": "They play in this order, then it returns to live. Drag to reorder.",
    "manual_break_to_queue": "Add to queue  ▶", "manual_break_remove": "Remove", "manual_break_clear": "Clear",
    "manual_break_dragging": "{n} breaks",
    "nav_title": "Navigation pane", "nav_quick": "Quick access", "nav_this_pc": "This PC",
    "nav_network": "Network", "nav_go": "Go", "nav_loading": "Loading…",
    "nav_network_empty": "(nothing visible: type \\\\computer\\folder above)",
    "nav_desktop": "Desktop", "nav_documents": "Documents", "nav_downloads": "Downloads", "nav_videos": "Videos",
    "manual_break_scanning": "Looking for available breaks…",
    "manual_break_folders": "Break folders (local or network)",
    "manual_break_add_folder": "+ Add folder",
    "manual_break_remove_folder": "Remove selected",
    "manual_break_available": "Available breaks",
    "manual_break_add_file": "+ Add single file",
    "manual_break_refresh": "Refresh",
    "manual_break_report": "View break report",
    "manual_break_status_live": "ON AIR: SCHEDULE",
    "manual_break_status_on_air": "ON AIR: {name}",
    "manual_break_dnd_hint": "Drag files here to add them.\n(Optional: pip install tkinterdnd2)",
    "manual_break_pick_file": "Choose a break file",
    "manual_break_report_title": "Broadcast break report",
    "manual_break_report_empty": "No manual break has been aired yet.",
    "manual_break_report_save": "Save a copy…",
    "manual_break_report_saved": "Report saved to: {path}",
    "col_date": "Date", "col_time": "Time", "col_day": "Day", "col_name": "Name",
    "col_duration_sec": "Duration (sec)", "col_folder": "Folder",
    "extend_live_label": "Extend live",
    "extend_live_not_live": "Extend live: only available while the current item is LIVE.",
    "extend_live_on": "Extend live ON: it will not cut on time until you turn it off.",
    "extend_live_off": "Extend live off: recalculating from the clock where the schedule should be now.",
    "lb_read_error": "Local Break: error reading command: {error}",
    "remote_read_error": "Remote: error reading command: {error}",
    "remote_command_received": "Remote: {action} command received from the phone.",
    "remote_command_ignored": "Remote: {action} command ignored; it does not apply to the current engine state.",
    "remote_filler_none": "Remote: no filler is configured (no manual list or Director folder).",
    "remote_filler_empty": "Remote: no filler files found in {carpeta}.",
    "director_state_save_error": "Director: couldn't save state ({error})",
    "config_update_error": "Error updating configuration: {error}",
    "input_resolve_error": "Couldn't resolve input '{original}': {error}",
    "switch_opened": "TopoPro - Switch opened: {target}",
    "recovery_subtask_restored": "[RECOVERY] {accion} restored at {segundos}s of the current event",
    "recovery_current_event": "[RECOVERY] Current event: {nombre} | elapsed {transcurrido}",
    "schedule_synced": "Schedule synced: {hora} ({motivo})",
    "schedule_sync_error": "Couldn't sync with Schedule: {error}",
    "overlay_on_debug": "Overlay {overlay} ON | Saved input: {guardado} | Resolved input: {resuelto} | HTTP: {http}",
    "subtask_error": "Error in subtask {tipo}: {error}",
    "logo_selected_ready": "vMix logo selected and ready for start: {logo}",
    "overlay_read_error_before_break": "Couldn't read overlays before BREAK: {error}. Known persistent ones will be used.",
    "break_overlays_off": "BREAK: overlays turned off; saved: {detalle}",
    "post_break_overlay_restored": "POST BREAK: Overlay {numero} restored and protected.",
    "weekly_preload": "WEEKLY PRELOAD {dia_actual} -> {dia_candidato}: {nombre}",
    "day_limit_ignored_rows": "DAY LIMIT: rows from {hora} onward are ignored because they belong to the next day.",
    "safe_start_black": "SAFE START: BLACK on Output and previous Playout inputs removed.",
    "safe_start_error": "Error preparing safe start: {error}",
    "vmix_input_created": "vMix: input '{nombre}' was created because it did not exist.",
    "vmix_input_create_failed": "vMix: could not create input '{nombre}'. Create it manually in vMix.",
    "preload_offair_error": "Couldn't ensure off-air preload: {error}",
    "force_black_error": "Error forcing BLACK: {error}",
    "list_initialized": "List initialized with: {nombre}",
    "preload_skipped_missing": "PRELOAD SKIPPED: next file is missing '{nombre}' | {ruta}",
    "preload_from": "PRELOAD FROM {origen}: {nombre} | {ruta}",
    "origin_file": "FILE", "origin_live": "LIVE",
    "missing_file_alert_detail": "MISSING FILE: '{nombre}'. BLACK is aired for its scheduled duration and overlays stay active.",
    "using_preloaded_file": "Using preloaded file: {nombre}",
    "input_not_created": "vMix did not create the file input.",
    "input_load_failed": "COULDN'T LOAD '{nombre}': vMix did not create the input. BLACK is aired for its scheduled duration.",
    "preload_input_failed": "PRELOAD FAILED: vMix did not create the input for '{nombre}' | {ruta}. It will be loaded when it goes on air.",
    "watchdog_stalled": "WATCHDOG: '{nombre}' stopped in vMix (state {estado}). Resuming at {pos}s.",
    "watchdog_ended": "WATCHDOG: '{nombre}' ended in vMix earlier than scheduled (the file is shorter than its grid duration).",
    "watchdog_gave_up": "WATCHDOG: couldn't recover '{nombre}' after {intentos} attempts. Check the file / network.",
    "operator_skip_requested": "Operator requested to SKIP the current item.",
    "stop_requested": "STOP requested: playout is stopped and BLACK is sent.",
    "vmix_function_error": "vMix error {funcion}: {error}",
    "reason_sunday_activation": "automatic activation after Sunday",
    "reason_first_detection_or_save": "first detection or saved from Schedule",
    "reason_schedule_saved": "saved from Schedule",
    "none_to_restore": "none to restore",
    "action_record": "Record", "action_subtask_generic": "Subtask",
    "watching_now": "NOW WATCHING: {name}", "waiting_start_at": "Waiting to start: {time}",
    "playout_stopped_black": "PLAYOUT STOPPED / BLACK", "day_schedule_finished": "TODAY'S SCHEDULE FINISHED",
    "missing_file_black": "MISSING FILE / BLACK: {name}",
    "replacement_on_air": "DIRECTOR REPLACEMENT ({name} missing)",
    "replacement_log": "DIRECTOR: '{nombre}' is missing or can't be opened; replaced with {n} video(s) from the filler folder ({seg}s).",
    "replacement_none": "DIRECTOR has no filler for '{nombre}' (empty folder or no answer): BLACK is aired.",
    "phone_alerts": "Alert the phone when a list stops, loses its mixer or Director replaces something",
    "btn_reports": "📊 REPORTS",
    "day_finished_waiting_midnight": "TODAY'S SCHEDULE FINISHED / WAITING FOR MIDNIGHT",
    "next_day_no_schedule": "NEXT DAY HAS NO SCHEDULE",
    "next_not_loaded": "NEXT: not loaded", "next_ready": "NEXT: READY · {date}",
    "next_error": "NEXT: error", "next_activated": "NEXT: ACTIVATED",
    "status_pending": "PENDING", "status_waiting_item": "WAITING",
    "status_aired": "AIRED", "status_on_air": "ON AIR",
})
TRANSLATIONS["pt"].update({
    "monitor_window_title": "TopoPro - Monitor de atividade", "monitor_title": "📋 MONITOR DE ATIVIDADE",
    "monitor_active": "● ATIVO", "monitor_save": "SALVAR LOG", "monitor_clear": "LIMPAR",
    "monitor_save_title": "Salvar registro do TopoPro", "text_file": "Arquivo de texto",
    "monitor_saved": "Registro salvo corretamente.", "monitor_save_error": "Não foi possível salvar o registro:\n{error}",
    "level_alert": "ALERTA", "core_missing": "Core remoto: TopoProCore.exe não foi encontrado ao lado do Playout nem na pasta Core.",
    "core_start_requested": "Inicialização do Core remoto solicitada.",
    "core_start_failed": "Não foi possível iniciar TopoProCore.exe. Verifique as permissões e a instalação.",
    "director_label": "TopoPro Director", "director_on": "Director ativado.",
    "director_off": "Director desativado: não monitorará nem fornecerá preenchimento.",
    "director_missing": "TopoProDirector.exe não foi encontrado ao lado do Playout. Reinstale a suíte.",
    "obs_label": "OBS", "obs_on": "OBS ativado: o TopoPro OBS Bridge roda em segundo plano.",
    "obs_off": "OBS desativado: o TopoPro OBS Bridge foi fechado.",
    "obs_missing": "TopoPro_OBS_Bridge.exe não foi encontrado ao lado do Playout. Reinstale a suíte com o componente OBS Bridge.",
    "obs_ready": "OBS Bridge pronto e conectado ao OBS.",
    "obs_waiting": "OBS Bridge ativo, aguardando o OBS: abra-o e ative o servidor WebSocket.",
    "obs_port_busy": "Outro programa ({name}) atende o endereço do vMix: feche o vMix ou o TopoPro Engine para usar o OBS.",
    "obs_no_answer": "O OBS Bridge não respondeu. Veja o registro: {path}",
    "obs_state_save_error": "OBS: não foi possível salvar o estado ({error})",
    "vmix_url_bad": "URL do vMix inválida: {url}. Exemplo: http://127.0.0.1:8088/api/ (porta 1-65535).",
    "obs_restarted": "OBS Bridge reiniciado para atender na nova URL do vMix.",
    "obs_mirror_active": "A redundância (Espelho) está ativa e já controla o OBS com suas próprias pontes: o interruptor OBS não é necessário. Para usar só o OBS, desative a redundância ou defina o OBS como motor principal.",
    "empalme_inicio": "Transição com zoom: {nombre} termina no seu quadro durante {n} s.",
    "empalme_estira": "Transição: {nombre} fica {n} s a mais (o arquivo tem): a grade fica exata.",
    "empalme_adelanta": "Transição: {nombre} não tem {n} s sobrando: a grade fica {n} s adiantada.",
    "day_synced": "Dia sincronizado com o relógio: {day}.",
    "queue_shifted": "Fila de semanas: {n} semana(s) avançaram — a seguinte já ficou como próxima.",
    "queue_suffix": " (+{n} na fila)",
    "manual_break_standalone": "Intervalo manual direto ao vMix (Playout sem nada no ar): {names}.",
    "manual_break_standalone_end": "Intervalo manual terminado: volta ao que estava antes.",
    "manual_break_queued": "Intervalo manual na fila depois do que está no ar: {names}.",
    "manual_break_load_failed": "Intervalo manual: o vMix não conseguiu carregar {name}; pulado.",
    "manual_break_thrown": "Intervalo manual no ar: {name}. Volta sozinho ao que estava no ar ao terminar.",
    "manual_break_title": "Intervalo manual",
    "manual_break_no_folder": "Configure primeiro a pasta de intervalos manuais.",
    "manual_break_empty": "Não há vídeos utilizáveis nessa pasta.",
    "manual_break_pick_folder": "Escolher pasta de intervalos",
    "manual_break_throw": "Lançar intervalos selecionados agora",
    "manual_break_button": "🎬 INTERVALO MANUAL",
    "manual_break_thrown_many": "Intervalos manuais no ar: {n} seguidos ({names}). Volta sozinho ao que estava no ar ao terminar.",
    "manual_break_multi_hint": "Arraste para a fila ou dê duplo clique. Ctrl ou Shift + clique para escolher vários.",
    "manual_break_queue": "Fila para lançar", "manual_break_queue_total": "{n} intervalos · {total}",
    "manual_break_queue_empty": "Arraste intervalos para cá",
    "manual_break_queue_hint": "Saem nesta ordem e volta ao vivo sozinho. Arraste para reordenar; também pode soltar arquivos do Explorer.",
    "manual_break_queue_hint_no_dnd": "Saem nesta ordem e volta ao vivo sozinho. Arraste para reordenar.",
    "manual_break_to_queue": "Adicionar à fila  ▶", "manual_break_remove": "Remover", "manual_break_clear": "Esvaziar",
    "manual_break_dragging": "{n} intervalos",
    "nav_title": "Painel de navegação", "nav_quick": "Acesso rápido", "nav_this_pc": "Este computador",
    "nav_network": "Rede", "nav_go": "Ir", "nav_loading": "Carregando…",
    "nav_network_empty": "(nada visível: digite \\\\computador\\pasta acima)",
    "nav_desktop": "Área de Trabalho", "nav_documents": "Documentos", "nav_downloads": "Downloads", "nav_videos": "Vídeos",
    "manual_break_scanning": "Procurando intervalos disponíveis…",
    "manual_break_folders": "Pastas de intervalos (locais ou de rede)",
    "manual_break_add_folder": "+ Adicionar pasta",
    "manual_break_remove_folder": "Remover selecionada",
    "manual_break_available": "Intervalos disponíveis",
    "manual_break_add_file": "+ Adicionar arquivo avulso",
    "manual_break_refresh": "Atualizar",
    "manual_break_report": "Ver relatório de intervalos",
    "manual_break_status_live": "NO AR: PROGRAMAÇÃO",
    "manual_break_status_on_air": "NO AR: {name}",
    "manual_break_dnd_hint": "Arraste arquivos aqui para adicionar.\n(Opcional: pip install tkinterdnd2)",
    "manual_break_pick_file": "Escolher arquivo de intervalo",
    "manual_break_report_title": "Relatório de intervalos exibidos",
    "manual_break_report_empty": "Ainda não foi exibido nenhum intervalo manual.",
    "manual_break_report_save": "Salvar uma cópia…",
    "manual_break_report_saved": "Relatório salvo em: {path}",
    "col_date": "Data", "col_time": "Hora", "col_day": "Dia", "col_name": "Nome",
    "col_duration_sec": "Duração (seg)", "col_folder": "Pasta",
    "extend_live_label": "Estender ao vivo",
    "extend_live_not_live": "Estender ao vivo: só disponível enquanto o item atual é AO VIVO.",
    "extend_live_on": "Estender ao vivo ATIVADO: não vai cortar por tempo até você desativar.",
    "extend_live_off": "Estender ao vivo desativado: recalculando pelo relógio onde a programação deveria estar agora.",
    "lb_read_error": "Local Break: erro ao ler comando: {error}",
    "remote_read_error": "Remote: erro ao ler comando: {error}",
    "remote_command_received": "Remote: comando {action} recebido do celular.",
    "remote_command_ignored": "Remote: comando {action} ignorado; não corresponde ao estado atual do motor.",
    "remote_filler_none": "Remote: não há preenchimento configurado (nem lista manual nem pasta do Director).",
    "remote_filler_empty": "Remote: nenhum arquivo de preenchimento encontrado em {carpeta}.",
    "director_state_save_error": "Director: não foi possível salvar o estado ({error})",
    "config_update_error": "Erro ao atualizar configuração: {error}",
    "input_resolve_error": "Não foi possível resolver o input '{original}': {error}",
    "switch_opened": "TopoPro - Switch aberto: {target}",
    "recovery_subtask_restored": "[RECUPERAÇÃO] {accion} restaurada em {segundos}s do evento atual",
    "recovery_current_event": "[RECUPERAÇÃO] Evento atual: {nombre} | decorrido {transcurrido}",
    "schedule_synced": "Schedule sincronizado: {hora} ({motivo})",
    "schedule_sync_error": "Não foi possível sincronizar com o Schedule: {error}",
    "overlay_on_debug": "Overlay {overlay} ON | Input salvo: {guardado} | Input resolvido: {resuelto} | HTTP: {http}",
    "subtask_error": "Erro na subtarefa {tipo}: {error}",
    "logo_selected_ready": "Logo do vMix selecionado e pronto para o início: {logo}",
    "overlay_read_error_before_break": "Não foi possível ler os overlays antes do INTERVALO: {error}. Serão usados os persistentes conhecidos.",
    "break_overlays_off": "INTERVALO: overlays desligados; salvos: {detalle}",
    "post_break_overlay_restored": "PÓS INTERVALO: Overlay {numero} restaurado e protegido.",
    "weekly_preload": "PRÉ-CARGA SEMANAL {dia_actual} -> {dia_candidato}: {nombre}",
    "day_limit_ignored_rows": "LIMITE DO DIA: as linhas a partir de {hora} são ignoradas por pertencerem ao dia seguinte.",
    "safe_start_black": "INÍCIO SEGURO: PRETO no Output e os inputs anteriores do Playout foram removidos.",
    "safe_start_error": "Erro ao preparar início seguro: {error}",
    "vmix_input_created": "vMix: a entrada '{nombre}' foi criada porque não existia.",
    "vmix_input_create_failed": "vMix: não foi possível criar a entrada '{nombre}'. Crie-a manualmente no vMix.",
    "preload_offair_error": "Não foi possível garantir a pré-carga fora do ar: {error}",
    "force_black_error": "Erro ao forçar PRETO: {error}",
    "list_initialized": "Lista inicializada com: {nombre}",
    "preload_skipped_missing": "PRÉ-CARGA OMITIDA: falta o próximo arquivo '{nombre}' | {ruta}",
    "preload_from": "PRÉ-CARGA DE {origen}: {nombre} | {ruta}",
    "origin_file": "ARQUIVO", "origin_live": "AO VIVO",
    "missing_file_alert_detail": "ARQUIVO FALTANTE: '{nombre}'. PRETO é exibido durante sua duração programada e os overlays continuam ativos.",
    "using_preloaded_file": "Usando arquivo pré-carregado: {nombre}",
    "input_not_created": "O vMix não criou o input do arquivo.",
    "input_load_failed": "NÃO FOI POSSÍVEL CARREGAR '{nombre}': o vMix não criou o input. PRETO é exibido durante sua duração programada.",
    "preload_input_failed": "PRÉ-CARGA FALHOU: o vMix não criou o input de '{nombre}' | {ruta}. Será carregado ao entrar no ar.",
    "watchdog_stalled": "VIGIA: '{nombre}' parou no vMix (estado {estado}). Retomando em {pos}s.",
    "watchdog_ended": "VIGIA: '{nombre}' terminou no vMix antes do programado (o arquivo é mais curto que sua duração na grade).",
    "watchdog_gave_up": "VIGIA: não foi possível recuperar '{nombre}' após {intentos} tentativas. Verifique o arquivo / a rede.",
    "operator_skip_requested": "Operador solicitou PULAR o item atual.",
    "stop_requested": "STOP solicitado: o playout é interrompido e o PRETO é enviado.",
    "vmix_function_error": "Erro vMix {funcion}: {error}",
    "reason_sunday_activation": "ativação automática após domingo",
    "reason_first_detection_or_save": "primeira detecção ou salvo no Schedule",
    "reason_schedule_saved": "salvo no Schedule",
    "none_to_restore": "nenhum para restaurar",
    "action_record": "Gravar", "action_subtask_generic": "Subtarefa",
    "watching_now": "VOCÊ ESTÁ VENDO: {name}", "waiting_start_at": "Aguardando início: {time}",
    "playout_stopped_black": "PLAYOUT PARADO / PRETO", "day_schedule_finished": "PROGRAMAÇÃO DO DIA FINALIZADA",
    "missing_file_black": "ARQUIVO FALTANTE / PRETO: {name}",
    "replacement_on_air": "SUBSTITUIÇÃO DIRECTOR (falta {name})",
    "replacement_log": "DIRECTOR: '{nombre}' falta ou não abre; substituído por {n} vídeo(s) da pasta de preenchimento ({seg}s).",
    "replacement_none": "DIRECTOR não tem preenchimento para '{nombre}' (pasta vazia ou sem resposta): PRETO é exibido.",
    "phone_alerts": "Avisar o celular se uma lista parar, perder o mixer ou o Director substituir algo",
    "btn_reports": "📊 RELATÓRIOS",
    "day_finished_waiting_midnight": "PROGRAMAÇÃO DO DIA FINALIZADA / AGUARDANDO MEIA-NOITE",
    "next_day_no_schedule": "PRÓXIMO DIA SEM PROGRAMAÇÃO",
    "next_not_loaded": "PRÓXIMO: não carregado", "next_ready": "PRÓXIMO: PRONTO · {date}",
    "next_error": "PRÓXIMO: erro", "next_activated": "PRÓXIMO: ATIVADO",
    "status_pending": "PENDENTE", "status_waiting_item": "AGUARDANDO",
    "status_aired": "EXIBIDO", "status_on_air": "NO AR",
})

# Música de relleno (mismo panel que las tandas manuales).
TRANSLATIONS["es"].update({
    "music_button": "🎵 RELLENO MANUAL", "music_title": "Relleno manual", "music_keep_graphics": "Mantener logo y Titles", "music_lists": "SALE POR:", "music_no_list": "Tildá al menos una lista para tirar el relleno.", "music_lists_hint": "(las listas 2-4 siempre salen al aire)",
    "music_available": "Temas de la carpeta", "music_queue": "Lista para vMix",
    "music_queue_total": "{n} temas · {total}", "music_queue_empty": "Arrastrá temas acá o usá Toda la carpeta",
    "music_queue_hint": "Arrastrá para reordenar; también podés soltar archivos del Explorador. En aleatorio se mezcla al tirar.",
    "music_queue_hint_no_dnd": "Arrastrá para reordenar. En aleatorio se mezcla al tirar.",
    "music_throw": "🎵 Tirar lista a vMix", "music_scanning": "Buscando temas…", "music_empty": "No hay audio ni video en esa carpeta.",
    "music_pick_folder": "Elegir carpeta de música", "music_pick_file": "Elegir temas",
    "music_multi_hint": "Doble clic o arrastrá a la lista. Ctrl o Shift + clic para elegir varios.",
    "music_dragging": "{n} temas", "music_to_list": "Agregar a la lista  ▶", "music_whole_folder": "Toda la carpeta  ▶▶",
    "music_subfolders": "Incluir subcarpetas", "music_order": "ORDEN", "music_consecutivo": "Consecutivo",
    "music_aleatorio": "Aleatorio", "music_loop": "Repetir lista", "music_on_air": "Poner al aire", "music_stop": "■ Sacar música",
    "music_status_idle": "MÚSICA: sin lista en vMix", "music_loading": "Cargando la lista en vMix…",
    "music_status_loaded": "LISTA EN vMix: {n} temas · {order} (no está al aire)",
    "music_status_on_air": "MÚSICA AL AIRE: {n} temas · {order}",
    "music_vmix_failed": "vMix no respondió: no se pudo cargar la música",
    "music_loaded_log": "MÚSICA RELLENO: {n} temas cargados en {input} ({order})",
    "music_stopped_log": "MÚSICA RELLENO: detenida", "music_log_on_air": "al aire",
    "music_bg_button": "🖼 Fondo MP3", "music_bg_title": "Fondo para temas de audio (MP3, WAV…)",
    "music_bg_hint": "vMix no tiene imagen para un MP3. Mientras suena uno, debajo del logo y los títulos se ve este fondo.",
    "music_bg_active": "Usar fondo cuando suena un tema de audio", "music_bg_cover": "Mostrar la tapa del disco (si el archivo la trae)",
    "music_bg_text": "Mostrar artista y tema (de las etiquetas del archivo)", "music_bg_file": "Imagen o video de fondo:",
    "music_bg_none": "(ninguno: se usa la tapa difuminada)", "music_bg_pick": "Elegir…", "music_bg_clear": "Quitar",
    "music_bg_save": "GUARDAR", "music_bg_applies": "Los cambios se ven en el próximo tema.",
    "music_bg_pick_title": "Elegir imagen o video de fondo",
    "music_bg_no_layers": "FONDO MP3: este vMix/motor no aceptó la capa en Musica_Relleno; los MP3 se verán en negro.",
    "music_bg_failed": "FONDO MP3: no se pudo preparar el fondo ({error})",
})
TRANSLATIONS["en"].update({
    "music_button": "🎵 MANUAL FILL", "music_title": "Manual fill", "music_keep_graphics": "Keep logo and Titles", "music_lists": "GOES TO:", "music_no_list": "Tick at least one list to throw the fill.", "music_lists_hint": "(lists 2-4 always go on air)",
    "music_available": "Tracks in the folder", "music_queue": "List for vMix",
    "music_queue_total": "{n} tracks · {total}", "music_queue_empty": "Drag tracks here or use Whole folder",
    "music_queue_hint": "Drag to reorder; you can also drop files from Explorer. In shuffle it is mixed when thrown.",
    "music_queue_hint_no_dnd": "Drag to reorder. In shuffle it is mixed when thrown.",
    "music_throw": "🎵 Throw list to vMix", "music_scanning": "Looking for tracks…", "music_empty": "No audio or video in that folder.",
    "music_pick_folder": "Choose music folder", "music_pick_file": "Choose tracks",
    "music_multi_hint": "Double-click or drag to the list. Ctrl or Shift + click to pick several.",
    "music_dragging": "{n} tracks", "music_to_list": "Add to list  ▶", "music_whole_folder": "Whole folder  ▶▶",
    "music_subfolders": "Include subfolders", "music_order": "ORDER", "music_consecutivo": "In order",
    "music_aleatorio": "Shuffle", "music_loop": "Loop list", "music_on_air": "Put on air", "music_stop": "■ Take music off",
    "music_status_idle": "MUSIC: no list in vMix", "music_loading": "Loading the list into vMix…",
    "music_status_loaded": "LIST IN vMix: {n} tracks · {order} (not on air)",
    "music_status_on_air": "MUSIC ON AIR: {n} tracks · {order}",
    "music_vmix_failed": "vMix did not answer: the music could not be loaded",
    "music_loaded_log": "FILLER MUSIC: {n} tracks loaded into {input} ({order})",
    "music_stopped_log": "FILLER MUSIC: stopped", "music_log_on_air": "on air",
    "music_bg_button": "🖼 MP3 background", "music_bg_title": "Background for audio tracks (MP3, WAV…)",
    "music_bg_hint": "vMix has no picture for an MP3. While one plays, this background shows under the logo and titles.",
    "music_bg_active": "Use a background while an audio track plays", "music_bg_cover": "Show the album cover (if the file has one)",
    "music_bg_text": "Show artist and title (from the file tags)", "music_bg_file": "Background image or video:",
    "music_bg_none": "(none: the blurred cover is used)", "music_bg_pick": "Choose…", "music_bg_clear": "Remove",
    "music_bg_save": "SAVE", "music_bg_applies": "Changes show from the next track.",
    "music_bg_pick_title": "Choose background image or video",
    "music_bg_no_layers": "MP3 BACKGROUND: this vMix/engine did not accept the layer on Musica_Relleno; MP3s will show black.",
    "music_bg_failed": "MP3 BACKGROUND: could not prepare the background ({error})",
})
TRANSLATIONS["pt"].update({
    "music_button": "🎵 PREENCHIMENTO MANUAL", "music_title": "Preenchimento manual", "music_keep_graphics": "Manter logo e Titles", "music_lists": "SAI POR:", "music_no_list": "Marque pelo menos uma lista para lançar o preenchimento.", "music_lists_hint": "(as listas 2-4 sempre vão ao ar)",
    "music_available": "Faixas da pasta", "music_queue": "Lista para o vMix",
    "music_queue_total": "{n} faixas · {total}", "music_queue_empty": "Arraste faixas aqui ou use Pasta inteira",
    "music_queue_hint": "Arraste para reordenar; também pode soltar arquivos do Explorer. No aleatório é misturada ao lançar.",
    "music_queue_hint_no_dnd": "Arraste para reordenar. No aleatório é misturada ao lançar.",
    "music_throw": "🎵 Lançar lista no vMix", "music_scanning": "Procurando faixas…", "music_empty": "Não há áudio nem vídeo nessa pasta.",
    "music_pick_folder": "Escolher pasta de música", "music_pick_file": "Escolher faixas",
    "music_multi_hint": "Clique duplo ou arraste para a lista. Ctrl ou Shift + clique para escolher várias.",
    "music_dragging": "{n} faixas", "music_to_list": "Adicionar à lista  ▶", "music_whole_folder": "Pasta inteira  ▶▶",
    "music_subfolders": "Incluir subpastas", "music_order": "ORDEM", "music_consecutivo": "Em sequência",
    "music_aleatorio": "Aleatório", "music_loop": "Repetir lista", "music_on_air": "Colocar no ar", "music_stop": "■ Tirar música",
    "music_status_idle": "MÚSICA: sem lista no vMix", "music_loading": "Carregando a lista no vMix…",
    "music_status_loaded": "LISTA NO vMix: {n} faixas · {order} (fora do ar)",
    "music_status_on_air": "MÚSICA NO AR: {n} faixas · {order}",
    "music_vmix_failed": "O vMix não respondeu: não foi possível carregar a música",
    "music_loaded_log": "MÚSICA: {n} faixas carregadas em {input} ({order})",
    "music_stopped_log": "MÚSICA: parada", "music_log_on_air": "no ar",
    "music_bg_button": "🖼 Fundo MP3", "music_bg_title": "Fundo para faixas de áudio (MP3, WAV…)",
    "music_bg_hint": "O vMix não tem imagem para um MP3. Enquanto toca um, este fundo aparece sob o logo e os títulos.",
    "music_bg_active": "Usar fundo quando toca uma faixa de áudio", "music_bg_cover": "Mostrar a capa do disco (se o arquivo tiver)",
    "music_bg_text": "Mostrar artista e música (das etiquetas do arquivo)", "music_bg_file": "Imagem ou vídeo de fundo:",
    "music_bg_none": "(nenhum: usa a capa desfocada)", "music_bg_pick": "Escolher…", "music_bg_clear": "Remover",
    "music_bg_save": "SALVAR", "music_bg_applies": "As mudanças aparecem na próxima faixa.",
    "music_bg_pick_title": "Escolher imagem ou vídeo de fundo",
    "music_bg_no_layers": "FUNDO MP3: este vMix/motor não aceitou a camada em Musica_Relleno; os MP3 ficarão pretos.",
    "music_bg_failed": "FUNDO MP3: não foi possível preparar o fundo ({error})",
})

# Avisos y ventanas que estaban escritos sólo en español.
TRANSLATIONS["es"].update({
    "x_local_break_signal": 'LOCAL BREAK: SEÑAL',
    "x_local_break_none": 'LOCAL BREAK: SIN TANDA',
    "x_overlays_after_title": 'Overlays después de TANDA',
    "x_overlays_after_head": 'OVERLAYS DESPUÉS DE TANDA',
    "x_overlays_after_hint": 'OFF = no restaurar  |  ON = restaurar si estaba activo',
    "x_titles_missing": 'TopoPro - Titles no encontrado',
    "x_titles_missing_msg": "Copiá 'TopoPro_Titles.exe' en la misma carpeta que TopoPro - Playout.exe.",
    "x_open_failed": 'No se pudo abrir:\n{error}',
    "x_switch_open": 'Switch ya está abierto',
    "x_switch_open_msg": 'TopoPro - Switch ya se encuentra ejecutándose.',
    "x_switch_missing": 'TopoPro - Switch no encontrado',
    "x_switch_missing_msg": "Copiá 'TopoPro - Switch.exe' en la misma carpeta que TopoPro - Playout.exe.",
    "x_switch_failed": 'No se pudo abrir Switch',
    "x_schedule_open": 'Schedule ya está abierto',
    "x_schedule_open_msg": 'TopoPro Schedule ya se encuentra abierto.',
    "x_schedule_missing": 'Schedule no encontrado',
    "x_schedule_missing_msg": "Copiá 'TopoPro_Schedule.exe' en la misma carpeta que TopoPro Playout.",
    "x_schedule_failed": 'No se pudo abrir Schedule',
    "x_sync_error": 'Error de sincronización',
    "x_sync_error_msg": 'No se pudo actualizar desde Schedule.\nSe mantiene la programación anterior.\n\n{error}',
    "x_error": 'Error',
    "x_no_excel": 'No hay ningún Excel vinculado para este día.',
    "x_file_missing": 'Archivo no encontrado',
    "x_file_missing_msg": 'No se pudo encontrar el archivo:\n{path}\n\n¿Querés buscar el archivo manualmente?',
    "x_syncing_excel": '⏳ Sincronizando datos con Excel...',
    "x_dont_close": 'Por favor, no cierres la aplicación.',
    "x_sync_ok": 'Sincronización exitosa',
    "x_sync_ok_msg": 'Se actualizó la lista leyendo el Excel del día {day}.\nArchivo: {file}',
    "x_excel_read_failed": 'No se pudo leer el archivo Excel:\n{error}',
    "x_pick_live_input": 'Seleccioná un Input válido de vMix para el VIVO.',
    "x_pick_main_movie_live": 'Seleccioná primero la PELÍCULA o VIVO principal.',
    "x_need_title_text": 'Escribí un texto para el Title.',
    "x_need_ticker_text": 'Escribí el texto que va a pasar en el Ticker.',
    "x_pick_main": 'Seleccioná primero un elemento principal.',
    "x_pick_input_show": 'Seleccioná el Input de vMix que querés mostrar.',
    "x_free_title": 'LIBRE',
    "x_pick_overlay": 'Elegí Overlay (4 al 8):',
    "x_pick_main_any": 'Seleccioná primero la PELÍCULA, TANDA o VIVO principal.',
    "x_record": 'Grabar',
    "x_record_exists": 'Ese elemento ya tiene la subtarea GRABAR.',
    "x_logo_title": 'Control de Logo vMix',
    "x_logo_head": '🎛️ CONTROLADOR DE LOGO PRO',
    "x_logo_pick": '📂 SELECCIONAR ARCHIVO DE LOGO',
    "x_logo_use_input": 'O usar un input de logo ya cargado en vMix:',
    "x_logo_refresh": '🔄 ACTUALIZAR INPUTS DE VMIX',
    "x_logo_force": '📥 FORZAR INYECTAR EN VMIX VIA RED',
    "x_logo_on": '📺 ENCENDER EN OVERLAY 1',
    "x_logo_off": '🔇 APAGAR DE OVERLAY 1',
    "x_logo_size": 'Tamaño (Zoom):',
    "x_logo_pan_x": 'Posición Horizontal (Pan X):',
    "x_logo_pan_y": 'Posición Vertical (Pan Y):',
    "x_preload_error": 'ERROR DE PRECARGA',
    "x_attention": 'Atención',
    "x_no_live": 'No se encontró ningún item de tipo VIVO.',
    "x_week_title": 'Administración de Playout semanal',
    "x_week_head": '📅 GESTIÓN DE EXCEL SEMANAL',
    "x_week_pick_day": 'Seleccionar día:',
    "x_loaded": 'Cargado',
    "x_week_linked": 'El Excel fue vinculado al día {day}.',
    "x_confirm": 'Confirmar',
    "x_week_delete_day_ask": '¿Estás seguro de que querés ELIMINAR todo el contenido del día {day}?',
    "x_deleted": 'Borrado',
    "x_week_day_cleared": 'Se limpió la programación y el Excel vinculado del {day}.',
    "x_danger": '¡PELIGRO!',
    "x_week_clear_all_ask": 'Esto eliminará la programación completa de TODOS los días de la semana.\n¿Proceder?',
    "x_all_deleted": 'Borrado completo',
    "x_week_all_cleared": 'Toda la base de datos semanal fue vaciada.',
    "x_week_load": '📥 CARGAR/VINCULAR EXCEL AL DÍA SELECCIONADO',
    "x_week_delete_day": '🗑️ ELIMINAR PROGRAMACIÓN DE ESE DÍA',
    "x_week_clear_all": '❌ VACIAR TODA LA SEMANA COMPLETA',
    "x_edit": 'Editar',
    "x_need_integer": 'Ingresá un número entero válido.',
    "x_clear_day_ask": '¿Borrar toda la lista para el día {day}?',
    "x_save": 'GUARDAR',
    "x_wait": 'Aguarde...',
    "x_schedule_synced": 'SCHEDULE SINCRONIZADO: {time}',
    "x_vmix_input": 'Input vMix:',
    "x_vmix_input_name": 'Input vMix: {name}',
})
TRANSLATIONS["en"].update({
    "x_local_break_signal": 'LOCAL BREAK: SIGNAL',
    "x_local_break_none": 'LOCAL BREAK: NO BREAK',
    "x_overlays_after_title": 'Overlays after BREAK',
    "x_overlays_after_head": 'OVERLAYS AFTER BREAK',
    "x_overlays_after_hint": "OFF = don't restore  |  ON = restore if it was active",
    "x_titles_missing": 'TopoPro - Titles not found',
    "x_titles_missing_msg": "Copy 'TopoPro_Titles.exe' into the same folder as TopoPro - Playout.exe.",
    "x_open_failed": 'Could not open:\n{error}',
    "x_switch_open": 'Switch is already open',
    "x_switch_open_msg": 'TopoPro - Switch is already running.',
    "x_switch_missing": 'TopoPro - Switch not found',
    "x_switch_missing_msg": "Copy 'TopoPro - Switch.exe' into the same folder as TopoPro - Playout.exe.",
    "x_switch_failed": 'Could not open Switch',
    "x_schedule_open": 'Schedule is already open',
    "x_schedule_open_msg": 'TopoPro Schedule is already open.',
    "x_schedule_missing": 'Schedule not found',
    "x_schedule_missing_msg": "Copy 'TopoPro_Schedule.exe' into the same folder as TopoPro Playout.",
    "x_schedule_failed": 'Could not open Schedule',
    "x_sync_error": 'Sync error',
    "x_sync_error_msg": 'Could not update from Schedule.\nThe previous schedule is kept.\n\n{error}',
    "x_error": 'Error',
    "x_no_excel": 'No Excel file is linked to this day.',
    "x_file_missing": 'File not found',
    "x_file_missing_msg": 'Could not find the file:\n{path}\n\nDo you want to look for it manually?',
    "x_syncing_excel": '⏳ Syncing data with Excel...',
    "x_dont_close": "Please don't close the application.",
    "x_sync_ok": 'Sync complete',
    "x_sync_ok_msg": 'The list was updated from the Excel for {day}.\nFile: {file}',
    "x_excel_read_failed": 'Could not read the Excel file:\n{error}',
    "x_pick_live_input": 'Select a valid vMix input for the LIVE item.',
    "x_pick_main_movie_live": 'First select the main MOVIE or LIVE item.',
    "x_need_title_text": 'Write a text for the Title.',
    "x_need_ticker_text": 'Write the text that will scroll in the Ticker.',
    "x_pick_main": 'First select a main item.',
    "x_pick_input_show": 'Select the vMix input you want to show.',
    "x_free_title": 'FREE',
    "x_pick_overlay": 'Choose overlay (4 to 8):',
    "x_pick_main_any": 'First select the main MOVIE, BREAK or LIVE item.',
    "x_record": 'Record',
    "x_record_exists": 'That item already has the RECORD subtask.',
    "x_logo_title": 'vMix logo control',
    "x_logo_head": '🎛️ LOGO PRO CONTROLLER',
    "x_logo_pick": '📂 SELECT LOGO FILE',
    "x_logo_use_input": 'Or use a logo input already loaded in vMix:',
    "x_logo_refresh": '🔄 REFRESH VMIX INPUTS',
    "x_logo_force": '📥 FORCE LOAD INTO VMIX OVER THE NETWORK',
    "x_logo_on": '📺 TURN ON IN OVERLAY 1',
    "x_logo_off": '🔇 TURN OFF OVERLAY 1',
    "x_logo_size": 'Size (Zoom):',
    "x_logo_pan_x": 'Horizontal position (Pan X):',
    "x_logo_pan_y": 'Vertical position (Pan Y):',
    "x_preload_error": 'PRELOAD ERROR',
    "x_attention": 'Attention',
    "x_no_live": 'No LIVE item was found.',
    "x_week_title": 'Weekly Playout management',
    "x_week_head": '📅 WEEKLY EXCEL MANAGEMENT',
    "x_week_pick_day": 'Select day:',
    "x_loaded": 'Loaded',
    "x_week_linked": 'The Excel file was linked to {day}.',
    "x_confirm": 'Confirm',
    "x_week_delete_day_ask": 'Are you sure you want to DELETE everything for {day}?',
    "x_deleted": 'Deleted',
    "x_week_day_cleared": 'The schedule and the linked Excel for {day} were cleared.',
    "x_danger": 'DANGER!',
    "x_week_clear_all_ask": 'This will delete the whole schedule for ALL days of the week.\nProceed?',
    "x_all_deleted": 'Everything deleted',
    "x_week_all_cleared": 'The whole weekly database was emptied.',
    "x_week_load": '📥 LOAD/LINK EXCEL TO THE SELECTED DAY',
    "x_week_delete_day": "🗑️ DELETE THAT DAY'S SCHEDULE",
    "x_week_clear_all": '❌ EMPTY THE WHOLE WEEK',
    "x_edit": 'Edit',
    "x_need_integer": 'Enter a valid whole number.',
    "x_clear_day_ask": 'Delete the whole list for {day}?',
    "x_save": 'SAVE',
    "x_wait": 'Please wait...',
    "x_schedule_synced": 'SCHEDULE SYNCED: {time}',
    "x_vmix_input": 'vMix input:',
    "x_vmix_input_name": 'vMix input: {name}',
})
TRANSLATIONS["pt"].update({
    "x_local_break_signal": 'LOCAL BREAK: SINAL',
    "x_local_break_none": 'LOCAL BREAK: SEM INTERVALO',
    "x_overlays_after_title": 'Overlays depois do INTERVALO',
    "x_overlays_after_head": 'OVERLAYS DEPOIS DO INTERVALO',
    "x_overlays_after_hint": 'OFF = não restaurar  |  ON = restaurar se estava ativo',
    "x_titles_missing": 'TopoPro - Titles não encontrado',
    "x_titles_missing_msg": "Copie 'TopoPro_Titles.exe' na mesma pasta que TopoPro - Playout.exe.",
    "x_open_failed": 'Não foi possível abrir:\n{error}',
    "x_switch_open": 'O Switch já está aberto',
    "x_switch_open_msg": 'O TopoPro - Switch já está em execução.',
    "x_switch_missing": 'TopoPro - Switch não encontrado',
    "x_switch_missing_msg": "Copie 'TopoPro - Switch.exe' na mesma pasta que TopoPro - Playout.exe.",
    "x_switch_failed": 'Não foi possível abrir o Switch',
    "x_schedule_open": 'O Schedule já está aberto',
    "x_schedule_open_msg": 'O TopoPro Schedule já está aberto.',
    "x_schedule_missing": 'Schedule não encontrado',
    "x_schedule_missing_msg": "Copie 'TopoPro_Schedule.exe' na mesma pasta que o TopoPro Playout.",
    "x_schedule_failed": 'Não foi possível abrir o Schedule',
    "x_sync_error": 'Erro de sincronização',
    "x_sync_error_msg": 'Não foi possível atualizar a partir do Schedule.\nA programação anterior é mantida.\n\n{error}',
    "x_error": 'Erro',
    "x_no_excel": 'Nenhum Excel está vinculado a este dia.',
    "x_file_missing": 'Arquivo não encontrado',
    "x_file_missing_msg": 'Não foi possível encontrar o arquivo:\n{path}\n\nQuer procurar o arquivo manualmente?',
    "x_syncing_excel": '⏳ Sincronizando dados com o Excel...',
    "x_dont_close": 'Por favor, não feche o aplicativo.',
    "x_sync_ok": 'Sincronização concluída',
    "x_sync_ok_msg": 'A lista foi atualizada a partir do Excel de {day}.\nArquivo: {file}',
    "x_excel_read_failed": 'Não foi possível ler o arquivo Excel:\n{error}',
    "x_pick_live_input": 'Selecione um input válido do vMix para o AO VIVO.',
    "x_pick_main_movie_live": 'Selecione primeiro o FILME ou AO VIVO principal.',
    "x_need_title_text": 'Escreva um texto para o Title.',
    "x_need_ticker_text": 'Escreva o texto que vai passar no Ticker.',
    "x_pick_main": 'Selecione primeiro um item principal.',
    "x_pick_input_show": 'Selecione o input do vMix que você quer mostrar.',
    "x_free_title": 'LIVRE',
    "x_pick_overlay": 'Escolha o overlay (4 a 8):',
    "x_pick_main_any": 'Selecione primeiro o FILME, INTERVALO ou AO VIVO principal.',
    "x_record": 'Gravar',
    "x_record_exists": 'Esse item já tem a subtarefa GRAVAR.',
    "x_logo_title": 'Controle de logo do vMix',
    "x_logo_head": '🎛️ CONTROLADOR DE LOGO PRO',
    "x_logo_pick": '📂 SELECIONAR ARQUIVO DE LOGO',
    "x_logo_use_input": 'Ou usar um input de logo já carregado no vMix:',
    "x_logo_refresh": '🔄 ATUALIZAR INPUTS DO VMIX',
    "x_logo_force": '📥 FORÇAR CARREGAR NO VMIX PELA REDE',
    "x_logo_on": '📺 LIGAR NO OVERLAY 1',
    "x_logo_off": '🔇 DESLIGAR DO OVERLAY 1',
    "x_logo_size": 'Tamanho (Zoom):',
    "x_logo_pan_x": 'Posição horizontal (Pan X):',
    "x_logo_pan_y": 'Posição vertical (Pan Y):',
    "x_preload_error": 'ERRO DE PRÉ-CARREGAMENTO',
    "x_attention": 'Atenção',
    "x_no_live": 'Nenhum item do tipo AO VIVO foi encontrado.',
    "x_week_title": 'Gestão semanal do Playout',
    "x_week_head": '📅 GESTÃO SEMANAL DE EXCEL',
    "x_week_pick_day": 'Selecionar dia:',
    "x_loaded": 'Carregado',
    "x_week_linked": 'O Excel foi vinculado a {day}.',
    "x_confirm": 'Confirmar',
    "x_week_delete_day_ask": 'Tem certeza de que quer EXCLUIR todo o conteúdo de {day}?',
    "x_deleted": 'Excluído',
    "x_week_day_cleared": 'A programação e o Excel vinculado de {day} foram apagados.',
    "x_danger": 'PERIGO!',
    "x_week_clear_all_ask": 'Isto vai excluir a programação completa de TODOS os dias da semana.\nContinuar?',
    "x_all_deleted": 'Tudo excluído',
    "x_week_all_cleared": 'Todo o banco de dados semanal foi esvaziado.',
    "x_week_load": '📥 CARREGAR/VINCULAR EXCEL AO DIA SELECIONADO',
    "x_week_delete_day": '🗑️ EXCLUIR A PROGRAMAÇÃO DESSE DIA',
    "x_week_clear_all": '❌ ESVAZIAR A SEMANA INTEIRA',
    "x_edit": 'Editar',
    "x_need_integer": 'Digite um número inteiro válido.',
    "x_clear_day_ask": 'Apagar toda a lista de {day}?',
    "x_save": 'SALVAR',
    "x_wait": 'Aguarde...',
    "x_schedule_synced": 'SCHEDULE SINCRONIZADO: {time}',
    "x_vmix_input": 'Input do vMix:',
    "x_vmix_input_name": 'Input do vMix: {name}',
})

def load_language():
    try:
        data = json.loads(LANG_CONFIG_FILE.read_text(encoding="utf-8"))
        value = str(data.get("language", "es")).lower()
        return value if value in TRANSLATIONS else "es"
    except Exception:
        return "es"

CURRENT_LANGUAGE = load_language()
multilista.fijar_idioma(CURRENT_LANGUAGE)

def tr(key):
    return TRANSLATIONS.get(CURRENT_LANGUAGE, TRANSLATIONS["es"]).get(key, key)

def trf(key, **kwargs):
    try:
        return tr(key).format(**kwargs)
    except Exception:
        return tr(key)

def rtx(key, **kwargs):
    """Textos de TopoPro Redundancy (viven en topopro_redundancy)."""
    return redundancia.texto(CURRENT_LANGUAGE, key, **kwargs)


TYPE_INTERNAL_TO_KEY = {"PELICULA": "movie", "TANDA": "break", "VIVO": "live"}
DAY_INTERNAL_TO_KEY = {
    "Lunes": "monday", "Martes": "tuesday", "Miércoles": "wednesday",
    "Jueves": "thursday", "Viernes": "friday", "Sábado": "saturday", "Domingo": "sunday",
}

def visible_type(value):
    return tr(TYPE_INTERNAL_TO_KEY.get(str(value).upper(), str(value)))

def internal_type(value):
    normalized = str(value or "").strip().upper()
    for internal, key in TYPE_INTERNAL_TO_KEY.items():
        for language in TRANSLATIONS.values():
            if normalized == str(language.get(key, "")).upper():
                return internal
    return normalized

def visible_day(value):
    return tr(DAY_INTERNAL_TO_KEY.get(str(value), str(value)))

def internal_day(value):
    normalized = str(value or "").strip().casefold()
    for internal, key in DAY_INTERNAL_TO_KEY.items():
        for language in TRANSLATIONS.values():
            if normalized == str(language.get(key, "")).strip().casefold():
                return internal
    return str(value or "Lunes")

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

def leer_vmix_url_suite():
    """Dirección de vMix guardada para toda la suite (la define Playout)."""
    try:
        return str(json.loads(LANG_CONFIG_FILE.read_text(encoding="utf-8")).get("vmix_url") or "").strip()
    except Exception:
        return ""


def vmix_url_valida(url):
    """http(s)://host[:puerto]/... con puerto 1-65535 (88886 o 8O88 no sirven)."""
    try:
        partes = urllib.parse.urlsplit(str(url or "").strip())
        puerto = partes.port
    except ValueError:
        return False
    return partes.scheme in ("http", "https") and bool(partes.hostname) and (puerto is None or puerto > 0)


def guardar_vmix_url_suite(url):
    """Guarda la dirección de vMix donde Schedule y Titles la leen. No toca el resto del archivo."""
    url = str(url or "").strip()
    if not url:
        return
    data = {}
    try:
        data = json.loads(LANG_CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    if not isinstance(data, dict):
        data = {}
    if data.get("vmix_url") == url:
        return
    data["vmix_url"] = url
    LANG_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    temporal = LANG_CONFIG_FILE.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(temporal), str(LANG_CONFIG_FILE))


# Empalme con zoom: lo configura Titles (pestaña Zoom) y lo renueva mientras está abierto.
EMPALME_FILE = LANG_CONFIG_DIR / "Titles" / "zoom_empalme.json"
EMPALME_VIGENCIA_SEGUNDOS = 30      # si Titles no lo renovó en este tiempo (cerrado), no hay empalme
EMPALME_MARGEN_SEGUNDOS = 10        # el ítem tiene que durar al menos el empalme más esto
EMPALME_MARGEN_BORRADO = 4          # el que termina se borra esto después del final del empalme


def leer_empalme_titles(ahora=None):
    """Segundos de empalme que pide Titles, o 0 (apagado, Titles cerrado o archivo roto)."""
    try:
        data = json.loads(EMPALME_FILE.read_text(encoding="utf-8"))
        vigente = (ahora or time.time()) - float(data.get("updated") or 0) <= EMPALME_VIGENCIA_SEGUNDOS
        return int(data.get("seconds") or 0) if data.get("enabled") and vigente else 0
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


# TopoPro OBS Bridge: atiende la API de vMix y la pasa a OBS. Lo prende el interruptor OBS.
OBS_BRIDGE_EXE = "TopoPro_OBS_Bridge.exe"
OBS_BRIDGE_KEY = "obs_bridge"            # en la config de la suite (config.json)
OBS_BRIDGE_EDITION = "TopoPro OBS Bridge"  # lo que el puente informa como <edition>
OBS_BRIDGE_LOG = LANG_CONFIG_DIR / "OBS" / "obs_bridge.log"
OBS_BRIDGE_PID_FILE = LANG_CONFIG_DIR / "OBS" / "obs_bridge_playout.pid"  # el que abrió Playout
OBS_BRIDGE_CHECK_MS = 4000


def estado_obs_bridge(url):
    """(nivel, mensaje) para el monitor según quién contesta en la dirección de vMix."""
    try:
        respuesta = requests.get(url, timeout=2)
    except requests.RequestException:
        return "ERROR", trf("obs_no_answer", path=OBS_BRIDGE_LOG)
    if respuesta.status_code == 503:
        return "ALERTA", tr("obs_waiting")   # el puente está, OBS todavía no
    try:
        raiz = ET.fromstring(respuesta.content)
    except ET.ParseError:
        return "ERROR", trf("obs_no_answer", path=OBS_BRIDGE_LOG)
    edicion = (raiz.findtext("edition") or "").strip()
    if edicion == OBS_BRIDGE_EDITION:
        return "OK", tr("obs_ready")
    nombre = " ".join(p for p in (edicion or "vMix", (raiz.findtext("version") or "").strip()) if p)
    return "ALERTA", trf("obs_port_busy", name=nombre)


def app_base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))

PROGRAMACIONES_DIR = DATA_DIR / "programaciones"
PROGRAMACIONES_DIR.mkdir(parents=True, exist_ok=True)

REPORTE_TANDAS_FILE = DATA_DIR / "reportes" / "tandas_emitidas.csv"
REPORTE_TANDAS_ENCABEZADO = ["fecha", "hora", "dia", "nombre", "duracion_segundos", "carpeta"]


def registrar_tanda_emitida(nombre, duracion, dia, carpeta=""):
    """Un renglón por cada tanda que salió al aire: para el informe de
    publicidad (nombre, cuánto duró, a qué hora y qué día)."""
    REPORTE_TANDAS_FILE.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not REPORTE_TANDAS_FILE.exists()
    with open(REPORTE_TANDAS_FILE, "a", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        if nuevo:
            writer.writerow(REPORTE_TANDAS_ENCABEZADO)
        ahora = datetime.now()
        writer.writerow([ahora.strftime("%Y-%m-%d"), ahora.strftime("%H:%M:%S"),
                         dia or "", nombre, int(duracion), carpeta])


def leer_reporte_tandas():
    """Lista de dicts, más reciente primero. Vacío si todavía no se emitió
    ninguna tanda manual."""
    if not REPORTE_TANDAS_FILE.exists():
        return []
    with open(REPORTE_TANDAS_FILE, "r", newline="", encoding="utf-8") as fh:
        filas = list(csv.DictReader(fh))
    return list(reversed(filas))


TANDAS_MANUALES_CONFIG = DATA_DIR / "tandas_manuales.json"
EXTENSIONES_TANDA_VALIDAS = {".mp4", ".mov", ".mkv", ".avi", ".mxf"}


def cargar_carpetas_tandas_manuales():
    """Lista de carpetas (locales o de red, \\\\servidor\\carpeta funciona
    igual que cualquier otra ruta). Compatible con la config vieja de una
    sola carpeta ('carpeta'), que se migra sola a una lista de un elemento."""
    try:
        datos = json.loads(TANDAS_MANUALES_CONFIG.read_text(encoding="utf-8"))
    except Exception:
        return []
    carpetas = datos.get("carpetas")
    if isinstance(carpetas, list):
        return [c for c in carpetas if str(c).strip()]
    antigua = str(datos.get("carpeta") or "").strip()
    return [antigua] if antigua else []


def guardar_carpetas_tandas_manuales(carpetas):
    TANDAS_MANUALES_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = TANDAS_MANUALES_CONFIG.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"carpetas": list(carpetas)}, ensure_ascii=False), encoding="utf-8")
    os.replace(str(tmp), str(TANDAS_MANUALES_CONFIG))


def _duracion_con_ffprobe_tanda(path, ffprobe):
    try:
        salida = subprocess.check_output(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            stderr=subprocess.STDOUT, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return max(0, int(float(salida.strip())))
    except Exception:
        return None


def debe_seguir_esperando(extender_activo, segundos_transcurridos, duracion_espera):
    """La espera normal de cada ítem termina sola al cumplirse su duración.
    Con 'Extender vivo' activo, se ignora esa duración y sigue esperando
    indefinidamente hasta que el operador lo apague (debe_saltar se encarga
    de cortar la espera en el momento exacto)."""
    return bool(extender_activo) or segundos_transcurridos < duracion_espera


def tanda_sigue_al_aire(items_playlist, current_loop_idx, motor_encendido, item_tanda_referencia):
    """True mientras el item que está sonando AHORA es exactamente ese
    objeto de tanda (comparación por identidad, no por contenido: dos
    tandas podrían tener el mismo nombre). Se usa para saber si ya volvió
    sola al vivo."""
    if item_tanda_referencia is None or not motor_encendido:
        return False
    if not (0 <= current_loop_idx < len(items_playlist)):
        return False
    return items_playlist[current_loop_idx] is item_tanda_referencia


def calcular_restante_tanda(duracion_tanda, transcurrido):
    return max(0, int(duracion_tanda) - int(transcurrido or 0))


def formatear_mmss(segundos):
    segundos = max(0, int(segundos))
    return f"{segundos // 60:02d}:{segundos % 60:02d}"


def escanear_tandas_manuales(carpetas, ffprobe):
    """Catálogo de varias carpetas a la vez (locales o de red). No guarda
    caché propia; se vuelve a escanear cada vez que se abre el panel (son
    carpetas chicas, el costo es bajo)."""
    if isinstance(carpetas, (str, Path)):
        carpetas = [carpetas]
    resultado = []
    for carpeta in carpetas:
        try:
            archivos = sorted(Path(carpeta).iterdir())
        except Exception:
            continue
        for p in archivos:
            if p.suffix.lower() not in EXTENSIONES_TANDA_VALIDAS:
                continue
            duracion = _duracion_con_ffprobe_tanda(p, ffprobe) if ffprobe else None
            if duracion:
                resultado.append({"path": str(p), "nombre": p.name, "duracion": duracion,
                                  "carpeta": str(carpeta)})
    return resultado


MUSICA_RELLENO_CONFIG = DATA_DIR / "musica_relleno.json"
MUSICA_RELLENO_INPUT = "Musica_Relleno"   # lista propia en vMix: no toca los inputs del Playout
EXTENSIONES_MUSICA = {".mp3", ".wav", ".aac", ".m4a", ".flac", ".ogg", ".wma", ".aif", ".aiff"} | EXTENSIONES_TANDA_VALIDAS
MAX_TEMAS_MUSICA = 3000
# graficos: con el relleno al aire quedan el logo, Titles y demás overlays (False = se apagan y vuelven al sacarlo).
DEFAULT_MUSICA = {"carpetas": [], "aleatorio": False, "repetir": True, "al_aire": True, "subcarpetas": False, "graficos": True,
                  "listas": [1]}


def cargar_config_musica():
    try:
        datos = json.loads(MUSICA_RELLENO_CONFIG.read_text(encoding="utf-8"))
    except Exception:
        datos = {}
    config = dict(DEFAULT_MUSICA)
    if isinstance(datos, dict):
        carpetas = datos.get("carpetas")
        config["carpetas"] = [str(c) for c in carpetas if str(c).strip()] if isinstance(carpetas, list) else []
        for clave in ("aleatorio", "repetir", "al_aire", "subcarpetas", "graficos"):
            config[clave] = bool(datos.get(clave, DEFAULT_MUSICA[clave]))
        listas = datos.get("listas")
        if isinstance(listas, list):
            config["listas"] = sorted({int(n) for n in listas if str(n).isdigit() and 1 <= int(n) <= 4})
    return config


def guardar_config_musica(config):
    MUSICA_RELLENO_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = MUSICA_RELLENO_CONFIG.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    os.replace(str(tmp), str(MUSICA_RELLENO_CONFIG))


def escanear_musica(carpetas, subcarpetas=False, limite=MAX_TEMAS_MUSICA):
    """Temas de una o varias carpetas (locales o de red), en orden alfabético.
    Rápido a propósito: no mide duraciones (en una carpeta de red con cientos
    de temas tardaría minutos); el panel las completa después, de fondo."""
    if isinstance(carpetas, (str, Path)):
        carpetas = [carpetas]
    resultado = []
    for carpeta in carpetas:
        try:
            if subcarpetas:
                rutas = []
                for raiz, dirs, archivos in os.walk(carpeta):
                    dirs[:] = sorted(d for d in dirs if not d.startswith(("$", ".")))
                    rutas.extend(Path(raiz) / nombre for nombre in archivos)
            else:
                rutas = [p for p in Path(carpeta).iterdir() if p.is_file()]
        except Exception:
            continue
        for p in sorted(rutas, key=lambda r: str(r).lower()):
            if p.suffix.lower() in EXTENSIONES_MUSICA:
                resultado.append({"path": str(p), "nombre": p.name, "duracion": 0, "carpeta": str(carpeta)})
                if len(resultado) >= limite:
                    return resultado
    return resultado


def ordenar_lista_musica(temas, aleatorio, rng=random):
    """Copia de la lista: tal cual (consecutivo) o mezclada (aleatorio)."""
    temas = list(temas or [])
    if aleatorio:
        rng.shuffle(temas)
    return temas


def formatear_hmmss(segundos):
    segundos = max(0, int(segundos or 0))
    horas, resto = divmod(segundos, 3600)
    return f"{horas}:{resto // 60:02d}:{resto % 60:02d}" if horas else formatear_mmss(resto)


LIVE_SYNC_FILE = str(PROGRAMACIONES_DIR / "topopro_live_schedule.json")
NEXT_SYNC_FILE = str(PROGRAMACIONES_DIR / "topopro_next_schedule.json")


def queue_sync_file(posicion):
    """Semana en cola más allá de 'próxima': posición 2, 3, 4...
    (posición 1 es 'próxima', ya cubierta por NEXT_SYNC_FILE)."""
    return str(PROGRAMACIONES_DIR / f"topopro_queue_schedule_{posicion}.json")


def shift_schedule_queue(max_posiciones=8):
    """Al activarse 'próxima' y pasar a ser la semana al aire, esto corre
    la cola un lugar: la semana en posición 2 pasa a ser la nueva 'próxima',
    la 3 pasa a 2, etc. Mismo principio que la precarga de archivos: la que
    sigue ya está lista esperando antes de que haga falta.
    Devuelve cuántas posiciones tenían archivo y se corrieron."""
    movidas = 0
    for posicion in range(2, max_posiciones + 1):
        origen = queue_sync_file(posicion)
        if not os.path.exists(origen):
            break
        destino = NEXT_SYNC_FILE if posicion == 2 else queue_sync_file(posicion - 1)
        temporal = destino + ".tmp"
        with open(origen, "rb") as fh:
            contenido = fh.read()
        with open(temporal, "wb") as fh:
            fh.write(contenido)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temporal, destino)
        os.remove(origen)
        movidas += 1
    return movidas

# --- TOPOPRO AGENT ---
AGENT_DIR = DATA_DIR / "Agent"
AGENT_DIR.mkdir(parents=True, exist_ok=True)
PLAYOUT_STATUS_FILE = AGENT_DIR / "playout_status.json"
REMOTE_COMMAND_FILE = AGENT_DIR / "remote_command.json"
REMOTE_COMMAND_MAX_AGE = 15  # segundos; una orden más vieja se descarta sin ejecutar
SCHEDULE_SCRIPT_NAMES = [
    "TopoPro_Schedule_V5_13.py",
    "TopoPro - Schedule.exe",
    "TopoPro Schedule.py",
    "TopoPro-Schedule_V5.py",
    "TopoPro_Schedule.py",
]

def abrir_ventana_reporte_tandas(root):
    ventana = tk.Toplevel(root)
    ventana.title(tr("manual_break_report_title"))
    ventana.geometry("760x420")
    ventana.configure(bg="#171c27")
    ventana.transient(root)

    columnas = ("fecha", "hora", "dia", "nombre", "duracion_segundos", "carpeta")
    tabla = ttk.Treeview(ventana, columns=columnas, show="headings")
    titulos = {"fecha": tr("col_date"), "hora": tr("col_time"), "dia": tr("col_day"),
              "nombre": tr("col_name"), "duracion_segundos": tr("col_duration_sec"),
              "carpeta": tr("col_folder")}
    for col in columnas:
        tabla.heading(col, text=titulos[col])
        tabla.column(col, width=160 if col in ("nombre", "carpeta") else 90)
    tabla.pack(fill="both", expand=True, padx=12, pady=12)

    filas = leer_reporte_tandas()
    if not filas:
        tk.Label(ventana, text=tr("manual_break_report_empty"), bg="#171c27", fg="#8e99ad").pack(pady=10)
    for fila in filas:
        tabla.insert("", "end", values=[fila.get(c, "") for c in columnas])

    def guardar_copia():
        destino = filedialog.asksaveasfilename(
            parent=ventana, title=tr("manual_break_report_save"),
            defaultextension=".csv", initialfile="tandas_emitidas.csv",
            filetypes=[("CSV", "*.csv")])
        if destino:
            shutil.copy2(REPORTE_TANDAS_FILE, destino)
            messagebox.showinfo(tr("manual_break_report_title"),
                               trf("manual_break_report_saved", path=destino), parent=ventana)

    tk.Button(ventana, text=tr("manual_break_report_save"), bg="#4f5d73", fg="white", bd=0,
             padx=10, pady=6, command=guardar_copia).pack(pady=(0, 12))


def listar_unidades():
    """Letras de unidad presentes (discos, pendrives y unidades de red
    conectadas), igual que 'Este equipo' en el Explorador."""
    try:
        import ctypes
        mascara = ctypes.windll.kernel32.GetLogicalDrives()
    except Exception:
        return ["/"]
    return [f"{chr(65 + i)}:\\" for i in range(26) if mascara & (1 << i)]


def listar_subcarpetas(ruta):
    """Subcarpetas visibles de una ruta local o de red. Las ocultas se
    saltean, como hace el Explorador por defecto."""
    resultado = []
    try:
        with os.scandir(ruta) as entradas:
            for entrada in entradas:
                try:
                    if not entrada.is_dir() or entrada.name.startswith(("$", ".")):
                        continue
                    atributos = getattr(entrada.stat(follow_symlinks=False), "st_file_attributes", 0)
                    if atributos & 2:  # FILE_ATTRIBUTE_HIDDEN
                        continue
                    resultado.append(entrada.path)
                except OSError:
                    continue
    except Exception:
        return []
    return sorted(resultado, key=str.lower)


def _wnet_enumerar(nombre_remoto=None, proveedor=None, ambito=2):
    """Hijos de un recurso de red (sin argumentos: la raíz 'Red') usando
    WNetEnumResource, la API de Windows para recorrer la red. 'ambito':
    2 = toda la red, 1 = conexiones activas, 3 = unidades recordadas,
    5 = equipos del grupo de trabajo actual. Devuelve [] fuera de Windows
    o si la red no responde."""
    try:
        import ctypes
        from ctypes import wintypes

        class NETRESOURCE(ctypes.Structure):
            _fields_ = [("dwScope", wintypes.DWORD), ("dwType", wintypes.DWORD),
                        ("dwDisplayType", wintypes.DWORD), ("dwUsage", wintypes.DWORD),
                        ("lpLocalName", wintypes.LPWSTR), ("lpRemoteName", wintypes.LPWSTR),
                        ("lpComment", wintypes.LPWSTR), ("lpProvider", wintypes.LPWSTR)]

        mpr = ctypes.WinDLL("mpr")
        mpr.WNetOpenEnumW.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                      ctypes.POINTER(NETRESOURCE), ctypes.POINTER(wintypes.HANDLE)]
        mpr.WNetOpenEnumW.restype = wintypes.DWORD
        mpr.WNetEnumResourceW.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD),
                                          ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
        mpr.WNetEnumResourceW.restype = wintypes.DWORD
        mpr.WNetCloseEnum.argtypes = [wintypes.HANDLE]

        padre = None
        if nombre_remoto or proveedor:
            # RESOURCE_GLOBALNET, RESOURCETYPE_ANY, RESOURCEUSAGE_CONTAINER
            padre = ctypes.byref(NETRESOURCE(2, 0, 0, 2, None, nombre_remoto, None, proveedor))
        manejador = wintypes.HANDLE()
        if mpr.WNetOpenEnumW(ambito, 1, 0, padre, ctypes.byref(manejador)) != 0:  # 1 = RESOURCETYPE_DISK
            return []
        resultado = []
        try:
            buffer = ctypes.create_string_buffer(32768)
            while True:
                cantidad = wintypes.DWORD(0xFFFFFFFF)
                tamano = wintypes.DWORD(len(buffer))
                if mpr.WNetEnumResourceW(manejador, ctypes.byref(cantidad), buffer, ctypes.byref(tamano)) != 0:
                    break
                recursos = ctypes.cast(buffer, ctypes.POINTER(NETRESOURCE))
                for i in range(cantidad.value):
                    r = recursos[i]
                    resultado.append({"nombre": r.lpRemoteName or "", "proveedor": r.lpProvider,
                                      "display": r.dwDisplayType, "usage": r.dwUsage})
        finally:
            mpr.WNetCloseEnum(manejador)
        return resultado
    except Exception:
        return []


def listar_servidores_red(conocidos=(), max_nivel=3):
    """Equipos de la red (\\\\NOMBRE). Baja por proveedores y grupos de
    trabajo hasta encontrar equipos. 'conocidos' suma los servidores de
    rutas ya usadas, por si Windows no los anuncia."""
    servidores = {}
    # Unidades de red conectadas o recordadas y equipos del grupo de trabajo.
    conocidos = list(conocidos) + [r["nombre"] for ambito in (1, 3, 5) for r in _wnet_enumerar(ambito=ambito)]
    for ruta in conocidos:
        ruta = str(ruta).replace("/", "\\")
        if ruta.startswith("\\\\"):
            partes = [p for p in ruta.split("\\") if p]
            if partes:
                servidores["\\\\" + partes[0].lower()] = "\\\\" + partes[0]
    pendientes = [(None, None, 0)]
    while pendientes:
        nombre, proveedor, nivel = pendientes.pop()
        for r in _wnet_enumerar(nombre, proveedor):
            if r["display"] == 2 or r["nombre"].startswith("\\\\"):  # RESOURCEDISPLAYTYPE_SERVER
                if r["nombre"]:
                    servidores.setdefault(r["nombre"].lower(), r["nombre"])
            elif r["usage"] & 2 and nivel < max_nivel:  # contenedor: proveedor, dominio, grupo
                pendientes.append((r["nombre"] or None, r["proveedor"], nivel + 1))
    return sorted(servidores.values(), key=str.lower)


def listar_recursos_servidor(servidor):
    """Carpetas compartidas de un equipo de la red (\\\\NOMBRE\\recurso)."""
    return sorted({r["nombre"] for r in _wnet_enumerar(servidor) if r["nombre"]}, key=str.lower)


def nombre_visible_carpeta(ruta):
    ruta = str(ruta)
    return os.path.basename(ruta.rstrip("\\/")) or ruta


class PanelTandasEnVivo(tk.Toplevel):
    """Panel pensado para quedar abierto durante todo un bloque en vivo.
    Izquierda: panel de navegación como el del Explorador (acceso rápido,
    este equipo y red). Centro: tandas de la carpeta elegida. Derecha: la
    cola, que se arma arrastrando tandas de las carpetas que haga falta;
    'Tirar' emite la cola en orden y vuelve sola al vivo."""

    FONDO, TARJETA, CAMPO = "#171c27", "#11141a", "#0e1218"
    ACENTO, TENUE = "#9b59b6", "#8e99ad"
    ACENTO_ACTIVO, ACENTO_APAGADO, ACENTO_COLA = "#8e44ad", "#4a3a55", "#6c3f85"
    # Otros paneles (música de relleno) reemplazan textos, archivos y carpetas.
    TEXTOS = {}
    EXTENSIONES = EXTENSIONES_TANDA_VALIDAS
    ACEPTA_SIN_DURACION = False

    def t(self, clave):
        return tr(self.TEXTOS.get(clave, clave))

    def tf(self, clave, **kwargs):
        return trf(self.TEXTOS.get(clave, clave), **kwargs)

    def _cargar_carpetas(self):
        return cargar_carpetas_tandas_manuales()

    def _guardar_carpetas(self, carpetas):
        guardar_carpetas_tandas_manuales(carpetas)

    def _escanear(self, carpetas, ffprobe):
        return escanear_tandas_manuales(carpetas, ffprobe)

    def _fmt(self, segundos):
        return formatear_mmss(segundos or 0)

    def _construir_pie(self, pie):
        self._boton(pie, self.t("manual_break_report"), lambda: abrir_ventana_reporte_tandas(self.app.root),
                    pady=12).pack(side="left")

    def _construir_acciones_disponibles(self, acciones):
        self._boton(acciones, self.t("manual_break_refresh"), self.refrescar_catalogo).pack(side="left")
        self._boton(acciones, self.t("manual_break_to_queue"), self.agregar_seleccion_a_cola,
                    bg=self.ACENTO_COLA).pack(side="right")

    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title(self.t("manual_break_title"))
        ajustar_a_pantalla(self, 1240, 700, 1040, 520)
        self.configure(bg=self.FONDO)
        self.transient(app.root)

        self.carpetas = self._cargar_carpetas()
        self.carpetas_visibles = list(self.carpetas)
        self.catalogo = []
        self.cola = []
        self._nodos = {}
        self._resultados = queue.Queue()
        self._escaneo_id = 0
        self._arrastre = None
        self._fantasma = None

        self._construir_ui()
        self._poblar_raices()
        self.refrescar_catalogo()
        self._refrescar_cola()
        self._actualizar_contador()
        self._revisar_resultados()

    # --- Construcción ---

    def _boton(self, padre, texto, comando, bg="#2b3445", **extra):
        opciones = {"bg": bg, "fg": "white", "bd": 0, "padx": 12, "pady": 6, "cursor": "hand2",
                    "activebackground": "#3d4a61", "activeforeground": "white",
                    "font": ("Segoe UI", 9, "bold")}
        opciones.update(extra)
        return tk.Button(padre, text=texto, command=comando, **opciones)

    def _tarjeta(self, padre, titulo):
        """Recuadro con título en mayúsculas; devuelve (marco, fila_del_título)."""
        marco = tk.Frame(padre, bg=self.TARJETA, highlightthickness=1,
                         highlightbackground="#252d3d", highlightcolor="#252d3d")
        cabecera = tk.Frame(marco, bg=self.TARJETA)
        cabecera.pack(fill="x", padx=12, pady=(10, 6))
        tk.Label(cabecera, text=titulo.upper(), bg=self.TARJETA, fg="#c8d3e0",
                font=("Segoe UI", 9, "bold")).pack(side="left")
        return marco, cabecera

    def _tabla(self, padre, columnas):
        marco = tk.Frame(padre, bg=self.CAMPO)
        tabla = ttk.Treeview(marco, columns=[c[0] for c in columnas], show="headings",
                             selectmode="extended", style="Tandas.Treeview")
        for clave, titulo, ancho, ancla in columnas:
            tabla.heading(clave, text=titulo, anchor=ancla)
            tabla.column(clave, width=ancho, minwidth=40, anchor=ancla, stretch=(clave == "nombre"))
        barra = ttk.Scrollbar(marco, orient="vertical", command=tabla.yview, style="Tandas.Vertical.TScrollbar")
        tabla.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        tabla.pack(side="left", fill="both", expand=True)
        tabla.tag_configure("par", background="#121824")
        tabla.tag_configure("info", foreground=self.TENUE)
        tabla.bind("<ButtonPress-1>", lambda e, t=tabla: self._arrastre_presionar(e, t))
        tabla.bind("<B1-Motion>", lambda e, t=tabla: self._arrastre_mover(e, t))
        tabla.bind("<ButtonRelease-1>", lambda e, t=tabla: self._arrastre_soltar(e, t))
        return marco, tabla

    def _construir_ui(self):
        estilo = ttk.Style(self)
        estilo.configure("Nav.Treeview", background=self.CAMPO, fieldbackground=self.CAMPO,
                         foreground="white", rowheight=26, font=("Segoe UI", 10), borderwidth=0)
        estilo.configure("Tandas.Treeview", background=self.CAMPO, fieldbackground=self.CAMPO,
                         foreground="#e8edf5", rowheight=30, font=("Segoe UI", 10), borderwidth=0)
        estilo.configure("Tandas.Treeview.Heading", background="#1d2433", foreground=self.TENUE,
                         font=("Segoe UI", 9, "bold"), relief="flat")
        for nombre in ("Nav.Treeview", "Tandas.Treeview"):
            estilo.map(nombre, background=[("selected", self.ACENTO)], foreground=[("selected", "white")])
            estilo.layout(nombre, [("Treeview.treearea", {"sticky": "nswe"})])  # sin el borde claro del tema
        estilo.configure("Tandas.Vertical.TScrollbar", background="#2b3445", troughcolor=self.CAMPO,
                         bordercolor=self.CAMPO, lightcolor="#2b3445", darkcolor="#2b3445",
                         arrowcolor=self.TENUE, relief="flat")
        estilo.map("Tandas.Vertical.TScrollbar", background=[("active", "#3d4a61")])

        # --- Barra de estado: qué está al aire y cuánto falta ---
        f_contador = tk.Frame(self, bg=self.TARJETA, highlightthickness=1, highlightbackground="#252d3d")
        f_contador.pack(fill="x", padx=14, pady=(14, 10))
        self.lbl_estado = tk.Label(f_contador, text=self.t("manual_break_status_live"),
                                   font=("Segoe UI", 13, "bold"), fg="#2ecc71", bg=self.TARJETA)
        self.lbl_estado.pack(side="left", padx=16, pady=10)
        self.lbl_contador = tk.Label(f_contador, text="--:--", font=("Segoe UI", 26, "bold"),
                                     fg="white", bg=self.TARJETA)
        self.lbl_contador.pack(side="right", padx=16)

        # --- Pie: acciones generales y el botón de tirar ---
        pie = tk.Frame(self, bg=self.FONDO)
        pie.pack(side="bottom", fill="x", padx=14, pady=(10, 14))
        self.btn_tirar = tk.Button(pie, bg=self.ACENTO, fg="white", bd=0, pady=12, cursor="hand2",
                                   font=("Segoe UI", 12, "bold"), activebackground=self.ACENTO_ACTIVO,
                                   activeforeground="white", disabledforeground="#d9c6e3",
                                   command=self.tirar_cola)
        self.btn_tirar.pack(side="right", fill="x", expand=True, padx=(10, 0))
        self._construir_pie(pie)

        cuerpo = tk.Frame(self, bg=self.FONDO)
        cuerpo.pack(fill="both", expand=True, padx=14)
        cuerpo.columnconfigure(0, weight=0, minsize=290)
        cuerpo.columnconfigure(1, weight=1, uniform="tandas")
        cuerpo.columnconfigure(2, weight=1, uniform="tandas")
        cuerpo.rowconfigure(0, weight=1)

        # --- Columna 1: panel de navegación ---
        f_nav, _ = self._tarjeta(cuerpo, tr("nav_title"))
        f_nav.grid(row=0, column=0, sticky="nsew")
        f_ruta = tk.Frame(f_nav, bg=self.TARJETA)
        f_ruta.pack(fill="x", padx=12, pady=(0, 6))
        self.entry_ruta = tk.Entry(f_ruta, bg=self.CAMPO, fg="white", insertbackground="white", bd=0)
        self.entry_ruta.pack(side="left", fill="x", expand=True, ipady=5)
        self.entry_ruta.bind("<Return>", lambda _e: self.ir_a_ruta())
        self._boton(f_ruta, tr("nav_go"), self.ir_a_ruta, pady=3).pack(side="left", padx=(6, 0))

        botones_carpeta = tk.Frame(f_nav, bg=self.TARJETA)
        botones_carpeta.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        self._boton(botones_carpeta, self.t("manual_break_add_folder"), self.agregar_carpeta
                    ).pack(side="left", fill="x", expand=True)
        self._boton(botones_carpeta, self.t("manual_break_remove_folder"), self.quitar_carpeta
                    ).pack(side="left", fill="x", expand=True, padx=(6, 0))

        f_arbol = tk.Frame(f_nav, bg=self.CAMPO)
        f_arbol.pack(fill="both", expand=True, padx=12)
        self.arbol = ttk.Treeview(f_arbol, show="tree", selectmode="browse", style="Nav.Treeview")
        barra = ttk.Scrollbar(f_arbol, orient="vertical", command=self.arbol.yview, style="Tandas.Vertical.TScrollbar")
        self.arbol.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        self.arbol.pack(side="left", fill="both", expand=True)
        self.arbol.bind("<<TreeviewOpen>>", self._al_abrir_nodo)
        self.arbol.bind("<<TreeviewSelect>>", self._al_seleccionar_nodo)

        # --- Columna 2: tandas de la carpeta elegida ---
        f_disp, cab_disp = self._tarjeta(cuerpo, self.t("manual_break_available"))
        f_disp.grid(row=0, column=1, sticky="nsew", padx=10)
        self.lbl_carpeta = tk.Label(cab_disp, text="", bg=self.TARJETA, fg=self.TENUE,
                                    font=("Segoe UI", 9), anchor="e")
        self.lbl_carpeta.pack(side="right")
        acciones_disp = tk.Frame(f_disp, bg=self.TARJETA)
        acciones_disp.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        self._construir_acciones_disponibles(acciones_disp)
        tk.Label(f_disp, text=self.t("manual_break_multi_hint"), bg=self.TARJETA, fg=self.TENUE,
                justify="left", anchor="w", font=("Segoe UI", 8)).pack(side="bottom", fill="x", padx=12, pady=(6, 0))
        marco, self.tabla_disponibles = self._tabla(f_disp, (
            ("nombre", tr("col_name"), 220, "w"), ("duracion", tr("duration_col"), 80, "center")))
        marco.pack(fill="both", expand=True, padx=12)
        self.tabla_disponibles.bind("<Double-1>", lambda _e: self.agregar_seleccion_a_cola())
        self.tabla_disponibles.bind("<Return>", lambda _e: self.agregar_seleccion_a_cola())

        # --- Columna 3: cola para tirar ---
        self.f_cola, cab_cola = self._tarjeta(cuerpo, self.t("manual_break_queue"))
        self.f_cola.grid(row=0, column=2, sticky="nsew")
        self.lbl_total = tk.Label(cab_cola, text="", bg=self.TARJETA, fg="#e67e22",
                                  font=("Segoe UI", 10, "bold"))
        self.lbl_total.pack(side="right")
        acciones_cola = tk.Frame(self.f_cola, bg=self.TARJETA)
        acciones_cola.pack(side="bottom", fill="x", padx=12, pady=(6, 12))
        self._boton(acciones_cola, "▲", lambda: self.mover_en_cola(-1), padx=10).pack(side="left")
        self._boton(acciones_cola, "▼", lambda: self.mover_en_cola(1), padx=10).pack(side="left", padx=(6, 0))
        self._boton(acciones_cola, self.t("manual_break_add_file"), self.agregar_archivo_suelto
                    ).pack(side="left", padx=(6, 0))
        self._boton(acciones_cola, self.t("manual_break_clear"), self.vaciar_cola, bg="#5d3a3a").pack(side="right")
        self._boton(acciones_cola, self.t("manual_break_remove"), self.quitar_de_cola).pack(side="right", padx=(0, 6))
        pista = self.t("manual_break_queue_hint") if DND_AVAILABLE else self.t("manual_break_queue_hint_no_dnd")
        tk.Label(self.f_cola, text=pista, bg=self.TARJETA, fg=self.TENUE, justify="left", anchor="w",
                font=("Segoe UI", 8), wraplength=380).pack(side="bottom", fill="x", padx=12, pady=(6, 0))
        marco, self.tabla_cola = self._tabla(self.f_cola, (
            ("orden", "#", 44, "center"), ("nombre", tr("col_name"), 200, "w"),
            ("duracion", tr("duration_col"), 80, "center")))
        marco.pack(fill="both", expand=True, padx=12)
        self.tabla_cola.bind("<Delete>", lambda _e: self.quitar_de_cola())
        self.tabla_cola.bind("<Double-1>", lambda _e: self.quitar_de_cola())
        if DND_AVAILABLE:
            self.tabla_cola.drop_target_register(DND_FILES)
            self.tabla_cola.dnd_bind("<<Drop>>", self._al_soltar_archivos)

    # --- Panel de navegación ---

    def _insertar_nodo(self, padre, texto, tipo, path="", expandible=True, abierto=False):
        iid = self.arbol.insert(padre, "end", text=texto, open=abierto)
        self._nodos[iid] = {"tipo": tipo, "path": path, "cargado": not expandible}
        if expandible:
            # Hijo de relleno: hace aparecer la flecha; se reemplaza al abrir.
            self.arbol.insert(iid, "end", text=tr("nav_loading"))
        return iid

    def _poblar_raices(self):
        self.nodo_rapido = self._insertar_nodo("", "★ " + tr("nav_quick"), "rapido",
                                               expandible=False, abierto=True)
        for carpeta in self.carpetas:
            self._insertar_nodo(self.nodo_rapido, "📁 " + carpeta, "carpeta", carpeta)

        self.nodo_equipo = self._insertar_nodo("", "💻 " + tr("nav_this_pc"), "equipo",
                                               expandible=False, abierto=True)
        for clave, nombre in (("nav_desktop", "Desktop"), ("nav_documents", "Documents"),
                              ("nav_downloads", "Downloads"), ("nav_videos", "Videos")):
            ruta = Path.home() / nombre
            if ruta.is_dir():
                self._insertar_nodo(self.nodo_equipo, "📁 " + tr(clave), "carpeta", str(ruta))
        for unidad in listar_unidades():
            self._insertar_nodo(self.nodo_equipo, "💽 " + unidad, "carpeta", unidad)

        self.nodo_red = self._insertar_nodo("", "🌐 " + tr("nav_network"), "red")
        self.arbol.selection_set(self.nodo_rapido)

    def _al_abrir_nodo(self, _event=None):
        iid = self.arbol.focus()
        nodo = self._nodos.get(iid)
        if not nodo or nodo["cargado"]:
            return
        nodo["cargado"] = True
        tipo, path, conocidos = nodo["tipo"], nodo["path"], list(self.carpetas)

        def trabajo():
            if tipo == "red":
                hijos = [("servidor", s) for s in listar_servidores_red(conocidos)]
            elif tipo == "servidor":
                hijos = [("carpeta", r) for r in listar_recursos_servidor(path)]
            else:
                hijos = [("carpeta", p) for p in listar_subcarpetas(path)]
            self._resultados.put(("hijos", iid, hijos))

        threading.Thread(target=trabajo, daemon=True).start()

    def _colocar_hijos(self, iid, hijos):
        if not self.arbol.exists(iid):
            return
        for viejo in self.arbol.get_children(iid):
            self._nodos.pop(viejo, None)
            self.arbol.delete(viejo)
        if not hijos and self._nodos[iid]["tipo"] in ("red", "servidor"):
            # Fila informativa (no navegable); al cerrar y abrir vuelve a buscar.
            self.arbol.insert(iid, "end", text=tr("nav_network_empty"))
            self._nodos[iid]["cargado"] = False
        for tipo, path in hijos:
            if tipo == "servidor":
                self._insertar_nodo(iid, "🖥 " + path.lstrip("\\"), "servidor", path)
            else:
                self._insertar_nodo(iid, "📁 " + nombre_visible_carpeta(path), "carpeta", path)

    def _al_seleccionar_nodo(self, _event=None):
        seleccion = self.arbol.selection()
        nodo = self._nodos.get(seleccion[0]) if seleccion else None
        if not nodo:
            return
        if nodo["tipo"] == "rapido":
            self._mostrar_carpetas(list(self.carpetas), "")
        elif nodo["tipo"] == "carpeta":
            self._mostrar_carpetas([nodo["path"]], nodo["path"])

    def ir_a_ruta(self):
        ruta = self.entry_ruta.get().strip().strip('"')
        if ruta:
            self._mostrar_carpetas([ruta], ruta)

    def _mostrar_carpetas(self, carpetas, texto_ruta):
        self.carpetas_visibles = carpetas
        self.entry_ruta.delete(0, "end")
        self.entry_ruta.insert(0, texto_ruta)
        self.refrescar_catalogo()

    def agregar_carpeta(self):
        """Suma al acceso rápido la carpeta que se está viendo; si no hay
        ninguna (o ya estaba), abre el selector de carpetas de Windows."""
        value = self.carpetas_visibles[0] if len(self.carpetas_visibles) == 1 else ""
        if not value or value in self.carpetas:
            value = filedialog.askdirectory(parent=self, title=self.t("manual_break_pick_folder"))
        if value and value not in self.carpetas:
            self.carpetas.append(value)
            self._insertar_nodo(self.nodo_rapido, "📁 " + value, "carpeta", value)
            self._guardar_carpetas(self.carpetas)

    def quitar_carpeta(self):
        seleccion = self.arbol.selection()
        if not seleccion or self.arbol.parent(seleccion[0]) != self.nodo_rapido:
            return
        nodo = self._nodos.pop(seleccion[0], None)
        self.arbol.delete(seleccion[0])
        if nodo and nodo["path"] in self.carpetas:
            self.carpetas.remove(nodo["path"])
            self._guardar_carpetas(self.carpetas)
        self.arbol.selection_set(self.nodo_rapido)

    # --- Tandas disponibles ---

    def refrescar_catalogo(self):
        """Escanea en segundo plano las carpetas que se están viendo: una
        carpeta de red lenta no congela el panel ni el contador."""
        self._escaneo_id += 1
        token, carpetas, ffprobe = self._escaneo_id, list(self.carpetas_visibles), find_ffprobe()
        self.catalogo = []
        self.lbl_carpeta.config(text=nombre_visible_carpeta(carpetas[0]) if len(carpetas) == 1
                                else tr("nav_quick"))
        self._llenar_tabla(self.tabla_disponibles, [], self.t("manual_break_scanning"))

        def trabajo():
            encontrado = self._escanear(carpetas, ffprobe) if carpetas else []
            self._resultados.put(("catalogo", token, encontrado))

        threading.Thread(target=trabajo, daemon=True).start()

    def _revisar_resultados(self):
        if not self.winfo_exists():
            return
        try:
            while True:
                tipo, clave, datos = self._resultados.get_nowait()
                if tipo == "hijos":
                    self._colocar_hijos(clave, datos)
                elif tipo == "catalogo" and clave == self._escaneo_id:
                    self.catalogo = datos
                    self._llenar_tabla(self.tabla_disponibles,
                                       [(t["nombre"], self._fmt(t["duracion"])) for t in datos],
                                       self.t("manual_break_empty"))
        except queue.Empty:
            pass
        self.after(150, self._revisar_resultados)

    def _llenar_tabla(self, tabla, filas, texto_vacio, seleccionar=()):
        """Las filas reales llevan su índice como id; la fila informativa
        (lista vacía o buscando) lleva id 'info' y no se puede arrastrar."""
        tabla.delete(*tabla.get_children())
        if not filas:
            valores = [""] * len(tabla["columns"])
            valores[list(tabla["columns"]).index("nombre")] = texto_vacio
            tabla.insert("", "end", iid="info", values=valores, tags=("info",))
            return
        for i, valores in enumerate(filas):
            tabla.insert("", "end", iid=str(i), values=valores, tags=(("par",) if i % 2 else ()))
        elegidas = [str(i) for i in seleccionar if 0 <= i < len(filas)]
        if elegidas:
            tabla.selection_set(elegidas)
            tabla.see(elegidas[0])

    @staticmethod
    def _indices(tabla):
        return sorted(int(f) for f in tabla.selection() if f.isdigit())

    # --- Cola para tirar ---

    def _refrescar_cola(self, seleccionar=()):
        self._llenar_tabla(self.tabla_cola,
                           [(i + 1, t["nombre"], self._fmt(t["duracion"])) for i, t in enumerate(self.cola)],
                           self.t("manual_break_queue_empty"), seleccionar)
        total = self._fmt(sum(int(t["duracion"] or 0) for t in self.cola))
        self.lbl_total.config(text=self.tf("manual_break_queue_total", n=len(self.cola), total=total)
                              if self.cola else "")
        texto = self.t("manual_break_throw")
        if self.cola:
            texto += f"   ·   {self.tf('manual_break_queue_total', n=len(self.cola), total=total)}"
        self.btn_tirar.config(text=texto, state="normal" if self.cola else "disabled",
                              bg=self.ACENTO if self.cola else self.ACENTO_APAGADO)

    def _insertar_en_cola(self, tandas, posicion=None):
        tandas = list(tandas)
        if not tandas:
            return
        posicion = len(self.cola) if posicion is None else max(0, min(posicion, len(self.cola)))
        self.cola[posicion:posicion] = tandas
        self._refrescar_cola(range(posicion, posicion + len(tandas)))

    def agregar_seleccion_a_cola(self):
        self._insertar_en_cola([self.catalogo[i] for i in self._indices(self.tabla_disponibles)
                                if i < len(self.catalogo)])

    def quitar_de_cola(self):
        indices = set(self._indices(self.tabla_cola))
        if indices:
            self.cola = [t for i, t in enumerate(self.cola) if i not in indices]
            self._refrescar_cola([min(min(indices), len(self.cola) - 1)])

    def vaciar_cola(self):
        self.cola = []
        self._refrescar_cola()

    def _reubicar_en_cola(self, indices, posicion):
        """Mueve las filas 'indices' para que queden a partir de 'posicion'
        (posición medida sobre la cola antes de mover)."""
        movidas = [self.cola[i] for i in indices]
        posicion -= sum(1 for i in indices if i < posicion)
        resto = [t for i, t in enumerate(self.cola) if i not in set(indices)]
        posicion = max(0, min(posicion, len(resto)))
        self.cola = resto[:posicion] + movidas + resto[posicion:]
        self._refrescar_cola(range(posicion, posicion + len(movidas)))

    def mover_en_cola(self, paso):
        indices = self._indices(self.tabla_cola)
        if not indices:
            return
        if paso < 0 and indices[0] > 0:
            self._reubicar_en_cola(indices, indices[0] - 1)
        elif paso > 0 and indices[-1] < len(self.cola) - 1:
            self._reubicar_en_cola(indices, indices[-1] + 2)

    def agregar_archivo_suelto(self):
        valores = filedialog.askopenfilenames(parent=self, title=self.t("manual_break_pick_file"))
        if valores:
            self._agregar_archivos(list(valores))

    def _al_soltar_archivos(self, event):
        self._agregar_archivos(list(self.app.root.tk.splitlist(event.data)))

    def _agregar_archivos(self, rutas):
        """Archivos sueltos (elegidos o soltados desde el Explorador): van
        directo a la cola."""
        ffprobe = find_ffprobe()
        nuevas = []
        for ruta in rutas:
            p = Path(ruta)
            if p.suffix.lower() not in self.EXTENSIONES:
                continue
            duracion = _duracion_con_ffprobe_tanda(p, ffprobe) if ffprobe else None
            if duracion or self.ACEPTA_SIN_DURACION:
                nuevas.append({"path": str(p), "nombre": p.name, "duracion": duracion,
                               "carpeta": str(p.parent)})
        self._insertar_en_cola(nuevas)

    def tirar_cola(self):
        if self.cola and self.app.tirar_tandas_manuales(self.cola):
            self.vaciar_cola()

    # --- Arrastrar y soltar entre las dos tablas ---

    def _arrastre_presionar(self, event, tabla):
        self._arrastre = None
        fila = tabla.identify_row(event.y)
        if tabla.identify_region(event.x, event.y) != "cell" or not fila.isdigit():
            return None
        self._arrastre = {"x": event.x_root, "y": event.y_root, "fila": fila,
                          "activo": False, "conservar": False}
        if fila in tabla.selection() and not event.state & 0x0005:  # sin Shift ni Ctrl
            # Clic sobre una fila ya elegida: no se pierde la selección
            # múltiple, así se pueden arrastrar varias juntas.
            self._arrastre["conservar"] = True
            tabla.focus_set()
            tabla.focus(fila)
            return "break"
        return None

    def _sobre_cola(self, event):
        return self.winfo_containing(event.x_root, event.y_root) is self.tabla_cola

    def _arrastre_mover(self, event, tabla):
        datos = self._arrastre
        if not datos:
            return None
        if not datos["activo"]:
            if abs(event.x_root - datos["x"]) + abs(event.y_root - datos["y"]) < 8:
                return "break"
            datos["activo"] = True
            indices = self._indices(tabla)
            origen = self.catalogo if tabla is self.tabla_disponibles else self.cola
            texto = origen[indices[0]]["nombre"] if len(indices) == 1 \
                else self.tf("manual_break_dragging", n=len(indices))
            self._fantasma = tk.Toplevel(self)
            self._fantasma.overrideredirect(True)
            self._fantasma.attributes("-topmost", True)
            try:
                self._fantasma.attributes("-alpha", 0.9)
            except tk.TclError:
                pass
            tk.Label(self._fantasma, text=f"  ▶  {texto}  ", bg=self.ACENTO, fg="white",
                    font=("Segoe UI", 10, "bold"), pady=5).pack()
        self._fantasma.geometry(f"+{event.x_root + 14}+{event.y_root + 12}")
        self.f_cola.config(highlightbackground=self.ACENTO if self._sobre_cola(event) else "#252d3d")
        return "break"

    def _posicion_en_cola(self, event):
        fila = self.tabla_cola.identify_row(event.y_root - self.tabla_cola.winfo_rooty())
        return int(fila) if fila.isdigit() else len(self.cola)

    def _arrastre_soltar(self, event, tabla):
        datos, self._arrastre = self._arrastre, None
        if not datos:
            return
        if not datos["activo"]:
            if datos["conservar"]:
                tabla.selection_set(datos["fila"])
            return
        if self._fantasma is not None:
            self._fantasma.destroy()
            self._fantasma = None
        self.f_cola.config(highlightbackground="#252d3d")
        indices = self._indices(tabla)
        destino = self.winfo_containing(event.x_root, event.y_root)
        if tabla is self.tabla_disponibles:
            if destino is self.tabla_cola:
                self._insertar_en_cola([self.catalogo[i] for i in indices if i < len(self.catalogo)],
                                       self._posicion_en_cola(event))
        elif destino is self.tabla_cola:
            self._reubicar_en_cola(indices, self._posicion_en_cola(event))
        elif destino is self.tabla_disponibles:
            self.quitar_de_cola()

    # --- Contador ---

    def _actualizar_contador(self):
        if not self.winfo_exists():
            return
        cola = list(getattr(self.app, "_tandas_manuales_al_aire", None) or [])
        # Tanda suelta (salió sin ítem al aire): el hilo propio lleva la posición.
        posicion = getattr(self.app, "_tanda_suelta_idx", None)
        inicio = getattr(self.app, "_tanda_suelta_inicio", None)
        if posicion is None or posicion >= len(cola):
            posicion = next((i for i, tanda in enumerate(cola)
                             if tanda_sigue_al_aire(self.app.items_playlist, self.app.current_loop_idx,
                                                    self.app.motor_encendido, tanda)), None)
            inicio = getattr(self.app, "current_item_started_monotonic", None)
        if posicion is not None:
            activa = cola[posicion]
            transcurrido = 0
            if inicio is not None:
                transcurrido = time.monotonic() - inicio
            # Falta de la que está sonando + todas las que quedan detrás.
            restante = calcular_restante_tanda(activa["duracion"], transcurrido) \
                + sum(int(t["duracion"]) for t in cola[posicion + 1:])
            nombre = activa["nombre"] + (f"  ({posicion + 1}/{len(cola)})" if len(cola) > 1 else "")
            self.lbl_estado.config(text=self.tf("manual_break_status_on_air", name=nombre), fg="#e67e22")
            self.lbl_contador.config(text=formatear_mmss(restante))
        else:
            self.lbl_estado.config(text=self.t("manual_break_status_live"), fg="#2ecc71")
            self.lbl_contador.config(text="--:--")
        self.after(500, self._actualizar_contador)


class PanelMusicaRelleno(PanelTandasEnVivo):
    """El mismo panel de las tandas manuales, para música de relleno: se arma
    una lista con temas de carpetas locales o de red (o la carpeta entera),
    consecutiva o aleatoria, y se carga en vMix en una lista propia
    (Musica_Relleno). No toca la programación: queda sonando hasta sacarla
    o hasta que Playout pase al próximo ítem."""

    ACENTO, ACENTO_ACTIVO, ACENTO_APAGADO, ACENTO_COLA = "#16a085", "#138d75", "#24453f", "#117a65"
    EXTENSIONES = EXTENSIONES_MUSICA
    ACEPTA_SIN_DURACION = True
    TEXTOS = {
        "manual_break_title": "music_title", "manual_break_available": "music_available",
        "manual_break_queue": "music_queue", "manual_break_queue_total": "music_queue_total",
        "manual_break_queue_empty": "music_queue_empty", "manual_break_queue_hint": "music_queue_hint",
        "manual_break_queue_hint_no_dnd": "music_queue_hint_no_dnd", "manual_break_throw": "music_throw",
        "manual_break_scanning": "music_scanning", "manual_break_empty": "music_empty",
        "manual_break_pick_folder": "music_pick_folder", "manual_break_pick_file": "music_pick_file",
        "manual_break_multi_hint": "music_multi_hint", "manual_break_dragging": "music_dragging",
        "manual_break_status_live": "music_status_idle", "manual_break_to_queue": "music_to_list",
    }

    def __init__(self, app):
        self.config_musica = cargar_config_musica()
        self._subcarpetas = self.config_musica["subcarpetas"]
        self._duraciones = queue.Queue()
        self._catalogo_medido = None
        super().__init__(app)

    # --- Lo propio de la música ---

    def _cargar_carpetas(self):
        return list(self.config_musica["carpetas"])

    def _guardar_carpetas(self, carpetas):
        self.config_musica["carpetas"] = list(carpetas)
        guardar_config_musica(self.config_musica)

    def _escanear(self, carpetas, _ffprobe):
        return escanear_musica(carpetas, self._subcarpetas)

    def _fmt(self, segundos):
        return formatear_hmmss(segundos) if segundos else "—"

    def _guardar_opciones(self):
        self.config_musica.update(aleatorio=self.var_orden.get() == "aleatorio", repetir=bool(self.var_repetir.get()),
                                  al_aire=bool(self.var_al_aire.get()), subcarpetas=self._subcarpetas,
                                  graficos=bool(self.var_graficos.get()))
        if hasattr(self, "vars_listas"):
            self.config_musica["listas"] = self.listas_elegidas()
        guardar_config_musica(self.config_musica)

    def _check(self, padre, texto, variable, comando):
        return tk.Checkbutton(padre, text=texto, variable=variable, command=comando, bg=self.FONDO, fg="white",
                              selectcolor=self.CAMPO, activebackground=self.FONDO, activeforeground="white",
                              font=("Segoe UI", 9, "bold"), cursor="hand2")

    def _construir_pie(self, pie):
        self.var_orden = tk.StringVar(self, "aleatorio" if self.config_musica["aleatorio"] else "consecutivo")
        self.var_repetir = tk.BooleanVar(self, self.config_musica["repetir"])
        self.var_al_aire = tk.BooleanVar(self, self.config_musica["al_aire"])
        self.var_graficos = tk.BooleanVar(self, self.config_musica["graficos"])
        self._boton(pie, self.t("music_stop"), self.sacar_musica, bg="#5d3a3a", pady=12).pack(side="left")
        self._boton(pie, self.t("music_bg_button"), self.abrir_fondo, pady=12).pack(side="left", padx=(8, 0))
        opciones = tk.Frame(pie, bg=self.FONDO)
        opciones.pack(side="left", padx=(14, 0))
        tk.Label(opciones, text=self.t("music_order"), bg=self.FONDO, fg=self.TENUE,
                 font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        for valor in ("consecutivo", "aleatorio"):
            tk.Radiobutton(opciones, text=self.t("music_" + valor), value=valor, variable=self.var_orden,
                           command=self._guardar_opciones, bg=self.FONDO, fg="white", selectcolor=self.CAMPO,
                           activebackground=self.FONDO, activeforeground="white", font=("Segoe UI", 9, "bold"),
                           cursor="hand2").pack(side="left")
        self._check(opciones, self.t("music_loop"), self.var_repetir, self._guardar_opciones).pack(side="left", padx=(10, 0))
        self._check(opciones, self.t("music_on_air"), self.var_al_aire, self._guardar_opciones).pack(side="left", padx=(10, 0))
        self._check(opciones, self.t("music_keep_graphics"), self.var_graficos, self._guardar_opciones).pack(side="left", padx=(10, 0))
        # Por qué listas sale el relleno: una, varias o las 4 a la vez. Va arriba del pie.
        fila = tk.Frame(self, bg=self.TARJETA, highlightthickness=1, highlightbackground="#252d3d")
        fila.pack(side="bottom", fill="x", padx=14, pady=(10, 0))
        tk.Label(fila, text=self.t("music_lists"), bg=self.TARJETA, fg=self.TENUE,
                 font=("Segoe UI", 10, "bold")).pack(side="left", padx=(12, 8), pady=8)
        elegidas = set(self.config_musica.get("listas") or [])
        self.vars_listas = {}
        for numero in (1, 2, 3, 4):
            self.vars_listas[numero] = var = tk.BooleanVar(self, numero in elegidas)
            color = multilista.COLORES.get(numero, "white")
            tk.Checkbutton(fila, text=self._nombre_lista(numero), variable=var, command=self._guardar_opciones,
                           bg=self.TARJETA, fg=color, selectcolor=self.CAMPO, activebackground=self.TARJETA,
                           activeforeground=color, font=("Segoe UI", 10, "bold"),
                           cursor="hand2").pack(side="left", padx=(0, 14))
        tk.Label(fila, text=self.t("music_lists_hint"), bg=self.TARJETA, fg=self.TENUE,
                 font=("Segoe UI", 8)).pack(side="left")

    def _nombre_lista(self, numero):
        gestor = getattr(self.app, "multilista", None)
        try:
            return gestor.nombre_lista(numero) if gestor else multilista.t("list", n=numero)
        except Exception:
            return multilista.t("list", n=numero)

    def listas_elegidas(self):
        return [n for n, var in sorted(getattr(self, "vars_listas", {}).items()) if var.get()]

    def _construir_acciones_disponibles(self, acciones):
        self.var_subcarpetas = tk.BooleanVar(self, self._subcarpetas)
        self._boton(acciones, self.t("manual_break_refresh"), self.refrescar_catalogo).pack(side="left")
        # Renglón propio, encima de los botones: al lado no entra con la columna angosta.
        tk.Checkbutton(acciones.master, text=self.t("music_subfolders"), variable=self.var_subcarpetas,
                       command=self._al_cambiar_subcarpetas, bg=self.TARJETA, fg="white", selectcolor=self.CAMPO,
                       activebackground=self.TARJETA, activeforeground="white", font=("Segoe UI", 9),
                       cursor="hand2").pack(side="bottom", anchor="w", padx=12, pady=(4, 0))
        self._boton(acciones, self.t("music_to_list"), self.agregar_seleccion_a_cola,
                    bg=self.ACENTO_COLA).pack(side="right")
        self._boton(acciones, self.t("music_whole_folder"), self.agregar_carpeta_entera,
                    bg=self.ACENTO_COLA).pack(side="right", padx=(0, 6))

    def _al_cambiar_subcarpetas(self):
        self._subcarpetas = bool(self.var_subcarpetas.get())
        self._guardar_opciones()
        self.refrescar_catalogo()

    def agregar_carpeta_entera(self):
        """Todo lo que muestra la carpeta elegida, en orden, al final de la lista."""
        self._insertar_en_cola(list(self.catalogo))

    def tirar_cola(self):
        self._guardar_opciones()
        if not self.cola:
            return
        listas = self.listas_elegidas()
        if not listas:
            messagebox.showwarning(self.t("music_title"), self.t("music_no_list"), parent=self)
            return
        self.app.tirar_musica_relleno(self.cola, aleatorio=self.var_orden.get() == "aleatorio",
                                      repetir=bool(self.var_repetir.get()), al_aire=bool(self.var_al_aire.get()),
                                      graficos=bool(self.var_graficos.get()), listas=listas)

    def sacar_musica(self):
        self.app.sacar_musica_relleno(listas=self.listas_elegidas())

    def abrir_fondo(self):
        """Fondo que se ve debajo del logo y los títulos mientras suena un MP3."""
        config = musica_fondo.cargar_config()
        win = tk.Toplevel(self)
        win.title(self.t("music_bg_title"))
        win.configure(bg=self.FONDO)
        win.transient(self)
        win.resizable(False, False)
        cuerpo = tk.Frame(win, bg=self.FONDO)
        cuerpo.pack(fill="both", expand=True, padx=18, pady=14)
        tk.Label(cuerpo, text=self.t("music_bg_title"), bg=self.FONDO, fg="white",
                 font=("Segoe UI", 12, "bold")).pack(anchor="w")
        tk.Label(cuerpo, text=self.t("music_bg_hint"), bg=self.FONDO, fg=self.TENUE, font=("Segoe UI", 9),
                 wraplength=440, justify="left").pack(anchor="w", pady=(2, 10))
        variables = {clave: tk.BooleanVar(win, config[clave]) for clave in ("activo", "tapa", "texto")}
        for clave, texto in (("activo", "music_bg_active"), ("tapa", "music_bg_cover"), ("texto", "music_bg_text")):
            self._check(cuerpo, self.t(texto), variables[clave], lambda: None).pack(anchor="w", pady=1)
        tk.Label(cuerpo, text=self.t("music_bg_file"), bg=self.FONDO, fg=self.TENUE,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(12, 2))
        fila = tk.Frame(cuerpo, bg=self.FONDO)
        fila.pack(fill="x")
        estado = {"fondo": config["fondo"], "origen": None}
        etiqueta = tk.Label(fila, bg=self.CAMPO, fg="white", font=("Segoe UI", 9), anchor="w", width=34, padx=8, pady=5)
        etiqueta.pack(side="left", fill="x", expand=True)

        def mostrar():
            if estado["origen"]:
                nombre = Path(estado["origen"]).name
            else:
                nombre = (config["fondo_nombre"] or estado["fondo"]) if estado["fondo"] else ""
            etiqueta.config(text=nombre or self.t("music_bg_none"))

        def elegir():
            extensiones = " ".join("*" + e for e in sorted(musica_fondo.IMAGE_EXT | musica_fondo.VIDEO_EXT))
            ruta = filedialog.askopenfilename(parent=win, title=self.t("music_bg_pick_title"),
                                              filetypes=[(self.t("music_bg_file").rstrip(":"), extensiones)])
            if ruta:
                estado["origen"] = ruta
                mostrar()

        def quitar():
            estado["origen"], estado["fondo"] = None, ""
            mostrar()

        self._boton(fila, self.t("music_bg_clear"), quitar).pack(side="right", padx=(6, 0))
        self._boton(fila, self.t("music_bg_pick"), elegir).pack(side="right", padx=(6, 0))
        mostrar()

        def guardar():
            nuevo = {clave: bool(var.get()) for clave, var in variables.items()}
            try:
                if estado["origen"]:
                    nuevo["fondo"] = musica_fondo.elegir_fondo(estado["origen"])
                    nuevo["fondo_nombre"] = Path(estado["origen"]).name
                elif not estado["fondo"]:
                    musica_fondo.quitar_fondo()
                    nuevo["fondo"] = nuevo["fondo_nombre"] = ""
                else:
                    nuevo["fondo"], nuevo["fondo_nombre"] = estado["fondo"], config["fondo_nombre"]
                musica_fondo.guardar_config(nuevo)
            except (OSError, ValueError) as error:
                messagebox.showerror(self.t("music_bg_title"), str(error), parent=win)
                return
            self.app.musica_fondo_cambiado()
            win.destroy()

        tk.Label(cuerpo, text=self.t("music_bg_applies"), bg=self.FONDO, fg=self.TENUE,
                 font=("Segoe UI", 8)).pack(anchor="w", pady=(10, 0))
        tk.Button(win, text=self.t("music_bg_save"), bg="#2ecc71", fg="#11141a", bd=0, cursor="hand2",
                  font=("Segoe UI", 10, "bold"), padx=28, pady=8, command=guardar).pack(pady=(4, 16))

    # --- Duraciones, de fondo: la lista se ve enseguida y el tiempo aparece después ---

    def _medir_duraciones(self, temas, token):
        ffprobe = find_ffprobe()
        if not ffprobe:
            return
        for tema in temas:
            if token != self._escaneo_id or not tema.get("path"):
                return
            if not tema["duracion"]:
                self._duraciones.put((token, tema, _duracion_con_ffprobe_tanda(tema["path"], ffprobe) or 0))
        self._duraciones.put((token, None, 0))

    def _revisar_resultados(self):
        if not self.winfo_exists():
            return
        if self.catalogo is not self._catalogo_medido and self.catalogo:
            self._catalogo_medido = self.catalogo
            threading.Thread(target=self._medir_duraciones, args=(list(self.catalogo), self._escaneo_id),
                             daemon=True).start()
        try:
            while True:
                token, tema, duracion = self._duraciones.get_nowait()
                if token != self._escaneo_id:
                    continue
                if tema is None:   # terminó: se recalcula el total de la lista
                    self._refrescar_cola(self._indices(self.tabla_cola))
                    continue
                tema["duracion"] = duracion   # el mismo dict está en el catálogo y, si se agregó, en la lista
                for tabla, filas in ((self.tabla_disponibles, self.catalogo), (self.tabla_cola, self.cola)):
                    for i, fila in enumerate(filas):
                        if fila is tema and tabla.exists(str(i)):
                            tabla.set(str(i), "duracion", self._fmt(duracion))
        except queue.Empty:
            pass
        super()._revisar_resultados()

    def _actualizar_contador(self):
        if not self.winfo_exists():
            return
        estado = getattr(self.app, "musica_relleno_estado", None)
        gestor = getattr(self.app, "multilista", None)
        otras = [self._nombre_lista(n) for n in multilista.LISTAS_EXTRA
                 if gestor is not None and gestor.canal(n).relleno_activo]
        if otras:
            texto = "🎵 " + " · ".join(otras)
            if estado:
                texto = f"{estado['texto']}   |   {texto}"
            self.lbl_estado.config(text=texto, fg="#e67e22")
            self.lbl_contador.config(text=self._fmt(estado.get("total", 0)) if estado and estado.get("total") else "--:--")
        elif estado:
            self.lbl_estado.config(text=estado["texto"], fg="#e67e22" if estado.get("al_aire") else "#2ecc71")
            self.lbl_contador.config(text=self._fmt(estado.get("total", 0)) if estado.get("total") else "--:--")
        else:
            self.lbl_estado.config(text=self.t("music_status_idle"), fg="#2ecc71")
            self.lbl_contador.config(text="--:--")
        self.after(500, self._actualizar_contador)


class ProfessionalPlayoutApp:
    def __init__(self, root):
        self.root = root
        
        # --- VARIABLES DE CONFIGURACIÓN CACHEADAS ---
        self.cfg_vmix_url = DEFAULT_VMIX_URL
        self._tanda_manual_al_aire = None
        self._tandas_manuales_al_aire = []
        # True solo mientras el loop está en la espera de un ítem que ya salió
        # al aire: ahí la tanda manual se inserta en la lista. Fuera de eso
        # (motor apagado, esperando el horario, fin del día) sale suelta.
        self.item_en_aire_activo = False
        # Relleno manual al aire: pisa todo. El motor congela el ítem (o la espera)
        # hasta que el operador lo saca, y entonces sigue desde donde estaba.
        self.relleno_pisando = False
        # Reemplazo de Director para un archivo que falta o no abre (ver topopro_reemplazo).
        self.reemplazo_actual = None
        self.relleno_graficos = True
        self.overlays_relleno = None
        self.tanda_suelta_activa = False
        self.tanda_suelta_gen = 0
        self._hilo_tanda_suelta = None
        self._cola_tandas_sueltas = []
        self._tanda_suelta_lock = threading.Lock()
        self._tanda_suelta_idx = None
        self._tanda_suelta_inicio = None
        self.extender_vivo_activo = False
        self.resincronizar_al_reloj = False
        self.cfg_combo_inputs_val = ""
        self.cfg_dia_actual = "Lunes"

        # --- CONFIGURACIÓN DE ICONO PROPIO ---
        try:
            myappid = 'topo.playout.pro.v2'
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
            ruta_icono = resource_path("Logo6.png")
            if os.path.exists(ruta_icono):
                img = tk.PhotoImage(file=ruta_icono)
                self.root.iconphoto(True, img)
        except Exception as e:
            print(f"Nota: No se pudo cargar el icono: {e}")

        self.root.title("TopoPro - Playout V10.13.7")
        ajustar_a_pantalla(self.root, 1450, 850, 1000, 560)
        # Abre maximizada para ocupar toda la pantalla; al restaurar vuelve
        # al tamaño centrado de arriba.
        try:
            self.root.state("zoomed")
        except tk.TclError:
            pass
        self.root.configure(bg="#11141a")

        # --- MONITOR DE ACTIVIDAD INTEGRADO ---
        self.ventana_monitor = None
        self.txt_monitor = None
        self.log_monitor_buffer = []
        self.max_lineas_monitor = 1500

        self.motor_encendido = False
        self.esperando_inicio_programado = False
        self.current_item_tipo = None
        self.current_item_id = None
        self.current_loop_idx = 0
        # Día cuya programación está ejecutando realmente el motor.
        # Cambiar el selector visual no debe reemplazar esta programación.
        self.dia_motor_activo = None
        self.debe_saltar = False  
        self.debe_reiniciar = False  
        self.proximo_idx_forzado = None  
        self.items_playlist = []
        self.lbl_ruta_seleccionada_path = ""
        self.logo_coordenadas_seteadas = False
        self.inputs_vmix_asegurados = False
        self.asegurando_inputs_vmix = threading.Lock()
        self.excel_asociado_path = ""

        # --- SINCRONIZACIÓN CON TOPOPRO SCHEDULE ---
        self.schedule_live_path = LIVE_SYNC_FILE
        self.schedule_next_path = NEXT_SYNC_FILE
        self.schedule_last_mtime = None
        self.schedule_next_last_mtime = None
        self.next_activation_date = None
        self.schedule_sync_in_progress = False
        self.schedule_last_update = ""
        self.schedule_process = None
        self.switch_process = None

        # --- TOPOPRO LOCAL BREAK ---
        self.local_break_last_timestamp = ""
        self.remote_command_last_id = ""
        self.local_break_active = False
        self.local_break_return_idx = None

        # Si el logo ya existe como input en vMix, puede elegirse directamente.
        self.logo_input_vmix = ""
        # True cuando se usa un input ya cargado y acomodado en vMix.
        self.logo_es_input_vmix = False
        
        # Variables de control del logo dinámico
        self.ruta_logo_seleccionado = resource_path("Logo2.png")
        # Logo2.png ya no se usa: el archivo del logo sólo se carga en el motor si se
        # eligió uno en LOGO PRO o se tocó su botón de cargar (con OBS se repetía sin fin).
        self.logo_archivo_elegido = False
        self.logo_zoom = LOGO_ZOOM
        self.logo_pan_x = LOGO_PAN_X
        self.logo_pan_y = LOGO_PAN_Y
        self.logo_activo_usuario = False
        self.subtask_generation = 0
        self.overlay_owner = {}  # overlay_num -> token de la subtarea que lo prendió

        # Estado de ejecución del evento actual. Se usa para recuperar
        # subtareas correctamente cuando Schedule actualiza la programación.
        self.current_item_started_monotonic = None
        self.current_item_atraso_base = 0
        self.current_subtasks_runtime = []
        self.current_subtasks_recovered = set()

        # --- RESTAURACIÓN DE OVERLAYS DESPUÉS DE TANDA ---
        self.overlay_post_tanda = {numero: False for numero in range(2, 9)}
        self.overlays_guardados_tanda = {}
        self.restauracion_overlays_pendiente = False
        # Overlays restaurados después de una TANDA que deben mantenerse
        # activos al pasar por PELICULA, VIVO o al usar SALTAR.
        self.overlays_persistentes = {}

        # --- PRECARGA: UN INPUT DE VMIX POR ARCHIVO ---
        # El próximo archivo entra como input propio y queda en pausa en su seek,
        # fuera del aire. El que sale se borra cuando el nuevo ya está al aire.
        self.inputs_playout = self.leer_inputs_playout_guardados()
        self.inputs_retirados = []
        self.inputs_playout_lock = threading.Lock()
        self.input_aire_key = None
        self.input_precargado_key = None
        self.precarga_item = None
        self.precarga_seek_ms = 0
        self.precarga_hilo = None
        self.precarga_token = 0
        self.archivo_precargado_id = None
        self.precarga_realizada = False
        self.precarga_despues_segundos = 10
        # Empalme con zoom (lo pide Titles): el ítem que termina deja el aire N s antes y sigue
        # viéndose en un recuadro mientras lo que sigue ya está al aire.
        self.empalme_info = None        # lo que publica el estado para Titles mientras se acerca el cambio
        self.empalme_pendiente = None   # el cambio que se está haciendo es un empalme
        self.inputs_protegidos = {}     # key -> hasta cuándo no se borra (sigue en su recuadro)

        # Inicio programado y grabación automática
        self.grabacion_iniciada_por_topopro = False
        self.alerta_precarga_mostrada = False
        self.inicio_programado_cumplido = False
        self.atraso_inicial_segundos = 0
        self.sincronizacion_inicial_realizada = False
        self.ultimo_indice_programacion_hoy = None
        # Fecha calendario a la que pertenece la programación que está
        # corriendo el motor (no la fecha en que arrancó cada elemento).
        self.fecha_programacion_activa = None
        # Segundos que tarda en promedio el cambio de un ítem al siguiente
        # (comandos a TopoPro Engine). Se mide en cada cambio y se usa para
        # arrancar el cambio antes y que el ítem salga a su hora exacta.
        self.retardo_cambio_estimado = 0.0

        self.verificar_base_programacion()
        self.init_database()

        # --- ESTILOS DE LA GRILLA ---
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview", background="#1a1f2c", foreground="#ffffff", fieldbg="#1a1f2c", rowheight=28, font=("Segoe UI", 10))
        style.configure("Treeview.Heading", background="#252d3d", foreground="#ffffff", font=("Segoe UI", 10, "bold"), borderwidth=0)
        style.map("Treeview", background=[("selected", "#3b5998")])

        # --- PANEL SUPERIOR ---
        panel_top = tk.Frame(root, bg="#1a1f2c", bd=1, relief="flat")
        panel_top.pack(fill="x", padx=15, pady=10)

        frame_reloj = tk.Frame(panel_top, bg="#1a1f2c")
        frame_reloj.pack(side="left", padx=10, pady=10)
        self.lbl_reloj_vivo = tk.Label(frame_reloj, text="00:00:00", font=("Segoe UI", 18, "bold"), fg="#00e676", bg="#1a1f2c")
        self.lbl_reloj_vivo.pack(anchor="w")

        frame_mirando = tk.Frame(panel_top, bg="#1a1f2c")
        frame_mirando.pack(side="left", padx=30, pady=10)
        self.lbl_ahora_mirando = tk.Label(frame_mirando, text=tr("waiting"), font=("Segoe UI", 13, "bold"), fg="white", bg="#1a1f2c")
        self.lbl_ahora_mirando.pack(anchor="w")
        # A la derecha: el Schedule de cada lista (sincronizado y próximo), 1-2 y 3-4 en dos columnas.
        frame_schedules = tk.Frame(panel_top, bg="#1a1f2c")
        frame_schedules.pack(side="left", padx=(10, 0), pady=6)
        self.celdas_schedule = {}
        for numero in (1, 2, 3, 4):
            marco = tk.Frame(frame_schedules, bg="#1a1f2c")
            marco.grid(row=(numero - 1) % 2, column=(numero - 1) // 2, padx=(0, 24), pady=2, sticky="w")
            nombre = tk.Label(marco, text=multilista.t("list", n=numero), fg=multilista.COLORES[numero], bg="#1a1f2c",
                              font=("Segoe UI", 9, "bold"), width=8, anchor="w")
            nombre.grid(row=0, column=0, sticky="w")
            celda = {"marco": marco, "nombre": nombre}
            if numero != 1:   # los de la LISTA 1 se crean con la fila de botones (son los de siempre)
                celda["sync"] = tk.Label(marco, text="", fg="#7f8c8d", bg="#1a1f2c", font=("Segoe UI", 9, "bold"))
                celda["sync"].grid(row=0, column=1, padx=8, sticky="w")
                celda["next"] = tk.Label(marco, text="", fg="#b56cff", bg="#1a1f2c", font=("Segoe UI", 9, "bold"),
                                         bd=2, relief="groove", padx=12, pady=3)
                celda["next"].grid(row=0, column=2, padx=8, pady=2, sticky="w")
            self.celdas_schedule[numero] = celda
        # "Extender vivo" ahora está en la barra de cada lista.

        frame_countdown = tk.Frame(panel_top, bg="#1a1f2c")
        frame_countdown.pack(side="right", padx=15, pady=10)


        # --- PANEL FORMULARIO ---
        panel_form = tk.Frame(root, bg="#1a1f2c")
        # Champs internes conservés, panneau de chargement manuel non affiché.
        
        tk.Button(panel_form, text="🎨 LOGO PRO", bg="#3498db", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, command=self.abrir_control_logo).grid(row=0, column=0, padx=5, pady=10)
        
        tk.Label(panel_form, text=tr("type"), fg="#ffffff", bg="#1a1f2c").grid(row=0, column=1, padx=5)
        self.combo_tipo = ttk.Combobox(panel_form, values=[tr("movie"), tr("break"), tr("live")], width=10, state="readonly")
        self.combo_tipo.current(0)
        self.combo_tipo.grid(row=0, column=2)

        tk.Label(panel_form, text=tr("name"), fg="#ffffff", bg="#1a1f2c").grid(row=0, column=3, padx=5)
        self.entry_nombre = tk.Entry(panel_form, width=22, bg="#252d3d", fg="white", bd=0)
        self.entry_nombre.grid(row=0, column=4, ipady=4)

        tk.Label(panel_form, text=tr("duration"), fg="#ffffff", bg="#1a1f2c").grid(row=0, column=5, padx=5)
        self.entry_duracion = tk.Entry(panel_form, width=8, bg="#252d3d", fg="white", bd=0, justify="center")
        self.entry_duracion.grid(row=0, column=6, ipady=4)

        tk.Label(panel_form, text=tr("start_time"), fg="#00e676", bg="#1a1f2c", font=("Segoe UI", 9, "bold")).grid(row=2, column=3, padx=5, pady=6, sticky="e")
        self.entry_hora_inicio = tk.Entry(panel_form, width=12, bg="#252d3d", fg="white", bd=0, justify="center")
        self.entry_hora_inicio.grid(row=2, column=4, ipady=4, sticky="w")

        tk.Label(panel_form, text=tr("seek"), fg="#ffffff", bg="#1a1f2c").grid(row=0, column=7, padx=5)
        self.entry_seek = tk.Entry(panel_form, width=6, bg="#252d3d", fg="white", bd=0, justify="center")
        self.entry_seek.insert(0, "0")
        self.entry_seek.grid(row=0, column=8, ipady=4)

        tk.Label(panel_form, text=tr("x_vmix_input"), fg="#ffffff", bg="#1a1f2c").grid(row=0, column=9, padx=5)
        self.combo_inputs = ttk.Combobox(panel_form, width=12, state="readonly")
        self.combo_inputs.grid(row=0, column=10, ipady=2)
        tk.Button(panel_form, text="🔄", bg="#4f5d73", fg="white", bd=0, command=self.actualizar_lista_inputs).grid(row=0, column=11, padx=5)

        tk.Button(panel_form, text=tr("search"), bg="#4f5d73", fg="white", bd=0, padx=10, command=self.examinar_archivo).grid(row=0, column=12, padx=5)
        
        tk.Button(panel_form, text=tr("add_main"), bg="#00e676", fg="#11141a", font=("Segoe UI", 9, "bold"), bd=0, padx=10, command=self.agregar_item_ui).grid(row=1, column=8, padx=5)

        tk.Label(panel_form, text=tr("optional_headline"), fg="#a0a0a0", bg="#1a1f2c", font=("Segoe UI", 9)).grid(row=1, column=3, padx=5, pady=5, sticky="e")
        self.entry_headline = tk.Entry(panel_form, width=22, bg="#252d3d", fg="white", bd=0)
        self.entry_headline.grid(row=1, column=4, ipady=4, sticky="w")

        tk.Label(panel_form, text=tr("optional_description"), fg="#a0a0a0", bg="#1a1f2c", font=("Segoe UI", 9)).grid(row=1, column=5, padx=5, pady=5, sticky="e")
        self.entry_description = tk.Entry(panel_form, width=22, bg="#252d3d", fg="white", bd=0)
        self.entry_description.grid(row=1, column=6, ipady=4, sticky="w")

        tk.Button(panel_form, text="➕ TITLE", bg="#3498db", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, command=self.agregar_subtask_ui).grid(row=1, column=9, columnspan=2, padx=5, sticky="e")
        tk.Button(panel_form, text="➕ TICKER", bg="#e67e22", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, command=self.agregar_subtask_ticker_ui).grid(row=1, column=11, padx=5, sticky="w")
        tk.Button(panel_form, text=tr("record"), bg="#c0392b", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=12, command=self.agregar_subtask_grabar_ui).grid(row=1, column=12, padx=5, pady=6, sticky="w")
        tk.Button(panel_form, text=tr("free"), bg="#8e44ad", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, command=self.agregar_subtask_libre_ui).grid(row=1, column=13, padx=5, pady=6, sticky="w")

        # --- PANEL FILTRO DE SEMANA Y EXCEL ---
        panel_filtro = FlowFrame(root, bg="#11141a")
        panel_filtro.pack(fill="x", padx=15, pady=5)
        
        # El DÍA PROGRAMADO está ahora en la barra de cada lista (el de la LISTA 1 es combo_filtro_dia).
        # SCHEDULE SINCRONIZADO y PRÓXIMO van arriba, una fila por lista.

        panel_filtro.add(tk.Button(
            panel_filtro,
            text=tr("open_schedule"),
            bg="#8e44ad",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            bd=0,
            padx=12,
            pady=4,
            command=self.abrir_topopro_schedule
        ), padx=6)

        # Estado de Schedule de la LISTA 1 (arriba, en la cuadrícula de listas). Las
        # listas 2-4 muestran lo mismo si tienen programación (vienen del mismo archivo).
        celda1 = self.celdas_schedule[1]
        self.lbl_schedule_sync = tk.Label(celda1["marco"], text="SCHEDULE: esperando archivo", fg="#f1c40f",
                                          bg="#1a1f2c", font=("Segoe UI", 9, "bold"))
        self.lbl_schedule_sync.grid(row=0, column=1, padx=8, sticky="w")
        self.lbl_schedule_next = tk.Label(celda1["marco"], text=tr("next_not_loaded"), fg="#b56cff", bg="#1a1f2c",
                                          font=("Segoe UI", 9, "bold"), bd=2, relief="groove", padx=12, pady=3)
        self.lbl_schedule_next.grid(row=0, column=2, padx=8, pady=2, sticky="w")
        celda1["sync"], celda1["next"] = self.lbl_schedule_sync, self.lbl_schedule_next

        self.lbl_local_break = tk.Label(
            panel_filtro,
            text=tr("x_local_break_signal"),
            fg="#00e676",
            bg="#11141a",
            font=("Segoe UI", 9, "bold"),
            bd=2,
            relief="groove",
            padx=12,
            pady=5
        )
        # LOCAL BREAK va después del selector de listas (se agrega más abajo).

        panel_filtro.add(tk.Button(
            panel_filtro,
            text=tr("open_switch"),
            bg="#9b59b6",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            bd=0,
            padx=12,
            pady=5,
            command=self.abrir_topopro_switch
        ), padx=6)

        panel_filtro.add(tk.Button(
            panel_filtro,
            text=tr("open_titles"),
            bg="#ff7a1a",
            fg="#11141a",
            font=("Segoe UI", 9, "bold"),
            bd=0,
            padx=12,
            pady=4,
            command=self.abrir_topopro_titles
        ), padx=6)

        # --- TABLA JERÁRQUICA ---
        # Se conserva el orden interno para no romper los índices existentes,
        # pero visualmente Hora Inicio aparece como primera columna.
        # Estilo AirClient: la LISTA 1 (esta grilla) y las listas 2-4 lado a lado.
        self.multilista = multilista.Multilista(
            self.root, DATA_DIR / "multilista.json",
            url_defecto=lambda: self.cfg_vmix_url,
            log=lambda mensaje, nivel="INFO": self.log_monitor(mensaje, nivel),
            proveedor=self.leer_lista_programada, proveedor_lista1=self.leer_lista1_programada,
            dnd_files=DND_FILES if DND_AVAILABLE else None,
            ffprobe=find_ffprobe, duracion=_duracion_con_ffprobe_tanda,
            idioma=CURRENT_LANGUAGE, puentes=self.puente_lista, obs_lista1=self.obs_de_lista1)
        multilista.registrar_lista1(self._inputs_lista1_para_barrido)
        panel_filtro.add(self.multilista.crear_selector(panel_filtro, "#11141a"), padx=10)
        panel_filtro.add(self.lbl_local_break, padx=8)
        # Registro de emisión de las 4 listas y el certificado en PDF.
        panel_filtro.add(tk.Button(panel_filtro, text=tr("btn_reports"), bg="#16a085", fg="white",
                                   font=("Segoe UI", 9, "bold"), bd=0, padx=12, pady=5, cursor="hand2",
                                   command=lambda: informes.abrir(self.root)), padx=6)
        self.zona_listas = tk.PanedWindow(root, orient="horizontal", sashwidth=6, bg="#11141a",
                                          bd=0, relief="flat", sashrelief="flat")
        self.zona_listas.pack(fill="both", expand=True, padx=15, pady=10)
        frame_lista1 = tk.Frame(self.zona_listas, bg="#11141a", highlightthickness=2,
                                highlightbackground=multilista.COLORES[1])
        self.zona_listas.add(frame_lista1, minsize=160, height=260, stretch="always")
        # Las mismas barras que las listas 2-4 (título con motor/salida/vMix y controles).
        self.var_url_vmix = tk.StringVar(value=leer_vmix_url_suite() or DEFAULT_VMIX_URL)
        self._barras_lista1(frame_lista1)

        columnas = ("Live", "ID", "Tipo", "Nombre", "Hora Inicio / Delay", "Duracion", "Seek", "Path", "Emision")
        self.tabla = ttk.Treeview(frame_lista1, columns=columnas, show="headings")
        self.tabla["displaycolumns"] = ("Hora Inicio / Delay", "Live", "Emision", "ID", "Tipo", "Nombre", "Duracion", "Seek", "Path")
        titulos = {"Hora Inicio / Delay": tr("start_col"), "Live": tr("status"), "Emision": tr("emission"), "Duracion": tr("duration_col")}
        anchos_iniciales = {"Live": 80, "Emision": 90, "ID": 45, "Tipo": 85, "Nombre": 180, "Hora Inicio / Delay": 105, "Duracion": 80, "Seek": 60, "Path": 240}
        for col in columnas:
            self.tabla.heading(col, text=titulos.get(col, col))
            align = "center" if col not in ("Nombre", "Path") else "w"
            self.tabla.column(col, width=anchos_iniciales.get(col, 100), minwidth=45, anchor=align, stretch=(col == "Path"))
        barra_tabla = ttk.Scrollbar(frame_lista1, orient="horizontal", command=self.tabla.xview)
        self.tabla.configure(xscrollcommand=barra_tabla.set)
        barra_tabla.pack(side="bottom", fill="x")
        self.tabla.pack(fill="both", expand=True)
        self.tabla.bind("<Double-1>", self.editar_item)
        
        self.tabla.tag_configure('status_ok', foreground='#2ecc71')     
        self.tabla.tag_configure('status_falta', foreground='#e74c3c')  
        self.tabla.tag_configure('status_vivo', foreground='#3498db')   
        self.tabla.tag_configure('activo', background='#ffb6c1', foreground='#11141a', font=("Segoe UI", 10, "bold"))
        self.tabla.tag_configure('subtask_normal', foreground='#00fbff', font=("Segoe UI", 9, "italic"))
        self.tabla.tag_configure('subtask_grabar', foreground='#ff3b30', font=("Segoe UI", 9, "bold"))
        self.tabla.tag_configure('subtask_activa', background='#e67e22', foreground='#ffffff', font=("Segoe UI", 9, "bold"))
        self.tabla.tag_configure('subtask_hecha', foreground='#7f8c8d', font=("Segoe UI", 9, "italic"))
        self.tabla.tag_configure('emergencia', foreground='#f1c40f', font=("Segoe UI", 10, "bold"))
        self.tabla.tag_configure('emitido', foreground='#7f8c8d')

        # --- LISTAS 2-4 (estilo AirClient): ventanas apiladas debajo de la LISTA 1 ---
        self.multilista.embeber(self.zona_listas, lista1=frame_lista1)
        self.root.after(1500, self.multilista.cargar_hoy)
        self.root.after(1200, self.multilista.abrir_puentes)   # listas 2-4 que salen por su propio OBS
        # Emergencia: soltar archivos del Explorador sobre la grilla.
        self._grilla_sel_previa = None
        self.habilitar_emergencia_grilla()

        # --- PANEL INFERIOR ACCIONES ---
        # Se ubica antes que la tabla: si falta alto se achica la tabla y los
        # botones de abajo quedan siempre a la vista.
        # Si la ventana se achica, los botones bajan a una segunda línea.
        panel_acciones = FlowFrame(root, bg="#11141a")
        panel_acciones.pack(side="bottom", fill="x", padx=15, pady=10, before=self.zona_listas)
        # ELIMINAR, REMOVER TODO DÍA, SALTAR, STOP, INICIAR y la URL de vMix están en la
        # barra de cada lista (✖ Quitar, 🗑 Vaciar, ⏭, ⏹, ▶ PLAY y vMix).
        # La tanda manual quedó dentro del relleno manual (que pisa todo); su panel sigue en el código.
        panel_acciones.add(tk.Button(panel_acciones, text=tr("music_button"), bg="#16a085", fg="white", bd=0, padx=10, pady=6, command=self.abrir_musica_relleno))
        # (El botón VIVO se sacó a pedido; ir_al_vivo_inteligente sigue en el código.)
        panel_acciones.add(tk.Button(panel_acciones, text=tr("monitor"), bg="#34495e", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=12, pady=6, command=self.abrir_monitor))
        remote_labels = {"es": "VINCULAR CELULAR", "en": "LINK PHONE", "pt": "VINCULAR CELULAR"}
        panel_acciones.add(tk.Button(panel_acciones, text=remote_labels.get(CURRENT_LANGUAGE, remote_labels["es"]), bg="#168c86", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, pady=6, command=self.vincular_celular))
        self.btn_redundancia = tk.Button(panel_acciones, text=rtx("button"), bg="#2c3e50", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, pady=6, command=self.abrir_redundancia)
        panel_acciones.add(self.btn_redundancia)
        fila_inicio = panel_acciones

        # --- PANEL DE CONFIGURACIÓN DE CONEXIÓN ---
        # Ya no se muestra: la dirección de vMix está en la barra de la LISTA 1 (misma variable).
        # El campo y la luz siguen existiendo porque el motor los usa.
        frame_config_red = tk.Frame(fila_inicio, bg="#252d3d", padx=8, pady=4)

        tk.Label(frame_config_red, text="vMix URL:", fg="white", bg="#252d3d").pack(side="left", padx=2)
        # Arranca con la última dirección que se cargó acá (antes volvía siempre a 127.0.0.1).
        # Es la misma variable que el campo vMix de la barra de la LISTA 1.
        self.entry_url_vmix = tk.Entry(frame_config_red, width=18, bg="#1a1f2c", fg="white", bd=0,
                                       textvariable=self.var_url_vmix)
        self.entry_url_vmix.pack(side="left", padx=5)
        self.entry_url_vmix.bind("<FocusOut>", self.confirmar_vmix_url)
        self.entry_url_vmix.bind("<Return>", self.confirmar_vmix_url)
        
        self.lbl_luz_estado = tk.Label(frame_config_red, text="●", fg="red", bg="#252d3d", font=("Arial", 12))
        self.lbl_luz_estado.pack(side="left", padx=2)

        # INICIAR / REINICIAR: cada lista arranca con el ▶ PLAY de su barra.

        # --- ARRANQUE SEGURO ---
        self.actualizar_config_desde_ui()
        self.actualizar_reloj_vivo()
        self.actualizar_lista_inputs()
        self.root.after(100, self.cargar_datos_desde_db)
        self.root.after(500, self.abrir_monitor)
        self.root.after(1000, self.verificar_conexion)
        self.root.after(500, self.revisar_schedule_proximo)
        self.root.after(1200, self.verificar_schedule_compartido)
        self.root.after(700, self.verificar_local_break)
        self.root.after(900, self.verificar_comando_remoto)
        self.root.after(1000, self.publicar_estado_topo_agent)
        apply_tk(self.root, "playout")
        tk_logo(panel_top, "playout")
        # Director va al final de la fila del día; si no entra, baja a otra línea (FlowFrame).
        # (El botón LOGO PRO se sacó a pedido; abrir_control_logo sigue en el código.)
        fondo_director = "#11141a"
        frame_director = tk.Frame(panel_filtro, bg=fondo_director)
        panel_filtro.add(frame_director, padx=8, right=True)
        tk.Label(frame_director, text=tr("director_label"), fg="#c8d3e0", bg=fondo_director, font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 8))
        self.switch_director = ToggleSwitch(frame_director, value=self.director_esta_activo(), command=self.al_cambiar_switch_director, bg=fondo_director)
        self.switch_director.pack(side="left")
        # OBS: prende o apaga TopoPro OBS Bridge (en segundo plano, en lugar de vMix).
        frame_obs = tk.Frame(panel_filtro, bg=fondo_director)
        panel_filtro.add(frame_obs, padx=8, right=True)
        tk.Label(frame_obs, text=tr("obs_label"), fg="#c8d3e0", bg=fondo_director, font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 8))
        self.switch_obs = ToggleSwitch(frame_obs, value=self.obs_bridge_activo(), command=self.al_cambiar_switch_obs, bg=fondo_director)
        self.switch_obs.pack(side="left")
        self.root.after(1500, self.iniciar_core_remoto)
        self.root.after(2500, self.iniciar_director)
        self.root.after(1200, self.iniciar_obs_bridge)
        self.root.after(2100, self.verificar_activacion_remote)
        self.root.after(3000, self.revisar_programacion_de_hoy)
        self.root.after(1400, self.iniciar_espejo_si_corresponde)


    # --- Barras de la LISTA 1 (iguales a las de las listas 2-4) ---

    def _barras_lista1(self, marco):
        color, campo = multilista.COLORES[1], "#0e1218"
        boton = multilista._boton
        cab = tk.Frame(marco, bg=color)
        cab.pack(fill="x")
        self.var_nombre_lista1 = tk.StringVar(value=self.multilista.nombre_lista1)
        nombre = tk.Entry(cab, textvariable=self.var_nombre_lista1, bg=color, fg="white", bd=0,
                          insertbackground="white", font=("Segoe UI", 10, "bold"), width=28)
        nombre.pack(side="left", padx=8, pady=3)
        nombre.bind("<FocusOut>", lambda _e: self._cambiar_nombre_lista1())
        nombre.bind("<Return>", lambda _e: self._cambiar_nombre_lista1())
        # DÍA PROGRAMADO de la LISTA 1 (antes estaba en la fila de botones).
        tk.Label(cab, text=multilista.t("day"), bg=color, fg="white", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.combo_filtro_dia = ttk.Combobox(cab, values=[visible_day(day) for day in ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]],
                                             width=11, state="readonly", font=("Segoe UI", 9, "bold"))
        self.combo_filtro_dia.current(0)
        self.combo_filtro_dia.pack(side="left", padx=(4, 8))
        self.combo_filtro_dia.bind("<<ComboboxSelected>>", lambda e: [self.actualizar_config_desde_ui(), self.cargar_datos_desde_db()])
        self.luz_lista1 = tk.Label(cab, text="●", bg=color, fg="#11141a", font=("Arial", 12))
        self.luz_lista1.pack(side="right", padx=(4, 8))
        e_url = tk.Entry(cab, textvariable=self.var_url_vmix, bg=campo, fg="white", bd=0, insertbackground="white",
                         font=("Segoe UI", 8), width=24)
        e_url.pack(side="right", padx=(2, 4), ipady=2)
        e_url.bind("<FocusOut>", self.confirmar_vmix_url)
        e_url.bind("<Return>", self.confirmar_vmix_url)
        tk.Label(cab, text=multilista.t("url"), bg=color, fg="white", font=("Segoe UI", 8, "bold")).pack(side="right")
        salida = ttk.Combobox(cab, values=[multilista.t("dest_programa")], state="disabled", width=15)
        salida.current(0)
        salida.pack(side="right", padx=(2, 8))
        tk.Label(cab, text=multilista.t("dest"), bg=color, fg="white", font=("Segoe UI", 8, "bold")).pack(side="right")
        self.combo_motor_lista1 = ttk.Combobox(cab, values=multilista.MOTORES_TEXTO, state="readonly", width=7)
        self.combo_motor_lista1.current(self._motor_lista1_actual())
        self.combo_motor_lista1.bind("<<ComboboxSelected>>", lambda _e: self._cambiar_motor_lista1())
        self.combo_motor_lista1.pack(side="right", padx=(2, 8))
        tk.Label(cab, text=multilista.t("engine"), bg=color, fg="white", font=("Segoe UI", 8, "bold")).pack(side="right")

        barra = tk.Frame(marco, bg=campo)
        barra.pack(fill="x")
        boton(barra, multilista.t("play"), lambda: self.iniciar_o_reiniciar_scheduler(solo_lista1=True),
              bg="#27ae60").pack(side="left", padx=(4, 0), pady=3)
        boton(barra, multilista.t("next"), self.saltar_item, bg="#f39c12").pack(side="left", padx=(3, 0))
        boton(barra, multilista.t("stop"), lambda: self.detener_todo(solo_lista1=True),
              bg="#5d6d7e").pack(side="left", padx=(3, 8))
        boton(barra, multilista.t("clear"), self.remover_todo, bg="#b21f1f").pack(side="right", padx=(3, 4))
        boton(barra, multilista.t("remove"), self.eliminar_item_ui).pack(side="right", padx=(3, 0))
        boton(barra, multilista.t("add"), self._agregar_archivo_lista1).pack(side="right")
        # Extender vivo (antes estaba arriba a la derecha).
        self.switch_extender_vivo = ToggleSwitch(barra, value=False, command=self.al_cambiar_switch_extender_vivo,
                                                 bg=campo)
        self.switch_extender_vivo.pack(side="right", padx=(4, 10))
        tk.Label(barra, text=multilista.t("extend"), bg=campo, fg="#c8d3e0",
                 font=("Segoe UI", 8, "bold")).pack(side="right")
        self.lbl_total_lista1 = tk.Label(barra, text="", bg=campo, fg="#e67e22", font=("Segoe UI", 8, "bold"))
        self.lbl_total_lista1.pack(side="right", padx=8)
        self.lbl_resta_lista1 = tk.Label(barra, text="--:--", bg=campo, fg="white", font=("Consolas", 15, "bold"))
        self.lbl_resta_lista1.pack(side="right", padx=(6, 0))
        self.lbl_estado_lista1 = tk.Label(barra, text=multilista.t("idle"), bg=campo, fg="#8e99ad", anchor="w",
                                          font=("Segoe UI", 9, "bold"), width=1)
        self.lbl_estado_lista1.pack(side="left", fill="x", expand=True)
        # Barra de avance del archivo al aire, como la de las listas 2-4.
        self.barra_lista1 = tk.Canvas(marco, height=3, bg="#252d3d", highlightthickness=0)
        self.barra_lista1.pack(fill="x")
        self.root.after(1000, self._tick_lista1)

    def _pintar_estado_listas(self):
        """Arriba: SCHEDULE SINCRONIZADO y PRÓXIMO de cada lista. Las 2-4 vienen del mismo archivo
        de Schedule que la 1: muestran lo mismo si tienen programación (propia o como copia)."""
        sync1, next1 = self.lbl_schedule_sync, self.lbl_schedule_next
        for numero, celda in self.celdas_schedule.items():
            if numero == 1:
                celda["nombre"].config(text=multilista.t("list", n=1))
                continue
            canal = self.multilista.canal(numero)
            celda["nombre"].config(text=multilista.t("list", n=numero), fg=multilista.COLORES[numero])
            if canal.items or canal.copia:
                celda["sync"].config(text=sync1.cget("text"), fg=sync1.cget("fg"))
                celda["next"].config(text=next1.cget("text"), fg=next1.cget("fg"))
                if not celda["next"].winfo_ismapped():
                    celda["next"].grid()
            else:
                celda["sync"].config(text=multilista.t("no_schedule"), fg="#7f8c8d")
                celda["next"].grid_remove()

    def _cambiar_nombre_lista1(self):
        nombre = self.var_nombre_lista1.get().strip() or multilista.t("list1_title")
        self.var_nombre_lista1.set(nombre)
        if nombre != self.multilista.nombre_lista1:
            self.multilista.nombre_lista1 = nombre
            self.multilista.guardar()

    def _motor_lista1_actual(self):
        """0 vMix, 1 OBS, 2 Engine (TopoPro Engine: la dirección va al puerto 8089)."""
        switch = getattr(self, "switch_obs", None)
        if (switch.get() if switch is not None else self.obs_bridge_activo()):
            return 1
        url = (self.var_url_vmix.get() if hasattr(self, "var_url_vmix") else "") or self.cfg_vmix_url
        return 2 if f":{multilista.ENGINE_PUERTO}/" in url + "/" else 0

    def _cambiar_motor_lista1(self):
        elegido = self.combo_motor_lista1.current()
        obs = elegido == 1
        switch = getattr(self, "switch_obs", None)
        if switch is not None and switch.get() != obs:
            switch.set(obs, notify=True)   # igual que tocar el interruptor OBS de arriba
        if obs:
            return
        url = self.var_url_vmix.get().strip() or self.cfg_vmix_url
        es_engine = f":{multilista.ENGINE_PUERTO}/" in url + "/"
        if elegido == 2 and not es_engine:
            nueva = multilista.url_engine(url)
        elif elegido == 0 and es_engine:
            nueva = multilista.url_engine(url).replace(f":{multilista.ENGINE_PUERTO}/", ":8088/")
        else:
            return
        self.var_url_vmix.set(nueva)
        self.confirmar_vmix_url()

    def _agregar_archivo_lista1(self):
        rutas = filedialog.askopenfilenames(parent=self.root, title=multilista.t("add")) or []
        if rutas:
            elegidos = self.tabla.selection()
            nodos = list(self.tabla.get_children(""))
            # Como en las otras listas: va después de la fila elegida (o al final).
            nodo = None
            if elegidos and elegidos[-1] in nodos:
                i = nodos.index(elegidos[-1]) + 1
                nodo = nodos[i] if i < len(nodos) else None
            self.insertar_emergencia_grilla(list(rutas), nodo)

    def _tick_lista1(self):
        try:
            estado = self._topo_agent_estado_payload()
            texto = self.lbl_ahora_mirando.cget("text")
            motor = estado.get("estado_motor")
            colores = {"AL_AIRE": "#ff6b6b", "ESPERANDO": "#f1c40f"}
            self.lbl_estado_lista1.config(text=texto if motor != "DETENIDO" else multilista.t("idle"),
                                          fg=colores.get(motor, "#8e99ad"))
            restante = int(estado.get("restante") or 0)
            self.lbl_resta_lista1.config(text=multilista.fmt_hms(restante) if motor == "AL_AIRE" and restante else "--:--")
            items = self.items_playlist or []
            self.barra_lista1.delete("all")
            if motor == "AL_AIRE":
                actual = next((i for i in items if i.get("id") == self.current_item_id), None)
                duracion = int((actual or {}).get("duracion") or 0)
                if duracion > 0:
                    avance = min(1.0, max(0.0, int(estado.get("transcurrido") or 0) / duracion))
                    self.barra_lista1.create_rectangle(0, 0, int(self.barra_lista1.winfo_width() * avance), 4,
                                                       fill=multilista.COLORES[1], width=0)
            total = sum(int(i.get("duracion") or 0) for i in items)
            self.lbl_total_lista1.config(text=multilista.t("total", n=len(items), total=multilista.fmt_hms(total))
                                         if items else "")
            # La luz es la de conexión con vMix/OBS (la que estaba abajo junto a "vMix URL").
            self.luz_lista1.config(fg=self.lbl_luz_estado.cget("fg"))
            self._pintar_estado_listas()
            # El interruptor DIRECTOR sigue a Director (Salir en Director lo apaga).
            switch_director = getattr(self, "switch_director", None)
            if switch_director is not None and switch_director.get() != self.director_esta_activo():
                switch_director.set(self.director_esta_activo(), notify=False)
            switch = getattr(self, "switch_obs", None)
            if self.combo_motor_lista1.current() != self._motor_lista1_actual() and self.root.focus_get() is not self.combo_motor_lista1:
                self.combo_motor_lista1.current(self._motor_lista1_actual())
        except tk.TclError:
            return
        except Exception:
            pass
        self.root.after(1000, self._tick_lista1)

    def _topo_agent_item_resumen(self, item):
        if not item:
            return None
        return {
            "id": item.get("id"),
            "tipo": str(item.get("tipo") or ""),
            "nombre": str(item.get("nombre") or ""),
            "path": str(item.get("path") or ""),
            "duracion": int(item.get("duracion") or 0),
            "seek": int(item.get("seek") or 0),
            "hora_inicio": str(item.get("hora_inicio") or ""),
        }

    def _topo_agent_estado_payload(self):
        idx = int(self.current_loop_idx or 0)
        item_actual = None
        siguiente = None
        siguiente_programa = None

        try:
            if self.current_item_id is not None and self.items_playlist:
                if 0 <= idx < len(self.items_playlist):
                    candidato = self.items_playlist[idx]
                    if str(candidato.get("id")) == str(self.current_item_id):
                        item_actual = candidato

                if item_actual is None:
                    item_actual = next(
                        (
                            item for item in self.items_playlist
                            if str(item.get("id")) == str(self.current_item_id)
                        ),
                        None
                    )

            if self.items_playlist:
                idx_next = idx + (1 if item_actual else 0)

                if self.proximo_idx_forzado is not None:
                    idx_next = int(self.proximo_idx_forzado)

                if 0 <= idx_next < len(self.items_playlist):
                    siguiente = self.items_playlist[idx_next]
                    # Próximo que no sea tanda: lo usa TopoPro Titles para "A continuación".
                    siguiente_programa = next(
                        (
                            item for item in self.items_playlist[idx_next:]
                            if str(item.get("tipo") or "").upper() != "TANDA"
                        ),
                        None
                    )

        except Exception:
            item_actual = None
            siguiente = None
            siguiente_programa = None

        duracion = int(item_actual.get("duracion") or 0) if item_actual else 0
        transcurrido = 0
        restante = 0

        if (
            item_actual
            and self.motor_encendido
            and not self.esperando_inicio_programado
            and self.current_item_started_monotonic is not None
        ):
            try:
                transcurrido = max(
                    0,
                    int(self.current_item_atraso_base or 0)
                    + int(time.monotonic() - self.current_item_started_monotonic)
                )
            except Exception:
                transcurrido = 0

            if duracion > 0:
                restante = max(0, duracion - transcurrido)

        if self.motor_encendido and self.esperando_inicio_programado:
            estado_motor = "ESPERANDO"
        elif self.motor_encendido:
            estado_motor = "AL_AIRE"
        else:
            estado_motor = "DETENIDO"

        return {
            "format": "topopro-agent-playout-status",
            "version": 1,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "pid": os.getpid(),
            "motor_encendido": bool(self.motor_encendido),
            "estado_motor": estado_motor,
            "motor_salida": "vMix",
            "dia_motor_activo": self.dia_motor_activo,
            "esperando_inicio_programado": bool(self.esperando_inicio_programado),
            "local_break_active": bool(self.local_break_active),
            "current_loop_idx": idx,
            "current_item": self._topo_agent_item_resumen(item_actual),
            "next_item": self._topo_agent_item_resumen(siguiente),
            "next_program": self._topo_agent_item_resumen(siguiente_programa),
            "transcurrido": int(transcurrido),
            "restante": int(restante),
            "duracion": int(duracion),
            "grabando": bool(self.grabacion_iniciada_por_topopro),
            # Relleno manual al aire: sin gráficos, Titles lo trata como una tanda (no repone su overlay).
            "relleno_al_aire": bool(getattr(self, "relleno_pisando", False)),
            "relleno_graficos": bool(getattr(self, "relleno_graficos", True)),
            # Empalme con zoom que se acerca (Titles arma los recuadros un instante antes del cambio).
            "empalme": getattr(self, "empalme_info", None),
            "schedule_last_update": str(self.schedule_last_update or ""),
            # Para TopoPro Remote: estado del Espejo y si hay de dónde sacar relleno.
            "redundancia": self._remote_redundancia_estado(),
            "relleno_disponible": bool(self._carpetas_relleno_remoto()[0]),
        }

    def _remote_redundancia_estado(self):
        try:
            motores = redundancia.cargar_motores()
            espejo = redundancia.leer_estado_espejo() if motores["usar_respaldo"] else None
            copia = bool(redundancia.leer_estado().get("copia_activa"))
        except Exception:
            return None
        return {
            "activa": bool(motores["usar_respaldo"]),
            "respaldo_configurado": motores["respaldo"] is not None,
            "espejo_ok": espejo is not None,
            "principal_ok": bool(((espejo or {}).get("principal") or {}).get("ok")),
            "respaldo_ok": bool(((espejo or {}).get("respaldo") or {}).get("ok")),
            "al_aire": (espejo or {}).get("activo") or "principal",
            "copia_activa": copia,
        }

    def _carpetas_relleno_remoto(self):
        """(carpetas, origen) para el relleno pedido desde el celular: la última
        lista de relleno manual y, si no hay, la carpeta de relleno de Director."""
        config = cargar_config_musica()
        if config["carpetas"]:
            return config["carpetas"], "manual"
        try:
            carpeta = str(json.loads(self.director_config_path().read_text(encoding="utf-8")).get("carpeta_relleno") or "").strip()
        except Exception:
            carpeta = ""
        return ([carpeta], "director") if carpeta else ([], "")

    def publicar_estado_topo_agent(self):
        try:
            payload = self._topo_agent_estado_payload()
            tmp_path = PLAYOUT_STATUS_FILE.with_suffix(".json.tmp")
            tmp_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
            os.replace(str(tmp_path), str(PLAYOUT_STATUS_FILE))
        except Exception:
            pass
        finally:
            try:
                self.root.after(1000, self.publicar_estado_topo_agent)
            except Exception:
                pass

    def verificar_local_break(self):
        """Lee los comandos generados por TopoPro Local Break."""
        try:
            if LOCAL_BREAK_COMMAND_FILE.exists():
                payload = json.loads(
                    LOCAL_BREAK_COMMAND_FILE.read_text(encoding="utf-8")
                )

                if payload.get("format") == "topopro-local-break-command":
                    timestamp = str(payload.get("timestamp") or "")
                    if timestamp and timestamp != self.local_break_last_timestamp:
                        self.local_break_last_timestamp = timestamp
                        action = str(payload.get("action") or "").upper()
                        trigger = str(payload.get("trigger") or "DESCONOCIDO")

                        if action == "ENTER_BREAK":
                            self.entrar_tanda_local(trigger)
                        elif action == "EXIT_BREAK":
                            self.salir_tanda_local(trigger)

        except Exception as exc:
            self.log_monitor(
                trf("lb_read_error", error=exc),
                "ERROR"
            )
        finally:
            self.root.after(300, self.verificar_local_break)

    def verificar_comando_remoto(self):
        """Lee las órdenes (iniciar / saltar / stop) que TopoPro Core recibe del celular."""
        try:
            if REMOTE_COMMAND_FILE.exists():
                payload = json.loads(REMOTE_COMMAND_FILE.read_text(encoding="utf-8"))
                command_id = str(payload.get("id") or "")
                if payload.get("format") == "topopro-remote-command" and command_id and command_id != self.remote_command_last_id:
                    self.remote_command_last_id = command_id
                    creado = datetime.fromisoformat(str(payload.get("created_at") or ""))
                    if abs((datetime.now() - creado).total_seconds()) <= REMOTE_COMMAND_MAX_AGE:
                        self.ejecutar_comando_remoto(str(payload.get("action") or "").lower())
        except Exception as exc:
            self.log_monitor(trf("remote_read_error", error=exc), "ERROR")
        finally:
            self.root.after(500, self.verificar_comando_remoto)

    def ejecutar_comando_remoto(self, action):
        nombres = {"start": "INICIAR", "skip": "SALTAR", "stop": "STOP", "filler_on": "RELLENO",
                   "filler_off": "SACAR RELLENO", "air_backup": "PASAR AL RESPALDO", "air_main": "VOLVER AL PRINCIPAL"}
        if action not in nombres:
            return
        relleno = bool(getattr(self, "relleno_pisando", False))
        redund = self._remote_redundancia_estado() or {}
        aire_destino = {"air_backup": "respaldo", "air_main": "principal"}.get(action)
        if action in ("start", "skip", "stop"):
            # Desde el celular INICIAR nunca reinicia y SALTAR/STOP no actúan con el motor detenido.
            aplica = (action == "start") != self.motor_encendido
        elif action in ("filler_on", "filler_off"):
            aplica = relleno == (action == "filler_off")
        else:
            aplica = redund.get("activa") and redund.get("espejo_ok") and redund.get("al_aire") != aire_destino \
                and redund.get("respaldo_ok" if aire_destino == "respaldo" else "principal_ok")
        if not aplica:
            self.log_monitor(trf("remote_command_ignored", action=nombres[action]), "ALERTA")
            return
        self.log_monitor(trf("remote_command_received", action=nombres[action]), "ALERTA")
        if action == "start":
            self.iniciar_o_reiniciar_scheduler()
        elif action == "skip":
            self.saltar_item()
        elif action == "stop":
            self.detener_todo()
        elif action == "filler_on":
            self.tirar_relleno_remoto()
        elif action == "filler_off":
            self.sacar_musica_relleno()
        else:
            self.pasar_aire_remoto(aire_destino)

    def tirar_relleno_remoto(self):
        """Relleno manual con la última configuración (o la carpeta de Director), al aire."""
        carpetas, origen = self._carpetas_relleno_remoto()
        if not carpetas:
            self.log_monitor(tr("remote_filler_none"), "ERROR")
            return
        config = cargar_config_musica()

        def trabajo():
            # Escanear una carpeta de red puede tardar: fuera del hilo de Tk.
            temas = escanear_musica(carpetas, config["subcarpetas"] if origen == "manual" else True)
            if not temas:
                self.log_monitor(trf("remote_filler_empty", carpeta=", ".join(carpetas)), "ERROR")
                return
            self.root.after(0, lambda: self.tirar_musica_relleno(
                temas, aleatorio=config["aleatorio"] if origen == "manual" else True,
                repetir=True, al_aire=True, graficos=config["graficos"]))
        threading.Thread(target=trabajo, daemon=True).start()

    def pasar_aire_remoto(self, destino):
        def trabajo():
            try:
                redundancia.pasar_aire(redundancia.cargar_motores(), destino)
            except (OSError, ValueError) as exc:
                self.log_monitor(rtx("switch_error", error=exc), "ERROR")
        threading.Thread(target=trabajo, daemon=True).start()

    def buscar_tanda_local(self):
        """Busca la próxima TANDA desde la posición actual."""
        if not self.items_playlist:
            return None

        inicio = max(0, self.current_loop_idx)
        for idx in range(inicio, len(self.items_playlist)):
            if str(self.items_playlist[idx].get("tipo") or "").upper() == "TANDA":
                return idx

        for idx in range(0, inicio):
            if str(self.items_playlist[idx].get("tipo") or "").upper() == "TANDA":
                return idx

        return None

    def precargar_tanda_local(self, idx_tanda, motivo="VIVO"):
        """Intenta dejar la TANDA cargada; solo marca éxito si vMix responde bien."""
        if idx_tanda is None or not (0 <= idx_tanda < len(self.items_playlist)):
            return False

        tanda = self.items_playlist[idx_tanda]
        ruta = self.obtener_ruta_vmix(tanda.get("path", ""))

        if not ruta or not os.path.exists(ruta):
            self.log_monitor(
                trf("lb_file_missing", ruta=ruta),
                "ERROR"
            )
            self.root.after(
                0,
                lambda: self.lbl_local_break.config(
                    text="LOCAL BREAK: ARCHIVO FALTANTE",
                    fg="#e74c3c"
                )
            )
            return False

        try:
            self.esperar_precarga_en_curso()
            self.limpiar_estado_lista()
            key = self.cargar_input_archivo(ruta)
            if key is None:
                self.log_monitor(
                    trf("lb_listadd_failed", detalle=tr("input_not_created")),
                    "ERROR"
                )
                return False

            self.registrar_precarga(tanda, key, 0)

            self.root.after(
                0,
                lambda: self.lbl_local_break.config(
                    text="LOCAL BREAK: TANDA LISTA",
                    fg="#18c8f4"
                )
            )
            self.log_monitor(
                trf("lb_preload_confirmed", motivo=motivo, nombre=tanda.get("nombre", ""), ruta=ruta),
                "OK"
            )
            return True

        except Exception as exc:
            self.limpiar_estado_lista()
            self.log_monitor(
                trf("lb_preload_failed", error=exc),
                "ERROR"
            )
            return False


    def buscar_retorno_local_break(self):
        """Prioriza volver al VIVO; si no existe, continúa después de la tanda."""
        if not self.items_playlist:
            return None

        inicio = max(0, self.current_loop_idx + 1)
        for idx in range(inicio, len(self.items_playlist)):
            if str(self.items_playlist[idx].get("tipo") or "").upper() == "VIVO":
                return idx

        for idx in range(0, inicio):
            if str(self.items_playlist[idx].get("tipo") or "").upper() == "VIVO":
                return idx

        if self.local_break_return_idx is not None:
            return min(
                max(0, int(self.local_break_return_idx)),
                len(self.items_playlist) - 1
            )
        return None

    def entrar_tanda_local(self, trigger="DTMF"):
        if self.local_break_active:
            self.log_monitor(
                trf("lb_entry_ignored", trigger=trigger),
                "ALERTA"
            )
            return

        idx_tanda = self.buscar_tanda_local()
        if idx_tanda is None:
            self.log_monitor(
                tr("lb_no_break"),
                "ERROR"
            )
            self.root.after(
                0,
                lambda: self.lbl_local_break.config(
                    text=tr("x_local_break_none"),
                    fg="#e74c3c"
                )
            )
            return

        # Guarda el punto posterior al contenido que estaba al aire.
        self.local_break_return_idx = min(
            self.current_loop_idx + 1,
            max(0, len(self.items_playlist) - 1)
        )
        self.local_break_active = True

        self.root.after(
            0,
            lambda: self.lbl_local_break.config(
                text="LOCAL BREAK: TANDA",
                fg="#f1c40f"
            )
        )
        self.log_monitor(
            trf("lb_entry", trigger=trigger, nombre=self.items_playlist[idx_tanda].get("nombre", "")),
            "OK"
        )

        # Aunque el tono llegue antes de los 10 segundos del VIVO, la tanda
        # se carga ahora mismo. Así el salto nunca queda apuntando a un input vacío.
        self.esperar_precarga_en_curso()
        if not self.es_precarga_de(self.items_playlist[idx_tanda]):
            if not self.precargar_tanda_local(idx_tanda, motivo=trigger):
                self.local_break_active = False
                return

        # Failsafe: si el input precargado ya no existe en vMix, el loop normal
        # vuelve a cargar el archivo con preparar_archivo_actual().
        if not self.input_existe(self.input_precargado_key):
            self.limpiar_estado_lista()
            self.log_monitor(
                tr("lb_secure_reload"),
                "INFO"
            )

        if self.motor_encendido:
            self.proximo_idx_forzado = idx_tanda
            self.debe_saltar = True
        else:
            self.current_loop_idx = idx_tanda
            self.proximo_idx_forzado = idx_tanda
            self.iniciar_o_reiniciar_scheduler()

    def salir_tanda_local(self, trigger="DTMF"):
        if not self.local_break_active:
            self.log_monitor(
                trf("lb_exit_ignored", trigger=trigger),
                "ALERTA"
            )
            return

        idx_retorno = self.buscar_retorno_local_break()
        self.local_break_active = False

        self.root.after(
            0,
            lambda: self.lbl_local_break.config(
                text=tr("x_local_break_signal"),
                fg="#00e676"
            )
        )

        if idx_retorno is None:
            self.log_monitor(
                tr("lb_no_return"),
                "ERROR"
            )
            return

        self.log_monitor(
            trf("lb_exit", trigger=trigger, nombre=self.items_playlist[idx_retorno].get("nombre", "")),
            "OK"
        )

        if self.motor_encendido:
            self.proximo_idx_forzado = idx_retorno
            self.debe_saltar = True
        else:
            self.current_loop_idx = idx_retorno
            self.proximo_idx_forzado = idx_retorno
            self.iniciar_o_reiniciar_scheduler()


    def iniciar_core_remoto(self):
        base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
        candidates = (base / "Core" / "TopoProCore.exe", base / "TopoProCore.exe")
        executable = next((path for path in candidates if path.is_file()), None)
        if executable is None:
            self.log_monitor(tr("core_missing"), "ALERTA")
            return
        try:
            subprocess.Popen([str(executable)], cwd=str(executable.parent), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.log_monitor(tr("core_start_requested"), "INFO")
        except OSError:
            self.log_monitor(tr("core_start_failed"), "ERROR")

    @staticmethod
    def director_config_path():
        return DATA_DIR / "Director" / "director_config.json"

    def director_esta_activo(self):
        try:
            return bool(json.loads(self.director_config_path().read_text(encoding="utf-8")).get("activo", True))
        except Exception:
            return True

    def guardar_director_activo(self, activo):
        """Cambia solo la clave 'activo' y conserva el resto de la configuración."""
        path = self.director_config_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except Exception:
            data = {}
        data["activo"] = bool(activo)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(str(tmp), str(path))

    def al_cambiar_switch_director(self, activo):
        try:
            self.guardar_director_activo(activo)
        except OSError as exc:
            self.switch_director.set(not activo)
            self.log_monitor(trf("director_state_save_error", error=exc), "ERROR")
            return
        if activo:
            self.iniciar_director(forzar=True)  # si no estaba abierto, lo abre
            self.log_monitor(tr("director_on"), "OK")
        else:
            self.log_monitor(tr("director_off"), "INFO")

    def iniciar_director(self, forzar=False):
        """Director corre como proceso aparte (sobrevive si Playout se cuelga),
        con su propia ventana. Se lanza minimizado para no interrumpir: quien
        quiera configurarlo lo abre desde el ícono en la barra de tareas o
        desde el menú Inicio. Bloqueo de instancia única: si ya está
        corriendo, este lanzamiento termina solo. Si el interruptor está
        apagado, no se abre al iniciar."""
        if not forzar and not self.director_esta_activo():
            return
        base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
        executable = next((p for p in (base / "TopoProDirector.exe", base / "Director" / "TopoProDirector.exe") if p.is_file()), None)
        if executable is None:
            if forzar:
                self.log_monitor(tr("director_missing"), "ALERTA")
            return
        try:
            subprocess.Popen([str(executable), "--minimizado"], cwd=str(executable.parent),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    # --- TopoPro OBS Bridge (interruptor OBS) ---

    def obs_bridge_activo(self):
        try:
            return bool(json.loads(LANG_CONFIG_FILE.read_text(encoding="utf-8")).get(OBS_BRIDGE_KEY, False))
        except Exception:
            return False

    def guardar_obs_bridge_activo(self, activo):
        """Guarda el interruptor en la config de la suite sin tocar el resto (idioma, URL de vMix)."""
        try:
            data = json.loads(LANG_CONFIG_FILE.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except Exception:
            data = {}
        data[OBS_BRIDGE_KEY] = bool(activo)
        LANG_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        tmp = LANG_CONFIG_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(str(tmp), str(LANG_CONFIG_FILE))

    def al_cambiar_switch_obs(self, activo):
        if activo and redundancia.leer_estado_espejo() is not None:
            # El Espejo atiende en la dirección de la suite y tiene sus propios puentes:
            # otro puente chocaba con él y al apagarlo se llevaba los del Espejo.
            self.switch_obs.set(False)
            self.log_monitor(tr("obs_mirror_active"), "ALERTA")
            activo = False
        try:
            self.guardar_obs_bridge_activo(activo)
        except OSError as exc:
            self.switch_obs.set(not activo)
            self.log_monitor(trf("obs_state_save_error", error=exc), "ERROR")
            return
        if activo:
            if self.iniciar_obs_bridge(forzar=True):
                self.log_monitor(tr("obs_on"), "OK")
        elif self.detener_obs_bridge():
            self.log_monitor(tr("obs_off"), "INFO")

    @staticmethod
    def obs_bridge_exe():
        base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
        return next((p for p in (base / OBS_BRIDGE_EXE, base / "OBS" / OBS_BRIDGE_EXE) if p.is_file()), None)

    def iniciar_obs_bridge(self, forzar=False):
        """El puente corre como proceso aparte y sin ventana: si Playout se cierra o
        se cuelga sigue atendiendo a Titles y Break. Si ya estaba corriendo, el
        segundo no puede abrir el puerto y termina solo."""
        if not forzar and not self.obs_bridge_activo():
            return False
        if redundancia.leer_estado_espejo() is not None:
            return False   # con el Espejo andando, los puentes son suyos
        executable = self.obs_bridge_exe()
        if executable is None:
            self.log_monitor(tr("obs_missing"), "ALERTA")
            return False
        try:
            # Sin redirigir a NUL: el .exe sin ventana de PyInstaller no arranca si le pasan
            # stdin/stdout/stderr redirigidos (probado). Sus mensajes van a su registro.
            proceso = subprocess.Popen([str(executable)], cwd=str(executable.parent),
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            self.log_monitor(trf("obs_no_answer", path=OBS_BRIDGE_LOG), "ERROR")
            return False
        try:
            OBS_BRIDGE_PID_FILE.parent.mkdir(parents=True, exist_ok=True)
            OBS_BRIDGE_PID_FILE.write_text(str(proceso.pid), encoding="utf-8")
        except OSError:
            pass
        self.root.after(OBS_BRIDGE_CHECK_MS, self.verificar_obs_bridge)
        return True

    def detener_obs_bridge(self):
        """Cierra sólo el puente que abrió Playout: los del Espejo siguen. Sin pid
        guardado (puente de una versión anterior) y sin Espejo, cierra todos.
        Devuelve False si no cerró nada porque el Espejo está andando."""
        try:
            pid = int(OBS_BRIDGE_PID_FILE.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            pid = None
        if pid is not None:
            # El filtro por nombre evita cerrar otro programa que haya heredado el pid.
            comando = ["taskkill", "/F", "/T", "/FI", f"PID eq {pid}", "/FI", f"IMAGENAME eq {OBS_BRIDGE_EXE}"]
        elif redundancia.leer_estado_espejo() is None:
            comando = ["taskkill", "/F", "/IM", OBS_BRIDGE_EXE]
        else:
            return False
        try:
            subprocess.run(comando, capture_output=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            OBS_BRIDGE_PID_FILE.unlink()
        except OSError:
            pass
        return True

    def puente_lista(self, numero, host, puerto, clave, puerto_api):
        """Abre (o cierra, con host None) el OBS Bridge propio de la lista `numero` (2-4).
        Cada lista va a su propio OBS: el puente atiende la API de vMix en `puerto_api`."""
        archivo_pid = OBS_BRIDGE_PID_FILE.parent / f"obs_bridge_lista{int(numero)}.pid"
        executable = self.obs_bridge_exe() if host else None
        if host and executable is None:
            self.log_monitor(tr("obs_missing"), "ALERTA")
            return

        def trabajo():
            sin_ventana = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                pid = int(archivo_pid.read_text(encoding="utf-8").strip())
            except (OSError, ValueError):
                pid = None
            if pid is not None:
                # Se cierra el puente anterior de esta lista (y sólo ese) para liberar su puerto.
                try:
                    subprocess.run(["taskkill", "/F", "/T", "/FI", f"PID eq {pid}", "/FI",
                                    f"IMAGENAME eq {OBS_BRIDGE_EXE}"], capture_output=True, timeout=10,
                                   creationflags=sin_ventana)
                except (OSError, subprocess.SubprocessError):
                    pass
                try:
                    archivo_pid.unlink()
                except OSError:
                    pass
                time.sleep(0.5)
            if not host:
                return
            entorno = dict(os.environ)
            entorno.pop("TOPOPRO_OBS_PASSWORD", None)
            if clave:
                entorno["TOPOPRO_OBS_PASSWORD"] = clave
            try:
                proceso = subprocess.Popen(
                    [str(executable), "--obs-host", str(host), "--obs-port", str(int(puerto)),
                     "--listen-port", str(int(puerto_api))],
                    cwd=str(executable.parent), creationflags=sin_ventana, env=entorno)
            except OSError:
                self.root.after(0, lambda: self.log_monitor(trf("obs_no_answer", path=OBS_BRIDGE_LOG), "ERROR"))
                return
            try:
                archivo_pid.parent.mkdir(parents=True, exist_ok=True)
                archivo_pid.write_text(str(proceso.pid), encoding="utf-8")
            except OSError:
                pass

        threading.Thread(target=trabajo, daemon=True, name=f"puente-lista{numero}").start()

    def obs_de_lista1(self):
        """'host:puerto' del OBS que usa la lista 1, o None si la lista 1 no va por OBS."""
        if not self.obs_bridge_activo():
            return None
        try:
            datos = json.loads((LANG_CONFIG_DIR / "OBS" / "obs_bridge.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            datos = {}
        if not isinstance(datos, dict):
            datos = {}
        return f"{datos.get('obs_host') or '127.0.0.1'}:{datos.get('obs_port') or 4455}"

    def verificar_obs_bridge(self):
        """Avisa en el monitor si el puente quedó atendiendo, esperando a OBS, o si
        otro programa (vMix, Engine) tiene la dirección."""
        def _verificar():
            nivel, mensaje = estado_obs_bridge(self.cfg_vmix_url)
            if self.switch_obs.get():
                self.log_monitor(mensaje, nivel)
        threading.Thread(target=_verificar, daemon=True).start()

    # --- TopoPro Redundancy (copias de la programación y motores) ---

    def abrir_redundancia(self):
        ventana = getattr(self, "ventana_redundancia", None)
        if ventana is not None and ventana.winfo_exists():
            ventana.deiconify(); ventana.lift(); ventana.focus_force()
            return
        self.ventana_redundancia = redundancia.VentanaRedundancia(self.root, self, DB_NAME, CURRENT_LANGUAGE)

    def actualizar_boton_redundancia(self):
        """Lo más urgente primero: un motor o el Espejo caído, después usar una copia."""
        boton = getattr(self, "btn_redundancia", None)
        if boton is None:
            return
        texto, fondo, letra = rtx("button"), "#2c3e50", "white"
        espejo = getattr(self, "estado_espejo_previo", None)
        if espejo is not None:
            espejo_ok, principal_ok, respaldo_ok, activo = espejo
            if not espejo_ok:
                texto, fondo = rtx("button_mirror_down"), "#c0392b"
            elif not principal_ok:
                texto, fondo = rtx("button_main_down"), "#c0392b"
            elif not respaldo_ok:
                texto, fondo = rtx("button_backup_down"), "#c0392b"
            elif activo == "respaldo":
                texto, fondo = rtx("button_on_backup"), "#d35400"
            else:
                texto, fondo = rtx("button_ok"), "#1e8449"
        if redundancia.leer_estado().get("copia_activa") and fondo != "#c0392b":
            texto, fondo, letra = rtx("button_copy"), "#f39c12", "#101419"
        boton.config(text=texto, bg=fondo, fg=letra)

    # --- TopoPro Espejo (motor principal + motor de respaldo) ---

    @staticmethod
    def comando_espejo():
        if getattr(sys, "frozen", False):
            base = Path(sys.executable).resolve().parent
            exe = next((p for p in (base / "TopoPro_Espejo.exe", base / "Redundancia" / "TopoPro_Espejo.exe") if p.is_file()), None)
            return [str(exe)] if exe else None
        script = Path(__file__).resolve().parent / "topopro_espejo.py"
        return [sys.executable, str(script)] if script.is_file() else None

    def arrancar_espejo(self):
        comando = self.comando_espejo()
        if comando is None:
            self.log_monitor(rtx("mirror_missing"), "ALERTA")
            return False
        try:
            # Como el puente de OBS: proceso aparte y sin ventana, sigue si Playout se cierra.
            subprocess.Popen(comando, cwd=str(Path(comando[-1]).parent),
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc:
            self.log_monitor(rtx("mirror_log_down", path=exc), "ERROR")
            return False
        return True

    def detener_espejo(self):
        for pid in redundancia.procesos_espejo():
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=10,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.SubprocessError):
                pass

    def activar_espejo(self, config):
        """La suite pasa a hablarle al Espejo, que reparte cada orden entre los dos motores.
        El Espejo arranca sus propios puentes de OBS: el interruptor OBS queda apagado."""
        if self.switch_obs.get():
            self.switch_obs.set(False)
            self.al_cambiar_switch_obs(False)
        self.detener_espejo()
        if not self.arrancar_espejo():
            return
        # La dirección cambia recién cuando el Espejo contesta: la primera vez Windows
        # puede tardar varios segundos en abrir el .exe y, mientras, el Playout se quedaba
        # sin motor (errores de conexión a 8100).
        self.espejo_arrancando = True

        def esperar_espejo():
            limite = time.time() + 45
            while time.time() < limite and redundancia.leer_estado_espejo() is None:
                time.sleep(0.5)
            self.root.after(0, terminar, redundancia.leer_estado_espejo() is not None)

        def terminar(listo):
            self.espejo_arrancando = False
            self.estado_espejo_previo = None
            if not listo:
                self.log_monitor(rtx("mirror_log_down", path=redundancia.DATA_DIR / "espejo.log"), "ERROR")
                return
            self.entry_url_vmix.delete(0, "end")
            self.entry_url_vmix.insert(0, redundancia.url_espejo(config))
            self.confirmar_vmix_url()
            self.log_monitor(rtx("mirror_on", p=redundancia.descripcion(config["principal"]),
                                 r=redundancia.descripcion(config["respaldo"])), "OK")
            self.actualizar_boton_redundancia()
        threading.Thread(target=esperar_espejo, daemon=True).start()

    def desactivar_espejo(self, config):
        self.detener_espejo()
        self.estado_espejo_previo = None
        self.aplicar_motor_principal(config["principal"])
        self.log_monitor(rtx("mirror_off"), "INFO")
        self.actualizar_boton_redundancia()

    def iniciar_espejo_si_corresponde(self):
        """Al abrir Playout: si el espejo estaba activo y el Espejo no está corriendo, lo arranca."""
        if redundancia.cargar_motores()["usar_respaldo"] and redundancia.leer_estado_espejo() is None:
            self.arrancar_espejo()
        self.root.after(4000, self.vigilar_espejo)

    def vigilar_espejo(self):
        """Cada 3 s: avisa en el monitor cuando se cae o vuelve un motor o el Espejo."""
        try:
            if getattr(self, "espejo_arrancando", False):
                pass  # todavía arrancando: activar_espejo avisa si no contesta
            elif redundancia.cargar_motores()["usar_respaldo"]:
                estado = redundancia.leer_estado_espejo()
                actual = (estado is not None,
                          bool(((estado or {}).get("principal") or {}).get("ok")),
                          bool(((estado or {}).get("respaldo") or {}).get("ok")),
                          (estado or {}).get("activo") or "principal")
                previo = getattr(self, "estado_espejo_previo", None) or (True, True, True, "principal")
                if actual[0] and actual[3] != previo[3]:
                    motor = rtx("backup" if actual[3] == "respaldo" else "principal").lower()
                    self.log_monitor(rtx("air_moved_log", motor=motor), "ERROR" if actual[3] == "respaldo" else "OK")
                if actual[0] != previo[0] and not actual[0]:
                    self.log_monitor(rtx("mirror_log_down", path=redundancia.DATA_DIR / "espejo.log"), "ERROR")
                elif actual[0]:
                    if actual[1] != previo[1]:
                        self.log_monitor(rtx("main_up_log" if actual[1] else "main_down_log"), "OK" if actual[1] else "ERROR")
                    if actual[2] != previo[2]:
                        self.log_monitor(rtx("backup_up_log" if actual[2] else "backup_down_log"), "OK" if actual[2] else "ALERTA")
                self.estado_espejo_previo = actual
            else:
                self.estado_espejo_previo = None
            self.actualizar_boton_redundancia()
        finally:
            self.root.after(3000, self.vigilar_espejo)

    def verificar_base_programacion(self):
        """Antes de abrir la base: si existe y está dañada, ofrece la última copia buena."""
        if not Path(DB_NAME).exists():
            return
        resumen = redundancia.resumen_db(DB_NAME)
        if resumen["ok"]:
            return
        ultima = redundancia.ultima_copia_buena()
        if ultima is None:
            self.log_monitor(rtx("db_damaged_no_copy", error=resumen["error"]), "ERROR")
            return
        if messagebox.askyesno(rtx("title"), rtx("db_damaged", error=resumen["error"], fecha=redundancia.fecha_visible(ultima))):
            try:
                resultado = redundancia.restaurar_copia(DB_NAME, ultima["id"])
                self.log_monitor(rtx("restored_file", path=resultado["danada"], fecha=redundancia.fecha_visible(ultima)), "ALERTA")
            except Exception as exc:
                self.log_monitor(rtx("restore_error", error=exc), "ERROR")

    def revisar_programacion_de_hoy(self):
        """Al abrir: avisa si se está usando una copia o si hoy quedó vacío, y hace la copia automática."""
        estado = redundancia.leer_estado()
        activa = redundancia.buscar_copia(estado["copia_activa"]) if estado.get("copia_activa") else None
        if activa:
            self.log_monitor(rtx("using_copy", fecha=redundancia.fecha_visible(activa)), "ALERTA")
        hoy = redundancia.DIAS[datetime.now().weekday()]
        resumen = redundancia.resumen_db(DB_NAME)
        if resumen["ok"] and not resumen["dias"].get(hoy):
            con_hoy = next((c for c in redundancia.listar_copias() if (c.get("dias") or {}).get(hoy)), None)
            if con_hoy:
                self.log_monitor(rtx("today_empty", fecha=redundancia.fecha_visible(con_hoy), n=con_hoy["dias"][hoy]), "ALERTA")
        self.actualizar_boton_redundancia()
        self.copia_programacion_auto("auto_inicio")

    def copia_programacion_auto(self, motivo):
        """Copia en segundo plano cuando entra una programación (sólo si cambió)."""
        if motivo != "auto_inicio":
            redundancia.programacion_nueva()
            self.actualizar_boton_redundancia()

        def trabajo():
            try:
                _info, creada = redundancia.crear_copia(DB_NAME, motivo, solo_si_cambio=True)
                if creada:
                    self.log_monitor(rtx("copy_created", motivo=rtx(motivo)), "INFO")
            except Exception as exc:
                self.log_monitor(rtx("copy_error", error=exc), "ALERTA")
        threading.Thread(target=trabajo, daemon=True).start()

    def copia_manual_programacion(self, parent=None):
        try:
            redundancia.crear_copia(DB_NAME, "manual")
            self.log_monitor(rtx("copy_created", motivo=rtx("manual")), "OK")
        except Exception as exc:
            self.log_monitor(rtx("copy_error", error=exc), "ERROR")
            messagebox.showerror(rtx("title"), rtx("copy_error", error=exc), parent=parent)

    def usar_copia_programacion(self, copia_id, parent=None, volver=False):
        """Pone la programación de una copia. Si hay algo al aire, lo busca en la
        programación nueva (mismo tipo, nombre, archivo y hora) para seguirlo."""
        firma = None
        if self.motor_encendido and self.current_item_id is not None and 0 <= self.current_loop_idx < len(self.items_playlist):
            item = self.items_playlist[self.current_loop_idx]
            firma = (str(item.get("tipo") or "").upper(), str(item.get("nombre") or ""),
                     str(item.get("path") or ""), str(item.get("hora_inicio") or ""))
        try:
            resultado = redundancia.restaurar_copia(DB_NAME, copia_id, volver=volver)
        except Exception as exc:
            self.log_monitor(rtx("restore_error", error=exc), "ERROR")
            messagebox.showerror(rtx("title"), rtx("restore_error", error=exc), parent=parent)
            return False
        self.init_database()  # una copia vieja puede no tener todas las columnas
        if firma is not None:
            dia = self.dia_motor_activo or internal_day(self.combo_filtro_dia.get())
            try:
                conn = sqlite3.connect(DB_NAME)
                fila = conn.execute(
                    "SELECT id FROM playlist WHERE (parent_id = 0 OR parent_id IS NULL) AND dia_semana = ? "
                    "AND UPPER(tipo) = ? AND nombre = ? AND path = ? AND hora_inicio = ? ORDER BY orden LIMIT 1",
                    (dia, *firma)).fetchone()
                conn.close()
                if fila:
                    self.current_item_id = fila[0]
            except sqlite3.Error:
                pass
        self.cargar_datos_desde_db()
        if firma is not None and self.current_item_id is not None:
            actual = next((x for x in self.items_playlist if x.get("id") == self.current_item_id), None)
            if actual:
                self.marcar_en_vivo(self.current_item_id, actual.get("nombre") or "")
        fecha = redundancia.fecha_visible(resultado["info"])
        if volver:
            self.log_monitor(rtx("back_done"), "OK")
        elif resultado["danada"]:
            self.log_monitor(rtx("restored_file", path=resultado["danada"], fecha=fecha), "ALERTA")
        else:
            self.log_monitor(rtx("restored", fecha=fecha), "ALERTA")
        self.actualizar_boton_redundancia()
        return True

    def aplicar_motor_principal(self, motor):
        """vMix o Engine: la suite apunta a su API. OBS: el puente atiende en esta PC
        (dirección local de vMix) y se conecta al OBS de esa IP."""
        if motor["tipo"] == "OBS":
            redundancia.configurar_puente_obs(motor)
            url = DEFAULT_VMIX_URL
        else:
            url = redundancia.url_api(motor)
        self.entry_url_vmix.delete(0, "end")
        self.entry_url_vmix.insert(0, url)
        self.confirmar_vmix_url()
        if motor["tipo"] == "OBS":
            # Se reinicia para que tome la IP nueva de OBS.
            self.detener_obs_bridge()
            self.switch_obs.set(True)
            self.al_cambiar_switch_obs(True)
        elif self.switch_obs.get():
            self.switch_obs.set(False)
            self.al_cambiar_switch_obs(False)
        self.log_monitor(rtx("principal_applied", desc=redundancia.descripcion(motor)), "OK")

    def sincronizar_dia_con_reloj(self, hoy_idx=None):
        """Al iniciar, toma también el DÍA real (no solo la hora): si hoy es
        domingo y la pantalla estaba en lunes, pasa a la lista del domingo."""
        idx = datetime.now().weekday() if hoy_idx is None else hoy_idx
        if self.combo_filtro_dia.current() == idx:
            return
        self.combo_filtro_dia.current(idx)
        self.cargar_datos_desde_db()
        self.log_monitor(trf("day_synced", day=self.combo_filtro_dia.get()), "INFO")

    @staticmethod
    def remote_config_path():
        return DATA_DIR / "Remote" / "remote_config.json"

    def remote_esta_activado(self):
        try:
            data = json.loads(self.remote_config_path().read_text(encoding="utf-8"))
            return bool(data.get("cloud_channel_code") and data.get("cloud_core_key"))
        except Exception:
            return False

    def verificar_activacion_remote(self):
        """Primer inicio: ofrece activación sin mostrar configuración privada."""
        if not self.remote_esta_activado():
            self.abrir_activacion_remote()

    def abrir_activacion_remote(self):
        existing = getattr(self, "remote_activation_window", None)
        if existing is not None and existing.winfo_exists():
            existing.lift()
            return

        lang = CURRENT_LANGUAGE
        labels = {
            "es": ("Activar TopoPro Remote", "Ingresá el código de instalación entregado por TopoPro.", "Código de instalación", "ACTIVAR", "Activando…", "Remote quedó activado correctamente.", "El código debe tener el formato TP-123456.", "El servidor rechazó la activación.", "No se pudo conectar con TopoPro Cloud. Revisá Internet."),
            "en": ("Activate TopoPro Remote", "Enter the installation code provided by TopoPro.", "Installation code", "ACTIVATE", "Activating…", "Remote was activated successfully.", "The code must use the TP-123456 format.", "The server rejected the activation.", "Could not connect to TopoPro Cloud. Check your Internet connection."),
            "pt": ("Ativar TopoPro Remote", "Digite o código de instalação fornecido pela TopoPro.", "Código de instalação", "ATIVAR", "Ativando…", "Remote foi ativado com sucesso.", "O código deve ter o formato TP-123456.", "O servidor rejeitou a ativação.", "Não foi possível conectar ao TopoPro Cloud. Verifique a Internet."),
        }
        title, help_text, code_text, activate_text, waiting_text, success_text, format_error, rejected_error, connection_error = labels.get(lang, labels["es"])
        window = tk.Toplevel(self.root)
        self.remote_activation_window = window
        window.title("TopoPro · " + title)
        window.geometry("560x370")
        window.resizable(False, False)
        window.configure(bg="#08111d")
        window.transient(self.root)
        window.grab_set()
        tk.Label(window, text="TOPOPRO / REMOTE", bg="#08111d", fg="#35d0c8", font=("Segoe UI", 11, "bold")).pack(pady=(28, 8))
        tk.Label(window, text=title, bg="#08111d", fg="white", font=("Segoe UI", 23, "bold")).pack()
        tk.Label(window, text=help_text, bg="#08111d", fg="#a9bbd1", font=("Segoe UI", 10), wraplength=470).pack(pady=(12, 18))
        tk.Label(window, text=code_text, bg="#08111d", fg="#a9bbd1", font=("Segoe UI", 9)).pack()
        code_var = tk.StringVar()
        entry = tk.Entry(window, textvariable=code_var, justify="center", bg="#132033", fg="#35d0c8", insertbackground="white", relief="flat", font=("Consolas", 22, "bold"))
        entry.pack(ipadx=25, ipady=9, padx=70, fill="x", pady=(5, 14))
        status = tk.Label(window, text="", bg="#08111d", fg="#ffcc66", font=("Segoe UI", 9), wraplength=470)
        status.pack(pady=(0, 8))
        results = queue.Queue()

        def request_activation():
            code = code_var.get().strip().upper()
            if not re.fullmatch(r"TP-[0-9]{6}", code):
                results.put((False, format_error))
                return
            try:
                cloud_url = "https://remote.eymsa.com.ar"
                response = requests.post(cloud_url + "/api/v1/core/activate", json={"installation_code": code}, timeout=(5, 15), allow_redirects=False)
                payload = response.json()
                if response.status_code != 200:
                    raise ValueError(str(payload.get("error") or rejected_error))
                config_path = self.remote_config_path()
                config_path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    current = json.loads(config_path.read_text(encoding="utf-8"))
                except Exception:
                    current = {}
                current.update({
                    "channel_name": payload["channel_name"],
                    "cloud_url": str(payload.get("cloud_url") or cloud_url).rstrip("/"),
                    "cloud_channel_code": payload["channel_code"],
                    "cloud_core_key": payload["core_key"],
                    "vmix_url": self.cfg_vmix_url or DEFAULT_VMIX_URL,
                })
                temporary = config_path.with_suffix(".tmp")
                temporary.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(temporary, config_path)
                results.put((True, success_text))
            except requests.RequestException:
                results.put((False, connection_error))
            except Exception as exc:
                results.put((False, str(exc)))

        def poll_activation():
            if not window.winfo_exists():
                return
            try:
                ok, message = results.get_nowait()
            except queue.Empty:
                window.after(100, poll_activation)
                return
            button.configure(state="normal", text=activate_text)
            status.configure(text=message, fg="#35d0c8" if ok else "#ff6b6b")
            if ok:
                self.iniciar_core_remoto()
                window.after(1400, window.destroy)

        def activate():
            button.configure(state="disabled", text=waiting_text)
            status.configure(text=waiting_text, fg="#ffcc66")
            threading.Thread(target=request_activation, daemon=True).start()
            window.after(100, poll_activation)

        button = tk.Button(window, text=activate_text, command=activate, bg="#35d0c8", fg="#061019", relief="flat", font=("Segoe UI", 10, "bold"), padx=28, pady=10)
        button.pack()
        entry.bind("<Return>", lambda _event: activate())
        entry.focus_set()

    def vincular_celular(self):
        """Solicita un código cloud sin llamadas de red en el hilo de Tk."""
        if not self.remote_esta_activado():
            self.abrir_activacion_remote()
            return
        existing = getattr(self, "remote_pair_window", None)
        if existing is not None and existing.winfo_exists():
            existing.lift()
            return
        pair_labels = {
            "es": {"window":"TopoPro · Vincular celular", "title":"Vincular celular", "generating":"Generando código…", "missing":"Falta configurar el canal y la clave de nube en el Core.", "https":"La dirección de nube debe usar HTTPS.", "unauthorized":"Canal o clave incorrectos. Revisá la configuración del Core.", "blocked":"Acceso bloqueado. Revisá las reglas de Cloudflare.", "update":"Actualizá TopoPro Cloud a V0.1.1 o posterior.", "http":"El servidor respondió HTTP {code}", "ready":"Ingresá este código en TopoPro Remote.\nWi-Fi o datos móviles · Vence en 15 minutos · Un solo uso."},
            "en": {"window":"TopoPro · Link phone", "title":"Link phone", "generating":"Generating code…", "missing":"The cloud channel and key are missing from Core configuration.", "https":"The cloud address must use HTTPS.", "unauthorized":"Incorrect channel or key. Check Core configuration.", "blocked":"Access blocked. Check Cloudflare rules.", "update":"Update TopoPro Cloud to V0.1.1 or later.", "http":"The server returned HTTP {code}", "ready":"Enter this code in TopoPro Remote.\nWi-Fi or mobile data · Expires in 15 minutes · One-time use."},
            "pt": {"window":"TopoPro · Vincular celular", "title":"Vincular celular", "generating":"Gerando código…", "missing":"Faltam o canal e a chave da nuvem na configuração do Core.", "https":"O endereço da nuvem deve usar HTTPS.", "unauthorized":"Canal ou chave incorretos. Verifique a configuração do Core.", "blocked":"Acesso bloqueado. Verifique as regras do Cloudflare.", "update":"Atualize o TopoPro Cloud para V0.1.1 ou posterior.", "http":"O servidor respondeu HTTP {code}", "ready":"Digite este código no TopoPro Remote.\nWi-Fi ou dados móveis · Expira em 15 minutos · Uso único."},
        }
        pair_text = pair_labels.get(CURRENT_LANGUAGE, pair_labels["es"])
        window = tk.Toplevel(self.root)
        self.remote_pair_window = window
        window.title(pair_text["window"])
        window.geometry("550x440")
        window.configure(bg="#08111d")
        tk.Label(window, text="TOPOPRO / REMOTE", bg="#08111d", fg="#35d0c8", font=("Segoe UI", 11, "bold")).pack(pady=(25, 10))
        tk.Label(window, text=pair_text["title"], bg="#08111d", fg="white", font=("Segoe UI", 23, "bold")).pack()
        description = tk.Label(window, text=pair_text["generating"], bg="#08111d", fg="#a9bbd1", wraplength=490)
        description.pack(pady=12)
        tk.Label(window, text="INTERNET", bg="#08111d", fg="#a9bbd1", font=("Segoe UI", 9, "bold")).pack()
        code_label = tk.Label(window, text="…", bg="#132033", fg="#35d0c8", font=("Consolas", 32, "bold"), padx=25, pady=10)
        code_label.pack()
        # La app elige "Red local" o "Internet": cada modo se vincula con su propio código.
        tk.Label(window, text="RED LOCAL (misma Wi-Fi)", bg="#08111d", fg="#a9bbd1", font=("Segoe UI", 9, "bold")).pack(pady=(14, 0))
        local_label = tk.Label(window, text="…", bg="#132033", fg="#f5a623", font=("Consolas", 26, "bold"), padx=25, pady=8)
        local_label.pack()
        # Avisos de las 4 listas (detenida, mezclador desconectado, reemplazo de Director).
        avisos_var = tk.BooleanVar(value=alertas.activas())

        def cambiar_avisos():
            try:
                alertas.activar(avisos_var.get())
            except OSError:
                pass

        tk.Checkbutton(window, text=tr("phone_alerts"), variable=avisos_var, command=cambiar_avisos,
                       bg="#08111d", fg="white", selectcolor="#132033", activebackground="#08111d",
                       activeforeground="white", font=("Segoe UI", 10, "bold")).pack(pady=(14, 0))
        window.geometry("550x480")
        local_results = queue.Queue()

        def request_local_code():
            try:
                runtime = json.loads((DATA_DIR / "Remote" / "core_runtime.json").read_text(encoding="utf-8"))
                port = int(runtime.get("port") or 8765)
                response = requests.post(f"http://127.0.0.1:{port}/api/v1/pair/start", json={}, timeout=(2, 5))
                code = str(response.json().get("code", "")) if response.status_code == 200 else ""
                local_results.put(code if re.fullmatch(r"[0-9]{6}", code) else "Core sin respuesta")
            except Exception:
                local_results.put("Core sin respuesta")

        def poll_local():
            if not window.winfo_exists():
                return
            try:
                value = local_results.get_nowait()
            except queue.Empty:
                window.after(100, poll_local)
                return
            local_label.configure(text=value, font=("Consolas", 26 if value.isdigit() else 13, "bold"))

        threading.Thread(target=request_local_code, daemon=True).start()
        window.after(100, poll_local)
        results = queue.Queue()

        def request_code():
            try:
                config_path = DATA_DIR / "Remote" / "remote_config.json"
                config = json.loads(config_path.read_text(encoding="utf-8"))
                channel = config.get("cloud_channel_code", "")
                key = config.get("cloud_core_key", "")
                url = str(config.get("cloud_url") or "https://remote.eymsa.com.ar").rstrip("/")
                if not channel or not key:
                    raise ValueError(pair_text["missing"])
                if not url.startswith("https://"):
                    raise ValueError(pair_text["https"])
                response = requests.post(url + "/api/v1/core/pair/start", json={"channel_code": channel}, headers={"X-TopoPro-Core-Key": key}, timeout=(5, 12), allow_redirects=False)
                errors = {401: pair_text["unauthorized"], 403: pair_text["blocked"], 404: pair_text["update"]}
                if response.status_code != 200:
                    raise ValueError(errors.get(response.status_code, pair_text["http"].format(code=response.status_code)))
                code = str(response.json().get("code", ""))
                if not re.fullmatch(r"[0-9]{6}", code):
                    raise ValueError("El servidor no devolvió un código válido.")
                results.put((code, pair_text["ready"]))
            except FileNotFoundError:
                results.put(("ERROR", "No se encontró la configuración del Core. Configurá primero la nube."))
            except ValueError as exc:
                results.put(("ERROR", str(exc)))
            except Exception:
                results.put(("ERROR", "No se pudo contactar al servidor. Revisá Internet y la configuración del Core."))

        def poll_result():
            if not window.winfo_exists():
                return
            try:
                code, message = results.get_nowait()
            except queue.Empty:
                window.after(100, poll_result)
                return
            code_label.configure(text=code)
            description.configure(text=message)

        threading.Thread(target=request_code, daemon=True).start()
        window.after(100, poll_result)

    def abrir_monitor(self):
        """Abre el monitor profesional de actividad sin detener el playout."""
        if self.ventana_monitor is not None and self.ventana_monitor.winfo_exists():
            self.ventana_monitor.deiconify()
            self.ventana_monitor.lift()
            return

        self.ventana_monitor = tk.Toplevel(self.root)
        self.ventana_monitor.title(tr("monitor_window_title"))
        self.ventana_monitor.geometry("980x460")
        self.ventana_monitor.minsize(700, 300)
        self.ventana_monitor.configure(bg="#11141a")
        self.ventana_monitor.protocol("WM_DELETE_WINDOW", self.cerrar_monitor)

        barra = tk.Frame(self.ventana_monitor, bg="#1a1f2c")
        barra.pack(fill="x")

        tk.Label(
            barra, text=tr("monitor_title"), fg="#00e676", bg="#1a1f2c",
            font=("Segoe UI", 12, "bold")
        ).pack(side="left", padx=12, pady=10)

        self.lbl_estado_monitor = tk.Label(
            barra, text=tr("monitor_active"), fg="#00e676", bg="#1a1f2c",
            font=("Segoe UI", 9, "bold")
        )
        self.lbl_estado_monitor.pack(side="left", padx=10)

        tk.Button(
            barra, text=tr("monitor_save"), bg="#2980b9", fg="white", bd=0,
            padx=12, pady=5, command=self.guardar_monitor
        ).pack(side="right", padx=6, pady=7)

        tk.Button(
            barra, text=tr("monitor_clear"), bg="#c0392b", fg="white", bd=0,
            padx=12, pady=5, command=self.limpiar_monitor
        ).pack(side="right", padx=6, pady=7)

        contenedor = tk.Frame(self.ventana_monitor, bg="#11141a")
        contenedor.pack(fill="both", expand=True, padx=10, pady=10)

        scroll = tk.Scrollbar(contenedor)
        scroll.pack(side="right", fill="y")

        self.txt_monitor = tk.Text(
            contenedor, bg="#0b0e13", fg="#dfe6e9", insertbackground="white",
            font=("Consolas", 10), wrap="word", bd=0,
            yscrollcommand=scroll.set, state="disabled"
        )
        self.txt_monitor.pack(side="left", fill="both", expand=True)
        scroll.config(command=self.txt_monitor.yview)

        self.txt_monitor.tag_configure("INFO", foreground="#74b9ff")
        self.txt_monitor.tag_configure("OK", foreground="#00e676")
        self.txt_monitor.tag_configure("ALERTA", foreground="#f1c40f")
        self.txt_monitor.tag_configure("ERROR", foreground="#ff5252")

        for fecha, nivel, mensaje in self.log_monitor_buffer:
            self._insertar_monitor(fecha, nivel, mensaje)

        self.log_monitor(tr("monitor_started"), "OK", imprimir=False)

    def cerrar_monitor(self):
        """Oculta el monitor; el registro continúa guardándose en memoria."""
        if self.ventana_monitor is not None and self.ventana_monitor.winfo_exists():
            self.ventana_monitor.withdraw()

    def log_monitor(self, mensaje, nivel="INFO", imprimir=True):
        """Registra un evento de forma segura desde cualquier hilo."""
        nivel = str(nivel).upper()
        if nivel not in ("INFO", "OK", "ALERTA", "ERROR"):
            nivel = "INFO"
        fecha = datetime.now().strftime("%H:%M:%S")
        mensaje = str(mensaje)

        self.log_monitor_buffer.append((fecha, nivel, mensaje))
        if len(self.log_monitor_buffer) > self.max_lineas_monitor:
            self.log_monitor_buffer = self.log_monitor_buffer[-self.max_lineas_monitor:]

        if imprimir:
            print(mensaje)

        try:
            self.root.after(0, self._insertar_monitor, fecha, nivel, mensaje)
        except Exception:
            pass

    def _insertar_monitor(self, fecha, nivel, mensaje):
        if self.txt_monitor is None or not self.txt_monitor.winfo_exists():
            return
        self.txt_monitor.config(state="normal")
        nivel_visible = tr("level_alert") if nivel == "ALERTA" else nivel
        self.txt_monitor.insert("end", f"[{fecha}] [{nivel_visible}] {mensaje}\n", nivel)
        self.txt_monitor.see("end")
        self.txt_monitor.config(state="disabled")

    def limpiar_monitor(self):
        self.log_monitor_buffer.clear()
        if self.txt_monitor is not None and self.txt_monitor.winfo_exists():
            self.txt_monitor.config(state="normal")
            self.txt_monitor.delete("1.0", "end")
            self.txt_monitor.config(state="disabled")

    def guardar_monitor(self):
        archivo = filedialog.asksaveasfilename(
            parent=self.ventana_monitor, title=tr("monitor_save_title"),
            defaultextension=".txt", filetypes=[(tr("text_file"), "*.txt")]
        )
        if not archivo:
            return
        try:
            with open(archivo, "w", encoding="utf-8") as f:
                for fecha, nivel, mensaje in self.log_monitor_buffer:
                    f.write(f"[{fecha}] [{nivel}] {mensaje}\n")
            messagebox.showinfo("Monitor", tr("monitor_saved"), parent=self.ventana_monitor)
        except Exception as e:
            messagebox.showerror("Monitor", trf("monitor_save_error", error=e), parent=self.ventana_monitor)

    def confirmar_vmix_url(self, _event=None):
        """El operador terminó de escribir la dirección de vMix: se usa y se guarda
        para que Schedule y Titles tomen la misma sin cargarla a mano."""
        self.actualizar_config_desde_ui()
        if not vmix_url_valida(self.cfg_vmix_url):
            self.log_monitor(trf("vmix_url_bad", url=self.cfg_vmix_url), "ERROR")
            return
        anterior = leer_vmix_url_suite()
        try:
            guardar_vmix_url_suite(self.cfg_vmix_url)
        except Exception as e:
            self.log_monitor(trf("config_update_error", error=e), "ERROR")
            return
        # El puente lee la URL al arrancar: si cambió, se reinicia para atender en la nueva.
        if self.switch_obs.get() and anterior != self.cfg_vmix_url:
            self.detener_obs_bridge()
            if self.iniciar_obs_bridge(forzar=True):
                self.log_monitor(tr("obs_restarted"), "OK")

    def actualizar_config_desde_ui(self):
        try:
            self.cfg_vmix_url = self.entry_url_vmix.get().strip()
            self.cfg_combo_inputs_val = self.combo_inputs.get().strip()
            self.cfg_dia_actual = internal_day(self.combo_filtro_dia.get())
        except Exception as e:
            self.log_monitor(trf("config_update_error", error=e), "ERROR")

    def resolver_input(self, nombre_buscado):
        """
        Resuelve nombres guardados por Schedule como:
            3 - Title 9- Spout Grey.gtzip
        contra el input real de vMix:
            Title 9- Spout Grey.gtzip
        """
        if not nombre_buscado:
            return ""

        original = str(nombre_buscado).strip()
        limpio = re.sub(r"^\s*\d+\s*-\s*", "", original).strip()

        try:
            r = requests.get(self.cfg_vmix_url, timeout=2)
            if r.status_code == 200:
                root_xml = ET.fromstring(r.content)
                target_full = limpio.lower()
                target_no_ext = os.path.splitext(limpio)[0].lower().strip()

                for input_node in root_xml.findall(".//input"):
                    title_attr = input_node.get("title", "").strip()
                    short_title = input_node.get("shortTitle", "").strip()
                    key = input_node.get("key", "").strip()
                    number = input_node.get("number", "").strip()

                    candidates = {
                        title_attr.lower(),
                        os.path.splitext(title_attr)[0].lower(),
                        short_title.lower(),
                        os.path.splitext(short_title)[0].lower(),
                        key.lower(),
                        number.lower(),
                    }

                    if target_full in candidates or target_no_ext in candidates:
                        return key or number or title_attr

                for input_node in root_xml.findall(".//input"):
                    title_attr = input_node.get("title", "").strip()
                    title_lower = title_attr.lower()
                    title_no_ext = os.path.splitext(title_attr)[0].lower()

                    if (
                        target_no_ext
                        and (
                            target_no_ext in title_lower
                            or target_no_ext in title_no_ext
                            or title_no_ext in target_no_ext
                        )
                    ):
                        return (
                            input_node.get("key")
                            or input_node.get("number")
                            or title_attr
                        )

        except Exception as exc:
            self.log_monitor(
                trf("input_resolve_error", original=original, error=exc),
                "ERROR"
            )

        return limpio


    def init_database(self):
        conn = sqlite3.connect(DB_NAME)
        conn.execute('''CREATE TABLE IF NOT EXISTS playlist (
            id INTEGER PRIMARY KEY AUTOINCREMENT, 
            tipo TEXT, 
            nombre TEXT, 
            path TEXT, 
            duracion INTEGER, 
            seek INTEGER, 
            parent_id INTEGER DEFAULT 0, 
            dia_semana TEXT, 
            orden INTEGER DEFAULT 0,
            hora_inicio TEXT DEFAULT ''
        )''')
        # Listas 2-4 (la 1 es la tabla playlist): aparte, así el Director, el
        # Espejo y todo lo que lee la grilla principal no las mezcla.
        conn.execute('''CREATE TABLE IF NOT EXISTS playlist_listas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lista INTEGER, dia_semana TEXT, orden INTEGER,
            tipo TEXT, nombre TEXT, path TEXT, duracion INTEGER, seek INTEGER,
            hora_inicio TEXT DEFAULT '', vmix_input TEXT DEFAULT ''
        )''')
        conn.execute('CREATE TABLE IF NOT EXISTS excel_rutas (dia TEXT PRIMARY KEY, ruta_excel TEXT)')
        conn.execute('CREATE TABLE IF NOT EXISTS configuracion (clave TEXT PRIMARY KEY, valor TEXT)')
        
        columnas_a_agregar = ['parent_id', 'dia_semana', 'orden', 'headline', 'description', 'hora_inicio', 'overlay', 'subtask_json', 'transicion', 'transicion_ms']
        for col in columnas_a_agregar:
            try:
                tipo_col = 'TEXT' if col in ['headline', 'description', 'dia_semana', 'hora_inicio', 'subtask_json', 'transicion'] else 'INTEGER'
                conn.execute(f'ALTER TABLE playlist ADD COLUMN {col} {tipo_col}')
            except sqlite3.OperationalError:
                pass 

        cursor = conn.cursor()
        rows = cursor.execute("SELECT id FROM playlist ORDER BY id").fetchall()
        for idx, (r_id,) in enumerate(rows):
            cursor.execute("UPDATE playlist SET orden = ? WHERE id = ? AND (orden = 0 OR orden IS NULL)", (idx + 1, r_id))
        
        conn.execute("UPDATE playlist SET dia_semana = 'Lunes' WHERE dia_semana IS NULL OR dia_semana = ''")
        conn.commit(); conn.close()
        self.cargar_config_overlays_tanda()

    def cargar_config_overlays_tanda(self):
        try:
            conn = sqlite3.connect(DB_NAME)
            for numero in range(2, 9):
                row = conn.execute("SELECT valor FROM configuracion WHERE clave = ?", (f"overlay_{numero}_post_tanda",)).fetchone()
                if row:
                    self.overlay_post_tanda[numero] = str(row[0]).upper() == "ON"
            conn.close()
        except Exception as e:
            self.log_monitor(trf("overlay_config_loaded_error", error=e), "ERROR")

    def guardar_config_overlays_tanda(self):
        try:
            conn = sqlite3.connect(DB_NAME)
            for numero in range(2, 9):
                valor = "ON" if self.overlay_post_tanda.get(numero, False) else "OFF"
                conn.execute("INSERT OR REPLACE INTO configuracion (clave, valor) VALUES (?, ?)", (f"overlay_{numero}_post_tanda", valor))
            conn.commit(); conn.close()
            self.log_monitor(tr("overlay_config_saved"), "OK")
        except Exception as e:
            self.log_monitor(trf("overlay_config_save_error", error=e), "ERROR")

    def abrir_config_overlays_tanda(self):
        win = tk.Toplevel(self.root)
        win.title(tr("x_overlays_after_title"))
        win.geometry("520x590")
        win.resizable(False, False)
        win.configure(bg="#1a1f2c")
        win.transient(self.root); win.grab_set()
        tk.Label(win, text=tr("x_overlays_after_head"), fg="#00e676", bg="#1a1f2c", font=("Segoe UI", 13, "bold")).pack(pady=(18, 6))
        tk.Label(win, text=tr("x_overlays_after_hint"), fg="white", bg="#1a1f2c", font=("Segoe UI", 9)).pack(pady=(0, 14))
        variables, botones = {}, {}
        def actualizar_boton(numero):
            activo = variables[numero].get(); boton = botones[numero]
            if activo: boton.config(text="●      ON", bg="#2ecc71", fg="#11141a", activebackground="#27ae60")
            else: boton.config(text="OFF      ●", bg="#5d6d7e", fg="white", activebackground="#4b5b6b")
        def alternar(numero):
            variables[numero].set(not variables[numero].get()); actualizar_boton(numero)
        for numero in range(2, 9):
            fila = tk.Frame(win, bg="#1a1f2c"); fila.pack(fill="x", padx=65, pady=7)
            tk.Label(fila, text=f"Overlay {numero}:", fg="white", bg="#1a1f2c", font=("Segoe UI", 11, "bold"), width=14, anchor="w").pack(side="left")
            variables[numero] = tk.BooleanVar(value=self.overlay_post_tanda.get(numero, False))
            boton = tk.Button(fila, width=13, bd=0, relief="flat", cursor="hand2", font=("Segoe UI", 10, "bold"), command=lambda n=numero: alternar(n))
            boton.pack(side="right", ipady=5); botones[numero] = boton; actualizar_boton(numero)
        def aplicar():
            for numero, var in variables.items(): self.overlay_post_tanda[numero] = bool(var.get())
            self.guardar_config_overlays_tanda(); win.destroy()
        tk.Button(win, text=tr("x_save"), bg="#2ecc71", fg="#11141a", bd=0, font=("Segoe UI", 10, "bold"), padx=28, pady=9, command=aplicar).pack(pady=20)

    def obtener_ruta_vmix(self, ruta_local):
        if not ruta_local: return ""
        # vMix/Engine/OBS en esta PC: D:\...; en otra PC: \\IP\compartida\...
        return ruta_para(ruta_local, getattr(self, "cfg_vmix_url", "") or "")

    def abrir_topopro_titles(self):
        """Abre TopoPro - Titles. Si ya está abierto (aunque sea en la bandeja),
        el propio Titles trae su ventana al frente en vez de abrirse dos veces."""
        base = os.path.dirname(
            sys.executable if getattr(sys, "frozen", False)
            else os.path.abspath(__file__)
        )
        candidates = [
            os.path.join(base, "TopoPro_Titles.exe"),
            os.path.join(base, "TopoPro Titles.exe"),
            os.path.join(base, "TopoPro_Titles.py"),
        ]
        target = next(
            (path for path in candidates if os.path.exists(path)),
            None
        )
        if target is None:
            messagebox.showerror(
                tr("x_titles_missing"),
                tr("x_titles_missing_msg")
            )
            return
        try:
            command = [sys.executable, target] if target.lower().endswith(".py") else [target]
            subprocess.Popen(command, cwd=base)
        except Exception as e:
            messagebox.showerror("TopoPro - Titles", trf("x_open_failed", error=e))

    def abrir_topopro_switch(self):
        """Abre una sola instancia de TopoPro - Switch."""
        if (
            self.switch_process is not None
            and self.switch_process.poll() is None
        ):
            messagebox.showinfo(
                tr("x_switch_open"),
                tr("x_switch_open_msg")
            )
            return

        base = os.path.dirname(
            sys.executable if getattr(sys, "frozen", False)
            else os.path.abspath(__file__)
        )

        candidates = [
            os.path.join(base, "TopoPro Switch.exe"),
            os.path.join(base, "TopoPro - Switch.exe"),
            os.path.join(base, "TopoPro_Switch.exe"),
            os.path.join(base, "TopoProSwitch.exe"),
            os.path.join(base, "TopoPro_Switch_V0_1.py"),
        ]

        target = next(
            (path for path in candidates if os.path.exists(path)),
            None
        )

        if target is None:
            messagebox.showerror(
                tr("x_switch_missing"),
                tr("x_switch_missing_msg")
            )
            return

        try:
            if target.lower().endswith(".py"):
                command = [sys.executable, target]
            else:
                command = [target]

            self.switch_process = subprocess.Popen(
                command,
                cwd=base
            )

            self.log_monitor(
                trf("switch_opened", target=target),
                "OK"
            )

        except Exception as exc:
            messagebox.showerror(
                tr("x_switch_failed"),
                str(exc)
            )

    def abrir_topopro_schedule(self):
        """Abre una sola instancia de TopoPro Schedule."""
        # Si el proceso iniciado desde Playout sigue activo, no abre otro.
        if (
            self.schedule_process is not None
            and self.schedule_process.poll() is None
        ):
            messagebox.showinfo(
                tr("x_schedule_open"),
                tr("x_schedule_open_msg")
            )
            self.log_monitor(
                tr("schedule_already_open"),
                "ALERTA"
            )
            return

        # Si el proceso anterior terminó, liberar la referencia.
        self.schedule_process = None

        base = app_base_dir()

        candidates = [
            os.path.join(base, name)
            for name in SCHEDULE_SCRIPT_NAMES
        ]
        candidates.extend([
            os.path.join(base, "TopoPro Schedule.exe"),
            os.path.join(base, "TopoPro - Schedule.exe"),
            os.path.join(base, "TopoPro_Schedule_V5_7_FIX_SUBTAREAS.exe"),
            os.path.join(base, "TopoPro_Schedule_V5_6_SINCRONIZADO.exe"),
            os.path.join(base, "TopoPro_Schedule_V5.exe"),
            os.path.join(base, "TopoPro_Schedule.exe"),
        ])

        target = next(
            (path for path in candidates if os.path.exists(path)),
            None
        )

        if not target:
            messagebox.showerror(
                tr("x_schedule_missing"),
                tr("x_schedule_missing_msg")
            )
            return

        try:
            if target.lower().endswith(".py"):
                self.schedule_process = subprocess.Popen(
                    [sys.executable, target],
                    cwd=base
                )
            else:
                self.schedule_process = subprocess.Popen(
                    [target],
                    cwd=base
                )

            self.log_monitor(
                trf("schedule_opened", target=target),
                "OK"
            )
        except Exception as exc:
            self.schedule_process = None
            messagebox.showerror(
                tr("x_schedule_failed"),
                str(exc)
            )


    def revisar_schedule_proximo(self):
        """Muestra el próximo Schedule sin reemplazar el activo."""
        if not os.path.exists(self.schedule_next_path):
            self.schedule_next_last_mtime = None
            self.next_activation_date = None
            self.lbl_schedule_next.config(
                text=tr("next_not_loaded"),
                fg="#8e7cc3"
            )
            return

        try:
            mtime = os.path.getmtime(self.schedule_next_path)
            self.schedule_next_last_mtime = mtime

            with open(self.schedule_next_path, "r", encoding="utf-8") as fh:
                payload = json.load(fh)

            activation_raw = payload.get("activation_date")
            activation = datetime.strptime(
                str(activation_raw),
                "%Y-%m-%d"
            ).date()
            self.next_activation_date = activation

            self.lbl_schedule_next.config(
                text=trf("next_ready", date=activation.strftime('%d/%m/%Y')) + self.texto_cola_semanas(),
                fg="#d16cff"
            )

            if datetime.now().date() >= activation:
                self.activar_schedule_proximo()

        except Exception as exc:
            self.lbl_schedule_next.config(
                text=tr("next_error"),
                fg="#e74c3c"
            )
            self.log_monitor(
                trf("next_schedule_error", error=exc),
                "ERROR"
            )

    def texto_cola_semanas(self):
        contador = 0
        for posicion in range(2, 9):
            if not os.path.exists(queue_sync_file(posicion)):
                break
            contador += 1
        return trf("queue_suffix", n=contador) if contador else ""

    def activar_schedule_proximo(self):
        """Activa automáticamente la próxima semana al llegar el lunes."""
        if not os.path.exists(self.schedule_next_path):
            return

        try:
            temporary = self.schedule_live_path + ".tmp"

            with open(self.schedule_next_path, "rb") as source:
                content = source.read()

            with open(temporary, "wb") as target:
                target.write(content)
                target.flush()
                os.fsync(target.fileno())

            os.replace(temporary, self.schedule_live_path)
            os.remove(self.schedule_next_path)

            movidas = shift_schedule_queue()
            if movidas:
                self.log_monitor(
                    trf("queue_shifted", n=movidas),
                    "OK"
                )

            self.schedule_last_mtime = os.path.getmtime(
                self.schedule_live_path
            )
            self.schedule_next_last_mtime = None
            self.next_activation_date = None

            self.lbl_schedule_next.config(
                text=tr("next_activated"),
                fg="#00e676"
            )

            self.importar_schedule_compartido(
                reason=tr("reason_sunday_activation")
            )

            self.log_monitor(
                tr("next_week_activated"),
                "OK"
            )

        except Exception as exc:
            self.log_monitor(
                trf("next_week_activation_failed", error=exc),
                "ERROR"
            )

    def verificar_schedule_compartido(self):
        """
        Solo sincroniza cuando Schedule guarda.
        También controla la activación de la próxima semana.
        """
        try:
            if os.path.exists(self.schedule_next_path):
                next_mtime = os.path.getmtime(self.schedule_next_path)
                if (
                    self.schedule_next_last_mtime is None
                    or next_mtime > self.schedule_next_last_mtime + 0.0001
                ):
                    self.revisar_schedule_proximo()
                elif (
                    self.next_activation_date is not None
                    and datetime.now().date() >= self.next_activation_date
                ):
                    self.activar_schedule_proximo()
            elif self.schedule_next_last_mtime is not None:
                self.revisar_schedule_proximo()

            if os.path.exists(self.schedule_live_path):
                mtime = os.path.getmtime(self.schedule_live_path)

                if self.schedule_last_mtime is None:
                    # Primera detección: además de registrar el archivo,
                    # importarlo inmediatamente. Antes solo mostraba
                    # "archivo detectado" y no cargaba la programación.
                    self.schedule_last_mtime = mtime
                    self.importar_schedule_compartido(
                        reason=tr("reason_first_detection_or_save")
                    )
                elif mtime > self.schedule_last_mtime + 0.0001:
                    self.schedule_last_mtime = mtime
                    self.importar_schedule_compartido(
                        reason=tr("reason_schedule_saved")
                    )

        except Exception as exc:
            self.log_monitor(
                trf("schedule_watch_error", error=exc),
                "ERROR"
            )
        finally:
            self.root.after(1000, self.verificar_schedule_compartido)

    def clave_runtime_subtask(self, sub):
        """Clave estable aunque Schedule regenere los IDs al publicar."""
        return (
            str(sub.get("accion") or sub.get("tipo") or "").upper(),
            str(sub.get("input") or sub.get("path") or sub.get("nombre") or ""),
            int(sub.get("overlay") or 0),
            int(sub.get("seek") or 0),
            int(sub.get("duracion") or 0),
            str(sub.get("selected_name") or ""),
            str(sub.get("value") or ""),
            str(sub.get("selected_name_2") or ""),
            str(sub.get("value_2") or ""),
        )

    def segundos_transcurridos_evento_actual(self):
        if self.current_item_started_monotonic is None:
            return max(0, int(self.current_item_atraso_base or 0))
        return max(
            0,
            int(self.current_item_atraso_base or 0)
            + int(time.monotonic() - self.current_item_started_monotonic)
        )

    def recuperar_subtasks_evento_actual(self, item_actualizado):
        """
        Reconstruye el estado de subtareas sin repetir las vencidas.
        Las futuras quedan pendientes y las que todavía están activas se
        restauran inmediatamente, enviando primero SET_TEXT y luego Overlay IN.
        """
        if not self.motor_encendido or self.esperando_inicio_programado:
            return

        transcurrido = self.segundos_transcurridos_evento_actual()
        nuevas = self.obtener_subtasks_efectivas(
            item_actualizado,
            self.current_loop_idx
        )

        # La lista local del loop principal apunta a este mismo objeto.
        if self.current_subtasks_runtime is None:
            self.current_subtasks_runtime = []
        self.current_subtasks_runtime[:] = nuevas

        activas = []
        textos_activos = []

        # Detectar overlays que están dentro de su ventana para asociarles
        # sus SET_TEXT del mismo inicio/input/overlay.
        ventanas_overlay = set()
        for sub in nuevas:
            accion = str(sub.get("accion") or sub.get("tipo") or "").upper()
            seek = max(0, int(sub.get("seek") or 0))
            duracion = max(0, int(sub.get("duracion") or 0))
            persistente = bool(sub.get("persistente") or sub.get("repetir_en_cada_bloque"))
            vigente = transcurrido >= seek and (persistente or duracion <= 0 or transcurrido < seek + duracion)
            if accion == "MOSTRAR_EN_OVERLAY" and vigente:
                ventanas_overlay.add((
                    seek,
                    str(sub.get("input") or sub.get("path") or ""),
                    int(sub.get("overlay") or 0),
                ))

        for sub in nuevas:
            accion = str(sub.get("accion") or sub.get("tipo") or "").upper()
            seek = max(0, int(sub.get("seek") or 0))
            duracion = max(0, int(sub.get("duracion") or 0))
            fin = seek + duracion
            persistente = bool(sub.get("persistente") or sub.get("repetir_en_cada_bloque"))
            clave = self.clave_runtime_subtask(sub)
            sub.pop("_duracion_restante", None)

            if transcurrido < seek:
                sub["ejecutada"] = False
                self.root.after(0, self.marcar_subtask_estado, sub["id"], "subtask_normal")
                continue

            set_text_asociado = (
                accion == "SET_TEXT"
                and (
                    seek,
                    str(sub.get("input") or sub.get("path") or ""),
                    int(sub.get("overlay") or 0),
                ) in ventanas_overlay
            )

            vigente = (
                persistente
                or set_text_asociado
                or (duracion > 0 and transcurrido < fin)
            )

            if not vigente:
                sub["ejecutada"] = True
                self.root.after(0, self.marcar_subtask_estado, sub["id"], "subtask_hecha")
                continue

            if clave in self.current_subtasks_recovered:
                sub["ejecutada"] = True
                continue

            sub["ejecutada"] = True
            if duracion > 0 and not persistente:
                sub["_duracion_restante"] = max(1, fin - transcurrido)

            if accion == "SET_TEXT":
                textos_activos.append(sub)
            else:
                activas.append(sub)
            self.current_subtasks_recovered.add(clave)

        # Siempre mandar textos antes de encender el overlay.
        for sub in textos_activos + activas:
            self.root.after(0, self.marcar_subtask_estado, sub["id"], "subtask_activa")
            self.lanzar_titulo_subtask(sub, item_actualizado.get("nombre") or "")
            self.log_monitor(
                trf("recovery_subtask_restored", accion=sub.get('accion') or sub.get('tipo'), segundos=transcurrido),
                "INFO"
            )

        self.log_monitor(
            trf("recovery_current_event", nombre=item_actualizado.get('nombre') or '', transcurrido=seconds_to_hms(transcurrido) if 'seconds_to_hms' in globals() else transcurrido),
            "OK"
        )

    def importar_schedule_compartido(self, silent=False, reason=None):
        if reason is None:
            reason = tr("reason_schedule_saved")
        if self.schedule_sync_in_progress:
            return

        self.schedule_sync_in_progress = True

        # Guardar qué contenido está realmente al aire antes de reemplazar IDs.
        active_signature = None
        active_item_runtime = None
        if (
            self.motor_encendido
            and self.current_item_id is not None
            and 0 <= self.current_loop_idx < len(self.items_playlist)
        ):
            active_item = self.items_playlist[self.current_loop_idx]
            active_item_runtime = active_item
            active_signature = (
                str(active_item.get("tipo") or "").upper(),
                str(active_item.get("nombre") or ""),
                str(active_item.get("path") or ""),
                str(active_item.get("hora_inicio") or ""),
            )

        new_active_id = None

        try:
            with open(self.schedule_live_path, "r", encoding="utf-8") as fh:
                payload = json.load(fh)

            if payload.get("format") != "topopro-schedule":
                raise ValueError("Formato de Schedule inválido")

            days = payload.get("days") or {}
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()

            cursor.execute("BEGIN")

            # Schedule pasa a ser la fuente completa de la semana.
            cursor.execute("DELETE FROM playlist")

            for day_name, rows in days.items():
                parent_order = 0

                for row in rows or []:
                    parent_order += 1

                    tipo = str(row.get("tipo") or "PELICULA").upper()
                    nombre = str(row.get("nombre") or "Sin nombre")
                    path = str(row.get("path") or "")
                    duracion = max(1, int(row.get("duracion") or 1))
                    seek = max(0, int(row.get("seek") or 0))
                    hora_inicio = str(row.get("hora_inicio") or "00:00:00")
                    vmix_input = str(row.get("vmix_input") or "")

                    # En Playout los VIVO se resuelven por nombre/input.
                    if tipo == "VIVO" and vmix_input:
                        nombre_db = vmix_input
                    else:
                        nombre_db = nombre

                    transicion, transicion_ms = normalizar_transicion(
                        row.get("transicion"), row.get("transicion_ms")
                    )

                    cursor.execute(
                        """INSERT INTO playlist
                        (tipo, nombre, path, duracion, seek, parent_id,
                         dia_semana, orden, headline, description,
                         hora_inicio, overlay, subtask_json,
                         transicion, transicion_ms)
                        VALUES (?, ?, ?, ?, ?, 0, ?, ?, '', '', ?, 0, '', ?, ?)""",
                        (
                            tipo,
                            nombre_db,
                            path,
                            duracion,
                            seek,
                            day_name,
                            parent_order,
                            hora_inicio,
                            transicion,
                            transicion_ms,
                        )
                    )
                    parent_id = cursor.lastrowid

                    if active_signature is not None:
                        candidate_signature = (
                            tipo,
                            nombre_db,
                            path,
                            hora_inicio,
                        )
                        if candidate_signature == active_signature:
                            new_active_id = parent_id

                    for child_order, sub in enumerate(
                        row.get("subtasks") or [],
                        start=1
                    ):
                        action = str(
                            sub.get("accion")
                            or sub.get("tipo")
                            or ""
                        ).upper()

                        # Se guarda como subtarea genérica exacta.
                        sub_copy = dict(sub)
                        sub_copy["accion"] = action
                        sub_copy["tipo"] = "SCHEDULE"
                        sub_json = json.dumps(
                            sub_copy,
                            ensure_ascii=False
                        )

                        child_name = {
                            "MOSTRAR_EN_OVERLAY": "Overlay ON",
                            "SET_TEXT": "Set Text",
                            "GRABAR": tr("action_record"),
                            "AUDIO_ON": "Audio ON",
                            "AUDIO_OFF": "Audio OFF",
                        }.get(action, action or tr("action_subtask_generic"))

                        cursor.execute(
                            """INSERT INTO playlist
                            (tipo, nombre, path, duracion, seek, parent_id,
                             dia_semana, orden, headline, description,
                             hora_inicio, overlay, subtask_json)
                            VALUES ('SCHEDULE', ?, ?, ?, ?, ?, ?, ?, '', '',
                                    '', ?, ?)""",
                            (
                                child_name,
                                str(sub.get("input") or ""),
                                max(0, int(sub.get("duracion") or 0)),
                                max(0, int(sub.get("seek") or 0)),
                                parent_id,
                                day_name,
                                child_order,
                                int(sub.get("overlay") or 0),
                                sub_json,
                            )
                        )

            # Listas 2-4 (Schedule dice en qué lista sale cada elemento).
            cursor.execute("DELETE FROM playlist_listas")
            for numero, dias_lista in (payload.get("listas") or {}).items():
                try:
                    numero = int(numero)
                except (TypeError, ValueError):
                    continue
                if numero not in multilista.LISTAS_EXTRA:
                    continue
                for day_name, rows in (dias_lista or {}).items():
                    for orden, row in enumerate(rows or [], start=1):
                        cursor.execute(
                            "INSERT INTO playlist_listas (lista, dia_semana, orden, tipo, nombre, path, duracion, "
                            "seek, hora_inicio, vmix_input) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (numero, day_name, orden, str(row.get("tipo") or "PELICULA").upper(),
                             str(row.get("nombre") or "Sin nombre"), str(row.get("path") or ""),
                             max(1, int(row.get("duracion") or 1)), max(0, int(row.get("seek") or 0)),
                             str(row.get("hora_inicio") or ""), str(row.get("vmix_input") or "")))

            conn.commit()
            conn.close()
            self.multilista.recargar()

            vmix_url = str(payload.get("vmix_url") or "").strip()
            # La dirección que manda es la cargada acá. La de la programación sólo se toma
            # si en esta PC todavía no se guardó ninguna (instalaciones anteriores).
            if vmix_url and not leer_vmix_url_suite():
                self.entry_url_vmix.delete(0, "end")
                self.entry_url_vmix.insert(0, vmix_url)
                self.actualizar_config_desde_ui()

            if new_active_id is not None:
                self.current_item_id = new_active_id

            self.schedule_last_update = datetime.now().strftime("%H:%M:%S")
            self.lbl_schedule_sync.config(
                text=trf("x_schedule_synced", time=self.schedule_last_update),
                fg="#00e676"
            )

            self.cargar_datos_desde_db()
            self.copia_programacion_auto("auto_schedule")

            # Si el evento actual sigue existiendo, sincronizar su objeto en
            # memoria y reconstruir únicamente las subtareas que corresponden
            # al tiempo real transcurrido.
            if (
                self.motor_encendido
                and self.current_item_id is not None
                and not self.esperando_inicio_programado
            ):
                current_updated = next(
                    (x for x in self.items_playlist if x.get("id") == self.current_item_id),
                    None
                )
                if current_updated is not None:
                    if active_item_runtime is not None:
                        active_item_runtime.update(current_updated)
                    self.recuperar_subtasks_evento_actual(current_updated)

            # Si estaba al aire, volver a aplicar inmediatamente el rosa.
            if (
                self.motor_encendido
                and self.current_item_id is not None
                and not self.esperando_inicio_programado
            ):
                current = next(
                    (
                        item for item in self.items_playlist
                        if item.get("id") == self.current_item_id
                    ),
                    None
                )
                if current:
                    self.marcar_en_vivo(
                        self.current_item_id,
                        current.get("nombre") or ""
                    )

            self.log_monitor(
                trf("schedule_synced", hora=self.schedule_last_update, motivo=reason),
                "OK"
            )

        except Exception as exc:
            self.lbl_schedule_sync.config(
                text="SCHEDULE: ERROR",
                fg="#ff5252"
            )
            self.log_monitor(
                trf("schedule_sync_error", error=exc),
                "ERROR"
            )
            if not silent:
                messagebox.showerror(
                    tr("x_sync_error"),
                    trf("x_sync_error_msg", error=exc)
                )
        finally:
            self.schedule_sync_in_progress = False

    def cargar_datos_desde_db(self):
        if getattr(self, "multilista", None) is not None:
            self.multilista.recargar_copias()   # las listas backup siguen a la LISTA 1
        self.tabla.delete(*self.tabla.get_children())

        dia_actual = internal_day(self.combo_filtro_dia.get())
        # Si el motor está emitiendo otro día, preservamos su playlist real.
        # La lista que se arma a continuación es solamente para mostrarla
        # en la grilla y no debe reemplazar la programación que está al aire.
        playlist_motor_preservada = None
        if (
            self.motor_encendido
            and self.dia_motor_activo
            and dia_actual != self.dia_motor_activo
        ):
            playlist_motor_preservada = self.items_playlist

        self.items_playlist = []
        conn = sqlite3.connect(DB_NAME)
        
        primarios = conn.execute("SELECT id, tipo, nombre, path, duracion, seek, parent_id, headline, description, hora_inicio, transicion, transicion_ms FROM playlist WHERE (parent_id = 0 OR parent_id IS NULL) AND dia_semana = ? ORDER BY orden ASC, id ASC", (dia_actual,)).fetchall()

        for row in primarios:
            id_db, tipo, nombre, path, duracion, seek, p_id, headline, description, hora_inicio, transicion, transicion_ms = row
            transicion, transicion_ms = normalizar_transicion(transicion, transicion_ms)
            if tipo == "VIVO":
                estado_comprobacion = "VIVO"; tag_estado = 'status_vivo'
            else:
                estado_comprobacion = "OK" if path else "FALTA"
                tag_estado = 'status_ok' if estado_comprobacion == "OK" else 'status_falta'
                
            hora_mostrar = hora_inicio if hora_inicio else "--:--:--"
            # Se ve la ruta que recibe el mezclador: D:\... si está en esta PC, \\IP\... si está en otra.
            path_ver = self.obtener_ruta_vmix(path) if path and tipo != "VIVO" else path
            parent_node = self.tabla.insert("", "end", values=(tr("live") if estado_comprobacion == "VIVO" else (tr("missing") if estado_comprobacion == "FALTA" else estado_comprobacion), id_db, visible_type(tipo), nombre, hora_mostrar, duracion, seek, path_ver, tr("pending")), tags=(tag_estado,))
            
            hijos = conn.execute("SELECT id, tipo, nombre, path, duracion, seek, parent_id, headline, description, overlay, subtask_json FROM playlist WHERE parent_id = ? AND dia_semana = ? ORDER BY orden ASC, id ASC", (id_db, dia_actual)).fetchall()
            subtasks_list = []
            for h_row in hijos:
                h_id, h_tipo, h_nombre, h_path, h_duracion, h_seek, h_p_id, h_headline, h_description, h_overlay, h_subtask_json = h_row
                
                if h_tipo == "LIBRE":
                    icono_rama = " └── ◫"
                elif h_tipo == "TICKER":
                    icono_rama = " └── 📟"
                elif h_tipo == "GRABAR":
                    icono_rama = " └── ⏺"
                else:
                    icono_rama = " └── 🎬"
                
                if h_tipo == "GRABAR":
                    valores_hijo = ("", h_id, h_tipo, "↳ Grabar", "", "", "", "", "")
                else:
                    valores_hijo = ("", h_id, h_tipo, f"↳ {h_nombre}", "", h_duracion, h_seek, h_path, "")
                tag_hijo = 'subtask_grabar' if h_tipo == 'GRABAR' else 'subtask_normal'
                self.tabla.insert(parent_node, "end", values=valores_hijo, tags=(tag_hijo,))
                if h_subtask_json:
                    try:
                        subtask_data = json.loads(h_subtask_json)
                    except Exception:
                        subtask_data = {}
                else:
                    subtask_data = {}

                subtask_data.update({
                    "id": h_id,
                    "tipo": subtask_data.get("tipo") or h_tipo,
                    "nombre": subtask_data.get("nombre") or h_nombre,
                    "path": subtask_data.get("path") or h_path,
                    "duracion": int(subtask_data.get("duracion") or h_duracion or 0),
                    "seek": int(subtask_data.get("seek") or h_seek or 0),
                    "headline": subtask_data.get("headline") or h_headline or "",
                    "description": subtask_data.get("description") or h_description or "",
                    "overlay": int(subtask_data.get("overlay") or h_overlay or 4),
                })
                subtasks_list.append(subtask_data)
            self.tabla.item(parent_node, open=True)
            self.items_playlist.append({
                "id": id_db, 
                "tipo": tipo, 
                "nombre": nombre, 
                "path": path, 
                "duracion": duracion, 
                "seek": seek,
                "hora_inicio": hora_inicio if hora_inicio else "",
                "transicion": transicion,
                "transicion_ms": transicion_ms,
                "subtasks": subtasks_list
            })
        conn.close()
        
        if playlist_motor_preservada is not None:
            # Otro día visible: toda su grilla queda PENDIENTE.
            self.recalcular_grilla_horarios(0)
            # Restauramos inmediatamente la playlist que usa el motor.
            self.items_playlist = playlist_motor_preservada
        elif self.motor_encendido and getattr(self, 'current_item_id', None) is not None:
            new_idx = next((i for i, item in enumerate(self.items_playlist) if item["id"] == self.current_item_id), None)
            if new_idx is not None:
                self.current_loop_idx = new_idx
                if self.esperando_inicio_programado:
                    # Agregar o quitar una subtarea durante la espera no debe marcar
                    # el principal como AL AIRE ni activar GRABAR.
                    self.lbl_ahora_mirando.config(text=trf("waiting_start_at", time=self.items_playlist[new_idx].get('hora_inicio') or '--:--:--'))
                else:
                    nombre_activo = self.items_playlist[new_idx]["nombre"]
                    self.marcar_en_vivo(self.current_item_id, nombre_activo)
                    self.recalcular_grilla_horarios(new_idx)
            else:
                self.recalcular_grilla_horarios(0)
        else:
            self.recalcular_grilla_horarios(0)

        self.autoajustar_columnas()
        self.actualizar_lbl_excel()

    def autoajustar_columnas(self):
        """Ajusta cada columna al texto visible, con límites razonables."""
        try:
            fuente = tkfont.Font(font=self.tabla.cget("font"))
        except Exception:
            fuente = tkfont.Font(family="Segoe UI", size=10)

        minimos = {"Hora Inicio / Delay": 105, "Live": 80, "Emision": 90, "ID": 45, "Tipo": 80,
                   "Nombre": 130, "Duracion": 80, "Seek": 60, "Path": 180}
        maximos = {"Hora Inicio / Delay": 150, "Live": 110, "Emision": 120, "ID": 65, "Tipo": 120,
                   "Nombre": 340, "Duracion": 110, "Seek": 90, "Path": 700}

        for col in self.tabla["columns"]:
            titulo = self.tabla.heading(col, "text")
            ancho = fuente.measure(str(titulo)) + 28
            for nodo in self.tabla.get_children(""):
                valores = self.tabla.item(nodo, "values")
                idx = list(self.tabla["columns"]).index(col)
                if idx < len(valores):
                    ancho = max(ancho, fuente.measure(str(valores[idx])) + 24)
                for hijo in self.tabla.get_children(nodo):
                    valores_h = self.tabla.item(hijo, "values")
                    if idx < len(valores_h):
                        ancho = max(ancho, fuente.measure(str(valores_h[idx])) + 24)
            ancho = max(minimos[col], min(maximos[col], ancho))
            self.tabla.column(col, width=ancho)

    def actualizar_lbl_excel(self):
        dia = internal_day(self.combo_filtro_dia.get())
        conn = sqlite3.connect(DB_NAME)
        res = conn.execute("SELECT ruta_excel FROM excel_rutas WHERE dia = ?", (dia,)).fetchone()
        conn.close()
        
        if res and res[0]:
            self.excel_asociado_path = res[0]
            nombre_archivo = os.path.basename(res[0])
            self.lbl_excel_asociado.config(text=f"📂 {nombre_archivo}", fg="#3498db")
            pass
        else:
            self.excel_asociado_path = ""
            pass

    def vincular_excel_dia(self):
        dia = internal_day(self.combo_filtro_dia.get())
        archivo = filedialog.askopenfilename(filetypes=[("Archivos de Excel", "*.xlsx")])
        if not archivo: return
        
        conn = sqlite3.connect(DB_NAME)
        conn.execute("INSERT OR REPLACE INTO excel_rutas (dia, ruta_excel) VALUES (?, ?)", (dia, archivo))
        conn.commit(); conn.close()
        
        self.recargar_excel_dia() 

    def recargar_excel_dia(self):
        dia = internal_day(self.combo_filtro_dia.get())
        if not self.excel_asociado_path:
            messagebox.showerror(tr("x_error"), tr("x_no_excel"))
            return
            
        if not os.path.exists(self.excel_asociado_path):
            if messagebox.askyesno(tr("x_file_missing"), trf("x_file_missing_msg", path=self.excel_asociado_path)):
                self.vincular_excel_dia()
            return

        self.ventana_carga = tk.Toplevel(self.root)
        self.ventana_carga.title(tr("x_wait"))
        self.ventana_carga.geometry("350x120")
        self.ventana_carga.configure(bg="#252d3d")
        self.ventana_carga.transient(self.root)
        self.ventana_carga.grab_set() 
        self.ventana_carga.overrideredirect(True) 

        self.root.update_idletasks()
        x = self.root.winfo_x() + (self.root.winfo_width() // 2) - 175
        y = self.root.winfo_y() + (self.root.winfo_height() // 2) - 60
        self.ventana_carga.geometry(f"+{x}+{y}")

        tk.Label(self.ventana_carga, text=tr("x_syncing_excel"), fg="#00fbff", bg="#252d3d", font=("Segoe UI", 12, "bold")).pack(pady=(30, 10))
        tk.Label(self.ventana_carga, text=tr("x_dont_close"), fg="white", bg="#252d3d", font=("Segoe UI", 9)).pack()

        self.root.update() 

        threading.Thread(target=self.importar_excel_proceso, args=(self.excel_asociado_path, dia), daemon=True).start()

    def importar_excel_proceso(self, archivo, dia):
        try:
            df = pd.read_excel(archivo)
            df.columns = [c.capitalize() for c in df.columns]
            
            df['Tipo'] = df['Tipo'].astype(str).str.upper().str.strip()
            df['Path'] = df['Path'].fillna("")
            df['Duracion'] = df['Duracion'].fillna(0).astype(int)
            df['Seek'] = df['Seek'].fillna(0).astype(int)
            if 'Hora inicio' in df.columns:
                df['Hora inicio'] = df['Hora inicio'].apply(self.normalizar_hora_inicio)
            else:
                df['Hora inicio'] = ''
            
            if 'Headline' in df.columns: df['Headline'] = df['Headline'].fillna("").astype(str)
            else: df['Headline'] = ""
                
            if 'Description' in df.columns: df['Description'] = df['Description'].fillna("").astype(str)
            else: df['Description'] = ""
            if 'Overlay' in df.columns: df['Overlay'] = df['Overlay'].fillna(4).astype(int)
            else: df['Overlay'] = 4

            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute("DELETE FROM playlist WHERE dia_semana = ?", (dia,))
            
            ultimo_padre_id = 0  
            orden_cnt = 0
            
            for row in df.to_dict(orient="records"):
                orden_cnt += 1
                tipo_row = str(row.get("Tipo", "")).upper().strip()
                nombre_row = str(row.get("Nombre", ""))
                path_row = str(row.get("Path", "") or "")
                duracion_row = int(row.get("Duracion", 0) or 0)
                seek_row = int(row.get("Seek", 0) or 0)
                headline_row = str(row.get("Headline", "") or "")
                description_row = str(row.get("Description", "") or "")
                hora_row = self.normalizar_hora_inicio(row.get("Hora inicio", ""))
                overlay_row = int(row.get("Overlay", 4) or 4)

                if tipo_row == "GRABAR":
                    # En Excel GRABAR es solamente una marca asociada al principal.
                    nombre_row = "Grabar"
                    path_row = ""
                    duracion_row = 0
                    seek_row = 0
                    headline_row = ""
                    description_row = ""
                    hora_row = ""

                if tipo_row in ["TITLE", "TICKER", "GRABAR", "LIBRE"]:
                    cursor.execute("""INSERT INTO playlist
                        (tipo, nombre, path, duracion, seek, parent_id, dia_semana, orden, headline, description, hora_inicio, overlay)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?)""",
                        (tipo_row, nombre_row, path_row, duracion_row, seek_row, ultimo_padre_id, dia, orden_cnt, headline_row, description_row, overlay_row))
                else:
                    cursor.execute("""INSERT INTO playlist
                        (tipo, nombre, path, duracion, seek, parent_id, dia_semana, orden, headline, description, hora_inicio)
                        VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)""",
                        (tipo_row, nombre_row, path_row, duracion_row, seek_row, dia, orden_cnt, headline_row, description_row, hora_row))
                    ultimo_padre_id = cursor.lastrowid  

            conn.commit()
            conn.close()
            
            self.root.after(0, self.finalizar_importacion_exito, archivo, dia)
        except Exception as e:
            self.root.after(0, self.finalizar_importacion_error, str(e))

    def finalizar_importacion_exito(self, archivo, dia):
        if hasattr(self, 'ventana_carga') and self.ventana_carga.winfo_exists():
            self.ventana_carga.destroy()
        self.cargar_datos_desde_db()
        self.copia_programacion_auto("auto_excel")
        messagebox.showinfo(tr("x_sync_ok"), trf("x_sync_ok_msg", day=visible_day(dia), file=os.path.basename(archivo)))

    def finalizar_importacion_error(self, error_msg):
        if hasattr(self, 'ventana_carga') and self.ventana_carga.winfo_exists():
            self.ventana_carga.destroy()
        messagebox.showerror(tr("x_sync_error"), trf("x_excel_read_failed", error=error_msg))

    def agregar_item_ui(self):
        tipo = internal_type(self.combo_tipo.get())
        nombre = self.entry_nombre.get().strip()
        path = self.lbl_ruta_seleccionada_path
        dia_actual = internal_day(self.combo_filtro_dia.get())
        
        if tipo == "VIVO":
            input_seleccionado = self.combo_inputs.get()
            if input_seleccionado: nombre = input_seleccionado  
            elif not nombre:
                messagebox.showerror(tr("x_error"), tr("x_pick_live_input"))
                return
                
        seleccion = self.tabla.selection()
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        if seleccion:
            valores_sel = self.tabla.item(seleccion[0], "values")
            id_sel = int(valores_sel[1])
            
            res_item = cursor.execute("SELECT parent_id FROM playlist WHERE id = ?", (id_sel,)).fetchone()
            if res_item and res_item[0] != 0 and res_item[0] is not None:
                parent_id_of_sel = res_item[0]
                res_parent = cursor.execute("SELECT orden FROM playlist WHERE id = ?", (parent_id_of_sel,)).fetchone()
                orden_sel = res_parent[0] if res_parent and res_parent[0] is not None else 0
            else:
                res = cursor.execute("SELECT orden FROM playlist WHERE id = ?", (id_sel,)).fetchone()
                orden_sel = res[0] if res and res[0] is not None else 0
            
            new_orden = orden_sel + 1
            cursor.execute("UPDATE playlist SET orden = orden + 1 WHERE dia_semana = ? AND (parent_id = 0 OR parent_id IS NULL) AND orden >= ?", (dia_actual, new_orden))
        else:
            res = cursor.execute("SELECT MAX(orden) FROM playlist WHERE dia_semana = ? AND (parent_id = 0 OR parent_id IS NULL)", (dia_actual,)).fetchone()
            new_orden = (res[0] if res and res[0] is not None else 0) + 1

        hora_inicio = self.normalizar_hora_inicio(self.entry_hora_inicio.get().strip())
        cursor.execute("INSERT INTO playlist (tipo, nombre, path, duracion, seek, parent_id, dia_semana, orden, headline, description, hora_inicio) VALUES (?, ?, ?, ?, ?, 0, ?, ?, '', '', ?)",
                     (tipo, nombre, path, int(self.entry_duracion.get() or 0), int(self.entry_seek.get() or 0), dia_actual, new_orden, hora_inicio))
        conn.commit(); conn.close()
        self.cargar_datos_desde_db()

    def agregar_subtask_ui(self):
        seleccion = self.tabla.selection()
        if not self.tabla.selection():
            messagebox.showerror(tr("x_error"), tr("x_pick_main_movie_live"))
            return
        valores_padre = self.tabla.item(seleccion[0], "values")
        selected_id = int(valores_padre[1])
        dia_actual = internal_day(self.combo_filtro_dia.get())
        
        nombre = self.entry_nombre.get().strip()
        if not nombre:
            messagebox.showerror(tr("x_error"), tr("x_need_title_text"))
            return
            
        title_input_elegido = self.combo_inputs.get().strip()
        if not title_input_elegido: title_input_elegido = TITLE_INPUT

        headline = self.entry_headline.get().strip()
        description = self.entry_description.get().strip()

        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        res_sel = cursor.execute("SELECT parent_id, orden FROM playlist WHERE id = ?", (selected_id,)).fetchone()
        if res_sel:
            p_id, orden_sel = res_sel
            if p_id != 0 and p_id is not None:
                real_parent_id = p_id
                new_orden = orden_sel + 1
                cursor.execute("UPDATE playlist SET orden = orden + 1 WHERE dia_semana = ? AND parent_id = ? AND orden >= ?", (dia_actual, real_parent_id, new_orden))
            else:
                real_parent_id = selected_id
                res_max = cursor.execute("SELECT MAX(orden) FROM playlist WHERE dia_semana = ? AND parent_id = ?", (dia_actual, real_parent_id)).fetchone()
                new_orden = (res_max[0] if res_max and res_max[0] is not None else 0) + 1
        else:
            real_parent_id = selected_id
            new_orden = 1

        cursor.execute("INSERT INTO playlist (tipo, nombre, path, duracion, seek, parent_id, dia_semana, orden, headline, description) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", 
                     ("TITLE", nombre, title_input_elegido, int(self.entry_duracion.get() or 10), int(self.entry_seek.get() or 0), real_parent_id, dia_actual, new_orden, headline, description))
        conn.commit(); conn.close()
        
        self.entry_headline.delete(0, tk.END)
        self.entry_description.delete(0, tk.END)
        self.cargar_datos_desde_db()

    def agregar_subtask_ticker_ui(self):
        seleccion = self.tabla.selection()
        if not self.tabla.selection():
            messagebox.showerror(tr("x_error"), tr("x_pick_main_movie_live"))
            return
        valores_padre = self.tabla.item(seleccion[0], "values")
        selected_id = int(valores_padre[1])
        dia_actual = internal_day(self.combo_filtro_dia.get())
        
        nombre = self.entry_nombre.get().strip() 
        if not nombre:
            messagebox.showerror(tr("x_error"), tr("x_need_ticker_text"))
            return
            
        ticker_input_elegido = self.combo_inputs.get().strip()
        if not ticker_input_elegido: ticker_input_elegido = TICKER_INPUT

        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        res_sel = cursor.execute("SELECT parent_id, orden FROM playlist WHERE id = ?", (selected_id,)).fetchone()
        if res_sel:
            p_id, orden_sel = res_sel
            if p_id != 0 and p_id is not None:
                real_parent_id = p_id
                new_orden = orden_sel + 1
                cursor.execute("UPDATE playlist SET orden = orden + 1 WHERE dia_semana = ? AND parent_id = ? AND orden >= ?", (dia_actual, real_parent_id, new_orden))
            else:
                real_parent_id = selected_id
                res_max = cursor.execute("SELECT MAX(orden) FROM playlist WHERE dia_semana = ? AND parent_id = ?", (dia_actual, real_parent_id)).fetchone()
                new_orden = (res_max[0] if res_max and res_max[0] is not None else 0) + 1
        else:
            real_parent_id = selected_id
            new_orden = 1

        cursor.execute("INSERT INTO playlist (tipo, nombre, path, duracion, seek, parent_id, dia_semana, orden, headline, description) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', '')", 
                     ("TICKER", nombre, ticker_input_elegido, int(self.entry_duracion.get() or 30), int(self.entry_seek.get() or 0), real_parent_id, dia_actual, new_orden))
        conn.commit(); conn.close()
        self.cargar_datos_desde_db()

    def agregar_subtask_libre_ui(self):
        seleccion = self.tabla.selection()
        if not seleccion:
            messagebox.showerror(tr("x_error"), tr("x_pick_main"))
            return
        valores = self.tabla.item(seleccion[0], "values")
        selected_id = int(valores[1])
        input_elegido = self.combo_inputs.get().strip()
        if not input_elegido:
            messagebox.showerror(tr("x_error"), tr("x_pick_input_show"))
            return
        overlay = simpledialog.askinteger(tr("x_free_title"), tr("x_pick_overlay"), parent=self.root, minvalue=4, maxvalue=8, initialvalue=4)
        if overlay is None: return
        nombre = self.entry_nombre.get().strip() or input_elegido
        duracion = int(self.entry_duracion.get() or 10)
        seek = int(self.entry_seek.get() or 0)
        dia_actual = internal_day(self.combo_filtro_dia.get())
        conn = sqlite3.connect(DB_NAME); cur = conn.cursor()
        res = cur.execute("SELECT parent_id FROM playlist WHERE id = ?", (selected_id,)).fetchone()
        parent_id = res[0] if res and res[0] not in (0, None) else selected_id
        max_orden = cur.execute("SELECT MAX(orden) FROM playlist WHERE dia_semana=? AND parent_id=?", (dia_actual, parent_id)).fetchone()
        orden = (max_orden[0] if max_orden and max_orden[0] is not None else 0) + 1
        cur.execute("""INSERT INTO playlist
            (tipo,nombre,path,duracion,seek,parent_id,dia_semana,orden,headline,description,hora_inicio,overlay)
            VALUES ('LIBRE',?,?,?,?,?,?,?,'','','',?)""",
            (nombre, input_elegido, duracion, seek, parent_id, dia_actual, orden, overlay))
        conn.commit(); conn.close(); self.cargar_datos_desde_db()

    def agregar_subtask_grabar_ui(self):
        seleccion = self.tabla.selection()
        if not seleccion:
            messagebox.showerror(tr("x_error"), tr("x_pick_main_any"))
            return

        valores = self.tabla.item(seleccion[0], "values")
        selected_id = int(valores[1])
        dia_actual = internal_day(self.combo_filtro_dia.get())

        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        res = cursor.execute("SELECT parent_id FROM playlist WHERE id = ?", (selected_id,)).fetchone()
        real_parent_id = res[0] if res and res[0] not in (0, None) else selected_id

        existe = cursor.execute("SELECT 1 FROM playlist WHERE parent_id = ? AND tipo = 'GRABAR'", (real_parent_id,)).fetchone()
        if existe:
            conn.close()
            messagebox.showwarning(tr("x_record"), tr("x_record_exists"))
            return

        res_max = cursor.execute("SELECT MAX(orden) FROM playlist WHERE dia_semana = ? AND parent_id = ?", (dia_actual, real_parent_id)).fetchone()
        new_orden = (res_max[0] if res_max and res_max[0] is not None else 0) + 1
        cursor.execute("""INSERT INTO playlist
            (tipo, nombre, path, duracion, seek, parent_id, dia_semana, orden, headline, description, hora_inicio)
            VALUES ('GRABAR', 'Grabar', '', 0, 0, ?, ?, ?, '', '', '')""",
            (real_parent_id, dia_actual, new_orden))
        conn.commit(); conn.close()
        self.cargar_datos_desde_db()

    def encontrar_nodo_por_id(self, item_id, parent=""):
        for node in self.tabla.get_children(parent):
            if str(self.tabla.item(node, "values")[1]) == str(item_id): return node
            res = self.encontrar_nodo_por_id(item_id, node)
            if res: return res
        return None

    def marcar_subtask_estado(self, sub_id, tag_estilo):
        nodo = self.encontrar_nodo_por_id(sub_id)
        if nodo: self.tabla.item(nodo, tags=(tag_estilo,))

    @staticmethod
    def _tag_base_fila(valores):
        estado = str(valores[0]) if valores else ""
        return 'status_ok' if "OK" in estado else ('status_falta' if "FALTA" in estado else 'status_vivo')

    def marcar_en_vivo(self, id_item, nombre_item):
        self.lbl_ahora_mirando.config(text=trf("watching_now", name=nombre_item))
        for item in self.tabla.get_children(""):
            v = list(self.tabla.item(item, "values"))
            if str(v[1]) == str(id_item):
                self.tabla.item(item, tags=('activo',))
            elif "emitido" not in (self.tabla.item(item, "tags") or ()):
                self.tabla.item(item, tags=(self._tag_base_fila(v),))

    def recalcular_grilla_horarios(self, idx_actual, tiempo_restante_actual=None):
        """Conserva la hora programada y actualiza una columna separada de Emisión."""
        nodos = self.tabla.get_children("")
        if not nodos:
            return

        dia_visible = internal_day(self.combo_filtro_dia.get())
        if (
            self.motor_encendido
            and self.dia_motor_activo
            and dia_visible != self.dia_motor_activo
        ):
            # Estamos mirando otro día distinto del que está al aire.
            # Nada de ese día debe figurar como EMITIDO o AL AIRE.
            for nodo in nodos:
                valores = list(self.tabla.item(nodo, "values"))
                while len(valores) < 9:
                    valores.append("")
                valores[8] = tr("status_pending")
                tags = tuple(self.tabla.item(nodo, "tags") or ())
                if "emitido" in tags:
                    tags = (self._tag_base_fila(valores),)
                self.tabla.item(nodo, values=valores, tags=tags)
            return

        if len(nodos) != len(self.items_playlist):
            return

        for i, item in enumerate(self.items_playlist):
            nodo = nodos[i]
            valores = list(self.tabla.item(nodo, "values"))
            while len(valores) < 9:
                valores.append("")

            # Hora Inicio nunca se reemplaza por estados.
            valores[4] = item.get("hora_inicio") or "--:--:--"

            tags = tuple(self.tabla.item(nodo, "tags") or ())
            if self.esperando_inicio_programado and i == idx_actual:
                valores[8] = tr("status_waiting_item")
            elif i < idx_actual:
                valores[8] = tr("status_aired")
                tags = ("emitido",)   # como en las listas 2-4: lo ya emitido va en gris
            elif i == idx_actual and self.motor_encendido and not self.esperando_inicio_programado:
                valores[8] = tr("status_on_air")
            else:
                valores[8] = tr("status_pending")
            if "emitido" in tags and i >= idx_actual:
                tags = (self._tag_base_fila(valores),)

            self.tabla.item(nodo, values=valores, tags=tags)

    def limpiar_nombre_para_title(self, nombre):
        """Limpia extensión, marcas de PARTE y CONTINÚA para títulos automáticos."""
        valor = os.path.splitext(os.path.basename(str(nombre or "")))[0]
        valor = re.sub(
            r"\s*\|\s*\d{2}:\d{2}:\d{2}\s+PARTE\s+\d+\s*$",
            "", valor, flags=re.IGNORECASE
        )
        valor = re.sub(r"\s+PARTE\s+\d+\s*$", "", valor, flags=re.IGNORECASE)
        valor = re.sub(r"\s*\(CONTINÚA\)\s*$", "", valor, flags=re.IGNORECASE)
        return valor.strip()

    def obtener_subtasks_efectivas(self, item, indice):
        """Agrega a una PELICULA las plantillas marcadas Repetir en cada bloque."""
        actuales = list(item.get("subtasks") or [])
        if str(item.get("tipo") or "").upper() != "PELICULA":
            return actuales

        claves_actuales = {
            (int(sub.get("overlay") or 0), str(sub.get("input") or "").strip().lower())
            for sub in actuales
            if str(sub.get("accion") or "").upper() == "MOSTRAR_EN_OVERLAY"
        }

        plantillas = {}
        for idx in range(0, max(0, indice)):
            anterior = self.items_playlist[idx]
            if str(anterior.get("tipo") or "").upper() != "PELICULA":
                continue
            for sub in anterior.get("subtasks") or []:
                if (
                    str(sub.get("accion") or "").upper() == "MOSTRAR_EN_OVERLAY"
                    and sub.get("repetir_en_cada_bloque")
                ):
                    clave = (
                        int(sub.get("overlay") or 0),
                        str(sub.get("input") or "").strip().lower(),
                    )
                    plantillas[clave] = sub

        for clave, plantilla in plantillas.items():
            if clave in claves_actuales:
                continue
            repetida = dict(plantilla)
            repetida["id"] = f"repeat-{item.get('id')}-{plantilla.get('id')}"
            repetida["persistente"] = False
            repetida["comportamiento"] = "repetir"
            repetida["repetir_en_cada_bloque"] = True
            repetida["ejecutada"] = False
            actuales.append(repetida)

        return actuales

    def lanzar_titulo_subtask(self, sub, nombre_pelicula):
        generation = self.subtask_generation
        clave = object()  # identifica esta ejecución puntual, para saber si sigue siendo dueña del overlay al despertar
        def _subtask_work():
            base_url = self.cfg_vmix_url
            try:
                accion = str(sub.get("accion") or "").upper()

                if accion:
                    overlay = int(sub.get("overlay") or 2)
                    target = sub.get("input") or sub.get("path") or ""
                    target_key = self.resolver_input(target) or target
                    duration = max(
                        0,
                        int(
                            sub.get("_duracion_restante")
                            or sub.get("duracion")
                            or 0
                        )
                    )

                    if accion == "SET_TEXT":
                        selected_name = str(
                            sub.get("selected_name") or ""
                        )
                        value = str(sub.get("value") or "")
                        if target_key and selected_name:
                            requests.get(
                                base_url,
                                params={
                                    "Function": "SetText",
                                    "Input": target_key,
                                    "SelectedName": selected_name,
                                    "Value": value,
                                },
                                timeout=5
                            )

                    elif accion == "MOSTRAR_EN_OVERLAY":
                        # Primero actualiza los campos incluidos en la propia acción.
                        campos_title = [
                            [
                                str(sub.get("selected_name") or ""),
                                str(sub.get("value") or "")
                            ],
                            [
                                str(sub.get("selected_name_2") or ""),
                                str(sub.get("value_2") or "")
                            ],
                        ]
                        # Campos 3 en adelante de las plantillas de títulos de Schedule.
                        for extra in sub.get("campos_extra") or []:
                            if isinstance(extra, (list, tuple)) and len(extra) == 2:
                                campos_title.append([str(extra[0] or ""), str(extra[1] or "")])

                        if sub.get("repetir_en_cada_bloque"):
                            titulo_automatico = self.limpiar_nombre_para_title(nombre_pelicula)
                            for campo in campos_title:
                                nombre_campo = campo[0].strip().lower()
                                if nombre_campo in ("headline.text", "ticker1.text"):
                                    campo[1] = titulo_automatico

                        for field_name, value in campos_title:
                            if target_key and field_name:
                                requests.get(
                                    base_url,
                                    params={
                                        "Function": "SetText",
                                        "Input": target_key,
                                        "SelectedName": field_name,
                                        "Value": value,
                                    },
                                    timeout=5
                                )

                        response = requests.get(
                            base_url,
                            params={
                                "Function": f"OverlayInput{overlay}In",
                                "Input": target_key,
                            },
                            timeout=5
                        )

                        self.log_monitor(
                            trf("overlay_on_debug", overlay=overlay, guardado=target, resuelto=target_key, http=response.status_code),
                            "OK" if response.status_code == 200 else "ERROR"
                        )

                        if sub.get("persistente"):
                            self.overlays_persistentes[overlay] = target

                        self.overlay_owner[overlay] = clave

                        if duration > 0 and not sub.get("persistente"):
                            for _ in range(max(1, duration * 2)):
                                if generation != self.subtask_generation:
                                    return
                                time.sleep(0.5)
                            # Si otra subtarea tomó este overlay mientras esperábamos
                            # (por ejemplo un título que se superpone a otro dentro
                            # del mismo item), no lo apagamos: dejamos que su propio
                            # dueño actual decida cuándo apagarse.
                            if generation == self.subtask_generation and self.overlay_owner.get(overlay) is clave:
                                requests.get(
                                    base_url,
                                    params={
                                        "Function": f"OverlayInput{overlay}Off"
                                    },
                                    timeout=5
                                )

                    elif accion == "GRABAR":
                        requests.get(
                            base_url,
                            params={"Function": "StartRecording"},
                            timeout=5
                        )
                        if duration > 0:
                            for _ in range(max(1, duration * 2)):
                                if generation != self.subtask_generation:
                                    return
                                time.sleep(0.5)
                            requests.get(
                                base_url,
                                params={"Function": "StopRecording"},
                                timeout=5
                            )

                    elif accion in ("AUDIO_ON", "AUDIO_OFF"):
                        function = (
                            "AudioOn"
                            if accion == "AUDIO_ON"
                            else "AudioOff"
                        )
                        audio_target = target_key or self.input_aire_key or ""

                        requests.get(
                            base_url,
                            params={
                                "Function": function,
                                "Input": audio_target,
                            },
                            timeout=5
                        )

                        # Al finalizar, restaura el estado contrario.
                        if duration > 0:
                            for _ in range(max(1, duration * 2)):
                                if generation != self.subtask_generation:
                                    return
                                time.sleep(0.5)

                            reverse = (
                                "AudioOff"
                                if accion == "AUDIO_ON"
                                else "AudioOn"
                            )
                            requests.get(
                                base_url,
                                params={
                                    "Function": reverse,
                                    "Input": audio_target,
                                },
                                timeout=5
                            )

                    if generation == self.subtask_generation:
                        self.root.after(
                            0,
                            self.marcar_subtask_estado,
                            sub["id"],
                            "subtask_hecha"
                        )
                    return

                tipo = sub.get("tipo")
                if tipo == "LIBRE":
                    overlay = int(sub.get("overlay") or 4)
                    if overlay < 4 or overlay > 8: overlay = 4
                    target = sub.get("path") or sub.get("nombre")
                    key = self.resolver_input(target) or target
                    requests.get(base_url, params={"Function": f"OverlayInput{overlay}In", "Input": key}, timeout=5)
                    self.overlay_owner[overlay] = clave
                    duracion = int(sub.get("_duracion_restante") or sub.get("duracion") or 10)
                    for _ in range(max(1, duracion * 2)):
                        if generation != self.subtask_generation: return
                        time.sleep(0.5)
                    if generation == self.subtask_generation and self.overlay_owner.get(overlay) is clave:
                        requests.get(base_url, params={"Function": f"OverlayInput{overlay}Off"}, timeout=5)
                elif tipo == "TICKER":
                    ticker_text = sub["nombre"]
                    ticker_target = sub.get("path") or TICKER_INPUT
                    ticker_key = self.resolver_input(ticker_target) or ticker_target
                    for field_name in ["Ticker1.Text", "Ticker.Text", "Text.Text", "Message.Text", "Headline.Text"]:
                        try: requests.get(base_url, params={"Function": "SetText", "Input": ticker_key, "SelectedName": field_name, "Value": ticker_text}, timeout=2)
                        except Exception: pass
                    requests.get(base_url, params={"Function": "OverlayInput3In", "Input": ticker_key}, timeout=5)
                    self.overlay_owner[3] = clave
                    duracion = int(sub.get("_duracion_restante") or sub.get("duracion") or 30)
                    for _ in range(max(1, duracion * 2)):
                        if generation != self.subtask_generation: return
                        time.sleep(0.5)
                    if generation == self.subtask_generation and self.overlay_owner.get(3) is clave:
                        requests.get(base_url, params={"Function": "OverlayInput3Off"}, timeout=5)
                else:
                    headline_final = sub.get("headline") or " ".join(os.path.splitext(os.path.basename(nombre_pelicula))[0].replace("_", " ").split()).upper()
                    if len(headline_final) > 20: headline_final = headline_final[:20] + "..."
                    desc_final = sub.get("description") or "ESTÁS VIENDO"
                    title_target = sub.get("path") or TITLE_INPUT
                    title_key = self.resolver_input(title_target) or title_target
                    for field, value in (("Headline.Text", headline_final), ("Description.Text", desc_final)):
                        try: requests.get(base_url, params={"Function": "SetText", "Input": title_key, "SelectedName": field, "Value": value}, timeout=5)
                        except Exception: pass
                    requests.get(base_url, params={"Function": "OverlayInput2In", "Input": title_key}, timeout=5)
                    self.overlay_owner[2] = clave
                    duracion = int(sub.get("_duracion_restante") or sub.get("duracion") or 10)
                    for _ in range(max(1, duracion * 2)):
                        if generation != self.subtask_generation: return
                        time.sleep(0.5)
                    if generation == self.subtask_generation and self.overlay_owner.get(2) is clave:
                        requests.get(base_url, params={"Function": "OverlayInput2Off"}, timeout=5)
                if generation == self.subtask_generation:
                    self.root.after(0, self.marcar_subtask_estado, sub["id"], 'subtask_hecha')
            except Exception as e:
                self.log_monitor(trf("subtask_error", tipo=sub.get('tipo'), error=e), "ERROR")
        threading.Thread(target=_subtask_work, daemon=True).start()

    def leer_inputs_vmix(self):
        """Devuelve {key: nombres en minúscula} de los inputs de vMix, o None si no responde."""
        try:
            r = requests.get(self.cfg_vmix_url, timeout=2)
            if r.status_code != 200:
                return None
            inputs = {}
            for nodo in ET.fromstring(r.content).findall(".//input"):
                nombres = set()
                # En una lista, title incluye el clip actual; shortTitle es el nombre.
                for atributo in ("title", "shortTitle"):
                    valor = nodo.get(atributo, "").strip().lower()
                    nombres.update((valor, os.path.splitext(valor)[0]))
                inputs[nodo.get("key", "")] = nombres
            return inputs
        except Exception:
            return None

    def crear_input_vmix(self, nombre, valores):
        """Agrega un input probando cada Value de AddInput y lo renombra a `nombre`."""
        base_url = self.cfg_vmix_url
        for valor in valores:
            antes = self.leer_inputs_vmix()
            if antes is None:
                return False
            try:
                requests.get(base_url, params={"Function": "AddInput", "Value": valor}, timeout=5)
            except Exception:
                return False
            limite = time.time() + 5
            while time.time() < limite:
                time.sleep(0.5)
                ahora = self.leer_inputs_vmix()
                nuevos = [key for key in (ahora or {}) if key and key not in antes]
                if nuevos:
                    try:
                        requests.get(base_url, params={"Function": "SetInputName", "Input": nuevos[0], "Value": nombre}, timeout=5)
                    except Exception:
                        return False
                    return True
        return False

    def asegurar_inputs_vmix(self):
        """
        Crea en vMix lo que el playout necesita y todavía no existe: la
        entrada de NEGRO (cada archivo se agrega como input propio al cargarlo).
        Nunca toca un input existente ni cambia lo que está en Output.
        """
        if self.inputs_vmix_asegurados:
            return
        if not self.asegurando_inputs_vmix.acquire(blocking=False):
            return
        try:
            requeridos = (
                (BLACK_INPUT, ("Colour|#000000", "Colour|Black")),
            )
            completos = True
            for nombre, valores in requeridos:
                existentes = self.leer_inputs_vmix()
                if existentes is None:
                    return
                if any(nombre.lower() in nombres for nombres in existentes.values()):
                    continue
                if self.crear_input_vmix(nombre, valores):
                    self.log_monitor(trf("vmix_input_created", nombre=nombre), "OK")
                else:
                    completos = False
                    self.log_monitor(trf("vmix_input_create_failed", nombre=nombre), "ERROR")
            # Si falló, no se reintenta cada 3 segundos: se vuelve a probar
            # cuando vMix se reconecta o al iniciar el playout.
            self.inputs_vmix_asegurados = True
            if not completos:
                return
            self.root.after(0, self.actualizar_lista_inputs)
        except Exception as e:
            self.log_monitor(trf("vmix_function_error", funcion="AddInput", error=e), "ERROR")
        finally:
            self.asegurando_inputs_vmix.release()

    def asegurar_logo_en_vmix(self, forzar=False, manual=False):
        # Si se eligió un input existente de vMix, se respeta exactamente
        # su tamaño y posición actuales.
        if self.logo_input_vmix:
            return
        if manual:
            self.logo_archivo_elegido = True
        if not self.logo_archivo_elegido:
            return
        if self.logo_coordenadas_seteadas and not forzar: return  
        base_url = self.cfg_vmix_url
        try:
            r = requests.get(base_url, timeout=5)
            if r.status_code != 200: return
            
            nombre_logo_actual = os.path.basename(self.ruta_logo_seleccionado)
            logo_key = self.resolver_input(nombre_logo_actual)
            
            if logo_key == nombre_logo_actual:
                ruta_logo_red = self.obtener_ruta_vmix(self.ruta_logo_seleccionado)
                requests.get(base_url, params={"Function": "AddInput", "Value": f"Image|{ruta_logo_red}"}, timeout=5)
                time.sleep(1.5)
                logo_key = self.resolver_input(nombre_logo_actual)
            
            if logo_key and logo_key != nombre_logo_actual:
                requests.get(base_url, params={"Function": "SetZoom", "Input": logo_key, "Value": self.logo_zoom}, timeout=5)
                requests.get(base_url, params={"Function": "SetPanX", "Input": logo_key, "Value": self.logo_pan_x}, timeout=5)
                requests.get(base_url, params={"Function": "SetPanY", "Input": logo_key, "Value": self.logo_pan_y}, timeout=5)
                self.logo_coordenadas_seteadas = True  
                self.root.after(0, self.actualizar_lista_inputs)
        except Exception as e: pass

    def obtener_logo_input_actual(self):
        """Devuelve el input elegido en vMix o el archivo local del logo."""
        selected = str(self.logo_input_vmix or "").strip()
        if selected:
            return selected

        return os.path.basename(self.ruta_logo_seleccionado)

    def logo_overlay1_on(self):
        self.logo_activo_usuario = True 
        logo_target = self.obtener_logo_input_actual()
        logo_key = self.resolver_input(logo_target) or logo_target
        self.enviar_vmix("OverlayInput1In", Input=logo_key)

    def logo_overlay1_off(self):
        self.logo_activo_usuario = False 
        logo_target = self.obtener_logo_input_actual()
        logo_key = self.resolver_input(logo_target) or logo_target
        self.enviar_vmix("OverlayInput1Off", Input=logo_key)

    def abrir_control_logo(self):
        win = tk.Toplevel(self.root)
        win.title(tr("x_logo_title"))
        win.geometry("460x570")  
        win.configure(bg="#1a1f2c")
        win.transient(self.root)

        tk.Label(win, text=tr("x_logo_head"), font=("Segoe UI", 12, "bold"), fg="#00e676", bg="#1a1f2c").pack(pady=12)
        
        tk.Button(win, text=tr("x_logo_pick"), bg="#4f5d73", fg="white", font=("Segoe UI", 9, "bold"), bd=0, pady=5, command=self.examinar_logo).pack(fill="x", padx=25, pady=2)
        self.lbl_nombre_logo_actual = tk.Label(win, text=os.path.basename(self.ruta_logo_seleccionado), fg="#7f8c8d", bg="#1a1f2c", font=("Segoe UI", 8, "italic"))
        self.lbl_nombre_logo_actual.pack(pady=(0,10))

        tk.Label(
            win,
            text=tr("x_logo_use_input"),
            fg="white",
            bg="#1a1f2c",
            font=("Segoe UI", 9, "bold")
        ).pack(anchor="w", padx=25, pady=(2, 4))

        logo_input_var = tk.StringVar(value=self.logo_input_vmix)
        logo_input_combo = ttk.Combobox(
            win,
            textvariable=logo_input_var,
            values=list(self.combo_inputs["values"]),
            state="readonly"
        )
        logo_input_combo.pack(fill="x", padx=25, pady=(0, 5))

        def seleccionar_logo_vmix(_event=None):
            self.logo_input_vmix = logo_input_var.get().strip()

            if self.logo_input_vmix:
                self.logo_es_input_vmix = True
                # Queda habilitado para salir cuando comience la emisión,
                # pero NO se pone al aire al seleccionarlo.
                self.logo_activo_usuario = True

                self.lbl_nombre_logo_actual.config(
                    text=trf("x_vmix_input_name", name=self.logo_input_vmix)
                )

                self.log_monitor(
                    trf("logo_selected_ready", logo=self.logo_input_vmix),
                    "OK"
                )

        logo_input_combo.bind(
            "<<ComboboxSelected>>",
            seleccionar_logo_vmix
        )

        tk.Button(
            win,
            text=tr("x_logo_refresh"),
            bg="#16a085",
            fg="white",
            bd=0,
            command=lambda: [
                self.actualizar_lista_inputs(),
                logo_input_combo.configure(
                    values=list(self.combo_inputs["values"])
                )
            ]
        ).pack(fill="x", padx=25, pady=(0, 6))

        tk.Button(win, text=tr("x_logo_force"), bg="#2ecc71", fg="#11141a", font=("Segoe UI", 9, "bold"), bd=0, pady=6, command=lambda: self.asegurar_logo_en_vmix(forzar=True, manual=True)).pack(fill="x", padx=25, pady=4)
        
        tk.Button(win, text=tr("x_logo_on"), bg="#9b59b6", fg="white", font=("Segoe UI", 9, "bold"), bd=0, pady=6, command=self.logo_overlay1_on).pack(fill="x", padx=25, pady=4)
        tk.Button(win, text=tr("x_logo_off"), bg="#5d6d7e", fg="white", font=("Segoe UI", 9, "bold"), bd=0, pady=6, command=self.logo_overlay1_off).pack(fill="x", padx=25, pady=4)

        def deslizar_logo_live(val=None):
            if self.logo_input_vmix:
                return
            self.logo_zoom = f"{self.scale_zoom.get():.3f}"
            self.logo_pan_x = f"{self.scale_panx.get():.3f}"
            self.logo_pan_y = f"{self.scale_pany.get():.3f}"
            
            logo_target = self.obtener_logo_input_actual()
            logo_key = self.resolver_input(logo_target) or logo_target
            def _live_send():
                self.enviar_vmix("SetZoom", Input=logo_key, Value=self.logo_zoom)
                self.enviar_vmix("SetPanX", Input=logo_key, Value=self.logo_pan_x)
                self.enviar_vmix("SetPanY", Input=logo_key, Value=self.logo_pan_y)
            threading.Thread(target=_live_send, daemon=True).start()

        tk.Label(win, text=tr("x_logo_size"), fg="white", bg="#1a1f2c", font=("Segoe UI", 10)).pack(anchor="w", padx=25, pady=(8,0))
        self.scale_zoom = tk.Scale(win, from_=0.05, to=2.0, resolution=0.001, orient="horizontal", bg="#1a1f2c", fg="white", highlightthickness=0, command=deslizar_logo_live)
        self.scale_zoom.set(float(self.logo_zoom))
        self.scale_zoom.pack(fill="x", padx=25)

        tk.Label(win, text=tr("x_logo_pan_x"), fg="white", bg="#1a1f2c", font=("Segoe UI", 10)).pack(anchor="w", padx=25, pady=(8,0))
        self.scale_panx = tk.Scale(win, from_=-2.0, to=2.0, resolution=0.001, orient="horizontal", bg="#1a1f2c", fg="white", highlightthickness=0, command=deslizar_logo_live)
        self.scale_panx.set(float(self.logo_pan_x))
        self.scale_panx.pack(fill="x", padx=25)

        tk.Label(win, text=tr("x_logo_pan_y"), fg="white", bg="#1a1f2c", font=("Segoe UI", 10)).pack(anchor="w", padx=25, pady=(8,0))
        self.scale_pany = tk.Scale(win, from_=-2.0, to=2.0, resolution=0.001, orient="horizontal", bg="#1a1f2c", fg="white", highlightthickness=0, command=deslizar_logo_live)
        self.scale_pany.set(float(self.logo_pan_y)) # <-- ESTO ERA LO QUE ESTABA MAL (le faltaba el _)
        self.scale_pany.pack(fill="x", padx=25)

    def examinar_logo(self):
        ruta = filedialog.askopenfilename(filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp")])
        if ruta:
            self.logo_input_vmix = ""
            self.logo_es_input_vmix = False
            self.ruta_logo_seleccionado = ruta
            if hasattr(self, 'lbl_nombre_logo_actual') and self.lbl_nombre_logo_actual.winfo_exists():
                self.lbl_nombre_logo_actual.config(text=os.path.basename(ruta))
            self.logo_coordenadas_seteadas = False
            self.actualizar_config_desde_ui()
            
            def _async_update():
                self.asegurar_logo_en_vmix(forzar=True, manual=True)
                nombre_logo_actual = os.path.basename(self.ruta_logo_seleccionado)
                logo_target = self.obtener_logo_input_actual()
                logo_key = self.resolver_input(logo_target) or logo_target
                
                if logo_key and logo_key != nombre_logo_actual:
                    if (
                        self.logo_activo_usuario
                        and self.motor_encendido
                        and not self.esperando_inicio_programado
                        and self.current_item_id is not None
                        and getattr(self, 'current_item_tipo', None) in ["PELICULA", "VIVO"]
                    ):
                        self.enviar_vmix("OverlayInput1In", Input=logo_key)
                    else:
                        self.enviar_vmix("OverlayInput1Off", Input=logo_key)
                        
            threading.Thread(target=_async_update, daemon=True).start()

    def avanzar_al_siguiente_dia_seguro(self):
        dias = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
        dia_actual = self.cfg_dia_actual
        if dia_actual in dias:
            idx_actual = dias.index(dia_actual)
            siguiente_idx = (idx_actual + 1) % 7
            self._dia_cambiado_ok = False
            def actualizar_ui():
                self.combo_filtro_dia.current(siguiente_idx)
                self.actualizar_config_desde_ui()
                self.dia_motor_activo = dias[siguiente_idx]
                self.cargar_datos_desde_db()
                self._dia_cambiado_ok = True
            self.root.after(0, actualizar_ui)
            while not getattr(self, '_dia_cambiado_ok', False):
                time.sleep(0.1)
                
    def guardar_overlays_antes_tanda(self):
        if self.restauracion_overlays_pendiente:
            return

        # Primero conserva lo que TopoPro ya sabe que está persistente.
        guardados = {
            int(numero): str(input_guardado)
            for numero, input_guardado in self.overlays_persistentes.items()
            if (
                2 <= int(numero) <= 8
                and self.overlay_post_tanda.get(int(numero), False)
                and input_guardado
            )
        }

        # Completa o verifica con el estado real informado por vMix.
        try:
            r = requests.get(self.cfg_vmix_url, timeout=2)
            if r.status_code == 200:
                root_xml = ET.fromstring(r.content)
                for overlay in root_xml.findall(".//overlays/overlay"):
                    try:
                        numero = int(
                            overlay.get("number")
                            or overlay.get("index")
                            or 0
                        )
                    except Exception:
                        continue

                    valor = (
                        overlay.text
                        or overlay.get("key")
                        or overlay.get("input")
                        or ""
                    ).strip()

                    if (
                        2 <= numero <= 8
                        and self.overlay_post_tanda.get(numero, False)
                        and valor
                        and valor != "0"
                    ):
                        guardados[numero] = valor
        except Exception as e:
            self.log_monitor(
                trf("overlay_read_error_before_break", error=e),
                "ALERTA"
            )

        self.overlays_guardados_tanda = guardados
        self.restauracion_overlays_pendiente = True
        self.overlays_persistentes = {}

        for numero in range(1, 9):
            self.enviar_vmix(f"OverlayInput{numero}Off")

        detalle = ", ".join(
            f"O{numero}={valor}" for numero, valor in guardados.items()
        ) or tr("none_to_restore")
        self.log_monitor(
            trf("break_overlays_off", detalle=detalle),
            "INFO"
        )

    def restaurar_overlays_despues_tanda(self):
        if not self.restauracion_overlays_pendiente:
            return

        for numero in range(2, 9):
            input_guardado = self.overlays_guardados_tanda.get(numero)
            if self.overlay_post_tanda.get(numero, False) and input_guardado:
                self.enviar_vmix(f"OverlayInput{numero}In", Input=input_guardado)
                self.overlays_persistentes[numero] = input_guardado
                self.log_monitor(
                    trf("post_break_overlay_restored", numero=numero),
                    "OK"
                )

        self.overlays_guardados_tanda = {}
        self.restauracion_overlays_pendiente = False

    def reafirmar_overlays_persistentes(self):
        """Mantiene activos los overlays restaurados al pasar por otros elementos."""
        if self.current_item_tipo == "TANDA":
            return

        for numero, input_guardado in list(self.overlays_persistentes.items()):
            if not self.overlay_post_tanda.get(numero, False) or not input_guardado:
                continue
            self.enviar_vmix(f"OverlayInput{numero}In", Input=input_guardado)

    def obtener_primer_item_reproducible_dia(self, dia):
        """Lee el primer elemento principal real de un día sin tocar la interfaz."""
        conn = sqlite3.connect(DB_NAME, timeout=3)
        try:
            row = conn.execute(
                """SELECT id, tipo, nombre, path, duracion, seek
                   FROM playlist
                   WHERE (parent_id = 0 OR parent_id IS NULL)
                     AND dia_semana = ?
                   ORDER BY orden ASC, id ASC
                   LIMIT 1""",
                (dia,)
            ).fetchone()
        finally:
            conn.close()

        if not row:
            return None

        return {
            "id": row[0], "tipo": row[1], "nombre": row[2], "path": row[3],
            "duracion": row[4], "seek": row[5], "subtasks": [], "dia_semana": dia
        }

    def obtener_siguiente_archivo(self, indice_actual, permitir_despues_de_vivo=False):
        """Busca el siguiente archivo sin alterar la carga inicial de vMix.

        Primero revisa el día visible. Al llegar al final busca el primer elemento
        real de los días siguientes, omitiendo días vacíos. Después del domingo
        vuelve al lunes. No atraviesa un VIVO programado.
        """
        siguiente_indice = indice_actual + 1

        if (
            self.ultimo_indice_programacion_hoy is not None
            and siguiente_indice > self.ultimo_indice_programacion_hoy
        ):
            return None, None

        while siguiente_indice < len(self.items_playlist):
            if (
                self.ultimo_indice_programacion_hoy is not None
                and siguiente_indice > self.ultimo_indice_programacion_hoy
            ):
                return None, None
            siguiente = self.items_playlist[siguiente_indice]

            if siguiente["tipo"] == "VIVO" and not permitir_despues_de_vivo:
                return None, None

            if siguiente["tipo"] in ("PELICULA", "TANDA") and siguiente.get("path"):
                return siguiente_indice, siguiente

            siguiente_indice += 1

        dias = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
        dia_actual = self.cfg_dia_actual
        if dia_actual not in dias:
            return None, None

        idx_actual = dias.index(dia_actual)
        item_actual_id = None
        if 0 <= indice_actual < len(self.items_playlist):
            item_actual_id = self.items_playlist[indice_actual].get("id")

        for paso in range(1, 8):
            dia_candidato = dias[(idx_actual + paso) % 7]
            primero = self.obtener_primer_item_reproducible_dia(dia_candidato)
            if primero is None:
                continue

            # El primer elemento real manda: no se salta por encima de un VIVO.
            if primero["tipo"] == "VIVO":
                return None, None

            if primero["tipo"] in ("PELICULA", "TANDA") and primero.get("path"):
                # Si toda la semana contiene solamente el mismo elemento, se permite
                # precargarlo para que la programación vuelva al principio.
                self.log_monitor(trf("weekly_preload", dia_actual=dia_actual, dia_candidato=dia_candidato, nombre=primero['nombre']), "INFO")
                return 0, primero

            return None, None

        return None, None

    def normalizar_hora_inicio(self, valor):
        """Convierte valores de Excel o texto a HH:MM:SS. Vacío significa inicio inmediato."""
        if valor is None:
            return ""
        if isinstance(valor, float) and 0 <= valor < 1:
            total = int(round(valor * 86400)) % 86400
            return f"{total // 3600:02d}:{(total % 3600) // 60:02d}:{total % 60:02d}"
        if hasattr(valor, "strftime"):
            try:
                return valor.strftime("%H:%M:%S")
            except Exception:
                pass
        texto = str(valor).strip()
        if not texto or texto.lower() in ("nan", "nat", "none"):
            return ""
        for formato in ("%H:%M:%S", "%H:%M"):
            try:
                return datetime.strptime(texto, formato).strftime("%H:%M:%S")
            except ValueError:
                continue
        raise ValueError(f"Hora Inicio inválida: {texto}. Usá HH:MM o HH:MM:SS")

    def obtener_datetime_inicio_hoy(self, hora_texto):
        hora = datetime.strptime(hora_texto, "%H:%M:%S").time()
        ahora = datetime.now()
        return datetime.combine(ahora.date(), hora)


    def segundos_de_hora(self, hora_texto):
        """Convierte una hora HH:MM:SS en segundos desde medianoche."""
        horas, minutos, segundos = [int(valor) for valor in hora_texto.split(":")]
        return horas * 3600 + minutos * 60 + segundos


    def obtener_inicio_programado(self, indice):
        """Fecha y hora en que el ítem debe salir al aire según el schedule,
        tomando la fecha del día que está emitiendo el motor (no la de hoy:
        a las 00:00:10 el último ítem del día anterior sigue siendo de ayer)."""
        if (
            self.ultimo_indice_programacion_hoy is None
            or not (0 <= indice <= self.ultimo_indice_programacion_hoy)
            or indice >= len(self.items_playlist)
        ):
            return None
        item = self.items_playlist[indice]
        hora_texto = (item.get("hora_inicio") or "").strip()
        if not hora_texto or item.get("id") is None:
            return None
        try:
            hora = datetime.strptime(hora_texto, "%H:%M:%S").time()
        except Exception:
            return None
        fecha = self.fecha_programacion_activa or datetime.now().date()
        return datetime.combine(fecha, hora)

    def calcular_fin_programado(self, indice):
        """Devuelve (fin, es_ultimo): la hora en que el ítem debe dejar el aire
        según el schedule, o (None, False) si no se puede calcular.
        Es la hora de inicio del siguiente ítem; para el último del día es su
        inicio más su duración."""
        inicio = self.obtener_inicio_programado(indice)
        if inicio is None:
            return None, False
        siguiente = self.obtener_inicio_programado(indice + 1)
        if siguiente is not None:
            return siguiente, False
        if indice == self.ultimo_indice_programacion_hoy:
            duracion = int(self.items_playlist[indice].get("duracion") or 0)
            if duracion > 0:
                return inicio + timedelta(seconds=duracion), True
        return None, False

    def registrar_retardo_cambio(self, segundos):
        """Promedia lo que tardó el último cambio de ítem (sin contar la
        salida a NEGRO, que se calcula aparte)."""
        segundos = max(0.0, min(5.0, float(segundos)))
        self.retardo_cambio_estimado = (
            0.7 * self.retardo_cambio_estimado + 0.3 * segundos
        )

    def anticipacion_cambio(self, indice_actual):
        """Segundos antes de la hora del siguiente ítem en que hay que empezar
        el cambio para que el siguiente salga al aire a su hora exacta: el
        retardo medido de los comandos (incluye cargar el input si el archivo
        no quedó precargado; el que sale sigue al aire mientras tanto)."""
        return self.retardo_cambio_estimado

    def obtener_indices_programacion_hoy(self):
        """
        Devuelve solamente las filas del día actual.

        Cuando las horas bajan, por ejemplo de 23:49:00 a 00:19:00,
        considera que desde ahí comienza el día siguiente.
        """
        indices = []
        ultima_hora = None

        for indice, item in enumerate(self.items_playlist):
            hora_texto = (item.get("hora_inicio") or "").strip()

            if not hora_texto:
                continue

            try:
                hora_segundos = self.segundos_de_hora(hora_texto)
            except Exception:
                continue

            if ultima_hora is not None and hora_segundos < ultima_hora:
                self.log_monitor(
                    trf("day_limit_ignored_rows", hora=hora_texto),
                    "ALERTA"
                )
                break

            indices.append(indice)
            ultima_hora = hora_segundos

        self.ultimo_indice_programacion_hoy = (
            indices[-1] if indices else None
        )

        return indices

    def poner_negro_y_limpiar_al_iniciar(self):
        """Deja vMix en un estado seguro antes de buscar el evento correcto."""
        try:
            negro_key = self.resolver_input(BLACK_INPUT) or BLACK_INPUT
            self.enviar_vmix("Cut", Input=negro_key, verificar=True)
            time.sleep(0.2)
            self.limpiar_estado_lista()
            self.retirar_input(self.input_aire_key)
            self.input_aire_key = None
            # Con NEGRO al aire se borran también los que quedaron de antes.
            self.borrar_inputs_playout(todos=True)
            self.log_monitor(tr("safe_start_black"), "OK")
        except Exception as e:
            self.log_monitor(trf("safe_start_error", error=e), "ERROR")

    def calcular_inicio_segun_reloj(self):
        """
        Devuelve (indice, atraso_segundos).

        - Si existe un evento vigente, devuelve ese evento.
        - Si estamos en un hueco, devuelve el siguiente evento futuro.
        - Ignora las filas pertenecientes al día siguiente.
        """
        ahora = datetime.now()
        candidatos = []

        indices_hoy = self.obtener_indices_programacion_hoy()

        for indice in indices_hoy:
            item = self.items_playlist[indice]
            hora_texto = (item.get("hora_inicio") or "").strip()

            if not hora_texto:
                continue

            try:
                inicio = self.obtener_datetime_inicio_hoy(hora_texto)
            except Exception:
                continue

            duracion = int(item.get("duracion") or 0)

            if duracion <= 0:
                duracion = 10

            # Nunca permite que un evento del día actual se extienda
            # más allá de las 24:00.
            medianoche_siguiente = datetime.combine(
                ahora.date() + timedelta(days=1),
                datetime.min.time()
            )

            fin = min(
                inicio + timedelta(seconds=duracion),
                medianoche_siguiente
            )

            candidatos.append((indice, inicio, fin))

        if not candidatos:
            return None, 0

        # Buscar el evento vigente.
        for indice, inicio, fin in candidatos:
            if inicio <= ahora < fin:
                atraso = max(
                    0,
                    int((ahora - inicio).total_seconds())
                )
                return indice, atraso

        # Buscar el próximo evento futuro.
        for indice, inicio, _fin in candidatos:
            if ahora < inicio:
                return indice, 0

        # Terminó la programación válida del día.
        return None, 0

    def preparar_sincronizacion_inicial(self):
        indice, atraso = self.calcular_inicio_segun_reloj()

        if indice is None:
            self.root.after(
                0,
                lambda: self.lbl_ahora_mirando.config(
                    text=tr("day_schedule_finished")
                )
            )
            return False

        self.current_loop_idx = indice
        self.atraso_inicial_segundos = atraso
        self.sincronizacion_inicial_realizada = True

        item = self.items_playlist[indice]
        hora_texto = (item.get("hora_inicio") or "").strip()

        evento_futuro = False

        if atraso == 0 and hora_texto:
            try:
                inicio = self.obtener_datetime_inicio_hoy(hora_texto)
                evento_futuro = datetime.now() < inicio
            except Exception:
                evento_futuro = False

        # Esto evita que la grilla diga AL AIRE antes de la hora.
        self.esperando_inicio_programado = evento_futuro

        self.root.after(
            0,
            self.recalcular_grilla_horarios,
            indice
        )

        if evento_futuro:
            self.root.after(
                0,
                lambda: self.lbl_ahora_mirando.config(
                    text=trf("waiting_start_at", time=hora_texto)
                )
            )

        return True

    def mostrar_alerta_precarga(self, item, detalle):
        if self.alerta_precarga_mostrada:
            return
        self.alerta_precarga_mostrada = True
        mensaje = (
            "No se pudo precargar el archivo:\n\n"
            f"{item.get('path', '')}\n\n"
            f"Inicio programado: {item.get('hora_inicio') or 'sin horario'}\n\n"
            f"Detalle: {detalle}\n\n"
            "TopoPro seguirá reintentando automáticamente."
        )
        messagebox.showerror(tr("x_preload_error"), mensaje)

    def forzar_negro_y_detener_playout(self):
        """
        Fuerza NEGRO en Output y pone en pausa los inputs del Playout.

        Se ejecuta repetidamente durante una espera. Usa Pause y no Stop:
        Stop vuelve al inicio y perdería el seek del input precargado.
        Mientras sale una tanda manual suelta no toca el aire: la tanda
        manual (y el relleno manual) tienen prioridad sobre el NEGRO de las esperas.
        """
        if self.tanda_suelta_activa or self.relleno_pisando:
            return True
        try:
            negro_key = self.resolver_input(BLACK_INPUT) or BLACK_INPUT

            # Output obligatoriamente en NEGRO.
            self.enviar_vmix(
                "Cut",
                Input=negro_key,
                verificar=True
            )

            time.sleep(0.08)

            for key in (self.input_aire_key, self.input_precargado_key):
                if key:
                    self.enviar_vmix("Pause", Input=key, verificar=True)

            time.sleep(0.05)

            return True

        except Exception as e:
            self.log_monitor(trf("force_black_error", error=e), "ERROR")
            return False        

    def intentar_precarga_programada(self, item):
        ruta_final = self.obtener_ruta_vmix(
            item.get("path", "")
        )

        if not ruta_final or not os.path.exists(ruta_final):
            return (
                False,
                "El archivo no existe o la ruta de red no está disponible."
            )

        try:
            self.forzar_negro_y_detener_playout()
            self.limpiar_estado_lista()

            # Se carga ya posicionado en su seek: la lectura del principio y el
            # salto pasan ahora, fuera del aire.
            seek_ms = int(item.get("seek") or 0) * 1000
            key = self.cargar_input_archivo(ruta_final, seek_ms)
            if key is None:
                return False, tr("input_not_created")

            # Mostrarlo en Preview.
            self.enviar_vmix("PreviewInput", Input=key, verificar=True)

            self.registrar_precarga(item, key, seek_ms)

            # Verificación final: NEGRO en Output.
            self.forzar_negro_y_detener_playout()

            self.alerta_precarga_mostrada = False

            return True, ""

        except Exception as e:
            return False, str(e)

    def esperar_inicio_programado(self, item):
        hora_inicio = item.get("hora_inicio", "")

        if not hora_inicio:
            return True

        # Se adelanta lo que tarda el cambio para que salga al aire a la hora exacta.
        inicio = self.obtener_datetime_inicio_hoy(hora_inicio) - timedelta(
            seconds=self.retardo_cambio_estimado
        )

        if datetime.now() >= inicio:
            return True

        self.esperando_inicio_programado = True

        self.root.after(
            0,
            lambda: self.lbl_ahora_mirando.config(
                text=trf("waiting_start_at", time=hora_inicio)
            )
        )

        self.root.after(
            0,
            self.recalcular_grilla_horarios,
            self.current_loop_idx
        )

        # Al comenzar la espera, NEGRO obligatorio.
        self.forzar_negro_y_detener_playout()

        requiere_precarga = item.get("tipo") != "VIVO"

        self.esperar_precarga_en_curso()
        precarga_ok = (
            requiere_precarga
            and self.es_precarga_de(item)
        ) or not requiere_precarga

        ultimo_intento = 0.0
        ultimo_control_negro = 0.0

        while self.motor_encendido and datetime.now() < inicio:
            ahora_timestamp = time.time()
            faltan = (inicio - datetime.now()).total_seconds()

            # Cada segundo comprueba que siga NEGRO y detenido.
            if ahora_timestamp - ultimo_control_negro >= 1:
                ultimo_control_negro = ahora_timestamp
                self.forzar_negro_y_detener_playout()

            if faltan <= PRELOAD_BEFORE_SECONDS and not precarga_ok:
                if (
                    ahora_timestamp - ultimo_intento
                    >= PRELOAD_RETRY_SECONDS
                    or ultimo_intento == 0
                ):
                    ultimo_intento = ahora_timestamp

                    precarga_ok, detalle = (
                        self.intentar_precarga_programada(item)
                    )

                    if not precarga_ok:
                        self.root.after(
                            0,
                            self.mostrar_alerta_precarga,
                            item,
                            detalle
                        )

            time.sleep(0.20)

        if not self.motor_encendido:
            self.esperando_inicio_programado = False
            return False

        # Si llegó la hora y todavía no pudo cargar el archivo,
        # continúa intentando sin poner algo incorrecto al aire.
        while self.motor_encendido and not precarga_ok:
            self.forzar_negro_y_detener_playout()

            precarga_ok, detalle = (
                self.intentar_precarga_programada(item)
            )

            if not precarga_ok:
                self.root.after(
                    0,
                    self.mostrar_alerta_precarga,
                    item,
                    detalle
                )
                time.sleep(PRELOAD_RETRY_SECONDS)

        # Último control antes de salir al aire.
        self.forzar_negro_y_detener_playout()

        self.esperando_inicio_programado = False

        self.root.after(
            0,
            self.recalcular_grilla_horarios,
            self.current_loop_idx
        )

        return self.motor_encendido

    def iniciar_grabacion_si_corresponde(self, item):
        if any(sub.get("tipo") == "GRABAR" and not sub.get("accion") for sub in item.get("subtasks", [])):
            respuesta = self.enviar_vmix("StartRecording", verificar=True)
            if respuesta is not None and respuesta.status_code == 200:
                self.grabacion_iniciada_por_topopro = True
                for sub in item.get("subtasks", []):
                    if sub.get("tipo") == "GRABAR" and not sub.get("accion"):
                        sub["ejecutada"] = True
                        self.root.after(0, self.marcar_subtask_estado, sub["id"], 'subtask_activa')

    def detener_grabacion_topopro(self):
        if self.grabacion_iniciada_por_topopro:
            self.enviar_vmix("StopRecording", verificar=True)
            self.grabacion_iniciada_por_topopro = False

    def preparar_archivo_actual(self, item, seek_ms=0):
        """Carga el archivo como input propio cuando no quedó precargado. El que
        está al aire sigue al aire mientras tanto. Devuelve la key, o None si
        vMix no creó el input."""
        self.limpiar_estado_lista()
        key = self.cargar_input_archivo(self.obtener_ruta_vmix(item["path"]), seek_ms)
        if key is not None:
            self.log_monitor(trf("list_initialized", nombre=item['nombre']), "OK")
        return key

    # --- Reemplazo de Director: archivo que falta o que vMix no puede abrir ---

    def pedir_reemplazo(self, item):
        """Le avisa a Director con tiempo (desde la precarga) que este ítem no va a poder salir."""
        try:
            reemplazo.pedir(1, reemplazo.clave_item(item), int(item.get("duracion") or 0))
        except Exception:
            pass

    def iniciar_reemplazo(self, item, trans_tipo, trans_ms):
        """En vez de NEGRO, pasa videos de la carpeta de relleno de Director por la
        duración del ítem. False si Director no está (queda el NEGRO de siempre)."""
        self.detener_reemplazo()
        duracion = int(item.get("duracion") or 0)
        if duracion <= 0 or not reemplazo.director_disponible():
            return False
        detener = threading.Event()
        estado = {"detener": detener, "fallo": False, "hilo": None}
        nombre = item.get("nombre") or ""

        def cargar(ruta):
            # Director da la ruta de su carpeta; acá se adapta al mezclador (D:\ o \\IP\...).
            return self.cargar_input_archivo(self.obtener_ruta_vmix(ruta), 0)

        def al_aire(key):
            self.enviar_vmix("Play", Input=key)
            time.sleep(0.1)
            self.transicionar_a(key, trans_tipo, trans_ms)
            saliente, self.input_aire_key = self.input_aire_key, key
            if saliente and saliente != key:
                self.retirar_input(saliente)
            self.borrar_inputs_retirados_luego(trans_ms / 1000 + BORRAR_INPUT_DESPUES_SEGUNDOS)

        def quitar(key):
            self.retirar_input(key)
            self.borrar_inputs_retirados_luego(1)

        def mostrar(texto):
            self.root.after(0, lambda: self.lbl_ahora_mirando.config(text=texto))

        def correr():
            archivos = reemplazo.obtener(1, reemplazo.clave_item(item), duracion, cancelado=detener.is_set)
            if detener.is_set():
                return
            if not archivos:
                estado["fallo"] = True
                self.log_monitor(trf("replacement_none", nombre=nombre), "ALERTA")
                mostrar(trf("missing_file_black", name=nombre))
                return
            self.log_monitor(trf("replacement_log", nombre=nombre, n=len(archivos), seg=duracion), "ALERTA")
            mostrar(trf("replacement_on_air", name=nombre))
            reproductor = reemplazo.Reproductor(
                archivos, cargar, al_aire, quitar, detener,
                pausado=lambda: self.relleno_pisando or self.tanda_suelta_activa)
            reproductor.correr()
            if reproductor.fallo and not detener.is_set():
                estado["fallo"] = True
                self.log_monitor(trf("replacement_none", nombre=nombre), "ALERTA")
                mostrar(trf("missing_file_black", name=nombre))

        estado["hilo"] = threading.Thread(target=correr, daemon=True, name="reemplazo-lista1")
        self.reemplazo_actual = estado
        estado["hilo"].start()
        return True

    def reemplazo_en_curso(self):
        estado = self.reemplazo_actual
        return estado is not None and not estado["fallo"]

    def detener_reemplazo(self):
        estado, self.reemplazo_actual = self.reemplazo_actual, None
        if estado is not None:
            estado["detener"].set()
            hilo = estado["hilo"]
            if hilo is not None and hilo is not threading.current_thread():
                hilo.join(5)

    def precargar_siguiente_archivo(self, indice_actual, desde_vivo=False):
        """Carga el próximo video o tanda como input propio, ya en pausa en su
        seek, mientras el actual sigue al aire. Corre en un hilo para no frenar
        la espera del ítem actual (subtareas, corte por horario)."""
        if self.precarga_realizada:
            return

        siguiente_idx, siguiente = self.obtener_siguiente_archivo(
            indice_actual,
            permitir_despues_de_vivo=desde_vivo
        )
        if siguiente is None:
            return

        ruta_siguiente = self.obtener_ruta_vmix(siguiente["path"])

        if not ruta_siguiente or not os.path.exists(ruta_siguiente):
            self.log_monitor(
                trf("preload_skipped_missing", nombre=siguiente['nombre'], ruta=ruta_siguiente),
                "ALERTA"
            )
            self.pedir_reemplazo(siguiente)
            return

        self.precarga_realizada = True
        token = self.precarga_token
        seek_ms = int(siguiente.get("seek") or 0) * 1000
        origen = tr("origin_live") if desde_vivo else tr("origin_file")

        def _precargar():
            key = self.cargar_input_archivo(ruta_siguiente, seek_ms)
            if key is None:
                self.log_monitor(trf("preload_input_failed", nombre=siguiente['nombre'], ruta=ruta_siguiente), "ALERTA")
                self.pedir_reemplazo(siguiente)
                return
            if token != self.precarga_token:
                # Mientras cargaba ya se hizo el cambio: este input sobra.
                self.retirar_input(key)
                return
            self.registrar_precarga(siguiente, key, seek_ms)
            self.log_monitor(trf("preload_from", origen=origen, nombre=siguiente['nombre'], ruta=ruta_siguiente), "INFO")

        self.precarga_hilo = threading.Thread(target=_precargar, daemon=True, name="precarga")
        self.precarga_hilo.start()

    def es_borde_de_tanda(self, indice):
        """True en la entrada o la salida de una tanda: una TANDA pegada a un
        ítem que no es TANDA (donde van la apertura y el cierre)."""
        if not (0 <= indice < len(self.items_playlist)):
            return False
        if self.items_playlist[indice].get("tipo") != "TANDA":
            return False
        vecinos = [self.items_playlist[i] for i in (indice - 1, indice + 1) if 0 <= i < len(self.items_playlist)]
        return len(vecinos) < 2 or any(v.get("tipo") != "TANDA" for v in vecinos)

    def esperar_precarga_en_curso(self, limite=10.0):
        hilo = self.precarga_hilo
        if hilo is not None and hilo.is_alive() and hilo is not threading.current_thread():
            hilo.join(limite)

    def registrar_precarga(self, item, key, seek_ms):
        self.input_precargado_key = key
        self.precarga_item = item
        self.precarga_seek_ms = seek_ms
        self.archivo_precargado_id = item.get("id")
        self.precarga_realizada = True

    def es_precarga_de(self, item):
        """True si el input precargado es el de `item` (los ítems manuales no tienen id)."""
        if not self.input_precargado_key or item is None:
            return False
        if item.get("id") is not None:
            return self.archivo_precargado_id == item.get("id")
        return self.precarga_item is item

    def tomar_precarga(self):
        """Saca la key precargada del estado de precarga: pasa a ser la que sale al aire."""
        key = self.input_precargado_key
        self.input_precargado_key = None
        self.limpiar_estado_lista()
        return key

    def limpiar_estado_lista(self):
        """Descarta la precarga; su input se borra junto con los otros retirados."""
        self.precarga_token += 1
        self.retirar_input(self.input_precargado_key)
        self.input_precargado_key = None
        self.precarga_item = None
        self.precarga_seek_ms = 0
        self.archivo_precargado_id = None
        self.precarga_realizada = False

    # --- Inputs de archivo del Playout ---

    @staticmethod
    def leer_inputs_playout_guardados():
        try:
            return [str(k) for k in json.loads(PLAYOUT_INPUTS_FILE.read_text(encoding="utf-8")) if k]
        except Exception:
            return []

    def guardar_inputs_playout(self):
        try:
            PLAYOUT_INPUTS_FILE.write_text(json.dumps(self.inputs_playout), encoding="utf-8")
        except OSError:
            pass

    def cargar_input_archivo(self, ruta, seek_ms=0):
        """Agrega `ruta` como input de video propio, lo deja en pausa en
        `seek_ms` y devuelve su key (None si vMix no lo creó)."""
        antes = self.leer_inputs_vmix()
        if antes is None:
            return None
        try:
            requests.get(self.cfg_vmix_url, params={"Function": "AddInput", "Value": f"Video|{ruta}"}, timeout=5)
        except Exception as e:
            self.log_monitor(trf("vmix_function_error", funcion="AddInput", error=e), "ERROR")
            return None
        nombre = os.path.basename(ruta).lower()
        # Un archivo por red puede tardar varios segundos en aparecer en vMix;
        # si se abandona antes, el input queda huérfano y nunca se borra.
        limite = time.time() + 20
        while time.time() < limite:
            time.sleep(0.25)
            ahora = self.leer_inputs_vmix() or {}
            nuevos = [key for key in ahora if key and key not in antes]
            # Otro programa puede agregar inputs al mismo tiempo: se prefiere el
            # que lleva el nombre del archivo.
            propios = [key for key in nuevos if nombre in ahora[key] or os.path.splitext(nombre)[0] in ahora[key]]
            elegidos = propios or (nuevos if len(nuevos) == 1 else [])
            if elegidos:
                key = elegidos[0]
                with self.inputs_playout_lock:
                    self.inputs_playout.append(key)
                    self.guardar_inputs_playout()
                self.enviar_vmix("Pause", Input=key)
                if seek_ms > 0:
                    self.enviar_vmix("SetPosition", Input=key, Value=str(int(seek_ms)))
                return key
        return None

    def input_existe(self, key):
        return bool(key) and key in (self.leer_inputs_vmix() or {})

    # --- Empalme con zoom ---

    def empalme_para(self, indice, item):
        """Segundos de empalme para el ítem que está al aire (0 = cambio normal). Sólo si Titles
        tiene el empalme activo y está abierto, el ítem es un archivo y lo que sigue no es una tanda."""
        segundos = leer_empalme_titles()
        if not segundos or item.get("tipo") != "PELICULA" or self.proximo_idx_forzado is not None:
            return 0
        if indice + 1 >= len(self.items_playlist) or (
                self.ultimo_indice_programacion_hoy is not None and indice >= self.ultimo_indice_programacion_hoy):
            return 0
        if str(self.items_playlist[indice + 1].get("tipo") or "").upper() == "TANDA":
            return 0
        if int(item.get("duracion") or 0) <= segundos + EMPALME_MARGEN_SEGUNDOS:
            return 0
        return segundos

    def reevaluar_empalme(self, indice, item, empalme, faltan_fin):
        """Con el ítem al aire: el empalme que corresponde ahora (en Titles se pudo prender, apagar
        o cambiar después de que entró). faltan_fin = segundos hasta su final sin empalme. Sólo
        cambia si el nuevo cambio queda a más de EMPALME_MARGEN_SEGUNDOS, así Titles llega a armarlo."""
        nuevo = self.empalme_para(indice, item)
        if nuevo == empalme or faltan_fin - max(nuevo, empalme) <= EMPALME_MARGEN_SEGUNDOS:
            return empalme
        return nuevo

    def estirar_por_empalme(self, item, key, duracion_total):
        """Al entrar después de un empalme: segundos a sumarle a este ítem para que la grilla
        quede exacta (salió N s antes). Sólo si su archivo los tiene; un VIVO, siempre."""
        pendiente, self.empalme_pendiente = self.empalme_pendiente, None
        if not pendiente:
            return 0
        segundos = pendiente["segundos"]
        if item.get("tipo") == "VIVO":
            return segundos
        estado = self.leer_estado_input(key) if key else None
        sobra = (estado["duracion"] / 1000 - (int(item.get("seek") or 0) + duracion_total)) if estado and estado["duracion"] > 0 else 0
        if sobra >= segundos - 0.5:
            self.log_monitor(trf("empalme_estira", nombre=item["nombre"], n=segundos), "OK")
            return segundos
        self.log_monitor(trf("empalme_adelanta", nombre=item["nombre"], n=segundos), "ALERTA")
        return 0

    def retirar_input(self, key):
        """Marca un input del Playout para borrarlo cuando ya no esté al aire."""
        pendiente = self.empalme_pendiente
        if key and pendiente and key == pendiente["saliente"]:
            # Termina de verse en su recuadro: no se borra hasta que acabe el empalme.
            self.inputs_protegidos[key] = pendiente["hasta"] + EMPALME_MARGEN_BORRADO
            self.borrar_inputs_retirados_luego(max(0, pendiente["hasta"] - time.time()) + EMPALME_MARGEN_BORRADO + 1)
        if key:
            with self.inputs_playout_lock:
                if key not in self.inputs_retirados:
                    self.inputs_retirados.append(key)

    def borrar_inputs_retirados_luego(self, segundos):
        def _borrar():
            time.sleep(segundos)
            self.borrar_inputs_playout()
        threading.Thread(target=_borrar, daemon=True, name="borrar-inputs").start()

    def borrar_inputs_playout(self, todos=False):
        """Borra en vMix los inputs retirados (o todos los del Playout). Nunca el
        que está en Output ni el que está al aire o precargado."""
        try:
            root_xml = ET.fromstring(requests.get(self.cfg_vmix_url, timeout=2).content)
        except Exception:
            return
        activo = (root_xml.findtext("active") or "").strip()
        existentes, en_output = set(), set()
        for entrada in root_xml.findall(".//input"):
            key = (entrada.get("key") or "").strip()
            existentes.add(key)
            if activo and activo in (key, (entrada.get("number") or "").strip()):
                en_output.add(key)
        with self.inputs_playout_lock:
            candidatos = list(self.inputs_playout if todos else self.inputs_retirados)
            protegidos = en_output | {self.input_aire_key, self.input_precargado_key}
            if not todos:
                # El que terminó con empalme sigue en su recuadro hasta el final.
                ahora = time.time()
                self.inputs_protegidos = {k: t for k, t in self.inputs_protegidos.items() if t > ahora}
                protegidos |= set(self.inputs_protegidos)
            borrar = [key for key in candidatos if key not in protegidos]
        for key in borrar:
            if key in existentes:
                self.enviar_vmix("RemoveInput", Input=key)
        with self.inputs_playout_lock:
            self.inputs_playout = [key for key in self.inputs_playout if key not in borrar]
            self.inputs_retirados = [key for key in self.inputs_retirados if key not in borrar]
            self.guardar_inputs_playout()

    def loop_scheduler(self):
        # Siempre comienza en NEGRO y con la lista limpia. Así ningún estado
        # anterior de vMix puede quedar reproduciéndose o salir al aire.
        # Si hay una tanda manual suelta al aire, primero la deja terminar.
        self.esperar_tanda_suelta()
        self.inputs_vmix_asegurados = False
        self.asegurar_inputs_vmix()
        self.poner_negro_y_limpiar_al_iniciar()
        self.asegurar_logo_en_vmix(forzar=True)
        time.sleep(0.5)
        self.fecha_programacion_activa = datetime.now().date()
        if not self.preparar_sincronizacion_inicial():
            self.motor_encendido = False
            return
        while (
            self.current_loop_idx < len(self.items_playlist)
            and (self.ultimo_indice_programacion_hoy is None or self.current_loop_idx <= self.ultimo_indice_programacion_hoy)
        ):
            if not self.motor_encendido: break
            try:
                item = self.items_playlist[self.current_loop_idx]

                self.current_item_id = item["id"]  
                self.current_item_tipo = item["tipo"]  
                self.debe_saltar = False

                if not self.inicio_programado_cumplido:
                    if not self.esperar_inicio_programado(item):
                        break
                    self.inicio_programado_cumplido = True

                    # Durante la espera el operador puede haber agregado o quitado
                    # subtareas. Recuperamos la versión más reciente antes de salir al aire.
                    item_actualizado = next((x for x in self.items_playlist if x.get("id") == item.get("id")), None)
                    if item_actualizado is not None:
                        item = item_actualizado
                        self.current_item_tipo = item["tipo"]

                # Una tanda manual suelta (tirada mientras no había nada al
                # aire) tiene prioridad: el ítem sale cuando ella termina.
                self.esperar_tanda_suelta()
                if not self.motor_encendido:
                    break

                # Desde acá se mide cuánto tarda el cambio hasta quedar al aire.
                inicio_cambio = time.monotonic()
                momento_al_aire = None

                self.root.after(0, self.marcar_en_vivo, item['id'], item['nombre'])
                self.registrar_en_log(item['tipo'], item['nombre'])
                atraso_item = self.atraso_inicial_segundos if self.sincronizacion_inicial_realizada else 0
                self.current_item_started_monotonic = time.monotonic()
                self.current_item_atraso_base = int(atraso_item or 0)
                self.current_subtasks_recovered = set()
                subtasks_efectivas = self.obtener_subtasks_efectivas(
                    item, self.current_loop_idx
                )
                self.current_subtasks_runtime = subtasks_efectivas
                for sub in subtasks_efectivas:
                    if sub.get("tipo") == "GRABAR" and not sub.get("accion"):
                        sub["ejecutada"] = False
                        self.root.after(0, self.marcar_subtask_estado, sub["id"], 'subtask_grabar')
                        continue
                    seek_sub = int(sub.get("seek") or 0)
                    dur_sub = max(1, int(sub.get("duracion") or 1))
                    fin_sub = seek_sub + dur_sub
                    sub.pop("_duracion_restante", None)
                    if atraso_item > 0 and atraso_item >= fin_sub:
                        sub["ejecutada"] = True
                        self.root.after(0, self.marcar_subtask_estado, sub["id"], 'subtask_hecha')
                    else:
                        sub["ejecutada"] = False
                        if atraso_item >= seek_sub:
                            sub["_duracion_restante"] = max(1, fin_sub - int(atraso_item))
                        self.root.after(0, self.marcar_subtask_estado, sub["id"], 'subtask_normal')

                archivo_faltante = False
                if item["tipo"] != "VIVO":
                    ruta_item = self.obtener_ruta_vmix(item.get("path", ""))
                    archivo_faltante = (
                        not ruta_item
                        or not os.path.exists(ruta_item)
                    )

                logo_target = self.obtener_logo_input_actual()
                logo_key = self.resolver_input(logo_target) or logo_target

                trans_tipo, trans_ms = normalizar_transicion(
                    item.get("transicion"), item.get("transicion_ms")
                )
                # Cada archivo sale de su propio input: ya no hay salida a NEGRO
                # entre dos archivos que descontar de este elemento.
                segundos_transicion = 0.0

                # Input del archivo que va a salir: el precargado (ya en pausa en
                # su seek) o, si no quedó precargado, se carga ahora mientras el
                # anterior sigue al aire.
                nuevo_key = None
                if item["tipo"] != "VIVO" and not archivo_faltante:
                    self.esperar_precarga_en_curso()
                    seek_final_ms = (
                        int(item.get("seek") or 0)
                        + int(atraso_item or 0)
                    ) * 1000
                    if self.es_precarga_de(item):
                        precarga_seek_ms = self.precarga_seek_ms
                        nuevo_key = self.tomar_precarga()
                        # Solo si cambió el atraso (sincronización inicial).
                        if seek_final_ms != precarga_seek_ms:
                            self.enviar_vmix("SetPosition", Input=nuevo_key, Value=str(seek_final_ms))
                        self.log_monitor(
                            trf("using_preloaded_file", nombre=item['nombre']),
                            "OK"
                        )
                    else:
                        nuevo_key = self.preparar_archivo_actual(item, seek_final_ms)
                    if nuevo_key is None:
                        archivo_faltante = True
                        self.log_monitor(
                            trf("input_load_failed", nombre=item['nombre']),
                            "ERROR"
                        )

                # El input que estaba al aire se borra cuando el nuevo ya salió.
                input_saliente = self.input_aire_key

                if archivo_faltante and self.iniciar_reemplazo(item, trans_tipo, trans_ms):
                    # Director reemplaza el archivo con videos de su carpeta de relleno
                    # por la misma duración; el anterior sigue hasta que sale el primero.
                    self.limpiar_estado_lista()

                elif archivo_faltante:
                    # Mantiene los overlays activos y ocupa el tiempo normal
                    # del bloque emitiendo NEGRO.
                    self.forzar_negro_y_detener_playout()
                    self.limpiar_estado_lista()
                    self.retirar_input(input_saliente)
                    self.input_aire_key = None
                    self.borrar_inputs_retirados_luego(BORRAR_INPUT_DESPUES_SEGUNDOS)

                    self.root.after(
                        0,
                        lambda nombre=item["nombre"]: self.lbl_ahora_mirando.config(
                            text=trf("missing_file_black", name=nombre)
                        )
                    )
                    self.log_monitor(
                        trf("missing_file_alert_detail", nombre=item['nombre']),
                        "ALERTA"
                    )

                elif item["tipo"] == "VIVO":
                    self.enviar_vmix("OverlayInput1Off", Input=logo_key)
                    self.restaurar_overlays_despues_tanda()

                    vivo_key = self.resolver_input(item['nombre'])
                    self.transicionar_a(vivo_key, trans_tipo, trans_ms)
                    momento_al_aire = time.monotonic()
                    time.sleep(0.1)
                    self.enviar_vmix("Play", Input=vivo_key)

                    # Con el VIVO al aire se borran el archivo anterior y
                    # cualquier precarga; la próxima se hace durante el VIVO.
                    self.limpiar_estado_lista()
                    self.retirar_input(input_saliente)
                    self.input_aire_key = None
                    self.borrar_inputs_retirados_luego(trans_ms / 1000 + BORRAR_INPUT_DESPUES_SEGUNDOS)

                    if self.logo_activo_usuario:
                        self.enviar_vmix("OverlayInput1In", Input=logo_key)

                else:
                    self.enviar_vmix("OverlayInput1Off", Input=logo_key)

                    if item["tipo"] == "TANDA":
                        self.guardar_overlays_antes_tanda()
                    else:
                        self.restaurar_overlays_despues_tanda()

                    self.enviar_vmix("Play", Input=nuevo_key)
                    time.sleep(0.1)
                    self.transicionar_a(nuevo_key, trans_tipo, trans_ms)
                    momento_al_aire = time.monotonic()
                    self.input_aire_key = nuevo_key

                    if input_saliente and input_saliente != nuevo_key:
                        self.retirar_input(input_saliente)
                    self.borrar_inputs_retirados_luego(trans_ms / 1000 + BORRAR_INPUT_DESPUES_SEGUNDOS)

                    if self.logo_activo_usuario and item["tipo"] != "TANDA":
                        self.enviar_vmix("OverlayInput1In", Input=logo_key)

                # Registro de emisión: qué salió, a qué hora y cómo.
                if archivo_faltante:
                    reemplazado = self.reemplazo_en_curso()
                    asrun.al_aire(1, item, asrun.REEMPLAZO if reemplazado else asrun.NEGRO, tarde=atraso_item)
                    self.avisar_celular("reemplazo" if reemplazado else "negro", item["nombre"])
                else:
                    asrun.al_aire(1, item, tarde=atraso_item)

                # GRABAR se inicia únicamente cuando el principal ya fue enviado al aire.
                # Nunca durante la espera del horario ni al agregar la subtarea.
                if not archivo_faltante:
                    self.iniciar_grabacion_si_corresponde(item)

                if momento_al_aire is not None:
                    self.registrar_retardo_cambio(
                        momento_al_aire - inicio_cambio - segundos_transicion
                    )

                # Corte por horario: el ítem deja el aire a la hora en que el
                # schedule pone al siguiente (adelantando el retardo del cambio y
                # la transición), así los segundos de cada cambio no se acumulan
                # a lo largo del día. Solo si este ítem salió en hora: si la
                # grilla fue empujada a propósito (tanda manual, etc.) se respeta
                # la duración como antes.
                fin_programado, fin_es_ultimo = self.calcular_fin_programado(self.current_loop_idx)
                inicio_programado = self.obtener_inicio_programado(self.current_loop_idx)
                if fin_programado is not None and inicio_programado is not None:
                    retraso_salida = (
                        (datetime.now() - inicio_programado).total_seconds()
                        - int(atraso_item or 0)
                    )
                    if retraso_salida > TOLERANCIA_CORTE_HORARIO_SEGUNDOS:
                        fin_programado = None

                duracion_total = item["duracion"] if item["duracion"] and item["duracion"] > 0 else 10
                duracion_espera = max(0, duracion_total - int(atraso_item or 0) - segundos_transicion)
                # Empalme con zoom: si este ítem entró N s antes (el anterior terminó en su
                # recuadro), queda N s más para que la grilla no se adelante.
                if not archivo_faltante:
                    duracion_espera += self.estirar_por_empalme(item, self.input_aire_key, duracion_total)
                # Y si este ítem termina con empalme, deja el aire N s antes.
                empalme = 0 if archivo_faltante else self.empalme_para(self.current_loop_idx, item)
                duracion_sin_empalme = duracion_espera
                if empalme:
                    duracion_espera = max(0, duracion_espera - empalme)
                inicio_espera = time.time()
                ultima_revision_empalme = inicio_espera
                vigilancia = {"intentos": 0, "agotada": False, "fin_avisado": False, "duracion_ms": 0}
                ultima_vigilancia = 0.0
                self.item_en_aire_activo = True
                while debe_seguir_esperando(self.extender_vivo_activo, time.time() - inicio_espera, duracion_espera):
                    if self.debe_saltar or not self.motor_encendido: break
                    if self.relleno_pisando:
                        # Relleno manual al aire: el ítem queda en pausa (sin contar
                        # tiempo ni cortar por horario) y sigue desde ahí al sacarlo.
                        # La grilla se corre lo que duró el relleno.
                        pausa_inicio = time.time()
                        archivo_al_aire = item["tipo"] != "VIVO" and self.input_aire_key
                        if archivo_al_aire:
                            self.enviar_vmix("Pause", Input=self.input_aire_key)
                        while self.relleno_pisando and self.motor_encendido and not self.debe_saltar:
                            time.sleep(0.2)
                        inicio_espera += time.time() - pausa_inicio
                        fin_programado = None
                        if archivo_al_aire and self.motor_encendido:
                            self.enviar_vmix("Play", Input=self.input_aire_key)
                        continue
                    if not archivo_faltante and time.time() - ultima_revision_empalme >= 2:
                        # El empalme se pudo prender o apagar en Titles con el ítem ya al aire.
                        ultima_revision_empalme = time.time()
                        faltan_fin = duracion_sin_empalme - (time.time() - inicio_espera)
                        if fin_programado is not None and not self.extender_vivo_activo:
                            anticipacion = 0 if fin_es_ultimo else self.anticipacion_cambio(self.current_loop_idx)
                            faltan_fin = min(faltan_fin, (fin_programado - datetime.now()).total_seconds() - anticipacion)
                        nuevo_empalme = self.reevaluar_empalme(self.current_loop_idx, item, empalme, faltan_fin)
                        if nuevo_empalme != empalme:
                            empalme = nuevo_empalme
                            duracion_espera = max(0, duracion_sin_empalme - empalme)
                            if not empalme:
                                self.empalme_info = None
                    faltan_para_corte = None
                    if fin_programado is not None and not self.extender_vivo_activo:
                        anticipacion = 0 if fin_es_ultimo else self.anticipacion_cambio(self.current_loop_idx)
                        faltan_para_corte = (
                            (fin_programado - datetime.now()).total_seconds() - anticipacion - empalme
                        )
                        if faltan_para_corte <= 0:
                            break
                    if empalme:
                        # Titles lee cuándo es el cambio para armar el zoom un instante antes.
                        cambio = inicio_espera + duracion_espera
                        if faltan_para_corte is not None:
                            cambio = min(cambio, time.time() + faltan_para_corte)
                        self.empalme_info = {"segundos": empalme, "cambio": round(cambio, 2), "item": item.get("id"),
                                             "saliente": self.input_aire_key, "entrante": self.input_precargado_key,
                                             "entrante_nombre": str(self.items_playlist[self.current_loop_idx + 1].get("nombre") or "")}
                    segundos_pasados_reales = time.time() - inicio_espera
                    segundos_pasados = segundos_pasados_reales + int(atraso_item or 0)
                    segundos_restantes = max(0, int(duracion_total - segundos_pasados))

                    if archivo_faltante and not self.reemplazo_en_curso():
                        self.forzar_negro_y_detener_playout()

                    # Vigila que vMix siga reproduciendo el input al aire. Se deja
                    # un margen al inicio (el cambio recién hecho) y cerca del corte
                    # (la transición al siguiente ya está en curso).
                    if (
                        item["tipo"] in ("PELICULA", "TANDA")
                        and not archivo_faltante
                        and segundos_pasados_reales >= 3
                        and (faltan_para_corte is None or faltan_para_corte > 2)
                        and segundos_restantes > 2
                        and time.time() - ultima_vigilancia >= 2
                    ):
                        ultima_vigilancia = time.time()
                        self.vigilar_playout_principal(
                            item,
                            int(item.get("seek") or 0) + segundos_pasados,
                            vigilancia
                        )

                    # Durante VIVO, Local Break necesita específicamente la
                    # próxima TANDA, no simplemente el siguiente archivo.
                    if (
                        item["tipo"] == "VIVO"
                        and segundos_pasados >= self.precarga_despues_segundos
                        and not self.precarga_realizada
                    ):
                        idx_tanda_local = self.buscar_tanda_local()
                        if idx_tanda_local is not None:
                            self.precargar_tanda_local(
                                idx_tanda_local,
                                motivo="VIVO + 10 SEGUNDOS"
                            )

                    # En PELICULA o TANDA conserva la precarga normal. Los ítems
                    # cortos (separadores de 5 s) precargan a la mitad de su
                    # duración, y la entrada y la salida de tanda a los 1,5 s,
                    # así el siguiente llega a cargarse aunque venga por red.
                    precarga_a_los = min(self.precarga_despues_segundos, duracion_total / 2)
                    if self.es_borde_de_tanda(self.current_loop_idx):
                        precarga_a_los = min(precarga_a_los, PRECARGA_BORDE_TANDA_SEGUNDOS)
                    if (
                        item["tipo"] in ("PELICULA", "TANDA")
                        and segundos_pasados >= precarga_a_los
                        and not self.precarga_realizada
                    ):
                        self.precargar_siguiente_archivo(
                            self.current_loop_idx,
                            desde_vivo=False
                        )

                    if not archivo_faltante:
                        for sub in subtasks_efectivas:
                            if sub.get("tipo") == "GRABAR" and not sub.get("accion"):
                                continue
                            if segundos_pasados >= sub["seek"] and not sub["ejecutada"]:
                                sub["ejecutada"] = True
                                self.root.after(
                                    0,
                                    self.marcar_subtask_estado,
                                    sub["id"],
                                    'subtask_activa'
                                )
                                self.lanzar_titulo_subtask(
                                    sub,
                                    item['nombre']
                                )
                    self.root.after(0, self.recalcular_grilla_horarios, self.current_loop_idx, segundos_restantes)
                    if faltan_para_corte is not None:
                        # Cerca del corte duerme justo lo que falta para no pasarse.
                        time.sleep(max(0.02, min(0.5, faltan_para_corte)))
                    else:
                        time.sleep(0.5)

                self.item_en_aire_activo = False
                asrun.cerrar(1, asrun.DETENIDO if not self.motor_encendido
                             else asrun.SALTADO if self.debe_saltar else asrun.FIN)
                # El último video del reemplazo queda como "al aire": el próximo ítem lo retira.
                self.detener_reemplazo()
                self.detener_grabacion_topopro()
                # Terminó con empalme (no lo cortó el operador): el que sale sigue N s en su recuadro.
                if empalme and self.motor_encendido and not self.debe_saltar and self.input_aire_key:
                    self.empalme_pendiente = {"saliente": self.input_aire_key, "segundos": empalme,
                                              "hasta": time.time() + empalme}
                    self.log_monitor(trf("empalme_inicio", nombre=item["nombre"], n=empalme), "INFO")
                else:
                    self.empalme_pendiente = None
                self.empalme_info = None

                # El atraso por reloj se usa solamente en el primer evento recuperado.
                self.atraso_inicial_segundos = 0
                self.sincronizacion_inicial_realizada = False

                if self.debe_reiniciar:
                    self.debe_reiniciar = False; self.proximo_idx_forzado = None
                    self.inicio_programado_cumplido = False
                    if not self.preparar_sincronizacion_inicial():
                        break
                elif self.resincronizar_al_reloj:
                    # Se apagó "Extender vivo": en vez de pasar ciegamente al
                    # siguiente ítem de la lista, se recalcula con el reloj
                    # cuál es el que corresponde ahora (y con qué atraso,
                    # para que si es un archivo arranque ya adelantado en el
                    # punto correcto en vez de desde cero).
                    self.resincronizar_al_reloj = False; self.proximo_idx_forzado = None
                    self.inicio_programado_cumplido = False
                    if not self.preparar_sincronizacion_inicial():
                        break
                elif self.proximo_idx_forzado is not None: 
                    self.current_loop_idx = self.proximo_idx_forzado; self.proximo_idx_forzado = None  
                else: 
                    self.current_loop_idx += 1
                
                if (
                    self.ultimo_indice_programacion_hoy is not None
                    and self.current_loop_idx > self.ultimo_indice_programacion_hoy
                ):
                    self.root.after(
                        0,
                        lambda: self.lbl_ahora_mirando.config(
                            text=tr("day_finished_waiting_midnight")
                        )
                    )

                    # Mantiene NEGRO hasta que cambie realmente el día.
                    self.forzar_negro_y_detener_playout()

                    # Espera solo mientras siga siendo el día de la programación
                    # activa. Se compara contra esa fecha y no contra la fecha en
                    # que arrancó el último elemento: si el último elemento salió
                    # atrasado después de las 00:00 (ej. intro 23:59:20 emitido a
                    # las 00:00:26), antes se quedaba en negro hasta la medianoche
                    # siguiente sin pasar nunca al día nuevo.
                    fecha_actual = self.fecha_programacion_activa or datetime.now().date()

                    while (
                        self.motor_encendido
                        and datetime.now().date() <= fecha_actual
                    ):
                        self.forzar_negro_y_detener_playout()
                        time.sleep(1)

                    if not self.motor_encendido:
                        break

                    # Ya pasó medianoche: cambia al Excel del día siguiente.
                    self.avanzar_al_siguiente_dia_seguro()
                    self.fecha_programacion_activa = fecha_actual + timedelta(days=1)

                    self.current_loop_idx = 0
                    self.inicio_programado_cumplido = False
                    self.atraso_inicial_segundos = 0
                    self.sincronizacion_inicial_realizada = False
                    self.limpiar_estado_lista()

                    if not self.items_playlist:
                        self.root.after(
                            0,
                            lambda: self.lbl_ahora_mirando.config(
                                text=tr("next_day_no_schedule")
                            )
                        )
                        break

                    if not self.preparar_sincronizacion_inicial():
                        break

                    continue

            except Exception as e:
                traceback.print_exc()
                break

        asrun.cerrar(1, asrun.DETENIDO)
        if self.motor_encendido:
            self.avisar_celular("detenida")   # se detuvo sola, no con DETENER
        self.item_en_aire_activo = False
        self.motor_encendido = False
        self.current_item_tipo = None
        self.current_item_id = None

    def limpiar_colores_ejecucion(self):
        for nodo in self.tabla.get_children(""):
            valores = list(self.tabla.item(nodo, "values")); estado = str(valores[0]) if valores else ""
            tag = 'status_ok' if "OK" in estado else ('status_falta' if "FALTA" in estado else 'status_vivo')
            self.tabla.item(nodo, tags=(tag,))
            for hijo in self.tabla.get_children(nodo):
                hv = self.tabla.item(hijo, "values"); tipo = str(hv[2]) if len(hv) > 2 else ""
                self.tabla.item(hijo, tags=(('subtask_grabar' if tipo == 'GRABAR' else 'subtask_normal'),))

    def cancelar_subtasks_activas(self, preservar_persistentes=True):
        self.subtask_generation += 1

        for numero in range(2, 9):
            # No apagar los overlays restaurados después de una TANDA cuando
            # solamente se cambia, salta o finaliza un elemento normal.
            if preservar_persistentes and numero in self.overlays_persistentes:
                continue
            self.enviar_vmix(f"OverlayInput{numero}Off")

        if preservar_persistentes:
            self.reafirmar_overlays_persistentes()

        self.root.after(0, self.limpiar_colores_ejecucion)

    def tirar_tanda_manual(self, tanda):
        return self.tirar_tandas_manuales([tanda])

    def tirar_tandas_manuales(self, tandas):
        """Tanda manual con prioridad absoluta: sale siempre, sea cual sea el
        estado del Playout.

        - Con un ítem al aire (vivo, película, programa o tanda programada):
          lo corta, salen las tandas una tras otra en el orden recibido y
          después vuelve solo al mismo ítem. Un vivo sigue en vivo; un
          archivo retoma en el punto exacto donde se cortó, por lo que le
          faltaba. Empuja el resto de la grilla el tiempo de las tandas.
        - Si ya hay tandas manuales al aire, las nuevas se encolan detrás.
        - Sin nada al aire (motor apagado, esperando el horario de inicio,
          día terminado): salen directo a vMix y al terminar vuelve a lo que
          había en Output (o al NEGRO de la espera).

        Es un cambio solo en memoria (no toca la base de datos), igual
        que el resto de las acciones manuales (saltar, detener)."""
        tandas = [t for t in (tandas or []) if t and t.get("path")]
        if not tandas:
            return False
        hay_item_al_aire = (
            self.motor_encendido
            and self.item_en_aire_activo
            and not self.tanda_suelta_activa
            and 0 <= self.current_loop_idx < len(self.items_playlist)
        )
        if not hay_item_al_aire:
            return self.tirar_tandas_sueltas(tandas)

        actual = self.items_playlist[self.current_loop_idx]
        items_tanda = [{
            "id": None, "tipo": "TANDA", "nombre": tanda["nombre"], "path": tanda["path"],
            "duracion": int(tanda.get("duracion") or 0), "seek": 0, "subtasks": [],
            "dia_semana": actual.get("dia_semana", self.dia_motor_activo),
            "metadata": {"content_role": "manual_break", "generated_by": "tirar_tanda_manual"},
        } for tanda in tandas]

        if (actual.get("metadata") or {}).get("content_role") == "manual_break":
            # Ya hay tandas manuales al aire: las nuevas van detrás de la
            # última de esa cola, antes del retorno, sin cortar la que suena.
            idx_insercion = self.current_loop_idx + 1
            while (idx_insercion < len(self.items_playlist)
                   and (self.items_playlist[idx_insercion].get("metadata") or {}).get("content_role") == "manual_break"):
                idx_insercion += 1
            self._insertar_en_playlist(idx_insercion, items_tanda)
            self.log_monitor(trf("manual_break_queued", names=", ".join(t["nombre"] for t in tandas)), "OK")
            self._registrar_tandas_manuales(tandas)
            self._tandas_manuales_al_aire = list(self._tandas_manuales_al_aire or []) + items_tanda
            self.root.after(0, self.recalcular_grilla_horarios, self.current_loop_idx)
            return True

        idx_insercion = self.current_loop_idx + 1
        self._insertar_en_playlist(idx_insercion, items_tanda + [self._item_de_retorno(actual)])

        if len(tandas) == 1:
            self.log_monitor(trf("manual_break_thrown", name=tandas[0]["nombre"]), "OK")
        else:
            self.log_monitor(trf("manual_break_thrown_many", n=len(tandas),
                                 names=", ".join(t["nombre"] for t in tandas)), "OK")
        self._registrar_tandas_manuales(tandas)
        self._tanda_manual_al_aire = items_tanda[0]
        self._tandas_manuales_al_aire = items_tanda
        self.proximo_idx_forzado = idx_insercion
        self.cancelar_subtasks_activas()
        self.debe_saltar = True
        # Cosmético: la grilla visual puede tardar en reflejar las filas
        # insertadas hasta el próximo refresco completo; el aire ya cambió.
        self.root.after(0, self.recalcular_grilla_horarios, self.current_loop_idx)
        return True

    def _registrar_tandas_manuales(self, tandas):
        for tanda in tandas:
            registrar_tanda_emitida(tanda["nombre"], tanda.get("duracion") or 0,
                                   self.dia_motor_activo, tanda.get("carpeta", ""))

    def _insertar_en_playlist(self, idx, items):
        """Inserta ítems en memoria y corre los índices que apuntan detrás
        (fin del día, retorno de Local Break) para que la grilla no se
        corte: si el ítem al aire era el último del día, sin esto lo
        insertado quedaba afuera y el motor daba el día por terminado."""
        self.items_playlist[idx:idx] = items
        ultimo = getattr(self, "ultimo_indice_programacion_hoy", None)
        if ultimo is not None and ultimo >= idx - 1:
            self.ultimo_indice_programacion_hoy = ultimo + len(items)
        retorno_lb = getattr(self, "local_break_return_idx", None)
        if retorno_lb is not None and retorno_lb >= idx:
            self.local_break_return_idx = retorno_lb + len(items)

    def _item_de_retorno(self, actual):
        """Copia del ítem cortado para volver a él después de la tanda. Un
        vivo vuelve entero (no se acorta el bloque); un archivo retoma donde
        se cortó, con lo que le faltaba, y sus subtareas pendientes se
        corren a la nueva posición (las ya disparadas no se repiten)."""
        retorno = dict(actual)
        retorno["id"] = None
        meta = dict(actual.get("metadata") or {})
        inicio = getattr(self, "current_item_started_monotonic", None)
        transcurrido = int(time.monotonic() - inicio) if inicio is not None else 0
        transcurrido += int(getattr(self, "current_item_atraso_base", 0) or 0)
        subtasks = []
        for sub in actual.get("subtasks") or []:
            seek_sub = int(sub.get("seek") or 0)
            if seek_sub < transcurrido and not (sub.get("tipo") == "GRABAR" and not sub.get("accion")):
                continue
            nueva = dict(sub)
            nueva["seek"] = max(0, seek_sub - transcurrido)
            nueva["ejecutada"] = False
            subtasks.append(nueva)
        retorno["subtasks"] = subtasks
        if actual.get("tipo") == "VIVO":
            retorno["metadata"] = {**meta, "content_role": "live_resume"}
            return retorno
        duracion = int(actual.get("duracion") or 0)
        retorno["seek"] = int(actual.get("seek") or 0) + transcurrido
        retorno["duracion"] = max(1, duracion - transcurrido)
        retorno["metadata"] = {**meta, "content_role": "resume_after_manual_break",
                               "resumed_from_seek": transcurrido}
        return retorno

    # --- Tanda manual suelta (sin ítem al aire) ---

    def tirar_tandas_sueltas(self, tandas):
        """Sin nada al aire en Playout, la tanda sale directo a vMix desde un
        hilo propio. Si ya hay una suelta sonando, se encola detrás."""
        with self._tanda_suelta_lock:
            self._cola_tandas_sueltas.extend(tandas)
            ya_corriendo = self.tanda_suelta_activa
            if not ya_corriendo:
                self.tanda_suelta_activa = True
                self._tandas_manuales_al_aire = []
                # Si el hilo anterior todavía está volviendo al aire de antes,
                # el nuevo lo espera para no pisarse.
                hilo = threading.Thread(target=self._emitir_tandas_sueltas,
                                        args=(self._hilo_tanda_suelta, self.tanda_suelta_gen),
                                        daemon=True, name="tanda-suelta")
                self._hilo_tanda_suelta = hilo
        nombres = ", ".join(t["nombre"] for t in tandas)
        self._registrar_tandas_manuales(tandas)
        if ya_corriendo:
            self.log_monitor(trf("manual_break_queued", names=nombres), "OK")
            return True
        self.log_monitor(trf("manual_break_standalone", names=nombres), "OK")
        hilo.start()
        return True

    def abortar_tandas_sueltas(self):
        with self._tanda_suelta_lock:
            self.tanda_suelta_gen += 1
            self._cola_tandas_sueltas = []

    def esperar_tanda_suelta(self):
        """Bloquea mientras una tanda suelta esté al aire o volviendo a lo de antes,
        o mientras el relleno manual esté pisando el aire."""
        while self.tanda_suelta_activa or getattr(self, "relleno_pisando", False) or (
            self._hilo_tanda_suelta is not None
            and self._hilo_tanda_suelta.is_alive()
            and self._hilo_tanda_suelta is not threading.current_thread()
        ):
            time.sleep(0.2)

    def _emitir_tandas_sueltas(self, hilo_previo=None, gen=0):
        """Saca al aire la cola de tandas sueltas una tras otra (cargando la
        siguiente mientras suena la actual) y al final vuelve al input que
        había en Output antes de empezar (con el motor en una espera, al
        NEGRO de esa espera)."""
        if hilo_previo is not None and hilo_previo.is_alive():
            hilo_previo.join()
        abortada = lambda: gen != self.tanda_suelta_gen
        anterior = self.input_activo_vmix()
        al_aire = None
        precargada = None

        def _siguiente():
            with self._tanda_suelta_lock:
                if abortada() or not self._cola_tandas_sueltas:
                    return None
                return self._cola_tandas_sueltas.pop(0)

        def _cargar(tanda):
            key = self.cargar_input_archivo(self.obtener_ruta_vmix(tanda["path"]) or tanda["path"])
            if key is None:
                self.log_monitor(trf("manual_break_load_failed", name=tanda["nombre"]), "ERROR")
            return key

        try:
            while not abortada():
                if precargada is not None:
                    tanda, key = precargada
                    precargada = None
                else:
                    tanda = _siguiente()
                    if tanda is None:
                        with self._tanda_suelta_lock:
                            # Revisado bajo el lock: lo que se tire desde acá
                            # arranca un hilo nuevo (que espera a este).
                            if self._cola_tandas_sueltas and not abortada():
                                continue
                            self.tanda_suelta_activa = False
                        break
                    key = _cargar(tanda)
                if key is None or abortada():
                    continue
                self.enviar_vmix("Play", Input=key)
                time.sleep(0.1)
                self.enviar_vmix("Cut", Input=key)
                if al_aire:
                    self.retirar_input(al_aire)
                al_aire = key
                item = {"tipo": "TANDA", "nombre": tanda["nombre"],
                        "duracion": int(tanda.get("duracion") or 0)}
                fin = time.monotonic() + max(1, item["duracion"])
                self._tandas_manuales_al_aire = list(self._tandas_manuales_al_aire or []) + [item]
                self._tanda_suelta_idx = len(self._tandas_manuales_al_aire) - 1
                self._tanda_suelta_inicio = time.monotonic()
                self.registrar_en_log("TANDA", tanda["nombre"])
                asrun.puntual(1, tanda["nombre"], "TANDA", item["duracion"], tanda.get("path") or "", "manual")
                proxima = _siguiente()
                if proxima is not None:
                    precargada = (proxima, _cargar(proxima))
                while time.monotonic() < fin and not abortada():
                    time.sleep(0.1)
        finally:
            with self._tanda_suelta_lock:
                self.tanda_suelta_activa = False
            if al_aire and not abortada():
                negro = self.resolver_input(BLACK_INPUT) or BLACK_INPUT
                destino = negro if self.motor_encendido or not anterior else anterior
                self.enviar_vmix("Cut", Input=destino)
                self.log_monitor(tr("manual_break_standalone_end"), "OK")
            for key in (al_aire, precargada[1] if precargada else None):
                self.retirar_input(key)
            self.borrar_inputs_retirados_luego(BORRAR_INPUT_DESPUES_SEGUNDOS)
            self._tanda_suelta_idx = None
            self._tanda_suelta_inicio = None

    def abrir_tanda_manual(self):
        PanelTandasEnVivo(self)

    # --- Música de relleno ---

    def abrir_musica_relleno(self):
        PanelMusicaRelleno(self)

    # --- Multilista y emergencia sobre la grilla ---

    def leer_lista_programada(self, numero, fecha):
        """Ítems de Schedule de la lista `numero` (2-4) para `fecha`."""
        dia = multilista.dia_de(fecha)
        try:
            conn = sqlite3.connect(DB_NAME)
            filas = conn.execute(
                "SELECT tipo, nombre, path, duracion, seek, hora_inicio, vmix_input, id FROM playlist_listas "
                "WHERE lista = ? AND dia_semana = ? ORDER BY orden ASC, id ASC", (int(numero), dia)).fetchall()
            conn.close()
        except sqlite3.Error:
            return []
        return [{"tipo": str(tipo or "PELICULA").upper(), "nombre": nombre or os.path.basename(path or ""),
                 "path": self.obtener_ruta_vmix(path) if path else "", "duracion": int(duracion or 0),
                 "seek": int(seek or 0), "hora_inicio": hora or "", "vmix_input": vmix_input or "",
                 "fecha": fecha, "id": id_db}
                for tipo, nombre, path, duracion, seek, hora, vmix_input, id_db in filas]

    def leer_lista1_programada(self, fecha):
        """La programación de la LISTA 1 para `fecha`, para las listas que son su copia (backup)."""
        dia = multilista.dia_de(fecha)
        try:
            conn = sqlite3.connect(DB_NAME)
            filas = conn.execute(
                "SELECT id, tipo, nombre, path, duracion, seek, hora_inicio FROM playlist "
                "WHERE (parent_id = 0 OR parent_id IS NULL) AND dia_semana = ? ORDER BY orden ASC, id ASC",
                (dia,)).fetchall()
            conn.close()
        except sqlite3.Error:
            return []
        items = []
        for id_db, tipo, nombre, path, duracion, seek, hora in filas:
            tipo = str(tipo or "PELICULA").upper()
            vivo = tipo == "VIVO"
            items.append({"tipo": tipo, "nombre": nombre or os.path.basename(path or ""),
                          "path": "" if vivo else (self.obtener_ruta_vmix(path) if path else ""),
                          "duracion": int(duracion or 0), "seek": int(seek or 0), "hora_inicio": hora or "",
                          # En la lista 1 el nombre de un VIVO es su input de vMix.
                          "vmix_input": (nombre or "") if vivo else "", "fecha": fecha, "id": id_db})
        return items

    def habilitar_emergencia_grilla(self):
        """Permite soltar archivos del Explorador sobre la grilla: se insertan
        justo donde se sueltan, después de confirmarlo."""
        if not DND_AVAILABLE:
            return
        try:
            self.tabla.drop_target_register(DND_FILES)
            self.tabla.dnd_bind("<<DropEnter>>", self._grilla_drop_posicion)
            self.tabla.dnd_bind("<<DropPosition>>", self._grilla_drop_posicion)
            self.tabla.dnd_bind("<<DropLeave>>", self._grilla_drop_salir)
            self.tabla.dnd_bind("<<Drop>>", self._grilla_drop)
        except Exception as e:
            print(f"Nota: la grilla no acepta archivos soltados: {e}")

    def _grilla_fila_principal(self, y_root):
        nodo = self.tabla.identify_row(y_root - self.tabla.winfo_rooty())
        while nodo and self.tabla.parent(nodo):
            nodo = self.tabla.parent(nodo)
        return nodo

    def _grilla_drop_posicion(self, event):
        if self._grilla_sel_previa is None:
            self._grilla_sel_previa = self.tabla.selection()
        nodo = self._grilla_fila_principal(event.y_root)
        if nodo:
            self.tabla.selection_set(nodo)
            self.tabla.see(nodo)
        else:
            self.tabla.selection_set(())
        return "copy"

    def _grilla_restaurar_seleccion(self):
        previa, self._grilla_sel_previa = self._grilla_sel_previa, None
        if previa is not None:
            try:
                self.tabla.selection_set([n for n in previa if self.tabla.exists(n)])
            except tk.TclError:
                pass

    def _grilla_drop_salir(self, event):
        self._grilla_restaurar_seleccion()
        return getattr(event, "action", "copy")

    def _grilla_drop(self, event):
        rutas = list(self.root.tk.splitlist(event.data))
        nodo = self._grilla_fila_principal(event.y_root)
        self._grilla_restaurar_seleccion()
        # El diálogo va fuera del callback: el Explorador no queda esperando.
        self.root.after(30, lambda: self.insertar_emergencia_grilla(rutas, nodo))
        return "copy"

    def _grilla_motor_en_dia_visible(self):
        return bool(self.motor_encendido and self.dia_motor_activo
                    and internal_day(self.combo_filtro_dia.get()) == self.dia_motor_activo)

    def insertar_emergencia_grilla(self, rutas, nodo):
        rutas = multilista.rutas_validas(rutas)
        if not rutas:
            messagebox.showwarning(multilista.t("confirm_title"), multilista.t("no_valid"), parent=self.root)
            return
        nodos = list(self.tabla.get_children(""))
        pos = nodos.index(nodo) if nodo in nodos else len(nodos)
        dia_visible = internal_day(self.combo_filtro_dia.get())
        en_memoria = self._grilla_motor_en_dia_visible()
        notas = []
        hay_aire = False
        if en_memoria:
            if len(nodos) != len(self.items_playlist):
                messagebox.showwarning(multilista.t("confirm_title"), multilista.t("grid_misaligned"), parent=self.root)
                return
            minimo = self.current_loop_idx + 1
            if pos < minimo:
                pos = minimo
                notas.append(multilista.t("grid_moved_next"))
            hay_aire = (self.item_en_aire_activo and not self.tanda_suelta_activa
                        and 0 <= self.current_loop_idx < len(self.items_playlist))
            notas.append(multilista.t("grid_memory_note"))
            if hay_aire:
                notas.append(multilista.t("grid_air_note"))
        lista = multilista.t("grid_name", day=visible_day(dia_visible).upper())
        if pos < len(nodos):
            nombre_ref = str(self.tabla.item(nodos[pos], "values")[3])
            donde = multilista.t("confirm_before", list=lista, n=pos + 1, name=nombre_ref)
        else:
            donde = multilista.t("confirm_end", list=lista)
        decision = multilista.confirmar_insercion(self.root, rutas, donde, permitir_aire=hay_aire,
                                                  nota="\n".join(notas))
        if not decision:
            return
        ref_item = self.items_playlist[pos] if en_memoria and pos < len(self.items_playlist) else None

        def medir():
            ffprobe = find_ffprobe()
            datos = [(r, (_duracion_con_ffprobe_tanda(r, ffprobe) if ffprobe else None) or 0) for r in rutas]
            self.root.after(0, lambda: self._aplicar_emergencia_grilla(datos, pos, ref_item, decision,
                                                                      en_memoria, dia_visible))

        threading.Thread(target=medir, daemon=True, name="emergencia-duraciones").start()

    def _item_emergencia(self, ruta, duracion, dia):
        transicion, transicion_ms = normalizar_transicion(None, None)
        return {"id": None, "tipo": "PELICULA", "nombre": os.path.basename(ruta), "path": ruta,
                "duracion": int(duracion or 0), "seek": 0, "hora_inicio": "", "transicion": transicion,
                "transicion_ms": transicion_ms, "subtasks": [], "dia_semana": dia,
                "metadata": {"content_role": "emergency", "generated_by": "drop_emergencia"}}

    def _grilla_insertar_filas(self, idx, items):
        for k, item in enumerate(items):
            rol = (item.get("metadata") or {}).get("content_role")
            prefijo = "⚠ " if rol == "emergency" else ("↩ " if rol else "")
            valores = ("OK", "", visible_type(item.get("tipo") or "PELICULA"), prefijo + item["nombre"],
                       item.get("hora_inicio") or "--:--:--", item.get("duracion") or 0,
                       item.get("seek") or 0, self.obtener_ruta_vmix(item.get("path") or ""), tr("status_pending"))
            self.tabla.insert("", idx + k, values=valores,
                              tags=(("emergencia",) if rol == "emergency" else ("status_ok",)))

    def _aplicar_emergencia_grilla(self, datos, pos, ref_item, decision, en_memoria, dia_visible):
        if en_memoria and self._grilla_motor_en_dia_visible():
            dia = self.dia_motor_activo
            nuevos = [self._item_emergencia(ruta, dur, dia) for ruta, dur in datos]
            alineada = len(self.tabla.get_children("")) == len(self.items_playlist)
            hay_aire = (self.item_en_aire_activo and not self.tanda_suelta_activa
                        and 0 <= self.current_loop_idx < len(self.items_playlist))
            if decision == "aire" and hay_aire:
                actual = self.items_playlist[self.current_loop_idx]
                idx = self.current_loop_idx + 1
                bloque = nuevos + [self._item_de_retorno(actual)]
                self._insertar_en_playlist(idx, bloque)
                if alineada:
                    self._grilla_insertar_filas(idx, bloque)
                self.proximo_idx_forzado = idx
                self.cancelar_subtasks_activas()
                self.debe_saltar = True
                for item in nuevos:
                    self.log_monitor(multilista.t("log_grid_air", name=item["nombre"]), "ALERTA")
            else:
                # Mientras se medían las duraciones pudo avanzar el motor: se
                # respeta la fila elegida y nunca se mete antes de lo que salió.
                if ref_item is not None:
                    idx_ref = next((i for i, it in enumerate(self.items_playlist) if it is ref_item), None)
                    if idx_ref is not None:
                        pos = idx_ref
                pos = max(self.current_loop_idx + 1, min(pos, len(self.items_playlist)))
                self._insertar_en_playlist(pos, nuevos)
                if alineada:
                    self._grilla_insertar_filas(pos, nuevos)
                if pos == self.current_loop_idx + 1:
                    # Lo precargado ya no es lo próximo: se descarta y se vuelve a precargar.
                    self.limpiar_estado_lista()
                for k, item in enumerate(nuevos):
                    self.log_monitor(multilista.t("log_grid_emergency", name=item["nombre"], n=pos + k + 1), "ALERTA")
            self.recalcular_grilla_horarios(self.current_loop_idx)
            return

        # Motor apagado (o se está mirando otro día): queda guardado en la base.
        conn = sqlite3.connect(DB_NAME)
        try:
            ids = [fila[0] for fila in conn.execute(
                "SELECT id FROM playlist WHERE dia_semana = ? AND (parent_id = 0 OR parent_id IS NULL) "
                "ORDER BY orden ASC, id ASC", (dia_visible,)).fetchall()]
            pos = max(0, min(pos, len(ids)))
            nuevos_ids = []
            for ruta, dur in datos:
                cursor = conn.execute(
                    "INSERT INTO playlist (tipo, nombre, path, duracion, seek, parent_id, dia_semana, orden, "
                    "headline, description, hora_inicio) VALUES ('PELICULA', ?, ?, ?, 0, 0, ?, 0, '', '', '')",
                    (os.path.basename(ruta), ruta, int(dur or 0), dia_visible))
                nuevos_ids.append(cursor.lastrowid)
            orden = ids[:pos] + nuevos_ids + ids[pos:]
            conn.executemany("UPDATE playlist SET orden = ? WHERE id = ?",
                             [(i + 1, id_db) for i, id_db in enumerate(orden)])
            conn.commit()
        finally:
            conn.close()
        for k, (ruta, _dur) in enumerate(datos):
            self.log_monitor(multilista.t("log_grid_emergency", name=os.path.basename(ruta), n=pos + k + 1), "ALERTA")
        self.cargar_datos_desde_db()

    def input_activo_vmix(self):
        """Número del input que está en Output, o None si vMix no responde."""
        try:
            r = requests.get(self.cfg_vmix_url, timeout=2)
            return (ET.fromstring(r.content).findtext("active") or "").strip() or None
        except Exception:
            return None

    def asegurar_input_musica(self):
        """Key de la lista Musica_Relleno en vMix; la crea si no existe."""
        existentes = self.leer_inputs_vmix()
        if existentes is None:
            return None
        for key, nombres in existentes.items():
            if MUSICA_RELLENO_INPUT.lower() in nombres:
                return key
        lista_vacia = DATA_DIR / f"{MUSICA_RELLENO_INPUT}.m3u"
        if not lista_vacia.exists():
            lista_vacia.write_text("", encoding="utf-8")
        if not self.crear_input_vmix(MUSICA_RELLENO_INPUT, (f"VideoList|{self.obtener_ruta_vmix(str(lista_vacia))}", "VideoList|")):
            return None
        self.log_monitor(trf("vmix_input_created", nombre=MUSICA_RELLENO_INPUT), "OK")
        for key, nombres in (self.leer_inputs_vmix() or {}).items():
            if MUSICA_RELLENO_INPUT.lower() in nombres:
                return key
        return MUSICA_RELLENO_INPUT

    def leer_overlays_vmix(self):
        """{número de overlay: input} de los overlays encendidos, o None si vMix no responde."""
        try:
            r = requests.get(self.cfg_vmix_url, timeout=2)
            encendidos = {}
            for overlay in ET.fromstring(r.content).findall(".//overlays/overlay"):
                valor = (overlay.text or "").strip()
                numero = (overlay.get("number") or "").strip()
                if numero.isdigit() and valor and valor != "0":
                    encendidos[int(numero)] = valor
            return encendidos
        except Exception:
            return None

    def apagar_graficos_relleno(self):
        """Saca logo, Titles y demás overlays mientras está el relleno; se guardan para volver."""
        if getattr(self, "overlays_relleno", None) is None:
            self.overlays_relleno = self.leer_overlays_vmix() or {}
        for numero in range(1, 9):
            self.enviar_vmix(f"OverlayInput{numero}Off")

    def reponer_graficos_relleno(self):
        guardados, self.overlays_relleno = getattr(self, "overlays_relleno", None), None
        for numero, entrada in sorted((guardados or {}).items()):
            self.enviar_vmix(f"OverlayInput{numero}In", Input=entrada)

    def tirar_musica_relleno(self, temas, aleatorio=False, repetir=True, al_aire=True, graficos=True, listas=None):
        """Relleno manual: arma la lista (consecutiva o mezclada) y la carga en
        vMix en su propia lista; si se pidió, la pone al aire siempre, pise lo
        que pise (vivo, película, tanda, motor sin iniciar o detenido). Con el
        motor andando, el ítem queda congelado hasta que se saca el relleno.
        `listas`: por cuáles sale (1-4, varias a la vez). Las 2-4 lo pasan tema
        por tema por su propia salida (su vMix u OBS) y congelan su programación."""
        temas = ordenar_lista_musica(temas, aleatorio)
        if not temas:
            return False
        listas = [1] if listas is None else [int(n) for n in listas]
        gestor = getattr(self, "multilista", None)
        if gestor is not None:
            for numero in listas:
                if numero in multilista.LISTAS_EXTRA:
                    gestor.canal(numero).relleno_tirar(temas, repetir=repetir)
        if 1 not in listas:
            return True
        al_aire = bool(al_aire)
        self.musica_relleno_estado = {"texto": tr("music_loading"), "al_aire": False, "total": 0}
        threading.Thread(target=self._cargar_musica_en_vmix, args=(temas, aleatorio, bool(repetir), al_aire, bool(graficos)),
                         daemon=True).start()
        return True

    def _cargar_musica_en_vmix(self, temas, aleatorio, repetir, al_aire, graficos=True):
        lista = self.asegurar_input_musica()
        if not lista:
            self.musica_relleno_estado = {"texto": tr("music_vmix_failed"), "al_aire": False, "total": 0}
            self.log_monitor(trf("vmix_input_create_failed", nombre=MUSICA_RELLENO_INPUT), "ERROR")
            return
        # Si la música ya estaba al aire (se volvió a tirar otra lista) se conserva a dónde volver.
        activo_antes = None if self.musica_al_aire_vmix() else self.input_activo_vmix()
        self.enviar_vmix("Stop", Input=lista)
        self.enviar_vmix("ListRemoveAll", Input=lista, verificar=True)
        cargados = 0
        for tema in temas:
            respuesta = self.enviar_vmix("ListAdd", Input=lista, Value=self.obtener_ruta_vmix(tema["path"]))
            if respuesta is not None and respuesta.status_code == 200:
                cargados += 1
        if not cargados:
            self.musica_relleno_estado = {"texto": tr("music_vmix_failed"), "al_aire": False, "total": 0}
            self.log_monitor(trf("lb_listadd_failed", detalle=MUSICA_RELLENO_INPUT), "ERROR")
            return
        self.enviar_vmix("LoopOn" if repetir else "LoopOff", Input=lista)
        self.enviar_vmix("SelectIndex", Input=lista, Value="1")
        # Fondo para los temas de audio: listo antes de salir al aire, así un MP3 no arranca en negro.
        self._musica_fondo_token = token = object()
        if self.preparar_fondo_musica(lista):
            vigilancia = {"lista": lista, "tema": None, "visible": False, "cache": {}, "ffprobe": find_ffprobe(),
                          "config": musica_fondo.cargar_config(), "version": getattr(self, "_musica_fondo_version", 0)}
            try:
                self._paso_fondo_musica(vigilancia)
            except Exception:
                pass
            threading.Thread(target=self._vigilar_fondo_musica, args=(vigilancia, token), daemon=True).start()
        orden = tr("music_aleatorio" if aleatorio else "music_consecutivo").lower()
        if al_aire:
            # Se recuerda qué había al aire para volver ahí con "Sacar música".
            if activo_antes:
                self.musica_volver_a = activo_antes
            # Desde acá el motor no toca el aire (ni el NEGRO de las esperas) hasta que se saque.
            self.relleno_pisando = True
            # Titles lee esto en el estado de Playout: sin gráficos no repone su overlay.
            self.relleno_graficos = graficos
            if graficos:
                self.reponer_graficos_relleno()   # se volvió a tirar con el tilde puesto
            else:
                self.apagar_graficos_relleno()
            self.enviar_vmix("Play", Input=lista)
            self.transicionar_a(lista, "Fade", 1000)
        total = sum(int(t.get("duracion") or 0) for t in temas)
        texto = trf("music_status_on_air" if al_aire else "music_status_loaded", n=cargados, order=orden)
        self.musica_relleno_estado = {"texto": texto, "al_aire": al_aire, "total": total}
        self.musica_relleno_input = lista
        self.log_monitor(trf("music_loaded_log", n=cargados, order=orden, input=MUSICA_RELLENO_INPUT)
                         + (" · " + tr("music_log_on_air") if al_aire else ""), "OK")
        self.registrar_en_log("MUSICA_RELLENO", f"{cargados} temas ({orden})")

    # Fondo para temas de audio: un input Browser (Musica_Fondo) como capa 1 de
    # la lista, encendida sólo mientras suena un MP3/WAV. Al ser parte de la
    # lista queda debajo de los overlays (logo, títulos, ticker).

    def preparar_fondo_musica(self, lista):
        config = musica_fondo.cargar_config()
        if not config["activo"]:
            return False
        try:
            musica_fondo.escribir(config)
            url = musica_fondo.url_para_vmix(self.cfg_vmix_url)
        except OSError as error:
            self.log_monitor(trf("music_bg_failed", error=error), "ERROR")
            return False

        def buscar():
            nombre = musica_fondo.INPUT_NAME.lower()
            return next((key for key, nombres in (self.leer_inputs_vmix() or {}).items() if nombre in nombres), None)

        fondo = buscar()
        if fondo is None:
            if not self.crear_input_vmix(musica_fondo.INPUT_NAME, (f"Browser|{url}",)):
                self.log_monitor(trf("vmix_input_create_failed", nombre=musica_fondo.INPUT_NAME), "ERROR")
                return False
            self.log_monitor(trf("vmix_input_created", nombre=musica_fondo.INPUT_NAME), "OK")
            fondo = buscar() or musica_fondo.INPUT_NAME
        else:
            # Por si cambió la IP de esta PC o se pasó de vMix local a remoto.
            self.enviar_vmix("BrowserNavigate", Input=fondo, Value=url)
        respuesta = self.enviar_vmix("SetMultiViewOverlay", Input=lista, Value=f"1,{fondo}")
        if respuesta is None or respuesta.status_code != 200:
            self.log_monitor(tr("music_bg_no_layers"), "ALERTA")
            return False
        self.enviar_vmix("MultiViewOverlayOff", Input=lista, Value="1")
        return True

    def musica_fondo_cambiado(self):
        """El operador cambió el fondo: la vigilancia lo relee en el próximo tema."""
        self._musica_fondo_version = getattr(self, "_musica_fondo_version", 0) + 1

    def items_lista_vmix(self, lista):
        """(rutas de la lista, ruta del ítem seleccionado) o None si vMix no responde."""
        try:
            r = requests.get(self.cfg_vmix_url, timeout=1)
            for nodo in ET.fromstring(r.content).findall(".//input"):
                if nodo.get("key") != lista and (nodo.get("shortTitle") or "").strip().lower() != MUSICA_RELLENO_INPUT.lower():
                    continue
                entradas = nodo.findall("list/item")
                rutas = [(e.text or "").strip() for e in entradas]
                actual = next(((e.text or "").strip() for e in entradas if (e.get("selected") or "").lower() == "true"), "")
                if not actual:
                    try:
                        indice = int(nodo.get("selectedIndex") or 0)
                    except ValueError:
                        indice = 0
                    actual = rutas[indice - 1] if 0 < indice <= len(rutas) else ""
                return rutas, actual
        except Exception:
            pass
        return None

    def _paso_fondo_musica(self, v):
        version = getattr(self, "_musica_fondo_version", 0)
        if v["version"] != version:
            v.update(version=version, config=musica_fondo.cargar_config(), tema=None)
            v["cache"].clear()
        lectura = self.items_lista_vmix(v["lista"])
        if lectura is None:
            return
        rutas, actual = lectura
        audio = bool(v["config"]["activo"] and musica_fondo.es_audio(actual))
        siguiente = None
        if audio and actual != v["tema"]:
            v["tema"] = actual
            if len(v["cache"]) > 300:
                v["cache"].clear()
            datos = v["cache"].get(actual) or musica_fondo.datos_tema(actual, v["ffprobe"], v["config"])
            v["cache"][actual] = datos
            musica_fondo.escribir(v["config"], datos, token=actual)
            if actual in rutas:
                siguiente = rutas[(rutas.index(actual) + 1) % len(rutas)]
        if audio != v["visible"]:
            self.enviar_vmix("MultiViewOverlayOn" if audio else "MultiViewOverlayOff", Input=v["lista"], Value="1")
            v["visible"] = audio
        # El próximo tema se prepara ahora (etiquetas y tapa), así cambia sin demora.
        if siguiente and musica_fondo.es_audio(siguiente) and siguiente not in v["cache"]:
            v["cache"][siguiente] = musica_fondo.datos_tema(siguiente, v["ffprobe"], v["config"])

    def _vigilar_fondo_musica(self, v, token):
        while self._musica_fondo_token is token and getattr(self, "musica_relleno_estado", None):
            try:
                self._paso_fondo_musica(v)
            except Exception:
                pass
            time.sleep(0.4)
        if v["visible"] and self._musica_fondo_token is token:
            self.enviar_vmix("MultiViewOverlayOff", Input=v["lista"], Value="1")

    def musica_al_aire_vmix(self):
        """True si la lista Musica_Relleno es el input que está en Output."""
        try:
            r = requests.get(self.cfg_vmix_url, timeout=2)
            raiz = ET.fromstring(r.content)
            activo = (raiz.findtext("active") or "").strip()
            for entrada in raiz.findall(".//input"):
                titulo = (entrada.get("shortTitle") or entrada.get("title") or "").strip().lower()
                if titulo == MUSICA_RELLENO_INPUT.lower():
                    return bool(activo) and activo in ((entrada.get("number") or "").strip(), (entrada.get("key") or "").strip())
        except Exception:
            pass
        return False

    def sacar_musica_relleno(self, listas=None):
        """Si el relleno está al aire vuelve a lo que había antes (o a negro); después lo
        detiene y el motor sigue desde donde quedó congelado. `listas`: de cuáles se
        saca; si ninguna de ésas tiene relleno, se saca de todas."""
        gestor = getattr(self, "multilista", None)
        con_relleno = [n for n in multilista.LISTAS_EXTRA if gestor is not None and gestor.canal(n).relleno_activo]
        if getattr(self, "musica_relleno_estado", None):
            con_relleno.insert(0, 1)
        pedidas = [1, 2, 3, 4] if listas is None else [int(n) for n in listas]
        if not any(n in con_relleno for n in pedidas):
            pedidas = [1, 2, 3, 4]
        for numero in pedidas:
            if numero in multilista.LISTAS_EXTRA and gestor is not None:
                gestor.canal(numero).relleno_sacar()
        if 1 in pedidas:
            self._sacar_musica_lista1()

    def _sacar_musica_lista1(self):
        lista = getattr(self, "musica_relleno_input", None) or MUSICA_RELLENO_INPUT
        destino = getattr(self, "musica_volver_a", None) or self.resolver_input(BLACK_INPUT) or BLACK_INPUT
        archivo = None
        if self.relleno_pisando and self.motor_encendido and self.item_en_aire_activo and self.input_aire_key \
                and 0 <= self.current_loop_idx < len(self.items_playlist) \
                and self.items_playlist[self.current_loop_idx].get("tipo") != "VIVO":
            # Una película o tanda congelada: vuelve a ella y sigue donde quedó.
            archivo = destino = self.input_aire_key

        def trabajo():
            if archivo:
                self.enviar_vmix("Play", Input=archivo)
            if self.musica_al_aire_vmix():
                self.transicionar_a(destino, "Fade", 1000)
                time.sleep(1.2)
            self.reponer_graficos_relleno()
            self.relleno_pisando = False
            self.relleno_graficos = True
            self.enviar_vmix("Stop", Input=lista)
            self.musica_volver_a = None
            self.musica_relleno_estado = None
            self.log_monitor(tr("music_stopped_log"), "OK")

        threading.Thread(target=trabajo, daemon=True).start()

    def al_cambiar_switch_extender_vivo(self, activo):
        if not self.alternar_extender_vivo(activo):
            self.switch_extender_vivo.set(False)

    def alternar_extender_vivo(self, activar):
        """activar=True: prende el interruptor (solo si el item actual es
        VIVO). activar=False: lo apaga y pide una resincronización con el
        reloj en la próxima vuelta del motor, en vez de saltar ciegamente
        al siguiente ítem de la lista."""
        if activar:
            if not (0 <= self.current_loop_idx < len(self.items_playlist)) \
                    or self.items_playlist[self.current_loop_idx].get("tipo") != "VIVO":
                self.log_monitor(tr("extend_live_not_live"), "ERROR")
                return False
            self.extender_vivo_activo = True
            self.log_monitor(tr("extend_live_on"), "OK")
            return True

        if not self.extender_vivo_activo:
            return True
        self.extender_vivo_activo = False
        self.resincronizar_al_reloj = True
        self.cancelar_subtasks_activas()
        self.debe_saltar = True
        self.log_monitor(tr("extend_live_off"), "OK")
        return True

    def saltar_item(self):
        self.log_monitor(tr("operator_skip_requested"), "ALERTA")
        self.detener_grabacion_topopro()
        siguiente_idx = self.proximo_idx_forzado if self.proximo_idx_forzado is not None else self.current_loop_idx + 1
        siguiente = self.items_playlist[siguiente_idx] if 0 <= siguiente_idx < len(self.items_playlist) else None
        if siguiente and siguiente.get("tipo") == "TANDA": self.guardar_overlays_antes_tanda()
        self.cancelar_subtasks_activas(); self.debe_saltar = True

    def avisar_celular(self, tipo, detalle=""):
        """Aviso de la lista 1 al celular (por TopoPro Core). Nunca frena la emisión."""
        try:
            nombre = self.multilista.nombre_lista(1) if getattr(self, "multilista", None) else "LISTA 1"
            alertas.registrar(1, nombre, tipo, detalle)
        except Exception:
            pass

    def detener_todo(self, solo_lista1=False):
        self.log_monitor(tr("stop_requested"), "ALERTA")
        if self.motor_encendido:
            self.avisar_celular("stop")
        self.motor_encendido = False; self.debe_saltar = True; self.debe_reiniciar = False; self.proximo_idx_forzado = None
        # Detener es la orden de emergencia del operador: también corta una
        # tanda manual suelta.
        self.abortar_tandas_sueltas()
        if not solo_lista1:
            self.multilista.detener_todas()   # DETENER (abajo) corta también las listas 2-4
        self.overlays_relleno = None   # Detener apaga los overlays: el relleno ya no los repone
        self.dia_motor_activo = None
        self.detener_grabacion_topopro()
        self.cancelar_subtasks_activas(preservar_persistentes=False)
        self.overlays_persistentes = {}
        self.overlays_guardados_tanda = {}
        self.restauracion_overlays_pendiente = False
        self.current_item_tipo = None; self.current_item_id = None; self.inicio_programado_cumplido = False
        self.current_item_started_monotonic = None
        self.current_item_atraso_base = 0
        self.current_subtasks_runtime = []
        self.current_subtasks_recovered = set()
        self.limpiar_estado_lista(); self.lbl_ahora_mirando.config(text=tr("playout_stopped_black"))
        negro_key = self.resolver_input(BLACK_INPUT) or BLACK_INPUT
        if self.relleno_pisando:
            # El relleno manual sigue al aire; al sacarlo vuelve a NEGRO.
            self.musica_volver_a = negro_key
        else:
            self.enviar_vmix("Cut", Input=negro_key); time.sleep(0.15)
        self.input_aire_key = None
        self.borrar_inputs_playout(todos=True)
        for numero in range(1, 9): self.enviar_vmix(f"OverlayInput{numero}Off")
        self.root.after(0, self.recalcular_grilla_horarios, 0)
        if not self.relleno_pisando:
            # También los videos sueltos que quedaron de sesiones anteriores (de esta lista o de otra).
            url = self.cfg_vmix_url
            threading.Thread(target=lambda: multilista.barrer_sin_duenio(url), daemon=True,
                             name="barrer-stop").start()

    def _inputs_lista1_para_barrido(self):
        """Para el barrido del STOP: keys que usa la lista 1 y rutas de sus ítems."""
        with self.inputs_playout_lock:
            keys = set(self.inputs_playout) | {self.input_aire_key, self.input_precargado_key}
        return keys, [item.get("path") for item in list(self.items_playlist)]

    def ir_al_vivo_inteligente(self):
        """ Salta al primer VIVO si está detenido, o al siguiente VIVO si ya está en marcha """
        self.detener_grabacion_topopro()
        if not self.motor_encendido:
            for idx, item in enumerate(self.items_playlist):
                if item["tipo"] == "VIVO":
                    self.proximo_idx_forzado = idx
                    self.debe_saltar = True
                    return
        else:
            inicio = (self.current_loop_idx + 1) % len(self.items_playlist)
            for i in range(len(self.items_playlist)):
                idx = (inicio + i) % len(self.items_playlist)
                if self.items_playlist[idx]["tipo"] == "VIVO":
                    self.proximo_idx_forzado = idx
                    self.debe_saltar = True
                    return
        messagebox.showwarning(tr("x_attention"), tr("x_no_live"))

    def registrar_en_log(self, tipo, nombre):
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] EMISIÓN -> Tipo: {tipo} | Nombre: {nombre}\n")
        except Exception as e: pass

    def actualizar_lista_inputs(self):
        try:
            r = requests.get(self.cfg_vmix_url, timeout=2)
            nombres = [i.get("title") for i in ET.fromstring(r.content).findall(".//input") if i.get("key") not in self.inputs_playout]
            self.combo_inputs['values'] = nombres
        except Exception as e: pass

    def transicionar_a(self, input_destino, tipo, duracion_ms):
        """Pone input_destino al aire con la transición elegida en Schedule."""
        if tipo == "Cut":
            return self.enviar_vmix("Cut", Input=input_destino)
        if tipo.startswith("Stinger"):
            # El stinger usa la duración configurada en vMix.
            return self.enviar_vmix(tipo, Input=input_destino)
        return self.enviar_vmix(tipo, Input=input_destino, Duration=str(duracion_ms))

    def leer_estado_input(self, key):
        """Estado de un input en vMix: estado, posición y duración (ms)."""
        try:
            r = requests.get(self.cfg_vmix_url, timeout=1)
            for entrada in ET.fromstring(r.content).findall(".//input"):
                if (entrada.get("key") or "").strip() == key:
                    return {
                        "estado": (entrada.get("state") or "").strip(),
                        "posicion": int(float(entrada.get("position") or 0)),
                        "duracion": int(float(entrada.get("duration") or 0)),
                    }
        except Exception:
            pass
        return None

    def vigilar_playout_principal(self, item, posicion_esperada_s, vigilancia):
        """Detecta que vMix dejó de reproducir el archivo al aire antes de
        tiempo (p. ej. un corte en la lectura por red) y lo reanuda en la
        posición que corresponde."""
        if vigilancia["agotada"] or not self.input_aire_key:
            return
        estado = self.leer_estado_input(self.input_aire_key)
        if estado is None:
            return

        pos_ms = int(posicion_esperada_s * 1000)
        if estado["duracion"] > 0:
            vigilancia["duracion_ms"] = estado["duracion"]
        if estado["estado"] not in ("Paused", "Completed") or estado["duracion"] <= 0:
            return
        if estado["posicion"] >= estado["duracion"] - 3000:
            # El archivo realmente terminó (es más corto que la grilla): volver
            # atrás solo lo repetiría. Se avisa una vez y se deja seguir.
            if not vigilancia["fin_avisado"]:
                vigilancia["fin_avisado"] = True
                self.log_monitor(trf("watchdog_ended", nombre=item["nombre"]), "ALERTA")
            return
        motivo = trf("watchdog_stalled", nombre=item["nombre"], estado=estado["estado"], pos=int(posicion_esperada_s))

        if vigilancia["intentos"] >= 3:
            vigilancia["agotada"] = True
            self.log_monitor(trf("watchdog_gave_up", nombre=item["nombre"], intentos=vigilancia["intentos"]), "ERROR")
            return
        vigilancia["intentos"] += 1
        self.log_monitor(motivo, "ALERTA")

        self.enviar_vmix("SetPosition", Input=self.input_aire_key, Value=str(pos_ms))
        self.enviar_vmix("Play", Input=self.input_aire_key)

    def enviar_vmix(self, funcion, **kwargs):
        verificar = kwargs.pop("verificar", False)
        input_target = kwargs.get("Input") or self.cfg_combo_inputs_val or self.input_aire_key or ""
        params = {"Function": funcion, "Input": input_target}
        params.update(kwargs)
        try:
            return requests.get(self.cfg_vmix_url, params=params, timeout=5)
        except Exception as e:
            if verificar:
                self.log_monitor(trf("vmix_function_error", funcion=funcion, error=e), "ERROR")
            return None

    def abrir_gestion_semana(self):
        ventana_semana = tk.Toplevel(self.root)
        ventana_semana.title(tr("x_week_title"))
        ventana_semana.geometry("520x380")
        ventana_semana.configure(bg="#1a1f2c")
        ventana_semana.transient(self.root)
        ventana_semana.grab_set()

        tk.Label(ventana_semana, text=tr("x_week_head"), font=("Segoe UI", 13, "bold"), fg="#00e676", bg="#1a1f2c").pack(pady=15)
        
        frame_selector = tk.Frame(ventana_semana, bg="#1a1f2c")
        frame_selector.pack(pady=10)
        
        tk.Label(frame_selector, text=tr("x_week_pick_day"), fg="white", bg="#1a1f2c", font=("Segoe UI", 11)).pack(side="left", padx=5)
        dias_gest = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
        combo_dia_gest = ttk.Combobox(frame_selector, values=[visible_day(d) for d in dias_gest], width=15, state="readonly", font=("Segoe UI", 10, "bold"))
        combo_dia_gest.current(0)
        combo_dia_gest.pack(side="left", padx=5)

        def cargar_excel_dia_especifico():
            dia = dias_gest[max(0, combo_dia_gest.current())]
            archivo = filedialog.askopenfilename(filetypes=[("Excel files", "*.xlsx")], parent=ventana_semana)
            if not archivo: return
            
            conn = sqlite3.connect(DB_NAME)
            conn.execute("INSERT OR REPLACE INTO excel_rutas (dia, ruta_excel) VALUES (?, ?)", (dia, archivo))
            conn.commit(); conn.close()
            
            self.importar_excel_proceso(archivo, dia)
            messagebox.showinfo(tr("x_loaded"), trf("x_week_linked", day=visible_day(dia)), parent=ventana_semana)
            self.actualizar_lbl_excel()

        def eliminar_dia_especifico():
            dia = dias_gest[max(0, combo_dia_gest.current())]
            if messagebox.askyesno(tr("x_confirm"), trf("x_week_delete_day_ask", day=visible_day(dia)), parent=ventana_semana):
                conn = sqlite3.connect(DB_NAME)
                conn.execute("DELETE FROM playlist WHERE dia_semana = ?", (dia,))
                conn.execute("DELETE FROM excel_rutas WHERE dia = ?", (dia,))
                conn.commit(); conn.close()
                messagebox.showinfo(tr("x_deleted"), trf("x_week_day_cleared", day=visible_day(dia)), parent=ventana_semana)
                self.cargar_datos_desde_db()

        def vaciar_toda_la_semana():
            if messagebox.askyesno(tr("x_danger"), tr("x_week_clear_all_ask"), parent=ventana_semana):
                conn = sqlite3.connect(DB_NAME)
                conn.execute("DELETE FROM playlist")
                conn.execute("DELETE FROM excel_rutas")
                conn.commit(); conn.close()
                messagebox.showinfo(tr("x_all_deleted"), tr("x_week_all_cleared"), parent=ventana_semana)
                self.combo_filtro_dia.current(0)
                self.cargar_datos_desde_db()

        tk.Button(ventana_semana, text=tr("x_week_load"), bg="#2ecc71", fg="#11141a", font=("Segoe UI", 10, "bold"), bd=0, width=42, pady=10, command=cargar_excel_dia_especifico).pack(pady=10)
        tk.Button(ventana_semana, text=tr("x_week_delete_day"), bg="#e67e22", fg="white", font=("Segoe UI", 10, "bold"), bd=0, width=42, pady=10, command=eliminar_dia_especifico).pack(pady=10)
        
        tk.Frame(ventana_semana, height=2, bg="#252d3d").pack(fill="x", padx=40, pady=15)
        tk.Button(ventana_semana, text=tr("x_week_clear_all"), bg="#c0392b", fg="white", font=("Segoe UI", 10, "bold"), bd=0, width=42, pady=10, command=vaciar_toda_la_semana).pack(pady=5)

    def verificar_conexion(self):
        self.actualizar_config_desde_ui()
        try:
            response = requests.get(self.cfg_vmix_url, timeout=1)
            if response.status_code == 200:
                self.lbl_luz_estado.config(fg="#00e676")
                threading.Thread(target=self.asegurar_inputs_vmix, daemon=True).start()
                threading.Thread(target=self.asegurar_logo_en_vmix, args=(False,), daemon=True).start()
            else:
                self.lbl_luz_estado.config(fg="red")
                self.logo_coordenadas_seteadas = False
                self.inputs_vmix_asegurados = False
        except:
            self.lbl_luz_estado.config(fg="red")
            self.logo_coordenadas_seteadas = False
            self.inputs_vmix_asegurados = False
        self.root.after(3000, self.verificar_conexion)

    def examinar_archivo(self):
        ruta = filedialog.askopenfilename()
        if ruta: 
            self.entry_nombre.delete(0, tk.END)
            self.entry_nombre.insert(0, os.path.basename(ruta))
            self.lbl_ruta_seleccionada_path = ruta

    def editar_item(self, event):
        # identify_column devuelve la posición VISUAL de la columna.
        # Orden visible: Hora(#1), Estado(#2), Emisión(#3), ID(#4),
        # Tipo(#5), Nombre(#6), Duración(#7), Seek(#8), Path(#9).
        col = self.tabla.identify_column(event.x)
        if col not in ("#1", "#7", "#8"):
            return

        item_id = self.tabla.identify_row(event.y) or self.tabla.focus()
        if not item_id:
            return

        if col == "#1":
            titulo = "Editar hora de inicio"
            mensaje = "Nueva hora (HH:MM:SS):"
        elif col == "#7":
            titulo = "Editar duración"
            mensaje = "Nueva duración en segundos:"
        else:
            titulo = "Editar Seek / Delay"
            mensaje = "Nuevo Seek / Delay en segundos:"

        val = simpledialog.askstring(titulo, mensaje)
        if val is None:
            return

        try:
            if col == "#1":
                campo = "hora_inicio"
                valor = self.normalizar_hora_inicio(val)
            elif col == "#7":
                campo = "duracion"
                valor = int(val or 0)
            else:
                campo = "seek"
                valor = int(val or 0)
        except ValueError:
            messagebox.showerror(tr("x_edit"), tr("x_need_integer"))
            return

        valores = self.tabla.item(item_id, "values")
        if not valores:
            return
        registro_id = valores[1]

        conn = sqlite3.connect(DB_NAME)
        conn.execute(f"UPDATE playlist SET {campo} = ? WHERE id = ?", (valor, registro_id))
        conn.commit()
        conn.close()
        self.cargar_datos_desde_db()

    def eliminar_item_ui(self):
        sel = self.tabla.selection()
        if not sel: return
        item_id = self.tabla.item(sel[0])['values'][1]
        conn = sqlite3.connect(DB_NAME)
        conn.execute("DELETE FROM playlist WHERE id = ?", (item_id,))
        conn.execute("DELETE FROM playlist WHERE parent_id = ?", (item_id,))
        conn.commit(); conn.close()
        self.cargar_datos_desde_db()

    def remover_todo(self):
        dia = internal_day(self.combo_filtro_dia.get())
        if messagebox.askyesno(tr("x_confirm"), trf("x_clear_day_ask", day=visible_day(dia))):
            conn = sqlite3.connect(DB_NAME)
            conn.execute("DELETE FROM playlist WHERE dia_semana = ?", (dia,))
            conn.commit(); conn.close()
            self.cargar_datos_desde_db()

    def actualizar_reloj_vivo(self):
        self.lbl_reloj_vivo.config(text=datetime.now().strftime("%H:%M:%S"))
        self.root.after(1000, self.actualizar_reloj_vivo)

    def iniciar_o_reiniciar_scheduler(self, solo_lista1=False):
        if not self.motor_encendido:
            self.sincronizar_dia_con_reloj()
        self.actualizar_config_desde_ui()
        if self.motor_encendido:
            self.debe_reiniciar = True; self.debe_saltar = True  
        else:
            self.motor_encendido = True; self.logo_activo_usuario = True; self.debe_reiniciar = False; self.debe_saltar = False; self.proximo_idx_forzado = None
            self.dia_motor_activo = self.cfg_dia_actual
            logo_target = self.obtener_logo_input_actual()
            logo_key = self.resolver_input(logo_target) or logo_target
            self.enviar_vmix("OverlayInput1Off", Input=logo_key)
            self.inicio_programado_cumplido = False
            self.atraso_inicial_segundos = 0
            self.sincronizacion_inicial_realizada = False
            self.alerta_precarga_mostrada = False
            threading.Thread(target=self.loop_scheduler, daemon=True).start()
        # INICIAR (abajo) arranca también las listas 2-4 con programación (por reloj).
        if not solo_lista1:
            self.multilista.iniciar_todas()

if __name__ == "__main__":
    root = TkinterDnD.Tk() if DND_AVAILABLE else tk.Tk()
    app = ProfessionalPlayoutApp(root)
    root.mainloop()

# >>> TopoPro build metadata >>>
# Metadatos de build. No modificar: el arranque valida integridad.
try:
    from topopro_watermark import _KEEP as _TP_BUILD, build_profile as _tp_profile  # noqa
except Exception:  # pragma: no cover
    _TP_BUILD = None
    _tp_profile = None
_TP_RENDER_PROFILE = "13e1a47e614e6f366d41094c683741a5"  # perfil de render por defecto
# <<< TopoPro build metadata <<<
