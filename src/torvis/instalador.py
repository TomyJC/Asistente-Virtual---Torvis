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
import threading
from contextlib import contextmanager
from pathlib import Path

from . import atajos, catalogo_estado, config, escritorio, menu_web, service, sistema, voces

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
        if exc.__cause__:
            echo(f"Motivo: {exc.__cause__}")      # para instalacion.log: es lo que hace falta para ayudar
        raise InstallError(f"No pude descargar la voz: {exc} Repite la instalación.") from None


@contextmanager
def counting(echo, folder, every=20):
    """Mientras dura una descarga larga, cuánto va: así se ve que no se colgó."""
    def size():
        total = 0
        for file in Path(folder).rglob("*"):
            try:
                total += file.stat().st_size if file.is_file() and not file.is_symlink() else 0
            except OSError:
                pass        # se renombra al terminar
        return total

    def work():
        while not done.wait(every):
            echo(f"  … {(size() - before) // 1_000_000} MB")
    done, before = threading.Event(), size()
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()


def models_folder():
    from huggingface_hub import constants
    return constants.HF_HUB_CACHE


def ensure_whisper(echo, download=None, cuda=None):
    """El modelo que entiende lo que dices, el mismo que elegirá al arrancar.
    Si no, lo bajaría entonces, sin que se viera, antes de abrir la ventana."""
    from . import cli
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")       # en Windows, un párrafo que no ayuda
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
            with counting(echo, models_folder()):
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


# --- Windows: sin systemd ni menús de Linux. El comando, el menú Inicio y el
# arranque con la sesión se ponen en la cuenta del usuario, sin administrador.

CMD_MARK = "rem torvis-instalador"


def windows_command_path():
    return Path.home() / ".local" / "bin" / "torvis.cmd"


def windows_menu_path():
    base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Torvis.lnk"


def windows_icon():
    """El logo como .ico, que es lo que admite un acceso directo. None si no se pudo hacer."""
    path = sistema.data_home() / "torvis" / "torvis.ico"
    try:
        from PIL import Image
        path.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(service.robot_source() / "torvis-logo.png") as logo:
            logo.save(path, sizes=[(size, size) for size in (16, 24, 32, 48, 64, 128, 256)])
    except (ImportError, OSError, ValueError):
        return None
    return path


def make_shortcut(path, target, arguments, workdir, run=subprocess.run, icon=None):
    """Un acceso directo con el COM de Windows (WScript.Shell). Los valores van
    en variables de entorno: así ninguna ruta con comillas o espacios rompe el guion."""
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:TORVIS_LNK); "
              "$s.TargetPath = $env:TORVIS_TARGET; $s.Arguments = $env:TORVIS_ARGS; "
              "$s.WorkingDirectory = $env:TORVIS_DIR; $s.Description = 'Torvis'; "
              "if ($env:TORVIS_ICON) { $s.IconLocation = $env:TORVIS_ICON }; $s.Save()")
    path.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "TORVIS_LNK": str(path), "TORVIS_TARGET": str(target),
           "TORVIS_ARGS": arguments, "TORVIS_DIR": str(workdir), "TORVIS_ICON": str(icon or "")}
    run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], env=env, check=True,
        capture_output=True, timeout=60)


def add_to_user_path(folder):
    """Añade la carpeta al PATH del usuario (no al del sistema). True si la añadió."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        try:
            current, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            current, kind = "", winreg.REG_EXPAND_SZ
        parts = [part for part in current.split(";") if part]
        if folder.rstrip("\\").lower() in {part.rstrip("\\").lower() for part in parts}:
            return False
        winreg.SetValueEx(key, "Path", 0, kind, ";".join([*parts, folder]))
    return True


def ensure_windows_command(echo, target=None):
    """«torvis» en la terminal: un .cmd en ~/.local/bin que llama al torvis.exe
    de este entorno. Si ya hay un «torvis» que no es nuestro, no se toca."""
    cmd = windows_command_path()
    target = Path(target or Path(sys.executable).with_name("torvis.exe"))
    if cmd.exists() and CMD_MARK not in cmd.read_text(errors="replace", encoding="utf-8"):
        echo(f"Aviso: {cmd} ya existe y no es de Torvis; no lo toco.")
        return
    cmd.parent.mkdir(parents=True, exist_ok=True)
    cmd.write_bytes(sistema.batch(f'@echo off\n{CMD_MARK}\n"{target}" %*\n'))
    if add_to_user_path(str(cmd.parent)):
        echo("Añadí la carpeta de «torvis» a tu PATH. Abre una terminal nueva para usarlo.")


def install_windows(echo, pending, environ=None):
    """Lo que hace install() en Windows. Devuelve lo que queda por hacer."""
    from . import navegador
    if service.packaged() and service.close_running():
        echo("Cerré el Torvis que estaba abierto.")
    ensure_voice(echo)
    ensure_config(echo)
    ensure_whisper(echo)
    ensure_windows_command(echo)
    try:
        front, *arguments = service.windows_front("--interfaz")
        make_shortcut(windows_menu_path(), front, subprocess.list2cmdline(arguments), Path.home(),
                      icon=windows_icon())
    except (OSError, subprocess.SubprocessError) as exc:
        echo(f"Aviso: no pude poner Torvis en el menú Inicio ({exc}).")
    try:
        service.start_with_windows(True)
    except OSError as exc:
        echo(f"Aviso: no pude hacer que Torvis arranque con la sesión ({exc}).")
        pending.append("Para que arranque con la sesión, vuelve a ejecutar el instalador.")
    if navegador.installed():
        try:
            navegador.install()     # el puente apunta al Python de esta copia
        except OSError as exc:
            echo(f"Aviso: no pude poner al día la extensión del navegador ({exc}).")
    if not sistema.git_bash(environ):
        pending.append("Instala Git para Windows (https://git-scm.com/download/win): Claude lo usa para "
                       "ejecutar órdenes.")
    return pending


def uninstall_windows(echo):
    """Quita el menú, el comando y el arranque con la sesión. Tus datos se quedan."""
    try:
        windows_menu_path().unlink(missing_ok=True)
    except OSError as exc:
        echo(f"Aviso: no pude quitar el acceso del menú Inicio ({exc}).")
    cmd = windows_command_path()
    if cmd.is_file() and CMD_MARK in cmd.read_text(errors="replace", encoding="utf-8"):
        cmd.unlink()
    service.start_with_windows(False)
    if service.packaged():      # el programa se borra después: el navegador no debe buscarlo
        from . import navegador
        navegador.uninstall()
    whisper = Path(models_folder())
    echo("Torvis ya no está en el menú Inicio ni arranca con la sesión.\n"
         "Se quedan, por si vuelves:\n"
         f"  {config.config_path().parent}  tus ajustes\n"
         f"  {voces.folder()}  tus voces y datos\n"
         f"  {catalogo_estado.state_dir()}  tu historial\n"
         + (f"  {whisper}  Whisper, lo que más ocupa (unos 500 MB o más)\n" if whisper.is_dir() else "") +
         "y las cuentas y claves guardadas en tu llavero.")


def install(echo=print, desktop=None, ctl=systemctl, noctalia=None):
    """Todos los pasos. Devuelve lo que le queda por hacer al usuario."""
    if sistema.WINDOWS:
        return install_windows(echo, [])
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
    elif first and atajos.by_hand(desktop):
        pending.append("Si quieres atajos de teclado, «torvis --atajos» te da las líneas para este escritorio.")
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
    if sistema.WINDOWS:
        return uninstall_windows(echo)
    ctl("disable", "--now", service.UNIT_NAME)
    atajos.uninstall()
    menu_web.undo()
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
