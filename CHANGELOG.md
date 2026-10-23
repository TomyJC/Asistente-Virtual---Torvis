# Registro de cambios

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).

## [No publicado]

### Añadido

- Repositorio git, con `.gitignore` para el entorno virtual, los caches de
  Python y los modelos de voz `.onnx`.
- `pyproject.toml` con las dependencias fijadas a las versiones verificadas
  contra el entorno en funcionamiento, y el runtime CUDA como extra `cuda`.
- `README.md` y este registro de cambios, en sustitución de `LEEME_V2.txt`.

### Corregido

- `atomic_json` dejaba de funcionar de forma permanente si quedaba un archivo
  `.tmp` huérfano de un cierre abrupto: `O_EXCL` hacía fallar toda escritura
  posterior a esa ruta. Afectaba a `session.json` y a `ultima-operacion.json`,
  que tienen nombre fijo, de modo que una interrupción a destiempo rompía la
  continuidad de sesión y las autorizaciones excepcionales hasta borrar el
  archivo a mano.
- El modo manual pasaba `--permission-mode default`, un alias heredado que ya
  no figura entre los valores documentados. Ahora pasa `manual`.
- La detección de «modo automático no disponible» dependía de buscar palabras
  en inglés dentro del texto de error de un proceso externo.
- `ultimo-error.txt` guardaba solo el mensaje de la excepción. Ahora guarda la
  traza completa, que es para lo que sirve el archivo.

### Eliminado

- `LEEME_V2.txt`, cuyo contenido pasa a `README.md` y a este registro.

## [2.1.0]

### Cambiado

- El modo normal usa la evaluación automática de permisos de Claude Code y deja
  de pedir confirmación para cada comando o modificación.
- Se ocultan por defecto los pasos, los comandos y los tiempos. Torvis responde
  con el resultado («Ya abrí el navegador») sin narrar el detalle técnico.
- Sonnet pasa a ser el modelo predeterminado, por su compatibilidad con el modo
  automático.
- Se conserva la sesión existente y su contexto entre reinicios.

### Añadido

- Autorización excepcional hablada cuando Claude exige confirmación: «¿Lo hago?».
  Acepta «sí», «no», «adelante», «hazlo», «confirmo» y «cancelar»; el silencio y
  las respuestas ambiguas no autorizan.
- Opciones `--verbose`, `--manual` y `--text-approvals`.

[No publicado]: #no-publicado
[2.1.0]: #210
