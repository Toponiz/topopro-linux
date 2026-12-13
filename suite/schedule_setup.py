"""Editores oscuros de bibliotecas y múltiples vivos para TopoPro Schedule."""
from __future__ import annotations
from pathlib import Path
import json
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from generator_theme import (ACCENT, BG, BORDER, CARD, MUTED, TEXT, WARNING,
                             dark_check, dark_entry, dark_option, dark_spinbox, fit_to_screen, setup_styles)
from schedule_breaks import clock, manual_span, nth_break, plan_breaks, split_evenly
from topopro_widgets import area_desplazable

DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

def _lang():
    try:
        value=json.loads((Path(os.environ.get("PROGRAMDATA",str(Path.home())))/"TopoPro"/"config.json").read_text(encoding="utf-8")).get("language","es")
        return value if value in ("es","en","pt") else "es"
    except Exception:return "es"
LANG=_lang()
def st(es,en,pt): return {"es":es,"en":en,"pt":pt}[LANG]
DAY_LABELS={"es":DAYS,"en":["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"],"pt":["Segunda-feira","Terça-feira","Quarta-feira","Quinta-feira","Sexta-feira","Sábado","Domingo"]}
def day_label(day): return dict(zip(DAYS,DAY_LABELS[LANG])).get(day,day)

def duration_seconds(value, default_minutes=0):
    """Minutos enteros (configuraciones viejas) o "mm:ss" → segundos."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return int(round(float(default_minutes) * 60))
    if isinstance(value, (int, float)):
        return int(round(float(value) * 60))
    text = str(value).strip().replace(",", ".")
    if ":" not in text:
        return int(round(float(text) * 60))
    parts = text.split(":")
    if len(parts) != 2 or not all(part.strip().isdigit() for part in parts):
        raise ValueError(st(f"Duración inválida: {value}. Usá minutos o mm:ss.",f"Invalid duration: {value}. Use minutes or mm:ss.",f"Duração inválida: {value}. Use minutos ou mm:ss."))
    minutes, seconds = int(parts[0]), int(parts[1])
    if seconds > 59:
        raise ValueError(st(f"Duración inválida: {value}. Los segundos van de 00 a 59.",f"Invalid duration: {value}. Seconds go from 00 to 59.",f"Duração inválida: {value}. Os segundos vão de 00 a 59."))
    return minutes * 60 + seconds

def duration_text(seconds):
    """Segundos → "mm:ss"; minutos enteros quedan como "24" para leerse igual que antes."""
    minutes, rest = divmod(max(0, int(seconds)), 60)
    return f"{minutes}:{rest:02d}" if rest else str(minutes)

def duration_value(seconds):
    """Lo que se guarda: entero si son minutos justos (compatible con versiones viejas)."""
    minutes, rest = divmod(max(0, int(seconds)), 60)
    return minutes if not rest else f"{minutes}:{rest:02d}"

def break_list(value, default_minutes=3):
    """Tanda manual: una duración o varias separadas por "/" (una por tanda) → segundos."""
    if isinstance(value, str) and "/" in value:
        return [duration_seconds(part) for part in value.split("/") if part.strip()]
    return [duration_seconds(value, default_minutes)]

def break_list_value(seconds):
    """Lo que se guarda: igual que antes si es una sola duración, si no "3:48 / 3:47"."""
    if len(set(seconds)) <= 1:
        return duration_value(seconds[0])
    return " / ".join(duration_text(item) for item in seconds)

def is_auto_breaks(item):
    """Tandas calculadas por TopoPro (tilde "Calcular tandas automáticamente")."""
    return bool(item.get("has_breaks")) and item.get("break_mode") == "auto"

def auto_break_settings(item):
    count = item.get("breaks_per_slot")
    return {"slot": duration_seconds(item.get("slot_minutes"), 60),
            "breaks": 3 if count in (None, "") else int(count),
            "min_break": duration_seconds(item.get("min_break"), 0),
            "max_break": duration_seconds(item.get("max_break"), 0),
            "long_mode": "extend" if item.get("long_mode") == "extend" else "split",
            "round_to": duration_seconds(item.get("round_minutes"), 30)}

def event_break_plan(item, duration, slot=None):
    settings = auto_break_settings(item)
    if slot:
        settings["slot"] = slot
    return plan_breaks(duration, **settings)

def hms_seconds(value):
    """ "HH:MM" o "HH:MM:SS" → segundos."""
    parts = str(value or "").strip().split(":")
    if len(parts) == 2:
        parts.append("0")
    if len(parts) != 3 or not all(part.strip().isdigit() for part in parts):
        raise ValueError(st(f"Horario inválido: {value}. Usá HH:MM o HH:MM:SS.",f"Invalid time: {value}. Use HH:MM or HH:MM:SS.",f"Horário inválido: {value}. Use HH:MM ou HH:MM:SS."))
    hours, minutes, seconds = (int(part) for part in parts)
    if hours > 24 or minutes > 59 or seconds > 59:
        raise ValueError(st(f"Horario inválido: {value}.",f"Invalid time: {value}.",f"Horário inválido: {value}."))
    return hours * 3600 + minutes * 60 + seconds

SERIES_HOUR = 3600   # más de una hora entre Inicio y Fin → al menos 2 capítulos

def series_window(item):
    """Segundos entre Inicio y Fin de una serie (None en series viejas sin Fin)."""
    end = str(item.get("end") or "").strip()
    if not end:
        return None
    # La repetición usa la misma franja que la emisión original (_base_start).
    window = hms_seconds(end) - hms_seconds(item.get("_base_start") or item.get("start"))
    if window <= 0:
        raise ValueError(st("El fin tiene que ser posterior al inicio.","The end must be after the start.","O fim deve ser depois do início."))
    return window

def min_series_episodes(window):
    return max(1, -(-int(window) // SERIES_HOUR))

def series_slots(item):
    """Bloque de cada capítulo: la franja Inicio–Fin repartida entre los capítulos del día."""
    window = series_window(item)
    if window is None:
        return None
    return split_evenly(window, max(1, int(item.get("episodes_per_day") or 1)))

def _header(window, section, title, subtitle):
    head = tk.Frame(window, bg=BG, padx=26, pady=20); head.pack(fill="x")
    tk.Label(head, text=section, bg=BG, fg=ACCENT, font=("Segoe UI", 9, "bold")).pack(anchor="w")
    tk.Label(head, text=title, bg=BG, fg=TEXT, font=("Segoe UI Semibold", 22)).pack(anchor="w", pady=(4, 2))
    tk.Label(head, text=subtitle, bg=BG, fg=MUTED, font=("Segoe UI", 10)).pack(anchor="w")

def _label(parent, text, row, column):
    tk.Label(parent, text=text, bg=CARD, fg=MUTED, font=("Segoe UI", 9, "bold")).grid(row=row, column=column, sticky="w", pady=(0, 6), padx=(0, 10))

def _table(parent, columns, pady=(0, 12)):
    """Tabla con barra propia; alto mínimo bajo para que en pantallas chicas
    entre el formulario, con lugar disponible se estira."""
    frame = tk.Frame(parent, bg=CARD); frame.pack(fill="both", expand=True, padx=26, pady=pady)
    tree = ttk.Treeview(frame, columns=columns, show="headings", style="TP.Treeview", height=4)
    bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview); tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y"); tree.pack(side="left", fill="both", expand=True)
    return tree

class LibraryDialog(tk.Toplevel):
    def __init__(self, parent, libraries, on_save):
        super().__init__(parent); self.title(st("TopoPro · Biblioteca de carpetas","TopoPro · Folder library","TopoPro · Biblioteca de pastas")); fit_to_screen(self, 980, 650, 820, 520)
        self.configure(bg=BG); self.transient(parent); setup_styles(self)
        self.libraries = [dict(x) for x in libraries]; self.on_save = on_save
        self.name, self.kind, self.path = tk.StringVar(), tk.StringVar(value="PROGRAMAS"), tk.StringVar()
        canvas, body = area_desplazable(self, BG)
        _header(body, "TOPOPRO / SCHEDULE", st("Biblioteca de contenido","Content library","Biblioteca de conteúdo"), st("Registrá carpetas locales o de red y comprobá su acceso.","Register local or network folders and verify access.","Cadastre pastas locais ou de rede e verifique o acesso."))
        card = tk.Frame(body, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=18, pady=16); card.pack(fill="x", padx=26, pady=(0, 14))
        _label(card, st("NOMBRE CORTO","SHORT NAME","NOME CURTO"), 0, 0); _label(card, st("TIPO","TYPE","TIPO"), 0, 1); _label(card, st("RUTA LOCAL O DE RED","LOCAL OR NETWORK PATH","CAMINHO LOCAL OU DE REDE"), 0, 2)
        dark_entry(card, self.name).grid(row=1, column=0, sticky="ew", padx=(0, 10), ipady=9)
        dark_option(card, self.kind, ("PROGRAMAS", "TANDAS", "RELLENO", "MUSICA")).grid(row=1, column=1, sticky="ew", padx=(0, 10))
        dark_entry(card, self.path).grid(row=1, column=2, sticky="ew", padx=(0, 10), ipady=9)
        ttk.Button(card, text=st("Examinar","Browse","Procurar"), command=self.browse, style="Quiet.TP.TButton").grid(row=1, column=3)
        card.columnconfigure(0, weight=1); card.columnconfigure(2, weight=3)
        actions = tk.Frame(card, bg=CARD); actions.grid(row=2, column=0, columnspan=4, sticky="w", pady=(14, 0))
        ttk.Button(actions, text=st("Agregar / actualizar","Add / update","Adicionar / atualizar"), command=self.add, style="Primary.TP.TButton").pack(side="left")
        ttk.Button(actions, text=st("Probar acceso","Test access","Testar acesso"), command=self.test, style="TP.TButton").pack(side="left", padx=8)
        ttk.Button(actions, text=st("Eliminar","Delete","Excluir"), command=self.delete, style="Danger.TP.TButton").pack(side="left")
        self.tree = _table(body, ("name","kind","path","state"), pady=(0, 14))
        for col, title, width in (("name",st("NOMBRE","NAME","NOME"),160),("kind",st("TIPO","TYPE","TIPO"),110),("path",st("RUTA","PATH","CAMINHO"),500),("state",st("ACCESO","ACCESS","ACESSO"),100)):
            self.tree.heading(col, text=title); self.tree.column(col, width=width)
        self.tree.bind("<<TreeviewSelect>>", self.select); self.refresh()
        footer = tk.Frame(self, bg=BG, padx=26); footer.pack(side="bottom", fill="x", pady=(0, 20), before=canvas)  # fuera del área desplazable: los botones siempre a la vista
        ttk.Button(footer, text=st("Cancelar","Cancel","Cancelar"), command=self.destroy, style="Quiet.TP.TButton").pack(side="right")
        ttk.Button(footer, text=st("Guardar biblioteca","Save library","Salvar biblioteca"), command=self.save, style="Primary.TP.TButton").pack(side="right", padx=8)
    def browse(self):
        value = filedialog.askdirectory(parent=self)
        if value: self.path.set(value)
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for item in self.libraries: self.tree.insert("", "end", values=(item["name"], item["type"], item["path"], st("DISPONIBLE","AVAILABLE","DISPONÍVEL") if Path(item["path"]).is_dir() else st("SIN ACCESO","NO ACCESS","SEM ACESSO")))
    def select(self, _e=None):
        chosen = self.tree.selection()
        if chosen:
            name, kind, path, _ = self.tree.item(chosen[0], "values"); self.name.set(name); self.kind.set(kind); self.path.set(path)
    def add(self):
        name, path = self.name.get().strip(), self.path.get().strip()
        if not name or not path: messagebox.showerror(st("Biblioteca","Library","Biblioteca"), st("Completá nombre y ruta.","Fill in name and path.","Preencha nome e caminho."), parent=self); return
        self.libraries = [x for x in self.libraries if x["name"].lower() != name.lower()]
        self.libraries.append({"name":name, "type":self.kind.get(), "path":path}); self.refresh()
    def test(self): messagebox.showinfo(st("Acceso","Access","Acesso"), st("Carpeta accesible.","Folder accessible.","Pasta acessível.") if Path(self.path.get()).is_dir() else st("No se puede acceder. Revisá red y permisos de Windows.","Cannot access it. Check the network and Windows permissions.","Não é possível acessar. Verifique a rede e as permissões do Windows."), parent=self)
    def delete(self):
        name = self.name.get().strip().lower(); self.libraries = [x for x in self.libraries if x["name"].lower() != name]; self.refresh()
    def save(self): self.on_save(self.libraries); self.destroy()

LONG_MODE_LABELS = {
    "ask": st("Preguntar", "Ask", "Perguntar"),
    "split": st("Dividir en bloques de grilla", "Split into grid blocks", "Dividir em blocos da grade"),
    "extend": st("Usar un bloque más largo", "Use a longer block", "Usar um bloco mais longo"),
}
MANUAL_PRESETS = ((3, 200), (2, 300), (4, 150))   # (tandas, segundos por tanda)


class _TimedEventDialog(tk.Toplevel):
    """Campos comunes para tandas independientes de vivos, películas fijadas y series.

    Con el tilde "Calcular tandas automáticamente" TopoPro arma cada bloque de
    grilla al segundo (schedule_breaks.plan_breaks). Sin el tilde, el usuario
    carga un tramo fijo y una tanda fija (modo manual) y TopoPro solo avisa si
    el bloque no cierra."""
    allow_auto = True        # los vivos ya tienen inicio y fin: solo modo manual
    has_cut_inside = False   # series: en manual, cortar también dentro del capítulo
    fixed_window = False     # series: el bloque sale de Inicio/Fin y siempre lleva tandas

    def init_breaks(self, parent):
        self.has_breaks = tk.BooleanVar(value=self.fixed_window)
        self.block_minutes = tk.StringVar(value="24")
        self.ad_minutes = tk.StringVar(value="3")
        self.event_ads_dir = tk.StringVar()
        self.auto_breaks = tk.BooleanVar(value=self.allow_auto)
        self.slot_minutes = tk.StringVar(value="60")
        self.breaks_per_slot = tk.StringVar(value="3")
        self.min_break = tk.StringVar()
        self.max_break = tk.StringVar()
        self.long_mode = tk.StringVar(value=LONG_MODE_LABELS["ask"])
        self.round_minutes = tk.StringVar(value="30")
        self.cut_inside = tk.BooleanVar(value=False)
        self.preview_text = tk.StringVar()
        if not self.fixed_window:
            toggle = dark_check(parent, st("Tiene tandas","Has breaks","Tem intervalos"), self.has_breaks)
            toggle.configure(command=self.toggle_breaks)
            toggle.pack(anchor="w")
        self.break_frame = tk.Frame(parent, bg=CARD)
        self.break_frame.columnconfigure(0, weight=1)
        if self.allow_auto:
            auto = dark_check(self.break_frame, st("Calcular tandas automáticamente","Calculate breaks automatically","Calcular intervalos automaticamente"), self.auto_breaks)
            auto.configure(command=self.toggle_mode)
            auto.grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.auto_frame = tk.Frame(self.break_frame, bg=CARD)
        slot_label = (st("BLOQUE POR CAPÍTULO (SEGÚN INICIO Y FIN)","BLOCK PER EPISODE (FROM START AND END)","BLOCO POR EPISÓDIO (PELO INÍCIO E FIM)")
                      if self.fixed_window else st("BLOQUE DE GRILLA (MIN o MM:SS)","GRID BLOCK (MIN or MM:SS)","BLOCO DA GRADE (MIN ou MM:SS)"))
        auto_fields = ((slot_label, self.slot_minutes),
                       (st("CANTIDAD DE TANDAS","NUMBER OF BREAKS","QUANTIDADE DE INTERVALOS"), self.breaks_per_slot),
                       (st("TANDA MÍNIMA (OPCIONAL)","MINIMUM BREAK (OPTIONAL)","INTERVALO MÍNIMO (OPCIONAL)"), self.min_break),
                       (st("TANDA MÁXIMA (OPCIONAL)","MAXIMUM BREAK (OPTIONAL)","INTERVALO MÁXIMO (OPCIONAL)"), self.max_break))
        for column, (text, var) in enumerate(auto_fields):
            _label(self.auto_frame, text, 0, column)
            entry = dark_entry(self.auto_frame, var, width=12)
            entry.grid(row=1, column=column, sticky="ew", padx=(0, 10), ipady=8)
            if self.fixed_window and var is self.slot_minutes:
                entry.configure(state="disabled")  # lo calcula TopoPro a partir de Inicio y Fin
            self.auto_frame.columnconfigure(column, weight=1)
        if not self.fixed_window:
            _label(self.auto_frame, st("SI NO ENTRA EN EL BLOQUE","IF IT DOESN'T FIT THE BLOCK","SE NÃO COUBER NO BLOCO"), 2, 0)
            _label(self.auto_frame, st("REDONDEAR BLOQUE LARGO A (MIN)","ROUND LONG BLOCK TO (MIN)","ARREDONDAR BLOCO LONGO PARA (MIN)"), 2, 2)
            dark_option(self.auto_frame, self.long_mode, LONG_MODE_LABELS.values()).grid(row=3, column=0, columnspan=2, sticky="ew", padx=(0, 10))
            dark_entry(self.auto_frame, self.round_minutes, width=12).grid(row=3, column=2, sticky="ew", padx=(0, 10), ipady=8)
        self.manual_frame = tk.Frame(self.break_frame, bg=CARD)
        manual_fields = ((st("BLOQUE (MIN o MM:SS)","BLOCK (MIN or MM:SS)","BLOCO (MIN ou MM:SS)"), self.block_minutes),
                         (st("TANDA (MIN o MM:SS)","BREAK (MIN or MM:SS)","INTERVALO (MIN ou MM:SS)"), self.ad_minutes),
                         (slot_label if self.fixed_window else st("BLOQUE DE GRILLA (PARA CONTROLAR)","GRID BLOCK (TO CHECK)","BLOCO DA GRADE (PARA CONFERIR)"), self.slot_minutes))
        for column, (text, var) in enumerate(manual_fields):
            _label(self.manual_frame, text, 0, column)
            entry = dark_entry(self.manual_frame, var, width=12)
            entry.grid(row=1, column=column, sticky="ew", padx=(0, 10), ipady=8)
            if self.fixed_window and var is self.slot_minutes:
                entry.configure(state="disabled")
            self.manual_frame.columnconfigure(column, weight=1)
        presets = tk.Frame(self.manual_frame, bg=CARD); presets.grid(row=2, column=0, columnspan=3, sticky="w", pady=(10, 0))
        tk.Label(presets, text=st("Atajos:","Presets:","Atalhos:"), bg=CARD, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))
        for count, seconds in MANUAL_PRESETS:
            ttk.Button(presets, text=f"{count} × {clock(seconds)}", style="Quiet.TP.TButton",
                       command=lambda c=count, s=seconds: self.apply_preset(c, s)).pack(side="left", padx=(0, 6))
        if self.has_cut_inside:
            dark_check(self.manual_frame, st("Cortar también dentro de cada capítulo","Also cut inside each episode","Cortar também dentro de cada episódio"),
                       self.cut_inside).grid(row=3, column=0, columnspan=3, sticky="w", pady=(10, 0))
        folder = tk.Frame(self.break_frame, bg=CARD); folder.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        _label(folder, st("CARPETA DE TANDAS","BREAKS FOLDER","PASTA DE INTERVALOS"), 0, 0)
        dark_entry(folder, self.event_ads_dir).grid(row=1, column=0, sticky="ew", padx=(0, 10), ipady=8)
        ttk.Button(folder, text=st("Examinar","Browse","Procurar"), command=self.browse_ads, style="Quiet.TP.TButton").grid(row=1, column=1)
        folder.columnconfigure(0, weight=1)
        if self.allow_auto:
            preview = tk.Frame(self.break_frame, bg=CARD); preview.grid(row=3, column=0, sticky="ew", pady=(12, 0))
            buttons = tk.Frame(preview, bg=CARD); buttons.pack(fill="x")
            ttk.Button(buttons, text=st("Vista previa","Preview","Prévia"), command=lambda: self.show_preview(probe=True), style="TP.TButton").pack(side="left")
            self.edit_button = ttk.Button(buttons, text=st("Editar manualmente","Edit manually","Editar manualmente"), command=self.edit_manually, style="Quiet.TP.TButton")
            self.edit_button.pack(side="left", padx=8)
            self.recalc_button = ttk.Button(buttons, text=st("Recalcular automático","Recalculate automatically","Recalcular automaticamente"), command=self.recalculate, style="Quiet.TP.TButton")
            self.recalc_button.pack(side="left")
            tk.Label(preview, textvariable=self.preview_text, bg=CARD, fg=ACCENT, font=("Consolas", 9),
                     justify="left", anchor="w").pack(fill="x", pady=(8, 0))
            for var in (self.block_minutes, self.ad_minutes, self.slot_minutes, self.breaks_per_slot,
                        self.min_break, self.max_break, self.long_mode, self.round_minutes):
                var.trace_add("write", lambda *_: self.show_preview())
            self.cut_inside.trace_add("write", lambda *_: self.show_preview())
        else:
            self.auto_breaks.set(False)
        if self.fixed_window:
            self.break_frame.pack(fill="x")
        self.toggle_mode()

    def toggle_breaks(self):
        if self.has_breaks.get(): self.break_frame.pack(fill="x", pady=(0 if self.fixed_window else 10, 0))
        else: self.break_frame.pack_forget()
        self.show_preview()

    def toggle_mode(self):
        if self.auto_breaks.get():
            self.manual_frame.grid_remove(); self.auto_frame.grid(row=1, column=0, sticky="ew")
        else:
            self.auto_frame.grid_remove(); self.manual_frame.grid(row=1, column=0, sticky="ew")
        self.show_preview()

    def browse_ads(self):
        value = filedialog.askdirectory(parent=self, title=st("Seleccionar carpeta de tandas","Select breaks folder","Selecionar pasta de intervalos"))
        if value: self.event_ads_dir.set(value)

    def long_mode_key(self):
        label = self.long_mode.get()
        return next((key for key, text in LONG_MODE_LABELS.items() if text == label), "ask")

    def mode_values(self):
        """Campos del modo automático tal como se guardan en el evento."""
        try:
            count = int(str(self.breaks_per_slot.get()).strip() or 0)
        except ValueError:
            raise ValueError(st("La cantidad de tandas tiene que ser un número entero.","The number of breaks must be a whole number.","A quantidade de intervalos deve ser um número inteiro."))
        slot = duration_seconds(self.slot_minutes.get(), 60)
        low, high = duration_seconds(self.min_break.get(), 0), duration_seconds(self.max_break.get(), 0)
        rounding = duration_seconds(self.round_minutes.get(), 30)
        if slot <= 0 or count < 0 or rounding <= 0:
            raise ValueError(st("El bloque de grilla y el redondeo tienen que ser mayores que cero.","The grid block and rounding must be greater than zero.","O bloco da grade e o arredondamento devem ser maiores que zero."))
        if high and low > high:
            raise ValueError(st("La tanda mínima no puede ser mayor que la máxima.","The minimum break cannot be longer than the maximum.","O intervalo mínimo não pode ser maior que o máximo."))
        return {"break_mode": "auto" if self.auto_breaks.get() else "manual",
                "slot_minutes": duration_value(slot), "breaks_per_slot": count,
                "min_break": duration_value(low) if low else "", "max_break": duration_value(high) if high else "",
                "long_mode": self.long_mode_key(), "round_minutes": duration_value(rounding),
                "cut_inside": bool(self.cut_inside.get())}

    def break_values(self):
        enabled = bool(self.has_breaks.get())
        block, adverts = duration_seconds(self.block_minutes.get(), 24), break_list(self.ad_minutes.get())
        folder = self.event_ads_dir.get().strip()
        values = self.mode_values()
        manual = values["break_mode"] == "manual"
        if enabled and (not folder or (manual and (block <= 0 or not adverts or min(adverts) <= 0))):
            raise ValueError(st("Para usar tandas completá bloque, duración y carpeta de tandas.","To use breaks, fill in block, duration and breaks folder.","Para usar intervalos, preencha bloco, duração e pasta de intervalos."))
        return {"has_breaks": enabled, "block_minutes": duration_value(max(1, block)),
                "ad_minutes": break_list_value([max(1, item) for item in adverts] or [180]), "ads_dir": folder, **values}

    @staticmethod
    def break_summary(item):
        if not item.get("has_breaks"):
            return st("Sin tandas","No breaks","Sem intervalos")
        try:
            if is_auto_breaks(item):
                settings = auto_break_settings(item)
                return st(f"Auto · {clock(settings['slot'])} · {settings['breaks']} tandas",
                          f"Auto · {clock(settings['slot'])} · {settings['breaks']} breaks",
                          f"Auto · {clock(settings['slot'])} · {settings['breaks']} intervalos")
            adverts = " · ".join(duration_text(advert) for advert in break_list(item.get('ad_minutes')))
            return f"{duration_text(duration_seconds(item.get('block_minutes'), 24))}/{adverts} min"
        except ValueError:
            return "—"

    # --- Vista previa ---------------------------------------------------------
    def preview_duration(self, probe=False):
        """Duración real del contenido a previsualizar (None si todavía no se sabe)."""
        return None

    def preview_caption(self, duration):
        return st(f"Contenido de {clock(duration)}", f"{clock(duration)} of content", f"Conteúdo de {clock(duration)}")

    def current_plan(self, duration, long_mode=None):
        values = self.mode_values()
        if long_mode:
            values["long_mode"] = long_mode
        return event_break_plan({"has_breaks": True, **values}, duration)

    def show_preview(self, probe=False):
        if not self.allow_auto:
            return
        try:
            self.preview_text.set(self._preview_lines(probe))
        except (ValueError, tk.TclError) as exc:
            self.preview_text.set(f"⚠ {exc}")
        auto = bool(self.auto_breaks.get())
        self.edit_button.state(["disabled"] if not auto else ["!disabled"])
        self.recalc_button.state(["disabled"] if auto else ["!disabled"])

    def _preview_lines(self, probe):
        if not self.has_breaks.get():
            return ""
        duration = self.preview_duration(probe)
        if not duration:
            return st("Elegí el archivo y tocá Vista previa para ver cómo queda cada bloque.",
                      "Pick the file and press Preview to see how each block turns out.",
                      "Escolha o arquivo e clique em Prévia para ver como fica cada bloco.")
        lines = [self.preview_caption(duration)]
        if self.auto_breaks.get():
            plan = self.current_plan(duration)
            for number, slot in enumerate(plan.slots, 1):
                parts = " / ".join(clock(part) for part in slot.parts)
                breaks = " / ".join(clock(item) for item in slot.breaks) or "—"
                lines.append(st(f"Bloque {number} · {clock(slot.length)}:  contenido {parts}  ·  tandas {breaks}",
                                f"Block {number} · {clock(slot.length)}:  content {parts}  ·  breaks {breaks}",
                                f"Bloco {number} · {clock(slot.length)}:  conteúdo {parts}  ·  intervalos {breaks}")
                             + (st(f"  ·  relleno {clock(slot.fill)}", f"  ·  filler {clock(slot.fill)}", f"  ·  preenchimento {clock(slot.fill)}") if slot.fill else ""))
            if self.fixed_window and len(plan.slots) > 1:
                slot = clock(plan.slots[0].length)
                return "\n".join(lines[:1] + [st(f"⚠ El capítulo con sus tandas no entra en un bloque de {slot}. Ampliá la franja o poné menos capítulos.",
                                                 f"⚠ The episode with its breaks doesn't fit a {slot} block. Widen the window or use fewer episodes.",
                                                 f"⚠ O episódio com seus intervalos não cabe em um bloco de {slot}. Amplie a faixa ou use menos episódios.")])
            lines += [f"⚠ {warning}" for warning in plan.warnings]
            return "\n".join(lines)
        # Manual: TopoPro solo valida y avisa si el bloque no cierra.
        block, adverts = duration_seconds(self.block_minutes.get(), 24), break_list(self.ad_minutes.get())
        if block <= 0 or not adverts or min(adverts) <= 0:
            return lines[0]
        cuts = (duration - 1) // block
        total = manual_span(duration, block, adverts)
        target = self.current_plan(duration, "extend" if self.long_mode_key() == "extend" else "split").span
        shown = " / ".join(clock(nth_break(adverts, index)) for index in range(cuts)) or "—"
        lines.append(st(f"{cuts + 1} tramos de hasta {clock(block)}  ·  tandas {shown}  ·  total {clock(total)}",
                        f"{cuts + 1} parts up to {clock(block)}  ·  breaks {shown}  ·  total {clock(total)}",
                        f"{cuts + 1} trechos de até {clock(block)}  ·  intervalos {shown}  ·  total {clock(total)}"))
        if total == target:
            lines.append(st(f"✓ Cierra justo en {clock(target)}", f"✓ Closes exactly at {clock(target)}", f"✓ Fecha exatamente em {clock(target)}"))
        elif total < target:
            lines.append(st(f"⚠ Faltan {clock(target - total)} para cerrar {clock(target)} (la grilla se adelanta)",
                            f"⚠ {clock(target - total)} short of {clock(target)} (the grid moves earlier)",
                            f"⚠ Faltam {clock(target - total)} para fechar {clock(target)} (a grade se adianta)"))
        else:
            lines.append(st(f"⚠ Se pasa {clock(total - target)} de {clock(target)} (la grilla se corre)",
                            f"⚠ {clock(total - target)} over {clock(target)} (the grid slips)",
                            f"⚠ Passa {clock(total - target)} de {clock(target)} (a grade atrasa)"))
        return "\n".join(lines)

    def resolve_long_mode(self):
        """Si el contenido no entra y está en "Preguntar", pregunta qué hacer.
        Devuelve False si el usuario cancela."""
        if not (self.has_breaks.get() and self.auto_breaks.get() and self.long_mode_key() == "ask"):
            return True
        duration = self.preview_duration(probe=True)
        if not duration:
            return True
        split = self.current_plan(duration, "split")
        if len(split.slots) == 1:
            return True
        extend = self.current_plan(duration, "extend")
        slot = clock(split.slots[0].length)
        answer = messagebox.askyesnocancel(
            st("No entra en el bloque","Doesn't fit the block","Não cabe no bloco"),
            st(f"El contenido dura {clock(duration)} y no entra en un bloque de {slot}. ¿Qué querés hacer?\n\n"
               f"Sí = dividir en {len(split.slots)} bloques de {slot}\nNo = usar un bloque de {clock(extend.span)}\nCancelar = volver",
               f"The content runs {clock(duration)} and doesn't fit a {slot} block. What do you want to do?\n\n"
               f"Yes = split into {len(split.slots)} blocks of {slot}\nNo = use one {clock(extend.span)} block\nCancel = go back",
               f"O conteúdo dura {clock(duration)} e não cabe em um bloco de {slot}. O que você quer fazer?\n\n"
               f"Sim = dividir em {len(split.slots)} blocos de {slot}\nNão = usar um bloco de {clock(extend.span)}\nCancelar = voltar"),
            parent=self)
        if answer is None:
            return False
        self.long_mode.set(LONG_MODE_LABELS["split" if answer else "extend"])
        return True

    def edit_manually(self):
        """Pasa a manual con los valores que calculó TopoPro, para ajustarlos."""
        try:
            duration = self.preview_duration(probe=True)
            if not duration or not self.resolve_long_mode():
                return
            plan = self.current_plan(duration)
        except ValueError as exc:
            messagebox.showerror(st("Tandas","Breaks","Intervalos"), str(exc), parent=self); return
        # En manual hay una tanda en cada corte (también entre bloques de grilla):
        # el tiempo total de tandas se reparte entre todos los cortes para que cierre igual.
        block = max(part for slot in plan.slots for part in slot.parts)
        cuts = (duration - 1) // block
        advertising = sum(sum(slot.breaks) for slot in plan.slots)
        self.block_minutes.set(duration_text(block))
        self.ad_minutes.set(str(break_list_value(split_evenly(advertising, cuts) if cuts and advertising >= cuts else [1])))
        self.cut_inside.set(True)
        self.auto_breaks.set(False)
        self.toggle_mode()

    def recalculate(self):
        self.auto_breaks.set(True)
        self.toggle_mode()

    def apply_preset(self, count, seconds):
        """Atajo manual: N tandas de X; el tramo se calcula para que entren justas."""
        try:
            duration = self.preview_duration() or 0
            slot = duration_seconds(self.slot_minutes.get(), 60)
        except ValueError:
            duration, slot = 0, 3600
        content = duration if 0 < duration <= slot else max(1, slot - count * seconds)
        self.ad_minutes.set(duration_text(seconds))
        self.block_minutes.set(duration_text(-(-content // (count + 1))))
        if self.has_cut_inside:
            self.cut_inside.set(True)


class LivesDialog(_TimedEventDialog):
    allow_auto = False

    def __init__(self, parent, lives, inputs, on_save):
        super().__init__(parent); self.title(st("TopoPro · Vivos programados","TopoPro · Scheduled live events","TopoPro · Eventos ao vivo programados")); fit_to_screen(self, 1120, 780, 940, 560)
        self.configure(bg=BG); self.transient(parent); setup_styles(self)
        self.lives = [dict(x) for x in lives]; self.on_save = on_save
        self.name = tk.StringVar(value="Vivo"); self.start = tk.StringVar(value="20:00:00"); self.end = tk.StringVar(value="21:00:00")
        self.input = tk.StringVar(value=inputs[0] if inputs else "Estudio 1")
        canvas, body = area_desplazable(self, BG)
        _header(body, "TOPOPRO / SCHEDULE", st("Vivos programados","Scheduled live events","Eventos ao vivo programados"), st("Definí horario, entrada vMix y tandas opcionales para cada vivo.","Set time, vMix input and optional breaks for each live event.","Defina horário, entrada vMix e intervalos opcionais para cada evento ao vivo."))
        card = tk.Frame(body, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=18, pady=16); card.pack(fill="x", padx=26, pady=(0, 10))
        for label, var, col in ((st("PROGRAMA","PROGRAM","PROGRAMA"),self.name,0),(st("INICIO","START","INÍCIO"),self.start,1),(st("FIN","END","FIM"),self.end,2),(st("ENTRADA VMIX","VMIX INPUT","ENTRADA VMIX"),self.input,3)):
            _label(card, label, 0, col)
            widget = dark_option(card, var, inputs) if col == 3 else dark_entry(card, var)
            widget.grid(row=1, column=col, sticky="ew", padx=(0, 10), ipady=0 if col == 3 else 9)
        card.columnconfigure(0, weight=2); card.columnconfigure(3, weight=2)
        tk.Label(card, text=st("DÍAS DE EMISIÓN","BROADCAST DAYS","DIAS DE EXIBIÇÃO"), bg=CARD, fg=MUTED, font=("Segoe UI", 9, "bold")).grid(row=2, column=0, columnspan=4, sticky="w", pady=(16, 4))
        days = tk.Frame(card, bg=CARD); days.grid(row=3, column=0, columnspan=4, sticky="w")
        self.day_vars = {d: tk.BooleanVar(value=d in DAYS[:5]) for d in DAYS}
        for d, var in self.day_vars.items(): dark_check(days, day_label(d), var).pack(side="left", padx=(0, 9))
        breaks = tk.Frame(body, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=18, pady=12); breaks.pack(fill="x", padx=26, pady=(0,10))
        self.init_breaks(breaks)
        actions = tk.Frame(body, bg=BG); actions.pack(fill="x", padx=26, pady=(0,10))
        ttk.Button(actions, text=st("Agregar vivo","Add live event","Adicionar ao vivo"), command=self.add, style="Primary.TP.TButton").pack(side="left")
        ttk.Button(actions, text=st("Eliminar seleccionado","Delete selected","Excluir selecionado"), command=self.delete, style="Danger.TP.TButton").pack(side="left", padx=8)
        self.tree = _table(body, ("name","days","start","end","input","breaks"))
        for col, title, width in (("name",st("PROGRAMA","PROGRAM","PROGRAMA"),170),("days",st("DÍAS","DAYS","DIAS"),270),("start",st("INICIO","START","INÍCIO"),85),("end",st("FIN","END","FIM"),85),("input",st("ENTRADA","INPUT","ENTRADA"),190),("breaks",st("TANDAS","BREAKS","INTERVALOS"),120)):
            self.tree.heading(col, text=title); self.tree.column(col, width=width)
        self.refresh()
        footer = tk.Frame(self, bg=BG, padx=26); footer.pack(side="bottom", fill="x", pady=(0, 18), before=canvas)
        ttk.Button(footer, text=st("Cancelar","Cancel","Cancelar"), command=self.destroy, style="Quiet.TP.TButton").pack(side="right")
        ttk.Button(footer, text=st("Guardar vivos","Save live events","Salvar eventos ao vivo"), command=self.save, style="Primary.TP.TButton").pack(side="right", padx=8)
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i, item in enumerate(self.lives): self.tree.insert("", "end", iid=str(i), values=(item["name"], ", ".join(day_label(d) for d in item["days"]), item["start"], item["end"], item["input"], self.break_summary(item)))
    def add(self):
        selected = [d for d, var in self.day_vars.items() if var.get()]
        if not selected: messagebox.showerror(st("Vivos","Live events","Ao vivo"), st("Elegí al menos un día.","Select at least one day.","Escolha pelo menos um dia."), parent=self); return
        try: breaks = self.break_values()
        except Exception as exc: messagebox.showerror(st("Vivos","Live events","Ao vivo"), str(exc), parent=self); return
        self.lives.append({"name":self.name.get().strip() or "Vivo", "days":selected, "start":self.start.get().strip(), "end":self.end.get().strip(), "input":self.input.get().strip(), **breaks}); self.refresh()
    def delete(self):
        selected = self.tree.selection()
        if selected: self.lives.pop(int(selected[0])); self.refresh()
    def save(self): self.on_save(self.lives); self.destroy()


class FixedMoviesDialog(_TimedEventDialog):
    def __init__(self, parent, movies, on_save):
        super().__init__(parent); self.title(st("TopoPro · Películas fijadas","TopoPro · Fixed movies","TopoPro · Filmes fixados")); fit_to_screen(self, 1120, 780, 940, 560)
        self.configure(bg=BG); self.transient(parent); setup_styles(self)
        self.movies = [dict(x) for x in movies]; self.on_save = on_save
        self.path = tk.StringVar(); self.name = tk.StringVar(); self.start = tk.StringVar(value="20:00:00")
        self.duration_seconds = 0
        self.end_preview = tk.StringVar(value=st("elegí un archivo","pick a file","escolha um arquivo"))
        self.start.trace_add("write", lambda *_: self._update_end_preview())
        canvas, body = area_desplazable(self, BG)
        _header(body, "TOPOPRO / SCHEDULE", st("Películas fijadas","Fixed movies","Filmes fixados"), st("Elegí una película, sus días, hora exacta y tandas opcionales.","Choose a movie, its days, exact time and optional breaks.","Escolha um filme, os dias, o horário exato e intervalos opcionais."))
        card = tk.Frame(body, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=18, pady=16); card.pack(fill="x", padx=26, pady=(0,10))
        _label(card,st("ARCHIVO DE PELÍCULA","MOVIE FILE","ARQUIVO DO FILME"),0,0); _label(card,st("NOMBRE","NAME","NOME"),0,2); _label(card,st("INICIO","START","INÍCIO"),0,3)
        _label(card, st("FIN (según el archivo)","END (from the file)","FIM (segundo o arquivo)"), 0, 4)
        dark_entry(card,self.path).grid(row=1,column=0,sticky="ew",padx=(0,8),ipady=9)
        ttk.Button(card,text=st("Examinar","Browse","Procurar"),command=self.browse_movie,style="Quiet.TP.TButton").grid(row=1,column=1,padx=(0,10))
        dark_entry(card,self.name).grid(row=1,column=2,sticky="ew",padx=(0,10),ipady=9)
        dark_entry(card,self.start).grid(row=1,column=3,sticky="ew",padx=(0,10),ipady=9)
        tk.Label(card, textvariable=self.end_preview, bg=CARD, fg=ACCENT, font=("Segoe UI", 10, "bold")).grid(row=1, column=4, sticky="w")
        card.columnconfigure(0,weight=4);card.columnconfigure(2,weight=2)
        tk.Label(card,text=st("DÍAS DE EMISIÓN","BROADCAST DAYS","DIAS DE EXIBIÇÃO"),bg=CARD,fg=MUTED,font=("Segoe UI",9,"bold")).grid(row=2,column=0,columnspan=5,sticky="w",pady=(16,4))
        days=tk.Frame(card,bg=CARD);days.grid(row=3,column=0,columnspan=5,sticky="w")
        self.day_vars={d:tk.BooleanVar(value=False) for d in DAYS}
        for d,var in self.day_vars.items():dark_check(days,day_label(d),var).pack(side="left",padx=(0,9))
        breaks=tk.Frame(body,bg=CARD,highlightbackground=BORDER,highlightthickness=1,padx=18,pady=12);breaks.pack(fill="x",padx=26,pady=(0,10))
        self.init_breaks(breaks)
        self.block_minutes.trace_add("write", lambda *_: self._update_end_preview())
        self.ad_minutes.trace_add("write", lambda *_: self._update_end_preview())
        self.has_breaks.trace_add("write", lambda *_: self._update_end_preview())
        actions=tk.Frame(body,bg=BG);actions.pack(fill="x",padx=26,pady=(0,10))
        ttk.Button(actions,text=st("Agregar película","Add movie","Adicionar filme"),command=self.add,style="Primary.TP.TButton").pack(side="left")
        ttk.Button(actions,text=st("Eliminar seleccionada","Delete selected","Excluir selecionado"),command=self.delete,style="Danger.TP.TButton").pack(side="left",padx=8)
        self.tree=_table(body,("name","days","start","end","path","breaks"))
        for col,title,width in (("name",st("PELÍCULA","MOVIE","FILME"),170),("days",st("DÍAS","DAYS","DIAS"),230),("start",st("INICIO","START","INÍCIO"),80),("end",st("FIN","END","FIM"),80),("path",st("ARCHIVO","FILE","ARQUIVO"),330),("breaks",st("TANDAS","BREAKS","INTERVALOS"),120)):
            self.tree.heading(col,text=title);self.tree.column(col,width=width)
        self.refresh()
        footer=tk.Frame(self,bg=BG,padx=26);footer.pack(side="bottom",fill="x",pady=(0,18),before=canvas)
        ttk.Button(footer,text=st("Cancelar","Cancel","Cancelar"),command=self.destroy,style="Quiet.TP.TButton").pack(side="right")
        ttk.Button(footer,text=st("Guardar películas","Save movies","Salvar filmes"),command=self.save,style="Primary.TP.TButton").pack(side="right",padx=8)
    @staticmethod
    def _span(duration, item):
        if duration <= 0:
            return 0
        if not item.get("has_breaks"):
            return duration
        if is_auto_breaks(item):
            return event_break_plan(item, duration).span
        return manual_span(duration, max(1, duration_seconds(item.get("block_minutes"), 24)), break_list(item.get("ad_minutes")))
    @staticmethod
    def _add_seconds(hms, seconds):
        h, m, s = (int(x) for x in hms.split(":"))
        total = (h * 3600 + m * 60 + s + seconds) % 86400
        return f"{total//3600:02d}:{(total%3600)//60:02d}:{total%60:02d}"
    def preview_duration(self, probe=False):
        return self.duration_seconds or None
    def show_preview(self, probe=False):
        super().show_preview(probe)
        self._update_end_preview()
    def _update_end_preview(self):
        try:
            span = self._span(self.duration_seconds, {"has_breaks": self.has_breaks.get(), "block_minutes": self.block_minutes.get(),
                                                      "ad_minutes": self.ad_minutes.get(), **self.mode_values()})
            self.end_preview.set(self._add_seconds(self.start.get(), span) if span > 0 else
                                 st("elegí un archivo","pick a file","escolha um arquivo"))
        except (ValueError, tk.TclError):
            self.end_preview.set("--:--:--")
    def browse_movie(self):
        value=filedialog.askopenfilename(parent=self,title=st("Seleccionar película","Select movie","Selecionar filme"),filetypes=[(st("Videos","Videos","Vídeos"),"*.mp4 *.mov *.mkv *.avi *.mxf *.mpg *.mpeg *.ts *.m2ts *.wmv *.webm"),(st("Todos","All","Todos"),"*.*")])
        if value:
            self.path.set(value)
            if not self.name.get().strip():self.name.set(Path(value).stem)
            # Import diferido: schedule_generator ya importa schedule_setup,
            # así que importarlo arriba del archivo crearía un ciclo.
            from schedule_generator import find_ffprobe, probe_duration
            ffprobe = find_ffprobe()
            if not ffprobe:
                messagebox.showerror(st("Películas fijadas","Fixed movies","Filmes fixados"), st(
                    "No encontré ffprobe.exe para calcular la duración del archivo.",
                    "Couldn't find ffprobe.exe to work out the file's duration.",
                    "Não encontrei o ffprobe.exe para calcular a duração do arquivo."), parent=self)
                self.duration_seconds = 0
            else:
                try:
                    self.duration_seconds = probe_duration(Path(value), ffprobe)
                except Exception as exc:
                    messagebox.showerror(st("Películas fijadas","Fixed movies","Filmes fixados"), str(exc), parent=self)
                    self.duration_seconds = 0
            self.show_preview()
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i,item in enumerate(self.movies):
            try:
                span = self._span(int(item.get("duration") or 0), item)
                end = self._add_seconds(item["start"], span) if span > 0 else "—"
            except ValueError:
                end = "—"
            self.tree.insert("","end",iid=str(i),values=(item["name"],", ".join(day_label(d) for d in item["days"]),item["start"],end,item["path"],self.break_summary(item)))
    def add(self):
        selected=[d for d,var in self.day_vars.items() if var.get()]
        path=self.path.get().strip()
        if not selected:messagebox.showerror(st("Películas fijadas","Fixed movies","Filmes fixados"),st("Elegí al menos un día.","Select at least one day.","Escolha pelo menos um dia."),parent=self);return
        if not path:messagebox.showerror(st("Películas fijadas","Fixed movies","Filmes fixados"),st("Seleccioná el archivo de la película.","Select the movie file.","Selecione o arquivo do filme."),parent=self);return
        if self.duration_seconds <= 0:
            messagebox.showerror(st("Películas fijadas","Fixed movies","Filmes fixados"), st(
                "No pude calcular la duración de ese archivo. Volvé a examinarlo.",
                "Couldn't work out that file's duration. Browse for it again.",
                "Não consegui calcular a duração desse arquivo. Procure-o novamente."), parent=self); return
        try:
            if not self.resolve_long_mode():return
            breaks=self.break_values()
            if is_auto_breaks(breaks):event_break_plan(breaks,self.duration_seconds)  # valida antes de guardar
        except Exception as exc:messagebox.showerror(st("Películas fijadas","Fixed movies","Filmes fixados"),str(exc),parent=self);return
        self.movies.append({"name":self.name.get().strip() or Path(path).stem,"path":path,"days":selected,
                            "start":self.start.get().strip(),"duration":self.duration_seconds,**breaks});self.refresh()
    def delete(self):
        selected=self.tree.selection()
        if selected:self.movies.pop(int(selected[0]));self.refresh()
    def save(self):self.on_save(self.movies);self.destroy()


class SeriesDialog(_TimedEventDialog):
    has_cut_inside = True
    fixed_window = True

    def __init__(self, parent, series, on_save):
        super().__init__(parent); self.title(st("TopoPro · Series programadas","TopoPro · Scheduled series","TopoPro · Séries programadas")); fit_to_screen(self, 1120, 860, 940, 620)
        self.configure(bg=BG); self.transient(parent); setup_styles(self)
        self.series=[dict(x) for x in series]; self.on_save=on_save
        self._episode_probe={}  # carpeta -> duración del primer capítulo (para la vista previa)
        self.folder=tk.StringVar(); self.name=tk.StringVar(); self.start=tk.StringVar(value="18:00:00"); self.end=tk.StringVar(value="19:00:00")
        self.repeat_start=tk.StringVar(); self.episodes=tk.StringVar(value="1"); self.loop=tk.BooleanVar(value=True)
        self.window_info=tk.StringVar()
        canvas,body=area_desplazable(self,BG)
        _header(body,"TOPOPRO / SCHEDULE",st("Series programadas","Scheduled series","Séries programadas"),st("Emití capítulos consecutivos y continuá automáticamente la semana siguiente.","Broadcast consecutive episodes and continue automatically next week.","Exiba episódios consecutivos e continue automaticamente na semana seguinte."))
        card=tk.Frame(body,bg=CARD,highlightbackground=BORDER,highlightthickness=1,padx=18,pady=16);card.pack(fill="x",padx=26,pady=(0,10))
        for text,col in ((st("CARPETA DE CAPÍTULOS","EPISODES FOLDER","PASTA DE EPISÓDIOS"),0),(st("NOMBRE","NAME","NOME"),2),(st("INICIO","START","INÍCIO"),3),(st("FIN","END","FIM"),4),(st("REPETICIÓN (OPCIONAL)","REPEAT (OPTIONAL)","REPETIÇÃO (OPCIONAL)"),5),(st("CAPÍTULOS POR DÍA","EPISODES PER DAY","EPISÓDIOS POR DIA"),6)):_label(card,text,0,col)
        dark_entry(card,self.folder).grid(row=1,column=0,sticky="ew",padx=(0,8),ipady=9)
        ttk.Button(card,text=st("Examinar","Browse","Procurar"),command=self.browse,style="Quiet.TP.TButton").grid(row=1,column=1,padx=(0,10))
        dark_entry(card,self.name).grid(row=1,column=2,sticky="ew",padx=(0,10),ipady=9)
        dark_entry(card,self.start,width=10).grid(row=1,column=3,sticky="ew",padx=(0,10),ipady=9)
        dark_entry(card,self.end,width=10).grid(row=1,column=4,sticky="ew",padx=(0,10),ipady=9)
        dark_entry(card,self.repeat_start,width=10).grid(row=1,column=5,sticky="ew",padx=(0,10),ipady=9)
        self.episodes_box=dark_spinbox(card,self.episodes,1,48,width=5);self.episodes_box.grid(row=1,column=6,sticky="ew",ipady=8)
        tk.Label(card,textvariable=self.window_info,bg=CARD,fg=ACCENT,font=("Segoe UI",9,"bold")).grid(row=2,column=3,columnspan=4,sticky="w",pady=(6,0))
        card.columnconfigure(0,weight=4);card.columnconfigure(2,weight=2)
        tk.Label(card,text=st("DÍAS DE EMISIÓN","BROADCAST DAYS","DIAS DE EXIBIÇÃO"),bg=CARD,fg=MUTED,font=("Segoe UI",9,"bold")).grid(row=3,column=0,columnspan=7,sticky="w",pady=(12,4))
        days=tk.Frame(card,bg=CARD);days.grid(row=4,column=0,columnspan=7,sticky="w")
        self.day_vars={d:tk.BooleanVar(value=d in DAYS[:5]) for d in DAYS}
        for d,var in self.day_vars.items():dark_check(days,day_label(d),var).pack(side="left",padx=(0,9))
        dark_check(card,st("Volver al capítulo 1 al finalizar","Restart at episode 1 when finished","Voltar ao episódio 1 ao terminar"),self.loop).grid(row=5,column=0,columnspan=7,sticky="w",pady=(14,0))
        breaks=tk.Frame(body,bg=CARD,highlightbackground=BORDER,highlightthickness=1,padx=18,pady=12);breaks.pack(fill="x",padx=26,pady=(0,10))
        self.init_breaks(breaks)
        self._syncing=False
        for var in (self.start,self.end,self.episodes):var.trace_add("write",lambda *_:self.sync_window())
        self.sync_window()
        actions=tk.Frame(body,bg=BG);actions.pack(fill="x",padx=26,pady=(0,10))
        ttk.Button(actions,text=st("Agregar serie","Add series","Adicionar série"),command=self.add,style="Primary.TP.TButton").pack(side="left")
        ttk.Button(actions,text=st("Eliminar seleccionada","Delete selected","Excluir selecionada"),command=self.delete,style="Danger.TP.TButton").pack(side="left",padx=8)
        self.tree=_table(body,("name","days","start","end","repeat","episodes","next","folder","breaks"))
        headings=(("name",st("SERIE","SERIES","SÉRIE"),140),("days",st("DÍAS","DAYS","DIAS"),190),("start",st("INICIO","START","INÍCIO"),70),("end",st("FIN","END","FIM"),70),("repeat",st("REPETICIÓN","REPEAT","REPETIÇÃO"),80),("episodes",st("CANT.","COUNT","QTD."),50),("next",st("PRÓXIMO","NEXT","PRÓXIMO"),60),("folder",st("CARPETA","FOLDER","PASTA"),250),("breaks",st("TANDAS","BREAKS","INTERVALOS"),110))
        for col,title,width in headings:self.tree.heading(col,text=title);self.tree.column(col,width=width)
        self.refresh()
        footer=tk.Frame(self,bg=BG,padx=26);footer.pack(side="bottom",fill="x",pady=(0,18),before=canvas)
        ttk.Button(footer,text=st("Cancelar","Cancel","Cancelar"),command=self.destroy,style="Quiet.TP.TButton").pack(side="right")
        ttk.Button(footer,text=st("Guardar series","Save series","Salvar séries"),command=self.save,style="Primary.TP.TButton").pack(side="right",padx=8)
    def browse(self):
        value=filedialog.askdirectory(parent=self,title=st("Seleccionar carpeta de capítulos","Select episodes folder","Selecionar pasta de episódios"))
        if value:self.folder.set(value);self.name.set(self.name.get().strip() or Path(value).name);self.show_preview()
    def preview_caption(self, duration):
        return st(f"Primer capítulo: {clock(duration)} (cada capítulo se calcula con su duración real)",
                  f"First episode: {clock(duration)} (each episode is calculated with its real duration)",
                  f"Primeiro episódio: {clock(duration)} (cada episódio é calculado com sua duração real)")
    def preview_duration(self, probe=False):
        """Duración del primer capítulo de la carpeta, en el mismo orden que usa el generador."""
        folder=self.folder.get().strip()
        if folder in self._episode_probe or not probe or not Path(folder).is_dir():
            return self._episode_probe.get(folder)
        from schedule_generator import MEDIA_EXTENSIONS, find_ffprobe, probe_duration
        files=sorted((Path(d)/n for d,_,names in os.walk(folder) for n in names if Path(n).suffix.lower() in MEDIA_EXTENSIONS),key=lambda p:str(p).lower())
        ffprobe=find_ffprobe()
        if not files or not ffprobe:
            messagebox.showerror(st("Series","Series","Séries"),st("No pude leer la duración de los capítulos de esa carpeta.","Couldn't read the episode durations in that folder.","Não consegui ler a duração dos episódios dessa pasta."),parent=self)
            return None
        try:self._episode_probe[folder]=probe_duration(files[0],ffprobe)
        except Exception as exc:messagebox.showerror(st("Series","Series","Séries"),str(exc),parent=self);return None
        return self._episode_probe[folder]
    def sync_window(self):
        """Inicio/Fin → bloque por capítulo. Más de una hora de franja obliga a
        2 capítulos o más (no se puede dejar 1)."""
        if self._syncing:return
        self._syncing=True
        try:
            window=series_window({"start":self.start.get(),"end":self.end.get()})
            minimum=min_series_episodes(window)
            self.episodes_box.configure(from_=minimum)
            try:count=int(str(self.episodes.get()).strip())
            except ValueError:count=0
            if count<minimum:
                count=minimum;self.episodes.set(str(minimum))
            slot=split_evenly(window,count)[0]
            self.slot_minutes.set(duration_text(slot))
            self.window_info.set(st(f"Franja {clock(window)} · {count} capítulo(s) de {clock(slot)} · mínimo {minimum}",
                                    f"Window {clock(window)} · {count} episode(s) of {clock(slot)} · minimum {minimum}",
                                    f"Faixa {clock(window)} · {count} episódio(s) de {clock(slot)} · mínimo {minimum}"))
        except ValueError as exc:
            self.window_info.set(f"⚠ {exc}")
        finally:
            self._syncing=False
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i,item in enumerate(self.series):self.tree.insert("","end",iid=str(i),values=(item.get("name"),", ".join(day_label(d) for d in item.get("days",[])),item.get("start"),item.get("end") or "—",item.get("repeat_start") or "—",item.get("episodes_per_day",1),int(item.get("next_episode",0))+1,item.get("folder"),self.break_summary(item)))
    def add(self):
        title=st("Series","Series","Séries")
        folder=self.folder.get().strip();days=[d for d,v in self.day_vars.items() if v.get()]
        if not folder or not Path(folder).is_dir():messagebox.showerror(title,st("Seleccioná una carpeta accesible.","Select an accessible folder.","Selecione uma pasta acessível."),parent=self);return
        if not days:messagebox.showerror(title,st("Elegí al menos un día.","Select at least one day.","Escolha pelo menos um dia."),parent=self);return
        try:
            window=series_window({"start":self.start.get(),"end":self.end.get()})
            if self.repeat_start.get().strip() and hms_seconds(self.repeat_start.get())+window>86400:
                raise ValueError(st("La repetición termina después de medianoche.","The repeat ends after midnight.","A repetição termina depois da meia-noite."))
            count=int(str(self.episodes.get()).strip())
        except ValueError as exc:messagebox.showerror(title,str(exc),parent=self);return
        if count<min_series_episodes(window):
            messagebox.showerror(title,st(f"Con más de una hora entre Inicio y Fin van al menos {min_series_episodes(window)} capítulos.",
                                          f"With more than one hour between Start and End there must be at least {min_series_episodes(window)} episodes.",
                                          f"Com mais de uma hora entre Início e Fim são pelo menos {min_series_episodes(window)} episódios."),parent=self);return
        try:
            breaks=self.break_values()
            slot=split_evenly(window,count)[0]
            duration=self.preview_duration(probe=True)
            if duration and is_auto_breaks(breaks) and len(event_break_plan(breaks,duration,slot).slots)>1:
                raise ValueError(st(f"Un capítulo de {clock(duration)} con sus tandas no entra en un bloque de {clock(slot)}. Ampliá la franja o poné menos capítulos.",
                                    f"A {clock(duration)} episode with its breaks doesn't fit a {clock(slot)} block. Widen the window or use fewer episodes.",
                                    f"Um episódio de {clock(duration)} com seus intervalos não cabe em um bloco de {clock(slot)}. Amplie a faixa ou use menos episódios."))
        except Exception as exc:messagebox.showerror(title,str(exc),parent=self);return
        self.series.append({"name":self.name.get().strip() or Path(folder).name,"folder":folder,"days":days,"start":self.start.get().strip(),"end":self.end.get().strip(),"repeat_start":self.repeat_start.get().strip(),"episodes_per_day":count,"next_episode":0,"loop":bool(self.loop.get()),**breaks});self.refresh()
    def delete(self):
        selected=self.tree.selection()
        if selected:self.series.pop(int(selected[0]));self.refresh()
    def save(self):self.on_save(self.series);self.destroy()
