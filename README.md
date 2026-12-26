<div align="center">

<img src="src/torvis/robot/torvis-logo.png" alt="" width="120">

# Torvis

**Asistente de voz en español para tu ordenador, en Linux y Windows.**

Le hablas, hace la tarea en tu equipo y te contesta en voz alta.

[Instalar](#instalación) · [Primeros pasos](#primeros-pasos) · [Manual](docs/README.md) · [Novedades](CHANGELOG.md)

<img src="imagenes/inicio.png" alt="La ventana de Torvis: el robot en espera, lo que tienes hoy y la última respuesta" width="640">

</div>

> **Versión beta (2.2.0-beta.7).** Funciona, pero puede fallar. Si te pasa algo,
> [cuéntalo aquí](https://github.com/TomyJC/Asistente-Virtual---Torvis/issues).

## Qué puedes pedirle

```
«Torvis, abre el navegador.»
«Torvis, crea en Documentos una carpeta llamada Viaje.»
«Torvis, ¿qué tengo que entregar esta semana?»
«Torvis, lee el error que hay en pantalla.»
«Torvis, en segundo plano, ordena las fotos de Descargas por año.»
```

- **Te oye y te habla sin internet.** Whisper entiende lo que dices y Piper contesta, en tu equipo.
- **La IA la eliges tú:** Claude, ChatGPT o Gemini con tu cuenta, otros servicios, o un modelo en tu
  equipo con Ollama.
- **Usa tus cosas:** archivos, aplicaciones, pantalla, navegador, música, correo, calendario y Moodle.
- **Pregunta antes de lo delicado** y enseña exactamente qué va a hacer.

## Instalación

### Windows 10 y 11

1. Descarga el archivo `.exe` de la [última versión](https://github.com/TomyJC/Asistente-Virtual---Torvis/releases/latest).
2. Ábrelo y sigue los pasos. Solo pide permiso si instala Git, que Claude usa para ejecutar órdenes.

Si sale **«Windows protegió su PC»**, pulsa «Más información» → «Ejecutar de todas formas»: el
instalador no lleva una firma de pago.

### Linux

Pega esto en una terminal:

```sh
curl -fsSL https://github.com/TomyJC/Asistente-Virtual---Torvis/releases/latest/download/instalar.sh | sh
```

Sirve para Arch, Debian, Ubuntu, Fedora y derivadas con systemd. Antes de preparar Torvis te enseña lo
que va a hacer y pregunta. Para actualizar, repite la misma línea.

### Qué necesitas

- **Entre 1 y 1,5 GB de descarga** la primera vez, y unos minutos. Con tarjeta NVIDIA, varios más: te
  entiende antes y mejor, pero no es necesaria.
- **Un micrófono,** aunque también puedes escribirle.
- **Una IA:** tu cuenta de Claude, ChatGPT o Gemini, una clave, u Ollama, gratis y en tu equipo.

Otras formas de instalarlo, actualizar y quitarlo: [el manual](docs/README.md#instalación-con-detalle).

## Primeros pasos

Al terminar se abre la bienvenida: eliges la IA y el micrófono, y pruebas a hablarle. Después, empieza
siempre por «Torvis»:

| Para… | Di… |
| --- | --- |
| Pedir algo | «Torvis, baja el volumen» |
| Seguir la conversación | Nada especial: tras contestar te escucha unos segundos más |
| Cortar lo que hace o dice | «Torvis, para» |
| Contestar a un permiso | «Sí» o «no», o el botón |
| Cerrar Torvis (no el equipo) | «Torvis, apágate» |

## Antes de usarlo, conviene saber

<img src="imagenes/permiso.png" alt="Torvis pide autorización para borrar una carpeta y enseña la orden exacta" width="520">

- **Actúa con tus permisos,** no en un entorno aislado. Pregunta antes de enviar, pagar o publicar,
  salvo que tú se lo quites. Todas las reglas, en [Permisos](docs/README.md#permisos).
- **El audio no se graba.** Lo que pides, y lo que lea para hacerlo, va al servicio de IA que elijas;
  con Ollama no sale de tu equipo. Más en [Privacidad](docs/README.md#privacidad).
- **Google, por ahora, casi nadie puede conectarlo** sin crear su propia app, porque la de Torvis está en
  pruebas. Cómo se hace, en [Google](docs/README.md#google).

## Dónde funciona

La voz, la IA, las integraciones y las tareas funcionan igual en todas partes. Lo que cambia:

| | Interfaz | Ver y controlar la pantalla | Atajos de teclado |
| --- | --- | --- | --- |
| **KDE Plasma 6** | Ventana de Torvis | Sí | Los pone Torvis |
| **GNOME 48 o posterior** | Ventana de Torvis | Sí, con su extensión | Los pone Torvis |
| **Niri** | Panel de Noctalia o ventana | Sí | Torvis te da las líneas |
| **Hyprland, Sway** | Ventana de Torvis | No | Torvis te da las líneas |
| **Otros escritorios de Linux** | Ventana de Torvis | No | Torvis te da las órdenes |
| **Windows 10 y 11** | Ventana de Torvis | Sí | Los pone Torvis |

En Windows todavía no se pueden mover ventanas a otro escritorio virtual. Windows 10 y 11 se han probado
en máquinas virtuales limpias.

## Si algo falla

- **No te oye:** mira el medidor de Inicio. Al hablar, la barra debe pasar la marca. Si no, cambia de
  micrófono en Ajustes → Escucha.
- **No arranca en Linux:** `journalctl --user -u torvis -e` dice por qué.
- **Falló el instalador de Windows:** mira `instalacion.log`, en `%LOCALAPPDATA%\Programs\Torvis`.

Más en [el manual](docs/README.md#si-algo-falla). Si no lo arreglas, abre un
[issue](https://github.com/TomyJC/Asistente-Virtual---Torvis/issues), sin datos personales.

## Desarrollo y licencia

Cómo está hecho y cómo probarlo: [CONTRIBUTING.md](CONTRIBUTING.md). Torvis es software libre, con
licencia [GPL-3.0](LICENSE).
