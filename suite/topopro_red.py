"""Rutas de red para que vMix (u OBS) en OTRA PC encuentre los archivos.

ruta_red("D:\\Videos\\a.mp4") -> "\\\\192.168.1.34\\D\\Videos\\a.mp4" si la carpeta
(o una que la contiene) está compartida en esta PC. Si no hay ninguna
carpeta compartida que la contenga, devuelve la ruta tal cual.
Sólo se usan las compartidas normales (las de administración C$, E$... no,
porque desde otra PC piden usuario administrador)."""
import os
import socket
import threading
import time

_CACHE_S = 30
_lock = threading.Lock()
_cache = {"t": 0.0, "shares": [], "ip": ""}


def _leer_compartidas():
    """[(ruta_local_normalizada_minúsculas, nombre_compartida)], la más larga primero."""
    shares = []
    try:
        import winreg
        clave = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Services\LanmanServer\Shares")
    except Exception:
        return shares
    try:
        i = 0
        while True:
            try:
                nombre, valor, _tipo = winreg.EnumValue(clave, i)
            except OSError:
                break
            i += 1
            if not nombre or nombre.endswith("$"):
                continue
            lineas = valor if isinstance(valor, (list, tuple)) else str(valor).split("\0")
            ruta = next((l[5:] for l in lineas if str(l).lower().startswith("path=")), "")
            if ruta:
                shares.append((os.path.normcase(os.path.normpath(ruta)), nombre, os.path.normpath(ruta)))
    finally:
        winreg.CloseKey(clave)
    shares.sort(key=lambda s: len(s[0]), reverse=True)
    return shares


def ip_local():
    """IP de esta PC en la red (la de la placa con salida). No manda nada."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
        finally:
            s.close()
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith(("127.", "169.254.")):
                return ip
    except Exception:
        pass
    return ""


def _datos():
    with _lock:
        if time.time() - _cache["t"] > _CACHE_S:
            _cache["shares"] = _leer_compartidas()
            _cache["ip"] = ip_local()
            _cache["t"] = time.time()
        return _cache["shares"], _cache["ip"]


def ruta_red(ruta):
    """Ruta local de un disco (D:\\...) -> \\\\IP\\compartida\\...; lo demás, igual."""
    ruta = str(ruta or "").strip().strip('"')
    if not ruta or ruta.startswith("\\\\") or len(ruta) < 2 or ruta[1] != ":":
        return ruta
    ruta = os.path.normpath(ruta)
    shares, ip = _datos()
    if not ip:
        return ruta
    comparar = os.path.normcase(ruta)
    for base, nombre, _original in shares:
        if comparar == base or comparar.startswith(base.rstrip("\\") + "\\"):
            resto = ruta[len(base.rstrip("\\")):].lstrip("\\")
            return f"\\\\{ip}\\{nombre}" + (f"\\{resto}" if resto else "")
    return ruta


def _es_esta_pc(host):
    host = str(host or "").strip().lower()
    if host in ("", "127.0.0.1", "localhost", "::1", ".") or host.startswith("127."):
        return True
    try:
        if host == socket.gethostname().lower():
            return True
    except Exception:
        pass
    return host == _datos()[1]


def ruta_local(ruta):
    """\\\\IP-de-esta-PC\\compartida\\... -> D:\\...; lo demás, igual."""
    ruta = str(ruta or "").strip().strip('"')
    if not ruta.startswith("\\\\"):
        return ruta
    partes = ruta[2:].split("\\", 2)
    if len(partes) < 2 or not _es_esta_pc(partes[0]):
        return ruta
    shares, _ip = _datos()
    for _base, nombre, original in shares:
        if nombre.lower() == partes[1].lower():
            resto = partes[2] if len(partes) > 2 else ""
            return os.path.join(original, resto) if resto else original
    return ruta


def es_local(url):
    """¿El mezclador (vMix, Engine, puente de OBS) de esta dirección corre en esta PC?"""
    from urllib.parse import urlparse
    texto = str(url or "").strip()
    if "://" not in texto:
        texto = "http://" + texto
    try:
        return _es_esta_pc(urlparse(texto).hostname)
    except Exception:
        return True


def ruta_para(ruta, url):
    """La ruta que entiende el mezclador de esa dirección: en esta PC, la del disco
    (D:\\carpeta\\...); en otra PC, la de red (\\\\IP\\compartida\\...)."""
    return ruta_local(ruta) if es_local(url) else ruta_red(ruta)
