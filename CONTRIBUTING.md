# Desarrollar Torvis

¿Un fallo o una idea? Abre un [issue](https://github.com/TomyJC/Asistente-Virtual---Torvis/issues) y di tu sistema y
escritorio. Si es un fallo, añade lo que salga en el registro, sin datos personales.

Para cambiar el código, abre un pull request pequeño que pase las pruebas y ruff. El código, los
comentarios y los textos van en español; los textos que se ven, también en inglés. Lo que aportes se
publica con la licencia de Torvis, la GPL-3.0.

Hace falta [uv](https://docs.astral.sh/uv/) y Python 3.12, 3.13 o 3.14 (si no lo tienes, uv lo baja).

```sh
uv sync --extra correo --extra huella --extra pantalla --extra moodle --extra interfaz
                                                  # con GPU NVIDIA, también --extra cuda
uv run --no-sync python -m unittest discover
uv run --no-sync ruff check
```

`uv sync` y `uv run` a secas quitan las partes que no nombres: por eso `--no-sync` y, para añadir una
sin perder las demás, `uv sync --inexact --extra …`.

Las pruebas no usan red, GPU, micrófono ni cuentas; las del panel de Noctalia necesitan `lua` 5.4 o
posterior. GitHub las ejecuta en cada subida. Los cambios se anotan en [CHANGELOG.md](CHANGELOG.md).

**Paquetes.** `python3 scripts/paquetes.py` crea en `dist/` el de apt y, en Arch, el de pacman.
`python3 scripts/paquetes.py exe` crea el instalador de Windows y necesita `makensis` (paquete `nsis`).
`python3 scripts/paquetes.py web` crea lo de Linux y el `instalar.sh` de una línea: se publican juntos.

**Comparar IA.** `scripts/medir_motores.py` da 20 órdenes reales a una IA, en una carpeta temporal, y
las corrige solo.

## Cómo está hecho

```
micrófono → audio.py (Whisper) → app.py → agent.py → motores/ (la IA) → narrator.py (voz)
                                                        │
                                       hook.py: cada herramienta pasa por el portero
```

| En `src/torvis/` | Qué hace |
| --- | --- |
| `cli.py`, `app.py`, `service.py` | Órdenes y arranque; el bucle de la conversación; el servicio |
| `audio.py`, `eco.py`, `vad.py`, `huella.py` | Micrófono, eco, detección de voz y huella |
| `narrator.py`, `tts.py`, `voces.py` | Decir las respuestas frase a frase, y las voces |
| `agent.py`, `tareas.py` | Preparar cada orden y las tareas en segundo plano |
| `motores/` | Una IA por archivo: Claude Code, ChatGPT, Codex, Gemini, Copilot, Grok, Ollama… |
| `hook.py`, `policy.py`, `cotidiano.py`, `automatico.py` | El portero y sus reglas |
| `memory.py`, `continuity.py`, `history.py`, `learned.py` | Memoria, pendientes, historial y uso de las aplicaciones |
| `pantalla*.py`, `apps_*.py`, `oido.py` | Pantalla, botones de las aplicaciones y sonido del equipo |
| `navegador*.py`, `extension/` | La extensión del navegador |
| `catalogo*.py`, `fuentes.py`, `mcp_propios.py`, `lanzador.py` | Integraciones: las de Torvis, las de otros programas y las tuyas |
| `moodle.py`, `notas.py`, `agenda.py`, `resumen.py` | Moodle, Excel de notas, agenda y resumen del día |
| `escritorio.py`, `atajos.py`, `sistema.py` | Lo que cambia entre escritorios y entre Linux y Windows |
| `interfaz/`, `noctalia_plugin/` | La ventana (Qt) y el panel de Noctalia, que hablan con Torvis por `events.py` |
| `instalador.py`, `instalar.py` | Instalar y quitar Torvis; los programas de las integraciones |

`hook.py` se ejecuta con cada herramienta que usa Claude Code. Por eso él y lo que importa solo usan la
biblioteca estándar.
