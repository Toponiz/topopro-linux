"""Fuentes de datos (los "Data Sources" de vMix, con código propio): una planilla CSV o Excel que
alimenta los títulos fila por fila.

Cada fuente es una tabla (un CSV, o una hoja de un Excel) con los nombres de las columnas en la
primera fila. Sus vínculos dicen qué columna va a qué campo de qué título. Al cambiar de fila se
escriben los campos con las mismas funciones de la API (SetText, o SetImage si la celda es una
imagen), así que valen las mismas reglas. Si el archivo cambia en el disco se vuelve a leer y la
fila actual se escribe de nuevo: sirve para resultados o datos que alguien actualiza en vivo.
Con "avance automático" pasa a la fila siguiente cada N segundos (vuelve a la primera al final).
"""
from __future__ import annotations

import csv
import logging
import threading
import time
from pathlib import Path

log = logging.getLogger("engine.data")

TABLE_EXTENSIONS = {".csv", ".tsv", ".txt"}
EXCEL_EXTENSIONS = {".xlsx", ".xlsm"}
DATA_FILTER_EXTENSIONS = sorted(TABLE_EXTENSIONS | EXCEL_EXTENSIONS)
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".svg", ".tga", ".tif", ".tiff"}
CHECK_SECONDS = 1.0         # cada cuánto se mira si el archivo cambió
MIN_INTERVAL = 1.0          # avance automático más rápido


class DataError(Exception):
    pass


def excel_tables(path):
    """Hojas de un Excel (las tablas que ofrece)."""
    from openpyxl import load_workbook
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        return list(book.sheetnames)
    finally:
        book.close()


def delimiter_of(text):
    """Separador de un CSV: el que más aparece en la fila de títulos (el Excel en castellano guarda
    con ';'). csv.Sniffer se equivoca cuando alguna fila tiene una celda de más."""
    header = next((line for line in text.splitlines() if line.strip()), "")
    counts = {sep: header.count(sep) for sep in (";", ",", "\t", "|")}
    best = max(counts, key=counts.get)
    return best if counts[best] else ","


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))          # 3.0 en Excel se ve 3
    return str(value)


def read_table(path, table=""):
    """(columnas, filas) de un CSV/TSV o de la hoja `table` de un Excel (la primera si no se dice).
    La primera fila son los nombres de las columnas; las filas vacías se saltean."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in EXCEL_EXTENSIONS:
        from openpyxl import load_workbook
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            if table and table not in book.sheetnames:
                raise DataError(f"el Excel no tiene la hoja {table}")
            sheet = book[table] if table else book.worksheets[0]
            lines = [[_cell(v) for v in row] for row in sheet.iter_rows(values_only=True)]
        finally:
            book.close()
    elif suffix in TABLE_EXTENSIONS:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        lines = list(csv.reader(text.splitlines(), delimiter="\t" if suffix == ".tsv" else delimiter_of(text)))
    else:
        raise DataError(f"formato no soportado: {path.suffix} (CSV, TSV o Excel)")
    lines = [line for line in lines if any(str(v).strip() for v in line)]
    if not lines:
        return [], []
    columns = [str(name).strip() or f"Columna {i + 1}" for i, name in enumerate(lines[0])]
    rows = [[(line[i] if i < len(line) else "").strip() for i in range(len(columns))] for line in lines[1:]]
    return columns, rows


class DataSource:
    def __init__(self, name, path, table="", bindings=(), interval=0.0, row=0):
        self.name = str(name).strip() or Path(path).stem
        self.path = str(path)
        self.table = str(table or "")
        # [{"input": key de un título, "title": su nombre, "field": id del elemento, "column": columna}]
        self.bindings = [dict(b) for b in bindings if isinstance(b, dict)]
        self.interval = max(0.0, float(interval or 0.0))     # avance automático en segundos (0 = no)
        self.row = max(0, int(row or 0))                      # fila actual, desde 0
        self.playing = False
        self.columns, self.rows = [], []
        self.error = None
        self._stamp = None          # (tamaño, fecha) del archivo leído
        self._last_step = 0.0

    @property
    def label(self):
        return f"{self.name},{self.table}" if self.table else self.name

    def reload(self, force=False):
        """Vuelve a leer el archivo si cambió. Devuelve True si cambiaron los datos."""
        try:
            info = Path(self.path).stat()
        except OSError:
            self.error = "no se encontró el archivo"
            return False
        stamp = (info.st_size, info.st_mtime_ns)
        if stamp == self._stamp and not force:
            return False
        try:
            columns, rows = read_table(self.path, self.table)
        except Exception as exc:        # un archivo a medio guardar: se reintenta en la próxima vuelta
            self.error = str(exc) or type(exc).__name__
            return False
        self._stamp, self.error = stamp, None
        changed = (columns, rows) != (self.columns, self.rows)
        self.columns, self.rows = columns, rows
        self.row = min(self.row, max(0, len(rows) - 1))
        return changed

    def current(self):
        """{columna: valor} de la fila actual ({} si la tabla está vacía)."""
        if not self.rows:
            return {}
        return dict(zip(self.columns, self.rows[self.row]))

    def to_config(self):
        return {"name": self.name, "path": self.path, "table": self.table, "bindings": [dict(b) for b in self.bindings],
                "interval": self.interval, "row": self.row}


def binding_call(binding, value, reference=None):
    """Llamada a la API que escribe `value` en el campo del vínculo (`reference` = la entrada)."""
    text = str(value)
    looks_like_image = Path(text.split("?")[0]).suffix.lower() in IMAGE_EXTENSIONS
    return {"Function": "SetImage" if looks_like_image else "SetText",
            "Input": reference if reference is not None else binding.get("input", ""),
            "SelectedName": binding.get("field", ""), "Value": text}


class DataSources:
    """Las fuentes de datos del motor; `execute` es la función de la API que escribe en los títulos y
    `resolve(vínculo)` dice a qué entrada apunta (por su key o, si ya no está, por su nombre)."""

    def __init__(self, execute, resolve=None, clock=time.monotonic):
        self.execute = execute
        self.resolve = resolve or (lambda binding: binding.get("input", ""))
        self.clock = clock
        self.sources = []
        self.lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self._last_check = 0.0

    # ---- armado ----
    def load_config(self, entries):
        with self.lock:
            self.sources = []
            for entry in entries or []:
                if isinstance(entry, dict) and entry.get("path"):
                    source = DataSource(entry.get("name", ""), entry["path"], entry.get("table", ""),
                                        entry.get("bindings") or [], entry.get("interval", 0), entry.get("row", 0))
                    source.reload(force=True)
                    self.sources.append(source)

    def to_config(self):
        with self.lock:
            return [source.to_config() for source in self.sources]

    def add(self, source):
        with self.lock:
            if self.find(source.name, source.table) is not None:
                raise DataError(f"ya hay una fuente {source.label}")
            source.reload(force=True)
            self.sources.append(source)
        return source

    def remove(self, source):
        with self.lock:
            if source in self.sources:
                self.sources.remove(source)

    def find(self, name, table=None):
        """Fuente por nombre (y tabla, si se dice); sin tabla, la primera con ese nombre."""
        name = str(name or "").strip().lower()
        with self.lock:
            for source in self.sources:
                if source.name.lower() == name and (not table or source.table.lower() == str(table).strip().lower()):
                    return source
        return None

    # ---- filas ----
    def apply(self, source):
        """Escribe la fila actual en los títulos vinculados. Devuelve los errores (texto)."""
        values = source.current()
        problems = []
        for binding in source.bindings:
            column = binding.get("column", "")
            if column not in values:
                problems.append(f"no hay columna {column}")
                continue
            try:
                self.execute(binding_call(binding, values[column], self.resolve(binding)))
            except Exception as exc:
                problems.append(str(exc))
        for problem in problems:
            log.warning("Fuente de datos %s, fila %d: %s", source.label, source.row + 1, problem)
        return problems

    def select(self, source, row):
        with self.lock:
            if not source.rows:
                raise DataError(f"la fuente {source.label} no tiene filas")
            if not 0 <= row < len(source.rows):
                raise DataError(f"fila fuera de la tabla: {row + 1} (1-{len(source.rows)})")
            source.row = row
            source._last_step = self.clock()
        return self.apply(source)

    def step(self, source, delta):
        """Fila siguiente (1) o anterior (-1); al pasar el final vuelve a la primera y al revés."""
        if not source.rows:
            raise DataError(f"la fuente {source.label} no tiene filas")
        return self.select(source, (source.row + delta) % len(source.rows))

    def set_playing(self, source, on=None):
        with self.lock:
            source.playing = (not source.playing) if on is None else bool(on)
            source._last_step = self.clock()

    # ---- en segundo plano: avance automático y archivos que cambian ----
    def tick(self):
        now = self.clock()
        check = now - self._last_check >= CHECK_SECONDS
        if check:
            self._last_check = now
        with self.lock:
            sources = list(self.sources)
        for source in sources:
            if check and source.reload():
                self.apply(source)          # cambió el archivo: la fila actual se escribe de nuevo
            if source.playing and source.interval >= MIN_INTERVAL and source.rows \
                    and now - source._last_step >= source.interval:
                self.step(source, 1)

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True, name="fuentes de datos")
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.wait(0.25):
            try:
                self.tick()
            except Exception:
                log.exception("Fuentes de datos")
