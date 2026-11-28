# Torvis para Noctalia

El frontend de [Torvis](../../../README.md) para Noctalia 5, API 42 o posterior
(validado en Noctalia 5.5.0). Conserva el núcleo Python y el puente de eventos.

- **Inicio**: robot original completo y animado, estado real, última respuesta,
  medidor del micrófono (nivel frente al umbral; el nombre, en el tooltip), pausa/reanudación y
  controles para iniciar, reiniciar y detener el servicio. Tras el resumen del
  día, la tarjeta **Tu día** (lo que viene y los correos importantes) ocupa el
  lugar de los ejemplos.
- **Conversación**: turno actual, historial por fecha, búsqueda literal, copiar
  mensajes, bloques de código y órdenes, seleccionar parte de una respuesta, un
  campo para escribir órdenes (contestadas en el panel, sin voz) y nueva
  conversación. Esta última espera confirmación del núcleo y solo se puede pedir
  en reposo, con escucha activa; conserva historial y memoria.
- **Ajustes**: Personal, Voz, Escucha, Asistente (modelo, agenda, pantalla,
  resumen del día y terminal para las tareas de administrador), Conectores y
  Privacidad en una navegación lateral. Borrador, validación, cambios
  pendientes, guardar y descartar. Conectores agrupa los servicios por para
  qué sirven, porque Torvis es para estudiar, trabajar o llevar proyectos:
  Cuentas y calendario (Google), Música (Spotify), Estudios (Moodle, con sus
  ajustes) y, cuando los haya, Trabajo y Proyectos; un grupo vacío no se
  muestra. Debajo, los servidores MCP de Claude Code, Codex, Gemini y otras
  herramientas, con un interruptor para usarlos en Torvis; su entorno y sus
  tokens nunca pasan por el panel.
- **Bienvenida**: la primera vez, unos pasos para el micrófono, la voz, la
  huella de voz y las cuentas. Se vuelve a abrir desde Ajustes → Personal.
- **Autorizaciones**: solicitud y decisiones visibles desde cualquier pestaña,
  también en compacto; no se aceptan por IPC.
- **Compacto**: segunda superficie que se ajusta al contenido, con mascota,
  estado y controles esenciales. Accesible desde el botón de contraer; el botón
  de ampliar vuelve al panel completo. Una autorización amplía su altura.

La identidad del panel usa azul oscuro y turquesa, con variante clara. Los campos
siguen el tema nativo del escritorio. Las imágenes originales no se modifican.
Los fotogramas avanzan mientras el panel está abierto; la barra mantiene su
animación independiente. Los cuatro estados normales son En espera, Escuchando,
Pensando y Hablando. La conversación activa es una indicación de Escuchando,
no otro estado. El audio publica el inicio de procesamiento y de reproducción,
y la interfaz consume además `conversation` en los eventos y el snapshot.

Siguen pendientes el diagnóstico completo de GPU, Outlook y la aplicación
independiente de Noctalia. La tarjeta de autorización con el detalle exacto y
una cuenta atrás queda aparcada: en modo auto apenas hay autorizaciones.

Navegador y micrófono ofrecen **Predeterminado del sistema**, opciones detectadas
y **Personalizado**. Voz ofrece modelos locales de Piper, sugerencias de Azure,
deslizadores y una muestra del borrador sin guardar. Whisper presenta perfiles
de calidad. Los detalles técnicos quedan en **Más opciones**. Actualizar la
detección no cambia las preferencias y no abre el micrófono.

La muestra consulta la clave de Azure solo en Python y utiliza una frase fija.
Si falla, muestra el error sin probar otro motor. Las voces sugeridas no implican
una verificación de la cuenta. El resto de la configuración se sigue aplicando
al guardar y reiniciar Torvis.

Esta es la integración con Noctalia, no la futura aplicación multiplataforma.
El panel no ejecuta procesos: solicita acciones a `service.luau`, que consume
las órdenes del núcleo Python.

## Instalación

```sh
torvis --install-noctalia
noctalia msg panel-open tomyjc/torvis:panel
```

El widget no aparece solo: declara la instancia y añádela a una zona de tu barra
(`noctalia msg config-get bar` muestra las actuales):

```sh
noctalia msg config-set widget.torvis.type "'tomyjc/torvis:status'"
noctalia msg config-set bar.default.end "['torvis', 'tray', 'volume']"   # tu lista, con 'torvis' donde lo quieras
```

Para abrir la vista compacta: `noctalia msg panel-open tomyjc/torvis:compact`.
La instalación recarga el plugin; reinicia el asistente desde el panel para cargar
las novedades del núcleo. La instalación no cambia la pausa del micrófono.

## Comprobaciones

```sh
uv run --no-sync ruff check
uv run --no-sync python -m unittest discover
noctalia plugins lint src/torvis/noctalia_plugin
```

Las pruebas incluyen navegación, borradores, validación, fallos, solicitudes de
servicio, autorizaciones, animación, compacto, nueva conversación autenticada,
órdenes escritas, copiar, el catálogo, la bienvenida y la tarjeta Tu día.
Las pruebas con UI simulada no sustituyen las pruebas de audio y cuentas reales.
API contrastada con la [documentación de Noctalia](https://docs.noctalia.dev/noctalia/plugins/development/declarative-ui/)
y comprobada en la instalación local; los tiempos de `onFrameTick` se convierten
a número porque Noctalia 5.4 los entrega como texto.

## Seguridad

Aprobar con clic solo funciona desde este panel: Torvis rechaza la aprobación si
el proceso que la envía no desciende de Noctalia o si desciende del proceso de
Claude, para que Claude no pueda aprobarse a sí mismo. Lo mismo vale para las
órdenes escritas. El plugin no ofrece ninguna de las dos por
`noctalia msg plugin`.
