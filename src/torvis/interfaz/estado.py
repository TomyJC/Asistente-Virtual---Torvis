"""Lo que muestra la interfaz, a partir de los eventos de Torvis.

Sin Qt, para poder probarlo sin pantalla. La conversación vive solo en
memoria: el historial ya lo guarda Torvis si el usuario lo tiene activado.
"""
import json
import os
from pathlib import Path

MAX_TURNS = 40
BUSY = {"thinking", "speaking", "approval", "hearing", "enrolling"}
TRANSLATIONS = Path(__file__).resolve().parent.parent / "noctalia_plugin" / "translations"


class Estado:
    def __init__(self):
        self.connected = False
        self.state = "offline"
        self.paused = False
        self.approval = None
        self.turns = []
        self.conversation = False
        self.wake = False
        self.reset_pending = False       # empezando una conversación nueva
        self.tasks = []
        self.order = ""
        self.error = ""
        self.microphone = ""
        self.day = {"items": [], "correos": []}
        self.listening = {"active": False, "since": "", "lines": [], "error": ""}
        self.level = (0.0, 0.0)

    # --- lo que se muestra

    @property
    def shown(self):
        """El estado que se ve, con el mismo orden que el panel de Noctalia."""
        if not self.connected:
            return "offline"
        if self.approval is not None:
            return "approval"
        if self.error:
            return "error"
        if self.paused and self.state in ("listening", "starting"):
            return "paused"
        if self.state == "listening" and self.conversation:
            return "hearing"
        return self.state

    @property
    def busy(self):
        return self.connected and (self.state in BUSY or self.approval is not None)

    @property
    def can_ask(self):
        return self.connected and self.state == "listening" and self.approval is None \
            and not self.reset_pending

    # --- eventos

    def disconnected(self):
        self.__init__()

    def apply(self, event):
        """Aplica un evento del bus. Devuelve True si algo visible cambió."""
        kind = event.get("event") if isinstance(event, dict) else None
        if kind == "snapshot":
            self.connected = True
            self.state = str(event.get("state") or "starting")
            self.paused = bool(event.get("paused"))
            self.approval = self._approval(event.get("approval"))
            self.conversation, self.wake = bool(event.get("conversation")), bool(event.get("wake"))
            self.reset_pending = event.get("reset_pending") is True
            self._tasks(event)
            self.error = str(event.get("error") or "")
            self.microphone = str(event.get("microphone") or "")
            self.day = self._day(event.get("day"))
            self.listening = self._listening(event.get("listening"))
            heard = str(event.get("heard") or "")
            if heard and not self.turns:
                self.turns = [{"orden": heard, "respuesta": str(event.get("answer") or ""),
                               "error": str(event.get("error") or "")}]
            return True
        if kind == "state":
            self.state = str(event.get("state") or self.state)
            if self.state != "listening":
                self.level = (0.0, 0.0)      # el micrófono deja de medirse
        elif kind == "paused":
            self.paused = bool(event.get("paused"))
        elif kind == "heard":
            self.error = ""
            self.turns = (self.turns + [{"orden": str(event.get("text") or ""), "respuesta": "", "error": ""}])
            self.turns = self.turns[-MAX_TURNS:]
        elif kind == "say":
            turn = self._current()
            gap = event.get("gap") if isinstance(event.get("gap"), str) else " "
            text = str(event.get("text") or "")
            turn["respuesta"] = turn["respuesta"] + gap + text if turn["respuesta"] else text
        elif kind == "error":
            self.error = self._current()["error"] = str(event.get("text") or "")
        elif kind == "approval":
            self.approval = self._approval(event)
        elif kind == "approval_done":
            if self.approval and self.approval["id"] == event.get("id"):
                self.approval = None
        elif kind == "conversation":
            self.conversation, self.wake = bool(event.get("active")), bool(event.get("wake"))
        elif kind == "tasks":
            self._tasks(event)
        elif kind == "microphone":
            self.microphone = str(event.get("name") or "")
        elif kind == "day":
            self.day = self._day(event)
        elif kind == "listening":
            self.listening = self._listening(event)
        elif kind == "session_reset":
            self.reset_pending = False
            if event.get("ok"):
                self.turns, self.error = [], ""
        else:
            return False
        return True

    def _tasks(self, event):
        self.tasks = [t for t in event.get("tasks") or [] if isinstance(t, dict)]
        self.order = str(event.get("order") or "")

    @staticmethod
    def _day(data):
        """Tu día, ya como filas: icono, texto y detalle."""
        data = data if isinstance(data, dict) else {}
        glyphs = {"examen": "school", "laboratorio": "flask", "entrega": "clock", "clase": "book"}
        return {"items": [{"glyph": glyphs.get(i.get("tipo"), "calendar"), "texto": str(i.get("texto") or ""),
                           "detalle": " · ".join(str(i[k]) for k in ("dia", "hora") if i.get(k))}
                          for i in data.get("items") or []],
                "correos": [{"glyph": "mail", "texto": str(m.get("asunto") or ""), "detalle": str(m.get("de") or "")}
                            for m in data.get("correos") or []]}

    @staticmethod
    def _listening(data):
        """Oír el equipo: las tres últimas frases."""
        data = data if isinstance(data, dict) else {}
        return {"active": data.get("active") is True, "since": str(data.get("since") or ""),
                "lines": [str(line.get("texto") or "") for line in (data.get("lines") or [])[-3:]],
                "error": str(data.get("error") or "")}

    @property
    def last_answer(self):
        """La última respuesta en un solo párrafo, para la vista previa."""
        return next((" ".join(t["respuesta"].split()) for t in reversed(self.turns) if t["respuesta"]), "")

    def _current(self):
        """El turno al que va la respuesta; si Torvis habla sin orden (un
        aviso al arrancar), uno nuevo sin orden."""
        if not self.turns or self.turns[-1]["respuesta"] and self.state == "listening":
            self.turns = (self.turns + [{"orden": "", "respuesta": "", "error": ""}])[-MAX_TURNS:]
        return self.turns[-1]

    @staticmethod
    def _approval(data):
        if not isinstance(data, dict) or not data.get("id"):
            return None
        return {"id": str(data["id"]), "tool": str(data.get("tool") or ""), "summary": str(data.get("summary") or ""),
                "detail": str(data.get("detail") or "")}


def language(env=None):
    env = os.environ if env is None else env
    value = env.get("LC_ALL") or env.get("LC_MESSAGES") or env.get("LANG") or ""
    return "en" if value.lower().startswith("en") else "es"


def translations(lang=None):
    """Los textos del plugin de Noctalia: una sola traducción para los dos
    frontends. Lo que falte en inglés sale en español."""
    base = json.loads((TRANSLATIONS / "es.json").read_text(encoding="utf-8"))
    if (lang or language()) == "en":
        base.update(json.loads((TRANSLATIONS / "en.json").read_text(encoding="utf-8")))
    return base


def tr(table, key, **values):
    text = table.get(key, key)
    for name, value in values.items():
        text = text.replace("{" + name + "}", str(value))
    return text
