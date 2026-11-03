"""Línea de órdenes: argumentos, arranque y cableado de las piezas."""
import argparse
import os
import shutil
import signal
import sys
from pathlib import Path

from . import __version__, config, memory, service
from .agent import Agent, check_version
from .app import Assistant, echo
from .audio import Console, Voice
from .tts import AzureSpeaker, FallbackSpeaker, PiperSpeaker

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
    pre.add_argument("--install-service", action="store_true",
                     help="Instalar el servicio de systemd que arranca Torvis con la sesión y salir")
    pre.add_argument("--toggle-pause", action="store_true",
                     help="Pausar o reanudar la escucha del Torvis en marcha (para una tecla de Niri)")
    early, rest = pre.parse_known_args(argv)
    if early.toggle_pause:
        try:
            service.toggle_pause()
        except service.ServiceError as exc:
            raise SystemExit(str(exc)) from None
        raise SystemExit(0)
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
    parser.add_argument("--device")
    parser.add_argument("--whisper-model", help="Modelo de Whisper: tiny, base, small, medium…")
    parser.add_argument("--whisper-device", choices=("cuda", "cpu"),
                        help="cpu transcribe sin GPU NVIDIA, más despacio")
    parser.add_argument("--voice", help=f"Ruta del modelo de Piper; por defecto, {VOICE_MODEL} "
                                        "en ~/.local/share/torvis")
    parser.add_argument("--tts", choices=("auto", "piper", "azure"),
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
    args.config_warnings = warnings
    return args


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
    try:
        unit = service.install(args)
    except service.ServiceError as exc:
        raise SystemExit(str(exc)) from None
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
    env = os.environ.copy()
    libs = list(Path(sys.prefix).glob("lib/python*/site-packages/nvidia/*/lib"))
    env["LD_LIBRARY_PATH"] = ":".join([str(p) for p in libs] + [env.get("LD_LIBRARY_PATH", "")])
    env["TORVIS_CUDA_READY"] = "1"
    os.execve(sys.executable, [sys.executable, "-m", "torvis", *sys.argv[1:]], env)


def find_claude():
    cli = Path.home() / ".local/bin/claude"
    if cli.exists():
        return cli
    found = shutil.which("claude")
    if not found:
        raise SystemExit("Instala Claude Code e inicia sesión antes de abrir Torvis.")
    return Path(found)


def data_dir():
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "torvis"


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
    if not key or not region:
        raise SystemExit("Para usar Azure define AZURE_SPEECH_KEY y AZURE_SPEECH_REGION, "
                         "o azure.key y azure.region en " + str(config.config_path()) + ".")
    azure = AzureSpeaker(key, region, args.azure_voice, language=args.azure_lang,
                         rate=args.azure_rate, pitch=args.azure_pitch)
    try:
        fallback = PiperSpeaker(find_voice(args.voice))
    except SystemExit:
        out("Aviso: sin modelo de Piper, no hay voz de respaldo si Azure falla.")
        fallback = None
    return FallbackSpeaker(azure, fallback, out=out)


def build_voice(args):
    echo("Iniciando Torvis…")
    speaker = build_speaker(args)
    if args.verbose:
        echo("Voz: " + speaker.name + (f" ({args.azure_voice})" if speaker.name == "Azure" else ""))
    device = args.device
    if device is not None:
        device = int(device) if device.isdigit() else device
    return Voice(speaker, threshold=args.threshold, device=device,
                 whisper_model=args.whisper_model, whisper_device=args.whisper_device)


def run(argv=None):
    # Por defecto SIGUSR1 mata el proceso: una pulsación de la tecla de pausa
    # mientras carga Whisper lo tumbaría. Se ignora hasta que haya micrófono.
    signal.signal(signal.SIGUSR1, signal.SIG_IGN)
    args = parse_args(argv)
    if not args.text and args.whisper_device == "cuda" and os.environ.get("TORVIS_CUDA_READY") != "1":
        reexec_with_cuda()
    for warning in args.config_warnings:
        echo(warning)

    cli = find_claude()
    version = check_version(cli)
    if args.verbose:
        echo(version)

    lock = service.single_instance()  # noqa: F841 — vive mientras dure el proceso
    state_base = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
    agent = Agent(cli, args.workdir, state_base / "torvis", args.model, args.timeout,
                  manual=args.manual, verbose=args.verbose, name=args.name,
                  system=args.system, browser=args.browser, apps=args.apps)
    if args.new_session:
        agent.reset()
    if args.verbose:
        echo("Carpeta de trabajo: " + str(agent.workdir))
    if memory.load(agent.memory_file)[1]:
        echo(f"Aviso: la memoria pasa de {memory.LIMIT} caracteres y se envía recortada. "
             f"Poda {agent.memory_file} cuando puedas.")

    ears = Console() if args.text else build_voice(args)
    # systemctl stop manda SIGTERM: salir limpiamente, terminando la tarea de
    # Claude en curso (Agent.run la mata en su finally).
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    if ears.is_voice:
        signal.signal(signal.SIGUSR1, lambda *_: ears.pause.toggle())
    Assistant(agent, ears, args.name, verbose=args.verbose,
              text_approvals=args.text_approvals,
              show_transcripts=args.show_transcripts).converse()


def main(argv=None):
    """Punto de entrada del comando `torvis`."""
    try:
        run(argv)
    except Exception as exc:
        print("No se pudo iniciar Torvis:", exc, file=sys.stderr)
        return 1
    return 0
