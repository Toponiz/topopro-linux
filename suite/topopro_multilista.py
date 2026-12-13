"""TopoPro Playout - listas 2, 3 y 4 (estilo AirClient).

La LISTA 1 es la grilla principal del Playout, la de siempre. Las listas 2-4
se muestran en la MISMA ventana, al lado de la grilla, y salen en paralelo:
cada una carga sus archivos como inputs de vMix y los manda a su propia
salida (Output 2/3/4, External 2, Fullscreen 2 o Programa).

- El contenido viene de TopoPro Schedule: cada elemento dice a qué lista
  pertenece. Se respeta la hora de inicio de cada elemento (si se arranca
  tarde, entra por la mitad, por reloj) y su duración en la grilla.
- Al terminar el día la lista sigue sola con el día siguiente.
- Las filas se arrastran dentro de una lista o de una lista a otra (con Ctrl
  se copian).
- Emergencia: un archivo soltado desde el Explorador se inserta justo donde
  se suelta, después de confirmarlo; se puede poner al aire en ese momento.

Los reproductores viven aparte de la vista: ocultar una lista no la corta.
"""

import datetime as dt
import json
import os
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import requests

from topopro_widgets import ToggleSwitch
import topopro_reemplazo as reemplazo
import topopro_asrun as asrun
import topopro_alertas as alertas
from topopro_red import ruta_local, ruta_para

LISTAS_EXTRA = (2, 3, 4)
LISTAS_TODAS = (1, 2, 3, 4)
EXTENSIONES_EMERGENCIA = {".mp4", ".mov", ".mkv", ".avi", ".mxf", ".mpg", ".mpeg", ".m4v",
                          ".ts", ".m2ts", ".wmv", ".webm", ".mp3", ".wav", ".m4a"}
PRECARGA_S = 10          # el próximo archivo se carga 10 s antes de salir
FIN_MARGEN_MS = 120      # un archivo sin duración de grilla termina a 120 ms del final
TOLERANCIA_ATRASO_S = 2  # más atraso que esto y el archivo entra adelantado (por reloj)
DIAS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")

# clave interna -> función de vMix que rutea un input a esa salida
SALIDAS = {
    "output2": "SetOutput2",
    "output3": "SetOutput3",
    "output4": "SetOutput4",
    "external2": "SetOutputExternal2",
    "fullscreen2": "SetOutputFullscreen2",
}
DESTINOS = ("output2", "output3", "output4", "external2", "fullscreen2", "programa", "ninguno")
DESTINO_DEFECTO = {2: "output2", 3: "output3", 4: "output4"}
# Con OBS, cada lista tiene su propio puente (API de vMix) en estos puertos.
PUERTO_OBS = {2: 8192, 3: 8193, 4: 8194}
OBS_DEFECTO = "127.0.0.1:4455"
# Motores de una lista: vMix, OBS (con su puente) o TopoPro Engine (API de vMix en el 8089,
# así no choca con un vMix en la misma PC).
MOTORES = ("vmix", "obs", "engine")
MOTORES_TEXTO = ("vMix", "OBS", "Engine")
ENGINE_PUERTO = 8089
TICKER_INPUT = "TopoPro Noticias"   # el ticker de Titles; la lista N lo nombra "TopoPro Noticias LN"
ENGINE_URL_DEFECTO = f"http://127.0.0.1:{ENGINE_PUERTO}/api/"
VMIX_URL_DEFECTO = "http://127.0.0.1:8088/api/"


def url_engine(url):
    """Dirección del Engine: la misma PC/IP que tenía la lista, en el puerto 8089."""
    from urllib.parse import urlparse
    texto = str(url or "").strip()
    try:
        host = urlparse(texto if "://" in texto else "http://" + texto).hostname if texto else ""
    except ValueError:
        host = ""
    return f"http://{host or '127.0.0.1'}:{ENGINE_PUERTO}/api/"


COLORES = {1: "#3498db", 2: "#e67e22", 3: "#2ecc71", 4: "#e84393"}

TEXTOS = {
    "es": {
        "list": "LISTA {n}",
        "list1_title": "LISTA 1 · GRILLA PRINCIPAL",
        "lists": "LISTAS:",
        "dest": "Salida:",
        "url": "vMix:",
        "play": "▶ PLAY",
        "next": "⏭",
        "stop": "⏹",
        "add": "➕ Archivo",
        "remove": "✖ Quitar",
        "loop": "Repetir",
        "idle": "DETENIDA",
        "loading": "CARGANDO: {name}",
        "waiting": "ESPERA {time} · {name}",
        "on_air": "AL AIRE: {name}",
        "error": "ERROR: {msg}",
        "empty": "(sin programación de Schedule: soltá archivos acá)",
        "total": "{n} ítems · {total}",
        "drop_before": "Soltar ANTES de #{n}",
        "drop_end": "Soltar AL FINAL",
        "dest_output2": "Output 2", "dest_output3": "Output 3", "dest_output4": "Output 4",
        "dest_external2": "External 2", "dest_fullscreen2": "Fullscreen 2",
        "dest_programa": "PROGRAMA", "dest_ninguno": "Sin rutear (solo input)",
        "warn_program": "Esta lista sale por PROGRAMA: va a pisar lo que esté emitiendo la LISTA 1.",
        "confirm_title": "⚠ Inserción de emergencia",
        "confirm_header": "⚠ INSERCIÓN DE EMERGENCIA",
        "confirm_files": "Archivo(s):",
        "confirm_more": "… y {n} más",
        "confirm_where": "Dónde:",
        "confirm_before": "{list} · ANTES de #{n} «{name}»",
        "confirm_end": "{list} · AL FINAL",
        "insert_here": "INSERTAR AHÍ",
        "insert_air": "INSERTAR Y AL AIRE YA",
        "cancel": "CANCELAR",
        "no_valid": "Ninguno de los archivos soltados es un video o audio válido.",
        "jump_ask": "La lista está al aire. ¿Saltar ya a «{name}»?",
        "load_failed": "{list}: vMix no cargó «{name}»",
        "replace_on": "{list}: Director reemplaza «{name}» con {n} video(s) de su carpeta de relleno",
        "replace_none": "{list}: Director no tiene relleno para «{name}»",
        "log_air": "{list}: al aire «{name}» ({dest})",
        "log_emergency": "{list}: EMERGENCIA, insertado «{name}» en la posición {n}",
        "log_stop": "{list}: detenida",
        "log_next_day": "{list}: sigue con la programación del {day}",
        "all_failed": "ningún archivo se pudo cargar",
        "list_note": "Las listas 2-4 sólo se mueven entre ellas; la lista 1 es la grilla.",
        "grid_name": "LISTA 1 · {day}",
        "grid_moved_next": "Lo que ya salió o está al aire no se puede mover: se insertará como PRÓXIMO.",
        "grid_air_note": "«Al aire ya» corta lo que está saliendo y, al terminar, vuelve a él donde quedó.",
        "grid_memory_note": "Con el motor andando la inserción es solo por hoy (no queda en la base).",
        "grid_misaligned": "La grilla visible no coincide con la del motor (hay cambios manuales en memoria). "
                           "Usá TANDA/RELLENO manual o reintentá en unos segundos.",
        "log_grid_emergency": "EMERGENCIA en LISTA 1: «{name}» insertado en la posición {n}",
        "log_grid_air": "EMERGENCIA en LISTA 1: «{name}» AL AIRE YA",
        "copy_ask_off": "Esta lista deja de ser copia y vuelve a su propia programación de Schedule. ¿Seguir?",
        "log_copy_on": "{list}: ahora es copia (backup) de {src}",
        "log_copy_off": "{list}: vuelve a su propia programación",
        "next_at": "próximo {time} {name}",
        "no_schedule": "SCHEDULE: sin programación", "day": "📅 DÍA",
        "day_running": "La lista está al aire: detenela para ver otro día.",
        "copy_of": "Copia de:", "copy_none": "— (propia)",
        "copy_ask_on": "Esta lista pasa a copiar la {src}. Lo que está al aire sigue; después sigue con la programación de la {src}. ¿Seguir?",
        "copy_loop": "No se puede: esa lista ya copia a esta (quedarían copiándose entre sí).",
        "extend": "Extender vivo", "clear": "🗑 Vaciar",
        "clear_ask": "¿Sacar todo lo de {list}? Lo que está al aire sigue.",
        "extend_not_live": "{list}: Extender vivo sólo se prende con un VIVO al aire",
        "log_extend_on": "{list}: Extender vivo PRENDIDO (el vivo sigue al aire)",
        "log_extend_off": "{list}: Extender vivo apagado, vuelve al reloj",
        "log_fill_on": "{list}: RELLENO al aire ({n} temas), lo programado queda congelado",
        "log_fill_off": "{list}: relleno afuera, vuelve a lo programado",
        "fill_on_air": "🎵 RELLENO: {name}", "fill_loading": "🎵 RELLENO: cargando…",
        "engine": "Motor:", "obs_addr": "OBS:", "obs_pass": "Clave:",
        "engine_change_ask": "La lista está al aire. Cambiar de motor la detiene. ¿Seguir?",
        "warn_same_obs": "Es el mismo OBS que la LISTA 1: va a pisar lo que esté al aire. Cada lista necesita su propio OBS (otra PC, u otro OBS en esta PC con otro puerto de obs-websocket).",
        "obs_no_bridge": "{list}: no se encontró TopoPro_OBS_Bridge.exe",
        "log_obs_bridge": "{list}: OBS {obs} (puente en el puerto {port})",
        "layout_v": "⬍ Apiladas", "layout_h": "⬌ Lado a lado",
        "layout_tip": "Cambiar cómo se acomodan las ventanas de las listas",
        "hide": "Ocultar esta lista (sigue emitiendo)",
        "col_hora": "Hora Inicio", "col_estado": "Estado", "col_emision": "Emisión", "col_id": "ID",
        "col_tipo": "Tipo", "col_nombre": "Nombre", "col_dur": "Duración", "col_seek": "Seek", "col_ruta": "Path",
        "st_air": "AL AIRE", "st_loading": "CARGANDO", "st_wait": "ESPERANDO", "st_error": "ERROR",
        "st_pending": "PENDIENTE", "st_aired": "EMITIDO", "st_live": "VIVO", "st_missing": "FALTA",
        "type_PELICULA": "PELÍCULA", "type_TANDA": "TANDA", "type_VIVO": "VIVO",
    },
    "en": {
        "list": "LIST {n}",
        "list1_title": "LIST 1 · MAIN GRID",
        "lists": "LISTS:",
        "dest": "Output:",
        "url": "vMix:",
        "play": "▶ PLAY",
        "next": "⏭",
        "stop": "⏹",
        "add": "➕ File",
        "remove": "✖ Remove",
        "loop": "Loop",
        "idle": "STOPPED",
        "loading": "LOADING: {name}",
        "waiting": "WAIT {time} · {name}",
        "on_air": "ON AIR: {name}",
        "error": "ERROR: {msg}",
        "empty": "(no Schedule programming: drop files here)",
        "total": "{n} items · {total}",
        "drop_before": "Drop BEFORE #{n}",
        "drop_end": "Drop AT THE END",
        "dest_output2": "Output 2", "dest_output3": "Output 3", "dest_output4": "Output 4",
        "dest_external2": "External 2", "dest_fullscreen2": "Fullscreen 2",
        "dest_programa": "PROGRAM", "dest_ninguno": "Not routed (input only)",
        "warn_program": "This list goes out on PROGRAM: it will override what LIST 1 is airing.",
        "confirm_title": "⚠ Emergency insert",
        "confirm_header": "⚠ EMERGENCY INSERT",
        "confirm_files": "File(s):",
        "confirm_more": "… and {n} more",
        "confirm_where": "Where:",
        "confirm_before": "{list} · BEFORE #{n} «{name}»",
        "confirm_end": "{list} · AT THE END",
        "insert_here": "INSERT THERE",
        "insert_air": "INSERT AND AIR NOW",
        "cancel": "CANCEL",
        "no_valid": "None of the dropped files is a valid video or audio file.",
        "jump_ask": "The list is on air. Jump to «{name}» now?",
        "load_failed": "{list}: vMix did not load «{name}»",
        "replace_on": "{list}: Director replaces «{name}» with {n} video(s) from its filler folder",
        "replace_none": "{list}: Director has no filler for «{name}»",
        "log_air": "{list}: on air «{name}» ({dest})",
        "log_emergency": "{list}: EMERGENCY, inserted «{name}» at position {n}",
        "log_stop": "{list}: stopped",
        "log_next_day": "{list}: continues with {day}'s programming",
        "all_failed": "no file could be loaded",
        "list_note": "Lists 2-4 only move between themselves; list 1 is the grid.",
        "grid_name": "LIST 1 · {day}",
        "grid_moved_next": "What already aired or is on air cannot be moved: it will be inserted as NEXT.",
        "grid_air_note": "«Air now» cuts what is on air and, when done, returns to it where it left off.",
        "grid_memory_note": "With the engine running the insert is for today only (not saved to the database).",
        "grid_misaligned": "The visible grid does not match the engine's (there are manual changes in memory). "
                           "Use manual BREAK/FILL or retry in a few seconds.",
        "log_grid_emergency": "LIST 1 EMERGENCY: «{name}» inserted at position {n}",
        "log_grid_air": "LIST 1 EMERGENCY: «{name}» ON AIR NOW",
        "copy_ask_off": "This list stops being a copy and goes back to its own Schedule. Continue?",
        "log_copy_on": "{list}: now a copy (backup) of {src}",
        "log_copy_off": "{list}: back to its own schedule",
        "next_at": "next {time} {name}",
        "no_schedule": "SCHEDULE: no programming", "day": "📅 DAY",
        "day_running": "The list is on air: stop it to see another day.",
        "copy_of": "Copy of:", "copy_none": "— (own)",
        "copy_ask_on": "This list will copy {src}. What is on air keeps playing; then it follows {src}. Continue?",
        "copy_loop": "Not possible: that list already copies this one.",
        "extend": "Extend live", "clear": "🗑 Clear",
        "clear_ask": "Remove everything from {list}? What is on air keeps playing.",
        "extend_not_live": "{list}: Extend live only works with a LIVE item on air",
        "log_extend_on": "{list}: Extend live ON (the live item stays on air)",
        "log_extend_off": "{list}: Extend live off, back to the clock",
        "log_fill_on": "{list}: FILL MUSIC on air ({n} tracks), schedule frozen",
        "log_fill_off": "{list}: fill music off, back to the schedule",
        "fill_on_air": "🎵 FILL: {name}", "fill_loading": "🎵 FILL: loading…",
        "engine": "Engine:", "obs_addr": "OBS:", "obs_pass": "Password:",
        "engine_change_ask": "The list is on air. Changing the engine stops it. Continue?",
        "warn_same_obs": "It is the same OBS as LIST 1: it will override what is on air. Each list needs its own OBS (another PC, or another OBS on this PC with another obs-websocket port).",
        "obs_no_bridge": "{list}: TopoPro_OBS_Bridge.exe was not found",
        "log_obs_bridge": "{list}: OBS {obs} (bridge on port {port})",
        "layout_v": "⬍ Stacked", "layout_h": "⬌ Side by side",
        "layout_tip": "Change how the list windows are arranged",
        "hide": "Hide this list (keeps playing)",
        "col_hora": "Start Time", "col_estado": "Status", "col_emision": "Airing", "col_id": "ID",
        "col_tipo": "Type", "col_nombre": "Name", "col_dur": "Duration", "col_seek": "Seek", "col_ruta": "Path",
        "st_air": "ON AIR", "st_loading": "LOADING", "st_wait": "WAITING", "st_error": "ERROR",
        "st_pending": "PENDING", "st_aired": "AIRED", "st_live": "LIVE", "st_missing": "MISSING",
        "type_PELICULA": "MOVIE", "type_TANDA": "BREAK", "type_VIVO": "LIVE",
    },
    "pt": {
        "list": "LISTA {n}",
        "list1_title": "LISTA 1 · GRADE PRINCIPAL",
        "lists": "LISTAS:",
        "dest": "Saída:",
        "url": "vMix:",
        "play": "▶ PLAY",
        "next": "⏭",
        "stop": "⏹",
        "add": "➕ Arquivo",
        "remove": "✖ Remover",
        "loop": "Repetir",
        "idle": "PARADA",
        "loading": "CARREGANDO: {name}",
        "waiting": "ESPERA {time} · {name}",
        "on_air": "NO AR: {name}",
        "error": "ERRO: {msg}",
        "empty": "(sem programação do Schedule: solte arquivos aqui)",
        "total": "{n} itens · {total}",
        "drop_before": "Soltar ANTES de #{n}",
        "drop_end": "Soltar NO FINAL",
        "dest_output2": "Output 2", "dest_output3": "Output 3", "dest_output4": "Output 4",
        "dest_external2": "External 2", "dest_fullscreen2": "Fullscreen 2",
        "dest_programa": "PROGRAMA", "dest_ninguno": "Sem rotear (só input)",
        "warn_program": "Esta lista sai pelo PROGRAMA: vai pisar o que a LISTA 1 estiver exibindo.",
        "confirm_title": "⚠ Inserção de emergência",
        "confirm_header": "⚠ INSERÇÃO DE EMERGÊNCIA",
        "confirm_files": "Arquivo(s):",
        "confirm_more": "… e mais {n}",
        "confirm_where": "Onde:",
        "confirm_before": "{list} · ANTES de #{n} «{name}»",
        "confirm_end": "{list} · NO FINAL",
        "insert_here": "INSERIR AÍ",
        "insert_air": "INSERIR E NO AR JÁ",
        "cancel": "CANCELAR",
        "no_valid": "Nenhum dos arquivos soltos é um vídeo ou áudio válido.",
        "jump_ask": "A lista está no ar. Pular já para «{name}»?",
        "load_failed": "{list}: o vMix não carregou «{name}»",
        "replace_on": "{list}: Director substitui «{name}» por {n} vídeo(s) da pasta de preenchimento",
        "replace_none": "{list}: Director não tem preenchimento para «{name}»",
        "log_air": "{list}: no ar «{name}» ({dest})",
        "log_emergency": "{list}: EMERGÊNCIA, inserido «{name}» na posição {n}",
        "log_stop": "{list}: parada",
        "log_next_day": "{list}: segue com a programação de {day}",
        "all_failed": "nenhum arquivo pôde ser carregado",
        "list_note": "As listas 2-4 só se movem entre si; a lista 1 é a grade.",
        "grid_name": "LISTA 1 · {day}",
        "grid_moved_next": "O que já saiu ou está no ar não pode ser movido: será inserido como PRÓXIMO.",
        "grid_air_note": "«No ar já» corta o que está saindo e, ao terminar, volta a ele de onde parou.",
        "grid_memory_note": "Com o motor rodando a inserção é só por hoje (não fica no banco).",
        "grid_misaligned": "A grade visível não coincide com a do motor (há mudanças manuais em memória). "
                           "Use INTERVALO/PREENCHIMENTO manual ou tente de novo em alguns segundos.",
        "log_grid_emergency": "EMERGÊNCIA na LISTA 1: «{name}» inserido na posição {n}",
        "log_grid_air": "EMERGÊNCIA na LISTA 1: «{name}» NO AR JÁ",
        "copy_ask_off": "Esta lista deixa de ser cópia e volta à sua própria programação. Continuar?",
        "log_copy_on": "{list}: agora é cópia (backup) de {src}",
        "log_copy_off": "{list}: volta à sua própria programação",
        "next_at": "próximo {time} {name}",
        "no_schedule": "SCHEDULE: sem programação", "day": "📅 DIA",
        "day_running": "A lista está no ar: pare-a para ver outro dia.",
        "copy_of": "Cópia de:", "copy_none": "— (própria)",
        "copy_ask_on": "Esta lista passa a copiar a {src}. O que está no ar continua; depois segue a {src}. Continuar?",
        "copy_loop": "Não é possível: essa lista já copia esta.",
        "extend": "Estender ao vivo", "clear": "🗑 Esvaziar",
        "clear_ask": "Tirar tudo de {list}? O que está no ar continua.",
        "extend_not_live": "{list}: Estender ao vivo só funciona com um AO VIVO no ar",
        "log_extend_on": "{list}: Estender ao vivo LIGADO (o ao vivo continua no ar)",
        "log_extend_off": "{list}: Estender ao vivo desligado, volta ao relógio",
        "log_fill_on": "{list}: PREENCHIMENTO no ar ({n} faixas), a programação fica congelada",
        "log_fill_off": "{list}: preenchimento fora, volta à programação",
        "fill_on_air": "🎵 PREENCHIMENTO: {name}", "fill_loading": "🎵 PREENCHIMENTO: carregando…",
        "engine": "Motor:", "obs_addr": "OBS:", "obs_pass": "Senha:",
        "engine_change_ask": "A lista está no ar. Mudar o motor a interrompe. Continuar?",
        "warn_same_obs": "É o mesmo OBS da LISTA 1: vai sobrescrever o que estiver no ar. Cada lista precisa do seu próprio OBS (outro PC, ou outro OBS neste PC com outra porta do obs-websocket).",
        "obs_no_bridge": "{list}: TopoPro_OBS_Bridge.exe não foi encontrado",
        "log_obs_bridge": "{list}: OBS {obs} (ponte na porta {port})",
        "layout_v": "⬍ Empilhadas", "layout_h": "⬌ Lado a lado",
        "layout_tip": "Mudar como as janelas das listas se organizam",
        "hide": "Ocultar esta lista (continua no ar)",
        "col_hora": "Hora Início", "col_estado": "Estado", "col_emision": "Emissão", "col_id": "ID",
        "col_tipo": "Tipo", "col_nombre": "Nome", "col_dur": "Duração", "col_seek": "Seek", "col_ruta": "Path",
        "st_air": "NO AR", "st_loading": "CARREGANDO", "st_wait": "ESPERANDO", "st_error": "ERRO",
        "st_pending": "PENDENTE", "st_aired": "EMITIDO", "st_live": "AO VIVO", "st_missing": "FALTA",
        "type_PELICULA": "FILME", "type_TANDA": "INTERVALO", "type_VIVO": "AO VIVO",
    },
}

_IDIOMA = "es"


DIAS_IDIOMA = {
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    "pt": ("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"),
}


def dias_visibles():
    return list(DIAS_IDIOMA.get(_IDIOMA, DIAS))


def fijar_idioma(idioma):
    global _IDIOMA
    _IDIOMA = idioma if idioma in TEXTOS else "es"


def t(clave, **kwargs):
    texto = TEXTOS.get(_IDIOMA, TEXTOS["es"]).get(clave) or TEXTOS["es"].get(clave, clave)
    return texto.format(**kwargs) if kwargs else texto


def _host_puerto(url):
    from urllib.parse import urlparse
    texto = (url or "").strip()
    if "://" not in texto:
        texto = "http://" + texto
    try:
        p = urlparse(texto)
        return (p.hostname or "").lower(), p.port or 80
    except ValueError:
        return "", 0


def _ips_locales():
    import socket
    ips = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}
    try:
        nombre = socket.gethostname()
        ips.add(nombre.lower())
        ips.update(socket.gethostbyname_ex(nombre)[2])
    except OSError:
        pass
    return ips


def misma_maquina(url_a, url_b):
    """True si las dos URL apuntan al mismo servidor (127.0.0.1 y la IP propia son el mismo)."""
    (ha, pa), (hb, pb) = _host_puerto(url_a), _host_puerto(url_b)
    if pa != pb:
        return False
    if ha == hb:
        return True
    locales = _ips_locales()
    return ha in locales and hb in locales


def fmt_hms(segundos):
    segundos = max(0, int(segundos or 0))
    h, resto = divmod(segundos, 3600)
    m, s = divmod(resto, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def hora_a_segundos(texto):
    """'HH:MM:SS' -> segundos desde medianoche; None si no hay hora."""
    texto = str(texto or "").strip()
    if not texto or texto.startswith("--"):
        return None
    try:
        partes = [int(float(p)) for p in texto.split(":")]
    except ValueError:
        return None
    while len(partes) < 3:
        partes.append(0)
    return partes[0] * 3600 + partes[1] * 60 + partes[2]


def dia_de(fecha):
    return DIAS[fecha.weekday()]


def rutas_validas(rutas):
    return [str(r) for r in rutas
            if Path(r).suffix.lower() in EXTENSIONES_EMERGENCIA and os.path.isfile(r)]


def item_de_archivo(ruta, duracion=None):
    return {"path": str(ruta), "nombre": os.path.basename(str(ruta)), "duracion": duracion,
            "tipo": "PELICULA", "seek": 0, "hora_inicio": "", "vmix_input": ""}


# --------------------------------------------------------------------------
# Diálogo de confirmación (lo usan las listas y la grilla principal)
# --------------------------------------------------------------------------

def confirmar_insercion(parent, rutas, donde, permitir_aire=True, nota=""):
    """Pide confirmación para insertar `rutas` en `donde`. Devuelve
    "insertar", "aire" (insertar y poner al aire ya) o None si se cancela."""
    fondo, tarjeta = "#171c27", "#11141a"
    resultado = {"valor": None}
    win = tk.Toplevel(parent)
    win.title(t("confirm_title"))
    win.configure(bg=fondo)
    win.resizable(False, False)
    try:
        win.transient(parent.winfo_toplevel())
        win.attributes("-topmost", True)
    except tk.TclError:
        pass

    tk.Label(win, text=t("confirm_header"), bg="#c0392b", fg="white",
             font=("Segoe UI", 14, "bold"), pady=10).pack(fill="x")
    cuerpo = tk.Frame(win, bg=tarjeta, padx=18, pady=14)
    cuerpo.pack(fill="both", expand=True, padx=12, pady=12)
    tk.Label(cuerpo, text=t("confirm_files"), bg=tarjeta, fg="#8e99ad",
             font=("Segoe UI", 9, "bold")).pack(anchor="w")
    for ruta in rutas[:6]:
        tk.Label(cuerpo, text="  🎬 " + os.path.basename(ruta), bg=tarjeta, fg="white",
                 font=("Segoe UI", 11, "bold"), anchor="w", justify="left",
                 wraplength=520).pack(anchor="w")
    if len(rutas) > 6:
        tk.Label(cuerpo, text="  " + t("confirm_more", n=len(rutas) - 6), bg=tarjeta,
                 fg="#8e99ad").pack(anchor="w")
    tk.Label(cuerpo, text=t("confirm_where"), bg=tarjeta, fg="#8e99ad",
             font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(10, 0))
    tk.Label(cuerpo, text="  " + donde, bg=tarjeta, fg="#f1c40f", font=("Segoe UI", 11, "bold"),
             anchor="w", justify="left", wraplength=520).pack(anchor="w")
    if nota:
        tk.Label(cuerpo, text=nota, bg=tarjeta, fg="#e67e22", font=("Segoe UI", 9),
                 anchor="w", justify="left", wraplength=520).pack(anchor="w", pady=(8, 0))

    botones = tk.Frame(win, bg=fondo)
    botones.pack(fill="x", padx=12, pady=(0, 12))

    def elegir(valor):
        resultado["valor"] = valor
        win.destroy()

    def boton(texto, valor, bg):
        return tk.Button(botones, text=texto, command=lambda: elegir(valor), bg=bg, fg="white",
                         bd=0, padx=16, pady=10, cursor="hand2", font=("Segoe UI", 10, "bold"),
                         activebackground="#3d4a61", activeforeground="white")

    boton(t("cancel"), None, "#5d6d7e").pack(side="right")
    if permitir_aire:
        boton(t("insert_air"), "aire", "#c0392b").pack(side="right", padx=(0, 8))
    principal = boton(t("insert_here"), "insertar", "#27ae60")
    principal.pack(side="right", padx=(0, 8))

    win.bind("<Escape>", lambda _e: elegir(None))
    win.bind("<Return>", lambda _e: elegir("insertar"))
    win.protocol("WM_DELETE_WINDOW", lambda: elegir(None))
    win.update_idletasks()
    x = parent.winfo_rootx() + max(0, (parent.winfo_width() - win.winfo_width()) // 2)
    y = parent.winfo_rooty() + max(0, (parent.winfo_height() - win.winfo_height()) // 3)
    win.geometry(f"+{x}+{y}")
    principal.focus_set()
    try:
        win.grab_set()
    except tk.TclError:
        pass
    win.wait_window()
    return resultado["valor"]


# --------------------------------------------------------------------------
# vMix
# --------------------------------------------------------------------------

_reclamadas = set()
_reclamadas_lock = threading.Lock()
_cargando = {}   # nombre de archivo -> cuántas cargas en curso (de cualquier lista)
_canales = []    # listas 2-4 de este Playout (las pone Multilista)
_lista1 = None   # () -> (keys que usa la lista 1, rutas de sus ítems); lo registra el Playout


def registrar_lista1(funcion):
    global _lista1
    _lista1 = funcion


def _leer_mezclador(url):
    """(inputs {key: (tipo, nombres)}, keys en programa/preview) o None si no contesta."""
    try:
        raiz = ET.fromstring(requests.get(url, timeout=2).content)
    except Exception:
        return None
    por_numero, inputs = {}, {}
    for nodo in raiz.findall(".//input"):
        key = (nodo.get("key") or "").strip()
        if not key:
            continue
        nombres = set()
        for atributo in ("title", "shortTitle"):
            valor = (nodo.get(atributo) or "").strip().lower()
            nombres.update((valor, os.path.splitext(valor)[0]))
        inputs[key] = ((nodo.get("type") or "").strip().lower(), nombres)
        por_numero[(nodo.get("number") or "").strip()] = key
    en_uso = {por_numero.get((raiz.findtext(campo) or "").strip()) for campo in ("active", "preview")}
    return inputs, en_uso - {None}


def barrer_sin_duenio(url):
    """STOP: borra los videos que quedaron sueltos en el mezclador (de sesiones anteriores
    o de pedidos repetidos) y que ya no son de nadie. Sólo toca inputs de tipo Video cuyo
    archivo está en alguna lista de este Playout: nunca títulos, colores, cámaras ni lo que
    haya cargado otra persona. Lo que esté al aire, en preview o recién cargado, no."""
    primera = _leer_mezclador(url)
    if primera is None:
        return 0
    time.sleep(4)   # lo que aparezca recién puede ser una carga en curso: se mira dos veces
    segunda = _leer_mezclador(url)
    if segunda is None:
        return 0
    inputs, en_uso = segunda
    duenios, rutas = set(en_uso), []
    if _lista1 is not None:
        try:
            keys, rutas1 = _lista1()
            duenios |= {k for k in keys if k}
            rutas += list(rutas1)
        except Exception:
            return 0   # sin saber qué usa la lista 1 no se borra nada
    for canal in list(_canales):
        duenios |= set(canal.vmix._anotados())
        duenios |= {canal.key_aire, getattr(canal, "relleno_key", None)}
        rutas += [item.get("path") for item in list(canal.items)]
    validos = set()
    for ruta in rutas:
        if ruta and "://" not in str(ruta):
            nombre = os.path.basename(str(ruta)).lower()
            validos.update((nombre, os.path.splitext(nombre)[0]))
    with _reclamadas_lock:
        duenios |= _reclamadas
        cargando = set(_cargando)
    # En el Engine de TopoPro sólo carga el Playout: todo video sin dueño sobra. En vMix
    # puede haber videos del operador, así que ahí sólo los que están en alguna lista.
    es_engine = f":{ENGINE_PUERTO}/" in url + "/"
    # El ticker de una lista oculta (lista 4 sin usar) tampoco hace falta.
    titulos_sobrantes = {f"{TICKER_INPUT} l{c.numero}".lower() for c in list(_canales)
                         if not c.visible and not c.corriendo}
    borrados = 0
    for key, (tipo, nombres) in inputs.items():
        if key in duenios or key not in primera[0]:
            continue
        if tipo != "video":
            if not (nombres & titulos_sobrantes):
                continue
        elif (not es_engine and not (nombres & validos)) or any(n in cargando for n in nombres):
            continue
        try:
            requests.get(url, params={"Function": "RemoveInput", "Input": key}, timeout=5)
            borrados += 1
        except Exception:
            pass
    return borrados
_negro_lock = threading.Lock()
NEGRO_INPUT = "negro"   # el mismo input de NEGRO que usa la lista 1 (en minúsculas)


class ClienteVmix:
    def __init__(self, url_getter, registro=None):
        self._url = url_getter
        # Archivo con las keys de los inputs que creó esta lista (None = no se anotan).
        self._registro = Path(registro) if registro else None
        self._registro_lock = threading.Lock()

    # --- inputs propios anotados (para borrar los que quedaron de otra sesión) ---

    def _anotados(self):
        if not self._registro:
            return []
        try:
            datos = json.loads(self._registro.read_text(encoding="utf-8"))
            return [str(k) for k in datos if k] if isinstance(datos, list) else []
        except Exception:
            return []

    def _guardar_anotados(self, keys):
        try:
            self._registro.parent.mkdir(parents=True, exist_ok=True)
            temporal = self._registro.with_suffix(".tmp")
            temporal.write_text(json.dumps(sorted(set(keys))), encoding="utf-8")
            os.replace(temporal, self._registro)
        except OSError:
            pass

    def _anotar(self, key, agregar=True):
        if not self._registro or not key:
            return
        with self._registro_lock:
            keys = set(self._anotados())
            if agregar:
                keys.add(key)
            else:
                keys.discard(key)
            self._guardar_anotados(keys)

    def limpiar_huerfanos(self, conservar=()):
        """Borra los inputs anotados por esta lista que ya no usa (quedaron de una sesión
        anterior). Nunca toca lo que no creó ella ni lo que está en `conservar`."""
        if not self._registro:
            return 0
        existentes = self.inputs()
        if existentes is None:
            return 0   # el mezclador no contesta: se deja todo como está
        conservar = {k for k in conservar if k}
        with _reclamadas_lock:
            en_uso = set(_reclamadas)
        borrados = 0
        with self._registro_lock:
            keys = self._anotados()
            quedan = []
            for key in keys:
                if key not in existentes:
                    continue   # ya no está (o es de otro mezclador): se olvida
                if key in conservar or key in en_uso:
                    quedan.append(key)
                    continue
                self.funcion("RemoveInput", Input=key)
                borrados += 1
            self._guardar_anotados(quedan)
        return borrados

    @property
    def url(self):
        return self._url()

    def _xml(self, timeout=2):
        try:
            r = requests.get(self.url, timeout=timeout)
            if r.status_code != 200:
                return None
            return ET.fromstring(r.content)
        except Exception:
            return None

    def inputs(self):
        raiz = self._xml()
        if raiz is None:
            return None
        resultado = {}
        for nodo in raiz.findall(".//input"):
            nombres = set()
            for atributo in ("title", "shortTitle"):
                valor = (nodo.get(atributo) or "").strip().lower()
                nombres.update((valor, os.path.splitext(valor)[0]))
            resultado[(nodo.get("key") or "").strip()] = nombres
        return resultado

    def estado(self, key):
        raiz = self._xml(timeout=1)
        if raiz is None:
            return None
        for nodo in raiz.findall(".//input"):
            if (nodo.get("key") or "").strip() == key:
                return {"estado": (nodo.get("state") or "").strip(),
                        "posicion": int(float(nodo.get("position") or 0)),
                        "duracion": int(float(nodo.get("duration") or 0))}
        return {"estado": "Missing", "posicion": 0, "duracion": 0}

    def funcion(self, nombre, **params):
        datos = {"Function": nombre}
        datos.update(params)
        # Un corte breve de la API no debe dejar una lista sin salir al aire: se reintenta.
        # AddInput no (duplicaría el input); cargar() se ocupa de él.
        intentos = 1 if nombre == "AddInput" else 3
        for intento in range(intentos):
            try:
                return requests.get(self.url, params=datos, timeout=5)
            except Exception:
                if intento + 1 < intentos:
                    time.sleep(0.2)
        return None

    def negro(self):
        """Key del input "Negro" de este mezclador (lo crea si no está, como la
        lista 1), o None si no contesta. vMix, Engine y el puente de OBS lo aceptan."""
        antes = self.inputs()
        if antes is None:
            return None
        with _negro_lock:
            antes = self.inputs() or antes
            key = next((k for k, nombres in antes.items() if NEGRO_INPUT in nombres), None)
            if key:
                return key
            self.funcion("AddInput", Value="Colour|#000000")
            limite = time.time() + 5
            while time.time() < limite:
                time.sleep(0.3)
                ahora = self.inputs() or {}
                nuevos = [k for k, nombres in ahora.items() if k and k not in antes
                          and any(p in n for n in nombres for p in ("colour", "color", "#000000", "black"))]
                if nuevos:
                    self.funcion("SetInputName", Input=nuevos[0], Value="Negro")
                    return nuevos[0]
        return None

    def cargar(self, ruta, cancelado=lambda: False):
        """Agrega `ruta` como input de video en pausa y devuelve su key."""
        if "://" not in str(ruta) and not os.path.exists(ruta_local(ruta)):
            return None   # el archivo no está: no se espera a que vMix falle (lo reemplaza Director)
        ruta = ruta_para(ruta, self.url)   # en esta PC: D:\...; en otra PC: \\IP\compartida\...
        antes = None
        for _intento in range(4):   # un corte breve de la API no debe saltear el archivo
            antes = self.inputs()
            if antes is not None or cancelado():
                break
            time.sleep(0.5)
        if antes is None or cancelado():
            return None
        # Si el pedido no tuvo respuesta puede haber llegado igual: primero se lo busca
        # y, si no aparece en un par de segundos, se manda una vez más.
        reintento = None if self.funcion("AddInput", Value=f"Video|{ruta}") is not None else time.time() + 2
        nombre = os.path.basename(ruta).lower()
        base = os.path.splitext(nombre)[0]
        with _reclamadas_lock:
            _cargando[nombre] = _cargando.get(nombre, 0) + 1
        try:
            return self._esperar_input(ruta, nombre, base, antes, reintento, cancelado)
        finally:
            with _reclamadas_lock:
                _cargando[nombre] -= 1
                if not _cargando[nombre]:
                    del _cargando[nombre]

    def _esperar_input(self, ruta, nombre, base, antes, reintento, cancelado):
        reenviado = False
        limite = time.time() + 20
        # Otra lista (o el Playout) puede estar agregando a la vez: sólo se toma
        # el input que lleva el nombre del archivo. Si vMix lo tituló distinto,
        # recién pasado un rato se acepta el único input nuevo sin dueño.
        sin_nombre_desde = time.time() + 6
        key = None
        # Si lo cancelan con el AddInput ya mandado, se lo busca un momento más para
        # borrarlo: si no, quedaría un input huérfano en vMix.
        cancelado_en = None
        while key is None and time.time() < limite:
            if cancelado_en is None and cancelado():
                cancelado_en = time.time()
            if cancelado_en is not None and time.time() - cancelado_en > 3:
                break
            if reintento is not None and time.time() > reintento and cancelado_en is None:
                reintento = None
                reenviado = True
                self.funcion("AddInput", Value=f"Video|{ruta}")
            time.sleep(0.25)
            ahora = self.inputs() or {}
            with _reclamadas_lock:
                nuevos = [k for k in ahora if k and k not in antes and k not in _reclamadas]
                propios = [k for k in nuevos if nombre in ahora[k] or base in ahora[k]]
                elegidos = propios or (nuevos if len(nuevos) == 1 and time.time() > sin_nombre_desde
                                       and cancelado_en is None else [])
                if elegidos:
                    key = elegidos[0]
                    _reclamadas.add(key)
        if key:
            self._anotar(key)
        if reenviado:
            # El mezclador tardó en contestar y el AddInput se mandó dos veces: el primero
            # puede aparecer tarde como un input repetido. Se lo busca un rato y se lo borra.
            threading.Thread(target=self._barrer_repetidos, args=(antes, nombre, base, key),
                             daemon=True, name="lista-repetidos").start()
        if key and cancelado_en is not None:
            self.quitar(key)
            return None
        if key:
            self.funcion("Pause", Input=key)
        return key

    def _barrer_repetidos(self, antes, nombre, base, key, segundos=20):
        limite = time.time() + segundos
        while time.time() < limite:
            time.sleep(1.0)
            ahora = self.inputs()
            if ahora is None:
                continue
            with _reclamadas_lock:
                if _cargando.get(nombre):
                    continue   # otra carga del mismo archivo en curso: ese input puede ser suyo
                sobran = [k for k in ahora if k and k != key and k not in antes and k not in _reclamadas
                          and (nombre in ahora[k] or base in ahora[k])]
            for k in sobran:
                self.funcion("RemoveInput", Input=k)

    def quitar(self, key):
        if not key:
            return
        respuesta = self.funcion("RemoveInput", Input=key)
        with _reclamadas_lock:
            _reclamadas.discard(key)
        # Sin respuesta (mezclador trabado) queda anotado: el próximo STOP o PLAY lo vuelve a borrar.
        if respuesta is not None:
            self._anotar(key, agregar=False)

    def quitar_luego(self, key, segundos):
        if key:
            threading.Thread(target=lambda: (time.sleep(segundos), self.quitar(key)),
                             daemon=True, name="lista-quitar").start()


# --------------------------------------------------------------------------
# Una lista con su reproductor
# --------------------------------------------------------------------------

class Canal:
    """Una lista (2, 3 o 4) y el hilo que la saca al aire.

    `proveedor(numero, fecha)` devuelve los ítems de Schedule de esa lista
    para esa fecha; sin proveedor la lista es manual (sin horarios)."""

    def __init__(self, numero, datos, url_defecto, log, proveedor=None):
        self.numero = numero
        datos = datos or {}
        self.nombre = datos.get("nombre") or t("list", n=numero)
        self.url = (datos.get("url") or "").strip()
        destino = datos.get("destino")
        self.destino = destino if destino in DESTINOS else DESTINO_DEFECTO.get(numero, "ninguno")
        self.repetir = bool(datos.get("repetir"))
        self.visible = datos.get("visible", True) is not False
        # Motor: vMix (salida 2/3/4 de un vMix) u OBS (un OBS propio de esta lista,
        # manejado por su propio TopoPro OBS Bridge en PUERTO_OBS[numero]).
        # Engine: TopoPro Engine (misma API que vMix, por defecto en el puerto 8089).
        self.motor = datos.get("motor") if datos.get("motor") in MOTORES else "vmix"
        self.conectado = None   # lo revisa el gestor cada pocos segundos (la luz de la barra)
        self.obs = (datos.get("obs") or OBS_DEFECTO).strip()
        self.obs_clave = datos.get("obs_clave") or ""
        # Copia (backup) de la lista 1: emite la misma programación, a la misma hora.
        copia_de = datos.get("copia_de", 1 if datos.get("copia") else 0)
        self.copia_de = copia_de if copia_de in LISTAS_TODAS and copia_de != numero else 0
        self.extender = False   # Extender vivo: el VIVO al aire no corta en su duración
        self.items = []
        self.fecha = None
        self.proveedor = proveedor
        self._url_defecto = url_defecto
        # Los inputs que crea esta lista se anotan en un archivo: si Playout se cierra con la
        # lista andando, al volver a darle PLAY se borran (como hace la lista 1).
        self.vmix = ClienteVmix(self.url_efectiva, asrun.DATA_DIR / f"inputs_lista{numero}.json")
        self._limpiar_pendiente = False
        self.log = log
        self.lock = threading.RLock()
        self.gen = 0
        self.corriendo = False
        self.estado = "idle"
        self.error = ""
        self.item_aire = None
        self.item_cargando = None
        self.item_esperando = None
        self.inicio_espera = None
        self.key_aire = None
        self.key_aire_propia = False
        self.pos_ms = 0
        self.dur_ms = 0
        self._forzado = None
        self._saltar = threading.Event()
        # Relleno manual: pisa la salida de esta lista; lo programado queda congelado.
        self.relleno_gen = 0
        self.relleno_activo = False
        self.relleno_tema = None
        self.relleno_key = None

    # --- datos ---

    def url_efectiva(self):
        if self.motor == "obs":
            return f"http://127.0.0.1:{PUERTO_OBS[self.numero]}/api/"
        return self.url or self._url_defecto()

    def comparte_con_lista1(self):
        """¿Esta lista manda al mismo vMix / OBS / engine que la lista 1?"""
        if self.motor == "obs":
            return False   # va a su propio puente; el choque de OBS se avisa aparte
        propia = (self.url or "").strip()
        return not propia or misma_maquina(propia, self._url_defecto())

    def config(self):
        return {"numero": self.numero, "nombre": self.nombre, "url": self.url,
                "destino": self.destino, "repetir": self.repetir, "visible": self.visible,
                "motor": self.motor, "obs": self.obs, "obs_clave": self.obs_clave, "copia_de": self.copia_de}

    @property
    def copia(self):
        return bool(self.copia_de)

    def extender_vivo(self, activar):
        """Como en la lista 1: sólo se prende con un VIVO al aire."""
        if activar:
            with self.lock:
                vivo = self.corriendo and self.item_aire is not None \
                    and str(self.item_aire.get("tipo") or "").upper() == "VIVO"
            if not vivo:
                self.log(t("extend_not_live", list=self.nombre), "ERROR")
                return False
            self.extender = True
            self.log(t("log_extend_on", list=self.nombre), "OK")
            return True
        if self.extender:
            self.extender = False
            self.log(t("log_extend_off", list=self.nombre), "OK")
        return True

    def vaciar(self):
        """Saca todo menos lo que está al aire."""
        with self.lock:
            quedan = [i for i in self.items if i is self.item_aire and self.corriendo]
        self.quitar_items([i for i in self.items if i not in quedan])

    def indice(self, item):
        with self.lock:
            return next((i for i, x in enumerate(self.items) if x is item), None)

    def cargar_dia(self, fecha=None):
        """Trae de Schedule la programación de `fecha` (hoy por defecto)."""
        fecha = fecha or dt.date.today()
        nuevos = self.proveedor(self.numero, fecha) if self.proveedor else []
        with self.lock:
            self.fecha = fecha
            self.reemplazar_items(nuevos)

    def reemplazar_items(self, nuevos):
        """Schedule volvió a publicar: se toma la lista nueva, pero lo que
        está al aire conserva su lugar (el hilo sigue desde ahí)."""
        with self.lock:
            for i, nuevo in enumerate(nuevos):
                for viejo in (self.item_aire, self.item_cargando, self.item_esperando):
                    if viejo is not None and self._mismo(viejo, nuevo):
                        viejo.update(nuevo)
                        nuevos[i] = viejo
                        break
            self.items = list(nuevos)

    @staticmethod
    def _mismo(a, b):
        return all(str(a.get(k) or "") == str(b.get(k) or "") for k in ("path", "hora_inicio", "nombre", "vmix_input"))

    def insertar(self, posicion, items):
        with self.lock:
            posicion = max(0, min(len(self.items), posicion))
            for item in items:
                item.setdefault("fecha", self.fecha)
            self.items[posicion:posicion] = items
        return posicion

    def quitar_items(self, items):
        ids = {id(i) for i in items}
        with self.lock:
            self.items = [i for i in self.items if id(i) not in ids]

    def reubicar(self, items, posicion):
        """Mueve `items` (ya en la lista) para que queden desde `posicion`
        (medida sobre la lista antes de moverlos)."""
        ids = {id(i) for i in items}
        with self.lock:
            posicion -= sum(1 for i, x in enumerate(self.items) if id(x) in ids and i < posicion)
            resto = [x for x in self.items if id(x) not in ids]
            posicion = max(0, min(posicion, len(resto)))
            self.items = resto[:posicion] + list(items) + resto[posicion:]
        return posicion

    def _set(self, **valores):
        with self.lock:
            for clave, valor in valores.items():
                setattr(self, clave, valor)

    # --- horarios ---

    def inicio_de(self, item):
        """Fecha y hora en que el ítem debe salir (None si no tiene hora)."""
        segundos = hora_a_segundos(item.get("hora_inicio"))
        fecha = item.get("fecha") or self.fecha
        if segundos is None or fecha is None:
            return None
        return dt.datetime.combine(fecha, dt.time(0)) + dt.timedelta(seconds=segundos)

    def _indice_por_reloj(self, ahora=None):
        """El ítem que debería estar al aire ahora (o el próximo en salir)."""
        ahora = ahora or dt.datetime.now()
        with self.lock:
            if not any(self.inicio_de(i) for i in self.items):
                return 0
            for i, item in enumerate(self.items):
                inicio = self.inicio_de(item)
                if inicio is None:
                    continue
                if inicio + dt.timedelta(seconds=int(item.get("duracion") or 0)) > ahora:
                    return i
            return len(self.items)

    # --- control ---

    def play(self, desde=None):
        """Arranca la lista: por reloj, o desde el ítem `desde`. Si ya está
        corriendo y se pasa `desde`, salta a ese ítem ya."""
        with self.lock:
            if self.corriendo:
                if desde is not None:
                    self._forzado = desde
                    self._saltar.set()
                return
            if self.proveedor and self.fecha != dt.date.today() and desde is None:
                self.cargar_dia()
            if not self.items and not self.proveedor:
                return
            self.gen += 1
            gen = self.gen
            self.corriendo = True
            self.error = ""
            self._forzado = None
            self._saltar.clear()
            self._limpiar_pendiente = True
        threading.Thread(target=self._correr, args=(gen, desde), daemon=True,
                         name=f"lista-{self.numero}").start()

    def siguiente(self):
        if self.corriendo:
            self._saltar.set()

    def poner_al_aire(self, item):
        """Arranca la lista en `item` o, si ya está al aire, corta y salta a él."""
        self.play(desde=item)

    def stop(self):
        with self.lock:
            estaba = self.corriendo
            self.gen += 1
            self.corriendo = False
            self.estado = "idle"
            self.item_cargando = self.item_esperando = None
            key, propia = self.key_aire, self.key_aire_propia
            self.key_aire = None
            self._saltar.set()
            gen = self.gen

        def _negro():
            # Como la lista 1: STOP deja su salida en NEGRO (salvo que el relleno manual la tenga).
            if key and propia:
                self.vmix.funcion("Pause", Input=key)
            if self.relleno_activo:
                return
            negro = self.vmix.negro()
            if negro and gen == self.gen:
                self.rutear(negro)
            if key and propia:
                self.vmix.quitar_luego(key, 1.5)
            # STOP limpia todo lo que esta lista dejó cargado (precargas, repetidos,
            # inputs que no se pudieron borrar antes). Los títulos y el Negro no son suyos.
            time.sleep(3)
            if gen == self.gen and not self.relleno_activo:
                self.vmix.limpiar_huerfanos()
                barrer_sin_duenio(self.vmix.url)

        threading.Thread(target=_negro, daemon=True, name=f"negro-{self.numero}").start()
        self.log(t("log_stop", list=self.nombre), "INFO")
        if estaba:
            self._avisar("stop")

    def rutear(self, key):
        if self.motor == "obs" or self.destino == "programa":
            # OBS tiene una sola salida: la escena al aire de su propio OBS.
            self.vmix.funcion("CutDirect", Input=key)
        elif self.destino in SALIDAS:
            self.vmix.funcion(SALIDAS[self.destino], Value="Input", Input=key)

    # --- relleno manual (pisa la salida de esta lista) ---

    def relleno_tirar(self, temas, repetir=True):
        """Pone al aire, por la salida de esta lista, los temas en orden (en loop
        si `repetir`). Lo programado queda congelado hasta sacar el relleno."""
        temas = [dict(tema) for tema in (temas or []) if tema.get("path")]
        if not temas:
            return False
        with self.lock:
            self.relleno_gen += 1
            gen = self.relleno_gen
            self.relleno_activo = True
        threading.Thread(target=self._correr_relleno, args=(gen, temas, bool(repetir)), daemon=True,
                         name=f"relleno-{self.numero}").start()
        self.log(t("log_fill_on", list=self.nombre, n=len(temas)), "OK")
        return True

    def relleno_sacar(self):
        """Saca el relleno: la lista vuelve a lo que tenía y sigue desde donde quedó."""
        with self.lock:
            if not self.relleno_activo:
                return False
            self.relleno_gen += 1
            self.relleno_activo = False
        self.log(t("log_fill_off", list=self.nombre), "OK")
        return True

    def _correr_relleno(self, gen, temas, repetir):
        vivo = lambda: gen == self.relleno_gen  # noqa: E731
        i, fallos, pre, mia = 0, 0, None, None
        try:
            while vivo():
                if i >= len(temas):
                    if not repetir:
                        break
                    i = 0
                tema = temas[i]
                key = None
                if pre is not None:
                    if pre[0] == i:
                        key = pre[1]
                    else:
                        self.vmix.quitar(pre[1])
                    pre = None
                if key is None:
                    key = self.vmix.cargar(tema["path"], cancelado=lambda: not vivo())
                if not vivo():
                    self.vmix.quitar(key)
                    break
                if not key:
                    fallos += 1
                    self.log(t("load_failed", list=self.nombre, name=tema.get("nombre") or os.path.basename(tema["path"])),
                             "ERROR")
                    if fallos >= len(temas):
                        break
                    i += 1
                    continue
                fallos = 0
                self.vmix.funcion("Play", Input=key)
                self.rutear(key)
                with self.lock:
                    anterior, self.relleno_key, self.relleno_tema = self.relleno_key, key, tema
                mia = key
                if anterior and anterior != key:
                    self.vmix.quitar_luego(anterior, 1.5)
                siguiente = (i + 1) % len(temas) if (i + 1 < len(temas) or repetir) else None
                carga = {"hilo": None, "key": None}
                while vivo():
                    time.sleep(0.25)
                    est = self.vmix.estado(key)
                    if est is None:
                        continue
                    if est["estado"] == "Missing":
                        break
                    restante = (est["duracion"] - est["posicion"]) / 1000 if est["duracion"] > 0 else None
                    if est["estado"] == "Completed" or (restante is not None and restante * 1000 <= FIN_MARGEN_MS):
                        break
                    if restante is not None and restante < PRECARGA_S and carga["hilo"] is None \
                            and siguiente is not None:
                        def _precargar(c=carga, ruta=temas[siguiente]["path"]):
                            c["key"] = self.vmix.cargar(ruta, cancelado=lambda: not vivo())

                        carga["hilo"] = threading.Thread(target=_precargar, daemon=True)
                        carga["hilo"].start()
                if carga["hilo"] is not None:
                    carga["hilo"].join(20)
                    if carga["key"]:
                        pre = (siguiente, carga["key"])
                i += 1
        finally:
            if pre is not None:
                self.vmix.quitar(pre[1])
            with self.lock:
                if gen == self.relleno_gen:
                    self.relleno_activo = False   # terminó solo (sin repetir) o fallaron todos
                # Si ya se tiró otro relleno, el nuevo saca este input cuando ponga el suyo.
                soltar = mia if (mia and self.relleno_key == mia and not self.relleno_activo) else None
                if soltar:
                    self.relleno_key = self.relleno_tema = None
            if soltar:
                self.vmix.quitar_luego(soltar, 1.5)

    def _congelar(self, vivo, key=None, propia=False):
        """Mientras el relleno pisa la lista, lo propio queda en pausa y no se toca
        la salida. Devuelve los segundos que estuvo congelado."""
        if not self.relleno_activo:
            return 0
        t0 = time.monotonic()
        if key and propia:
            self.vmix.funcion("Pause", Input=key)
        estado_antes = self.estado
        self._set(estado="relleno")
        while self.relleno_activo and vivo():
            if self._saltar.wait(0.25):
                break
        with self.lock:
            if self.estado == "relleno":
                self.estado = estado_antes
        return time.monotonic() - t0

    def _proximo(self, item):
        with self.lock:
            if self._forzado is not None:
                return self._forzado
            i = self.indice(item)
            if i is None:
                return None
            if i + 1 < len(self.items):
                return self.items[i + 1]
            return self.items[0] if self.repetir and self.items and not self.proveedor else None

    def _esperar(self, hasta, vivo):
        """Espera hasta `hasta` (datetime). False si la cortaron (salto o stop)."""
        while vivo():
            falta = (hasta - dt.datetime.now()).total_seconds()
            if falta <= 0:
                return True
            if self._saltar.wait(min(0.25, falta)):
                return False
        return False

    def _pasar_dia(self, vivo):
        """Terminó el día: sigue con la programación del día siguiente."""
        while vivo():
            with self.lock:
                fecha = (self.fecha or dt.date.today()) + dt.timedelta(days=1)
            self.cargar_dia(fecha)
            self.log(t("log_next_day", list=self.nombre, day=dia_de(fecha)), "INFO")
            if self.items:
                return True
            # Ese día no tiene nada: se espera a su medianoche y se prueba el siguiente.
            self._set(estado="idle")
            if not self._esperar(dt.datetime.combine(fecha + dt.timedelta(days=1), dt.time(0)), vivo):
                if not vivo():
                    return False
        return False

    # --- reemplazo de Director (archivo que falta o no abre) ---

    def _pedir_reemplazo(self, item):
        """Avisa a Director con tiempo (desde la precarga) que este ítem no va a salir."""
        try:
            reemplazo.pedir(self.numero, reemplazo.clave_item(item), int(item.get("duracion") or 0))
        except Exception:
            pass

    def _reemplazar(self, item, duracion, adelanto, vivo):
        """Pasa videos de la carpeta de relleno de Director (de esta lista) durante lo que
        le queda al ítem. False si Director no está o no tiene nada (la lista sigue como antes)."""
        if not reemplazo.director_disponible():
            return False
        archivos = reemplazo.obtener(self.numero, reemplazo.clave_item(item), duracion,
                                     cancelado=lambda: not vivo() or self._saltar.is_set())
        if not archivos or not vivo():
            if vivo() and archivos is not None:
                self.log(t("replace_none", list=self.nombre, name=item["nombre"]), "ERROR")
            return False
        self.log(t("replace_on", list=self.nombre, name=item["nombre"], n=len(archivos)), "OK")
        asrun.al_aire(self.numero, item, asrun.REEMPLAZO, tarde=adelanto)
        self._avisar("reemplazo", item["nombre"])
        detener = threading.Event()

        def al_aire(key):
            # La ruta ya la adaptó ClienteVmix.cargar (D:\ o \\IP\... según el mezclador).
            self.vmix.funcion("Play", Input=key)
            self.rutear(key)
            with self.lock:
                anterior, anterior_propia = self.key_aire, self.key_aire_propia
                self.key_aire, self.key_aire_propia = key, True
            if anterior and anterior_propia and anterior != key:
                self.vmix.quitar_luego(anterior, 1.5)

        reproductor = reemplazo.Reproductor(
            archivos, lambda ruta: self.vmix.cargar(ruta, cancelado=detener.is_set), al_aire,
            self.vmix.quitar, detener, pausado=lambda: self.relleno_activo)
        hilo = threading.Thread(target=reproductor.correr, daemon=True, name=f"reemplazo-{self.numero}")
        with self.lock:
            self.item_aire = item
            self.item_cargando = None
            self.dur_ms = duracion * 1000
            self.pos_ms = adelanto * 1000
            self.estado = "aire"
        hilo.start()
        t0 = time.monotonic()
        restante_total = duracion - adelanto
        while vivo():
            if self._saltar.wait(0.25):
                break
            transcurrido = time.monotonic() - t0
            with self.lock:
                self.pos_ms = int((adelanto + transcurrido) * 1000)
            if transcurrido >= restante_total:
                break
            if not hilo.is_alive() and reproductor.fallo:
                self.log(t("replace_none", list=self.nombre, name=item["nombre"]), "ERROR")
                break
        asrun.cerrar(self.numero, self._motivo_fin(vivo))
        detener.set()
        hilo.join(5)
        return True

    def _motivo_fin(self, vivo):
        """Por qué deja el aire lo que estaba (para el registro de emisión)."""
        if not vivo():
            return asrun.DETENIDO
        return asrun.SALTADO if self._saltar.is_set() else asrun.FIN

    def _avisar(self, tipo, detalle=""):
        """Aviso al celular (por TopoPro Core): lista detenida, mezclador caído, reemplazo."""
        try:
            alertas.registrar(self.numero, self.nombre, tipo, detalle)
        except Exception:
            pass

    def _cargar(self, item, vivo):
        """(key, propia): VIVO usa su input de vMix; un archivo se carga."""
        if str(item.get("tipo") or "").upper() == "VIVO":
            return (item.get("vmix_input") or item.get("nombre") or None), False
        return self.vmix.cargar(item["path"], cancelado=lambda: not vivo()), True

    def _correr(self, gen, desde):
        vivo = lambda: gen == self.gen  # noqa: E731
        with self.lock:
            idx = self.indice(desde) if desde is not None else self._indice_por_reloj()
        forzado = desde is not None
        pre = None            # (item, key) precargado
        fallos = 0
        try:
            while vivo():
                with self.lock:
                    self._saltar.clear()
                    pedido, self._forzado = self._forzado, None
                    if pedido is not None and self.indice(pedido) is not None:
                        idx, forzado = self.indice(pedido), True
                    if idx is None:
                        idx = len(self.items)
                    fin_lista = idx >= len(self.items)
                    if fin_lista and self.repetir and self.items and not self.proveedor:
                        idx, fin_lista = 0, False
                    item = None if fin_lista else self.items[idx]
                if fin_lista:
                    if not self.proveedor or not self._pasar_dia(vivo):
                        break
                    idx, forzado = self._indice_por_reloj(), False
                    continue

                # Hora de inicio fija (como la grilla): se espera o se entra por reloj.
                adelanto = 0
                inicio = None if forzado else self.inicio_de(item)
                duracion = int(item.get("duracion") or 0)
                if inicio is not None:
                    ahora = dt.datetime.now()
                    if inicio > ahora:
                        self._set(estado="waiting", item_esperando=item, inicio_espera=inicio)
                        precarga = inicio - dt.timedelta(seconds=PRECARGA_S)
                        esperado = precarga <= ahora or self._esperar(precarga, vivo)
                        if esperado:
                            if pre is None and str(item.get("tipo") or "").upper() != "VIVO":
                                key = self.vmix.cargar(item["path"], cancelado=lambda: not vivo())
                                if key:
                                    pre = (item, key)
                                elif vivo():
                                    self._pedir_reemplazo(item)
                            esperado = self._esperar(inicio, vivo)
                        if not esperado:
                            # ⏭ durante la espera: sale ya, sin esperar su hora.
                            with self.lock:
                                if self._forzado is None:
                                    forzado = True
                            continue
                    else:
                        atraso = (ahora - inicio).total_seconds()
                        if duracion and atraso >= duracion:   # ya terminó su horario: se saltea
                            with self.lock:
                                i = self.indice(item)
                                idx = (i + 1) if i is not None else idx + 1
                            continue
                        if atraso > TOLERANCIA_ATRASO_S:
                            adelanto = int(atraso)
                self._set(estado="loading", item_cargando=item, item_esperando=None)

                key, propia = None, True
                if pre is not None:
                    if pre[0] is item:
                        key = pre[1]
                    else:
                        self.vmix.quitar(pre[1])
                    pre = None
                if key is None:
                    key, propia = self._cargar(item, vivo)
                if not vivo():
                    if key and propia and key != self.key_aire:
                        self.vmix.quitar(key)
                    break
                if not key:
                    item["error"] = True
                    self.log(t("load_failed", list=self.nombre, name=item["nombre"]), "ERROR")
                    # Director lo reemplaza con su carpeta de relleno por el mismo tiempo.
                    if propia and duracion > adelanto and self._reemplazar(item, duracion, adelanto, vivo):
                        fallos = 0
                        with self.lock:
                            i = self.indice(item)
                            idx = (i + 1) if i is not None else idx + 1
                        forzado = False
                        continue
                    if not vivo():
                        break
                    asrun.no_salio(self.numero, item, "no_cargo")
                    fallos += 1
                    with self.lock:
                        if fallos >= max(1, len(self.items)):
                            self.error = t("all_failed")
                            break
                        i = self.indice(item)
                        idx = (i + 1) if i is not None else idx + 1
                    forzado = False
                    continue
                fallos = 0
                item.pop("error", None)

                # Con el relleno al aire no se pisa la salida: el ítem espera cargado.
                if self.relleno_activo:
                    self._congelar(vivo)
                    if not vivo():
                        if propia and key != self.key_aire:
                            self.vmix.quitar(key)
                        break

                desde_ms = (int(item.get("seek") or 0) + adelanto) * 1000
                if propia:
                    if desde_ms > 0:
                        self.vmix.funcion("SetPosition", Input=key, Value=str(desde_ms))
                    self.vmix.funcion("Play", Input=key)
                self.rutear(key)
                t0 = time.monotonic()
                anterior, anterior_propia = self.key_aire, self.key_aire_propia
                with self.lock:
                    self.key_aire, self.key_aire_propia = key, propia
                    self.item_aire = item
                    self.item_cargando = None
                    self.dur_ms = duracion * 1000
                    self.pos_ms = adelanto * 1000
                    self.estado = "aire"
                self.log(t("log_air", list=self.nombre, name=item["nombre"], dest=t("dest_" + self.destino)), "OK")
                asrun.al_aire(self.numero, item, tarde=adelanto)
                if anterior and anterior_propia and anterior != key:
                    self.vmix.quitar_luego(anterior, 1.5)
                if self._limpiar_pendiente and not self.relleno_activo:
                    # Primera salida desde PLAY: se borran los inputs que dejó esta lista
                    # en una sesión anterior (Playout cerrado con la lista andando).
                    self._limpiar_pendiente = False
                    self.vmix.limpiar_huerfanos({key, anterior})

                # Termina al cumplir su duración de grilla (o al acabar el archivo si no tiene).
                restante_total = (duracion - adelanto) if duracion else None
                carga = {"hilo": None, "item": None, "key": None}
                while vivo():
                    if self.relleno_activo:
                        # Relleno: el archivo queda en pausa y su reloj se frena; un VIVO sigue corriendo.
                        congelado = self._congelar(vivo, key, propia)
                        if not vivo() or self._saltar.is_set():
                            break
                        if propia:
                            self.vmix.funcion("Play", Input=key)
                            t0 += congelado
                        self.rutear(key)
                        continue
                    if self._saltar.wait(0.25):
                        break
                    transcurrido = time.monotonic() - t0
                    with self.lock:
                        self.pos_ms = int((adelanto + transcurrido) * 1000)
                    if restante_total is not None:
                        restante = restante_total - transcurrido
                        if restante <= 0:
                            if self.extender and str(item.get("tipo") or "").upper() == "VIVO":
                                continue   # Extender vivo: sigue al aire hasta que lo apaguen
                            break
                    elif propia:
                        est = self.vmix.estado(key)
                        if est is None:
                            continue
                        if est["estado"] == "Missing":
                            break
                        with self.lock:
                            if est["duracion"] > 0:
                                self.dur_ms = est["duracion"]
                            self.pos_ms = est["posicion"]
                        restante = (est["duracion"] - est["posicion"]) / 1000 if est["duracion"] > 0 else None
                        if est["estado"] == "Completed" or (restante is not None and restante * 1000 <= FIN_MARGEN_MS):
                            break
                    else:
                        restante = None
                    if restante is not None and restante < PRECARGA_S and carga["hilo"] is None:
                        sig = self._proximo(item)
                        if sig is not None and sig is not item and str(sig.get("tipo") or "").upper() != "VIVO":
                            carga["item"] = sig

                            def _precargar(c=carga, s=sig):
                                c["key"] = self.vmix.cargar(s["path"], cancelado=lambda: not vivo())
                                if not c["key"] and vivo():
                                    self._pedir_reemplazo(s)

                            carga["hilo"] = threading.Thread(target=_precargar, daemon=True)
                            carga["hilo"].start()

                asrun.cerrar(self.numero, self._motivo_fin(vivo))
                if carga["hilo"] is not None:
                    carga["hilo"].join(20)
                    if carga["key"]:
                        pre = (carga["item"], carga["key"])
                # Al dejar el vivo, Extender vivo se apaga; lo que sigue entra por reloj
                # (con su hora de inicio se saltea lo que ya pasó y se entra adelantado).
                self.extender = False
                with self.lock:
                    i = self.indice(item)
                    # Si se quitó el que estaba al aire, lo que seguía ocupa su lugar.
                    idx = (i + 1) if i is not None else idx
                forzado = False
        finally:
            asrun.cerrar(self.numero, asrun.DETENIDO)
            if pre is not None:
                self.vmix.quitar(pre[1])
            with self.lock:
                propia = gen == self.gen
                if propia:
                    self.corriendo = False
                    self.estado = "error" if self.error else "idle"
                    self.item_cargando = self.item_esperando = None
                error = self.error
            if propia:
                # Se detuvo sola (no por STOP): terminó la programación o fallaron todos los archivos.
                self._avisar("detenida", error)


# --------------------------------------------------------------------------
# Vista de una lista (va dentro de la ventana principal del Playout)
# --------------------------------------------------------------------------

FONDO, TARJETA, CAMPO, TENUE = "#11141a", "#11141a", "#0e1218", "#8e99ad"


def _boton(padre, texto, comando, bg="#2b3445", **extra):
    opciones = {"bg": bg, "fg": "white", "bd": 0, "padx": 8, "pady": 4, "cursor": "hand2",
                "activebackground": "#3d4a61", "activeforeground": "white",
                "font": ("Segoe UI", 9, "bold")}
    opciones.update(extra)
    return tk.Button(padre, text=texto, command=comando, **opciones)


class VistaCanal(tk.Frame):
    def __init__(self, master, canal, gestor):
        color = COLORES[canal.numero]
        super().__init__(master, bg=TARJETA, highlightthickness=2, highlightbackground="#252d3d")
        self.canal, self.gestor, self.color = canal, gestor, color
        self.iid_item = {}
        self.firma = None
        self.sel_previa = None

        # Barra de título de la "ventana" (como AirClient: «ADC-1 - Play»).
        cab = tk.Frame(self, bg=color)
        cab.pack(fill="x")
        _boton(cab, "✖", lambda: gestor.alternar_visible(canal.numero), bg=color, padx=6, pady=1,
               activebackground="#c0392b").pack(side="right", padx=(0, 2))
        self.luz = tk.Label(cab, text="●", bg=color, fg="#11141a", font=("Arial", 12))
        self.luz.pack(side="right", padx=(4, 6))
        # Con vMix: salida (Output 2/3/4...) y dirección del vMix.
        self.f_vmix = tk.Frame(cab, bg=color)
        self.var_url = tk.StringVar(value=canal.url or canal._url_defecto())
        e_url = tk.Entry(self.f_vmix, textvariable=self.var_url, bg=CAMPO, fg="white", bd=0,
                         insertbackground="white", font=("Segoe UI", 8), width=24)
        e_url.pack(side="right", padx=(2, 4), ipady=2)
        e_url.bind("<FocusOut>", lambda _e: self._cambiar_url())
        e_url.bind("<Return>", lambda _e: self._cambiar_url())
        tk.Label(self.f_vmix, text=t("url"), bg=color, fg="white", font=("Segoe UI", 8, "bold")).pack(side="right")
        self.combo = ttk.Combobox(self.f_vmix, values=[t("dest_" + d) for d in DESTINOS], state="readonly", width=15)
        self.combo.current(DESTINOS.index(canal.destino))
        self.combo.pack(side="right", padx=(2, 8))
        self.combo.bind("<<ComboboxSelected>>", lambda _e: self._cambiar_destino())
        tk.Label(self.f_vmix, text=t("dest"), bg=color, fg="white", font=("Segoe UI", 8, "bold")).pack(side="right")
        # Con OBS: la dirección del obs-websocket de SU OBS y la contraseña.
        self.f_obs = tk.Frame(cab, bg=color)
        self.var_clave = tk.StringVar(value=canal.obs_clave)
        e_clave = tk.Entry(self.f_obs, textvariable=self.var_clave, show="•", bg=CAMPO, fg="white", bd=0,
                           insertbackground="white", font=("Segoe UI", 8), width=12)
        e_clave.pack(side="right", padx=(2, 4), ipady=2)
        tk.Label(self.f_obs, text=t("obs_pass"), bg=color, fg="white", font=("Segoe UI", 8, "bold")).pack(side="right")
        self.var_obs = tk.StringVar(value=canal.obs)
        e_obs = tk.Entry(self.f_obs, textvariable=self.var_obs, bg=CAMPO, fg="white", bd=0,
                         insertbackground="white", font=("Segoe UI", 8), width=18)
        e_obs.pack(side="right", padx=(2, 8), ipady=2)
        tk.Label(self.f_obs, text=t("obs_addr"), bg=color, fg="white", font=("Segoe UI", 8, "bold")).pack(side="right")
        for campo in (e_obs, e_clave):
            campo.bind("<FocusOut>", lambda _e: self._cambiar_obs())
            campo.bind("<Return>", lambda _e: self._cambiar_obs())
        self.combo_motor = ttk.Combobox(cab, values=MOTORES_TEXTO, state="readonly", width=7)
        self.combo_motor.current(MOTORES.index(canal.motor))
        self.combo_motor.bind("<<ComboboxSelected>>", lambda _e: self._cambiar_motor())
        self.f_vmix.pack(side="right")
        self.combo_motor.pack(side="right", padx=(2, 8))
        tk.Label(cab, text=t("engine"), bg=color, fg="white", font=("Segoe UI", 8, "bold")).pack(side="right")
        self._mostrar_motor()
        self.var_nombre = tk.StringVar(value=canal.nombre)
        entrada = tk.Entry(cab, textvariable=self.var_nombre, bg=color, fg="white", bd=0, insertbackground="white",
                           font=("Segoe UI", 10, "bold"), width=22)
        entrada.pack(side="left", padx=8, pady=3)
        entrada.bind("<FocusOut>", lambda _e: self._cambiar_nombre())
        entrada.bind("<Return>", lambda _e: self._cambiar_nombre())
        # Backup: esta lista copia otra (la principal): misma programación, misma hora, su propia salida.
        tk.Label(cab, text=t("copy_of"), bg=color, fg="white", font=("Segoe UI", 8, "bold")).pack(side="left")
        self.opciones_copia = [0] + [n for n in LISTAS_TODAS if n != canal.numero]
        self.combo_copia = ttk.Combobox(cab, state="readonly", width=12,
                                        values=[t("copy_none") if n == 0 else t("list", n=n) for n in self.opciones_copia])
        self.combo_copia.current(self.opciones_copia.index(canal.copia_de))
        self.combo_copia.bind("<<ComboboxSelected>>", lambda _e: self._cambiar_copia())
        self.combo_copia.pack(side="left", padx=(4, 8))
        # Día que muestra (y emite) esta lista.
        tk.Label(cab, text=t("day"), bg=color, fg="white", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.combo_dia = ttk.Combobox(cab, state="readonly", width=11, values=dias_visibles())
        self.combo_dia.current((canal.fecha or dt.date.today()).weekday())
        self.combo_dia.bind("<<ComboboxSelected>>", lambda _e: self._cambiar_dia())
        self.combo_dia.pack(side="left", padx=(4, 8))

        # Barra de control: transporte, estado, cuenta regresiva y archivos.
        estado = tk.Frame(self, bg=CAMPO)
        estado.pack(fill="x")
        _boton(estado, t("play"), self.play, bg="#27ae60").pack(side="left", padx=(4, 0), pady=3)
        _boton(estado, t("next"), canal.siguiente, bg="#f39c12").pack(side="left", padx=(3, 0))
        _boton(estado, t("stop"), canal.stop, bg="#5d6d7e").pack(side="left", padx=(3, 8))
        _boton(estado, t("clear"), self.vaciar_todo, bg="#b21f1f").pack(side="right", padx=(3, 4))
        _boton(estado, t("remove"), self.quitar_seleccion).pack(side="right", padx=(3, 0))
        _boton(estado, t("add"), self.agregar_archivos).pack(side="right")
        self.sw_extender = ToggleSwitch(estado, value=False, command=self._cambiar_extender, bg=CAMPO)
        self.sw_extender.pack(side="right", padx=(4, 10))
        tk.Label(estado, text=t("extend"), bg=CAMPO, fg="#c8d3e0", font=("Segoe UI", 8, "bold")).pack(side="right")
        self.lbl_total = tk.Label(estado, text="", bg=CAMPO, fg="#e67e22", font=("Segoe UI", 8, "bold"))
        self.lbl_total.pack(side="right", padx=8)
        self.lbl_resta = tk.Label(estado, text="--:--", bg=CAMPO, fg="white", font=("Consolas", 15, "bold"))
        self.lbl_resta.pack(side="right", padx=(6, 0))
        self.lbl_estado = tk.Label(estado, text=t("idle"), bg=CAMPO, fg=TENUE, anchor="w",
                                   font=("Segoe UI", 9, "bold"), width=1)
        self.lbl_estado.pack(side="left", fill="x", expand=True)
        self.barra = tk.Canvas(self, height=3, bg="#252d3d", highlightthickness=0)
        self.barra.pack(fill="x")

        # La misma grilla que la lista 1: mismas columnas, estilo y colores.
        f_tabla = tk.Frame(self, bg=CAMPO)
        f_tabla.pack(fill="both", expand=True)
        columnas = ("hora", "estado", "emision", "id", "tipo", "nombre", "dur", "seek", "ruta")
        self.tabla = ttk.Treeview(f_tabla, columns=columnas, show="headings", selectmode="extended")
        anchos = {"hora": 105, "estado": 80, "emision": 90, "id": 45, "tipo": 85, "nombre": 180,
                  "dur": 80, "seek": 60, "ruta": 240}
        for col in columnas:
            izquierda = col in ("nombre", "ruta")
            self.tabla.heading(col, text=t("col_" + col))
            self.tabla.column(col, width=anchos[col], minwidth=45, anchor="w" if izquierda else "center",
                              stretch=(col == "ruta"))
        # Como la lista 1: sin barra para subir/bajar (se baja con la rueda), sólo la horizontal.
        barra_x = ttk.Scrollbar(f_tabla, orient="horizontal", command=self.tabla.xview)
        self.tabla.configure(xscrollcommand=barra_x.set)
        barra_x.pack(side="bottom", fill="x")
        self.tabla.pack(side="left", fill="both", expand=True)
        # Mismos colores que la lista 1.
        self.tabla.tag_configure("status_ok", foreground="#2ecc71")
        self.tabla.tag_configure("status_falta", foreground="#e74c3c")
        self.tabla.tag_configure("status_vivo", foreground="#3498db")
        self.tabla.tag_configure("activo", background="#ffb6c1", foreground="#11141a", font=("Segoe UI", 10, "bold"))
        self.tabla.tag_configure("cargando", background="#e67e22", foreground="#ffffff", font=("Segoe UI", 10, "bold"))
        self.tabla.tag_configure("emitido", foreground="#7f8c8d")
        self.tabla.tag_configure("info", foreground=TENUE)
        self.tabla.bind("<ButtonPress-1>", lambda e: gestor._arrastre_presionar(e, self))
        self.tabla.bind("<B1-Motion>", lambda e: gestor._arrastre_mover(e, self))
        self.tabla.bind("<ButtonRelease-1>", lambda e: gestor._arrastre_soltar(e, self))
        self.tabla.bind("<Delete>", lambda _e: self.quitar_seleccion())
        if gestor.dnd_files:
            for widget in (self.tabla, self):
                try:
                    widget.drop_target_register(gestor.dnd_files)
                    widget.dnd_bind("<<DropEnter>>", self._drop_posicion)
                    widget.dnd_bind("<<DropPosition>>", self._drop_posicion)
                    widget.dnd_bind("<<DropLeave>>", self._drop_salir)
                    widget.dnd_bind("<<Drop>>", self._drop_archivos)
                except Exception:
                    pass

    # --- refresco ---

    def refrescar_tabla(self):
        canal, tabla = self.canal, self.tabla
        with canal.lock:
            items = list(canal.items)
            aire, cargando, espera = canal.item_aire, canal.item_cargando, canal.item_esperando
            corriendo = canal.corriendo
        ids_elegidos = {id(self.iid_item[f]) for f in tabla.selection() if f in self.iid_item}
        tabla.delete(*tabla.get_children())
        self.iid_item = {}
        if not items:
            tabla.insert("", "end", iid="info", values=("", "", "", "", "", t("empty"), "", "", ""), tags=("info",))
        i_aire = next((k for k, x in enumerate(items) if x is aire), None) if corriendo else None
        reelegir = []
        for i, item in enumerate(items):
            # Igual que la lista 1: Estado = OK / FALTA / VIVO y Emisión = PENDIENTE / AL AIRE / EMITIDO.
            tipo = str(item.get("tipo") or "PELICULA").upper()
            if tipo == "VIVO":
                estado, tag = t("st_live"), "status_vivo"
            elif item.get("path") and not item.get("error"):
                estado, tag = "OK", "status_ok"
            else:
                estado, tag = t("st_missing"), "status_falta"
            if item is aire and corriendo:
                emision, tag = t("st_air"), "activo"
            elif item is cargando:
                emision, tag = t("st_loading"), "cargando"
            elif item is espera:
                emision = t("st_wait")
            elif i_aire is not None and i < i_aire:
                emision, tag = t("st_aired"), "emitido"
            else:
                emision = t("st_pending")
            iid = str(i)
            tabla.insert("", "end", iid=iid, tags=(tag,),
                         values=(item.get("hora_inicio") or "--:--:--", estado, emision, item.get("id") or i + 1,
                                 t("type_" + tipo) if tipo in ("PELICULA", "TANDA", "VIVO") else tipo,
                                 item["nombre"], int(item.get("duracion") or 0), int(item.get("seek") or 0),
                                 item.get("vmix_input") if tipo == "VIVO"
                                 else ruta_para(item.get("path") or "", canal.url_efectiva())))
            self.iid_item[iid] = item
            if id(item) in ids_elegidos:
                reelegir.append(iid)
        if reelegir:
            tabla.selection_set(reelegir)
        total = sum(int(i.get("duracion") or 0) for i in items)
        self.lbl_total.config(text=t("total", n=len(items), total=fmt_hms(total)) if items else "")

    def tick(self):
        if self.sel_previa is not None:
            return  # hay un archivo del Explorador encima: no pisar el aviso de dónde cae
        canal = self.canal
        with canal.lock:
            firma = (tuple(id(i) for i in canal.items), id(canal.item_aire), id(canal.item_cargando),
                     id(canal.item_esperando), canal.corriendo, canal.estado,
                     tuple((i.get("duracion"), bool(i.get("error"))) for i in canal.items))
            estado, aire, carga, espera = canal.estado, canal.item_aire, canal.item_cargando, canal.item_esperando
            pos, dur, error, inicio_espera = canal.pos_ms, canal.dur_ms, canal.error, canal.inicio_espera
            corriendo = canal.corriendo
            items = list(canal.items)
        if self.firma != firma:
            self.firma = firma
            self.refrescar_tabla()
        if self.sw_extender.get() != canal.extender:
            self.sw_extender.set(canal.extender)   # se apaga solo al terminar el vivo
        dia = (canal.fecha or dt.date.today()).weekday()
        if self.combo_dia.current() != dia:
            self.combo_dia.current(dia)   # al pasar al día siguiente, el selector lo acompaña
        self.barra.delete("all")
        relleno, tema = canal.relleno_activo, canal.relleno_tema
        if relleno:
            nombre = (tema or {}).get("nombre") or os.path.basename((tema or {}).get("path") or "")
            self.lbl_estado.config(text=t("fill_on_air", name=nombre) if tema else t("fill_loading"), fg="#1abc9c")
            self.lbl_resta.config(text="--:--")
            self.config(highlightbackground="#16a085")
        elif estado == "aire" and corriendo and aire is not None:
            self.lbl_estado.config(text=t("on_air", name=aire["nombre"]), fg="#ff6b6b")
            self.lbl_resta.config(text=fmt_hms(max(0, (dur - pos) // 1000)) if dur else "--:--")
            self.config(highlightbackground="#c0392b")
            if dur:
                ancho = self.barra.winfo_width()
                self.barra.create_rectangle(0, 0, int(ancho * min(1, pos / dur)), 4, fill=self.color, width=0)
        elif estado == "waiting" and corriendo and espera is not None and inicio_espera is not None:
            falta = (inicio_espera - dt.datetime.now()).total_seconds()
            self.lbl_estado.config(text=t("waiting", time=espera.get("hora_inicio") or "", name=espera["nombre"]),
                                   fg="#f1c40f")
            self.lbl_resta.config(text="-" + fmt_hms(falta))
            self.config(highlightbackground="#7d5a12")
        elif estado == "loading" and carga is not None:
            self.lbl_estado.config(text=t("loading", name=carga["nombre"]), fg="#f1c40f")
        else:
            self.lbl_estado.config(text=t("error", msg=error) if error else t("idle"),
                                   fg="#ff6b6b" if error else TENUE)
            self.lbl_resta.config(text="--:--")
            self.config(highlightbackground="#252d3d")
        # La luz es la de conexión con su vMix / Engine / OBS, como la de la lista 1.
        conectado = canal.conectado
        self.luz.config(fg="#00e676" if conectado else "red" if conectado is False else "#11141a")
        if items and corriendo and aire is not None:
            i = next((k for k, x in enumerate(items) if x is aire), None)
            if i is not None:
                resto = sum(int(x.get("duracion") or 0) for x in items[i + 1:])
                self.lbl_total.config(text=t("total", n=len(items), total=fmt_hms(resto + max(0, dur - pos) // 1000)))

    # --- configuración ---

    def _cambiar_nombre(self):
        nombre = self.var_nombre.get().strip() or t("list", n=self.canal.numero)
        self.var_nombre.set(nombre)
        self.canal.nombre = nombre
        self.gestor.guardar()

    def _cambiar_url(self):
        url = self.var_url.get().strip()
        anterior = self.canal.url
        self.canal.url = "" if url == self.canal._url_defecto() else url
        self.gestor.guardar()
        if self.canal.url != anterior:
            self._avisar_programa()

    def _cambiar_copia(self):
        canal = self.canal
        copia_de = self.opciones_copia[self.combo_copia.current()]
        if copia_de == canal.copia_de:
            return
        if copia_de and self.gestor.fuente_de_si(canal.numero, copia_de) == canal.numero:
            # Sería copiarse a sí misma (A copia B y B copia A).
            messagebox.showwarning(canal.nombre, t("copy_loop"), parent=self)
            self.combo_copia.current(self.opciones_copia.index(canal.copia_de))
            return
        if canal.corriendo and not messagebox.askyesno(
                canal.nombre, t("copy_ask_on", src=t("list", n=copia_de)) if copia_de else t("copy_ask_off"),
                parent=self):
            self.combo_copia.current(self.opciones_copia.index(canal.copia_de))
            return
        self.gestor.cambiar_copia(canal, copia_de)
        self.firma = None

    def _cambiar_dia(self):
        canal = self.canal
        actual = (canal.fecha or dt.date.today()).weekday()
        elegido = self.combo_dia.current()
        if elegido == actual:
            return
        if canal.corriendo:
            # Lo que se ve es lo que se emite: al aire no se cambia de día.
            messagebox.showinfo(canal.nombre, t("day_running"), parent=self)
            self.combo_dia.current(actual)
            return
        hoy = dt.date.today()
        canal.cargar_dia(hoy + dt.timedelta(days=(elegido - hoy.weekday()) % 7))
        self.firma = None

    def _cambiar_extender(self, activo):
        if not self.canal.extender_vivo(activo):
            self.sw_extender.set(False)

    def vaciar_todo(self):
        canal = self.canal
        if canal.items and messagebox.askyesno(canal.nombre, t("clear_ask", list=canal.nombre), parent=self):
            canal.vaciar()

    def _mostrar_motor(self):
        obs = self.canal.motor == "obs"
        (self.f_vmix if obs else self.f_obs).pack_forget()
        (self.f_obs if obs else self.f_vmix).pack(side="right", before=self.combo_motor)

    def _cambiar_motor(self):
        canal = self.canal
        motor = MOTORES[max(0, self.combo_motor.current())]
        if motor == canal.motor:
            return
        if canal.corriendo and not messagebox.askyesno(canal.nombre, t("engine_change_ask"), parent=self):
            self.combo_motor.current(MOTORES.index(canal.motor))
            return
        if canal.corriendo:
            canal.stop()
        anterior = canal.motor
        canal.motor = motor
        canal.conectado = None
        # Engine va al 8089 (vMix queda en el 8088 de la misma PC); al volver a vMix, su dirección.
        if motor == "engine":
            canal.url = url_engine(canal.url)
        elif motor == "vmix" and anterior == "engine" and canal.url == ENGINE_URL_DEFECTO:
            canal.url = ""
        self.var_url.set(canal.url or canal._url_defecto())
        self._mostrar_motor()
        self.gestor.guardar()
        if motor == "obs":
            self._cambiar_obs(forzar=True)
        else:
            self.gestor.cerrar_puente(canal)
            self._avisar_programa()

    def _cambiar_obs(self, forzar=False):
        canal = self.canal
        direccion = self.var_obs.get().strip() or OBS_DEFECTO
        self.var_obs.set(direccion)
        clave = self.var_clave.get()
        if not forzar and (direccion, clave) == (canal.obs, canal.obs_clave):
            return
        canal.obs, canal.obs_clave = direccion, clave
        self.gestor.guardar()
        if canal.motor == "obs":
            self.gestor.abrir_puente(canal)
            if self.gestor.mismo_obs_que_lista1(direccion):
                messagebox.showwarning(t("list", n=canal.numero), t("warn_same_obs"), parent=self)

    def _avisar_programa(self):
        # Sólo pisa a la lista 1 si va al mismo vMix / OBS / engine.
        canal = self.canal
        if canal.destino == "programa" and canal.comparte_con_lista1():
            messagebox.showwarning(t("list", n=canal.numero), t("warn_program"), parent=self)

    def _cambiar_destino(self):
        canal = self.canal
        canal.destino = DESTINOS[self.combo.current()]
        self._avisar_programa()
        if canal.corriendo and canal.key_aire:
            key = canal.key_aire
            threading.Thread(target=lambda: canal.rutear(key), daemon=True).start()
        self.gestor.guardar()

    # --- acciones ---

    def seleccion(self):
        return [self.iid_item[f] for f in self.tabla.selection() if f in self.iid_item]

    def play(self):
        canal = self.canal
        elegidos = self.seleccion()
        desde = elegidos[0] if elegidos else None
        if canal.corriendo:
            if desde is None or desde is canal.item_aire:
                return
            if not messagebox.askyesno(canal.nombre, t("jump_ask", name=desde["nombre"]), parent=self):
                return
        canal.play(desde)

    def agregar_archivos(self):
        rutas = rutas_validas(filedialog.askopenfilenames(parent=self, title=t("add")) or [])
        if rutas:
            elegidos = self.seleccion()
            i = self.canal.indice(elegidos[-1]) if elegidos else None
            self.insertar_rutas(rutas, (i + 1) if i is not None else len(self.canal.items))

    def quitar_seleccion(self):
        canal = self.canal
        elegidos = [i for i in self.seleccion() if not (i is canal.item_aire and canal.corriendo)]
        if elegidos:
            canal.quitar_items(elegidos)

    def insertar_rutas(self, rutas, posicion):
        nuevos = [item_de_archivo(r) for r in rutas]
        posicion = self.canal.insertar(posicion, nuevos)
        self.gestor.medir_duraciones(nuevos)
        self.firma = None
        self.after(50, lambda: self.seleccionar_items(nuevos))
        return posicion, nuevos

    def seleccionar_items(self, items):
        ids = {id(i) for i in items}
        filas = [iid for iid, item in self.iid_item.items() if id(item) in ids]
        if filas:
            self.tabla.selection_set(filas)
            self.tabla.see(filas[0])

    def posicion_en(self, y_root):
        fila = self.tabla.identify_row(y_root - self.tabla.winfo_rooty())
        if fila in self.iid_item:
            return self.canal.indice(self.iid_item[fila]), fila
        return len(self.canal.items), None

    # --- emergencia: archivos soltados desde el Explorador ---

    def _drop_posicion(self, event):
        posicion, fila = self.posicion_en(event.y_root)
        if self.sel_previa is None:
            self.sel_previa = self.tabla.selection()
        if fila:
            self.tabla.selection_set(fila)
            self.tabla.see(fila)
        else:
            self.tabla.selection_set(())
        self.config(highlightbackground="#f1c40f")
        self.lbl_estado.config(text=t("drop_before", n=posicion + 1) if fila else t("drop_end"), fg="#f1c40f")
        return "copy"

    def _drop_salir(self, event):
        self._drop_limpiar()
        return getattr(event, "action", "copy")

    def _drop_limpiar(self):
        previa, self.sel_previa = self.sel_previa, None
        if previa is not None:
            try:
                self.tabla.selection_set([f for f in previa if self.tabla.exists(f)])
            except tk.TclError:
                pass
        self.config(highlightbackground="#252d3d")

    def _drop_archivos(self, event):
        rutas = list(self.tk.splitlist(event.data))
        posicion, _fila = self.posicion_en(event.y_root)
        self._drop_limpiar()
        # El diálogo se abre fuera del callback de soltar: así el Explorador
        # no queda colgado esperando la respuesta.
        self.after(30, lambda: self.emergencia(rutas, posicion))
        return "copy"

    def emergencia(self, rutas, posicion):
        canal = self.canal
        rutas = rutas_validas(rutas)
        if not rutas:
            messagebox.showwarning(t("confirm_title"), t("no_valid"), parent=self)
            return
        with canal.lock:
            posicion = max(0, min(posicion, len(canal.items)))
            ref = canal.items[posicion] if posicion < len(canal.items) else None
        donde = t("confirm_before", list=canal.nombre, n=posicion + 1, name=ref["nombre"]) if ref \
            else t("confirm_end", list=canal.nombre)
        decision = confirmar_insercion(self, rutas, donde, permitir_aire=True)
        if not decision:
            return
        if ref is not None:
            # Mientras se confirmaba pudo cambiar la lista: se respeta la fila elegida.
            nueva = canal.indice(ref)
            posicion = nueva if nueva is not None else posicion
        posicion, nuevos = self.insertar_rutas(rutas, posicion)
        for k, item in enumerate(nuevos):
            self.gestor.log(t("log_emergency", list=canal.nombre, name=item["nombre"], n=posicion + k + 1), "ALERTA")
        if decision == "aire":
            canal.poner_al_aire(nuevos[0])


# --------------------------------------------------------------------------
# Gestor: dueño de las listas 2-4, su configuración y sus vistas
# --------------------------------------------------------------------------

def _item_estado(item):
    if not item:
        return {}
    return {k: item.get(k) for k in ("id", "nombre", "tipo", "seek", "path", "hora_inicio", "duracion")}


def estado_para_titles(canal):
    """Estado de una lista 2-4 con el formato de playout_status.json (el de la lista 1)."""
    with canal.lock:
        items, corriendo, estado = list(canal.items), canal.corriendo, canal.estado
        aire, pos, dur = canal.item_aire, canal.pos_ms, canal.dur_ms
        relleno = canal.relleno_activo
    al_aire = relleno or (corriendo and estado == "aire" and aire is not None)
    siguiente = siguiente_programa = None
    if aire is not None:
        try:
            indice = next(i for i, it in enumerate(items) if it is aire)
        except StopIteration:
            indice = -1
        if indice >= 0:
            resto = items[indice + 1:]
            siguiente = resto[0] if resto else None
            siguiente_programa = next((it for it in resto
                                       if str(it.get("tipo") or "PELICULA").upper() in ("PELICULA", "VIVO")), None)
    return {
        "updated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "lista": canal.numero,
        "estado_motor": "AL_AIRE" if al_aire else "DETENIDO",
        "current_item": {} if relleno else _item_estado(aire),
        "next_item": _item_estado(siguiente),
        "next_program": _item_estado(siguiente_programa),
        "transcurrido": int(pos // 1000) if pos else 0,
        "duracion": int(dur // 1000) if dur else 0,
        "relleno_al_aire": bool(relleno),
        "relleno_graficos": False,
    }


class Multilista:
    def __init__(self, root, archivo, url_defecto, log, proveedor=None, dnd_files=None, ffprobe=None,
                 duracion=None, idioma="es", puentes=None, obs_lista1=None, proveedor_lista1=None):
        """`puentes(numero, host, puerto, clave, puerto_api)` abre el TopoPro OBS Bridge de
        una lista (host None = cerrarlo). `obs_lista1()` da "host:puerto" del OBS de la
        lista 1, o None si la lista 1 no usa OBS."""
        fijar_idioma(idioma)
        self.puentes = puentes
        self.obs_lista1 = obs_lista1
        self.root = root
        self.archivo = Path(archivo)
        self.dnd_files = dnd_files
        self.ffprobe = ffprobe
        self.duracion = duracion
        self.log = log
        # Como AirClient: por defecto las ventanas de las listas van apiladas.
        self.orientacion = "vertical"
        self.lista1 = None
        self.boton_orientacion = None
        self.nombre_lista1 = t("list1_title")
        guardados = {c.get("numero"): c for c in self._leer() if isinstance(c, dict)}
        self._proveedor, self._proveedor_lista1 = proveedor, proveedor_lista1
        fuente = self._programacion if (proveedor or proveedor_lista1) else None
        self.canales = [Canal(n, guardados.get(n), url_defecto, log, fuente) for n in LISTAS_EXTRA]
        _canales[:] = self.canales
        self.vistas = {}
        self.paned = None
        self.botones = {}
        self._arrastre = None
        self._fantasma = None
        self._tick_activo = False

    # --- configuración ---

    def _leer(self):
        try:
            datos = json.loads(self.archivo.read_text(encoding="utf-8"))
        except Exception:
            return []
        if not isinstance(datos, dict):
            return []
        if datos.get("orientacion") in ("vertical", "horizontal"):
            self.orientacion = datos["orientacion"]
        if str(datos.get("nombre_lista1") or "").strip():
            self.nombre_lista1 = str(datos["nombre_lista1"]).strip()
        return datos.get("listas", [])

    def guardar(self):
        try:
            tmp = self.archivo.with_suffix(".tmp")
            tmp.write_text(json.dumps({"listas": [c.config() for c in self.canales],
                                       "orientacion": self.orientacion,
                                       "nombre_lista1": self.nombre_lista1}, ensure_ascii=False,
                                      indent=1), encoding="utf-8")
            os.replace(str(tmp), str(self.archivo))
        except OSError:
            pass

    def canal(self, numero):
        return next(c for c in self.canales if c.numero == numero)

    def _programacion(self, numero, fecha):
        """Lo que sale en la lista `numero` el día `fecha`: su propia programación de
        Schedule o, si es copia (backup) de la lista 1, la de la lista 1."""
        fuente = self.fuente_de(numero)
        if fuente == 1:
            return self._proveedor_lista1(fecha) if self._proveedor_lista1 else []
        return self._proveedor(fuente, fecha) if self._proveedor else []

    def fuente_de(self, numero):
        """De qué lista sale la programación de `numero`: la suya o, si es copia,
        la de su principal (siguiendo copias de copias, sin dar vueltas)."""
        vistos = {numero}
        while numero != 1:
            principal = self.canal(numero).copia_de
            if not principal or principal in vistos:
                return numero
            vistos.add(principal)
            numero = principal
        return 1

    def fuente_de_si(self, numero, copia_de):
        """A qué lista llegaría `numero` si pasara a copiar `copia_de`."""
        canal = self.canal(numero)
        antes = canal.copia_de
        canal.copia_de = copia_de
        try:
            vistos, actual = {numero}, copia_de
            while actual != 1:
                siguiente = self.canal(actual).copia_de
                if not siguiente:
                    return actual
                if siguiente in vistos:
                    return numero   # vuelve a ella misma
                vistos.add(actual)
                actual = siguiente
            return 1
        finally:
            canal.copia_de = antes

    def recargar_copias(self):
        """Una lista principal cambió: las que son su copia toman lo nuevo."""
        for canal in self.canales:
            if canal.copia and canal.fecha is not None:
                canal.cargar_dia(canal.fecha)

    def cambiar_copia(self, canal, copia_de):
        copia_de = int(copia_de or 0)
        canal.copia_de = copia_de if copia_de in LISTAS_TODAS and copia_de != canal.numero else 0
        self.guardar()
        canal.cargar_dia(canal.fecha)   # toma ya la programación nueva (lo que está al aire sigue)
        if canal.copia_de:
            self.log(t("log_copy_on", list=canal.nombre, src=self.nombre_lista(canal.copia_de)), "INFO")
        else:
            self.log(t("log_copy_off", list=canal.nombre), "INFO")

    def resumenes(self):
        """[(numero, color, texto)] de las listas 2-4 que tienen programación o están al aire,
        para mostrarlas arriba junto al estado de la lista 1."""
        filas = []
        for canal in self.canales:
            with canal.lock:
                items, corriendo, estado = list(canal.items), canal.corriendo, canal.estado
                aire, espera, carga = canal.item_aire, canal.item_esperando, canal.item_cargando
                pos, dur, inicio = canal.pos_ms, canal.dur_ms, canal.inicio_espera
            if not items and not corriendo:
                continue
            if corriendo and estado == "aire" and aire is not None:
                resta = f" · -{fmt_hms(max(0, (dur - pos) // 1000))}" if dur else ""
                texto = t("on_air", name=aire["nombre"]) + resta
            elif corriendo and estado == "waiting" and espera is not None:
                falta = (inicio - dt.datetime.now()).total_seconds() if inicio else 0
                texto = t("waiting", time=espera.get("hora_inicio") or "", name=espera["nombre"]) + f" · -{fmt_hms(falta)}"
            elif corriendo and carga is not None:
                texto = t("loading", name=carga["nombre"])
            else:
                ahora = dt.datetime.now()
                proximo = next((i for i in items if (canal.inicio_de(i) or ahora) > ahora), None)
                texto = t("idle") + (f" · {t('next_at', time=proximo.get('hora_inicio'), name=proximo['nombre'])}"
                                     if proximo and proximo.get("hora_inicio") else "")
            if canal.copia:
                texto += f"  ({t('copy_of')} {t('list', n=canal.copia_de)})"
            filas.append((canal.numero, COLORES[canal.numero], f"{canal.nombre}: {texto}"))
        return filas

    def nombre_lista(self, numero):
        return self.nombre_lista1 if numero == 1 else self.canal(numero).nombre

    # --- OBS: un puente propio por lista ---

    def abrir_puente(self, canal):
        if not self.puentes:
            self.log(t("obs_no_bridge", list=canal.nombre), "ALERTA")
            return
        host, puerto = _host_puerto(canal.obs)
        if not host:
            return
        if ":" not in canal.obs.split("//")[-1]:
            puerto = 4455
        self.puentes(canal.numero, host, puerto, canal.obs_clave, PUERTO_OBS[canal.numero])
        self.log(t("log_obs_bridge", list=canal.nombre, obs=f"{host}:{puerto}",
                   port=PUERTO_OBS[canal.numero]), "INFO")

    def cerrar_puente(self, canal):
        if self.puentes:
            self.puentes(canal.numero, None, None, None, PUERTO_OBS[canal.numero])

    def abrir_puentes(self):
        """Al abrir Playout: levanta los puentes de las listas que usan OBS."""
        for canal in self.canales:
            if canal.motor == "obs":
                self.abrir_puente(canal)

    def mismo_obs_que_lista1(self, direccion):
        otro = self.obs_lista1() if self.obs_lista1 else None
        if not otro:
            return False
        a, b = _host_puerto(direccion), _host_puerto(otro)
        pa = a[1] if ":" in direccion.split("//")[-1] else 4455
        pb = b[1] if ":" in otro.split("//")[-1] else 4455
        return pa == pb and (a[0] == b[0] or (a[0] in _ips_locales() and b[0] in _ips_locales()))

    # --- programación ---

    def cargar_hoy(self):
        """Trae de Schedule la programación de hoy en las listas que no están al aire."""
        for canal in self.canales:
            if not canal.corriendo:
                canal.cargar_dia()

    def recargar(self):
        """Schedule publicó de nuevo: cada lista toma lo nuevo de su día."""
        for canal in self.canales:
            canal.cargar_dia(canal.fecha)

    def iniciar_todas(self):
        """Arranca (por reloj) las listas con programación."""
        for canal in self.canales:
            if not canal.corriendo:
                canal.cargar_dia()
                if canal.items:
                    canal.play()

    def detener_todas(self):
        for canal in self.canales:
            if canal.corriendo:
                canal.stop()

    def medir_duraciones(self, items):
        if not self.ffprobe or not self.duracion:
            return

        def trabajo():
            ffprobe = self.ffprobe()
            if not ffprobe:
                return
            for item in items:
                item["duracion"] = self.duracion(item["path"], ffprobe) or 0

        threading.Thread(target=trabajo, daemon=True, name="lista-duraciones").start()

    # --- vista dentro de la ventana del Playout ---

    def _opciones_panel(self):
        if self.orientacion == "vertical":
            return {"minsize": 120, "height": 220, "stretch": "always"}
        return {"minsize": 230, "width": 300, "stretch": "always"}

    def embeber(self, paned, lista1=None):
        """Agrega las listas visibles como ventanas de `paned`, después de la lista 1
        (apiladas debajo o lado a lado, según la orientación guardada)."""
        self.paned = paned
        self.lista1 = lista1
        paned.configure(orient=self.orientacion)
        self._ajustar_lista1()
        estilo = ttk.Style(paned)
        estilo.configure("Lista.Treeview", background=CAMPO, fieldbackground=CAMPO, foreground="#e8edf5",
                         rowheight=24, font=("Segoe UI", 9), borderwidth=0)
        estilo.configure("Lista.Treeview.Heading", background="#1d2433", foreground=TENUE,
                         font=("Segoe UI", 8, "bold"), relief="flat")
        estilo.map("Lista.Treeview", background=[("selected", "#3b5998")], foreground=[("selected", "white")])
        for canal in self.canales:
            self.vistas[canal.numero] = VistaCanal(paned, canal, self)
            if canal.visible:
                paned.add(self.vistas[canal.numero], **self._opciones_panel())
        if not self._tick_activo:
            self._tick_activo = True
            self._tick()
        paned.after(900, self.repartir)

    def _ajustar_lista1(self):
        if self.lista1 is not None and self.paned is not None:
            try:
                self.paned.paneconfigure(self.lista1, minsize=160 if self.orientacion == "vertical" else 480)
            except tk.TclError:
                pass

    def repartir(self):
        """Reparte el espacio en partes iguales entre las ventanas visibles."""
        paned = self.paned
        if paned is None:
            return
        try:
            paneles = paned.panes()
            if len(paneles) < 2:
                return
            vertical = self.orientacion == "vertical"
            total = paned.winfo_height() if vertical else paned.winfo_width()
            if total < 50:
                return
            parte = total / len(paneles)
            for i in range(len(paneles) - 1):
                pos = int(parte * (i + 1))
                if vertical:
                    paned.sash_place(i, 1, pos)
                else:
                    paned.sash_place(i, pos, 1)
        except tk.TclError:
            pass

    def cambiar_orientacion(self):
        self.orientacion = "horizontal" if self.orientacion == "vertical" else "vertical"
        if self.paned is not None:
            self.paned.configure(orient=self.orientacion)
            self._ajustar_lista1()
            for vista in self.vistas.values():
                if str(vista) in [str(p) for p in self.paned.panes()]:
                    self.paned.paneconfigure(vista, **self._opciones_panel())
            self.paned.after_idle(self.repartir)
        self._pintar_botones()
        self.guardar()

    def crear_selector(self, padre, bg):
        """Botones LISTAS: 2 3 4 para mostrar u ocultar cada lista."""
        marco = tk.Frame(padre, bg=bg)
        tk.Label(marco, text=t("lists"), fg="#c8d3e0", bg=bg, font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 6))
        for canal in self.canales:
            boton = tk.Button(marco, text=str(canal.numero), width=3, bd=0, cursor="hand2",
                              font=("Segoe UI", 10, "bold"),
                              command=lambda n=canal.numero: self.alternar_visible(n))
            boton.pack(side="left", padx=2, ipady=3)
            self.botones[canal.numero] = boton
        self.boton_orientacion = tk.Button(marco, bd=0, cursor="hand2", font=("Segoe UI", 9, "bold"),
                                           bg="#2b3445", fg="white", activebackground="#3d4a61",
                                           activeforeground="white", padx=8,
                                           command=self.cambiar_orientacion)
        self.boton_orientacion.pack(side="left", padx=(8, 0), ipady=3)
        self._pintar_botones()
        return marco

    def _pintar_botones(self):
        if self.boton_orientacion is not None:
            # Muestra a qué modo se pasa al tocarlo.
            self.boton_orientacion.config(text=t("layout_h") if self.orientacion == "vertical" else t("layout_v"))
        for numero, boton in self.botones.items():
            color = COLORES[numero]
            visible = self.canal(numero).visible
            boton.config(bg=color if visible else "#252d3d", fg="white" if visible else color,
                         activebackground=color, activeforeground="white")

    def alternar_visible(self, numero):
        canal = self.canal(numero)
        canal.visible = not canal.visible
        vista = self.vistas.get(numero)
        if self.paned is not None and vista is not None:
            if canal.visible:
                # Se respeta el orden 2, 3, 4 después de la lista 1.
                despues = [self.vistas[n] for n in LISTAS_EXTRA if n > numero and self.canal(n).visible]
                opciones = self._opciones_panel()
                if despues:
                    opciones["before"] = despues[0]
                self.paned.add(vista, **opciones)
            else:
                self.paned.forget(vista)
            self.paned.after_idle(self.repartir)
        self._pintar_botones()
        self.guardar()

    def _tick(self):
        try:
            for vista in self.vistas.values():
                if vista.winfo_exists() and vista.canal.visible:
                    vista.tick()
        except tk.TclError:
            return
        ahora = time.time()
        if ahora - getattr(self, "_ultimo_estado", 0) >= 1:
            self._ultimo_estado = ahora
            self.escribir_estados()
        if ahora - getattr(self, "_ultima_conexion", 0) >= 3 and not getattr(self, "_revisando", False):
            self._ultima_conexion = ahora
            self._revisando = True
            threading.Thread(target=self.revisar_conexiones, daemon=True, name="listas-conexion").start()
        self.root.after(250, self._tick)

    def revisar_conexiones(self):
        """¿Responde el vMix / Engine / puente de OBS de cada lista visible? (la luz de su barra)"""
        try:
            for canal in self.canales:
                if not canal.visible:
                    continue
                antes = canal.conectado
                try:
                    canal.conectado = requests.get(canal.url_efectiva(), timeout=1.5).status_code == 200
                except Exception:
                    canal.conectado = False
                if antes is True and canal.conectado is False and canal.corriendo:
                    canal._avisar("sin_mezclador", canal.url_efectiva())
                elif antes is False and canal.conectado is True and canal.corriendo:
                    canal._avisar("mezclador_ok", canal.url_efectiva())
        finally:
            self._revisando = False

    def escribir_estados(self):
        """Agent/playout_status_lista{N}.json: lo mismo que escribe Playout de la lista 1
        (programa al aire y el siguiente), para que Titles ponga los gráficos de esa lista."""
        carpeta = self.archivo.parent / "Agent"
        for canal in self.canales:
            try:
                carpeta.mkdir(parents=True, exist_ok=True)
                datos = estado_para_titles(canal)
                destino = carpeta / f"playout_status_lista{canal.numero}.json"
                tmp = destino.with_suffix(".tmp")
                tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
                os.replace(str(tmp), str(destino))
            except (OSError, ValueError, TypeError):
                pass

    # --- arrastre interno (entre filas y entre listas) ---

    def _vista_bajo(self, x_root, y_root):
        widget = self.root.winfo_containing(x_root, y_root)
        while widget is not None:
            for vista in self.vistas.values():
                if widget is vista:
                    return vista
            widget = getattr(widget, "master", None)
        return None

    def _arrastre_presionar(self, event, vista):
        self._arrastre = None
        tabla = vista.tabla
        fila = tabla.identify_row(event.y)
        if tabla.identify_region(event.x, event.y) != "cell" or fila not in vista.iid_item:
            return None
        self._arrastre = {"x": event.x_root, "y": event.y_root, "fila": fila, "activo": False,
                          "conservar": False}
        if fila in tabla.selection() and not event.state & 0x0005:
            self._arrastre["conservar"] = True
            tabla.focus_set()
            tabla.focus(fila)
            return "break"
        return None

    def _arrastre_mover(self, event, vista):
        datos = self._arrastre
        if not datos:
            return None
        if not datos["activo"]:
            if abs(event.x_root - datos["x"]) + abs(event.y_root - datos["y"]) < 8:
                return "break"
            datos["activo"] = True
            datos["items"] = vista.seleccion()
            if not datos["items"]:
                self._arrastre = None
                return "break"
            datos["texto"] = datos["items"][0]["nombre"] if len(datos["items"]) == 1 else f"{len(datos['items'])} ítems"
            self._fantasma = tk.Toplevel(self.root)
            self._fantasma.overrideredirect(True)
            self._fantasma.attributes("-topmost", True)
            try:
                self._fantasma.attributes("-alpha", 0.9)
            except tk.TclError:
                pass
            datos["lbl"] = tk.Label(self._fantasma, bg=vista.color, fg="white", font=("Segoe UI", 10, "bold"), pady=5)
            datos["lbl"].pack()
        self._fantasma.geometry(f"+{event.x_root + 14}+{event.y_root + 12}")
        destino = self._vista_bajo(event.x_root, event.y_root)
        prefijo = "＋" if event.state & 0x0004 else "▶"
        datos["lbl"].config(text=f"  {prefijo}  {datos['texto']}  ")
        for otra in self.vistas.values():
            otra.config(highlightbackground=otra.color if otra is destino else "#252d3d")
        return "break"

    def _arrastre_soltar(self, event, vista):
        datos, self._arrastre = self._arrastre, None
        if not datos:
            return
        if not datos["activo"]:
            if datos["conservar"]:
                vista.tabla.selection_set(datos["fila"])
            return
        if self._fantasma is not None:
            self._fantasma.destroy()
            self._fantasma = None
        for otra in self.vistas.values():
            otra.config(highlightbackground="#252d3d")
            otra.firma = None
        destino = self._vista_bajo(event.x_root, event.y_root)
        if destino is None:
            return
        origen_canal, destino_canal = vista.canal, destino.canal
        items = datos["items"]
        posicion, _ = destino.posicion_en(event.y_root)
        if event.state & 0x0004:  # Ctrl: copiar
            movidos = [dict(i, error=False) for i in items]
            for copia in movidos:
                copia.pop("error", None)
            destino_canal.insertar(posicion, movidos)
        elif destino_canal is origen_canal:
            origen_canal.reubicar(items, posicion)
            movidos = items
        else:
            origen_canal.quitar_items(items)
            destino_canal.insertar(posicion, items)
            movidos = items
        self.root.after(50, lambda: destino.seleccionar_items(movidos))
