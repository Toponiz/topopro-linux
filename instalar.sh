#!/bin/sh
# Instala o actualiza TopoPro (Engine + suite) en Debian/Ubuntu bajándolo de GitHub. Un solo comando:
#   curl -fsSL https://raw.githubusercontent.com/Toponiz/topopro-linux/main/instalar.sh | sudo sh
# Variantes (las variables van después de sudo):
#   ... | sudo TOPOPRO_NUBE=1 sh          servidor en internet: paneles sólo por túnel SSH
#   ... | sudo TOPOPRO_SIN_ENGINE=1 sh    actualizar sólo la suite, sin reiniciar el Engine
#   ... | sudo TOPOPRO_ZONA=America/Argentina/Buenos_Aires sh   hora del canal (la programación usa la hora local)
set -e
if [ "$(id -u)" != "0" ]; then echo "Correlo con sudo"; exit 1; fi
REPO="${TOPOPRO_REPO:-Toponiz/topopro-linux}"
RAMA="${TOPOPRO_RAMA:-main}"

if ! command -v curl >/dev/null 2>&1 || ! command -v tar >/dev/null 2>&1; then
    apt-get update -q && apt-get install -y -q curl ca-certificates tar
fi
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
echo "== Bajando TopoPro ($REPO, rama $RAMA)"
curl -fsSL "https://codeload.github.com/$REPO/tar.gz/refs/heads/$RAMA" | tar -xz -C "$TMP" --strip-components=1
sh "$TMP/instalar_suite_debian.sh" </dev/null
