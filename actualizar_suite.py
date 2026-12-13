"""Copia a suite/ el código de la suite (Playout, Break, Schedule, Titles, Core, Director, OBS Bridge,
Espejo) desde la carpeta donde se desarrolla en Windows. Correlo cada vez que cambie algo allá:

    python "E:\\TopoPro Server\\actualizar_suite.py"
    python "E:\\TopoPro Server\\actualizar_suite.py" --origen "D:\\otra\\carpeta"

Copia sólo los módulos que usan esos programas (sigue los import desde cada uno), más assets/.
El código no se modifica: lo que es de Windows lo resuelve la capa de linux/ (ver LEEME_SUITE_LINUX.txt).
"""
from __future__ import annotations

import argparse
import ast
import shutil
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
ORIGEN = Path(r"E:\TopoPro Diseño test Schedule")
DESTINO = AQUI / "suite"

# Programas que arrancan solos o que abre otro programa (Playout abre Director, Core, OBS Bridge y Espejo).
ENTRADAS = ["TopoPro_Playout", "TopoPro_Break", "topopro_schedule", "TopoPro_Titles", "core_launcher",
            "topopro_director", "topopro_obs_bridge", "topopro_espejo", "configurar_core", "vincular_android"]
# Los que compilar_todo.py agrega a mano (--hidden-import): pueden cargarse sin un import a la vista.
OCULTOS = ["schedule_generator", "schedule_setup", "schedule_breaks", "topopro_i18n", "subtask_templates",
           "generator_storage", "generator_theme", "topopro_ticker", "topopro_verses", "topopro_watermark",
           "topopro_musica_fondo", "topopro_redundancy", "topopro_multilista"]
CARPETAS = ["assets"]
# TopoPro Flash no va en la versión de Linux: ni sus fotos ni su logo.
SIN_FLASH = ("flash", "topopro_flash.png")


def importados(ruta: Path) -> set[str]:
    arbol = ast.parse(ruta.read_text(encoding="utf-8-sig"), str(ruta))
    nombres = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            nombres |= {a.name.split(".")[0] for a in nodo.names}
        elif isinstance(nodo, ast.ImportFrom) and nodo.module and nodo.level == 0:
            nombres.add(nodo.module.split(".")[0])
    return nombres


def modulos(origen: Path) -> list[str]:
    disponibles = {p.stem for p in origen.glob("*.py")}
    faltan = [m for m in ENTRADAS + OCULTOS if m not in disponibles]
    if faltan:
        raise SystemExit(f"No están en {origen}: {', '.join(faltan)}")
    vistos, pendientes = set(), list(ENTRADAS + OCULTOS)
    while pendientes:
        nombre = pendientes.pop()
        if nombre in vistos or nombre not in disponibles:
            continue
        vistos.add(nombre)
        pendientes.extend(importados(origen / f"{nombre}.py") & disponibles)
    return sorted(vistos)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--origen", type=Path, default=ORIGEN)
    opciones = parser.parse_args()
    origen = opciones.origen.resolve()
    if not origen.is_dir():
        raise SystemExit(f"No existe la carpeta {origen}")
    lista = modulos(origen)
    for nombre in lista:
        compile((origen / f"{nombre}.py").read_text(encoding="utf-8-sig"), nombre, "exec")

    # Se arma en una carpeta aparte y se reemplaza al final: si algo falla, suite/ queda como estaba.
    nueva = DESTINO.with_name("suite.nueva")
    if nueva.exists():
        shutil.rmtree(nueva)
    nueva.mkdir()
    for nombre in lista:
        shutil.copy2(origen / f"{nombre}.py", nueva / f"{nombre}.py")
    for carpeta in CARPETAS:
        if (origen / carpeta).is_dir():
            shutil.copytree(origen / carpeta, nueva / carpeta,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.ico", *SIN_FLASH))
    (nueva / "MODULOS.txt").write_text(
        f"Copiado de {origen}\n" + "".join(f"{n}.py\n" for n in lista), encoding="utf-8")
    if DESTINO.exists():
        shutil.rmtree(DESTINO)
    nueva.rename(DESTINO)
    tamano = sum(p.stat().st_size for p in DESTINO.rglob("*") if p.is_file())
    print(f"Listo: {len(lista)} módulos y {', '.join(CARPETAS)} en {DESTINO} ({tamano / 1024 / 1024:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
