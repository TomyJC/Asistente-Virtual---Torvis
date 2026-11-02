"""Línea de órdenes: argumentos, arranque y cableado de las piezas."""
import argparse
import fcntl
import os
import shutil
import sys
from pathlib import Path

from . import __version__, memory
from .agent import Agent, check_version
from .app import Assistant, echo
from .audio import Console, Voice
from .tts import DEFAULT_AZURE_VOICE, AzureSpeaker, FallbackSpeaker, PiperSpeaker

VOICE_MODEL = "es_ES-sharvard-medium.onnx"
MIN_TIMEOUT = 30


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="torvis", description=__doc__)
    parser.add_argument("--version", action="version", version="Torvis " + __version__)
    parser.add_argument("--model", default="sonnet")
    parser.add_argument("--threshold", type=float, default=0.008)
    parser.add_argument("--device", default=None)
    parser.add_argument("--voice", default=None,
                        help=f"Ruta del modelo de Piper; por defecto, {VOICE_MODEL} en ~/.local/share/torvis")
    parser.add_argument("--tts", choices=("auto", "piper", "azure"), default="auto",
                        help="Motor de voz; auto usa Azure si AZURE_SPEECH_KEY está definida")
    parser.add_argument("--azure-voice", default=os.environ.get("AZURE_SPEECH_VOICE", DEFAULT_AZURE_VOICE),
                        help=f"Voz de Azure; por defecto, {DEFAULT_AZURE_VOICE}")
    parser.add_argument("--azure-lang", default=os.environ.get("AZURE_SPEECH_LANG"),
                        help="Idioma del texto para Azure; por defecto, el de la voz si es "
                             "española y es-ES si no lo es")
    parser.add_argument("--azure-rate", default=os.environ.get("AZURE_SPEECH_RATE", "0%"),
                        help="Velocidad de Azure, por ejemplo --azure-rate=-8%%")
    parser.add_argument("--azure-pitch", default=os.environ.get("AZURE_SPEECH_PITCH", "0%"),
                        help="Tono de Azure, por ejemplo --azure-pitch=-5%%")
    parser.add_argument("--workdir", default=str(Path.home()),
                        help="Carpeta de trabajo de Claude; por defecto tu carpeta personal")
    parser.add_argument("--name", default="Andre", help="Cómo te llama Torvis")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--text", action="store_true", help="Usar teclado sin cargar audio ni GPU")
    parser.add_argument("--text-approvals", action="store_true", help="Pedir confirmaciones por teclado")
    parser.add_argument("--new-session", action="store_true")
    parser.add_argument("--show-transcripts", action="store_true")
    parser.add_argument("--manual", action="store_true",
                        help="Volver a confirmar los cambios como en la versión anterior")
    parser.add_argument("--verbose", action="store_true",
                        help="Mostrar comandos, tiempos y detalles técnicos")
    args = parser.parse_args(argv)
    if not 0 < args.threshold < 1 or args.timeout < MIN_TIMEOUT:
        parser.error(f"Umbral entre 0 y 1 y timeout de al menos {MIN_TIMEOUT} segundos.")
    return args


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


def single_instance():
    """Toma el cerrojo de instancia única. El descriptor se conserva abierto
    a propósito: el cerrojo dura lo que dure el proceso."""
    lock_dir = Path(os.environ.get("XDG_RUNTIME_DIR", str(Path.home() / ".cache")))
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock = open(lock_dir / "torvis-voice.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Cierra la otra instancia de Torvis antes de abrir esta.") from None
    return lock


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
    key = os.environ.get("AZURE_SPEECH_KEY")
    region = os.environ.get("AZURE_SPEECH_REGION")
    engine = args.tts
    if engine == "auto":
        engine = "azure" if key else "piper"
    if engine == "piper":
        return PiperSpeaker(find_voice(args.voice))
    if not key or not region:
        raise SystemExit("Para --tts azure define AZURE_SPEECH_KEY y AZURE_SPEECH_REGION.")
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
    return Voice(speaker, threshold=args.threshold, device=device)


def run(argv=None):
    args = parse_args(argv)
    if not args.text and os.environ.get("TORVIS_CUDA_READY") != "1":
        reexec_with_cuda()

    cli = find_claude()
    version = check_version(cli)
    if args.verbose:
        echo(version)

    lock = single_instance()          # noqa: F841 — vive mientras dure el proceso
    state_base = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
    agent = Agent(cli, args.workdir, state_base / "torvis", args.model, args.timeout,
                  manual=args.manual, verbose=args.verbose, name=args.name)
    if args.new_session:
        agent.reset()
    if args.verbose:
        echo("Carpeta de trabajo: " + str(agent.workdir))
    if memory.load(agent.memory_file)[1]:
        echo(f"Aviso: la memoria pasa de {memory.LIMIT} caracteres y se envía recortada. "
             f"Poda {agent.memory_file} cuando puedas.")

    ears = Console() if args.text else build_voice(args)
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
