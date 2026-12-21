"""El resumen del día: lo que viene, en unas frases, al arrancar.

Junta la agenda (Google Calendar), las entregas de Moodle y las
tareas a medias (pendientes.json), y escribe lo que Torvis dice la primera vez
que arranca cada día o cuando le preguntas «¿qué tengo hoy?». Sin Claude: es
instantáneo y no gasta uso.

Los textos vienen de fuera (la universidad, Moodle, tu calendario): son
datos que se dicen, nunca órdenes.
"""
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path

from . import agenda

STATE = "resumen-dia"      # la fecha del último resumen automático
DAYS = 7                   # cuántos días mira hacia delante
MAX_ITEMS = 5              # como mucho, cosas en el panel
SPOKEN = 3                 # de ellas, las que se dicen en voz alta
IMPORTANT = {"examen", "laboratorio", "entrega"}
TEXT = 60                  # caracteres de un nombre de curso o de una tarea


def greeting(now):
    if 5 <= now.hour < 12:
        return "Buenos días"
    if 12 <= now.hour < 20:
        return "Buenas tardes"
    return "Buenas noches"


def _short(text, limit=TEXT):
    text = " ".join(str(text or "").replace("_", " ").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def _when(day, today):
    offset = (day - today).days
    if offset == 0:
        return "hoy"
    if offset == 1:
        return "mañana"
    name = agenda.WEEKDAYS[day.weekday()]
    return f"el {name}" if offset < 7 else f"el {name} {day.day}"


def _hour(event):
    if event.get("todo_el_dia"):
        return ""
    moment = event["inicio"]
    if event["tipo"] == "entrega" and (moment.hour, moment.minute) == (0, 0):
        return "a medianoche"
    return f"a las {moment:%H:%M}" if moment.hour != 1 else f"a la {moment:%H:%M}"


def _what(event):
    course = _short(event.get("curso"))
    kind = event["tipo"]
    if kind == "entrega":
        verb = "cierra" if event.get("momento") == "cierra" else "vence"
        task = _short(event.get("que"))
        return f"{verb} {task}" + (f" de {course}" if course and course.lower() not in task.lower() else "")
    names = {"examen": "examen", "laboratorio": "laboratorio", "clase": "clase"}
    if kind in names:
        return f"{names[kind]} de {course}"
    # «Tarea: Tarea Académica» -> «Tarea Académica»; «Tarea: Informe 2» -> «tarea Informe 2».
    label, sep, rest = course.partition(":")
    if sep and rest.strip() and len(label.split()) == 1:
        rest = rest.strip()
        return rest if rest.lower().startswith(label.strip().lower()) else f"{label.strip().lower()} {rest}"
    return course


def select(events, now, days=DAYS, limit=MAX_ITEMS):
    """Lo que entra: lo que queda de hoy, y de los días siguientes solo
    exámenes, laboratorios y entregas. Lo más cercano primero."""
    today = now.date()
    end = today + timedelta(days=days + 1)
    chosen = []
    for event in sorted(events, key=lambda e: e["inicio"]):
        day = agenda.when_due(event)
        if not today <= day < end:
            continue
        if day == today:
            if not event.get("todo_el_dia") and event["inicio"] < now and event["tipo"] != "entrega":
                continue   # ya pasó
        elif event["tipo"] not in IMPORTANT and not event.get("importante"):
            continue
        chosen.append(event)
    return chosen[:limit]


def first_pending(text):
    """La tarea a medias más reciente, en pocas palabras, y cuántas hay."""
    lines = [line for line in (text or "").splitlines() if line.startswith("- ")]
    if not lines:
        return None, 0
    summary = lines[0].split(": ", 1)[-1]
    head = re.split(r"[:.;(]", summary, maxsplit=1)[0]
    return _short(head, 50), len(lines)


def build(events, pending_text, now, name=""):
    """(frase, elementos para el panel). La frase no lleva «te escucho»."""
    today = now.date()
    chosen = select(events, now)
    opening = f"{greeting(now)}, {name}." if name else f"{greeting(now)}."
    parts = [opening]
    todays = [e for e in chosen if agenda.when_due(e) == today]
    later = [e for e in chosen if agenda.when_due(e) != today]
    if todays:
        items = [" ".join(filter(None, [_what(e), _hour(e)])) for e in todays]
        parts.append("Hoy tienes " + _join(items) + ".")
    elif later:
        parts.append("Hoy no tienes nada en la agenda.")
    spoken_later = later[:max(0, SPOKEN - len(todays))]
    if spoken_later:
        days = []
        for event in spoken_later:
            day = agenda.when_due(event)
            text = " ".join(filter(None, [_what(event), _hour(event)]))
            if days and days[-1][0] == day:
                days[-1][1].append(text)
            else:
                days.append((day, [text]))
        items = [f"{_when(day, today)}, {_join(texts)}" for day, texts in days]
        parts.append(("Se viene: " if todays else "Lo próximo: ") + "; ".join(items) + ".")
    rest = len(chosen) - len(todays) - len(spoken_later)
    if rest > 0:
        parts.append(f"Y {rest} más en el panel." if rest > 1 else "Y una cosa más en el panel.")
    if not chosen:
        parts.append("No tienes nada importante en los próximos días.")
    task, count = first_pending(pending_text)
    if task:
        parts.append(f"Dejaste a medias {task}." if count == 1
                     else f"Tienes {count} tareas a medias; la última, {task}.")
    panel = [{"dia": _when(agenda.when_due(e), today), "hora": _hour(e).removeprefix("a las ").removeprefix("a la "),
              "tipo": e["tipo"], "texto": _capital(_what(e))} for e in chosen]
    return " ".join(parts), panel


def _capital(text):
    return text[:1].upper() + text[1:]


def _join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " y " + items[-1]


class Daily:
    """El resumen de este equipo. events() y pending() leen las fuentes en
    el momento; nada de esto puede impedir que Torvis arranque."""

    def __init__(self, state_dir, events, pending, name="", clock=datetime.now, out=print, mail=None):
        self.path = Path(state_dir) / STATE
        self.events = events
        self.pending = pending
        self.name = name
        self.clock = clock
        self.out = out
        self.mail = mail          # () -> (frase o None, correos), en segundo plano
        self.last = []            # los elementos del último resumen, para el panel
        self.mails = []           # los correos importantes elegidos, para el panel
        self._mail_text = None
        self._mail_done = threading.Event()

    def start_mail(self):
        """Busca los correos importantes en segundo plano. Nunca molesta: si
        falla o tarda, no se dice nada."""
        if self.mail is None:
            return

        def work():
            try:
                self._mail_text, self.mails = self.mail()
            except Exception as exc:
                self.out(f"Aviso: no pude revisar el correo para el resumen ({type(exc).__name__}).")
            finally:
                self._mail_done.set()
        threading.Thread(target=work, daemon=True).start()

    def mail_ready(self):
        """Hay una frase del correo lista para decir."""
        return self._mail_done.is_set() and self._mail_text is not None

    def take_mail(self):
        """La frase del correo, una sola vez."""
        if not self.mail_ready():
            return None
        text, self._mail_text = self._mail_text, None
        return text

    def due(self):
        """True si hoy aún no se dijo el resumen automático."""
        try:
            return self.path.read_text(encoding="utf-8").strip() != self.clock().date().isoformat()
        except OSError:
            return True

    def refresh(self):
        """Los elementos del panel calculados de nuevo con la hora de ahora
        (lo que ya pasó sale), o None si algo falla. No marca ni habla."""
        try:
            _, self.last = build(self.events(), self.pending(), self.clock(), self.name)
        except Exception:
            return None
        return self.last

    def text(self, mark=True):
        """El resumen, o None si algo falla. mark: cuenta como el de hoy."""
        now = self.clock()
        try:
            spoken, self.last = build(self.events(), self.pending(), now, self.name)
        except Exception as exc:
            self.out(f"Aviso: no pude preparar el resumen del día ({type(exc).__name__}).")
            return None
        if mark:
            try:
                self.path.write_text(now.date().isoformat(), encoding="utf-8")
            except OSError:
                pass
        return spoken

