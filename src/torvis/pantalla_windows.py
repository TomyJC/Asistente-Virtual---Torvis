"""La pantalla en Windows: monitores, ventanas, capturas, ratón y teclado.

Habla con Windows directamente (user32, shcore), sin dependencias nuevas: las
capturas las hace Pillow. Cumple la misma interfaz que los escritorios de Linux
(Niri, KDE, GNOME) para que Screen y el conector MCP sean iguales en los dos.

Windows no tiene escritorios virtuales que se puedan mover por programa: esas
acciones se dicen como no disponibles, en vez de fingir que funcionan.
"""
import ctypes
import os
from ctypes import wintypes

from .pantalla import Output, ScreenError, own_window, sensitive_window

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)

ULONG_PTR = ctypes.c_size_t
LONG_PTR = ctypes.c_ssize_t
MONITOR_DEFAULTTONEAREST = 2
SW_MAXIMIZE, SW_RESTORE = 3, 9
DWMWA_CLOAKED = 14
GWL_EXSTYLE = -20
GA_ROOT, GA_ROOTOWNER = 2, 3
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TOPMOST = 0x00000008
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF = {"izquierdo": (0x0002, 0x0004), "derecho": (0x0008, 0x0010), "medio": (0x0020, 0x0040)}
MOUSEEVENTF_WHEEL, MOUSEEVENTF_HWHEEL = 0x0800, 0x1000
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x0001, 0x0002, 0x0004
WHEEL_DELTA = 120
VK = {
    "Return": 0x0D, "Tab": 0x09, "Escape": 0x1B, "BackSpace": 0x08, "Delete": 0x2E, "Insert": 0x2D,
    "Home": 0x24, "End": 0x23, "Prior": 0x21, "Next": 0x22, "Up": 0x26, "Down": 0x28, "Left": 0x25,
    "Right": 0x27, "Menu": 0x5D, "space": 0x20,
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "altgr": 0xA5, "logo": 0x5B,
}
VK.update({f"F{n}": 0x6F + n for n in range(1, 13)})
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5D, 0xA5}
SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow"}


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG),
                ("bottom", wintypes.LONG)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wintypes.DWORD),
                ("szDevice", wintypes.WCHAR * 32)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [EnumWindowsProc, wintypes.LPARAM]
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
# HWND_TOPMOST es -1 como puntero: sin tipo, en 64 bits no llega entero.
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, wintypes.UINT]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = LONG_PTR
user32.WindowFromPoint.argtypes = [POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.VkKeyScanW.argtypes = [wintypes.WCHAR]


def dpi_aware():
    """Coordenadas físicas en todo el proceso: Pillow y el ratón hablan en píxeles reales."""
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except (OSError, AttributeError):
        pass    # ya estaba fijada por Qt u otro: vale igual


def _monitors():
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(RECT), wintypes.LPARAM)
    def collect(monitor, _dc, _rect, _data):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            box = info.rcMonitor
            name = info.szDevice.replace("\\\\.\\", "")
            found.append(Output(name, box.left, box.top, box.right - box.left, box.bottom - box.top, 1.0))
        return True

    user32.EnumDisplayMonitors(None, None, collect, 0)
    return found


def _title(hwnd):
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def _class(hwnd):
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def _app(hwnd):
    """El programa dueño de la ventana, en minúsculas y sin .exe. Las apps de
    la tienda (Calculadora…) se muestran dentro de applicationframehost: su
    ventana de verdad (CoreWindow) es de otro proceso y tiene el mismo título."""
    name = _exe_of(hwnd)
    if name != "applicationframehost":
        return name
    title, found = _title(hwnd), []

    @EnumWindowsProc
    def visit(other, _data):
        if other != hwnd and _class(other) == "Windows.UI.Core.CoreWindow" and _title(other) == title:
            exe = _exe_of(other)
            if exe and exe != "applicationframehost":
                found.append(exe)
                return False
        return True

    user32.EnumWindows(visit, 0)
    return found[0] if found else name


def _exe_of(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return os.path.splitext(os.path.basename(buffer.value))[0].lower()
    finally:
        kernel32.CloseHandle(handle)


def _cloaked(hwnd):
    value = wintypes.DWORD()
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(value), ctypes.sizeof(value))
    return value.value != 0


def _send(inputs):
    array = (INPUT * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), array, ctypes.sizeof(INPUT)) != len(inputs):
        raise ScreenError(f"Windows no aceptó la entrada (código {ctypes.get_last_error()}).")


def _mouse(flags, data=0):
    item = INPUT(INPUT_MOUSE)
    item.u.mi = MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, 0)
    return item


def _key(vk, up=False, unit=None):
    item = INPUT(INPUT_KEYBOARD)
    if unit is not None:
        item.u.ki = KEYBDINPUT(0, unit, KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if up else 0), 0, 0)
    else:
        flags = (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED else 0) | (KEYEVENTF_KEYUP if up else 0)
        item.u.ki = KEYBDINPUT(vk, 0, flags, 0, 0)
    return item


class Windows:
    """El escritorio de Windows con la interfaz que usa Screen."""

    def __init__(self):
        dpi_aware()

    # --- monitores y ventanas

    def outputs(self):
        return _monitors()

    def focused_output(self):
        hwnd = user32.GetForegroundWindow()
        if hwnd:
            monitor = self._monitor_of(hwnd)
            if monitor:
                return monitor.name
        outputs = self.outputs()
        return outputs[0].name if outputs else None

    def _monitor_of(self, hwnd):
        """El monitor donde está la ventana (o el más cercano)."""
        handle = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if not user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            return None
        name = info.szDevice.replace("\\\\.\\", "")
        return next((o for o in self.outputs() if o.name == name), None)

    def workspaces(self):
        """Windows no tiene escritorios numerados: cada monitor es su escritorio activo."""
        focused = self.focused_output()
        return [{"id": f"monitor:{o.name}", "output": o.name, "idx": 1, "name": o.name, "is_active": True,
                 "is_focused": o.name == focused} for o in self.outputs()]

    def windows(self):
        found = []
        foreground = user32.GetForegroundWindow()

        @EnumWindowsProc
        def visit(hwnd, _data):
            if not user32.IsWindowVisible(hwnd) or _cloaked(hwnd):
                return True
            if not _title(hwnd) or _class(hwnd) in SHELL_CLASSES:
                return True
            if not user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
                found.append(self._describe(hwnd, foreground))
            return True

        user32.EnumWindows(visit, 0)
        return found

    def _describe(self, hwnd, foreground=None):
        title, app, monitor = _title(hwnd), _app(hwnd), self._monitor_of(hwnd)
        if app in ("python", "pythonw") and "torvis" in title.lower():
            app = "torvis"       # la ventana de Torvis: ahí se autoriza lo que él mismo pide
        return {"id": int(hwnd), "app_id": app, "title": title, "names": [title],
                "workspace_id": f"monitor:{monitor.name}" if monitor else None,
                "output": monitor.name if monitor else None,
                "is_focused": hwnd == foreground, "is_hidden": bool(user32.IsIconic(hwnd)), "is_floating": True}

    def visible_windows(self, outputs=None):
        return [w for w in self.windows() if outputs is None or w.get("output") in outputs]

    def layers(self):
        """Windows no expone capas como Wayland: la pantalla de bloqueo y los
        diálogos de UAC se detectan por su ventana (ver sensitive_window)."""
        return []

    def snapshot(self):
        focused = user32.GetForegroundWindow() or None
        active = tuple(sorted((w["output"] or "", w["id"]) for w in self.windows()))
        return focused, active

    def rect(self, window, output):
        box = RECT()
        if not user32.GetWindowRect(window["id"], ctypes.byref(box)):
            return None
        left, top = max(box.left, output.x), max(box.top, output.y)
        right = min(box.right, output.x + output.width)
        bottom = min(box.bottom, output.y + output.height)
        if right - left <= 0 or bottom - top <= 0:
            return None
        return left, top, right - left, bottom - top

    def window_at(self, x, y):
        """La ventana bajo un punto. Windows da el control concreto (un campo, un menú, el aviso
        flotante de Torvis): cuenta la ventana a la que pertenece, y su dueña si es la de Torvis
        o una de contraseñas, para no pulsar ahí."""
        hwnd = user32.WindowFromPoint(POINT(x, y))
        if not hwnd:
            return None
        family = [self._describe(user32.GetAncestor(hwnd, kind) or hwnd) for kind in (GA_ROOT, GA_ROOTOWNER)]
        return next((w for w in family if own_window(w) or sensitive_window(w)), family[0])

    # --- captura

    def grab(self, output=None, geometry=None):
        from PIL import ImageGrab
        if output is not None:
            box = (output.x, output.y, output.x + output.width, output.y + output.height)
        else:
            x, y, w, h = geometry
            box = (x, y, x + w, y + h)
        return ImageGrab.grab(bbox=box, all_screens=True)

    # --- entrada

    def prepare(self):
        """Windows no pide permiso previo para el ratón ni el teclado."""

    def move(self, x, y):
        if not user32.SetCursorPos(int(x), int(y)):
            raise ScreenError("Windows no movió el ratón.")

    def press_button(self, name, doble=False):
        down, up = MOUSEEVENTF[name]
        for _ in range(2 if doble else 1):
            _send([_mouse(down), _mouse(up)])

    def wheel(self, direccion, amount):
        vertical = direccion in {"abajo", "arriba"}
        sign = -1 if direccion in {"abajo", "izquierda"} else 1
        _send([_mouse(MOUSEEVENTF_WHEEL if vertical else MOUSEEVENTF_HWHEEL, sign * amount * WHEEL_DELTA)])

    def type_text(self, text, check):
        check()
        inputs = []
        for char in text:
            if char == "\n":
                inputs += [_key(VK["Return"]), _key(VK["Return"], up=True)]
            elif char == "\t":
                inputs += [_key(VK["Tab"]), _key(VK["Tab"], up=True)]
            else:
                # Unicode: sirve para cualquier carácter, sin depender del teclado instalado.
                # Los que no caben en 16 bits (emoji) llegan como dos unidades UTF-16.
                data = char.encode("utf-16-le")
                for index in range(0, len(data), 2):
                    unit = int.from_bytes(data[index:index + 2], "little")
                    inputs += [_key(0, unit=unit), _key(0, up=True, unit=unit)]
        for start in range(0, len(inputs), 64):
            _send(inputs[start:start + 64])

    def press(self, combos, check):
        check()
        for mods, key in combos:
            codes, shift = [], False
            for mod in mods:
                codes.append(VK[mod])
            if key in VK:
                codes.append(VK[key])
            elif len(key) == 1:
                scan = user32.VkKeyScanW(key)
                if scan == -1:
                    raise ScreenError(f"Este teclado no tiene la tecla «{key}».")
                codes.append(scan & 0xFF)
                shift = bool((scan >> 8) & 1)
            else:
                raise ScreenError(f"No conozco la tecla «{key}».")
            if shift and VK["shift"] not in codes:
                codes.insert(0, VK["shift"])
            _send([_key(c) for c in codes] + [_key(c, up=True) for c in reversed(codes)])

    # --- acciones sobre ventanas

    def in_front(self, hwnd):
        return user32.GetForegroundWindow() == hwnd

    def _focus(self, hwnd):
        # Windows deja enfocar a un proceso que acaba de pulsar una tecla: un Alt lo consigue.
        _send([_key(VK["alt"]), _key(VK["alt"], up=True)])
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        if not user32.SetForegroundWindow(hwnd):
            raise ScreenError("Windows no dejó enfocar esa ventana: otro programa lo tiene bloqueado.")

    def act(self, accion, window=None, destino=None):
        if accion in ("a_escritorio", "ir_escritorio"):
            raise ScreenError("En Windows no hay escritorios virtuales que Torvis pueda mover. "
                              "Usa Win+Ctrl+flechas o pide la ventana por monitor.")
        if accion == "ir_monitor":
            output = next((o for o in self.outputs() if o.name == destino), None)
            if output is None:
                raise ScreenError(f"No hay un monitor llamado «{destino}».")
            self.move(output.x + output.width // 2, output.y + output.height // 2)
            target = next((w for w in self.windows() if w.get("output") == destino and not w["is_hidden"]), None)
            if target:
                self._focus(target["id"])
            return
        if window is None:
            raise ScreenError("Indica la ventana.")
        hwnd = window["id"]
        if accion == "flotar":
            # Windows no tiene mosaico: «flotar» es dejar la ventana siempre encima, o quitárselo.
            on_top = bool(user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)
            user32.SetWindowPos(hwnd, HWND_NOTOPMOST if on_top else HWND_TOPMOST, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        elif accion == "enfocar":
            self._focus(hwnd)
        elif accion in ("maximizar", "pantalla_completa"):
            self._focus(hwnd)
            user32.ShowWindow(hwnd, SW_MAXIMIZE)
        elif accion == "a_monitor":
            output = next((o for o in self.outputs() if o.name == destino), None)
            if output is None:
                raise ScreenError(f"No hay un monitor llamado «{destino}».")
            box = RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(box))
            width, height = box.right - box.left, box.bottom - box.top
            user32.SetWindowPos(hwnd, None, output.x + 40, output.y + 40, min(width, output.width),
                                min(height, output.height), 0x0004)   # SWP_NOZORDER
        else:
            raise ScreenError(f"La acción «{accion}» no existe en Windows.")


# El OCR que trae Windows (el de Tesseract no hace falta). Se llama desde
# Windows PowerShell 5.1, que ya viene con el sistema y sabe usar su API WinRT.
OCR_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($operation, $type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    $task.Wait(-1) | Out-Null
    $task.Result
}
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:TORVIS_OCR_IMAGE)) (
    [Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) (
    [Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) (
    [Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) (
    [Windows.Graphics.Imaging.SoftwareBitmap])
if ($bitmap.BitmapPixelFormat -ne [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8) {
    $bitmap = [Windows.Graphics.Imaging.SoftwareBitmap]::Convert($bitmap,
        [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8, [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied)
}
$engine = $null
if ($env:TORVIS_OCR_LANG) {
    $language = New-Object Windows.Globalization.Language $env:TORVIS_OCR_LANG
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
}
if (-not $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if (-not $engine) {     # el que haya: un Windows en inglés lee el español, aunque pierda alguna tilde
    foreach ($other in @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages)) {
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($other)
        if ($engine) { break }
    }
}
if (-not $engine) { throw 'Windows no tiene ningún idioma para leer el texto de la pantalla.' }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$lines = @()
foreach ($line in $result.Lines) {
    $words = @($line.Words)
    if ($words.Count -eq 0) { continue }
    $x0 = [double]::MaxValue; $y0 = [double]::MaxValue; $x1 = 0.0; $y1 = 0.0
    foreach ($word in $words) {
        $r = $word.BoundingRect
        $x0 = [Math]::Min($x0, $r.X); $y0 = [Math]::Min($y0, $r.Y)
        $x1 = [Math]::Max($x1, $r.X + $r.Width); $y1 = [Math]::Max($y1, $r.Y + $r.Height)
    }
    $lines += [pscustomobject]@{ texto = $line.Text; x0 = [int]$x0; y0 = [int]$y0; x1 = [int]$x1; y1 = [int]$y1 }
}
ConvertTo-Json -InputObject @($lines) -Compress
"""


_ocr = None


def recognize(image, language=None, worker=None):
    """Las líneas de texto de una imagen de Pillow, como las da el OCR de Tesseract:
    texto, centro (x, y) y caja [x, y, ancho, alto], en píxeles de la imagen."""
    import tempfile
    from pathlib import Path

    from . import apps_windows
    global _ocr
    if worker is None:
        worker = _ocr = _ocr or apps_windows.Worker(script=apps_windows.repeated(OCR_SCRIPT))
    folder = Path(tempfile.mkdtemp(prefix="torvis-ocr-"))   # privada: se borra al acabar
    try:
        picture = folder / "captura.png"
        image.convert("RGB").save(picture, "PNG", compress_level=1)
        try:
            raw = worker.ask({"env": {"TORVIS_OCR_IMAGE": str(picture), "TORVIS_OCR_LANG": language or ""}}, 60)
        except (OSError, apps_windows.AppError) as exc:
            raise ScreenError(f"No pude leer el texto de la pantalla ({type(exc).__name__}).") from None
        if not isinstance(raw, list):
            detail = str(raw.get("detalle") or "")[-200:] if isinstance(raw, dict) else ""
            raise ScreenError(f"No pude leer el texto de la pantalla: {detail or 'sin respuesta'}")
    finally:
        for path in folder.glob("*"):
            path.unlink(missing_ok=True)
        folder.rmdir()
    lines = []
    for item in raw:
        x0, y0, x1, y1 = item["x0"], item["y0"], item["x1"], item["y1"]
        lines.append({"texto": item["texto"], "x": (x0 + x1) // 2, "y": (y0 + y1) // 2,
                      "caja": [x0, y0, x1 - x0, y1 - y0]})
    lines.sort(key=lambda line: (line["caja"][1], line["caja"][0]))
    return lines
