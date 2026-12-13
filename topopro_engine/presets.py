"""Shows guardados (los "presets" de vMix): todas las entradas con sus opciones, los botones de
transición, los stingers, la L y lo que estaba en preview y en programa, en un archivo .json.
Sirve para tener armado cada programa (noticiero, deportes, publicidad) y abrirlo de una vez."""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

log = logging.getLogger("engine.presets")

PRESET_DIR = Path.home() / "Documents" / "TopoPro Engine" / "Shows"
VERSION = 1


def new_preset_path():
    PRESET_DIR.mkdir(parents=True, exist_ok=True)
    return PRESET_DIR / time.strftime("show_%Y%m%d_%H%M%S.json")


def save_preset(engine, config, path=None):
    """Guarda el show actual; devuelve la ruta. Queda como "último show" para LastPreset."""
    path = Path(path) if path else new_preset_path()
    with engine.lock:
        data = {
            "version": VERSION, "format": engine.fmt.name,
            "inputs": engine.to_config(),
            "transitions": [dict(entry) for entry in engine.transitions],
            "stingers": [{"path": slot["path"], "cut_ms": slot["cut_ms"]} for slot in engine.stingers],
            "lbar": dict(engine.lbar),
            "master_volume": engine.master_volume,
            "buses": engine.buses_config(),
            "output_audio": dict(engine.output_audio),
            "preview": engine.preview.key if engine.preview is not None else None,
            "program": engine.program.key if engine.program is not None else None,
        }
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)
    config["last_preset"] = str(path)
    log.info("Show guardado: %s", path)
    return path


def open_preset(engine, config, path):
    """Reemplaza todas las entradas por las del show y deja preview y programa como estaban."""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("inputs"), list):
        raise ValueError(f"no es un show de TopoPro Engine: {path}")
    if data.get("format") and data["format"] != engine.fmt.name:
        log.warning("El show %s se armó en %s y el motor está en %s", path.name, data["format"], engine.fmt.name)
    for number in list(engine.inputs):
        engine.remove_input(number)
    engine.load_inputs(data["inputs"])
    with engine.lock:
        for entry, stored in zip(engine.transitions, data.get("transitions") or []):
            if isinstance(stored, dict):            # en el lugar: es la misma lista de la configuración
                entry.update(effect=str(stored.get("effect", entry["effect"])), ms=int(stored.get("ms", entry["ms"])))
        engine.master_volume = float(data.get("master_volume", engine.master_volume))
        if isinstance(data.get("buses"), dict):         # shows viejos: los buses quedan como estaban
            engine.load_buses(data["buses"])
        if isinstance(data.get("output_audio"), dict):
            engine.output_audio.clear()
            engine.load_output_audio(data["output_audio"])
    stingers = [s for s in data.get("stingers") or [] if isinstance(s, dict)][:len(engine.stingers)]
    for slot, entry in enumerate(stingers):
        engine.set_stinger(slot, entry.get("path", ""), entry.get("cut_ms", 500))
    if stingers and "stingers" in config:
        config["stingers"] = [{"path": s.get("path", ""), "cut_ms": int(s.get("cut_ms", 500))} for s in stingers]
    lbar = data.get("lbar")
    if isinstance(lbar, dict):
        engine.set_lbar(lbar.get("source", ""), lbar.get("position"), lbar.get("size"), lbar.get("ms"))
    preview, program = engine.by_key(data.get("preview")), engine.by_key(data.get("program"))
    if program is not None:
        engine.take(program.number)
    if preview is not None:
        engine.set_preview(preview.number)
    config["last_preset"] = str(path)
    log.info("Show abierto: %s (%d entradas)", path, len(engine.inputs))
