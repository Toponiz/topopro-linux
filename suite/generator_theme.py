"""Controles oscuros consistentes en Windows, sin artefactos del tema ttk."""
import tkinter as tk
from tkinter import ttk

# Paleta "glass" (la misma de los programas Qt de la suite). Tkinter no tiene
# transparencias ni esquinas redondeadas: se usan los colores que tendría el
# vidrio sobre el fondo violeta-noche.
BG = '#110d26'          # fondo violeta-noche
CARD = '#1e1a3c'        # panel de vidrio
FIELD = '#0d0a1f'       # campo (vidrio oscuro)
BORDER = '#3a3468'      # borde claro del vidrio
TEXT = '#f2f0ff'
MUTED = '#a9a3cf'
ACCENT = '#f3b400'
DANGER = '#ff5c74'
WARNING = '#ffa94d'
BUTTON = '#2a2552'      # botón de vidrio
BUTTON_ACTIVE = '#3d3675'
TAB = '#1e1a3c'
HEAD = '#262150'        # encabezados de tablas
DISABLED = '#1a1733'
DISABLED_TEXT = '#6c6796'
SELECT = '#4a3f9a'      # fila / opción elegida


def fit_to_screen(window, width, height, min_width, min_height):
    """Tamaño inicial que nunca supera la pantalla (deja lugar para la barra
    de tareas y la barra de título) y centra la ventana. En pantallas chicas
    también baja el mínimo, para que los botones de abajo queden a la vista."""
    screen_w, screen_h = window.winfo_screenwidth(), window.winfo_screenheight()
    width, height = min(width, screen_w - 40), min(height, screen_h - 110)
    x, y = max(0, (screen_w - width) // 2), max(0, (screen_h - 110 - height) // 2)
    window.geometry(f'{width}x{height}+{x}+{y}')
    window.minsize(min(min_width, width), min(min_height, height))


def dark_entry(parent, variable, **kwargs):
    """Entry nativo plano: evita los píxeles blancos de ttk/clam en Windows."""
    return tk.Entry(parent, textvariable=variable, bg=FIELD, fg=TEXT,
                    insertbackground=TEXT, disabledbackground=DISABLED,
                    disabledforeground=DISABLED_TEXT, relief='flat', bd=0,
                    highlightthickness=0, font=('Segoe UI', 10), **kwargs)


def dark_spinbox(parent, variable, from_, to, **kwargs):
    return tk.Spinbox(parent, textvariable=variable, from_=from_, to=to,
                      bg=FIELD, fg=TEXT, insertbackground=TEXT,
                      buttonbackground=BUTTON, relief='flat', bd=0,
                      highlightthickness=0, font=('Segoe UI', 11), **kwargs)


def dark_option(parent, variable, values, **kwargs):
    values = list(values)
    if not variable.get() and values:
        variable.set(values[0])
    widget = tk.OptionMenu(parent, variable, *(values or ['']))
    widget.configure(bg=FIELD, fg=TEXT, activebackground=BUTTON, activeforeground=TEXT,
                     disabledforeground=DISABLED_TEXT, relief='flat', bd=0,
                     highlightthickness=0, indicatoron=True, font=('Segoe UI', 10), **kwargs)
    widget['menu'].configure(bg=FIELD, fg=TEXT, activebackground=SELECT,
                             activeforeground='#ffffff', relief='flat', bd=0,
                             font=('Segoe UI', 10))
    return widget


def dark_check(parent, text, variable):
    return tk.Checkbutton(parent, text=text, variable=variable, bg=CARD, fg=TEXT,
                          activebackground=CARD, activeforeground=TEXT, selectcolor=FIELD,
                          relief='flat', bd=0, highlightthickness=0,
                          font=('Segoe UI', 10), anchor='w')


def setup_styles(parent):
    style = ttk.Style(parent)
    # Native Windows elements ignore dark fills. Clone portable elements under
    # private names so existing Schedule controls keep their original styles.
    elements = {
        'TP.border': 'border', 'TP.field': 'Entry.field',
        'TP.spinfield': 'Spinbox.field', 'TP.uparrow': 'Spinbox.uparrow',
        'TP.downarrow': 'Spinbox.downarrow', 'TP.treearea': 'Treeview.field',
        'TP.headingborder': 'Treeheading.border',
        'TP.combo': 'Combobox.field', 'TP.downarrow.combo': 'Combobox.downarrow',
        'TP.check': 'Checkbutton.indicator', 'TP.tab': 'Notebook.tab',
        'TP.client': 'Notebook.client',
        'TP.trough': 'Horizontal.Progressbar.trough',
        'TP.pbar': 'Horizontal.Progressbar.pbar',
    }
    for target, source in elements.items():
        if target not in style.element_names():
            style.element_create(target, 'from', 'clam', source)
    style.layout('TP.TButton', [('TP.border', {'sticky':'nswe','children':[
        ('Button.padding', {'sticky':'nswe','children':[('Button.label',{'sticky':'nswe'})]})]})])
    style.configure('TP.TButton', font=('Segoe UI',10), background=BUTTON, foreground=TEXT,
                    bordercolor=BUTTON, lightcolor=BUTTON, darkcolor=BUTTON,
                    focuscolor=BUTTON, focusthickness=0, relief='flat', padding=(14,9), borderwidth=0)
    style.map('TP.TButton', background=[('disabled',DISABLED),('active',BUTTON_ACTIVE)],
              foreground=[('disabled',DISABLED_TEXT)])
    for name, color, foreground in [('Primary',ACCENT,'#08221f'),('Next','#5b8cff','#ffffff'),('Quiet',CARD,MUTED)]:
        style.configure(f'{name}.TP.TButton', background=color, foreground=foreground, font=('Segoe UI',10,'bold'))
        style.map(f'{name}.TP.TButton', background=[('disabled',DISABLED),('active','#ffcf40' if name=='Primary' else BUTTON_ACTIVE)],
                  foreground=[('disabled',DISABLED_TEXT)])
    for name, color in [('Danger', DANGER), ('Warning', WARNING), ('Blue', '#3d8bff'), ('Purple', '#8b7bff')]:
        style.configure(f'{name}.TP.TButton', background=color, foreground='#ffffff', font=('Segoe UI',10,'bold'))
        style.map(f'{name}.TP.TButton', background=[('disabled',DISABLED),('active',BUTTON_ACTIVE)],
                  foreground=[('disabled',DISABLED_TEXT)])
    style.layout('TP.TEntry',[('TP.field',{'sticky':'nswe','children':[
        ('Entry.padding',{'sticky':'nswe','children':[('Entry.textarea',{'sticky':'nswe'})]})]})])
    style.configure('TP.TEntry', fieldbackground=FIELD, foreground=TEXT, insertcolor=TEXT,
                    bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD, focuscolor=FIELD,
                    focusthickness=0, relief='flat', borderwidth=0, padding=9)
    style.map('TP.TEntry', foreground=[('disabled',DISABLED_TEXT)])
    style.layout('TP.TCombobox', [('TP.combo', {'sticky':'nswe','children':[
        ('Combobox.padding', {'sticky':'nswe','children':[
            ('Combobox.textarea', {'sticky':'nswe'})]}),
        ('TP.downarrow.combo', {'side':'right','sticky':'ns'})]})])
    style.configure('TP.TCombobox', fieldbackground=FIELD, background=BUTTON, foreground=TEXT,
                    arrowcolor=TEXT, bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD,
                    focuscolor=FIELD, focusthickness=0, relief='flat', borderwidth=0, padding=8)
    style.map('TP.TCombobox', fieldbackground=[('readonly',FIELD)], foreground=[('readonly',TEXT)],
              bordercolor=[('focus',FIELD)])
    style.layout('TP.TSpinbox',[('TP.spinfield',{'sticky':'nswe','children':[
        ('null',{'side':'right','sticky':'ns','children':[
            ('TP.uparrow',{'side':'top','sticky':'e'}),('TP.downarrow',{'side':'bottom','sticky':'e'})]}),
        ('Spinbox.padding',{'sticky':'nswe','children':[('Spinbox.textarea',{'sticky':'nswe'})]})]})])
    style.configure('TP.TSpinbox', fieldbackground=FIELD, foreground=TEXT, insertcolor=TEXT,
        background=BUTTON, arrowcolor=TEXT, bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD,
        focuscolor=FIELD, focusthickness=0, relief='flat', borderwidth=0, padding=8)
    style.layout('TP.TRadiobutton',style.layout('TP.TButton'))
    style.configure('TP.TRadiobutton', background=FIELD, foreground=MUTED, bordercolor=BORDER,
        lightcolor=FIELD, darkcolor=FIELD, focuscolor=FIELD, focusthickness=0,
        relief='flat', borderwidth=0, padding=(12,9),font=('Segoe UI',10))
    style.map('TP.TRadiobutton',background=[('selected',SELECT),('active',BUTTON)],
              foreground=[('disabled',DISABLED_TEXT),('selected',ACCENT)])
    style.layout('TP.TCheckbutton', [('Checkbutton.padding', {'sticky':'nswe','children':[
        ('TP.check', {'side':'left','sticky':''}), ('Checkbutton.label', {'side':'left','sticky':'w'})]})])
    style.configure('TP.TCheckbutton', background=CARD, foreground=TEXT, indicatorcolor=FIELD,
                    focuscolor=CARD, focusthickness=0, padding=(5,7), font=('Segoe UI',10))
    style.map('TP.TCheckbutton', background=[('active',CARD)], foreground=[('disabled',DISABLED_TEXT)],
              indicatorcolor=[('selected',ACCENT),('active',SELECT)])
    style.layout('TP.TNotebook', [('TP.client', {'sticky':'nswe'})])
    style.configure('TP.TNotebook', background=BG, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                    focuscolor=BG, focusthickness=0, tabmargins=(0,0,0,0))
    style.layout('TP.TNotebook.Tab', [('TP.tab', {'sticky':'nswe','children':[
        ('Notebook.padding', {'side':'top','sticky':'nswe','children':[
            ('Notebook.label', {'side':'top','sticky':''})]})]})])
    style.configure('TP.TNotebook.Tab', background=TAB, foreground=MUTED,
                    padding=(18,11), font=('Segoe UI',10,'bold'), bordercolor=BORDER,
                    focuscolor=TAB, focusthickness=0)
    style.map('TP.TNotebook.Tab', background=[('selected',ACCENT),('active',BUTTON)],
              foreground=[('selected','#08221f'),('active',TEXT)])
    style.layout('TP.Treeview',[('TP.treearea',{'sticky':'nswe','children':[
        ('Treeview.padding',{'sticky':'nswe','children':[('Treeview.treearea',{'sticky':'nswe'})]})]})])
    style.configure('TP.Treeview', background=CARD,fieldbackground=CARD,foreground=TEXT,
        rowheight=34,font=('Segoe UI',10),borderwidth=0,relief='flat',
        bordercolor=CARD,lightcolor=CARD,darkcolor=CARD,focuscolor=CARD,focusthickness=0)
    style.map('TP.Treeview',background=[('selected',SELECT)],foreground=[('selected','#ffffff')])
    style.layout('TP.Treeview.Heading',[('TP.headingborder',{'sticky':'nswe','children':[
        ('Treeheading.padding',{'sticky':'nswe','children':[('Treeheading.text',{'sticky':'we'})]})]})])
    style.configure('TP.Treeview.Heading',background=HEAD,foreground=MUTED,
        font=('Segoe UI',9,'bold'),padding=(10,10),bordercolor=HEAD,lightcolor=HEAD,darkcolor=HEAD)
    style.layout('TP.Horizontal.TProgressbar',[('TP.trough',{'sticky':'nswe','children':[
        ('TP.pbar',{'side':'left','sticky':'ns'})]})])
    style.configure('TP.Horizontal.TProgressbar',background=ACCENT,troughcolor=HEAD,
        bordercolor=HEAD,lightcolor=ACCENT,darkcolor=ACCENT,thickness=3)
