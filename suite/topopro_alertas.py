"""Avisos de las listas del Playout para el celular (los manda TopoPro Core).

Playout deja cada aviso en ProgramData\\TopoPro\\Agent\\alertas_listas.json (los últimos 40).
Core los suma a sus "alerts" mientras son recientes, así llegan al celular por el mismo
camino que ya usan los avisos de Director, sin nada nuevo del lado del teléfono.

Se apagan con "avisos_listas": false en Remote\\remote_config.json (la tilde de
VINCULAR CELULAR en Playout).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
from pathlib import Path

DATA_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro"
ALERTAS_FILE = DATA_DIR / "Agent" / "alertas_listas.json"
REMOTE_CONFIG_FILE = DATA_DIR / "Remote" / "remote_config.json"
MAXIMO = 40
VIGENCIA_SEGUNDOS = 180   # cuánto tiempo sigue apareciendo un aviso en el celular

# tipo -> (nivel, texto). {lista} es el nombre de la lista; {detalle}, lo que corresponda.
TEXTOS = {
    "stop": ("warning", "{lista}: la detuvo el operador."),
    "detenida": ("error", "{lista} se detuvo sola. {detalle}"),
    "sin_mezclador": ("error", "{lista}: se desconectó su mezclador ({detalle})."),
    "mezclador_ok": ("info", "{lista}: su mezclador volvió a conectarse."),
    "reemplazo": ("warning", "{lista}: Director reemplazó «{detalle}» (faltaba o no abría)."),
    "negro": ("error", "{lista}: faltaba «{detalle}» y salió NEGRO."),
}

_lock = threading.Lock()


def activas() -> bool:
    try:
        datos = json.loads(REMOTE_CONFIG_FILE.read_text(encoding="utf-8"))
        return datos.get("avisos_listas", True) is not False
    except Exception:
        return True


def activar(valor: bool) -> None:
    try:
        datos = json.loads(REMOTE_CONFIG_FILE.read_text(encoding="utf-8"))
        if not isinstance(datos, dict):
            datos = {}
    except Exception:
        datos = {}
    datos["avisos_listas"] = bool(valor)
    REMOTE_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporal = REMOTE_CONFIG_FILE.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporal, REMOTE_CONFIG_FILE)


def _leer() -> list[dict]:
    try:
        datos = json.loads(ALERTAS_FILE.read_text(encoding="utf-8"))
        eventos = datos.get("eventos") if isinstance(datos, dict) else None
        return [e for e in eventos if isinstance(e, dict)] if isinstance(eventos, list) else []
    except Exception:
        return []


def registrar(lista: int, nombre_lista: str, tipo: str, detalle: str = "") -> dict | None:
    if tipo not in TEXTOS or not activas():
        return None
    nivel, texto = TEXTOS[tipo]
    evento = {"hora": dt.datetime.now().isoformat(timespec="seconds"), "lista": int(lista),
              "nombre_lista": str(nombre_lista or f"LISTA {lista}"), "tipo": tipo, "nivel": nivel,
              "mensaje": " ".join(texto.format(lista=nombre_lista or f"LISTA {lista}",
                                               detalle=str(detalle or "")).split())}
    with _lock:
        eventos = (_leer() + [evento])[-MAXIMO:]
        try:
            ALERTAS_FILE.parent.mkdir(parents=True, exist_ok=True)
            temporal = ALERTAS_FILE.with_suffix(".tmp")
            temporal.write_text(json.dumps({"format": "topopro-list-alerts", "eventos": eventos,
                                            "updated_at": evento["hora"]}, ensure_ascii=False, indent=1),
                                encoding="utf-8")
            os.replace(temporal, ALERTAS_FILE)
        except OSError:
            pass
    return evento


def recientes(max_age_seconds: float = VIGENCIA_SEGUNDOS, ahora: dt.datetime | None = None) -> list[dict]:
    """Avisos de los últimos `max_age_seconds`, más nuevo primero, con el formato de "alerts" de Core."""
    if not activas():
        return []
    ahora = ahora or dt.datetime.now()
    salida = []
    for evento in reversed(_leer()):
        try:
            edad = (ahora - dt.datetime.fromisoformat(str(evento.get("hora")))).total_seconds()
        except ValueError:
            continue
        if edad < 0 or edad > max_age_seconds:
            continue
        salida.append({"level": evento.get("nivel") or "warning",
                       "code": "LIST_" + str(evento.get("tipo") or "").upper(),
                       "message": str(evento.get("mensaje") or ""), "source": "playout",
                       "list": evento.get("lista"), "time": evento.get("hora")})
    return salida
