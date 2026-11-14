"""Historial de conversaciones para el panel: una línea JSON por orden.

Vive en ~/.local/state/torvis/historial.jsonl con permisos 0600 y no sale del
equipo. Se recorta solo para no crecer sin límite. history.enabled = false en
la configuración lo desactiva.
"""
import json
import os
import re
import time
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

FILENAME = "historial.jsonl"
# Unas 80 órdenes al día: 4000 son unas siete semanas (~2,5 MB), para que
# buscar_historial encuentre lo de semanas anteriores. Nada de esto viaja en el
# prompt; solo lo que devuelva una búsqueda.
KEEP = 4000         # entradas que se conservan al recortar
TRIM_AT = 5000      # se recorta al pasar de aquí, no en cada escritura

# Lo que devuelve una búsqueda: acotado para que no se coma el contexto.
SEARCH_RESULTS = 6
SEARCH_BUDGET = 4000   # caracteres en total (~1100 tokens)
SNIPPET = 500          # de cada respuesta, alrededor de lo encontrado
ASKED = 250            # de cada orden
STOPWORDS = set("""a al algo ante antes como con cual cuando de del desde donde el ella ellas ellos
en entre era eres es esa ese eso esta este esto estas estos fue ha has hay la las le les lo los mas me
mi mis muy nada ni no nos o otra otro para pero por porque que quien se sea si sin sobre su sus tambien
te ti tu tus un una uno unos unas y ya yo dijiste dije explicaste hablamos hicimos ayer hoy dime
acuerdas recuerdas oye torvis estamos estabamos estaba estuvimos estabas haciendo hacer
hablando tema cosa""".split())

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


def fold(text):
    """Minúsculas y sin tildes: «Fragmentación» encuentra «fragmentacion»."""
    text = unicodedata.normalize("NFD", str(text or "").casefold())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def terms(query):
    """Las palabras con contenido de la consulta, como raíces: «particiones»
    también encuentra «partición»."""
    words = [w for w in re.findall(r"[a-z0-9]+", fold(query)) if w not in STOPWORDS and len(w) > 2]
    return list(dict.fromkeys(w if len(w) < 6 else w[:max(5, len(w) - 3)] for w in words))


def _clip(text, limit, around=None):
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    start = 0
    if around is not None:
        start = max(0, min(around - limit // 3, len(text) - limit))
    piece = text[start:start + limit].strip()
    return ("…" if start else "") + piece + ("…" if start + limit < len(text) else "")


def search(entries, query="", days=30, day=None, now=None):
    """Las conversaciones pasadas que mejor coinciden, para buscar_historial.

    query: palabras a buscar (vacío lista lo de ese día). days: cuántos días
    atrás mirar. day: un día concreto (date), en vez de los últimos días.
    Puntúa por cuántas palabras distintas aparecen y, a igualdad, lo más
    reciente; devuelve en orden cronológico con un presupuesto total.
    """
    now = time.time() if now is None else now
    wanted = terms(query)
    if day is not None:
        start = datetime.combine(day, datetime.min.time()).timestamp()
        end = (datetime.combine(day, datetime.min.time()) + timedelta(days=1)).timestamp()
    else:
        start, end = now - days * 86400, now + 1
    scored = []
    for entry in entries:
        when = entry.get("time")
        if not isinstance(when, (int, float)) or not start <= when < end:
            continue
        text = fold(entry.get("you")) + " " + fold(entry.get("torvis"))
        score = sum(1 for t in wanted if re.search(r"\b" + re.escape(t), text))
        if wanted and not score:
            continue
        scored.append((score, when, entry))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    if not wanted:   # un día sin palabras: lo último de ese día cabe mejor
        scored.sort(key=lambda item: item[1], reverse=True)
    results, size = [], 0
    for _score, when, entry in scored:
        answer = " ".join(str(entry.get("torvis") or "").split())
        folded = fold(answer)
        hits = [m.start() for t in wanted for m in [re.search(r"\b" + re.escape(t), folded)] if m]
        item = {"fecha": datetime.fromtimestamp(when).strftime("%Y-%m-%d %H:%M"),
                "usuario": _clip(entry.get("you"), ASKED),
                "torvis": _clip(answer, SNIPPET, min(hits) if hits else None)}
        cost = sum(len(v) for v in item.values())
        if size + cost > SEARCH_BUDGET:
            break
        results.append(item)
        size += cost
        if len(results) >= SEARCH_RESULTS:
            break
    results.sort(key=lambda item: item["fecha"])
    return results
