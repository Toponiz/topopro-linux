"""PDF simple para los informes de TopoPro, sin librerías aparte.

Texto en Helvetica (las fuentes que trae todo lector de PDF, con acentos y ñ),
rectángulos, líneas e imágenes (JPEG). Las coordenadas van desde arriba a la
izquierda, en puntos (A4 = 595 x 842). Las medidas del texto salen de Arial,
que tiene las mismas que Helvetica.
"""
from __future__ import annotations

import io
import zlib
from pathlib import Path

A4 = (595.28, 841.89)

try:   # Pillow: medidas del texto e imágenes. Sin Pillow, medidas aproximadas y sin imágenes.
    from PIL import Image, ImageFont
except Exception:   # pragma: no cover
    Image = ImageFont = None

_medidas = {}


def _fuente(negrita):
    if negrita not in _medidas:
        fuente = None
        if ImageFont is not None:
            for nombre in (("arialbd.ttf", "Arial Bold.ttf") if negrita else ("arial.ttf", "Arial.ttf")):
                try:
                    fuente = ImageFont.truetype(nombre, 1000)
                    break
                except OSError:
                    continue
        _medidas[negrita] = fuente
    return _medidas[negrita]


def ancho_texto(texto: str, tamano: float, negrita: bool = False) -> float:
    fuente = _fuente(negrita)
    if fuente is None:
        return len(texto) * tamano * (0.56 if negrita else 0.52)
    return fuente.getlength(texto) / 1000 * tamano


def recortar(texto: str, ancho: float, tamano: float, negrita: bool = False) -> str:
    """El texto, cortado con "…" para que entre en `ancho`."""
    texto = str(texto or "")
    if ancho_texto(texto, tamano, negrita) <= ancho:
        return texto
    while texto and ancho_texto(texto + "…", tamano, negrita) > ancho:
        texto = texto[:-1]
    return texto + "…"


def _cadena(texto: str) -> str:
    crudo = str(texto).encode("cp1252", errors="replace")
    return "(" + crudo.decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") \
        .replace("\r", " ").replace("\n", " ") + ")"


def _color(rgb) -> str:
    if isinstance(rgb, str):
        rgb = rgb.lstrip("#")
        rgb = tuple(int(rgb[i:i + 2], 16) for i in (0, 2, 4))
    return " ".join(f"{c / 255:.3f}" for c in rgb)


class Documento:
    def __init__(self, tamano=A4):
        self.ancho, self.alto = tamano
        self.paginas: list[list[str]] = []
        self.imagenes: list[tuple[int, int, bytes]] = []
        self._cache_imagenes = {}

    # --- páginas ---
    def nueva_pagina(self):
        self.paginas.append([])

    @property
    def _ops(self):
        if not self.paginas:
            self.nueva_pagina()
        return self.paginas[-1]

    def _y(self, y, h=0):
        return self.alto - y - h

    # --- dibujo ---
    def texto(self, x, y, texto, tamano=10, negrita=False, color=(0, 0, 0), alinear="izq", pagina=None):
        """`y` es la línea de base del texto, medida desde arriba."""
        texto = str(texto or "")
        if not texto:
            return
        if alinear != "izq":
            ancho = ancho_texto(texto, tamano, negrita)
            x -= ancho if alinear == "der" else ancho / 2
        ops = self.paginas[pagina] if pagina is not None else self._ops
        ops.append(f"BT /{'F2' if negrita else 'F1'} {tamano:.2f} Tf {_color(color)} rg "
                   f"{x:.2f} {self._y(y):.2f} Td {_cadena(texto)} Tj ET")

    def rect(self, x, y, w, h, relleno=None, borde=None, grosor=0.5):
        partes = ["q"]
        if relleno is not None:
            partes.append(f"{_color(relleno)} rg")
        if borde is not None:
            partes.append(f"{_color(borde)} RG {grosor:.2f} w")
        partes.append(f"{x:.2f} {self._y(y, h):.2f} {w:.2f} {h:.2f} re")
        partes.append("B" if relleno is not None and borde is not None else ("f" if relleno is not None else "S"))
        partes.append("Q")
        self._ops.append(" ".join(partes))

    def linea(self, x1, y1, x2, y2, color=(0, 0, 0), grosor=0.5, pagina=None):
        ops = self.paginas[pagina] if pagina is not None else self._ops
        ops.append(f"q {_color(color)} RG {grosor:.2f} w {x1:.2f} {self._y(y1):.2f} m "
                   f"{x2:.2f} {self._y(y2):.2f} l S Q")

    def imagen(self, origen, x, y, w=None, h=None, fondo=(255, 255, 255)):
        """Pone una imagen (ruta o imagen de Pillow). Con sólo `w` o sólo `h` mantiene la
        proporción; lo transparente se pinta con `fondo`. Devuelve (ancho, alto) usados, o None."""
        if Image is None or origen is None:
            return None
        fondo = tuple(fondo) if not isinstance(fondo, str) else tuple(
            int(fondo.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
        clave = (str(origen) if not hasattr(origen, "size") else id(origen), fondo)
        if clave not in self._cache_imagenes:
            try:
                img = origen if hasattr(origen, "size") else Image.open(origen)
                img.load()
                if img.mode in ("RGBA", "LA", "P"):
                    img = img.convert("RGBA")
                    base = Image.new("RGB", img.size, fondo)
                    base.paste(img, mask=img.split()[-1])
                    img = base
                else:
                    img = img.convert("RGB")
                if max(img.size) > 1200:
                    img.thumbnail((1200, 1200))
                datos = io.BytesIO()
                img.save(datos, "JPEG", quality=90)
                self.imagenes.append((img.size[0], img.size[1], datos.getvalue()))
                self._cache_imagenes[clave] = len(self.imagenes)
            except Exception:
                return None
        numero = self._cache_imagenes[clave]
        iw, ih, _ = self.imagenes[numero - 1]
        if w is None and h is None:
            w, h = iw, ih
        elif w is None:
            w = h * iw / ih
        elif h is None:
            h = w * ih / iw
        self._ops.append(f"q {w:.2f} 0 0 {h:.2f} {x:.2f} {self._y(y, h):.2f} cm /Im{numero} Do Q")
        return w, h

    # --- archivo ---
    def guardar(self, ruta):
        objetos: list[bytes] = []

        def agregar(contenido: bytes) -> int:
            objetos.append(contenido)
            return len(objetos)

        catalogo = agregar(b"")            # 1
        paginas_obj = agregar(b"")         # 2
        f1 = agregar(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        f2 = agregar(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        imagenes = []
        for iw, ih, datos in self.imagenes:
            cabecera = (f"<< /Type /XObject /Subtype /Image /Width {iw} /Height {ih} /ColorSpace /DeviceRGB "
                        f"/BitsPerComponent 8 /Filter /DCTDecode /Length {len(datos)} >>\nstream\n").encode()
            imagenes.append(agregar(cabecera + datos + b"\nendstream"))
        recursos = (f"<< /Font << /F1 {f1} 0 R /F2 {f2} 0 R >> /XObject << "
                    + " ".join(f"/Im{i + 1} {n} 0 R" for i, n in enumerate(imagenes)) + " >> >>")
        hojas = []
        for ops in (self.paginas or [[]]):
            contenido = zlib.compress("\n".join(ops).encode("latin-1", errors="replace"))
            flujo = agregar(f"<< /Length {len(contenido)} /Filter /FlateDecode >>\nstream\n".encode()
                            + contenido + b"\nendstream")
            hojas.append(agregar(f"<< /Type /Page /Parent {paginas_obj} 0 R /MediaBox [0 0 {self.ancho:.2f} "
                                 f"{self.alto:.2f}] /Resources {recursos} /Contents {flujo} 0 R >>".encode()))
        objetos[catalogo - 1] = f"<< /Type /Catalog /Pages {paginas_obj} 0 R >>".encode()
        objetos[paginas_obj - 1] = (f"<< /Type /Pages /Kids [{' '.join(f'{h} 0 R' for h in hojas)}] "
                                    f"/Count {len(hojas)} >>").encode()
        salida = io.BytesIO()
        salida.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        posiciones = []
        for i, contenido in enumerate(objetos, start=1):
            posiciones.append(salida.tell())
            salida.write(f"{i} 0 obj\n".encode() + contenido + b"\nendobj\n")
        xref = salida.tell()
        salida.write(f"xref\n0 {len(objetos) + 1}\n0000000000 65535 f \n".encode())
        for pos in posiciones:
            salida.write(f"{pos:010d} 00000 n \n".encode())
        salida.write(f"trailer\n<< /Size {len(objetos) + 1} /Root {catalogo} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
        ruta = Path(ruta)
        temporal = ruta.with_suffix(ruta.suffix + ".tmp")
        temporal.write_bytes(salida.getvalue())
        temporal.replace(ruta)
        return ruta
