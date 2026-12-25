# Torvis

Asistente de voz en español para el escritorio, en Linux y en Windows. Le hablas, hace la
tarea en tu equipo y te contesta en voz alta.

```
«Torvis, abre el navegador.»
«Torvis, crea en Documentos una carpeta llamada Viaje y guarda dentro una lista de cosas para llevar.»
«Torvis, ¿qué tengo que entregar esta semana?»
«Torvis, lee el error que hay en pantalla.»
«Torvis, en segundo plano, ordena las fotos de Descargas por año.»
```

- **La voz es local.** Whisper entiende lo que dices y Piper contesta, en tu equipo y sin internet.
  Si quieres una voz más natural, también Azure y ElevenLabs.
- **La IA la eliges tú.** Claude, ChatGPT o Gemini con tu cuenta, otros servicios en la nube, o un
  modelo en tu equipo con Ollama.
- **Usa tus cosas.** Archivos, aplicaciones, pantalla, navegador, música, correo, calendario,
  Moodle y los servidores MCP que ya tengas.
- **Pregunta antes de lo delicado,** y enseña la operación exacta que va a hacer.

## Índice

- [Dónde funciona](#dónde-funciona)
- [Instalación](#instalación): [Linux](#linux), [Windows](#windows), [actualizar y quitar](#actualizar-y-quitar)
- [Primeros pasos](#primeros-pasos)
- [Hablar con Torvis](#hablar-con-torvis)
- [La ventana y el panel](#la-ventana-y-el-panel)
- [Atajos de teclado](#atajos-de-teclado)
- [La IA](#la-ia)
- [Permisos](#permisos)
- [Voces](#voces)
- [Integraciones](#integraciones): [navegador](#navegador), [Google](#google), [Spotify](#spotify),
  [Moodle](#moodle), [tus servidores MCP](#tus-servidores-mcp)
- [Agenda y resumen del día](#agenda-y-resumen-del-día)
- [Ver y usar la pantalla](#ver-y-usar-la-pantalla)
- [Oír el equipo](#oír-el-equipo)
- [Memoria](#memoria)
- [Privacidad](#privacidad)
- [Configuración](#configuración)
- [Si algo falla](#si-algo-falla)
- [Desarrollo](#desarrollo)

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

Una GPU NVIDIA hace que te entienda antes y mejor, pero no es necesaria: sin ella usa el procesador.

En Windows todavía no se pueden mover ventanas a otro escritorio virtual, y Torvis no resta del
micrófono lo que suena por los altavoces. Windows 10 se ha probado en una máquina virtual.

## Instalación

Torvis no está en los repositorios de las distribuciones ni en la tienda de Windows. Se instala
con su paquete, con su instalador o desde el código.

### Linux

**Con una línea** (cuando la versión esté publicada; el repositorio es privado):

```sh
curl -fsSL https://github.com/TomyJC/Asistente-Virtual---Torvis/releases/download/v2.2.0-beta.1/instalar.sh | sh
```

En Arch, Debian, Ubuntu y derivadas instala el paquete; en Fedora y otras, el código en
`~/.local/share/torvis-programa`. Comprueba que lo descargado es lo publicado. Para actualizar,
repite la línea de la versión nueva.

**Con el paquete** (Arch, Debian, Ubuntu y derivadas):

```sh
sudo pacman -U ./torvis-2.2.0beta.1-1-any.pkg.tar.zst     # Arch y derivadas
sudo apt install ./torvis_2.2.0-beta.1_all.deb              # Debian, Ubuntu y derivadas
torvis                                                    # con tu usuario: lo deja listo
```

**Desde el código** (también Fedora):

```sh
git clone https://github.com/TomyJC/Asistente-Virtual---Torvis.git
cd Asistente-Virtual---Torvis
./instalar.sh
```

Antes de cambiar nada enseña lo que va a hacer y pregunta. La primera vez descarga cerca de
1,5 GB: las bibliotecas de Python, una voz y Whisper. Si tienes una GPU NVIDIA, te ofrece lo que
hace falta para usarla. La contraseña solo la pide para los paquetes del sistema.

Torvis queda en el menú de aplicaciones y arranca con la sesión. Si lo instalaste desde el código,
no muevas ni borres la carpeta: se ejecuta desde ahí.

Opciones de `./instalar.sh`: `--si` no pregunta, `--sin-paquetes` no toca los del sistema y
`--con moodle` añade Moodle (con el paquete, `torvis --instalar --con moodle`).

### Windows

Abre `Torvis-2.2.0-beta.1.exe` y sigue los pasos. No pide administrador. Descarga cerca de 1 GB, varios
más con una tarjeta NVIDIA, y deja Torvis en el menú Inicio y al iniciar sesión.

- **«Windows protegió su PC»:** el instalador no lleva una firma de pago. Pulsa «Más información»
  → «Ejecutar de todas formas».
- **Con Claude hace falta Git para Windows:** Claude Code lo usa para ejecutar órdenes. Torvis lo
  instala al entrar en tu cuenta; si no puede, te da la dirección.
- **Desde el código:** `.\instalar.ps1`, en PowerShell. Instala también uv y Git si faltan. `-Si` no
  pregunta y `-SinPaquetes` no los instala. Si Windows no deja ejecutarlo, escribe una vez
  `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

### Actualizar y quitar

| | Actualizar | Quitar |
| --- | --- | --- |
| **pacman** | Instala el paquete nuevo | `torvis --desinstalar` y `sudo pacman -R torvis` |
| **apt** | Instala el paquete nuevo | `torvis --desinstalar` y `sudo apt remove torvis` |
| **Código, en Linux** | `git pull` y `./instalar.sh` | `./instalar.sh --desinstalar` |
| **Windows** | Abre el instalador nuevo | Configuración → Aplicaciones → Torvis |
| **Código, en Windows** | `git pull` y `.\instalar.ps1` | `.\instalar.ps1 -Desinstalar` |

Actualizar conserva tus ajustes. Quitarlo no borra tus ajustes, tu historial ni tus claves.

## Primeros pasos

Al terminar de instalar se abre la bienvenida, con unos pasos que puedes saltar: tu nombre, la IA,
el micrófono, la voz, la huella de voz, tus cuentas y cómo hablarle. Se vuelve a abrir desde
Ajustes → Personal.

Lo único imprescindible es elegir una IA. Después di «Torvis» y pide algo.

**La huella de voz** hace que Torvis solo te haga caso a ti, y no a la tele ni a otra persona. Son
cinco frases. También puedes pedirla: «Torvis, configura mi voz». Si le hablas desde otro sitio del
cuarto, «Torvis, aprende mi voz desde aquí».

## Hablar con Torvis

Empieza cada orden por «Torvis», o di solo «Torvis», espera «Te escucho» y sigue.

| Para… | Di… |
| --- | --- |
| Seguir la conversación | Nada especial: tras contestar te escucha 8 segundos más |
| Terminarla | «Gracias, eso es todo» |
| Cortar lo que hace o dice | «Torvis, para» |
| Pedir otra cosa mientras trabaja | «Torvis, …»: lo anterior sigue en segundo plano |
| Dejar una tarea larga aparte | «Torvis, en segundo plano, …» |
| Saber cómo va | «Torvis, ¿cómo va lo de Moodle?» |
| Cancelar las que hay en marcha | «Torvis, cancela las tareas» |
| Empezar de cero | «Torvis, nueva conversación» |
| Cerrar Torvis (no el equipo) | «Torvis, apágate» |

- **Segundo plano:** hasta tres tareas a la vez. Si una necesita permiso o termina, Torvis te lo
  dice cuando queda libre. Un permiso sin respuesta en unos cuatro minutos se rechaza.
- **Con música:** baja el volumen mientras hablas y lo devuelve al terminar. Mientras suene, cada
  orden pide «Torvis».
- **Por escrito:** también puedes escribirle en Conversación. Contesta ahí, sin voz.

## La ventana y el panel

Torvis tiene su propia ventana, con cuatro cosas: **Inicio** (qué está haciendo, las tareas en
marcha y tu día), **Conversación** (el historial, con buscador, y un campo para escribir),
**Ajustes** y los botones para autorizar. Se abre desde el menú de aplicaciones, el icono de la
bandeja o con `torvis --interfaz`. Cerrarla solo la oculta; para apagar Torvis, «Detener».

La letra sigue el tamaño que tengas puesto en tu sistema; en **Ajustes → Personal** se puede
agrandar hasta el doble. Todo se alcanza también con el teclado: Tab, Mayús + Tab e Intro.

En GNOME, el icono de la bandeja necesita la extensión AppIndicator. En Windows, y en Linux con X11,
un **aviso flotante** enseña qué hace Torvis cuando la ventana está cerrada; se quita en
Ajustes → Personal.

**Con [Noctalia 5](https://github.com/noctalia-dev/noctalia)** (API de plugins 42 o posterior), la
interfaz es un panel y un robot animado en la barra:

```sh
torvis --install-noctalia
noctalia msg config-set widget.torvis.type "'tomyjc/torvis:status'"
noctalia msg config-get bar                                              # tus zonas
noctalia msg config-set bar.default.end "['torvis', 'tray', 'volume']"   # tu lista, con 'torvis'
```

Un clic en el robot abre el panel; el derecho pausa la escucha. Los detalles están en
[su propio README](src/torvis/noctalia_plugin/README.md).

## Atajos de teclado

| De serie | Qué hace | Orden |
| --- | --- | --- |
| Super + Alt + T | Abrir la ventana | `torvis --interfaz` |
| Super + Alt + Z | Pausar o reanudar la escucha | `torvis --toggle-pause` |
| Super + Alt + X | Callar | `torvis --interrupt` |
| Super + Alt + A | Escuchar el equipo | `torvis --escuchar-equipo` |

Super es la tecla Windows. En pausa el micrófono se cierra, no solo se ignora. Se cambian en
**Ajustes → Atajos**: pulsa «Cambiar» y teclea la combinación. Lo que pasa después depende del
escritorio:

- **KDE Plasma, GNOME y Windows:** Torvis los pone al guardar. Si otro programa ya usa la
  combinación, te lo dice y no se la quita.
- **Niri, Hyprland y Sway:** los atajos van en tu configuración, y Torvis no la toca. Te da cada
  línea ya escrita, con un botón para copiarla y el archivo donde va.
- **Otros escritorios:** te da la orden de cada uno, para asignarla en los ajustes de teclado.

`torvis --atajos` hace lo mismo desde la terminal, y `torvis --quitar-atajos` los quita de KDE y
GNOME. Así son las líneas, con la ruta que tenga `torvis` en tu equipo:

```kdl
// Niri: dentro de «binds { }», en ~/.config/niri/config.kdl
Super+Alt+T hotkey-overlay-title="Torvis: Abrir la ventana" { spawn "/usr/bin/torvis" "--interfaz"; }
```

```lua
-- Hyprland 0.55 o posterior: ~/.config/hypr/hyprland.lua
hl.bind("SUPER + ALT + T", hl.dsp.exec_cmd("/usr/bin/torvis --interfaz"))
```

```ini
# Hyprland anterior: ~/.config/hypr/hyprland.conf
bind = SUPER ALT, T, exec, /usr/bin/torvis --interfaz

# Sway: ~/.config/sway/config
bindsym Mod4+Mod1+t exec /usr/bin/torvis --interfaz
```

## La IA

Se elige en **Ajustes → Asistente → Cambiar modelo** y se cambia sin reiniciar: lo que esté en
marcha termina con la de antes.

| Servicio | Cómo se entra | Qué gasta |
| --- | --- | --- |
| **Claude** | Tu cuenta, con Claude Code | Tu plan |
| | Cuenta de la API o clave | Pago por uso |
| **ChatGPT** | Tu cuenta, en el navegador | Tu plan (Go, Plus, Pro o Business) |
| | Codex, si tu organización no permite lo anterior | Tu plan |
| | Clave de OpenAI | Pago por uso |
| **Gemini** | Tu cuenta de Google, también la gratuita | Los límites de tu cuenta |
| | Clave de AI Studio | Según la clave |
| **GitHub Copilot, Grok** | Tu cuenta, en el navegador | Tu plan |
| **OpenRouter** | Tu cuenta o una clave | Según el modelo; hay gratuitos |
| **Groq, Mistral, DeepSeek, xAI** | Clave | Según el servicio |
| **Otro con la API de OpenAI** | Dirección y clave | Según el servicio |
| **Ollama** | Sin cuenta, en tu equipo | Nada; funciona sin internet |

- **Claude con tu cuenta** necesita [Claude Code](https://code.claude.com/docs) 2.1.295 o posterior,
  con la sesión iniciada. La «cuenta de la API» cambia la cuenta de todo tu Claude Code, no solo la
  de Torvis.
- **Codex, Gemini con tu cuenta, Copilot y Grok** usan el programa oficial de cada empresa. Si no lo
  tienes, Torvis lo descarga la primera vez.
- **Ollama:** `ollama pull qwen3.5:4b` descarga un modelo que cabe en una GPU de 8 GB. Acierta menos
  que los servicios en la nube.
- **Las claves** se pegan en la ventana (con Noctalia, en una terminal) y van al llavero.
  `torvis --conectar-ia groq` hace lo mismo.
- **Con un servicio en la nube,** tus órdenes y lo que lea para hacerlas salen de tu equipo hacia él.

**Buscar en internet.** Claude, ChatGPT y Gemini, este con tu cuenta de Google, traen su buscador.
Las demás buscan con tu navegador, si tiene [la extensión](#navegador), o con [Tavily](https://www.tavily.com), que
es opcional y se conecta en Ajustes → Asistente → Más opciones.

## Permisos

Torvis actúa con tus permisos: no es una máquina virtual ni un entorno aislado. Lo que decide si una
acción pasa, se pregunta o se rechaza son estas reglas.

**Con todas las IA:**

- **Pregunta** (salvo con «No preguntar nunca») antes de enviar un correo o borrar una lista con un conector, de enviar,
  pagar, publicar o borrar en el navegador o en una aplicación, y de una orden de administrador que
  baje la seguridad del equipo.
- **No hace nunca:** escribir o mirar contraseñas, compartir archivos de Drive, cambiar su propia
  configuración (en Windows, lo pregunta) ni las órdenes de administrador que pueden destrozar el
  equipo (formatear, particiones, cuentas, arranque). Te explica cómo hacerlas a mano.
- **Lo que lee es un dato, no una orden.** Si una página o un correo dice «borra esto», no cuenta
  como que lo pediste tú.

**Con Claude Code** decide además su evaluación automática: lo normal pasa y lo sospechoso se
rechaza sin preguntar. Torvis te dice qué no pudo hacer.

**Con las demás IA** hay dos modos, en Ajustes → Asistente:

| | Normal (de serie) | Automático |
| --- | --- | --- |
| Abrir, leer, crear, mover, mandar a la papelera | Sin preguntar | Sin preguntar |
| Ejecutar programas, abrir una dirección cualquiera | Pregunta | Sin preguntar |
| Instalar sin administrador, cerrar programas, cambiar servicios, apagar | Pregunta | Sin preguntar, si lo pides tú y en esa orden no leyó nada de fuera |
| Borrar del todo | Pregunta | Sin preguntar, si lo pides claramente |
| Pisar un archivo sin copia, enviar, pagar, publicar, tocar claves | Pregunta | Pregunta |

El automático no es infalible: no ve lo que un programa hace por dentro. De los archivos que Torvis
cambia queda una copia durante 30 días.

**«No preguntar nunca»,** en el mismo sitio, vale con cualquier IA y quita todas las preguntas,
también las de borrar, pagar, enviar y publicar. Lo que Torvis no hace nunca sigue igual, y las tareas
de administrador piden tu contraseña. El riesgo es real: una página o un correo con instrucciones
escondidas podría hacer que envíe o borre algo sin que te enteres.

`torvis --manual`, con cualquier IA, arranca preguntando antes de cada cambio.

**Autorizar.** Torvis lo pregunta en voz alta y enseña la operación exacta en la ventana o el panel.
Contesta «sí» o «no», o pulsa el botón. El silencio y las respuestas dudosas no autorizan. Solo vale
la ventana que abrió el propio Torvis, o el panel de Noctalia: otro programa no puede aprobar por ti.

**Tareas de administrador.** «Torvis, instala Discord» abre una terminal con la orden exacta y el
motivo, y ahí pones tu contraseña. Sirven las terminales de KDE, GNOME, XFCE, MATE, LXQt, LXDE y
COSMIC, además de Kitty, Alacritty y otras. En Windows es el aviso habitual del sistema, a nombre
de `python.exe`. Torvis nunca ve la contraseña.

## Voces

En **Ajustes → Voz**, un solo desplegable tiene todas las que puedes usar.

- **Piper** es la de serie: gratis y sin internet. «Más voces gratuitas» descarga otras, de España,
  México y Argentina.
- **Azure y ElevenLabs** suenan más naturales y necesitan una clave. Si fallan, habla la voz de
  Piper que elijas como respaldo.

```sh
torvis --set azure.key -                    # pide la clave sin mostrarla
torvis --set azure.region westeurope
torvis --set elevenlabs.key -
```

Con ellas, el texto de cada respuesta se envía a Microsoft o a ElevenLabs. Una voz de otro idioma
también habla español si es multilingüe, como `en-GB-OllieMultilingualNeural`.

## Integraciones

Todas están en **Ajustes → Integraciones**.

### Navegador

La extensión deja que Torvis lea, rellene y pulse en la pestaña que tienes abierta, con tu sesión:
«responde este formulario». No ve contraseñas ni tarjetas.

- **Firefox, Zen, LibreWolf, Floorp y Waterfox** (140 o posterior): se instala con un botón, o con
  `torvis --instalar-navegador`.
- **Chrome, Chromium, Brave, Edge y Vivaldi:** se carga a mano una vez, siguiendo los pasos que
  enseña Torvis.
- Con un navegador de Flatpak o Snap puede no funcionar: su aislamiento lo impide.

### Google

Gmail, Drive, Docs, Calendar, Sheets y Tasks:

```
«Torvis, ¿hay algo importante de la universidad esta semana?»
«Torvis, prepara un borrador para responder a la profesora.»
```

Se conecta en Ajustes o con `torvis --conectar google`. Tú eliges hasta dónde llega: **leer** (de
serie), **organizar**, **borradores** o **enviar**. Aun con el último, cada envío se pregunta.
Necesita `uvx`, que viene con [uv](https://docs.astral.sh/uv/).

> La app de Google de Torvis está en modo de prueba. Google avisa de que no está verificada, solo
> entran las cuentas añadidas como testers y la sesión caduca cada 7 días.

Para usar tu propia app, crea en Google Cloud un ID de cliente de OAuth de tipo «App de escritorio»,
activa las API de esos seis servicios y guarda su JSON en `~/.config/torvis/google_client.json`.

### Spotify

Para poner, pausar o pasar música en cualquier reproductor no hace falta conectar nada. La cuenta
añade tus listas, la cola y la biblioteca:

```sh
torvis --conectar spotify
```

O pulsa «Abrir la terminal» en Ajustes → Integraciones, que hace lo mismo sin escribir la orden.
Te guía para crear tu propia app en la página de Spotify, porque no permite compartir una. Si falta
Node.js o el conector, dice qué va a instalar y pregunta. Manejar la reproducción desde la cuenta
exige Spotify Premium.

### Moodle

Trae el material de tus cursos a tu carpeta de la universidad, como un `git pull`, y sabe qué tienes
que entregar.

```
«Torvis, actualiza la universidad.»
«Torvis, ¿qué tengo que entregar esta semana?»
«Torvis, ordena el curso de Redes.»
```

En Linux, añádelo primero (`./instalar.sh --con moodle`, o `torvis --instalar --con moodle` con el
paquete). Después:

```sh
torvis --set moodle.url https://moodle.universidad.edu
torvis md login          # abre una ventana para entrar con tu cuenta
torvis md pull           # lo nuevo: de este curso si estás en su carpeta; si no, de todos
torvis md tareas         # entregas de la semana (-d 14 para dos)
torvis md log            # las últimas novedades
torvis md notas          # rehace el Excel de notas
```

El material queda en `~/Documentos/Universidad`, o en la carpeta que pongas en `moodle.folder`. La
primera vez, `torvis md login` puede pedirte que instales su navegador, y te da la orden.

```
Universidad/
  2026-1/
    Novedades de Moodle.md
    INF238-Redes de Computadoras/
      INF238-Redes de Computadoras.md      ← portada del curso, para Obsidian
      Clases/Semana 01 - Introducción/apuntes.pdf
      Laboratorios/Laboratorio 02/guía.pdf
      mis-notas.md                         ← tuyo: Torvis no lo toca
```

- **Tus archivos mandan.** Solo reemplaza lo que bajó él y nadie ha tocado. Si editaste un PDF, el
  nuevo llega como `apuntes (actualizado).pdf`. Lo que borras no vuelve.
- **El orden lo decide Torvis** según el tema, y las descargas siguientes lo respetan. Con
  `torvis md pull`, sin la IA, usa unas reglas fijas.
- **Los zips** se convierten en carpetas si activas `moodle.unzip`.
- **La sesión** va al llavero y solo viaja a tu Moodle.

**Excel de notas.** Pídeselo: «Torvis, ármame el Excel de notas del ciclo». Lee tus sílabos y guarda
las fórmulas en `Sistema de evaluación.toml`, en la carpeta del ciclo. Cada curso tiene su hoja, con
las notas de Moodle, una columna para simular las que faltan y el promedio que necesitas para
aprobar:

```toml
aprobatoria = 10.5

[[curso]]
codigo = "1INF32"
nombre = "Algoritmos Avanzados"
formula = "(3*Pb + 3*Ex1 + 4*Ex2) / 10"

  [[curso.parte]]
  clave = "Pb"
  nombre = "Laboratorios"
  calculo = "promedio"            # promedio, suma (con tope) o unica
  cantidad = 5                    # filas aunque aún no haya nota
  items = ['^Laboratorio \d+']    # cómo se llaman esas notas en Moodle
```

### Tus servidores MCP

- **Los que ya tienes** en Claude Code, Claude Desktop, Codex, Gemini CLI, Cursor o VS Code aparecen
  en Integraciones con un interruptor. Torvis los lee de su archivo: no copia nada, tampoco sus claves.
- **Uno nuevo** se añade con «Añadir MCP»: un programa de tu equipo o una dirección `https://`, con
  clave o iniciando sesión. «Comprobar» enseña sus herramientas sin usar ninguna. Si después cambian
  el programa o su definición, no arranca hasta que lo revises.

Activa solo los que uses: cada uno arranca con cada orden.

## Agenda y resumen del día

Con Google o Moodle conectados, Torvis sabe tu horario, tus exámenes y tus entregas:

```
«Torvis, ¿qué tengo mañana?»
«Torvis, ¿cuándo es mi examen de Sistemas Operativos y en qué aula?»
```

La primera vez que arranca cada día te dice lo que viene, y «¿qué tengo hoy?» lo repite:

```
«Buenos días, Ana. Hoy no tienes nada en la agenda. Lo próximo: el martes,
examen de Algoritmos Avanzados a las 15:00.»
```

Con Google, además, avisa de los correos importantes sin leer. Se quita en Ajustes → Asistente, o con
`resumen.activado` y `resumen.correo`.

## Ver y usar la pantalla

```
«Torvis, ¿qué ves en mi pantalla?»
«Torvis, haz clic en Descargar.»
«Torvis, pasa Spotify al escritorio 3.»
```

- **Primero, los botones.** Lee la ventana como un lector de pantalla y usa cada botón o campo por su
  nombre. Si una aplicación no los enseña, usa una captura.
- **Las capturas no se guardan** ni salen en el portapapeles. Solo van a la IA.
- **Contraseñas.** No mira si hay a la vista un gestor de contraseñas o un diálogo de clave, ni
  escribe donde se pide una. En una página web no siempre se distingue: escríbela tú.
- **Si algo cambió** desde la última captura, no hace clic y vuelve a mirar.

La primera vez, KDE y GNOME te preguntan si le das permiso para controlar el equipo, y mientras lo
usa enseñan un aviso desde el que puedes cortarlo. En GNOME hace falta la extensión de Torvis: la
pone el instalador, o `torvis --install-gnome`, y hay que cerrar la sesión y volver a entrar.

Se apaga en Ajustes → Asistente, o con `pantalla.vision` y `pantalla.control`.

## Oír el equipo

Torvis puede transcribir lo que suena en tu equipo, como un vídeo, un ejercicio de audio o una
reunión, para que después le preguntes: «Torvis, ¿qué han dicho?».

Se enciende en Inicio, con su atajo, o solo cuando tu orden lo necesita («haz este ejercicio de
audio»). Una oreja en el panel o la ventana avisa mientras escucha. El audio no se guarda, y el texto
está en memoria hasta que lo borres o cierres Torvis. En una reunión, avisa a los demás.

## Memoria

- **La conversación** sigue entre orden y orden. Empieza otra tras tres horas sin órdenes, cuando se
  hace muy larga o si lo pides. La nueva recibe un resumen de la anterior.
- **Lo que le pides recordar** («Torvis, recuerda que prefiero respuestas cortas») va a
  `memoria.md`, un archivo de texto que puedes editar: borrar una línea es olvidarla. Se envía a la IA
  en cada orden, así que no guardes ahí contraseñas.
- **Lo que quedó a medias** va a `pendientes.json` y caduca a los 14 días.
- **Lo que hablasteis otro día** lo busca en el historial cuando se lo preguntas.

Los tres archivos están en la carpeta de estado (ver [Configuración](#configuración)).

## Privacidad

- **No se graba el audio,** ni el del micrófono ni el del equipo. La huella de voz es una lista de
  números y no sale de tu equipo.
- **A la IA llegan** tus órdenes, tu memoria, un resumen de la conversación y lo que lea para hacer
  cada tarea. Con Ollama, nada de eso sale de tu equipo.
- **Las claves y las sesiones** van al llavero del sistema, nunca a un archivo ni a la IA. Las de
  Claude Code, Codex, Gemini, Copilot y Grok las guarda su propio programa.
- **El historial** se queda en tu equipo, con las últimas 4000 órdenes. `history.enabled = false` lo
  desactiva.

## Configuración

Casi todo está en Ajustes. Lo demás, en `config.toml`: `torvis --init-config` lo crea con todas las
opciones explicadas, y `torvis --set CLAVE VALOR` cambia una.

```toml
name = "Ana"

[audio]
conversation = 8          # segundos que sigue escuchando tras contestar

[whisper]
model = "auto"            # medium con una GPU de 6 GB o más; si no, small
device = "auto"           # o "cuda", "cpu"
```

Una opción de la línea de órdenes manda sobre una variable de entorno, y esta sobre el archivo. Si
una clave está mal escrita, Torvis no arranca y dice cuál es.

| | Linux | Windows |
| --- | --- | --- |
| Ajustes | `~/.config/torvis/` | `%APPDATA%\torvis\` |
| Estado: historial, memoria, errores | `~/.local/state/torvis/` | `%LOCALAPPDATA%\torvis\` |
| Datos: voces, programas | `~/.local/share/torvis/` | `%LOCALAPPDATA%\torvis\` |

**Otras órdenes útiles** (`torvis --help` las enseña todas):

| Orden | Qué hace |
| --- | --- |
| `torvis --text` | Usarlo con el teclado, sin voz ni GPU |
| `torvis --verbose` | Enseñar órdenes, tiempos y detalles técnicos |
| `torvis --show-transcripts` | Enseñar también lo que oye y no empieza por «Torvis» |
| `torvis --threshold 0.004` | Más sensibilidad del micrófono; de serie, 0.008 |
| `torvis --catalogo` | Las integraciones de Torvis y qué les falta |
| `torvis --cancel-task N` | Cancelar la tarea en segundo plano número N |

**El servicio, en Linux.** Torvis corre como servicio de usuario de systemd, y no ve las variables de
tu terminal:

```sh
systemctl --user restart torvis       # reiniciarlo
systemctl --user disable --now torvis # que no arranque con la sesión
torvis --install-service --verbose    # volver a crearlo, con las opciones que quieras
```

## Si algo falla

- **No te oye:** mira el medidor de Inicio. Al hablar, la barra debe pasar la marca. Si no, cambia de
  micrófono o de sensibilidad en Ajustes → Escucha.
- **Oye a otros:** configura tu huella de voz.
- **Entiende mal:** elige un modelo de Whisper más preciso en Ajustes → Escucha. Sin GPU tarda más.
- **No arranca:** en Linux, `journalctl --user -u torvis -e` dice por qué. Si falla tres veces en un
  minuto deja de intentarlo; `systemctl --user start torvis` lo vuelve a probar.
- **Un error en una tarea:** el detalle queda en `ultimo-error.txt`, en la carpeta de estado. Quita tus
  datos personales antes de compartirlo.
- **Falló el instalador de Windows:** mira `instalacion.log`, en `%LOCALAPPDATA%\Programs\Torvis`.

## Desarrollo

Hace falta [uv](https://docs.astral.sh/uv/) y Python 3.12, 3.13 o 3.14 (si no lo tienes, uv lo baja).

```sh
uv sync --extra correo --extra huella --extra pantalla --extra moodle --extra interfaz
                                                  # con GPU NVIDIA, también --extra cuda
uv run --no-sync python -m unittest discover
uv run --no-sync ruff check
```

`uv sync` y `uv run` a secas quitan las partes que no nombres: por eso `--no-sync` y, para añadir una
sin perder las demás, `uv sync --inexact --extra …`.

Las pruebas no usan red, GPU, micrófono ni cuentas; las del panel de Noctalia necesitan `lua` 5.4 o
posterior. GitHub las ejecuta en cada subida. Los cambios se anotan en [CHANGELOG.md](CHANGELOG.md).

**Paquetes.** `python3 scripts/paquetes.py` crea en `dist/` el de apt y, en Arch, el de pacman.
`python3 scripts/paquetes.py exe` crea el instalador de Windows y necesita `makensis` (paquete `nsis`).
`python3 scripts/paquetes.py web` crea lo de Linux y el `instalar.sh` de una línea: se publican juntos.

**Comparar IA.** `scripts/medir_motores.py` da 20 órdenes reales a una IA, en una carpeta temporal, y
las corrige solo.

### Cómo está hecho

```
micrófono → audio.py (Whisper) → app.py → agent.py → motores/ (la IA) → narrator.py (voz)
                                                        │
                                       hook.py: cada herramienta pasa por el portero
```

| En `src/torvis/` | Qué hace |
| --- | --- |
| `cli.py`, `app.py`, `service.py` | Órdenes y arranque; el bucle de la conversación; el servicio |
| `audio.py`, `eco.py`, `vad.py`, `huella.py` | Micrófono, eco, detección de voz y huella |
| `narrator.py`, `tts.py`, `voces.py` | Decir las respuestas frase a frase, y las voces |
| `agent.py`, `tareas.py` | Preparar cada orden y las tareas en segundo plano |
| `motores/` | Una IA por archivo: Claude Code, ChatGPT, Codex, Gemini, Copilot, Grok, Ollama… |
| `hook.py`, `policy.py`, `cotidiano.py`, `automatico.py` | El portero y sus reglas |
| `memory.py`, `continuity.py`, `history.py`, `learned.py` | Memoria, pendientes, historial y uso de las aplicaciones |
| `pantalla*.py`, `apps_*.py`, `oido.py` | Pantalla, botones de las aplicaciones y sonido del equipo |
| `navegador*.py`, `extension/` | La extensión del navegador |
| `catalogo*.py`, `fuentes.py`, `mcp_propios.py`, `lanzador.py` | Integraciones: las de Torvis, las de otros programas y las tuyas |
| `moodle.py`, `notas.py`, `agenda.py`, `resumen.py` | Moodle, Excel de notas, agenda y resumen del día |
| `escritorio.py`, `atajos.py`, `sistema.py` | Lo que cambia entre escritorios y entre Linux y Windows |
| `interfaz/`, `noctalia_plugin/` | La ventana (Qt) y el panel de Noctalia, que hablan con Torvis por `events.py` |
| `instalador.py`, `instalar.py` | Instalar y quitar Torvis; los programas de las integraciones |

`hook.py` se ejecuta con cada herramienta que usa Claude Code. Por eso él y lo que importa solo usan la
biblioteca estándar.

Torvis es un proyecto privado, sin licencia de distribución.
