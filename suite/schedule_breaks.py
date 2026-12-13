"""Tandas automáticas: el bloque de grilla cierra siempre justo, al segundo.

El usuario define el bloque (por ejemplo 60:00) y cuántas tandas lleva; acá se
calcula, con la duración real del archivo, cuánto dura cada tramo de contenido
y cada tanda. Si el contenido no entra en un bloque, se divide en varios
bloques de grilla ("split") o se usa un solo bloque más largo ("extend").
Sin Tk ni archivos: lo usan los diálogos (vista previa) y el generador."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from topopro_i18n import make_translator

LONG_MODES = ("ask", "split", "extend")

_tr = make_translator({
    "es": {
        "bad_duration": "La duración del contenido tiene que ser mayor que cero.",
        "bad_slot": "El bloque de grilla tiene que ser mayor que cero.",
        "bad_count": "La cantidad de tandas no puede ser negativa.",
        "bad_range": "La tanda mínima no puede ser mayor que la máxima.",
        "no_room": "Las tandas mínimas ({total}) no entran en un bloque de {slot}.",
        "fill": "Las tandas llegan al máximo: sobran {fill} por bloque, que se completan con relleno.",
        "split": "El contenido no entra en un bloque de {slot}: se divide en {count} bloques.",
        "extend": "El contenido no entra en un bloque de {slot}: se usa un bloque de {length}.",
    },
    "en": {
        "bad_duration": "The content duration must be greater than zero.",
        "bad_slot": "The grid block must be greater than zero.",
        "bad_count": "The number of breaks cannot be negative.",
        "bad_range": "The minimum break cannot be longer than the maximum.",
        "no_room": "The minimum breaks ({total}) don't fit in a {slot} block.",
        "fill": "Breaks reach the maximum: {fill} per block are left over and filled with filler.",
        "split": "The content doesn't fit in a {slot} block: it is split into {count} blocks.",
        "extend": "The content doesn't fit in a {slot} block: a {length} block is used.",
    },
    "pt": {
        "bad_duration": "A duração do conteúdo deve ser maior que zero.",
        "bad_slot": "O bloco da grade deve ser maior que zero.",
        "bad_count": "A quantidade de intervalos não pode ser negativa.",
        "bad_range": "O intervalo mínimo não pode ser maior que o máximo.",
        "no_room": "Os intervalos mínimos ({total}) não cabem em um bloco de {slot}.",
        "fill": "Os intervalos chegam ao máximo: sobram {fill} por bloco, completados com preenchimento.",
        "split": "O conteúdo não cabe em um bloco de {slot}: é dividido em {count} blocos.",
        "extend": "O conteúdo não cabe em um bloco de {slot}: é usado um bloco de {length}.",
    },
})


def clock(seconds: int) -> str:
    """Segundos → "m:ss" o "h:mm:ss" para mostrar."""
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def split_evenly(total: int, count: int) -> list[int]:
    """Reparte `total` segundos en `count` partes que difieren a lo sumo en 1."""
    base, extra = divmod(int(total), count)
    return [base + (1 if index < extra else 0) for index in range(count)]


def _round_up(seconds: int, step: int) -> int:
    return math.ceil(seconds / step) * step


@dataclass
class SlotPlan:
    length: int          # duración total del bloque: contenido + tandas + relleno
    parts: list[int]     # tramos de contenido, en orden
    breaks: list[int]    # tanda después de cada tramo salvo el último
    fill: int = 0        # sobrante al final del bloque (tandas topeadas en el máximo)

    @property
    def content(self) -> int:
        return sum(self.parts)


@dataclass
class BreakPlan:
    slots: list[SlotPlan]
    warnings: list[str] = field(default_factory=list)

    @property
    def span(self) -> int:
        return sum(slot.length for slot in self.slots)


def _slot(length: int, content: int, count: int, max_break: int) -> SlotPlan:
    advertising = length - content
    if count == 0:
        return SlotPlan(length, [content], [], advertising)
    breaks, fill = split_evenly(advertising, count), 0
    if max_break and breaks[0] > max_break:
        breaks, fill = [max_break] * count, advertising - max_break * count
    return SlotPlan(length, split_evenly(content, count + 1), breaks, fill)


def plan_breaks(duration: int, slot: int = 3600, breaks: int = 3, min_break: int = 0,
                max_break: int = 0, long_mode: str = "split", round_to: int = 1800) -> BreakPlan:
    """Plan de bloques para un archivo de `duration` segundos.

    Cada tanda dura al menos 1 segundo (o `min_break`). Lo que excede
    `max_break` queda como relleno al final del bloque, así el bloque cierra
    igual. `long_mode` decide qué pasa si no entra: "split" (varios bloques
    de `slot`) o "extend" (un bloque redondeado hacia arriba a `round_to`)."""
    duration, slot, breaks = int(duration), int(slot), int(breaks)
    min_break, max_break = max(0, int(min_break)), max(0, int(max_break))
    if duration <= 0:
        raise ValueError(_tr("bad_duration"))
    if slot <= 0:
        raise ValueError(_tr("bad_slot"))
    if breaks < 0:
        raise ValueError(_tr("bad_count"))
    if max_break and min_break > max_break:
        raise ValueError(_tr("bad_range"))
    shortest = max(min_break, 1) if breaks else 0
    reserve = breaks * shortest
    if reserve >= slot:
        raise ValueError(_tr("no_room", total=clock(reserve), slot=clock(slot)))
    warnings = []
    if duration + reserve <= slot:
        slots = [_slot(slot, duration, breaks, max_break)]
    elif long_mode == "extend":
        step = max(60, int(round_to) or slot)
        count = breaks
        for _ in range(4):  # más largo → más tandas → puede crecer un escalón más
            length = _round_up(duration + count * shortest, step)
            count = max(breaks, round(breaks * length / slot))
        length = _round_up(duration + count * shortest, step)
        slots = [_slot(length, duration, count, max_break)]
        warnings.append(_tr("extend", slot=clock(slot), length=clock(length)))
    else:
        pieces = math.ceil(duration / (slot - reserve))
        slots = [_slot(slot, part, breaks, max_break) for part in split_evenly(duration, pieces)]
        warnings.append(_tr("split", slot=clock(slot), count=pieces))
    fills = [item.fill for item in slots if item.fill]
    if fills:
        warnings.append(_tr("fill", fill=clock(max(fills))))
    return BreakPlan(slots, warnings)


def nth_break(adverts, index: int) -> int:
    """Tanda número `index` en modo manual: `adverts` es un valor o una lista
    ("3:20 / 3:20 / 3:00"); pasada la lista se repite la última."""
    if isinstance(adverts, int):
        return adverts
    return adverts[min(index, len(adverts) - 1)]


def manual_span(duration: int, block: int, adverts) -> int:
    """Duración total en modo manual: una tanda cada `block` de contenido."""
    if duration <= 0:
        return 0
    cuts = (duration - 1) // max(1, block)
    return duration + sum(nth_break(adverts, index) for index in range(cuts))
