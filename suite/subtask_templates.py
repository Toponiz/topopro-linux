"""Plantillas V0.9: sólo generan JSON; nunca envían comandos a vMix."""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import uuid
import tkinter as tk
from tkinter import ttk, messagebox
from generator_theme import (ACCENT, BG, BORDER, CARD, MUTED, TEXT,
                             dark_check, dark_entry, dark_option, fit_to_screen, setup_styles)
from topopro_widgets import area_desplazable

# Campos del banner genérico de TopoPro: se usan como punto de partida y para
# traducir las plantillas guardadas antes de que los campos fueran configurables.
HEADLINE_FIELD = 'Headline.Text'
DESCRIPTION_FIELD = 'Description.Text'

# Frases de partida para el segundo campo; el operador las cambia libremente.
DEFAULT_DESCRIPTIONS = ['Estás viendo', 'A continuación', 'Ahora en pantalla', 'No te lo pierdas', 'Sintonizando']

# Qué va en cada campo del título. "song" y "artist" salen de los clips del
# relleno musical ("Artista - Tema", o la carpeta del artista).
TITLE_SOURCES = ('name', 'song', 'artist', 'phrases', 'text', 'none')
MAX_TITLE_FIELDS = 3
# Las plantillas de PELICULA separan programas de clips musicales.
ROLES = ('program', 'music')
_SPACED_DASH = re.compile(r"\s+[-–—]\s+")
_ANY_DASH = re.compile(r"\s*[-–—]\s*")


def _lang():
    try:
        value=json.loads((Path(os.environ.get("PROGRAMDATA",str(Path.home())))/"TopoPro"/"config.json").read_text(encoding="utf-8")).get("language","es")
        return value if value in ("es","en","pt") else "es"
    except Exception:return "es"
LANG=_lang()
def tt(es,en,pt): return {"es":es,"en":en,"pt":pt}[LANG]
def day_name(day):
    days=['Lunes','Martes','Miércoles','Jueves','Viernes','Sábado','Domingo']
    other={'en':['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'],
           'pt':['Segunda-feira','Terça-feira','Quarta-feira','Quinta-feira','Sexta-feira','Sábado','Domingo']}.get(LANG)
    return dict(zip(days,other)).get(day,day) if other else day
def rule_label(name):
    labels={
        'Título de programas':tt('Título de programas','Program titles','Títulos de programas'),
        'Título de vivos':tt('Título de vivos','Live event titles','Títulos de eventos ao vivo'),
        'Título de clips musicales':tt('Título de clips musicales','Music clip titles','Títulos de clipes musicais'),
        'Grabación de vivos':tt('Grabación de vivos','Live event recording','Gravação de eventos ao vivo'),
    }
    return labels.get(name,name)


def default_title_fields():
    return [dict(field=HEADLINE_FIELD, source='name', value=''),
            dict(field=DESCRIPTION_FIELD, source='phrases', value=' | '.join(DEFAULT_DESCRIPTIONS)),
            dict(field='', source='none', value='')]


def default_music_fields():
    return [dict(field=HEADLINE_FIELD, source='song', value=''),
            dict(field=DESCRIPTION_FIELD, source='artist', value=''),
            dict(field='', source='none', value='')]


def default_templates():
    return [
        dict(name='Título de programas', kind='PELICULA', role='program', action='title', enabled=False,
             input='', title_fields=default_title_fields(), overlay=2, delay=10,
             duration=10, first_only=True),
        dict(name='Título de clips musicales', kind='PELICULA', role='music', action='title', enabled=False,
             input='', title_fields=default_music_fields(), overlay=2, delay=5,
             duration=10, first_only=True),
        dict(name='Título de vivos', kind='VIVO', action='title', enabled=False,
             input='', title_fields=default_title_fields(), overlay=3, delay=5,
             duration=15, first_only=False),
        dict(name='Grabación de vivos', kind='VIVO', action='record', enabled=False,
             delay=0, end_margin=2),
    ]


def clean_title_name(name):
    """Nombre del archivo listo para pantalla: sin carpeta ni extensión, sin
    numeración delante, sin marcas de PARTE / CONTINÚA y sin comas, puntos,
    guiones bajos ni otros signos. Sólo el nombre."""
    value = str(name or '').replace('\\', '/').rsplit('/', 1)[-1]
    value = re.sub(r'\.[A-Za-z0-9]{2,5}$', '', value)
    value = re.sub(r'\s*\|\s*\d{2}:\d{2}:\d{2}\s+PARTE\s+\d+\s*$', '', value, flags=re.IGNORECASE)
    value = re.sub(r'\s+PARTE\s+\d+\s*$', '', value, flags=re.IGNORECASE)
    value = re.sub(r'\s*\(CONTIN[UÚ]A\)\s*$', '', value, flags=re.IGNORECASE)
    value = re.sub(r'^\s*\d{1,3}\s*[-._)]\s*', '', value)          # "03 - Nombre"
    value = re.sub(r"[^\w\s'’-]|_", ' ', value)                     # comas, puntos, guiones bajos...
    value = re.sub(r"(?<!\w)[-'’]+|[-'’]+(?!\w)", ' ', value)        # guiones sueltos; quedan los de "Spider-Man"
    return ' '.join(value.split())


def row_role(row):
    """'music' para los clips del relleno musical; 'program' para todo lo demás."""
    return 'music' if (row.get('metadata') or {}).get('content_role') == 'music_clip' else 'program'


def _split_name(stem):
    """("Artista", "Tema") de "Artista - Tema" (con o sin numeración delante); sin guion, ("", nombre)."""
    parts = _SPACED_DASH.split(stem) if _SPACED_DASH.search(stem) else _ANY_DASH.split(stem)
    parts = [part.strip() for part in parts if part.strip()]
    while len(parts) > 2 and parts[0].isdigit():      # "01 - Artista - Tema"
        parts.pop(0)
    if len(parts) >= 2:
        return re.sub(r'^\d+[\s._)]+', '', parts[0]).strip() or parts[0], ' '.join(parts[1:])
    return '', stem


def artist_and_song(row):
    """(artista, tema) de un clip musical. Primero las etiquetas del archivo
    (Artista y Título de sus propiedades); lo que falte, del nombre "Artista - Tema".
    La carpeta no se usa: puede ser un género (Gospel, Rock) con varios artistas.
    Para lo que no es un clip: sin artista, y el tema es el nombre."""
    raw = str(row.get('nombre') or '') or str(row.get('path') or '')
    stem = re.sub(r'\.[A-Za-z0-9]{2,5}$', '', raw.replace('\\', '/').rsplit('/', 1)[-1])
    if row_role(row) != 'music':
        return '', clean_title_name(stem)
    metadata = row.get('metadata') or {}
    artist_tag = ' '.join(str(metadata.get('artist_tag') or '').split())
    title_tag = ' '.join(str(metadata.get('title_tag') or '').split())
    # Un título de etiqueta tipo "Artista - Tema (Video oficial)" sin artista aparte se parte igual que el nombre.
    name_artist, name_song = _split_name(title_tag if title_tag and not artist_tag and _SPACED_DASH.search(title_tag) else stem)
    artist = artist_tag or name_artist
    song = title_tag if title_tag and (artist_tag or not _SPACED_DASH.search(title_tag)) else name_song
    # Las etiquetas se muestran tal cual (sólo espacios de más); lo que sale del nombre del archivo se limpia.
    return (artist if artist_tag else clean_title_name(artist)), (song if song == title_tag else clean_title_name(song))


def split_phrases(value):
    return [part.strip() for part in str(value or '').split('|') if part.strip()]


def title_fields(rule):
    """Campos que llena el título. Una plantilla guardada antes (Headline y
    Description fijos) se traduce sola: no hay que volver a configurarla."""
    saved = rule.get('title_fields')
    if isinstance(saved, list):
        fields = []
        for item in saved[:MAX_TITLE_FIELDS]:
            if isinstance(item, dict):
                source = item.get('source') if item.get('source') in TITLE_SOURCES else 'none'
                fields.append(dict(field=str(item.get('field') or '').strip(), source=source, value=str(item.get('value') or '')))
        return fields
    text = str(rule.get('text') or '')
    description = str(rule.get('description_text') or '')
    defaults = [str(d).strip() for d in (rule.get('description_defaults') or []) if str(d).strip()] or ['Estás viendo']
    return [
        dict(field=str(rule.get('field', HEADLINE_FIELD) or '').strip(), source='text' if text.strip() else 'name', value=text),
        dict(field=str(rule.get('description_field', DESCRIPTION_FIELD) or '').strip(),
             source='text' if description.strip() else 'phrases',
             value=description if description.strip() else ' | '.join(defaults)),
    ]


def validate_templates(rules):
    for rule in rules:
        if not rule.get('enabled'):
            continue
        if rule.get('kind') not in {'PELICULA', 'VIVO'}:
            raise ValueError(tt('Tipo de plantilla inválido.', 'Invalid template type.', 'Tipo de modelo inválido.'))
        if rule.get('action') not in {'title', 'record'}:
            raise ValueError(tt('Acción de plantilla inválida.', 'Invalid template action.', 'Ação de modelo inválida.'))
        if type(rule.get('delay')) is not int or rule['delay'] < 0:
            raise ValueError(tt('El inicio debe ser un número entero de segundos, mayor o igual a cero.', 'The start must be a whole number of seconds, zero or more.', 'O início deve ser um número inteiro de segundos, maior ou igual a zero.'))
        if rule['action'] == 'title':
            used = [f for f in title_fields(rule) if f['source'] != 'none']
            if not str(rule.get('input', '')).strip() or not used or any(not f['field'] for f in used):
                raise ValueError(tt('Configurá el input de título y al menos un campo de texto.', 'Set the title input and at least one text field.', 'Configure a entrada do título e pelo menos um campo de texto.'))
            names = [f['field'].lower() for f in used]
            if len(set(names)) != len(names):
                raise ValueError(tt('Cada campo del título se puede usar una sola vez.', 'Each title field can only be used once.', 'Cada campo do título só pode ser usado uma vez.'))
            if any(f['source'] == 'phrases' and not split_phrases(f['value']) for f in used):
                raise ValueError(tt('Escribí al menos una frase (separadas por |) en los campos con frases.', 'Write at least one phrase (separated by |) in the phrase fields.', 'Escreva pelo menos uma frase (separadas por |) nos campos com frases.'))
            if type(rule.get('overlay')) is not int or not 1 <= rule['overlay'] <= 8:
                raise ValueError(tt('Overlay inválido: usá 1 a 8, según tu edición de vMix.', 'Invalid overlay: use 1 to 8, depending on your vMix edition.', 'Overlay inválido: use 1 a 8, conforme sua edição do vMix.'))
            if type(rule.get('duration')) is not int or rule['duration'] <= 0:
                raise ValueError(tt('La duración del título debe ser positiva.', 'The title duration must be positive.', 'A duração do título deve ser positiva.'))
        else:
            if rule['kind'] != 'VIVO':
                raise ValueError(tt('La grabación automática se aplica sólo a vivos.', 'Automatic recording only applies to live events.', 'A gravação automática só se aplica a eventos ao vivo.'))
            if type(rule.get('end_margin')) is not int or rule['end_margin'] < 2:
                raise ValueError(tt('Reservá al menos 2 segundos para detener la grabación antes del cambio de evento.', 'Leave at least 2 seconds to stop recording before the event changes.', 'Reserve pelo menos 2 segundos para parar a gravação antes da troca de evento.'))


def title_values(rule, row, day, rotation_state):
    """[[campo, texto], ...] para un elemento. Las frases rotan en orden, por
    campo, a lo largo de toda la programación."""
    name = clean_title_name(row.get('nombre') or row.get('path'))
    artist, song = artist_and_song(row)
    values = []
    for field in title_fields(rule):
        if field['source'] == 'none':
            continue
        if field['source'] == 'name':
            value = name
        elif field['source'] == 'song':
            value = song
        elif field['source'] == 'artist':
            value = artist
        elif field['source'] == 'phrases':
            options = split_phrases(field['value'])
            key = (rule.get('name'), field['field'].lower())
            index = rotation_state.get(key, 0) % len(options)
            rotation_state[key] = index + 1
            value = options[index]
        else:
            value = (field['value'].replace('{nombre}', name).replace('{dia}', day)
                     .replace('{artista}', artist).replace('{tema}', song))
        values.append([field['field'], value])
    return values


def apply_templates(payload, rules):
    """Copia independiente, regenerable sin duplicar nuestras subtareas."""
    validate_templates(rules)
    result = deepcopy(payload)
    warnings = []
    rotation_state = {}
    for day, rows in result['days'].items():
        for row in rows:
            row['subtasks'] = [s for s in row.get('subtasks', []) if s.get('generated_by') != 'agent_templates_v09']
            if row.get('metadata', {}).get('content_role') == 'filler':
                continue
            occupied = []
            recording = False
            for rule in rules:
                if not rule.get('enabled') or rule['kind'] != row['tipo']:
                    continue
                # Programas y clips musicales llevan títulos distintos (sin "role": programas).
                if rule['kind'] == 'PELICULA' and rule.get('role', 'program') != row_role(row):
                    continue
                if rule.get('first_only') and row.get('seek', 0) > 0:
                    continue
                delay, length = rule['delay'], int(row['duracion'])
                # Fin anterior al cambio de evento: Playout cancela timers al cambiar.
                available = length - delay - (rule.get('end_margin', 2) if rule['action'] == 'record' else 1)
                if available <= 0:
                    warnings.append(f"{day_name(day)} {row['hora_inicio']} {row['nombre']}: " + tt('subtarea omitida, bloque demasiado corto.',
                                     'subtask skipped, block too short.', 'subtarefa omitida, bloco curto demais.'))
                    continue
                duration = available if rule['action'] == 'record' else min(rule['duration'], available)
                if rule['action'] == 'record':
                    if recording:
                        raise ValueError(tt('Hay dos plantillas de grabación para el mismo vivo.', 'There are two recording templates for the same live event.', 'Há dois modelos de gravação para o mesmo evento ao vivo.'))
                    recording = True
                else:
                    for overlay, start, end in occupied:
                        if overlay == rule['overlay'] and delay < end and delay + duration > start:
                            raise ValueError(tt('Hay títulos superpuestos en el mismo overlay.', 'Titles overlap on the same overlay.', 'Há títulos sobrepostos no mesmo overlay.'))
                    occupied.append((rule['overlay'], delay, delay + duration))
                sub = dict(id=str(uuid.uuid4()), accion='GRABAR' if rule['action'] == 'record' else 'MOSTRAR_EN_OVERLAY',
                           seek=delay, duracion=duration, overlay=0, input='', funcion='', selected_name='', value='',
                           parametros={}, parametros_texto='', comportamiento='solo', persistente=False,
                           repetir_en_cada_bloque=False, selected_name_2='', value_2='', generated_by='agent_templates_v09')
                if rule['action'] == 'title':
                    values = title_values(rule, row, day, rotation_state)
                    sub.update(overlay=rule['overlay'], input=rule['input'].strip(), selected_name=values[0][0], value=values[0][1])
                    if len(values) > 1:
                        sub.update(selected_name_2=values[1][0], value_2=values[1][1])
                    if len(values) > 2:
                        sub['campos_extra'] = values[2:]   # Playout los carga junto con los dos primeros
                row['subtasks'].append(sub)
            row['subtasks'].sort(key=lambda s: int(s.get('seek', 0)))
    return result, warnings


def input_choices(inputs):
    """Display names without sending UI labels as vMix identifiers."""
    return {
        f"{item['number']} - {item['title']} [{item.get('type') or 'Input'}]":
            str(item.get('key') or item['number'])
        for item in inputs
    }


def input_display(value, inputs, choices):
    value = str(value)
    matches = [item for item in inputs if value and value in
               {str(item.get('key', '')), str(item['number']), str(item['title'])}]
    if len(matches) == 1:
        target = str(matches[0].get('key') or matches[0]['number'])
        return next(label for label, identifier in choices.items() if identifier == target)
    return value


def input_fields(inputs):
    """Campos de texto editables de cada input, por su identificador."""
    fields = {}
    for item in inputs:
        names = list(item.get('fields') or [])
        for identifier in (item.get('key'), item.get('number'), item.get('title')):
            if identifier:
                fields[str(identifier)] = names
    return fields


class TemplatesDialog(tk.Toplevel):
    def __init__(self, parent, rules, on_save, inputs=()):
        super().__init__(parent)
        self.title(tt('TopoPro · Plantillas de subtareas','TopoPro · Subtask templates','TopoPro · Modelos de subtarefas'))
        fit_to_screen(self, 1020, 760, 900, 560)
        self.configure(bg=BG)
        self.transient(parent)
        setup_styles(self)
        self.rules = deepcopy(rules)
        # Plantillas guardadas antes de que existiera alguna de las de fábrica (por
        # ejemplo la de clips musicales): se suman, en su lugar y desactivadas.
        saved = {rule.get('name'): rule for rule in self.rules}
        defaults = default_templates()
        self.rules = ([saved.get(rule['name'], rule) for rule in defaults]
                      + [rule for rule in self.rules if rule.get('name') not in {d['name'] for d in defaults}])
        for rule in self.rules:
            if rule.get('action') == 'title':
                fields = title_fields(rule)
                fields += [dict(field='', source='none', value='')] * (MAX_TITLE_FIELDS - len(fields))
                rule['title_fields'] = fields
        self.on_save = on_save
        self.controls = []
        self.input_map = input_choices(inputs)
        self.input_fields = input_fields(inputs)
        self.source_labels = {
            'name': tt('Nombre del archivo', 'File name', 'Nome do arquivo'),
            'song': tt('Tema (clip musical)', 'Song (music clip)', 'Música (clipe musical)'),
            'artist': tt('Artista (clip musical)', 'Artist (music clip)', 'Artista (clipe musical)'),
            'phrases': tt('Frases (rotan)', 'Phrases (rotate)', 'Frases (rodízio)'),
            'text': tt('Texto fijo', 'Fixed text', 'Texto fixo'),
            'none': tt('No usar', 'Not used', 'Não usar'),
        }
        # Todo menos los botones de abajo vive en un área desplazable: en
        # pantallas chicas aparece la barra y los botones siguen a la vista.
        canvas, body = area_desplazable(self, BG)
        footer = tk.Frame(self, bg=BG, padx=26); footer.pack(side='bottom', fill='x', pady=(0, 20), before=canvas)
        head = tk.Frame(body, bg=BG, padx=26, pady=20)
        head.pack(fill='x')
        tk.Label(head, text='TOPOPRO / SCHEDULE', bg=BG, fg=ACCENT,
                 font=('Segoe UI', 9, 'bold')).pack(anchor='w')
        tk.Label(head, text=tt('Plantillas de títulos y subtareas','Title and subtask templates','Modelos de títulos e subtarefas'), bg=BG, fg=TEXT,
                 font=('Segoe UI Semibold', 22)).pack(anchor='w', pady=(4, 2))
        tk.Label(head, text=tt('Automatizá títulos, descripciones y grabaciones sin perder el control.','Automate titles, descriptions and recordings while keeping control.','Automatize títulos, descrições e gravações mantendo o controle.'),
                 bg=BG, fg=MUTED, font=('Segoe UI', 10)).pack(anchor='w')
        notebook = ttk.Notebook(body, style='TP.TNotebook')
        notebook.pack(fill='both', expand=True, padx=26, pady=(0, 14))
        for rule in self.rules:
            frame = tk.Frame(notebook, bg=CARD, padx=22, pady=20)
            notebook.add(frame, text=rule_label(rule['name']))
            frame.columnconfigure(1, weight=1)
            controls = {}
            enabled = tk.BooleanVar(value=rule.get('enabled', False))
            controls['enabled'] = enabled
            dark_check(frame, tt('Activar esta plantilla','Enable this template','Ativar este modelo'), enabled).grid(
                row=0, columnspan=2, sticky='w', pady=(0, 15))
            fields = [('delay', tt('Inicio: segundos desde que empieza el elemento','Start: seconds after the item begins','Início: segundos após o início do item'))]
            if rule['action'] == 'title':
                fields += [('input', tt('Input del título en vMix (número o nombre exacto)','Title input in vMix (exact number or name)','Entrada do título no vMix (número ou nome exato)')),
                           ('overlay', tt('Canal overlay','Overlay channel','Canal de overlay')), ('duration', tt('Duración en segundos','Duration in seconds','Duração em segundos'))]
            else:
                fields += [('end_margin', tt('Detener segundos antes del final (mínimo 2)','Stop seconds before the end (minimum 2)','Parar segundos antes do final (mínimo 2)'))]
            for index, (key, label) in enumerate(fields, 1):
                tk.Label(frame, text=label, bg=CARD, fg=MUTED, font=('Segoe UI', 9, 'bold')).grid(
                    row=index, column=0, sticky='w', pady=7, padx=(0, 16))
                var = tk.StringVar(value=str(rule.get(key, '')))
                controls[key] = var
                if key == 'input':
                    var.set(input_display(var.get(), inputs, self.input_map))
                    widget = dark_option(frame, var, list(self.input_map), width=48)
                else:
                    widget = dark_entry(frame, var)
                widget.grid(row=index, column=1, sticky='ew', padx=10, ipady=7)
            next_row = len(fields) + 1
            if rule['action'] == 'title':
                next_row = self._build_title_fields(frame, rule, controls, next_row)
            if rule['kind'] == 'PELICULA':
                var = tk.BooleanVar(value=rule.get('first_only', True))
                controls['first_only'] = var
                dark_check(frame, tt('Sólo al comienzo del archivo (no al volver de tanda)','Only at the start of the file (not after a break)','Somente no início do arquivo (não após o intervalo)'), var).grid(
                    row=next_row, columnspan=2, sticky='w', pady=(10, 0))
            if rule['action'] == 'record':
                tk.Label(frame, text=tt('Controla la grabación global de vMix. No combinar con grabación manual.\nEl margen evita programar StopRecording justo en el cambio de evento.\nProbar fuera del aire: no garantiza el cierre ante fallas o saltos manuales.',
                                        "Controls vMix's global recording. Do not combine with manual recording.\nThe margin avoids scheduling StopRecording right at the event change.\nTest off air: it does not guarantee stopping after failures or manual skips.",
                                        'Controla a gravação global do vMix. Não combinar com gravação manual.\nA margem evita programar StopRecording bem na troca de evento.\nTeste fora do ar: não garante o encerramento diante de falhas ou saltos manuais.'),
                         wraplength=650, justify='left', bg=CARD, fg=MUTED,
                         font=('Segoe UI', 10)).grid(row=4, columnspan=2, sticky='w', pady=25)
            self.controls.append(controls)
        notes = tk.Frame(body, bg=BG, padx=26); notes.pack(fill='x')
        tk.Label(notes, text=tt('Elegí la entrada por número, nombre y tipo de vMix. Nunca se selecciona un título al azar.',
                                'Choose the input by vMix number, name and type. A title is never picked at random.',
                                'Escolha a entrada pelo número, nome e tipo do vMix. Nunca se escolhe um título ao acaso.'),
                 bg=BG, fg=MUTED, font=('Segoe UI', 9)).pack(anchor='w')
        if not inputs:
            tk.Label(notes, text=tt('Sin entradas disponibles: conectá vMix y volvé a abrir el generador.',
                                    'No inputs available: connect vMix and open the generator again.',
                                    'Sem entradas disponíveis: conecte o vMix e abra o gerador de novo.'),
                     bg=BG, fg='#f0a63a', font=('Segoe UI', 9, 'bold')).pack(anchor='w', pady=3)
        tk.Label(notes, text=tt('Al guardar, volvé a generar y revisar la propuesta antes de publicarla.',
                                'After saving, generate and review the proposal again before publishing it.',
                                'Ao salvar, gere e revise a proposta novamente antes de publicá-la.'),
                 bg=BG, fg=MUTED, font=('Segoe UI', 9)).pack(anchor='w', pady=(3, 10))
        ttk.Button(footer, text=tt('Cancelar','Cancel','Cancelar'), command=self.destroy, style='Quiet.TP.TButton').pack(side='right')
        ttk.Button(footer, text=tt('Guardar plantillas','Save templates','Salvar modelos'), command=self.save,
                   style='Primary.TP.TButton').pack(side='right', padx=8)

    def source_key(self, label):
        return next((key for key, text in self.source_labels.items() if text == label), 'none')

    def _build_title_fields(self, frame, rule, controls, row):
        """Hasta 3 campos del input elegido. Para cada uno: el nombre del archivo,
        frases que rotan (escritas libremente, separadas por |) o un texto fijo."""
        tk.Label(frame, text=tt('CAMPOS DEL TÍTULO', 'TITLE FIELDS', 'CAMPOS DO TÍTULO'), bg=CARD, fg=ACCENT,
                 font=('Segoe UI', 9, 'bold')).grid(row=row, column=0, columnspan=2, sticky='w', pady=(16, 2))
        tk.Label(frame, text=tt('Al elegir el input de arriba se listan sus campos de texto editables. En cada uno: el nombre del archivo (sin extensión ni signos), '
                                'frases que rotan en orden (escribilas separadas por |, por ejemplo: Estás viendo | A continuación) o un texto fijo ({nombre} = nombre del archivo; en clips musicales también {artista} y {tema}).',
                                'Choosing the input above lists its editable text fields. For each one: the file name (no extension or punctuation), '
                                'phrases that rotate in order (write them separated by |, e.g. Now playing | Coming up) or a fixed text ({nombre} = file name; in music clips also {artista} and {tema}).',
                                'Ao escolher a entrada acima, seus campos de texto editáveis são listados. Em cada um: o nome do arquivo (sem extensão nem sinais), '
                                'frases que rodam em ordem (separadas por |, por exemplo: Você está vendo | A seguir) ou um texto fixo ({nombre} = nome do arquivo; nos clipes musicais também {artista} e {tema}).'),
                 bg=CARD, fg=MUTED, font=('Segoe UI', 9), wraplength=860, justify='left').grid(row=row + 1, column=0, columnspan=2, sticky='w', pady=(0, 6))
        grid = tk.Frame(frame, bg=CARD)
        grid.grid(row=row + 2, column=0, columnspan=2, sticky='ew')
        grid.columnconfigure(2, weight=1)
        for column, text in enumerate((tt('Campo de vMix', 'vMix field', 'Campo do vMix'), tt('Qué va', 'Content', 'Conteúdo'),
                                       tt('Frases ( | ) o texto fijo', 'Phrases ( | ) or fixed text', 'Frases ( | ) ou texto fixo'))):
            tk.Label(grid, text=text, bg=CARD, fg=MUTED, font=('Segoe UI', 8, 'bold')).grid(row=0, column=column, sticky='w', pady=(0, 2))
        rows = []
        for index, field in enumerate(rule['title_fields'], 1):
            field_var = tk.StringVar(value=field['field'])
            source_var = tk.StringVar(value=self.source_labels[field['source']])
            value_var = tk.StringVar(value=field['value'])
            combo = ttk.Combobox(grid, textvariable=field_var, style='TP.TCombobox', width=24)
            combo.grid(row=index, column=0, sticky='ew', padx=(0, 8), pady=4, ipady=4)
            option = dark_option(grid, source_var, list(self.source_labels.values()), width=18)
            option.grid(row=index, column=1, sticky='ew', padx=(0, 8), pady=4)
            entry = dark_entry(grid, value_var)
            entry.grid(row=index, column=2, sticky='ew', pady=4, ipady=6)

            def sync(*_args, widget=entry, source=source_var):
                widget.configure(state='normal' if self.source_key(source.get()) in ('phrases', 'text') else 'disabled')
            source_var.trace_add('write', sync)
            sync()
            rows.append((field_var, source_var, value_var, combo))
        controls['title_fields'] = rows
        input_var = controls['input']
        # Qué se propone en cada campo al elegir un input: en los clips, tema y artista.
        suggested = ('song', 'artist', 'phrases') if rule.get('role') == 'music' else ('name', 'phrases', 'phrases')

        def refresh(*_args, fill=True):
            available = self.input_fields.get(self.input_map.get(input_var.get(), input_var.get()), [])
            for index, (field_var, source_var, value_var, combo) in enumerate(rows):
                combo['values'] = available
                # Input nuevo: los campos vacíos se completan en el orden en que los tiene el título:
                # el primero con el nombre del archivo y los demás con frases de ejemplo para editar.
                if fill and available and index < len(available) and not field_var.get().strip():
                    field_var.set(available[index])
                    if self.source_key(source_var.get()) == 'none':
                        source_var.set(self.source_labels[suggested[index]])
                    if self.source_key(source_var.get()) == 'phrases' and not value_var.get().strip():
                        value_var.set(' | '.join(DEFAULT_DESCRIPTIONS))
        input_var.trace_add('write', refresh)
        refresh(fill=False)
        return row + 3

    def save(self):
        try:
            updated = deepcopy(self.rules)
            for rule, controls in zip(updated, self.controls):
                for key, variable in controls.items():
                    if key == 'title_fields':
                        rule[key] = [dict(field=field.get().strip(), source=self.source_key(source.get()), value=value.get().strip())
                                     for field, source, value, _combo in variable]
                        continue
                    value = variable.get()
                    if key == 'input':
                        value = self.input_map.get(value, value)
                    rule[key] = int(value) if key in {'delay', 'duration', 'overlay', 'end_margin'} else value
                if rule.get('action') == 'title':
                    # Lo de antes queda reemplazado por los campos.
                    for legacy in ('field', 'text', 'description_field', 'description_text', 'description_defaults', 'description_default'):
                        rule.pop(legacy, None)
            validate_templates(updated)
            self.on_save(updated)
            self.destroy()
        except Exception as exc:
            messagebox.showerror(tt('Plantillas', 'Templates', 'Modelos'), str(exc), parent=self)
