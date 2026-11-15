"""Gestión de los conectores externos desde el panel: importar el JSON que trae
el README de un servidor MCP, activarlos, apagarlos, quitarlos y consultar su
estado.

Edita config.toml por secciones ([conectores.<nombre>]) sin tocar el resto del
archivo, y valida el resultado completo antes de escribirlo.

Los tokens nunca se guardan desde aquí. Si el JSON trae una variable que
parece un token (…TOKEN, …KEY, …SECRET…), su valor se descarta y la variable
pasa a «secretos», para que el usuario la guarde en el llavero con
«torvis --guardar-secreto».
"""
import json
import re
from pathlib import Path

from . import config, credentials, policy

SECRET_VARIABLE = re.compile(r"(TOKEN|KEY|SECRET|PASSWORD|PASSWD|PASS|PAT|AUTH|CREDENTIAL|COOKIE|SESSION)",
                             re.IGNORECASE)
HEADER = re.compile(r"^\s*\[")
# El JSON llega del portapapeles: un límite generoso evita leer cualquier cosa.
MAX_TEXT = 64 * 1024


def is_secret(variable):
    return bool(SECRET_VARIABLE.search(variable))


def connector_name(raw):
    """Un nombre válido a partir del que trae el JSON o del paquete:
    «@modelcontextprotocol/server-github» → «github»."""
    text = str(raw or "").strip().lower().rsplit("/", 1)[-1]
    text = re.sub(r"@[^@]*$", "", text) if not text.startswith("@") else text
    for prefix in ("mcp-server-", "server-", "mcp-"):
        if text.startswith(prefix) and len(text) > len(prefix):
            text = text[len(prefix):]
    for suffix in ("-mcp-server", "-mcp", "-server"):
        if text.endswith(suffix) and len(text) > len(suffix):
            text = text[:-len(suffix)]
    text = re.sub(r"[^a-z0-9-]+", "-", text).strip("-")[:31].strip("-")
    return text or "conector"


def guess_name(spec):
    """El nombre de un servidor que viene sin él: su paquete o su orden."""
    for arg in spec.get("args") or []:
        if isinstance(arg, str) and not arg.startswith("-"):
            return connector_name(arg)
    if spec.get("url"):
        return connector_name(re.sub(r"^https?://", "", str(spec["url"])).split("/")[0].split(".")[0])
    return connector_name(spec.get("command"))


def servers_in(data):
    """Los servidores de cualquiera de los formatos habituales:
    {"mcpServers": {…}}, {"servers": {…}} (VS Code), {"nombre": {…}} o un
    servidor suelto con «command» o «url»."""
    if not isinstance(data, dict):
        raise config.ConfigError("El texto no es un objeto JSON con servidores MCP.")
    for key in ("mcpServers", "servers", "mcp_servers"):
        if isinstance(data.get(key), dict):
            data = data[key]
            break
    else:
        if "command" in data or "url" in data:
            return [(guess_name(data), data)]
    servers = [(name, spec) for name, spec in data.items() if isinstance(spec, dict)]
    if not servers:
        raise config.ConfigError("No encontré ningún servidor MCP en el texto: debe tener «command» o «url».")
    return servers


def convert(raw_name, spec):
    """Un servidor del JSON en el formato de [conectores.*], y las variables
    que pasan a secretos (con su valor descartado)."""
    name = connector_name(raw_name)
    kind = str(spec.get("type") or spec.get("transport") or ("http" if spec.get("url") else "stdio")).lower()
    if kind in ("streamable-http", "streamablehttp"):
        kind = "http"
    if kind == "sse":
        raise config.ConfigError(f"«{name}» usa SSE, que Torvis aún no admite. Busca su versión http.")
    if kind not in ("stdio", "http"):
        raise config.ConfigError(f"«{name}» es de tipo «{kind}», que Torvis no admite.")
    if spec.get("headers"):
        raise config.ConfigError(f"«{name}» necesita cabeceras (normalmente un token), que Torvis aún no admite.")
    if kind == "http":
        return name, {"type": "http", "url": spec.get("url"), "activo": True}, []
    env, secrets, found = {}, {}, []
    raw_env = spec.get("env") or {}
    if not isinstance(raw_env, dict):
        raise config.ConfigError(f"«{name}»: «env» debe ser un objeto.")
    secret_variables = [v for v in raw_env if is_secret(str(v))]
    for variable, value in raw_env.items():
        variable = str(variable)
        if variable in secret_variables:
            secret = name if len(secret_variables) == 1 else \
                f"{name}-{re.sub(r'[^a-z0-9]+', '-', variable.lower()).strip('-')}"[:64]
            secrets[variable] = secret
            found.append({"conector": name, "variable": variable, "nombre": secret})
        else:
            env[variable] = str(value)
    args = spec.get("args") or []
    return name, {"type": "stdio", "command": spec.get("command"), "args": args,
                  "env": env, "secretos": secrets, "activo": True}, found


def block(lines, name):
    """(inicio, fin) de la sección [conectores.<nombre>] en las líneas, o None."""
    header = re.compile(rf"^\s*\[\s*{config.CONNECTORS}\.{re.escape(name)}\s*\]\s*(#.*)?$")
    start = next((i for i, line in enumerate(lines) if header.match(line)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if HEADER.match(lines[i])), len(lines))
    # Los comentarios y líneas en blanco del final pertenecen a lo que sigue.
    while end > start + 1 and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
        end -= 1
    return start, end


def read_lines(path):
    path = Path(path)
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def installed(path):
    return config.read_file(path)[0].get("connectors", {})


def import_text(text, path=None):
    """Añade a config.toml los servidores del JSON. Devuelve los nombres
    añadidos y los tokens que faltan por guardar."""
    path = Path(path or config.config_path())
    if not isinstance(text, str) or not text.strip():
        raise config.ConfigError("Pega el bloque JSON del servidor MCP.")
    if len(text) > MAX_TEXT:
        raise config.ConfigError("El texto es demasiado largo para ser la configuración de un servidor MCP.")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # Muchos README muestran solo «"nombre": { … }», sin las llaves de fuera.
        try:
            data = json.loads("{" + text.strip().rstrip(",") + "}")
        except json.JSONDecodeError:
            raise config.ConfigError("No es JSON válido. Copia el bloque completo, con sus llaves.") from None
    current = installed(path)
    taken = set(current)
    added, secrets = {}, []
    for raw_name, spec in servers_in(data):
        name, item, found = convert(raw_name, spec)
        base, n = name, 2
        while name in taken:
            name = f"{base[:28]}-{n}"
            n += 1
        if name != base:
            for entry in found:
                entry["conector"] = name
        taken.add(name)
        added[name] = item
        secrets += found
    # Validar los nuevos con las mismas reglas que el archivo.
    checked = config.check_connectors(added, "el texto pegado")
    lines = read_lines(path)
    while lines and not lines[-1].strip():
        lines.pop()
    lines += config.connector_lines(checked)
    config.write_checked(path, "\n".join(lines).lstrip("\n") + "\n")
    return {"added": list(checked), "secrets": secrets}


def set_active(name, active, path=None):
    path = Path(path or config.config_path())
    lines = read_lines(path)
    span = block(lines, name)
    if span is None:
        raise config.ConfigError(f"No hay ningún conector «{name}».")
    start, end = span
    body = [line for line in lines[start + 1:end] if not re.match(r"^\s*activo\s*=", line)]
    if not active:
        body.append("activo = false")
    lines[start + 1:end] = body
    config.write_checked(path, "\n".join(lines).rstrip("\n") + "\n")


def remove(name, path=None):
    """Quita la sección y los tokens que ningún otro conector usa."""
    path = Path(path or config.config_path())
    current = installed(path)
    lines = read_lines(path)
    span = block(lines, name)
    if span is None or name not in current:
        raise config.ConfigError(f"No hay ningún conector «{name}».")
    start, end = span
    while start > 0 and not lines[start - 1].strip():
        start -= 1
    del lines[start:end]
    config.write_checked(path, "\n".join(lines).rstrip("\n") + "\n")
    used = {s for other, spec in current.items() if other != name for s in spec.get("secretos", {}).values()}
    for secret in set(current[name].get("secretos", {}).values()) - used:
        try:
            credentials.delete_secret(secret)
        except credentials.CredentialError:
            pass   # el llavero puede estar bloqueado; el token huérfano no se usa


def status(connectors):
    """Lo que el panel puede mostrar de cada conector. De los tokens, solo si
    están guardados; nunca su valor. Sin llavero, «guardado» es None."""
    out = []
    for name, spec in connectors.items():
        if spec["type"] == "http":
            detail = spec["url"]
        else:
            detail = " ".join([spec["command"], *spec["args"]])
        secrets = []
        for variable, secret in spec.get("secretos", {}).items():
            try:
                saved = credentials.backend().get_password(credentials.CONNECTOR_SERVICE, secret) is not None
            except Exception:
                saved = None
            secrets.append({"variable": variable, "nombre": secret, "guardado": saved})
        out.append({"nombre": name, "tipo": spec["type"], "activo": spec["activo"],
                    "detalle": detail[:200], "secretos": secrets})
    return out


def valid_name(name):
    if not isinstance(name, str) or not policy.CONNECTOR_NAME.fullmatch(name):
        raise config.ConfigError("Nombre de conector no válido.")
    return name
