"""API TCP del motor (puerto 8099), con el mismo protocolo de texto que la de vMix, para que lo
que ya habla con vMix por TCP (tally, Companion, botoneras) pueda hablar con el motor.

Una orden por línea (terminada en \\r\\n o \\n); cada respuesta empieza con el nombre de la orden:

    FUNCTION Cut Input=2&Duration=500   → FUNCTION OK Completed   /  FUNCTION ER motivo
    TALLY                               → TALLY OK 0120  (por entrada: 0 nada, 1 programa, 2 preview)
    XML                                 → XML <largo>  y en la línea siguiente el estado de GET /api
    XMLTEXT topopro/preview             → XMLTEXT OK 2  (ruta en el XML; "vmix/" también vale;
                                          al final @atributo lee un atributo: topopro/inputs/input[2]/@title)
    ACTS Input 2                        → ACTS OK Input 2 1  (1 = activo, 0 = no)
    SUBSCRIBE TALLY / SUBSCRIBE ACTS    → SUBSCRIBE OK TALLY, y desde ahí avisa solo cada cambio
    UNSUBSCRIBE TALLY / ACTS            → UNSUBSCRIBE OK TALLY
    VERSION                             → VERSION OK TopoPro Engine ...  (también al conectarse)
    QUIT                                → QUIT OK Bye (y cierra)

ACTS avisa: Input (programa), InputPreview, Overlay1..8, InputPlaying (por entrada:
"ACTS OK Input 2 1") y Recording, Streaming, External, FadeToBlack ("ACTS OK Recording 1").

Seguridad, igual que la API HTTP: solo las IPs permitidas. Si la API tiene contraseña, lo primero
tiene que ser "AUTH contraseña" (→ AUTH OK); vMix no la tiene: es propio de TopoPro.
"""
from __future__ import annotations

import logging
import os
import socketserver
import threading
import xml.etree.ElementTree as ET

from . import ENGINE_VERSION
from .http_api import ApiError, client_allowed, password_ok, query_params

log = logging.getLogger("engine.tcp")

NOTIFY_SECONDS = 0.05       # cada cuánto se mira si cambió algo para los suscriptos
GLOBAL_ACTS = ("Recording", "Streaming", "External", "FadeToBlack")


def tally_text(engine):
    """'0120...': una cifra por número de entrada, desde la 1 (0 = nada, 1 = programa, 2 = preview)."""
    with engine.lock:
        numbers = sorted(engine.inputs)
        program, preview = engine.program, engine.preview
        overlays = {o["input"] for o in engine.overlays if o["input"] is not None and o["target"] > 0}
        digits = []
        for number in range(1, (numbers[-1] if numbers else 0) + 1):
            item = engine.inputs.get(number)
            if item is not None and (item is program or item in overlays):
                digits.append("1")          # un overlay al aire también está en programa
            elif item is not None and item is preview:
                digits.append("2")
            else:
                digits.append("0")
    return "".join(digits)


def activators(api):
    """Lo que está activo ahora: {(nombre, número de entrada o None)}."""
    engine = api.engine
    active = set()
    with engine.lock:
        if engine.program is not None:
            active.add(("Input", engine.program.number))
        if engine.preview is not None:
            active.add(("InputPreview", engine.preview.number))
        for slot, overlay in enumerate(engine.overlays, 1):
            if overlay["input"] is not None and overlay["target"] > 0:
                active.add((f"Overlay{slot}", overlay["input"].number))
        for number, item in engine.inputs.items():
            if item.playing:
                active.add(("InputPlaying", number))
        if engine.fade_to_black:
            active.add(("FadeToBlack", None))
    if engine.output_status("record") is not None:
        active.add(("Recording", None))
    if api._streaming(None):
        active.add(("Streaming", None))
    if engine.output_status("ndi") is not None:
        active.add(("External", None))
    return active


def acts_line(name, number, on):
    value = "1" if on else "0"
    return f"ACTS OK {name} {value}" if number is None else f"ACTS OK {name} {number} {value}"


def xml_text(xml_bytes, path):
    """Valor de `path` (como XMLTEXT de vMix) en el estado; None si no existe."""
    root = ET.fromstring(xml_bytes)
    parts = [p for p in path.strip().strip("/").split("/") if p]
    if parts and parts[0].lower() in ("vmix", root.tag.lower()):
        parts = parts[1:]
    attribute = parts.pop()[1:] if parts and parts[-1].startswith("@") else None
    node = root.find("/".join(parts)) if parts else root
    if node is None:
        return None
    return node.get(attribute) if attribute else (node.text or "")


class _Client(socketserver.StreamRequestHandler):
    def setup(self):
        super().setup()
        self.write_lock = threading.Lock()
        # Suscripción → lo último que se le avisó (tally o activadores). Se toma al suscribirse:
        # así no se pierde un cambio que pase justo en ese momento.
        self.subscriptions = {}
        self.authorized = not self.server.api.config.get("api_password", "")

    def send(self, text, payload=None):
        data = (text + "\r\n").encode("utf-8") + (payload or b"")
        with self.write_lock:
            self.wfile.write(data)
            self.wfile.flush()

    def handle(self):
        server = self.server
        client = self.client_address[0]
        if not client_allowed(client, server.allowed()):
            server.refuse(client, "IP no permitida")
            return
        server.add_client(self)
        try:
            self.send(f"VERSION OK TopoPro Engine {ENGINE_VERSION}")
            for raw in self.rfile:
                line = raw.decode("utf-8", "replace").strip()
                if line and not self.command(line):
                    break
        except (ConnectionError, OSError):
            pass
        finally:
            server.remove_client(self)

    def command(self, line):
        """Atiende una orden; False para cerrar la conexión."""
        word, _, rest = line.partition(" ")
        word = word.upper()
        api = self.server.api
        if word == "QUIT":
            self.send("QUIT OK Bye")
            return False
        if word == "AUTH":
            self.authorized = password_ok(api.config.get("api_password", ""), rest)
            self.send("AUTH OK" if self.authorized else "AUTH ER Wrong password")
            return True
        if not self.authorized:
            self.send(f"{word} ER Unauthorized: send AUTH password first")
            return True
        if word == "VERSION":
            self.send(f"VERSION OK TopoPro Engine {ENGINE_VERSION}")
        elif word == "FUNCTION":
            name, _, query = rest.strip().partition(" ")
            params = query_params(query)
            params["Function"] = name
            try:
                api.execute(params)
                self.send("FUNCTION OK Completed")
            except ApiError as exc:
                self.send(f"FUNCTION ER {exc}")
            except Exception as exc:
                log.exception("API TCP: %s", name)
                self.send(f"FUNCTION ER Error: {exc}")
        elif word == "TALLY":
            self.send(f"TALLY OK {tally_text(api.engine)}")
        elif word == "XML":
            xml = api.state_xml() + b"\r\n"
            self.send(f"XML {len(xml)}", xml)
        elif word == "XMLTEXT":
            try:
                value = xml_text(api.state_xml(), rest)
            except (ET.ParseError, SyntaxError) as exc:
                value, error = None, str(exc)
            else:
                error = "Not found"
            self.send(f"XMLTEXT OK {value}" if value is not None else f"XMLTEXT ER {error}")
        elif word == "ACTS":
            name, _, number = rest.strip().partition(" ")
            key = (name, int(number) if number.strip().isdigit() else None)
            matches = [a for a in activators(api) if a[0].lower() == name.lower()]
            if key[1] is not None:
                self.send(acts_line(name, key[1], any(a[1] == key[1] for a in matches)))
            elif name in GLOBAL_ACTS or not matches:
                self.send(acts_line(name, None, bool(matches)))
            else:
                for found in sorted(matches, key=str):
                    self.send(acts_line(found[0], found[1], True))
        elif word in ("SUBSCRIBE", "UNSUBSCRIBE"):
            topic = rest.strip().upper()
            if topic not in ("TALLY", "ACTS"):
                self.send(f"{word} ER Unknown subscription (TALLY or ACTS)")
                return True
            if word == "SUBSCRIBE":
                with self.write_lock:       # que el aviso de un cambio no se adelante a la confirmación
                    current = tally_text(api.engine) if topic == "TALLY" else activators(api)
                    self.subscriptions[topic] = current
                    lines = [f"SUBSCRIBE OK {topic}"] + ([f"TALLY OK {current}"] if topic == "TALLY" else [])
                    self.wfile.write("".join(line + "\r\n" for line in lines).encode("utf-8"))
                    self.wfile.flush()
            else:
                with self.write_lock:
                    self.subscriptions.pop(topic, None)
                self.send(f"UNSUBSCRIBE OK {topic}")
        else:
            self.send(f"{word} ER Unknown command")
        return True


class TcpApiServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    # En Windows dejaría abrir un puerto que ya usa otro programa (vMix); en Linux solo evita la espera
    # de un minuto tras reiniciar (ver HttpApiServer).
    allow_reuse_address = os.name != "nt"

    def __init__(self, api, http_server, host, port):
        super().__init__((host, port), _Client)
        self.api = api
        self._http = http_server        # comparte con la API HTTP quién puede entrar y el registro de rechazos
        self._clients = set()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        threading.Thread(target=self.serve_forever, daemon=True, name="tcp-api").start()
        threading.Thread(target=self._notify, daemon=True, name="tcp-avisos").start()

    def allowed(self):
        return self._http.allowed()

    def refuse(self, client, reason):
        self._http.refuse(client, reason + " (TCP)")

    def add_client(self, client):
        with self._lock:
            self._clients.add(client)

    def remove_client(self, client):
        with self._lock:
            self._clients.discard(client)

    def shutdown(self):
        self._stop.set()
        super().shutdown()
        self.server_close()

    def _notify(self):
        """Avisa a cada suscripto lo que cambió desde lo último que se le avisó."""
        while not self._stop.wait(NOTIFY_SECONDS):
            with self._lock:
                clients = list(self._clients)
            wants = set().union(*(c.subscriptions.keys() for c in clients)) if clients else set()
            if not wants:
                continue
            try:
                now = {"TALLY": tally_text(self.api.engine) if "TALLY" in wants else None,
                       "ACTS": activators(self.api) if "ACTS" in wants else None}
            except Exception:
                log.exception("API TCP: estado para los avisos")
                continue
            for client in clients:
                lines = []
                with client.write_lock:
                    for topic, seen in list(client.subscriptions.items()):
                        current = now[topic]
                        if current is None or current == seen:
                            continue
                        if topic == "TALLY":
                            lines.append(f"TALLY OK {current}")
                        else:
                            lines += [acts_line(n, i, False) for n, i in sorted(seen - current, key=str)]
                            lines += [acts_line(n, i, True) for n, i in sorted(current - seen, key=str)]
                        client.subscriptions[topic] = current
                    if lines:
                        try:
                            client.wfile.write("".join(line + "\r\n" for line in lines).encode("utf-8"))
                            client.wfile.flush()
                        except OSError:
                            pass        # se desconectó: su hilo lo saca de la lista
