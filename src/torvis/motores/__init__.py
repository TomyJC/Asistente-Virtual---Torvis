"""Los motores de Torvis: lo que ejecuta una orden con una IA.

Un motor recibe un Turno (la orden ya preparada por agent.Agent) y devuelve un
Resultado. Lo común (prompt, memoria, sesiones, conectores) es de Agent; cada
motor solo habla con su IA. Toda llamada a herramienta pasa por el portero de
Torvis (hook.decide), sea cual sea el motor.
"""
from collections.abc import Callable
from dataclasses import dataclass

# Una orden sigue hasta que termina: la paran el usuario, pasar timeout segundos
# sin avanzar o repetir lo mismo sin que cambie nada. Este tope de pasos es solo
# la última barrera contra una IA que no acaba nunca.
MAX_STEPS = 1000
REPEATS = 8                 # veces seguidas la misma llamada con el mismo resultado
STUCK = ("He parado porque estaba repitiendo lo mismo sin avanzar. Puede haber cambios ya hechos. "
         "Di «sigue» si quieres que lo intente otra vez.")
HALFWAY = ("Esta tarea es muy larga y he parado a medias para no seguir sin avisarte. "
           "Di «sigue» y continúo donde lo dejé.")


class Interrupted(Exception):
    """El usuario interrumpió la tarea («Torvis, para» o el botón del panel)."""


@dataclass
class Turno:
    prompt: str                    # la orden, ya con la fecha y la hora
    instructions: str              # lo que se añade al prompt de sistema
    previous: str | None           # la sesión que continuar, si hay
    fork: bool                     # continuar una copia, no la sesión misma
    approve: Callable              # approve(herramienta, datos) → True si el usuario lo permite
    progress: Callable = print
    on_text: Callable | None = None
    cancel: object = None          # threading.Event: el usuario interrumpió
    background: bool = False       # una tarea en segundo plano

    def halfway(self, text=HALFWAY):
        """El aviso de que se paró sin terminar. También por on_text: lo que
        no pasa por ahí no se oye si Torvis ya habló durante la orden."""
        if self.on_text:
            self.on_text("\n\n" + text)
        return text


@dataclass
class Resultado:
    answer: str
    session: str | None = None     # para continuar la conversación
    context: int = 0               # tokens de contexto, para saber cuándo renovarla
