"""Idioma compartido por toda la suite: un solo archivo de config
(%PROGRAMDATA%/TopoPro/config.json) que ya escribe el instalador/Playout,
y que cada programa lee para decidir es/en/pt."""
import json
import os
from pathlib import Path

LANG_CONFIG_FILE = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro" / "config.json"


def current_language():
    try:
        value = str(json.loads(LANG_CONFIG_FILE.read_text(encoding="utf-8")).get("language", "es")).lower()
        return value if value in ("es", "en", "pt") else "es"
    except Exception:
        return "es"


def make_translator(translations: dict):
    """translations: {"es": {...}, "en": {...}, "pt": {...}}.
    Devuelve tr(key, **kwargs) ya resuelto al idioma configurado."""
    lang = current_language()
    table = translations.get(lang) or translations["es"]

    def tr(key, **kwargs):
        text = table.get(key, translations["es"].get(key, key))
        return text.format(**kwargs) if kwargs else text
    return tr
