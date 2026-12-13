"""Punto de entrada de TopoProCore.exe; no requiere consola."""
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys

DATA_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro" / "Remote"


def acquire_lock(path):
    """Retiene un bloqueo liberado por el SO aun si el proceso termina mal."""
    handle = open(path, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0, 2)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


class LogStream:
    def __init__(self, logger, level):
        self.logger, self.level = logger, level
    def write(self, value):
        value = value.strip()
        if value:
            self.logger.log(self.level, value)
    def flush(self):
        pass


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    lock = acquire_lock(DATA_DIR / "core_instance.lock")
    if lock is None:
        return 0
    logger = logging.getLogger("topopro.core")
    logger.setLevel(logging.INFO)
    handler = RotatingFileHandler(DATA_DIR / "core.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    original_stdout, original_stderr = sys.stdout, sys.stderr
    sys.stdout = LogStream(logger, logging.INFO)
    sys.stderr = LogStream(logger, logging.ERROR)
    try:
        import topopro_core
        # No registrar tokens de vinculación incluidos en URLs.
        def http_log(self, fmt, *args):
            logger.info("HTTP %s %s", self.command, self.path.split("?", 1)[0])
        topopro_core.CoreHandler.log_message = http_log
        topopro_core.run_server(port=int(os.environ.get("TOPOPRO_CORE_PORT", topopro_core.DEFAULT_PORT)))
        return 0
    except Exception:
        logger.exception("No se pudo iniciar TopoPro Core")
        return 1
    finally:
        sys.stdout, sys.stderr = original_stdout, original_stderr
        handler.close()
        logger.removeHandler(handler)
        lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
