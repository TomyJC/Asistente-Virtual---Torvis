"""Memoria personal duradera: lo que Torvis sabe de ti entre conversaciones.

Es un archivo de texto que el usuario puede leer y editar. Se inyecta en el
prompt del sistema en cada petición, así que sobrevive a «nueva conversación»,
que es justo lo que la distingue del contexto de la sesión.
"""

FILENAME = "memoria.md"

# Todo lo que haya en el archivo viaja en cada petición. El tope evita que una
# memoria que crece sin control encarezca y ralentice cada orden.
LIMIT = 8000

PLANTILLA = """# Memoria de Torvis

Lo que Torvis sabe de ti entre conversaciones. Puedes leerlo y editarlo a mano;
borrar una línea es olvidar ese dato.

Todo lo que esté aquí se envía a Claude en cada petición. No guardes contraseñas
ni nada que no quieras enviar.

## Sobre ti

## Preferencias

## Personas y lugares

## En curso
"""


def ensure(path):
    """Crea la memoria con su plantilla la primera vez."""
    if not path.exists():
        path.write_text(PLANTILLA, encoding="utf-8")
    return path


def load(path):
    """Devuelve (contenido, recortado). Una memoria ilegible no impide trabajar."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return "", False
    if len(text) <= LIMIT:
        return text, False
    # Se recorta por el final para conservar lo más antiguo, que suele ser lo
    # más estable; el usuario recibe el aviso y decide qué podar.
    return text[:LIMIT], True


def section(path):
    """El bloque de memoria para añadir al prompt del sistema."""
    content, _ = load(path)
    content = content.strip() or "(todavía no sabes nada de él; está vacía.)"
    return f"""
MEMORIA PERSONAL
Esto es lo que sabes del usuario por conversaciones anteriores. Sigue valiendo
después de «nueva conversación»; no es el contexto de esta charla.

{content}

Fin de la memoria. Para recordar algo nuevo y duradero —cómo se llama alguien de
su vida, una preferencia, un dato que vaya a repetir— añádelo con Edit a
{path}, en una línea corta bajo el apartado que le corresponda. Este archivo sí
puedes modificarlo. No guardes lo que solo importa en esta conversación, ni
contraseñas ni datos sensibles. Si te pide olvidar algo, borra esa línea. Al
hablar no menciones el archivo ni su ruta: di solamente que lo recordarás.
"""
