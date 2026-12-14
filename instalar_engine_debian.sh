#!/bin/sh
# TopoPro Engine sin pantalla para Debian/Ubuntu. Se corre desde esta carpeta:
#   sudo sh instalar_engine_debian.sh
# Vuelve a correrlo para actualizar: conserva la configuración, las entradas y la contraseña.
set -e
if [ "$(id -u)" != "0" ]; then echo "Correlo con sudo"; exit 1; fi
ORIGEN="$(cd "$(dirname "$0")" && pwd)"
DESTINO=/opt/topopro-engine
DATOS=/var/lib/topopro-engine

echo "== Paquetes del sistema"
apt-get update -q
apt-get install -y -q python3 python3-venv python3-pip ffmpeg xvfb xauth curl fonts-dejavu-core \
    libgl1 libegl1 libgl1-mesa-dri libgbm1 libglib2.0-0 libnss3 libdbus-1-3 libfontconfig1 \
    libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
    libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libxcomposite1 \
    libxdamage1 libxrandr2 libxtst6 libxshmfence1 libxkbfile1 v4l-utils
# El nombre de la librería de sonido cambió en Debian 13 (Chromium la pide aunque no suene nada).
apt-get install -y -q libasound2t64 2>/dev/null || apt-get install -y -q libasound2
# Compresión por la placa de video (VAAPI), si hay: Intel nuevo (iHD), Intel hasta 2018 (i965) y AMD (Mesa).
# El motor prueba cuál anda y la elige solo ("Automático" en Configurar).
for driver in intel-media-va-driver i965-va-driver mesa-va-drivers vainfo; do
    apt-get install -y -q "$driver" >/dev/null 2>&1 || true
done

echo "== Usuario del servicio"
if ! id topopro-engine >/dev/null 2>&1; then
    useradd --system --home-dir "$DATOS" --shell /usr/sbin/nologin topopro-engine
fi
usermod -a -G video topopro-engine                       # capturadoras /dev/video*
getent group render >/dev/null && usermod -a -G render topopro-engine   # placa de video, si hay
mkdir -p "$DATOS"
chown topopro-engine:topopro-engine "$DATOS"
chmod 750 "$DATOS"

echo "== Programa en $DESTINO"
mkdir -p "$DESTINO"
cp -r "$ORIGEN/topopro_engine" "$ORIGEN/stingers" "$ORIGEN/publicidades" "$DESTINO/"
cp "$ORIGEN/TopoPro_Engine_Linux.py" "$ORIGEN/topopro_i18n.py" "$DESTINO/"
find "$DESTINO" -name __pycache__ -type d -prune -exec rm -rf {} +
chown -R root:root "$DESTINO"
chmod -R u=rwX,go=rX "$DESTINO"

echo "== Python (PySide6, moderngl, PyAV...): la primera vez tarda unos minutos"
if [ ! -x "$DESTINO/venv/bin/python" ]; then python3 -m venv "$DESTINO/venv"; fi
"$DESTINO/venv/bin/pip" install -q --upgrade pip
"$DESTINO/venv/bin/pip" install -q --upgrade PySide6 moderngl av numpy Pillow openpyxl

# El PyAV de pip trae su propio FFmpeg, sin VAAPI (placa de video Intel/AMD) ni SRT. Con
# TOPOPRO_PYAV=sistema se prueba el de Debian (python3-av, con el FFmpeg del sistema) para decodificar
# en la placa. EN PRUEBA: en una Wyse 5070 decodificaba pero el motor bajaba a 14 fps y sin audio,
# así que de fábrica queda el de pip.
CFG="$DESTINO/venv/pyvenv.cfg"
usar_pyav_pip() {
    sed -i 's/^include-system-site-packages = true/include-system-site-packages = false/' "$CFG"
    "$DESTINO/venv/bin/python" -c "import av" 2>/dev/null || "$DESTINO/venv/bin/pip" install -q av
}
if [ "${TOPOPRO_PYAV:-pip}" = "sistema" ] && ls /dev/dri/renderD* >/dev/null 2>&1; then
    echo "== Placa de video: probando PyAV con el FFmpeg del sistema"
    if apt-get install -y -q python3-av >/dev/null 2>&1 && /usr/bin/python3 "$ORIGEN/linux/probar_pyav_vaapi.py"; then
        "$DESTINO/venv/bin/pip" uninstall -y -q av
        sed -i 's/^include-system-site-packages = false/include-system-site-packages = true/' "$CFG"
        if "$DESTINO/venv/bin/python" "$ORIGEN/linux/probar_pyav_vaapi.py"; then
            echo "   Los videos se van a decodificar en la placa de video"
        else
            echo "   No anduvo dentro del motor: queda el PyAV de siempre"
            usar_pyav_pip
        fi
    else
        echo "   La placa no decodifica con este sistema: queda el PyAV de siempre"
        usar_pyav_pip
    fi
else
    usar_pyav_pip
fi

echo "== Servicio"
if [ ! -f /etc/default/topopro-engine ]; then
    cat > /etc/default/topopro-engine <<'FIN'
# Opciones de TopoPro Engine (después: sudo systemctl restart topopro-engine)
#   --format 480p25|720p25|720p50|1080p25|1080p50...   (en equipos chicos, empezá por 480p25)
#   --panel 8100        puerto del panel web
#   --panel-host 127.0.0.1   el panel solo por Cloudflare Tunnel (no desde la red local)
ENGINE_ARGS="--format 480p25"
FIN
fi
cp "$ORIGEN/topopro-engine.service" /etc/systemd/system/topopro-engine.service
systemctl daemon-reload
systemctl enable topopro-engine >/dev/null
systemctl restart topopro-engine

echo "== Esperando el panel..."
for i in $(seq 1 60); do
    if curl -s -o /dev/null http://127.0.0.1:8100/ 2>/dev/null; then break; fi
    sleep 1
done
IP=$(hostname -I | awk '{print $1}')
echo
if systemctl is-active --quiet topopro-engine; then
    echo "TopoPro Engine está andando. Panel: http://$IP:8100/"
    if [ -f "$DATOS/panel_clave_inicial.txt" ]; then
        echo "Contraseña inicial (cambiala en Configurar; después este archivo se borra):"
        cat "$DATOS/panel_clave_inicial.txt"
    fi
    journalctl -u topopro-engine -n 30 --no-pager | grep -E "Render|Panel|API|ERROR" || true
else
    echo "El servicio no arrancó. Mirá: journalctl -u topopro-engine -n 60 --no-pager"
fi
