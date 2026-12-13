"""Reemplazo de archivos que faltan o no se pueden abrir, para las 4 listas.

Cuando un archivo programado no está (o vMix / Engine / OBS no lo pueden
abrir), la lista le pide a TopoPro Director videos de la carpeta de relleno
para cubrir esa misma duración, así el resto de la grilla sigue en horario.

Director sólo elige QUÉ pasar (rutas locales de su carpeta); la lista lo carga
y lo pone al aire con su propio cliente. Por eso la conversión D:\\ ↔
\\\\IP\\compartida la sigue haciendo la lista (ruta_para según dónde esté su
mezclador), igual que con los archivos de la grilla.

Pedido y respuesta van por archivos en %PROGRAMDATA%\\TopoPro\\Director:
relleno_solicitud_listaN.json (lo escribe la lista) y
relleno_respuesta_listaN.json (lo escribe Director).
"""
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

DATA_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro"
DIRECTOR_DIR = DATA_DIR / "Director"
DIRECTOR_CONFIG_FILE = DIRECTOR_DIR / "director_config.json"
DIRECTOR_STATUS_FILE = DIRECTOR_DIR / "director_status.json"

ESPERA_RESPUESTA_S = 6.0      # cuánto espera la lista la respuesta de Director
DIRECTOR_VIVO_S = 10.0        # Director publica su estado cada 1-2 s
PRECARGA_S = 4.0              # el siguiente video se carga estos segundos antes


def solicitud_file(lista):
    return DIRECTOR_DIR / f"relleno_solicitud_lista{int(lista)}.json"


def respuesta_file(lista):
    return DIRECTOR_DIR / f"relleno_respuesta_lista{int(lista)}.json"


def _leer(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def _escribir(path, datos):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(path))


def director_disponible():
    """Director abierto (publicó su estado hace poco) y con el interruptor activo."""
    estado = _leer(DIRECTOR_STATUS_FILE)
    if not isinstance(estado, dict) or estado.get("activo") is False:
        return False
    try:
        edad = (datetime.now() - datetime.fromisoformat(estado["updated_at"])).total_seconds()
    except Exception:
        return False
    if edad > DIRECTOR_VIVO_S:
        return False
    config = _leer(DIRECTOR_CONFIG_FILE)
    return not (isinstance(config, dict) and config.get("activo") is False)


def clave_item(item):
    """Identifica el ítem del pedido (los de las listas 2-4 pueden no tener id)."""
    ident = item.get("id")
    if ident not in (None, ""):
        return str(ident)
    return "|".join(str(item.get(k) or "") for k in ("fecha", "hora_inicio", "path", "nombre"))


def respuesta(lista, clave):
    """Lista de archivos que eligió Director para `clave` ([] si no tiene nada
    que entre), o None si todavía no contestó."""
    datos = _leer(respuesta_file(lista))
    if not isinstance(datos, dict) or str(datos.get("item_id")) != str(clave):
        return None
    return [a for a in (datos.get("archivos") or []) if a.get("path") and int(a.get("duracion") or 0) > 0]


def pedir(lista, clave, duracion):
    """Deja el pedido para Director (sin esperar). True si se pidió."""
    duracion = int(duracion or 0)
    if duracion <= 0 or not director_disponible():
        return False
    if respuesta(lista, clave) is not None:
        return True   # ya está contestado
    previo = _leer(solicitud_file(lista))
    if isinstance(previo, dict) and str(previo.get("item_id")) == str(clave):
        return True   # ya está pedido
    try:
        _escribir(solicitud_file(lista), {"item_id": clave, "duracion_objetivo": duracion, "lista": int(lista),
                                          "pedido_en": datetime.now().isoformat(timespec="seconds")})
    except OSError:
        return False
    return True


def obtener(lista, clave, duracion, espera=ESPERA_RESPUESTA_S, cancelado=lambda: False):
    """Pide (si hace falta) y espera la elección de Director. None si Director
    no está o no contestó a tiempo; [] si no tiene videos que entren."""
    if not pedir(lista, clave, duracion):
        return None
    limite = time.monotonic() + espera
    while time.monotonic() < limite and not cancelado():
        elegidos = respuesta(lista, clave)
        if elegidos is not None:
            return elegidos
        time.sleep(0.2)
    return respuesta(lista, clave)


class Reproductor:
    """Pasa los videos de reemplazo uno tras otro (vuelve a empezar si se
    terminan) hasta que se marque `detener`. No mide la duración del ítem: eso
    lo sigue haciendo la lista, que corta cuando le toca al siguiente.

    cargar(path) -> key | None   carga un video (ya en pausa) y devuelve su input
    al_aire(key)                 lo pone al aire (y retira el anterior)
    quitar(key)                  borra un input que no llegó a salir
    pausado() -> bool            mientras sea True no se pone nada nuevo al aire
    """

    def __init__(self, archivos, cargar, al_aire, quitar, detener=None, pausado=lambda: False):
        self.archivos = list(archivos)
        self.cargar, self.al_aire, self.quitar, self.pausado = cargar, al_aire, quitar, pausado
        self.detener = detener or threading.Event()
        self.salieron = 0      # cuántos videos llegaron al aire
        self.fallo = False     # ninguno se pudo cargar

    def correr(self):
        if not self.archivos:
            self.fallo = True
            return False
        total = len(self.archivos)
        i, fallos, pre = 0, 0, None
        try:
            while not self.detener.is_set():
                while self.pausado() and not self.detener.is_set():
                    self.detener.wait(0.2)
                archivo = self.archivos[i % total]
                key = None
                if pre is not None:
                    if pre[0] == i:
                        key = pre[1]
                    elif pre[1]:
                        self.quitar(pre[1])
                    pre = None
                if key is None:
                    key = self.cargar(archivo["path"])
                if self.detener.is_set():
                    if key:
                        self.quitar(key)
                    break
                i += 1
                if not key:
                    fallos += 1
                    if fallos >= total:
                        self.fallo = self.salieron == 0
                        return False
                    continue
                fallos = 0
                self.al_aire(key)
                self.salieron += 1
                fin = time.monotonic() + max(1, int(archivo.get("duracion") or 0))
                siguiente = {"hilo": None, "key": None}
                while not self.detener.is_set():
                    falta = fin - time.monotonic()
                    if falta <= 0:
                        break
                    if falta <= PRECARGA_S and siguiente["hilo"] is None:
                        def _precargar(s=siguiente, ruta=self.archivos[i % total]["path"]):
                            s["key"] = self.cargar(ruta)
                        siguiente["hilo"] = threading.Thread(target=_precargar, daemon=True)
                        siguiente["hilo"].start()
                    self.detener.wait(min(0.25, falta))
                if siguiente["hilo"] is not None:
                    siguiente["hilo"].join(20)
                    pre = (i, siguiente["key"])
        finally:
            if pre is not None and pre[1]:
                self.quitar(pre[1])
        return True
