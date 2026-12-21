"""Lo que hace instalar.sh cuando ya está el entorno de Python, y cómo deshacerlo.

Se puede repetir: cada paso deja lo que ya estuviera bien. Nada necesita
administrador, y no se sobrescribe un archivo que no sea de Torvis.
"""
import importlib.util
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from . import atajos, catalogo_estado, config, escritorio, service, voces

VOICE = "es_ES-sharvard-medium"
SIZES = {"small": "unos 500 MB", "medium": "unos 1,5 GB"}


class InstallError(Exception):
    """Un fallo que impide que Torvis funcione."""


def link_path():
    return Path.home() / ".local" / "bin" / "torvis"


def ensure_voice(echo):
    if any(v["estado"] == "instalada" for v in voces.catalog()):
        return
    echo("Descargo la voz (77 MB)…")
    try:
        voces.download(VOICE)
    except voces.VoiceError as exc:
        raise InstallError(f"No pude descargar la voz: {exc} Repite la instalación.") from None


def ensure_whisper(echo, download=None, cuda=None):
    """El modelo que entiende lo que dices, el mismo que elegirá al arrancar.
    Si no, lo bajaría entonces, sin que se viera, antes de abrir la ventana."""
    from . import cli
    values, _ = config.read_file(config.config_path())
    name, device = values.get("whisper_model", "auto"), values.get("whisper_device", "auto")
    if cuda is None:
        cuda = importlib.util.find_spec("nvidia") is not None
    name = cli.whisper_model(name, "cuda" if device != "cpu" and cuda else "cpu")
    if download is None:
        from faster_whisper import download_model as download
    try:
        try:
            download(name, local_files_only=True)
        except Exception:
            echo(f"Descargo Whisper, que entiende lo que dices ({SIZES.get(name, 'puede tardar')})…")
            download(name)
    except Exception as exc:
        echo(f"Aviso: no pude descargar Whisper ({type(exc).__name__}). Torvis lo intentará al arrancar.")


def ensure_config(echo):
    if not config.config_path().exists():
        echo(f"Configuración creada en {config.write_template()}.")


def ensure_link(echo, target=None):
    """El comando «torvis» en ~/.local/bin. Un paquete ya trae el suyo, y un
    enlace nuestro anterior lo taparía."""
    if service.packaged():
        if _ours(link_path()):
            link_path().unlink()
        return
    link, target = link_path(), Path(target or Path(sys.executable).with_name("torvis"))
    if link.is_symlink() and os.readlink(link) == str(target):
        pass
    elif link.exists() and not _ours(link):
        echo(f"Aviso: {link} ya existe y no es de Torvis; no lo toco. El comando está en {target}.")
        return
    else:
        link.parent.mkdir(parents=True, exist_ok=True)
        link.unlink(missing_ok=True)
        link.symlink_to(target)
    if str(link.parent) not in os.environ.get("PATH", "").split(os.pathsep):
        echo(f"Para usar el comando «torvis» en la terminal, añade {link.parent} a tu PATH.")


def _ours(link):
    """Un enlace a la carpeta de otra copia de Torvis, o roto."""
    if not link.is_symlink():
        return False
    target = Path(os.readlink(link))
    return target.name == "torvis" and target.parent.name == "bin" and \
        (not target.exists() or (target.parent.parent / "pyvenv.cfg").exists())


def service_args(path=None):
    """Las opciones que ya tenía el servicio (--verbose…), para no perderlas."""
    try:
        text = Path(path or service.unit_path()).read_text(encoding="utf-8", errors="replace")
        line = next(row for row in text.splitlines() if row.startswith("ExecStart="))
        words = shlex.split(line.removeprefix("ExecStart="))
    except (OSError, StopIteration, ValueError):
        return []
    return words[3:] if service.MARKER in text and words[1:3] == ["-m", "torvis"] else []


def systemctl(*args, run=subprocess.run):
    try:
        return run(["systemctl", "--user", *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def install(echo=print, desktop=None, ctl=systemctl, noctalia=None):
    """Todos los pasos. Devuelve lo que le queda por hacer al usuario."""
    desktop = desktop or escritorio.detect()
    noctalia = shutil.which("noctalia") if noctalia is None else noctalia
    pending = []
    first = not service.unit_path().exists()
    ensure_voice(echo)
    ensure_config(echo)
    ensure_whisper(echo)
    ensure_link(echo)
    if noctalia:
        try:
            service.install_noctalia()
            if service.reload_noctalia_plugin() is None:
                pending.append("Activa el panel con: noctalia msg plugins enable " + service.PLUGIN_ID)
        except (service.ServiceError, OSError) as exc:
            echo(f"Aviso: no pude instalar el panel de Noctalia: {exc}")
    else:
        try:
            moved = service.desktop_changed()
            service.install_desktop()
            if moved and not first:
                atajos.refresh(desktop)
        except (service.ServiceError, OSError) as exc:
            echo(f"Aviso: no pude añadir Torvis al menú de aplicaciones: {exc}")
    # Solo la primera vez: después, el usuario pudo quitarlos a propósito.
    shortcuts = atajos.install(desktop) if first else None
    if shortcuts:
        echo("\n".join(atajos.describe(shortcuts)))
    if desktop is escritorio.GNOME:
        try:
            before = service.gnome_extension_files()
            service.install_gnome()
            if not service.enable_gnome():
                pending.append(f"Después de volver a entrar, activa la extensión con: gnome-extensions enable "
                               f"{service.GNOME_UUID}")
            if service.gnome_extension_files() != before:
                pending.insert(0, "Cierra la sesión y vuelve a entrar para que Torvis pueda ver la pantalla.")
        except (service.ServiceError, OSError) as exc:
            echo(f"Aviso: no pude instalar la extensión de GNOME: {exc}")
    try:
        service.install(service_args())
    except (service.ServiceError, OSError) as exc:
        raise InstallError(f"No pude instalar el servicio: {exc}") from None
    if not ctl("enable", service.UNIT_NAME) or not ctl("restart", service.UNIT_NAME):
        pending.append("Arranca Torvis con: systemctl --user enable --now torvis")
    return pending


def uninstall(echo=print, ctl=systemctl):
    """Quita lo que puso install(). Los datos, los ajustes y las claves se quedan."""
    ctl("disable", "--now", service.UNIT_NAME)
    atajos.uninstall()
    unit, entry, link = service.unit_path(), service.desktop_path(), link_path()
    for path, marker in ((unit, service.MARKER), (entry, service.DESKTOP_MARKER)):
        if path.is_file() and marker in path.read_text(errors="replace", encoding="utf-8"):
            path.unlink()
    if link.is_symlink() and _ours(link):
        link.unlink()
    service.remove_gnome()
    service.remove_noctalia()
    ctl("daemon-reload")
    echo("Torvis ya no está en el menú ni arranca con la sesión.\n"
         "Se quedan, por si vuelves:\n"
         f"  {config.config_path().parent}  tus ajustes\n"
         f"  {voces.folder()}  tus voces y datos\n"
         f"  {catalogo_estado.state_dir()}  tu historial\n"
         + (f"  {Path(__file__).resolve().parents[2]}  el programa\n" if not service.packaged() else "") +
         "y las cuentas y claves guardadas en tu llavero.")
