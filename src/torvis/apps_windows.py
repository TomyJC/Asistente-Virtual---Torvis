"""Leer y usar cualquier aplicación de Windows por sus botones y campos, con UI Automation.

UI Automation es lo que usan los lectores de pantalla: cada programa describe su
ventana («botón Reproducir», «campo Buscar»…). La IA recibe esa lista con una
referencia por elemento y pulsa o escribe por referencia: sin capturas ni
coordenadas, así que es rápido, barato en texto y no falla si la ventana se mueve.

Un proceso de PowerShell se queda abierto (Worker) y contesta en unos 200 ms; no
hace falta instalar nada. Las reglas: nunca la ventana de Torvis (ahí se aprueba lo
que pide la IA), ni gestores de contraseñas, ni campos de contraseña; lo que envía,
paga o borra lo pregunta el portero (policy.app_risky) y aquí se comprueba con el
nombre de verdad del elemento.
"""
import base64
import json
import queue
import subprocess
import threading
import time
import unicodedata

from . import pantalla, policy

PIECE = 7000            # caracteres de lista por llamada
TIMEOUT = 20.0          # segundos que puede tardar una aplicación en contestar
BROWSERS = {"chrome", "msedge", "brave", "firefox", "opera", "vivaldi", "zen", "librewolf"}

# Lo que se enseña de cada tipo: su nombre para la IA. Los demás (paneles, grupos…)
# solo ordenan la ventana y no se enseñan.
KINDS = {
    "Button": "botón", "SplitButton": "botón", "Hyperlink": "enlace", "Edit": "campo", "Document": "documento",
    "CheckBox": "casilla", "RadioButton": "opción", "ComboBox": "lista", "ListItem": "elemento",
    "MenuItem": "menú", "TabItem": "pestaña", "TreeItem": "rama", "Slider": "deslizador", "Spinner": "número",
    "DataItem": "fila", "Text": "texto",
}

# El proceso que contesta. Una orden por línea (JSON) y una respuesta por línea.
SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$A = [System.Windows.Automation.AutomationElement]
$VP = [System.Windows.Automation.ValuePattern]::ValueProperty
$TP = [System.Windows.Automation.TogglePattern]::ToggleStateProperty
$SP = [System.Windows.Automation.SelectionItemPattern]::IsSelectedProperty
$EP = [System.Windows.Automation.ExpandCollapsePattern]::ExpandCollapseStateProperty
$KINDS = @('Button','SplitButton','Hyperlink','Edit','Document','CheckBox','RadioButton','ComboBox','ListItem',
           'MenuItem','TabItem','TreeItem','Slider','Spinner','DataItem','Text')
$cr = New-Object System.Windows.Automation.CacheRequest
foreach ($p in @($A::NameProperty, $A::ControlTypeProperty, $A::IsOffscreenProperty, $A::IsEnabledProperty,
                 $A::IsPasswordProperty, $A::BoundingRectangleProperty, $VP, $TP, $SP, $EP)) { $cr.Add($p) }
$global:els = $null; $global:lectura = ''

function Read-Window($hwnd, $all) {
  $root = $A::FromHandle([IntPtr][long]$hwnd)
  $c = $cr.Activate()
  try { $found = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                               [System.Windows.Automation.Automation]::ControlViewCondition) }
  finally { $c.Dispose() }
  $global:els = $found; $global:lectura = [guid]::NewGuid().ToString().Substring(0, 8)
  $out = New-Object System.Collections.Generic.List[object]
  for ($i = 0; $i -lt $found.Count; $i++) {
    $e = $found[$i]
    $off = $e.GetCachedPropertyValue($A::IsOffscreenProperty)
    if ($off -eq $true -and -not $all) { continue }
    $t = $e.GetCachedPropertyValue($A::ControlTypeProperty).ProgrammaticName.Substring(12)
    if ($KINDS -notcontains $t) { continue }
    $n = [string]$e.GetCachedPropertyValue($A::NameProperty)
    if (-not $n -and $t -ne 'Edit' -and $t -ne 'Document') { continue }
    $o = @{ i = $i; t = $t; n = $n }
    $pw = $e.GetCachedPropertyValue($A::IsPasswordProperty)
    if ($pw -eq $true) { $o.pw = 1 }
    $v = $e.GetCachedPropertyValue($VP)
    if ($v -is [string] -and $v -and $pw -ne $true) { $o.v = $v.Substring(0, [Math]::Min(300, $v.Length)) }
    $ts = $e.GetCachedPropertyValue($TP)
    if ($ts -is [System.Windows.Automation.ToggleState]) { $o.st = [int]$ts }
    $sel = $e.GetCachedPropertyValue($SP)
    if ($sel -is [bool]) { $o.sel = $sel }
    $ex = $e.GetCachedPropertyValue($EP)
    if ($ex -is [System.Windows.Automation.ExpandCollapseState]) { $o.ex = [int]$ex }
    if ($e.GetCachedPropertyValue($A::IsEnabledProperty) -eq $false) { $o.des = 1 }
    $out.Add($o)
  }
  return @{ lectura = $global:lectura; total = $found.Count; elementos = $out }
}

function Use-Element($r) {
  if ($r.lectura -ne $global:lectura -or -not $global:els) { return @{ error = 'cambio' } }
  $e = $global:els[[int]$r.i]
  try { $name = $e.Current.Name } catch { return @{ error = 'cambio' } }
  if ($name -cne $r.nombre) { return @{ error = 'nombre'; ahora = $name } }
  $p = $null
  if ($r.accion -eq 'escribir') {
    if ($e.Current.IsPassword) { return @{ error = 'clave' } }
    if ($e.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$p) -and
        -not $p.Current.IsReadOnly) {
      $p.SetValue([string]$r.texto); return @{ hecho = 'escrito' }
    }
    $e.SetFocus(); return @{ hecho = 'enfocado' }
  }
  if ($r.accion -eq 'enfocar') { $e.SetFocus(); return @{ hecho = 'enfocado' } }
  if ($e.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$p)) {
    $p.Invoke(); return @{ hecho = 'pulsado' } }
  if ($e.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$p)) {
    $p.Toggle(); return @{ hecho = 'cambiado'; st = [int]$p.Current.ToggleState } }
  if ($e.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$p)) {
    $p.Select(); return @{ hecho = 'elegido' } }
  if ($e.TryGetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern, [ref]$p)) {
    if ($p.Current.ExpandCollapseState -eq 'Expanded') { $p.Collapse(); return @{ hecho = 'plegado' } }
    $p.Expand(); return @{ hecho = 'desplegado' } }
  $b = $e.Current.BoundingRectangle
  if ($b.IsEmpty) { return @{ error = 'sin_accion' } }
  return @{ hecho = 'clic'; x = [int]($b.X + $b.Width / 2); y = [int]($b.Y + $b.Height / 2) }
}

while ($true) {
  $line = [Console]::In.ReadLine()
  if ($null -eq $line) { break }
  try {
    $r = $line | ConvertFrom-Json
    if ($r.op -eq 'leer') { $res = Read-Window $r.ventana ([bool]$r.todo) } else { $res = Use-Element $r }
  } catch { $res = @{ error = 'fallo'; detalle = $_.Exception.Message } }
  [Console]::Out.WriteLine(($res | ConvertTo-Json -Compress -Depth 4))
  [Console]::Out.Flush()
}
"""


# Un script que contesta una vez, convertido en uno que contesta siempre: cada petición
# trae sus variables de entorno. Abrir PowerShell y cargar sus piezas cuesta cerca de un
# segundo; así se paga una vez y no en cada lectura.
REPEATED = r"""
[Console]::InputEncoding = [Text.UTF8Encoding]::new($false)
$torvisBody = {
%s
}
while ($true) {
  $torvisLine = [Console]::In.ReadLine()
  if ($null -eq $torvisLine) { break }
  try {
    foreach ($torvisVar in ($torvisLine | ConvertFrom-Json).env.PSObject.Properties) {
      [Environment]::SetEnvironmentVariable($torvisVar.Name, [string]$torvisVar.Value)
    }
    $torvisOut = [string](& $torvisBody | Select-Object -Last 1)
  } catch { $torvisOut = @{ error = 'fallo'; detalle = $_.Exception.Message } | ConvertTo-Json -Compress }
  [Console]::Out.WriteLine($torvisOut)
  [Console]::Out.Flush()
}
"""


def repeated(script):
    return REPEATED % script


class AppError(pantalla.ScreenError):
    pass


class Worker:
    """El PowerShell que contesta. Se arranca una vez y, si se cuelga, se cambia por otro."""

    def __init__(self, start=None, script=SCRIPT):
        self.start = start or self._start
        self.script = script
        self.process = None
        self.lock = threading.Lock()
        self.lines = queue.Queue()

    def _start(self):
        # El script va codificado en la orden: la entrada queda para las peticiones.
        encoded = base64.b64encode(self.script.encode("utf-16-le")).decode()
        return subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def _reader(self, process, lines):
        for raw in process.stdout:
            lines.put(raw.decode("utf-8", errors="replace"))
        lines.put(None)

    def ensure(self):
        if self.process is None or self.process.poll() is not None:
            self.process = self.start()
            self.lines = queue.Queue()
            threading.Thread(target=self._reader, args=(self.process, self.lines), daemon=True).start()

    def ask(self, request, timeout=TIMEOUT):
        with self.lock:
            self.ensure()
            try:
                self.process.stdin.write(json.dumps(request).encode("utf-8") + b"\n")
                self.process.stdin.flush()
                line = self.lines.get(timeout=timeout)
            except (OSError, queue.Empty):
                line = None
            if line is None:
                self.stop()
                raise AppError("La aplicación no contestó a tiempo. Vuelve a intentarlo o usa la pantalla.")
            try:
                return json.loads(line)
            except ValueError:
                raise AppError("La respuesta de Windows no se entendió. Vuelve a intentarlo.") from None

    def stop(self):
        if self.process is not None:
            try:
                self.process.kill()
            except OSError:
                pass
            self.process = None


_shared = None


def shared():
    """El Worker del conector: uno por proceso."""
    global _shared
    if _shared is None:
        _shared = Worker()
    return _shared


def prewarm():
    try:
        with shared().lock:
            shared().ensure()
    except OSError:
        pass


def plain(text):
    return unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().casefold()


def describe(item):
    """Un elemento para la IA: «a12 botón «Reproducir» [marcada]»."""
    kind = KINDS.get(item.get("t"), "elemento")
    name = " ".join(str(item.get("n") or "").split())[:150]
    line = f"a{item['i']} {kind}" + (f" «{name}»" if name else " sin nombre")
    if item.get("v") and item.get("t") not in ("Text",) and item.get("v") != name:
        line += f" = «{' '.join(str(item['v']).split())[:150]}»"
    states = []
    if item.get("pw"):
        states.append("contraseña: la escribe el usuario")
    # Las apps hechas como una web dicen «a medias» de botones que no se marcan: solo
    # cuenta en las casillas, y en un botón, si está encendido o apagado.
    toggle = item.get("st")
    if toggle is not None and (item.get("t") == "CheckBox" or toggle in (0, 1) and item.get("t") == "Button"):
        states.append({0: "sin marcar", 1: "marcada", 2: "a medias"}[toggle] if item.get("t") == "CheckBox"
                      else {0: "apagado", 1: "encendido"}[toggle])
    if item.get("sel"):
        states.append("elegido")
    if item.get("ex") in (0, 1) and item.get("t") in ("ComboBox", "TreeItem", "MenuItem", "SplitButton"):
        states.append({0: "plegado", 1: "desplegado"}[item["ex"]])
    if item.get("des"):
        states.append("inactivo")
    states = [s for s in states if s]
    return line + (f" [{', '.join(states)}]" if states else "")


class Apps:
    """Las ventanas de Windows por sus elementos. windows: pantalla_windows.Windows."""

    def __init__(self, windows=None, worker=None, sleep=time.sleep):
        if windows is None:
            from . import pantalla_windows
            windows = pantalla_windows.Windows()
        self.windows, self.worker, self.sleep = windows, worker or shared(), sleep
        self.reading = self.window = None
        self.silent = None      # la ventana de la última lectura, si no describe nada
        self.items = {}
        self.lines = []

    def pick(self, ventana=None):
        """La ventana pedida (id, nombre de la app o parte del título) o, sin decir
        cuál, la de delante que no sea Torvis."""
        # Minimizada vale si se nombra: UI Automation la lee y la usa sin traerla delante.
        found = self.windows.windows()
        if ventana not in (None, ""):
            wanted = plain(ventana)
            chosen = [w for w in found if str(w["id"]) == str(ventana).strip()] or \
                [w for w in found if wanted in plain(w.get("app_id")) or wanted in plain(w.get("title"))]
            if not chosen:
                names = ", ".join(sorted({f"{w.get('app_id')}: {w.get('title')}"[:60] for w in found})[:12])
                raise AppError(f"No veo ninguna ventana «{ventana}». Abiertas: {names}.")
        else:
            shown = [w for w in found if not w.get("is_hidden") and not pantalla.own_window(w)]
            chosen = [w for w in shown if w.get("is_focused")] or shown
            if not chosen:
                raise AppError("No hay ninguna ventana abierta aparte de Torvis.")
        window = chosen[0]
        if pantalla.own_window(window):
            raise AppError("Esa es la ventana de Torvis: ahí no pulso ni escribo; el usuario decide en ella.")
        if pantalla.sensitive_window(window):
            raise AppError("Es una ventana de contraseñas o claves: ahí no miro ni toco nada.")
        return window

    def read(self, ventana=None, buscar=None, todo=False, desde=0):
        self.silent = None
        if desde and self.reading:
            return self.piece(desde)
        window = self.pick(ventana)
        result = {}
        for attempt in range(4):
            # Minimizada, todo está «fuera de la vista»: se lee entera.
            result = self.worker.ask(self.request(window, bool(todo or window.get("is_hidden"))))
            if result.get("error"):
                raise AppError(f"No pude leer esa ventana: {result.get('detalle') or result['error']}")
            named = sum(1 for item in result.get("elementos") or [] if item.get("t") != "Text")
            # Las aplicaciones hechas como una web (Spotify, Discord, WhatsApp…) encienden su
            # descripción al recibir la primera consulta: un momento y otra vez.
            if named >= 3 or attempt == 3 or result.get("fijo"):
                break
            self.sleep(0.7)
        items = result.get("elementos") or []
        if isinstance(items, dict):
            items = [items]
        self.reading, self.window = result.get("lectura"), window
        self.items = {f"a{item['i']}": item for item in items}
        wanted = plain(buscar) if buscar else None
        lines = [describe(item) for item in items
                 if wanted is None or wanted in plain(item.get("n")) or wanted in plain(item.get("v") or "")]
        self.lines = lines
        out = {"ventana": window.get("title"), "app": window.get("app_id")}
        if plain(window.get("app_id")).rsplit(".", 1)[-1] in BROWSERS:
            out["aviso"] = "Es un navegador: para su página, leer_pagina del navegador es mejor si está conectado."
        if not lines:
            out["elementos"] = []
            if wanted and items:
                out["nota"] = "Nada coincide con «buscar»."
            else:
                out["nota"] = self.nothing(result)
                # De un navegador, su página se lee mejor con el conector del navegador.
                self.silent = None if "aviso" in out else window
            return out
        return {**out, **self.piece(0)}

    def request(self, window, todo):
        return {"op": "leer", "ventana": window["id"], "todo": todo}

    def before(self, item):
        """Lo que haga falta justo antes de usar un elemento ya comprobado."""

    def nothing(self, result):
        return "Esta aplicación no describe su ventana. Usa leer_pantalla o capturar_pantalla."

    def piece(self, start):
        start, text, size = max(0, int(start)), [], 0
        index = start
        while index < len(self.lines) and size + len(self.lines[index]) < PIECE:
            text.append(self.lines[index])
            size += len(self.lines[index]) + 1
            index += 1
        out = {"elementos": text}
        if index < len(self.lines):
            out["sigue"] = f"Hay {len(self.lines) - index} más: leer_app con desde={index}, o usa buscar."
        return out

    def use(self, ref, que, texto=None, intro=False, envia=False):
        """Pulsa o escribe en un elemento de la última lectura."""
        if not self.reading:
            raise AppError("Primero lee la ventana con leer_app.")
        ref = str(ref).strip()
        item = self.items.get(ref if ref.startswith("a") else f"a{ref}")
        if item is None:
            raise AppError(f"«{ref}» no está en la última lectura. Vuelve a leer la ventana.")
        name = str(item.get("n") or "")
        kind = KINDS.get(item.get("t"), "elemento")
        if item.get("pw"):
            raise AppError("Es un campo de contraseña: la escribe el usuario, no yo.")
        writes = texto is not None
        if writes and policy.looks_secret(str(texto)):
            raise AppError("Eso parece una clave o un código: lo escribe el usuario.")
        if not envia and (policy.app_sends(name, kind) if not writes else intro and not policy.app_search(name)):
            what = f"«{name or 'Ese ' + kind}»"
            raise AppError(f"{what} puede enviar, pagar, publicar o borrar algo. No lo he hecho. Si el usuario lo "
                           f"quiere, llama otra vez con envia=true y que=«{name}»: Torvis se lo preguntará.")
        if (envia or que) and " ".join(str(que or "").split()).casefold() != " ".join(name.split()).casefold():
            raise AppError(f"Ese elemento se llama «{name}», no «{que}». Pon su nombre exacto en que.")
        if self.window and pantalla.own_window(self.window):
            raise AppError("Esa es la ventana de Torvis: ahí no pulso ni escribo.")
        self.before(item)
        result = self.worker.ask({"op": "usar", "lectura": self.reading, "i": item["i"], "nombre": name,
                                  "accion": "escribir" if writes else "pulsar", "texto": texto})
        error = result.get("error")
        if error == "nombre":
            raise AppError(f"Ese elemento ahora se llama «{result.get('ahora')}». Vuelve a leer la ventana.")
        if error == "cambio":
            raise AppError("La ventana cambió desde que la leíste. Vuelve a leerla.")
        if error == "clave":
            raise AppError("Es un campo de contraseña: la escribe el usuario, no yo.")
        if error:
            raise AppError(f"No pude usar ese elemento: {result.get('detalle') or error}. Prueba con la pantalla.")
        done = result.get("hecho")
        if done == "enfocado" and policy.newline(texto) and not envia and not policy.app_search(name):
            # Aquí solo se puede teclear, y cada salto de línea sería un Enter.
            raise AppError(f"En «{name or 'ese campo'}» cada salto de línea pulsa Enter y puede enviar. No escribí "
                           f"nada. Quita los saltos o, si el usuario lo quiere así, repite con envia=true y "
                           f"que=«{name}»: Torvis se lo preguntará.")
        if done in ("enfocado", "clic") or intro:
            self.by_hand(result, texto if done == "enfocado" else None, intro, item["i"])
            done = {"enfocado": "escrito", "clic": "pulsado"}.get(done, done)
        out = {"hecho": done, "elemento": f"{kind} «{name}»"}
        if result.get("st") is not None:
            out["estado"] = {0: "sin marcar", 1: "marcada", 2: "a medias"}.get(result["st"])
        self.sleep(0.4)
        out["ventana"] = next((w.get("title") for w in self.windows.windows() if w["id"] == self.window["id"]),
                              "cerrada o cambiada")
        out["nota"] = "Para ver el resultado, vuelve a leer la ventana (con buscar si sabes qué esperas)."
        return out

    def by_hand(self, result, texto, intro, number=None):
        """Lo que UI Automation no hace solo: clic en el centro, teclear o Enter, con la
        ventana delante (y comprobando que sigue delante)."""
        hwnd = self.window["id"]
        self.windows._focus(hwnd)

        def check():
            if not self.windows.in_front(hwnd):
                raise AppError("Otra ventana se puso delante; no escribo ni pulso en ella.")
        if result.get("hecho") == "clic":
            check()
            self.windows.move(result["x"], result["y"])
            self.windows.press_button("izquierdo")
        if texto:
            self.windows.type_text(str(texto), check)
        if intro:
            self.windows.press([((), "Return")], check)
