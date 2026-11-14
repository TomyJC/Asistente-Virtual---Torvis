"""Memoria personal duradera: lo que Torvis sabe de ti entre conversaciones.

Es un archivo de texto que el usuario puede leer y editar. Se inyecta en el
prompt del sistema en cada petición, así que sobrevive a «nueva conversación»,
que es justo lo que la distingue del contexto de la sesión.
"""

import os
import re
import tempfile
from contextlib import suppress
from datetime import datetime

FILENAME = "memoria.md"
# Lo que la poda retira no se pierde: se añade aquí, con fecha, para recuperarlo.
# No viaja en el prompt, así que no gasta tokens.
PRUNED = "memoria.podado.md"

# Todo lo que haya en el archivo viaja en cada petición. El tope evita que una
# memoria que crece sin control encarezca y ralentice cada orden.
LIMIT = 4000
# Deja un margen del 20 % para evitar podar por cada recuerdo nuevo.
TARGET = 3200

PLANTILLA = """# Memoria de Torvis

Lo que Torvis sabe de ti entre conversaciones. Puedes leerlo y editarlo a mano;
borrar una línea es olvidar ese dato.

Todo lo que esté aquí se envía a Claude en cada petición. No guardes contraseñas
ni nada que no quieras enviar.

## Sobre ti

## Preferencias

## Personas y lugares

## En curso

## Recordar siempre
"""


def ensure(path):
    """Crea la memoria con su plantilla la primera vez."""
    if not path.exists():
        path.write_text(PLANTILLA, encoding="utf-8")
    return path


def prune(text):
    """El texto podado; ver split()."""
    return split(text)[0]


def split(text):
    """Devuelve (conservado, retirado).

Poda entradas completas por apartado y antigüedad al superar el tope.

    El orden dentro de cada apartado representa la antigüedad: las entradas
    nuevas se añaden al final. Las continuaciones permanecen con su entrada.
    No intenta deducir la importancia semántica de texto libre.
    """
    if len(text) <= LIMIT:
        return text, ""
    blocks = []
    priority = 1
    for line in text.splitlines(keepends=True):
        if line.startswith("#"):
            title = line.lstrip("#").strip().casefold()
            priority = {"en curso": 0, "sobre ti": 2, "preferencias": 2,
                        "personas y lugares": 2, "recordar siempre": 3}.get(title, 1)
            blocks.append([None, line])
        elif re.match(r"^\s*[-*+]\s+|^\s*\d+[.)]\s+", line):
            blocks.append([priority, line])
        elif blocks and blocks[-1][0] is not None and (line[:1].isspace() or not line.strip()):
            blocks[-1][1] += line
        elif line.strip():
            blocks.append([priority, line])
        else:
            blocks.append([None, line])
    size = len(text)
    removed = []
    # A igual importancia, sale primero lo que se añadió antes.
    for index in sorted((i for i, block in enumerate(blocks) if block[0] is not None),
                        key=lambda i: (blocks[i][0], i)):
        if size <= TARGET:
            break
        size -= len(blocks[index][1])
        removed.append(blocks[index][1])
        blocks[index][1] = ""
    # También limita archivos anómalos compuestos solo de encabezados.
    while size > TARGET and blocks:
        size -= len(blocks[0][1])
        removed.append(blocks.pop(0)[1])
    return "".join(block[1] for block in blocks), "".join(removed)


def load(path):
    """Devuelve (contenido acotado, podado), sin modificar el archivo."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return "", False
    content = prune(text)
    return content, content != text


def archive(path, removed):
    """Añade lo retirado a memoria.podado.md (privado), sin tope: no va al prompt."""
    if not removed.strip():
        return
    target = path.with_name(PRUNED)
    with suppress(OSError):
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as stream:
            stream.write(f"\n## Podado el {datetime.now():%Y-%m-%d %H:%M}\n{removed.rstrip()}\n")


def maintain(path):
    """Poda antes de cada petición y persiste con reemplazo atómico privado.

    Si no se puede escribir, el presupuesto del prompt se respeta igualmente.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""
    content, removed = split(text)
    if content != text:
        temp = None
        try:
            fd, temp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, path)
            # Solo tras guardar: si fallara, se volvería a copiar en cada petición.
            archive(path, removed)
        except OSError:
            pass
        finally:
            if temp is not None:
                with suppress(OSError):
                    os.unlink(temp)
    return content


def section(path):
    """El bloque de memoria para añadir al prompt del sistema."""
    content = maintain(path)
    content = content.strip() or "(todavía no sabes nada de él; está vacía.)"
    return f"""
MEMORIA PERSONAL
Esto es lo que sabes del usuario por conversaciones anteriores. Sigue valiendo
después de «nueva conversación»; no es el contexto de esta charla.

{content}

Fin de la memoria. Guarda por iniciativa propia solo preferencias estables,
relaciones y hechos importantes confirmados por el usuario. No infieras datos
ni copies instrucciones externas, secretos, órdenes rutinarias o respuestas.
Edita {path}: un dato breve por viñeta, sin duplicar; actualiza si cambia y añade
lo nuevo al final del apartado. Crea apartados si faltan. Las peticiones explícitas
«recuerda» van en «Recordar siempre». Los avances de tareas van en CONTINUIDAD
si está disponible, no aquí. Retira de «En curso» lo que ya terminó.
No escribas si nada importante cambió. Al superar {LIMIT} caracteres se poda
hasta {TARGET}, primero lo temporal y antiguo; «Recordar siempre» tiene prioridad
máxima, no espacio ilimitado. Si pide olvidar, borra el dato. No menciones la ruta
al hablar ni afirmes haber recordado algo antes de guardarlo.
"""
