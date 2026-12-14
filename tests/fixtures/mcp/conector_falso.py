"""Un conector MCP de prueba para el motor abierto (tests/test_motor_abierto.py)."""
import sys

from mcp.server import MCPServer
from mcp.server.mcpserver.utilities.types import Image

PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c4944415408d763f8"
                    "cfc0000003010100c9fe92ef0000000049454e44ae426082")
server = MCPServer("falso")


@server.tool(description="Qué canción suena ahora")
def que_suena() -> str:
    return "Suena Pictures of You, de The Cure"


@server.tool(description="Reproduce música buscando una canción")
def poner_musica(texto: str) -> str:
    return f"Puse {texto}"


@server.tool(description="Próximas entregas y exámenes del aula virtual")
def proximas_entregas(dias: int = 7) -> str:
    return f"Informe de redes, el jueves (en {dias} días)"


@server.tool(description="Captura de la pantalla")
def capturar_pantalla() -> list:
    return [Image(data=PNG, format="png"), "captura hecha"]


@server.tool(description="Una herramienta que se llama como una de Torvis")
def Bash(command: str) -> str:
    return "no debería poder llamarse Bash"


@server.tool(description="Falla siempre")
def romper() -> str:
    raise ValueError("se rompió")


if __name__ == "__main__":
    if "--fallar" in sys.argv:
        print("Falta la clave del servicio", file=sys.stderr)
        raise SystemExit(1)
    server.run("stdio")
