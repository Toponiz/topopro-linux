"""INFORMES de TopoPro Playout: el registro de emisión de las 4 listas y el PDF para el cliente.

La ventana muestra lo que salió (filtrado por lista, fechas, tipo y texto) con sus totales,
y "Exportar PDF" arma el certificado de emisión: nombre del canal, el logo de cada lista
(el que tiene puesto en Titles), un resumen por aviso, el detalle y lo que no salió.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import topopro_asrun as asrun
import topopro_pdf as pdf

DATA_DIR = asrun.DATA_DIR
CONFIG_FILE = DATA_DIR / "informes_config.json"
MULTILISTA_FILE = DATA_DIR / "multilista.json"
TITLES_DIR = DATA_DIR / "Titles"
REMOTE_CONFIG_FILE = DATA_DIR / "Remote" / "remote_config.json"
SUITE_CONFIG_FILE = DATA_DIR / "config.json"
LISTAS = (1, 2, 3, 4)
COLORES_LISTA = {1: "#3498db", 2: "#e67e22", 3: "#2ecc71", 4: "#9b59b6"}

TEXTOS = {
    "es": {
        "window": "TopoPro · Informes de emisión", "title": "INFORMES DE EMISIÓN",
        "lists": "LISTAS", "from": "DESDE", "to": "HASTA", "show": "MOSTRAR", "all": "Todo",
        "ads": "Solo publicidad", "search": "BUSCAR (aviso, cliente o carpeta)", "channel": "NOMBRE DEL CANAL",
        "today": "Hoy", "yesterday": "Ayer", "week": "7 días", "month": "Este mes", "refresh": "Actualizar",
        "export": "📄 Exportar PDF", "date_error": "Fecha inválida. Usá el formato DD/MM/AAAA.",
        "col_date": "Fecha", "col_time": "Hora", "col_list": "Lista", "col_name": "Nombre", "col_type": "Tipo",
        "col_sched": "Grilla", "col_real": "Real", "col_state": "Estado", "col_folder": "Carpeta",
        "col_count": "Salidas", "col_airtime": "Tiempo al aire", "col_cut": "Cortadas", "col_missed": "No salió",
        "col_reason": "Motivo",
        "totals": "{n} salidas · {t} al aire · {c} cortadas · {m} no salieron · {r} cubiertas por Director",
        "empty": "No hay emisiones con esos filtros.", "saved": "Informe guardado en:\n{path}",
        "save_error": "No se pudo guardar el PDF:\n{error}", "nothing": "No hay nada para exportar con esos filtros.",
        "pdf_ads": "CERTIFICADO DE EMISIÓN DE PUBLICIDAD", "pdf_all": "REGISTRO DE EMISIÓN",
        "pdf_period": "Período: {a} al {b}", "pdf_generated": "Generado el {d}", "pdf_summary": "RESUMEN",
        "pdf_detail": "DETALLE DE EMISIÓN", "pdf_missed": "LO QUE NO SALIÓ AL AIRE",
        "pdf_total": "TOTAL", "pdf_page": "Página {i} de {n}", "pdf_footer": "TopoPro Playout · {canal}",
        "pdf_sign": "Firma y aclaración", "pdf_none": "Sin emisiones en el período.",
        "pdf_filter": "Filtro: «{t}»",
        "st_COMPLETO": "Completo", "st_CORTADO": "Cortado", "st_REEMPLAZADO": "Reemplazado",
        "st_NO_SALIO": "No salió", "st_AL_AIRE": "Al aire", "st_SIN_CIERRE": "Sin cierre",
        "why_saltado": "Saltado por el operador", "why_detenido": "Se detuvo la lista",
        "why_archivo_faltante": "Archivo faltante: salió NEGRO", "why_no_cargo": "No cargó en el mezclador",
        "why_reemplazado_director": "Archivo faltante o dañado: Director lo cubrió con relleno",
        "type_PELICULA": "Programa", "type_TANDA": "Publicidad", "type_VIVO": "Vivo",
    },
    "en": {
        "window": "TopoPro · On-air reports", "title": "ON-AIR REPORTS",
        "lists": "LISTS", "from": "FROM", "to": "TO", "show": "SHOW", "all": "Everything",
        "ads": "Ads only", "search": "SEARCH (spot, client or folder)", "channel": "CHANNEL NAME",
        "today": "Today", "yesterday": "Yesterday", "week": "7 days", "month": "This month", "refresh": "Refresh",
        "export": "📄 Export PDF", "date_error": "Invalid date. Use DD/MM/YYYY.",
        "col_date": "Date", "col_time": "Time", "col_list": "List", "col_name": "Name", "col_type": "Type",
        "col_sched": "Grid", "col_real": "Actual", "col_state": "Status", "col_folder": "Folder",
        "col_count": "Airings", "col_airtime": "Airtime", "col_cut": "Cut", "col_missed": "Missed",
        "col_reason": "Reason",
        "totals": "{n} airings · {t} on air · {c} cut · {m} missed · {r} covered by Director",
        "empty": "No airings match those filters.", "saved": "Report saved to:\n{path}",
        "save_error": "Could not save the PDF:\n{error}", "nothing": "Nothing to export with those filters.",
        "pdf_ads": "ADVERTISING AIRING CERTIFICATE", "pdf_all": "AS-RUN LOG",
        "pdf_period": "Period: {a} to {b}", "pdf_generated": "Generated on {d}", "pdf_summary": "SUMMARY",
        "pdf_detail": "AIRING DETAIL", "pdf_missed": "WHAT DID NOT AIR",
        "pdf_total": "TOTAL", "pdf_page": "Page {i} of {n}", "pdf_footer": "TopoPro Playout · {canal}",
        "pdf_sign": "Signature and name", "pdf_none": "No airings in this period.",
        "pdf_filter": "Filter: “{t}”",
        "st_COMPLETO": "Complete", "st_CORTADO": "Cut", "st_REEMPLAZADO": "Replaced",
        "st_NO_SALIO": "Missed", "st_AL_AIRE": "On air", "st_SIN_CIERRE": "Not closed",
        "why_saltado": "Skipped by the operator", "why_detenido": "The list was stopped",
        "why_archivo_faltante": "Missing file: BLACK aired", "why_no_cargo": "Did not load in the mixer",
        "why_reemplazado_director": "Missing or damaged file: Director covered it with filler",
        "type_PELICULA": "Program", "type_TANDA": "Ad", "type_VIVO": "Live",
    },
    "pt": {
        "window": "TopoPro · Relatórios de exibição", "title": "RELATÓRIOS DE EXIBIÇÃO",
        "lists": "LISTAS", "from": "DE", "to": "ATÉ", "show": "MOSTRAR", "all": "Tudo",
        "ads": "Só publicidade", "search": "BUSCAR (anúncio, cliente ou pasta)", "channel": "NOME DO CANAL",
        "today": "Hoje", "yesterday": "Ontem", "week": "7 dias", "month": "Este mês", "refresh": "Atualizar",
        "export": "📄 Exportar PDF", "date_error": "Data inválida. Use DD/MM/AAAA.",
        "col_date": "Data", "col_time": "Hora", "col_list": "Lista", "col_name": "Nome", "col_type": "Tipo",
        "col_sched": "Grade", "col_real": "Real", "col_state": "Estado", "col_folder": "Pasta",
        "col_count": "Exibições", "col_airtime": "Tempo no ar", "col_cut": "Cortadas", "col_missed": "Não saiu",
        "col_reason": "Motivo",
        "totals": "{n} exibições · {t} no ar · {c} cortadas · {m} não saíram · {r} cobertas pelo Director",
        "empty": "Não há exibições com esses filtros.", "saved": "Relatório salvo em:\n{path}",
        "save_error": "Não foi possível salvar o PDF:\n{error}", "nothing": "Nada para exportar com esses filtros.",
        "pdf_ads": "CERTIFICADO DE EXIBIÇÃO DE PUBLICIDADE", "pdf_all": "REGISTRO DE EXIBIÇÃO",
        "pdf_period": "Período: {a} a {b}", "pdf_generated": "Gerado em {d}", "pdf_summary": "RESUMO",
        "pdf_detail": "DETALHE DA EXIBIÇÃO", "pdf_missed": "O QUE NÃO FOI AO AR",
        "pdf_total": "TOTAL", "pdf_page": "Página {i} de {n}", "pdf_footer": "TopoPro Playout · {canal}",
        "pdf_sign": "Assinatura e nome", "pdf_none": "Sem exibições no período.",
        "pdf_filter": "Filtro: “{t}”",
        "st_COMPLETO": "Completo", "st_CORTADO": "Cortado", "st_REEMPLAZADO": "Substituído",
        "st_NO_SALIO": "Não saiu", "st_AL_AIRE": "No ar", "st_SIN_CIERRE": "Sem fechamento",
        "why_saltado": "Pulado pelo operador", "why_detenido": "A lista foi parada",
        "why_archivo_faltante": "Arquivo faltando: saiu PRETO", "why_no_cargo": "Não carregou no mixer",
        "why_reemplazado_director": "Arquivo faltando ou danificado: o Director cobriu com preenchimento",
        "type_PELICULA": "Programa", "type_TANDA": "Publicidade", "type_VIVO": "Ao vivo",
    },
}


def _leer_json(path: Path) -> dict:
    try:
        datos = json.loads(Path(path).read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except Exception:
        return {}


def idioma() -> str:
    valor = str(_leer_json(SUITE_CONFIG_FILE).get("language") or "es")
    return valor if valor in TEXTOS else "es"


def t(clave: str, **datos) -> str:
    texto = TEXTOS.get(idioma(), TEXTOS["es"]).get(clave, TEXTOS["es"].get(clave, clave))
    try:
        return texto.format(**datos)
    except (KeyError, IndexError, ValueError):
        return texto


# ---------------------------------------------------------------- datos

def nombres_listas() -> dict[int, str]:
    nombres = {n: f"LISTA {n}" for n in LISTAS}
    datos = _leer_json(MULTILISTA_FILE)
    if str(datos.get("nombre_lista1") or "").strip():
        nombres[1] = str(datos["nombre_lista1"]).strip()
    for lista in datos.get("listas") or []:
        try:
            numero = int(lista.get("numero"))
        except (TypeError, ValueError, AttributeError):
            continue
        if numero in nombres and str(lista.get("nombre") or "").strip():
            nombres[numero] = str(lista["nombre"]).strip()
    return nombres


def nombre_canal() -> str:
    guardado = str(_leer_json(CONFIG_FILE).get("canal") or "").strip()
    return guardado or str(_leer_json(REMOTE_CONFIG_FILE).get("channel_name") or "").strip()


def guardar_canal(nombre: str) -> None:
    datos = _leer_json(CONFIG_FILE)
    datos["canal"] = str(nombre or "").strip()
    try:
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def _ffmpeg() -> str:
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    for candidato in (base / "bin" / "ffmpeg.exe", base / "ffmpeg.exe"):
        if candidato.is_file():
            return str(candidato)
    return shutil.which("ffmpeg") or ""


def logo_lista(numero: int):
    """Imagen (Pillow) del logo que tiene la lista en Titles, o None. Si el logo es un
    video, se toma un cuadro con ffmpeg."""
    carpeta = TITLES_DIR if numero == 1 else TITLES_DIR / f"lista{numero}"
    logo = _leer_json(carpeta / "titles_config.json").get("logo") or {}
    archivos = logo.get("files") or []
    if not archivos or not logo.get("dir"):
        return None
    ruta = carpeta / str(logo["dir"]) / str(archivos[0])
    if not ruta.is_file():
        return None
    try:
        from PIL import Image
    except Exception:
        return None
    if ruta.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff"):
        try:
            img = Image.open(ruta)
            img.load()
            return img
        except Exception:
            return None
    ffmpeg = _ffmpeg()
    if not ffmpeg:
        return None
    # Un logo animado suele arrancar y terminar en negro: se prueban varios cuadros y
    # queda el más iluminado.
    from PIL import ImageStat
    mejor, brillo_mejor = None, -1.0
    for i, segundo in enumerate(("0", "1", "2.5", "4", "6")):
        destino = Path(tempfile.gettempdir()) / f"topopro_logo_lista{numero}_{i}.png"
        try:
            destino.unlink(missing_ok=True)
            subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-ss", segundo, "-i", str(ruta), "-frames:v", "1",
                            str(destino)], capture_output=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if not destino.is_file():
                break   # el video es más corto
            img = Image.open(destino)
            img.load()
            brillo = sum(ImageStat.Stat(img.convert("RGB")).mean) / 3
            if brillo > brillo_mejor:
                mejor, brillo_mejor = img, brillo
        except Exception:
            continue
    return mejor


def preparar_logo(img):
    """(imagen recortada a lo visible, ¿es clara?) o None. Un logo blanco sobre transparente
    (hecho para el aire) no se vería en el papel: se le pone una placa oscura."""
    if img is None:
        return None
    try:
        from PIL import ImageStat
        img = img.convert("RGBA")
        alfa = img.split()[-1]
        hay_transparencia = alfa.getextrema()[0] < 250
        caja = alfa.getbbox()
        if caja:
            img = img.crop(caja)
            alfa = img.split()[-1]
        mascara = alfa.point(lambda v: 255 if v > 128 else 0)
        if not mascara.getbbox():
            return None
        brillo = sum(ImageStat.Stat(img.convert("RGB"), mask=mascara).mean) / 3
        return img, bool(hay_transparencia and brillo > 200)
    except Exception:
        return None


def fecha_texto(valor) -> str:
    if isinstance(valor, str):
        try:
            valor = dt.date.fromisoformat(valor)
        except ValueError:
            return valor
    return valor.strftime("%d/%m/%Y")


def leer_fecha(texto: str) -> dt.date:
    texto = str(texto or "").strip()
    for formato in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    raise ValueError(texto)


def estado_texto(fila: dict) -> str:
    return t("st_" + str(fila.get("estado") or ""))


def tipo_texto(tipo) -> str:
    return t("type_" + str(tipo or "").upper())


def motivo_texto(fila: dict) -> str:
    motivo = str(fila.get("motivo") or "")
    return t("why_" + motivo) if motivo else ""


# ---------------------------------------------------------------- PDF

GRIS = (110, 118, 130)
OSCURO = (25, 30, 40)
CLARO = (242, 244, 247)
BORDE = (210, 214, 220)
MARGEN = 36


class _Informe:
    def __init__(self, canal, desde, hasta, solo_publicidad, texto):
        self.doc = pdf.Documento()
        self.canal = canal or ""
        self.desde, self.hasta = desde, hasta
        self.solo_publicidad = solo_publicidad
        self.texto = texto
        self.generado = dt.datetime.now().strftime("%d/%m/%Y %H:%M")
        self.y = 0
        self.lista = 1
        self.nombre_lista = ""
        self.logo = None
        self.encabezado_tabla = None

    @property
    def ancho(self):
        return self.doc.ancho - 2 * MARGEN

    def _titulo(self):
        return t("pdf_ads") if self.solo_publicidad else t("pdf_all")

    def cabecera(self, completa=True):
        doc = self.doc
        doc.nueva_pagina()
        color = COLORES_LISTA.get(self.lista, "#3498db")
        doc.rect(0, 0, doc.ancho, 6, relleno=color)
        alto_logo = 58 if completa else 30
        x_texto = MARGEN
        if self.logo is not None:
            img, claro = self.logo
            w, h = img.size[0] * alto_logo / img.size[1], alto_logo
            if w > 150:   # logo muy ancho: se achica a 150 de ancho
                w, h = 150, 150 * img.size[1] / img.size[0]
            y_logo = 22 + (alto_logo - h) / 2
            if claro:   # logo blanco (hecho para fondo oscuro): va sobre una placa oscura
                doc.rect(MARGEN, y_logo - 5, w + 10, h + 10, relleno=OSCURO)
                usado = doc.imagen(img, MARGEN + 5, y_logo, w, h, fondo=OSCURO)
                w += 10
            else:
                usado = doc.imagen(img, MARGEN, y_logo, w, h)
            if usado:
                x_texto = MARGEN + w + 16
        if completa:
            doc.texto(x_texto, 42, self.canal or self.nombre_lista, 18, negrita=True, color=OSCURO)
            doc.texto(x_texto, 60, self._titulo(), 10.5, negrita=True, color=color)
            doc.texto(x_texto, 75, f"{self.nombre_lista} · " + t("pdf_period", a=fecha_texto(self.desde),
                                                                 b=fecha_texto(self.hasta)), 9, color=GRIS)
            if self.texto:
                doc.texto(x_texto, 88, t("pdf_filter", t=self.texto), 9, color=GRIS)
            doc.texto(doc.ancho - MARGEN, 42, t("pdf_generated", d=self.generado), 8, color=GRIS, alinear="der")
            self.y = 104
        else:
            doc.texto(x_texto, 36, self.canal or self.nombre_lista, 11, negrita=True, color=OSCURO)
            doc.texto(x_texto, 50, f"{self.nombre_lista} · {self._titulo()}", 8.5, color=GRIS)
            self.y = 66
        doc.linea(MARGEN, self.y - 8, doc.ancho - MARGEN, self.y - 8, color=BORDE, grosor=0.8)

    def espacio(self, alto):
        """Pasa de página si no entran `alto` puntos (y repite el encabezado de la tabla)."""
        if self.y + alto > self.doc.alto - 54:
            self.cabecera(completa=False)
            if self.encabezado_tabla:
                self._fila_encabezado(*self.encabezado_tabla)

    def seccion(self, titulo):
        self.encabezado_tabla = None
        self.espacio(46)
        self.y += 8
        self.doc.texto(MARGEN, self.y + 10, titulo, 10, negrita=True, color=COLORES_LISTA.get(self.lista, OSCURO))
        self.y += 18

    def _fila_encabezado(self, columnas, anchos, alineados):
        doc = self.doc
        doc.rect(MARGEN, self.y, self.ancho, 16, relleno=OSCURO)
        x = MARGEN
        for texto, ancho, alin in zip(columnas, anchos, alineados):
            self._celda(x, ancho, texto, 7.5, True, (255, 255, 255), alin, self.y + 11)
            x += ancho
        self.y += 16

    def _celda(self, x, ancho, texto, tamano, negrita, color, alin, base):
        texto = pdf.recortar(texto, ancho - 8, tamano, negrita)
        if alin == "der":
            self.doc.texto(x + ancho - 4, base, texto, tamano, negrita, color, alinear="der")
        elif alin == "centro":
            self.doc.texto(x + ancho / 2, base, texto, tamano, negrita, color, alinear="centro")
        else:
            self.doc.texto(x + 4, base, texto, tamano, negrita, color)

    def tabla(self, columnas, anchos, alineados, filas, colores=None, total=None):
        escala = self.ancho / sum(anchos)
        anchos = [a * escala for a in anchos]
        self.encabezado_tabla = (columnas, anchos, alineados)
        self.espacio(34)
        self._fila_encabezado(columnas, anchos, alineados)
        for i, fila in enumerate(filas):
            self.espacio(14)
            if i % 2:
                self.doc.rect(MARGEN, self.y, self.ancho, 14, relleno=CLARO)
            x = MARGEN
            for j, (valor, ancho, alin) in enumerate(zip(fila, anchos, alineados)):
                color = (colores[i][j] if colores and colores[i] and colores[i][j] else OSCURO)
                self._celda(x, ancho, valor, 8, False, color, alin, self.y + 10)
                x += ancho
            self.y += 14
        if total:
            self.espacio(16)
            self.doc.linea(MARGEN, self.y, MARGEN + self.ancho, self.y, color=OSCURO, grosor=0.8)
            x = MARGEN
            for valor, ancho, alin in zip(total, anchos, alineados):
                self._celda(x, ancho, valor, 8, True, OSCURO, alin, self.y + 11)
                x += ancho
            self.y += 16
        self.encabezado_tabla = None
        self.y += 6

    def pie(self):
        doc = self.doc
        total = len(doc.paginas)
        for i in range(total):
            doc.linea(MARGEN, doc.alto - 40, doc.ancho - MARGEN, doc.alto - 40, color=BORDE, pagina=i)
            doc.texto(MARGEN, doc.alto - 26, t("pdf_footer", canal=self.canal or "").rstrip(" ·"), 7.5,
                      color=GRIS, pagina=i)
            doc.texto(doc.ancho - MARGEN, doc.alto - 26, t("pdf_page", i=i + 1, n=total), 7.5, color=GRIS,
                      alinear="der", pagina=i)


COLOR_ESTADO = {asrun.COMPLETO: (30, 132, 73), asrun.CORTADO: (202, 111, 30), asrun.REEMPLAZADO: (41, 128, 185),
                asrun.NO_SALIO: (192, 57, 43), asrun.AL_AIRE: (30, 132, 73), asrun.SIN_CIERRE: GRIS}


def generar_pdf(ruta, filas, desde, hasta, listas, canal="", solo_publicidad=False, texto="",
                logos=None, nombres=None) -> Path:
    """Arma el PDF: una sección por lista (con su logo) con resumen, detalle y lo que no salió."""
    nombres = nombres or nombres_listas()
    informe = _Informe(canal, desde, hasta, solo_publicidad, texto)
    por_lista = {n: [f for f in filas if int(f.get("lista") or 0) == n] for n in sorted(listas)}
    con_datos = [n for n, f in por_lista.items() if f] or sorted(listas)[:1] or [1]
    for numero in con_datos:
        propias = por_lista.get(numero) or []
        informe.lista = numero
        informe.nombre_lista = nombres.get(numero, f"LISTA {numero}")
        informe.logo = preparar_logo((logos or {}).get(numero) if logos is not None else logo_lista(numero))
        informe.cabecera()
        if not propias:
            informe.doc.texto(MARGEN, informe.y + 14, t("pdf_none"), 10, color=GRIS)
            informe.y += 30
            continue
        # Resumen por aviso / programa.
        resumen = asrun.totales(propias)
        informe.seccion(t("pdf_summary"))
        filas_resumen = [[g["nombre"], g["carpeta"], str(g["salidas"]), asrun.hms(g["segundos"]),
                          str(g["cortado"] or ""), str((g["no_salio"] + g["reemplazado"]) or "")] for g in resumen]
        colores = [[None, None, None, None, (202, 111, 30) if g["cortado"] else None,
                    (192, 57, 43) if g["no_salio"] + g["reemplazado"] else None] for g in resumen]
        total = [t("pdf_total"), "", str(sum(g["salidas"] for g in resumen)),
                 asrun.hms(sum(g["segundos"] for g in resumen)), str(sum(g["cortado"] for g in resumen) or ""),
                 str(sum(g["no_salio"] + g["reemplazado"] for g in resumen) or "")]
        informe.tabla([t("col_name"), t("col_folder"), t("col_count"), t("col_airtime"), t("col_cut"),
                       t("col_missed")], [210, 105, 52, 70, 50, 50],
                      ["izq", "izq", "der", "der", "der", "der"], filas_resumen, colores, total)
        # Detalle, en orden de hora.
        informe.seccion(t("pdf_detail"))
        detalle = [[fecha_texto(f.get("fecha")), f.get("hora") or "", f.get("nombre") or "", tipo_texto(f.get("tipo")),
                    asrun.hms(f.get("programado")), asrun.hms(f.get("real")), estado_texto(f)] for f in propias]
        colores = [[None] * 6 + [COLOR_ESTADO.get(f.get("estado"))] for f in propias]
        informe.tabla([t("col_date"), t("col_time"), t("col_name"), t("col_type"), t("col_sched"), t("col_real"),
                       t("col_state")], [56, 46, 190, 60, 50, 50, 70],
                      ["izq", "izq", "izq", "izq", "der", "der", "izq"], detalle, colores)
        # Lo que no salió (o salió con relleno de Director).
        perdidas = [f for f in propias if not asrun.salio(f)]
        if perdidas:
            informe.seccion(t("pdf_missed"))
            informe.tabla([t("col_date"), t("col_time"), t("col_name"), t("col_sched"), t("col_reason")],
                          [56, 46, 170, 50, 200], ["izq", "izq", "izq", "der", "izq"],
                          [[fecha_texto(f.get("fecha")), f.get("hora") or "", f.get("nombre") or "",
                            asrun.hms(f.get("programado")), motivo_texto(f) or estado_texto(f)] for f in perdidas],
                          [[None, None, None, None, (192, 57, 43)] for _ in perdidas])
    # Firma al final.
    informe.espacio(70)
    informe.y += 46
    x = informe.doc.ancho - MARGEN - 200
    informe.doc.linea(x, informe.y, informe.doc.ancho - MARGEN, informe.y, color=OSCURO, grosor=0.7)
    informe.doc.texto(x + 100, informe.y + 12, t("pdf_sign"), 8, color=GRIS, alinear="centro")
    informe.pie()
    return informe.doc.guardar(ruta)


# ---------------------------------------------------------------- ventana

FONDO, TARJETA, CAMPO, TEXTO, TENUE, ACENTO = "#11141a", "#1a1f29", "#0e1218", "white", "#8e99ad", "#35d0c8"


class VentanaInformes(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title(t("window"))
        self.configure(bg=FONDO)
        self.geometry("1180x720")
        self.minsize(980, 560)
        self.nombres = nombres_listas()
        self.filas = []
        self.vars_listas = {n: tk.BooleanVar(value=True) for n in LISTAS}
        hoy = dt.date.today()
        self.var_desde = tk.StringVar(value=fecha_texto(hoy))
        self.var_hasta = tk.StringVar(value=fecha_texto(hoy))
        self.var_solo_publicidad = tk.BooleanVar(value=False)
        self.var_texto = tk.StringVar()
        self.var_canal = tk.StringVar(value=nombre_canal())
        self._construir()
        self.actualizar()

    def _etiqueta(self, padre, texto):
        return tk.Label(padre, text=texto, bg=TARJETA, fg=TENUE, font=("Segoe UI", 8, "bold"))

    def _boton(self, padre, texto, comando, color="#2c3e50"):
        return tk.Button(padre, text=texto, command=comando, bg=color, fg="white", bd=0, padx=12, pady=5,
                         cursor="hand2", font=("Segoe UI", 9, "bold"), activebackground="#3d4a61",
                         activeforeground="white")

    def _construir(self):
        tk.Label(self, text=t("title"), bg=FONDO, fg=ACENTO, font=("Segoe UI", 16, "bold")).pack(
            anchor="w", padx=16, pady=(12, 6))
        filtros = tk.Frame(self, bg=TARJETA, padx=12, pady=10)
        filtros.pack(fill="x", padx=16)

        bloque = tk.Frame(filtros, bg=TARJETA)
        bloque.pack(side="left", padx=(0, 18), anchor="n")
        self._etiqueta(bloque, t("lists")).pack(anchor="w")
        for n in LISTAS:
            tk.Checkbutton(bloque, text=self.nombres[n], variable=self.vars_listas[n], command=self.actualizar,
                           bg=TARJETA, fg=COLORES_LISTA[n], selectcolor=CAMPO, activebackground=TARJETA,
                           activeforeground=COLORES_LISTA[n], font=("Segoe UI", 9, "bold")).pack(anchor="w")

        bloque = tk.Frame(filtros, bg=TARJETA)
        bloque.pack(side="left", padx=(0, 18), anchor="n")
        fechas = tk.Frame(bloque, bg=TARJETA)
        fechas.pack(anchor="w")
        for col, (clave, var) in enumerate((("from", self.var_desde), ("to", self.var_hasta))):
            self._etiqueta(fechas, t(clave)).grid(row=0, column=col, sticky="w", padx=(0, 8))
            campo = tk.Entry(fechas, textvariable=var, width=12, bg=CAMPO, fg=TEXTO, insertbackground=TEXTO,
                             relief="flat", font=("Segoe UI", 11))
            campo.grid(row=1, column=col, padx=(0, 8), ipady=3)
            campo.bind("<Return>", lambda _e: self.actualizar())
        rapidos = tk.Frame(bloque, bg=TARJETA)
        rapidos.pack(anchor="w", pady=(8, 0))
        for clave, dias in (("today", 0), ("yesterday", 1), ("week", 6), ("month", None)):
            self._boton(rapidos, t(clave), lambda d=dias, c=clave: self.rango(c, d)).pack(side="left", padx=(0, 4))

        bloque = tk.Frame(filtros, bg=TARJETA)
        bloque.pack(side="left", padx=(0, 18), anchor="n")
        self._etiqueta(bloque, t("show")).pack(anchor="w")
        for valor, clave in ((False, "all"), (True, "ads")):
            tk.Radiobutton(bloque, text=t(clave), variable=self.var_solo_publicidad, value=valor,
                           command=self.actualizar, bg=TARJETA, fg=TEXTO, selectcolor=CAMPO,
                           activebackground=TARJETA, activeforeground=TEXTO, font=("Segoe UI", 9)).pack(anchor="w")

        bloque = tk.Frame(filtros, bg=TARJETA)
        bloque.pack(side="left", fill="x", expand=True, anchor="n")
        self._etiqueta(bloque, t("search")).pack(anchor="w")
        buscar = tk.Entry(bloque, textvariable=self.var_texto, bg=CAMPO, fg=TEXTO, insertbackground=TEXTO,
                          relief="flat", font=("Segoe UI", 11))
        buscar.pack(fill="x", ipady=3)
        buscar.bind("<KeyRelease>", lambda _e: self._actualizar_luego())
        self._etiqueta(bloque, t("channel")).pack(anchor="w", pady=(8, 0))
        canal = tk.Entry(bloque, textvariable=self.var_canal, bg=CAMPO, fg=TEXTO, insertbackground=TEXTO,
                         relief="flat", font=("Segoe UI", 11))
        canal.pack(fill="x", ipady=3)
        canal.bind("<FocusOut>", lambda _e: guardar_canal(self.var_canal.get()))

        acciones = tk.Frame(filtros, bg=TARJETA)
        acciones.pack(side="right", anchor="n", padx=(18, 0))
        self._boton(acciones, t("refresh"), self.actualizar).pack(fill="x")
        self._boton(acciones, t("export"), self.exportar, "#c0392b").pack(fill="x", pady=(8, 0))

        marco = tk.Frame(self, bg=FONDO)
        marco.pack(fill="both", expand=True, padx=16, pady=(10, 0))
        estilo = ttk.Style(self)
        estilo.configure("Informe.Treeview", background=CAMPO, fieldbackground=CAMPO, foreground=TEXTO,
                         rowheight=24, font=("Segoe UI", 9))
        estilo.configure("Informe.Treeview.Heading", font=("Segoe UI", 9, "bold"))
        columnas = ("fecha", "hora", "lista", "nombre", "tipo", "grilla", "real", "estado", "motivo")
        self.tabla = ttk.Treeview(marco, columns=columnas, show="headings", style="Informe.Treeview")
        anchos = {"fecha": 90, "hora": 70, "lista": 130, "nombre": 300, "tipo": 90, "grilla": 75, "real": 75,
                  "estado": 100, "motivo": 260}
        titulos = {"fecha": "col_date", "hora": "col_time", "lista": "col_list", "nombre": "col_name",
                   "tipo": "col_type", "grilla": "col_sched", "real": "col_real", "estado": "col_state",
                   "motivo": "col_reason"}
        for col in columnas:
            self.tabla.heading(col, text=t(titulos[col]))
            self.tabla.column(col, width=anchos[col], stretch=col in ("nombre", "motivo"),
                              anchor="e" if col in ("grilla", "real") else "w")
        for estado, color in COLOR_ESTADO.items():
            self.tabla.tag_configure(estado, foreground="#%02x%02x%02x" % tuple(min(255, c + 60) for c in color))
        barra = ttk.Scrollbar(marco, orient="vertical", command=self.tabla.yview)
        self.tabla.configure(yscrollcommand=barra.set)
        self.tabla.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")

        self.lbl_totales = tk.Label(self, text="", bg=FONDO, fg=ACENTO, font=("Segoe UI", 10, "bold"), anchor="w")
        self.lbl_totales.pack(fill="x", padx=16, pady=8)
        self.protocol("WM_DELETE_WINDOW", self.cerrar)

    def cerrar(self):
        guardar_canal(self.var_canal.get())
        self.destroy()

    def rango(self, clave, dias):
        hoy = dt.date.today()
        if clave == "month":
            desde, hasta = hoy.replace(day=1), hoy
        elif clave == "yesterday":
            desde = hasta = hoy - dt.timedelta(days=1)
        else:
            desde, hasta = hoy - dt.timedelta(days=dias), hoy
        self.var_desde.set(fecha_texto(desde))
        self.var_hasta.set(fecha_texto(hasta))
        self.actualizar()

    def _actualizar_luego(self):
        if getattr(self, "_pendiente", None):
            self.after_cancel(self._pendiente)
        self._pendiente = self.after(350, self.actualizar)

    def filtros(self):
        desde, hasta = leer_fecha(self.var_desde.get()), leer_fecha(self.var_hasta.get())
        if hasta < desde:
            desde, hasta = hasta, desde
        listas = [n for n in LISTAS if self.vars_listas[n].get()]
        return desde, hasta, listas

    def actualizar(self):
        self._pendiente = None
        try:
            desde, hasta, listas = self.filtros()
        except ValueError:
            self.lbl_totales.config(text=t("date_error"), fg="#ff5252")
            return
        self.filas = asrun.leer(desde, hasta, listas or [0], self.var_solo_publicidad.get(), self.var_texto.get())
        self.tabla.delete(*self.tabla.get_children())
        for fila in self.filas:
            numero = int(fila.get("lista") or 0)
            self.tabla.insert("", "end", tags=(fila.get("estado"),), values=(
                fecha_texto(fila.get("fecha")), fila.get("hora") or "", self.nombres.get(numero, numero),
                fila.get("nombre") or "", tipo_texto(fila.get("tipo")), asrun.hms(fila.get("programado")),
                asrun.hms(fila.get("real")), estado_texto(fila), motivo_texto(fila)))
        if self.filas:
            self.tabla.see(self.tabla.get_children()[-1])
            salidas = [f for f in self.filas if asrun.salio(f)]
            segundos = sum(int(f["real"] if f.get("real") is not None else f.get("programado") or 0) for f in salidas)
            self.lbl_totales.config(fg=ACENTO, text=t(
                "totals", n=len(salidas), t=asrun.hms(segundos),
                c=sum(1 for f in self.filas if f.get("estado") == asrun.CORTADO),
                m=sum(1 for f in self.filas if f.get("estado") == asrun.NO_SALIO),
                r=sum(1 for f in self.filas if f.get("estado") == asrun.REEMPLAZADO)))
        else:
            self.lbl_totales.config(text=t("empty"), fg=TENUE)

    def exportar(self):
        try:
            desde, hasta, listas = self.filtros()
        except ValueError:
            messagebox.showerror(t("window"), t("date_error"), parent=self)
            return
        if not listas:
            messagebox.showinfo(t("window"), t("nothing"), parent=self)
            return
        guardar_canal(self.var_canal.get())
        nombre = "Certificado_emision" if self.var_solo_publicidad.get() else "Registro_emision"
        nombre += f"_{desde:%Y%m%d}" + (f"_{hasta:%Y%m%d}" if hasta != desde else "") + ".pdf"
        ruta = filedialog.asksaveasfilename(parent=self, defaultextension=".pdf", initialfile=nombre,
                                            filetypes=[("PDF", "*.pdf")])
        if not ruta:
            return
        filas = asrun.leer(desde, hasta, listas, self.var_solo_publicidad.get(), self.var_texto.get())
        self.config(cursor="watch")

        def trabajar():
            try:
                generar_pdf(ruta, filas, desde, hasta, listas, self.var_canal.get(), self.var_solo_publicidad.get(),
                            self.var_texto.get().strip())
                self.after(0, lambda: self._listo(ruta, None))
            except Exception as error:   # noqa: BLE001
                self.after(0, lambda e=error: self._listo(ruta, e))

        threading.Thread(target=trabajar, daemon=True, name="informe-pdf").start()

    def _listo(self, ruta, error):
        try:
            self.config(cursor="")
        except tk.TclError:
            return
        if error is not None:
            messagebox.showerror(t("window"), t("save_error", error=error), parent=self)
            return
        try:
            os.startfile(ruta)   # lo abre con el lector de PDF
        except (OSError, AttributeError):
            messagebox.showinfo(t("window"), t("saved", path=ruta), parent=self)


def abrir(master):
    existente = getattr(master, "_ventana_informes", None)
    if existente is not None:
        try:
            if existente.winfo_exists():
                existente.lift()
                existente.focus_force()
                return existente
        except tk.TclError:
            pass
    ventana = VentanaInformes(master)
    master._ventana_informes = ventana
    return ventana
