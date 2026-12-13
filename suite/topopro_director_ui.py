"""Ventana de TopoPro Director. Se compila junto con el motor en un único
.exe (ver topopro_director.py: main() crea esta ventana y el hilo de guardia
en el mismo proceso). Acá se configuran TODAS las opciones de Director."""
import queue
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

import topopro_director as director
from generator_theme import (ACCENT, BG, BORDER, CARD, DANGER, MUTED, TEXT,
                             WARNING, dark_check, dark_entry, setup_styles)
from topopro_i18n import make_translator
from topopro_widgets import ToggleSwitch
from topopro_brand import asset_path

COLOR_NIVEL = {"ok": "#4cc38a", "aviso": WARNING, "error": DANGER}

_T = {
    "es": {
        "title": "TopoPro Director", "eyebrow": "TOPOPRO / DIRECTOR",
        "heading": "Guardia y relleno automático",
        "status_off": "● Director desactivado", "status_on_ok": "● Vigilando — Playout conectado",
        "status_on_warn": "● Vigilando — Playout no visible",
        "last_alert": "Último aviso: {text}", "no_alerts": "Sin avisos recientes.",
        "active_title": "Director activo",
        "active_sub": "Con esto apagado, Director sigue abierto pero no vigila ni ofrece relleno.",
        "folder_title": "Carpeta de relleno",
        "folder_sub": "LISTA 1: si un archivo programado falta o no se puede abrir, Director lo reemplaza con videos de acá por el mismo tiempo.",
        "lists_sub": "Listas 2-4: carpeta propia (vacía = usan la de la lista 1).",
        "list_n": "LISTA {n}",
        "browse": "Examinar...", "repeat_check": "Repetir videos para completar el tiempo (si hay pocos en la carpeta)",
        "advanced_title": "Avanzado",
        "advanced_sub": "Cuánto tiempo tiene que estar trabado el reproductor (con el motor en AL_AIRE) antes de avisar.",
        "threshold_label": "Umbral (segundos):",
        "save": "Guardar", "minimize": "Minimizar", "exit": "Salir de Director",
        "folder_missing_title": "Carpeta no encontrada",
        "folder_missing_msg": "La carpeta no existe o no está disponible ahora.\n¿Guardar igual?",
        "bad_threshold_title": "Valor inválido",
        "bad_threshold_msg": "El umbral tiene que ser un número entero de segundos.",
        "save_error_title": "No se pudo guardar",
        "saved_title": "Guardado", "saved_msg": "Configuración guardada.",
        "exit_title": "Salir de TopoPro Director",
        "exit_msg": "Si salís, Director deja de vigilar y de ofrecer relleno hasta que lo vuelvas a abrir. ¿Salir igual?",
    },
    "en": {
        "title": "TopoPro Director", "eyebrow": "TOPOPRO / DIRECTOR",
        "heading": "Guard and automatic filler",
        "status_off": "● Director disabled", "status_on_ok": "● Watching — Playout connected",
        "status_on_warn": "● Watching — Playout not visible",
        "last_alert": "Last alert: {text}", "no_alerts": "No recent alerts.",
        "active_title": "Director active",
        "active_sub": "With this off, Director stays open but doesn't watch or offer filler.",
        "folder_title": "Filler folder",
        "folder_sub": "LIST 1: if a scheduled file is missing or can't be opened, Director replaces it with videos from here for the same time.",
        "lists_sub": "Lists 2-4: their own folder (empty = they use list 1's).",
        "list_n": "LIST {n}",
        "browse": "Browse...", "repeat_check": "Repeat videos to fill the time (if the folder has few clips)",
        "advanced_title": "Advanced",
        "advanced_sub": "How long the player has to be stuck (with the engine ON AIR) before it warns.",
        "threshold_label": "Threshold (seconds):",
        "save": "Save", "minimize": "Minimize", "exit": "Exit Director",
        "folder_missing_title": "Folder not found",
        "folder_missing_msg": "The folder doesn't exist or isn't available right now.\nSave anyway?",
        "bad_threshold_title": "Invalid value",
        "bad_threshold_msg": "The threshold has to be a whole number of seconds.",
        "save_error_title": "Couldn't save",
        "saved_title": "Saved", "saved_msg": "Configuration saved.",
        "exit_title": "Exit TopoPro Director",
        "exit_msg": "If you exit, Director stops watching and offering filler until you open it again. Exit anyway?",
    },
    "pt": {
        "title": "TopoPro Director", "eyebrow": "TOPOPRO / DIRECTOR",
        "heading": "Guarda e preenchimento automático",
        "status_off": "● Director desativado", "status_on_ok": "● Vigiando — Playout conectado",
        "status_on_warn": "● Vigiando — Playout não visível",
        "last_alert": "Último aviso: {text}", "no_alerts": "Sem avisos recentes.",
        "active_title": "Director ativo",
        "active_sub": "Com isso desligado, Director continua aberto mas não vigia nem oferece preenchimento.",
        "folder_title": "Pasta de preenchimento",
        "folder_sub": "LISTA 1: se um arquivo programado faltar ou não abrir, Director o substitui por vídeos daqui pelo mesmo tempo.",
        "lists_sub": "Listas 2-4: pasta própria (vazia = usam a da lista 1).",
        "list_n": "LISTA {n}",
        "browse": "Procurar...", "repeat_check": "Repetir vídeos para completar o tempo (se a pasta tiver poucos)",
        "advanced_title": "Avançado",
        "advanced_sub": "Quanto tempo o player precisa ficar travado (com o motor NO AR) antes de avisar.",
        "threshold_label": "Limite (segundos):",
        "save": "Salvar", "minimize": "Minimizar", "exit": "Sair do Director",
        "folder_missing_title": "Pasta não encontrada",
        "folder_missing_msg": "A pasta não existe ou não está disponível agora.\nSalvar assim mesmo?",
        "bad_threshold_title": "Valor inválido",
        "bad_threshold_msg": "O limite precisa ser um número inteiro de segundos.",
        "save_error_title": "Não foi possível salvar",
        "saved_title": "Salvo", "saved_msg": "Configuração salva.",
        "exit_title": "Sair do TopoPro Director",
        "exit_msg": "Se você sair, Director para de vigiar e de oferecer preenchimento até você abrir de novo. Sair assim mesmo?",
    },
}
tr = make_translator(_T)


def cargar_config():
    datos = director.leer_json(director.DIRECTOR_CONFIG_FILE)
    base = dict(director.CONFIG_POR_DEFECTO)
    if isinstance(datos, dict):
        base.update(datos)
    return base


def guardar_config(cambios: dict):
    """Cambia solo las claves de `cambios` y conserva el resto del archivo
    (así una futura opción que no pasa por esta ventana no se pierde)."""
    datos = director.leer_json(director.DIRECTOR_CONFIG_FILE)
    if not isinstance(datos, dict):
        datos = dict(director.CONFIG_POR_DEFECTO)
    datos.update(cambios)
    director.escribir_json_atomico(director.DIRECTOR_CONFIG_FILE, datos)


def estado_director():
    """(playout_visible, texto del último aviso, activo) desde director_status.json."""
    datos = director.leer_json(director.DIRECTOR_STATUS_FILE)
    if not isinstance(datos, dict):
        return False, "", True
    eventos = datos.get("eventos_recientes") or []
    ultimo = f"{eventos[-1].get('tipo')}: {eventos[-1].get('detalle')}" if eventos else ""
    return bool(datos.get("playout_visible")), ultimo, bool(datos.get("activo", True))


class VentanaDirector:
    def __init__(self, root, cfg=None, al_salir_definitivo=None):
        self.root = root
        self.al_salir_definitivo = al_salir_definitivo
        root.title(tr("title"))
        root.configure(bg=BG)
        root.geometry("680x700")
        root.minsize(600, 640)
        setup_styles(root)
        self._icon_image = None
        try:
            icon_path = asset_path("director")
            if icon_path.is_file():
                self._icon_image = tk.PhotoImage(file=str(icon_path))
                root.iconphoto(True, self._icon_image)
        except Exception:
            pass  # sin ícono no es motivo para no abrir la ventana
        root.protocol("WM_DELETE_WINDOW", self.minimizar)  # el guardia no se cierra por accidente

        datos = cargar_config()
        self.var_activo = tk.BooleanVar(value=bool(datos.get("activo", True)))
        self.var_carpeta = tk.StringVar(value=datos.get("carpeta_relleno", ""))
        self.var_repetir = tk.BooleanVar(value=bool(datos.get("relleno_permitir_repetir", True)))
        propias = datos.get("carpetas_listas") if isinstance(datos.get("carpetas_listas"), dict) else {}
        self.vars_listas = {n: tk.StringVar(value=str(propias.get(str(n)) or "")) for n in (2, 3, 4)}
        umbral = (datos.get("checks", {}).get("scheduler_trabado", {}) or {}).get("umbral_segundos_restante_pegado", 30)
        self.var_umbral = tk.StringVar(value=str(umbral))
        self.resultados = queue.Queue()
        self.revision_actual = 0

        self._encabezado()
        self._card_activo()
        self._card_relleno()
        self._card_avanzado()
        self._pie()

        self.revisar_carpeta()
        self.actualizar_estado()
        self.sondear_resultados()

    # ---------------------------------------------------------------- UI --
    def _encabezado(self):
        tk.Label(self.root, text=tr("eyebrow"), bg=BG, fg=ACCENT,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=24, pady=(18, 0))
        tk.Label(self.root, text=tr("heading"), bg=BG, fg=TEXT,
                 font=("Segoe UI", 20, "bold")).pack(anchor="w", padx=24)
        self.lbl_estado = tk.Label(self.root, text="", bg=BG, fg=MUTED, font=("Segoe UI", 10, "bold"))
        self.lbl_estado.pack(anchor="w", padx=24, pady=(2, 0))
        self.lbl_aviso = tk.Label(self.root, text="", bg=BG, fg=MUTED, wraplength=620,
                                  justify="left", font=("Segoe UI", 9))
        self.lbl_aviso.pack(anchor="w", padx=24, pady=(0, 14))

    def _card(self, titulo, subtitulo=None):
        card = tk.Frame(self.root, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        card.pack(fill="x", padx=24, pady=(0, 14))
        inner = tk.Frame(card, bg=CARD)
        inner.pack(fill="x", padx=18, pady=14)
        tk.Label(inner, text=titulo, bg=CARD, fg=TEXT, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        if subtitulo:
            tk.Label(inner, text=subtitulo, bg=CARD, fg=MUTED, font=("Segoe UI", 9),
                     wraplength=580, justify="left").pack(anchor="w", pady=(2, 10))
        return inner

    def _card_activo(self):
        inner = self._card(tr("active_title"), tr("active_sub"))
        fila = tk.Frame(inner, bg=CARD)
        fila.pack(anchor="w")
        self.switch_activo = ToggleSwitch(fila, value=self.var_activo.get(),
                                          command=self.al_cambiar_activo, bg=CARD)
        self.switch_activo.pack(side="left")

    def _card_relleno(self):
        inner = self._card(tr("folder_title"), tr("folder_sub"))
        inner.columnconfigure(0, weight=1)
        fila = tk.Frame(inner, bg=CARD)
        fila.pack(fill="x")
        fila.columnconfigure(0, weight=1)
        dark_entry(fila, self.var_carpeta).grid(row=0, column=0, sticky="ew", ipady=7)
        ttk.Button(fila, text=tr("browse"), style="Blue.TP.TButton",
                   command=self.elegir_carpeta).grid(row=0, column=1, padx=(10, 0))

        self.lbl_diagnostico = tk.Label(inner, text="", bg=CARD, fg=MUTED, justify="left",
                                        wraplength=580, font=("Segoe UI", 10))
        self.lbl_diagnostico.pack(anchor="w", pady=(10, 6))

        # Listas 2-4: carpeta propia (vacía = la de la lista 1).
        tk.Label(inner, text=tr("lists_sub"), bg=CARD, fg=MUTED, font=("Segoe UI", 9),
                 wraplength=580, justify="left").pack(anchor="w", pady=(4, 4))
        for numero, var in self.vars_listas.items():
            fila_lista = tk.Frame(inner, bg=CARD)
            fila_lista.pack(fill="x", pady=(0, 4))
            fila_lista.columnconfigure(1, weight=1)
            tk.Label(fila_lista, text=tr("list_n", n=numero), bg=CARD, fg=TEXT, width=8, anchor="w",
                     font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w")
            dark_entry(fila_lista, var).grid(row=0, column=1, sticky="ew", ipady=4)
            ttk.Button(fila_lista, text=tr("browse"), style="TP.TButton",
                       command=lambda v=var: self.elegir_carpeta_lista(v)).grid(row=0, column=2, padx=(10, 0))

        dark_check(inner, tr("repeat_check"),
                   self.var_repetir).pack(anchor="w", pady=(6, 0))

    def _card_avanzado(self):
        inner = self._card(tr("advanced_title"), tr("advanced_sub"))
        fila = tk.Frame(inner, bg=CARD)
        fila.pack(anchor="w")
        tk.Label(fila, text=tr("threshold_label"), bg=CARD, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side="left")
        dark_entry(fila, self.var_umbral, width=8).pack(side="left", padx=(8, 0), ipady=4)

    def _pie(self):
        botones = tk.Frame(self.root, bg=BG)
        botones.pack(side="bottom", fill="x", padx=24, pady=18)
        ttk.Button(botones, text=tr("save"), style="Primary.TP.TButton",
                   command=self.guardar).pack(side="right")
        ttk.Button(botones, text=tr("minimize"), style="TP.TButton",
                   command=self.minimizar).pack(side="right", padx=(0, 10))
        ttk.Button(botones, text=tr("exit"), style="Danger.TP.TButton",
                   command=self.salir).pack(side="left")

    # ----------------------------------------------------------- Acciones --
    def minimizar(self):
        self.root.iconify()

    def salir(self):
        if not messagebox.askyesno(tr("exit_title"), tr("exit_msg")):
            return
        if self.al_salir_definitivo:
            self.al_salir_definitivo()
        self.root.destroy()

    def al_cambiar_activo(self, activo):
        try:
            guardar_config({"activo": bool(activo)})
        except OSError as exc:
            self.switch_activo.set(not activo)
            messagebox.showerror(tr("save_error_title"), str(exc))

    def elegir_carpeta(self):
        carpeta = filedialog.askdirectory(title=tr("folder_title"),
                                          initialdir=self.var_carpeta.get() or None)
        if carpeta:
            self.var_carpeta.set(carpeta.replace("/", "\\") if "\\" in carpeta or ":" in carpeta else carpeta)
            self.revisar_carpeta()

    def elegir_carpeta_lista(self, var):
        carpeta = filedialog.askdirectory(title=tr("folder_title"),
                                          initialdir=var.get() or self.var_carpeta.get() or None)
        if carpeta:
            var.set(carpeta.replace("/", "\\") if "\\" in carpeta or ":" in carpeta else carpeta)

    def revisar_carpeta(self):
        self.revision_actual += 1
        numero = self.revision_actual
        carpeta = self.var_carpeta.get().strip()
        self.lbl_diagnostico.config(text="...", fg=MUTED)

        def trabajo():
            self.resultados.put((numero, director.diagnosticar_carpeta(carpeta)))
        threading.Thread(target=trabajo, daemon=True).start()

    def sondear_resultados(self):
        try:
            while True:
                numero, resultado = self.resultados.get_nowait()
                if numero == self.revision_actual:
                    self.lbl_diagnostico.config(text=resultado["mensaje"], fg=COLOR_NIVEL[resultado["nivel"]])
        except queue.Empty:
            pass
        self.root.after(200, self.sondear_resultados)

    def actualizar_estado(self):
        playout_visible, ultimo, activo = estado_director()
        # El interruptor puede haber cambiado desde afuera (el switch de
        # Playout escribe el mismo archivo de config): lo seguimos acá sin
        # volver a guardar, para no generar un loop de escrituras.
        if self.switch_activo.get() != activo:
            self.switch_activo.set(activo, notify=False)
        if not activo:
            self.lbl_estado.config(text=tr("status_off"), fg=WARNING)
        elif playout_visible:
            self.lbl_estado.config(text=tr("status_on_ok"), fg=COLOR_NIVEL["ok"])
        else:
            self.lbl_estado.config(text=tr("status_on_warn"), fg=WARNING)
        self.lbl_aviso.config(text=tr("last_alert", text=ultimo) if ultimo else tr("no_alerts"))
        self.root.after(2000, self.actualizar_estado)

    def guardar(self):
        carpeta = self.var_carpeta.get().strip()
        propias = {str(n): v.get().strip() for n, v in self.vars_listas.items() if v.get().strip()}
        faltan = [c for c in [carpeta, *propias.values()] if c and not director.Path(c).is_dir()]
        if faltan:
            if not messagebox.askyesno(tr("folder_missing_title"), tr("folder_missing_msg")):
                return
        try:
            umbral = int(self.var_umbral.get().strip() or 30)
        except ValueError:
            messagebox.showerror(tr("bad_threshold_title"), tr("bad_threshold_msg"))
            return
        datos_actuales = cargar_config()
        checks = dict(datos_actuales.get("checks") or {})
        checks["scheduler_trabado"] = {**checks.get("scheduler_trabado", {}),
                                       "umbral_segundos_restante_pegado": umbral}
        try:
            guardar_config({
                "activo": self.var_activo.get(),
                "carpeta_relleno": carpeta,
                "carpetas_listas": propias,
                "relleno_permitir_repetir": self.var_repetir.get(),
                "checks": checks,
            })
        except OSError as exc:
            messagebox.showerror(tr("save_error_title"), str(exc))
            return
        messagebox.showinfo(tr("saved_title"), tr("saved_msg"))


def main():
    """Solo para abrir la ventana suelta, sin el hilo de guardia (uso interno
    de desarrollo/pruebas). El .exe real arranca por topopro_director.main()."""
    root = tk.Tk()
    VentanaDirector(root)
    root.mainloop()


if __name__ == "__main__":
    main()
