"""Widgets Tk chicos, compartidos entre varias apps de la suite."""
import tkinter as tk
from tkinter import ttk


def ajustar_a_pantalla(ventana, ancho, alto, min_ancho, min_alto):
    """Tamaño inicial que nunca supera la pantalla (deja lugar para la barra
    de tareas y la barra de título) y centra la ventana. En pantallas chicas
    también baja el mínimo, para que los botones de abajo queden a la vista."""
    pantalla_ancho, pantalla_alto = ventana.winfo_screenwidth(), ventana.winfo_screenheight()
    ancho, alto = min(ancho, pantalla_ancho - 40), min(alto, pantalla_alto - 110)
    x, y = max(0, (pantalla_ancho - ancho) // 2), max(0, (pantalla_alto - 110 - alto) // 2)
    ventana.geometry(f"{ancho}x{alto}+{x}+{y}")
    ventana.minsize(min(min_ancho, ancho), min(min_alto, alto))


# Controles que ya usan la rueda del mouse para sí mismos.
_RUEDA_PROPIA = ("TCombobox", "Spinbox", "TSpinbox")
_RUEDA_SI_DESBORDA = ("Treeview", "Text", "Listbox")


def area_desplazable(ventana, bg):
    """Área con barra vertical para el contenido de una ventana.

    Devuelve (canvas, frame): el contenido va dentro del frame. En pantallas
    grandes entra entero (sin barra y lo que tenga expand=True se estira); en
    chicas aparece la barra y se desplaza también con la rueda del mouse.
    Lo que tiene que quedar siempre a la vista (los botones de abajo) se
    empaqueta en la ventana con before=canvas."""
    canvas = tk.Canvas(ventana, bg=bg, highlightthickness=0, bd=0, yscrollincrement=30)
    barra = ttk.Scrollbar(ventana, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=barra.set)
    canvas.pack(side="left", fill="both", expand=True)
    area = tk.Frame(canvas, bg=bg)
    area_id = canvas.create_window(0, 0, window=area, anchor="nw")
    medida = {"alto": None}

    def acomodar(_event=None):
        necesario, disponible = area.winfo_reqheight(), canvas.winfo_height()
        medida["alto"] = necesario
        alto = max(necesario, disponible)
        canvas.itemconfigure(area_id, width=canvas.winfo_width(), height=alto)
        canvas.configure(scrollregion=(0, 0, canvas.winfo_width(), alto))
        if necesario > disponible and not barra.winfo_ismapped():
            barra.pack(side="right", fill="y", before=canvas)
        elif necesario <= disponible and barra.winfo_ismapped():
            barra.pack_forget()
            canvas.yview_moveto(0)

    def vigilar():
        # Al mostrar u ocultar partes (por ejemplo "Tiene tandas") cambia el
        # alto pedido sin que llegue ningún <Configure>: se revisa cada tanto.
        try:
            if area.winfo_reqheight() != medida["alto"]:
                acomodar()
            area.after(300, vigilar)
        except tk.TclError:
            pass  # ventana cerrada

    def rueda(event):
        widget = event.widget
        if not barra.winfo_ismapped() or isinstance(widget, str):
            return
        try:
            if widget.winfo_toplevel() is not ventana:
                return
            clase = widget.winfo_class()
            if clase in _RUEDA_PROPIA:
                return
            if clase in _RUEDA_SI_DESBORDA and tuple(widget.yview()) != (0.0, 1.0):
                return  # la lista tiene sus propias filas para desplazar
        except tk.TclError:
            return
        canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    canvas.bind("<Configure>", acomodar)
    area.bind("<Configure>", acomodar)
    ventana.bind("<MouseWheel>", rueda, add="+")
    vigilar()
    return canvas, area


class FlowFrame(tk.Frame):
    """Fila de controles que baja a una línea nueva cuando no entra a lo ancho.

    Los controles se crean con este frame como padre y se agregan con add()
    en lugar de pack(). Los marcados right=True quedan alineados a la
    derecha de la última línea (o en una línea propia si no entran)."""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        self._items = []
        self._lineas = []
        self._ancho = None
        self.bind("<Configure>", self._al_cambiar_tamano)

    def add(self, widget, padx=5, pady=4, right=False):
        self._items.append((widget, padx, pady, right))
        self._ancho = None
        self.after_idle(self._acomodar)
        return widget

    def _al_cambiar_tamano(self, event):
        if event.width != self._ancho:
            self._acomodar()

    def _medida(self, item):
        widget, padx, _, _ = item
        izq, der = padx if isinstance(padx, tuple) else (padx, padx)
        return widget.winfo_reqwidth() + izq + der

    def _acomodar(self):
        ancho = self.winfo_width()
        if ancho <= 1:
            # Todavía sin dibujar: se usa el ancho de la ventana.
            ancho = self.winfo_toplevel().winfo_width()
        self._ancho = self.winfo_width()

        lineas, actual, usado = [], [], 0
        for item in [i for i in self._items if not i[3]]:
            medida = self._medida(item)
            if actual and usado + medida > ancho:
                lineas.append(actual)
                actual, usado = [], 0
            actual.append(item)
            usado += medida
        derecha = [i for i in self._items if i[3]]
        medida_derecha = sum(self._medida(i) for i in derecha)
        if derecha and actual and usado + medida_derecha > ancho:
            lineas.append(actual)
            actual = []
        actual.extend(derecha)
        if actual:
            lineas.append(actual)

        for widget, *_ in self._items:
            widget.pack_forget()
        while len(self._lineas) < len(lineas):
            self._lineas.append(tk.Frame(self, bg=self.cget("bg")))
        for linea in self._lineas:
            linea.pack_forget()
        for linea in self._lineas[:len(lineas)]:
            linea.pack(fill="x", side="top")
        for linea, items in zip(self._lineas, lineas):
            for widget, padx, pady, right in items:
                widget.pack(in_=linea, side="right" if right else "left", padx=padx, pady=pady)
                widget.lift(linea)


class ToggleSwitch(tk.Canvas):
    """Interruptor tipo barra (ON/OFF), dibujado sobre Canvas."""
    W, H = 50, 26

    def __init__(self, parent, value=False, command=None, bg="#11141a",
                 color_on="#2ecc71", color_off="#4a5566"):
        super().__init__(parent, width=self.W, height=self.H, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.value = bool(value)
        self.command = command
        self.color_on, self.color_off = color_on, color_off
        self.bind("<Button-1>", lambda _e: self.set(not self.value, notify=True))
        self._draw()

    def _draw(self):
        self.delete("all")
        color = self.color_on if self.value else self.color_off
        r, pad = self.H // 2, 3
        self.create_oval(1, 1, self.H - 1, self.H - 1, fill=color, outline=color)
        self.create_oval(self.W - self.H + 1, 1, self.W - 1, self.H - 1, fill=color, outline=color)
        self.create_rectangle(r, 1, self.W - r, self.H - 1, fill=color, outline=color)
        x0 = self.W - self.H + pad if self.value else pad
        self.create_oval(x0, pad, x0 + self.H - 2 * pad, self.H - pad, fill="#f5f5f5", outline="#d0d0d0")

    def set(self, value, notify=False):
        self.value = bool(value)
        self._draw()
        if notify and self.command:
            self.command(self.value)

    def get(self):
        return self.value
