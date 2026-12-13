"""Configuración mínima de TopoPro Core para el instalador y las pruebas."""
import tkinter as tk
from topopro_brand import apply_tk
from tkinter import messagebox

from topopro_core import REMOTE_CONFIG_FILE, _atomic_json_write, _read_json, configured_vmix_url, config_from_vmix_url


from topopro_i18n import make_translator

# Textos en el idioma de la suite (lo elige el instalador).
_T = {
    "es": {
        "saved": 'Configuración guardada. El Core la tomará automáticamente.',
        "bad_url": 'Escribí una URL válida, por ejemplo:\nhttp://192.168.1.42:8088/api/',
        "window_title": 'TopoPro Core · Configuración',
        "heading": 'Conexión del canal',
        "channel_name": 'Nombre del canal',
        "default_channel": 'Mi canal TopoPro',
        "vmix_url": 'URL de vMix (la misma que muestra el Playout)',
        "save": 'GUARDAR CONFIGURACIÓN',
    },
    "en": {
        "saved": 'Settings saved. Core will pick them up automatically.',
        "bad_url": 'Enter a valid URL, for example:\nhttp://192.168.1.42:8088/api/',
        "window_title": 'TopoPro Core · Settings',
        "heading": 'Channel connection',
        "channel_name": 'Channel name',
        "default_channel": 'My TopoPro channel',
        "vmix_url": 'vMix URL (the same one Playout shows)',
        "save": 'SAVE SETTINGS',
    },
    "pt": {
        "saved": 'Configuração salva. O Core vai usá-la automaticamente.',
        "bad_url": 'Digite uma URL válida, por exemplo:\nhttp://192.168.1.42:8088/api/',
        "window_title": 'TopoPro Core · Configuração',
        "heading": 'Conexão do canal',
        "channel_name": 'Nome do canal',
        "default_channel": 'Meu canal TopoPro',
        "vmix_url": 'URL do vMix (a mesma que o Playout mostra)',
        "save": 'SALVAR CONFIGURAÇÃO',
    },
}
tr = make_translator(_T)


BG = "#08111d"
PANEL = "#132033"
TEXT = "#eef5ff"
MUTED = "#a9bbd1"
ACCENT = "#00cda5"


def save():
    try:
        url = vmix_var.get().strip()
        config_from_vmix_url(url)
        if not url.endswith("/"):
            url += "/"
        data = _read_json(REMOTE_CONFIG_FILE, {})
        data["channel_name"] = channel_var.get().strip() or tr("default_channel")
        data["vmix_url"] = url
        _atomic_json_write(REMOTE_CONFIG_FILE, data)
        messagebox.showinfo("TopoPro Core", tr("saved"))
        root.destroy()
    except Exception:
        messagebox.showerror("TopoPro Core", tr("bad_url"))


data = _read_json(REMOTE_CONFIG_FILE, {})
root = tk.Tk()
root.title(tr("window_title"))
root.geometry("650x330")
root.configure(bg=BG)
root.resizable(False, False)

tk.Label(root, text="TOPOPRO / CORE", bg=BG, fg=ACCENT, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=30, pady=(26, 2))
tk.Label(root, text=tr("heading"), bg=BG, fg=TEXT, font=("Segoe UI", 24, "bold")).pack(anchor="w", padx=30)
panel = tk.Frame(root, bg=PANEL, padx=22, pady=18)
panel.pack(fill="x", padx=30, pady=20)

tk.Label(panel, text=tr("channel_name"), bg=PANEL, fg=MUTED, font=("Segoe UI", 10)).pack(anchor="w")
channel_var = tk.StringVar(value=str(data.get("channel_name") or tr("default_channel")))
tk.Entry(panel, textvariable=channel_var, bg=BG, fg=TEXT, insertbackground=TEXT, relief="flat", font=("Segoe UI", 11)).pack(fill="x", ipady=8, pady=(4, 12))

tk.Label(panel, text=tr("vmix_url"), bg=PANEL, fg=MUTED, font=("Segoe UI", 10)).pack(anchor="w")
vmix_var = tk.StringVar(value=str(data.get("vmix_url") or configured_vmix_url()))
tk.Entry(panel, textvariable=vmix_var, bg=BG, fg=TEXT, insertbackground=TEXT, relief="flat", font=("Segoe UI", 11)).pack(fill="x", ipady=8, pady=(4, 0))

tk.Button(root, text=tr("save"), command=save, bg=ACCENT, fg="#061019", relief="flat", font=("Segoe UI", 10, "bold"), padx=20, pady=10).pack(anchor="e", padx=30)
apply_tk(root, "core")
root.mainloop()
