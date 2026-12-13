#!/bin/sh
# TopoPro en un servidor Debian/Ubuntu, sin pantalla, manejado desde el navegador: primero el Engine
# (instalar_engine_debian.sh) y después la suite (Playout, Schedule, Titles, Break, Director, Core).
# Se corre desde esta carpeta:
#   sudo sh instalar_suite_debian.sh
#   sudo TOPOPRO_SIN_ENGINE=1 sh instalar_suite_debian.sh      (sólo la suite, sin tocar el Engine)
#   sudo TOPOPRO_NUBE=1 sh instalar_suite_debian.sh            (servidor en internet: el portal y el panel del
#                                                               Engine sólo se abren por un túnel SSH)
# Volvé a correrlo para actualizar: conserva la programación, la configuración y las contraseñas.
set -e
if [ "$(id -u)" != "0" ]; then echo "Correlo con sudo"; exit 1; fi
ORIGEN="$(cd "$(dirname "$0")" && pwd)"
DESTINO=/opt/topopro
DATOS=/var/lib/topopro
MEDIOS=/srv/topopro
APPS="playout schedule titles break director core"

if [ ! -f "$ORIGEN/suite/TopoPro_Playout.py" ]; then
    echo "Falta la carpeta suite/: en Windows corré antes  python actualizar_suite.py"; exit 1
fi

# El Engine va en la misma máquina: Playout le manda la ruta de cada video y él la abre en este disco.
if [ "${TOPOPRO_SIN_ENGINE:-0}" != "1" ] && [ -f "$ORIGEN/instalar_engine_debian.sh" ]; then
    echo "================ TopoPro Engine ================"
    sh "$ORIGEN/instalar_engine_debian.sh"
    echo "================ TopoPro Suite ================="
fi

echo "== Paquetes del sistema"
apt-get update -q
apt-get install -y -q python3 python3-venv python3-pip python3-tk tk ffmpeg curl \
    tigervnc-standalone-server openbox novnc \
    fonts-dejavu-core fonts-liberation2 fonts-noto-color-emoji \
    libgl1 libegl1 libgl1-mesa-dri libgbm1 libglib2.0-0 libnss3 libdbus-1-3 libfontconfig1 \
    libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
    libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libxcomposite1 \
    libxdamage1 libxrandr2 libxtst6 libxshmfence1 libxkbfile1
apt-get install -y -q libasound2t64 2>/dev/null || apt-get install -y -q libasound2
# polkit: deja que el portal inicie/detenga los programas sin ser root (Debian 12: polkitd; antes: policykit-1).
apt-get install -y -q polkitd 2>/dev/null || apt-get install -y -q policykit-1 || true
if [ ! -f /usr/share/novnc/core/rfb.js ]; then
    echo "AVISO: no encontré /usr/share/novnc/core/rfb.js (paquete novnc): las pantallas no se van a ver en el portal."
fi

echo "== Usuario del servicio"
if ! id topopro >/dev/null 2>&1; then
    useradd --system --home-dir "$DATOS" --shell /usr/sbin/nologin topopro
fi
usermod -a -G video topopro
mkdir -p "$DATOS" "$MEDIOS/medios"
chown topopro:topopro "$DATOS"
chmod 750 "$DATOS"
# Carpeta para los videos de la programación: el grupo topopro escribe (subilos con WinSCP a /srv/topopro/medios).
# El Engine (usuario topopro-engine) tiene que poder leerlos para ponerlos al aire.
chown topopro:topopro "$MEDIOS" "$MEDIOS/medios"
chmod 2775 "$MEDIOS" "$MEDIOS/medios"
if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != "root" ]; then
    usermod -a -G topopro "$SUDO_USER"
fi
# TopoPro Nube (desde la PC del estudio, por SSH con el usuario de arriba): deja los videos que salen pronto
# en medios/estudio y la programación en programaciones/. Las dos carpetas las escribe el grupo topopro.
mkdir -p "$MEDIOS/medios/estudio" "$DATOS/TopoPro/programaciones"
chown topopro:topopro "$MEDIOS/medios/estudio" "$DATOS/TopoPro" "$DATOS/TopoPro/programaciones"
chmod 2775 "$MEDIOS/medios/estudio" "$DATOS/TopoPro/programaciones"
chmod 755 "$DATOS/TopoPro"
# La programación usa la hora local: el servidor tiene que estar en la zona horaria del canal.
if [ -n "${TOPOPRO_ZONA:-}" ]; then
    timedatectl set-timezone "$TOPOPRO_ZONA" && echo "Zona horaria: $TOPOPRO_ZONA"
fi
if id topopro-engine >/dev/null 2>&1 && ! id -nG topopro-engine | tr ' ' '\n' | grep -qx topopro; then
    usermod -a -G topopro topopro-engine
    systemctl try-restart topopro-engine || true      # para que tome el grupo nuevo
fi

echo "== Programa en $DESTINO"
mkdir -p "$DESTINO"
rm -rf "$DESTINO/suite.nueva"
cp -r "$ORIGEN/suite" "$DESTINO/suite.nueva"
rm -rf "$DESTINO/suite"
mv "$DESTINO/suite.nueva" "$DESTINO/suite"
rm -rf "$DESTINO/linux"
cp -r "$ORIGEN/linux" "$DESTINO/linux"
# Los programas se buscan entre sí por el nombre del .exe (Playout abre Director, Core, OBS Bridge y Schedule):
# en Linux esos nombres son scripts que arrancan el .py.
crear_exe() {   # nombre.exe script.py
    cat > "$DESTINO/suite/$1" <<FIN
#!/bin/sh
cd "$DESTINO/suite"
exec "$DESTINO/venv/bin/python" "$DESTINO/suite/$2" "\$@"
FIN
}
crear_exe TopoProCore.exe core_launcher.py
crear_exe TopoProDirector.exe topopro_director.py
crear_exe TopoPro_OBS_Bridge.exe topopro_obs_bridge.py
crear_exe TopoPro_Espejo.exe topopro_espejo.py
# Schedule ya corre como servicio con su propia pantalla: el botón de Playout no abre otro.
cat > "$DESTINO/suite/TopoPro_Schedule.exe" <<FIN
#!/bin/sh
if systemctl is-active --quiet topopro-app@schedule.service; then exit 0; fi
cd "$DESTINO/suite"
exec "$DESTINO/venv/bin/python" "$DESTINO/suite/topopro_schedule.py" "\$@"
FIN
find "$DESTINO/suite" "$DESTINO/linux" -name __pycache__ -type d -prune -exec rm -rf {} +
chown -R root:root "$DESTINO/suite" "$DESTINO/linux"
chmod -R u=rwX,go=rX "$DESTINO/suite" "$DESTINO/linux"
chmod 755 "$DESTINO"/suite/*.exe "$DESTINO/linux/topopro-app" "$DESTINO/linux/taskkill" "$DESTINO/linux/topopro-cache"
# Saca los finales de línea de Windows por si la carpeta pasó por un editor de Windows.
sed -i 's/\r$//' "$DESTINO"/linux/topopro-app "$DESTINO"/linux/taskkill "$DESTINO"/linux/topopro-cache "$DESTINO"/linux/*.service

echo "== Python (PySide6, pandas, tkinterdnd2...): la primera vez tarda unos minutos"
# --system-site-packages: tkinter viene del paquete python3-tk del sistema.
if [ ! -x "$DESTINO/venv/bin/python" ]; then python3 -m venv --system-site-packages "$DESTINO/venv"; fi
"$DESTINO/venv/bin/pip" install -q --upgrade pip
"$DESTINO/venv/bin/pip" install -q --upgrade -r "$ORIGEN/linux/requirements-suite.txt"
"$DESTINO/venv/bin/python" -m compileall -q "$DESTINO/suite" "$DESTINO/linux" >/dev/null || true

echo "== Servicios"
if [ ! -f /etc/default/topopro-suite ]; then
    cat > /etc/default/topopro-suite <<'FIN'
# Opciones de TopoPro Suite (después: sudo systemctl restart topopro-portal 'topopro-app@*')
# Tamaño de la pantalla virtual de cada programa (el portal la ajusta a la ventana del navegador).
TOPOPRO_PANTALLA=1600x900
# Portal web: --port 8120 ; --host 127.0.0.1 para que sólo se pueda abrir por Cloudflare Tunnel.
PORTAL_ARGS=""
FIN
fi
if [ "${TOPOPRO_NUBE:-0}" = "1" ]; then
    # En internet sin HTTPS la contraseña viajaría a la vista: los paneles escuchan sólo en esta máquina
    # y se llega a ellos por el túnel de ssh (ver LEEME_SUITE_LINUX.txt, EN LA NUBE).
    # Sólo la línea de opciones: los comentarios del archivo también nombran --host 127.0.0.1.
    if ! grep -q '^PORTAL_ARGS=.*--host 127\.0\.0\.1' /etc/default/topopro-suite; then
        sed -i 's/^PORTAL_ARGS="\(.*\)"/PORTAL_ARGS="\1 --host 127.0.0.1"/' /etc/default/topopro-suite
    fi
    if [ -f /etc/default/topopro-engine ] && ! grep -q '^ENGINE_ARGS=.*--panel-host 127\.0\.0\.1' /etc/default/topopro-engine; then
        sed -i 's/^ENGINE_ARGS="\(.*\)"/ENGINE_ARGS="\1 --panel-host 127.0.0.1"/' /etc/default/topopro-engine
        systemctl try-restart topopro-engine || true
    fi
fi
mkdir -p /etc/polkit-1/rules.d
cat > /etc/polkit-1/rules.d/50-topopro.rules <<'FIN'
// TopoPro: el portal web (usuario topopro) puede iniciar, detener y reiniciar sólo los programas de la suite.
polkit.addRule(function (action, subject) {
    if (action.id == "org.freedesktop.systemd1.manage-units" && subject.user == "topopro") {
        var unit = action.lookup("unit") || "";
        var verb = action.lookup("verb") || "";
        if (unit.indexOf("topopro-app@") == 0 && (verb == "start" || verb == "stop" || verb == "restart")) {
            return polkit.Result.YES;
        }
    }
});
FIN
cp "$DESTINO/linux/topopro-app@.service" /etc/systemd/system/
cp "$DESTINO/linux/topopro-portal.service" /etc/systemd/system/
systemctl daemon-reload
systemctl try-restart polkit >/dev/null 2>&1 || true
systemctl enable topopro-portal >/dev/null
systemctl restart topopro-portal
for app in $APPS; do
    systemctl enable "topopro-app@$app" >/dev/null
    systemctl restart "topopro-app@$app"
done

echo "== Esperando el portal..."
for i in $(seq 1 30); do
    if curl -s -o /dev/null http://127.0.0.1:8120/ 2>/dev/null; then break; fi
    sleep 1
done
sleep 3
IP=$(hostname -I | awk '{print $1}')
echo
for app in engine $APPS portal; do
    unidad="topopro-app@$app"; [ "$app" = portal ] && unidad=topopro-portal; [ "$app" = engine ] && unidad=topopro-engine
    printf '  %-10s %s\n' "$app" "$(systemctl is-active "$unidad" || true)"
done
echo
if grep -q '^PORTAL_ARGS=.*--host 127\.0\.0\.1' /etc/default/topopro-suite; then
    echo "Los paneles sólo se abren por túnel. En tu PC:"
    echo "  ssh -N -L 8120:127.0.0.1:8120 -L 8100:127.0.0.1:8100 ${SUDO_USER:-USUARIO}@IP-PÚBLICA-DEL-SERVIDOR"
    IP=127.0.0.1
fi
echo "Portal de la suite: http://$IP:8120/   (usuario admin)"
if [ -f "$DATOS/portal_clave_inicial.txt" ]; then
    echo "Contraseña inicial del portal (cambiala ahí; después este archivo se borra):"
    cat "$DATOS/portal_clave_inicial.txt"
fi
echo "Panel del Engine:   http://$IP:8100/   (usuario admin)"
if [ -f /var/lib/topopro-engine/panel_clave_inicial.txt ]; then
    echo "Contraseña inicial del Engine (cambiala en Configurar):"
    cat /var/lib/topopro-engine/panel_clave_inicial.txt
fi
echo "Videos: subilos a $MEDIOS/medios (WinSCP) o con TopoPro Nube. Registro: journalctl -u topopro-app@playout -f"
echo "Hora del servidor: $(date '+%H:%M %Z')  (si no es la del canal: sudo timedatectl set-timezone America/Argentina/Buenos_Aires)"
