#!/usr/bin/env python3
"""Crea en dist/ los paquetes de Torvis para pacman, apt y Windows.

    python3 scripts/paquetes.py          pacman y apt (el de pacman necesita makepkg)
    python3 scripts/paquetes.py deb      solo el de Debian y Ubuntu
    python3 scripts/paquetes.py exe      el instalador de Windows (necesita makensis 3, de NSIS)
    python3 scripts/paquetes.py web      los de Linux, el código y el guion para «curl … | sh»

Solo entra lo que está en git: nada local, ni claves ni modelos. Los
paquetes llevan el código; lo de Python y las voces se descargan al
prepararlo para cada usuario (instalar.sh; en Windows, el propio instalador).
"""
import hashlib
import io
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARTS = ROOT / "scripts" / "paquete"
PROGRAM = "usr/share/torvis"
DOWNLOADS = "https://github.com/TomyJC/Asistente-Virtual---Torvis/releases/download/v"
# El instalador de Windows lleva uv dentro: siempre el mismo, comprobado por su suma.
UV_VERSION = "0.14.0"
UV_SHA256 = "4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f"
UV_URL = f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/uv-x86_64-pc-windows-msvc.zip"
WINDOWS_PYTHON = "3.12"
WINDOWS_PARTS = ("correo", "huella", "interfaz", "pantalla", "moodle")      # las mismas que instalar.ps1
WINDOWS_SIZE = 1_500_000        # KB que ocupa instalado, sin la GPU
DEB_DEPENDS = ("ca-certificates, curl, git, libnotify-bin, libportaudio2, pulseaudio-utils, systemd, "
               "tesseract-ocr, tesseract-ocr-spa")
DEB_RECOMMENDS = "gstreamer1.0-pipewire, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good, gstreamer1.0-tools"


def version(root=ROOT):
    return re.search(r'__version__ = "([^"]+)"', (root / "src/torvis/__init__.py").read_text())[1]


def tracked(root=ROOT):
    names = subprocess.run(["git", "ls-files", "-z", "--", "src", "pyproject.toml", "uv.lock", "instalar.sh",
                            "README.md", "LICENSE"],
                           cwd=root, capture_output=True, text=True, check=True).stdout.split("\0")
    return sorted(name for name in names if name)


def contents(root=ROOT):
    """Ruta en el sistema → (contenido, modo)."""
    files = {}
    for name in tracked(root):
        path = root / name
        files[f"{PROGRAM}/{name}"] = path.read_bytes(), 0o755 if path.stat().st_mode & 0o100 else 0o644
    digest = hashlib.sha256()
    for name, (data, _mode) in files.items():
        digest.update(name.encode() + b"\0" + data)
    # instalar.sh lo compara para saber si el entorno de Python está al día.
    files[f"{PROGRAM}/.paquete"] = f"{version(root)}-{digest.hexdigest()[:12]}\n".encode(), 0o644
    files["usr/bin/torvis"] = (PARTS / "torvis").read_bytes(), 0o755
    return files


def tarball(files, mode, prefix=""):
    """Un tar con todo a nombre de root."""
    out, now = io.BytesIO(), int(time.time())
    with tarfile.open(fileobj=out, mode=mode, format=tarfile.GNU_FORMAT) as tar:
        folders = sorted({str(p) for name in files for p in Path(name).parents if str(p) != "."})
        for name in [*folders, *files]:
            info = tarfile.TarInfo(prefix + name)
            info.uname = info.gname = "root"
            info.mtime = now
            if name in files:
                data, info.mode = files[name]
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            else:
                info.type, info.mode = tarfile.DIRTYPE, 0o755
                tar.addfile(info)
    return out.getvalue()


def control(files, number):
    size = sum(len(data) for data, _ in files.values()) // 1024
    notices = (PARTS / "avisos.sh").read_text()
    text = f"""Package: torvis
Version: {number.replace("-", "~")}
Section: utils
Priority: optional
Architecture: all
Maintainer: TomyJC <TomyJC@users.noreply.github.com>
Installed-Size: {size}
Depends: {DEB_DEPENDS}
Recommends: {DEB_RECOMMENDS}
Homepage: https://github.com/TomyJC/Asistente-Virtual---Torvis
Description: Asistente de voz en español para el escritorio
 Oye tus órdenes, las cumple con la IA que elijas y contesta hablando.
"""
    head = "#!/bin/sh\nset -e\n" + notices
    # $2 es la versión anterior: vacío si es nuevo.
    after = head + 'if [ "$1" = configure ]; then if [ -z "$2" ]; then post_install; else post_upgrade; fi; fi\n'
    gone = head + 'if [ "$1" = remove ]; then post_remove; fi\n'
    return {"control": (text.encode(), 0o644), "postinst": (after.encode(), 0o755), "postrm": (gone.encode(), 0o755)}


def ar(members):
    out = b"!<arch>\n"
    for name, data in members:
        out += f"{name:<16}{int(time.time()):<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n".encode() + data
        out += b"\n" * (len(data) % 2)
    return out


def deb(files, number, folder):
    path = folder / f"torvis_{number}_all.deb"
    path.write_bytes(ar([("debian-binary", b"2.0\n"),
                         ("control.tar.xz", tarball(control(files, number), "w:xz", "./")),
                         ("data.tar.xz", tarball(files, "w:xz", "./"))]))
    return path


def pacman(files, number, folder):
    number = number.replace("-", "")        # 2.2.0beta.1 va antes que 2.2.0, y «-» no se admite
    if not shutil.which("makepkg"):
        raise SystemExit("El paquete de pacman se crea en Arch: falta makepkg.")
    source = tarball(files, "w:gz")
    with tempfile.TemporaryDirectory() as temp:
        build = Path(temp)
        (build / f"torvis-{number}.tar.gz").write_bytes(source)
        shutil.copy(PARTS / "avisos.sh", build)
        text = (PARTS / "PKGBUILD").read_text()
        (build / "PKGBUILD").write_text(text.replace("@VERSION@", number)
                                        .replace("@SUMA@", hashlib.sha256(source).hexdigest()))
        # --nodeps: crear el paquete no necesita lo que Torvis usa al funcionar.
        subprocess.run(["makepkg", "--force", "--nodeps"], cwd=build, check=True,
                       env={"PATH": "/usr/bin", "HOME": temp, "PKGDEST": temp, "PKGEXT": ".pkg.tar.zst"})
        built = next(build.glob("*.pkg.tar.zst"))
        return Path(shutil.copy(built, folder / built.name))


def find_nsis():
    found = shutil.which("makensis") or shutil.which("makensis", path=r"C:\Program Files (x86)\NSIS")
    if not found:
        raise SystemExit("Para crear el instalador de Windows falta makensis: el paquete «nsis» de Debian, Ubuntu "
                         "y Fedora, el del AUR, o https://nsis.sourceforge.io en Windows.")
    return found


def windows_uv(folder, fetch=urllib.request.urlopen):
    """uv.exe, descargado una vez en dist/ y comprobado siempre."""
    package = folder / f"uv-{UV_VERSION}-windows.zip"
    data = package.read_bytes() if package.is_file() else None
    if data is None or hashlib.sha256(data).hexdigest() != UV_SHA256:
        with fetch(UV_URL, timeout=120) as reply:
            data = reply.read()
        if hashlib.sha256(data).hexdigest() != UV_SHA256:
            raise SystemExit("El uv descargado no es el esperado: no lo uso.")
        package.write_bytes(data)
    with zipfile.ZipFile(io.BytesIO(data)) as file:
        return file.read("uv.exe")


def windows_files(root=ROOT):
    """Lo que lleva el instalador: ruta en «programa» → contenido."""
    return {name: (root / name).read_bytes() for name in tracked(root) if name != "instalar.sh"}


def exe(_files, number, folder):
    nsis, target = find_nsis(), folder / f"Torvis-{number}.exe"
    with tempfile.TemporaryDirectory() as temp:
        program, uv = Path(temp) / "programa", Path(temp) / "uv.exe"
        for name, data in windows_files().items():
            (program / name).parent.mkdir(parents=True, exist_ok=True)
            (program / name).write_bytes(data)
        uv.write_bytes(windows_uv(folder))
        values = {"VERSION": number, "NUMERO": number.split("-")[0] + ".0", "SALIDA": target,
                  "PROGRAMA": program, "UV": uv, "ICONO": PARTS / "torvis.ico",
                  "LADO": PARTS / "torvis-lado.bmp",
                  "PYTHON": WINDOWS_PYTHON, "TAMANO": WINDOWS_SIZE,
                  "PARTES": " ".join(f"--extra {part}" for part in WINDOWS_PARTS)}
        subprocess.run([nsis, "-V2", "-WX", "-INPUTCHARSET", "UTF8", *(f"-D{k}={v}" for k, v in values.items()),
                        str(PARTS / "torvis.nsi")], check=True)
    return target


def code(files, number, folder):
    """El código tal cual, para las distribuciones sin paquete: se ejecuta desde su carpeta."""
    path = folder / f"torvis-{number}.tar.gz"
    path.write_bytes(tarball({name.removeprefix(PROGRAM + "/"): value for name, value in files.items()
                              if name.startswith(PROGRAM + "/") and not name.endswith("/.paquete")}, "w:gz"))
    return path


def web(files, number, folder, makers=(pacman, deb, code)):
    """instalar.sh para «curl … | sh»: sabe la suma de lo que descarga, así que se publican juntos."""
    text = (PARTS / "web.sh").read_text(encoding="utf-8")
    values = {"VERSION": number, "BASE": DOWNLOADS + number}
    for name, make in zip(("PACMAN", "DEB", "CODIGO"), makers, strict=True):
        path = make(files, number, folder)
        values[name], values["SUMA_" + name] = path.name, hashlib.sha256(path.read_bytes()).hexdigest()
    for name, value in values.items():
        text = text.replace(f"@{name}@", value)
    path = folder / "instalar.sh"
    path.write_text(text, encoding="utf-8")
    return path


def main(kinds):
    makers = {"deb": deb, "pacman": pacman, "exe": exe, "web": web}
    if set(kinds) - set(makers):
        raise SystemExit("Uso: paquetes.py [deb] [pacman] [exe] [web]")
    folder = ROOT / "dist"
    folder.mkdir(exist_ok=True)
    files, number = contents(), version()
    for kind in kinds or ("deb", "pacman"):
        print(makers[kind](files, number, folder))


if __name__ == "__main__":
    main(sys.argv[1:])
