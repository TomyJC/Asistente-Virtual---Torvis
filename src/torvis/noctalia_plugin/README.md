# Torvis para Noctalia

El frontend de [Torvis](../../../README.md) en tu barra de Noctalia 5:

- **Widget** con el estado: escuchando, pensando, hablando, en pausa, o pidiendo
  autorización. Clic: abre el panel. Clic derecho: pausa o reanuda la escucha.
- **Panel → Inicio**: arranque y pausa, resumen de las preferencias del archivo,
  accesos a voz, escucha, asistente y correo, y ejemplos para empezar.
- **Panel → Conversación**: orden y respuesta diferenciadas, historial por fecha
  y búsqueda local en las últimas 40 conversaciones. Una autorización permanece
  visible desde cualquier pestaña; su detalle se abre en Conversación.
- **Panel → Ajustes**: Personal, Voz, Escucha, Asistente, Correo y Privacidad.
  Incluye todas las preferencias públicas del núcleo, sin mostrar secretos.
  Indica los cambios pendientes y permite descartarlos. Se guardan en
  `config.toml` conservando comentarios; se aplican al reiniciar Torvis.
  La clave de Azure se configura fuera del panel. Correo permite editar dominios
  y explica cómo conectar/desconectar desde la terminal; no comprueba la sesión.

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
noctalia msg plugins enable tomyjc/torvis
```

El widget no aparece solo: declara la instancia y añádela a una zona de tu barra
(`noctalia msg config-get bar` muestra las actuales):

```sh
noctalia msg config-set widget.torvis.type "'tomyjc/torvis:status'"
noctalia msg config-set bar.default.end "['torvis', 'tray', 'volume']"   # tu lista, con 'torvis' donde lo quieras
```

## Seguridad

Aprobar con clic solo funciona desde este panel: Torvis rechaza la aprobación si
el proceso que la envía no desciende de Noctalia o si desciende del proceso de
Claude, para que Claude no pueda aprobarse a sí mismo. El plugin no ofrece la
aprobación por `noctalia msg plugin`.
