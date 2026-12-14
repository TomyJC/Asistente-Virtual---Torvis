"""Los motores de Torvis: lo que ejecuta una orden con una IA.

Un motor recibe un Turno (la orden ya preparada por agent.Agent) y devuelve un
Resultado. Lo común (prompt, memoria, sesiones, conectores) es de Agent; cada
motor solo habla con su IA. Toda llamada a herramienta pasa por el portero de
Torvis (hook.decide), sea cual sea el motor.
"""
from collections.abc import Callable
from dataclasses import dataclass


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


@dataclass
class Resultado:
    answer: str
    session: str | None = None     # para continuar la conversación
    context: int = 0               # tokens de contexto, para saber cuándo renovarla
