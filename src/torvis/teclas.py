"""Qué teclas escriben un texto en una distribución de teclado.

El portal acepta caracteres sueltos, pero KDE deja Mayús pulsada al hacerlo.
Con códigos de tecla sale bien, y para saber cuáles se usa libxkbcommon, la
misma biblioteca del compositor, siempre instalada en un escritorio Wayland.
"""
import ctypes
import unicodedata

SHIFT, ALTGR = 42, 100
MODIFIERS = {"ctrl": 29, "shift": SHIFT, "alt": 56, "altgr": ALTGR, "logo": 125}
# Nombres de pantalla.KEY_ALIASES → código evdev.
NAMED = {"Return": 28, "Escape": 1, "Tab": 15, "space": 57, "BackSpace": 14, "Delete": 111, "Up": 103, "Down": 108,
         "Left": 105, "Right": 106, "Home": 102, "End": 107, "Prior": 104, "Next": 109, "Insert": 110, "Menu": 127,
         **{f"F{n}": 58 + n for n in range(1, 11)}, "F11": 87, "F12": 88}
# Teclas muertas: el acento combinado de Unicode que ponen a la letra siguiente.
DEAD = {0xfe50: "\u0300", 0xfe51: "\u0301", 0xfe52: "\u0302", 0xfe53: "\u0303", 0xfe57: "\u0308", 0xfe58: "\u030a",
        0xfe5b: "\u0327"}

# Signos que muchos teclados solo dan con la tecla muerta y un espacio.
ALONE = {"^": "\u0302", "`": "\u0300", "~": "\u0303"}


class _Names(ctypes.Structure):
    _fields_ = [(name, ctypes.c_char_p) for name in ("rules", "model", "layout", "variant", "options")]


def keyboard(layout, variant="", options=""):
    """{carácter o acento combinado: (código, modificadores)}; {} si la
    distribución no existe. OSError si no está libxkbcommon."""
    lib = ctypes.CDLL("libxkbcommon.so.0")
    ptr, u32, size = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_size_t

    def function(name, result, *arguments):
        found = getattr(lib, name)
        found.restype, found.argtypes = result, arguments
        return found
    context = function("xkb_context_new", ptr, ctypes.c_int)(0)
    if not context:
        return {}
    names = _Names(b"evdev", b"pc105", layout.encode(), variant.encode(), options.encode())
    keymap = function("xkb_keymap_new_from_names", ptr, ptr, ctypes.POINTER(_Names), ctypes.c_int)(
        context, ctypes.byref(names), 0)
    if not keymap:
        function("xkb_context_unref", None, ptr)(context)
        return {}
    levels = function("xkb_keymap_num_levels_for_key", u32, ptr, u32, u32)
    symbols = function("xkb_keymap_key_get_syms_by_level", ctypes.c_int, ptr, u32, u32, u32,
                       ctypes.POINTER(ctypes.POINTER(u32)))
    masks_of = function("xkb_keymap_key_get_mods_for_level", size, ptr, u32, u32, u32, ctypes.POINTER(u32), size)
    index = function("xkb_keymap_mod_get_index", u32, ptr, ctypes.c_char_p)
    character = function("xkb_keysym_to_utf32", u32, u32)
    shift, altgr = 1 << index(keymap, b"Shift"), 1 << index(keymap, b"Mod5")
    usable = {0: (), shift: (SHIFT,), altgr: (ALTGR,), shift | altgr: (SHIFT, ALTGR)}
    found = {}
    # Los códigos de xkb van 8 por encima de los de evdev; más allá de 127 son teclas raras.
    for code in range(1, 128):
        for level in range(levels(keymap, code + 8, 0)):
            values = ctypes.POINTER(u32)()
            if symbols(keymap, code + 8, 0, level, ctypes.byref(values)) != 1:
                continue
            masks = (u32 * 16)()
            count = masks_of(keymap, code + 8, 0, level, masks, 16)
            mods = min((usable[masks[i]] for i in range(count) if masks[i] in usable), key=len, default=None)
            point = character(values[0])
            char = DEAD.get(values[0]) or (chr(point) if point >= 32 and point != 127 else None)
            if char is not None and mods is not None and (char not in found or len(mods) < len(found[char][1])):
                found[char] = code, mods
    function("xkb_keymap_unref", None, ptr)(keymap)
    function("xkb_context_unref", None, ptr)(context)
    return found


def strokes(text, keys):
    """Las pulsaciones de un texto y los caracteres que ese teclado no tiene."""
    result, missing = [], []
    for char in unicodedata.normalize("NFC", text.replace("\r\n", "\n")):
        if char in "\n\t":
            result.append((NAMED["Return" if char == "\n" else "Tab"], ()))
        elif char in keys:
            result.append(keys[char])
        elif ALONE.get(char) in keys:
            result += [keys[ALONE[char]], (NAMED["space"], ())]
        else:
            base, *marks = unicodedata.normalize("NFD", char)
            if len(marks) == 1 and marks[0] in keys and base in keys:
                result += [keys[marks[0]], keys[base]]      # tecla muerta y letra
            elif char not in missing:
                missing.append(char)
    return result, missing
