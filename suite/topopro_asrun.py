"""Registro de emisión (as-run) de las 4 listas de TopoPro Playout y de TopoPro Break.

Cada cosa que sale al aire deja una línea en
ProgramData\\TopoPro\\reportes\\emision\\AAAA-MM-DD.jsonl, una por día:
  - "inicio": salió al aire (lista, nombre, tipo, ruta, duración de grilla, cómo salió).
  - "fin": dejó el aire (cuánto estuvo de verdad y por qué: terminó, lo saltaron o se detuvo la lista).
  - "no_salio": le tocaba salir y no salió (archivo que no cargó y nadie lo reemplazó).
  - "puntual": algo que sale completo de una vez (tandas manuales y TopoPro Break).
El "fin" se escribe en el archivo del día en que empezó, así un programa que cruza la
medianoche queda entero. leer() junta todo en una fila por salida, que es lo que muestra
la ventana INFORMES y lo que va al PDF.

Escriben varios procesos (Playout y Break): cada línea va en una sola escritura.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
import time
from pathlib import Path

DATA_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro"
EMISION_DIR = DATA_DIR / "reportes" / "emision"

# Cómo salió (lo que se ve en el informe).
COMPLETO = "COMPLETO"
CORTADO = "CORTADO"
REEMPLAZADO = "REEMPLAZADO"
NO_SALIO = "NO_SALIO"
AL_AIRE = "AL_AIRE"
SIN_CIERRE = "SIN_CIERRE"

# Cómo entró al aire (al_aire).
OK = "OK"
REEMPLAZO = "REEMPLAZO"      # Director lo cubrió con relleno
NEGRO = "NEGRO"              # faltaba el archivo y salió negro (lista 1)

# Por qué dejó el aire (cerrar).
FIN = "fin"
SALTADO = "saltado"
DETENIDO = "detenido"

_lock = threading.Lock()
_abiertos: dict[int, dict] = {}      # lista -> salida al aire sin cerrar (de este proceso)
_contador = 0


def archivo_del_dia(fecha: dt.date) -> Path:
    return EMISION_DIR / f"{fecha:%Y-%m-%d}.jsonl"


def _escribir(fecha: dt.date, datos: dict) -> None:
    try:
        EMISION_DIR.mkdir(parents=True, exist_ok=True)
        linea = json.dumps(datos, ensure_ascii=False, separators=(",", ":")) + "\n"
        with open(archivo_del_dia(fecha), "a", encoding="utf-8") as fh:
            fh.write(linea)
    except OSError:
        pass   # el registro nunca puede frenar la emisión


def _uid(lista) -> str:
    global _contador
    _contador += 1
    return f"{os.getpid()}-{lista}-{time.time_ns()}-{_contador}"


def _datos_item(item: dict | None) -> dict:
    item = item or {}
    try:
        duracion = max(0, int(float(item.get("duracion") or 0)))
    except (TypeError, ValueError):
        duracion = 0
    tipo = str(item.get("tipo") or "").upper() or "PELICULA"
    return {"nombre": str(item.get("nombre") or os.path.basename(str(item.get("path") or "")) or "?"),
            "tipo": tipo, "path": str(item.get("path") or ""), "programado": duracion,
            "hora_grilla": str(item.get("hora_inicio") or "").strip()}


def al_aire(lista: int, item: dict, estado: str = OK, tarde: int = 0, origen: str = "programacion") -> str:
    """`item` salió al aire en `lista`. Cierra lo que esa lista tenía al aire (como terminado)."""
    cerrar(lista, FIN)
    ahora = dt.datetime.now()
    uid = _uid(lista)
    registro = {"ev": "inicio", "uid": uid, "lista": int(lista), "fecha": ahora.strftime("%Y-%m-%d"),
                "hora": ahora.strftime("%H:%M:%S"), "estado": estado, "tarde": max(0, int(tarde or 0)),
                "origen": origen, **_datos_item(item)}
    with _lock:
        _abiertos[int(lista)] = {"uid": uid, "fecha": ahora.date(), "t0": time.monotonic()}
    _escribir(ahora.date(), registro)
    return uid


def cerrar(lista: int, motivo: str = FIN) -> None:
    """Lo que `lista` tenía al aire dejó el aire. Sin nada abierto, no hace nada."""
    with _lock:
        abierto = _abiertos.pop(int(lista), None)
    if not abierto:
        return
    real = max(0, int(round(time.monotonic() - abierto["t0"])))
    _escribir(abierto["fecha"], {"ev": "fin", "uid": abierto["uid"], "real": real, "motivo": motivo,
                                 "hora_fin": dt.datetime.now().strftime("%H:%M:%S")})


def no_salio(lista: int, item: dict, motivo: str = "") -> None:
    ahora = dt.datetime.now()
    _escribir(ahora.date(), {"ev": "no_salio", "uid": _uid(lista), "lista": int(lista),
                             "fecha": ahora.strftime("%Y-%m-%d"), "hora": ahora.strftime("%H:%M:%S"),
                             "motivo": motivo, "origen": "programacion", **_datos_item(item)})


def puntual(lista: int, nombre: str, tipo: str, duracion, path: str = "", origen: str = "manual") -> None:
    """Algo que sale entero de una vez (un aviso de una tanda manual o de TopoPro Break)."""
    ahora = dt.datetime.now()
    datos = _datos_item({"nombre": nombre, "tipo": tipo, "path": path, "duracion": duracion})
    _escribir(ahora.date(), {"ev": "puntual", "uid": _uid(lista), "lista": int(lista),
                             "fecha": ahora.strftime("%Y-%m-%d"), "hora": ahora.strftime("%H:%M:%S"),
                             "estado": OK, "origen": origen, "real": datos["programado"], **datos})


def abiertos() -> set[str]:
    with _lock:
        return {a["uid"] for a in _abiertos.values()}


# ---------------------------------------------------------------- lectura

def _lineas(fecha: dt.date):
    try:
        with open(archivo_del_dia(fecha), "r", encoding="utf-8") as fh:
            for linea in fh:
                linea = linea.strip()
                if not linea:
                    continue
                try:
                    yield json.loads(linea)
                except ValueError:
                    continue   # una línea a medio escribir (se cortó la luz): se ignora
    except OSError:
        return


def leer(desde: dt.date, hasta: dt.date, listas=None, solo_publicidad=False, texto="") -> list[dict]:
    """Una fila por salida, de `desde` a `hasta` (inclusive), en orden de hora."""
    if hasta < desde:
        desde, hasta = hasta, desde
    al_aire_ahora = abiertos()
    filas = []
    dia = desde
    while dia <= hasta:
        inicios, fines = {}, {}
        for reg in _lineas(dia):
            ev = reg.get("ev")
            if ev == "fin":
                fines[reg.get("uid")] = reg
            elif ev in ("inicio", "no_salio", "puntual"):
                inicios[reg.get("uid")] = reg
        for uid, reg in inicios.items():
            fila = {k: reg.get(k) for k in ("lista", "fecha", "hora", "nombre", "tipo", "path", "programado",
                                           "hora_grilla", "origen", "tarde")}
            fila["uid"] = uid
            fila["carpeta"] = os.path.basename(os.path.dirname(str(reg.get("path") or "")))
            fila["tarde"] = int(fila.get("tarde") or 0)
            fila["programado"] = int(fila.get("programado") or 0)
            fila["motivo"] = ""
            ev = reg.get("ev")
            if ev == "no_salio":
                fila.update(estado=NO_SALIO, real=0, motivo=str(reg.get("motivo") or ""))
            elif ev == "puntual":
                fila.update(estado=COMPLETO, real=int(reg.get("real") or 0))
            else:
                fin = fines.get(uid)
                entrada = reg.get("estado")
                if entrada == NEGRO:
                    fila.update(estado=NO_SALIO, real=0, motivo="archivo_faltante")
                elif fin is None:
                    fila.update(estado=AL_AIRE if uid in al_aire_ahora else SIN_CIERRE, real=None)
                else:
                    fila["real"] = int(fin.get("real") or 0)
                    motivo = fin.get("motivo")
                    if entrada == REEMPLAZO:
                        fila.update(estado=REEMPLAZADO, motivo="reemplazado_director")
                    elif motivo == SALTADO:
                        fila.update(estado=CORTADO, motivo="saltado")
                    elif motivo == DETENIDO:
                        fila.update(estado=CORTADO, motivo="detenido")
                    else:
                        fila["estado"] = COMPLETO
                if entrada == REEMPLAZO and fin is None:
                    fila["motivo"] = "reemplazado_director"
            filas.append(fila)
        dia += dt.timedelta(days=1)
    if listas:
        listas = {int(n) for n in listas}
        filas = [f for f in filas if int(f.get("lista") or 0) in listas]
    if solo_publicidad:
        filas = [f for f in filas if str(f.get("tipo") or "").upper() == "TANDA"]
    texto = str(texto or "").strip().lower()
    if texto:
        filas = [f for f in filas if texto in str(f.get("nombre") or "").lower()
                 or texto in str(f.get("carpeta") or "").lower() or texto in str(f.get("path") or "").lower()]
    filas.sort(key=lambda f: (str(f.get("fecha") or ""), str(f.get("hora") or ""), int(f.get("lista") or 0)))
    return filas


def salio(fila: dict) -> bool:
    """¿Cuenta como salida al aire? (lo que no salió o salió con relleno de Director, no)."""
    return fila.get("estado") in (COMPLETO, CORTADO, AL_AIRE, SIN_CIERRE)


def totales(filas: list[dict]) -> list[dict]:
    """Por nombre (y lista): salidas, segundos al aire y cuántas veces no salió o se reemplazó."""
    grupos: dict[tuple, dict] = {}
    for fila in filas:
        clave = (str(fila.get("nombre") or ""), int(fila.get("lista") or 0))
        g = grupos.setdefault(clave, {"nombre": clave[0], "lista": clave[1], "tipo": fila.get("tipo"),
                                      "carpeta": fila.get("carpeta") or "", "salidas": 0, "segundos": 0,
                                      "no_salio": 0, "reemplazado": 0, "cortado": 0})
        if salio(fila):
            g["salidas"] += 1
            real = fila.get("real")
            g["segundos"] += int(real if real is not None else fila.get("programado") or 0)
            if fila.get("estado") == CORTADO:
                g["cortado"] += 1
        elif fila.get("estado") == REEMPLAZADO:
            g["reemplazado"] += 1
        else:
            g["no_salio"] += 1
    return sorted(grupos.values(), key=lambda g: (g["lista"], -g["salidas"], g["nombre"].lower()))


def hms(segundos) -> str:
    if segundos is None:
        return "—"
    segundos = max(0, int(segundos))
    return f"{segundos // 3600:02d}:{segundos % 3600 // 60:02d}:{segundos % 60:02d}"
