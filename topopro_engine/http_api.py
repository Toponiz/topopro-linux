"""API HTTP del motor: Playout, Switch y Titles lo manejan con las llamadas que ya usan.

    GET http://IP:puerto/api                      estado en XML
    GET http://IP:puerto/api?Function=Cut&Input=Negro

Responde 200 si la función se ejecutó y 500 con el motivo si no.
"""
from __future__ import annotations

import base64
import hmac
import ipaddress
import os
import logging
import random
import re
import socket
import threading
import time
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import ENGINE_VERSION
from .config import stream_destinations
from .engine import (AUDIO_OUTPUTS, CC_DEFAULT, EFFECTS, FULL_CROP, LAYER_FIELDS, MASTER, OVERLAYS, SELF_INPUT,
                     buses_text, normal_cc, parse_bus, parse_buses, parse_clock, parse_lbar_position,
                     parse_lbar_size, set_layer_value)
from .outputs import new_recording_path
from .presets import open_preset, save_preset
from .datasources import DataError, DataSources
from .scripts import ScriptError, ScriptRunner

log = logging.getLogger("engine.api")

INPUT_TYPES = {"video": "Video", "list": "VideoList", "image": "Image", "color": "Colour", "title": "Browser",
               "web": "Browser", "multi": "Mix"}
# Nombre de la función → efecto del motor; las que el motor no tiene se resuelven con la más parecida.
EFFECT_FUNCTIONS = {"wipe": "wipe_right", "wipereverse": "wipe_left", "verticalwipe": "wipe_down",
                    "verticalwipereverse": "wipe_up", "slide": "slide_left", "slidereverse": "slide_right",
                    "verticalslide": "slide_up", "verticalslidereverse": "slide_down", "zoom": "zoom",
                    "crosszoom": "zoom", "fly": "slide_left", "flyrotate": "slide_left", "cube": "slide_left",
                    "cubezoom": "zoom"}
ADD_INPUT_KINDS = {"video": "video", "audiofile": "video", "stream": "video", "videolist": "list",
                   "image": "image", "photos": "image", "colour": "color", "color": "color",
                   "browser": "title", "title": "title", "xaml": "title", "web": "web", "webpage": "web"}
COLOUR_NAMES = {"black": "#000000", "white": "#FFFFFF", "red": "#FF0000", "green": "#00FF00",
                "blue": "#0000FF", "yellow": "#FFFF00", "transparent": "#00000000"}


class ApiError(Exception):
    pass


# Variables dinámicas (como en vMix): 4 entradas y 4 valores que guardan la API, los scripts y los
# disparadores. Input=Dynamic1 (o DynamicInput1) es la entrada guardada en la 1; en cualquier
# parámetro, {DynamicValue1} se reemplaza por el valor 1 (y Value=DynamicValue1, entero, también).
DYNAMIC_SLOTS = 4
DYNAMIC_INPUT = re.compile(r"^dynamic(?:input)?([1-4])$", re.IGNORECASE)
DYNAMIC_VALUE = re.compile(r"\{dynamicvalue([1-4])\}", re.IGNORECASE)
DYNAMIC_VALUE_WHOLE = re.compile(r"^dynamicvalue([1-4])$", re.IGNORECASE)
DYNAMIC_FUNCTION = re.compile(r"^setdynamic(input|value)([1-4])$")
LAYER_FUNCTION = re.compile(r"^setlayer(\d+)(%s)$" % "|".join(LAYER_FIELDS))
CC_FUNCTION = re.compile(r"^setcc(gain|gamma|lift)(rgb|r|g|b)$")
CROP_SIDES = {"setcropx1": 0, "setcropy1": 1, "setcropx2": 2, "setcropy2": 3}


# ---- seguridad: quién puede usar la API ----
LOCAL_NETWORKS = tuple(ipaddress.ip_network(net) for net in (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
    "::1/128", "fc00::/7", "fe80::/10"))
LOOPBACK = (ipaddress.ip_network("127.0.0.0/8"), ipaddress.ip_network("::1/128"))


def parse_allow(text):
    """Quién puede usar la API: "local" (esta PC y las redes privadas, lo de fábrica), "*"
    (cualquiera) o IPs y redes separadas por comas ("192.168.1.20, 10.0.0.0/24"). Devuelve las
    redes permitidas, o None si es cualquiera. Esta PC siempre puede: no hay forma de quedarse
    afuera. Una entrada que no se entiende es un ValueError."""
    words = [w for w in re.split(r"[,;\s]+", str(text if text is not None else "local").strip()) if w]
    if "*" in words:
        return None
    networks = list(LOOPBACK)
    for word in words or ["local"]:
        if word.lower() in ("local", "lan"):
            networks.extend(LOCAL_NETWORKS)
        else:
            networks.append(ipaddress.ip_network(word, strict=False))
    return networks


def client_allowed(address, networks):
    if networks is None:
        return True
    try:
        ip = ipaddress.ip_address(str(address).split("%")[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None) is not None:
        ip = ip.ipv4_mapped
    return any(ip.version == net.version and ip in net for net in networks)


def supplied_password(headers, params):
    """La contraseña que manda el cliente: parámetro Password (o Key) o usuario/clave HTTP Basic."""
    for name in list(params):
        if name.lower() in ("password", "key"):
            return params.pop(name)
    header = headers.get("Authorization", "") if headers is not None else ""
    if header.lower().startswith("basic "):
        try:
            return base64.b64decode(header[6:].strip()).decode("utf-8").partition(":")[2]
        except (ValueError, UnicodeDecodeError):
            return None
    return None


def password_ok(expected, supplied):
    if not expected:
        return True
    return supplied is not None and hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))


def parse_effect(text):
    """'Fade', 'Wipe', 'wipe_right', 'Cut'... → efecto del motor ("cut" = corte); None si no existe."""
    word = str(text or "").strip().lower()
    if word in ("cut", "corte"):
        return "cut"
    if word in ("fade", "merge", "fundido"):
        return "fade"
    if word in EFFECTS:
        return word
    return EFFECT_FUNCTIONS.get(word)


def start_streams(engine, config, indexes=None):
    """Arranca los streams configurados (todos, o los de `indexes`, desde 0) que no estén en el
    aire. Los adicionales usan la calidad del principal. Devuelve cuántos arrancó."""
    stream = config["stream"]
    started = 0
    for index, (key, target) in enumerate(stream_destinations(config)):
        if (indexes is not None and index not in indexes) or not target or engine.output_status(key) is not None:
            continue
        engine.start_stream(target, stream["video_kbps"], stream["audio_kbps"], stream["extra"].split(),
                            key=key, options=stream)
        started += 1
    return started


def stream_keys(config):
    return [key for key, _ in stream_destinations(config)]


PARAM_NAMES = {"function": "Function", "input": "Input", "value": "Value", "position": "Position", "size": "Size",
               "duration": "Duration"}


def query_params(query):
    """'Function=Cut&input=2' → {"Function": "Cut", "Input": "2"} (la API HTTP y la TCP leen igual)."""
    params = {key: values[-1] for key, values in parse_qs(query, keep_blank_values=True).items()}
    return {PARAM_NAMES.get(key.lower(), key): value for key, value in params.items()}


def meters(vu):
    """Pico en dB → (izquierda, derecha) en amplitud de 0 a 1, como los meterF1/F2 de vMix."""
    return tuple(f"{10 ** (level / 20.0) if level > -60 else 0.0:.6f}" for level in vu)


ALL_ADAPTERS = "0.0.0.0"


def listen_host(host):
    """Dónde se abre la API. Como vMix, el motor atiende en todas las placas de red: en 127.0.0.1
    y en la IP de la PC a la vez, así Playout la encuentra con cualquiera de las dos. La IP de la
    configuración queda como la dirección que se muestra; quién entra lo decide "api_allow"."""
    return ALL_ADAPTERS


def this_pc_ips():
    """IPv4 de esta PC en la red (sin 127.x). La de salida primero: es la que usan las otras PCs."""
    ips = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))          # UDP: no manda nada, solo elige la placa de salida
            ips.append(probe.getsockname()[0])
    except OSError:
        pass
    try:
        ips.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    seen = []
    for ip in ips:
        if ip and not ip.startswith(("127.", "0.", "169.254.")) and ip not in seen:
            seen.append(ip)
    return seen


def api_addresses(port):
    """'127.0.0.1:8088', '192.168.1.80:8088'...: dónde responde la API."""
    return [f"{ip}:{port}" for ip in ["127.0.0.1"] + this_pc_ips()]


def parse_endpoint(text, default_port=8088):
    """'192.168.1.80:8088' → ('192.168.1.80', 8088). Acepta también 'http://.../api'."""
    text = (text or "").strip()
    if "://" in text:
        text = text.split("://", 1)[1]
    text = text.split("/", 1)[0]
    host, _, port = text.rpartition(":") if ":" in text else (text, "", "")
    try:
        return host or "127.0.0.1", int(port) if port else default_port
    except ValueError:
        return host or "127.0.0.1", default_port


def read_playlist(path):
    """Rutas de un .m3u (el archivo que llega en AddInput VideoList|archivo.m3u)."""
    try:
        lines = Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return []
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


class HttpApi:
    def __init__(self, engine, config):
        self.engine = engine
        self.config = config
        self.scripts = ScriptRunner(self.execute)
        self.dynamic_inputs = [""] * DYNAMIC_SLOTS      # key de la entrada ("" = sin asignar)
        self.dynamic_values = [""] * DYNAMIC_SLOTS
        self.data = DataSources(self.execute, self._binding_input)

    # ---- estado ----
    def state_xml(self):
        engine = self.engine
        root = ET.Element("topopro")
        ET.SubElement(root, "version").text = f"TopoPro Engine {ENGINE_VERSION}"
        ET.SubElement(root, "edition").text = "TopoPro"
        with engine.lock:
            inputs = ET.SubElement(root, "inputs")
            for number, item in sorted(engine.inputs.items()):
                current = Path(item.items[item.index]).name if item.kind == "list" and item.items else ""
                title = f"{item.title} - {current}" if current else item.title
                node = ET.SubElement(inputs, "input", {
                    "key": item.key, "number": str(number), "type": INPUT_TYPES[item.kind], "title": title,
                    "shortTitle": item.title, "state": "Running" if item.playing else "Paused",
                    "position": str(int(item.position * 1000)), "duration": str(int((item.duration or 0) * 1000)),
                    "loop": str(item.loop), "muted": str(item.muted), "volume": str(round(item.volume * 100)),
                    "balance": f"{item.balance:g}", "gainDb": f"{item.gain_db:g}", "audioauto": str(item.audio_auto),
                    # Salud de la entrada: ok, reconnecting (en vivo, se reconecta sola) o error.
                    "status": item.health, "error": item.error or "",
                    "autoPlay": str(item.auto_play), "autoPause": str(item.auto_pause),
                    "autoRestart": str(item.auto_restart), "videoDelay": str(item.video_delay_ms),
                    "audioDelay": str(item.audio_delay_ms), "triggers": str(len(item.triggers)),
                    "audiobusses": buses_text(item.buses),
                })
                node.text = title
                if item.can_mark:
                    node.set("markIn", str(round(item.mark_in * 1000)))
                    node.set("markOut", str(round(item.mark_out * 1000)) if item.mark_out is not None else "")
                    node.set("rate", f"{item.rate:g}")
                if tuple(item.crop) != FULL_CROP:
                    node.set("crop", ",".join(f"{v:g}" for v in item.crop))
                if item.cc != CC_DEFAULT:
                    cc = item.cc
                    ET.SubElement(node, "colourCorrection", {
                        "hue": f"{cc['hue']:g}", "saturation": f"{cc['saturation']:g}",
                        **{name: ",".join(f"{v:g}" for v in cc[name]) for name in ("gain", "gamma", "lift")}})
                for number, layer in enumerate(item.layers if item.kind == "multi" else [], 1):
                    box = ",".join(f"{v:.4g}" for v in layer.get("box", (0, 0, 1, 1)))
                    attributes = {"number": str(number), "key": str(layer.get("input") or ""), "box": box,
                                  "on": str(layer.get("on", True))}
                    if layer.get("crop"):
                        attributes["crop"] = ",".join(f"{v:g}" for v in layer["crop"])
                    ET.SubElement(node, "layer", attributes)
                if item.kind == "list":
                    node.set("selectedIndex", str(item.index + 1 if item.items else 0))
                    entries = ET.SubElement(node, "list")
                    for index, path in enumerate(item.items):
                        entry = ET.SubElement(entries, "item")
                        entry.text = path
                        if index == item.index:
                            entry.set("selected", "true")
            overlays = ET.SubElement(root, "overlays")
            for slot, overlay in enumerate(engine.overlays):
                node = ET.SubElement(overlays, "overlay", {"number": str(slot + 1)})
                if overlay["input"] is not None and overlay["target"] > 0:
                    node.text = str(overlay["input"].number)
            dynamic = ET.SubElement(root, "dynamic")
            for slot, key in enumerate(self.dynamic_inputs, 1):
                item = engine.by_key(key)
                ET.SubElement(dynamic, f"input{slot}", {"number": str(item.number)} if item else {}).text = \
                    key if item else ""
            for slot, value in enumerate(self.dynamic_values, 1):
                ET.SubElement(dynamic, f"value{slot}").text = value
            sources = ET.SubElement(root, "datasources")
            with self.data.lock:
                for source in self.data.sources:
                    ET.SubElement(sources, "datasource", {
                        "name": source.name, "table": source.table, "row": str(source.row + 1 if source.rows else 0),
                        "rows": str(len(source.rows)), "playing": str(source.playing), "interval": f"{source.interval:g}",
                        "error": source.error or ""})
            scripts = ET.SubElement(root, "scripts")
            for name in self.scripts.running():
                ET.SubElement(scripts, "script", {"running": "True"}).text = name
            ET.SubElement(root, "preview").text = str(engine.preview.number if engine.preview else 0)
            ET.SubElement(root, "active").text = str(engine.program.number if engine.program else 0)
            ET.SubElement(root, "fadeToBlack").text = str(engine.fade_to_black)
            ET.SubElement(root, "recording").text = str(engine.output_status("record") is not None)
            ET.SubElement(root, "external").text = str(engine.output_status("ndi") is not None)
            ET.SubElement(root, "streaming").text = str(self._streaming(None))
            lbar = engine.lbar
            ET.SubElement(root, "lbar", {"on": str(engine.lbar_on), "position": lbar["position"],
                                         "size": str(round(lbar["size"] * 100)), "duration": str(lbar["ms"])}
                          ).text = lbar["source"]
            audio = ET.SubElement(root, "audio")
            left, right = meters(engine.vu)
            ET.SubElement(audio, "master", {"volume": str(round(engine.master_volume * 100)),
                                            "muted": str(getattr(engine, "master_muted", False)),
                                            "meterF1": left, "meterF2": right})
            for name in engine.buses_in_use():      # como vMix: solo los buses que se usan
                bus = engine.buses[name]
                left, right = meters(bus.vu)
                ET.SubElement(audio, "bus" + name, {"volume": str(round(bus.volume * 100)), "muted": str(bus.muted),
                                                    "sendToMaster": str(bus.send), "meterF1": left, "meterF2": right})
            routes = ET.SubElement(audio, "outputs")
            for key in AUDIO_OUTPUTS:
                ET.SubElement(routes, "output", {"name": key, "bus": engine.output_audio.get(key, MASTER)})
            # Salud del render: tiempo de armar un cuadro (promedio y peor del último segundo, tienen
            # que quedar por debajo del período), resincronizaciones del reloj y errores.
            ET.SubElement(root, "render", {
                "format": engine.fmt.name, "fps": f"{engine.fps_actual:.2f}",
                "tickMs": f"{engine.tick_ms:.2f}", "tickMsMax": f"{engine.tick_ms_max:.2f}",
                "late": str(engine.late), "errors": str(engine.render_errors)})
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)

    # ---- funciones ----
    def find(self, reference):
        """Entrada por key, número o nombre (lo que acepta el parámetro Input)."""
        text = str(reference or "").strip()
        if not text:
            return None
        engine = self.engine
        dynamic = DYNAMIC_INPUT.match(text)
        if dynamic:
            with engine.lock:
                return engine.by_key(self.dynamic_inputs[int(dynamic.group(1)) - 1])
        if text == "-1":
            return engine.preview
        if text == "0":
            return engine.program
        lowered = text.lower()
        with engine.lock:
            items = [item for _, item in sorted(engine.inputs.items())]
        for item in items:
            if item.key.lower() == lowered or str(item.number) == text:
                return item
        for item in items:
            title = item.title.lower()
            if lowered in (title, Path(title).stem) or Path(lowered).stem == title:
                return item
        return None

    def _input(self, params, default=None):
        reference = params.get("Input", "")
        if not reference:
            item = default
        else:
            item = self.find(reference)
        if item is None:
            dynamic = DYNAMIC_INPUT.match(str(reference).strip())
            if dynamic:
                raise ApiError(f"Dynamic input {dynamic.group(1)} is not set")
            raise ApiError(f"Input not found: {reference}" if reference else "No input selected")
        return item

    def _with_dynamic_values(self, params):
        """Reemplaza {DynamicValueN} (y un parámetro que sea entero DynamicValueN) por su valor."""
        def value(match):
            return self.dynamic_values[int(match.group(1)) - 1]

        resolved = {}
        for name, text in params.items():
            if isinstance(text, str) and name != "Function":
                whole = DYNAMIC_VALUE_WHOLE.match(text.strip())
                text = value(whole) if whole else DYNAMIC_VALUE.sub(value, text)
            resolved[name] = text
        return resolved

    def _dynamic_function(self, name, params):
        """SetDynamicInput1..4 (Value = entrada; vacío la borra) y SetDynamicValue1..4 (Value = texto)."""
        match = DYNAMIC_FUNCTION.match(name)
        if match is None:
            return False
        kind, slot = match.group(1), int(match.group(2)) - 1
        value = str(params.get("Value", ""))
        if kind == "value":
            self.dynamic_values[slot] = value
        elif not value.strip():
            self.dynamic_inputs[slot] = ""
        else:
            item = self.find(value)
            if item is None:
                raise ApiError(f"Input not found: {value}")
            self.dynamic_inputs[slot] = item.key
        return True

    def execute(self, params):
        params = self._with_dynamic_values(params)
        name = params.get("Function", "")
        lowered = name.lower()
        if self._dynamic_function(lowered, params):
            return
        if lowered.startswith("overlayinput"):
            return self._overlay(lowered[len("overlayinput"):], params)
        if lowered in EFFECT_FUNCTIONS:
            return self._take(params, self._duration(params), EFFECT_FUNCTIONS[lowered])
        if lowered.startswith("stinger") and lowered[7:].isdigit():
            item = self._input(params) if params.get("Input") else None
            self.engine.stinger(int(lowered[7:]) - 1, item.number if item else None)
            return
        if self._transition_button(lowered, params):
            return
        if self._bus_function(lowered, params) or self._picture_function(lowered, params):
            return
        handler = getattr(self, "fn_" + lowered, None)
        if handler is None:
            # Función que el motor todavía no tiene: no se corta el flujo de quien llama.
            log.warning("Función de la API no implementada: %s", name)
            return
        handler(params)

    def fn_browsernavigate(self, params):
        item = self._input(params)
        url = str(params.get("Value", "")).strip()
        if item.kind not in ("title", "web") or not url or item.producer is None:
            raise ApiError("BrowserNavigate needs a browser input and a Value")
        item.source = url
        item.producer.navigate(url)

    @staticmethod
    def _number(params, default=0.0):
        try:
            return float(str(params.get("Value", "")).replace(",", "."))
        except ValueError:
            return default

    # buses
    def _take(self, params, milliseconds, effect="fade"):
        engine = self.engine
        if params.get("Input"):
            engine.take(self._input(params).number, milliseconds, effect)
        else:
            engine.transition(milliseconds, effect)

    def _duration(self, params):
        try:
            return int(float(params.get("Duration") or self.config.get("fade_ms", 500)))
        except ValueError:
            return 500

    def fn_cut(self, params):
        self._take(params, 0)

    fn_cutdirect = fn_activeinput = fn_quickplay = fn_cut

    def fn_fade(self, params):
        self._take(params, self._duration(params))

    fn_merge = fn_fade

    # botones de transición 1 a 4: Transition1..4, SetTransitionEffect1..4 (Value = efecto) y
    # SetTransitionDuration1..4 (Value = ms)
    def _transition_button(self, name, params):
        for prefix, action in (("settransitioneffect", self._set_effect), ("settransitionduration", self._set_ms),
                               ("transition", self._run_button)):
            rest = name[len(prefix):]
            if name.startswith(prefix) and rest.isdigit():
                index = int(rest) - 1
                if not 0 <= index < len(self.engine.transitions):
                    raise ApiError("Transition not found (1-4)")
                action(index, params)
                return True
        return False

    def _run_button(self, index, params):
        self.engine.run_transition(index, self._input(params).number if params.get("Input") else None)

    def _set_effect(self, index, params):
        effect = parse_effect(params.get("Value", ""))
        if effect is None:
            raise ApiError(f"Unknown effect: {params.get('Value', '')}")
        self.engine.set_transition(index, effect=effect)

    def _set_ms(self, index, params):
        self.engine.set_transition(index, milliseconds=self._number(params, 500))

    # composiciones: Value = "capa,entrada" (capa desde 1)
    def _layer(self, params):
        item = self._input(params, self.engine.preview)
        index, _, reference = params.get("Value", "").partition(",")
        if item.kind != "multi" or not index.strip().isdigit() or not 1 <= int(index) <= len(item.layers):
            raise ApiError("Layer not found")
        return item.layers[int(index) - 1], reference.strip()

    def fn_setmultiviewoverlay(self, params):
        layer, reference = self._layer(params)
        member = self.find(reference)
        if member is None:
            raise ApiError(f"Input not found: {reference}")
        with self.engine.lock:
            layer["input"] = member.key
            self.engine._changed()

    fn_setlayer = fn_setmultiviewoverlay

    def _layer_on(self, params, on):
        layer, _ = self._layer(params)
        with self.engine.lock:
            layer["on"] = (not layer.get("on", True)) if on is None else on
            self.engine._changed()

    def fn_multiviewoverlayon(self, params): self._layer_on(params, True)
    def fn_multiviewoverlayoff(self, params): self._layer_on(params, False)
    def fn_multiviewoverlay(self, params): self._layer_on(params, None)
    fn_layeron, fn_layeroff, fn_layeronoff = fn_multiviewoverlayon, fn_multiviewoverlayoff, fn_multiviewoverlay

    def fn_previewinput(self, params):
        self.engine.set_preview(self._input(params).number)

    def fn_previewinputnext(self, params): self.engine.step_preview(1)
    def fn_previewinputprevious(self, params): self.engine.step_preview(-1)

    def fn_fadetoblack(self, params):
        self.engine.fade_to_black = not self.engine.fade_to_black

    def _overlay(self, suffix, params):
        engine = self.engine
        if suffix == "alloff":
            for slot in range(OVERLAYS):
                engine.set_overlay(slot, None)
            return
        digits = "".join(c for c in suffix if c.isdigit())
        action = suffix[len(digits):]
        slot = int(digits or 0) - 1
        if not 0 <= slot < OVERLAYS:
            raise ApiError("Overlay not found")
        if action in ("off", "out"):
            engine.set_overlay(slot, None)
            return
        if action == "last":
            number = engine.last_overlay(slot)
            if number is None:
                raise ApiError(f"Overlay {slot + 1} has no previous input")
            engine.set_overlay(slot, number)
            return
        item = self._input(params, engine.preview)
        if action == "" and engine.overlay_slot(item.number) == slot:   # sin sufijo: alterna
            engine.set_overlay(slot, None)
        else:
            engine.set_overlay(slot, item.number)

    # L de publicidad: Value = imagen o video; Position = br|bl|tr|tl (dónde va la L);
    # Size = tamaño del video en % (o 0..1); Duration = animación en ms. Todos opcionales.
    def _lbar_options(self, params):
        source = params.get("Value", "").strip() or None
        if source and "://" not in source and not Path(source).is_file():
            raise ApiError(f"File not found: {source}")
        position = params.get("Position", "").strip()
        if position and parse_lbar_position(position) is None:
            raise ApiError(f"Unknown position: {position} (br, bl, tr, tl)")
        duration = params.get("Duration", "").strip()
        return dict(source=source, position=parse_lbar_position(position), size=parse_lbar_size(params.get("Size")),
                    ms=int(float(duration)) if duration.replace(".", "", 1).isdigit() else None)

    def fn_lbarin(self, params):
        if not self.engine.lbar_in(**self._lbar_options(params)):
            raise ApiError("No advertising file loaded for the L")
        self._remember_lbar()

    fn_lbaron = fn_lbarin

    def fn_lbarout(self, params):
        duration = params.get("Duration", "").strip()
        self.engine.lbar_out(int(float(duration)) if duration.replace(".", "", 1).isdigit() else None)

    fn_lbaroff = fn_lbarout

    def fn_lbar(self, params):
        if self.engine.lbar_on:
            return self.fn_lbarout(params)
        return self.fn_lbarin(params)

    def fn_setlbar(self, params):
        """Cambia la publicidad, la posición o el tamaño sin sacar ni poner la L."""
        self.engine.set_lbar(**self._lbar_options(params))
        self._remember_lbar()

    def _remember_lbar(self):
        self.config["lbar"] = dict(self.engine.lbar)

    # transporte
    def fn_play(self, params):
        item = self._input(params, self.engine.program)
        item.playing = item.can_play

    def fn_pause(self, params):
        self._input(params, self.engine.program).playing = False

    def fn_playpause(self, params):
        item = self._input(params, self.engine.program)
        item.playing = item.can_play and not item.playing

    def fn_stop(self, params):
        """Detiene y vuelve al inicio del clip actual (en una lista, sin cambiar de ítem)."""
        item = self._input(params, self.engine.program)
        with self.engine.lock:
            item.playing = False
            if item.can_play and item.position > item.mark_in + 0.05:
                item.seek(item.mark_in)

    def fn_restart(self, params):
        item = self._input(params, self.engine.program)
        with self.engine.lock:
            item.seek(item.mark_in)         # el punto de entrada (0 si no tiene)

    # puntos de entrada y salida (sin Input: la del preview). Sin Value, la posición actual;
    # con Value, ese momento en milisegundos. MarkReset borra los dos; MarkResetIn / MarkResetOut, uno.
    def _marks(self, params, mark_in=None, mark_out=False):
        item = self._input(params, self.engine.preview)
        try:
            with self.engine.lock:
                item.set_marks(mark_in, mark_out)
                self.engine._changed()
        except ValueError as exc:
            raise ApiError(f"Mark: {exc}") from None

    def _mark_time(self, params):
        item = self._input(params, self.engine.preview)
        if str(params.get("Value", "")).strip():
            return max(0.0, self._number(params)) / 1000.0
        return item.position

    def fn_markin(self, params): self._marks(params, mark_in=self._mark_time(params))
    def fn_markout(self, params): self._marks(params, mark_out=self._mark_time(params))
    def fn_markreset(self, params): self._marks(params, mark_in=0.0, mark_out=None)
    def fn_markresetin(self, params): self._marks(params, mark_in=0.0)
    def fn_markresetout(self, params): self._marks(params, mark_out=None)

    def fn_setrate(self, params):
        """Velocidad de un archivo de video: Value 0.1 a 4 (1 = normal; fuera de 1, sin sonido)."""
        item = self._input(params, self.engine.preview)
        try:
            float(str(params.get("Value", "")).replace(",", "."))
        except ValueError:
            raise ApiError("Value must be a number (1 = normal speed)") from None
        try:
            with self.engine.lock:
                item.set_rate(self._number(params, 1.0))
                self.engine._changed()
        except ValueError as exc:
            raise ApiError(f"Rate: {exc}") from None

    # las del programa, sin Input (vMix: PlayActive, PauseActive, RestartActive)
    def fn_playactive(self, params): self.fn_play({})
    def fn_pauseactive(self, params): self.fn_pause({})
    def fn_restartactive(self, params): self.fn_restart({})

    def fn_setposition(self, params):
        self._input(params, self.engine.program).seek(max(0.0, self._number(params)) / 1000.0)

    def fn_loopon(self, params):
        with self.engine.lock:
            self._input(params, self.engine.program).set_loop(True)

    def fn_loopoff(self, params):
        with self.engine.lock:
            self._input(params, self.engine.program).set_loop(False)

    def fn_loop(self, params):
        with self.engine.lock:
            item = self._input(params, self.engine.program)
            item.set_loop(not item.loop)

    # listas
    def _list(self, params):
        item = self._input(params, self.engine.program)
        if item.kind != "list":
            raise ApiError("Input is not a List")
        return item

    def fn_listadd(self, params):
        item = self._list(params)
        path = params.get("Value", "").strip()
        if not path or not Path(path).is_file():
            raise ApiError(f"File not found: {path}")
        with self.engine.lock:
            item.set_items(item.items + [path])

    def fn_listremoveall(self, params):
        item = self._list(params)
        with self.engine.lock:
            item.playing = False
            item.set_items([])

    def fn_listremove(self, params):
        item = self._list(params)
        index = int(self._number(params, 1)) - 1
        with self.engine.lock:
            if not 0 <= index < len(item.items):
                raise ApiError("List item not found")
            remaining = item.items[:index] + item.items[index + 1:]
            if index == item.index:
                item.set_items([])              # se quitó el que estaba cargado: recarga
                item.set_items(remaining)
            else:
                selected = item.index - (1 if index < item.index else 0)
                item.items, item.index = remaining, selected
                item._preload()

    def fn_selectindex(self, params):
        item = self._list(params)
        index = int(self._number(params, 1)) - 1
        with self.engine.lock:
            if not 0 <= index < len(item.items):
                raise ApiError("List item not found")
            item.jump(index)

    def fn_nextitem(self, params):
        """Transition=Fade|Wipe|...|Stinger1..4 y Duration (ms): paso con transición entre archivos."""
        item = self._list(params)
        transition = str(params.get("Transition") or "").strip().lower()
        if transition.startswith("stinger") and transition[7:].isdigit():
            self.engine.stinger_next(int(transition[7:]) - 1, item.number)
            return
        effect = EFFECT_FUNCTIONS.get(transition, "fade" if transition in ("fade", "merge") else None)
        with self.engine.lock:
            item.next_item(effect, self._duration(params) if effect else 0)

    def fn_listshuffle(self, params):
        """Mezcla los ítems; el que está cargado queda primero, así no se corta lo que sale."""
        item = self._list(params)
        with self.engine.lock:
            if not item.items:
                return
            current = item.items[item.index] if item.index < len(item.items) else None
            rest = [path for path in item.items if path != current]
            random.shuffle(rest)
            item.set_items(([current] if current is not None else []) + rest)

    def fn_previousitem(self, params):
        item = self._list(params)
        with self.engine.lock:
            if item.index > 0:
                item.jump(item.index - 1)

    # entradas
    def fn_addinput(self, params):
        kind_text, _, value = params.get("Value", "").partition("|")
        kind = ADD_INPUT_KINDS.get(kind_text.strip().lower())
        if kind is None:
            raise ApiError(f"Input type not supported: {kind_text}")
        value = value.strip()
        if kind == "list":
            self.engine.add_input("list", value or "lista", title=Path(value).stem if value else "List",
                                  items=[p for p in read_playlist(value) if Path(p).is_file()] if value else [])
        elif kind == "color":
            colour = COLOUR_NAMES.get(value.lower(), value)
            self.engine.add_input("color", colour if colour.startswith("#") else "#" + colour, title=f"Colour {value}")
        elif kind in ("video", "image") and "://" not in value and not Path(value).is_file():
            raise ApiError(f"File not found: {value}")
        else:
            self.engine.add_input(kind, value)

    def fn_setinputname(self, params):
        name = params.get("Value", "").strip()
        if name:
            self._input(params).title = name
            self.engine._changed()

    def fn_removeinput(self, params):
        self.engine.remove_input(self._input(params).number)

    def fn_setzoom(self, params):
        self._input(params, self.engine.preview).set_zoom_pan(zoom=self._number(params, 1.0))

    def fn_setpanx(self, params):
        self._input(params, self.engine.preview).set_zoom_pan(pan_x=self._number(params))

    def fn_setpany(self, params):
        self._input(params, self.engine.preview).set_zoom_pan(pan_y=self._number(params))

    # recorte, corrección de color y capas de una composición (sin Input: la entrada en preview)
    #   SetCrop (Value = "x1,y1,x2,y2", de 0 a 1) y SetCropX1 / SetCropY1 / SetCropX2 / SetCropY2
    #   SetCCHue (grados), SetCCSaturation (-1 a 1), SetCCGainRGB / SetCCGammaRGB / SetCCLiftRGB
    #   (Value = un número para los tres canales, o "r,g,b") y SetCCGainR/G/B... por canal
    #   SetLayerN + PanX / PanY / Zoom / Width / Height / Crop / CropX1..CropY2 (N = capa, desde 1)
    def _values(self, params, count):
        try:
            values = [float(v.replace(" ", "")) for v in str(params.get("Value", "")).split(",")]
        except ValueError:
            raise ApiError(f"Value must be {count} number(s)") from None
        if len(values) != count:
            raise ApiError(f"Value must be {count} number(s)")
        return values

    def _picture_function(self, name, params):
        layer = LAYER_FUNCTION.match(name)
        cc = CC_FUNCTION.match(name)
        if not (layer or cc or name == "setcrop" or name in CROP_SIDES or name in ("setcchue", "setccsaturation")):
            return False
        item = self._input(params, self.engine.preview)
        with self.engine.lock:
            if layer:
                self._set_layer(item, int(layer.group(1)), layer.group(2), params)
            elif name == "setcrop" or name in CROP_SIDES:
                crop = self._values(params, 4) if name == "setcrop" else list(item.crop)
                if name in CROP_SIDES:
                    crop[CROP_SIDES[name]] = self._values(params, 1)[0]
                try:
                    item.set_crop(crop)
                except ValueError as exc:
                    raise ApiError(f"Crop: {exc}") from None
            else:
                values = dict(item.cc)
                if cc:
                    field, channel = cc.groups()
                    current = list(values[field])
                    if channel != "rgb":
                        current["rgb".index(channel)] = self._values(params, 1)[0]
                    elif "," in str(params.get("Value", "")):
                        current = self._values(params, 3)
                    else:
                        current = self._values(params, 1) * 3
                    values[field] = current
                else:
                    values[name[5:]] = self._values(params, 1)[0]
                item.cc = normal_cc(values)
            self.engine._changed()
        return True

    def _set_layer(self, item, number, field, params):
        if item.kind != "multi" or not 1 <= number <= len(item.layers):
            raise ApiError("Layer not found")
        value = self._values(params, 4) if field == "crop" else self._values(params, 1)[0]
        try:
            set_layer_value(item.layers[number - 1], field, value, (self.engine.fmt.width, self.engine.fmt.height))
        except ValueError as exc:
            raise ApiError(f"Layer: {exc}") from None

    def fn_colourcorrectionreset(self, params):
        item = self._input(params, self.engine.preview)
        with self.engine.lock:
            item.cc = normal_cc(None)
            self.engine._changed()

    fn_colorcorrectionreset = fn_colourcorrectionreset

    # al salir al aire: AutoPlay / AutoPause / AutoRestart On|Off (como en vMix)
    def _auto(self, params, field, on):
        item = self._input(params, self.engine.preview)
        with self.engine.lock:
            setattr(item, field, on)
            self.engine._changed()

    def fn_autoplayon(self, params): self._auto(params, "auto_play", True)
    def fn_autoplayoff(self, params): self._auto(params, "auto_play", False)
    def fn_autopauseon(self, params): self._auto(params, "auto_pause", True)
    def fn_autopauseoff(self, params): self._auto(params, "auto_pause", False)
    def fn_autorestarton(self, params): self._auto(params, "auto_restart", True)
    def fn_autorestartoff(self, params): self._auto(params, "auto_restart", False)

    # retardos: SetFrameDelay (Value = cuadros, como vMix), SetVideoDelay y SetAudioDelay (Value = ms)
    def fn_setframedelay(self, params):
        item = self._input(params, self.engine.preview)
        item.set_delays(video_ms=round(max(0.0, self._number(params)) * 1000.0 / float(self.engine.fmt.fps)))

    def fn_setvideodelay(self, params):
        self._input(params, self.engine.preview).set_delays(video_ms=max(0.0, self._number(params)))

    def fn_setaudiodelay(self, params):
        self._input(params, self.engine.preview).set_delays(audio_ms=max(0.0, self._number(params)))

    # capturas: Snapshot (programa) y SnapshotInput; Value = ruta del PNG (opcional)
    def fn_snapshot(self, params):
        self.engine.snapshot(params.get("Value", "").strip() or None)

    def fn_snapshotinput(self, params):
        self.engine.snapshot(params.get("Value", "").strip() or None, self._input(params, self.engine.preview).number)

    # disparadores
    def run_trigger(self, item, trigger):
        """Ejecuta un disparador de `item` como una llamada más a la API."""
        params = {"Function": str(trigger.get("function", "")).strip()}
        reference = str(trigger.get("input") or "").strip()
        if reference == SELF_INPUT:
            reference = item.key
        if reference:
            params["Input"] = reference
        for field in ("value", "duration"):
            if str(trigger.get(field) or "").strip():
                params[field.capitalize()] = str(trigger[field]).strip()
        log.info("Disparador de %s (%s): %s", item.title, trigger.get("event"), params)
        self.execute(params)

    # títulos HTML: el campo es el id del elemento (SelectedName, sin '.Text' / '.Source')
    def _title(self, params, default="text"):
        item = self._input(params, self.engine.preview)
        if not hasattr(item.producer, "run_js"):
            raise ApiError("Input is not a title")
        return item, params.get("SelectedName", "").rsplit(".", 1)[0].strip() or default

    def fn_settext(self, params):
        """Escribe en el elemento y, si la página define update(), le pasa {campo: valor}."""
        item, field = self._title(params)
        item.set_title_text(field, params.get("Value", ""))

    def fn_setimage(self, params):
        """Value = archivo de imagen o URL; cambia la imagen del elemento (img o fondo)."""
        item, field = self._title(params, "image")
        source = params.get("Value", "").strip()
        if source and "://" not in source:
            if not Path(source).is_file():
                raise ApiError(f"File not found: {source}")
            source = Path(source).resolve().as_uri()
        item.title_js(field, "if(e.tagName==='IMG'){e.src=v;}else{e.style.backgroundImage=v?'url('+v+')':'';}",
                      source)

    def _visible(self, params, default, on):
        item, field = self._title(params, default)
        show = "e.style.visibility==='hidden'" if on is None else ("true" if on else "false")
        item.title_js(field, f"e.style.visibility=({show})?'visible':'hidden';")

    def fn_settextvisible(self, params): self._visible(params, "text", None)
    def fn_settextvisibleon(self, params): self._visible(params, "text", True)
    def fn_settextvisibleoff(self, params): self._visible(params, "text", False)
    def fn_setimagevisible(self, params): self._visible(params, "image", None)
    def fn_setimagevisibleon(self, params): self._visible(params, "image", True)
    def fn_setimagevisibleoff(self, params): self._visible(params, "image", False)

    def fn_settextcolour(self, params):
        item, field = self._title(params)
        item.title_js(field, "e.style.color=v;", params.get("Value", "").strip())

    fn_settextcolor = fn_settextcolour

    def fn_setcolor(self, params):
        """Color de una forma: fondo de un elemento HTML o relleno de uno SVG."""
        item, field = self._title(params, "color")
        item.title_js(field, "if(e instanceof SVGElement){e.setAttribute('fill',v);}else{e.style.backgroundColor=v;}",
                      params.get("Value", "").strip())

    fn_setcolour = fn_setcolor

    # cuenta regresiva de un título: SetCountdown (Value = 05:00, 1:30:00 o segundos) y luego
    # StartCountdown, PauseCountdown, StopCountdown (vuelve al principio), AdjustCountdown (Value = ±s)
    def fn_setcountdown(self, params):
        item, field = self._title(params, "countdown")
        try:
            seconds = parse_clock(params.get("Value", ""))
        except ValueError as exc:
            raise ApiError(str(exc)) from None
        with self.engine.lock:
            item.set_countdown(seconds, field)

    def _countdown(self, params, action, seconds=0.0):
        item, _ = self._title(params, "countdown")
        with self.engine.lock:
            try:
                item.countdown_command(action, seconds)
            except ValueError as exc:
                raise ApiError(str(exc)) from None

    def fn_startcountdown(self, params): self._countdown(params, "start")
    def fn_pausecountdown(self, params): self._countdown(params, "pause")
    def fn_stopcountdown(self, params): self._countdown(params, "stop")
    fn_suspendcountdown = fn_pausecountdown

    def fn_adjustcountdown(self, params):
        self._countdown(params, "adjust", self._number(params))

    # shows guardados (vMix: presets): Value = ruta del .json (en SavePreset, opcional)
    def fn_savepreset(self, params):
        save_preset(self.engine, self.config, params.get("Value", "").strip() or None)

    def fn_openpreset(self, params):
        path = params.get("Value", "").strip()
        if not path or not Path(path).is_file():
            raise ApiError(f"File not found: {path}")
        open_preset(self.engine, self.config, path)

    def fn_lastpreset(self, params):
        path = self.config.get("last_preset", "")
        if not path or not Path(path).is_file():
            raise ApiError("No previous preset")
        open_preset(self.engine, self.config, path)

    # scripts de automatización: Value = nombre (Documentos\TopoPro Engine\Scripts) o ruta del .txt
    def fn_scriptstart(self, params):
        try:
            self.scripts.start(params.get("Value", ""))
        except ScriptError as exc:
            raise ApiError(f"Script: {exc}") from None

    def fn_scriptstop(self, params):
        if not self.scripts.stop(params.get("Value", "")):
            raise ApiError(f"Script not running: {params.get('Value', '')}")

    def fn_scriptstopall(self, params):
        self.scripts.stop_all()

    # fuentes de datos (como en vMix): Value = "Nombre" o "Nombre,Tabla" (la hoja de un Excel);
    # en DataSourceSelectRow se agrega la fila, desde 1: "Nombre,3" o "Nombre,Tabla,3".
    #   DataSourceNextRow / DataSourcePreviousRow / DataSourceSelectRow
    #   DataSourceAutoNextOn / Off / OnOff (avance automático; DataSourcePlay / Pause / PlayPause, lo mismo)
    def _binding_input(self, binding):
        """La entrada de un vínculo: por su key; si ya no está (se abrió un show), por su nombre."""
        key = binding.get("input", "")
        with self.engine.lock:
            if self.engine.by_key(key) is not None:
                return key
        return binding.get("title") or key

    def _data_source(self, params, with_row=False):
        parts = [p.strip() for p in str(params.get("Value", "")).split(",")]
        row = None
        if with_row:
            if len(parts) < 2 or not parts[-1].isdigit():
                raise ApiError("Value must be name,row or name,table,row (row from 1)")
            row = int(parts.pop()) - 1
        source = self.data.find(parts[0], parts[1] if len(parts) > 1 else None)
        if source is None:
            raise ApiError(f"Data source not found: {params.get('Value', '')}")
        return source, row

    def _data_rows(self, action):
        try:
            action()
        except DataError as exc:
            raise ApiError(f"Data source: {exc}") from None

    def fn_datasourcenextrow(self, params):
        source, _ = self._data_source(params)
        self._data_rows(lambda: self.data.step(source, 1))

    def fn_datasourcepreviousrow(self, params):
        source, _ = self._data_source(params)
        self._data_rows(lambda: self.data.step(source, -1))

    def fn_datasourceselectrow(self, params):
        source, row = self._data_source(params, with_row=True)
        self._data_rows(lambda: self.data.select(source, row))

    def fn_datasourceautonexton(self, params): self.data.set_playing(self._data_source(params)[0], True)
    def fn_datasourceautonextoff(self, params): self.data.set_playing(self._data_source(params)[0], False)
    def fn_datasourceautonextonoff(self, params): self.data.set_playing(self._data_source(params)[0], None)
    fn_datasourceplay, fn_datasourcepause = fn_datasourceautonexton, fn_datasourceautonextoff
    fn_datasourceplaypause = fn_datasourceautonextonoff

    # audio
    def fn_setvolume(self, params):
        self._input(params, self.engine.program).volume = max(0.0, self._number(params, 100.0)) / 100.0

    def fn_audioon(self, params):
        self._input(params, self.engine.program).muted = False

    def fn_audiooff(self, params):
        self._input(params, self.engine.program).muted = True

    def fn_audio(self, params):
        item = self._input(params, self.engine.program)
        item.muted = not item.muted

    def fn_setmastervolume(self, params):
        self.engine.master_volume = max(0.0, self._number(params, 100.0)) / 100.0

    def _fade_values(self, params):
        """Value = "volumen,milisegundos" (volumen 0 a 100, como en vMix)."""
        volume, _, ms = str(params.get("Value", "")).partition(",")
        try:
            return max(0.0, float(volume.replace(" ", ""))) / 100.0, max(0, int(float(ms or 0)))
        except ValueError:
            raise ApiError("Value must be volume,milliseconds") from None

    def fn_setvolumefade(self, params):
        target, ms = self._fade_values(params)
        item = self._input(params, self.engine.program)
        with self.engine.lock:
            item.fade_volume(target, ms)

    def fn_setmastervolumefade(self, params):
        target, ms = self._fade_values(params)
        with self.engine.lock:
            self.engine.fade_master(target, ms)

    def fn_setgain(self, params):
        self._input(params, self.engine.program).set_gain(self._number(params))

    def fn_setbalance(self, params):
        self._input(params, self.engine.program).set_balance(self._number(params))

    # buses A..G (como en vMix):
    #   SetBusAVolume (Value 0-100) y SetBusAVolumeFade ("volumen,ms"), de A a G
    #   BusXAudio / BusXAudioOn / BusXAudioOff (Value = A..G): silencio del bus; también BusAAudioOn...
    #   BusXSendToMaster (+On/Off) (Value = A..G): el bus también suena en el master
    _BUS_FUNCTION = re.compile(r"^(?:setbus([a-g])volume(fade)?|bus([a-gx])(audio|sendtomaster)(on|off)?)$")

    def _bus_function(self, name, params):
        match = self._BUS_FUNCTION.match(name)
        if match is None:
            return False
        volume_bus, fade, letter, action, state = match.groups()
        if volume_bus:
            bus = volume_bus.upper()
            if fade:
                target, ms = self._fade_values(params)
            else:
                target, ms = max(0.0, self._number(params, 100.0)) / 100.0, 0
            with self.engine.lock:
                self.engine.fade_bus(bus, target, ms)
            return True
        bus = parse_bus(params.get("Value", "")) if letter == "x" else letter.upper()
        if bus is None or bus == MASTER:
            raise ApiError(f"Bus not found: {params.get('Value', '')} (A-G)")
        on = None if state is None else state == "on"
        entry = self.engine.buses[bus]
        with self.engine.lock:
            if action == "audio":           # On = suena, Off = silenciado
                entry.muted = (not entry.muted) if on is None else not on
            else:
                entry.send = (not entry.send) if on is None else on
            self.engine._changed()
        return True

    # a qué buses va una entrada: AudioBus (alterna), AudioBusOn, AudioBusOff; Value = M, A..G
    # (también varios: "M,A")
    def _input_bus(self, params, on):
        item = self._input(params, self.engine.program)
        buses = parse_buses(params.get("Value", ""))
        if not buses:
            raise ApiError(f"Bus not found: {params.get('Value', '')} (M, A-G)")
        with self.engine.lock:
            for bus in sorted(buses):
                item.set_bus(bus, on)

    def fn_audiobus(self, params): self._input_bus(params, None)
    def fn_audiobuson(self, params): self._input_bus(params, True)
    def fn_audiobusoff(self, params): self._input_bus(params, False)

    def fn_setoutputaudiobus(self, params):
        """Propia de TopoPro: Value = "salida,bus" (stream, stream2, stream3, record, ndi, audio; M o A..G)."""
        key, _, name = str(params.get("Value", "")).partition(",")
        bus = parse_bus(name)
        if key.strip().lower() not in AUDIO_OUTPUTS or bus is None:
            raise ApiError(f"Value must be output,bus ({', '.join(AUDIO_OUTPUTS)}; M, A-G)")
        self.engine.set_output_audio(key.strip().lower(), bus)

    def fn_masteraudioon(self, params): self.engine.master_muted = False
    def fn_masteraudiooff(self, params): self.engine.master_muted = True

    def fn_masteraudio(self, params):
        self.engine.master_muted = not self.engine.master_muted

    def _audio_auto(self, params, on):
        item = self._input(params, self.engine.program)
        with self.engine.lock:
            item.audio_auto = (not item.audio_auto) if on is None else on
            if not item.audio_auto and item.can_play:
                item.playing = True         # suena siempre: tiene que estar corriendo
            self.engine._changed()

    def fn_audioautoon(self, params): self._audio_auto(params, True)
    def fn_audioautooff(self, params): self._audio_auto(params, False)
    def fn_audioauto(self, params): self._audio_auto(params, None)

    def fn_setfader(self, params):
        pass   # barra T de Switch: el motor hace la transición completa con Fade

    # salidas
    def _record(self, on):
        if on and self.engine.output_status("record") is None:
            self.engine.start_record(new_recording_path())
        elif not on:
            self.engine.stop_output("record")

    # streams: Value = 0, 1 o 2 elige uno (como en vMix); sin Value, todos los configurados
    def _stream_indexes(self, params):
        value = str(params.get("Value", "")).strip()
        if not value:
            return None
        if not value.isdigit() or int(value) >= len(stream_keys(self.config)):
            raise ApiError(f"Stream not found: {value} (0-{len(stream_keys(self.config)) - 1})")
        return {int(value)}

    def _streaming(self, indexes):
        keys = stream_keys(self.config)
        return any(self.engine.output_status(keys[i]) is not None for i in (indexes or range(len(keys))))

    def _stream(self, on, params=None):
        indexes = self._stream_indexes(params or {})
        if on:
            if not start_streams(self.engine, self.config, indexes) and not self._streaming(indexes):
                raise ApiError("Streaming destination not configured")
        else:
            for index, key in enumerate(stream_keys(self.config)):
                if indexes is None or index in indexes:
                    self.engine.stop_output(key)

    def _stream_setting(self, params, field):
        """StreamingSetURL / StreamingSetKey: Value = "texto" o "número,texto" (stream 0, 1 o 2)."""
        value = str(params.get("Value", ""))
        index, comma, rest = value.partition(",")
        if comma and index.strip().isdigit() and "://" not in index:
            index, value = int(index.strip()), rest
        else:
            index = 0
        if index >= len(stream_keys(self.config)):
            raise ApiError(f"Stream not found: {index}")
        target = self.config["stream"] if index == 0 else self.config["streams_extra"][index - 1]
        target[field] = value.strip()

    def fn_streamingseturl(self, params): self._stream_setting(params, "url")
    def fn_streamingsetkey(self, params): self._stream_setting(params, "key")

    def _external(self, on):
        if on and self.engine.output_status("ndi") is None:
            self.engine.start_ndi(self.config["ndi_name"])
        elif not on:
            self.engine.stop_output("ndi")

    def fn_startrecording(self, params): self._record(True)
    def fn_stoprecording(self, params): self._record(False)
    def fn_startstoprecording(self, params): self._record(self.engine.output_status("record") is None)
    def fn_startstreaming(self, params): self._stream(True, params)
    def fn_stopstreaming(self, params): self._stream(False, params)

    def fn_startstopstreaming(self, params):
        self._stream(not self._streaming(self._stream_indexes(params)), params)
    def fn_startexternal(self, params): self._external(True)
    def fn_stopexternal(self, params): self._external(False)
    def fn_startstopexternal(self, params): self._external(self.engine.output_status("ndi") is None)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path.rstrip("/").lower() not in ("/api", ""):
            return self._reply(404, b"Not found", "text/plain")
        params = query_params(url.query)
        api = self.server.api
        client = self.client_address[0]
        if not client_allowed(client, self.server.allowed()):
            self.server.refuse(client, "IP no permitida")
            return self._reply(403, b"Forbidden: this address may not use the API", "text/plain")
        if not password_ok(api.config.get("api_password", ""), supplied_password(self.headers, params)):
            self.server.refuse(client, "contraseña incorrecta o faltante")
            return self._reply(401, b"Unauthorized: wrong or missing password", "text/plain",
                               {"WWW-Authenticate": 'Basic realm="TopoPro Engine", charset="UTF-8"'})
        if not params.get("Function"):
            return self._reply(200, api.state_xml(), "text/xml")
        try:
            api.execute(params)
        except ApiError as exc:
            return self._reply(500, str(exc).encode("utf-8"), "text/plain")
        except Exception as exc:
            log.exception("API HTTP: %s", re.sub(r"(?i)((?:password|key)=)[^&]*", r"\1****", self.path))
            return self._reply(500, f"Error: {exc}".encode("utf-8"), "text/plain")
        self._reply(200, b"Function completed successfully.", "text/plain")

    do_POST = do_GET

    def _reply(self, code, body, content_type, headers=None):
        self.send_response(code)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class HttpApiServer(ThreadingHTTPServer):
    daemon_threads = True
    # En Windows, reutilizar dejaría abrir un puerto que ya usa otro programa. En Linux no (eso es
    # SO_REUSEPORT): solo evita que, al reiniciar, las conexiones recién cerradas de Playout dejen el
    # puerto "ocupado" un minuto y el motor arranque sin API.
    allow_reuse_address = os.name != "nt"

    def __init__(self, api, host, port):
        super().__init__((host, port), _Handler)
        self.api = api
        self._allow = (None, None)      # (texto de la configuración, redes) ya interpretado
        self._refused = {}              # IP → última vez que se dejó en el log un rechazo
        threading.Thread(target=self.serve_forever, daemon=True, name="http-api").start()

    def allowed(self):
        """Redes permitidas según la configuración actual (se lee en cada pedido: cambiarla en
        Configurar rige enseguida, sin reiniciar)."""
        text = self.api.config.get("api_allow", "local")
        if self._allow[0] != text:
            try:
                networks = parse_allow(text)
            except ValueError:
                log.warning("API: no se entiende la lista de IPs permitidas %r; se usa la red local", text)
                networks = parse_allow("local")
            self._allow = (text, networks)
        return self._allow[1]

    def refuse(self, client, reason):
        now = time.monotonic()
        if now - self._refused.get(client, -999.0) > 60:      # uno por minuto por IP
            self._refused[client] = now
            log.warning("API: se rechazó un pedido de %s (%s)", client, reason)
