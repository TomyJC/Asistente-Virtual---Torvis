"""Las pruebas no leen la configuración ni las credenciales reales del usuario."""
import os
import tempfile

os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="torvis-tests-config-")
for _key in [k for k in os.environ if k.startswith("AZURE_SPEECH_")]:
    del os.environ[_key]
