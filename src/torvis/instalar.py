"""Instala lo que necesita un paquete del catálogo, solo en la carpeta de
Torvis ($XDG_DATA_HOME/torvis), sin sudo y sin tocar el sistema.

- Node.js: el del sistema si llega a la versión mínima del paquete; si no, la
  versión fijada aquí, bajada de nodejs.org y comprobada con su SHA-256.
- El servidor: un clon de git en el commit fijado en catalogo.py (git
  comprueba el contenido por su hash), `npm ci --ignore-scripts` sobre su
  package-lock.json (que fija y comprueba cada dependencia), la compilación y
  `npm prune --omit=dev`. Nada de @latest ni de scripts de instalación.

Se instala en una carpeta temporal y se mueve a su sitio solo si todo salió
bien: una instalación a medias nunca se usa.
"""
import hashlib
import os
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from . import catalogo, lanzador, sistema

# Node.js 26.13.1 LTS (10 de noviembre de 2026). Hashes de
# https://nodejs.org/dist/v26.13.1/SHASUMS256.txt.
NODE_VERSION = "26.13.1"
NODE_SHA256 = {
    "x64": "5c063e46bab0fbc1c17cc445d7ff129cbdcd0471be6ed83b6ab864f8143bc864",
    "arm64": "89e1853138db51e8b82d3e98ba9c0d3f2956a28e5e55ea1b7e12d25aae92d5dd",
}
NODE_URL = "https://nodejs.org/dist/v{version}/node-v{version}-linux-{arch}.tar.xz"
# En Windows, su .zip: el de Linux también se descargaba (con su hash, que coincide) y Windows no lo ejecuta.
NODE_SHA256_WINDOWS = {
    "x64": "e2edda75bfb089654705cf65a13b58933bfd5f57148e8ebda916f58a2474f1f7",
    "arm64": "181ebe431b90787113a9e4fc80d38ce86d37888a353a0386de44d2872e48cb97",
}
NODE_URL_WINDOWS = "https://nodejs.org/dist/v{version}/node-v{version}-win-{arch}.zip"
NODE_MB = 30


class InstallError(RuntimeError):
    pass


def version_tuple(text):
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(n) for n in match.groups()) if match else None


def node_version(path):
    try:
        result = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10)
    except OSError:
        return None
    return version_tuple(result.stdout) if result.returncode == 0 else None


def node_in(folder):
    """Dónde está node en una carpeta de Node: en Windows, node.exe arriba; en Linux, bin/node."""
    return folder / "node.exe" if sistema.WINDOWS else folder / "bin" / "node"


def own_node(environ=None):
    """El Node que instala Torvis, si está."""
    path = node_in(lanzador.data_dir(environ) / "runtime" / f"node-v{NODE_VERSION}")
    return str(path) if path.is_file() else None


def find_node(minimum, environ=None):
    """Un Node que llegue a la versión mínima: el del sistema o el de Torvis."""
    environ = os.environ if environ is None else environ
    wanted = version_tuple(minimum)
    for path in (shutil.which("node", path=environ.get("PATH")), own_node(environ)):
        version = node_version(path) if path else None
        if version and version >= wanted:
            return path
    return None


def npm_command(node):
    """npm del mismo Node: el que viene en su carpeta, ejecutado con ese node."""
    here = Path(node).resolve().parent
    for cli in (here.parent / "lib" / "node_modules" / "npm" / "bin" / "npm-cli.js",       # Linux
                here / "node_modules" / "npm" / "bin" / "npm-cli.js"):                      # Windows
        if cli.is_file():
            return [node, str(cli)]
    npm = shutil.which("npm")
    if not npm:
        raise InstallError("Falta npm junto a Node.")
    return [npm]


def node_arch(machine=None):
    machine = (machine or platform.machine()).lower()
    return {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(machine)


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url, target):
    with urllib.request.urlopen(url, timeout=60) as response, open(target, "wb") as out:
        shutil.copyfileobj(response, out)


def install_node(environ=None, fetch=download, machine=None):
    """Baja Node fijado, comprueba su SHA-256 y lo deja en runtime/."""
    arch = node_arch(machine)
    windows = sistema.WINDOWS
    hashes, url = (NODE_SHA256_WINDOWS, NODE_URL_WINDOWS) if windows else (NODE_SHA256, NODE_URL)
    if arch not in hashes:
        raise InstallError(f"Torvis no trae Node para la arquitectura «{machine or platform.machine()}».")
    runtime = lanzador.data_dir(environ) / "runtime"
    final = runtime / f"node-v{NODE_VERSION}"
    if node_in(final).is_file():
        return str(node_in(final))
    runtime.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=runtime, prefix=".node-") as temp:
        archive = Path(temp) / ("node.zip" if windows else "node.tar.xz")
        fetch(url.format(version=NODE_VERSION, arch=arch), archive)
        if sha256(archive) != hashes[arch]:
            raise InstallError("La descarga de Node no coincide con su SHA-256: no la instalo.")
        if windows:
            with zipfile.ZipFile(archive) as packed:
                for member in packed.namelist():     # nada fuera de la carpeta
                    if member.startswith(("/", "\\")) or ".." in Path(member).parts:
                        raise InstallError("El archivo de Node no tiene la forma esperada.")
                packed.extractall(temp)
            top = Path(temp) / f"node-v{NODE_VERSION}-win-{arch}"
        else:
            with tarfile.open(archive) as tar:
                tar.extractall(temp, filter="data")
            top = Path(temp) / f"node-v{NODE_VERSION}-linux-{arch}"
        if not node_in(top).is_file():
            raise InstallError("El archivo de Node no tiene la forma esperada.")
        shutil.rmtree(final, ignore_errors=True)       # otra copia que no sirve aquí (la de Linux en Windows)
        top.rename(final)
    return str(node_in(final))


def package_dir(package, environ=None):
    return lanzador.data_dir(environ) / "paquetes" / package.id / package.origen.commit


def installed(package, environ=None):
    origin = package.origen
    return isinstance(origin, catalogo.Npm) and (package_dir(package, environ) / origin.entrada).is_file()


def run(command, cwd=None, env=None, timeout=900):
    try:
        result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise InstallError(f"No se pudo ejecutar {Path(command[0]).name}: {type(exc).__name__}.") from None
    if result.returncode:
        detail = (result.stderr or result.stdout).strip().splitlines()
        shown = " ".join([Path(command[0]).name, *command[1:3]])
        raise InstallError(f"Falló «{shown}»" + (f": {detail[-1][:200]}" if detail else "."))
    return result.stdout


def install_package(package, node, environ=None):
    """Clona el servidor en su commit, instala sus dependencias fijadas, lo
    compila y quita lo de desarrollo. Devuelve la carpeta instalada."""
    origin = package.origen
    final = package_dir(package, environ)
    if installed(package, environ):
        return final
    git = shutil.which("git")
    if not git:
        raise InstallError("Para instalar el servidor hace falta git.")
    final.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PATH": str(Path(node).parent) + os.pathsep + os.environ.get("PATH", ""),
           "npm_config_update_notifier": "false", "npm_config_fund": "false", "npm_config_audit": "false"}
    npm = npm_command(node)
    with tempfile.TemporaryDirectory(dir=final.parent, prefix=".instalando-") as temp:
        source = Path(temp) / "src"
        run([git, "clone", "--quiet", "--no-checkout", origin.repositorio, str(source)], env=env)
        run([git, "-c", "advice.detachedHead=false", "checkout", "--quiet", "--detach", origin.commit],
            cwd=source, env=env)
        if run([git, "rev-parse", "HEAD"], cwd=source, env=env).strip() != origin.commit:
            raise InstallError("git no dejó el servidor en el commit fijado.")
        run([*npm, "ci", "--ignore-scripts"], cwd=source, env=env)
        run([node, "node_modules/typescript/bin/tsc"], cwd=source, env=env)
        if not (source / origin.entrada).is_file():
            raise InstallError("La compilación no generó el servidor.")
        run([*npm, "prune", "--omit=dev", "--ignore-scripts"], cwd=source, env=env)
        shutil.rmtree(source / ".git", ignore_errors=True)
        source.rename(final)
    return final


def remove(package, environ=None):
    """Borra el servidor instalado y, si ningún otro paquete lo usa, el Node de Torvis."""
    shutil.rmtree(lanzador.data_dir(environ) / "paquetes" / package.id, ignore_errors=True)
    others = [p for p in catalogo.PAQUETES.values()
              if p.id != package.id and isinstance(p.origen, catalogo.Npm) and installed(p, environ)]
    if not others:
        shutil.rmtree(lanzador.data_dir(environ) / "runtime" / f"node-v{NODE_VERSION}", ignore_errors=True)
