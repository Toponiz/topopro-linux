"""TopoPro Espejo: atiende la API HTTP de vMix y repite cada orden en dos motores.

La suite apunta su dirección de vMix al Espejo (por defecto
http://127.0.0.1:8100/api/) y no cambia nada más: Playout, Titles, Break y
Switch quedan espejados sin saberlo.

- El motor AL AIRE (al empezar, el principal) contesta: cada orden se le manda
  y su respuesta vuelve al programa que la pidió. El estado (GET /api/ sin
  Function) es el suyo.
- El SEGUIDOR recibe las mismas órdenes por una cola propia, en el mismo
  orden, sin frenar nunca al que está al aire. Si no responde se descartan.
- Cada motor da su propia key a cada input. El Espejo empareja los inputs por
  nombre (shortTitle sin extensión, en orden de número) y traduce la key de un
  motor a la del otro. La suite sigue viendo siempre la primera key que
  conoció de cada input (la "canónica"), aunque el aire cambie de motor.
  Si una orden llega antes de que el seguidor haya creado ese input, la cola
  espera a que aparezca (AddInput tarda).
- Resincronización: cada segundo, si no hubo órdenes recientes, se compara el
  seguidor con el que está al aire (input al aire, overlays, Play/Pause y
  posición de los videos) y se corrige lo que difiera.
- Si el seguidor se reinicia, al volver se le cargan los archivos que le
  faltan y los textos y encuadres que recibió antes (lo recuerda el Espejo).
- Failover: si el motor al aire no responde FALLOS_FAILOVER pulsos seguidos y
  el seguidor sí, el aire pasa al seguidor (failover_auto, prendido por
  defecto). No vuelve solo: se cambia a mano desde TopoPro Redundancy.
  El cambio de la señal física lo hace el switcher o el encoder.
- Las rutas de archivo (AddInput, ListAdd) se reescriben para el motor de
  respaldo, por si está en otra PC: "D:\\Videos" → "\\\\SERVIDOR\\Videos".
- Un motor OBS se atiende con su propio TopoPro OBS Bridge, que el Espejo
  arranca en un puerto local (8101 principal, 8102 respaldo).

Control: GET /espejo (estado en JSON) y /espejo?activar=principal|respaldo.
Configuración: ProgramData\\TopoPro\\Redundancia\\motores.json (la escribe
TopoPro Redundancy). Estado para Playout: Redundancia\\espejo_estado.json.
"""
from __future__ import annotations

import json
import os
import queue
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP_NAME = "TopoPro Espejo"
APP_VERSION = "0.2"
BASE_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro"
DATA_DIR = BASE_DIR / "Redundancia"
MOTORES_FILE = DATA_DIR / "motores.json"
ESTADO_FILE = DATA_DIR / "espejo_estado.json"
LOG_FILE = DATA_DIR / "espejo.log"
LOG_MAX_BYTES = 1_000_000

ESCUCHA_DEFECTO = "127.0.0.1:8100"
PUERTOS_PUENTE = {"principal": 8101, "respaldo": 8102}
PUENTE_EXE = "TopoPro_OBS_Bridge.exe"
ROLES = ("principal", "respaldo")

TIMEOUT_ORDEN = 5
PULSO_SEGUNDOS = 1.0
ESPERA_PAR_SEGUNDOS = 20      # lo que la cola espera a que aparezca un input después de un AddInput
ESPERA_PAR_SIN_ALTA = 1.0     # sin AddInput reciente, ese input no va a aparecer: no se traba la cola
MAX_COLA = 500                # con el seguidor caído no se acumulan órdenes viejas
FALLOS_FAILOVER = 3           # pulsos seguidos sin respuesta del motor al aire
RETENER_HUERFANO_SEGUNDOS = 120  # un par con el input borrado en un solo motor
# Inputs fijos que Playout crea sólo en el motor que ve (el al aire) y el seguidor
# también necesita: sin "Negro", el STOP (Cut a Negro) no tenía a dónde ir en el otro.
COLORES_FIJOS = {"negro": "#000000", "black": "#000000"}
REINTENTO_FIJOS_SEGUNDOS = 30
CREAR_FIJO = "_CrearFijo"     # orden interna de la cola: AddInput Colour y SetInputName con su key nueva
CALMA_SEGUNDOS = 1.5          # sin órdenes en este tiempo (y cola vacía) antes de resincronizar
DESFASE_MAXIMO_MS = 1000      # diferencia de posición que se corrige
REPETIR_CORRECCION_SEGUNDOS = 8
REPETIDO_RE = re.compile(r" \(\d+\)$")
KEY_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
# Órdenes cuyo Value lleva una ruta de archivo (True: "Tipo|ruta"); y cuyo Value lleva "capa,input".
VALUE_RUTA = {"addinput": True, "listadd": False}
VALUE_CAPA_INPUT = {"setmultiviewoverlay"}
# Lo que se le vuelve a mandar a un motor que se reinició (la última de cada una por input).
MEMORIZAR = {"settext", "setzoom", "setpanx", "setpany", "setinputname"}
TIPOS_CON_POSICION = {"video", "audiofile"}


def log(mensaje: str) -> None:
    print(time.strftime("[%Y-%m-%d %H:%M:%S] ") + mensaje, flush=True)


# ------------------------------------------------------------ motores

def leer_estado_xml(xml: bytes) -> dict:
    """Inputs (en orden de número), número al aire y overlays del XML de vMix."""
    raiz = ET.fromstring(xml)
    inputs = []
    for nodo in raiz.iter("input"):
        if nodo.get("key") is None:
            continue
        titulo = nodo.get("shortTitle") or nodo.get("title") or (nodo.text or "")

        def entero(nombre):
            try:
                return int(float(nodo.get(nombre) or 0))
            except ValueError:
                return 0
        inputs.append({"key": nodo.get("key"), "numero": entero("number"), "nombre": nombre_comparable(titulo),
                       "titulo": titulo,
                       "tipo": (nodo.get("type") or "").lower(), "estado": nodo.get("state") or "",
                       "posicion": entero("position"), "duracion": entero("duration")})
    inputs.sort(key=lambda i: i["numero"])
    overlays = {}
    for nodo in raiz.iter("overlay"):
        texto = (nodo.text or "").strip()
        overlays[nodo.get("number")] = int(texto) if texto.isdigit() else None
    activo = (raiz.findtext("active") or "").strip()
    return {"inputs": inputs, "al_aire": int(activo) if activo.isdigit() else None, "overlays": overlays}


def leer_inputs(xml: bytes) -> list[dict]:
    return leer_estado_xml(xml)["inputs"]


def nombre_comparable(titulo: str) -> str:
    """vMix titula un video con el archivo ("peli.mp4"), Engine a veces sin la
    extensión, y el puente de OBS numera los repetidos ("peli.mp4 (2)"): se
    comparan sin ese número, sin extensión y sin mayúsculas."""
    titulo = REPETIDO_RE.sub("", str(titulo or "").strip())
    base, extension = os.path.splitext(titulo)
    if extension and len(extension) <= 6 and " " not in extension:
        titulo = base
    return titulo.lower()


class Motor:
    def __init__(self, rol: str, url: str):
        self.rol, self.url = rol, url
        self.vivo = False
        self.detalle = ""
        self.inputs: list[dict] = []
        self.al_aire: int | None = None
        self.overlays: dict = {}
        self.fallos = 0
        self.lock = threading.Lock()

    def llamar(self, params: list[tuple[str, str]] | None = None, timeout: float = TIMEOUT_ORDEN) -> tuple[int, bytes, str]:
        url = self.url + ("?" + urllib.parse.urlencode(params) if params else "")
        try:
            with urllib.request.urlopen(url, timeout=timeout) as respuesta:
                return respuesta.status, respuesta.read(), respuesta.headers.get("Content-Type", "text/plain")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), exc.headers.get("Content-Type", "text/plain")

    def actualizar(self) -> bool:
        """Pide el estado; deja `vivo`, `detalle`, `inputs`, `al_aire` y `overlays` al día."""
        try:
            estado, cuerpo, _ = self.llamar(timeout=2)
            if estado != 200:
                raise OSError(f"HTTP {estado}")
            datos = leer_estado_xml(cuerpo)
        except (OSError, ET.ParseError, ValueError) as exc:
            with self.lock:
                self.vivo, self.detalle = False, str(exc)
                self.fallos += 1
            return False
        with self.lock:
            self.vivo, self.detalle, self.fallos = True, "", 0
            self.inputs, self.al_aire, self.overlays = datos["inputs"], datos["al_aire"], datos["overlays"]
        return True

    def keys(self) -> set[str]:
        with self.lock:
            return {i["key"] for i in self.inputs}

    def por_numero(self, numero: int | None) -> dict | None:
        with self.lock:
            return next((i for i in self.inputs if i["numero"] == numero), None)

    def por_key(self, key: str) -> dict | None:
        with self.lock:
            return next((i for i in self.inputs if i["key"] == key), None)


# ------------------------------------------------------------ espejo

def _param(params: list[tuple[str, str]], nombre: str) -> str | None:
    return next((v for k, v in params if k.lower() == nombre), None)


def _con_param(params: list[tuple[str, str]], nombre: str, valor: str) -> list[tuple[str, str]]:
    return [(k, valor if k.lower() == nombre else v) for k, v in params]


def reescribir_ruta(ruta: str, reglas: list[dict]) -> str:
    """Primera regla cuyo "desde" sea prefijo de la ruta (sin mayúsculas, \\ o /)."""
    normal = ruta.replace("/", "\\").lower()
    for regla in reglas or []:
        desde = str(regla.get("desde") or "").replace("/", "\\").rstrip("\\")
        hacia = str(regla.get("hacia") or "").rstrip("\\/")
        if desde and (normal == desde.lower() or normal.startswith(desde.lower() + "\\")):
            return hacia + ruta[len(desde):]
    return ruta


class Espejo:
    def __init__(self, principal: Motor, respaldo: Motor | None, rutas: list[dict] | None = None,
                 failover_auto: bool = True):
        self.motores = {"principal": principal, "respaldo": respaldo}
        self.rutas = rutas or []
        self.failover_auto = failover_auto
        self.activo = "principal"
        # Cada par: {"principal": key, "respaldo": key, "canon": la key que conoce la suite}.
        self.pares: list[dict] = []
        self.lock_pares = threading.Lock()
        self.cola: queue.Queue = queue.Queue()
        self.memoria: dict[tuple, list[tuple[str, str]]] = {}
        self.altas: dict[str, list[tuple[str, str]]] = {}   # nombre del archivo → su AddInput
        self.ultima_alta = {rol: 0.0 for rol in ROLES}      # cuándo se le mandó el último AddInput a cada motor
        self.descartadas = 0
        self.sin_par = 0
        self.correcciones = 0
        self.failovers = 0
        self.ultima_orden = 0.0
        self.ultimo_error_respaldo = ""
        self.correccion_hecha: dict[tuple, float] = {}
        self.fijos_pedidos: dict[tuple, float] = {}         # (motor, nombre) → cuándo se pidió crearlo
        self.puentes: list[int] = []          # pid de los puentes de OBS, para que Playout los cierre
        self.parar = threading.Event()

    @property
    def principal(self) -> Motor:
        return self.motores["principal"]

    @property
    def respaldo(self) -> Motor | None:
        return self.motores["respaldo"]

    def rol_seguidor(self) -> str | None:
        otro = "respaldo" if self.activo == "principal" else "principal"
        return otro if self.motores[otro] is not None else None

    # --- emparejar y traducir
    def emparejar(self) -> None:
        """Empareja por nombre los inputs sin par, en orden de número. Los pares
        cuyo input ya no existe en alguno de los dos motores se sueltan."""
        if self.respaldo is None:
            return
        with self.principal.lock:
            prin = list(self.principal.inputs)
        with self.respaldo.lock:
            resp = list(self.respaldo.inputs)
        claves = {"principal": {i["key"] for i in prin}, "respaldo": {i["key"] for i in resp}}
        ahora = time.monotonic()
        with self.lock_pares:
            # Un par cuyo input ya se borró en el motor al aire se mantiene un rato: el
            # RemoveInput (o el Cut) para el seguidor puede estar todavía en la cola.
            # Si se soltaba enseguida, el STOP no podía sacar el video del seguidor.
            # Si el que lo perdió es el seguidor (se reinició), se suelta: hay que recargarlo.
            seguidor = "respaldo" if self.activo == "principal" else "principal"
            vigentes = []
            for par in self.pares:
                en_aire, en_seguidor = par[self.activo] in claves[self.activo], par[seguidor] in claves[seguidor]
                if en_aire and en_seguidor:
                    par.pop("huerfano", None)
                    vigentes.append(par)
                elif en_seguidor and ahora - par.setdefault("huerfano", ahora) < RETENER_HUERFANO_SEGUNDOS:
                    vigentes.append(par)
            self.pares = vigentes
            usadas = {rol: {p[rol] for p in self.pares} for rol in ROLES}
            libres: dict[str, list[str]] = {}
            for entrada in resp:
                if entrada["key"] not in usadas["respaldo"]:
                    libres.setdefault(entrada["nombre"], []).append(entrada["key"])
            for entrada in prin:
                if entrada["key"] in usadas["principal"]:
                    continue
                candidatas = libres.get(entrada["nombre"])
                if candidatas:
                    par = {"principal": entrada["key"], "respaldo": candidatas.pop(0)}
                    # La suite ya conoce la key del motor que estaba al aire cuando apareció.
                    par["canon"] = par[self.activo]
                    self.pares.append(par)

    def par_de(self, clave: str, destino: str = "respaldo") -> str | None:
        """La key de `clave` en el motor `destino` (None si no tiene par)."""
        with self.lock_pares:
            par = next((p for p in self.pares if clave in (p["principal"], p["respaldo"], p["canon"])), None)
        return par[destino] if par else None

    def canonica(self, clave: str, rol: str) -> str:
        with self.lock_pares:
            par = next((p for p in self.pares if p[rol] == clave), None)
        return par["canon"] if par else clave

    def key_en(self, clave: str, rol: str, esperar: bool) -> str | None:
        """`clave` (de cualquiera de los dos motores) en el motor `rol`."""
        if clave in self.motores[rol].keys():
            return clave
        otra = self.par_de(clave, rol)
        if otra is not None or not esperar:
            return otra
        # Sólo vale la pena esperar si ese motor todavía puede estar cargando un archivo:
        # si no, una orden de un input que no tiene (un logo, un input de la otra
        # sesión) trabaría todas las que vienen atrás, como un STOP.
        ahora = time.monotonic()
        limite = max(self.ultima_alta[rol] + ESPERA_PAR_SEGUNDOS, ahora + ESPERA_PAR_SIN_ALTA)
        while time.monotonic() < limite and not self.parar.is_set():
            time.sleep(0.25)
            for motor in self.motores.values():
                if motor is not None:
                    motor.actualizar()
            self.emparejar()
            otra = self.par_de(clave, rol)
            if otra is not None:
                return otra
        return None

    def preparar(self, params: list[tuple[str, str]], rol: str, esperar: bool) -> list[tuple[str, str]] | None:
        """La orden como la tiene que recibir el motor `rol`, o None si su input no tiene par."""
        funcion = (_param(params, "function") or "").lower()
        entrada = _param(params, "input")
        if entrada and KEY_RE.match(entrada):
            otra = self.key_en(entrada, rol, esperar)
            if otra is None:
                return None
            params = _con_param(params, "input", otra)
        valor = _param(params, "value")
        if valor:
            if funcion in VALUE_RUTA and rol == "respaldo":
                if VALUE_RUTA[funcion] and "|" in valor:
                    tipo, _, ruta = valor.partition("|")
                    valor = tipo + "|" + reescribir_ruta(ruta, self.rutas)
                elif not VALUE_RUTA[funcion]:
                    valor = reescribir_ruta(valor, self.rutas)
            elif funcion in VALUE_CAPA_INPUT and "," in valor:
                capa, _, otra_entrada = valor.partition(",")
                if KEY_RE.match(otra_entrada.strip()):
                    otra_entrada = self.key_en(otra_entrada.strip(), rol, esperar)
                    if otra_entrada is None:
                        return None
                valor = capa + "," + otra_entrada
            params = _con_param(params, "value", valor)
        return params

    # --- órdenes de la suite
    def a_key(self, valor: str) -> str:
        """Un número de input se convierte en la key (canónica) del input con ese número al aire."""
        if not (valor and valor.isdigit()):
            return valor
        motor = self.motores[self.activo]
        for intento in range(2):
            entrada = motor.por_numero(int(valor))
            if entrada:
                return self.canonica(entrada["key"], self.activo)
            if intento == 0:
                motor.actualizar()  # el input puede ser de hace menos de un pulso
        return valor

    def orden(self, params: list[tuple[str, str]]) -> tuple[int, bytes, str]:
        """Orden de un programa de la suite: al motor al aire (y su respuesta), y a la cola del seguidor."""
        rol = self.activo
        funcion = (_param(params, "function") or "").lower()
        entrada = _param(params, "input")
        if entrada:
            params = _con_param(params, "input", self.a_key(entrada))
        if not funcion:
            estado, cuerpo, tipo = self.motores[rol].llamar(params)
            return estado, self.xml_canonico(cuerpo, rol) if estado == 200 else cuerpo, tipo
        self.ultima_orden = time.monotonic()
        self.recordar(params)
        seguidor = self.rol_seguidor()
        if seguidor is not None:
            if self.cola.qsize() >= MAX_COLA:
                self.descartadas += 1
            else:
                self.cola.put((seguidor, params))
        propia = self.preparar(params, rol, esperar=False) or params
        return self.motores[rol].llamar(propia)

    def recordar(self, params: list[tuple[str, str]]) -> None:
        funcion = (_param(params, "function") or "").lower()
        if funcion == "addinput":
            valor = _param(params, "value") or ""
            ruta = valor.partition("|")[2] if "|" in valor else valor
            nombre = nombre_comparable(ruta.replace("\\", "/").rsplit("/", 1)[-1])
            if nombre:
                self.altas[nombre] = params
        elif funcion in MEMORIZAR:
            entrada = _param(params, "input") or ""
            self.memoria[(funcion, entrada, _param(params, "selectedname") or "")] = params
        elif funcion == "removeinput":
            entrada = _param(params, "input") or ""
            self.memoria = {k: v for k, v in self.memoria.items() if k[1] != entrada}

    def xml_canonico(self, cuerpo: bytes, rol: str) -> bytes:
        """El estado con las keys que conoce la suite (sólo cambia algo después de un failover)."""
        with self.lock_pares:
            cambios = {p[rol]: p["canon"] for p in self.pares if p[rol] != p["canon"]}
        if not cambios:
            return cuerpo
        texto = cuerpo.decode("utf-8", errors="replace")
        for propia, canon in cambios.items():
            texto = texto.replace(f'key="{propia}"', f'key="{canon}"')
        return texto.encode("utf-8")

    def trabajar_cola(self) -> None:
        """Hilo de la cola del seguidor: una orden por vez, en el orden en que llegaron."""
        while not self.parar.is_set():
            try:
                rol, params = self.cola.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self.mandar(rol, params)
            finally:
                self.cola.task_done()

    def mandar(self, rol: str, params: list[tuple[str, str]]) -> None:
        motor = self.motores[rol]
        if not motor.vivo:
            self.descartadas += 1
            return
        if _param(params, "function") == CREAR_FIJO:
            return self.crear_fijo(rol, _param(params, "value"), _param(params, "title"))
        preparada = self.preparar(params, rol, esperar=True)
        if preparada is None:
            self.sin_par += 1
            log(f"{rol.upper()}: sin input equivalente para {dict(params)}")
            return
        if (_param(params, "function") or "").lower() == "addinput":
            self.ultima_alta[rol] = time.monotonic()
        try:
            estado, cuerpo, _ = motor.llamar(preparada)
            if estado != 200:
                self.ultimo_error_respaldo = f"{_param(params, 'function')}: {cuerpo[:200].decode('utf-8', 'replace')}"
                log(f"{rol.upper()} no aceptó {self.ultimo_error_respaldo}")
        except OSError as exc:
            motor.vivo = False
            self.descartadas += 1
            log(f"{rol.upper()} sin respuesta: {exc}")

    # --- inputs fijos (Negro)
    def asegurar_fijos(self, rol: str) -> None:
        """Si el motor al aire tiene "Negro" y el seguidor no, se le pide crearlo (en la cola)."""
        referencia, motor = self.motores[self.activo], self.motores[rol]
        with motor.lock:
            nombres = {i["nombre"] for i in motor.inputs}
        with referencia.lock:
            fijos = [i for i in referencia.inputs if i["tipo"] == "colour" and i["nombre"] in COLORES_FIJOS]
        ahora = time.monotonic()
        for entrada in fijos:
            clave = (rol, entrada["nombre"])
            if entrada["nombre"] in nombres or ahora - self.fijos_pedidos.get(clave, -1e9) < REINTENTO_FIJOS_SEGUNDOS:
                continue
            self.fijos_pedidos[clave] = ahora
            log(f"El {rol} no tiene '{entrada['titulo']}': se crea.")
            self.cola.put((rol, [("Function", CREAR_FIJO), ("Value", COLORES_FIJOS[entrada["nombre"]]),
                                 ("Title", entrada["titulo"])]))

    def crear_fijo(self, rol: str, color: str, titulo: str) -> None:
        motor = self.motores[rol]
        antes = motor.keys()
        try:
            motor.llamar([("Function", "AddInput"), ("Value", f"Colour|{color}")])
            limite = time.monotonic() + 5
            while time.monotonic() < limite:
                time.sleep(0.25)
                motor.actualizar()
                nuevas = motor.keys() - antes
                if nuevas:
                    motor.llamar([("Function", "SetInputName"), ("Input", nuevas.pop()), ("Value", titulo)])
                    motor.actualizar()
                    self.emparejar()
                    return
            log(f"{rol.upper()}: no apareció el color para '{titulo}'.")
        except OSError as exc:
            log(f"{rol.upper()}: no se pudo crear '{titulo}': {exc}")

    # --- reconstruir, resincronizar y failover
    def reconstruir(self, rol: str) -> None:
        """El motor `rol` volvió (o se reinició): se le encolan los archivos que le faltan
        y los textos y encuadres recordados. Lo demás lo pone resincronizar()."""
        self.emparejar()
        referencia = self.motores[self.activo]
        with self.lock_pares:
            con_par = {p[self.activo] for p in self.pares}
        nombres_que_tiene = {i["nombre"] for i in self.motores[rol].inputs}
        altas = 0
        with referencia.lock:
            faltan = [i for i in referencia.inputs if i["key"] not in con_par]
        for entrada in faltan:
            alta = self.altas.get(entrada["nombre"])
            if alta and entrada["nombre"] not in nombres_que_tiene:
                self.cola.put((rol, alta))
                altas += 1
        for params in list(self.memoria.values()):
            self.cola.put((rol, params))
        log(f"Reconstruyendo el {rol}: {altas} archivos y {len(self.memoria)} textos/encuadres.")

    def corregir(self, rol: str, motivo: tuple, params: list[tuple[str, str]]) -> None:
        ahora = time.monotonic()
        if ahora - self.correccion_hecha.get(motivo, 0) < REPETIR_CORRECCION_SEGUNDOS:
            return
        self.correccion_hecha[motivo] = ahora
        self.correcciones += 1
        try:
            self.motores[rol].llamar(params)
        except OSError:
            pass

    def resincronizar(self) -> None:
        """Compara el seguidor con el que está al aire y corrige lo que difiera.
        Sólo con la cola vacía y sin órdenes recientes: si no, todavía está llegando."""
        seguidor = self.rol_seguidor()
        if seguidor is None or not self.motores[seguidor].vivo or not self.motores[self.activo].vivo:
            return
        if self.cola.unfinished_tasks or time.monotonic() - self.ultima_orden < CALMA_SEGUNDOS:
            return
        ref, seg = self.motores[self.activo], self.motores[seguidor]
        with self.lock_pares:
            pares = {p[self.activo]: p[seguidor] for p in self.pares}

        def en_seguidor(numero):
            entrada = ref.por_numero(numero)
            return pares.get(entrada["key"]) if entrada else None

        # Lo que está al aire.
        al_aire = en_seguidor(ref.al_aire)
        actual_seg = seg.por_numero(seg.al_aire)
        if al_aire and (actual_seg is None or actual_seg["key"] != al_aire):
            self.corregir(seguidor, ("aire", al_aire), [("Function", "Cut"), ("Input", al_aire)])
        # Overlays.
        for numero, input_ref in ref.overlays.items():
            deseado = en_seguidor(input_ref) if input_ref else None
            tiene = seg.por_numero(seg.overlays.get(numero)) if seg.overlays.get(numero) else None
            if input_ref and deseado and (tiene is None or tiene["key"] != deseado):
                self.corregir(seguidor, ("overlay", numero, deseado), [("Function", f"OverlayInput{numero}In"), ("Input", deseado)])
            elif not input_ref and tiene is not None:
                self.corregir(seguidor, ("overlay", numero, None), [("Function", f"OverlayInput{numero}Off")])
        # Play/Pause y posición de los videos.
        with ref.lock:
            videos = [dict(i) for i in ref.inputs if i["tipo"] in TIPOS_CON_POSICION and i["key"] in pares]
        for entrada in videos:
            otra = seg.por_key(pares[entrada["key"]])
            if otra is None:
                continue
            corriendo = entrada["estado"].lower() == "running"
            if corriendo != (otra["estado"].lower() == "running"):
                self.corregir(seguidor, ("estado", otra["key"], corriendo),
                              [("Function", "Play" if corriendo else "Pause"), ("Input", otra["key"])])
            if entrada["duracion"] and abs(entrada["posicion"] - otra["posicion"]) > DESFASE_MAXIMO_MS:
                self.corregir(seguidor, ("posicion", otra["key"]),
                              [("Function", "SetPosition"), ("Input", otra["key"]), ("Value", str(entrada["posicion"]))])

    def activar(self, rol: str, motivo: str = "manual") -> bool:
        """Pasa el aire al motor `rol`. Las órdenes ya encoladas siguen yendo a su destino."""
        if rol not in ROLES or self.motores[rol] is None or rol == self.activo:
            return False
        anterior, self.activo = self.activo, rol
        if motivo == "auto":
            self.failovers += 1
        log(f"AIRE: {anterior} → {rol} ({motivo}).")
        self.escribir_estado()
        return True

    def pulso(self) -> None:
        while not self.parar.is_set():
            antes = {rol: m.vivo for rol, m in self.motores.items() if m is not None}
            for motor in self.motores.values():
                if motor is not None:
                    motor.actualizar()
            ahora = {rol: m.vivo for rol, m in self.motores.items() if m is not None}
            if ahora != antes:
                log("Motores: " + ", ".join(f"{rol} {'OK' if vivo else 'CAÍDO'}" for rol, vivo in ahora.items()))
            if self.respaldo is not None:
                self.emparejar()
                seguidor = self.rol_seguidor()
                al_aire = self.motores[self.activo]
                if (self.failover_auto and al_aire.fallos >= FALLOS_FAILOVER and seguidor
                        and self.motores[seguidor].vivo):
                    self.activar(seguidor, "auto")
                    seguidor = self.rol_seguidor()
                if seguidor and ahora.get(seguidor) and not antes.get(seguidor, True):
                    self.reconstruir(seguidor)
                if seguidor and ahora.get(seguidor) and ahora.get(self.activo):
                    self.asegurar_fijos(seguidor)
                self.resincronizar()
            self.escribir_estado()
            self.parar.wait(PULSO_SEGUNDOS)

    def estado(self) -> dict:
        def motor(m: Motor | None):
            return None if m is None else {"url": m.url, "ok": m.vivo, "detalle": m.detalle, "inputs": len(m.inputs)}
        with self.lock_pares:
            pares = len(self.pares)
        return {"app": APP_NAME, "version": APP_VERSION, "actualizado": time.time(), "pid": os.getpid(),
                "puentes": self.puentes, "activo": self.activo, "failover_auto": self.failover_auto,
                "principal": motor(self.principal), "respaldo": motor(self.respaldo), "pares": pares,
                "pendientes": self.cola.qsize(), "descartadas": self.descartadas, "sin_par": self.sin_par,
                "correcciones": self.correcciones, "failovers": self.failovers,
                "ultimo_error_respaldo": self.ultimo_error_respaldo}

    def escribir_estado(self) -> None:
        try:
            ESTADO_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = ESTADO_FILE.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self.estado(), ensure_ascii=False), encoding="utf-8")
            os.replace(str(tmp), str(ESTADO_FILE))
        except OSError:
            pass

    def arrancar(self) -> None:
        threading.Thread(target=self.pulso, daemon=True).start()
        if self.respaldo is not None:
            threading.Thread(target=self.trabajar_cola, daemon=True).start()


# ------------------------------------------------------------ servidor HTTP

class ApiHandler(BaseHTTPRequestHandler):
    espejo: Espejo

    def log_message(self, format, *args):  # noqa: A002 - firma de la clase base
        pass

    def do_GET(self):
        self.atender(urllib.parse.urlsplit(self.path).query)

    def do_POST(self):
        largo = int(self.headers.get("Content-Length") or 0)
        cuerpo = self.rfile.read(largo).decode("utf-8", errors="replace") if largo else ""
        consulta = urllib.parse.urlsplit(self.path).query
        self.atender("&".join(q for q in (consulta, cuerpo) if q))

    def atender(self, consulta: str):
        ruta = urllib.parse.urlsplit(self.path).path.lower().rstrip("/")
        params = urllib.parse.parse_qsl(consulta, keep_blank_values=True)
        if ruta.endswith("/espejo"):
            failover = _param(params, "failover_auto")
            if failover is not None:
                self.espejo.failover_auto = failover not in ("0", "false", "False", "")
                log(f"Failover {'automático' if self.espejo.failover_auto else 'manual'}.")
            rol = _param(params, "activar")
            if rol:
                cambio = self.espejo.activar(rol)
                if not cambio and rol != self.espejo.activo:
                    return self.responder(HTTPStatus.BAD_REQUEST, b"Motor desconocido", "text/plain")
            cuerpo = json.dumps(self.espejo.estado(), ensure_ascii=False).encode("utf-8")
            return self.responder(HTTPStatus.OK, cuerpo, "application/json; charset=utf-8")
        if not ruta.endswith("/api"):
            return self.responder(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")
        try:
            estado, cuerpo, tipo = self.espejo.orden(params)
        except OSError as exc:
            return self.responder(HTTPStatus.SERVICE_UNAVAILABLE, f"Motor al aire sin respuesta: {exc}".encode(),
                                  "text/plain; charset=utf-8")
        self.responder(estado, cuerpo, tipo)

    def responder(self, estado, cuerpo: bytes, tipo: str):
        self.send_response(estado)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)


class EspejoServer(ThreadingHTTPServer):
    """Puerto exclusivo, como el puente de OBS: si no, en Windows quedarían dos atendiendo."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def separar_endpoint(texto: str, puerto_defecto: int = 8100) -> tuple[str, int]:
    host, _, puerto = str(texto or "").strip().rpartition(":")
    if not host:
        return (puerto or "127.0.0.1"), puerto_defecto
    return host, int(puerto)


# ------------------------------------------------------------ puentes de OBS

def comando_puente() -> list[str] | None:
    """El .exe del puente al lado del Espejo, o el .py si se corre desde el código."""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
        exe = next((p for p in (base / PUENTE_EXE, base / "OBS" / PUENTE_EXE) if p.is_file()), None)
        return [str(exe)] if exe else None
    script = Path(__file__).resolve().parent / "topopro_obs_bridge.py"
    return [sys.executable, str(script)] if script.is_file() else None


def url_motor(rol: str, motor: dict) -> str:
    if motor["tipo"] == "OBS":
        return f"http://127.0.0.1:{PUERTOS_PUENTE[rol]}/api/"
    return f"http://{motor['ip']}:{int(motor['puerto'])}/api/"


def arrancar_puente(rol: str, motor: dict) -> subprocess.Popen | None:
    comando = comando_puente()
    if comando is None:
        log(f"No se encontró {PUENTE_EXE}: el motor {rol} (OBS) no va a responder.")
        return None
    comando += ["--obs-host", motor["ip"], "--obs-port", str(int(motor["puerto"])),
                "--listen-port", str(PUERTOS_PUENTE[rol])]
    entorno = dict(os.environ)
    if motor.get("password"):
        entorno["TOPOPRO_OBS_PASSWORD"] = motor["password"]
    log(f"Puente de OBS para el {rol}: {motor['ip']}:{motor['puerto']} → 127.0.0.1:{PUERTOS_PUENTE[rol]}")
    return subprocess.Popen(comando, env=entorno, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# ------------------------------------------------------------ main

def abrir_log():
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        modo = "w" if LOG_FILE.is_file() and LOG_FILE.stat().st_size > LOG_MAX_BYTES else "a"
        return open(LOG_FILE, modo, encoding="utf-8")
    except OSError:
        return open(os.devnull, "w", encoding="utf-8")


def main() -> None:
    if sys.stdout is None or getattr(sys, "frozen", False):
        sys.stdout = sys.stderr = abrir_log()
    try:
        config = json.loads(MOTORES_FILE.read_text(encoding="utf-8-sig"))
        principal_cfg = config["principal"]
    except (OSError, ValueError, KeyError) as exc:
        log(f"ERROR: no se pudo leer {MOTORES_FILE}: {exc}")
        sys.exit(1)
    respaldo_cfg = config.get("respaldo")
    puentes = [arrancar_puente(rol, m) for rol, m in (("principal", principal_cfg), ("respaldo", respaldo_cfg))
               if m and m.get("tipo") == "OBS"]
    principal = Motor("principal", url_motor("principal", principal_cfg))
    respaldo = Motor("respaldo", url_motor("respaldo", respaldo_cfg)) if respaldo_cfg else None
    espejo = Espejo(principal, respaldo, config.get("rutas") or [], bool(config.get("failover_auto", True)))
    espejo.puentes = [p.pid for p in puentes if p]
    ApiHandler.espejo = espejo
    host, puerto = separar_endpoint(config.get("escucha") or ESCUCHA_DEFECTO)
    try:
        servidor = EspejoServer((host, puerto), ApiHandler)
    except OSError as exc:
        log(f"ERROR: el puerto {puerto} está ocupado (¿otro Espejo abierto?): {exc}")
        for proceso in puentes:
            if proceso:
                proceso.terminate()
        sys.exit(1)
    espejo.arrancar()
    log(f"{APP_NAME} {APP_VERSION}: API de vMix en http://{host}:{puerto}/api/ → principal {principal.url}"
        + (f", respaldo {respaldo.url}" if respaldo else "")
        + f" · failover {'automático' if espejo.failover_auto else 'manual'}")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        espejo.parar.set()
        servidor.server_close()
        for proceso in puentes:
            if proceso:
                proceso.terminate()


if __name__ == "__main__":
    main()
