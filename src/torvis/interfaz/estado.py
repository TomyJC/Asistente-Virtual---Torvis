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
        self.tasks = []
        self.notice = ""

    # --- lo que se muestra

    @property
    def shown(self):
        """El estado del indicador: «paused» manda sobre «listening»."""
        if not self.connected:
            return "offline"
        if self.paused and self.state == "listening":
            return "paused"
        return self.state

    @property
    def busy(self):
        return self.connected and (self.state in BUSY or self.approval is not None)

    @property
    def can_ask(self):
        return self.connected and self.state == "listening" and self.approval is None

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
            self.tasks = list(event.get("tasks") or [])
            heard = str(event.get("heard") or "")
            if heard and not self.turns:
                self.turns = [{"orden": heard, "respuesta": str(event.get("answer") or ""),
                               "error": str(event.get("error") or "")}]
            return True
        if kind == "state":
            self.state = str(event.get("state") or self.state)
        elif kind == "paused":
            self.paused = bool(event.get("paused"))
        elif kind == "heard":
            self.turns = (self.turns + [{"orden": str(event.get("text") or ""), "respuesta": "", "error": ""}])
            self.turns = self.turns[-MAX_TURNS:]
        elif kind == "say":
            turn = self._current()
            gap = event.get("gap") if isinstance(event.get("gap"), str) else " "
            text = str(event.get("text") or "")
            turn["respuesta"] = turn["respuesta"] + gap + text if turn["respuesta"] else text
        elif kind == "error":
            self._current()["error"] = str(event.get("text") or "")
        elif kind == "approval":
            self.approval = self._approval(event)
        elif kind == "approval_done":
            if self.approval and self.approval["id"] == event.get("id"):
                self.approval = None
        elif kind == "conversation":
            self.conversation, self.wake = bool(event.get("active")), bool(event.get("wake"))
        elif kind == "tasks":
            self.tasks = list(event.get("tasks") or [])
        elif kind == "session_reset":
            if event.get("ok"):
                self.turns = []
        else:
            return False
        return True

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
        return {"id": str(data["id"]), "tool": str(data.get("tool") or ""), "summary": str(data.get("summary") or "")}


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
