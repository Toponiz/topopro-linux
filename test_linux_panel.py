"""Pruebas de la versión Linux: formatos V4L2, nombres de archivo, contraseña y login del panel."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["TOPOPRO_ENGINE_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent))

from topopro_engine.producers import choose_capture_format, parse_v4l2_formats
from topopro_engine.web_panel import Panel, check_password, ensure_password, hash_password, safe_name

V4L2 = """
[video4linux2,v4l2 @ 0x55] Compressed:       mjpeg :          Motion-JPEG : 1920x1080 1280x720 640x480
[video4linux2,v4l2 @ 0x55] Raw       :     yuyv422 :           YUYV 4:2:2 : 640x480 1920x1080
"""


def test_v4l2():
    formats = parse_v4l2_formats(V4L2)
    assert len(formats) == 5
    chosen = choose_capture_format(formats, 1920, 1080, 25)
    assert chosen == {"video_size": "1920x1080", "framerate": "25", "vcodec": "mjpeg"}, chosen
    chosen = choose_capture_format(formats, 640, 480, 25)
    assert chosen["pixel_format"] == "yuyv422", chosen     # crudo chico: sin comprimir


def test_names():
    assert safe_name("../../malo.mp4") == "malo.mp4"
    assert safe_name("C:\\x\\y\\video final.mov") == "video final.mov"
    assert safe_name("virus.exe") is None
    assert safe_name(".oculto.mp4") is None
    assert safe_name("") is None


def test_password_and_login():
    stored = hash_password("una clave larga")
    assert check_password(stored, "una clave larga") and not check_password(stored, "otra")
    assert not check_password("basura", "x")
    config = {"panel": {"user": "admin", "hash": ""}}
    password = ensure_password(config)
    assert password and config["panel"]["hash"]
    assert ensure_password(config) is None               # ya tiene: no la cambia
    panel = Panel(None, None, config)
    token, error = panel.login("1.2.3.4", "admin", password)
    assert token and error is None and panel.valid(token)
    assert panel.login("1.2.3.4", "otro", password) == (None, "clave")
    for _ in range(10):
        panel.login("5.6.7.8", "admin", "mal")
    assert panel.login("5.6.7.8", "admin", password) == (None, "demasiados")
    assert panel.login("1.2.3.4", "admin", password)[0]   # otra IP sigue pudiendo
    panel.logout(token)
    assert not panel.valid(token)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("OK", name)
