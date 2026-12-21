"""Sin IA: Torvis recién instalado, antes de elegir una.

Torvis arranca igual para poder abrir su ventana, que es donde se elige. Hasta
entonces, a cada orden contesta qué falta. No usa herramientas ni guarda nada.
"""
from . import Resultado


class NoEngine:
    name = "ninguna IA"
    sessions = False

    def __init__(self, reason):
        self.reason = reason

    def system_prompt(self):
        return ""

    def run(self, turn):
        if turn.on_text:
            turn.on_text(self.reason)
        return Resultado(self.reason)
