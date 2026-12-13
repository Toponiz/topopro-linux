# TopoPro para Linux

TopoPro Engine y la suite (Playout, Schedule, Titles, Break, Director, Core) en un servidor Linux sin
pantalla, manejados desde el navegador. Sirve para una mini PC en el estudio o para un servidor en la nube.

## Instalar o actualizar (un comando)

En Debian 12 / 13 o Ubuntu 24.04 (x86_64), con un usuario que tenga `sudo`:

```sh
curl -fsSL https://raw.githubusercontent.com/Toponiz/topopro-linux/main/instalar.sh | sudo sh
```

Variantes (las variables van después de `sudo`):

| Para qué | Comando |
|---|---|
| Servidor en internet (paneles sólo por túnel SSH) | `... \| sudo TOPOPRO_NUBE=1 sh` |
| Poner la hora del canal | `... \| sudo TOPOPRO_ZONA=America/Argentina/Buenos_Aires sh` |
| Actualizar sólo la suite, sin reiniciar el Engine | `... \| sudo TOPOPRO_SIN_ENGINE=1 sh` |

Volver a correrlo actualiza: conserva la programación, la configuración y las contraseñas.
Al terminar muestra las direcciones y las contraseñas iniciales:

- Portal de la suite: `http://IP-DEL-SERVIDOR:8120/` (usuario `admin`)
- Panel del Engine: `http://IP-DEL-SERVIDOR:8100/` (usuario `admin`)

## Más información

- [LEEME_SUITE_LINUX.txt](LEEME_SUITE_LINUX.txt): la suite, la nube, señales en vivo con TopoPro SRT.
- [LEEME_ENGINE_LINUX.txt](LEEME_ENGINE_LINUX.txt): el Engine, formatos y rendimiento.
