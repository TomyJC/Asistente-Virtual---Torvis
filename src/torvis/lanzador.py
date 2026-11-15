"""Arranca un conector externo con sus tokens, lanzado como

    python -m torvis.lanzador --secreto GITHUB_TOKEN=github -- npx -y servidor
    python -m torvis.lanzador --desde claude-code.packet-tracer

El segundo arranca un servidor de otra herramienta tal como lo define ella,
leído de su archivo en este momento (fuentes.py), entorno incluido.

Los tokens salen del llavero y van solo al entorno del servidor: nunca a los
argumentos (visibles en /proc/*/cmdline), ni a un archivo, ni al motor, que
podría leerlos con Read y llevarlos al modelo. El motor solo ve los nombres.
"""
import os
import re
import sys

from . import credentials

ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")


def parse(argv):
    """Devuelve ({VARIABLE: nombre del secreto}, orden del servidor)."""
    if "--" not in argv:
        raise ValueError("Falta «--» antes de la orden del conector.")
    split = argv.index("--")
    options, command = argv[:split], argv[split + 1:]
    if not command:
        raise ValueError("Falta la orden del conector.")
    secrets = {}
    while options:
        flag, *options = options
        if flag != "--secreto" or not options:
            raise ValueError("Opciones válidas: --secreto VARIABLE=nombre.")
        pair, *options = options
        variable, _, name = pair.partition("=")
        if not ENV_NAME.fullmatch(variable) or not credentials.SECRET_NAME.fullmatch(name):
            raise ValueError(f"Secreto no válido: «{pair}».")
        secrets[variable] = name
    return secrets, command


def imported(identifier):
    """(orden, entorno, carpeta) de un servidor de otra herramienta."""
    from . import fuentes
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
    cwd = None
    try:
        if argv[:1] == ["--desde"]:
            if len(argv) != 2:
                raise ValueError("Uso: --desde <herramienta>.<nombre>.")
            command, env, cwd = imported(argv[1])
        else:
            secrets, command = parse(argv)
            env = os.environ.copy()
            for variable, name in secrets.items():
                env[variable] = credentials.read_secret(name)
        if cwd:
            os.chdir(os.path.expanduser(cwd))
    except (ValueError, OSError, credentials.CredentialError) as exc:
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
