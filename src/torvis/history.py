"""Historial de conversaciones para el panel: una línea JSON por orden.

Vive en ~/.local/state/torvis/historial.jsonl con permisos 0600 y no sale del
equipo. Se recorta solo para no crecer sin límite. history.enabled = false en
la configuración lo desactiva.
"""
import json
import os
import time
from pathlib import Path

FILENAME = "historial.jsonl"
KEEP = 500          # entradas que se conservan al recortar
TRIM_AT = 1000      # se recorta al pasar de aquí, no en cada escritura


class History:
    def __init__(self, path, enabled=True):
        self.path = Path(path)
        self.enabled = enabled

    def append(self, you, torvis, ok=True, now=None):
        if not self.enabled:
            return
        entry = {"time": int(now if now is not None else time.time()), "you": you,
                 "torvis": torvis, "ok": bool(ok)}
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._trim()

    def _trim(self):
        lines = self.path.read_text(encoding="utf-8").splitlines()
        if len(lines) <= TRIM_AT:
            return
        temp = self.path.with_name(self.path.name + ".tmp")
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write("\n".join(lines[-KEEP:]) + "\n")
        os.replace(temp, self.path)

    def recent(self, limit=50):
        """Las últimas entradas, la más reciente al final. Una línea dañada se
        salta en vez de estropear el panel."""
        if not self.path.exists():
            return []
        entries = []
        for line in self.path.read_text(encoding="utf-8").splitlines()[-limit:]:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                entries.append(entry)
        return entries
