"""Generador de stingers con logo propio: franjas diagonales o pentágono, en MOV ProRes 4444 con transparencia.

El motor lo corre en otro proceso (TopoPro_Engine --make-stinger receta.json salida.mov) para no quitarle CPU
al aire. La receta queda al lado del video (mismo nombre, .json) y así se puede volver a editar.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SECONDS = 1.5
T_IN, T_OUT = 0.5, 1.0          # entre ambos la pantalla está tapada
CUT_MS = 700                    # punto de corte que conviene en el motor
STYLES = {"franjas": "Franjas diagonales", "pentagono": "Pentágono"}
PALETTE = ["#ff3b3b", "#f3b400", "#00cda5", "#9346ff", "#83c913"]
PANELS = {"franjas": "#f7f8fa", "pentagono": "#101419"}
FONTS = (r"C:\Windows\Fonts\seguibl.ttf", r"C:\Windows\Fonts\ariblk.ttf", r"C:\Windows\Fonts\arialbd.ttf")
CLEAR = (0, 0, 0, 0)
_HEX = re.compile(r"#[0-9a-fA-F]{6}")


def default_recipe(style="franjas"):
    """Sin logo elegido se usa el de TopoPro."""
    return {"style": style, "logo": "", "text": "TOPOPRO", "accent": "TV", "colors": list(PALETTE),
            "panel": PANELS[style], "sound": True}


def clean(recipe):
    out = default_recipe(recipe.get("style") if recipe.get("style") in STYLES else "franjas")
    out["logo"] = str(recipe.get("logo") or "")
    out["text"], out["accent"] = str(recipe.get("text", out["text"])), str(recipe.get("accent", out["accent"]))
    colors = recipe.get("colors")
    if isinstance(colors, list) and len(colors) == 5 and all(_HEX.fullmatch(str(c)) for c in colors):
        out["colors"] = [str(c) for c in colors]
    if _HEX.fullmatch(str(recipe.get("panel", ""))):
        out["panel"] = str(recipe["panel"])
    out["sound"] = bool(recipe.get("sound", True))
    return out


def load_recipe(video_path):
    """Receta guardada junto al video; si no hay, la de TopoPro."""
    try:
        stored = json.loads(Path(video_path).with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default_recipe()
    return clean(stored) if isinstance(stored, dict) else default_recipe()


def rgb(value):
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def hex_color(color):
    return "#%02x%02x%02x" % tuple(int(round(min(255, max(0, v)))) for v in color[:3])


def ink_for(panel):
    """Texto oscuro sobre panel claro y al revés."""
    r, g, b = rgb(panel)
    return "#171b1f" if 0.2126 * r + 0.7152 * g + 0.0722 * b > 140 else "#eef3f7"


def _luma(color):
    r, g, b = rgb(color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def accent_color(recipe):
    """El color 3; si casi no se ve sobre el panel, el de la paleta que más contrasta."""
    panel, preferred = _luma(recipe["panel"]), recipe["colors"][2]
    if abs(_luma(preferred) - panel) >= 60:
        return preferred
    return max(recipe["colors"], key=lambda c: abs(_luma(c) - panel))


def logo_image(path):
    """Logo recortado a lo que se ve (sin bordes transparentes)."""
    if path:
        image = Image.open(path).convert("RGBA")
    else:
        from topopro_brand import asset_path
        image = Image.open(asset_path("suite")).convert("RGBA")
        image = image.crop((0, 0, image.width, round(image.height * 0.64)))     # el emblema, sin "SUITE"
    box = image.getchannel("A").point(lambda a: 255 if a > 40 else 0).getbbox()
    return image.crop(box) if box else image


def logo_colors(path):
    """Cinco colores para las franjas sacados del logo (los más vivos y frecuentes)."""
    image = logo_image(path)
    image.thumbnail((160, 160))
    pixels = np.asarray(image, np.float32).reshape(-1, 4)
    pixels = pixels[pixels[:, 3] > 128][:, :3]
    top, low = pixels.max(1, initial=0), pixels.min(1, initial=0)
    vivid = pixels[((top - low) / np.maximum(top, 1) > 0.35) & (top > 70)]
    picks = []
    if len(vivid):
        strip = Image.fromarray(vivid.astype(np.uint8).reshape(1, -1, 3), "RGB")
        quant = strip.quantize(colors=12, method=Image.Quantize.MEDIANCUT)
        palette = quant.getpalette()
        for _, index in sorted(quant.getcolors() or [], reverse=True):
            color = np.array(palette[index * 3:index * 3 + 3], np.float32)
            if all(np.abs(color - other).sum() > 90 for other in picks):
                picks.append(color)
            if len(picks) == 5:
                break
    if not picks:
        return list(PALETTE)
    # Logo con pocos colores: se completa con versiones más claras y más oscuras de los que tiene.
    base, step = list(picks), 0
    while len(picks) < 5:
        color = base[step % len(base)]
        picks.append(color + (255 - color) * 0.4 if (step // len(base)) % 2 == 0 else color * 0.6)
        step += 1
    return [hex_color(color) for color in picks]


def _font(size):
    for path in FONTS:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def card(recipe, scale):
    """Logo + texto (la parte destacada en el tercer color), sobre transparente."""
    emblem = logo_image(recipe["logo"])
    text, accent = recipe["text"].strip(), recipe["accent"].strip()
    words = bool(text or accent)
    fit = min(900 * scale / emblem.width, (430 if words else 620) * scale / emblem.height)
    emblem = emblem.resize((max(1, round(emblem.width * fit)), max(1, round(emblem.height * fit))), Image.LANCZOS)
    size, gap = 150 * scale, (34 * scale if text and accent else 0)
    font = _font(max(8, round(size)))
    widths = [font.getlength(text), font.getlength(accent)]
    if sum(widths) + gap > 1600 * scale:                           # texto largo: achica la letra
        size *= 1600 * scale / (sum(widths) + gap)
        gap *= 1600 * scale / (sum(widths) + gap)
        font = _font(max(8, round(size)))
        widths = [font.getlength(text), font.getlength(accent)]
    total = sum(widths) + gap
    width = round(max(emblem.width, total) + 40 * scale)
    height = round(emblem.height + (20 * scale + size * 1.4 if words else 0))
    image = Image.new("RGBA", (width, height), CLEAR)
    image.alpha_composite(emblem, ((width - emblem.width) // 2, 0))
    if words:
        draw = ImageDraw.Draw(image)
        x, y = (width - total) / 2, emblem.height + 20 * scale
        draw.text((x, y), text, font=font, fill=ink_for(recipe["panel"]))
        draw.text((x + widths[0] + gap, y), accent, font=font, fill=accent_color(recipe))
    return image


class Renderer:
    """Dibuja cuadros del stinger a cualquier tamaño (chico para la vista previa, del canal para el video)."""

    def __init__(self, recipe, width, height, ss=2):
        self.recipe, self.width, self.height, self.ss = clean(recipe), width, height, ss
        scale = height / 1080
        colors = [rgb(c) + (255,) for c in self.recipe["colors"]]
        panel = rgb(self.recipe["panel"]) + (255,)
        ys, xs = np.mgrid[0:height * ss, 0:width * ss].astype(np.float32)
        xs /= ss
        ys /= ss
        n = len(colors)
        if self.recipe["style"] == "franjas":
            skew, stripe = 0.35, 110 * scale
            self._u = xs - skew * ys
            u_min, u_max = -skew * height, float(width)
            body = (u_max - u_min) + 200 * scale
            # De adelante hacia atrás: nada, franjas, panel, franjas espejadas, nada.
            self._palette = np.array([CLEAR] + colors + [panel] + colors[::-1] + [CLEAR], np.uint8)
            self._edges = np.array([stripe * i for i in range(n + 1)] + [stripe * n + body + stripe * i for i in range(n + 1)],
                                   np.float32)
            self._train = (u_min, u_max, stripe * n, body)
        else:
            ring = 70 * scale
            self._x, self._y = xs - width / 2, ys - height / 2
            self._far = float(np.hypot(width / 2, height / 2)) + 20 * scale     # nada queda más lejos del centro
            self._palette = np.array([CLEAR] + colors + [panel], np.uint8)
            self._edges = np.array([ring * i for i in range(n + 1)], np.float32)
            self._rings, self._drift = ring * n, 150 * scale
        self.panel_index = n + 1
        self.art = card(self.recipe, scale)

    def _segments(self, t):
        if self.recipe["style"] == "franjas":
            u_min, u_max, stripes, body = self._train
            a, b = u_max + stripes, u_min + stripes + body     # tapado total con la punta entre a y b
            if t < T_IN:
                head = u_min + (a - u_min) * (1 - (1 - t / T_IN) ** 2)
            elif t < T_OUT:
                head = a + (b - a) * (t - T_IN) / (T_OUT - T_IN)
            else:
                head = b + (u_max + 2 * stripes + body - b) * ((t - T_OUT) / (SECONDS - T_OUT)) ** 2.2
            behind = head - self._u
            return np.searchsorted(self._edges, behind.ravel(), side="right").reshape(behind.shape)
        turn = np.radians(-30 + 60 * t / SECONDS)              # punta hacia arriba a mitad de camino
        d = np.full(self._x.shape, -np.inf, np.float32)       # "radio" del pentágono que pasa por cada punto
        for k in range(5):
            angle = turn + np.radians(-54 + 72 * k)
            np.maximum(d, self._x * np.float32(np.cos(angle)) + self._y * np.float32(np.sin(angle)), out=d)
        cover = self._far + self._rings
        # Arranca apenas por debajo de cero: el primer cuadro queda limpio, sin un punto en el centro.
        grow = -1 + (cover + 1) * (1 - (1 - t / T_IN) ** 2) if t < T_IN else cover + self._drift * (t - T_IN)
        index = np.searchsorted(self._edges, (grow - d).ravel(), side="right")
        if t > T_OUT:
            hole = -self._rings + (self._far + self._rings) * ((t - T_OUT) / (SECONDS - T_OUT)) ** 1.8
            index = np.minimum(index, np.searchsorted(self._edges, (d - hole).ravel(), side="right"))
        return index.reshape(d.shape)

    def frame(self, t):
        segment = self._segments(t)
        frame = Image.fromarray(self._palette[segment], "RGBA")
        if self.ss > 1:
            frame = frame.resize((self.width, self.height), Image.BOX)
        # El logo solo vive sobre el panel: las franjas o los anillos lo tapan al entrar y al salir.
        k = min(1.0, max(0.0, (t - 0.30) / 0.22))
        if k > 0:
            ease = 1 - (1 - k) ** 3
            scale = 0.82 + 0.18 * ease + 0.05 * np.sin(np.pi * k) + 0.03 * max(0.0, t - 0.52)
            piece = self.art.resize((max(1, round(self.art.width * scale)), max(1, round(self.art.height * scale))),
                                    Image.LANCZOS)
            layer = Image.new("RGBA", (self.width, self.height), CLEAR)
            layer.alpha_composite(piece, ((self.width - piece.width) // 2, (self.height - piece.height) // 2))
            on_panel = Image.fromarray(((segment == self.panel_index) * 255).astype(np.uint8), "L")
            if self.ss > 1:
                on_panel = on_panel.resize((self.width, self.height), Image.BOX)
            alpha = np.asarray(layer.getchannel("A"), np.float32) * np.asarray(on_panel, np.float32) / 255 * ease
            layer.putalpha(Image.fromarray(alpha.astype(np.uint8), "L"))
            frame.alpha_composite(layer)
        return frame


def whoosh(path, seed):
    """Barrido de aire suave con un golpe grave en el momento del tapado."""
    sr = 48000
    t = np.arange(int(SECONDS * sr)) / sr
    noise = np.random.default_rng(seed).standard_normal(t.size)
    # Ruido con un pasabajos cuya frecuencia sube y baja: suena a "whoosh".
    cutoff = 300 + 5200 * np.exp(-((t - 0.42) / 0.20) ** 2) + 2600 * np.exp(-((t - 1.18) / 0.18) ** 2)
    alpha = 1 - np.exp(-2 * np.pi * cutoff / sr)
    air = np.empty_like(noise)
    state = 0.0
    for i in range(noise.size):
        state += alpha[i] * (noise[i] - state)
        air[i] = state
    air *= 0.9 * np.exp(-((t - 0.40) / 0.17) ** 2) + 0.55 * np.exp(-((t - 1.18) / 0.16) ** 2)
    hit_t = np.clip(t - 0.47, 0, None)
    hit = np.sin(2 * np.pi * (55 * hit_t + 40 * (1 - np.exp(-hit_t * 30)) / 30)) * np.exp(-hit_t * 9) * (t >= 0.47)
    mono = air * 0.9 + hit * 0.5
    mono *= 0.25 / np.max(np.abs(mono))                      # pico cerca de -12 dBFS
    fade = np.minimum(1, np.minimum(t / 0.02, (SECONDS - t) / 0.05))
    pan = 0.5 + 0.35 * np.clip((t - 0.75) / 0.75, -1, 1)     # acompaña el barrido
    stereo = np.stack([mono * fade * np.sqrt(1 - pan), mono * fade * np.sqrt(pan)], axis=1)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(sr)
        out.writeframes((stereo * 32767).astype("<i2").tobytes())


def render(recipe, out, fmt, ffmpeg, progress=None):
    """Escribe el MOV del stinger y su receta al lado. `fmt` es un VideoFormat del motor."""
    recipe, out = clean(recipe), Path(out)
    renderer = Renderer(recipe, fmt.width, fmt.height)
    frames = max(2, round(SECONDS * float(fmt.fps)))
    out.parent.mkdir(parents=True, exist_ok=True)
    partial, wav = out.with_name(out.stem + ".parcial.mov"), out.with_name(out.stem + ".parcial.wav")
    audio = []
    if recipe["sound"]:
        whoosh(wav, 7 if recipe["style"] == "franjas" else 11)
        audio = ["-i", str(wav), "-c:a", "pcm_s16le"]
    command = [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
               "-s", f"{fmt.width}x{fmt.height}", "-r", f"{fmt.fps.numerator}/{fmt.fps.denominator}", "-i", "-",
               *audio[:2], "-map", "0:v", *(["-map", "1:a"] + audio[2:] if audio else []),
               "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-alpha_bits", "16",
               "-vendor", "apl0", str(partial)]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        for index in range(frames):
            process.stdin.write(renderer.frame(index / (frames - 1) * SECONDS).tobytes())   # el último ya es transparente
            if progress:
                progress(index + 1, frames)
        process.stdin.close()
        error = process.stderr.read().decode("utf-8", "replace").strip()
        if process.wait():
            raise RuntimeError(error or f"ffmpeg terminó con código {process.returncode}")
        os.replace(partial, out)
        out.with_suffix(".json").write_text(json.dumps(recipe, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        if process.poll() is None:
            process.kill()
        for leftover in (partial, wav):
            leftover.unlink(missing_ok=True)


def run(recipe_path, out_path, fmt):
    """Entrada de --make-stinger. El avance ("cuadro total") y los errores van a salida.mov.progreso."""
    from .outputs import find_ffmpeg
    status = Path(str(out_path) + ".progreso")

    def report(text):
        try:
            status.write_text(text, encoding="utf-8")
        except OSError:
            pass

    try:
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            raise RuntimeError("no se encontró ffmpeg.exe")
        recipe = json.loads(Path(recipe_path).read_text(encoding="utf-8"))
        render(recipe, out_path, fmt, ffmpeg, lambda done, total: report(f"{done} {total}"))
    except Exception as exc:         # el motor muestra el mensaje
        report(f"error {exc}")
        return 1
    report("ok")
    return 0
