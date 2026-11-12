"""«git moodle»: el pull de Moodle con la costumbre de git.

Git ejecuta cualquier programa «git-<nombre>» del PATH como «git <nombre>»,
así que basta con enlazar este (.venv/bin/git-moodle) en ~/.local/bin:

    git moodle pull      # dentro de un curso, solo ese curso; si no, todos
    git moodle pull --todo
    git moodle status    # si la sesión de Moodle sigue activa
    git moodle login     # iniciar sesión en una ventana
    git moodle log       # las últimas novedades del ciclo

No usa git: la carpeta de la universidad no es un repositorio.
"""
import argparse
import os
import sys
from pathlib import Path

from . import config, moodle


def say(text):
    print(text, flush=True)


def settings(path=None):
    try:
        values = config.resolve(path, load_secrets=False)[0]
    except config.ConfigError as exc:
        raise SystemExit(f"Configuración no válida: {exc}") from None
    if not values["moodle_url"]:
        raise SystemExit("Primero indica tu Moodle: torvis --set moodle.url https://moodle.universidad.edu")
    return values["moodle_url"], values["moodle_folder"]


def latest_news(folder, here):
    """El «Novedades de Moodle.md» del ciclo donde estás, o el del ciclo más reciente."""
    root = Path(folder).expanduser().resolve()
    here = Path(here).resolve()
    if root in here.parents:
        cycle = root / here.relative_to(root).parts[0]
        if (cycle / moodle.NEWS_FILE).exists():
            return cycle / moodle.NEWS_FILE
    found = sorted(root.glob("*/" + moodle.NEWS_FILE))
    return found[-1] if found else None


def main(argv=None, here=None):
    parser = argparse.ArgumentParser(prog="git moodle", description=__doc__.split("\n\n")[0])
    parser.add_argument("--config", help="Archivo de configuración de Torvis")
    commands = parser.add_subparsers(dest="command", required=True)
    pull = commands.add_parser("pull", help="Traer lo nuevo de Moodle")
    pull.add_argument("--todo", action="store_true", help="Todos los cursos, aunque estés dentro de uno")
    commands.add_parser("status", help="Estado de la sesión de Moodle")
    commands.add_parser("login", help="Iniciar sesión en Moodle")
    commands.add_parser("logout", help="Borrar la sesión de Moodle")
    log = commands.add_parser("log", help="Últimas novedades del ciclo")
    log.add_argument("-n", type=int, default=3, help="Cuántas actualizaciones mostrar")
    args = parser.parse_args(argv)
    here = here or os.getcwd()
    url, folder = settings(args.config)
    try:
        if args.command == "pull":
            session = moodle.stored_session(url)
            wanted = [] if args.todo else moodle.courses_here(session, folder, here)
            say(f"Actualizando {'este curso' if wanted else Path(folder).expanduser()}…")
            moodle.pull_all(session, folder, wanted, out=say)
        elif args.command == "status":
            state = moodle.status(url)
            say({"connected": "Sesión activa en " + url, "expired": "La sesión caducó: git moodle login",
                 "disconnected": "Sin sesión: git moodle login",
                 "unknown": "No pude comprobarlo (¿sin red?)"}[state])
        elif args.command == "login":
            say("Se abre una ventana: inicia sesión en tu Moodle como siempre. Se cierra sola al terminar.")
            say(f"Moodle conectado: {moodle.login(url)}.")
        elif args.command == "logout":
            say("Sesión de Moodle borrada." if moodle.logout(url) else "No había sesión de Moodle.")
        else:
            news = latest_news(folder, here)
            if not news:
                say("Todavía no hay novedades.")
                return
            entries = news.read_text().split("\n## ")[1:args.n + 1]
            say("\n\n".join("## " + e.strip() for e in entries))
    except moodle.MoodleError as exc:
        raise SystemExit(str(exc)) from None
    except KeyboardInterrupt:
        sys.exit(130)
    except BrokenPipeError:
        # «git moodle log | head»: quien leía ya terminó; salir en silencio, como git.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(141)


if __name__ == "__main__":
    main()
