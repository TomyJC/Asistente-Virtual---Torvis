#!/bin/sh
# Instala o actualiza Torvis desde esta carpeta. Enseña lo que va a hacer y pregunta antes.
#
#   ./instalar.sh                   instalar, o poner al día tras un «git pull»
#   ./instalar.sh --si              sin preguntas
#   ./instalar.sh --sin-paquetes    sin instalar paquetes del sistema ni Claude Code
#   ./instalar.sh --con moodle      añadir una parte opcional
#   ./instalar.sh --desinstalar     quitar Torvis; tus datos y ajustes se quedan
#
# Solo usa sudo para los paquetes del sistema. Lo demás queda en esta carpeta y en tu
# usuario: src/torvis/instalador.py. Si Torvis viene de un paquete (pacman, apt), su
# comando «torvis» llama a este guion y lo de Python va a ~/.local/share/torvis/entorno.
set -eu
cd "$(dirname "$0")"

error() { echo "Error: $*" >&2; exit 1; }
tiene() { command -v "$1" >/dev/null 2>&1; }

# Un paquete deja aquí su versión; la carpeta es de root y no se escribe en ella.
if [ -f .paquete ]; then
    paquete=$(cat .paquete)
    entorno=${XDG_DATA_HOME:-$HOME/.local/share}/torvis/entorno
else
    paquete=
    entorno=$(pwd)/.venv
fi
anotado=$entorno/torvis-paquete     # versión y partes con que se creó el entorno

# Lo de Python, con las partes que se pidan.
python_al_dia() {
    if [ -n "$paquete" ]; then
        # shellcheck disable=SC2086
        UV_PROJECT_ENVIRONMENT=$entorno uv sync --no-dev --frozen --no-editable --reinstall-package torvis $1 || return 1
        printf '%s\n%s\n' "$paquete" "$1" > "$anotado"
    else
        # --inexact: no quita partes que hayas añadido tú (Moodle, por ejemplo).
        # shellcheck disable=SC2086
        uv sync --no-dev --inexact $1
    fi
}

# Ahí deja uv su instalador, y no todas las terminales lo miran.
tiene uv || PATH="$PATH:$HOME/.local/bin"

# Por SSH o desde otra consola, lo sabe la sesión gráfica.
if [ -z "${XDG_CURRENT_DESKTOP:-}" ]; then
    XDG_CURRENT_DESKTOP=$(systemctl --user show-environment 2>/dev/null | sed -n 's/^XDG_CURRENT_DESKTOP=//p')
    export XDG_CURRENT_DESKTOP
fi

si=no paquetes=si extra=
while [ $# -gt 0 ]; do
    case $1 in
        --si) si=si ;;
        --sin-paquetes) paquetes=no ;;
        --con)
            case ${2:-} in ''|*[!a-z]*) error "di qué parte: --con moodle" ;; esac
            grep -q "^$2 = \[" pyproject.toml || error "no hay ninguna parte llamada $2."
            extra="$extra --extra $2"; shift ;;
        --desinstalar)
            [ -x "$entorno/bin/python" ] || { echo "Torvis no está instalado para tu usuario."; exit 1; }
            "$entorno/bin/python" -m torvis --desinstalar
            [ -z "$paquete" ] || rm -rf "$entorno"
            exit 0 ;;
        --poner-al-dia)
            # Lo llama el servicio antes de arrancar, tras actualizar el paquete.
            [ -n "$paquete" ] && [ -f "$anotado" ] || exit 0
            [ "$(sed -n 1p "$anotado")" != "$paquete" ] || exit 0
            python_al_dia "$(sed -n 2p "$anotado")" || echo "No pude poner al día lo de Python; sigo con la versión anterior."
            exit 0 ;;
        -h|--help) sed -n '2,12s/^# \{0,1\}//p' "$0"; exit 0 ;;
        *) echo "No conozco la opción $1. Mira ./instalar.sh --help" >&2; exit 2 ;;
    esac
    shift
done

pregunta() {
    [ $si = no ] || return 0
    [ -t 0 ] || error "no puedo preguntarte sin una terminal. Usa ./instalar.sh --si"
    printf '%s [S/n] ' "$1"
    read -r respuesta || return 1
    case $respuesta in ''|[sSyY]*) return 0 ;; *) return 1 ;; esac
}

[ "$(uname -s)" = Linux ] || error "Torvis solo funciona en Linux por ahora."
[ "$(id -u)" != 0 ] || error "ejecútalo con tu usuario, sin sudo."
case $(uname -m) in x86_64|aarch64) ;; *) error "no hay versión para $(uname -m)." ;; esac
{ [ -d /run/systemd/system ] && tiene systemctl; } || error "Torvis necesita systemd."

# --- Paquetes del sistema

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

partes="--extra correo --extra huella --extra pantalla$extra"
# Un paquete recuerda las que ya tenías.
if [ -n "$paquete" ] && [ -f "$anotado" ]; then partes="$(sed -n 2p "$anotado")$extra"; fi
# Con Noctalia, la interfaz es su panel; sin él, la ventana de Torvis.
case $partes in *interfaz*) ;; *) tiene noctalia || partes="$partes --extra interfaz" ;; esac
# Para entrar con la cuenta de Claude. Su instalador lo deja en ~/.local/bin, que no todas las terminales miran.
claude=no
if [ $paquetes = si ] && [ ! -x "$HOME/.local/bin/claude" ] && ! tiene claude; then claude=si; fi
gpu=no
if tiene nvidia-smi && nvidia-smi -L 2>/dev/null | grep -q GPU; then gpu=si; fi

if [ -n "$paquete" ]; then
    echo "Preparo Torvis para tu usuario."
else
    echo "Torvis se instalará en esta carpeta: $(pwd)"
    echo "No la muevas ni la borres después: Torvis se ejecuta desde aquí."
fi
echo
echo "Voy a:"
[ -z "$falta" ] || echo "  · instalar paquetes del sistema (te pedirá la contraseña): $falta"
{ tiene uv || [ "$gestor" != apt-get ]; } || echo "  · descargar uv de astral.sh, que instala lo de Python"
echo "  · descargar lo de Python, una voz en español y Whisper, que entiende lo que dices (cerca de 1,5 GB)"
echo "  · crear su configuración y ponerlo en el menú y al iniciar sesión"
[ $escritorio != gnome ] || echo "  · instalar su extensión de GNOME, para que pueda ver la pantalla"
case $escritorio in kde|gnome) echo "  · poner atajos de teclado (Super+Alt+letra), sin tocar los que ya uses" ;; esac
[ $escritorio != otro ] || echo "Aviso: no conozco tu escritorio; Torvis no podrá ver ni controlar la pantalla."
echo
pregunta "¿Seguimos?" || { echo "No he cambiado nada."; exit 0; }
case $partes in *cuda*) gpu=no ;; esac
if [ $gpu = si ]; then
    if pregunta "Tienes una GPU NVIDIA: entenderte irá más rápido con ella. ¿Descargo lo que necesita (más de 1 GB)?"; then
        partes="$partes --extra cuda"
    fi
fi
if [ $claude = si ]; then
    pregunta "¿Instalo también Claude Code, de claude.ai, para usar Torvis con tu cuenta de Claude?" || claude=no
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

python_al_dia "$partes" || error "no se pudo descargar lo de Python. Revisa la conexión y repite."

# Su instalador oficial, solo para tu usuario. Si falla, no para: Torvis lo instala al entrar con Claude.
if [ $claude = si ]; then
    guion=$(mktemp)
    if tiene curl && tiene bash && curl -fsSL https://claude.ai/install.sh -o "$guion" && bash "$guion" \
            && [ -x "$HOME/.local/bin/claude" ]; then
        :
    else
        echo "Aviso: Claude Code no se instaló. Torvis lo instalará cuando entres con tu cuenta de Claude."
    fi
    rm -f "$guion"
fi

exec "$entorno/bin/python" -m torvis --instalar
