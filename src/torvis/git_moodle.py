"""«torvis md» (o «git moodle»): el pull de Moodle con la costumbre de git.

    torvis md pull       # dentro de un curso, solo ese curso; si no, todos
    torvis md pull --todo
    torvis md status     # si la sesión de Moodle sigue activa
    torvis md login      # iniciar sesión en una ventana
    torvis md log        # las últimas novedades del ciclo
    torvis md tareas     # entregas de los próximos 7 días (-d 14 para dos semanas)
    torvis md notas      # rehace el Excel de notas del ciclo con lo último de Moodle

Lo mismo funciona como «git moodle …»: git ejecuta cualquier programa
«git-<nombre>» del PATH como «git <nombre>». No usa git: la carpeta de la
universidad no es un repositorio.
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
    return values["moodle_url"], values["moodle_folder"], values["moodle_unzip"]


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


def show_deadlines(result):
    say(f"Entregas de los próximos {result['dias']} días (ahora: {result['ahora']}):")
    if not result["proximas"]:
        say("  Nada pendiente.")
    day = None
    for item in result["proximas"]:
        when, _, hour = item["cuando"].rpartition(", ")
        if when != day:
            day = when
            say(f"\n  {when[:1].upper() + when[1:]}")
        verb = " (cierra)" if item.get("momento") == "cierra" else ""
        say(f"    {hour}  {item['curso']}: {item['que']}{verb}")
    if result.get("vencidas_sin_entrega"):
        say("\n  Vencidas que Moodle no registra como entregadas:")
        for item in result["vencidas_sin_entrega"]:
            say(f"    {item['cuando']}  {item['curso']}: {item['que']}")


def main(argv=None, here=None, prog="git moodle"):
    parser = argparse.ArgumentParser(prog=prog, description=__doc__.split("\n\n")[0])
    parser.add_argument("--config", help="Archivo de configuración de Torvis")
    commands = parser.add_subparsers(dest="command", required=True)
    pull = commands.add_parser("pull", help="Traer lo nuevo de Moodle")
    pull.add_argument("--todo", action="store_true", help="Todos los cursos, aunque estés dentro de uno")
    commands.add_parser("status", help="Estado de la sesión de Moodle")
    commands.add_parser("login", help="Iniciar sesión en Moodle")
    commands.add_parser("logout", help="Borrar la sesión de Moodle")
    tasks = commands.add_parser("tareas", help="Entregas pendientes con su fecha")
    tasks.add_argument("-d", "--dias", type=int, default=7, help="Cuántos días hacia adelante (1 a 60)")
    commands.add_parser("notas", help="Actualizar el Excel de notas del ciclo")
    log = commands.add_parser("log", help="Últimas novedades del ciclo")
    log.add_argument("-n", type=int, default=3, help="Cuántas actualizaciones mostrar")
    args = parser.parse_args(argv)
    here = here or os.getcwd()
    url, folder, unzip = settings(args.config)
    try:
        if args.command == "pull":
            session = moodle.stored_session(url)
            wanted = [] if args.todo else moodle.courses_here(session, folder, here)
            say(f"Actualizando {'este curso' if wanted else Path(folder).expanduser()}…")
            moodle.pull_all(session, folder, wanted, out=say, unzip=unzip)
        elif args.command == "status":
            state = moodle.status(url)
            say({"connected": "Sesión activa en " + url, "expired": f"La sesión caducó: {prog} login",
                 "disconnected": f"Sin sesión: {prog} login",
                 "unknown": "No pude comprobarlo (¿sin red?)"}[state])
        elif args.command == "login":
            say("Se abre una ventana: inicia sesión en tu Moodle como siempre. Se cierra sola al terminar.")
            say(f"Moodle conectado: {moodle.login(url)}.")
        elif args.command == "notas":
            session = moodle.stored_session(url)
            courses = moodle.enrolled(session)
            cycles = {moodle.identity(c)["ciclo"] for c in courses}
            done = [moodle.refresh_notes(session, Path(folder).expanduser() / c, courses) for c in sorted(cycles)]
            done = [d for d in done if d]
            say("\n".join(done) if done else
                "Ningún ciclo tiene «Sistema de evaluación.toml»: pídele a Torvis que lo arme con tus sílabos.")
        elif args.command == "tareas":
            show_deadlines(moodle.deadlines(moodle.stored_session(url), args.dias))
        elif args.command == "logout":
            say("Sesión de Moodle borrada." if moodle.logout(url) else "No había sesión de Moodle.")
        else:
            news = latest_news(folder, here)
            if not news:
                say("Todavía no hay novedades.")
                return
            entries = news.read_text(encoding="utf-8").split("\n## ")[1:args.n + 1]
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
