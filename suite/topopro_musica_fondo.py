"""Fondo para la música de relleno de Playout cuando el tema es sólo audio (MP3, WAV...).

vMix no tiene imagen para un MP3: queda negro. Esto arma una página (input
Browser "Musica_Fondo") con el fondo que elija el operador (imagen o video en
loop), la tapa del disco que trae el archivo y el artista y el tema de sus
etiquetas. Playout la pone como capa 1 de la lista Musica_Relleno sólo
mientras suena un tema de audio: queda debajo del logo y de los títulos.

La página lee musica_data.js cada segundo (como el ticker de Titles). Si vMix
está en otra PC, la entrega un servidor chico de esta app por la red local.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import shutil
import socket
import subprocess
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DATA_DIR = Path(os.environ.get("PROGRAMDATA", str(Path.home()))) / "TopoPro" / "MusicaFondo"
CONFIG_FILE = DATA_DIR / "config.json"
PAGE_FILE = DATA_DIR / "musica.html"
DATA_FILE = DATA_DIR / "musica_data.js"
COVERS_DIR = DATA_DIR / "tapas"
INPUT_NAME = "Musica_Fondo"
SERVE_PORTS = range(8780, 8790)
MAX_COVERS = 80

AUDIO_EXT = {".mp3", ".wav", ".aac", ".m4a", ".flac", ".ogg", ".wma", ".aif", ".aiff", ".opus"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}
VIDEO_EXT = {".mp4", ".webm", ".mov", ".m4v"}

DEFAULT_CONFIG = {"activo": True, "fondo": "", "fondo_nombre": "", "tapa": True, "texto": True}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def es_audio(path: str) -> bool:
    return Path(str(path or "")).suffix.lower() in AUDIO_EXT


# ------------------------------------------------------------ configuración

def cargar_config() -> dict:
    try:
        datos = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        datos = {}
    config = dict(DEFAULT_CONFIG)
    if isinstance(datos, dict):
        for clave in ("activo", "tapa", "texto"):
            config[clave] = bool(datos.get(clave, DEFAULT_CONFIG[clave]))
        fondo = str(datos.get("fondo") or "")
        config["fondo"] = fondo if re.fullmatch(r"fondo_usuario\.\w+", fondo) and (DATA_DIR / fondo).is_file() else ""
        config["fondo_nombre"] = str(datos.get("fondo_nombre") or "") if config["fondo"] else ""
    return config


def _atomic_write(path: Path, texto: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(texto, encoding="utf-8")
    os.replace(str(tmp), str(path))


def guardar_config(config: dict):
    _atomic_write(CONFIG_FILE, json.dumps({k: config.get(k, v) for k, v in DEFAULT_CONFIG.items()}, ensure_ascii=False))


def elegir_fondo(origen: str) -> str:
    """Copia la imagen o el video elegido junto a la página (así vMix lo ve
    aunque esté en otra PC) y devuelve el nombre con que lo usa la página."""
    extension = Path(origen).suffix.lower()
    if extension not in IMAGE_EXT | VIDEO_EXT:
        raise ValueError("El fondo tiene que ser una imagen (JPG, PNG...) o un video (MP4, WEBM, MOV)")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for viejo in DATA_DIR.glob("fondo_usuario.*"):
        try:
            viejo.unlink()
        except OSError:
            pass
    nombre = "fondo_usuario" + extension
    shutil.copy2(origen, DATA_DIR / nombre)
    return nombre


def quitar_fondo():
    for viejo in DATA_DIR.glob("fondo_usuario.*"):
        try:
            viejo.unlink()
        except OSError:
            pass


# ------------------------------------------------------------ datos del tema

TAG_KEYS = {"artista": ("artist", "album_artist", "albumartist", "performer"), "tema": ("title",)}


def leer_etiquetas(path: str, ffprobe: str) -> dict:
    """Artista y título de las etiquetas del archivo ({} si no tiene o falla)."""
    if not ffprobe:
        return {}
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format_tags:stream_tags", "-of", "json", str(path)],
                           capture_output=True, timeout=20, creationflags=NO_WINDOW)
        info = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}
    fuentes = [(info.get("format") or {}).get("tags") or {}]
    fuentes += [s.get("tags") or {} for s in info.get("streams") or []]
    encontrado = {}
    for clave, nombres in TAG_KEYS.items():
        for tags in fuentes:
            minus = {str(k).lower(): str(v) for k, v in tags.items()}
            valor = next((" ".join(minus[n].split()) for n in nombres if minus.get(n, "").strip()), "")
            if valor:
                encontrado[clave] = valor
                break
    return encontrado


def datos_del_nombre(path: str) -> dict:
    """Sin etiquetas: "Artista - Tema" del nombre del archivo; sin guion, sólo el tema."""
    stem = re.sub(r"^\d+\s*[-._)]\s*", "", Path(str(path)).stem).replace("_", " ")
    partes = [p.strip() for p in re.split(r"\s+[-–—]\s+", stem) if p.strip()]
    if len(partes) >= 2:
        return {"artista": partes[0], "tema": " - ".join(partes[1:])}
    return {"artista": "", "tema": " ".join(stem.split())}


def find_ffmpeg(ffprobe: str) -> str:
    """El ffmpeg que viene al lado de ffprobe (bin de la suite) o el del PATH."""
    if ffprobe:
        candidato = Path(ffprobe).with_name("ffmpeg" + Path(ffprobe).suffix)
        if candidato.is_file():
            return str(candidato)
    return shutil.which("ffmpeg") or ""


def extraer_tapa(path: str, ffmpeg: str) -> str:
    """Guarda la tapa que trae el archivo y devuelve su ruta relativa a la
    página ("tapas/xxx.jpg"), o "" si no trae. Queda en caché."""
    if not ffmpeg:
        return ""
    try:
        estado = os.stat(path)
    except OSError:
        return ""
    clave = hashlib.sha1(f"{path}|{estado.st_size}|{estado.st_mtime_ns}".encode("utf-8", "replace")).hexdigest()[:20]
    destino = COVERS_DIR / f"{clave}.jpg"
    sin_tapa = COVERS_DIR / f"{clave}.none"
    if destino.is_file():
        return f"tapas/{destino.name}"
    if sin_tapa.is_file():
        return ""
    COVERS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = COVERS_DIR / f"{clave}.tmp.jpg"
    try:
        subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(path), "-map", "0:v:0", "-frames:v", "1",
                        "-vf", "scale=900:900:force_original_aspect_ratio=decrease", "-q:v", "3", str(tmp)],
                       capture_output=True, timeout=30, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        pass
    if tmp.is_file() and tmp.stat().st_size > 0:
        os.replace(str(tmp), str(destino))
        _limpiar_tapas()
        return f"tapas/{destino.name}"
    try:
        tmp.unlink()
    except OSError:
        pass
    sin_tapa.write_text("", encoding="utf-8")
    return ""


def _limpiar_tapas():
    tapas = sorted(COVERS_DIR.glob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
    for vieja in tapas[MAX_COVERS:]:
        try:
            vieja.unlink()
        except OSError:
            pass


def datos_tema(path: str, ffprobe: str, config: dict) -> dict:
    """Todo lo que muestra la página para un tema: etiquetas primero, lo que falte del nombre."""
    etiquetas = leer_etiquetas(path, ffprobe)
    del_nombre = datos_del_nombre(path)
    artista = etiquetas.get("artista") or (del_nombre["artista"] if not etiquetas.get("tema") else "")
    tema = etiquetas.get("tema") or del_nombre["tema"]
    tapa = extraer_tapa(path, find_ffmpeg(ffprobe)) if config.get("tapa", True) else ""
    return {"artista": artista, "tema": tema, "tapa": tapa}


# ------------------------------------------------------------ página

PAGE_HTML = r"""<!doctype html>
<html><head><meta charset="utf-8"><title>TopoPro Musica</title>
<style>
html,body{margin:0;width:1920px;height:1080px;overflow:hidden;background:#06090f;font-family:"Segoe UI",Arial,sans-serif}
#fondo,#difuso,#sombra{position:absolute;inset:0}
#fondo img,#fondo video{width:100%;height:100%;object-fit:cover;display:block}
#difuso{background:radial-gradient(circle at 30% 40%,#16314a 0%,#0a1422 55%,#05080d 100%);transition:opacity 1s}
#difuso img{position:absolute;inset:-80px;width:calc(100% + 160px);height:calc(100% + 160px);object-fit:cover;filter:blur(60px) brightness(.45) saturate(1.3);opacity:0;transition:opacity 1.2s}
#sombra{background:linear-gradient(90deg,rgba(0,0,0,.55) 0%,rgba(0,0,0,.15) 60%,rgba(0,0,0,.35) 100%)}
#tarjeta{position:absolute;left:180px;right:180px;top:200px;height:600px;display:flex;align-items:center;gap:80px;opacity:0;transform:translateY(24px);transition:opacity .7s ease,transform .7s ease}
#tarjeta.ver{opacity:1;transform:none}
#tarjeta.centro{justify-content:center;text-align:center}
#tapa{flex:0 0 560px;height:560px;border-radius:18px;overflow:hidden;box-shadow:0 30px 80px rgba(0,0,0,.6);background:linear-gradient(135deg,#1f3b57,#0d1826);display:flex;align-items:center;justify-content:center}
#tapa img{width:100%;height:100%;object-fit:cover}
#tapa span{font-size:220px;color:rgba(255,255,255,.25)}
#texto{min-width:0;color:#fff}
#artista{font-size:46px;font-weight:600;letter-spacing:.14em;text-transform:uppercase;color:#7fd3ff;margin-bottom:18px;text-shadow:0 3px 14px rgba(0,0,0,.6)}
#tema{font-size:96px;font-weight:800;line-height:1.06;text-shadow:0 4px 20px rgba(0,0,0,.6);display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
#barra{width:120px;height:8px;border-radius:4px;background:#7fd3ff;margin-top:34px}
#tarjeta.centro #barra{margin-left:auto;margin-right:auto}
</style></head>
<body>
<div id="difuso"></div><div id="fondo"></div><div id="sombra"></div>
<div id="tarjeta"><div id="tapa"></div><div id="texto"><div id="artista"></div><div id="tema"></div><div id="barra"></div></div></div>
<script>
var actual=null, fondoActual=null;
function esc(t){var d=document.createElement('div');d.textContent=t||'';return d.innerHTML}
function ponerFondo(d){
  var clave=d.fondo||'';
  if(clave===fondoActual)return; fondoActual=clave;
  var f=document.getElementById('fondo'); f.innerHTML='';
  if(!clave)return;
  var el;
  if(/\.(mp4|webm|mov|m4v)$/i.test(clave)){el=document.createElement('video');el.muted=true;el.loop=true;el.autoplay=true;el.setAttribute('playsinline','');}
  else el=document.createElement('img');
  el.src=clave+'?v='+(d.fondo_v||''); f.appendChild(el); if(el.play)el.play();
}
function ponerTema(d){
  var t=document.getElementById('tarjeta');
  var clave=[d.token,d.tapa,d.artista,d.tema,d.mostrar_tapa,d.mostrar_texto].join('|');
  if(clave===actual)return; actual=clave;
  t.classList.remove('ver');
  setTimeout(function(){
    var tapa=document.getElementById('tapa'), texto=document.getElementById('texto');
    tapa.style.display=d.mostrar_tapa?'':'none';
    texto.style.display=d.mostrar_texto?'':'none';
    tapa.innerHTML=d.tapa?'<img src="'+esc(d.tapa)+'">':'<span>&#9835;</span>';
    document.getElementById('artista').innerHTML=esc(d.artista);
    document.getElementById('artista').style.display=d.artista?'':'none';
    document.getElementById('tema').innerHTML=esc(d.tema);
    t.classList.toggle('centro',!(d.mostrar_tapa&&d.mostrar_texto));
    var difuso=document.getElementById('difuso');
    difuso.innerHTML=(!d.fondo&&d.tapa)?'<img src="'+esc(d.tapa)+'">':'';
    var img=difuso.querySelector('img'); if(img)img.onload=function(){img.style.opacity=1};
    if(d.mostrar_tapa||d.mostrar_texto)t.classList.add('ver');
  }, actual===null?0:450);
}
function leer(){
  var s=document.createElement('script');
  s.src='musica_data.js?t='+Date.now();
  s.onload=s.onerror=function(){s.remove(); var d=window.TOPOPRO_MUSICA; if(d){ponerFondo(d);ponerTema(d);}};
  document.head.appendChild(s);
}
leer(); setInterval(leer,1000);
</script></body></html>
"""


def escribir(config: dict, tema: dict | None = None, token: str = ""):
    """Escribe la página (si cambió) y los datos que lee."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        actual = PAGE_FILE.read_text(encoding="utf-8")
    except OSError:
        actual = ""
    if actual != PAGE_HTML:
        _atomic_write(PAGE_FILE, PAGE_HTML)
    tema = tema or {}
    fondo = config.get("fondo") or ""
    try:
        fondo_v = int((DATA_DIR / fondo).stat().st_mtime) if fondo else 0
    except OSError:
        fondo, fondo_v = "", 0
    datos = {"token": token, "fondo": fondo, "fondo_v": fondo_v,
             "tapa": tema.get("tapa", "") if config.get("tapa", True) else "",
             "artista": tema.get("artista", ""), "tema": tema.get("tema", ""),
             "mostrar_tapa": bool(config.get("tapa", True)), "mostrar_texto": bool(config.get("texto", True))}
    _atomic_write(DATA_FILE, "window.TOPOPRO_MUSICA=" + json.dumps(datos, ensure_ascii=True) + ";\n")
    return datos


# ------------------------------------------------------------ vMix en otra PC

class _Handler(BaseHTTPRequestHandler):
    """Entrega sólo la página, sus datos, el fondo elegido y las tapas."""

    def do_GET(self):
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path).lstrip("/")
        data = None
        if path in ("musica.html", "musica_data.js") or re.fullmatch(r"fondo_usuario\.\w+|tapas/[0-9a-f]{20}\.jpg", path):
            try:
                data = (DATA_DIR / path).read_bytes()
            except OSError:
                data = None
        if data is None:
            self.send_error(404)
            return
        tipo = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8"}.get(
            os.path.splitext(path)[1].lower()) or mimetypes.guess_type(path)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store" if path.endswith((".js", ".html")) else "max-age=3600")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        pass


_SERVER = None
_SERVER_LOCK = threading.Lock()


def iniciar_servidor() -> int:
    global _SERVER
    with _SERVER_LOCK:
        if _SERVER is not None:
            return _SERVER.server_address[1]
        for puerto in SERVE_PORTS:
            try:
                servidor = ThreadingHTTPServer(("0.0.0.0", puerto), _Handler)
            except OSError:
                continue
            servidor.daemon_threads = True
            threading.Thread(target=servidor.serve_forever, daemon=True, name="musica-fondo").start()
            _SERVER = servidor
            return puerto
    raise OSError("No hay un puerto libre (8780 a 8789) para entregar el fondo a vMix")


def _ip_hacia(host: str) -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sonda:
            sonda.connect((host, 9))   # UDP: no manda nada, sólo elige la interfaz
            return sonda.getsockname()[0]
    except OSError:
        return socket.gethostbyname(socket.gethostname())


def url_para_vmix(vmix_url: str) -> str:
    """Dirección que abre vMix: el archivo si está en esta PC, o por red si está en otra."""
    host = (urllib.parse.urlparse(vmix_url).hostname or "127.0.0.1").lower()
    if host in ("127.0.0.1", "localhost", "::1"):
        return PAGE_FILE.as_uri()
    return f"http://{_ip_hacia(host)}:{iniciar_servidor()}/musica.html"
