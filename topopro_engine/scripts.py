"""Scripts de automatización (los "Scripts" de vMix, con un formato propio y simple).

Un script es un archivo de texto en Documentos\\TopoPro Engine\\Scripts\\<nombre>.txt con una
orden por línea:

    # comentario
    Function=Cut&Input=Negro          llamada a la API, igual que en la URL
    Function=OverlayInput1In&Input=Zócalo
    Wait 5000                         espera en milisegundos (también Sleep)
    Loop                              vuelve a empezar desde la primera línea

Cada script corre en su propio hilo y se puede frenar en cualquier espera. Si una línea falla,
queda en el log y el script sigue con la siguiente (una automatización no se corta por una
entrada que no está).
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from urllib.parse import parse_qs

log = logging.getLogger("engine.scripts")

SCRIPT_DIR = Path.home() / "Documents" / "TopoPro Engine" / "Scripts"
MAX_WAIT_MS = 24 * 3600 * 1000
PARAM_NAMES = {"function": "Function", "input": "Input", "value": "Value", "duration": "Duration",
               "selectedname": "SelectedName", "position": "Position", "size": "Size",
               "transition": "Transition"}


class ScriptError(Exception):
    pass


def parse_script(text):
    """Texto del script → lista de órdenes: ("call", params), ("wait", ms) o ("loop", None)."""
    steps = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(("#", "'", "//")):
            continue
        word, _, rest = line.partition(" ")
        if word.lower() in ("wait", "sleep"):
            try:
                ms = int(float(rest.strip().replace(",", ".")))
            except ValueError:
                raise ScriptError(f"línea {number}: la espera tiene que ser en milisegundos") from None
            steps.append(("wait", max(0, min(MAX_WAIT_MS, ms))))
        elif line.lower() == "loop":
            steps.append(("loop", None))
        else:
            params = {PARAM_NAMES.get(key.lower(), key): values[-1]
                      for key, values in parse_qs(line.lstrip("?"), keep_blank_values=True).items()}
            if not params.get("Function"):
                raise ScriptError(f"línea {number}: falta Function= ({line})")
            steps.append(("call", params))
    return steps


def script_path(name, folder=None):
    """Nombre del script (con o sin .txt) o ruta completa → archivo."""
    text = str(name or "").strip()
    if not text:
        raise ScriptError("falta el nombre del script")
    path = Path(text)
    if path.is_absolute():
        return path
    return (Path(folder) if folder else SCRIPT_DIR) / (text if path.suffix else text + ".txt")


class _Run:
    def __init__(self, name, steps):
        self.name, self.steps = name, steps
        self.stop = threading.Event()
        self.thread = None


class ScriptRunner:
    """Corre los scripts; `execute` es la función de la API que ejecuta cada llamada."""

    def __init__(self, execute, folder=None):
        self.execute = execute
        self.folder = folder
        self._lock = threading.Lock()
        self._runs = {}             # nombre en minúsculas → _Run

    def start(self, name, text=None):
        """Arranca el script `name` (si ya corría, vuelve a empezar). `text` evita leer el archivo."""
        if text is None:
            path = script_path(name, self.folder)
            try:
                text = path.read_text(encoding="utf-8-sig")
            except OSError:
                raise ScriptError(f"no se encontró el script {path}") from None
            label = path.stem
        else:
            label = str(name)
        run = _Run(label, parse_script(text))
        self.stop(label)
        with self._lock:
            self._runs[label.lower()] = run
        run.thread = threading.Thread(target=self._run, args=(run,), daemon=True, name=f"script {label}")
        run.thread.start()
        return run

    def stop(self, name):
        with self._lock:
            run = self._runs.pop(Path(str(name)).stem.lower(), None)
        if run is not None:
            run.stop.set()
        return run is not None

    def stop_all(self):
        with self._lock:
            runs, self._runs = list(self._runs.values()), {}
        for run in runs:
            run.stop.set()

    def running(self):
        with self._lock:
            return sorted(run.name for run in self._runs.values())

    def _run(self, run):
        log.info("Script %s: empieza (%d órdenes)", run.name, len(run.steps))
        index = 0
        while index < len(run.steps) and not run.stop.is_set():
            kind, value = run.steps[index]
            index += 1
            if kind == "wait":
                run.stop.wait(value / 1000.0)
            elif kind == "loop":
                index = 0
                if not any(step[0] == "wait" for step in run.steps):
                    run.stop.wait(0.04)     # un Loop sin esperas no puede comerse la CPU
            else:
                try:
                    self.execute(dict(value))
                except Exception as exc:
                    log.warning("Script %s: %s falló: %s", run.name, value.get("Function"), exc)
        with self._lock:
            if self._runs.get(run.name.lower()) is run:
                del self._runs[run.name.lower()]
        log.info("Script %s: %s", run.name, "frenado" if run.stop.is_set() else "terminó")
