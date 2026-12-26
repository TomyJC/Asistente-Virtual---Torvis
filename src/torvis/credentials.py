"""Claves de los servicios de voz y de las IA en la nube en el llavero del sistema
(Secret Service en Linux, el Administrador de credenciales en Windows), nunca en un
backend de archivos."""
import functools
import secrets
from pathlib import Path

from . import sistema

SERVICE = "torvis.azure"
REFERENCE = "@keyring"
# Cada clave secreta de config.SETTINGS: su entrada del llavero, su nombre y
# su ajuste. Azure conserva su servicio de siempre.
SECRETS = {
    "azure_key": (SERVICE, "Azure", "azure.key"),
    "elevenlabs_key": ("torvis.elevenlabs", "ElevenLabs", "elevenlabs.key"),
    # Una por servicio: la clave de uno nunca va a otro.
    "engine_key_chatgpt": ("torvis.motor.chatgpt", "ChatGPT", "motor.clave_chatgpt"),
    "engine_key_openrouter": ("torvis.motor.openrouter", "OpenRouter", "motor.clave_openrouter"),
    "engine_key_groq": ("torvis.motor.groq", "Groq", "motor.clave_groq"),
    "engine_key_openai": ("torvis.motor.openai", "OpenAI", "motor.clave_openai"),
    "engine_key_anthropic": ("torvis.motor.anthropic", "Claude (API)", "motor.clave_anthropic"),
    "engine_key_gemini": ("torvis.motor.gemini", "Google Gemini", "motor.clave_gemini"),
    "engine_key_mistral": ("torvis.motor.mistral", "Mistral", "motor.clave_mistral"),
    "engine_key_deepseek": ("torvis.motor.deepseek", "DeepSeek", "motor.clave_deepseek"),
    "engine_key_xai": ("torvis.motor.xai", "xAI", "motor.clave_xai"),
    "engine_key_compatible": ("torvis.motor.compatible", "tu servicio", "motor.clave_compatible"),
    "engine_key_tavily": ("torvis.busqueda.tavily", "Tavily", "busqueda.clave_tavily"),
}


class CredentialError(ValueError):
    """Fallo del llavero que se puede mostrar sin revelar datos privados."""


# Windows no guarda más de 2560 bytes por entrada, dos por letra: no caben la sesión de
# Google con permiso para enviar ni otras con tokens largos.
CHUNK = 1200
PARTS = "torvis-partes:"


def splitting(base):
    """El llavero base, que parte en varias entradas lo que no cabe en una. La principal
    dice cuáles son y se escribe la última: nunca se lee una mezcla de dos sesiones."""
    class Splitting(base):
        def _parts(self, service, username):
            head = super().get_password(service, username) or ""
            if not head.startswith(PARTS):
                return []
            mark, count = head[len(PARTS):].split(":")
            return [f"{username}#{mark}#{n}" for n in range(int(count))]

        def _forget(self, service, names):
            for name in names:
                if super().get_password(service, name) is not None:
                    super().delete_password(service, name)

        def get_password(self, service, username):
            for _ in range(3):      # otro proceso puede estar guardando una nueva
                names = self._parts(service, username)
                if not names:
                    return super().get_password(service, username)
                values = [super(Splitting, self).get_password(service, name) for name in names]
                if None not in values:
                    return "".join(values)
            return None

        def set_password(self, service, username, password):
            old, size = self._parts(service, username), CHUNK if password.isascii() else CHUNK // 2
            if len(password) <= size:
                super().set_password(service, username, password)
            else:
                mark, pieces = secrets.token_hex(4), range(0, len(password), size)
                for n, start in enumerate(pieces):
                    super().set_password(service, f"{username}#{mark}#{n}", password[start:start + size])
                super().set_password(service, username, f"{PARTS}{mark}:{len(pieces)}")
            self._forget(service, old)

        def delete_password(self, service, username):
            old = self._parts(service, username)
            super().delete_password(service, username)
            self._forget(service, old)
    return Splitting


@functools.cache
def windows_vault():
    from keyring.backends.Windows import WinVaultKeyring
    return splitting(WinVaultKeyring)()


def keyring_module():
    """El módulo keyring, que en Windows también guarda lo que no cabe en una entrada."""
    import keyring
    if sistema.WINDOWS and keyring.get_keyring() is not windows_vault():
        keyring.set_keyring(windows_vault())
    return keyring


def backend():
    # Elegir explícitamente el llavero del sistema: no aceptar backends alternativos
    # que puedan escribir secretos sin cifrar en archivos. En Windows, el Administrador
    # de credenciales (cifrado con la cuenta del usuario); en Linux, Secret Service.
    if sistema.WINDOWS:
        return windows_vault()
    from keyring.backends.SecretService import Keyring
    return Keyring()


def account(path):
    """Cada archivo de configuración tiene su propia entrada en el llavero."""
    return str(Path(path).resolve())


def read(path, dest="azure_key"):
    service, name, key = SECRETS[dest]
    try:
        value = backend().get_password(service, account(path))
    except Exception:
        raise CredentialError(f"No se pudo abrir el llavero para la clave de {name}. Desbloquea "
                              "el llavero de tu sesión y vuelve a intentarlo.") from None
    if not value:
        raise CredentialError(f"La clave de {name} no está en el llavero. Guárdala de nuevo "
                              f"con --set {key} -.")
    return value


def save(path, value, dest="azure_key"):
    service, name, _ = SECRETS[dest]
    try:
        store = backend()
        store.set_password(service, account(path), value)
        verified = store.get_password(service, account(path))
    except Exception:
        raise CredentialError(f"No se pudo guardar la clave de {name} en el llavero. "
                              "La configuración no se ha modificado.") from None
    if verified != value:
        raise CredentialError("No se pudo verificar la clave guardada en el llavero. "
                              "La configuración no se ha modificado.")


def delete(path, dest="azure_key"):
    service, name, _ = SECRETS[dest]
    try:
        store = backend()
        if store.get_password(service, account(path)) is not None:
            store.delete_password(service, account(path))
        if store.get_password(service, account(path)) is not None:
            raise ValueError
    except Exception:
        raise CredentialError(f"No se pudo retirar la clave de {name} del llavero. "
                              "La configuración no se ha modificado.") from None

