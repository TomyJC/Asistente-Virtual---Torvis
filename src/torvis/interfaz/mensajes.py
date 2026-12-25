"""Los mensajes de la conversación, como los dibuja el panel de Noctalia: texto
con formato, bloques de código con colores y el historial por días. Sin Qt.

Lo que dicen Torvis o la IA se escapa siempre: el único HTML es el que se
escribe aquí, así que un mensaje no puede traer enlaces ni imágenes.
"""
import re
import time
from functools import lru_cache
from html import escape

from .. import sistema

MONO = "Consolas" if sistema.WINDOWS else "monospace"      # en Windows ninguna letra se llama «monospace»
PAGE = 15           # entradas del historial que se ven; «Mostrar más» suma otras tantas
HISTORY = 40
MAX_INLINE = 4

# (oscuro, claro): los colores del código en el panel (chat.palette) y su acento.
COLORS = {
    "text": ("#d7dce5", "#2f3440"), "keyword": ("#c792ea", "#9b2393"), "string": ("#a5d48a", "#3c7a33"),
    "comment": ("#7f8b9b", "#7a818c"), "number": ("#e5a66b", "#9a5b00"), "call": ("#7ab6f5", "#2a62c9"),
    "name": ("#e8c97a", "#8a6100"), "accent": ("#58e0d2", "#006b65"),
}

WORDS = {
    "python": "and as assert async await break class continue def del elif else except finally for from global if "
              "import in is lambda nonlocal not or pass raise return try while with yield match case",
    "js": "as async await break case catch class const continue default delete do else enum export extends finally "
          "for from function if implements import in instanceof interface let new of return static switch throw try "
          "type typeof var void while yield public private",
    "c": "auto break case catch char class const continue default delete do double else enum extern final float fn "
         "for func go if impl implements import include int interface let long match mod mut namespace new override "
         "package private protected pub public return short signed sizeof static string struct switch template this "
         "throw throws trait try type typedef unsigned use using val var virtual void while defer range chan map fun "
         "when bool boolean byte",
    "lua": "and break do else elseif end for function goto if in local not or repeat return then until while continue",
    "sh": "if then else elif fi for in do done while until case esac function return export local source alias set "
          "unset",
    "sql": "select from where insert into values update set delete create table drop alter add join left right inner "
           "outer full on group by order having limit offset as and or not null primary key foreign references "
           "distinct union all case when then else end index view in is like between exists default unique",
}
WORDS = {kind: frozenset(words.split()) for kind, words in WORDS.items()}
CONSTANTS = frozenset("true false null nil none undefined self this nan yes no".split())
# Cómo empieza un comentario en cada familia de lenguajes.
REMARKS = {"python": r"#", "js": r"//", "c": r"//", "lua": r"--", "sh": r"#", "sql": r"--", "data": r"#",
           "json": r"//", "css": None, "html": None}
ALIAS = {alias: kind for kind, names in {
    "python": "py python3 r ruby rb", "js": "javascript jsx ts tsx typescript node",
    "c": "cpp c++ h java go golang rust rs csharp cs kotlin swift php dart", "lua": "luau",
    "sh": "bash shell zsh fish console terminal", "data": "yaml yml toml ini conf", "css": "scss",
    "html": "xml svg vue", "json": "jsonc", "sql": "mysql postgresql"}.items() for alias in names.split()}
GUESSES = (("html", r"\s*<[A-Za-z!]"), ("json", r"\s*[{\[]\s*[\"{\[]"),
           ("python", r"(?s:.*)(?:def \w+\(|print\()|\s*import [\w.]+"), ("js", r"(?s:.*)(?:const \w+ =|console\.)"),
           ("sh", r"\s*(?:#!|\$ |sudo )|[a-z][\w-]* --?\w"), ("sql", r"\s*SELECT "))


def segments(text):
    """El mensaje en partes (lenguaje, texto); el lenguaje es None si no es
    código. Mientras se escribe, el último bloque puede no estar cerrado."""
    parts, pos = [], 0
    for block in re.finditer(r"```([\w+-]*)[ \t]*\r?\n(.*?)(?:\r?\n?```|\Z)", text, re.S):
        parts += [(None, text[pos:block.start()].strip()), (block[1], block[2].replace("\r", "").strip("\n"))]
        pos = block.end()
    parts.append((None, text[pos:].strip()))
    return [part for part in parts if part[1].strip()]


def inline_code(text):
    """Las órdenes en línea (`…`) que merecen su botón de copiar."""
    spans = [span.strip() for lang, part in segments(text) if lang is None
             for span in re.findall(r"`([^`\n]+)`", part)]
    return list(dict.fromkeys(span for span in spans if len(span) > 1))[:MAX_INLINE]


def _paint(text, color, dark, extra=""):
    return f'<span style="color:{COLORS[color][0 if dark else 1]};{extra}">{escape(text)}</span>'


def _words(text, dark):
    """Negritas y código en línea; lo demás, tal cual."""
    out, pos = [], 0
    for mark in re.finditer(r"`([^`]+)`|\*\*([^\s*][^*]*)\*\*", text):
        out.append(escape(text[pos:mark.start()]))
        out.append(_paint(mark[1], "accent", dark, f"font-family:{MONO}") if mark[1] else f"<b>{escape(mark[2])}</b>")
        pos = mark.end()
    return "".join(out) + escape(text[pos:])


def text_html(text, dark):
    """Párrafos, títulos y listas, con el texto justificado."""
    rows, gap = [], 0
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            gap = 6 if rows else 0
            continue
        style = f"margin:{gap}px 0 2px 0;"
        gap = 0
        heading = re.match(r"#+\s+(.+)$", line)
        item = re.match(r"([-*•]|\d+[.)])\s+(.+)$", line)
        if heading:
            body = f'<b style="color:{COLORS["accent"][0 if dark else 1]}">{_words(heading[1], dark)}</b>'
        elif item:
            indent = 22 + 14 * min(3, (len(raw) - len(raw.lstrip(" "))) // 2)
            style += f"margin-left:{indent}px;text-indent:-15px;"
            body = _paint("•" if item[1] in "-*" else item[1], "accent", dark) + "&nbsp;&nbsp;" + _words(item[2], dark)
        else:
            body = _words(line, dark)
        rows.append(f'<p align="justify" style="{style}">{body}</p>')
    return "".join(rows)


def code_kind(lang, code):
    """La familia del lenguaje; sin nombre, la que parezca."""
    lang = lang.lower()
    if lang:
        lang = ALIAS.get(lang, lang)
        return lang if lang in REMARKS else None
    return next((kind for kind, pattern in GUESSES if re.match(pattern, code)), None)


@lru_cache(16)
def _lexer(kind):
    remark = REMARKS.get(kind)
    comments = [rf"(?:(?<=\s)|(?<![\s\S])){remark}[^\n]*" if remark == "#" else rf"{remark}[^\n]*"] if remark else []
    if remark == "//" or kind in ("css", "sql"):
        comments.append(r"/\*[\s\S]*?(?:\*/|\Z)")
    if kind == "lua":
        comments.insert(0, r"--\[\[[\s\S]*?(?:\]\]|\Z)")
    if kind == "html":
        comments.append(r"<!--[\s\S]*?(?:-->|\Z)")
    strings = [r'"(?:\\.|[^"\\\n])*"?']
    if kind:
        strings += [r"'(?:\\.|[^'\\\n])*'?", r"`(?:\\.|[^`\\])*`?"]
    if kind == "python":
        strings = [r'"""[\s\S]*?(?:"""|\Z)', r"'''[\s\S]*?(?:'''|\Z)", *strings]
    special = {"html": r"(?P<keyword></?!?[A-Za-z][\w:-]*)|",
               "sh": r"(?P<name>\$\{?\w+\}?)|(?P<option>(?<![\w-])--?[A-Za-z0-9][\w-]*)|"}.get(kind, "")
    word = r"[^\W\d][\w.@-]*|@\w+" if kind in ("sh", "css", "html", "data") else r"[^\W\d]\w*|@\w+"
    comment = f"(?P<comment>{'|'.join(comments)})|" if comments else ""
    return re.compile(rf"{comment}(?P<string>{'|'.join(strings)})|{special}(?P<number>\d[\w.%]*)|(?P<word>{word})")


def tokens(code, kind):
    """El código en trozos (texto, color): comentarios, cadenas, números,
    palabras clave y llamadas."""
    pos, keywords = 0, WORDS.get(kind, frozenset())
    command = True          # en la terminal, si lo siguiente es una orden
    for found in _lexer(kind).finditer(code):
        between, text, color = code[pos:found.start()], found[0], found.lastgroup
        if between:
            yield between, "text"
        command = command or bool(re.search(r"[\n|;&]", between))
        after = code[found.end():found.end() + 40]
        if color == "option":
            color = "number"
        elif color == "string" and kind == "json" and re.match(r"\s*:", after):
            color = "name"
        elif color == "word":
            low = text.lower()
            starts = not code[code.rfind("\n", 0, found.start()) + 1:found.start()].strip()
            if (low if kind == "sql" else text) in keywords:
                color = "keyword"
            elif low in CONSTANTS and kind != "sh":
                color = "number"
            elif (kind == "data" and starts and re.match(r"\s*[:=]", after)
                  or kind == "css" and re.match(r"\s*:", after)
                  or kind == "html" and after.startswith("=") or text.startswith("@")):
                color = "name"
            elif kind == "sh" and command or kind and after.startswith("("):
                color = "call"
            else:
                color = "text"
        command = kind == "sh" and (color == "keyword" or text == "sudo" or color == "comment")
        yield text, color
        pos = found.end()
    if code[pos:]:
        yield code[pos:], "text"


def code_html(code, lang, dark):
    code = code.replace("\t", "    ")
    body = "".join(_paint(text, color, dark) for text, color in tokens(code, code_kind(lang, code)))
    return f'<div style="white-space:pre-wrap;font-family:{MONO}">' + body.replace("\n", "<br>") + "</div>"


@lru_cache(200)
def parts(text, dark):
    """Un mensaje listo para dibujar. Los mismos se piden en cada repintado."""
    return [{"codigo": lang is not None, "lenguaje": lang or "", "texto": part,
             "html": text_html(part, dark) if lang is None else code_html(part, lang, dark)}
            for lang, part in segments(text)]


def message(who, text, own=False, failed=False):
    return {"tipo": "mensaje", "quien": who, "texto": text, "propio": own, "fallo": failed}


def now(estado, tr):
    """La orden en curso o la última: va arriba, en «Ahora»."""
    if not estado.connected or not estado.turns:
        return []
    turn, rows = estado.turns[-1], []
    if turn["orden"]:
        rows.append(message(tr("chat.you"), turn["orden"], own=True))
    if turn["respuesta"]:
        rows.append(message(tr("app.name"), turn["respuesta"]))
    elif estado.state == "thinking":
        rows.append(message(tr("app.name"), tr("state.thinking")))
    if turn["error"]:
        rows.append(message(tr("chat.error"), turn["error"], failed=True))
    return rows


def history(entries, estado, tr, search="", shown=PAGE):
    """El historial por días, lo último primero: (filas, cuántas no se ven)."""
    entries = [e for e in entries if isinstance(e, dict)]
    search = search.strip().lower()
    # La última orden ya está arriba, en «Ahora»: no se repite. Al buscar, sí.
    turn = estado.turns[-1] if estado.connected and estado.turns else {}
    if (not search and entries and turn.get("respuesta") and estado.state != "thinking"
            and entries[-1].get("you") == turn["orden"]):
        entries = entries[:-1]
    if search:
        entries = [e for e in entries if search in f"{e.get('you') or ''} {e.get('torvis') or ''}".lower()]
    hidden = 0 if search else max(0, len(entries) - shown)
    rows, last = [], None
    for entry in reversed(entries[hidden:]):
        when = time.localtime(entry.get("time") or 0)
        day = time.strftime("%d/%m/%Y", when)
        if day != last:
            rows.append({"tipo": "dia", "texto": day})
            last = day
        if entry.get("you"):
            rows.append(message(f"{tr('chat.you')} · {time.strftime('%H:%M', when)}", str(entry["you"]), own=True))
        if entry.get("torvis"):
            rows.append(message(tr("app.name"), str(entry["torvis"]), failed=entry.get("ok") is False))
    return rows, hidden
