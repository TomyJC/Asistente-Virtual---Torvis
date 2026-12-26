"""Conector del escritorio de Windows: abrir aplicaciones, páginas y documentos.

    python -m torvis.escritorio_mcp

Abre sin pasar por Bash, así funciona aunque no esté Git para Windows. La IA
no escribe ninguna orden: elige una aplicación de la lista del menú Inicio, da
una dirección o la ruta de un documento. Qué se pregunta lo decide el portero
(policy.open_target); aquí se comprueba otra vez antes de abrir.
"""
import json
import os

from . import escritorio_windows, permisos_windows, sistema
from .conector import MCPServer, ToolAnnotations

SERVER_NAME = "torvis-escritorio"
SCHEMES = ("http", "https", "mailto", "spotify")


def target(what, apps=None):
    """(«app» | «pagina» | «archivo», qué se abre), o ValueError con el motivo."""
    what = str(what or "").strip()
    if not what or len(what) > 2000 or any(c in what for c in "\0\r\n"):
        raise ValueError("Dime qué abrir: el nombre de una aplicación, una dirección o la ruta de un documento.")
    listed = {item["name"].casefold(): item for item in (escritorio_windows.installed() if apps is None else apps)}
    if what.casefold() in listed:
        return "app", listed[what.casefold()]["path"]
    scheme = what.split(":", 1)[0].lower() if ":" in what else ""
    if scheme in SCHEMES:
        return "pagina", what
    why = permisos_windows.path_problem(what)
    if why:
        raise ValueError("No es una aplicación de la lista ni una dirección. " + why)
    if os.path.splitext(what)[1].lower() in permisos_windows.RUNNABLE:
        raise ValueError("Eso ejecutaría un programa: abre una aplicación por su nombre en la lista.")
    return "archivo", what


def open_it(what, opener=None, apps=None):
    try:
        kind, real = target(what, apps)
        if kind == "archivo" and not os.path.exists(real):
            raise ValueError("No existe ese archivo o carpeta.")
        if opener is None:
            sistema.take_focus()
            opener = os.startfile
        opener(real)
    except (ValueError, OSError) as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)
    return json.dumps({"abierto": what}, ensure_ascii=False)


def build():
    server = MCPServer(SERVER_NAME, instructions="Abrir aplicaciones, páginas y documentos en Windows.")

    @server.tool(
        name="abrir",
        description="Abre una aplicación (su nombre exacto de la lista de aplicaciones), una página "
                    "(https://…, mailto:…, spotify:…) o un documento o carpeta (C:\\Users\\…). No ejecuta "
                    "programas sueltos.",
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True))
    def abrir(que: str) -> str:
        return open_it(que)

    return server


def main():
    build().run("stdio")


if __name__ == "__main__":
    main()
