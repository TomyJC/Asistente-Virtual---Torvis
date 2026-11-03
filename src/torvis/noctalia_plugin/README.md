# Torvis para Noctalia

El frontend de [Torvis](../../../README.md) en tu barra de Noctalia 5:

- **Widget** con el estado: escuchando, pensando, hablando, en pausa, o pidiendo
  autorización. Clic: abre el panel. Clic derecho: pausa o reanuda la escucha.
- **Panel → Conversación**: lo que entendió de tu voz y lo que va respondiendo,
  la autorización pendiente con botones **Sí / No**, y el historial.
- **Panel → Ajustes**: nombre, navegador, motor y voz, velocidad, tono,
  transcripción y si se guarda el historial. Se escriben en `config.toml`
  conservando tus comentarios; la clave de Azure se cambia a mano en el archivo.

## Instalación

```sh
torvis --install-noctalia
noctalia msg plugins enable tomyjc/torvis
```

Después añade el widget **Torvis** a la barra desde los ajustes de Noctalia.

## Seguridad

Aprobar con clic solo funciona desde este panel: Torvis rechaza la aprobación si
el proceso que la envía no desciende de Noctalia o si desciende del proceso de
Claude, para que Claude no pueda aprobarse a sí mismo. El plugin no ofrece la
aprobación por `noctalia msg plugin`.
