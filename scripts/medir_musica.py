"""Mide en Windows los dos caminos de poner_musica con tu Spotify de verdad.

    .venv\\Scripts\\python.exe scripts\\medir_musica.py
    .venv\\Scripts\\python.exe scripts\\medir_musica.py --veces 3 --camino api

Pone canciones de verdad: suena música. «api» es la API web de Spotify
(spotify_api, necesita Spotify conectado en Torvis y Premium); «local» abre la
búsqueda en la aplicación y pulsa Reproducir (spotify_windows). Cada vuelta
pide una canción distinta, para que lo que suena cambie. Al final pausa y da
la mediana y el peor tiempo de cada camino.
"""
import argparse
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from torvis import spotify_api, spotify_cuenta, spotify_windows  # noqa: E402

SONGS = ["mint car the cure", "de musica ligera soda stereo", "lovesong the cure", "persiana americana soda stereo",
         "just like heaven the cure", "en la ciudad de la furia soda stereo"]


def api_path(text):
    return spotify_api.play(text, session=spotify_cuenta.read())


def local_path(text):
    return spotify_windows.play(text)


def measure(name, path, texts):
    times = []
    for text in texts:
        start = time.perf_counter()
        try:
            result = path(text)
            outcome = f"{result.get('estado')}: {result.get('titulo', '')} · {result.get('artista', '')}"
            if result.get("sin_confirmar"):
                outcome += " (sin confirmar)"
        except (spotify_api.ApiError, spotify_windows.SpotifyError) as exc:
            outcome = f"no pudo ({getattr(exc, 'reason', 'error')}): {exc}"
        took = time.perf_counter() - start
        times.append(took)
        print(f"  {name:5} {took:5.2f} s  «{text}» → {outcome}", flush=True)
        time.sleep(2)           # que Spotify asiente lo que suena antes de la siguiente
    return times


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--veces", type=int, default=2)
    parser.add_argument("--camino", choices=("api", "local", "ambos"), default="ambos")
    args = parser.parse_args()
    if sys.platform != "win32":
        raise SystemExit("Es para Windows.")
    paths = [("api", api_path), ("local", local_path)]
    paths = [p for p in paths if args.camino in ("ambos", p[0])]
    results, turn = {}, 0
    for name, path in paths:
        texts = [SONGS[(turn + i) % len(SONGS)] for i in range(args.veces)]
        turn += args.veces
        results[name] = measure(name, path, texts)
    spotify_windows.pause()
    print()
    for name, times in results.items():
        print(f"{name:5}  mediana {statistics.median(times):5.2f} s   peor {max(times):5.2f} s   ({len(times)} veces)")


if __name__ == "__main__":
    main()
