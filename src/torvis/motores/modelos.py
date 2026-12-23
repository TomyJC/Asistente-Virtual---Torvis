"""Elegir la IA desde el panel: los modelos de todos los proveedores
conectados en una sola lista, los favoritos y los recientes, y conectar un
proveedor escribiendo su clave en una terminal.

Cada proveedor tiene su propia clave en el llavero, y solo va a su dirección.
Al panel llegan nombres de modelos, nunca una clave.
"""
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import admin, config, credentials
from ..storage import atomic_json
from . import acp, antigravity, codex
from .proveedores import MODEL, NEEDS_KEY, PROVIDERS, Client, ProviderError

CLAUDE = "claude"
# Los alias de Claude Code: siempre apuntan a la última versión de cada uno.
CLAUDE_MODELS = [{"value": "sonnet", "label": "Claude Sonnet"}, {"value": "opus", "label": "Claude Opus"},
                 {"value": "haiku", "label": "Claude Haiku"}]
NAMES = {CLAUDE: "Claude", **{key: name for key, (_, _, name) in PROVIDERS.items()},
         codex.PROVIDER: codex.LABEL, antigravity.PROVIDER: antigravity.LABEL,
         "copilot": acp.COPILOT.name, "grok": acp.GROK.name, "compatible": "Otro servicio"}
KEY_PAGES = {"openrouter": "https://openrouter.ai/keys", "groq": "https://console.groq.com/keys",
             "openai": "https://platform.openai.com/api-keys",
             "anthropic": "https://platform.claude.com/settings/keys",
             "gemini": "https://aistudio.google.com/apikey", "mistral": "https://console.mistral.ai/api-keys",
             "deepseek": "https://platform.deepseek.com/api_keys", "xai": "https://console.x.ai"}
CLOUD = ("chatgpt", "codex", "antigravity", "copilot", "grok", "openrouter", "groq", "openai", "anthropic",
         "gemini", "mistral", "deepseek", "xai", "compatible")
# Se entra con la cuenta, en el navegador: no hay clave que escribir.
ACCOUNT = ("chatgpt", "codex", "antigravity", "copilot", "grok")
# Los que van por el programa de su empresa, que guarda la sesión.
PROGRAMS = {codex.PROVIDER: codex, antigravity.PROVIDER: antigravity, "copilot": acp.COPILOT, "grok": acp.GROK}
RECENT = 5
FAVORITES = 50
# «clave de acceso»: pantalla.PASSWORD_TITLE no captura una ventana con ese título.
TITLE = "Torvis · clave de acceso de la IA"


def key_setting(provider):
    return f"motor.clave_{provider}"


def address_of(values, provider):
    """La dirección propia de un proveedor, o None para la suya de siempre.
    Solo «ollama» y «compatible» la pueden cambiar: la clave de OpenRouter,
    Groq u OpenAI nunca va a otro sitio."""
    return values.get({"ollama": "engine_ollama", "compatible": "engine_address"}.get(provider, ""))


def connected(values, provider):
    if provider == "compatible":
        return bool(values.get("engine_address"))
    if provider in PROGRAMS:
        return PROGRAMS[provider].connected()
    return provider not in NEEDS_KEY or bool(values.get("engine_key_" + provider))


def key_of(values, provider, path):
    """La clave de un proveedor, leída del llavero solo cuando hace falta."""
    value = values.get("engine_key_" + provider) if provider in CLOUD else None
    if provider == "chatgpt":
        from . import chatgpt
        return chatgpt.Session(path) if value else None   # lee el llavero y se renueva sola
    return credentials.read(path, "engine_key_" + provider) if value == credentials.REFERENCE else value


def group(values, provider, path):
    found = {"id": provider, "nombre": NAMES[provider], "modelos": []}
    if provider == CLAUDE:
        return {**found, "modelos": CLAUDE_MODELS}
    try:
        if provider in PROGRAMS:
            return {**found, "modelos": PROGRAMS[provider].models()}
        client = Client(provider, "-", address_of(values, provider), key_of(values, provider, path))
        found["modelos"] = client.models(timeout=2 if provider == "ollama" else 8)
    except (ProviderError, credentials.CredentialError, ValueError) as exc:
        found["error"] = str(exc)
    return found


def listing(path=None, state=None):
    """Los proveedores conectados con sus modelos, para el selector."""
    path = Path(path or config.config_path()).resolve()
    values = config.resolve(path, environ={}, load_secrets=False)[0]
    providers = [CLAUDE, "ollama"] + [p for p in CLOUD if connected(values, p)]
    with ThreadPoolExecutor(len(providers)) as pool:
        groups = list(pool.map(lambda p: group(values, p, path), providers))
    return {"ok": True, "grupos": groups, **preferences(state)}


# --- Favoritos y recientes ----------------------------------------------------

def valid(identifier):
    provider, _, model = identifier.partition("/") if isinstance(identifier, str) else ("", "", "")
    return provider in NAMES and re.fullmatch(MODEL, model) is not None


def preferences(state):
    try:
        data = json.loads((Path(state) / "modelos.json").read_text(encoding="utf-8")) if state else {}
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    return {name: [i for i in data.get(name) or [] if valid(i)] for name in ("favoritos", "recientes")}


def toggle_favorite(identifier, state):
    if not valid(identifier):
        raise ValueError("Ese modelo no es válido.")
    data = preferences(state)
    if identifier in data["favoritos"]:
        data["favoritos"].remove(identifier)
    else:
        data["favoritos"] = [identifier, *data["favoritos"]][:FAVORITES]
    atomic_json(Path(state) / "modelos.json", data)
    return data


def used(provider, model, state):
    """Torvis arrancó con este modelo: pasa a ser el más reciente."""
    identifier = f"{provider}/{model}"
    if not valid(identifier):
        return
    data = preferences(state)
    if data["recientes"][:1] == [identifier]:
        return
    data["recientes"] = [identifier, *(i for i in data["recientes"] if i != identifier)][:RECENT]
    atomic_json(Path(state) / "modelos.json", data)


# --- Conectar y desconectar ----------------------------------------------------

def open_terminal(provider, path=None, choice="auto", popen=subprocess.Popen, which=None):
    """Abre una terminal donde el usuario escribe la clave (ask_key)."""
    if provider not in CLOUD or provider in ACCOUNT:
        raise ValueError("Ese servicio no se conecta con una clave.")
    in_terminal(["--conectar-ia", provider], TITLE, path, choice, popen, which)


def in_terminal(arguments, title, path=None, choice="auto", popen=subprocess.Popen, which=None):
    """Abre una terminal con una orden de Torvis que pide una clave."""
    terminal = admin.pick_terminal(choice, **({"which": which} if which else {}))
    command = [sys.executable, "-I", "-m", "torvis", *(["--config", str(path)] if path else []), *arguments]
    if terminal is None:
        raise ValueError("No encontré ninguna terminal. Abre una y escribe: torvis " + " ".join(arguments))
    popen(admin.TERMINALS[terminal](command, title), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
          stderr=subprocess.DEVNULL, **admin.popen_options(terminal))


# Servicios que aceptan una clave pegada (las de cuenta o de menú no).
KEY_SERVICES = ("groq", "mistral", "deepseek", "compatible", "openai", "openrouter", "gemini", "xai", "anthropic")


def save_key(provider, key, path=None, address=None):
    """Prueba la clave con el servicio y, si funciona, la guarda en el llavero.
    Devuelve (ok, motivo si no, número de modelos). No muestra la clave en ningún sitio."""
    if provider not in KEY_SERVICES or provider in ACCOUNT:
        raise ValueError("Ese servicio no se conecta con una clave.")
    path = Path(path or config.config_path()).resolve()
    key, address = (key or "").strip(), (address or "").strip() or None
    if not key and provider in NEEDS_KEY:
        return False, "Escribe una clave.", 0
    try:
        client = Client(provider, "-", address, key or None, timeout=20)
        client.check_key()
        count = len(client.models())
    except (ProviderError, ValueError) as exc:
        return False, f"No funcionó: {exc}", 0
    # Primero la dirección: guardar la clave reescribe el archivo entero.
    if address:
        config.set_value("motor.direccion", address, path)
    if key or provider == "compatible":
        config.set_value(key_setting(provider), key, path, from_stdin=True)
    return True, "", count


def ask_key(provider, path=None, echo=print, reader=input, secret_reader=None, attempts=3):
    """En la terminal: pide la clave sin mostrarla, la prueba y la guarda.
    Devuelve True si el servicio quedó conectado."""
    import getpass
    if provider not in KEY_SERVICES or provider in ACCOUNT:
        raise ValueError("Ese servicio no se conecta con una clave.")
    secret_reader = secret_reader or getpass.getpass
    path = Path(path or config.config_path()).resolve()
    echo(f"\nConectar {NAMES[provider]} con Torvis\n")
    if provider in KEY_PAGES:
        echo(f"Crea una clave en {KEY_PAGES[provider]} y pégala aquí.")
    echo("No se muestra al escribirla y se guarda en el llavero de tu sesión.\n")
    for _ in range(attempts):
        address = None
        if provider == "compatible":
            address = reader("Dirección del servicio (por ejemplo http://127.0.0.1:1234/v1): ").strip()
        key = secret_reader("Clave" + (" (Intro si no usa)" if provider == "compatible" else "") + ": ").strip()
        if not key and provider in NEEDS_KEY:
            echo("No escribiste ninguna clave. No cambié nada.")
            return False
        ok, why, count = save_key(provider, key, path, address)
        if not ok:
            echo(f"\n{why}\n")
            continue
        echo(f"\nListo: {NAMES[provider]} conectado, con {count} modelos. Elige uno en el panel de Torvis.")
        return True
    echo("No cambié nada.")
    return False


def disconnect(provider, path=None):
    """Borra la clave. Si Torvis usaba ese servicio, vuelve a Claude: sin
    clave no podría arrancar."""
    if provider not in CLOUD:
        raise ValueError("Ese servicio no se desconecta.")
    path = Path(path or config.config_path()).resolve()
    values = config.resolve(path, environ={}, load_secrets=False)[0]
    active = values["engine"] == "abierto" and values["engine_provider"] == provider
    if active:
        config.set_value("motor.tipo", CLAUDE, path)
        config.set_value("motor.modelo", "", path)
    if provider == "compatible":
        config.set_value("motor.direccion", "", path)
    if provider not in PROGRAMS:   # su sesión no es una clave (logout de cada uno)
        config.set_value(key_setting(provider), "", path, from_stdin=True)
    return active
