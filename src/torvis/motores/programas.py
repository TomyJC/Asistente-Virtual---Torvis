"""Los programas oficiales que Torvis arranca para usar una cuenta (acp.py).

Torvis baja cada uno de npm, donde lo publica su empresa, a su propia carpeta:
el usuario no instala nada y su sistema no cambia. La versión y la huella
(SHA-512, la que publica npm) están fijadas aquí, y solo se usa esa: con otra
versión no se sabe qué herramientas suyas ofrece al modelo. Al subirla, se
repite la comprobación que cuenta acp.py.
"""
import base64
import hashlib
import shutil
import subprocess
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .. import instalar, lanzador
from ..instalar import InstallError


@dataclass(frozen=True)
class Program:
    name: str           # «copilot»
    package: str        # en npm, sin la arquitectura
    version: str
    digests: dict       # arquitectura → SHA-512 en base64
    member: str         # el archivo dentro del paquete


COPILOT = Program("copilot", "@github/copilot-linux", "1.0.127", {
    "x64": "tIVn57nZ4k86heU3rcAVV6aB0ze8cPKzhgdBnmQy0VpFQkKxpSoyih/xA2krK7y8c65n3C9i2U8lGVZw1VAuhA==",
    "arm64": "HA69eK5xR9Zxupl2MvvjfIxt7ioYMgOSx+LGARHgZHjmVrxhL0A5JD3xkS+dHcsqTToM4BesNwsIpy2gQAnzYQ=="},
    "package/copilot")
GROK = Program("grok", "@xai-official/grok-linux", "1.0.112", {
    "x64": "9FQNq6CW/OLjnAho9XJ9ttJpCgkuGuI+1s4vL8topM1tZ9Q3HVnqrEqtGuB4GTeYJfqDoTwD8ZrLsYbUNQl9OQ==",
    "arm64": "lj3UxzzAGOtnpsr0s8ntjgmRzlJjyd5uTSUxQryQVc4YQorvGeAljDjZh68C5BcN6CY3GNDX6WdV5BLdh4ObaA=="},
    "package/bin/grok.br")
# Grok viene comprimido con brotli, que Python no trae: lo abre Node.
UNPACK = ("const fs=require('fs'),z=require('zlib');"
          "fs.writeFileSync(process.argv[2],z.brotliDecompressSync(fs.readFileSync(process.argv[1])))")


def path_of(program, environ=None):
    return lanzador.data_dir(environ) / "programas" / f"{program.name}-{program.version}" / program.name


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
    final = path_of(program, environ).parent
    final.parent.mkdir(parents=True, exist_ok=True)
    package = f"{program.package}-{arch}"
    with tempfile.TemporaryDirectory(dir=final.parent, prefix=".bajando-") as temp:
        archive, target = Path(temp) / "paquete.tgz", Path(temp) / "listo"
        target.mkdir()
        fetch(f"https://registry.npmjs.org/{package}/-/{package.split('/')[1]}-{program.version}.tgz", archive)
        with open(archive, "rb") as file:
            digest = base64.b64encode(hashlib.file_digest(file, "sha512").digest()).decode()
        if digest != program.digests[arch]:
            raise InstallError("La descarga no coincide con su huella: no la instalo.")
        with tarfile.open(archive) as tar:
            member = tar.getmember(program.member)
            if not member.isfile():
                raise InstallError("El paquete no tiene la forma esperada.")
            packed = Path(temp) / "programa"
            with tar.extractfile(member) as source, open(packed, "wb") as out:
                shutil.copyfileobj(source, out)
        if program.member.endswith(".br"):
            node = instalar.find_node("11.7.0", environ) or instalar.install_node(environ, machine=machine)
            subprocess.run([node, "-e", UNPACK, str(packed), str(target / program.name)], check=True, timeout=300,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=temp)
        else:
            packed.rename(target / program.name)
        (target / program.name).chmod(0o700)
        shutil.rmtree(final, ignore_errors=True)
        target.rename(final)
    for old in final.parent.glob(f"{program.name}-*"):      # la versión anterior
        if old != final:
            shutil.rmtree(old, ignore_errors=True)
    return str(path_of(program, environ))
