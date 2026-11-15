"""Credenciales en Secret Service, nunca en un backend de archivos: la clave
de Azure y los tokens de los conectores externos."""
import re
from pathlib import Path

SERVICE = "torvis.azure"
# Los tokens de los conectores van en su propio servicio, cada uno con el
# nombre que le da el usuario en [conectores.<n>].secretos.
CONNECTOR_SERVICE = "torvis.conector"
SECRET_NAME = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}")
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


# --- Tokens de conectores externos --------------------------------------------

def secret_name(name):
    if not isinstance(name, str) or not SECRET_NAME.fullmatch(name):
        raise CredentialError("El nombre de un secreto va en minúsculas, con números, puntos, "
                              "guiones o guiones bajos (por ejemplo, github).")
    return name


def read_secret(name):
    name = secret_name(name)
    try:
        value = backend().get_password(CONNECTOR_SERVICE, name)
    except Exception:
        raise CredentialError("No se pudo abrir el llavero. Desbloquea el llavero de tu sesión "
                              "y vuelve a intentarlo.") from None
    if not value:
        raise CredentialError(f"El secreto «{name}» no está en el llavero. Guárdalo con "
                              f"«torvis --guardar-secreto {name}».")
    return value


def save_secret(name, value):
    name = secret_name(name)
    if not value:
        raise CredentialError("El secreto está vacío.")
    try:
        store = backend()
        store.set_password(CONNECTOR_SERVICE, name, value)
        verified = store.get_password(CONNECTOR_SERVICE, name)
    except Exception:
        raise CredentialError(f"No se pudo guardar «{name}» en el llavero.") from None
    if verified != value:
        raise CredentialError(f"No se pudo verificar «{name}» en el llavero.")


def delete_secret(name):
    name = secret_name(name)
    try:
        store = backend()
        if store.get_password(CONNECTOR_SERVICE, name) is not None:
            store.delete_password(CONNECTOR_SERVICE, name)
        if store.get_password(CONNECTOR_SERVICE, name) is not None:
            raise ValueError
    except Exception:
        raise CredentialError(f"No se pudo retirar «{name}» del llavero.") from None
