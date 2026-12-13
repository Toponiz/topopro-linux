"""
TopoPro Director
================
Un solo programa: el motor de guardia corre en un hilo de fondo y la
ventana (topopro_director_ui.py) vive en el hilo principal — mismo
esquema que usa TopoPro Playout con su loop_scheduler.

A propósito NO duplica lo que topopro_core.py ya hace bien:
  - Core ya detecta "Playout sin reporte reciente" (updated_at viejo).
  - Core ya pinguea vMix y avisa si no conecta.
  - Core ya detecta archivos faltantes recorriendo el Schedule.
  - Todo eso ya sale por CloudReporter hacia el celular cada 5s.

Lo que Director aporta, sin pisar nada de eso:
  1. El caso sutil que Core no puede ver: el proceso de Playout sigue vivo
     (updated_at se sigue actualizando) pero el hilo del scheduler se trabó
     ("restante" queda pegado con el motor en AL_AIRE).
  2. El motor de relleno: mantiene el catálogo de la carpeta de relleno
     (archivo + duración) y responde los pedidos que deje Playout.

Los eventos de Director se escriben en director_status.json; Core los lee
y los mezcla en su propio "alerts", así llegan al celular por el canal que
ya existe, sin inventar uno nuevo.

Arquitectura pensada para agregar checks nuevos sin tocar el loop principal:
ver `CHECKS` y `ACCIONES` más abajo.
"""
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path

from topopro_i18n import make_translator

_T = {
    "es": {
        "diag_pick_folder": "Elegí una carpeta de relleno.",
        "diag_no_folder": "La carpeta no existe o no está disponible.",
        "diag_no_ffprobe": "No se encontró ffprobe (carpeta bin del instalador). No se pueden leer las duraciones.",
        "diag_no_videos": "La carpeta no tiene videos (mp4, mov, mkv, avi, mxf).",
        "diag_all_unreadable": "Ningún video se pudo leer. Revisá que no estén dañados.",
        "diag_summary": "{count} video(s), {min} min {sec} s en total.",
        "diag_unreadable_suffix": " {n} archivo(s) no se pudieron leer y se ignoran.",
        "diag_low_material": " Es muy poco material: se va a repetir mucho.",
    },
    "en": {
        "diag_pick_folder": "Choose a filler folder.",
        "diag_no_folder": "The folder doesn't exist or isn't available.",
        "diag_no_ffprobe": "ffprobe wasn't found (installer's bin folder). Durations can't be read.",
        "diag_no_videos": "The folder has no videos (mp4, mov, mkv, avi, mxf).",
        "diag_all_unreadable": "No video could be read. Check that none are corrupted.",
        "diag_summary": "{count} video(s), {min} min {sec} s total.",
        "diag_unreadable_suffix": " {n} file(s) couldn't be read and are ignored.",
        "diag_low_material": " That's very little material: it will repeat a lot.",
    },
    "pt": {
        "diag_pick_folder": "Escolha uma pasta de preenchimento.",
        "diag_no_folder": "A pasta não existe ou não está disponível.",
        "diag_no_ffprobe": "ffprobe não encontrado (pasta bin do instalador). Não é possível ler as durações.",
        "diag_no_videos": "A pasta não tem vídeos (mp4, mov, mkv, avi, mxf).",
        "diag_all_unreadable": "Nenhum vídeo pôde ser lido. Verifique se não estão corrompidos.",
        "diag_summary": "{count} vídeo(s), {min} min {sec} s no total.",
        "diag_unreadable_suffix": " {n} arquivo(s) não puderam ser lidos e foram ignorados.",
        "diag_low_material": " É muito pouco material: vai repetir bastante.",
    },
}
tr = make_translator(_T)

# ---------------------------------------------------------------------------
# Rutas. Mismo DATA_DIR que ya usa el resto de la suite (%PROGRAMDATA%/TopoPro)
# para que Director y Playout se encuentren sin configuración extra.
# ---------------------------------------------------------------------------
DATA_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro"
AGENT_DIR = DATA_DIR / "Agent"
DIRECTOR_DIR = DATA_DIR / "Director"
DIRECTOR_DIR.mkdir(parents=True, exist_ok=True)

PLAYOUT_STATUS_FILE = AGENT_DIR / "playout_status.json"          # lo escribe Playout
DIRECTOR_CONFIG_FILE = DIRECTOR_DIR / "director_config.json"      # lo edita el operador
DIRECTOR_STATUS_FILE = DIRECTOR_DIR / "director_status.json"      # lo lee el Core
RELLENO_INDEX_FILE = DIRECTOR_DIR / "relleno_index.json"          # catálogo interno
RELLENO_SOLICITUD_FILE = DIRECTOR_DIR / "relleno_solicitud.json"  # lo escribe Playout
RELLENO_RESPUESTA_FILE = DIRECTOR_DIR / "relleno_respuesta.json"  # lo escribe Director

LISTAS = (1, 2, 3, 4)


def solicitud_lista_file(numero):   # lo escribe cada lista (ver topopro_reemplazo)
    return DIRECTOR_DIR / f"relleno_solicitud_lista{int(numero)}.json"


def respuesta_lista_file(numero):   # lo escribe Director
    return DIRECTOR_DIR / f"relleno_respuesta_lista{int(numero)}.json"


CICLO_SEGUNDOS = 1  # cada cuánto Director revisa todo (las listas esperan la respuesta)

# ---------------------------------------------------------------------------
# Config por defecto. Si falta el archivo, se crea con esto la primera vez.
# ---------------------------------------------------------------------------
CONFIG_POR_DEFECTO = {
    "version": 1,
    # Interruptor general (lo maneja la barra de Playout). En False, Director
    # sigue abierto pero no vigila ni responde relleno.
    "activo": True,
    "carpeta_relleno": "",
    # Carpeta propia de las listas 2-4 ({"2": "D:\\Relleno2"}); vacía = la de la lista 1.
    "carpetas_listas": {},
    # Si la carpeta tiene pocos videos, repetirlos para completar el tiempo
    # pedido (sin pasarse nunca). En False, usa cada archivo una sola vez.
    "relleno_permitir_repetir": True,
    "checks": {
        "scheduler_trabado": {
            "enabled": True,
            "umbral_segundos_restante_pegado": 30,
        },
    },
}


def _ahora_iso():
    # Hora local sin zona, igual que el resto de la suite (Playout, Core):
    # Core resta contra datetime.now() y mezclar con/sin zona daría error.
    return datetime.now().isoformat(timespec="seconds")


def escribir_json_atomico(path: Path, payload: dict):
    """Mismo patrón que ya usa Playout: escribir a un .tmp y hacer replace,
    para que nadie lea nunca un archivo a medio escribir."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(path))


def leer_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Config con recarga en caliente: si cambiás la carpeta de relleno o un
# umbral a mitad de una emisión, Director lo toma solo sin reiniciar.
# ---------------------------------------------------------------------------
class ConfigDirector:
    def __init__(self):
        self.valores = dict(CONFIG_POR_DEFECTO)
        self._mtime = 0.0
        self._asegurar_archivo()
        self.recargar_si_cambio(forzar=True)

    def _asegurar_archivo(self):
        if not DIRECTOR_CONFIG_FILE.exists():
            escribir_json_atomico(DIRECTOR_CONFIG_FILE, CONFIG_POR_DEFECTO)

    def recargar_si_cambio(self, forzar=False):
        try:
            mtime = DIRECTOR_CONFIG_FILE.stat().st_mtime
        except Exception:
            return
        if not forzar and mtime == self._mtime:
            return
        datos = leer_json(DIRECTOR_CONFIG_FILE)
        if isinstance(datos, dict):
            # merge superficial: lo que falte en el archivo lo completa el default,
            # así una config vieja (versión anterior) no rompe al cargar.
            fusion = dict(CONFIG_POR_DEFECTO)
            fusion.update(datos)
            fusion["checks"] = {**CONFIG_POR_DEFECTO["checks"], **(datos.get("checks") or {})}
            self.valores = fusion
        self._mtime = mtime

    def check(self, nombre):
        return self.valores.get("checks", {}).get(nombre, {})

    @property
    def activo(self):
        return bool(self.valores.get("activo", True))

    @property
    def carpeta_relleno(self):
        return self.valores.get("carpeta_relleno") or ""

    def carpeta_para(self, numero):
        """Carpeta de relleno de la lista `numero` (la de la lista 1 si no tiene propia)."""
        propias = self.valores.get("carpetas_listas") or {}
        propia = str(propias.get(str(numero)) or "").strip() if isinstance(propias, dict) else ""
        return propia or self.carpeta_relleno


# ---------------------------------------------------------------------------
# Estado runtime que persiste entre vueltas del loop (no se guarda en disco,
# vive mientras el proceso Director esté corriendo).
# ---------------------------------------------------------------------------
class EstadoDirector:
    def __init__(self):
        self.eventos_recientes = []  # últimos N, para el status que lee el Core

    def registrar_evento(self, tipo, detalle):
        evento = {"tipo": tipo, "detalle": detalle, "hora": _ahora_iso()}
        self.eventos_recientes.append(evento)
        self.eventos_recientes = self.eventos_recientes[-20:]
        return evento


# ---------------------------------------------------------------------------
# CHECKS: cada uno recibe (estado_playout, cfg, runtime) y devuelve un evento
# (dict) o None. Agregar un check nuevo = escribir la función + registrarla
# en CHECKS más abajo. No hay que tocar el loop principal.
# ---------------------------------------------------------------------------
def check_scheduler_trabado(estado_playout, cfg, runtime):
    """Core ya detecta 'Playout sin reporte reciente' mirando updated_at.
    Lo que Core NO puede ver es este caso más sutil: el proceso sigue vivo
    y sigue actualizando updated_at cada segundo (el hilo de Tk anda bien),
    pero el hilo del loop_scheduler se trabó — 'restante' queda pegado en
    el mismo número mientras el motor sigue diciendo AL_AIRE."""
    ajustes = cfg.check("scheduler_trabado")
    if not ajustes.get("enabled", True) or not estado_playout:
        return None
    if estado_playout.get("estado_motor") != "AL_AIRE":
        runtime.__dict__.pop("_ultimo_restante", None)
        return None

    restante = estado_playout.get("restante")
    anterior = runtime.__dict__.get("_ultimo_restante")
    if restante != anterior:
        runtime._ultimo_restante = restante
        runtime._restante_desde = time.monotonic()
        return None

    desde = runtime.__dict__.get("_restante_desde", time.monotonic())
    umbral = ajustes.get("umbral_segundos_restante_pegado", 30)
    if time.monotonic() - desde > umbral:
        return {
            "tipo": "SCHEDULER_TRABADO",
            "detalle": f"'restante' sigue en {restante}s hace más de {umbral}s con el motor AL_AIRE",
        }
    return None


CHECKS = [check_scheduler_trabado]


# ---------------------------------------------------------------------------
# ACCIONES: hoy solo "avisar" (loguear + registrar evento para el Core).
# El día que sumes una acción real (por ejemplo un futuro "reiniciar algo"),
# se agrega una función acá y no hay que tocar los checks.
# ---------------------------------------------------------------------------
def accion_avisar(evento, runtime):
    registrado = runtime.registrar_evento(evento["tipo"], evento["detalle"])
    logging.getLogger("topopro.director").warning("%s: %s", registrado["tipo"], registrado["detalle"])


ACCIONES = {
    "avisar": accion_avisar,
}


def procesar_checks(estado_playout, cfg, runtime):
    for check in CHECKS:
        try:
            evento = check(estado_playout, cfg, runtime)
        except Exception as e:
            evento = {"tipo": "ERROR_CHECK", "detalle": f"{check.__name__}: {e}"}
        if evento:
            ACCIONES["avisar"](evento, runtime)


# ---------------------------------------------------------------------------
# Catálogo de relleno: qué archivos hay en la carpeta y cuánto dura cada uno.
# Se regenera solo cuando cambia el contenido de la carpeta (no en cada
# selección), usando ffprobe para la duración real.
# ---------------------------------------------------------------------------
EXTENSIONES_VALIDAS = {".mp4", ".mov", ".mkv", ".avi", ".mxf"}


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
    """Misma búsqueda que TopoPro Schedule: primero la copia oficial de bin
    que trae el instalador, después el PATH."""
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    candidatos = [
        base / "bin" / "ffprobe.exe", base / "bin" / "ffprobe",
        base / "ffprobe.exe", base / "ffprobe",
        base / "ffmpeg" / "bin" / "ffprobe.exe", base / "ffmpeg" / "bin" / "ffprobe",
    ]
    for c in candidatos:
        ok = _ffprobe_valido(c)
        if ok:
            return ok
    return _ffprobe_valido(shutil.which("ffprobe") or shutil.which("ffprobe.exe"))


def _duracion_con_ffprobe(path, ffprobe=None):
    ffprobe = ffprobe or find_ffprobe()
    if not ffprobe:
        return None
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


def diagnosticar_carpeta(carpeta_str):
    """Revisa una carpeta de relleno y devuelve qué le diría la ventana de
    configuración al cliente. nivel: 'ok' | 'aviso' | 'error'."""
    if not str(carpeta_str or "").strip():
        return {"nivel": "error", "mensaje": tr("diag_pick_folder"), "cantidad": 0, "total": 0}
    carpeta = Path(carpeta_str)
    if not carpeta.is_dir():
        return {"nivel": "error", "mensaje": tr("diag_no_folder"), "cantidad": 0, "total": 0}
    ffprobe = find_ffprobe()
    if not ffprobe:
        return {"nivel": "error", "cantidad": 0, "total": 0, "mensaje": tr("diag_no_ffprobe")}
    archivos = [p for p in sorted(carpeta.iterdir()) if p.suffix.lower() in EXTENSIONES_VALIDAS]
    if not archivos:
        return {"nivel": "error", "mensaje": tr("diag_no_videos"), "cantidad": 0, "total": 0}
    duraciones = [_duracion_con_ffprobe(p, ffprobe) for p in archivos]
    validas = [d for d in duraciones if d]
    ilegibles = len(duraciones) - len(validas)
    total = sum(validas)
    if not validas:
        return {"nivel": "error", "mensaje": tr("diag_all_unreadable"), "cantidad": 0, "total": 0}
    texto = tr("diag_summary", count=len(validas), min=total // 60, sec=total % 60)
    nivel = "ok"
    if ilegibles:
        texto += tr("diag_unreadable_suffix", n=ilegibles)
        nivel = "aviso"
    if total < 60:
        texto += tr("diag_low_material")
        nivel = "aviso"
    return {"nivel": nivel, "mensaje": texto, "cantidad": len(validas), "total": total}


class CatalogoRelleno:
    def __init__(self, index_file=RELLENO_INDEX_FILE):
        self.archivos = []  # [{"path": ..., "duracion": ...}]
        self._firma_carpeta = None
        self.index_file = index_file

    def _firma(self, carpeta: Path):
        try:
            return tuple(sorted((p.name, p.stat().st_mtime) for p in carpeta.iterdir()
                                 if p.suffix.lower() in EXTENSIONES_VALIDAS))
        except Exception:
            return None

    def refrescar_si_hace_falta(self, carpeta_str):
        if not carpeta_str:
            self.archivos = []
            return
        carpeta = Path(carpeta_str)
        if not carpeta.is_dir():
            self.archivos = []
            return
        firma = self._firma(carpeta)
        if firma == self._firma_carpeta and self.archivos:
            return  # no cambió nada, no vuelve a correr ffprobe

        ffprobe = find_ffprobe()
        nuevos = []
        indice_previo = {a["path"]: a["duracion"] for a in self.archivos}
        for p in sorted(carpeta.iterdir()):
            if p.suffix.lower() not in EXTENSIONES_VALIDAS:
                continue
            ruta = str(p)
            duracion = indice_previo.get(ruta)
            if duracion is None:
                duracion = _duracion_con_ffprobe(p, ffprobe)
            if duracion:
                nuevos.append({"path": ruta, "duracion": duracion})
        self.archivos = nuevos
        self._firma_carpeta = firma
        if self.index_file:
            escribir_json_atomico(self.index_file, {"carpeta": carpeta_str, "archivos": self.archivos})

    def _completar_repitiendo(self, base, objetivo, max_items=60):
        """Sigue agregando archivos (pueden repetirse) mientras entren en el
        tiempo que falta. Evita poner el mismo dos veces seguidas si hay otra
        opción, y nunca se pasa del objetivo."""
        elegidos = list(base)
        suma = sum(a["duracion"] for a in elegidos)
        while len(elegidos) < max_items:
            candidatos = [a for a in self.archivos if a["duracion"] <= objetivo - suma]
            if not candidatos:
                break
            ultimo = elegidos[-1]["path"] if elegidos else None
            preferidos = [a for a in candidatos if a["path"] != ultimo] or candidatos
            elegido = max(preferidos, key=lambda a: a["duracion"])
            elegidos.append(elegido)
            suma += elegido["duracion"]
        return elegidos

    def elegir_para(self, duracion_objetivo, tolerancia=0.05, permitir_repetir=True):
        if duracion_objetivo <= 0 or not self.archivos:
            return []

        # 1) ¿Hay un archivo solo que quede cerca? Es la opción más prolija.
        mejor_solo = min(self.archivos, key=lambda a: abs(a["duracion"] - duracion_objetivo))
        if abs(mejor_solo["duracion"] - duracion_objetivo) <= duracion_objetivo * tolerancia:
            return [mejor_solo]

        # 2) Combinación simple tipo mochila: nunca pasarse del objetivo.
        #    Con un catálogo chico (unas decenas de archivos) alcanza con
        #    fuerza bruta acotada a 4 elementos.
        candidatos = [a for a in self.archivos if a["duracion"] <= duracion_objetivo]
        if not candidatos:
            return []
        candidatos.sort(key=lambda a: -a["duracion"])

        mejor_combo, mejor_suma = [], 0

        def buscar(restantes, elegidos, suma, profundidad):
            nonlocal mejor_combo, mejor_suma
            if suma > mejor_suma:
                mejor_combo, mejor_suma = list(elegidos), suma
            if profundidad >= 4 or suma >= duracion_objetivo * (1 - tolerancia):
                return
            for i, cand in enumerate(restantes):
                if suma + cand["duracion"] > duracion_objetivo:
                    continue
                buscar(restantes[i + 1:], elegidos + [cand], suma + cand["duracion"], profundidad + 1)

        buscar(candidatos, [], 0, 0)
        if permitir_repetir and mejor_suma < duracion_objetivo * (1 - tolerancia):
            return self._completar_repitiendo(mejor_combo, duracion_objetivo)
        return mejor_combo


class CatalogosPorCarpeta:
    """Un catálogo por carpeta de relleno (las listas pueden compartir carpeta)."""

    def __init__(self, principal: CatalogoRelleno):
        self.principal = principal
        self.carpeta_principal = None
        self.otros = {}

    def para(self, carpeta, carpeta_principal):
        if carpeta == carpeta_principal:
            return self.principal
        if carpeta not in self.otros:
            self.otros[carpeta] = CatalogoRelleno(index_file=None)
        return self.otros[carpeta]

    def refrescar(self, cfg):
        principal = cfg.carpeta_relleno
        self.principal.refrescar_si_hace_falta(principal)
        usadas = {cfg.carpeta_para(n) for n in LISTAS} - {principal}
        for carpeta in usadas:
            self.para(carpeta, principal).refrescar_si_hace_falta(carpeta)
        for carpeta in list(self.otros):
            if carpeta not in usadas:
                del self.otros[carpeta]


def atender_solicitudes_listas(catalogos: CatalogosPorCarpeta, cfg, runtime):
    """Pedidos de reemplazo de las 4 listas: cada una con su carpeta."""
    permitir = cfg.valores.get("relleno_permitir_repetir", True)
    for numero in LISTAS:
        archivo = solicitud_lista_file(numero)
        if not archivo.exists():
            continue
        catalogo = catalogos.para(cfg.carpeta_para(numero), cfg.carpeta_relleno)
        atender_solicitud_relleno(catalogo, runtime, permitir, solicitud_file=archivo,
                                  respuesta_file=respuesta_lista_file(numero), lista=numero)


def atender_solicitud_relleno(catalogo: CatalogoRelleno, runtime, permitir_repetir=True,
                              solicitud_file=None, respuesta_file=None, lista=None):
    """Si Playout dejó un pedido de relleno, lo resuelve y contesta.
    Nunca le habla a vMix: solo decide QUÉ usar, Playout es quien lo ejecuta.
    Las rutas van como están en la carpeta; la lista las adapta a su mezclador."""
    RELLENO_SOLICITUD = solicitud_file or RELLENO_SOLICITUD_FILE
    RELLENO_RESPUESTA = respuesta_file or RELLENO_RESPUESTA_FILE
    solicitud = leer_json(RELLENO_SOLICITUD)
    if not solicitud:
        return
    try:
        objetivo = int(solicitud.get("duracion_objetivo") or 0)
        item_id = solicitud.get("item_id")
        seleccion = catalogo.elegir_para(objetivo, permitir_repetir=permitir_repetir)
        respuesta = {
            "item_id": item_id,
            "duracion_objetivo": objetivo,
            "archivos": seleccion,
            "duracion_total": sum(a["duracion"] for a in seleccion),
            "resuelto_en": _ahora_iso(),
        }
        escribir_json_atomico(RELLENO_RESPUESTA, respuesta)
        cual = f"Lista {lista}: " if lista else ""
        if not seleccion:
            runtime.registrar_evento(
                "RELLENO_SIN_OPCIONES",
                f"{cual}Item {item_id}: no hay archivos de relleno que entren en {objetivo}s",
            )
        else:
            runtime.registrar_evento(
                "RELLENO_REEMPLAZO",
                f"{cual}falta un archivo de {objetivo}s: se reemplaza con {len(seleccion)} video(s)",
            )
    finally:
        try:
            RELLENO_SOLICITUD.unlink(missing_ok=True)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Publicación de estado para que el Core lo lea y lo empuje al celular.
# ---------------------------------------------------------------------------
def publicar_estado_director(runtime, estado_playout, activo=True):
    payload = {
        "format": "topopro-director-status",
        "version": 1,
        "updated_at": _ahora_iso(),
        "pid": os.getpid(),
        "activo": activo,
        "playout_visible": estado_playout is not None,
        "eventos_recientes": runtime.eventos_recientes,
    }
    escribir_json_atomico(DIRECTOR_STATUS_FILE, payload)


# ---------------------------------------------------------------------------
# Loop principal.
# ---------------------------------------------------------------------------
def _bloquear_instancia_unica(path: Path):
    """Evita dos Directors a la vez (competirían por las solicitudes de
    relleno). El SO libera el bloqueo solo, aunque el proceso muera mal."""
    handle = open(path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0, 2)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def _configurar_log():
    from logging.handlers import RotatingFileHandler
    logger = logging.getLogger("topopro.director")
    logger.setLevel(logging.INFO)
    handler = RotatingFileHandler(DIRECTOR_DIR / "director.log", maxBytes=1_000_000,
                                  backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    return logger


def bucle_guardia(cfg, runtime, catalogo, logger, detener):
    """El motor en sí, sin nada de UI. Corre en un hilo de fondo mientras la
    ventana vive en el hilo principal — igual que Playout separa su
    loop_scheduler de la interfaz."""
    logger.info("Guardia arrancada. Config: %s", DIRECTOR_CONFIG_FILE)
    catalogos = CatalogosPorCarpeta(catalogo)
    while not detener.is_set():
        try:
            cfg.recargar_si_cambio()
            estado_playout = leer_json(PLAYOUT_STATUS_FILE)
            if not cfg.activo:
                runtime.eventos_recientes = []
                runtime.__dict__.pop("_ultimo_restante", None)
                runtime.__dict__.pop("_restante_desde", None)
                publicar_estado_director(runtime, estado_playout, activo=False)
            else:
                catalogos.refrescar(cfg)
                procesar_checks(estado_playout, cfg, runtime)
                atender_solicitud_relleno(catalogo, runtime,
                                          cfg.valores.get("relleno_permitir_repetir", True))
                atender_solicitudes_listas(catalogos, cfg, runtime)
                publicar_estado_director(runtime, estado_playout)
        except Exception:
            logger.exception("Error en el ciclo de Director")
        detener.wait(CICLO_SEGUNDOS)
    logger.info("Guardia detenida.")


def main():
    minimizado = "--minimizado" in sys.argv
    lock = _bloquear_instancia_unica(DIRECTOR_DIR / "director_instance.lock")
    if lock is None:
        return  # ya hay un Director corriendo
    logger = _configurar_log()

    from topopro_director_ui import VentanaDirector  # import tardío: no hace falta Tk para el motor solo

    cfg = ConfigDirector()
    runtime = EstadoDirector()
    catalogo = CatalogoRelleno()
    detener = threading.Event()
    hilo = threading.Thread(target=bucle_guardia, args=(cfg, runtime, catalogo, logger, detener), daemon=True)
    hilo.start()

    def al_salir():
        detener.set()
        # Salir de Director lo apaga: el interruptor DIRECTOR de Playout lo sigue y
        # al volver a prenderlo desde ahí, Director se abre de nuevo.
        try:
            datos = leer_json(DIRECTOR_CONFIG_FILE)
            datos = datos if isinstance(datos, dict) else dict(CONFIG_POR_DEFECTO)
            datos["activo"] = False
            escribir_json_atomico(DIRECTOR_CONFIG_FILE, datos)
            publicar_estado_director(runtime, None, activo=False)
        except Exception:
            logger.exception("No se pudo guardar el apagado de Director")
        lock.close()

    root = tk.Tk()
    VentanaDirector(root, cfg, al_salir_definitivo=al_salir)
    if minimizado:
        root.after(0, root.iconify)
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
