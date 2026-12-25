#!/bin/sh
# Instala Torvis @VERSION@ en Linux con una línea:  curl -fsSL …/instalar.sh | sh
# Descarga el paquete de tu distribución (o el código, si no lo hay), comprueba que es el de esta
# versión y sigue con el instalador de siempre, que enseña lo que hará y pregunta.
# Lo crea scripts/paquetes.py web, con las sumas dentro. Opciones: sh -s -- --si
set -eu

error() { echo "Error: $*" >&2; exit 1; }
tiene() { command -v "$1" >/dev/null 2>&1; }

descarga() {        # archivo, suma
    echo "Descargo $1…"
    curl -fL --progress-bar "$base/$1" -o "$temporal/$1" || error "no pude descargar $1. Revisa la conexión."
    [ "$(sha256sum "$temporal/$1" | cut -d' ' -f1)" = "$2" ] || error "$1 no es el esperado: no lo uso."
}

# Dentro de «curl | sh» la entrada es este guion: las preguntas se leen de la terminal.
sigue() {
    rm -rf "$temporal"
    if [ -t 0 ]; then exec "$@"; fi
    if (: </dev/tty) 2>/dev/null; then exec "$@" </dev/tty; fi
    exec "$@" </dev/null
}

# Todo en una función: si la descarga se corta a medias, no se ejecuta nada.
principal() {
    base=${TORVIS_DESCARGAS:-@BASE@}
    [ "$(uname -s)" = Linux ] || error "esto es para Linux. En Windows, abre el instalador .exe."
    [ "$(id -u)" != 0 ] || error "ejecútalo con tu usuario, sin sudo."
    { tiene curl && tiene sha256sum && tiene tar; } || error "faltan curl, sha256sum o tar."
    temporal=$(mktemp -d)
    trap 'rm -rf "$temporal"' EXIT
    chmod 755 "$temporal"       # apt lee el paquete con otro usuario

    if tiene pacman || tiene apt-get; then
        tiene sudo || error "falta sudo."
        if tiene pacman; then
            descarga "@PACMAN@" "@SUMA_PACMAN@"
            echo "Instalo el paquete (te pedirá la contraseña)."
            sudo pacman -U --noconfirm "$temporal/@PACMAN@" || error "no se pudo instalar el paquete."
        else
            descarga "@DEB@" "@SUMA_DEB@"
            echo "Instalo el paquete (te pedirá la contraseña)."
            sudo apt-get update
            sudo apt-get install -y "$temporal/@DEB@" || error "no se pudo instalar el paquete."
        fi
        sigue torvis --instalar "$@"
    fi

    descarga "@CODIGO@" "@SUMA_CODIGO@"
    carpeta=${XDG_DATA_HOME:-$HOME/.local/share}/torvis-programa
    mkdir -p "$carpeta"
    # Fuera el código anterior, para no mezclar versiones; lo de Python (.venv) se aprovecha.
    rm -rf "$carpeta/src"
    tar xzf "$temporal/@CODIGO@" -C "$carpeta" --no-same-owner || error "no se pudo abrir la descarga."
    sigue "$carpeta/instalar.sh" "$@"
}

principal "$@"
