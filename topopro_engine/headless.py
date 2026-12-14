"""TopoPro Engine sin pantalla (servidor Linux): el motor, sus APIs y el panel web, sin ventana.

    python3 TopoPro_Engine_Linux.py              (en el servicio: xvfb-run, ver topopro-engine.service)
    python3 TopoPro_Engine_Linux.py --panel 8100 --format 1080p25

Qt necesita una pantalla para los títulos HTML y el contexto OpenGL: en el servidor la pone
Xvfb (pantalla virtual) y el render va por Mesa (llvmpipe) si no hay placa de video.
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time
from logging.handlers import RotatingFileHandler

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")


def main(argv=None):
    parser = argparse.ArgumentParser(description="TopoPro Engine sin pantalla, con panel web")
    parser.add_argument("--format", help="formato de video (ej.: 1080p25, 1080p50, 720p50)")
    parser.add_argument("--api", help="IP:puerto de la API HTTP (ej.: 0.0.0.0:8088)")
    parser.add_argument("--tcp", type=int, help="puerto de la API TCP (0 = apagada)")
    parser.add_argument("--panel", type=int, help="puerto del panel web (de fábrica 8100)")
    parser.add_argument("--panel-host", default="0.0.0.0", help="dónde escucha el panel (127.0.0.1 = solo por túnel)")
    options = parser.parse_args(argv)

    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS",
                          "--autoplay-policy=no-user-gesture-required --js-flags=--expose-gc")
    sys.setswitchinterval(0.0002)

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from .config import ENGINE_DIR, LOG_FILE, load_config, save_config
    from .core import FORMATS
    from .engine import Engine
    from .html import init_gui
    from .http_api import HttpApi, HttpApiServer, api_addresses, listen_host, parse_endpoint
    from .tcp_api import TcpApiServer
    from .web_panel import PASSWORD_FILE, Panel, PanelServer, ensure_password

    ENGINE_DIR.mkdir(parents=True, exist_ok=True)
    handlers = [RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=2, encoding="utf-8"),
                logging.StreamHandler()]       # journalctl -u topopro-engine
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)
    log = logging.getLogger("engine")

    config = load_config()
    if options.format:
        if options.format not in FORMATS:
            parser.error(f"formato desconocido; opciones: {', '.join(FORMATS)}")
        # --format manda la primera vez y cada vez que se cambia en /etc/default/topopro-engine;
        # si no cambió, queda el formato elegido después en el panel web (Configurar).
        if config.get("format_args") != options.format:
            config["format"] = config["format_args"] = options.format
            save_config(config)
    # A 480p los 6000 kbps de fábrica sobran: 2000 se ven igual y cuidan la conexión.
    if FORMATS[config["format"]].height <= 480 and config["stream"].get("video_kbps") == 6000:
        config["stream"]["video_kbps"] = 2000

    app =QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)        # no hay ventanas: se cierra con SIGTERM
    init_gui()

    engine = Engine(FORMATS[config["format"]])
    engine.encoder = config["encoder"]
    engine.transitions = config["transitions"]
    api = HttpApi(engine, config)
    engine.on_trigger = api.run_trigger
    engine.start()
    # En el servidor no hay parlantes: el monitor de audio local queda apagado.
    engine.load_buses(config["buses"])
    engine.load_output_audio(config["output_audio"])
    engine.load_inputs(config.get("inputs"))
    for slot, entry in enumerate(config["stingers"]):
        engine.set_stinger(slot, entry["path"], entry["cut_ms"])
    lbar = config["lbar"]
    engine.set_lbar(lbar.get("source", ""), lbar.get("position"), lbar.get("size"), lbar.get("ms"))
    api.data.load_config(config["data_sources"])
    api.data.start()

    host, port = parse_endpoint(options.api or config["api"])
    api_server = None
    # Al reiniciar, el motor anterior puede tardar unos segundos en soltar el puerto: se reintenta.
    for attempt in range(10):
        try:
            api_server = HttpApiServer(api, listen_host(host), port)
            log.info("API HTTP en %s", ", ".join(api_addresses(port)))
            break
        except OSError as exc:
            if attempt == 9:
                log.error("No se pudo abrir la API HTTP en el puerto %s: %s (Playout no va a poder manejar el motor)",
                          port, exc)
            else:
                time.sleep(2)
    # Playout con "Motor: Engine" le habla al 8089 (en Windows el 8088 es de vMix). En el servidor no hay
    # vMix: el mismo motor atiende también ahí, así anda con cualquiera de los dos motores elegidos.
    api_server_2 = None
    if api_server is not None and port == 8088:
        try:
            api_server_2 = HttpApiServer(api, listen_host(host), 8089)
            log.info("API HTTP también en el puerto 8089 (Playout con motor Engine)")
        except OSError as exc:
            log.warning("No se pudo abrir la API HTTP en el puerto 8089: %s", exc)
    tcp_port = config["tcp_port"] if options.tcp is None else options.tcp
    tcp_server = None
    if api_server is not None and tcp_port:
        try:
            tcp_server = TcpApiServer(api, api_server, listen_host(host), tcp_port)
        except OSError as exc:
            log.warning("No se pudo abrir la API TCP en el puerto %s: %s", tcp_port, exc)

    def save():
        config["inputs"] = engine.to_config()
        config["lbar"] = dict(engine.lbar)
        config["buses"] = engine.buses_config()
        config["output_audio"] = dict(engine.output_audio)
        config["data_sources"] = api.data.to_config()
        try:
            save_config(config)
        except OSError as exc:
            log.warning("No se pudo guardar la configuración: %s", exc)

    password = ensure_password(config)
    panel = Panel(engine, api, config)

    def restart():
        # Cambio de formato desde el panel: se cierra prolijo (guarda) y systemd lo vuelve a arrancar
        # (Restart=always en topopro-engine.service).
        log.info("Reiniciando el motor para pasar a %s", config["format"])
        os.kill(os.getpid(), signal.SIGTERM)

    panel.restart = restart
    panel_port = options.panel or int(config["panel"].get("port", 8100))
    try:
        panel_server = PanelServer(panel, options.panel_host, panel_port, save)
        log.info("Panel web en http://%s:%s/  (usuario %s)", options.panel_host, panel_port,
                 config["panel"].get("user", "admin"))
        if password:
            log.info("Contraseña inicial del panel en %s", PASSWORD_FILE)
    except OSError as exc:
        panel_server = None
        log.error("No se pudo abrir el panel web en el puerto %s: %s", panel_port, exc)

    # Se guarda solo cada tanto (y al cerrar): entradas, L, buses... igual que la ventana al salir.
    last = {"revision": engine.revision}

    def autosave():
        if engine.revision != last["revision"] or panel.dirty:
            last["revision"], panel.dirty = engine.revision, False
            save()

    saver = QTimer()
    saver.timeout.connect(autosave)
    saver.start(15000)

    for name in ("SIGINT", "SIGTERM"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: app.quit())
    keepalive = QTimer()
    keepalive.timeout.connect(lambda: None)     # deja que Python atienda las señales
    keepalive.start(250)

    code = app.exec()
    save()
    for server in (panel_server, tcp_server, api_server, api_server_2):
        if server is not None:
            server.shutdown()
    api.scripts.stop_all()
    api.data.stop()
    engine.stop()
    log.info("Motor cerrado")
    return code
