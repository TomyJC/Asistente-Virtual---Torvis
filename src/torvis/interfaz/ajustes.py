"""Los ajustes de la ventana, sin Qt: qué se ofrece en cada lista y qué claves
de config.toml cambia cada elección. Mismo contenido que el panel de Noctalia.

Los datos son los que ya usa el panel: --get-config, --get-options y
--voces-elevenlabs. Lo cambiado queda en un borrador hasta Guardar, que es
siempre «torvis --set». La IA (sección Asistente) está en ia.py.
"""

from dataclasses import replace

from .. import atajos as teclas
from .. import menu_web, sistema

ADMIN_TERMINALS = ("auto", "alacritty", "kitty", "foot", "ghostty", "wezterm", "konsole", "gnome-terminal", "ptyxis",
                   "kgx", "xfce4-terminal", "mate-terminal", "qterminal", "lxterminal", "terminator", "cosmic-term",
                   "xterm")
LETRA = ("auto", "100", "115", "130", "150", "175", "200")
VOICE_KEYS = ("voice.engine", "voice.piper_model", "azure.voice", "azure.region", "azure.language", "azure.rate",
              "azure.pitch", "elevenlabs.voice", "elevenlabs.model")
VOZ = {"piper": "voice.piper_model", "azure": "azure.voice", "elevenlabs": "elevenlabs.voice"}
DEFAULT_VOICE = "es_ES-sharvard-medium"


def texto(value):
    """Un valor como lo escribe «--set»."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return ", ".join(map(str, value))
    return str(value)


def igual(one, other):
    one, other = texto(one).strip(), texto(other).strip()
    try:
        return one == other or float(one) == float(other)
    except ValueError:
        return False


def al_momento(key):
    """La IA, los atajos, la letra, el aviso flotante y menu_web cambian al guardar; lo demás se lee al arrancar."""
    return key in ("model", "desktop.flotante", "desktop.letra", menu_web.SETTING) or \
        key.startswith(("motor.", "shortcuts."))


def _opcion(value, label):
    return {"value": str(value), "label": str(label)}


def _fila(opciones, actual, etiqueta=None):
    """Las opciones con la elegida marcada. Un valor puesto a mano que no está
    en la lista se añade: elegir otra cosa no debe ser la única salida."""
    values = [o["value"] for o in opciones]
    if actual and actual not in values:
        opciones = [*opciones, _opcion(actual, etiqueta or actual)]
        values.append(actual)
    return {"opciones": opciones, "actual": values.index(actual) if actual in values else -1}


def _items(options, group):
    return ((options or {}).get(group) or {}).get("items") or []


def eleccion(items, actual, primera, tr):
    """El valor predeterminado, lo detectado y lo puesto a mano."""
    found = [_opcion("", tr(primera))]
    for item in items:
        # Un micrófono también se puede guardar por su número.
        if actual and actual == item.get("index"):
            actual = str(item["value"])
        mark = tr("choice.system_default") if item.get("default") else ""
        found.append(_opcion(item["value"], item["label"] + mark))
    return _fila(found, actual, tr("choice.current").replace("{value}", actual))


def deteccion(options, group, tr):
    """Cómo fue la búsqueda de navegadores o micrófonos; vacío, si bien."""
    if options is None:
        return tr("discovery.loading")
    if options.get("error") or (options.get(group) or {}).get("status") != "ok":
        return tr("discovery.unavailable")
    return "" if _items(options, group) else tr("discovery.empty")


def servicio_de_voz(config):
    """El que habla de verdad: «auto» es Azure con clave y, si no, Piper."""
    engine = config.get("voice.engine") or "auto"
    return ("azure" if config.get("azure_key_set") else "piper") if engine == "auto" else engine


def voces(config, options, eleven, tr):
    """Todas las voces que ya se pueden usar, como «servicio:voz»."""
    options, found, seen = options or {}, [], set()

    def add(engine, value, name, tag):
        if value and (engine, value) not in seen:
            seen.add((engine, value))
            found.append(_opcion(f"{engine}:{value}", f"{name} · {tag}"))
    for voice in options.get("voces") or []:
        if voice.get("estado") == "instalada":
            add("piper", voice.get("ruta"), f"{voice['nombre']} ({voice['pais']})", tr("voices.tag_free"))
    for voice in options.get("piper") or []:
        add("piper", voice["value"], voice["label"], tr("voices.tag_free"))
    if config.get("azure_key_set"):
        for voice in options.get("azure_voices") or []:
            add("azure", voice["value"], voice["label"], "Azure")
        add("azure", config.get("azure.voice"), config.get("azure.voice"), "Azure")
    if config.get("elevenlabs_key_set"):
        for voice in (eleven or {}).get("voces") or []:
            add("elevenlabs", voice["value"], voice["label"], "ElevenLabs")
    return found


def voz_gratuita(config, options):
    """La voz de Piper en uso o de respaldo; sin elegir, la de serie."""
    return config.get("voice.piper_model") or next(
        (v["ruta"] for v in (options or {}).get("voces") or [] if v.get("id") == DEFAULT_VOICE and v.get("ruta")), "")


def elegir_voz(value, config):
    """Las claves que cambia elegir una voz: la suya y, si es otro, el servicio."""
    engine, _, name = value.partition(":")
    if engine not in VOZ or not name:
        return {}
    return {VOZ[engine]: name, **({} if servicio_de_voz(config) == engine else {"voice.engine": engine})}


def _voz(config, draft, options, eleven, pending, tr):
    engine = servicio_de_voz(config)
    found, free = voces(config, options, eleven, tr), voz_gratuita(config, options)
    value = free if engine == "piper" else config.get(VOZ[engine]) or ""
    paid, hint = engine != "piper", ""
    if paid:
        hint = tr("voices.privacy").replace("{service}", "Azure" if engine == "azure" else "ElevenLabs")
        use = (eleven or {}).get("uso") or {}
        if engine == "elevenlabs" and use.get("limite"):
            hint += "\n" + tr("voices.characters").replace("{used}", str(use.get("usados"))).replace(
                "{limit}", str(use["limite"]))
    missing = [{"id": v["id"], "nombre": f"{v['nombre']} · {v['pais']}", "mb": v.get("mb") or 0,
                "bajando": v.get("estado") == "descargando" or v["id"] in pending,
                "porcentaje": v.get("porcentaje") or 0, "alta": v.get("calidad") == "alta",
                "error": str(v.get("error") or "") if v.get("estado") == "error" else ""}
               for v in (options or {}).get("voces") or [] if v.get("estado") != "instalada"]
    return {"servicio": engine, "pago": paid, "pista": hint, "faltan": missing,
            "editada": any(key in draft for key in ("voice.engine", *VOZ.values())),
            "lista": _fila(found, f"{engine}:{value}" if value else "", f"{value} · {engine.capitalize()}"),
            "respaldo": _fila([v for v in found if v["value"].startswith("piper:")], f"piper:{free}" if free else ""),
            "error": str((eleven or {}).get("error") or "") if config.get("elevenlabs_key_set") else ""}


QT = {0x10000000: "Super", 0x04000000: "Ctrl", 0x08000000: "Alt", 0x02000000: "Shift"}
QT_F1 = 0x01000030
FIRST_DIGIT = 2 if sistema.WINDOWS else 10      # el sitio del 1 en el teclado, según el sistema


def tecleado(key, modifiers, scan=0):
    """Lo pulsado, de Qt a «Ctrl+Alt+K». (modificadores, tecla): la tecla es "" si aún no hay o no sirve.
    Con Mayús, un número llega como su signo: se reconoce por su sitio en el teclado."""
    mods = [name for bit, name in QT.items() if modifiers & bit]
    if 0x41 <= key <= 0x5A or 0x30 <= key <= 0x39:
        return mods, chr(key)
    if QT_F1 <= key < QT_F1 + 12:
        return mods, f"F{key - QT_F1 + 1}"
    if key == 0x20:
        return mods, "Space"
    if "Shift" in mods and key < 0x01000000 and 0 <= scan - FIRST_DIGIT < 10:
        return mods, "1234567890"[scan - FIRST_DIGIT]
    return mods, ""


def atajos(config, tr, hand=None):
    """Por cada atajo, sus teclas para dibujarlas y si es el de serie. hand: donde los pone el
    usuario (atajos.by_hand), la línea que tiene que copiar."""
    rows = {}
    for item in teclas.SHORTCUTS:
        keys = teclas.normal(texto(config.get(f"shortcuts.{item.id}"))) or item.keys
        rows[item.id] = {"teclas": [] if keys == teclas.NONE else nombres(keys, tr), "serie": keys == item.keys}
        if hand:
            rows[item.id]["linea"] = "" if keys == teclas.NONE else hand["linea"](replace(item, keys=keys))
    return rows


def atajos_pista(hand, tr):
    """Cómo se ponen los atajos en este escritorio."""
    if not hand:
        return tr("shortcuts.hint")
    if not hand["archivo"]:
        return tr("shortcuts.hint_other")
    text = tr("shortcuts.hint_niri" if hand["escritorio"] == "niri" else "shortcuts.hint_file")
    return text.replace("{desktop}", hand["escritorio"].capitalize()).replace("{file}", hand["archivo"])


def nombres(keys, tr):
    return teclas.names(keys, tr("key.shift"), tr("key.space"))


def atajo_mal(name, keys, config, saved, tr, busy=None, writes=None):
    """Por qué no sirve la combinación recién tecleada, o "". saved son las guardadas: las
    tiene Torvis, así que preguntar al sistema diría que están ocupadas."""
    shown = " + ".join(nombres(keys, tr))
    reason = teclas.unsuitable(keys)
    if reason:
        return tr(reason).replace("{keys}", shown)
    for other in teclas.SHORTCUTS:
        if other.id != name and teclas.normal(texto(config.get(f"shortcuts.{other.id}"))) == keys:
            return tr("shortcuts.repeated").replace("{keys}", shown).replace("{name}", tr("shortcut." + other.id))
    char = (writes or _escribe)(keys)
    if char:
        return tr("shortcuts.writes").replace("{keys}", shown).replace("{char}", char)
    own = {teclas.normal(texto(saved.get(f"shortcuts.{item.id}"))) for item in teclas.SHORTCUTS}
    if keys not in own and (busy or teclas.busy)(keys):
        return tr("shortcuts.busy").replace("{keys}", shown)
    return ""


def _escribe(keys):
    if not sistema.WINDOWS:
        return ""
    from ..escritorio_windows import key_writes
    return key_writes(keys)


def vista(config, draft, options, eleven, pending, tr, hand=None):
    """Lo que dibujan Personal, Voz, Escucha y Privacidad. config ya lleva
    encima el borrador; draft dice qué está sin guardar."""
    whisper = texto(config.get("whisper.model"))
    print_ = (options or {}).get("voiceprint") or {}
    return {
        "navegador": eleccion(_items(options, "browsers"), texto(config.get("desktop.browser")), "choice.system", tr),
        "navegador_aviso": deteccion(options, "browsers", tr) or tr("settings.browser_hint"),
        "microfono": eleccion(_items(options, "microphones"), texto(config.get("audio.device")), "choice.system", tr),
        "microfono_aviso": deteccion(options, "microphones", tr),
        "transcripcion": eleccion([{"value": v, "label": tr(k)} for v, k in (
            ("base", "whisper.light"), ("small", "whisper.balanced"), ("medium", "whisper.precise"))],
            "" if whisper == "auto" else whisper, "choice.default", tr),
        "dispositivo": _fila([_opcion(v, tr("device." + v)) for v in ("auto", "cuda", "cpu")],
                             texto(config.get("whisper.device"))),
        "exigencia": _fila([_opcion("baja", tr("strictness.low")), _opcion("media", tr("strictness.medium")),
                            _opcion("alta", tr("strictness.high"))], texto(config.get("audio.voiceprint_strictness"))),
        "eleven_modelo": _fila([_opcion("eleven_flash_v2_5", tr("voices.model_flash")),
                                _opcion("eleven_multilingual_v2", tr("voices.model_multilingual"))],
                               texto(config.get("elevenlabs.model"))),
        "terminal": _fila([_opcion("auto", tr("settings.admin_terminal_auto")),
                           *(_opcion(v, v) for v in ADMIN_TERMINALS[1:])], texto(config.get("admin.terminal"))),
        "letra": _fila([_opcion(v, tr("settings.text_auto") if v == "auto" else v + " %") for v in LETRA],
                       texto(config.get("desktop.letra") or "auto")),
        "huella": {"disponible": bool(print_.get("available")), "configurada": bool(print_.get("configured"))},
        "voz": _voz(config, draft, options, eleven, pending, tr),
        "atajos": atajos(config, tr, hand), "atajos_pista": atajos_pista(hand, tr),
        "atajos_solo_orden": bool(hand) and not hand["archivo"]}


def problema(draft, tr):
    """Lo que se puede decir antes de guardar; lo demás lo valida Torvis."""
    if "timeout" in draft:
        value = texto(draft["timeout"]).strip()
        if value and not (value.isdecimal() and int(value) >= 30):
            return tr("settings.timeout_hint")
    return ""
