"""Conector de multimedia: servidor MCP que lanza el motor (Claude Code hoy).

    python -m torvis.multimedia_mcp [--preferido spotifast]

Controla cualquier reproductor por MPRIS y busca música con el reproductor
que sepa hacerlo (multimedia.ADAPTERS). Son acciones de bajo riesgo: Torvis
las aprueba sin preguntar.
"""
import argparse
import json

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from . import multimedia, sistema

SERVER_NAME = "torvis-multimedia"


def answer(function, *args):
    try:
        result = function(*args)
    except multimedia.MediaError as exc:
        result = {"error": str(exc)}
    return json.dumps(result, ensure_ascii=False)


def build(preferred=None):
    windows = sistema.WINDOWS
    media = multimedia.WindowsMedia() if windows else multimedia.Media(preferred=preferred)
    server = MCPServer(
        SERVER_NAME,
        instructions=f"Música, vídeo{' y volumen' if windows else ''} del usuario en cualquier reproductor. "
                     "Úsalo en vez de Bash.")

    @server.tool(
        name="que_suena",
        description="Dice qué reproductor hay abierto, si está sonando o en pausa, y la canción: título, "
                    "artista y álbum.",
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False))
    def que_suena() -> str:
        return answer(media.now_playing)

    @server.tool(
        name="controlar_musica",
        description="Controla el reproductor que suena. accion: "
                    + ", ".join(multimedia.ACTIONS) + ". «reproducir» prioriza el reproductor "
                    "preferido y las aplicaciones de música frente al navegador; abre y espera "
                    "al reproductor si hace falta. Devuelve el estado real después. Con "
                    "sin_confirmar no anuncies éxito ni repitas automáticamente la orden.",
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False))
    def controlar_musica(accion: str) -> str:
        return answer(media.control, accion)

    @server.tool(
        name="poner_musica",
        description="Busca y reproduce música; abre el reproductor si hace falta. buscar: lo que pidió el "
                    "usuario, como «pictures of you the cure» o «soda stereo». tipo: "
                    + ", ".join(multimedia.KINDS) + " (por defecto cancion; un artista, álbum o lista se "
                    "reproduce desde el principio). Si el usuario no dice qué, no la uses: usa "
                    "controlar_musica con reproducir. Devuelve lo que suena; con sin_confirmar, el "
                    "reproductor no confirmó la reproducción: dilo así, no anuncies éxito. Es para Spotify y "
                    "los reproductores del equipo: si el usuario nombra YouTube u otra web, no la uses; ábrelo en "
                    "su navegador (buscar o ir_a) y pulsa el vídeo.",
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True))
    def poner_musica(buscar: str, tipo: str = "cancion") -> str:
        return answer(media.play, buscar, tipo)

    if windows:
        @server.tool(
            name="volumen",
            description="Sube, baja o silencia el volumen del equipo. accion: subir, bajar, silenciar (silenciar "
                        "lo devuelve si ya estaba en silencio). puntos: cuánto subir o bajar, de 0 a 100; por "
                        "defecto 10.",
            annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False))
        def volumen(accion: str, puntos: int = 10) -> str:
            return answer(media.volume, accion, puntos)

    return server


def main(argv=None):
    parser = argparse.ArgumentParser(prog="torvis.multimedia_mcp")
    parser.add_argument("--preferido", help="Reproductor preferido (por ejemplo spotifast)")
    args = parser.parse_args(argv)
    build(args.preferido).run("stdio")


if __name__ == "__main__":
    main()
