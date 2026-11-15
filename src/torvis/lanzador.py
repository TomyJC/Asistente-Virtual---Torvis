"""Arranca un conector externo con sus tokens, lanzado como

    python -m torvis.lanzador --secreto GITHUB_TOKEN=github -- npx -y servidor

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


def main(argv=None):
    try:
        secrets, command = parse(sys.argv[1:] if argv is None else argv)
        env = os.environ.copy()
        for variable, name in secrets.items():
            env[variable] = credentials.read_secret(name)
    except (ValueError, credentials.CredentialError) as exc:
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
