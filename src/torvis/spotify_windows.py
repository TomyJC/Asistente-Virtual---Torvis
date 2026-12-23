"""Spotify en Windows sin cuentas ni claves: buscar y poner una canción, y saber qué suena.

En Linux, Spotifast busca y reproduce por orden. En Windows no hay nada así, y la API
de Spotify pide crear una app de desarrollador y Premium. Aquí se hace como lo haría
el usuario: se abre la búsqueda en la aplicación de Spotify y se pulsa el botón
«Reproducir» del resultado que encaja, con la accesibilidad de Windows (UI
Automation, desde PowerShell: no hace falta instalar nada). Lo que suena se lee del
título de su ventana, que Spotify cambia a «Artista - Canción» mientras reproduce.
"""
import os
import re
import time
import unicodedata
from urllib.parse import quote

from . import sonido_windows

# El botón de cada resultado: «Reproducir Be Yourself», «Play Be Yourself»…
PLAY = re.compile(r"^(?:Reproducir|Play|Tocar|Reproduzir|Lecture|Lire|Riproduci|Abspielen|Wiedergeben)\b\s*(.*)$")
WAIT = 10.0          # segundos para que Spotify muestre los resultados
# Palabras que no dicen qué canción es: «the» la comparten casi todas (visto el 23 de
# diciembre: «Mint Car The Cure» puso «I Am the Highway»).
STOP = {"the", "a", "an", "of", "and", "to", "in", "on", "by", "feat", "ft", "el", "la", "los", "las", "lo", "un",
        "una", "de", "del", "y", "en", "con", "por", "para", "al", "le", "les", "des", "du", "et", "und", "der", "die",
        "das", "il", "di", "e", "o"}
PAUSE = ("Pausar", "Pause")

# Lista los botones de reproducir de la ventana de Spotify o, con TORVIS_BOTON, pulsa
# el que se llame así. La primera consulta enciende la accesibilidad de Spotify
# (como Chrome, solo la da a quien la pide): por eso se repite hasta WAIT.
SCRIPT = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [System.Windows.Automation.AutomationElement]
$wanted = $env:TORVIS_BOTON
$until = (Get-Date).AddSeconds([double]$env:TORVIS_ESPERA)
$type = New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Button)
do {
  $p = Get-Process Spotify -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } |
       Select-Object -First 1
  if ($p) {
    $names = @()
    $all = $A::FromHandle($p.MainWindowHandle).FindAll([System.Windows.Automation.TreeScope]::Descendants,
        $type)
    foreach ($b in $all) {
      $name = $b.Current.Name
      if ($wanted) {
        if ($name -ceq $wanted) {
          $b.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
          @{ pulsado = $name } | ConvertTo-Json -Compress
          return
        }
      } elseif ($name -match $env:TORVIS_PATRON) { $names += $name }
    }
    if (-not $wanted -and ($names | Where-Object { $_ -match ($env:TORVIS_PATRON + '\s+\S') })) {
      @{ botones = $names } | ConvertTo-Json -Compress
      return
    }
  }
  Start-Sleep -Milliseconds 500
} while ((Get-Date) -lt $until)
@{ botones = @() } | ConvertTo-Json -Compress
"""

_worker = None


class SpotifyError(RuntimeError):
    pass


def words(text):
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().casefold()
    return [w for w in re.split(r"[^a-z0-9]+", text) if w]


def meaningful(text):
    return {w for w in words(text) if w not in STOP}


def asked_for(playing, query):
    """Si lo que suena es lo que se pidió: dos palabras con sentido en común (o todas, si
    se pidieron menos), alguna del título salvo que se pidiera solo el artista."""
    wanted = meaningful(query)
    if not playing or not wanted:
        return bool(playing)
    title, artist = meaningful(playing.get("titulo", "")), meaningful(playing.get("artista", ""))
    hits = (title | artist) & wanted
    return len(hits) >= min(2, len(wanted)) and bool(title & wanted or wanted <= artist)


def choose(names, query):
    """El botón que se pulsa: el primero (en el orden de la página) cuyo título está
    entero en lo que se pidió; si no, el primero que comparte alguna palabra; si no,
    el primer resultado con nombre. None si no hay resultados."""
    asked = set(words(query))
    useful = meaningful(query)
    titled = [(name, PLAY.match(name).group(1)) for name in names if PLAY.match(name) and PLAY.match(name).group(1)]
    for test in (lambda title: set(words(title)) <= asked and meaningful(title) & useful,
                 lambda title: meaningful(title) & useful):
        for name, title in titled:
            if words(title) and test(title):
                return name
    return titled[0][0] if titled else None


def run_script(env_extra, timeout=WAIT + 15):
    """El resultado del script. PowerShell se abre una vez y se queda: buscar y pulsar son dos órdenes."""
    from . import apps_windows
    global _worker
    if _worker is None:
        _worker = apps_windows.Worker(script=apps_windows.repeated(SCRIPT))
    try:
        found = _worker.ask({"env": {"TORVIS_BOTON": "", "TORVIS_PATRON": PLAY.pattern.split(r"\b")[0] + r"\b",
                                     **env_extra}}, timeout)
    except (OSError, apps_windows.AppError):
        return {}
    return found if isinstance(found, dict) and "error" not in found else {}


def titles():
    """Los títulos de las ventanas de Spotify."""
    from . import pantalla_windows as pw
    found = []

    @pw.EnumWindowsProc
    def visit(hwnd, _data):
        if pw.user32.IsWindowVisible(hwnd) and pw._exe_of(hwnd) == "spotify":
            title = pw._title(hwnd)
            if title:
                found.append(title)
        return True

    pw.user32.EnumWindows(visit, 0)
    return found


def now_playing(read=titles):
    """{"artista", "titulo"} de lo que suena, o None si Spotify está parado o cerrado.
    Parado, su ventana se llama «Spotify», «Spotify Premium» o «Spotify Free»."""
    for title in read():
        if " - " in title and not title.startswith("Spotify"):
            artist, song = title.split(" - ", 1)
            return {"artista": artist.strip(), "titulo": song.strip()}
    return None


def play(text, kind="cancion", opener=None, script=run_script, read=titles, sleep=time.sleep):
    """Busca en Spotify y pone el resultado que encaja. Devuelve lo que suena después."""
    before = now_playing(read)
    (opener or os.startfile)("spotify:search:" + quote(text))
    name = None
    for attempt in range(3):
        # Al principio puede seguir a la vista la búsqueda anterior: si nada encaja, otra vez.
        found = script({"TORVIS_ESPERA": str(WAIT)}).get("botones") or []
        name = choose(found if isinstance(found, list) else [found], text)
        if name is not None and meaningful(PLAY.match(name).group(1)) & meaningful(text):
            break
        if attempt < 2:
            sleep(1.0)
    if name is None:
        raise SpotifyError(f"Spotify abrió la búsqueda de «{text}», pero no vi resultados que poner.")
    if not script({"TORVIS_BOTON": name, "TORVIS_ESPERA": "4"}).get("pulsado"):
        raise SpotifyError(f"Spotify abrió la búsqueda de «{text}», pero no pude pulsar «{name}».")
    playing = None
    for _ in range(20):
        sleep(0.3)
        playing = now_playing(read)
        if playing and playing != before and asked_for(playing, text):
            return {"estado": "reproduciendo", **playing}
    playing = now_playing(read)
    if playing and asked_for(playing, text):
        return {"estado": "reproduciendo", **playing}
    out = {"estado": "reproduciendo" if playing else "pedido", **(playing or {}),
           "pulsado": PLAY.match(name).group(1), "sin_confirmar": True}
    if playing:
        out["aviso"] = (f"Suena «{playing['titulo']}», de {playing['artista']}, que no parece lo pedido. Díselo al "
                        "usuario; no digas que suena lo que pidió.")
    return out


def pause(script=run_script, read=titles, control=sonido_windows.control):
    """Pausa Spotify si está sonando (para no oír dos cosas a la vez). True si lo pausó."""
    if not now_playing(read):
        return False
    if control("pausar", "Spotify"):
        return True
    return any(script({"TORVIS_BOTON": name, "TORVIS_ESPERA": "3"}).get("pulsado") for name in PAUSE)
