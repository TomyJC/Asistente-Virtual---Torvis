"""Arranca un MCP de otra herramienta tal como lo define ella, lanzado como

    python -m torvis.lanzador --desde claude-code.packet-tracer

o un paquete del catálogo de Torvis, en su versión fijada (catalogo.py):

    python -m torvis.lanzador --catalogo google [--nivel leer]

Lee su definición del archivo de esa herramienta en este momento
(fuentes.py), entorno incluido. Ese entorno puede llevar tokens, así que solo
llega al servidor: nunca a los argumentos (visibles en /proc/*/cmdline), ni a
un archivo, ni al motor, que podría leerlo y llevarlo al modelo.
"""
import os
import shutil
import sys
from pathlib import Path

from . import catalogo, fuentes


def imported(identifier):
    """(orden, entorno, carpeta) de un servidor de otra herramienta."""
    if not fuentes.ID.fullmatch(identifier or ""):
        raise ValueError(f"Identificador no válido: «{identifier}».")
    item = fuentes.find(identifier)
    if item is None:
        raise ValueError(f"«{identifier}» ya no está en su herramienta.")
    if item["motivo"]:
        raise ValueError(f"«{identifier}»: {item['motivo']}")
    command, args, extra, cwd = fuentes.launch_spec(item)
    env = os.environ.copy()
    env.update(extra)
    return [command, *args], env, cwd


def data_dir(environ=None):
    """Donde Torvis instala lo que necesitan los paquetes (respeta XDG_DATA_HOME)."""
    environ = os.environ if environ is None else environ
    base = environ.get("XDG_DATA_HOME") or os.path.join(environ.get("HOME") or str(Path.home()), ".local/share")
    return Path(base) / "torvis"


def program(name, environ=None):
    """Un programa del sistema o, si falta, el que instaló Torvis en su carpeta."""
    environ = os.environ if environ is None else environ
    found = shutil.which(name, path=environ.get("PATH"))
    if found:
        return found
    local = data_dir(environ) / "runtime" / "bin" / name
    return str(local) if local.is_file() and os.access(local, os.X_OK) else None


def catalog(identifier, level=None, environ=None):
    """(orden, entorno) de un paquete del catálogo. Solo se arma desde
    catalogo.py: ningún argumento puede cambiar qué se ejecuta."""
    environ = dict(os.environ if environ is None else environ)
    package = catalogo.PAQUETES.get(identifier)
    if package is None:
        raise ValueError(f"«{identifier}» no está en el catálogo de Torvis.")
    origin = package.origen
    missing = [name for name in origin.requisitos() if not program(name, environ)]
    if missing:
        raise ValueError(f"{package.nombre} necesita {', '.join(missing)}, que no está instalado.")
    args = package.argumentos(level)
    if isinstance(origin, catalogo.Uvx):
        return [program("uvx", environ), f"{origin.paquete}@{origin.version}", *args], environ
    entry = data_dir(environ) / "paquetes" / package.id / origin.commit / origin.entrada
    if not entry.is_file():
        raise ValueError(f"{package.nombre} no está instalado todavía.")
    return [program("node", environ), str(entry), *args], environ


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        cwd = None
        if len(argv) in (2, 4) and argv[0] == "--catalogo" and (len(argv) == 2 or argv[2] == "--nivel"):
            command, env = catalog(argv[1], argv[3] if len(argv) == 4 else None)
        elif len(argv) == 2 and argv[0] == "--desde":
            command, env, cwd = imported(argv[1])
        else:
            raise ValueError("Uso: --desde <herramienta>.<nombre> o --catalogo <paquete> [--nivel <nivel>].")
        if cwd:
            os.chdir(os.path.expanduser(cwd))
    except (ValueError, OSError) as exc:
        # El motor muestra esto como el error de arranque del conector.
        print(f"Torvis: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1) from None
    try:
        os.execvpe(command[0], command, env)
    except OSError:
        print(f"Torvis: no se pudo ejecutar «{command[0]}». ¿Está instalado?", file=sys.stderr, flush=True)
        raise SystemExit(127) from None


if __name__ == "__main__":
    main()
