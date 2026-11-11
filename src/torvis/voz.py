"""Texto para la voz: quita el formato Markdown y los símbolos que el motor de
voz leería en alto («asterisco asterisco…»). Solo cambia lo que se dice; en
pantalla el texto sigue tal cual.

Narrator recibe la respuesta frase a frase (y cada línea por separado), así
que un bloque de código puede abrirse en una frase y cerrarse varias después:
por eso Limpiador guarda si está dentro de uno.
"""
import re

CODE_NOTICE = "Te dejé el código en pantalla."
FENCE = re.compile(r"^\s*(```|~~~)")

LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")            # [texto](url) → texto
URL = re.compile(r"(?:https?://|www\.)\S+")
INLINE_CODE = re.compile(r"`([^`]*)`")
EMPHASIS = re.compile(r"(\*\*|__|\*|~~)(?=\S)(.+?)(?<=\S)\1")
LINE_PREFIX = re.compile(r"^\s*(?:#{1,6}\s+|>+\s?|[-*+•]\s+|\d+[.)]\s+)+")
RULE = re.compile(r"^\s*([-*_=~#|:]\s*){3,}$")            # ---, ***, ===, |---|---|
SYMBOL_RUNS = re.compile(r"[*_=#>~|`^]{2,}|(?<!\w)[*#>|`~^](?!\w)")
SPACES = re.compile(r"[ \t]{2,}")


def clean_line(line):
    """Una línea sin formato. Vacía si no queda nada que decir."""
    if RULE.match(line):
        return ""
    if line.strip().startswith("|"):                       # fila de tabla
        line = ", ".join(cell.strip() for cell in line.strip().strip("|").split("|") if cell.strip())
    line = LINE_PREFIX.sub("", line)
    line = LINK.sub(r"\1", line)
    line = URL.sub("el enlace", line)
    line = INLINE_CODE.sub(r"\1", line)
    line = EMPHASIS.sub(r"\2", line)
    line = SYMBOL_RUNS.sub(" ", line)
    line = SPACES.sub(" ", line).strip()
    return line if re.search(r"\w", line) else ""


class Limpiador:
    def __init__(self):
        self.in_code = False

    def __call__(self, text):
        """Texto (una o varias líneas) listo para la voz; vacío si no hay nada."""
        out = []
        for line in text.split("\n"):
            if FENCE.match(line):
                if not self.in_code:
                    out.append(CODE_NOTICE)
                self.in_code = not self.in_code
                continue
            if self.in_code:
                continue
            cleaned = clean_line(line)
            if cleaned:
                out.append(cleaned)
        return " ".join(out)


def para_voz(text):
    """Limpia una respuesta completa de una vez."""
    return Limpiador()(text)
