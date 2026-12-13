"""Muestra el código corto de vinculación para TopoPro Android."""
import json
import tkinter as tk
import urllib.request
import urllib.error
from topopro_brand import apply_tk

from topopro_core import REMOTE_CONFIG_FILE

try:
    config = json.loads(REMOTE_CONFIG_FILE.read_text(encoding="utf-8"))
except Exception:
    config = {}


request = urllib.request.Request(
    str(config.get("cloud_url") or "https://remote.eymsa.com.ar").rstrip("/") + "/api/v1/core/pair/start",
    data=json.dumps({"channel_code": config.get("cloud_channel_code", "")}).encode(),
    headers={"Content-Type": "application/json", "X-TopoPro-Core-Key": config.get("cloud_core_key", "")},
    method="POST",
)
try:
    if not request.full_url.startswith("https://"):
        raise ValueError("El servidor debe usar HTTPS")
    with urllib.request.urlopen(request, timeout=12) as response:
        code = json.loads(response.read().decode("utf-8"))["code"]
    error_message = ""
except urllib.error.HTTPError as exc:
    code = "ERROR"
    error_message = "Actualizá TopoPro Cloud a V0.1.1 en Debian." if exc.code == 404 else "Revisá canal y clave en CONFIGURAR_NUBE.bat." if exc.code == 401 else "El servidor no pudo generar el código."
except Exception:
    code = "ERROR"
    error_message = "Revisá Internet y ejecutá CONFIGURAR_NUBE.bat."

root = tk.Tk()
root.title("TopoPro · Vincular Android")
root.geometry("580x280")
root.configure(bg="#08111d")
root.resizable(False, False)
tk.Label(root, text="TOPOPRO / REMOTE", bg="#08111d", fg="#35d0c8", font=("Segoe UI", 10, "bold")).pack(pady=(28, 4))
tk.Label(root, text="Vincular celular", bg="#08111d", fg="white", font=("Segoe UI", 23, "bold")).pack()
message = "Código de nube: Wi-Fi o datos móviles.\nVence en 15 minutos. Un solo uso." if code != "ERROR" else error_message
tk.Label(root, text=message, bg="#08111d", fg="#a9bbd1", font=("Segoe UI", 10)).pack(pady=(10, 12))
tk.Label(root, text=code, bg="#132033", fg="#35d0c8", font=("Consolas", 34, "bold"), padx=28, pady=12).pack()
apply_tk(root, "core")
root.mainloop()
