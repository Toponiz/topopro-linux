"""TopoPro Break: lanza las tandas publicitarias sin iniciar el Playout.

Lee la lista del día que ya tiene cargada TopoPro Playout y mira solo las
TANDAS (las seguidas forman un corte). El próximo corte queda precargado en una
List propia de vMix / TopoPro Engine y sale con LANZAR TANDA (o solo, por
horario). Los cortes van en el orden de la lista: si el vivo se estira, el que
sale es el que sigue a ese vivo, aunque su hora ya haya pasado. Al terminar el
último aviso vuelve solo al VIVO que sigue en la lista; VOLVER AL VIVO lo hace
antes. No usa Playout_Principal.
"""
import csv
import json
import os
import queue
import re
import sqlite3
import threading
import time
import tkinter as tk
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

import requests

import topopro_asrun as asrun
from topopro_red import ruta_local, ruta_para
from generator_theme import (ACCENT, BG, BORDER, CARD, DANGER, FIELD, MUTED, TEXT,
                             dark_option, fit_to_screen, setup_styles)
from topopro_brand import tk_logo
from topopro_widgets import ToggleSwitch

APP_TITLE = "TopoPro - Break"
APP_VERSION = "1.0.0"
DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

DATA_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# La lista del día es la de Playout: se lee de su base, nunca se escribe.
PLAYOUT_DB = DATA_DIR / "playout_pro.db"
CONFIG_FILE = DATA_DIR / "break_config.json"
EMITIDAS_FILE = DATA_DIR / "break_emitidas.json"
# Titles lo lee para no reponer el ticker encima de la tanda ("Mantener al aire").
ESTADO_FILE = DATA_DIR / "Agent" / "break_status.json"
SUITE_CONFIG_FILE = DATA_DIR / "config.json"
# Mismo informe de publicidad que usa Playout para las tandas manuales.
REPORTE_TANDAS_FILE = DATA_DIR / "reportes" / "tandas_emitidas.csv"
REPORTE_TANDAS_ENCABEZADO = ["fecha", "hora", "dia", "nombre", "duracion_segundos", "carpeta"]

DEFAULT_VMIX_URL = "http://127.0.0.1:8088/api/"
LISTA_TANDAS = "Break_Principal"
ATRASO_MAXIMO_SEGUNDOS = 10   # en automático, un corte más atrasado que esto se da por pasado
REINTENTO_SEGUNDOS = 15
FADE_MS = 500
RETORNO_AIRE = "@aire"        # config "retorno": "" = VIVO que sigue en la lista
PRECARGAS = (10, 15, 30, 60, 120, 300)
CONFIG_DEFECTO = {"retorno": "", "transicion": "Cut", "precarga": 30, "auto": False, "lista": 1}
# Listas 2-4 del Playout: su mezclador, su salida y si copian a otra lista (lo escribe Playout).
MULTILISTA_FILE = DATA_DIR / "multilista.json"
LISTAS = (1, 2, 3, 4)
PUERTO_OBS = {2: 8192, 3: 8193, 4: 8194}
SALIDAS = {"output2": "SetOutput2", "output3": "SetOutput3", "output4": "SetOutput4",
           "external2": "SetOutputExternal2", "fullscreen2": "SetOutputFullscreen2"}

TRANSLATIONS = {
    "es": {
        "subtitle": "Tandas sin iniciar el Playout", "return_to": "VOLVER A", "list": "LISTA",
        "log_list_changed": "Ahora mira las tandas de {name} ({url}).",
        "return_list": "VIVO que sigue en la lista", "return_auto": "Entrada que estaba al aire",
        "transition": "TRANSICIÓN", "cut": "Corte", "fade": "Fundido", "preload_s": "PRECARGA",
        "auto": "AUTOMÁTICO POR HORARIO", "btn_preload": "PRECARGAR", "btn_fire": "LANZAR TANDA",
        "btn_return": "VOLVER AL VIVO", "btn_reload": "Recargar lista", "col_break": "Corte / aviso",
        "col_time": "Hora", "col_duration": "Duración", "col_return": "Vuelve a", "col_state": "Estado",
        "st_air": "AL AIRE", "st_loaded": "PRECARGADA", "st_done": "EMITIDA", "st_next": "PRÓXIMA",
        "st_past": "PASADA", "st_pending": "PENDIENTE", "connected": "● vMix / Engine conectado",
        "disconnected": "● vMix / Engine sin conexión", "on_air": "AL AIRE: {name}",
        "returns_to": "Aviso {i} de {n} · vuelve a: {name}",
        "next_break": "PRÓXIMA TANDA {time} · {n} aviso(s) · {dur}",
        "next_ready": "PRECARGADA, lista para lanzar", "next_waiting": "Todavía sin precargar",
        "next_return": "vuelve a: {name}",
        "mode_auto": "Sale sola a su hora", "mode_manual": "Sale con el botón",
        "no_breaks": "No quedan tandas pendientes en la lista de hoy",
        "no_schedule": "El Playout no tiene tandas en la lista de hoy.",
        "menu_next": "Dejar como próxima tanda", "menu_repeat": "Volver a lanzar esta tanda",
        "break_of": "Corte {time}", "spots": "{n} aviso(s)", "today": "LISTA DEL PLAYOUT · {day}",
        "close_on_air": "Hay una tanda al aire.\nSi cerrás ahora, no vuelve sola al vivo.\n\n¿Cerrar igual?",
        "log_loaded": "Lista del Playout ({day}): {hoy} corte(s) de tandas.",
        "log_read_error": "No se pudo leer la lista del Playout: {error}",
        "log_no_connection": "Sin conexión con el mezclador ({url}).",
        "log_missing": "Falta el archivo, se saltea: {ruta}",
        "log_all_missing": "Corte {time}: no hay ningún archivo disponible.",
        "log_list_failed": "No se pudo crear la entrada {name} en el mezclador.",
        "log_list_on_air": "{name} está al aire: no se precarga hasta que salga.",
        "log_add_failed": "El mezclador rechazó el archivo: {ruta}",
        "log_preloaded": "Corte {time} precargado: {n} aviso(s), {dur}.",
        "log_no_return": "No se pudo saber a qué entrada volver. Elegí una en «Volver a».",
        "log_fired": "TANDA AL AIRE ({trigger}): corte {time}, {n} aviso(s). Vuelve a «{name}».",
        "log_spot": "Aviso {i}/{n}: {name}",
        "log_overlays_off": "Overlays apagados durante la tanda: {n}. Se reponen al volver.",
        "log_returned": "Fin de tanda ({trigger}): se volvió a «{name}».",
        "log_return_failed": "El mezclador no confirmó la vuelta a «{name}».",
        "log_return_skipped": "Fin de tanda: la salida ya no estaba en la tanda, no se cambió nada.",
        "log_busy": "Ya hay una tanda al aire.", "log_nothing": "No hay ningún corte para lanzar.",
        "log_not_on_air": "No hay ninguna tanda al aire.",
        "log_auto_on": "Modo AUTOMÁTICO: las tandas salen solas a su hora.",
        "log_auto_off": "Modo MANUAL: las tandas salen con el botón.",
        "trigger_manual": "BOTÓN", "trigger_auto": "HORARIO", "trigger_end": "FIN", "trigger_operator": "OPERADOR",
    },
    "en": {
        "subtitle": "Breaks without starting Playout", "return_to": "RETURN TO", "list": "LIST",
        "log_list_changed": "Now watching the breaks of {name} ({url}).",
        "return_list": "LIVE that follows in the list", "return_auto": "Input that was on air",
        "transition": "TRANSITION", "cut": "Cut", "fade": "Fade", "preload_s": "PRELOAD",
        "auto": "AUTOMATIC BY SCHEDULE", "btn_preload": "PRELOAD", "btn_fire": "FIRE BREAK",
        "btn_return": "BACK TO LIVE", "btn_reload": "Reload list", "col_break": "Break / spot",
        "col_time": "Time", "col_duration": "Duration", "col_return": "Returns to", "col_state": "State",
        "st_air": "ON AIR", "st_loaded": "PRELOADED", "st_done": "AIRED", "st_next": "NEXT",
        "st_past": "MISSED", "st_pending": "PENDING", "connected": "● vMix / Engine connected",
        "disconnected": "● vMix / Engine not connected", "on_air": "ON AIR: {name}",
        "returns_to": "Spot {i} of {n} · returns to: {name}",
        "next_break": "NEXT BREAK {time} · {n} spot(s) · {dur}",
        "next_ready": "PRELOADED, ready to fire", "next_waiting": "Not preloaded yet",
        "next_return": "returns to: {name}",
        "mode_auto": "Fires on schedule", "mode_manual": "Fires with the button",
        "no_breaks": "No pending breaks left in today's list",
        "no_schedule": "Playout has no breaks in today's list.",
        "menu_next": "Set as next break", "menu_repeat": "Fire this break again",
        "break_of": "Break {time}", "spots": "{n} spot(s)", "today": "PLAYOUT LIST · {day}",
        "close_on_air": "A break is on air.\nIf you close now, it will not return to live by itself.\n\nClose anyway?",
        "log_loaded": "Playout list ({day}): {hoy} break(s).",
        "log_read_error": "Could not read the Playout list: {error}",
        "log_no_connection": "No connection to the mixer ({url}).",
        "log_missing": "File missing, skipped: {ruta}",
        "log_all_missing": "Break {time}: no file is available.",
        "log_list_failed": "Could not create the {name} input in the mixer.",
        "log_list_on_air": "{name} is on air: it will not be preloaded until it leaves.",
        "log_add_failed": "The mixer rejected the file: {ruta}",
        "log_preloaded": "Break {time} preloaded: {n} spot(s), {dur}.",
        "log_no_return": "Could not tell which input to return to. Pick one in “Return to”.",
        "log_fired": "BREAK ON AIR ({trigger}): break {time}, {n} spot(s). Returns to “{name}”.",
        "log_spot": "Spot {i}/{n}: {name}",
        "log_overlays_off": "Overlays turned off during the break: {n}. Restored on return.",
        "log_returned": "Break ended ({trigger}): returned to “{name}”.",
        "log_return_failed": "The mixer did not confirm the return to “{name}”.",
        "log_return_skipped": "Break ended: the output was no longer on the break, nothing was changed.",
        "log_busy": "A break is already on air.", "log_nothing": "There is no break to fire.",
        "log_not_on_air": "No break is on air.",
        "log_auto_on": "AUTOMATIC mode: breaks fire on schedule.",
        "log_auto_off": "MANUAL mode: breaks fire with the button.",
        "trigger_manual": "BUTTON", "trigger_auto": "SCHEDULE", "trigger_end": "END", "trigger_operator": "OPERATOR",
    },
    "pt": {
        "subtitle": "Intervalos sem iniciar o Playout", "return_to": "VOLTAR PARA", "list": "LISTA",
        "log_list_changed": "Agora mostra os intervalos de {name} ({url}).",
        "return_list": "AO VIVO que segue na lista", "return_auto": "Entrada que estava no ar",
        "transition": "TRANSIÇÃO", "cut": "Corte", "fade": "Fusão", "preload_s": "PRÉ-CARGA",
        "auto": "AUTOMÁTICO POR HORÁRIO", "btn_preload": "PRÉ-CARREGAR", "btn_fire": "LANÇAR INTERVALO",
        "btn_return": "VOLTAR AO VIVO", "btn_reload": "Recarregar lista", "col_break": "Intervalo / anúncio",
        "col_time": "Hora", "col_duration": "Duração", "col_return": "Volta para", "col_state": "Estado",
        "st_air": "NO AR", "st_loaded": "PRÉ-CARREGADO", "st_done": "EMITIDO", "st_next": "PRÓXIMO",
        "st_past": "PASSADO", "st_pending": "PENDENTE", "connected": "● vMix / Engine conectado",
        "disconnected": "● vMix / Engine sem conexão", "on_air": "NO AR: {name}",
        "returns_to": "Anúncio {i} de {n} · volta para: {name}",
        "next_break": "PRÓXIMO INTERVALO {time} · {n} anúncio(s) · {dur}",
        "next_ready": "PRÉ-CARREGADO, pronto para lançar", "next_waiting": "Ainda sem pré-carga",
        "next_return": "volta para: {name}",
        "mode_auto": "Sai sozinho no horário", "mode_manual": "Sai com o botão",
        "no_breaks": "Não restam intervalos pendentes na lista de hoje",
        "no_schedule": "O Playout não tem intervalos na lista de hoje.",
        "menu_next": "Deixar como próximo intervalo", "menu_repeat": "Lançar este intervalo de novo",
        "break_of": "Intervalo {time}", "spots": "{n} anúncio(s)", "today": "LISTA DO PLAYOUT · {day}",
        "close_on_air": "Há um intervalo no ar.\nSe fechar agora, ele não volta sozinho ao vivo.\n\nFechar mesmo assim?",
        "log_loaded": "Lista do Playout ({day}): {hoy} intervalo(s).",
        "log_read_error": "Não foi possível ler a lista do Playout: {error}",
        "log_no_connection": "Sem conexão com o mixer ({url}).",
        "log_missing": "Arquivo ausente, ignorado: {ruta}",
        "log_all_missing": "Intervalo {time}: nenhum arquivo disponível.",
        "log_list_failed": "Não foi possível criar a entrada {name} no mixer.",
        "log_list_on_air": "{name} está no ar: não será pré-carregado até sair.",
        "log_add_failed": "O mixer rejeitou o arquivo: {ruta}",
        "log_preloaded": "Intervalo {time} pré-carregado: {n} anúncio(s), {dur}.",
        "log_no_return": "Não foi possível saber para qual entrada voltar. Escolha uma em «Voltar para».",
        "log_fired": "INTERVALO NO AR ({trigger}): intervalo {time}, {n} anúncio(s). Volta para «{name}».",
        "log_spot": "Anúncio {i}/{n}: {name}",
        "log_overlays_off": "Overlays desligados durante o intervalo: {n}. Voltam ao retornar.",
        "log_returned": "Fim do intervalo ({trigger}): voltou para «{name}».",
        "log_return_failed": "O mixer não confirmou a volta para «{name}».",
        "log_return_skipped": "Fim do intervalo: a saída já não estava no intervalo, nada foi alterado.",
        "log_busy": "Já há um intervalo no ar.", "log_nothing": "Não há intervalo para lançar.",
        "log_not_on_air": "Não há intervalo no ar.",
        "log_auto_on": "Modo AUTOMÁTICO: os intervalos saem no horário.",
        "log_auto_off": "Modo MANUAL: os intervalos saem com o botão.",
        "trigger_manual": "BOTÃO", "trigger_auto": "HORÁRIO", "trigger_end": "FIM", "trigger_operator": "OPERADOR",
    },
}
DAY_TRANSLATIONS = {
    "es": dict(zip(DIAS, DIAS)),
    "en": dict(zip(DIAS, ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])),
    "pt": dict(zip(DIAS, ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo"])),
}


def leer_json(path):
    try:
        datos = json.loads(Path(path).read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except Exception:
        return {}


def guardar_json(path, datos):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporal = path.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(temporal), str(path))


def load_language():
    value = leer_json(SUITE_CONFIG_FILE).get("language", "es")
    return value if value in TRANSLATIONS else "es"


CURRENT_LANGUAGE = load_language()


def tr(key):
    return TRANSLATIONS.get(CURRENT_LANGUAGE, TRANSLATIONS["es"]).get(key, key)


def trf(key, **kwargs):
    try:
        return tr(key).format(**kwargs)
    except Exception:
        return tr(key)


def visible_day(day):
    return DAY_TRANSLATIONS.get(CURRENT_LANGUAGE, DAY_TRANSLATIONS["es"]).get(day, day)


def normalizar_url(url):
    url = str(url or "").strip()
    if not url:
        return ""
    if "://" not in url:
        url = "http://" + url
    return url if url.lower().endswith("/api/") else url.rstrip("/") + "/api/"


def suite_vmix_url():
    """Dirección de vMix / Engine que se cargó en Playout (config compartido de la suite)."""
    return normalizar_url(leer_json(SUITE_CONFIG_FILE).get("vmix_url")) or DEFAULT_VMIX_URL


def cargar_config():
    config = dict(CONFIG_DEFECTO)
    config.update({k: v for k, v in leer_json(CONFIG_FILE).items() if k in CONFIG_DEFECTO})
    config["transicion"] = "Fade" if config["transicion"] == "Fade" else "Cut"
    try:
        config["precarga"] = max(5, min(600, int(config["precarga"])))
    except (TypeError, ValueError):
        config["precarga"] = CONFIG_DEFECTO["precarga"]
    config["auto"] = bool(config["auto"])
    config["retorno"] = str(config["retorno"] or "")
    try:
        config["lista"] = int(config["lista"]) if int(config["lista"]) in LISTAS else 1
    except (TypeError, ValueError):
        config["lista"] = 1
    return config


def datos_lista(numero):
    """Lo que Playout guardó de la lista 2-4 (vacío para la lista 1 o si no está)."""
    for lista in leer_json(MULTILISTA_FILE).get("listas") or []:
        try:
            if int(lista.get("numero")) == int(numero):
                return lista
        except (TypeError, ValueError, AttributeError):
            continue
    return {}


def nombres_listas():
    nombres = {n: f"LISTA {n}" for n in LISTAS}
    datos = leer_json(MULTILISTA_FILE)
    if str(datos.get("nombre_lista1") or "").strip():
        nombres[1] = str(datos["nombre_lista1"]).strip()
    for n in LISTAS[1:]:
        nombre = str(datos_lista(n).get("nombre") or "").strip()
        if nombre:
            nombres[n] = nombre
    return nombres


def origen_lista(numero):
    """De qué lista salen las filas: una lista "Copia de" emite la programación de otra."""
    vistas = set()
    while numero != 1 and numero not in vistas:
        vistas.add(numero)
        try:
            copia = int(datos_lista(numero).get("copia_de") or 0)
        except (TypeError, ValueError):
            copia = 0
        if copia not in LISTAS or copia == numero:
            break
        numero = copia
    return numero


def url_lista(numero):
    """Dirección del mezclador de la lista (la lista 1 usa la de Playout)."""
    if numero == 1:
        return suite_vmix_url()
    datos = datos_lista(numero)
    if datos.get("motor") == "obs":
        return f"http://127.0.0.1:{PUERTO_OBS[numero]}/api/"
    return normalizar_url(datos.get("url")) or suite_vmix_url()


def salida_lista(numero):
    """("programa", None) o (salida, función de vMix que la rutea). OBS tiene una sola salida."""
    if numero == 1:
        return "programa", None
    datos = datos_lista(numero)
    destino = str(datos.get("destino") or "")
    if datos.get("motor") == "obs" or destino not in SALIDAS:
        return "programa", None
    return destino, SALIDAS[destino]


def nombre_tandas(numero):
    """La List de tandas en el mezclador: una por lista (pueden compartir el mismo vMix)."""
    return LISTA_TANDAS if numero == 1 else f"Break_L{numero}"


def emitidas_file(numero):
    return EMITIDAS_FILE if numero == 1 else DATA_DIR / f"break_emitidas_lista{numero}.json"


def hms_a_segundos(texto):
    """HH:MM:SS -> segundos desde medianoche; None si la fila no tiene hora."""
    try:
        h, m, s = (int(x) for x in str(texto or "").strip().split(":"))
        return h * 3600 + m * 60 + s
    except ValueError:
        return None


def formato_hms(segundos):
    if segundos is None:
        return "--:--:--"
    segundos = max(0, int(segundos))
    return f"{segundos // 3600:02d}:{segundos % 3600 // 60:02d}:{segundos % 60:02d}"


def formato_mmss(segundos):
    segundos = max(0, int(segundos))
    return f"{segundos // 60:02d}:{segundos % 60:02d}"


def segundos_del_dia(momento):
    return momento.hour * 3600 + momento.minute * 60 + momento.second + momento.microsecond / 1_000_000


def leer_lista_playout(dia, db=PLAYOUT_DB, lista=1):
    """Filas principales del día, en el orden de Playout. Solo lectura. Las listas 2-4
    están en playlist_listas; en un VIVO, el nombre es el input de vMix que usa."""
    conexion = sqlite3.connect(Path(db).as_uri() + "?mode=ro", uri=True, timeout=3)
    try:
        if lista == 1:
            filas = conexion.execute(
                "SELECT id, tipo, nombre, path, duracion, hora_inicio FROM playlist "
                "WHERE (parent_id = 0 OR parent_id IS NULL) AND dia_semana = ? ORDER BY orden ASC, id ASC",
                (dia,)).fetchall()
        else:
            filas = conexion.execute(
                "SELECT id, tipo, CASE WHEN UPPER(tipo) = 'VIVO' AND COALESCE(vmix_input, '') <> '' "
                "THEN vmix_input ELSE nombre END, path, duracion, hora_inicio FROM playlist_listas "
                "WHERE lista = ? AND dia_semana = ? ORDER BY orden ASC, id ASC", (int(lista), dia)).fetchall()
    finally:
        conexion.close()
    return [{"id": f[0], "tipo": str(f[1] or "").upper(), "nombre": str(f[2] or ""), "path": str(f[3] or ""),
             "duracion": f[4], "hora_inicio": str(f[5] or "").strip()} for f in filas]


def armar_cortes(filas):
    """Cortes publicitarios de la lista: las TANDAS seguidas forman un corte.
    Cada uno lleva el VIVO que le sigue (hacia adelante y, si no hay, desde el
    principio de la lista), que es a donde se vuelve al terminar."""
    cortes, actual = [], None
    for indice, fila in enumerate(filas):
        if fila["tipo"] != "TANDA":
            actual = None
            continue
        if actual is None:
            actual = {"primero": indice, "inicio": hms_a_segundos(fila["hora_inicio"]), "items": []}
            cortes.append(actual)
        try:
            duracion = max(1, int(fila["duracion"] or 0))
        except (TypeError, ValueError):
            duracion = 1
        actual["items"].append({"nombre": fila["nombre"], "path": fila["path"], "duracion": duracion})
    vistos = set()
    for corte in cortes:
        despues = corte["primero"] + len(corte["items"])
        orden = list(range(despues, len(filas))) + list(range(0, corte["primero"]))
        corte["vivo"] = next((filas[i]["nombre"] for i in orden if filas[i]["tipo"] == "VIVO"), "")
        corte["duracion"] = sum(item["duracion"] for item in corte["items"])
        # El id sobrevive a que Schedule vuelva a publicar la semana (cambian los id de la base).
        corte["id"] = f"{formato_hms(corte['inicio'])}|{corte['items'][0]['nombre']}"
        if corte["id"] in vistos:
            corte["id"] += f"#{corte['primero']}"
        vistos.add(corte["id"])
    return cortes


def firma_bloque(bloque):
    return tuple((item["path"], item["duracion"]) for item in bloque["items"])


def parsear_estado(contenido):
    """XML de la API (vMix o TopoPro Engine) -> entrada al aire e inputs."""
    raiz = ET.fromstring(contenido)
    inputs = []
    for nodo in raiz.findall(".//input"):
        titulo = (nodo.get("title") or "").strip()
        try:
            indice = int(nodo.get("selectedIndex"))
        except (TypeError, ValueError):
            indice = None
        inputs.append({"numero": (nodo.get("number") or "").strip(), "key": (nodo.get("key") or "").strip(),
                       "titulo": titulo, "corto": (nodo.get("shortTitle") or "").strip() or titulo,
                       "indice": indice})
    overlays = {}
    for nodo in raiz.findall(".//overlays/overlay"):
        valor = (nodo.text or nodo.get("key") or nodo.get("input") or "").strip()
        try:
            numero = int(nodo.get("number") or nodo.get("index") or 0)
        except ValueError:
            continue
        if numero and valor and valor != "0":
            overlays[numero] = valor  # overlay prendido -> input que muestra
    return {"activo": (raiz.findtext("active") or "").strip(), "inputs": inputs, "overlays": overlays}


def buscar_input(estado, nombre):
    """Input por nombre o key. En una List, title incluye el clip actual;
    shortTitle es el nombre. Acepta también el formato '3 - Nombre' de Schedule."""
    limpio = re.sub(r"^\s*\d+\s*-\s*", "", str(nombre or "")).strip().lower()
    if not limpio or not estado:
        return None
    buscados = {limpio, os.path.splitext(limpio)[0]}
    for entrada in estado["inputs"]:
        candidatos = {entrada["key"].lower()}
        for valor in (entrada["titulo"].lower(), entrada["corto"].lower()):
            candidatos.update((valor, os.path.splitext(valor)[0]))
        candidatos.discard("")
        if buscados & candidatos:
            return entrada
    return None


def referencia_input(entrada):
    return entrada["key"] or entrada["numero"] or entrada["corto"]


def registrar_tanda_emitida(nombre, duracion, dia, carpeta=""):
    """Un renglón por aviso que salió al aire, en el mismo informe de Playout."""
    REPORTE_TANDAS_FILE.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not REPORTE_TANDAS_FILE.exists()
    with open(REPORTE_TANDAS_FILE, "a", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        if nuevo:
            writer.writerow(REPORTE_TANDAS_ENCABEZADO)
        ahora = datetime.now()
        writer.writerow([ahora.strftime("%Y-%m-%d"), ahora.strftime("%H:%M:%S"),
                         dia or "", nombre, int(duracion), carpeta])


class Mezclador:
    """API HTTP de vMix. TopoPro Engine atiende la misma API en el mismo puerto."""

    def __init__(self, url):
        self.url = url

    def estado(self, timeout=2):
        try:
            respuesta = requests.get(self.url, timeout=timeout)
            if respuesta.status_code != 200:
                return None
            return parsear_estado(respuesta.content)
        except Exception:
            return None

    def funcion(self, nombre, **parametros):
        try:
            respuesta = requests.get(self.url, params={"Function": nombre, **parametros}, timeout=5)
            return respuesta.status_code == 200
        except Exception:
            return False


class MotorBreak:
    """Lógica de emisión, sin interfaz. tick() se llama varias veces por segundo
    desde un hilo propio; la interfaz manda órdenes con ordenar() y lee self.vista."""

    def __init__(self, mezclador, config=None, reloj=datetime.now, mono=time.monotonic,
                 dormir=time.sleep, existe=os.path.exists, db=PLAYOUT_DB, url_suite=None):
        self.mezclador = mezclador
        self.config = dict(CONFIG_DEFECTO, **(config or {}))
        self.reloj, self.mono, self.dormir, self.existe = reloj, mono, dormir, existe
        self.db = Path(db)
        self.url_suite = url_suite  # función que da la dirección vigente del mezclador
        self.cortes = []           # cortes de la lista de hoy, en orden
        self.comandos = queue.Queue()
        self.registro = queue.Queue()
        self.cargado = None        # corte precargado en la List: {"id", "firma", "items"}
        self.aire = None           # corte al aire
        self.puntero = None        # id del próximo corte
        self.fecha = None
        self.emitidos = set()
        self.conectado = False
        self.inputs = []
        self.vista = {}
        self._fuente = None        # (mtime de la base, día) de la última lectura
        self._revisar_lista = 0.0
        self._sondeo = 0.0
        self._reintento = 0.0
        self._estado_publicado = (False, 0.0)
        self._sin_reintento = None  # corte que falló con el mezclador conectado: no se insiste solo
        self._error_lectura = ""
        self._activo = True
        self.lista = int(self.config.get("lista") or 1)
        self.tandas = nombre_tandas(self.lista)

    # --- utilidades -----------------------------------------------------
    def _en_programa(self):
        return salida_lista(self.lista)[0] == "programa"

    def _obs(self):
        return self.lista != 1 and datos_lista(self.lista).get("motor") == "obs"

    def _poner(self, entrada):
        """Pone `entrada` en la salida de la lista: Programa (Cut) o su Output de vMix."""
        _salida, funcion = salida_lista(self.lista)
        if funcion:
            return self.mezclador.funcion(funcion, Value="Input", Input=entrada)
        return self.mezclador.funcion("CutDirect" if self._obs() else "Cut", Input=entrada)

    def cambiar_lista(self, numero):
        """Pasa a mirar las tandas de otra lista (con su mezclador y su salida)."""
        numero = int(numero) if int(numero) in LISTAS else 1
        if numero == self.lista:
            return False
        if self.aire:
            self.log("ALERTA", "log_busy")
            return False
        self.lista = numero
        self.config["lista"] = numero
        self.tandas = nombre_tandas(numero)
        self.cortes, self.cargado, self.puntero = [], None, None
        self.fecha, self.emitidos = None, set()
        self._fuente, self._revisar_lista, self._sondeo, self._reintento = None, 0.0, 0.0, 0.0
        self._sin_reintento = None
        self.mezclador.url = url_lista(numero)
        self.conectado, self.inputs = False, []
        self.log("INFO", "log_list_changed", name=nombres_listas().get(numero, numero), url=self.mezclador.url)
        return True

    def log(self, nivel, clave, **datos):
        self.registro.put((self.reloj().strftime("%H:%M:%S"), nivel, trf(clave, **datos)))

    def ordenar(self, accion, valor=None):
        self.comandos.put((accion, valor))

    def _bloque(self, bloque_id):
        return next((bloque for bloque in self.cortes if bloque["id"] == bloque_id), None)

    def _lista(self, estado=None):
        entrada = buscar_input(estado, self.tandas) if estado else None
        return referencia_input(entrada) if entrada else self.tandas

    # --- lista del Playout ----------------------------------------------
    def _rotar_dia(self, ahora):
        fecha = ahora.date().isoformat()
        if fecha == self.fecha:
            return
        primera_vez = self.fecha is None
        self.fecha = fecha
        self.emitidos = set()
        self.puntero = None
        if primera_vez:
            guardado = leer_json(emitidas_file(self.lista))
            if guardado.get("fecha") == fecha:
                self.emitidos = set(guardado.get("ids") or [])

    def cargar_lista(self, ahora, forzar=False):
        """Vuelve a leer la lista de Playout cuando su base cambió o cambió el día."""
        dia = DIAS[ahora.weekday()]
        try:
            mtime = self.db.stat().st_mtime
        except OSError:
            mtime = None
        origen = origen_lista(self.lista)
        if (mtime, dia, origen) == self._fuente and not forzar:
            return False
        try:
            cortes = armar_cortes(leer_lista_playout(dia, self.db, origen)) if mtime is not None else []
        except Exception as error:
            # Playout puede estar escribiendo: se vuelve a intentar sola.
            self._fuente = None
            if str(error) != self._error_lectura:
                self._error_lectura = str(error)
                self.log("ERROR", "log_read_error", error=error)
            return False
        self._fuente = (mtime, dia, origen)
        self._error_lectura = ""
        self.cortes = cortes
        if self.cargado:
            vigente = self._bloque(self.cargado["id"])
            if not vigente or firma_bloque(vigente) != self.cargado["firma"]:
                self.cargado = None
        self.log("OK", "log_loaded", day=visible_day(dia), hoy=len(cortes))
        return True

    def _actualizar_puntero(self, ahora_s):
        pendientes = [bloque for bloque in self.cortes if bloque["id"] not in self.emitidos]
        if self.config["auto"]:
            self.puntero = next((bloque["id"] for bloque in pendientes if bloque["inicio"] is not None
                                 and bloque["inicio"] + ATRASO_MAXIMO_SEGUNDOS >= ahora_s), None)
        elif self.puntero not in {bloque["id"] for bloque in pendientes}:
            # Solo al abrir (o al cambiar de día) se ubica por el reloj. Después el
            # próximo se queda fijo hasta que sale, aunque el vivo se estire y su hora pase.
            self.puntero = next((bloque["id"] for bloque in pendientes if bloque["inicio"] is None
                                 or bloque["inicio"] + bloque["duracion"] >= ahora_s), None)

    def _marcar_emitido(self, bloque):
        self.emitidos.add(bloque["id"])
        # Sigue el orden de la lista: después de este corte va el que le sigue.
        posterior = self.cortes[self.cortes.index(bloque) + 1:] if bloque in self.cortes else []
        self.puntero = next((otro["id"] for otro in posterior if otro["id"] not in self.emitidos), None)
        try:
            guardar_json(emitidas_file(self.lista), {"fecha": self.fecha, "ids": sorted(self.emitidos)})
        except OSError:
            pass

    # --- mezclador ------------------------------------------------------
    def _asegurar_lista(self, estado):
        """Crea la List propia si no existe. Nunca toca un input existente."""
        if buscar_input(estado, self.tandas):
            return True
        lista_vacia = DATA_DIR / f"{self.tandas}.m3u"
        if not lista_vacia.exists():
            lista_vacia.write_text("", encoding="utf-8")
        antes = {entrada["key"] for entrada in estado["inputs"]}
        for valor in (f"VideoList|{os.path.normpath(str(lista_vacia))}", "VideoList|"):
            if not self.mezclador.funcion("AddInput", Value=valor):
                continue
            for _ in range(10):
                self.dormir(0.5)
                ahora = self.mezclador.estado()
                nuevos = [e["key"] for e in (ahora or {"inputs": []})["inputs"] if e["key"] and e["key"] not in antes]
                if nuevos:
                    return self.mezclador.funcion("SetInputName", Input=nuevos[0], Value=self.tandas)
        return False

    def precargar(self, bloque, avisar=True):
        """Deja el corte cargado y detenido en el primer aviso. Solo marca éxito
        si el mezclador aceptó los archivos."""
        estado = self.mezclador.estado()
        self.conectado = estado is not None
        if estado is None:
            if avisar:
                self.log("ERROR", "log_no_connection", url=self.mezclador.url)
            return False
        hora = formato_hms(bloque["inicio"])
        items = []
        for item in bloque["items"]:
            ruta = os.path.normpath(item["path"]) if item["path"] else ""
            if ruta and self.existe(ruta_local(ruta)):
                items.append(dict(item, path=ruta))
            else:
                self.log("ALERTA", "log_missing", ruta=ruta or item["nombre"])
        if not items:
            self.log("ERROR", "log_all_missing", time=hora)
            return False
        entrada = buscar_input(estado, self.tandas)
        if self._en_programa() and entrada and entrada["numero"] and entrada["numero"] == estado["activo"]:
            # Quedó una tanda al aire (por ejemplo, de antes de reabrir el programa).
            self.log("ALERTA", "log_list_on_air", name=self.tandas)
            return False
        if not self._asegurar_lista(estado):
            self.log("ERROR", "log_list_failed", name=self.tandas)
            return False
        self.cargado = None
        lista = self._lista(self.mezclador.estado())
        self.mezclador.funcion("Stop", Input=lista)
        self.mezclador.funcion("ListRemoveAll", Input=lista)
        self.dormir(0.25)
        aceptados = []
        for item in items:
            if self.mezclador.funcion("ListAdd", Input=lista, Value=ruta_para(item["path"], self.mezclador.url)):
                aceptados.append(item)
            else:
                self.log("ERROR", "log_add_failed", ruta=item["path"])
            self.dormir(0.15)
        if not aceptados:
            return False
        self.dormir(0.5)
        seleccion = self.mezclador.funcion("SelectIndex", Input=lista, Value="1")
        self.dormir(0.2)
        self.mezclador.funcion("Stop", Input=lista)
        if not seleccion:
            return False
        self.cargado = {"id": bloque["id"], "firma": firma_bloque(bloque), "items": aceptados}
        self.log("OK", "log_preloaded", time=hora, n=len(aceptados),
                 dur=formato_mmss(sum(item["duracion"] for item in aceptados)))
        return True

    def _resolver_retorno(self, estado, bloque):
        """(referencia, nombre, es_vivo_de_lista) de la entrada a la que se vuelve, o None."""
        lista = buscar_input(estado, self.tandas)
        al_aire = next((e for e in estado["inputs"] if e["numero"] and e["numero"] == estado["activo"]), None)
        modo = self.config["retorno"]
        de_lista = False
        if modo == RETORNO_AIRE:
            entrada = al_aire
        elif modo:
            entrada = buscar_input(estado, modo)
        else:
            entrada = buscar_input(estado, bloque["vivo"])
            de_lista = entrada is not None
            # Lista sin VIVO, o un VIVO que no existe en el mezclador: lo que estaba al aire.
            entrada = entrada or al_aire
        if not entrada or (lista and entrada["key"] == lista["key"] and entrada["numero"] == lista["numero"]):
            return None
        return referencia_input(entrada), entrada["corto"], de_lista

    def disparar(self, bloque, trigger):
        if self.aire:
            self.log("ALERTA", "log_busy")
            return False
        estado = self.mezclador.estado()
        self.conectado = estado is not None
        if estado is None:
            self.log("ERROR", "log_no_connection", url=self.mezclador.url)
            return False
        retorno = self._resolver_retorno(estado, bloque)
        if not retorno:
            self.log("ERROR", "log_no_return")
            return False
        if not (self.cargado and self.cargado["id"] == bloque["id"]
                and self.cargado["firma"] == firma_bloque(bloque)):
            if not self.precargar(bloque):
                return False
            estado = self.mezclador.estado() or estado
        lista = self._lista(estado)
        items = self.cargado["items"]
        # La tanda sale limpia: se apagan los overlays prendidos y se devuelven al volver al vivo.
        overlays = dict(estado.get("overlays") or {}) if self._en_programa() else {}
        self._escribir_estado(True)  # antes de apagarlos: Titles no tiene que reponer el ticker
        self._overlays(overlays, "Off")
        self.mezclador.funcion("Play", Input=lista)
        self.dormir(0.1)
        if not self._poner(lista):
            self.mezclador.funcion("Stop", Input=lista)
            self._overlays(overlays, "In")
            self.log("ERROR", "log_no_connection", url=self.mezclador.url)
            return False
        limites, acumulado = [], 0
        for item in items:
            acumulado += item["duracion"]
            limites.append(acumulado)
        self.aire = {"bloque": bloque, "items": items, "limites": limites, "indice": 0,
                     "inicio": self.mono(), "retorno": retorno[0], "retorno_nombre": retorno[1],
                     "retorno_vivo": retorno[2], "overlays": overlays}
        self._marcar_emitido(bloque)
        if overlays:
            self.log("INFO", "log_overlays_off", n=len(overlays))
        self.log("OK", "log_fired", trigger=tr(trigger), time=formato_hms(bloque["inicio"]),
                 n=len(items), name=retorno[1])
        self._registrar_aviso(0)
        return True

    def _overlays(self, overlays, accion):
        for numero, valor in overlays.items():
            self.mezclador.funcion(f"OverlayInput{numero}{accion}", Input=valor)

    def _publicar_estado(self):
        """Avisa al resto de la suite si hay una tanda al aire. Mientras dura se
        renueva cada segundo, así un archivo viejo no deja nada bloqueado."""
        al_aire = self.aire is not None
        antes, cuando = self._estado_publicado
        if al_aire != antes or (al_aire and self.mono() - cuando >= 1):
            self._escribir_estado(al_aire)

    def _escribir_estado(self, al_aire):
        self._estado_publicado = (al_aire, self.mono())
        try:
            guardar_json(ESTADO_FILE, {"format": "topopro-break-status", "al_aire": al_aire, "lista": self.lista,
                                       "updated_at": datetime.now().isoformat(timespec="seconds")})
        except OSError:
            pass

    def _registrar_aviso(self, indice):
        item = self.aire["items"][indice]
        self.log("INFO", "log_spot", i=indice + 1, n=len(self.aire["items"]), name=item["nombre"])
        try:
            registrar_tanda_emitida(item["nombre"], item["duracion"], DIAS[self.reloj().weekday()],
                                    os.path.dirname(item["path"]))
        except OSError:
            pass
        asrun.puntual(self.lista, item["nombre"], "TANDA", item["duracion"], item["path"], "break")

    def _seguir_aire(self):
        aire = self.aire
        transcurrido = self.mono() - aire["inicio"]
        if transcurrido >= aire["limites"][-1]:
            self.volver("trigger_end")
            return
        indice = aire["indice"]
        if indice < len(aire["items"]) - 1 and transcurrido >= aire["limites"][indice]:
            # La List avanza sola al terminar el archivo. Se fuerza el cambio solo si
            # todavía no pasó (aviso recortado en Schedule, o un motor que no avanza).
            estado = self.mezclador.estado()
            entrada = buscar_input(estado, self.tandas) if estado else None
            if not entrada or entrada["indice"] != indice + 2:
                lista = self._lista(estado)
                self.mezclador.funcion("SelectIndex", Input=lista, Value=str(indice + 2))
                self.mezclador.funcion("Play", Input=lista)
            aire["indice"] = indice + 1
            self._registrar_aviso(indice + 1)

    def volver(self, trigger):
        """Vuelve al vivo y deja la List limpia para el próximo corte."""
        aire = self.aire
        if not aire:
            self.log("ALERTA", "log_not_on_air")
            return False
        estado = self.mezclador.estado()
        entrada = buscar_input(estado, self.tandas) if estado else None
        lista = self._lista(estado)
        espera = 0.15
        if self._en_programa() and entrada and estado["activo"] and entrada["numero"] \
                and estado["activo"] != entrada["numero"]:
            # El operador ya sacó la tanda del aire a mano: no se le pisa la salida.
            self.log("ALERTA", "log_return_skipped")
        else:
            hecho = False
            if self.config["transicion"] == "Fade" and self._en_programa() and not self._obs():
                hecho = self.mezclador.funcion("Fade", Input=aire["retorno"], Duration=str(FADE_MS))
                espera = FADE_MS / 1000 + 0.2
            if not hecho:
                hecho = self._poner(aire["retorno"])
            if hecho:
                if aire["retorno_vivo"]:
                    self.mezclador.funcion("Play", Input=aire["retorno"])  # igual que Playout al entrar a un VIVO
                self.log("OK", "log_returned", trigger=tr(trigger), name=aire["retorno_nombre"])
            else:
                self.log("ERROR", "log_return_failed", name=aire["retorno_nombre"])
        # Vuelva sola o con el botón, los overlays que estaban prendidos se reponen.
        self._overlays(aire["overlays"], "In")
        self.dormir(espera)
        self.mezclador.funcion("Stop", Input=lista)
        self.mezclador.funcion("ListRemoveAll", Input=lista)
        self.aire = None
        self.cargado = None
        self._reintento = 0.0
        return True

    # --- ciclo ----------------------------------------------------------
    def _atender(self, accion, valor, ahora):
        self._sin_reintento = None
        if accion == "config":
            auto_antes = self.config["auto"]
            lista = int(valor.get("lista") or self.lista)
            if lista != self.lista and not self.cambiar_lista(lista):
                valor = dict(valor, lista=self.lista)
            self.config.update(valor)
            if self.config["auto"] != auto_antes:
                self.log("INFO", "log_auto_on" if self.config["auto"] else "log_auto_off")
            self._reintento = 0.0
        elif accion == "recargar":
            self.cargar_lista(ahora, forzar=True)
        elif accion == "volver":
            self.volver("trigger_operator")
        elif accion == "elegir":
            if not self.config["auto"] and not self.aire and self._bloque(valor):
                # Elegir un corte ya emitido lo vuelve a dejar como próximo, para repetirlo.
                self.emitidos.discard(valor)
                self.puntero = valor
                self._reintento = 0.0
        elif accion in ("precargar", "disparar"):
            bloque = self._bloque(self.puntero)
            if self.aire:
                self.log("ALERTA", "log_busy")
            elif not bloque:
                self.log("ALERTA", "log_nothing")
            elif accion == "precargar":
                self.precargar(bloque)
            else:
                self.disparar(bloque, "trigger_manual")

    def tick(self):
        ahora = self.reloj()
        ahora_s = segundos_del_dia(ahora)
        self._rotar_dia(ahora)
        if self.mono() >= self._revisar_lista:
            self._revisar_lista = self.mono() + 1
            self.cargar_lista(ahora)
        if not self.aire:
            self._actualizar_puntero(ahora_s)
        while True:
            try:
                accion, valor = self.comandos.get_nowait()
            except queue.Empty:
                break
            self._atender(accion, valor, ahora)

        falta = None
        if self.aire:
            self._seguir_aire()
        else:
            self._actualizar_puntero(ahora_s)
            bloque = self._bloque(self.puntero)
            if bloque:
                falta = None if bloque["inicio"] is None else bloque["inicio"] - ahora_s
                listo = bool(self.cargado and self.cargado["id"] == bloque["id"])
                if self.config["auto"] and falta <= 0:
                    if self.mono() >= self._reintento and not self.disparar(bloque, "trigger_auto"):
                        # Sin conexión se insiste hasta que el corte se dé por pasado.
                        self._reintento = self.mono() + (ATRASO_MAXIMO_SEGUNDOS + 1 if self.conectado else 2)
                elif not listo and self.mono() >= self._reintento and bloque["id"] != self._sin_reintento and (
                        not self.config["auto"] or falta <= self.config["precarga"]):
                    # En manual el próximo corte queda siempre precargado: el botón sale al instante.
                    if not self.precargar(bloque, avisar=False):
                        self._reintento = self.mono() + REINTENTO_SEGUNDOS
                        if self.conectado:
                            self._sin_reintento = bloque["id"]

        # Con un disparo automático encima no se gasta tiempo en sondear.
        if self.mono() >= self._sondeo and not (self.config["auto"] and falta is not None and 0 < falta < 5):
            self._sondeo = self.mono() + 2
            if not self.url_suite:
                url = self.mezclador.url
            else:
                url = self.url_suite() if self.lista == 1 else url_lista(self.lista)
            if url != self.mezclador.url:
                # El operador cambió la dirección en Playout: se sigue sola, como Schedule y Titles.
                self.mezclador.url = url
                self.cargado = None
            estado = self.mezclador.estado(timeout=1.5)
            self.conectado = estado is not None
            if estado:
                self.inputs = [e["corto"] for e in estado["inputs"]
                               if e["corto"] and e["corto"].lower() != self.tandas.lower()]
        self._publicar_estado()
        self._armar_vista(ahora, ahora_s)

    def _armar_vista(self, ahora, ahora_s):
        filas = []
        for bloque in self.cortes:
            if self.aire and self.aire["bloque"]["id"] == bloque["id"]:
                estado = "air"
            elif bloque["id"] in self.emitidos:
                estado = "done"
            elif self.cargado and self.cargado["id"] == bloque["id"]:
                estado = "loaded"
            elif bloque["id"] == self.puntero:
                estado = "next"
            elif bloque["inicio"] is not None and bloque["inicio"] + bloque["duracion"] < ahora_s:
                estado = "past"
            else:
                estado = "pending"
            filas.append({"id": bloque["id"], "inicio": bloque["inicio"], "duracion": bloque["duracion"],
                          "estado": estado, "vivo": bloque["vivo"],
                          "items": [(item["nombre"], item["duracion"]) for item in bloque["items"]]})
        aire = None
        if self.aire:
            transcurrido = self.mono() - self.aire["inicio"]
            indice = self.aire["indice"]
            aire = {"nombre": self.aire["items"][indice]["nombre"], "indice": indice + 1,
                    "total": len(self.aire["items"]), "retorno": self.aire["retorno_nombre"],
                    "restante": self.aire["limites"][-1] - transcurrido}
        proximo = self._bloque(self.puntero)
        self.vista = {
            "dia": DIAS[ahora.weekday()], "conectado": self.conectado, "inputs": list(self.inputs),
            "auto": self.config["auto"], "filas": filas, "aire": aire, "puntero": self.puntero,
            "proximo": None if not proximo or self.aire else {
                "inicio": proximo["inicio"], "duracion": proximo["duracion"], "n": len(proximo["items"]),
                "vivo": proximo["vivo"],
                "falta": None if proximo["inicio"] is None else proximo["inicio"] - ahora_s,
                "listo": bool(self.cargado and self.cargado["id"] == proximo["id"])},
        }

    def correr(self):
        while self._activo:
            try:
                self.tick()
            except Exception as error:  # el hilo de emisión no puede morir por un error puntual
                self.registro.put((self.reloj().strftime("%H:%M:%S"), "ERROR", str(error)))
                self.dormir(1)
            self.dormir(0.05)

    def detener(self):
        self._activo = False


ESTADOS = {"air": ("st_air", "#ff5964"), "loaded": ("st_loaded", "#18c8f4"), "done": ("st_done", "#5d7088"),
           "next": ("st_next", ACCENT), "past": ("st_past", "#5d7088"), "pending": ("st_pending", TEXT)}
COLORES_LOG = {"OK": "#25db72", "ERROR": "#ff5964", "ALERTA": "#f0a63a", "INFO": MUTED}


class BreakApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"{APP_TITLE} {APP_VERSION}")
        self.root.configure(bg=BG)
        fit_to_screen(self.root, 1120, 800, 900, 600)
        try:
            from topopro_brand import asset_path
            self._window_icon = tk.PhotoImage(file=str(asset_path("break")))
            self.root.iconphoto(True, self._window_icon)
        except Exception as exc:
            print(f"No se pudo cargar el icono: {exc}")

        self.config = cargar_config()
        self.motor = MotorBreak(Mezclador(url_lista(self.config["lista"])), self.config, url_suite=suite_vmix_url)
        self.nombres = nombres_listas()
        self._firma_filas = None
        self._estados = {}
        self._puntero_visto = None
        self._inputs_vistos = None
        self.build_ui()
        threading.Thread(target=self.motor.correr, daemon=True).start()
        self.root.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.root.after(200, self.refrescar)

    # --- interfaz -------------------------------------------------------
    def build_ui(self):
        setup_styles(self.root)

        header = tk.Frame(self.root, bg=BG, padx=18, pady=14)
        header.pack(fill="x")
        tk_logo(header, "break")
        brand = tk.Frame(header, bg=BG)
        brand.pack(side="left")
        tk.Label(brand, text="TOPOPRO / BREAK", bg=BG, fg=ACCENT,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(brand, text=tr("subtitle"), bg=BG, fg=TEXT,
                 font=("Segoe UI Semibold", 20)).pack(anchor="w")
        reloj = tk.Frame(header, bg=BG)
        reloj.pack(side="right")
        self.lbl_reloj = tk.Label(reloj, text="", bg=BG, fg=TEXT, font=("Segoe UI Semibold", 22))
        self.lbl_reloj.pack(anchor="e")
        self.lbl_conexion = tk.Label(reloj, text=tr("disconnected"), bg=BG, fg=DANGER,
                                     font=("Segoe UI", 9, "bold"))
        self.lbl_conexion.pack(anchor="e")

        top = tk.Frame(self.root, bg=CARD, padx=18, pady=12,
                       highlightbackground=BORDER, highlightthickness=1)
        top.pack(fill="x", padx=18, pady=(0, 10))

        def campo(titulo, variable, valores, ancho):
            """Etiqueta chica arriba y selector oscuro abajo, como en Schedule."""
            marco = tk.Frame(top, bg=CARD)
            marco.pack(side="left", padx=(0, 22))
            tk.Label(marco, text=titulo, bg=CARD, fg=MUTED, anchor="w",
                     font=("Segoe UI", 8, "bold")).pack(fill="x", pady=(0, 4))
            selector = dark_option(marco, variable, valores, width=ancho, anchor="w", padx=10, pady=6)
            selector.pack(fill="x")
            variable.trace_add("write", self.aplicar_config)
            return selector

        self.var_lista = tk.StringVar(value=self.nombres[self.config["lista"]])
        campo(tr("list"), self.var_lista, [self.nombres[n] for n in LISTAS], 22)

        retorno = self.config["retorno"]
        self.var_retorno = tk.StringVar(
            value=tr("return_auto") if retorno == RETORNO_AIRE else (retorno or tr("return_list")))
        self.selector_retorno = campo(tr("return_to"), self.var_retorno,
                                      [tr("return_list"), tr("return_auto")], 28)
        self.var_transicion = tk.StringVar(value=tr("fade") if self.config["transicion"] == "Fade" else tr("cut"))
        campo(tr("transition"), self.var_transicion, [tr("cut"), tr("fade")], 10)
        self.var_precarga = tk.StringVar(value=f"{self.config['precarga']} s")
        campo(tr("preload_s"), self.var_precarga, [f"{segundos} s" for segundos in PRECARGAS], 7)

        modo = tk.Frame(top, bg=CARD)
        modo.pack(side="right")
        tk.Label(modo, text=tr("auto"), bg=CARD, fg=MUTED, anchor="e",
                 font=("Segoe UI", 8, "bold")).pack(fill="x", pady=(0, 6))
        self.switch_auto = ToggleSwitch(modo, value=self.config["auto"], bg=CARD,
                                        command=self.aplicar_config)
        self.switch_auto.pack(anchor="e")

        aire = tk.Frame(self.root, bg=CARD, padx=18, pady=14,
                        highlightbackground=BORDER, highlightthickness=1)
        aire.pack(fill="x", padx=18, pady=(0, 10))
        textos = tk.Frame(aire, bg=CARD)
        textos.pack(side="left", fill="x", expand=True)
        self.lbl_estado = tk.Label(textos, text="", bg=CARD, fg=TEXT, anchor="w",
                                   font=("Segoe UI Semibold", 16))
        self.lbl_estado.pack(fill="x")
        self.lbl_detalle = tk.Label(textos, text="", bg=CARD, fg=MUTED, anchor="w", font=("Segoe UI", 10))
        self.lbl_detalle.pack(fill="x")
        self.lbl_contador = tk.Label(aire, text="", bg=CARD, fg=TEXT, font=("Consolas", 30, "bold"))
        self.lbl_contador.pack(side="right", padx=(12, 0))

        acciones = tk.Frame(self.root, bg=BG)
        acciones.pack(fill="x", padx=18, pady=(0, 10))

        for texto, estilo, accion in ((tr("btn_fire"), "Danger", "disparar"),
                                      (tr("btn_return"), "Primary", "volver"),
                                      (tr("btn_preload"), "Blue", "precargar")):
            ttk.Button(acciones, text=texto, style=f"{estilo}.TP.TButton", width=18,
                       command=lambda accion=accion: self.motor.ordenar(accion)).pack(side="left", padx=(0, 8))
        ttk.Button(acciones, text=tr("btn_reload"), style="Quiet.TP.TButton", width=18,
                   command=lambda: self.motor.ordenar("recargar")).pack(side="right")

        self.lbl_dia = tk.Label(self.root, text="", bg=BG, fg=MUTED, anchor="w", font=("Segoe UI", 9, "bold"))
        self.lbl_dia.pack(fill="x", padx=20)

        log = tk.Frame(self.root, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        log.pack(side="bottom", fill="x", padx=18, pady=(0, 14))
        self.txt_log = tk.Text(log, height=7, bg=CARD, fg=MUTED, relief="flat", bd=0, padx=10, pady=8,
                               font=("Consolas", 9), state="disabled", wrap="none")
        self.txt_log.pack(fill="x")
        for nivel, color in COLORES_LOG.items():
            self.txt_log.tag_configure(nivel, foreground=color)

        tabla = tk.Frame(self.root, bg=FIELD, highlightbackground=BORDER, highlightthickness=1)
        tabla.pack(fill="both", expand=True, padx=18, pady=(4, 10))
        self.tree = ttk.Treeview(tabla, columns=("hora", "duracion", "vuelve", "estado"),
                                 show="tree headings", selectmode="browse", style="TP.Treeview")
        self.tree.heading("#0", text=tr("col_break"), anchor="w")
        self.tree.column("#0", width=400, anchor="w")
        for columna, titulo, ancho in (("hora", tr("col_time"), 100), ("duracion", tr("col_duration"), 100),
                                       ("vuelve", tr("col_return"), 200), ("estado", tr("col_state"), 140)):
            self.tree.heading(columna, text=titulo)
            self.tree.column(columna, width=ancho, anchor="center", stretch=False)
        barra = ttk.Scrollbar(tabla, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        for estado, (_clave, color) in ESTADOS.items():
            self.tree.tag_configure(estado, foreground=color)
        self.tree.tag_configure("aviso", foreground=MUTED)
        # Un clic solo marca la fila: elegir el corte pide doble clic o botón derecho.
        self.tree.bind("<Double-1>", self.elegir_corte)
        self.tree.bind("<Button-3>", self.menu_corte)
        self.menu = tk.Menu(self.root, tearoff=0, bg=FIELD, fg=TEXT, activebackground="#204c5f",
                            activeforeground="#ffffff", relief="flat", bd=0, font=("Segoe UI", 10))

    # --- acciones -------------------------------------------------------
    def aplicar_config(self, *_evento):
        retorno = {tr("return_list"): "", tr("return_auto"): RETORNO_AIRE}.get(
            self.var_retorno.get(), self.var_retorno.get())
        lista = next((n for n, nombre in self.nombres.items() if nombre == self.var_lista.get()), 1)
        nueva = {"retorno": retorno,
                 "transicion": "Fade" if self.var_transicion.get() == tr("fade") else "Cut",
                 "precarga": int(self.var_precarga.get().split()[0]), "auto": self.switch_auto.get(),
                 "lista": lista}
        if nueva == self.config:
            return
        self.config = nueva
        self.motor.ordenar("config", dict(nueva))
        try:
            guardar_json(CONFIG_FILE, nueva)
        except OSError as exc:
            messagebox.showerror(APP_TITLE, str(exc), parent=self.root)

    def _corte_en(self, evento):
        fila = self.tree.identify_row(evento.y)
        return (self.tree.parent(fila) or fila) if fila else ""

    def elegir_corte(self, evento):
        corte = self._corte_en(evento)
        if corte:
            self.motor.ordenar("elegir", corte)
        return "break"  # sin esto el doble clic además pliega el corte

    def menu_corte(self, evento):
        corte = self._corte_en(evento)
        estado = self._estados.get(corte)
        if not corte or estado == "air":
            return
        self.tree.selection_set(corte)
        self.menu.delete(0, "end")
        self.menu.add_command(
            label=tr("menu_repeat") if estado == "done" else tr("menu_next"),
            state="disabled" if self.config["auto"] else "normal",
            command=lambda: self.motor.ordenar("elegir", corte))
        self.menu.tk_popup(evento.x_root, evento.y_root)

    def cerrar(self):
        if self.motor.aire and not messagebox.askyesno(APP_TITLE, tr("close_on_air"), parent=self.root):
            return
        self.motor.detener()
        self.root.destroy()

    # --- refresco -------------------------------------------------------
    def refrescar(self):
        self.lbl_reloj.config(text=datetime.now().strftime("%H:%M:%S"))
        self._volcar_log()
        vista = self.motor.vista
        if vista:
            self.lbl_conexion.config(text=tr("connected") if vista["conectado"] else tr("disconnected"),
                                     fg="#25db72" if vista["conectado"] else DANGER)
            self.lbl_dia.config(text=trf("today", day=visible_day(vista["dia"]).upper())
                                + f"  ·  {self.nombres.get(self.motor.lista, '')}")
            if vista["inputs"] != self._inputs_vistos:
                self._inputs_vistos = vista["inputs"]
                menu = self.selector_retorno["menu"]
                menu.delete(0, "end")
                for opcion in [tr("return_list"), tr("return_auto")] + vista["inputs"]:
                    menu.add_command(label=opcion, command=lambda opcion=opcion: self.var_retorno.set(opcion))
            self._pintar_estado(vista)
            self._pintar_tabla(vista)
        self.root.after(200, self.refrescar)

    def _volcar_log(self):
        lineas = []
        while True:
            try:
                lineas.append(self.motor.registro.get_nowait())
            except queue.Empty:
                break
        if not lineas:
            return
        self.txt_log.config(state="normal")
        for hora, nivel, texto in lineas:
            self.txt_log.insert("end", f"[{hora}] {texto}\n", nivel)
        if int(self.txt_log.index("end-1c").split(".")[0]) > 500:
            self.txt_log.delete("1.0", "100.0")
        self.txt_log.see("end")
        self.txt_log.config(state="disabled")

    def _pintar_estado(self, vista):
        aire, proximo = vista["aire"], vista["proximo"]
        if aire:
            self.lbl_estado.config(text=trf("on_air", name=aire["nombre"]), fg="#ff5964")
            self.lbl_detalle.config(text=trf("returns_to", i=aire["indice"], n=aire["total"], name=aire["retorno"]))
            self.lbl_contador.config(text=formato_mmss(aire["restante"] + 0.999), fg="#ff5964")
        elif proximo:
            self.lbl_estado.config(fg=TEXT, text=trf("next_break", time=formato_hms(proximo["inicio"]),
                                                     n=proximo["n"], dur=formato_mmss(proximo["duracion"])))
            partes = [tr("mode_auto") if vista["auto"] else tr("mode_manual"),
                      tr("next_ready") if proximo["listo"] else tr("next_waiting")]
            if proximo["vivo"] and not self.config["retorno"]:
                partes.append(trf("next_return", name=proximo["vivo"]))
            self.lbl_detalle.config(text=" · ".join(partes))
            falta = proximo["falta"]
            self.lbl_contador.config(text=formato_hms(falta + 0.999) if falta is not None and falta > 0 else "",
                                     fg="#18c8f4" if proximo["listo"] else TEXT)
        else:
            self.lbl_estado.config(fg=MUTED, text=tr("no_breaks") if vista["filas"] else tr("no_schedule"))
            self.lbl_detalle.config(text="")
            self.lbl_contador.config(text="")

    def _pintar_tabla(self, vista):
        filas = vista["filas"]
        firma = [(fila["id"], fila["vivo"], tuple(fila["items"])) for fila in filas]
        if firma != self._firma_filas:
            self._firma_filas = firma
            self.tree.delete(*self.tree.get_children())
            for fila in filas:
                self.tree.insert("", "end", iid=fila["id"], open=True,
                                 text=f"{trf('break_of', time=formato_hms(fila['inicio']))}  ·  "
                                      f"{trf('spots', n=len(fila['items']))}",
                                 values=(formato_hms(fila["inicio"]), formato_mmss(fila["duracion"]),
                                         fila["vivo"], ""))
                for nombre, duracion in fila["items"]:
                    self.tree.insert(fila["id"], "end", text=nombre, tags=("aviso",),
                                     values=("", formato_mmss(duracion), "", ""))
            self._puntero_visto = None
        self._estados = {fila["id"]: fila["estado"] for fila in filas}
        for fila in filas:
            clave, _color = ESTADOS[fila["estado"]]
            if self.tree.set(fila["id"], "estado") != tr(clave):
                self.tree.set(fila["id"], "estado", tr(clave))
                self.tree.item(fila["id"], tags=(fila["estado"],))
        if vista["puntero"] != self._puntero_visto:
            self._puntero_visto = vista["puntero"]
            if vista["puntero"] and self.tree.exists(vista["puntero"]):
                self.tree.see(vista["puntero"])


def main():
    root = tk.Tk()
    BreakApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
