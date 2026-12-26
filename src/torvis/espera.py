"""Qué decir mientras una orden larga sigue en marcha, para que el silencio no parezca un fallo.

Lo decide Torvis, no la IA: no gasta tokens ni retrasa el trabajo. Solo habla tras un rato
callado, así que en una orden rápida no dice nada de más.
"""
import time

FIRST = 8            # segundos callado antes del primer aviso (casi dos de cada tres órdenes acaban antes)
AGAIN = (60, 180)    # y antes del segundo y de los siguientes
WORKING = "Estoy en ello."
STILL = "Sigo en ello."
# Cómo empieza el nombre de la herramienta → qué está haciendo.
DOING = (("mcp__torvis-navegador__", "Lo estoy mirando en el navegador."),
         ("mcp__torvis-pantalla__", "Estoy en ello, con la pantalla."),
         ("mcp__torvis-moodle__", "Lo estoy mirando en tu Moodle."),
         ("WebSearch", "Lo estoy buscando en internet."),
         ("WebFetch", "Lo estoy mirando en internet."))
HEARING = "mcp__torvis-oido__"


class Espera:
    """Una orden en marcha. due() se pregunta a menudo y contesta casi siempre None."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.since = clock()
        self.told = 0
        self.tool = ""

    def using(self, tool):
        self.tool = str(tool or "")

    def spoke(self):
        """Se acaba de oír a Torvis (la IA o una autorización): empieza a contar otra vez."""
        self.since = self.clock()
        self.told = max(self.told, 1)

    def due(self, hearing=False):
        """La frase que toca decir ahora, o None. hearing: Torvis está oyendo lo que suena en el
        equipo, y su voz lo taparía."""
        limit = FIRST if not self.told else AGAIN[min(self.told, len(AGAIN)) - 1]
        if self.clock() - self.since < limit or hearing or self.tool.startswith(HEARING):
            return None
        self.since = self.clock()
        self.told += 1
        if self.told > 1:
            return STILL
        return next((text for start, text in DOING if self.tool.startswith(start)), WORKING)
