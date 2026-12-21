"""Los ajustes de la ventana, sin Qt: qué se ofrece en cada lista y qué claves
de config.toml cambia cada elección.

Los datos son los que ya usa el panel de Noctalia: --get-config, --get-options
y --modelos-motor. Guardar es siempre «torvis --set».
"""

FILAS = ("servicio", "modelo", "microfono", "transcripcion", "voz")
# La IA cambia al guardar; lo demás se lee al arrancar.
AL_MOMENTO = {"servicio", "modelo"}


def _opcion(value, label, **extra):
    return {"value": str(value), "label": str(label), **extra}


def _fila(opciones, actual, etiqueta=None):
    """Las opciones con la elegida marcada. Un valor puesto a mano que no está
    en la lista se añade: elegir otra cosa no debe ser la única salida."""
    values = [o["value"] for o in opciones]
    if actual not in values and actual:
        opciones = [_opcion(actual, etiqueta or actual), *opciones]
        values.insert(0, actual)
    return {"opciones": opciones, "actual": values.index(actual) if actual in values else -1}


def ia(config):
    """(servicio, modelo) en uso."""
    if config.get("motor.tipo") != "abierto":
        return "claude", str(config.get("model") or "")
    return str(config.get("motor.proveedor") or "ollama"), str(config.get("motor.modelo") or "")


def grupos(modelos):
    return [g for g in (modelos or {}).get("grupos") or [] if g.get("modelos")]


def servicio(config, modelos):
    return _fila([_opcion(g["id"], g["nombre"]) for g in grupos(modelos)], ia(config)[0])


def modelo(config, modelos):
    provider, model = ia(config)
    own = next((g["modelos"] for g in grupos(modelos) if g["id"] == provider), [])
    return _fila([_opcion(m["value"], m["label"]) for m in own], model)


def microfono(config, options, tr):
    items = ((options or {}).get("microphones") or {}).get("items") or []
    system = [_opcion("", tr("choice.system"))]
    return _fila(system + [_opcion(i["value"], i["label"]) for i in items], str(config.get("audio.device") or ""))


def transcripcion(config, tr):
    actual = str(config.get("whisper.model") or "")
    return _fila([_opcion("", tr("choice.default")), _opcion("base", tr("whisper.light")),
                  _opcion("small", tr("whisper.balanced")), _opcion("medium", tr("whisper.precise"))],
                 "" if actual == "auto" else actual)


def servicio_de_voz(config):
    """El que habla de verdad: «auto» es Azure con clave y, si no, Piper."""
    engine = config.get("voice.engine") or "auto"
    return ("azure" if config.get("azure_key_set") else "piper") if engine == "auto" else engine


VOZ = {"piper": "voice.piper_model", "azure": "azure.voice", "elevenlabs": "elevenlabs.voice"}


def voz(config, options, eleven, tr):
    """Todas las voces que ya se pueden usar; elegir una elige su servicio."""
    options, found, seen = options or {}, [], set()

    def add(engine, value, name, tag):
        if value and (engine, value) not in seen:
            seen.add((engine, value))
            found.append(_opcion(f"{engine}:{value}", f"{name} · {tag}"))
    serie = ""
    for voice in options.get("voces") or []:
        if voice.get("estado") == "instalada" and voice.get("ruta"):
            serie = serie or voice["ruta"]      # la primera del catálogo es la de serie
            add("piper", voice["ruta"], f"{voice['nombre']} ({voice['pais']})", tr("voices.tag_free"))
    for voice in options.get("piper") or []:
        add("piper", voice["value"], voice["label"], tr("voices.tag_free"))
    if config.get("azure_key_set"):
        for voice in options.get("azure_voices") or []:
            add("azure", voice["value"], voice["label"], "Azure")
    if config.get("elevenlabs_key_set"):
        for voice in (eleven or {}).get("voces") or []:
            add("elevenlabs", voice["value"], voice["label"], "ElevenLabs")
    engine = servicio_de_voz(config)
    value = config.get(VOZ[engine]) or (serie if engine == "piper" else "")
    return _fila(found, f"{engine}:{value}" if value else "", f"{value} · {engine.capitalize()}")


def filas(config, options, modelos, eleven, tr):
    """Cada lista de la página. Vacía, mientras falten sus datos."""
    empty = {"opciones": [], "actual": -1}
    if config is None:
        return {name: empty for name in FILAS}
    return {"servicio": empty if modelos is None else servicio(config, modelos),
            "modelo": empty if modelos is None else modelo(config, modelos),
            "microfono": empty if options is None else microfono(config, options, tr),
            "transcripcion": transcripcion(config, tr),
            "voz": empty if options is None else voz(config, options, eleven, tr)}


def _del_servicio(provider, model):
    if provider == "claude":
        return {"motor.tipo": "claude", "model": model}
    return {"motor.tipo": "abierto", "motor.proveedor": provider, "motor.modelo": model}


def modelo_de_partida(provider, modelos):
    """Al cambiar de servicio: el último que se usó de él, el recomendado o el primero."""
    own = next((g["modelos"] for g in grupos(modelos) if g["id"] == provider), [])
    values = [m["value"] for m in own]
    for recent in (modelos or {}).get("recientes") or []:
        name, _, model = recent.partition("/")
        if name == provider and model in values:
            return model
    return next((m["value"] for m in own if m.get("recomendado")), values[0] if values else "")


def cambios(fila, value, config, modelos):
    """Las claves que cambia elegir value en esa lista; vacío, si es lo que ya hay."""
    if fila == "servicio":
        new = {} if value == ia(config)[0] else _del_servicio(value, modelo_de_partida(value, modelos))
    elif fila == "modelo":
        new = _del_servicio(ia(config)[0], value)
    elif fila == "microfono":
        new = {"audio.device": value}
    elif fila == "transcripcion":
        new = {"whisper.model": value}
    elif fila == "voz":
        engine, _, name = value.partition(":")
        new = {VOZ[engine]: name}
        if servicio_de_voz(config) != engine:
            new["voice.engine"] = engine
    else:
        return {}
    return {k: v for k, v in new.items() if str(config.get(k) or "") != v}
