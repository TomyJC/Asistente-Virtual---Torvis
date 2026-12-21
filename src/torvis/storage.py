"""Escritura de estado en disco. Solo biblioteca estándar: lo usa el hook."""
import json
import os
import tempfile
from contextlib import suppress


def atomic_json(path, data):
    """Escribe JSON de forma atómica con permisos 0600.

    El temporal lleva un nombre único por escritura. Con un nombre fijo, un
    archivo huérfano de un cierre abrupto anterior impedía para siempre toda
    escritura a esa ruta, y session.json y ultima-operacion.json tienen nombre
    fijo: una interrupción a destiempo rompía la sesión y las autorizaciones.
    """
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(temp)
        raise
