#!/bin/sh
# Conecta en el servidor un disco o carpeta compartida de una PC con Windows (donde están los videos),
# para que Schedule, Playout y el Engine los usen directo por la red, sin copiarlos.
#   D:\Peliculas\x.mp4  (compartido como "D")  →  /srv/topopro/medios/pc/D/Peliculas/x.mp4
# Se corre como root y pregunta los datos:
#   wget -qO /tmp/conectar-disco.sh https://raw.githubusercontent.com/Toponiz/topopro-linux/main/linux/conectar-disco.sh && sh /tmp/conectar-disco.sh
# Volver a correrlo cambia los datos (otra IP, otra contraseña). La conexión se rehace sola al reiniciar.
set -e
if [ "$(id -u)" != "0" ]; then echo "Correlo como root (su -)"; exit 1; fi
BASE=/srv/topopro/medios/pc
CRED=/etc/topopro-red

printf "IP de la PC con los videos [192.168.1.34]: "; read PC; PC="${PC:-192.168.1.34}"
printf "Nombre del compartido (en Windows: Propiedades > Compartir) [D]: "; read RECURSOS; RECURSOS="${RECURSOS:-D}"
printf "Usuario de Windows (o el correo de la cuenta Microsoft): "; read U
printf "Contraseña de Windows (no se ve al escribir): "; stty -echo; read P; stty echo; echo
if [ -z "$U" ] || [ -z "$P" ]; then echo "Faltan el usuario o la contraseña."; exit 1; fi

if ! command -v mount.cifs >/dev/null 2>&1; then
    echo "== Instalando cifs-utils"
    apt-get install -y -q cifs-utils </dev/null >/dev/null
fi
umask 077
printf 'username=%s\npassword=%s\n' "$U" "$P" > "$CRED"
unset P
OPC="ro,vers=3.0,credentials=$CRED,uid=topopro,gid=topopro,file_mode=0644,dir_mode=0755,iocharset=utf8,_netdev,nofail,x-systemd.automount"
umask 022
cp /etc/fstab /etc/fstab.antes-topopro
for R in $RECURSOS; do
    DESTINO="$BASE/$R"
    mkdir -p "$DESTINO"
    umount "$DESTINO" 2>/dev/null || true
    # Se saca la línea vieja de ese destino (si se corre de nuevo con otra IP) y se pone la nueva.
    grep -v " $DESTINO cifs " /etc/fstab > /etc/fstab.nuevo || true
    echo "//$PC/$R $DESTINO cifs $OPC 0 0" >> /etc/fstab.nuevo
    mv /etc/fstab.nuevo /etc/fstab
done
systemctl daemon-reload
systemctl restart remote-fs.target
sleep 1
for R in $RECURSOS; do
    DESTINO="$BASE/$R"
    echo
    if ls "$DESTINO" >/dev/null 2>&1 && [ -n "$(ls -A "$DESTINO" 2>/dev/null)" ]; then
        echo "OK: //$PC/$R conectado en $DESTINO"
        ls "$DESTINO" | head -15
    else
        echo "NO se pudo conectar //$PC/$R. Lo que dijo el sistema:"
        dmesg 2>/dev/null | grep -i cifs | tail -3 || true
        echo "  - error(13) / Permission denied: usuario o contraseña de Windows equivocados."
        echo "  - error(2) / No such file: el compartido no se llama \"$R\" (mirá el nombre en Windows)."
        echo "  - Host is down / timed out: la IP no es esa o el firewall de Windows lo bloquea."
    fi
done
