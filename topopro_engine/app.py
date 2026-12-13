"""Arranque de TopoPro Engine."""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time
from logging.handlers import RotatingFileHandler

# Por si se arranca sin TopoPro_Engine.py: numpy todavía no se cargó (ver TopoPro_Engine.py).
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")


def main(argv=None):
    parser = argparse.ArgumentParser(description="TopoPro Engine - motor de video")
    parser.add_argument("--format", help="formato de video (ej.: 1080p25, 1080p50, 720p50)")
    parser.add_argument("--api", help="IP:puerto de la API HTTP (ej.: 192.168.1.80:8088)")
    parser.add_argument("--tcp", type=int, help="puerto de la API TCP (0 = apagada; de fábrica 8099)")
    parser.add_argument("--restarted", action="store_true", help=argparse.SUPPRESS)   # relanzado por el propio motor
    parser.add_argument("--screenshot", help=argparse.SUPPRESS)   # captura la ventana y sale (pruebas)
    parser.add_argument("--make-stinger", nargs=2, metavar=("RECETA", "SALIDA"), help=argparse.SUPPRESS)
    options = parser.parse_args(argv)

    if options.make_stinger:
        # Proceso aparte que lanza la ventana de stingers: genera el video y sale, sin abrir el motor.
        from .core import DEFAULT_FORMAT, FORMATS
        from .stinger_maker import run
        return run(*options.make_stinger, FORMATS[options.format if options.format in FORMATS else DEFAULT_FORMAT])

    # La página de títulos se captura al tamaño exacto del canal: sin escalado de pantalla.
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")
    # --expose-gc: la entrada de títulos pide una limpieza de memoria cada tanto (ver html.py).
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS",
                          "--autoplay-policy=no-user-gesture-required --js-flags=--expose-gc")
    # Con los 5 ms por defecto, el hilo de la salida espera tanto su turno frente al render, los
    # títulos y la interfaz que a 50/60 fps no llega a mandar cada cuadro y el stream los pierde.
    sys.setswitchinterval(0.0002)

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from .config import ENGINE_DIR, LOG_FILE, load_config
    from .core import FORMATS
    from .engine import Engine
    from .html import init_gui
    from .i18n import tr
    from .ui import MainWindow
    from .http_api import HttpApi, HttpApiServer, api_addresses, listen_host, parse_endpoint
    from .tcp_api import TcpApiServer

    ENGINE_DIR.mkdir(parents=True, exist_ok=True)
    handlers = [RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=2, encoding="utf-8")]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)
    log = logging.getLogger("engine")

    config = load_config()
    if options.format:
        if options.format not in FORMATS:
            parser.error(f"formato desconocido; opciones: {', '.join(FORMATS)}")
        config["format"] = options.format

    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(True)
    init_gui()

    if config.get("high_priority", True):
        from .realtime import raise_process_priority
        raise_process_priority()
    engine = Engine(FORMATS[config["format"]])
    engine.encoder = config["encoder"]
    engine.transitions = config["transitions"]     # la misma lista: lo que cambie la API queda guardado
    api = HttpApi(engine, config)
    engine.on_trigger = api.run_trigger             # los disparadores son llamadas a la API
    engine.start()

    def open_server(factory):
        """Tras un reinicio automático el motor anterior puede tardar en soltar el puerto."""
        deadline = time.monotonic() + (10.0 if options.restarted else 0.0)
        while True:
            try:
                return factory()
            except OSError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.5)

    if config.get("audio_monitor"):
        engine.set_audio_monitor(True)
    engine.load_buses(config["buses"])
    engine.load_output_audio(config["output_audio"])
    engine.load_inputs(config.get("inputs"))
    for slot, entry in enumerate(config["stingers"]):
        engine.set_stinger(slot, entry["path"], entry["cut_ms"])
    lbar = config["lbar"]
    engine.set_lbar(lbar.get("source", ""), lbar.get("position"), lbar.get("size"), lbar.get("ms"))
    api.data.load_config(config["data_sources"])    # después de las entradas: los vínculos las buscan
    api.data.start()

    host, port = parse_endpoint(options.api or config["api"])
    host = listen_host(host)        # como vMix: 127.0.0.1 y la IP de la PC a la vez
    try:
        api_server = open_server(lambda: HttpApiServer(api, host, port))
        api_status = "API " + " · ".join(api_addresses(port))
        log.info("API HTTP en %s", ", ".join(api_addresses(port)))
    except OSError as exc:
        api_server = None
        api_status = tr("API sin puerto")
        log.warning("No se pudo abrir la API HTTP en %s:%s: %s", host, port, exc)
    tcp_port = config["tcp_port"] if options.tcp is None else options.tcp
    tcp_server = None
    if api_server is not None and tcp_port:
        try:
            tcp_server = open_server(lambda: TcpApiServer(api, api_server, host, tcp_port))
            api_status += f"  TCP {tcp_port}"
        except OSError as exc:
            # vMix en la misma PC usa el 8099: el motor sigue, solo sin API TCP.
            log.warning("No se pudo abrir la API TCP en %s:%s: %s", host, tcp_port, exc)
            api_status += f"  {tr('TCP sin puerto')}"

    window = MainWindow(engine, config, api_status, api.data)
    try:
        import topopro_glass        # aspecto glass de la suite (vive en la carpeta de la suite)
        topopro_glass.apply(window, "#18C8F4")
    except ImportError:
        log.info("Sin topopro_glass: aspecto clásico")
    window.show()
    if api_server is None:
        QMessageBox.warning(window, "TopoPro Engine",
                            tr("No se pudo abrir la API HTTP en {host}:{port}.\n\n"
                               "La IP tiene que ser de esta PC y el puerto tiene que estar libre "
                               "(otro programa de video en la misma PC puede estar usando el 8088).\n"
                               "Cambialo en Configurar.", host=host, port=port))
    if options.screenshot:
        QTimer.singleShot(6000, lambda: (window.grab().save(options.screenshot), app.quit()))

    signal.signal(signal.SIGINT, lambda *_: app.quit())
    keepalive = QTimer()
    keepalive.timeout.connect(lambda: None)   # deja que Python atienda Ctrl+C
    keepalive.start(250)

    code = app.exec()
    window.save()
    if tcp_server is not None:
        tcp_server.shutdown()
    if api_server is not None:
        api_server.shutdown()
    api.scripts.stop_all()                           # que ningún script llame a un motor que se cierra
    api.data.stop()
    engine.stop()
    return code
