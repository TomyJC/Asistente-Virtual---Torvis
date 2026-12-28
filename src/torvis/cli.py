"""Línea de órdenes: argumentos, arranque y cableado de las piezas."""
import _thread
import argparse
import atexit
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import (
    __version__,
    audio,
    catalogo,
    config,
    events,
    huella,
    lanzador,
    memory,
    menu_web,
    oido,
    resumen,
    service,
    sistema,
)
from . import history as history_module
from .agent import Agent, check_version
from .app import Assistant, echo
from .audio import Console, Voice, notify
from .eco import EchoCancel
from .history import History
from .multimedia import Ducker, music_playing
from .tts import AzureSpeaker, ElevenLabsSpeaker, FallbackSpeaker, PiperSpeaker, VoiceAuthError

VOICE_MODEL = "es_ES-sharvard-medium.onnx"
MIN_TIMEOUT = 30


def parse_args(argv=None, environ=None):
    # Primera pasada: solo --config e --init-config, porque el archivo da los
    # valores por defecto de todo lo demás.
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--config", default=None,
                     help=f"Archivo de configuración; por defecto, {config.config_path()}")
    pre.add_argument("--init-config", action="store_true",
                     help="Crear un archivo de configuración comentado y salir")
    pre.add_argument("--migrate-azure-key", action="store_true",
                     help="Pasar la clave de Azure del archivo al llavero, verificarla y retirar el texto plano")
    pre.add_argument("--install-service", action="store_true",
                     help="Instalar el servicio de systemd que arranca Torvis con la sesión y salir")
    pre.add_argument("--instalar", action="store_true",
                     help="Dejar Torvis listo para usar: voz, configuración, menú e inicio de sesión (lo usa "
                          "instalar.sh)")
    pre.add_argument("--desinstalar", action="store_true",
                     help="Quitar Torvis del menú y del inicio de sesión, sin borrar tus datos")
    pre.add_argument("--atajos", action="store_true",
                     help="Poner los atajos de teclado de Torvis en KDE Plasma o GNOME; en otro escritorio, "
                          "mostrar las líneas para su configuración")
    pre.add_argument("--quitar-atajos", action="store_true", help="Quitar los atajos de teclado de Torvis")
    pre.add_argument("--aplicar-atajos", action="store_true",
                     help="Poner los atajos de la configuración ([shortcuts]) en lugar de los que Torvis puso")
    pre.add_argument("--toggle-pause", action="store_true",
                     help="Pausar o reanudar la escucha del Torvis en marcha (para un atajo de teclado)")
    pre.add_argument("--escuchar-equipo", nargs="?", const="toggle", choices=("toggle", "empezar", "parar", "borrar"),
                     help="Empezar o dejar de oír lo que suena en el equipo (para un atajo de teclado)")
    pre.add_argument("--interrupt", action="store_true",
                     help="Interrumpir lo que el Torvis en marcha está haciendo o diciendo "
                          "(para un atajo de teclado)")
    pre.add_argument("--arrancar", action="store_true",
                     help="Arrancar Torvis en segundo plano, si no lo está ya, y salir")
    pre.add_argument("--interfaz", action="store_true",
                     help="Abrir la ventana de Torvis (la interfaz propia, sin Noctalia)")
    pre.add_argument("--conectar-ia", metavar="SERVICIO",
                     choices=("claude", "claude-consola", "chatgpt", "codex", "codex-codigo", "antigravity", "copilot",
                              "grok", "openrouter-cuenta", "openrouter", "groq", "openai", "anthropic", "gemini",
                              "mistral", "deepseek", "xai", "compatible", "ollama"),
                     help="Conectar una IA en la nube: claude (con tu plan), claude-consola (cuenta de la API), "
                          "chatgpt, codex, antigravity (Google), copilot (GitHub), grok y openrouter-cuenta "
                          "abren el navegador para entrar con tu cuenta (codex-codigo, con un código); "
                          "los demás piden su clave y la guardan en el llavero")
    pre.add_argument("--cancelar-ia", action="store_true",
                     help="Dejar de esperar al navegador al entrar con una cuenta (lo usa el panel)")
    pre.add_argument("--desconectar-ia",
                     choices=("chatgpt", "codex", "antigravity", "copilot", "grok", "openrouter", "groq", "openai",
                              "anthropic", "gemini", "mistral", "deepseek", "xai", "compatible"),
                     metavar="SERVICIO", help="Borrar la clave de una IA en la nube (lo usa el panel)")
    pre.add_argument("--clave-ia", metavar="SERVICIO",
                     help="Guardar la clave de una IA en la nube; la clave llega por la entrada estándar "
                          "(lo usa la ventana, sin terminal)")
    pre.add_argument("--clave-busqueda", action="store_true",
                     help="Guardar la clave del buscador (Tavily); llega por la entrada estándar (lo usa la ventana)")
    pre.add_argument("--conectar-busqueda", action="store_true",
                     help="Conectar el buscador de internet de esas IA (Tavily): pide su clave y la guarda "
                          "en el llavero")
    pre.add_argument("--desconectar-busqueda", action="store_true",
                     help="Borrar la clave del buscador de internet (lo usa el panel)")
    pre.add_argument("--modelos-motor", action="store_true",
                     help="Listar en JSON los modelos de las IA conectadas (lo usa el panel)")
    pre.add_argument("--modelo-favorito", metavar="SERVICIO/MODELO",
                     help="Poner o quitar un modelo de los favoritos del panel")
    pre.add_argument("--voces-elevenlabs", action="store_true",
                     help="Listar las voces de tu cuenta de ElevenLabs en JSON (lo usa el panel)")
    pre.add_argument("--voz-descargar", metavar="VOZ",
                     help="Descargar una voz gratuita del catálogo de Torvis (lo usa el panel)")
    pre.add_argument("--cancel-task", type=int, metavar="N",
                     help="Cancelar la tarea en segundo plano número N del Torvis en marcha")
    frontend = pre.add_argument_group("frontend (lo usa el plugin de Noctalia)")
    frontend.add_argument("--reset-conversation", action="store_true",
                          help="Pedir una conversación nueva al asistente en reposo (solo desde el panel)")
    frontend.add_argument("--aplicar-ia", action="store_true",
                          help="Usar ya la IA guardada, sin reiniciar (solo desde el panel)")
    frontend.add_argument("--subscribe", action="store_true",
                          help="Escribir los eventos del Torvis en marcha, uno JSON por línea")
    frontend.add_argument("--approve", nargs=2, metavar=("ID", "si|no"),
                          help="Responder una autorización pendiente (solo desde el panel)")
    frontend.add_argument("--ask", metavar="TEXTO",
                          help="Dar una orden escrita al Torvis en marcha; contesta en el panel, "
                               "sin voz (solo desde el panel)")
    frontend.add_argument("--mcp-guardar", metavar="JSON",
                          help="Guardar y sellar un MCP propio (solo desde el panel)")
    frontend.add_argument("--mcp-borrar", metavar="ID", help="Borrar un MCP propio (solo desde el panel)")
    frontend.add_argument("--mcp-login", metavar="ID",
                          help="Iniciar sesión (OAuth) en un MCP propio remoto, en el navegador (solo desde el panel)")
    frontend.add_argument("--mcp-login-cancelar", metavar="ID",
                          help="Cancelar el inicio de sesión en curso de un MCP propio (solo desde el panel)")
    frontend.add_argument("--mcp-comprobar", metavar="JSON",
                          help="Arrancar un MCP, listar sus herramientas sin usarlas y cerrarlo (solo desde el panel)")
    pre.add_argument("--mcp-secreto", nargs=2, metavar=("ID", "NOMBRE"),
                     help="Escribir en el llavero el valor de una variable o cabecera de un MCP propio "
                          "(pregunta sin eco)")
    pre.add_argument("--en-terminal", nargs="+", metavar="QUÉ", help=argparse.SUPPRESS)
    frontend.add_argument("--bienvenida", choices=("abierta", "escucha", "practica", "cerrada"),
                          help="Decir al Torvis en marcha que la bienvenida se abrió o se cerró: mientras "
                               "está abierta no habla ni atiende; con «escucha» enseña lo que oye, sin "
                               "hacerlo, y con «practica» dice si está bien (solo desde el panel)")
    frontend.add_argument("--enroll", nargs="?", const="new", choices=("new", "add"),
                          help="Pedir al Torvis en marcha que configure tu voz; «add» suma otra "
                               "posición del cuarto (solo desde el panel)")
    frontend.add_argument("--history", nargs="?", const=50, type=int, metavar="N",
                          help="Las últimas N órdenes del historial, en JSON")
    frontend.add_argument("--get-config", action="store_true",
                          help="La configuración del archivo en JSON, sin secretos")
    frontend.add_argument("--get-options", action="store_true",
                          help="Navegadores, entradas de audio y voces para las interfaces, en JSON")
    frontend.add_argument("--preview-voice", metavar="JSON",
                          help="Escuchar una muestra con un borrador de voz JSON, sin guardar cambios")
    frontend.add_argument("--set", nargs=2, action="append", metavar=("CLAVE", "VALOR"),
                          help="Cambiar un ajuste del archivo, por ejemplo --set azure.rate -8%%; "
                               "se puede repetir. Con «-» como valor se lee de la entrada "
                               "estándar: azure.key se guarda en el llavero")
    frontend.add_argument("--install-noctalia", action="store_true",
                          help="Instalar el plugin de Noctalia y salir")
    frontend.add_argument("--install-gnome", action="store_true",
                          help="Instalar la extensión de GNOME que Torvis necesita para ver la pantalla y salir")
    # El antiguo conector de correo (torvis-correo) se retiró: el correo va con
    # el paquete Google. Las órdenes siguen para explicarlo y para limpiar su
    # sesión del llavero, sin aparecer en la ayuda.
    pre.add_argument("--correo-login", action="store_true", help=argparse.SUPPRESS)
    pre.add_argument("--correo-logout", action="store_true", help=argparse.SUPPRESS)
    pre.add_argument("--correo-status", action="store_true", help=argparse.SUPPRESS)
    pre.add_argument("--segundo-plano", action="store_true",
                     help="Con --conectar google o spotify, o --moodle-login: abrir el navegador y volver en "
                          "seguida (lo usan el panel y la ventana)")
    pre.add_argument("--catalogo", action="store_true",
                     help="Los paquetes del catálogo de Torvis, si están activos y qué les falta")
    pre.add_argument("--conectar-navegador", action="store_true",
                     help="Preparar la extensión del navegador (leer y rellenar la pestaña abierta) y salir")
    pre.add_argument("--instalar-navegador", action="store_true",
                     help="Abrir la extensión firmada en Firefox, Zen… para añadirla, y salir")
    pre.add_argument("--desconectar-navegador", action="store_true",
                     help="Quitar la extensión del navegador de este equipo y salir")
    pre.add_argument("--conectar", metavar="PAQUETE",
                     help="Iniciar sesión en un paquete del catálogo (hoy, google) y activarlo")
    pre.add_argument("--desconectar", metavar="PAQUETE",
                     help="Cerrar la sesión de un paquete del catálogo, revocarla y desactivarlo")
    pre.add_argument("--borrar", action="store_true",
                     help="Con --desconectar: borrar también lo que Torvis instaló para ese paquete")
    pre.add_argument("--nueva-app", action="store_true",
                     help="Con --conectar spotify: volver a pedir el Client ID y el Client Secret")
    pre.add_argument("--nivel", choices=tuple(catalogo.GOOGLE.niveles),
                     help="Con --conectar google: los permisos que se piden (por defecto, catalogo.google.nivel)")
    aula = pre.add_argument_group("Moodle (aula virtual de moodle.url)")
    aula.add_argument("--moodle-login", action="store_true",
                      help="Iniciar sesión en Moodle en una ventana y guardar la sesión en el llavero")
    aula.add_argument("--moodle-logout", action="store_true",
                      help="Borrar la sesión de Moodle del llavero")
    aula.add_argument("--moodle-status", action="store_true",
                      help="Estado de la sesión de Moodle, en JSON (nunca las cookies)")
    aula.add_argument("--moodle-pull", action="store_true",
                      help="Traer el material nuevo de tus cursos a moodle.folder, como un git pull")
    early, rest = pre.parse_known_args(argv)
    if early.catalogo:
        catalog_command(early.config, environ)
    if early.instalar_navegador:
        from . import navegador
        try:
            echo(f"Pulsa «Añadir» en el aviso de {navegador.add_to_firefox()}.")
        except (navegador.BrowserError, OSError) as exc:
            raise SystemExit(f"No pude abrir la extensión: {exc}") from None
        raise SystemExit(0)
    if early.conectar_navegador or early.desconectar_navegador:
        browser_command(early.conectar_navegador)
    if early.conectar or early.desconectar:
        connect_command(early, environ)
    frontend_command(early, rest)
    mail_command(early)
    moodle_command(early)
    if early.toggle_pause:
        try:
            service.toggle_pause()
        except service.ServiceError as exc:
            raise SystemExit(str(exc)) from None
        raise SystemExit(0)
    if early.aplicar_atajos:
        apply_shortcuts_command()
    if early.atajos or early.quitar_atajos:
        shortcuts_command(early.atajos)
    if early.instalar or early.desinstalar:
        install_command(early.instalar)
    if early.install_service:
        install_service(early.config, rest)
    if early.init_config:
        try:
            path = config.write_template(early.config)
        except config.ConfigError as exc:
            raise SystemExit(str(exc)) from None
        echo(f"Creé {path}. Ábrelo y ajusta lo que quieras.")
        raise SystemExit(0)
    try:
        values, warnings = config.resolve(early.config, environ)
    except config.ConfigError as exc:
        raise SystemExit(f"Configuración no válida: {exc}") from None

    parser = argparse.ArgumentParser(prog="torvis", description=__doc__, parents=[pre])
    parser.add_argument("--version", action="version", version="Torvis " + __version__)
    parser.add_argument("--model")
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--silence", type=float, help="Silencio en segundos que cierra una frase")
    parser.add_argument("--conversation", type=int,
                        help="Segundos de escucha sin «Torvis» tras cada respuesta; 0 la desactiva")
    parser.add_argument("--device")
    parser.add_argument("--whisper-model", help="Modelo de Whisper: tiny, base, small, medium… o auto "
                                               "(medium con GPU NVIDIA de 6 GB o más; si no, small)")
    parser.add_argument("--whisper-device", choices=("auto", "cuda", "cpu"),
                        help="cpu transcribe sin GPU NVIDIA, más despacio")
    parser.add_argument("--voice", help=f"Ruta del modelo de Piper; por defecto, {VOICE_MODEL} "
                                        "en ~/.local/share/torvis")
    parser.add_argument("--tts", choices=("auto", "piper", "azure", "elevenlabs"),
                        help="Motor de voz; auto usa Azure si hay clave")
    parser.add_argument("--azure-voice", help="Voz de Azure, por ejemplo en-GB-OllieMultilingualNeural")
    parser.add_argument("--azure-lang", help="Idioma del texto para Azure; por defecto, el de la voz "
                                             "si es española y es-ES si no lo es")
    parser.add_argument("--azure-rate", help="Velocidad de Azure, por ejemplo --azure-rate=-8%%")
    parser.add_argument("--azure-pitch", help="Tono de Azure, por ejemplo --azure-pitch=-5%%")
    parser.add_argument("--workdir", help="Carpeta de trabajo de Claude; por defecto tu carpeta personal")
    parser.add_argument("--name", help="Cómo te llama Torvis")
    parser.add_argument("--timeout", type=int)
    parser.add_argument("--text", action="store_true", help="Usar teclado sin cargar audio ni GPU")
    parser.add_argument("--text-approvals", action="store_true", help="Pedir confirmaciones por teclado")
    parser.add_argument("--new-session", action="store_true")
    parser.add_argument("--show-transcripts", action="store_true")
    parser.add_argument("--manual", action="store_true",
                        help="Volver a confirmar los cambios como en la versión anterior")
    parser.add_argument("--verbose", action="store_true",
                        help="Mostrar comandos, tiempos y detalles técnicos")
    parser.set_defaults(**values)
    args = parser.parse_args(argv)
    if not 0 < args.threshold < 1 or args.timeout < MIN_TIMEOUT:
        parser.error(f"Umbral entre 0 y 1 y timeout de al menos {MIN_TIMEOUT} segundos.")
    if not 0.3 <= args.silence <= 5 or not 0 <= args.conversation <= 60:
        parser.error("Silencio entre 0.3 y 5 segundos y conversación entre 0 y 60 segundos.")
    args.config_warnings = warnings
    return args


def state_dir():
    return sistema.state_home() / "torvis"


def print_json(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


def frontend_command(early, rest=()):
    """Órdenes cortas para el plugin: hacen una cosa, escriben JSON y salen."""
    if early.migrate_azure_key:
        try:
            changed = config.migrate_azure_key(early.config)
        except config.ConfigError as exc:
            print_json({"ok": False, "error": str(exc)})
            raise SystemExit(1) from None
        print_json({"ok": True, "migrated": changed})
        raise SystemExit(0)
    if early.escuchar_equipo:
        raise SystemExit(hear_command(early.escuchar_equipo))
    if early.interrupt:
        try:
            reply = events.request({"cmd": "interrupt"})
        except OSError:
            raise SystemExit("Torvis no está en marcha.") from None
        print_json(reply)
        raise SystemExit(0 if reply.get("ok") else 1)
    if early.interfaz:
        sistema.hand_focus()        # el clic del menú Inicio lo recibió este proceso, no la ventana
        error = show_interface()
        if error and not sistema.is_terminal(sys.stderr):
            alert(error)       # desde el menú de aplicaciones no hay terminal
        raise SystemExit(error or 0)
    if early.arrancar:
        if not service.start(args=[*rest, *(["--config", early.config] if early.config else [])]):
            raise SystemExit("Torvis no está instalado como servicio: torvis --instalar")
        raise SystemExit(0)
    if early.modelos_motor:
        raise SystemExit(engine_models(early.config))
    if early.modelo_favorito:
        raise SystemExit(engine_favorite(early.modelo_favorito))
    if early.conectar_ia:
        if sistema.is_terminal():
            from .motores import modelos
            sistema.set_console_title(modelos.TITLE)     # la pantalla reconoce esta ventana y no escribe en ella
        raise SystemExit(engine_connect(early.conectar_ia, early.config))
    if early.en_terminal:
        raise SystemExit(run_in_terminal(early.en_terminal, early.config))
    if early.cancelar_ia:
        raise SystemExit(account_cancel())
    if early.desconectar_ia:
        raise SystemExit(engine_disconnect(early.desconectar_ia, early.config))
    if early.clave_ia:
        raise SystemExit(engine_key(early.clave_ia, early.config))
    if early.clave_busqueda:
        raise SystemExit(engine_search_key(early.config))
    if early.conectar_busqueda:
        raise SystemExit(engine_connect("tavily", early.config))
    if early.desconectar_busqueda:
        raise SystemExit(engine_disconnect("tavily", early.config))
    if early.voces_elevenlabs:
        raise SystemExit(elevenlabs_voices(early.config))
    if early.voz_descargar:
        raise SystemExit(voice_download_in_background(early.voz_descargar))
    if early.cancel_task is not None:
        try:
            reply = events.request({"cmd": "cancel_task", "id": early.cancel_task})
        except OSError:
            raise SystemExit("Torvis no está en marcha.") from None
        print_json(reply)
        raise SystemExit(0 if reply.get("ok") else 1)
    if early.aplicar_ia:
        try:
            reply = events.request({"cmd": "change_engine"})
        except OSError:
            reply = {"ok": True, "running": False}      # la leerá al arrancar
        print_json(reply)
        raise SystemExit(0 if reply.get("ok") else 1)
    if early.reset_conversation:
        try:
            reply = events.request({"cmd": "reset_conversation"})
        except OSError:
            raise SystemExit("Torvis no está en marcha.") from None
        print_json(reply)
        raise SystemExit(0 if reply.get("ok") else 1)
    if early.subscribe:
        try:
            events.subscribe(print_json_line)
        except OSError:
            print_json({"event": "unavailable"})
            raise SystemExit(1) from None
        raise SystemExit(0)
    if early.approve:
        approval_id, answer = early.approve
        if answer not in ("si", "sí", "no"):
            raise SystemExit("La respuesta es «si» o «no».")
        try:
            reply = events.request({"cmd": "approve", "id": approval_id, "answer": answer != "no"})
        except OSError:
            raise SystemExit("Torvis no está en marcha.") from None
        print_json(reply)
        raise SystemExit(0 if reply.get("ok") else 1)
    if (early.mcp_guardar or early.mcp_borrar or early.mcp_comprobar or early.mcp_secreto or early.mcp_login
            or early.mcp_login_cancelar):
        raise SystemExit(mcp_command(early))
    if early.ask is not None:
        try:
            reply = events.request({"cmd": "ask", "text": early.ask})
        except OSError:
            raise SystemExit("Torvis no está en marcha.") from None
        print_json(reply)
        raise SystemExit(0 if reply.get("ok") else 1)
    if early.bienvenida:
        try:
            # Solo la usa el panel de Noctalia, que la renueva cada 30 s mientras se ve.
            reply = events.request({"cmd": "welcome", "open": early.bienvenida != "cerrada",
                                    "listen": early.bienvenida in ("escucha", "practica"),
                                    "reply": early.bienvenida == "practica", "seconds": 60})
        except OSError:
            reply = {"ok": True}        # sin Torvis en marcha no hay nada que callar
        print_json(reply)
        raise SystemExit(0 if reply.get("ok") else 1)
    if early.enroll:
        try:
            reply = events.request({"cmd": "enroll", "mode": early.enroll})
        except OSError:
            raise SystemExit("Torvis no está en marcha.") from None
        print_json(reply)
        raise SystemExit(0 if reply.get("ok") else 1)
    if early.history is not None:
        print_json(History(state_dir() / history_module.FILENAME).recent(max(1, early.history)))
        raise SystemExit(0)
    if early.get_config:
        try:
            print_json(config.public_values(early.config))
        except config.ConfigError as exc:
            raise SystemExit(f"Configuración no válida: {exc}") from None
        raise SystemExit(0)
    if early.get_options:
        from .discovery import options
        print_json(options())
        raise SystemExit(0)
    if early.preview_voice is not None:
        from .preview import speak
        try:
            changes = json.loads(early.preview_voice)
            engine = speak(changes, early.config, detach=True)
        except (config.ConfigError, json.JSONDecodeError, VoiceAuthError) as exc:
            # VoiceAuthError lleva un texto de Torvis, nunca el del servicio.
            print_json({"ok": False, "error": str(exc)})
            raise SystemExit(1) from None
        except (Exception, SystemExit):
            # Una biblioteca externa podría incluir datos privados en su error.
            print_json({"ok": False, "error": "No se pudo reproducir la muestra. Revisa la voz, "
                        "el modelo local o la conexión con el servicio de voz y la salida de audio."})
            raise SystemExit(1) from None
        print_json({"ok": True, "engine": engine})
        raise SystemExit(0)
    if early.set:
        # Todos los cambios en un solo proceso: varios --set en paralelo leerían
        # el archivo a la vez y el último pisaría a los demás.
        for key, value in early.set:
            from_stdin = value == "-"
            if from_stdin:
                # Las claves llegan así: nunca en los argumentos, que
                # cualquiera puede leer en /proc/*/cmdline. Escrita en una
                # terminal, sin eco (la orden que copia el panel).
                setting = config.BY_KEY.get(key)
                if setting is not None and setting.secret and sistema.is_terminal():
                    import getpass
                    line = getpass.getpass(f"Escribe la clave para {key} (no se muestra): ") + "\n"
                else:
                    line = sys.stdin.readline()
                if not line:
                    print_json({"ok": False, "key": key, "error": "No se recibió ningún valor. "
                                "Para retirar un ajuste, envía una línea vacía."})
                    raise SystemExit(1)
                value = line.strip()
            try:
                config.set_value(key, value, early.config, from_stdin=from_stdin)
            except config.ConfigError as exc:
                print_json({"ok": False, "key": key, "error": str(exc)})
                raise SystemExit(1) from None
        if menu_web.SETTING in dict(early.set) and own_config(early.config):
            menu_web.apply(config.resolve(early.config, load_secrets=False)[0]["web_buttons"])
        print_json({"ok": True})
        raise SystemExit(0)
    if early.install_gnome:
        try:
            path = service.install_gnome()
        except (service.ServiceError, OSError) as exc:
            raise SystemExit(str(exc)) from None
        echo(f"Extensión instalada en {path}.")
        if not service.enable_gnome():
            echo("No pude activarla. Hazlo tú después de volver a entrar, con:\n"
                 f"  gnome-extensions enable {service.GNOME_UUID}")
        echo("Cierra la sesión y vuelve a entrar: GNOME solo carga las extensiones al empezar.")
        raise SystemExit(0)
    if early.install_noctalia:
        try:
            path = service.install_noctalia()
        except service.ServiceError as exc:
            raise SystemExit(str(exc)) from None
        echo(f"Plugin instalado en {path}.")
        outcome = service.reload_noctalia_plugin()
        if outcome == "reloaded":
            echo("Noctalia ya lo tenía activo: lo he recargado.")
        elif outcome == "enabled":
            echo("Lo he activado en Noctalia.")
        else:
            echo("No pude activarlo (¿Noctalia no está en marcha?). Hazlo con:\n"
                 "  noctalia msg plugins enable tomyjc/torvis")
        echo("El widget no aparece solo en la barra. Para añadirlo:\n"
             "  noctalia msg config-set widget.torvis.type \"'tomyjc/torvis:status'\"\n"
             "y añade 'torvis' a la lista de tu barra (por ejemplo bar.default.end); "
             "consulta la actual con: noctalia msg config-get bar")
        raise SystemExit(0)


def mail_command(early):
    """Las órdenes del correo antiguo, retirado: el correo va con Google."""
    if not (early.correo_login or early.correo_logout or early.correo_status):
        return
    if early.correo_status:
        print_json({"available": False, "retired": True})
        raise SystemExit(0)
    if early.correo_login:
        raise SystemExit("El correo ahora se conecta con Google, que también da Drive, Docs y Calendar: "
                         "torvis --conectar google")
    from . import google_cuenta
    try:
        had = google_cuenta.forget_old_mail()
    except google_cuenta.GoogleError as exc:
        raise SystemExit(str(exc)) from None
    echo("Borré la sesión del correo antiguo del llavero." if had else "No había sesión del correo antiguo.")
    raise SystemExit(0)


def moodle_command(early):
    """Conectar, desconectar o consultar Moodle. La lectura y las descargas
    las hace el conector MCP (torvis.moodle_mcp), que lanza el motor."""
    if not (early.moodle_login or early.moodle_logout or early.moodle_status or early.moodle_pull):
        return
    from . import moodle
    try:
        values = config.resolve(early.config, load_secrets=False)[0]
        url = values["moodle_url"]
    except config.ConfigError as exc:
        raise SystemExit(f"Configuración no válida: {exc}") from None
    if not url:
        raise SystemExit("Primero indica tu Moodle: torvis --set moodle.url https://moodle.universidad.edu")
    try:
        if early.moodle_status:
            print_json({"url": url, "state": moodle.status(url)})
        elif early.moodle_pull:
            moodle_pull(moodle, url, values["moodle_folder"], values["moodle_unzip"])
        elif early.moodle_login and getattr(early, "segundo_plano", False):
            moodle_login_in_background(moodle, url)
        elif early.moodle_login:
            echo("Se abre una ventana: inicia sesión en tu Moodle como siempre. Se cierra sola al terminar.")
            site = moodle.login(url)
            echo(f"Moodle conectado: {site}. Torvis puede ver tus cursos y descargar su material.")
        else:
            echo("Sesión de Moodle borrada." if moodle.logout(url) else "No había sesión de Moodle.")
    except moodle.MoodleError as exc:
        raise SystemExit(str(exc)) from None
    raise SystemExit(0)


def moodle_login_in_background(moodle, url):
    """Para la ventana: abre la ventana de inicio de sesión de Moodle y vuelve
    en seguida. El hijo deja cómo acabó en catalogo_estado.LOGIN_FILE."""
    from . import catalogo_estado
    catalogo_estado.save_login("moodle", {"estado": "en curso"})
    if sistema.fork():
        print_json({"ok": True, "started": True})
        raise SystemExit(0)
    sistema.go_background()
    catalogo_estado.save_login("moodle", {"estado": "en curso", "pid": os.getpid()})
    try:
        site = moodle.login(url)
        catalogo_estado.save_login("moodle", {"estado": "conectado", "cuenta": site})
    except Exception as exc:
        catalogo_estado.save_login("moodle", {"estado": "error", "error": str(exc)[:300]
                                              if isinstance(exc, moodle.MoodleError)
                                              else "No se pudo iniciar sesión en Moodle."})
    os._exit(0)


def moodle_pull(moodle, url, folder, unzip=False):
    """El pull completo desde la terminal: tandas hasta terminar y un resumen."""
    echo(f"Actualizando {Path(folder).expanduser()}…")
    moodle.pull_all(moodle.stored_session(url), folder, out=echo, unzip=unzip)


def startup_notices(args):
    """Lo que conviene saber al arrancar. Con la app de Google en modo prueba,
    la sesión caduca a los 7 días: mejor saberlo ahora que al pedir algo."""
    notices = []
    if "google" in (args.catalog or []):
        from . import google_cuenta
        if google_cuenta.check() == "expired":
            notices.append("La sesión de Google caducó. Vuelve a conectarla desde el panel, en Ajustes, "
                           "Conectores, o con torvis --conectar google.")
    return notices


def own_config(path):
    """Si es la configuración de siempre: con otra (una prueba) no se toca el menú del usuario."""
    return path is None or Path(path).absolute() == config.config_path().absolute()


def prepare_menu(path, starting=False):
    """Pone al día las entradas de menu_web. La primera vez, solo al arrancar y con un aviso, que
    devuelve; no hace falta si el usuario ya eligió en la bienvenida o en Ajustes."""
    try:
        values = config.resolve(path, load_secrets=False)[0]
        if sistema.WINDOWS or not own_config(path) or not values["welcome_done"] or not values["web_buttons"]:
            return []
        told = state_dir() / "menu-web"
        known = told.exists() or "web_buttons" in config.read_file(path or config.config_path())[0]
        if not known and not starting:
            return []
        added = menu_web.apply(True)
        if known or not added:
            return []
        told.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        told.touch()
        return [menu_web.notice(added)]
    except (OSError, config.ConfigError):
        return []


def watch_menu(path, stop, every=600):
    """Un programa recién instalado o actualizado también se prepara, sin reiniciar Torvis."""
    while not stop.wait(every):
        prepare_menu(path)


def print_json_line(line):
    print(line, flush=True)


def apply_shortcuts_command():
    """Lo que guarda Ajustes → Atajos: los nuevos, en lugar de los que Torvis puso."""
    from . import atajos, sistema
    if sistema.WINDOWS:
        try:
            reply = events.request({"cmd": "reload_shortcuts"})
        except OSError:
            raise SystemExit(0) from None       # al arrancar los leerá
        if not reply.get("ok") or reply.get("avisos"):
            raise SystemExit(str(reply.get("error") or "\n".join(reply["avisos"])))
        raise SystemExit(0)
    done = atajos.reassign()
    if done is None:
        echo("Este escritorio no gestiona los atajos de Torvis: ponlos en su configuración.")
        raise SystemExit(0)
    busy = done[1] + done[2]
    if busy:
        # Ajustes muestra este texto: sin tecla, el usuario elige otras.
        raise SystemExit("\n".join(atajos.describe(done)))
    echo("\n".join(atajos.describe(done)))
    raise SystemExit(0)


def shortcuts_command(add):
    from . import atajos
    if not add:
        done = atajos.uninstall()
    else:
        if atajos.backend() is not None:
            try:
                moved = service.desktop_changed()
                service.install_desktop()       # KDE lanza las acciones de esa entrada
                if moved:
                    atajos.refresh()
            except (service.ServiceError, OSError) as exc:
                raise SystemExit(str(exc)) from None
        done = atajos.install()
        if done is None:
            echo("\n".join(atajos.instructions()))
            raise SystemExit(0)
    if not done:
        raise SystemExit("Torvis no puso atajos en este escritorio: si los añadiste tú, quítalos de su configuración.")
    echo("\n".join(atajos.describe(done)) if add else "Quité los atajos de Torvis.")
    raise SystemExit(0)


def install_command(add):
    from . import instalador
    if not add:
        instalador.uninstall(echo)
        raise SystemExit(0)
    try:
        pending = instalador.install(echo)
    except (instalador.InstallError, config.ConfigError, OSError) as exc:
        raise SystemExit(f"No terminé de instalar Torvis: {exc}") from None
    values, _ = config.read_file(config.config_path())
    if sistema.WINDOWS:
        echo("\nTorvis está instalado. Ábrelo desde el menú Inicio.")
    elif values.get("welcome_done"):
        echo("\nTorvis está al día y arrancando.")
    else:
        echo("\nTorvis está instalado y arrancando. "
             + ("Su ventana se abrirá sola para elegir la IA y el micrófono." if open_interface("auto")
                else "Elige la IA en su panel: Ajustes → Asistente."))
    if pending:
        echo("Te queda por hacer:\n" + "\n".join(f"  · {step}" for step in pending))
    raise SystemExit(0)


def install_service(config_file, extra_args):
    """Escribe el servicio y explica los pasos siguientes. Las opciones que
    acompañen a --install-service (--verbose, --model…) pasan al servicio."""
    path = Path(config_file) if config_file else config.config_path()
    try:
        file_values, _ = config.read_file(path)
    except config.ConfigError as exc:
        raise SystemExit(f"Configuración no válida: {exc}") from None
    if not path.exists():
        echo("Aviso: no hay archivo de configuración. Créalo con «torvis --init-config»: "
             "el servicio no ve las variables de tu terminal.")
    missing = service.preflight(file_values)
    if missing:
        echo(f"El servicio no ve las variables de tu terminal. Añade a {path}:")
        for section in dict.fromkeys(s for _, s, _ in missing):
            echo(f"\n  [{section}]")
            for _, sec, line in missing:
                if sec == section:
                    echo("  " + line)
        echo("")
    args = list(extra_args) + (["--config", str(path.resolve())] if config_file else [])
    if sistema.WINDOWS:
        service.start_with_windows(True, args)
        echo("Torvis arrancará al entrar en tu sesión. Para quitarlo: torvis --desinstalar")
        raise SystemExit(0)
    try:
        unit = service.install(args)
    except service.ServiceError as exc:
        raise SystemExit(str(exc)) from None
    if importlib.util.find_spec("PySide6") is not None:
        try:
            echo(f"Torvis está en el menú de aplicaciones ({service.install_desktop()}).")
        except (service.ServiceError, OSError) as exc:
            echo(f"Aviso: no pude añadir Torvis al menú de aplicaciones: {exc}")
    echo(f"Servicio instalado en {unit}.\n"
         "Para arrancarlo ahora y en cada inicio de sesión:\n"
         "  systemctl --user enable --now torvis\n"
         "Para ver lo que dice:\n"
         "  journalctl --user -u torvis -f")
    raise SystemExit(0)


def reexec_with_cuda():
    """Vuelve a arrancar con las bibliotecas CUDA del venv en LD_LIBRARY_PATH.

    ctranslate2 las carga al importarse, así que no sirve ajustar la variable
    una vez el proceso está en marcha.
    """
    if sistema.WINDOWS:
        # Aquí basta con decir dónde están, antes de que ctranslate2 las cargue.
        for folder in Path(sys.prefix).glob("Lib/site-packages/nvidia/*/bin"):
            os.add_dll_directory(str(folder))
            os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")
        return
    env = os.environ.copy()
    libs = list(Path(sys.prefix).glob("lib/python*/site-packages/nvidia/*/lib"))
    env["LD_LIBRARY_PATH"] = ":".join([str(p) for p in libs] + [env.get("LD_LIBRARY_PATH", "")])
    env["TORVIS_CUDA_READY"] = "1"
    os.execve(sys.executable, [sys.executable, "-m", "torvis", *sys.argv[1:]], env)


def heard_notice(reply):
    return reply.get("error") or ("Escucho lo que suena en el equipo." if reply.get("active")
                                  else "Ya no escucho lo que suena en el equipo.")


def hear_command(action):
    """Oír lo que suena en el equipo, desde una tecla o el panel."""
    names = {"toggle": "toggle", "empezar": "start", "parar": "stop", "borrar": "clear"}
    try:
        reply = events.request({"cmd": "listen", "action": names[action]})
    except OSError:
        reply = {"ok": False, "error": "Torvis no está en marcha."}
    print_json(reply)
    if action == "toggle":      # una tecla: sin panel a la vista, se avisa
        notify(heard_notice(reply))
    return 0 if reply.get("ok") else 1


def build_listener(args, ears, bus):
    """El oído del equipo, con el Whisper del micrófono (oido.py)."""
    listener = oido.Listener(oido.Transcriber(ears.whisper, beam=5 if args.whisper_device == "cuda" else 1),
                             speaking=lambda: bus.state == "speaking", changed=bus.set_listening)
    atexit.register(listener.stop)
    return listener


def find_claude():
    found = engine_program("claude")
    if not found:
        raise SystemExit("Falta elegir qué IA usa Torvis. Abre su panel y entra con tu cuenta en Ajustes → "
                         "Asistente → Cambiar modelo, o escribe «torvis --conectar-ia chatgpt». "
                         "Para usar Claude, escribe «torvis --conectar-ia claude»: instala Claude Code y entra.")
    return Path(found)


def build_engine(args):
    """El motor de motor.tipo, para Agent(engine=…): None es Claude Code."""
    if args.engine != "abierto":
        return None
    from . import credentials
    from .motores import acp, antigravity, busqueda, codex, modelos
    from .motores.abierto import OpenEngine
    from .motores.proveedores import NEEDS_KEY, Client

    values, provider = vars(args), args.engine_provider
    path = config.config_path() if args.config is None else args.config
    try:
        key = modelos.key_of(values, provider, path)
    except credentials.CredentialError as exc:
        raise SystemExit(str(exc)) from None
    if not args.engine_model:
        raise SystemExit("Elige el modelo del motor abierto, por ejemplo: torvis --set motor.modelo qwen3.5:4b")
    programs = {"codex": codex.CodexClient, "antigravity": antigravity.AntigravityClient,
                "copilot": acp.COPILOT.client, "grok": acp.GROK.client}
    if provider in programs and not modelos.PROGRAMS[provider].connected() or provider in NEEDS_KEY and not key \
            or provider == "compatible" and not args.engine_address:
        raise SystemExit(f"{modelos.NAMES[provider]} no está conectado. Hazlo en el panel o con "
                         f"«torvis --conectar-ia {provider}».")
    if not 2048 <= args.engine_context <= 262144:
        raise SystemExit("motor.contexto debe estar entre 2048 y 262144 tokens.")
    client = programs[provider](args.engine_model) if provider in programs else Client(
        provider, args.engine_model, modelos.address_of(values, provider), key, args.engine_context,
        timeout=args.timeout)
    try:
        search = None if client.native_search else busqueda.from_values(values, path)
    except credentials.CredentialError as exc:
        echo(f"Aviso: sin buscador de internet. {exc}")   # lo demás funciona igual
        search = None
    return lambda agent: OpenEngine(agent, client, search, automatic=args.engine_permissions != "normal")


def engine_warnings(engine):
    """Avisos del motor al arrancar. El abierto enciende aquí sus conectores,
    para que la primera orden no espere."""
    from .motores.proveedores import local

    client = getattr(engine, "client", None)
    if client is not None and not local(client.address):
        yield (f"Aviso: el motor abierto usa {client.label}, en la nube: tus órdenes y lo que lean "
               "las herramientas salen del equipo.")
    yield from getattr(engine, "warnings", lambda: ())()


def browser_command(connect):
    """Prepara o quita la extensión del navegador (navegador.py)."""
    from . import navegador
    if not connect:
        navegador.uninstall()
        echo("Torvis ya no puede conectarse al navegador. Quita también la extensión en el propio navegador.")
        raise SystemExit(0)
    try:
        folder, package = navegador.install()
    except OSError as exc:
        raise SystemExit(f"No pude preparar la extensión: {exc.strerror}.") from None
    by_hand = ("abre about:debugging#/runtime/this-firefox, pulsa «Cargar complemento temporal»\n  y elige "
               f"{package}")
    firefox = "torvis --instalar-navegador" if navegador.signed() else by_hand
    echo("La extensión está lista. Falta añadirla a tu navegador, una vez:\n"
         "  Chrome, Chromium, Brave, Edge…: abre chrome://extensions, activa «Modo de desarrollador», pulsa\n"
         f"  «Cargar descomprimida» y elige {folder}\n"
         f"  Firefox, Zen…: {firefox}\n"
         "Después, reinicia Torvis.")
    raise SystemExit(0)


def choose_engine(args):
    """(motor para Agent, Claude Code, si hay IA). Sin una IA que funcione,
    Torvis solo arranca si puede abrir su ventana, que es donde se elige."""
    try:
        engine = build_engine(args)
        if engine is None:
            cli = find_claude()
            version = check_version(cli)
            if args.verbose:
                echo(version)
            return None, cli, True
    except SystemExit as exc:
        if args.text or importlib.util.find_spec("PySide6") is None or not open_interface(args.interface):
            raise
        from .motores.ninguno import NoEngine
        reason = str(exc)
        echo(reason)
        return (lambda agent: NoEngine(reason)), "", False
    # Con el motor abierto, Claude Code es opcional: queda a mano por si se vuelve a ella.
    try:
        return engine, find_claude(), True
    except SystemExit:
        return engine, "", True


def engine_changer(agent, argv, publish):
    """Lo que hace Torvis cuando el panel pide usar la IA recién guardada: lee
    otra vez la configuración, prepara ese motor aparte y, solo si está listo,
    lo cambia. Si no se puede, sigue el de antes y publish dice por qué."""
    from .motores import modelos
    from .motores.claude import ClaudeEngine
    one = threading.Lock()      # dos cambios seguidos, en orden: vale el último

    def change():
        with one:
            asked_before = agent.never_ask
            try:
                args = parse_args(argv)
                build = build_engine(args)
                if build is None:
                    cli = find_claude()
                    check_version(cli)
                    engine = ClaudeEngine(agent)
                    agent.cli, agent.model = cli, args.model
                else:
                    engine = build(agent)
                # Antes de encender los conectores: el de administrador lo recibe al arrancar.
                agent.never_ask = args.engine_permissions == "sin_preguntar"
                for warning in engine_warnings(engine):     # enciende sus conectores
                    echo(warning)
                agent.change_engine(engine)
            except (SystemExit, Exception) as exc:
                agent.never_ask = asked_before
                text = str(exc) if not isinstance(getattr(exc, "code", None), int) else ""
                echo(f"No pude cambiar de IA: {text or type(exc).__name__}")
                publish({"ok": False, "error": text[:300] or "No pude usar esa IA. Sigo con la anterior."})
                return
        provider, model = ("claude", args.model) if build is None else (args.engine_provider, args.engine_model)
        modelos.used(provider, model, state_dir())
        echo(f"Ahora uso {modelos.NAMES[provider]}" + (f" ({model})." if model else "."))
        publish({"ok": True, "name": modelos.NAMES[provider]})
    return lambda: threading.Thread(target=change, daemon=True, name="cambio-de-ia").start()


def data_dir():
    return sistema.data_home() / "torvis"


def find_voice(explicit=None):
    """Ruta del modelo de Piper: la indicada, o la primera que exista entre la
    carpeta de datos, el directorio actual y la raíz del proyecto. Las dos
    últimas mantienen las instalaciones anteriores; la primera es la que
    funciona con una instalación no editable."""
    if explicit:
        path = Path(explicit).expanduser()
        if not path.exists():
            raise SystemExit(f"No existe el modelo de voz {path}.")
        return path
    candidates = [data_dir() / VOICE_MODEL, Path.cwd() / VOICE_MODEL,
                  Path(__file__).resolve().parents[2] / VOICE_MODEL]
    for path in candidates:
        if path.exists():
            return path
    raise SystemExit("No encuentro la voz. Descárgala con:\n  python -m piper.download_voices "
                     f"--data-dir {data_dir()} {VOICE_MODEL.removesuffix('.onnx')}")


def build_speaker(args, out=echo):
    """El motor de voz elegido. Con Azure, Piper queda de respaldo si está
    instalado; si no lo está, un fallo de Azure deja a Torvis sin voz para esa
    frase pero no lo detiene, porque el texto sigue en pantalla."""
    key, region = args.azure_key, args.azure_region
    engine = args.tts
    if engine == "auto":
        engine = "azure" if key else "piper"
    if engine == "piper":
        return PiperSpeaker(find_voice(args.voice))
    if engine == "elevenlabs":
        if not args.elevenlabs_key:
            raise SystemExit("Para usar ElevenLabs guarda tu clave con «torvis --set elevenlabs.key -».")
        try:
            primary = ElevenLabsSpeaker(args.elevenlabs_key, args.elevenlabs_voice, args.elevenlabs_model)
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
    else:
        if not key or not region:
            raise SystemExit("Para usar Azure define AZURE_SPEECH_KEY y AZURE_SPEECH_REGION, "
                             "o azure.key y azure.region en " + str(config.config_path()) + ".")
        primary = AzureSpeaker(key, region, args.azure_voice, language=args.azure_lang,
                               rate=args.azure_rate, pitch=args.azure_pitch)
    # La voz gratuita queda de respaldo: si el servicio de pago falla, Torvis
    # sigue hablando.
    try:
        fallback = PiperSpeaker(find_voice(args.voice))
    except SystemExit:
        out(f"Aviso: sin modelo de Piper, no hay voz de respaldo si {primary.name} falla.")
        fallback = None
    return FallbackSpeaker(primary, fallback, out=out)


def build_voice(args):
    echo("Iniciando Torvis…")
    speaker = build_speaker(args)
    if args.verbose:
        detail = {"Azure": args.azure_voice, "ElevenLabs": args.elevenlabs_voice}.get(speaker.name)
        echo("Voz: " + speaker.name + (f" ({detail})" if detail else ""))
    device = args.device
    if device is not None:
        device = int(device) if device.isdigit() else device
    filtro = None
    # Con un micrófono elegido a mano se respeta esa elección tal cual.
    if args.echo_cancel and device is None:
        filtro = EchoCancel(out=echo)
        if filtro.start():
            atexit.register(filtro.stop)
        else:
            filtro = None
    return Voice(speaker, threshold=args.threshold, device=device,
                 whisper_model=whisper_model(args.whisper_model, args.whisper_device),
                 whisper_device=args.whisper_device,
                 silence=args.silence, echo=filtro, vad=args.vad, owner=build_owner(args),
                 ducker=build_ducker() if args.duck else None)


def build_ducker():
    """Quien baja la música mientras hablas: el mezclador en Windows, MPRIS en Linux."""
    if sistema.WINDOWS:
        from . import sonido_windows
        return sonido_windows.Ducker(state_dir() / "musica-bajada.json")
    return Ducker() if shutil.which("busctl") else None


def music_probe():
    if sistema.WINDOWS:
        from . import sonido_windows
        return sonido_windows.music_playing
    return music_playing if shutil.which("busctl") else None


AUTO_GPU_MIB = 6000   # memoria de GPU desde la que «auto» elige medium


def gpu_memory_mib(run=subprocess.run):
    """Memoria total de la GPU NVIDIA en MiB, o None si no hay o no se sabe."""
    if not shutil.which("nvidia-smi"):
        return None
    try:
        result = run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                     capture_output=True, text=True, timeout=5)
        return max(int(line) for line in result.stdout.split()) if result.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def gpu_ready():
    """Si Whisper puede usar la GPU. No basta con que haya una: sin las
    bibliotecas del extra «cuda» el modelo carga y falla en la primera frase, y
    una tarjeta antigua no admite float16."""
    try:
        import ctypes

        import ctranslate2
        if not ctranslate2.get_cuda_device_count() or "float16" not in ctranslate2.get_supported_compute_types("cuda"):
            return False
        for library in ("cublas64_12.dll", "cudnn64_9.dll") if sistema.WINDOWS \
                else ("libcublas.so.12", "libcudnn.so.9"):
            ctypes.CDLL(library)
    except Exception:       # controlador ausente o antiguo, bibliotecas que faltan…
        return False
    return True


def whisper_device(name, ready=gpu_ready):
    """«auto»: la GPU si se puede usar; si no, la CPU."""
    if name != "auto":
        return name
    chosen = "cuda" if ready() else "cpu"
    echo("Whisper usa " + ("la GPU." if chosen == "cuda" else "la CPU: no hay una GPU NVIDIA que pueda usar."))
    return chosen


def whisper_model(name, device, memory=gpu_memory_mib):
    """«auto»: medium si la GPU puede con él, que entiende mucho mejor la voz
    lejana por unos 120 ms más por frase; small en CPU o con poca memoria."""
    if name != "auto":
        return name
    if device == "cuda" and (memory() or 0) >= AUTO_GPU_MIB:
        chosen = "medium"
    else:
        chosen = "small"
    echo(f"Modelo de Whisper: {chosen} (automático).")
    return chosen


def mcp_command(early):
    """Las órdenes de los MCP propios. Guardar, borrar y comprobar solo desde el
    panel; el secreto, tecleado en una terminal o en la ventana, nunca desde Claude."""
    from . import mcp_propios
    try:
        if early.mcp_secreto:
            identifier, name = early.mcp_secreto
            if sistema.is_terminal() and not mcp_propios.from_claude():
                import getpass
                entry = mcp_propios.find(identifier)
                if entry and mcp_propios.remote(entry):
                    # Va tal cual en la cabecera: con «Bearer » delante si el servicio lo pide así.
                    prompt = f"Valor de la cabecera {name} para {identifier} (con «Bearer » si lo pide): "
                else:
                    prompt = f"Valor de {name} para {identifier}: "
                value = getpass.getpass(prompt)
            elif mcp_propios.from_panel():
                # Desde la ventana: JSON por la entrada estándar, nunca en los argumentos.
                try:
                    data = json.loads(sys.stdin.read() or "{}")
                    value = str(data.get("valor") or "").strip() if isinstance(data, dict) else ""
                except ValueError:
                    value = ""
            else:
                print_json({"ok": False, "error": "El valor lo escribes tú en la ventana de Torvis o en una terminal."})
                return 1
            mcp_propios.set_secret(identifier, name, value)
            print_json({"ok": True})
            return 0
        if not mcp_propios.from_panel():
            print_json({"ok": False, "error": "Los MCP propios se añaden y cambian solo desde el panel de Torvis."})
            return 1
        if early.mcp_borrar:
            mcp_propios.remove(early.mcp_borrar)
            print_json({"ok": True})
            return 0
        if early.mcp_login:
            return mcp_login_in_background(early.mcp_login)
        if early.mcp_login_cancelar:
            mcp_login_cancel(early.mcp_login_cancelar)
            print_json({"ok": True})
            return 0
        raw = json.loads(early.mcp_guardar or early.mcp_comprobar)
        if early.mcp_guardar:
            entry = mcp_propios.save(raw)
            print_json({"ok": True, "id": entry["id"]})
            return 0
        entry = mcp_propios.validate(raw)
        known = mcp_propios.find(entry["id"])
        env = mcp_propios.secrets(known) if known and mcp_propios.sealed(known) else {}
        print_json({"ok": True, "herramientas": mcp_propios.list_tools(entry, env)})
        return 0
    except mcp_propios.McpError as exc:
        print_json({"ok": False, "error": str(exc), **({"oauth": True} if exc.oauth else {})})
    except ValueError as exc:
        print_json({"ok": False, "error": str(exc)})
    except Exception as exc:   # el servidor no arrancó, tardó o no habla MCP
        print_json({"ok": False, "error": f"El servidor no respondió como un MCP ({type(exc).__name__})."})
    return 1


def mcp_login_key(identifier):
    return "mcp:" + identifier


def elevenlabs_voices(path=None):
    """Las voces de la cuenta de ElevenLabs para el panel; la clave no sale."""
    from . import voces
    try:
        key = config.resolve(path)[0].get("elevenlabs_key")
        print_json({"ok": True, **voces.elevenlabs(key)})
        return 0
    except (config.ConfigError, voces.VoiceError) as exc:
        print_json({"ok": False, "error": str(exc)})
        return 1


def engine_search_key(path=None):
    """La clave del buscador, desde la ventana, por la entrada estándar."""
    from . import mcp_propios
    from .motores import busqueda
    if not mcp_propios.from_panel():
        print_json({"ok": False, "error": "La clave se pone desde la ventana de Torvis."})
        return 1
    try:
        data = json.loads(sys.stdin.read() or "{}")
        ok, why, left = busqueda.save_key(str(data.get("clave") or ""), path)
        print_json({"ok": ok, "error": why, "busquedas": left})
        return 0 if ok else 1
    except (config.ConfigError, ValueError) as exc:
        print_json({"ok": False, "error": str(exc)})
        return 1


def engine_key(provider, path=None):
    """Guarda la clave que escribió el usuario en la ventana. Llega como JSON por la entrada
    estándar, para que no aparezca en la lista de procesos."""
    from . import mcp_propios
    from .motores import modelos
    if not mcp_propios.from_panel():
        print_json({"ok": False, "error": "Las claves se ponen desde la ventana de Torvis."})
        return 1
    try:
        data = json.loads(sys.stdin.read() or "{}")
        ok, why, count = modelos.save_key(provider, str(data.get("clave") or ""), path, data.get("direccion"))
        print_json({"ok": ok, "error": why, "modelos": count})
        return 0 if ok else 1
    except (config.ConfigError, ValueError) as exc:
        print_json({"ok": False, "error": str(exc)})
        return 1


def engine_models(path=None):
    """Los modelos de todas las IA conectadas, para el selector del panel."""
    from .motores import modelos
    try:
        print_json(modelos.listing(path, state_dir()))
        return 0
    except (config.ConfigError, ValueError) as exc:
        print_json({"ok": False, "error": str(exc)})
        return 1


def engine_favorite(identifier):
    from .motores import modelos
    try:
        print_json({"ok": True, **modelos.toggle_favorite(identifier, state_dir())})
        return 0
    except (OSError, ValueError) as exc:
        print_json({"ok": False, "error": str(exc)})
        return 1


def engine_connect(provider, path=None):
    """Conecta una IA en la nube o el buscador («tavily»). En una terminal, pide la clave; desde el
    panel, abre esa terminal. Claude no puede hacer ninguna de las dos."""
    from . import mcp_propios
    from .motores import busqueda, modelos
    if provider == "chatgpt":
        return chatgpt_connect(path)
    if provider in ("codex", "codex-codigo"):
        return codex_connect(provider)
    if provider in ("antigravity", "copilot", "grok", "openrouter-cuenta"):
        return account_connect(provider, path)
    if provider == "ollama":
        return ollama_connect(path)
    search = provider == "tavily"
    account = provider in ("claude", "claude-consola")
    if not mcp_propios.from_claude() and sistema.is_terminal():
        try:
            if account:
                done = claude_install() and git_install() and claude_login(provider)
            elif search:
                done = busqueda.ask_key(path, echo=echo)
            else:
                done = modelos.ask_key(provider, path, echo=echo)
        except (config.ConfigError, ValueError) as exc:
            echo(str(exc))
            done = False
        except (KeyboardInterrupt, EOFError):
            echo("\nNo cambié nada.")
            return 1
        # La terminal que abre el panel se cierra al terminar: dar tiempo a leer.
        try:
            input("\nPulsa Intro para cerrar.")
        except (KeyboardInterrupt, EOFError):
            pass
        return 0 if done else 1
    if not mcp_propios.from_panel():
        print_json({"ok": False, "error": "Conéctalo desde el panel de Torvis o en una terminal."})
        return 1
    try:
        choice = config.resolve(path, environ={}, load_secrets=False)[0]["admin_terminal"]
        if search:
            modelos.in_terminal(["--conectar-busqueda"], busqueda.TITLE, path, choice)
        elif account:
            modelos.in_terminal(["--conectar-ia", provider], modelos.TITLE, path, choice)
        else:
            modelos.open_terminal(provider, path, choice)
    except (config.ConfigError, OSError, ValueError) as exc:
        print_json({"ok": False, "error": str(exc)})
        return 1
    print_json({"ok": True})
    return 0


def engine_program(name):
    from .motores import claude
    return claude.program() if name == "claude" else shutil.which(name)


def claude_install():
    """Con Claude Code ya instalado, nada. Si falta, lo instala con el instalador oficial de Anthropic,
    aquí a la vista: para entrar con la cuenta de Claude no hay otra forma."""
    from .instalar import InstallError
    from .motores import claude
    if engine_program("claude"):
        return True
    echo("Para entrar con tu cuenta de Claude hace falta Claude Code, el programa oficial de Anthropic.\n"
         "Lo instalo desde claude.ai, solo para tu usuario…\n")
    try:
        done = claude.install()
    except (OSError, InstallError, subprocess.SubprocessError) as exc:
        echo(f"No pude instalar Claude Code ({exc}). Revisa la conexión y vuelve a intentarlo.")
        return False
    if not done:
        echo("\nClaude Code no quedó instalado. Lee lo de arriba y vuelve a intentarlo.")
    return bool(done)


def git_install(run=None):
    """En Windows, Claude Code ejecuta las órdenes con el bash de Git. Si falta, se instala aquí, a la vista;
    si no se puede, se dice dónde está y se sigue: para hablar no hace falta. Devuelve siempre True."""
    if not sistema.WINDOWS or sistema.git_bash():
        return True
    import subprocess
    echo("Instalo Git para Windows, que Claude usa para ejecutar órdenes. Windows te pedirá permiso…\n")
    try:
        (run or subprocess.run)(["winget", "install", "--id", "Git.Git", "-e", "--source", "winget", "--silent",
                                 "--accept-package-agreements", "--accept-source-agreements"], check=False)
    except OSError:
        pass        # Windows sin winget
    if not sistema.git_bash():
        echo("Git no quedó instalado. Sin él, Claude te contesta pero no puede ejecutar órdenes.\n"
             "Puedes instalarlo cuando quieras desde https://git-scm.com/download/win\n")
    return True


def claude_login(way):
    """Entrar en Claude con el propio Claude Code: él abre el navegador y
    guarda la sesión; Torvis no la ve. Es la única forma que Anthropic permite
    de usar el plan de claude.ai."""
    import subprocess
    console = way == "claude-consola"
    echo("Claude Code abrirá tu navegador. " + (
        "Entra con tu cuenta de la API (platform.claude.com): se paga por uso.\n"
        "Cambia también la cuenta de tu Claude Code." if console else "Entra con tu cuenta de Claude."))
    done = subprocess.run([engine_program("claude"), "auth", "login", "--console" if console else "--claudeai"],
                          check=False).returncode == 0
    echo("\nListo: ya puedes elegir un modelo de Claude en el panel de Torvis." if done
         else "\nClaude Code no terminó de entrar. No cambié nada.")
    return done


def chatgpt_connect(path=None):
    """Entrar con ChatGPT en el navegador. Desde el panel, en segundo plano."""
    from . import catalogo_estado, mcp_oauth, mcp_propios
    from .motores import chatgpt
    if not mcp_propios.from_claude() and sistema.is_terminal():
        echo("Se abrirá tu navegador. Entra con tu cuenta de ChatGPT y permite que Torvis use tu plan.")
        try:
            chatgpt.login(path)
        except (config.ConfigError, mcp_oauth.LoginError) as exc:
            echo(str(exc))
            return 1
        except KeyboardInterrupt:
            echo("\nNo cambié nada.")
            return 1
        catalogo_estado.save_login(chatgpt.LOGIN, {"estado": "conectado"})
        echo("Listo: ya puedes elegir un modelo de ChatGPT en el panel de Torvis.")
        return 0
    if not mcp_propios.from_panel():
        print_json({"ok": False, "error": "Conéctalo desde el panel de Torvis o en una terminal."})
        return 1
    return login_in_background(chatgpt.LOGIN, lambda current: chatgpt.login(path, still_current=current) or {})


def codex_connect(way):
    """Entrar con Codex, en el navegador o con un código de un solo uso."""
    from . import catalogo_estado, mcp_oauth, mcp_propios
    from .motores import codex
    method = "chatgptDeviceCode" if way == "codex-codigo" else "chatgpt"
    if not mcp_propios.from_claude() and sistema.is_terminal():
        if not codex.program():
            echo("Primero descargo Codex, el programa de OpenAI: puede tardar unos minutos.")
        echo("Se abrirá tu navegador. Entra con tu cuenta de ChatGPT para usar Codex desde Torvis.")
        try:
            codex.login(method, show=lambda page, code: echo(f"Escribe el código {code} en {page}"))
        except mcp_oauth.LoginError as exc:
            echo(str(exc))
            return 1
        except KeyboardInterrupt:
            echo("\nNo cambié nada.")
            return 1
        catalogo_estado.save_login(codex.LOGIN, {"estado": "conectado"})
        echo("Listo: ya puedes elegir un modelo de ChatGPT (Codex) en el panel de Torvis.")
        return 0
    if not mcp_propios.from_panel():
        print_json({"ok": False, "error": "Conéctalo desde el panel de Torvis o en una terminal."})
        return 1

    def login(current):
        def show(page, code):
            if current():   # el panel lo enseña mientras se espera
                state = catalogo_estado.read_login().get(codex.LOGIN) or {}
                catalogo_estado.save_login(codex.LOGIN, {**state, "codigo": code, "direccion": page})
        codex.login(method, show=show, still_current=current)
        return {}
    return login_in_background(codex.LOGIN, login)


def terminal_order(what):
    """La orden de Torvis que pide datos del usuario en una terminal, o None. Lista cerrada: el botón de la
    ventana no sirve para ejecutar otra cosa."""
    from . import mcp_propios
    if what == ["spotify"]:
        return ["--conectar", "spotify"]
    if what == ["moodle"]:
        return ["md", "login"]
    if len(what) == 3 and what[0] == "mcp":
        entry = mcp_propios.find(what[1])
        if entry and what[2] in mcp_propios.secret_names(entry):
            return ["--mcp-secreto", what[1], what[2]]
    return None


def run_in_terminal(what, path=None):
    """--en-terminal: desde el panel o la ventana abre una terminal con esa orden; ya en ella, la hace y espera a
    Intro, para que se lea cómo acabó. Así nadie tiene que copiar y pegar órdenes."""
    from . import mcp_propios
    from .motores import modelos
    order = terminal_order(what)
    if order is None or mcp_propios.from_claude():
        print_json({"ok": False, "error": "Eso no se puede abrir en una terminal."})
        return 1
    if not sistema.is_terminal():
        if not mcp_propios.from_panel():
            print_json({"ok": False, "error": "Ábrelo desde el panel de Torvis o en una terminal."})
            return 1
        try:
            choice = config.resolve(path, environ={}, load_secrets=False)[0]["admin_terminal"]
            modelos.in_terminal(["--en-terminal", *what], modelos.TITLE, path, choice)
        except (config.ConfigError, OSError, ValueError) as exc:
            print_json({"ok": False, "error": str(exc)})
            return 1
        print_json({"ok": True})
        return 0
    sistema.set_console_title(modelos.TITLE)
    where = ["--config", str(path)] if path else []
    code = 0
    try:
        # «md» son subórdenes aparte, con su --config detrás.
        code = main(["md", *where, *order[1:]] if order[0] == "md" else [*where, *order])
    except SystemExit as exc:
        if isinstance(exc.code, str):
            echo(exc.code)
        code = exc.code if isinstance(exc.code, int) else 1 if exc.code else 0
    except KeyboardInterrupt:
        echo("\nNo cambié nada.")
        code = 1
    try:
        input("\nPulsa Intro para cerrar.")
    except (KeyboardInterrupt, EOFError):
        pass
    return code


def ollama_connect(path=None):
    """Deja Ollama listo para usar: lo instala si falta, espera a que esté encendido y, si no tiene
    ningún modelo, descarga el recomendado. En una terminal, a la vista; desde el panel, la abre."""
    from . import mcp_propios
    from .motores import modelos
    if mcp_propios.from_claude() or not sistema.is_terminal():
        if not mcp_propios.from_panel():
            print_json({"ok": False, "error": "Prepáralo desde el panel de Torvis o en una terminal."})
            return 1
        try:
            choice = config.resolve(path, environ={}, load_secrets=False)[0]["admin_terminal"]
            modelos.in_terminal(["--conectar-ia", "ollama"], "Torvis · Ollama", path, choice)
        except (config.ConfigError, OSError, ValueError) as exc:
            print_json({"ok": False, "error": str(exc)})
            return 1
        print_json({"ok": True})
        return 0
    try:
        done = ollama_prepare(path)
    except KeyboardInterrupt:
        echo("\nLo dejé a medias. Vuelve a pulsar el botón para seguir donde se quedó.")
        done = False
    try:
        input("\nPulsa Intro para cerrar.")
    except (KeyboardInterrupt, EOFError):
        pass
    return 0 if done else 1


def ollama_prepare(path=None):
    from .instalar import InstallError
    from .motores import ollama
    address = config.resolve(path, environ={}, load_secrets=False)[0].get("engine_ollama")
    program = ollama.program()
    if not program:
        echo("Instalo Ollama con su instalador oficial, de ollama.com. Es gratis y funciona sin internet.")
        if not sistema.WINDOWS:
            echo("Te pedirá tu contraseña: Ollama se instala para todo el equipo y deja su servicio en marcha.")
        echo("")
        try:
            program = ollama.install()
        except (OSError, InstallError, subprocess.SubprocessError) as exc:
            echo(f"No pude instalar Ollama ({exc}). Revisa la conexión y vuelve a intentarlo.")
            return False
        if not program:
            echo("\nOllama no quedó instalado. Lee lo de arriba y vuelve a intentarlo.")
            return False
    echo("Espero a que Ollama esté encendido…")
    found = ollama.wait_running(program, address)
    if found is None:
        echo("Ollama no contesta. Ábrelo desde el menú de aplicaciones"
             + ("" if sistema.WINDOWS else " o escribe «systemctl start ollama»") + " y vuelve a intentarlo.")
        return False
    if not found:
        echo(f"\nDescargo {ollama.MODEL}, el modelo recomendado para empezar: son unos 3 GB.\n")
        if not ollama.pull(program):
            echo("\nNo terminó de descargarse. Vuelve a pulsar el botón para seguir donde se quedó.")
            return False
    echo("\nListo: en Torvis, pulsa «Usar» en «Sin cuenta, en este equipo».")
    return True


def account_connect(way, path=None):
    """Entrar con la cuenta de Google (Antigravity), GitHub, Grok u OpenRouter."""
    from . import catalogo_estado, mcp_oauth, mcp_propios
    from .motores import acp, antigravity, openrouter
    if way == "antigravity":
        key, name = antigravity.LOGIN, "Google"

        def login(current):
            antigravity.login(still_current=current)
    elif way in ("copilot", "grok"):
        account = {"copilot": acp.COPILOT, "grok": acp.GROK}[way]
        key, name = account.LOGIN, account.name

        def login(current):     # baja antes el programa, si falta
            account.login(still_current=current)
    else:
        key, name = openrouter.LOGIN, "OpenRouter"

        def login(current):
            openrouter.login(path, still_current=current)
    if not mcp_propios.from_claude() and sistema.is_terminal():
        if way != "openrouter-cuenta":
            echo("Si falta su programa oficial, lo descargo antes: puede tardar unos minutos.")
        echo(f"Si hace falta, se abrirá tu navegador. Entra con tu cuenta de {name}.")
        try:
            login(lambda: True)
        except (config.ConfigError, mcp_oauth.LoginError) as exc:
            echo(str(exc))
            return 1
        except KeyboardInterrupt:
            echo("\nNo cambié nada.")
            return 1
        catalogo_estado.save_login(key, {"estado": "conectado"})
        echo(f"Listo: ya puedes elegir un modelo de {name} en el panel de Torvis.")
        return 0
    if not mcp_propios.from_panel():
        print_json({"ok": False, "error": "Conéctalo desde el panel de Torvis o en una terminal."})
        return 1
    return login_in_background(key, lambda current: login(current) or {})


def account_cancel():
    from . import catalogo_estado, mcp_propios
    from .motores import acp, antigravity, chatgpt, codex, openrouter
    if not mcp_propios.from_panel():
        print_json({"ok": False, "error": "Se cancela desde el panel de Torvis."})
        return 1
    states = catalogo_estado.read_login()
    for key, names in ((chatgpt.LOGIN, ("chatgpt",)), (codex.LOGIN, ("codex", "codex-codigo")),
                       (antigravity.LOGIN, ("antigravity",)), (acp.COPILOT.LOGIN, ("copilot",)),
                       (acp.GROK.LOGIN, ("grok",)), (openrouter.LOGIN, ("openrouter-cuenta",))):
        if (states.get(key) or {}).get("estado") == "en curso":
            login_cancel(key, b"--conectar-ia", names)
    print_json({"ok": True})
    return 0


def engine_disconnect(provider, path=None):
    from . import mcp_propios
    from .motores import busqueda, modelos
    from .motores.proveedores import ProviderError
    if not mcp_propios.from_panel():
        print_json({"ok": False, "error": "Se desconecta desde el panel de Torvis."})
        return 1
    try:
        notice = None
        if provider == "chatgpt":
            from .motores import chatgpt
            if not chatgpt.revoke(path):
                notice = ("Torvis ya no tiene tu sesión, pero OpenAI no confirmó que la cerró. Quítala en ChatGPT, "
                          "Ajustes → Seguridad e inicio de sesión.")
        elif provider == "codex":
            from .motores import codex
            codex.logout()
        elif provider == "antigravity":
            from .motores import antigravity
            antigravity.logout()
            notice = "Torvis ya no usa tu cuenta de Google. En Antigravity sigue abierta."
        elif provider in ("copilot", "grok"):
            modelos.PROGRAMS[provider].logout()
            if provider == "copilot":
                notice = ("Torvis ya no usa tu cuenta de GitHub. Para cerrar también el permiso: GitHub, Settings → "
                          "Applications.")
        active = busqueda.disconnect(path) is not None if provider == "tavily" else modelos.disconnect(provider, path)
        print_json({"ok": True, "activo": active, "aviso": notice})
        return 0
    except (config.ConfigError, ProviderError, ValueError) as exc:
        print_json({"ok": False, "error": str(exc)})
        return 1


def voice_download_in_background(identifier, fork=sistema.fork):
    """Descarga una voz del catálogo sin esperar: Noctalia corta las órdenes
    largas. El panel sigue el progreso con las opciones (voces.status)."""
    from . import mcp_propios, voces
    if identifier not in voces.BY_ID:
        print_json({"ok": False, "error": "Esa voz no está en el catálogo de Torvis."})
        return 1
    if mcp_propios.from_claude():
        print_json({"ok": False, "error": "Las voces se descargan desde el panel."})
        return 1
    pid = fork()
    if pid:
        print_json({"ok": True, "started": True})
        return 0
    sistema.go_background()
    try:
        voces.download(identifier)
    except Exception:
        os._exit(1)
    os._exit(0)


def mcp_login_in_background(identifier):
    from . import mcp_oauth, mcp_propios
    entry = mcp_propios.find(identifier)
    if entry is None or not mcp_propios.oauth(entry):
        raise mcp_propios.McpError("Ese servidor no usa inicio de sesión.")
    if not mcp_propios.sealed(entry):
        raise mcp_propios.McpError("Cambió fuera del panel: revísalo y vuelve a guardarlo.")
    return login_in_background(mcp_login_key(identifier), lambda current: {
        "herramientas": mcp_oauth.login(entry, still_current=current)[:100]})


def login_in_background(key, login):
    """Como Google: Noctalia corta las órdenes a los ~5 s y el inicio de
    sesión espera al navegador. El hijo sigue solo y deja el resultado en
    catalogo_estado.LOGIN_FILE con su intento: si lo cancelan o empieza otro,
    lo que traiga el navegador ya no se guarda. login(vigente) devuelve lo que
    se añade al estado «conectado»."""
    import secrets

    from . import catalogo_estado, mcp_oauth
    attempt = sistema.handed() or secrets.token_hex(8)
    pid = sistema.fork(attempt)
    if pid:
        catalogo_estado.save_login(key, {"estado": "en curso", "intento": attempt, "pid": pid,
                                         **({"inicio": sistema.started_at(pid)} if sistema.WINDOWS else {})})
        print_json({"ok": True, "started": True})
        return 0
    sistema.go_background()

    def current():
        # Espera un momento a que el padre anote el intento (corre a la vez).
        for _ in range(50):
            state = catalogo_estado.read_login().get(key) or {}
            if state.get("intento") == attempt:
                return state.get("estado") == "en curso"
            time.sleep(0.1)
        return False
    try:
        result = login(current)
        catalogo_estado.save_login(key, {"estado": "conectado", **result})
    except mcp_oauth.LoginError as exc:
        if exc.state != "cancelado" and current():
            catalogo_estado.save_login(key, {"estado": exc.state, "error": str(exc)[:300]})
    except Exception as exc:
        if current():
            catalogo_estado.save_login(key, {"estado": "error",
                                             "error": f"No se pudo iniciar sesión ({type(exc).__name__})."})
    os._exit(0)


def mcp_login_cancel(identifier, kill=os.kill):
    login_cancel(mcp_login_key(identifier), b"--mcp-login", (identifier,), kill)


def login_cancel(key, option, identifiers, kill=os.kill):
    """Cancela el inicio de sesión en curso: el proceso que espera al
    navegador termina y su intento deja de valer."""
    from . import catalogo_estado
    state = catalogo_estado.read_login().get(key) or {}
    pid = state.get("pid")
    if state.get("estado") == "en curso" and isinstance(pid, int) and pid > 1:
        # Solo si sigue siendo ese inicio de sesión (el pid pudo reutilizarse).
        if sistema.WINDOWS:
            same = state.get("inicio") is not None and sistema.started_at(pid) == state["inicio"]
        else:
            try:
                cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
            except OSError:
                cmdline = []
            same = option in cmdline and any(i.encode() in cmdline for i in identifiers)
        if same:
            try:
                if sistema.WINDOWS:
                    sistema.stop_group(pid, force=True)     # con el programa que espera al navegador
                else:
                    kill(pid, signal.SIGTERM)
            except OSError:
                pass
    catalogo_estado.save_login(key, {"estado": "cancelado"})


def build_briefing(args, agent):
    """El resumen del día, con el correo si Google está conectado y se quiere.
    Los correos los elige la IA que esté en uso, y a ninguna otra le llegan."""
    if not args.briefing:
        return None
    mail = None
    if args.briefing_mail and "google" in agent.catalog:
        from . import correo_importante, google_cuenta

        def mail():
            ask = getattr(agent.engine, "quick", None)      # la IA se puede cambiar en marcha
            return correo_importante.check(google_cuenta.read, ask) if ask else (None, [])
    return resumen.Daily(agent.state_dir, agent.briefing_events, agent.briefing_pending,
                         name=args.name, out=echo, mail=mail)


def voiceprint_file():
    return state_dir() / huella.FILENAME


def build_owner(args):
    """El verificador de voz, si hay huella guardada y está activado."""
    if not (args.voiceprint and huella.available()):
        return None
    record = huella.load_record(voiceprint_file())
    if record is None or not huella.model_path().exists():
        return None
    try:
        verifier = huella.Verifier(record[0], huella.Extractor(), args.voiceprint_strictness, record[1])
    except Exception as exc:
        echo(f"Aviso: no pude cargar tu huella de voz ({type(exc).__name__}); escucho a cualquiera.")
        return None
    echo("Reconozco tu voz: ignoro otras voces.")
    return verifier


def catalog_rows(active, environ=None):
    """Cada paquete del catálogo: si está activo y lo que le falta para arrancar."""
    from . import catalogo_estado
    return catalogo_estado.rows(active, environ=environ, with_session=False)


def session_note(identifier):
    """La cuenta conectada a un paquete, si la hay; nunca el token."""
    if identifier == "google":
        from . import google_cuenta as store
    elif identifier == "spotify":
        from . import spotify_cuenta as store
    else:
        return ""
    try:
        state = store.status()
    except RuntimeError:
        return " (sesión: no se pudo leer el llavero)"
    if not state["connected"]:
        return f" (sin sesión: torvis --conectar {identifier})"
    detail = f"nivel {state['level']}" if identifier == "google" else f"cuenta {state['product'] or 'desconocida'}"
    return f" (sesión: {state['account']}, {detail})"


def catalog_command(path, environ):
    try:
        values, _ = config.resolve(path, environ)
    except config.ConfigError as exc:
        raise SystemExit(f"Configuración no válida: {exc}") from None
    for row in catalog_rows(set(values.get("catalog") or []), environ):
        state = "activo" if row["activo"] else "inactivo"
        missing = f" (falta {', '.join(row['falta'])})" if row["falta"] else ""
        echo(f"{row['id']:<10} {row['nombre']}: {row['descripcion']} [{state}]{missing}{session_note(row['id'])}")
    echo("Para activar uno: torvis --set catalogo.activos google,spotify")
    raise SystemExit(0)


def set_active(path, values, identifier, active):
    """Añade o quita un paquete de catalogo.activos, conservando los demás."""
    current = list(values.get("catalog") or [])
    if active:
        wanted = current if identifier in current else current + [identifier]
    else:
        wanted = [i for i in current if i != identifier]
    if wanted != current:
        config.set_value("catalogo.activos", ",".join(wanted), path)


def ask(question, reader=None):
    """Una pregunta de sí o no en la terminal; sin terminal, no."""
    if not sistema.is_terminal():
        return False
    return (reader or input)(question + " [s/N] ").strip().lower() in {"s", "si", "sí", "y", "yes"}


def spotify_needs():
    """Lo que falta instalar para Spotify, en palabras."""
    from . import instalar
    package = catalogo.SPOTIFY
    return ([] if instalar.find_node(package.origen.node_minimo)
            else [f"Node.js {instalar.NODE_VERSION} (unos {instalar.NODE_MB} MB)"]) + \
        ([] if instalar.installed(package) else ["el servidor de Spotify (unos 25 MB)"])


def install_spotify(say=lambda text: None):
    """Node.js y el servidor de Spotify, si faltan, en la carpeta de Torvis."""
    from . import instalar
    package = catalogo.SPOTIFY
    node = instalar.find_node(package.origen.node_minimo)
    if not node:
        say("Bajando Node.js y comprobando su SHA-256…")
        node = instalar.install_node()
    if not instalar.installed(package):
        say("Instalando el servidor de Spotify en su versión fijada (tarda un poco)…")
        instalar.install_package(package, node)


def connect_spotify_in_background(early, values):
    """Para la ventana: la app (Client ID y Client Secret) llega como JSON por
    la entrada estándar, solo desde la ventana o el panel, nunca desde la IA.
    Pulsar «Conectar» es el permiso para instalar lo que falte. El hijo sigue
    solo y deja el resultado en catalogo_estado.LOGIN_FILE, como Google."""
    from . import catalogo_estado, instalar, mcp_propios, spotify_cuenta
    # En Windows fork() repite la orden en otro proceso, sin esta entrada:
    # la copia hija se salta esta parte y toma la app del llavero.
    if not sistema.handed():
        if not mcp_propios.from_panel():
            print_json({"ok": False, "error": "Spotify se conecta desde la ventana de Torvis o en una terminal."})
            raise SystemExit(1)
        try:
            data = json.loads(sys.stdin.read() or "{}")
            spotify_cuenta.save_app(data.get("client_id"), data.get("client_secret"))
        except (ValueError, AttributeError):
            print_json({"ok": False, "error": "No llegaron los datos de tu app."})
            raise SystemExit(1) from None
        except spotify_cuenta.SpotifyError as exc:
            print_json({"ok": False, "error": str(exc)})
            raise SystemExit(1) from None
        catalogo_estado.save_login("spotify", {"estado": "en curso"})
    if sistema.fork():
        print_json({"ok": True, "started": True})
        raise SystemExit(0)
    sistema.go_background()
    catalogo_estado.save_login("spotify", {"estado": "en curso", "pid": os.getpid()})
    try:
        client_id, client_secret = spotify_cuenta.take_app()
        install_spotify()
        account, product = spotify_cuenta.login(client_id, client_secret)
        set_active(early.config, values, "spotify", True)
        catalogo_estado.save_login("spotify", {"estado": "conectado", "cuenta": account, "producto": product})
    except Exception as exc:
        known = isinstance(exc, (spotify_cuenta.SpotifyError, instalar.InstallError, config.ConfigError))
        catalogo_estado.save_login("spotify", {"estado": "error", "error": str(exc)[:300] if known
                                               else "No se pudo conectar Spotify."})
    os._exit(0)


def connect_spotify(early, values, reader=None, secret_reader=None):
    """Instala lo que falte (con permiso), guía la creación de la app de
    Spotify del usuario e inicia la sesión."""
    import getpass

    from . import spotify_cuenta
    reader = reader or input
    secret_reader = secret_reader or getpass.getpass
    needs = spotify_needs()
    if needs:
        echo(f"Spotify necesita {' y '.join(needs)}, en {lanzador.data_dir()}. No toca el sistema ni usa sudo.")
        if not ask("¿Lo instalo?", reader):
            raise SystemExit("No instalé nada.")
        install_spotify(echo)
    if spotify_cuenta.read() and not early.nueva_app:
        account = spotify_cuenta.status()["account"]
        echo(f"Spotify ya estaba conectado ({account}).")
        return account, spotify_cuenta.status()["product"]
    echo("Spotify necesita una app tuya (gratis, una sola vez):\n"
         f"  1. Abre {spotify_cuenta.DASHBOARD} y pulsa «Create app».\n"
         "  2. Ponle cualquier nombre y descripción.\n"
         f"  3. En «Redirect URIs» escribe exactamente {spotify_cuenta.REDIRECT} y pulsa «Add».\n"
         "  4. Marca «Web API», acepta las condiciones y guarda.\n"
         "  5. En «Settings» copia el Client ID y, con «View client secret», el Client Secret.")
    client_id = reader("Client ID: ")
    client_secret = secret_reader("Client Secret (no se muestra): ")
    echo("Abriendo el navegador para que aceptes los permisos…")
    return spotify_cuenta.login(client_id, client_secret)


def forget_old_mail_quietly():
    """Con Google conectado, la sesión del correo antiguo ya no sirve."""
    from . import google_cuenta
    try:
        google_cuenta.forget_old_mail()
    except google_cuenta.GoogleError:
        pass


def connect_google_in_background(early, values, level):
    """Para el panel: Noctalia corta las órdenes a los ~5 s y el inicio de
    sesión espera al navegador. El hijo sigue solo y deja el resultado en
    catalogo_estado.LOGIN_FILE; el panel vuelve a pedir el estado."""
    from . import catalogo_estado, google_cuenta
    catalogo_estado.save_login("google", {"estado": "en curso", "nivel": level})
    if sistema.fork():
        print_json({"ok": True, "started": True})
        raise SystemExit(0)
    sistema.go_background()
    try:
        account = google_cuenta.login(level)
        forget_old_mail_quietly()
        lanzador.fetch("google")
        if level != values.get("catalog_google_level"):
            config.set_value("catalogo.google.nivel", level, early.config)
        set_active(early.config, values, "google", True)
        catalogo_estado.save_login("google", {"estado": "conectado", "cuenta": account})
    except Exception as exc:
        known = isinstance(exc, (google_cuenta.GoogleError, config.ConfigError))
        catalogo_estado.save_login("google", {"estado": "error", "error": str(exc)[:300] if known
                                              else "No se pudo iniciar sesión."})
    os._exit(0)


def connect_command(early, environ):
    """--conectar / --desconectar: la sesión de un paquete del catálogo."""
    from . import google_cuenta, instalar, spotify_cuenta
    identifier = early.conectar or early.desconectar
    package = catalogo.PAQUETES.get(identifier)
    if package is None:
        raise SystemExit(f"«{identifier}» no está en el catálogo. Mira cuáles hay con: torvis --catalogo")
    if identifier == "spotify":
        try:
            values, _ = config.resolve(early.config, environ)
            if early.desconectar:
                had = spotify_cuenta.logout()
                set_active(early.config, values, identifier, False)
                if getattr(early, "borrar", False):
                    instalar.remove(package)
                echo(("Sesión de Spotify borrada del llavero. " if had else "No había sesión de Spotify. ")
                     + f"Para quitarle el acceso del todo, entra en {spotify_cuenta.APPS}.")
                raise SystemExit(0)
            if getattr(early, "segundo_plano", False):
                connect_spotify_in_background(early, values)
            account, product = connect_spotify(early, values)
            set_active(early.config, values, identifier, True)
        except (spotify_cuenta.SpotifyError, instalar.InstallError, config.ConfigError) as exc:
            raise SystemExit(str(exc)) from None
        note = "" if product == "premium" else (" Tu cuenta no es Premium: buscar y ver listas funciona, pero "
                                                "controlar la reproducción por la API no; para eso sigue la "
                                                "música general.")
        echo(f"Conecté Spotify ({account}).{note} Si Torvis está en marcha como servicio, reinícialo: "
             + service.by_hand("restart"))
        raise SystemExit(0)
    try:
        values, _ = config.resolve(early.config, environ)
        if early.desconectar:
            from . import google_calendario
            had = google_cuenta.logout()
            set_active(early.config, values, identifier, False)
            google_calendario.forget(state_dir())
            echo(("Sesión de Google revocada y borrada del llavero" if had else "No había sesión de Google")
                 + ". Tu agenda guardada en este equipo, también borrada.")
            # Google no instala nada: --borrar no tiene qué quitar.
            raise SystemExit(0)
        level = early.nivel or values.get("catalog_google_level") or package.nivel_defecto
        if early.segundo_plano:
            connect_google_in_background(early, values, level)
        echo("Abriendo el navegador para iniciar sesión en Google…")
        account = google_cuenta.login(level)
        forget_old_mail_quietly()
        lanzador.fetch("google")
        if early.nivel and early.nivel != values.get("catalog_google_level"):
            config.set_value("catalogo.google.nivel", level, early.config)
        set_active(early.config, values, identifier, True)
    except (google_cuenta.GoogleError, config.ConfigError) as exc:
        raise SystemExit(str(exc)) from None
    echo(f"Conecté {account} con el nivel «{level}». Si Torvis está en marcha como servicio, "
         "reinícialo: " + service.by_hand("restart"))
    raise SystemExit(0)


def catalog_warnings(agent, environ=None):
    """Revisa al arrancar los paquetes activos: quita del motor los que no
    podrían funcionar (falta un programa, la sesión o sus permisos), para que
    no arranquen y fallen en cada orden, y devuelve los avisos."""
    warnings = [f"Aviso: «{identifier}» no está en el catálogo de Torvis; lo omito."
                for identifier in agent.unknown_catalog]
    for row in catalog_rows(set(agent.catalog), environ):
        if row["activo"] and row["falta"]:
            agent.catalog.pop(row["id"], None)
            warnings.append(f"Aviso: a {row['nombre']} le falta {', '.join(row['falta'])}; no lo arranco. "
                            f"Arréglalo con: torvis --conectar {row['id']}")
    if "google" in agent.catalog:
        from . import google_cuenta
        level = agent.catalog_levels.get("google") or catalogo.GOOGLE.nivel_defecto
        try:
            session = google_cuenta.read()
        except google_cuenta.GoogleError as exc:
            session = None
            warnings.append(f"Aviso: {exc}")
        if not session:
            warnings.append("Aviso: Google está activo pero sin sesión; no lo arranco. "
                            "Conéctalo con: torvis --conectar google")
        elif not google_cuenta.covers(session, level):
            session = None
            warnings.append(f"Aviso: la sesión de Google no tiene los permisos del nivel «{level}»; no lo "
                            f"arranco. Vuelve a conectar con: torvis --conectar google --nivel {level}")
        if not session:
            agent.catalog.pop("google", None)
    if "spotify" in agent.catalog:
        from . import spotify_cuenta
        try:
            connected = spotify_cuenta.read() is not None
        except spotify_cuenta.SpotifyError as exc:
            connected = False
            warnings.append(f"Aviso: {exc}")
        if not connected:
            agent.catalog.pop("spotify", None)
            warnings.append("Aviso: Spotify está activo pero sin sesión; no lo arranco. "
                            "Conéctalo con: torvis --conectar spotify")
    if agent.catalog:
        warnings.append("Catálogo: " + ", ".join(catalogo.PAQUETES[i].nombre for i in sorted(agent.catalog)) + ".")
    return warnings


def connector_warnings(connectors):
    """Avisa al arrancar de un conector que no podrá funcionar, en vez de
    dejar que falle en silencio en mitad de una orden."""
    for name, spec in connectors.items():
        if spec["type"] == "stdio" and not shutil.which(spec["command"]):
            yield f"Aviso: el conector «{name}» usa «{spec['command']}», que no está instalado."
    if connectors:
        yield "Conectores externos: " + ", ".join(sorted(connectors)) + "."


def run(argv=None):
    # Por defecto SIGUSR1 mata el proceso: una pulsación de la tecla de pausa
    # mientras carga Whisper lo tumbaría. Se ignora hasta que haya micrófono.
    sistema.on_pause_signal(signal.SIG_IGN)
    args = parse_args(argv)
    if not args.text and args.whisper_device != "cpu":
        if os.environ.get("TORVIS_CUDA_READY") != "1":
            reexec_with_cuda()
        args.whisper_device = whisper_device(args.whisper_device)
    for warning in args.config_warnings:
        echo(warning)
    lock = service.single_instance()  # noqa: F841 — vive mientras dure el proceso
    try:
        assist(args, argv)
    except (Exception, SystemExit) as exc:
        # En Windows no hay nadie mirando el registro: que se vea por qué no arrancó.
        if sistema.WINDOWS and str(exc) not in ("", "0", "None") and not sistema.is_terminal(sys.stderr):
            alert(f"Torvis se cerró: {exc}\n\nEl registro está en {service.log_path()}")
        raise


def assist(args, argv):
    """Torvis en marcha, hasta que se cierre."""
    engine, cli, chosen = choose_engine(args)
    hear = args.hear_system and not args.text and oido.available()
    agent = Agent(cli, args.workdir, state_dir(), args.model, args.timeout,
                  manual=args.manual, verbose=args.verbose, name=args.name,
                  system=args.system, browser=args.browser, apps=args.apps,
                  media_player=args.media_player,
                  moodle_url=args.moodle_url, moodle_folder=args.moodle_folder,
                  moodle_auto=args.moodle_auto, moodle_unzip=args.moodle_unzip,
                  recall=args.history, imported=args.imported,
                  screen=args.screen, screen_control=args.screen_control, hear=hear, admin_terminal=args.admin_terminal,
                  catalog=args.catalog, catalog_levels={"google": args.catalog_google_level},
                  engine=engine, never_ask=args.engine_permissions == "sin_preguntar")
    from .motores import modelos
    if chosen:
        modelos.used(*(("claude", args.model) if engine is None else (args.engine_provider, args.engine_model)),
                     state_dir())
    if args.verbose:
        echo("Motor: " + agent.engine.name)
    atexit.register(agent.stop_engines)
    for warning in engine_warnings(agent.engine):
        echo(warning)
    for warning in connector_warnings(agent.connectors):
        echo(warning)
    for warning in catalog_warnings(agent):
        echo(warning)
    for identifier in agent.missing_imports:
        echo(f"Aviso: «{identifier}» ya no está en su herramienta o no se puede usar; lo omito.")
    if args.new_session:
        agent.reset()
    if args.verbose:
        echo("Carpeta de trabajo: " + str(agent.workdir))
    if memory.load(agent.memory_file)[1]:
        echo(f"Aviso: la memoria pasa de {memory.LIMIT} caracteres y se podará automáticamente "
             "antes de la siguiente petición.")

    # El frontend: estado en vivo y aprobación con clic. El proceso de Claude
    # en curso, ni el de una tarea en segundo plano, puede aprobar (Agent.running).
    # Va antes que Whisper, que tarda en cargar: así se ve que Torvis está arrancando.
    bus = events.EventBus(forbidden=lambda: set(agent.running))
    if not getattr(args, "welcome_done", True):
        bus.begin_setup()       # la bienvenida va a abrirse: sin saludo hasta que termine
    window = interface_launcher(bus, args.config)
    if sistema.WINDOWS:
        bus.finish = finisher(window)
        audio.notifier = bus.notice
    bus.start()
    if window:
        from .interfaz import reopen
        asked = reopen()
        if asked or open_interface(args.interface):
            window.show(hidden=not asked)
    try:
        ears = Console() if args.text else build_voice(args)
    except BaseException:
        if window:
            window.stop()
        bus.stop()
        raise
    bus.pause = getattr(ears, "pause", None)
    # systemctl stop manda SIGTERM: salir limpiamente, terminando la tarea de
    # Claude en curso (Agent.run la mata en su finally).
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    if ears.is_voice:
        sistema.on_pause_signal(lambda *_: ears.pause.toggle())
    bus.on_change_engine(engine_changer(agent, argv, lambda result: bus.publish({"event": "engine", **result})))
    if hear:
        bus.listener = build_listener(args, ears, bus)
    keys = None
    from . import lanzador
    lanzador.sweep()
    try:
        from . import navegador
        if navegador.refresh():
            print("Extensión del navegador actualizada: se recarga sola al conectarse.", file=sys.stderr)
    except OSError:
        pass
    if sistema.WINDOWS:
        from . import escritorio_windows
        threading.Thread(target=escritorio_windows.refresh_store_apps, daemon=True).start()
        keys = windows_hotkeys(bus, args.config)
    else:
        threading.Thread(target=watch_menu, args=(args.config, threading.Event()), daemon=True).start()
    history = History(agent.state_dir / history_module.FILENAME, enabled=args.history)
    try:
        Assistant(agent, ears, args.name, verbose=args.verbose,
                  text_approvals=args.text_approvals,
                  show_transcripts=args.show_transcripts, bus=bus, history=history,
                  conversation=args.conversation, interruptible=args.interrupt_voice,
                  notices=startup_notices(args) + prepare_menu(args.config, starting=True),
                  briefing=build_briefing(args, agent),
                  music_playing=music_probe(),
                  voiceprint={"file": voiceprint_file(), "enabled": args.voiceprint,
                              "strictness": args.voiceprint_strictness} if huella.available() else None
                  ).converse()
    finally:
        if keys:
            keys.stop()
        if window:
            window.stop()
        bus.stop()


def windows_hotkeys(bus, path=None):
    """Los atajos de atajos.SHORTCUTS, que en Windows registra Torvis mismo.
    Los pulsa el usuario con su teclado: hablan con el bus como su ventana."""
    from . import atajos, escritorio_windows
    orders = {"ventana": {"cmd": "show_interface"}, "pausa": {"cmd": "toggle_pause"},
              "callar": {"cmd": "interrupt"}, "equipo": {"cmd": "listen", "action": "toggle"}}

    def order(name):
        def do():
            reply = bus._answer(events.WINDOW, orders[name])
            if name == "equipo":
                bus.notice(heard_notice(reply))
        return do

    def wanted():
        return atajos.active(config.resolve(path, environ={}, load_secrets=False)[0])

    def moved(shortcut):
        """Otro programa usa esa tecla: se queda la que sí se pudo poner."""
        config.set_value(f"shortcuts.{shortcut.id}", shortcut.keys, path)
    keys = escritorio_windows.Hotkeys({name: order(name) for name in orders}, wanted, moved, out=echo).start()
    bus.reload_shortcuts, bus.release_shortcuts = keys.reload, keys.release
    for text in keys.warnings:
        bus.notice(text)
    return keys


def finisher(window, interrupt=None, relaunch=None, die=os._exit, wait=5):
    """Cerrar Torvis desde su ventana donde no hay systemd que lo haga."""
    def finish(again):
        def work():
            if again:
                (relaunch or service.relaunch)()
            (interrupt or _thread.interrupt_main)()
            # Whisper o una lectura de la consola pueden no enterarse.
            time.sleep(wait)
            if window:
                window.stop()
            die(0)
        threading.Thread(target=work, daemon=True).start()
    return finish


def alert(text):
    """Un error que el usuario debe ver aunque no haya terminal."""
    if not sistema.WINDOWS:
        notify(text)
        return
    import ctypes
    ctypes.WinDLL("user32").MessageBoxW(None, str(text), "Torvis", 0x30)     # con el icono de aviso


def open_interface(setting, noctalia=None):
    """Si Torvis abre su ventana al arrancar: con «auto», solo sin Noctalia,
    que ya es la interfaz de quien lo tiene."""
    if setting in ("siempre", "nunca"):
        return setting == "siempre"
    return not (shutil.which("noctalia") if noctalia is None else noctalia)


def show_interface(wait=60, sleep=time.sleep):
    """Muestra la ventana del Torvis en marcha; si está parado, arranca el
    servicio y espera a que cargue. Devuelve el error, o None."""
    try:
        reply = events.request({"cmd": "show_interface"})
    except OSError:
        reply = None
        if not service.start():
            return "Torvis no está en marcha. Arráncalo con: " + service.by_hand("start")
    deadline = time.monotonic() + wait
    while reply is None:
        if time.monotonic() >= deadline:
            return "Torvis no terminó de arrancar. Mira por qué " + (
                f"en {service.log_path()}" if sistema.WINDOWS else "con: journalctl --user -u torvis")
        sleep(0.5)
        try:
            reply = events.request({"cmd": "show_interface"})
        except OSError:
            pass
    return None if reply.get("ok") else reply.get("error") or "No pude abrir la interfaz."


def interface_launcher(bus, config_file=None):
    """La interfaz propia, si está instalada (el extra «interfaz», con PySide6)."""
    if importlib.util.find_spec("PySide6") is None:
        return None
    from .interfaz import Launcher
    window = Launcher(bus, config=config_file)
    bus.show_interface = window.show
    return window


def main(argv=None):
    """Punto de entrada del comando `torvis`."""
    argv = sys.argv[1:] if argv is None else argv
    sistema.prepare_output(service.open_log)
    sistema.trust_certificates()
    sistema.load_runtime()
    if argv and argv[0] in {"md", "moodle"}:
        # «torvis md pull»: subórdenes de Moodle, sin cargar audio ni modelo.
        from . import git_moodle
        git_moodle.main(argv[1:], prog="torvis " + argv[0])
        return 0
    try:
        run(argv)
    except Exception as exc:
        print("No se pudo iniciar Torvis:", exc, file=sys.stderr)
        return 1
    return 0
