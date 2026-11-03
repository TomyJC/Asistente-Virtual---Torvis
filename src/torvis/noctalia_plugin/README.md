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
