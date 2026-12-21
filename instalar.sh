#!/bin/sh
# Instala o actualiza Torvis desde esta carpeta. Enseña lo que va a hacer y pregunta antes.
#
#   ./instalar.sh                   instalar, o poner al día tras un «git pull»
#   ./instalar.sh --si              sin preguntas
#   ./instalar.sh --sin-paquetes    sin instalar paquetes del sistema
#   ./instalar.sh --desinstalar     quitar Torvis; tus datos y ajustes se quedan
#
# Solo usa sudo para los paquetes del sistema. Lo demás queda en esta carpeta y en tu
# usuario: src/torvis/instalador.py.
set -eu
cd "$(dirname "$0")"

si=no paquetes=si
for opcion in "$@"; do
    case $opcion in
        --si) si=si ;;
        --sin-paquetes) paquetes=no ;;
        --desinstalar)
            [ -x .venv/bin/python ] || { echo "Torvis no está instalado en esta carpeta."; exit 1; }
            exec .venv/bin/python -m torvis --desinstalar ;;
        -h|--help) sed -n '2,10s/^# \{0,1\}//p' "$0"; exit 0 ;;
        *) echo "No conozco la opción $opcion. Mira ./instalar.sh --help" >&2; exit 2 ;;
    esac
done

error() { echo "Error: $*" >&2; exit 1; }
tiene() { command -v "$1" >/dev/null 2>&1; }

pregunta() {
    [ $si = no ] || return 0
    [ -t 0 ] || error "no puedo preguntarte sin una terminal. Usa ./instalar.sh --si"
    printf '%s [S/n] ' "$1"
    read -r respuesta || return 1
    case $respuesta in ''|[sSyY]*) return 0 ;; *) return 1 ;; esac
}

# Ahí deja uv su instalador, y no todas las terminales lo miran.
tiene uv || PATH="$PATH:$HOME/.local/bin"

[ "$(uname -s)" = Linux ] || error "Torvis solo funciona en Linux por ahora."
[ "$(id -u)" != 0 ] || error "ejecútalo con tu usuario, sin sudo."
case $(uname -m) in x86_64|aarch64) ;; *) error "no hay versión para $(uname -m)." ;; esac
{ [ -d /run/systemd/system ] && tiene systemctl; } || error "Torvis necesita systemd."

# --- Paquetes del sistema

# Por SSH o desde otra consola, lo sabe la sesión gráfica.
if [ -z "${XDG_CURRENT_DESKTOP:-}" ]; then
    XDG_CURRENT_DESKTOP=$(systemctl --user show-environment 2>/dev/null | sed -n 's/^XDG_CURRENT_DESKTOP=//p')
    export XDG_CURRENT_DESKTOP
fi
case ":$XDG_CURRENT_DESKTOP:" in
    *:niri:*) escritorio=niri ;;
    *:KDE:*) escritorio=kde ;;
    *:GNOME:*) escritorio=gnome ;;
    *) escritorio=otro ;;
esac

# Lo que falta de una lista, separado por espacios.
faltan() {
    case $gestor in
        pacman) pacman -T "$@" | tr '\n' ' ' || true ;;
        dnf) for p; do rpm -q --whatprovides "$p" >/dev/null 2>&1 || printf '%s ' "$p"; done ;;
        apt-get) for p; do
                [ "$(dpkg-query -W -f='${db:Status-Status}' "$p" 2>/dev/null)" = installed ] || printf '%s ' "$p"
            done ;;
    esac
}

if tiene pacman; then
    gestor=pacman; instalar="sudo pacman -S --needed"
    lista="git portaudio libnotify libpulse tesseract tesseract-data-spa tesseract-data-eng"
    case $escritorio in
        niri) lista="$lista grim wtype ydotool" ;;
        kde) lista="$lista spectacle" ;;
        gnome) lista="$lista gstreamer gst-plugins-base gst-plugins-good gst-plugin-pipewire" ;;
    esac
    tiene uv || lista="$lista uv"
elif tiene dnf; then
    gestor=dnf; instalar="sudo dnf install"
    lista="git-core portaudio libnotify pulseaudio-utils tesseract tesseract-langpack-spa"
    case $escritorio in
        niri) lista="$lista grim wtype ydotool" ;;
        kde) lista="$lista spectacle" ;;
        gnome) lista="$lista gstreamer1 gstreamer1-plugins-good pipewire-gstreamer" ;;
    esac
    tiene uv || lista="$lista uv"
elif tiene apt-get; then
    gestor=apt-get; instalar="sudo apt-get install"
    lista="git curl ca-certificates libportaudio2 libnotify-bin pulseaudio-utils tesseract-ocr tesseract-ocr-spa"
    case $escritorio in
        niri) lista="$lista grim wtype ydotool" ;;
        kde) lista="$lista kde-spectacle" ;;
        gnome) lista="$lista gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-pipewire" ;;
    esac
else
    gestor=
fi

falta=
if [ $paquetes = si ]; then
    if [ -n "$gestor" ]; then
        # shellcheck disable=SC2086  # la lista se separa a propósito
        falta=$(faltan $lista)
    else
        echo "No conozco el gestor de paquetes de tu sistema. Instala tú PortAudio, libnotify, parec"
        echo "(PulseAudio), git y tesseract con su español, y repite con --sin-paquetes."
        exit 1
    fi
fi

# --- Qué partes de Torvis

partes="--extra correo --extra huella --extra pantalla"
# Con Noctalia, la interfaz es su panel; sin él, la ventana de Torvis.
tiene noctalia || partes="$partes --extra interfaz"
gpu=no
if tiene nvidia-smi && nvidia-smi -L 2>/dev/null | grep -q GPU; then gpu=si; fi

echo "Torvis se instalará en esta carpeta: $(pwd)"
echo "No la muevas ni la borres después: Torvis se ejecuta desde aquí."
echo
echo "Voy a:"
[ -z "$falta" ] || echo "  · instalar paquetes del sistema (te pedirá la contraseña): $falta"
{ tiene uv || [ "$gestor" != apt-get ]; } || echo "  · descargar uv de astral.sh, que instala lo de Python"
echo "  · descargar lo de Python, una voz en español y Whisper, que entiende lo que dices (cerca de 1,5 GB)"
echo "  · crear su configuración y ponerlo en el menú y al iniciar sesión"
[ $escritorio != gnome ] || echo "  · instalar su extensión de GNOME, para que pueda ver la pantalla"
[ $escritorio != otro ] || echo "Aviso: no conozco tu escritorio; Torvis no podrá ver ni controlar la pantalla."
echo
pregunta "¿Seguimos?" || { echo "No he cambiado nada."; exit 0; }
if [ $gpu = si ]; then
    if pregunta "Tienes una GPU NVIDIA: entenderte irá más rápido con ella. ¿Descargo lo que necesita (más de 1 GB)?"; then
        partes="$partes --extra cuda"
    fi
fi

if [ -n "$falta" ]; then
    tiene sudo || error "falta sudo. Instala como administrador: $falta"
    [ $gestor != apt-get ] || sudo apt-get update
    confirmado=
    if [ $gestor = pacman ]; then confirmado=--noconfirm; else confirmado=-y; fi
    # shellcheck disable=SC2086
    $instalar $confirmado $falta || error "no se pudieron instalar los paquetes. Arréglalo y repite; no pasa nada por repetir."
fi

if ! tiene uv; then
    tiene curl || error "falta curl."
    guion=$(mktemp)
    trap 'rm -f "$guion"' EXIT
    curl -LsSf https://astral.sh/uv/install.sh -o "$guion" || error "no pude descargar uv; revisa la conexión."
    UV_NO_MODIFY_PATH=1 sh "$guion" || error "no se pudo instalar uv."
    rm -f "$guion"
    trap - EXIT
fi
tiene uv || error "no encuentro uv después de instalarlo."

# --inexact: no quita partes que hayas añadido tú (Moodle, por ejemplo).
# shellcheck disable=SC2086
uv sync --no-dev --inexact $partes || error "no se pudo descargar lo de Python. Revisa la conexión y repite."

exec .venv/bin/python -m torvis --instalar
