"""Credenciales de Azure en Secret Service, nunca en un backend de archivos."""
from pathlib import Path

SERVICE = "torvis.azure"
REFERENCE = "@keyring"


class CredentialError(ValueError):
    """Fallo del llavero que se puede mostrar sin revelar datos privados."""


def backend():
    # Elegir explícitamente Secret Service: no aceptar backends alternativos
    # que puedan escribir secretos sin cifrar en archivos.
    from keyring.backends.SecretService import Keyring
    return Keyring()


def account(path):
    """Cada archivo de configuración tiene su propia entrada en el llavero."""
    return str(Path(path).resolve())


def read(path):
    try:
        value = backend().get_password(SERVICE, account(path))
    except Exception:
        raise CredentialError("No se pudo abrir el llavero de Azure. Desbloquea el llavero "
                              "de tu sesión y vuelve a intentarlo.") from None
    if not value:
        raise CredentialError("La clave de Azure no está en el llavero. Guárdala de nuevo "
                              "con --set azure.key -.")
    return value


def save(path, value):
    try:
        store = backend()
        store.set_password(SERVICE, account(path), value)
        verified = store.get_password(SERVICE, account(path))
    except Exception:
        raise CredentialError("No se pudo guardar la clave de Azure en el llavero. "
                              "La configuración no se ha modificado.") from None
    if verified != value:
        raise CredentialError("No se pudo verificar la clave guardada en el llavero. "
                              "La configuración no se ha modificado.")


def delete(path):
    try:
        store = backend()
        if store.get_password(SERVICE, account(path)) is not None:
            store.delete_password(SERVICE, account(path))
        if store.get_password(SERVICE, account(path)) is not None:
            raise ValueError
    except Exception:
        raise CredentialError("No se pudo retirar la clave de Azure del llavero. "
                              "La configuración no se ha modificado.") from None

