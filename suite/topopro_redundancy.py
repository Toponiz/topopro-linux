"""TopoPro Redundancy: copias de la programación de Playout y datos de los motores.

Copias: cada una es un archivo SQLite completo (copiado con la API de backup de
SQLite, así sale consistente aunque Playout esté usando la base) más un
info.json con el resumen. Se crean a mano (botón "Crear lista de respaldo") o
solas cuando entra una programación nueva. Usar una copia reemplaza sólo la
programación (tablas playlist y excel_rutas); si la base principal está dañada
se aparta y se reemplaza el archivo entero.

Motores: principal y respaldo (vMix, OBS o TopoPro Engine) con IP y puerto. Sin
respaldo, el principal se aplica al Playout (URL de la suite o puente de OBS).
Con "Usar motor de respaldo", Playout arranca TopoPro Espejo (topopro_espejo),
la suite apunta a él y cada orden va a los dos motores.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import sqlite3
import threading
import time
import tkinter as tk
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

from topopro_widgets import ToggleSwitch, ajustar_a_pantalla

BASE_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro"
DATA_DIR = BASE_DIR / "Redundancia"
COPIAS_DIR = DATA_DIR / "Copias"
DANADAS_DIR = DATA_DIR / "Danadas"
MOTORES_FILE = DATA_DIR / "motores.json"
ESTADO_FILE = DATA_DIR / "estado.json"
ESPEJO_ESTADO_FILE = DATA_DIR / "espejo_estado.json"   # lo escribe TopoPro Espejo cada segundo
OBS_BRIDGE_CONFIG = BASE_DIR / "OBS" / "obs_bridge.json"
ESCUCHA_ESPEJO = "127.0.0.1:8100"
ESPEJO_VIGENCIA_SEGUNDOS = 5

MAX_AUTOMATICAS = 10
MAX_MANUALES = 30
TABLAS_PROGRAMACION = ("playlist", "excel_rutas")
MOTIVOS_AUTO = ("auto_schedule", "auto_excel", "auto_inicio", "antes_restaurar")

TIPOS_MOTOR = ("vMix", "OBS", "Engine")
PUERTO_POR_TIPO = {"vMix": 8088, "OBS": 4455, "Engine": 8089}   # Engine en el 8089: no choca con vMix
DIAS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")

TEXTOS = {
    "es": {
        "title": "TopoPro Redundancy", "button": "🛡 REDUNDANCIA", "button_copy": "🛡 USANDO COPIA",
        "engines": "Motores", "principal": "Principal", "backup": "Respaldo", "none": "Ninguno",
        "type": "Tipo", "ip": "IP", "port": "Puerto", "password": "Contraseña OBS",
        "test": "Probar", "save": "Guardar", "apply_principal": "Aplicar principal al Playout",
        "use_backup": "Usar motor de respaldo",
        "mirror_hint": "Con el respaldo activo, toda la suite pasa por TopoPro Espejo y cada orden va a los dos motores. Titles, Ticker y Break toman la dirección nueva al volver a abrirlos.",
        "path_from": "Carpeta en el principal", "path_to": "La misma carpeta vista desde el respaldo",
        "need_backup": "Elegí un motor de respaldo.",
        "confirm_mirror_on": "Se activa el espejo: el Playout y la suite pasan a mandar cada orden al principal ({p}) y al respaldo ({r}).\n\nSi hay algo al aire, el cambio de dirección puede notarse. ¿Activar?",
        "confirm_mirror_off": "Se apaga el espejo y el Playout vuelve a usar sólo el principal ({p}). ¿Apagar?",
        "mirror_status": "Espejo: {pares} inputs emparejados · {pendientes} órdenes en cola · {descartadas} descartadas",
        "mirror_down": "El Espejo no responde.",
        "button_ok": "🛡 ESPEJO OK", "button_backup_down": "🛡 RESPALDO CAÍDO", "button_main_down": "🛡 PRINCIPAL CAÍDO",
        "button_mirror_down": "🛡 ESPEJO SIN RESPUESTA",
        "mirror_on": "REDUNDANCIA: espejo activo · principal {p} · respaldo {r}.",
        "mirror_off": "REDUNDANCIA: espejo apagado; se usa sólo el principal.",
        "mirror_missing": "REDUNDANCIA: no se encontró TopoPro Espejo junto al Playout.",
        "mirror_log_down": "REDUNDANCIA: el Espejo no responde (registro: {path}).",
        "backup_down_log": "REDUNDANCIA: el motor de respaldo no responde; el aire sigue con el principal.",
        "backup_up_log": "REDUNDANCIA: el motor de respaldo volvió.",
        "main_down_log": "REDUNDANCIA: ¡el motor principal no responde!",
        "main_up_log": "REDUNDANCIA: el motor principal volvió.",
        "failover_auto": "Si el motor al aire se cae, pasar el aire al otro",
        "switch_air": "Pasar el aire al {motor}", "on_air": "Al aire: {motor}",
        "button_on_backup": "🛡 AL AIRE: RESPALDO",
        "air_moved_log": "REDUNDANCIA: el aire pasó al {motor}. Verificá que el switcher o el encoder tome esa salida.",
        "switch_error": "No se pudo pasar el aire: {error}",
        "confirm_switch_air": "¿Pasar el aire al {motor}?\n\nLa suite empieza a controlar ese motor. La señal física la cambia el switcher o el encoder.",
        "programming": "Programación", "create_copy": "Crear lista de respaldo",
        "use_copy": "Usar esta copia", "delete_copy": "Borrar copia", "back_main": "Volver a la principal",
        "col_date": "Fecha", "col_reason": "Motivo", "col_days": "Programas por día",
        "using_main": "Usando: programación principal",
        "using_copy": "Usando: copia del {fecha}",
        "manual": "Manual", "auto_schedule": "Schedule guardado", "auto_excel": "Excel importado",
        "auto_inicio": "Al abrir Playout", "antes_restaurar": "Antes de usar una copia",
        "ok": "Conectado", "no_answer": "Sin respuesta", "not_vmix_api": "Responde, pero no es la API de vMix",
        "obs_port_open": "OBS responde en {port}",
        "copy_created": "REDUNDANCIA: copia de la programación creada ({motivo}).",
        "copy_same": "La programación no cambió desde la última copia ({fecha}).",
        "copy_error": "REDUNDANCIA: no se pudo copiar la programación: {error}",
        "confirm_use": "¿Usar la copia del {fecha}?\n\nSe reemplaza la programación de toda la semana. La actual se guarda antes como copia, para poder volver.",
        "confirm_use_on_air": "\n\nEl motor está emitiendo: lo que está al aire sigue y la grilla se toma de la copia.",
        "confirm_delete": "¿Borrar la copia del {fecha}?",
        "confirm_apply": "Esto cambia el motor que usa el Playout ({desc}).\n\nSi hay algo al aire, el cambio se nota. ¿Aplicar?",
        "restored": "REDUNDANCIA: programación tomada de la copia del {fecha}.",
        "restored_file": "REDUNDANCIA: la base principal estaba dañada; se apartó en {path} y se usó la copia del {fecha}.",
        "back_done": "REDUNDANCIA: se volvió a la programación principal.",
        "restore_error": "REDUNDANCIA: no se pudo usar la copia: {error}",
        "db_damaged": "La programación principal no se puede leer ({error}).\n\n¿Usar la última copia buena, del {fecha}?",
        "db_damaged_no_copy": "REDUNDANCIA: la programación principal no se puede leer ({error}) y no hay copias.",
        "today_empty": "REDUNDANCIA: hoy no tiene programación; la copia del {fecha} sí tiene ({n}). Se puede usar desde 🛡 Redundancia.",
        "principal_applied": "REDUNDANCIA: motor principal = {desc}.",
        "saved": "Configuración guardada.", "select_copy": "Elegí una copia de la lista.",
        "bad_ip": "Falta la IP del motor {rol}.", "bad_port": "El puerto del motor {rol} no es válido.",
        "same_port": "El principal y el respaldo están en la misma PC con el puerto {port}. Dos motores no pueden "
                     "usar el mismo puerto: cambiá el puerto de uno (y configuralo igual en ese motor).",
    },
    "en": {
        "title": "TopoPro Redundancy", "button": "🛡 REDUNDANCY", "button_copy": "🛡 USING A COPY",
        "engines": "Engines", "principal": "Main", "backup": "Backup", "none": "None",
        "type": "Type", "ip": "IP", "port": "Port", "password": "OBS password",
        "test": "Test", "save": "Save", "apply_principal": "Apply main engine to Playout",
        "use_backup": "Use backup engine",
        "mirror_hint": "With the backup on, the whole suite goes through TopoPro Espejo and every command goes to both engines. Titles, Ticker and Break take the new address when reopened.",
        "path_from": "Folder on the main engine", "path_to": "The same folder as seen from the backup",
        "need_backup": "Pick a backup engine.",
        "confirm_mirror_on": "Mirroring turns on: Playout and the suite will send every command to the main ({p}) and the backup ({r}).\n\nIf something is on air, the address change may show. Turn on?",
        "confirm_mirror_off": "Mirroring turns off and Playout goes back to the main engine only ({p}). Turn off?",
        "mirror_status": "Mirror: {pares} inputs paired · {pendientes} commands queued · {descartadas} dropped",
        "mirror_down": "TopoPro Espejo is not answering.",
        "button_ok": "🛡 MIRROR OK", "button_backup_down": "🛡 BACKUP DOWN", "button_main_down": "🛡 MAIN DOWN",
        "button_mirror_down": "🛡 MIRROR NOT ANSWERING",
        "mirror_on": "REDUNDANCY: mirroring on · main {p} · backup {r}.",
        "mirror_off": "REDUNDANCY: mirroring off; only the main engine is used.",
        "mirror_missing": "REDUNDANCY: TopoPro Espejo was not found next to Playout.",
        "mirror_log_down": "REDUNDANCY: TopoPro Espejo is not answering (log: {path}).",
        "backup_down_log": "REDUNDANCY: the backup engine is not answering; the main keeps the air.",
        "backup_up_log": "REDUNDANCY: the backup engine is back.",
        "main_down_log": "REDUNDANCY: the main engine is not answering!",
        "main_up_log": "REDUNDANCY: the main engine is back.",
        "failover_auto": "If the on-air engine goes down, move the air to the other one",
        "switch_air": "Move the air to the {motor}", "on_air": "On air: {motor}",
        "button_on_backup": "🛡 ON AIR: BACKUP",
        "air_moved_log": "REDUNDANCY: the air moved to the {motor}. Check that the switcher or encoder takes that output.",
        "switch_error": "Could not move the air: {error}",
        "confirm_switch_air": "Move the air to the {motor}?\n\nThe suite starts controlling that engine. The physical signal is changed by the switcher or encoder.",
        "programming": "Schedule", "create_copy": "Create backup list",
        "use_copy": "Use this copy", "delete_copy": "Delete copy", "back_main": "Back to main schedule",
        "col_date": "Date", "col_reason": "Reason", "col_days": "Programs per day",
        "using_main": "Using: main schedule",
        "using_copy": "Using: copy from {fecha}",
        "manual": "Manual", "auto_schedule": "Schedule saved", "auto_excel": "Excel imported",
        "auto_inicio": "When Playout opened", "antes_restaurar": "Before using a copy",
        "ok": "Connected", "no_answer": "No answer", "not_vmix_api": "Answers, but it is not the vMix API",
        "obs_port_open": "OBS answers on {port}",
        "copy_created": "REDUNDANCY: schedule copy created ({motivo}).",
        "copy_same": "The schedule has not changed since the last copy ({fecha}).",
        "copy_error": "REDUNDANCY: could not copy the schedule: {error}",
        "confirm_use": "Use the copy from {fecha}?\n\nThe whole week's schedule is replaced. The current one is saved as a copy first, so you can go back.",
        "confirm_use_on_air": "\n\nThe engine is on air: what is playing continues and the grid is taken from the copy.",
        "confirm_delete": "Delete the copy from {fecha}?",
        "confirm_apply": "This changes the engine Playout uses ({desc}).\n\nIf something is on air, the change will show. Apply?",
        "restored": "REDUNDANCY: schedule taken from the copy from {fecha}.",
        "restored_file": "REDUNDANCY: the main database was damaged; it was moved to {path} and the copy from {fecha} was used.",
        "back_done": "REDUNDANCY: back to the main schedule.",
        "restore_error": "REDUNDANCY: could not use the copy: {error}",
        "db_damaged": "The main schedule cannot be read ({error}).\n\nUse the last good copy, from {fecha}?",
        "db_damaged_no_copy": "REDUNDANCY: the main schedule cannot be read ({error}) and there are no copies.",
        "today_empty": "REDUNDANCY: today has no schedule; the copy from {fecha} does ({n}). It can be used from 🛡 Redundancy.",
        "principal_applied": "REDUNDANCY: main engine = {desc}.",
        "saved": "Settings saved.", "select_copy": "Pick a copy from the list.",
        "bad_ip": "The {rol} engine IP is missing.", "bad_port": "The {rol} engine port is not valid.",
        "same_port": "Main and backup are on the same PC with port {port}. Two engines cannot share a port: "
                     "change the port of one (and set the same port in that engine).",
    },
    "pt": {
        "title": "TopoPro Redundancy", "button": "🛡 REDUNDÂNCIA", "button_copy": "🛡 USANDO CÓPIA",
        "engines": "Motores", "principal": "Principal", "backup": "Reserva", "none": "Nenhum",
        "type": "Tipo", "ip": "IP", "port": "Porta", "password": "Senha do OBS",
        "test": "Testar", "save": "Salvar", "apply_principal": "Aplicar principal ao Playout",
        "use_backup": "Usar motor de reserva",
        "mirror_hint": "Com a reserva ativa, toda a suíte passa pelo TopoPro Espejo e cada comando vai aos dois motores. Titles, Ticker e Break usam o novo endereço ao reabri-los.",
        "path_from": "Pasta no principal", "path_to": "A mesma pasta vista da reserva",
        "need_backup": "Escolha um motor de reserva.",
        "confirm_mirror_on": "O espelho é ativado: o Playout e a suíte passam a mandar cada comando ao principal ({p}) e à reserva ({r}).\n\nSe houver algo no ar, a mudança de endereço pode aparecer. Ativar?",
        "confirm_mirror_off": "O espelho é desligado e o Playout volta a usar só o principal ({p}). Desligar?",
        "mirror_status": "Espelho: {pares} inputs pareados · {pendientes} comandos na fila · {descartadas} descartados",
        "mirror_down": "O TopoPro Espejo não responde.",
        "button_ok": "🛡 ESPELHO OK", "button_backup_down": "🛡 RESERVA CAÍDA", "button_main_down": "🛡 PRINCIPAL CAÍDO",
        "button_mirror_down": "🛡 ESPELHO SEM RESPOSTA",
        "mirror_on": "REDUNDÂNCIA: espelho ativo · principal {p} · reserva {r}.",
        "mirror_off": "REDUNDÂNCIA: espelho desligado; usa-se só o principal.",
        "mirror_missing": "REDUNDÂNCIA: o TopoPro Espejo não foi encontrado junto ao Playout.",
        "mirror_log_down": "REDUNDÂNCIA: o TopoPro Espejo não responde (registro: {path}).",
        "backup_down_log": "REDUNDÂNCIA: o motor de reserva não responde; o ar segue com o principal.",
        "backup_up_log": "REDUNDÂNCIA: o motor de reserva voltou.",
        "main_down_log": "REDUNDÂNCIA: o motor principal não responde!",
        "main_up_log": "REDUNDÂNCIA: o motor principal voltou.",
        "failover_auto": "Se o motor no ar cair, passar o ar para o outro",
        "switch_air": "Passar o ar para o {motor}", "on_air": "No ar: {motor}",
        "button_on_backup": "🛡 NO AR: RESERVA",
        "air_moved_log": "REDUNDÂNCIA: o ar passou para o {motor}. Confira se o switcher ou o encoder pega essa saída.",
        "switch_error": "Não foi possível passar o ar: {error}",
        "confirm_switch_air": "Passar o ar para o {motor}?\n\nA suíte passa a controlar esse motor. O sinal físico é trocado pelo switcher ou pelo encoder.",
        "programming": "Programação", "create_copy": "Criar lista de reserva",
        "use_copy": "Usar esta cópia", "delete_copy": "Apagar cópia", "back_main": "Voltar à principal",
        "col_date": "Data", "col_reason": "Motivo", "col_days": "Programas por dia",
        "using_main": "Usando: programação principal",
        "using_copy": "Usando: cópia de {fecha}",
        "manual": "Manual", "auto_schedule": "Schedule salvo", "auto_excel": "Excel importado",
        "auto_inicio": "Ao abrir o Playout", "antes_restaurar": "Antes de usar uma cópia",
        "ok": "Conectado", "no_answer": "Sem resposta", "not_vmix_api": "Responde, mas não é a API do vMix",
        "obs_port_open": "OBS responde na {port}",
        "copy_created": "REDUNDÂNCIA: cópia da programação criada ({motivo}).",
        "copy_same": "A programação não mudou desde a última cópia ({fecha}).",
        "copy_error": "REDUNDÂNCIA: não foi possível copiar a programação: {error}",
        "confirm_use": "Usar a cópia de {fecha}?\n\nA programação da semana inteira é substituída. A atual é salva antes como cópia, para poder voltar.",
        "confirm_use_on_air": "\n\nO motor está no ar: o que está tocando continua e a grade vem da cópia.",
        "confirm_delete": "Apagar a cópia de {fecha}?",
        "confirm_apply": "Isto muda o motor que o Playout usa ({desc}).\n\nSe houver algo no ar, a mudança vai aparecer. Aplicar?",
        "restored": "REDUNDÂNCIA: programação tirada da cópia de {fecha}.",
        "restored_file": "REDUNDÂNCIA: a base principal estava danificada; foi movida para {path} e foi usada a cópia de {fecha}.",
        "back_done": "REDUNDÂNCIA: voltou-se à programação principal.",
        "restore_error": "REDUNDÂNCIA: não foi possível usar a cópia: {error}",
        "db_damaged": "A programação principal não pode ser lida ({error}).\n\nUsar a última cópia boa, de {fecha}?",
        "db_damaged_no_copy": "REDUNDÂNCIA: a programação principal não pode ser lida ({error}) e não há cópias.",
        "today_empty": "REDUNDÂNCIA: hoje não tem programação; a cópia de {fecha} tem ({n}). Pode ser usada em 🛡 Redundância.",
        "principal_applied": "REDUNDÂNCIA: motor principal = {desc}.",
        "saved": "Configuração salva.", "select_copy": "Escolha uma cópia da lista.",
        "bad_ip": "Falta o IP do motor {rol}.", "bad_port": "A porta do motor {rol} não é válida.",
        "same_port": "Principal e backup estão no mesmo PC com a porta {port}. Dois motores não podem usar a "
                     "mesma porta: mude a porta de um (e configure a mesma porta nesse motor).",
    },
}


def texto(lang: str, clave: str, **kwargs) -> str:
    valor = TEXTOS.get(lang, TEXTOS["es"]).get(clave) or TEXTOS["es"].get(clave, clave)
    try:
        return valor.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        return valor


def _escribir_json(path: Path, datos) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(path))


def _leer_json(path: Path, defecto):
    try:
        datos = json.loads(path.read_text(encoding="utf-8-sig"))
        return datos if isinstance(datos, type(defecto)) else defecto
    except (OSError, ValueError):
        return defecto


# ------------------------------------------------------------ copias

def resumen_db(db_path) -> dict:
    """{ok, error, filas, dias {dia: programas}, hash} de una base de Playout."""
    resumen = {"ok": False, "error": "", "filas": 0, "dias": {}, "hash": ""}
    if not Path(db_path).is_file():
        resumen["error"] = "no existe"
        return resumen
    try:
        conn = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True, timeout=5)
        try:
            chequeo = conn.execute("PRAGMA quick_check").fetchone()
            if not chequeo or str(chequeo[0]).lower() != "ok":
                resumen["error"] = str(chequeo[0] if chequeo else "quick_check")
                return resumen
            columnas = [c[1] for c in conn.execute("PRAGMA table_info(playlist)")]
            if not columnas:
                resumen["error"] = "sin tabla playlist"
                return resumen
            filas = conn.execute(f"SELECT {', '.join(columnas)} FROM playlist ORDER BY id").fetchall()
            for dia, cantidad in conn.execute(
                    "SELECT dia_semana, COUNT(*) FROM playlist WHERE parent_id = 0 OR parent_id IS NULL GROUP BY dia_semana"):
                resumen["dias"][str(dia)] = int(cantidad)
        finally:
            conn.close()
    except sqlite3.DatabaseError as exc:
        resumen["error"] = str(exc)
        return resumen
    resumen["ok"] = True
    resumen["filas"] = len(filas)
    resumen["hash"] = hashlib.sha256(json.dumps(filas, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()
    return resumen


def listar_copias() -> list[dict]:
    """Copias válidas, la más nueva primero."""
    copias = []
    if not COPIAS_DIR.is_dir():
        return copias
    for carpeta in COPIAS_DIR.iterdir():
        info = _leer_json(carpeta / "info.json", {})
        if info.get("id") == carpeta.name and (carpeta / "playout_pro.db").is_file():
            copias.append(info)
    copias.sort(key=lambda c: c.get("creada", ""), reverse=True)
    return copias


def buscar_copia(copia_id: str) -> dict | None:
    return next((c for c in listar_copias() if c.get("id") == copia_id), None)


def fecha_visible(info: dict) -> str:
    try:
        return datetime.fromisoformat(info["creada"]).strftime("%d/%m %H:%M:%S")
    except (KeyError, ValueError, TypeError):
        return str(info.get("id", ""))


def crear_copia(db_path, motivo: str = "manual", solo_si_cambio: bool = False) -> tuple[dict, bool]:
    """Copia la base completa. Devuelve (info, creada); con solo_si_cambio y la
    misma programación que la última copia devuelve esa copia y False."""
    resumen = resumen_db(db_path)
    if not resumen["ok"]:
        raise ValueError(resumen["error"] or "base ilegible")
    if solo_si_cambio:
        ultima = next(iter(listar_copias()), None)
        if ultima and ultima.get("hash") == resumen["hash"]:
            return ultima, False
    ahora = datetime.now()
    copia_id = ahora.strftime("%Y%m%d-%H%M%S")
    sufijo = 1
    while (COPIAS_DIR / copia_id).exists():
        sufijo += 1
        copia_id = f"{ahora.strftime('%Y%m%d-%H%M%S')}-{sufijo}"
    carpeta = COPIAS_DIR / copia_id
    carpeta.mkdir(parents=True)
    try:
        origen = sqlite3.connect(str(db_path), timeout=10)
        destino = sqlite3.connect(str(carpeta / "playout_pro.db"))
        try:
            origen.backup(destino)
        finally:
            destino.close()
            origen.close()
        # Con microsegundos: dos copias del mismo segundo quedan en orden para la poda.
        info = {"id": copia_id, "creada": ahora.isoformat(timespec="microseconds"), "motivo": motivo,
                "filas": resumen["filas"], "dias": resumen["dias"], "hash": resumen["hash"]}
        _escribir_json(carpeta / "info.json", info)
    except Exception:
        shutil.rmtree(carpeta, ignore_errors=True)
        raise
    podar_copias()
    return info, True


def podar_copias(max_auto: int = MAX_AUTOMATICAS, max_manual: int = MAX_MANUALES) -> None:
    """Deja las últimas automáticas y manuales; nunca borra la copia en uso ni la de volver."""
    estado = leer_estado()
    protegidas = {estado.get("copia_activa"), estado.get("volver_a")}
    auto = manual = 0
    for info in listar_copias():
        es_auto = info.get("motivo") in MOTIVOS_AUTO
        if es_auto:
            auto += 1
        else:
            manual += 1
        if info["id"] not in protegidas and (auto > max_auto if es_auto else manual > max_manual):
            shutil.rmtree(COPIAS_DIR / info["id"], ignore_errors=True)


def borrar_copia(copia_id: str) -> None:
    carpeta = COPIAS_DIR / copia_id
    if carpeta.parent == COPIAS_DIR and carpeta.is_dir():
        shutil.rmtree(carpeta)
    estado = leer_estado()
    if copia_id in (estado.get("copia_activa"), estado.get("volver_a")):
        guardar_estado({**estado, "copia_activa": None, "volver_a": None})


def _copiar_tablas(db_path, copia_db) -> None:
    """Reemplaza la programación (playlist y excel_rutas) por la de la copia,
    con las columnas que tengan en común (una copia vieja puede tener menos)."""
    conn = sqlite3.connect(str(db_path), timeout=10)
    try:
        conn.execute("ATTACH DATABASE ? AS copia", (str(copia_db),))
        conn.execute("BEGIN")
        for tabla in TABLAS_PROGRAMACION:
            destino = [c[1] for c in conn.execute(f"PRAGMA main.table_info({tabla})")]
            origen = {c[1] for c in conn.execute(f"PRAGMA copia.table_info({tabla})")}
            comunes = [c for c in destino if c in origen]
            if not destino or not comunes:
                continue
            columnas = ", ".join(comunes)
            conn.execute(f"DELETE FROM main.{tabla}")
            conn.execute(f"INSERT INTO main.{tabla} ({columnas}) SELECT {columnas} FROM copia.{tabla}")
        conn.commit()
        conn.execute("DETACH DATABASE copia")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def restaurar_copia(db_path, copia_id: str, volver: bool = False) -> dict:
    """Pone la programación de la copia en la base de Playout.

    Antes guarda la programación actual (si se puede leer) para poder volver.
    Si la base principal está dañada la aparta en Danadas y copia el archivo
    entero. Devuelve {info, danada: ruta o ""}."""
    info = buscar_copia(copia_id)
    if info is None:
        raise ValueError(f"no existe la copia {copia_id}")
    copia_db = COPIAS_DIR / copia_id / "playout_pro.db"
    if not resumen_db(copia_db)["ok"]:
        raise ValueError(f"la copia {copia_id} está dañada")
    estado = leer_estado()
    volver_a = estado.get("volver_a")
    danada = ""
    if resumen_db(db_path)["ok"]:
        if not volver and not estado.get("copia_activa"):
            previa, _ = crear_copia(db_path, "antes_restaurar", solo_si_cambio=True)
            volver_a = previa["id"]
        _copiar_tablas(db_path, copia_db)
    else:
        DANADAS_DIR.mkdir(parents=True, exist_ok=True)
        apartada = DANADAS_DIR / f"playout_pro_{datetime.now():%Y%m%d-%H%M%S}.db"
        if Path(db_path).exists():
            os.replace(str(db_path), str(apartada))
            danada = str(apartada)
        for extra in ("-wal", "-shm", "-journal"):
            try:
                os.remove(str(db_path) + extra)
            except OSError:
                pass
        origen = sqlite3.connect(str(copia_db))
        destino = sqlite3.connect(str(db_path))
        try:
            origen.backup(destino)
        finally:
            destino.close()
            origen.close()
        volver_a = None
    if volver:
        guardar_estado({**estado, "copia_activa": None, "volver_a": None})
    else:
        guardar_estado({**estado, "copia_activa": copia_id, "volver_a": volver_a,
                        "desde": datetime.now().isoformat(timespec="seconds")})
    return {"info": info, "danada": danada}


def ultima_copia_buena() -> dict | None:
    return next((c for c in listar_copias() if resumen_db(COPIAS_DIR / c["id"] / "playout_pro.db")["ok"]), None)


def leer_estado() -> dict:
    return _leer_json(ESTADO_FILE, {})


def guardar_estado(estado: dict) -> None:
    _escribir_json(ESTADO_FILE, estado)


def programacion_nueva() -> None:
    """Entró una programación nueva (Schedule o Excel): deja de contar como copia."""
    estado = leer_estado()
    if estado.get("copia_activa") or estado.get("volver_a"):
        guardar_estado({**estado, "copia_activa": None, "volver_a": None})


# ------------------------------------------------------------ motores

def motor_defecto(tipo: str = "vMix", ip: str = "127.0.0.1") -> dict:
    return {"tipo": tipo, "ip": ip, "puerto": PUERTO_POR_TIPO.get(tipo, 8088), "password": ""}


def cargar_motores() -> dict:
    datos = _leer_json(MOTORES_FILE, {})
    principal = {**motor_defecto(), **(datos.get("principal") or {})}
    respaldo = datos.get("respaldo")
    respaldo = {**motor_defecto(), **respaldo} if isinstance(respaldo, dict) else None
    rutas = [r for r in datos.get("rutas") or [] if isinstance(r, dict) and r.get("desde")]
    return {"principal": principal, "respaldo": respaldo, "usar_respaldo": bool(datos.get("usar_respaldo") and respaldo),
            "rutas": rutas, "escucha": str(datos.get("escucha") or ESCUCHA_ESPEJO),
            "failover_auto": bool(datos.get("failover_auto", True))}


def guardar_motores(config: dict) -> None:
    _escribir_json(MOTORES_FILE, config)


def url_espejo(config: dict) -> str:
    return f"http://{config.get('escucha') or ESCUCHA_ESPEJO}/api/"


def pasar_aire(config: dict, rol: str) -> dict:
    """Le pide al Espejo que el aire pase al motor `rol`; devuelve su estado."""
    url = f"http://{config.get('escucha') or ESCUCHA_ESPEJO}/espejo?activar={rol}"
    with urllib.request.urlopen(url, timeout=3) as respuesta:
        return json.loads(respuesta.read().decode("utf-8"))


def leer_estado_espejo(ahora: float | None = None) -> dict | None:
    """Lo que informa TopoPro Espejo; None si no lo actualizó hace rato (cerrado o colgado)."""
    estado = _leer_json(ESPEJO_ESTADO_FILE, {})
    if not estado or (ahora or time.time()) - float(estado.get("actualizado") or 0) > ESPEJO_VIGENCIA_SEGUNDOS:
        return None
    return estado


def procesos_espejo() -> list[int]:
    """pid del último Espejo y de sus puentes de OBS (para cerrarlos), y olvida el estado."""
    estado = _leer_json(ESPEJO_ESTADO_FILE, {})
    pids = [estado.get("pid")] + list(estado.get("puentes") or [])
    try:
        ESPEJO_ESTADO_FILE.unlink()
    except OSError:
        pass
    return [int(p) for p in pids if str(p or "").isdigit()]


def url_api(motor: dict) -> str:
    return f"http://{motor['ip']}:{int(motor['puerto'])}/api/"


def descripcion(motor: dict) -> str:
    return f"{motor['tipo']} {motor['ip']}:{motor['puerto']}"


def validar_motor(motor: dict) -> str:
    """'' si está bien, o la clave de texto del error."""
    if not str(motor.get("ip") or "").strip():
        return "bad_ip"
    try:
        if not 0 < int(motor.get("puerto")) < 65536:
            return "bad_port"
    except (TypeError, ValueError):
        return "bad_port"
    return ""


IPS_LOCALES = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}


def misma_direccion(a: dict | None, b: dict | None) -> bool:
    """True si los dos motores apuntan a la misma PC y al mismo puerto (no pueden convivir)."""
    if not a or not b:
        return False
    ip_a, ip_b = str(a.get("ip") or "").strip().lower(), str(b.get("ip") or "").strip().lower()
    misma_pc = ip_a == ip_b or (ip_a in IPS_LOCALES and ip_b in IPS_LOCALES)
    return misma_pc and str(a.get("puerto")) == str(b.get("puerto"))


def probar_motor(motor: dict, lang: str = "es", timeout: float = 2) -> tuple[bool, str]:
    """vMix y Engine: piden el XML de estado de la API. OBS: abre el puerto de obs-websocket."""
    if motor["tipo"] == "OBS":
        try:
            with socket.create_connection((motor["ip"], int(motor["puerto"])), timeout=timeout):
                return True, texto(lang, "obs_port_open", port=motor["puerto"])
        except OSError:
            return False, texto(lang, "no_answer")
    try:
        with urllib.request.urlopen(url_api(motor), timeout=timeout) as respuesta:
            raiz = ET.fromstring(respuesta.read())
    except (OSError, ValueError):
        return False, texto(lang, "no_answer")
    except ET.ParseError:
        return False, texto(lang, "not_vmix_api")
    # vMix y el puente de OBS contestan <vmix>; TopoPro Engine, <topopro> con el mismo contenido.
    if raiz.tag not in ("vmix", "topopro"):
        return False, texto(lang, "not_vmix_api")
    edicion, version = (raiz.findtext("edition") or "").strip(), (raiz.findtext("version") or "").strip()
    nombre = version if edicion and edicion in version else " ".join(p for p in (edicion, version) if p)
    return True, f"{texto(lang, 'ok')} · {nombre}" if nombre else texto(lang, "ok")


def configurar_puente_obs(motor: dict) -> None:
    """Apunta TopoPro OBS Bridge al OBS del motor, sin tocar el resto de su configuración."""
    datos = _leer_json(OBS_BRIDGE_CONFIG, {})
    datos["obs_host"] = motor["ip"]
    datos["obs_port"] = int(motor["puerto"])
    if motor.get("password"):
        datos["obs_password"] = motor["password"]
    _escribir_json(OBS_BRIDGE_CONFIG, datos)


# ------------------------------------------------------------ ventana

FONDO, PANEL, CAMPO, TEXTO_CLARO, TEXTO_SUAVE = "#171e26", "#1f2833", "#111820", "#eef3f7", "#9fb0c2"
VERDE, ROJO, GRIS, AMBAR = "#2ecc71", "#ff5252", "#6c7a89", "#f39c12"


class VentanaRedundancia(tk.Toplevel):
    """Ventana TopoPro Redundancy. `playout` es la app de Playout: de ella se usa
    aplicar_motor_principal, activar_espejo, desactivar_espejo,
    usar_copia_programacion, copia_manual_programacion y actualizar_boton_redundancia."""

    def __init__(self, parent, playout, db_path, lang="es"):
        super().__init__(parent)
        self.playout, self.db_path, self.lang = playout, db_path, lang
        self.t = lambda clave, **kw: texto(lang, clave, **kw)
        self.title(self.t("title"))
        self.configure(bg=FONDO)
        ajustar_a_pantalla(self, 1000, 680, 760, 520)
        self.transient(parent)
        config = cargar_motores()
        self.filas_motor = {}
        self._armar_motores(config)
        self._armar_programacion()
        self.refrescar_copias()

    # --- motores
    def _armar_motores(self, config):
        marco = tk.LabelFrame(self, text=f"  {self.t('engines')}  ", bg=PANEL, fg=TEXTO_CLARO,
                              font=("Segoe UI", 11, "bold"), bd=1, relief="solid", padx=12, pady=10)
        marco.pack(fill="x", padx=14, pady=(14, 8))
        for col, clave in enumerate(("", "type", "ip", "port", "password", "", "")):
            tk.Label(marco, text=self.t(clave) if clave else "", bg=PANEL, fg=TEXTO_SUAVE,
                     font=("Segoe UI", 9)).grid(row=0, column=col, sticky="w", padx=4)
        self._fila_motor(marco, 1, "principal", config["principal"], permite_ninguno=False)
        self._fila_motor(marco, 2, "respaldo", config["respaldo"], permite_ninguno=True)

        # Una regla de rutas: la carpeta de videos del principal, vista desde la PC del respaldo.
        rutas = tk.Frame(marco, bg=PANEL)
        rutas.grid(row=3, column=0, columnspan=8, sticky="we", pady=(8, 0))
        regla = (config.get("rutas") or [{}])[0]
        estilo = {"bg": CAMPO, "fg": TEXTO_CLARO, "insertbackground": TEXTO_CLARO, "bd": 0}
        tk.Label(rutas, text=self.t("path_from"), bg=PANEL, fg=TEXTO_SUAVE, font=("Segoe UI", 9)).pack(side="left")
        self.entry_ruta_desde = tk.Entry(rutas, width=22, **estilo)
        self.entry_ruta_desde.insert(0, regla.get("desde", ""))
        self.entry_ruta_desde.pack(side="left", padx=6, ipady=3)
        tk.Label(rutas, text="→  " + self.t("path_to"), bg=PANEL, fg=TEXTO_SUAVE, font=("Segoe UI", 9)).pack(side="left")
        self.entry_ruta_hacia = tk.Entry(rutas, width=26, **estilo)
        self.entry_ruta_hacia.insert(0, regla.get("hacia", ""))
        self.entry_ruta_hacia.pack(side="left", padx=6, ipady=3)

        fila = tk.Frame(marco, bg=PANEL)
        fila.grid(row=4, column=0, columnspan=8, sticky="we", pady=(10, 0))
        tk.Label(fila, text=self.t("use_backup"), bg=PANEL, fg=TEXTO_CLARO,
                 font=("Segoe UI", 10, "bold")).pack(side="left")
        self.switch_respaldo = ToggleSwitch(fila, value=config["usar_respaldo"], command=self.al_cambiar_respaldo, bg=PANEL)
        self.switch_respaldo.pack(side="left", padx=8)
        self.lbl_espejo = tk.Label(fila, text="", bg=PANEL, fg=TEXTO_SUAVE, font=("Segoe UI", 9))
        self.lbl_espejo.pack(side="left", padx=6)
        tk.Button(fila, text=self.t("save"), bg="#24303c", fg="white", bd=0, padx=14, pady=6,
                  command=self.guardar).pack(side="right", padx=(6, 0))
        tk.Button(fila, text=self.t("apply_principal"), bg="#3b5998", fg="white", bd=0, padx=14, pady=6,
                  command=self.aplicar_principal).pack(side="right")
        aire = tk.Frame(marco, bg=PANEL)
        aire.grid(row=5, column=0, columnspan=8, sticky="we", pady=(8, 0))
        self.var_failover = tk.BooleanVar(value=config.get("failover_auto", True))
        tk.Checkbutton(aire, text=self.t("failover_auto"), variable=self.var_failover, command=self.al_cambiar_failover,
                       bg=PANEL, fg=TEXTO_CLARO, selectcolor=CAMPO, activebackground=PANEL,
                       activeforeground=TEXTO_CLARO).pack(side="left")
        self.btn_pasar_aire = tk.Button(aire, text="", bg="#8e44ad", fg="white", bd=0, padx=14, pady=6,
                                        command=self.pasar_aire)
        self.lbl_aire = tk.Label(aire, text="", bg=PANEL, fg=TEXTO_CLARO, font=("Segoe UI", 10, "bold"))
        self.lbl_aire.pack(side="right", padx=(10, 0))
        self.activo_espejo = None
        tk.Label(marco, text=self.t("mirror_hint"), bg=PANEL, fg=TEXTO_SUAVE, font=("Segoe UI", 9),
                 wraplength=900, justify="left").grid(row=6, column=0, columnspan=8, sticky="w", pady=(6, 0))
        self.after(500, self.refrescar_espejo)

    def _fila_motor(self, marco, fila, rol, motor, permite_ninguno):
        tk.Label(marco, text=self.t("principal" if rol == "principal" else "backup"), bg=PANEL,
                 fg=TEXTO_CLARO, font=("Segoe UI", 10, "bold"), width=10, anchor="w").grid(row=fila, column=0, sticky="w")
        opciones = list(TIPOS_MOTOR) + ([self.t("none")] if permite_ninguno else [])
        tipo = ttk.Combobox(marco, values=opciones, state="readonly", width=9)
        tipo.set(motor["tipo"] if motor else self.t("none"))
        estilo = {"bg": CAMPO, "fg": TEXTO_CLARO, "insertbackground": TEXTO_CLARO, "bd": 0,
                  "disabledbackground": PANEL, "disabledforeground": GRIS}
        ip = tk.Entry(marco, width=16, **estilo)
        puerto = tk.Entry(marco, width=7, **estilo)
        password = tk.Entry(marco, width=14, show="•", **estilo)
        base = motor or motor_defecto()
        ip.insert(0, base["ip"])
        puerto.insert(0, str(base["puerto"]))
        password.insert(0, base.get("password") or "")
        luz = tk.Label(marco, text="●", bg=PANEL, fg=GRIS, font=("Arial", 13))
        estado = tk.Label(marco, text="", bg=PANEL, fg=TEXTO_SUAVE, font=("Segoe UI", 9), width=36, anchor="w")
        probar = tk.Button(marco, text=self.t("test"), bg="#24303c", fg="white", bd=0, padx=10, pady=4,
                           command=lambda: self.probar(rol))
        for col, widget in enumerate((tipo, ip, puerto, password, probar)):
            widget.grid(row=fila, column=col + 1, padx=4, pady=5, sticky="w", ipady=3 if isinstance(widget, tk.Entry) else 0)
        luz.grid(row=fila, column=6, padx=(6, 0))
        estado.grid(row=fila, column=7, sticky="w")
        self.filas_motor[rol] = {"tipo": tipo, "ip": ip, "puerto": puerto, "password": password,
                                 "luz": luz, "estado": estado}

        def al_cambiar_tipo(_e=None):
            elegido = tipo.get()
            habilitado = elegido in TIPOS_MOTOR
            for widget in (ip, puerto, probar):
                widget.configure(state="normal" if habilitado else "disabled")
            password.configure(state="normal" if elegido == "OBS" else "disabled")
            if habilitado:
                # Puerto de fábrica del tipo (vMix 8088, Engine 8089): si el otro motor ya lo usa en esta PC, el siguiente
                otro = self._leer_motor("respaldo" if rol == "principal" else "principal")
                sugerido = PUERTO_POR_TIPO[elegido]
                while misma_direccion({"ip": ip.get(), "puerto": sugerido}, otro):
                    sugerido += 1
                puerto.delete(0, "end")
                puerto.insert(0, str(sugerido))
        tipo.bind("<<ComboboxSelected>>", al_cambiar_tipo)
        password.configure(state="normal" if tipo.get() == "OBS" else "disabled")
        if tipo.get() not in TIPOS_MOTOR:
            for widget in (ip, puerto, probar):
                widget.configure(state="disabled")

    def _leer_motor(self, rol):
        fila = self.filas_motor[rol]
        if fila["tipo"].get() not in TIPOS_MOTOR:
            return None
        try:
            puerto = int(fila["puerto"].get().strip())
        except ValueError:
            puerto = 0
        return {"tipo": fila["tipo"].get(), "ip": fila["ip"].get().strip(), "puerto": puerto,
                "password": fila["password"].get()}

    def _validar(self, rol, motor):
        error = validar_motor(motor)
        if error:
            messagebox.showwarning(self.t("title"), self.t(error, rol=self.t("principal" if rol == "principal" else "backup")),
                                   parent=self)
        return not error

    def probar(self, rol):
        motor = self._leer_motor(rol)
        if not motor or not self._validar(rol, motor):
            return
        fila = self.filas_motor[rol]
        fila["luz"].configure(fg=AMBAR)
        fila["estado"].configure(text="…")

        def trabajo():
            ok, detalle = probar_motor(motor, self.lang)
            try:
                self.after(0, lambda: (fila["luz"].configure(fg=VERDE if ok else ROJO),
                                       fila["estado"].configure(text=detalle)))
            except tk.TclError:
                pass  # ventana cerrada
        threading.Thread(target=trabajo, daemon=True).start()

    def guardar(self, avisar=True, usar_respaldo=None):
        principal = self._leer_motor("principal")
        respaldo = self._leer_motor("respaldo")
        if not self._validar("principal", principal) or (respaldo and not self._validar("respaldo", respaldo)):
            return None
        if misma_direccion(principal, respaldo):
            messagebox.showwarning(self.t("title"), self.t("same_port", port=principal["puerto"]), parent=self)
            return None
        desde, hacia = self.entry_ruta_desde.get().strip(), self.entry_ruta_hacia.get().strip()
        anterior = cargar_motores()
        if usar_respaldo is None:
            usar_respaldo = anterior["usar_respaldo"]
        config = {"principal": principal, "respaldo": respaldo, "usar_respaldo": bool(usar_respaldo and respaldo),
                  "rutas": [{"desde": desde, "hacia": hacia}] if desde and hacia else [],
                  "escucha": anterior["escucha"], "failover_auto": bool(self.var_failover.get())}
        guardar_motores(config)
        if avisar:
            messagebox.showinfo(self.t("title"), self.t("saved"), parent=self)
        return config

    def aplicar_principal(self):
        config = self.guardar(avisar=False)
        if not config:
            return
        principal = config["principal"]
        if messagebox.askyesno(self.t("title"), self.t("confirm_apply", desc=descripcion(principal)), parent=self):
            if config["usar_respaldo"]:
                self.playout.activar_espejo(config)  # reinicia el Espejo con los motores nuevos
            else:
                self.playout.aplicar_motor_principal(principal)

    def al_cambiar_respaldo(self, activo):
        if activo and self._leer_motor("respaldo") is None:
            self.switch_respaldo.set(False)
            messagebox.showwarning(self.t("title"), self.t("need_backup"), parent=self)
            return
        principal, respaldo = self._leer_motor("principal"), self._leer_motor("respaldo")
        pregunta = (self.t("confirm_mirror_on", p=descripcion(principal), r=descripcion(respaldo)) if activo
                    else self.t("confirm_mirror_off", p=descripcion(principal)))
        if not messagebox.askyesno(self.t("title"), pregunta, parent=self):
            self.switch_respaldo.set(not activo)
            return
        config = self.guardar(avisar=False, usar_respaldo=activo)
        if config is None:
            self.switch_respaldo.set(not activo)
            return
        if activo:
            self.playout.activar_espejo(config)
        else:
            self.playout.desactivar_espejo(config)

    def al_cambiar_failover(self):
        """Se guarda y, si el Espejo está corriendo, se le avisa sin reiniciarlo (no cambia el aire)."""
        config = self.guardar(avisar=False)
        if config and self.switch_respaldo.get():
            try:
                url = f"http://{config['escucha']}/espejo?failover_auto={int(config['failover_auto'])}"
                urllib.request.urlopen(url, timeout=3).close()
            except OSError:
                pass  # lo toma al próximo arranque

    def pasar_aire(self):
        if not self.activo_espejo:
            return
        destino = "respaldo" if self.activo_espejo == "principal" else "principal"
        nombre = self.t("backup" if destino == "respaldo" else "principal").lower()
        if not messagebox.askyesno(self.t("title"), self.t("confirm_switch_air", motor=nombre), parent=self):
            return
        try:
            pasar_aire(cargar_motores(), destino)
        except (OSError, ValueError) as exc:
            messagebox.showerror(self.t("title"), self.t("switch_error", error=exc), parent=self)

    def refrescar_espejo(self):
        """Con el espejo activo, las luces muestran lo que informa el Espejo."""
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        estado = leer_estado_espejo() if self.switch_respaldo.get() else None
        self.activo_espejo = (estado or {}).get("activo")
        if self.activo_espejo:
            otro = "respaldo" if self.activo_espejo == "principal" else "principal"
            nombre = lambda rol: self.t("backup" if rol == "respaldo" else "principal").lower()
            self.lbl_aire.configure(text=self.t("on_air", motor=nombre(self.activo_espejo).upper()),
                                    fg=VERDE if self.activo_espejo == "principal" else AMBAR)
            self.btn_pasar_aire.configure(text=self.t("switch_air", motor=nombre(otro)))
            if not self.btn_pasar_aire.winfo_ismapped():
                self.btn_pasar_aire.pack(side="right", before=self.lbl_aire)
        else:
            self.lbl_aire.configure(text="")
            self.btn_pasar_aire.pack_forget()
        if self.switch_respaldo.get():
            if estado is None:
                self.lbl_espejo.configure(text=self.t("mirror_down"), fg=ROJO)
            else:
                self.lbl_espejo.configure(text=self.t("mirror_status", pares=estado.get("pares", 0),
                                                      pendientes=estado.get("pendientes", 0),
                                                      descartadas=estado.get("descartadas", 0)), fg=TEXTO_SUAVE)
            for rol in ("principal", "respaldo"):
                motor = (estado or {}).get(rol) or {}
                fila = self.filas_motor[rol]
                fila["luz"].configure(fg=VERDE if motor.get("ok") else ROJO)
                fila["estado"].configure(text=self.t("ok") if motor.get("ok") else (motor.get("detalle") or self.t("no_answer"))[:40])
        else:
            self.lbl_espejo.configure(text="")
        self.after(1000, self.refrescar_espejo)

    # --- programación
    def _armar_programacion(self):
        marco = tk.LabelFrame(self, text=f"  {self.t('programming')}  ", bg=PANEL, fg=TEXTO_CLARO,
                              font=("Segoe UI", 11, "bold"), bd=1, relief="solid", padx=12, pady=10)
        marco.pack(fill="both", expand=True, padx=14, pady=(6, 14))
        arriba = tk.Frame(marco, bg=PANEL)
        arriba.pack(fill="x")
        self.lbl_uso = tk.Label(arriba, text="", bg=PANEL, fg=TEXTO_CLARO, font=("Segoe UI", 10, "bold"))
        self.lbl_uso.pack(side="left")
        self.btn_volver = tk.Button(arriba, text=self.t("back_main"), bg=AMBAR, fg="#101419", bd=0, padx=12, pady=5,
                                    command=self.volver_principal)
        tk.Button(arriba, text=self.t("create_copy"), bg="#16a085", fg="white", bd=0, padx=14, pady=6,
                  font=("Segoe UI", 10, "bold"), command=self.crear).pack(side="right")

        self.tabla = ttk.Treeview(marco, columns=("fecha", "motivo", "dias"), show="headings", height=8)
        for col, clave, ancho in (("fecha", "col_date", 130), ("motivo", "col_reason", 190), ("dias", "col_days", 400)):
            self.tabla.heading(col, text=self.t(clave))
            self.tabla.column(col, width=ancho, anchor="w", stretch=col == "dias")
        self.tabla.pack(fill="both", expand=True, pady=10)
        self.tabla.bind("<Double-1>", lambda _e: self.usar())

        abajo = tk.Frame(marco, bg=PANEL)
        abajo.pack(fill="x")
        tk.Button(abajo, text=self.t("use_copy"), bg="#3b5998", fg="white", bd=0, padx=14, pady=6,
                  command=self.usar).pack(side="left")
        tk.Button(abajo, text=self.t("delete_copy"), bg="#b21f1f", fg="white", bd=0, padx=14, pady=6,
                  command=self.borrar).pack(side="left", padx=8)

    def refrescar_copias(self):
        self.tabla.delete(*self.tabla.get_children())
        estado = leer_estado()
        activa = estado.get("copia_activa")
        for info in listar_copias():
            dias = info.get("dias") or {}
            resumen = " · ".join(f"{dia[:2]} {dias[dia]}" for dia in DIAS if dias.get(dia))
            marca = "▶ " if info["id"] == activa else ""
            self.tabla.insert("", "end", iid=info["id"],
                              values=(marca + fecha_visible(info), self.t(info.get("motivo", "manual")), resumen or "—"))
        info_activa = buscar_copia(activa) if activa else None
        if info_activa:
            self.lbl_uso.configure(text=self.t("using_copy", fecha=fecha_visible(info_activa)), fg=AMBAR)
            if estado.get("volver_a"):
                self.btn_volver.pack(side="left", padx=12)
        else:
            self.lbl_uso.configure(text=self.t("using_main"), fg=VERDE)
            self.btn_volver.pack_forget()

    def _seleccion(self):
        seleccion = self.tabla.selection()
        if not seleccion:
            messagebox.showinfo(self.t("title"), self.t("select_copy"), parent=self)
            return None
        return buscar_copia(seleccion[0])

    def crear(self):
        self.playout.copia_manual_programacion(parent=self)
        self.refrescar_copias()

    def usar(self):
        info = self._seleccion()
        if not info:
            return
        mensaje = self.t("confirm_use", fecha=fecha_visible(info))
        if getattr(self.playout, "motor_encendido", False):
            mensaje += self.t("confirm_use_on_air")
        if messagebox.askyesno(self.t("title"), mensaje, parent=self):
            self.playout.usar_copia_programacion(info["id"], parent=self)
            self.refrescar_copias()

    def volver_principal(self):
        volver_a = leer_estado().get("volver_a")
        if volver_a:
            self.playout.usar_copia_programacion(volver_a, parent=self, volver=True)
            self.refrescar_copias()

    def borrar(self):
        info = self._seleccion()
        if info and messagebox.askyesno(self.t("title"), self.t("confirm_delete", fecha=fecha_visible(info)), parent=self):
            borrar_copia(info["id"])
            self.refrescar_copias()
            self.playout.actualizar_boton_redundancia()
