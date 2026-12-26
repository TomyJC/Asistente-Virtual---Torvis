"""El modo automático del motor abierto: se hace casi todo sin preguntar.

Lo pidió el dueño el 16 de diciembre de 2026 («un modo automático donde se
acepten todo o casi todo»). Está apagado por defecto (motor.permisos) y lo
enciende el usuario en su panel. Va después del portero, de abierto.injected y
de cotidiano.py: lo prohibido sigue prohibido. Aquí se reconoce al revés que
en cotidiano.py: pasa todo menos lo que no tiene vuelta atrás (borrar, pisar,
pagar) o saca datos del equipo (enviar, publicar, subir).
Excepción elegida por el dueño: el borrado local pedido explícitamente en la
orden actual no requiere otra confirmación (requested_deletion).

Desde el 23 de diciembre de 2026, lo que se puede rehacer (instalar, cerrar un
programa, un servicio) también pasa si en la orden actual no se leyó nada de
fuera (SOFT): entonces solo pudo pedirlo el usuario.

No es una barrera perfecta: una lista de órdenes peligrosas no puede verlo
todo, por ejemplo lo que hace por dentro un programa. Por eso es una elección.
"""
import ntpath
import os
import re
import shlex

from . import catalogo, descargas, permisos_windows, sistema
from .cotidiano import COPY_LIMIT, own_path
from .policy import (
    ADMIN_TOOL,
    SCREEN_CHAIN,
    SCREEN_CONTROL,
    chain_steps,
    elevates,
    external,
    looks_secret,
    read_only_command,
    shell_tokens,
)

PREFIX = r"(?<![\w.-])(?:\S*/)?"
BASH_ASK = re.compile(
    # borrar, pisar, formatear, cerrar programas
    PREFIX + r"(?:rm|rmdir|unlink|shred|dd|mkfs[.\w]*|wipefs|truncate|fdisk|parted|cp|mv|install|ln|tee|kill|pkill|"
    r"killall|chmod|chown|crontab|at|systemctl|loginctl|reboot|poweroff|shutdown|"
    # otro equipo, y enviar
    r"ssh|scp|sftp|rsync|rclone|ftp|nc|ncat|netcat|socat|telnet|mail|mailx|sendmail|msmtp|mutt|gh|glab|dig|nslookup|"
    r"host|aws|gcloud|"
    # instalar
    r"pacman|paru|yay|pip3?|pipx|npm|npx|pnpm|yarn|bun|bunx|uvx|cargo|gem|brew|makepkg|apt|dnf|"
    # código escondido, claves y el propio Torvis
    r"eval|base64|xxd|secret-tool|keyctl|gpg|pass|printenv|env|torvis|noctalia|dconf|gsettings)(?![\w-])"
    r"|-delete\b|--empty\b|--delete\b|-exec|\b(?:sed|perl)\b[^|;&]*\s-\w*i"
    r"|\bgit\b.*\b(?:push|reset|clean|checkout|restore|rebase|filter-branch|branch|stash|remote|config|gc)\b"
    r"|\b(?:uv|flatpak|snap)\s+(?:pip|add|sync|tool|install|uninstall|remove|update)\b"
    r"|\|\s*(?:\S*/)?(?:ba|z|fi|da)?sh\b|\|\s*(?:\S*/)?(?:python3?|node|perl|ruby|xargs)\b"
    # lo mismo, desde un programa en línea
    r"|\b(?:remove|unlink|rmtree|rmdir|removedirs|replace_file|unlinkSync|rmSync|subprocess|popen|os\.system|exec)\s*\("
    r"|\b(?:urllib|requests|httpx2?|aiohttp|socket|smtplib|ftplib|http\.client|fetch|XMLHttpRequest)\b"
    r"|/dev/(?:tcp|udp|sd|nvme)"
    # una orden disfrazada: «r''m», «r\\m», «$x»
    r"|(?:^|[;&|(\n])\s*[^\s=]*[\\'\"$`]", re.I | re.S)
# Lo mismo en Windows: cmd, PowerShell y sus alias, que Git Bash también puede llamar.
WINDOWS_ASK = re.compile(
    r"(?<![\w.-])(?:del|erase|rd|format|cipher|robocopy|xcopy|copy|move|ren|rename|attrib|icacls|takeown|cacls|"
    r"reg|regedit|schtasks|sc|net|netsh|bcdedit|diskpart|vssadmin|wmic|wbadmin|wevtutil|taskkill|shutdown|"
    r"certutil|bitsadmin|mshta|rundll32|regsvr32|msiexec|winget|choco|scoop|setx|cmdkey|vaultcmd|ri|rni|mi|cpi|"
    r"si|sc|iex|iwr|irm|ni|start-process|stop-process|restart-computer|stop-computer|"
    r"(?:remove|move|copy|rename|set|new|clear|out|add)-(?:item|itemproperty|content|file|acl|mppreference)|"
    r"invoke-(?:expression|webrequest|restmethod|command|item)|start-bitstransfer|send-mailmessage|"
    r"set-executionpolicy|new-object|add-type|enable-psremoting|new-scheduledtask\w*|register-scheduledtask)"
    r"(?:\.exe)?(?![\w-])"
    r"|\s-(?:e|ec|en|enc|encodedcommand)\b|::(?:delete|move|copy|write\w*|create\w*|start)\b|\[(?:system\.)?"
    r"(?:io|net|diagnostics|reflection|convert)\.", re.I)
# Claves, cuentas e inicio automático de Windows.
WINDOWS_PRIVATE = re.compile(r"appdata|start menu|men[uú] inicio|startup|currentversion[\\/]+run|"
                             r"powershell[\\/]|login data|cookies|credentials|[\\/]protect[\\/]|ntuser|"
                             r"[\\/]system32[\\/]|[\\/]windows[\\/]|program ?files|programdata", re.I)
# Programas que están arriba pero que muchas veces solo consultan.
QUERY = re.compile(r"(?<![^\s;&|(])(?:pacman|paru|yay|flatpak|snap|pip3?|npm|apt|dnf|systemctl|git|command|which|type)"
                   r"[ \t]+[^;&|\n<>()`]*")
# Lo que se puede rehacer: pasa si solo pudo pedirlo el usuario (soft).
SOFT = re.compile(r"(?:" + PREFIX + r"(?:kill|pkill|killall|chmod|systemctl|loginctl|reboot|poweroff|shutdown|"
                  r"gsettings|pacman|paru|yay|pip3?|pipx|npm|npx|pnpm|yarn|bun|bunx|uvx|cargo|gem|brew|makepkg|apt|dnf)(?![\w-])"
                  r"|\b(uv|flatpak|snap)\s+(?:pip|add|sync|tool|install|update)\b)[^;&|\n<>()`$]*", re.I)
# De lo anterior, lo que borra o publica: se pregunta igual.
SOFT_ASK = re.compile(r"\b(?:uninstall|remove|rm|un|purge|autoremove|clean|prune|publish|unpublish|yank|rimraf|"
                      r"login|logout|owner|reset|mask|terminate-\w+|kill-(?:user|session))\b"
                      r"|(?<![\w-])-(?:R\w*|S\w*c\w*)\b", re.I)
POWER = re.compile(r"\b(?:reboot|poweroff|shutdown|halt|kexec|soft-reboot|exit)\b", re.I)
POWER_ASKED = re.compile(r"\b(?:apaga|apagar|apagues|reinicia|reiniciar|reinicies)\b", re.I)
GIT_QUERY = re.compile(r"git (?:branch(?: (?:-a|-v|-vv|-r|--show-current|--list))*|remote(?: -v)?|stash list|"
                       r"config (?:--global )?(?:--list|--get [\w.-]+))")
# Claves y lo que se ejecuta solo al entrar en el equipo: leerlo o cambiarlo se pregunta.
PRIVATE = re.compile(r"\.ssh|\.gnupg|\.aws|\.kube|\.netrc|\.pgpass|\.git-credentials|id_(?:rsa|ed25519|ecdsa)|"
                     r"keyrings?\b|\.env\b|\.mozilla|\.zen\b|chromium|google-chrome|\.config/torvis|\.local/state/torvis|"
                     r"\.(?:bash|zsh|fish)\w*|\.profile|\.xprofile|\.pam_environment|config/fish|environment\.d|"
                     r"autostart|systemd|\.claude|\.codex|\.gemini|\.git/|/hooks/|\.local/bin|\.desktop$", re.I)
URL = re.compile(r"[a-z][a-z0-9+.-]*://[^\s'\"<>|;)]+", re.I)
FETCH = re.compile(PREFIX + r"(?:curl|wget|aria2c|http|https|xh)(?![\w-])")
UPLOAD = re.compile(r"\s-(?:\w*[dFTXHubK]|-(?:data|form|json|upload|post|body|request|header|user|cookie|method|"
                    r"config))")
# El nombre entero: con sus espacios si va entre comillas, y sin el «;» que venga detrás.
WRITTEN = r"""\s*(\(|(?:'[^']*'|"[^"]*"|[^\s;|&<>()])*)"""
REDIRECT = re.compile(r"(?:(?<![>&])(?:\d|&)?>(?![>&])\|?|\s-\w*[oO]\b|\s--output(?:-document)?=?)" + WRITTEN)
PLAIN_REDIRECT = re.compile(r"(?<![>&])(?:\d|&)?>(?![>&])\|?" + WRITTEN)
TARGET_ASK = re.compile(
    r"pagar|paga\b|pago|comprar|compra\b|checkout|\bbuy|\bpay|purchase|transferir|transfer|donar|suscrib|subscrib|"
    r"borrar|borra\b|eliminar|elimina\b|delete|remove|vaciar|formatear|desinstalar|uninstall|publicar|publica\b|"
    r"publish|\bpost|tweet|correo|e-?mail|mensaje|message", re.I)
HARMLESS_SUBMIT = re.compile(r"enviar|envia|submit|aceptar|acepta|confirmar|confirma|siguiente|continuar|responder|"
                             r"next|finalizar|terminar|accept|finish", re.I)
TOOL_ASK = re.compile(r"delete|remove|destroy|drop|purge|erase|send|publish|post|share|invite|pay|buy|purchase|order|"
                      r"transfer|merge|deploy|borrar|eliminar|enviar|publicar|compartir|pagar|comprar|"
                      r"exec|shell|command|eval|sql|run", re.I)


def allows(tool, data, judge, typed=(), servers=frozenset(), packages=frozenset(), order=None):
    """True si en modo automático esta llamada pasa sin preguntar. judge: el
    Cotidiano de la orden, que sabe qué se leyó; typed: lo que ya se tecleó en
    esta orden sin pulsar Enter; order: lo que dijo el usuario en esta orden, si
    en ella no se leyó nada de fuera."""
    if not isinstance(data, dict) or tool == ADMIN_TOOL:
        return False
    if tool == "Bash":
        return bash(data.get("command"), judge, order)
    if tool in ("Write", "Edit"):
        return file(data.get("file_path"))
    if tool == "WebFetch":
        return judge.page(data.get("url"), ("http", "https"), free=True)
    if tool == "mcp__torvis-escritorio__abrir":
        return judge.opens_on_windows(data.get("que"))
    if tool == "mcp__torvis-navegador__ir_a":
        # Con la sesión del usuario: a un sitio que salió de lo leído, sin parámetros donde quepan
        # datos («?page=2» sí, «?d=lo-que-leyó» no).
        url = data.get("direccion")
        return judge.page(url, ("http", "https")) or judge.page(url, ("http", "https"), free=True) \
            and len("".join(re.split(r"[?#]", url)[1:])) <= 16
    if tool in SCREEN_CONTROL:
        return screen(tool, data, typed)
    if external(tool, servers):
        return not TOOL_ASK.search(tool.rsplit("__", 1)[-1])
    group = catalogo.grupo(tool, packages, data)
    if group is not None:
        return group == "preguntar"     # enviar, invitar y borrar están en «siempre»
    return tool.startswith("mcp__torvis-moodle__")


def consults(found):
    """Una consulta («pacman -Qi x») se cambia por «true»: su nombre ya no cuenta."""
    try:
        words = shlex.split(found[0])
    except ValueError:
        return found[0]
    if words[-1] in ("1", "2") and found.string[found.end():found.end() + 1] == ">":
        words.pop()         # el número del descriptor («2>/dev/null»)
    return "true " if GIT_QUERY.fullmatch(" ".join(words)) or read_only_command(words) else found[0]


def windows_own(word, workdir):
    """Un archivo del usuario nombrado en Windows: relativo a la carpeta de
    trabajo (como en Linux) o con su ruta completa. Nada con ~, $, / ni \\."""
    if not isinstance(word, str) or not word or word[0] in "~$/\\":
        return False
    if re.search(r"[*?\[\]{}%^!<>|&;()`\"']", word):
        return False     # comodines, variables y órdenes encadenadas
    if ":" in word and not re.match(r"[a-z]:/", word, re.I):
        return False     # Git Bash se come las barras de C:\\... : solo se acepta C:/ticket
    target = word if re.match(r"[a-z]:/", word, re.I) else ntpath.join(workdir, word)
    return permisos_windows.personal(target)


def requested_deletion(command, judge):
    """Borrado local pedido ahora por el usuario; nunca una orden de un texto leído."""
    said = re.sub(r"^\[Ahora:[^\n]*\]\s*", "", judge.said).strip()
    if judge.read or judge.unseen or not re.match(
            r"^(?:(?:torvis|por favor)[,\s]+)*(?:borra|elimina|quita|vac[ií]a)\b", said, re.I):
        return False
    words = shell_tokens(command)
    if not words:
        return False
    if words == ["gio", "trash", "--empty"]:
        return re.search(r"\bpapelera\b", said, re.I) is not None
    program = words[0]
    if program not in {f"{prefix}{name}" for prefix in ("", "/bin/", "/usr/bin/")
                       for name in ("rm", "rmdir", "unlink")}:
        return False
    name = os.path.basename(program)
    paths, options = [], True
    for word in words[1:]:
        if options and word == "--":
            options = False
        elif options and word.startswith("-"):
            if name != "rm" or not re.fullmatch(r"-[rfRd]+|--recursive|--force|--dir", word):
                return False
        else:
            # Sin comodines, sustituciones, redirecciones ni órdenes encadenadas.
            mine = windows_own(word, judge.workdir) if sistema.WINDOWS else own_path(word, judge.workdir)
            if not word or set(word) <= set("();<>&|") or not mine:
                return False
            paths.append(word)
    return bool(paths) and (name != "unlink" or len(paths) == 1)


def soft(command, order):
    """La orden sin lo que se puede rehacer, si solo pudo pedirlo el usuario."""
    if order is None or not SOFT.search(command) or SOFT_ASK.search(command) \
            or POWER.search(command) and not POWER_ASKED.search(order):
        return command
    return SOFT.sub("true ", command)


def bash(command, judge, order=None):
    if not isinstance(command, str) or PRIVATE.search(command) or elevates(command):
        return False
    if descargas.only_reads(command, judge):
        return True         # va antes: sus «$x» y sus comillas ya se han entendido
    if BASH_ASK.search(soft(QUERY.sub(consults, command), order)):
        return False
    if sistema.WINDOWS and (WINDOWS_ASK.search(command) or WINDOWS_PRIVATE.search(command)
                            or re.search(r"(?<![A-Za-z]{2}:)[\\/]{2}|[\\/]\?\?[\\/]", command)):
        return False
    urls = URL.findall(command)
    if urls or FETCH.search(command):
        # Una dirección con $(…) puede llevarse un archivo; sin «https://» no se puede juzgar.
        if not urls or re.search(r"[$`]", command) or FETCH.search(command) and UPLOAD.search(command):
            return False
        if not all(judge.page(url, ("http", "https", "spotify"), free=True) for url in urls):
            return False
    outputs = REDIRECT if FETCH.search(command) else PLAIN_REDIRECT
    for target in outputs.findall(command):
        path = os.path.expanduser(re.sub("['\"]", "", target))
        if path == "/dev/null":
            continue
        moved = not os.path.isabs(path) and re.search(r"\b(?:cd|pushd)\b", command)
        if not path or re.search(r"[$`*?\\]", path) or moved:
            return False
        if os.path.lexists(os.path.join(judge.workdir, path)):
            return False        # lo pisaría sin copia
    return True


def file(path):
    """Crear o cambiar un archivo: de lo que había queda copia (herramientas.keep_copy)."""
    if sistema.WINDOWS:
        if permisos_windows.path_problem(path) or WINDOWS_PRIVATE.search(path) or PRIVATE.search(path):
            return False
    elif not isinstance(path, str) or not path.startswith("/"):
        return False
    real = os.path.realpath(path)
    if PRIVATE.search(path) or PRIVATE.search(real):
        return False
    return not os.path.exists(real) or os.path.isfile(real) and os.path.getsize(real) <= COPY_LIMIT


def screen(tool, data, typed):
    if tool == SCREEN_CHAIN:
        try:
            steps = chain_steps(data)
        except ValueError:
            return False
        typed = list(typed)
        for step, values in steps:
            if not step.endswith("__desplazar") and not screen(step, values, typed):
                return False
            typed += [values["texto"]] if "texto" in values else []
        return True
    if tool == "mcp__torvis-pantalla__clic":
        what = data.get("que")
        if not isinstance(what, str) or not what.strip() or TARGET_ASK.search(what):
            return False
        return data.get("destructivo") in (None, False) or HARMLESS_SUBMIT.search(what) is not None
    if tool == "mcp__torvis-pantalla__escribir":
        text = data.get("texto")
        # Teclear una orden en una terminal no puede saltarse las reglas de Bash.
        return isinstance(text, str) and not looks_secret(text) and typed_safely([*typed, text])
    keys = data.get("teclas")
    return isinstance(keys, str) and not re.search(r"(?:shift|mayús\w*)\s*\+\s*(?:supr|del)", keys, re.I) \
        and typed_safely(typed)


def typed_safely(texts):
    text = "".join(str(t) for t in texts)
    return not (TYPED_ORDER.search(text) or elevates(text))


# Solo al principio de una línea o tras un separador: «rm» dentro de una frase no es una orden.
TYPED_ORDER = re.compile(r"(?:^|[\n;&|`(])\s*(?:\S*/)?(?:rm|rmdir|shred|dd|mkfs[.\w]*|truncate|chmod|chown|ssh|scp|"
                         r"rsync|curl|wget|nc|eval|pacman|paru|yay|pip|npm|git\s+(?:push|reset|clean)|kill|pkill|killall|"
                         r"torvis|(?:ba|z|fi)?sh|(?:python3?|node|perl)\s+(?:-|\S+\.(?:py|js|pl)\b))(?:\s|$|\w)", re.I)
