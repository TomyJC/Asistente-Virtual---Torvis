"""Arranca un MCP de otra herramienta tal como lo define ella, lanzado como

    python -m torvis.lanzador --desde claude-code.packet-tracer

o un paquete del catálogo de Torvis, en su versión fijada (catalogo.py):

    python -m torvis.lanzador --catalogo google [--nivel leer]

Un MCP propio remoto (--desde torvis.<id>) no se ejecuta: el lanzador hace de
puente stdio ↔ HTTP y añade sus cabeceras con clave desde el llavero.

Lee su definición del archivo de esa herramienta en este momento
(fuentes.py), entorno incluido. Ese entorno puede llevar tokens, así que solo
llega al servidor: nunca a los argumentos (visibles en /proc/*/cmdline), ni a
un archivo, ni al motor, que podría leerlo y llevarlo al modelo.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

from . import catalogo, fuentes, sistema


def _usable(identifier):
    if not fuentes.ID.fullmatch(identifier or ""):
        raise ValueError(f"Identificador no válido: «{identifier}».")
    item = fuentes.find(identifier)
    if item is None:
        raise ValueError(f"«{identifier}» ya no está en su herramienta.")
    if item["motivo"]:
        raise ValueError(f"«{identifier}»: {item['motivo']}")
    return item


def own(identifier, item):
    """La definición de un MCP propio, con el sello comprobado justo antes de
    arrancar (entre el panel y este momento alguien pudo editar el archivo)."""
    from . import mcp_propios
    session_bus(os.environ)   # el llavero necesita el bus de sesión
    entry = mcp_propios.find(item["spec"]["propio"]["id"])
    if entry is None or not mcp_propios.sealed(entry):
        raise ValueError(f"«{identifier}» cambió fuera del panel: revísalo en Integraciones.")
    return entry


def remote(identifier):
    """(dirección, cabeceras, auth) de un MCP remoto, o None si no lo es. Uno
    de otra herramienta va sin cabeceras (con ellas no se ofrece). auth es el
    OAuth del SDK con la sesión del llavero (sin navegador)."""
    if not (identifier or "").startswith("torvis."):
        spec = _usable(identifier)["spec"]
        return (spec["url"], {}, None) if fuentes.kind_of(spec) != "stdio" else None
    from . import mcp_propios
    item = _usable(identifier)
    if not mcp_propios.remote(item["spec"]["propio"]):
        return None
    entry = own(identifier, item)
    auth = None
    if mcp_propios.oauth(entry):
        from . import mcp_oauth
        auth = mcp_oauth.provider(entry, mcp_oauth.Storage(entry))
    return entry["url"], mcp_propios.secrets(entry), auth


def imported(identifier):
    """(orden, entorno, carpeta) de un servidor de otra herramienta."""
    item = _usable(identifier)
    if item["fuente"] == "torvis":
        # Propio: las variables salen del llavero, nunca del archivo ni de los argumentos.
        from . import mcp_propios
        entry = own(identifier, item)
        if mcp_propios.remote(entry):
            raise ValueError(f"«{identifier}» es remoto: se arranca como puente.")
        env = os.environ.copy()
        env.update(mcp_propios.secrets(entry))
        return [entry["comando"], *entry["args"]], env, None
    command, args, extra, cwd = fuentes.launch_spec(item)
    env = os.environ.copy()
    env.update(extra)
    return [command, *args], env, cwd


def data_dir(environ=None):
    """Donde Torvis instala lo que necesitan los paquetes (respeta XDG_DATA_HOME)."""
    return sistema.data_home(environ) / "torvis"


def program(name, environ=None):
    """Un programa del sistema o, si falta, el que instaló Torvis en su carpeta."""
    environ = os.environ if environ is None else environ
    found = shutil.which(name, path=environ.get("PATH"))
    if found:
        return found
    local = data_dir(environ) / "runtime" / "bin" / name
    return str(local) if local.is_file() and os.access(local, os.X_OK) else None


def uvx(environ=None):
    """La orden que hace de uvx, o []. El instalador de Windows solo trae uv, junto
    al entorno de Python de Torvis: «uv tool run» es lo mismo que uvx."""
    environ = os.environ if environ is None else environ
    if found := program("uvx", environ):
        return [found]
    uv = shutil.which("uv", path=environ.get("PATH"))
    if not uv and sistema.WINDOWS and (own := Path(sys.prefix).parent / "uv.exe").is_file():
        uv = str(own)
    return [uv, "tool", "run"] if uv else []


def available(name, environ=None):
    """Si está un programa que pide un paquete del catálogo."""
    return bool(uvx(environ) if name == "uvx" else program(name, environ))


def fetch(identifier, environ=None):
    """Descarga ya un paquete de PyPI, al conectar la cuenta: si se bajara en la primera
    orden, los motores se cansarían de esperarlo. Si falla, se bajará entonces."""
    origin = catalogo.PAQUETES[identifier].origen
    run = uvx(environ)
    if not run or not isinstance(origin, catalogo.Uvx):
        return False
    try:
        return subprocess.run([*run, f"{origin.paquete}@{origin.version}", "--help"], env=environ, timeout=300,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def catalog(identifier, level=None, environ=None):
    """(orden, entorno) de un paquete del catálogo. Solo se arma desde
    catalogo.py: ningún argumento puede cambiar qué se ejecuta."""
    environ = dict(os.environ if environ is None else environ)
    package = catalogo.PAQUETES.get(identifier)
    if package is None:
        raise ValueError(f"«{identifier}» no está en el catálogo de Torvis.")
    origin = package.origen
    missing = [name for name in origin.requisitos() if not available(name, environ)]
    if missing:
        raise ValueError(f"{package.nombre} necesita {', '.join(missing)}, que no está instalado.")
    args = package.argumentos(level)
    if isinstance(origin, catalogo.Uvx):
        return [*uvx(environ), f"{origin.paquete}@{origin.version}", *args], environ
    entry = data_dir(environ) / "paquetes" / package.id / origin.commit / origin.entrada
    if not entry.is_file():
        raise ValueError(f"{package.nombre} no está instalado. Instálalo con: torvis --conectar {package.id}")
    from . import instalar
    node = instalar.find_node(origin.node_minimo, environ)
    if not node:
        raise ValueError(f"{package.nombre} necesita Node.js {origin.node_minimo} o posterior. "
                         f"Instálalo con: torvis --conectar {package.id}")
    return [node, str(entry), *args], environ


def alive(pid):
    return sistema.alive(pid)


def default_runtime(environ=None):
    """/run/user/<uid>, donde systemd deja XDG_RUNTIME_DIR, si es de este
    usuario y solo suya: algunos clientes MCP arrancan el servidor con un
    entorno mínimo, sin esa variable. Windows no tiene carpeta en memoria: es
    la de datos locales del usuario, que las demás cuentas no pueden leer."""
    if sistema.WINDOWS:
        return str(sistema.runtime_home(environ))
    path = f"/run/user/{os.getuid()}"
    try:
        info = os.stat(path)
    except OSError:
        return None
    return path if info.st_uid == os.getuid() and info.st_mode & 0o077 == 0 else None


def session_bus(environ):
    """El bus de sesión de D-Bus, que necesita el llavero (Secret Service).
    Con un entorno mínimo falta la variable: se usa el socket estándar de
    systemd si existe en la carpeta del usuario."""
    if environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return
    base = environ.get("XDG_RUNTIME_DIR") or default_runtime()
    if base and os.path.exists(os.path.join(base, "bus")):
        environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + os.path.join(base, "bus")


def runtime_root(environ=None):
    """Dónde van las copias de las sesiones, o None si no hay sitio seguro."""
    environ = os.environ if environ is None else environ
    base = environ.get("XDG_RUNTIME_DIR") or default_runtime(environ)
    return Path(base) / "torvis" / "conectores" if base and os.path.isdir(base) else None


def sweep(environ=None):
    """Borra las copias de arranques que murieron sin limpiar. En Windows están en
    el disco y no se van al apagar: Torvis lo llama también al arrancar."""
    root = runtime_root(environ)
    for old in root.glob("*-*") if root else ():
        pid = old.name.rsplit("-", 1)[1]
        if pid.isdigit() and int(pid) != os.getpid() and not alive(int(pid)):
            shutil.rmtree(old, ignore_errors=True)


def runtime_folder(identifier, environ=None):
    """Una carpeta solo para este arranque, en memoria ($XDG_RUNTIME_DIR, tmpfs)
    salvo en Windows. Antes borra las de arranques que murieron sin limpiar."""
    root = runtime_root(environ)
    if root is None:
        raise ValueError("Falta XDG_RUNTIME_DIR: sin una carpeta en memoria no copio la sesión.")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(root, 0o700)
    sweep(environ)
    folder = root / f"{identifier}-{os.getpid()}"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(mode=0o700)
    return folder


def write_private(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle)


# Visibles, pero dentro guardan los programas sus sesiones y contraseñas (Windows y los snap).
PRIVATE_FOLDERS = {"appdata", "snap"}


def visible_folders(home=None):
    """Las carpetas visibles de la carpeta personal: de ahí puede el conector de Google subir y adjuntar
    archivos. Nunca la carpeta personal entera (decisión del dueño, 27 de diciembre de 2026): en las ocultas
    están el llavero, las sesiones del navegador y la configuración de Torvis. Un enlace cuenta por
    adónde lleva, no por su nombre: Windows trae uno visible hacia AppData."""
    home = Path(home or Path.home()).resolve()
    out = []
    try:
        entries = sorted(home.iterdir())
    except OSError:
        return out
    for entry in entries:
        try:
            real = entry.resolve()
            if not real.is_dir() or home.is_relative_to(real):
                continue
        except (OSError, RuntimeError):         # sin permiso, o un enlace que da vueltas
            continue
        names = [entry.name] + list(real.relative_to(home).parts if real.is_relative_to(home) else ())
        if any(name.startswith(".") or name.casefold() in PRIVATE_FOLDERS for name in names):
            continue
        # La lista va separada por «:» (o «;») y el conector quita los espacios de los extremos.
        if os.pathsep not in str(real) and str(real) == str(real).strip() and str(real) not in out:
            out.append(str(real))
    return out


def google_session(level, folder, store):
    """Escribe la copia de la sesión de Google para workspace-mcp. Devuelve
    (archivo, sesión, entorno extra)."""
    session = store.read()
    if not session:
        raise ValueError("Google no está conectado. Conéctalo con: torvis --conectar google")
    level = level or catalogo.GOOGLE.nivel_defecto
    if not store.covers(session, level):
        raise ValueError(f"La sesión de Google no tiene los permisos del nivel «{level}». Vuelve a "
                         f"conectar con: torvis --conectar google --nivel {level}")
    account = session.get("account") or ""
    path = folder / (quote(account, safe="@._-") + ".json")
    write_private(path, store.server_file(session))
    extra = {"WORKSPACE_MCP_CREDENTIALS_DIR": str(folder),
             "WORKSPACE_MCP_CREDENTIAL_STORE_BACKEND": "local_directory",
             "GOOGLE_OAUTH_CLIENT_ID": session.get("client_id") or "",
             "GOOGLE_OAUTH_CLIENT_SECRET": session.get("client_secret") or "",
             "USER_GOOGLE_EMAIL": account,
             # Sin esto, el conector solo lee su carpeta de adjuntos y no sube nada del equipo.
             "ALLOWED_FILE_DIRS": os.pathsep.join(visible_folders())}
    return path, session, extra


def npm_session(package, command, folder, store):
    """Prepara una carpeta en memoria con enlaces al servidor instalado y su
    archivo de configuración con la sesión. Node arranca con
    --preserve-symlinks para que el servidor busque ese archivo aquí, en
    memoria, y no junto a su código en el disco. Devuelve (orden, archivo,
    sesión, entorno extra)."""
    origin = package.origen
    session = store.read()
    if not session:
        raise ValueError(f"{package.nombre} no está conectado. Conéctalo con: torvis --conectar {package.id}")
    installed = Path(command[1]).parents[len(Path(origin.entrada).parts) - 1]
    for name in origin.enlaces:
        link(folder / name, installed / name)
    path = folder / origin.config
    write_private(path, store.server_file(session))
    node = command[0]
    return ([node, "--preserve-symlinks", "--preserve-symlinks-main", str(folder / origin.entrada), *command[2:]],
            path, session, {})


def link(place, target):
    """place apunta a target. En Windows un enlace simbólico pide privilegios que un usuario normal no
    tiene (error 1314): para una carpeta, una unión (Node la trata igual); para un archivo, un enlace
    duro o, en otro disco, una copia."""
    if not sistema.WINDOWS:
        place.symlink_to(target)
        return
    if target.is_dir():
        import _winapi
        _winapi.CreateJunction(str(target), str(place))
        return
    try:
        os.link(target, place)
    except OSError:
        shutil.copy2(target, place)


def supervise(command, env, path, session, store, folder, interval=1.0):
    """Ejecuta el servidor y devuelve al llavero lo que reescriba en su
    archivo (un token renovado) en cuanto lo hace, no al cerrar: si el
    proceso muere, no se pierde. Al terminar, borra la copia."""
    previous = {}
    try:
        child = subprocess.Popen(command, env=env)

        def forward(number, _frame):
            # Windows no reenvía señales a otro proceso: se cierra.
            child.terminate() if sistema.WINDOWS else child.send_signal(number)
        # SIGHUP no existe en Windows.
        for sig in (getattr(signal, name) for name in ("SIGTERM", "SIGINT", "SIGHUP") if hasattr(signal, name)):
            previous[sig] = signal.signal(sig, forward)
        last = path.read_bytes()

        def sync():
            nonlocal last, session
            try:
                current = path.read_bytes()
                written = json.loads(current)
            except (OSError, ValueError):
                return   # borrado o a medio escribir: se mira en la siguiente vuelta
            if current != last and isinstance(written, dict):
                session = store.merge(session, written)
                store.save(session)
                last = current

        while True:
            try:
                code = child.wait(timeout=interval)
                break
            except subprocess.TimeoutExpired:
                sync()
        sync()
        return code
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        shutil.rmtree(folder, ignore_errors=True)


# Dónde guarda cada forma de autenticación su sesión (en el llavero).
STORES = {"google-torvis": "torvis.google_cuenta", "app-del-usuario": "torvis.spotify_cuenta"}


def run_catalog(identifier, level, environ=None, store=None):
    """Arranca un paquete del catálogo con una copia en memoria de su sesión,
    que se devuelve al llavero si el servidor la renueva."""
    command, env = catalog(identifier, level, environ)
    package = catalogo.PAQUETES[identifier]
    if package.autenticacion not in STORES:
        os.execvpe(command[0], command, env)
    if store is None:
        import importlib
        session_bus(env)
        os.environ.update({k: env[k] for k in ("DBUS_SESSION_BUS_ADDRESS",) if k in env})
        store = importlib.import_module(STORES[package.autenticacion])
    folder = runtime_folder(identifier, env)
    try:
        if package.autenticacion == "google-torvis":
            path, session, extra = google_session(level, folder, store)
        else:
            command, path, session, extra = npm_session(package, command, folder, store)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return supervise(command, {**env, **extra}, path, session, store, folder)


async def pump(source, sink, label):
    """Copia mensajes MCP de una corriente a otra. Un error de transporte se
    anota (sin su texto, que podría llevar la dirección o datos) y se sigue."""
    async for message in source:
        if isinstance(message, Exception):
            print(f"Torvis: el puente ({label}) recibió un error: {type(message).__name__}.",
                  file=sys.stderr, flush=True)
            continue
        await sink.send(message)


async def bridge(url, headers, auth=None, local=None, connect=None):
    """El motor habla stdio con este proceso y este con el servidor remoto
    por HTTP, con las cabeceras del llavero. Termina cuando cualquiera de los
    dos lados cierra. local y connect son para las pruebas."""
    import contextlib

    import anyio

    from . import mcp_propios
    async with contextlib.AsyncExitStack() as stack:
        if connect is None:
            from mcp.client.streamable_http import streamable_http_client
            client = await stack.enter_async_context(mcp_propios.http_client(headers, auth=auth))
            far_read, far_write = await stack.enter_async_context(streamable_http_client(url, http_client=client))
        else:
            far_read, far_write = await stack.enter_async_context(connect(url, headers))
        if local is None:
            from mcp.server.stdio import stdio_server
            local = stdio_server()
        near_read, near_write = await stack.enter_async_context(local)
        async with anyio.create_task_group() as group:
            async def side(source, sink, label):
                await pump(source, sink, label)
                group.cancel_scope.cancel()
            group.start_soon(side, near_read, far_write, "motor → servidor")
            group.start_soon(side, far_read, near_write, "servidor → motor")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    sistema.trust_certificates()
    try:
        cwd = None
        if len(argv) in (2, 4) and argv[0] == "--catalogo" and (len(argv) == 2 or argv[2] == "--nivel"):
            raise SystemExit(run_catalog(argv[1], argv[3] if len(argv) == 4 else None))
        elif len(argv) == 2 and argv[0] == "--desde":
            target = remote(argv[1])
            if target is not None:
                import anyio
                try:
                    anyio.run(bridge, *target)
                except Exception as exc:   # sin el texto: podría llevar la dirección o una cabecera
                    print(f"Torvis: el puente con el servidor remoto se cerró ({type(exc).__name__}).",
                          file=sys.stderr, flush=True)
                    raise SystemExit(1) from None
                raise SystemExit(0)
            command, env, cwd = imported(argv[1])
        else:
            raise ValueError("Uso: --desde <herramienta>.<nombre> o --catalogo <paquete> [--nivel <nivel>].")
        if cwd:
            os.chdir(os.path.normpath(os.path.expanduser(cwd)))
    except (ValueError, OSError, RuntimeError) as exc:
        # El motor muestra esto como el error de arranque del conector.
        print(f"Torvis: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1) from None
    try:
        os.execvpe(command[0], command, env)
    except OSError:
        print(f"Torvis: no se pudo ejecutar «{command[0]}». ¿Está instalado?", file=sys.stderr, flush=True)
        raise SystemExit(127) from None


if __name__ == "__main__":
    main()
