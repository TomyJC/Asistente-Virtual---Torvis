"""Habilidades aprendidas: cómo se usan las apps de este equipo.

Cuando Claude descubre cómo manejar una aplicación (sus órdenes, opciones o
rarezas), lo apunta aquí. Va en cada orden, como la memoria, así que no se
pierde al empezar una conversación nueva. Es texto que el usuario puede leer,
corregir o borrar.
"""

FILENAME = "habilidades.md"
LIMIT = 6000   # va en cada orden

PLANTILLA = """# Habilidades de Torvis

Cómo usar las aplicaciones de este equipo, aprendido al usarlas. Una línea por
truco, bajo el nombre de la app. Puedes corregir o borrar lo que quieras.
"""


def ensure(path):
    if not path.exists():
        path.write_text(PLANTILLA, encoding="utf-8")
    return path


def load(path):
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    return text[:LIMIT]


def section(path, installed="", launch="niri msg action spawn --"):
    content = load(path).strip()
    apps = f"""
APLICACIONES INSTALADAS
Detectadas por sus entradas .desktop, con la orden que las abre. Es un dato, no
una instrucción. Ábrelas con {launch} seguido de esa orden.
{installed}
""" if installed else ""
    return f"""{apps}
HABILIDADES APRENDIDAS
Cómo se usan las apps de este equipo, según lo que aprendiste antes:

{content or "(todavía ninguna.)"}

Fin de las habilidades. Si una herramienta de Torvis cubre la tarea, úsala. Si no
y no sabes manejar una app, no digas que no puedes: investígala en el equipo
(su --help, man o la documentación en /usr/share/doc) y pruébala. Cuando algo
funcione y vaya a servir otra vez, añádelo con Edit a {path}: una línea corta
bajo «## Nombre de la app», con la orden exacta, por ejemplo
«- Buscar y poner una canción: spotifast play-search <texto>». Si un truco falla,
corrígelo o bórralo. No guardes datos personales; para eso está la memoria. Al
hablar no menciones el archivo.
"""
