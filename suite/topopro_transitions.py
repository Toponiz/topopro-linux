"""Transiciones de entrada de Schedule (funciones de TopoPro Engine), compartidas por editor y generador."""
from topopro_i18n import current_language

# Función de TopoPro Engine → nombre visible, por idioma.
_LABELS = {
    "es": {
        "Cut": "Corte", "Fade": "Fundido",
        "Wipe": "Barrido →", "WipeReverse": "Barrido ←", "VerticalWipe": "Barrido ↓", "VerticalWipeReverse": "Barrido ↑",
        "Slide": "Deslizar ←", "SlideReverse": "Deslizar →", "VerticalSlide": "Deslizar ↑", "VerticalSlideReverse": "Deslizar ↓",
    },
    "en": {
        "Cut": "Cut", "Fade": "Fade",
        "Wipe": "Wipe →", "WipeReverse": "Wipe ←", "VerticalWipe": "Wipe ↓", "VerticalWipeReverse": "Wipe ↑",
        "Slide": "Slide ←", "SlideReverse": "Slide →", "VerticalSlide": "Slide ↑", "VerticalSlideReverse": "Slide ↓",
    },
    "pt": {
        "Cut": "Corte", "Fade": "Fusão",
        "Wipe": "Cortina →", "WipeReverse": "Cortina ←", "VerticalWipe": "Cortina ↓", "VerticalWipeReverse": "Cortina ↑",
        "Slide": "Deslizar ←", "SlideReverse": "Deslizar →", "VerticalSlide": "Deslizar ↑", "VerticalSlideReverse": "Deslizar ↓",
    },
}
_COMMON = {"Zoom": "Zoom", "Stinger1": "Stinger 1", "Stinger2": "Stinger 2", "Stinger3": "Stinger 3", "Stinger4": "Stinger 4"}
for _labels in _LABELS.values():
    _labels.update(_COMMON)

TRANSITION_LABELS = _LABELS.get(current_language(), _LABELS["es"])
TRANSITIONS = list(TRANSITION_LABELS)
DEFAULT_TRANSITION_MS = 1000


def clean_transition(value):
    """Acepta el nombre de la función o el visible en cualquier idioma; lo desconocido es Corte."""
    value = str(value or "").strip().lower()
    for labels in _LABELS.values():
        found = next((t for t, label in labels.items() if value in (t.lower(), label.lower())), None)
        if found:
            return found
    return "Cut"


def clean_transition_ms(value):
    try:
        return max(0, min(10000, int(value)))
    except (TypeError, ValueError):
        return DEFAULT_TRANSITION_MS
