"""Arranca un MCP de otra herramienta tal como lo define ella, lanzado como

    python -m torvis.lanzador --desde claude-code.packet-tracer

Lee su definición del archivo de esa herramienta en este momento
(fuentes.py), entorno incluido. Ese entorno puede llevar tokens, así que solo
llega al servidor: nunca a los argumentos (visibles en /proc/*/cmdline), ni a
un archivo, ni al motor, que podría leerlo y llevarlo al modelo.
"""
import os
import sys

from . import fuentes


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


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if len(argv) != 2 or argv[0] != "--desde":
            raise ValueError("Uso: --desde <herramienta>.<nombre>.")
        command, env, cwd = imported(argv[1])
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
