"""Leer páginas con curl sin preguntar, solo en modo automático.

automatico.bash pregunta por cualquier orden con «$x» o con comillas donde va
el programa: pueden esconder otra. Pero así escriben los modelos «mira a dónde
lleva cada enlace»: un bucle sobre direcciones escritas enteras (pedido por el
dueño el 23 de diciembre de 2026). Aquí se entiende esa forma y ninguna otra:

    [for x in "https://…" …; do]  echo … | curl <opciones de leer> "$x" [| filtro]  [done]

Un filtro es un programa que solo mira o un Python que solo calcula. Cada
dirección se juzga ya con el valor de la variable, y curl solo admite opciones
que ni envían ni guardan nada. Lo que no se entiende, se pregunta.
"""
import re

from . import direcciones, sistema
from .cotidiano import calculation
from .policy import read_only_command

LIMIT, VALUES = 8000, 30
VARIABLE = r"\$(?:[A-Za-z_]\w*|\{[A-Za-z_]\w*\})"
SPACE = re.compile(r"[ \t]+(?:\\\n[ \t]*)*")
OPERATOR = re.compile(r"\n|&&|\|\||>&|[;|>]")
# Sin comodines, llaves, ~, # ni barras: bash los cambiaría por otra cosa.
SEGMENT = re.compile(rf"""'(?P<single>[^']*)'|"(?P<double>(?:[^"\\`]|\\[^\n`$])*)"|"""
                     rf"""(?P<plain>(?:[\w.,:/=@%+?-]|{VARIABLE})+)""", re.ASCII)
ADDRESS = re.compile(r"https?://[^\s\\$`{}\[\]<>|;'\"]+")
FLAGS = set("sSfLIiv")
LONG_FLAGS = {"--silent", "--show-error", "--fail", "--location", "--head", "--include", "--compressed"}
NUMBERS = {"-m", "--max-time", "--connect-timeout", "--max-redirs", "--retry"}
OUTPUT, FORMAT = {"-o", "--output"}, {"-w", "--write-out"}


class Unknown(Exception):
    """No se entiende: que se pregunte."""


def pieces(command):
    """La orden en trozos: ("op", operador) o ("word", [(clase, texto), …])."""
    out, at = [], 0
    while at < len(command):
        if found := SPACE.match(command, at):
            at = found.end()
        elif found := OPERATOR.match(command, at):
            out.append(("op", found[0]))
            at = found.end()
        else:
            word = []
            while found := SEGMENT.match(command, at):
                word.append((found.lastgroup, found[found.lastgroup]))
                at = found.end()
            if not word:
                raise Unknown
            out.append(("word", word))
    return out


def value(word, variables):
    """Lo que recibe el programa, con cada variable cambiada por su valor."""
    def replace(found):
        name = found[0].strip("${}")
        if name not in variables:
            raise Unknown
        return variables[name]

    text = ""
    for kind, piece in word:
        if kind == "single":
            text += piece
            continue
        if "$" in re.sub(VARIABLE, "", piece, flags=re.ASCII):
            raise Unknown       # «$(», «$1», «${x:-y}»
        if kind == "double":
            # La barra solo escapa a la comilla y a sí misma.
            text += "".join(re.sub(VARIABLE, replace, p, flags=re.ASCII) if i % 2 == 0 else p[1:]
                            for i, p in enumerate(re.split(r'(\\["\\])', piece)))
        else:
            text += re.sub(VARIABLE, replace, piece, flags=re.ASCII)
    return text


def statements(items):
    out = [[]]
    for item in items:
        if item[0] == "op" and item[1] in (";", "\n", "&&", "||"):
            out.append([])
        else:
            out[-1].append(item)
    return [s for s in out if s]


def bare(item, text):
    """Una palabra de bash (for, do…), que solo lo es sin comillas."""
    return item == ("word", [("plain", text)])


def loop(parts):
    """(variable, valores, cuerpo); sin bucle, una vuelta sin variable."""
    first = parts[0]
    if not bare(first[0], "for"):
        return None, [None], parts
    if len(parts) < 3 or len(first) < 4 or not bare(first[2], "in") or any(kind != "word" for kind, _ in first) \
            or not bare(parts[1][0], "do") or not (len(parts[-1]) == 1 and bare(parts[-1][0], "done")):
        raise Unknown
    name = value(first[1][1], {})
    values = [value(word, {}) for _, word in first[3:]]
    # PATH, IFS o LD_PRELOAD cambiarían qué se ejecuta: solo nombres en minúsculas.
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or len(values) > VALUES \
            or not all(ADDRESS.fullmatch(v) for v in values):
        raise Unknown
    body = [parts[1][1:], *parts[2:-1]]
    return name, values, [s for s in body if s]


def pipeline(statement, variables):
    """Los programas de una tubería, con sus argumentos; las salidas, solo a /dev/null."""
    commands, index = [[]], 0
    while index < len(statement):
        kind, content = statement[index]
        if kind == "word":
            commands[-1].append(value(content, variables))
        elif content == "|":
            commands.append([])
        else:
            target = statement[index + 1] if index + 1 < len(statement) else ("op", "")
            if target[0] != "word" or value(target[1], variables) not in \
                    (("1", "2") if content == ">&" else ("/dev/null",)):
                raise Unknown
            if commands[-1] and commands[-1][-1] in ("1", "2"):
                commands[-1].pop()      # el número del descriptor («2>&1»)
            index += 1
        index += 1
    return commands


def reads(args, judge):
    """True si curl solo lee, y de direcciones que se pueden abrir."""
    urls, index = [], 0
    while index < len(args):
        arg, following = args[index], args[index + 1] if index + 1 < len(args) else ""
        index += 1
        if re.fullmatch(r"-[A-Za-z]{2,}", arg):
            # «-sIL», y «-sLo /dev/null»: la última puede llevar valor.
            if not set(arg[1:-1]) <= FLAGS:
                return False
            arg = "-" + arg[-1]
        if arg in LONG_FLAGS or len(arg) == 2 and arg[0] == "-" and arg[1] in FLAGS:
            continue
        if not arg.startswith("-"):
            urls.append(arg)
            continue
        index += 1
        if not (arg in NUMBERS and re.fullmatch(r"\d{1,3}(?:\.\d+)?", following, re.ASCII)
                or arg in OUTPUT and following == "/dev/null"
                # «@archivo» lee el formato de un archivo y %output{…} escribe en otro.
                or arg in FORMAT and not following.startswith("@") and "%output" not in following):
            return False
    return bool(urls) and all(
        ADDRESS.fullmatch(url) and (direcciones.lookup(url) or judge.page(url, ("http", "https"), free=True))
        for url in urls)


def filters(words, judge):
    if len(words) == 3 and words[0] in ("python", "python3") and words[1] == "-c":
        return calculation(words[2], judge.workdir, stdin=True)
    return read_only_command(words)


def only_reads(command, judge):
    """True si la orden solo lee páginas con curl y enseña el resultado."""
    if sistema.WINDOWS or not isinstance(command, str) or len(command) > LIMIT or "\r" in command:
        return False
    try:
        parts = statements(pieces(command.strip()))
        if not parts:
            return False
        name, values, body = loop(parts)
        fetched = False
        for each in values:
            variables = {name: each} if name else {}
            for statement in body:
                first, *rest = pipeline(statement, variables)
                if first[:1] == ["curl"]:
                    fetched = True
                    if not reads(first[1:], judge):
                        return False
                elif not read_only_command(first):
                    return False
                if not all(filters(words, judge) for words in rest):
                    return False
        return fetched
    except Unknown:
        return False
