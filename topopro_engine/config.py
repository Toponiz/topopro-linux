"""Configuración y sesión del motor en ProgramData\\TopoPro\\Engine (como el resto de la suite)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .core import DEFAULT_FORMAT, FORMATS

# Una sola carpeta para el motor unificado. Las de las copias de prueba (EngineNuevo, EngineL)
# solo se leen la primera vez, para seguir con la configuración con la que se estaba trabajando.
# TOPOPRO_ENGINE_DATA: otra carpeta de configuración, para probar una copia del motor sin tocar la real.
if os.environ.get("TOPOPRO_ENGINE_DATA"):
    ENGINE_DIR = Path(os.environ["TOPOPRO_ENGINE_DATA"])
elif os.name == "nt":
    ENGINE_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro" / "Engine"
else:   # Linux: el servicio usa /var/lib/topopro-engine (TOPOPRO_ENGINE_DATA en el .service)
    ENGINE_DIR = Path.home() / ".topopro" / "engine"
OLD_DIRS = (ENGINE_DIR.with_name("EngineNuevo"), ENGINE_DIR.with_name("EngineL"))
CONFIG_FILE = ENGINE_DIR / "engine_config.json"
LOG_FILE = ENGINE_DIR / "engine.log"

# Stingers y publicidades de prueba que vienen con la suite: el instalador los deja junto al .exe;
# desde el código, en la carpeta del motor.
BUNDLE_DIR = (Path(sys.executable).parent if getattr(sys, "frozen", False)
              else Path(__file__).resolve().parent.parent)
STINGER_DIR = BUNDLE_DIR / "stingers"
BUNDLED_STINGERS = (("topopro_tv_stinger.mov", 700), ("topopro_tv_stinger_2.mov", 700))
LBAR_DIR = BUNDLE_DIR / "publicidades"
BUNDLED_LBARS = {"br": "L_abajo_derecha.mov", "bl": "L_abajo_izquierda.mov",
                 "tr": "L_arriba_derecha.mov", "tl": "L_arriba_izquierda.mov"}


# Botones de transición 1 a 4 (efecto y duración), como en vMix; "cut" es un corte.
DEFAULT_TRANSITIONS = [{"effect": "fade", "ms": 500}, {"effect": "wipe_right", "ms": 500},
                       {"effect": "slide_left", "ms": 700}, {"effect": "zoom", "ms": 800}]
EXTRA_STREAMS = 2       # destinos de stream además del principal (vMix tiene 3 en total)


def stream_target(url, key=""):
    """Destino completo: la URL del servidor y, si se cargó aparte, la clave al final."""
    url, key = str(url or "").strip(), str(key or "").strip()
    if not url or not key:
        return url
    return url.rstrip("/") + "/" + key.lstrip("/")


def stream_destinations(config):
    """[(clave de la salida, destino)] de los 3 streams; destino vacío = sin configurar.
    Los adicionales usan la misma calidad que el principal."""
    main = config.get("stream") or {}
    found = [("stream", stream_target(main.get("url"), main.get("key")))]
    for index, extra in enumerate(config.get("streams_extra") or []):
        found.append((f"stream{index + 2}", stream_target(extra.get("url"), extra.get("key"))))
    return found


def default_stingers():
    """Slots de fábrica: los stingers incluidos que estén en disco y el resto vacío."""
    found = [{"path": str(STINGER_DIR / name), "cut_ms": cut} for name, cut in BUNDLED_STINGERS
             if (STINGER_DIR / name).is_file()]
    return (found + [{"path": "", "cut_ms": 500} for _ in range(4)])[:4]


DEFAULTS = {
    "format": DEFAULT_FORMAT,
    # Último --format de la línea de comandos (servidor): si no cambió, manda el formato elegido en el panel web.
    "format_args": "",
    "api": "127.0.0.1:8088",   # IP:puerto de la API HTTP (solo esta PC); en Playout va http://IP:puerto/api
    "api_allow": "local",    # quién puede usarla: local (esta PC y la red local), * (cualquiera) o IPs/redes
    "api_password": "",      # vacía = sin contraseña; si no, Password=... en la llamada o usuario/clave HTTP
    "encoder": "auto",       # x264 (CPU), nvenc (GPU NVIDIA), amf (GPU AMD); auto elige NVENC si está
    "fade_ms": 500,
    "effect": "wipe_right",  # transición del botón EFECTO
    "stingers": default_stingers(),   # video con transparencia (MOV) y punto de corte
    "audio_monitor": True,
    "high_priority": True,   # proceso por encima de lo normal (render y salidas van siempre en prioridad alta)
    "input_list": False,     # entradas en lista, sin miniaturas (menos consumo)
    "ndi_name": "TopoPro Engine",
    "streams_extra": [{"url": "", "key": ""} for _ in range(EXTRA_STREAMS)],   # streams 2 y 3
    "transitions": [dict(t) for t in DEFAULT_TRANSITIONS],
    "last_preset": "",       # último show guardado o abierto (LastPreset)
    "stream": {"url": "", "key": "", "video_kbps": 6000, "audio_kbps": 192, "extra": "",
               # Calidad del stream; 0, "" y "auto" dejan el valor del motor o del codificador.
               "width": 0, "height": 0, "aspect": "original", "profile": "auto", "level": "auto", "preset": "",
               "keyframe_seconds": 2, "threads": 0, "strict_cbr": False, "nal_cbr": False, "keyframe_aligned": False},
    "inputs": [],
    "buses": {},             # buses de audio A..G: {"A": {"volume", "muted", "send"}}
    "output_audio": {},      # de qué bus sale el audio de cada salida ({"record": "A"}); sin clave, el master
    "data_sources": [],      # fuentes de datos (CSV/Excel → títulos), ver datasources.py
    "tcp_port": 8099,        # API TCP (la de vMix: SUBSCRIBE TALLY, ACTS...) en la IP de la API HTTP; 0 = apagada
    # L de publicidad: última publicidad elegida, dónde va la L, tamaño del video (0..1) y animación (ms).
    "lbar": {"source": "", "position": "br", "size": 0.75, "ms": 800},
    # Panel web (motor sin pantalla): puerto, usuario y contraseña (PBKDF2; vacía = se genera al arrancar).
    "panel": {"port": 8100, "user": "admin", "hash": ""},
}


def _read(path):
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return stored if isinstance(stored, dict) else None


def _initial_config():
    """Configuración guardada de la que arranca el motor.

    Una vez que el motor unificado guardó la suya (lleva la clave "lbar"), esa. La primera vez,
    la más reciente entre la del motor estable y las de las copias de prueba: así siguen las
    entradas y la L con las que se estaba trabajando.
    """
    own = _read(CONFIG_FILE)
    if own is not None and "lbar" in own:
        return own
    candidates = [path for path in [CONFIG_FILE] + [d / "engine_config.json" for d in OLD_DIRS] if path.is_file()]
    for path in sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True):
        stored = _read(path)
        if stored is not None:
            return stored
    return {}


def load_config():
    config = json.loads(json.dumps(DEFAULTS))
    stored = _initial_config()
    for key, value in stored.items():
        if key in ("stream", "lbar", "panel") and isinstance(value, dict):
            config[key].update(value)
        elif key in config:
            config[key] = value
    if not config["stream"].get("video_kbps"):
        config["stream"]["video_kbps"] = DEFAULTS["stream"]["video_kbps"]
    slots = [entry for entry in config["stingers"] if isinstance(entry, dict)] if isinstance(config["stingers"], list) else []
    config["stingers"] = [{"path": str(slot.get("path", "")), "cut_ms": int(slot.get("cut_ms", 500) or 0)}
                          for slot in (slots + [{}] * 4)[:4]]
    if not config["lbar"].get("source"):
        # Sin publicidad elegida: la L de prueba de la esquina configurada, si vino con la suite.
        bundled = LBAR_DIR / BUNDLED_LBARS.get(config["lbar"].get("position"), BUNDLED_LBARS["br"])
        if bundled.is_file():
            config["lbar"]["source"] = str(bundled)
    for key in ("buses", "output_audio"):
        if not isinstance(config[key], dict):
            config[key] = {}
    if not isinstance(config["data_sources"], list):
        config["data_sources"] = []
    try:
        config["tcp_port"] = max(0, min(65535, int(config["tcp_port"])))
    except (TypeError, ValueError):
        config["tcp_port"] = DEFAULTS["tcp_port"]
    if config["format"] not in FORMATS:
        config["format"] = DEFAULT_FORMAT
    extras = [e for e in config["streams_extra"] if isinstance(e, dict)] if isinstance(config["streams_extra"], list) else []
    config["streams_extra"] = [{"url": str(e.get("url", "")), "key": str(e.get("key", ""))}
                               for e in (extras + [{}] * EXTRA_STREAMS)[:EXTRA_STREAMS]]
    buttons = config["transitions"] if isinstance(config["transitions"], list) else []
    config["transitions"] = [
        {"effect": str(entry.get("effect") or default["effect"]), "ms": int(entry.get("ms", default["ms"]) or 0)}
        for entry, default in zip([e if isinstance(e, dict) else {} for e in buttons] + [{}] * 4, DEFAULT_TRANSITIONS)]
    if "transitions" not in stored and stored.get("effect"):
        config["transitions"][1]["effect"] = stored["effect"]     # el antiguo botón EFECTO pasa al 2
    return config


def save_config(config):
    ENGINE_DIR.mkdir(parents=True, exist_ok=True)
    temp = CONFIG_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, CONFIG_FILE)
