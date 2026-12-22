"""Los programas oficiales que Torvis arranca para usar una cuenta.

Torvis baja cada uno de donde lo publica su empresa (npm o, Antigravity, el
almacén de Google) a su propia carpeta: el usuario no instala nada y su sistema
no cambia. La versión y la huella (SHA-512, la que publica la empresa) están
fijadas aquí: con otra versión no se sabe qué herramientas suyas ofrece al
modelo. Al subirla, se repite la comprobación que cuenta cada motor.

De Copilot y Grok solo se usa esta copia. Codex y Antigravity pueden estar ya
en el equipo: entonces sirve esa y no se baja nada.
"""
import base64
import hashlib
import shutil
import subprocess
import tarfile
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import instalar, lanzador, sistema
from ..instalar import InstallError
from ..mcp_oauth import LoginError


@dataclass(frozen=True)
class Program:
    name: str           # «copilot»
    url: str            # {version} y {arch} (o lo que diga words)
    version: str
    digests: dict       # arquitectura → SHA-512 en base64
    members: dict       # archivo del paquete → dónde queda; el primero es el programa
    words: dict = field(default_factory=dict)   # arquitectura → otras palabras de url y members
    raw: bool = False   # la descarga es el programa mismo, no un paquete con archivos dentro


NPM = "https://registry.npmjs.org/"
COPILOT = Program("copilot", NPM + "@github/copilot-linux-{arch}/-/copilot-linux-{arch}-{version}.tgz", "1.0.127", {
    "x64": "tIVn57nZ4k86heU3rcAVV6aB0ze8cPKzhgdBnmQy0VpFQkKxpSoyih/xA2krK7y8c65n3C9i2U8lGVZw1VAuhA==",
    "arm64": "HA69eK5xR9Zxupl2MvvjfIxt7ioYMgOSx+LGARHgZHjmVrxhL0A5JD3xkS+dHcsqTToM4BesNwsIpy2gQAnzYQ=="},
    {"package/copilot": "copilot"})
GROK = Program("grok", NPM + "@xai-official/grok-linux-{arch}/-/grok-linux-{arch}-{version}.tgz", "1.0.112", {
    "x64": "9FQNq6CW/OLjnAho9XJ9ttJpCgkuGuI+1s4vL8topM1tZ9Q3HVnqrEqtGuB4GTeYJfqDoTwD8ZrLsYbUNQl9OQ==",
    "arm64": "lj3UxzzAGOtnpsr0s8ntjgmRzlJjyd5uTSUxQryQVc4YQorvGeAljDjZh68C5BcN6CY3GNDX6WdV5BLdh4ObaA=="},
    {"package/bin/grok.br": "grok"})
# codex-code-mode-host es el que ejecuta aislado el programita desde el que los
# modelos llaman a las herramientas; el resto del paquete (voz, rg…) no se usa.
CODEX = Program("codex", NPM + "@openai/codex/-/codex-{version}-linux-{arch}.tgz", "0.169.0", {
    "x64": "o05NyAOCDygSPRo1yinzxvkRSdmsZyBD9E7mbpmjRanSfM8lypqWtQgEo4XfNkwhuCR2aFu8mlGOsQGFXVbVww==",
    "arm64": "NZ/DaQUpcQmxmqee7Z9uC1rzw3GhSbooawcaTe1LN5Yk+WlinUKGdTXJgClRT/9ogQEEM9TWxYzvxPfj5G/xFg=="},
    {"package/vendor/{cpu}-unknown-linux-musl/bin/codex": "bin/codex",
     "package/vendor/{cpu}-unknown-linux-musl/bin/codex-code-mode-host": "bin/codex-code-mode-host",
     "package/vendor/{cpu}-unknown-linux-musl/codex-package.json": "codex-package.json"},
    {"x64": {"cpu": "x86_64"}, "arm64": {"cpu": "aarch64"}})
ANTIGRAVITY = Program("agy", "https://storage.googleapis.com/antigravity-public/antigravity-cli/"
                      "{version}-6688508300099584/linux-{folder}/cli_linux_{arch}.tar.gz", "1.5.31", {
    "x64": "uaxVGNEXqDoueFqdjoL5I6O5D8K6v0EvzpDTdNgmJ6G0DjtUiWQg5wsssuy92SuoPxSxQAylQ9N32hreNDe7mw==",
    "arm64": "HZNW8BEE9DrYUQCa0K/Sjt+Qn+jj0hdGlxSEGkTjj3iGF0aPpGmQuVpT0+Vrf+NgK3bch4E2QhXd1tSYzRUnuQ=="},
    {"antigravity": "agy"}, {"x64": {"folder": "x64"}, "arm64": {"folder": "arm"}})
# Windows: el mismo programa, en el paquete de Windows de cada empresa. Antigravity es un .exe suelto,
# firmado por Google LLC (se comprueba su firma además de su huella al fijarla).
COPILOT_WINDOWS = Program("copilot", NPM + "@github/copilot-win32-{arch}/-/copilot-win32-{arch}-{version}.tgz",
                          "1.0.127", {
    "x64": "a9AsiqU+qrP99jpmaHydlnyGzob7UEMkU+kR6g+TOMsRJjsBstyWHyjudndc93zjpr1LYKyO7KMFDwdgoofTtQ=="},
    {"package/copilot.exe": "copilot.exe"})
GROK_WINDOWS = Program("grok", NPM + "@xai-official/grok-win32-{arch}/-/grok-win32-{arch}-{version}.tgz", "1.0.112", {
    "x64": "p4Osj3bBGpW5Pr9VQoyZamwcenXMlTQit4mN7szez1LauNRHO9MhiDvDl7e5RPCRVjssgAuxhPK/S5b0rcj65g=="},
    {"package/bin/grok.exe.br": "grok.exe"})
CODEX_WINDOWS = Program("codex", NPM + "@openai/codex/-/codex-{version}-win32-{arch}.tgz", "0.169.0", {
    "x64": "nC+McFU8xRNL9tk3IhxcKdhcyOElwF/HhPO+gzSQCY7yjh3XdzSajX+MYWcHUVHWRHajfwn3/WgJYJK2wS+XWg=="},
    {"package/vendor/x86_64-pc-windows-msvc/bin/codex.exe": "bin/codex.exe",
     "package/vendor/x86_64-pc-windows-msvc/bin/codex-code-mode-host.exe": "bin/codex-code-mode-host.exe",
     "package/vendor/x86_64-pc-windows-msvc/codex-package.json": "codex-package.json"})
ANTIGRAVITY_WINDOWS = Program("agy", "https://storage.googleapis.com/antigravity-public/antigravity-cli/"
                              "{version}-6688508300099584/windows-{folder}/cli_windows_{arch}.exe", "1.5.31", {
    "x64": "OQjGFdIHyt5aEZ2UyR39AN5+IwE//6X8eJKRGZHeD+miS9SwpooZH98MxRDUTrA9/R3dgBlz7mK8UhiYZ4KmXw=="},
    {"cli_windows_x64.exe": "agy.exe"}, {"x64": {"folder": "x64"}}, raw=True)
# Grok viene comprimido con brotli, que Python no trae: lo abre Node.
UNPACK = ("const fs=require('fs'),z=require('zlib');"
          "fs.writeFileSync(process.argv[2],z.brotliDecompressSync(fs.readFileSync(process.argv[1])))")
if sistema.WINDOWS:
    COPILOT, GROK, CODEX, ANTIGRAVITY = COPILOT_WINDOWS, GROK_WINDOWS, CODEX_WINDOWS, ANTIGRAVITY_WINDOWS


STALE = 3600


def folder_of(program, environ=None):
    return lanzador.data_dir(environ) / "programas" / f"{program.name}-{program.version}"


def path_of(program, environ=None):
    return folder_of(program, environ) / next(iter(program.members.values()))


def installed(program, environ=None):
    path = path_of(program, environ)
    return str(path) if path.is_file() else None


def install(program, environ=None, fetch=instalar.download, machine=None):
    """Lo baja, comprueba su huella y lo deja en su sitio. Devuelve su ruta."""
    ready = installed(program, environ)
    if ready:
        return ready
    arch = instalar.node_arch(machine)
    if arch not in program.digests:
        raise InstallError("Este programa no existe para tu tipo de procesador.")
    final = folder_of(program, environ)
    final.parent.mkdir(parents=True, exist_ok=True)
    words = {"arch": arch, "version": program.version, **program.words.get(arch, {})}
    for left in final.parent.glob(".bajando-*"):    # lo que dejó una descarga cancelada
        if time.time() - left.stat().st_mtime > STALE:
            shutil.rmtree(left, ignore_errors=True)
    with tempfile.TemporaryDirectory(dir=final.parent, prefix=".bajando-") as temp:
        archive, target = Path(temp) / "paquete.tgz", Path(temp) / "listo"
        target.mkdir()
        fetch(program.url.format(**words), archive)
        with open(archive, "rb") as file:
            digest = base64.b64encode(hashlib.file_digest(file, "sha512").digest()).decode()
        if digest != program.digests[arch]:
            raise InstallError("La descarga no coincide con su huella: no la instalo.")
        if program.raw:
            ready = target / next(iter(program.members.values()))
            shutil.copyfile(archive, ready)
            ready.chmod(0o700)
            shutil.rmtree(final, ignore_errors=True)
            target.rename(final)
            for old in final.parent.glob(f"{program.name}-*"):      # la versión anterior
                if old != final:
                    shutil.rmtree(old, ignore_errors=True)
            return str(path_of(program, environ))
        with tarfile.open(archive) as tar:
            for name, place in program.members.items():
                member = tar.getmember(name.format(**words))
                if not member.isfile():
                    raise InstallError("El paquete no tiene la forma esperada.")
                packed, ready = Path(temp) / "programa", target / place
                ready.parent.mkdir(exist_ok=True)
                with tar.extractfile(member) as source, open(packed, "wb") as out:
                    shutil.copyfileobj(source, out)
                if name.endswith(".br"):
                    node = instalar.find_node("11.7.0", environ) or instalar.install_node(environ, machine=machine)
                    subprocess.run([node, "-e", UNPACK, str(packed), str(ready)], check=True, timeout=300, cwd=temp,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    packed.rename(ready)
                ready.chmod(0o700)
        shutil.rmtree(final, ignore_errors=True)
        target.rename(final)
    for old in final.parent.glob(f"{program.name}-*"):      # la versión anterior
        if old != final:
            shutil.rmtree(old, ignore_errors=True)
    return str(path_of(program, environ))


def ensure(program, name, found=installed, get=install):
    """Lo mismo al iniciar sesión: lo que ya hay (found) o, si falta, lo baja.
    LoginError, con el motivo para el usuario."""
    try:
        return found(program) or get(program)
    except (OSError, InstallError, subprocess.SubprocessError, tarfile.TarError, KeyError) as exc:
        reason = str(exc) if isinstance(exc, InstallError) else "Revisa tu conexión y vuelve a intentarlo."
        raise LoginError(f"No pude descargar el programa de {name}. {reason}") from None
