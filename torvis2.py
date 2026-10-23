#!/usr/bin/env python3
"""Torvis 2: interfaz de voz para el agente oficial de Claude Code."""
import argparse
import collections
import io
import json
import os
from pathlib import Path
import shutil
import sys
import time
import wave
from torvis_agent import Agent, check_version
from torvis_policy import confirmation, describe, extract_command, reset_requested, stop_requested

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="sonnet")
    parser.add_argument("--threshold", type=float, default=0.008)
    parser.add_argument("--device", default=None)
    parser.add_argument("--voice", default=str(ROOT / "es_ES-sharvard-medium.onnx"))
    parser.add_argument("--workdir", default=str(Path.home()), help="Carpeta de trabajo de Claude; por defecto tu carpeta personal")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--text", action="store_true", help="Usar teclado sin cargar audio ni GPU")
    parser.add_argument("--text-approvals", action="store_true", help="Pedir confirmaciones por teclado")
    parser.add_argument("--new-session", action="store_true")
    parser.add_argument("--show-transcripts", action="store_true")
    parser.add_argument("--manual", action="store_true", help="Volver a confirmar los cambios como en la versión anterior")
    parser.add_argument("--verbose", action="store_true", help="Mostrar comandos, tiempos y detalles técnicos")
    args = parser.parse_args()
    if not 0 < args.threshold < 1 or args.timeout < 30:
        parser.error("Umbral entre 0 y 1 y timeout de al menos 30 segundos.")
    if not args.text and os.environ.get("TORVIS_CUDA_READY") != "1":
        env = os.environ.copy()
        libs = list(Path(sys.prefix).glob("lib/python*/site-packages/nvidia/*/lib"))
        env["LD_LIBRARY_PATH"] = ":".join([str(p) for p in libs] + [env.get("LD_LIBRARY_PATH", "")])
        env["TORVIS_CUDA_READY"] = "1"
        os.execve(sys.executable, [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]], env)

    cli = Path.home() / ".local/bin/claude"
    if not cli.exists():
        found = shutil.which("claude")
        if not found:
            raise SystemExit("Instala Claude Code e inicia sesión antes de abrir Torvis.")
        cli = Path(found)
    version = check_version(cli)
    if args.verbose:
        print(version, flush=True)

    import fcntl
    lock_dir = Path(os.environ.get("XDG_RUNTIME_DIR", str(Path.home() / ".cache")))
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock = open(lock_dir / "torvis-voice.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Cierra la otra instancia de Torvis antes de abrir esta.")
    state_base = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
    agent = Agent(cli, args.workdir, state_base / "torvis", args.model, args.timeout,
                  manual=args.manual, verbose=args.verbose)
    if args.new_session:
        agent.reset()
    if args.verbose:
        print("Carpeta de trabajo:", agent.workdir, flush=True)

    if not args.text:
        import numpy as np
        import sounddevice as sd
        from faster_whisper import WhisperModel
        from piper import PiperVoice
        if not Path(args.voice).exists():
            raise SystemExit("No encuentro la voz. Desde esta carpeta ejecuta: "
                             ".venv/bin/python -m piper.download_voices es_ES-sharvard-medium")
        if args.device is not None:
            args.device = int(args.device) if args.device.isdigit() else args.device
        print("Iniciando Torvis…", flush=True)
        whisper = WhisperModel("small", device="cuda", compute_type="float16")
        voice = PiperVoice.load(args.voice)

    def say(text):
        print("Torvis:", text, flush=True)
        if args.text:
            return
        # Conserva la respuesta completa en pantalla; limita solo la lectura hablada.
        spoken = text if len(text) <= 1800 else text[:1600] + ". El resto está en la terminal."
        data = io.BytesIO()
        with wave.open(data, "wb") as out:
            voice.synthesize_wav(spoken, out)
        data.seek(0)
        with wave.open(data, "rb") as wav:
            if wav.getsampwidth() != 2:
                raise RuntimeError("Formato de audio de Piper inesperado.")
            audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
            sd.play(audio.reshape(-1, wav.getnchannels()), wav.getframerate())
            sd.wait()

    def listen(timeout=None, max_seconds=20):
        pre = collections.deque(maxlen=10)
        frames = []
        active = False
        quiet = voiced = 0
        deadline = time.monotonic() + timeout if timeout is not None else None
        with sd.InputStream(samplerate=16000, channels=1, dtype="float32",
                            blocksize=480, device=args.device) as stream:
            while True:
                if deadline and time.monotonic() >= deadline and not active:
                    return None
                chunk, overflow = stream.read(480)
                if overflow:
                    print("Aviso: se perdió un fragmento de audio.", flush=True)
                chunk = chunk[:, 0].copy()
                loud = float(np.sqrt(np.mean(chunk * chunk))) >= args.threshold
                if not active:
                    pre.append(chunk)
                    if loud:
                        active = True
                        frames = list(pre)
                        voiced = 1
                    continue
                frames.append(chunk)
                if loud:
                    voiced += 1
                    quiet = 0
                else:
                    quiet += 1
                if quiet >= 24 or len(frames) * 0.03 >= max_seconds:
                    if voiced < 6:
                        active = False
                        pre.clear()
                        frames = []
                        quiet = voiced = 0
                        continue
                    return np.concatenate(frames)

    def transcribe(audio):
        segments, _ = whisper.transcribe(audio, language="es", beam_size=1,
            vad_filter=True, condition_on_previous_text=False,
            initial_prompt="Torvis es mi asistente. Confirmo. Cancelar.")
        return " ".join(s.text.strip() for s in segments).strip()

    def approve(tool, data):
        title, detail = describe(tool, data)
        if tool == "Bash":
            summary = str(data.get("description") or "Realizar una operación que necesita autorización")[:240]
        elif tool in {"Write", "Edit"}:
            summary = title + ": " + str(data.get("file_path", ""))[-180:]
        else:
            summary = title + ": " + detail[:180]
        # El detalle exacto está disponible, pero no se recita como parte del diálogo.
        pending = agent.state_dir / "ultima-operacion.json"
        from torvis_hook import atomic_json
        atomic_json(pending, {"tool": tool, "input": data})
        print("\nNecesito autorización para: " + summary, flush=True)
        print("Detalle de la operación:", pending, flush=True)
        if args.verbose:
            print(json.dumps(data, ensure_ascii=False, indent=2), flush=True)
        if args.text or args.text_approvals:
            answer = input("¿Lo hago? Escribe sí o no: ")
            return confirmation(answer) is True
        say("Necesito tu autorización para: " + summary + ". ¿Lo hago?")
        for attempt in range(2):
            print("Esperando confirmación por voz…", flush=True)
            audio = listen(timeout=15, max_seconds=5)
            if audio is None:
                print("Sin confirmación: acción rechazada.", flush=True)
                return False
            answer = transcribe(audio)
            print("Confirmación escuchada:", answer, flush=True)
            decision = confirmation(answer)
            if decision is not None:
                return decision
            if attempt == 0:
                say("No entendí. ¿Sí o no?")
        return False

    say("Listo, Andre. Te escucho.")
    followup_until = 0
    try:
        while True:
            if args.text:
                raw = input("Tú> ").strip()
                command = extract_command(raw)
                if command is None:
                    command = raw
            else:
                print("Escuchando…", flush=True)
                remaining = max(0, followup_until - time.monotonic())
                audio = listen(timeout=remaining if remaining else None)
                if audio is None:
                    followup_until = 0
                    continue
                raw = transcribe(audio)
                if args.show_transcripts:
                    print("Transcripción local:", raw, flush=True)
                command = extract_command(raw)
                if command is None and remaining:
                    command = raw
                if command is None or not raw:
                    continue
            followup_until = 0
            if not command:
                if not args.text:
                    say("Te escucho.")
                    followup_until = time.monotonic() + 8
                continue
            if stop_requested(command):
                say("Hasta luego, Andre.")
                break
            if reset_requested(command):
                agent.reset()
                say("Empezamos una conversación nueva.")
                continue
            print("Tú:", command, flush=True)
            start = time.perf_counter()
            try:
                answer = agent.run(command, approve, lambda s: print(s, flush=True))
                if args.verbose:
                    print(f"Tiempo del agente: {time.perf_counter() - start:.2f} s", flush=True)
                say(answer)
            except Exception as exc:
                log = agent.state_dir / "ultimo-error.txt"
                fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w") as file:
                    file.write(str(exc))
                print("Detalle del error guardado en:", log, flush=True)
                if args.verbose:
                    print("ERROR:", exc, file=sys.stderr, flush=True)
                if "auto" in str(exc).lower() and any(x in str(exc).lower() for x in ("unavailable", "not available", "not supported", "not eligible")):
                    say("El modo automático no está disponible en esta sesión de Claude. No cambié los permisos.")
                else:
                    say("No pude terminar la tarea. Puede haber cambios ya realizados.")
    except (KeyboardInterrupt, EOFError):
        if not args.text:
            sd.stop()
        print("\nTorvis detenido. Las acciones ya ejecutadas no se deshacen.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("No se pudo iniciar Torvis:", exc, file=sys.stderr)
        sys.exit(1)
