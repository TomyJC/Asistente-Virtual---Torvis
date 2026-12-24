"""La extensión de Torvis en el navegador del usuario: instalarla y hablar con ella.

El navegador arranca torvis.navegador_host (mensajería nativa: un proceso hijo
suyo, sin puertos) y ese proceso escucha en un socket del usuario. El conector
(navegador_mcp.py) le pide leer o tocar la pestaña que el usuario tiene
delante. Vale para las dos familias: Firefox (Zen, LibreWolf…) y Chrome
(Chromium, Brave, Edge, Vivaldi…).

Solo biblioteca estándar: navegador_host lo importa en cada arranque del navegador.
"""
import base64
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path

from . import canal, escritorio, sistema

HOST = "torvis.navegador"
FIREFOX_ID = "navegador@torvis"
MAX_REPLY = 8 * 1024 * 1024
# Carpeta de configuración de cada navegador de la familia de Chrome.
CHROME_FAMILY = {"google-chrome": "Chrome", "google-chrome-beta": "Chrome", "chromium": "Chromium",
                 "BraveSoftware/Brave-Browser": "Brave", "microsoft-edge": "Edge", "vivaldi": "Vivaldi",
                 "opera": "Opera"}
FIREFOX_FAMILY = {"zen": "Zen", "firefox": "Firefox", "librewolf": "LibreWolf", "floorp": "Floorp",
                  "waterfox": "Waterfox"}


# Sus programas. Los de Flatpak y Snap no: su aislamiento no deja hablar con Torvis.
FIREFOX_PROGRAMS = {"zen-browser": "Zen", "zen": "Zen", "firefox": "Firefox", "librewolf": "LibreWolf",
                    "floorp": "Floorp", "waterfox": "Waterfox"}


class BrowserError(Exception):
    pass


def source():
    return Path(__file__).with_name("extension")


def data_dir():
    return sistema.data_home() / "torvis"


def config_home():
    return sistema.config_home()


def launcher():
    """El programa que arranca el navegador. Si existe, la extensión está preparada."""
    return data_dir() / ("navegador-host.cmd" if sistema.WINDOWS else "navegador-host")


# Windows no mira carpetas: el navegador busca el manifiesto en el registro, en
# HKCU\Software\<navegador>\NativeMessagingHosts\torvis.navegador.
WINDOWS_CHROME = ("Google\\Chrome", "Chromium", "Microsoft\\Edge", "BraveSoftware\\Brave-Browser")
WINDOWS_FIREFOX = "Mozilla"
WINDOWS_FIREFOX_PROGRAMS = ("Mozilla Firefox\\firefox.exe",)


def socket_dir():
    base = os.environ.get("XDG_RUNTIME_DIR")
    return Path(base) / "torvis" / "navegador" if base else data_dir() / "navegador"


def chrome_id():
    """El identificador que Chrome calcula de la clave pública del manifiesto."""
    key = json.loads((source() / "manifest.json").read_text(encoding="utf-8"))["key"]
    digest = hashlib.sha256(base64.b64decode(key)).hexdigest()[:32]
    return "".join(chr(ord("a") + int(c, 16)) for c in digest)


def firefox_folder():
    """Donde la familia de Firefox busca los programas nativos. Crear ~/.mozilla
    sin que exista haría que un Firefox nuevo dejase de ver su perfil, que
    desde hace poco vive en ~/.config/mozilla."""
    old, new = Path.home() / ".mozilla", config_home() / "mozilla"
    return old if old.is_dir() or not new.is_dir() else new


# Vivaldi y Opera (Chromium) leen la clave de Chrome: comprobado en este equipo.
# Con uno de ellos instalado, la clave de Chrome se escribe aunque no haya Chrome.
WINDOWS_CHROME_READERS = ("Vivaldi", "Opera Software")


def _installed(family):
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"Software\\{family}"))
        return True
    except OSError:
        return False


def windows_registrations():
    """(clave del registro, archivo del manifiesto) de cada navegador. Los de
    Chrome solo si ya tienen su carpeta, como en Linux; Firefox siempre."""
    files = {"firefox": data_dir() / "navegador-firefox.json", "chrome": data_dir() / "navegador-chrome.json"}
    out = [(f"Software\\{WINDOWS_FIREFOX}\\NativeMessagingHosts\\{HOST}", files["firefox"])]
    readers = any(_installed(family) for family in WINDOWS_CHROME_READERS)
    for family in WINDOWS_CHROME:
        if not (_installed(family) or (readers and family == "Google\\Chrome")):
            continue
        out.append((f"Software\\{family}\\NativeMessagingHosts\\{HOST}", files["chrome"]))
    return out


def manifests():
    """(archivo, contenido) de cada navegador que hay en el equipo."""
    common = {"name": HOST, "description": "Torvis", "path": str(launcher()), "type": "stdio"}
    if sistema.WINDOWS:
        files = {"firefox": data_dir() / "navegador-firefox.json", "chrome": data_dir() / "navegador-chrome.json"}
        return [(files["firefox"], {**common, "allowed_extensions": [FIREFOX_ID]}),
                (files["chrome"], {**common, "allowed_origins": [f"chrome-extension://{chrome_id()}/"]})]
    out = [(firefox_folder() / "native-messaging-hosts" / f"{HOST}.json",
            {**common, "allowed_extensions": [FIREFOX_ID]})]
    for folder in CHROME_FAMILY:
        if (config_home() / folder).is_dir():
            out.append((config_home() / folder / "NativeMessagingHosts" / f"{HOST}.json",
                        {**common, "allowed_origins": [f"chrome-extension://{chrome_id()}/"]}))
    return out


def firefox_manifest():
    """El manifiesto sin las claves que solo entiende Chrome."""
    manifest = json.loads((source() / "manifest.json").read_text(encoding="utf-8"))
    return {key: value for key, value in manifest.items() if key not in ("key", "minimum_chrome_version")}


def signed():
    """La copia que firmó Mozilla (se instala una vez y se queda), si es de
    esta misma versión. Al cambiar la extensión hay que firmar otra: mientras
    tanto, None, y se carga a mano."""
    package = Path(__file__).with_name("navegador-firmada.xpi")
    try:
        with zipfile.ZipFile(package) as file:
            # Windows guarda los archivos con CRLF al bajarlos de git: mismo código, otros finales de línea.
            same = json.loads(file.read("manifest.json")) == firefox_manifest() and all(
                file.read(f.name).replace(b"\r\n", b"\n") == f.read_bytes().replace(b"\r\n", b"\n")
                for f in source().iterdir() if f.is_file() and f.name != "manifest.json")
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None
    return package if same else None


def firefox():
    """(programa, nombre) del navegador de la familia de Firefox: el
    predeterminado si lo es, o el primero que haya."""
    found = [(path, name) for program, name in FIREFOX_PROGRAMS.items() if (path := shutil.which(program))]
    if sistema.WINDOWS:
        for base in ("ProgramFiles", "ProgramFiles(x86)"):
            for relative in WINDOWS_FIREFOX_PROGRAMS:
                program = Path(os.environ.get(base, "")) / relative
                if os.environ.get(base) and program.is_file():
                    found.append((str(program), "Firefox"))
    if len({name for _, name in found}) > 1 and shutil.which("xdg-settings"):
        try:
            default = subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True,
                                     timeout=2, check=False).stdout.lower()
        except (OSError, subprocess.TimeoutExpired, UnicodeError):
            default = ""
        found.sort(key=lambda item: item[1].lower() not in default)
    return found[0] if found else None


def add_to_firefox():
    """Abre la extensión firmada en el navegador, que pregunta si añadirla."""
    _, package = install()
    browser = firefox()
    if browser is None:
        raise BrowserError("No encuentro Firefox, Zen ni otro navegador de su familia. "
                           f"Si lo tienes, abre con él este archivo: {package}")
    if signed() is None:
        raise BrowserError("Esta versión de la extensión aún no está firmada: hay que cargarla a mano.")
    subprocess.Popen(escritorio.aparte([browser[0], "--new-tab", str(package)]), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **sistema.apart())
    return browser[1]


def pack(package):
    """El .xpi de la familia de Firefox: el que se carga y el que se envía a
    Mozilla para firmar. Sin las claves del manifiesto que solo entiende Chrome."""
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as out:
        for file in sorted(source().iterdir()):
            if file.name == "manifest.json":
                out.writestr(file.name, json.dumps(firefox_manifest(), indent=2, ensure_ascii=False) + "\n")
            elif file.is_file():
                out.write(file, file.name)


def install():
    """Copia la extensión a la carpeta de datos y la presenta a los navegadores.
    Devuelve la carpeta (familia de Chrome) y el archivo .xpi (familia de Firefox)."""
    folder, package = data_dir() / "extension", data_dir() / "torvis-navegador.xpi"
    folder.mkdir(parents=True, exist_ok=True)
    for file in source().iterdir():
        if file.is_file():
            shutil.copyfile(file, folder / file.name)
    if original := signed():
        shutil.copyfile(original, package)
    else:
        pack(package)
    import shlex
    if sistema.WINDOWS:
        # cmd.exe lee un .cmd con la página de códigos de la consola, no en UTF-8: con una tilde en el
        # nombre de usuario («José»), la ruta de Python no se encontraría.
        text = f'@echo off\n"{sys.executable}" -m torvis.navegador_host %*\n'
        try:
            launcher().write_bytes(text.encode("oem"))
        except UnicodeEncodeError:      # un carácter que esa página no tiene: como antes
            launcher().write_bytes(text.encode("utf-8"))
    else:
        launcher().write_text("#!/bin/sh\n# Lo arranca el navegador para hablar con Torvis.\n"
                              f"exec {shlex.quote(sys.executable)} -m torvis.navegador_host\n", encoding="utf-8")
        launcher().chmod(0o700)
    for path, content in manifests():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
    if sistema.WINDOWS:
        for key, file in windows_registrations():
            set_registration(key, file)
    return folder, package


def set_registration(key, file):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as handle:
        winreg.SetValueEx(handle, "", 0, winreg.REG_SZ, str(file))


def remove_registration(key):
    import winreg
    with contextlib.suppress(OSError):
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


def uninstall():
    if sistema.WINDOWS:
        for key, _ in windows_registrations():
            remove_registration(key)
    for path, _ in manifests():
        path.unlink(missing_ok=True)
    launcher().unlink(missing_ok=True)
    (data_dir() / "torvis-navegador.xpi").unlink(missing_ok=True)
    shutil.rmtree(data_dir() / "extension", ignore_errors=True)


def installed():
    return launcher().is_file()


def installed_version():
    """La versión de la copia que carga el navegador (familia de Chrome), o None."""
    try:
        return json.loads((data_dir() / "extension" / "manifest.json").read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        return None


def refresh():
    """Si la extensión está instalada y Torvis trae otra versión, actualiza la copia que
    carga el navegador; la extensión se recarga sola cuando el puente se lo dice. True si
    cambió algo."""
    if not installed():
        return False
    folder = data_dir() / "extension"
    changed = False
    for file in source().iterdir():
        if not file.is_file():
            continue
        target = folder / file.name
        try:
            if target.is_file() and target.read_bytes() == file.read_bytes():
                continue
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, target)
            changed = True
        except OSError:
            continue
    return changed


# --- Hablar con la extensión ----------------------------------------------------------

def ask(path, op, timeout=30, **data):
    """Una petición a la extensión de un navegador y su respuesta."""
    try:
        link = canal.connect(path, timeout)
    except OSError:
        raise BrowserError("El navegador no está conectado con Torvis.") from None
    with link:
        try:
            link.sendall(json.dumps({"id": uuid.uuid4().hex, "op": op, **data}).encode() + b"\n")
            received = bytearray()
            while not received.endswith(b"\n"):
                chunk = link.recv(65536)
                if not chunk:
                    raise BrowserError("La extensión cerró la conexión.")
                received += chunk
                if len(received) > MAX_REPLY:
                    raise BrowserError("La página es demasiado grande.")
        except TimeoutError:
            raise BrowserError("El navegador tardó demasiado en contestar.") from None
        except OSError:
            raise BrowserError("El navegador no está conectado con Torvis.") from None
    reply = json.loads(received)
    if reply.get("error"):
        raise BrowserError(str(reply["error"])[:500])
    return reply.get("datos") or {}


def sockets():
    try:
        return sorted(socket_dir().glob("*.sock"))
    except OSError:
        return []


def active():
    """El navegador que el usuario usó último, si hay varios abiertos."""
    found = []
    reason = None
    for path in sockets():
        try:
            found.append((ask(path, "estado", timeout=3).get("foco") or 0, str(path)))
        except BrowserError as exc:
            reason = reason or exc
    if found:
        return max(found)[1]
    detail = f" ({reason})" if reason else ""
    raise BrowserError(f"La extensión de Torvis no está conectada{detail}. El usuario la instala en Ajustes → "
                       "Integraciones → Navegador; mientras tanto, usa la pantalla.")


def status():
    """Para el panel: si está preparada y si algún navegador contesta ahora."""
    connected = False
    if installed():
        try:
            connected = bool(active())
        except BrowserError:
            pass
    browser = firefox()
    return {"firmada": signed() is not None, "firefox": browser[1] if browser else "", "preparada": installed(),
            "conectada": connected, "carpeta": str(data_dir() / "extension"),
            "archivo": str(data_dir() / "torvis-navegador.xpi")}
