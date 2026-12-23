"""Claves de los servicios de voz y de las IA en la nube en el llavero del sistema
(Secret Service en Linux, el Administrador de credenciales en Windows), nunca en un
backend de archivos."""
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


def backend():
    # Elegir explícitamente el llavero del sistema: no aceptar backends alternativos
    # que puedan escribir secretos sin cifrar en archivos. En Windows, el Administrador
    # de credenciales (cifrado con la cuenta del usuario); en Linux, Secret Service.
    if sistema.WINDOWS:
        from keyring.backends.Windows import WinVaultKeyring
        return WinVaultKeyring()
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

