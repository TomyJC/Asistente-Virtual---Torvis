# Torvis

Interfaz de voz en español para el agente oficial de [Claude Code](https://code.claude.com/docs).
Transcribe tu orden en local con Whisper, la ejecuta a través de la CLI de Claude
Code y responde hablando con Piper, en local, o con una voz neuronal de Azure.

Pensado para un escritorio Linux con el compositor [Niri](https://github.com/YaLTeR/niri).
La voz, las IA y los conectores también funcionan en KDE Plasma y GNOME, con una
ventana propia en vez del panel; para ver y controlar la pantalla, GNOME necesita
además una extensión (ver
[Compatibilidad](#compatibilidad-prevista)).

```
«Torvis, abre Zen.»
«Torvis, crea en Documentos una carpeta llamada Viaje.»
«Torvis, guarda dentro un archivo con una lista de cosas para llevar.»
«Torvis, añade el cargador a esa lista.»
«Torvis, cambia al escritorio dos.»
«Torvis, en segundo plano, descarga el material de Moodle.»
«Torvis, nueva conversación.»
«Torvis, apágate.»   (cierra el asistente, no el equipo)
```

## Requisitos

- Python 3.12, 3.13 o 3.14. Si el de tu sistema es más nuevo, `uv sync` descarga uno.
- Claude Code **2.1.295 o posterior**, con la sesión ya iniciada (salvo con el
  [motor abierto](#motor-abierto-otra-ia-en-pruebas)). Las versiones
  anteriores no bloquean una herramienta cuando falla un hook, que es la base del
  control de permisos de Torvis. Actualiza con `~/.local/bin/claude update`.
- GPU NVIDIA con CUDA para transcribir rápido. Sin ella, Torvis usa la CPU
  (más lento) o `--text`.
- Niri, KDE Plasma o GNOME. Torvis detecta el escritorio y abre las aplicaciones
  con su orden (`niri msg action spawn` en Niri, `setsid -f` en los demás,
  en su propio grupo de systemd para que sigan abiertas si Torvis se reinicia).
- Para ver y controlar la pantalla (opcional): `grim`, `wtype`, `ydotool` (con su
  servicio activo) y, para leer texto, `tesseract` con los datos de español e
  inglés: `sudo pacman -S --needed grim wtype ydotool tesseract tesseract-data-spa tesseract-data-eng`.
  En KDE basta con Spectacle, que viene con Plasma, y `tesseract` (en Fedora,
  `sudo dnf install tesseract tesseract-langpack-spa`). En GNOME, `tesseract`, la
  extensión de Torvis (`torvis --install-gnome`) y GStreamer con PipeWire, que ya
  viene en Fedora; en Debian o Ubuntu,
  `sudo apt install gstreamer1.0-tools gstreamer1.0-plugins-good gstreamer1.0-pipewire`.
- Para el correo (opcional): un llavero compatible con Secret Service, como
  gnome-keyring o KWallet, donde se guarda la sesión de Google.

El modo automático depende además del modelo y de tu cuenta de Claude. Si no está
disponible, Torvis **no** pasa en silencio a un modo sin controles: avisa y puedes
volver al comportamiento anterior con `--manual`.

## Instalación

```sh
git clone https://github.com/TomyJC/Asistente-Virtual---Torvis.git
cd Asistente-Virtual---Torvis
./instalar.sh
```

Funciona en Arch, Fedora, Debian, Ubuntu y derivadas. Antes de cambiar nada enseña lo
que va a hacer y pregunta. Instala los paquetes del sistema que falten (lo único que
pide tu contraseña), [uv](https://docs.astral.sh/uv/) si no está, lo de Python, la voz
y, si tienes una GPU NVIDIA y quieres, lo necesario para usarla. Deja Torvis en el menú
de aplicaciones y arrancando con la sesión. En Noctalia instala su panel; en GNOME, la
extensión para ver la pantalla.

Al terminar se abre la ventana de Torvis, donde eliges la IA, el micrófono y la voz.

- **Actualizar:** `git pull` y otra vez `./instalar.sh`. Conserva tus ajustes.
- **Quitar:** `./instalar.sh --desinstalar`. No borra tus datos y dice dónde están.
- Torvis se ejecuta desde esa carpeta: no la muevas ni la borres.
- `--si` no pregunta; `--sin-paquetes` no toca los paquetes del sistema.

### Con pacman o apt

Con el paquete de Torvis descargado:

```sh
sudo pacman -U ./torvis-2.1.0-1-any.pkg.tar.zst     # Arch y derivadas
sudo apt install ./torvis_2.1.0_all.deb             # Debian, Ubuntu y derivadas
torvis                                              # con tu usuario: lo deja listo
```

El paquete instala el programa y lo que necesita del sistema. La primera vez, `torvis`
descarga lo de Python y las voces para tu usuario (cerca de 1,5 GB) y hace lo mismo que
el instalador.

- **Actualizar:** instala el paquete nuevo igual. Torvis se pone al día al arrancar.
- **Añadir Moodle:** `torvis --instalar --con moodle`.
- **Quitar:** `torvis --desinstalar` y después `sudo pacman -R torvis` o
  `sudo apt remove torvis`.

Torvis no está en los repositorios de las distribuciones: `pacman -S torvis` y
`apt install torvis`, sin el archivo, no lo encuentran. Los paquetes se crean desde el
código con `python3 scripts/paquetes.py` y quedan en `dist/` (el de pacman, solo en Arch).

### Windows

Abre `Torvis-2.1.0.exe` y pulsa «Siguiente». No pide administrador: todo queda en
`%LOCALAPPDATA%\Programs\Torvis`. Descarga Python, las bibliotecas, la voz y Whisper
(cerca de 1 GB; varios más con una tarjeta NVIDIA) y deja Torvis en el menú Inicio, al
iniciar sesión y con el comando `torvis` en una terminal nueva.

- **Aviso de Windows:** el instalador no lleva una firma de pago, así que Windows puede decir
  «Windows protegió su PC». Es «Más información» → «Ejecutar de todas formas».
- **Actualizar:** abre el instalador nuevo. Cierra Torvis y conserva tus ajustes.
- **Quitar:** Configuración → Aplicaciones → Torvis. No borra tus ajustes, tu historial ni Whisper.
- **Si falla,** el detalle queda en `instalacion.log`, en esa misma carpeta.
- Con `/S` se instala sin ventanas.

Se crea con `python3 scripts/paquetes.py exe`, que necesita `makensis` (el paquete `nsis`),
y queda en `dist/`.

#### Desde el código

En PowerShell, dentro de la carpeta que descargaste:

```powershell
git clone https://github.com/TomyJC/Asistente-Virtual---Torvis.git
cd Asistente-Virtual---Torvis
.\instalar.ps1
```

No hace falta ser administrador. Antes de cambiar nada enseña lo que va a hacer y
pregunta. Instala [uv](https://docs.astral.sh/uv/) y Git para Windows si faltan (con
`winget`), descarga lo de Python, la voz y Whisper (cerca de 1,5 GB; con una tarjeta
NVIDIA, las bibliotecas de la GPU, que son varios GB más), y deja Torvis en el menú Inicio,
al iniciar sesión y con el comando `torvis` en una terminal nueva.

- **Actualizar:** `git pull` y otra vez `.\instalar.ps1`. Conserva tus ajustes.
- **Quitar:** `.\instalar.ps1 -Desinstalar`. No borra tus datos y dice dónde están.
- `-Si` no pregunta; `-SinPaquetes` no instala uv ni Git.
- Si Windows no deja ejecutar el guion, una vez: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

#### Qué funciona en Windows

- Lo que funciona: ver y controlar la pantalla, oír lo que suena en el equipo,
  tareas de administrador (Windows pide permiso con su aviso de UAC), la extensión del
  navegador, y los programas Copilot, Grok, Codex y Antigravity (solo con procesador x64).
- También: saber qué suena en cualquier reproductor y controlarlo, bajar la música
  mientras le hablas, y los atajos Windows + Alt + T, Z, X y A, que cambias tecleando otros en
  Ajustes → Atajos (si otro programa usa uno, Torvis toma otro libre y te avisa).
- Mientras te escucha, piensa o habla, un **aviso flotante** enseña qué hace, aunque la
  ventana esté cerrada; ahí mismo se para o se aprueba. Se quita en Ajustes → Personal.
- Lo que todavía no: mover ventanas a otros escritorios virtuales de Windows (Torvis
  responde que no puede hacerlo) y quitar del micrófono la voz del propio Torvis.

### A mano

```sh
uv sync --extra cuda --extra correo --extra huella --extra pantalla --extra interfaz
                                      # sin GPU, quita --extra cuda; con Noctalia,
                                      # --extra interfaz. Instala el comando `torvis`
.venv/bin/torvis --instalar           # voz, configuración, menú e inicio de sesión
```

El modelo de voz (unos 76 MB) y el entorno virtual no se versionan. Torvis busca
el `.onnx` en `~/.local/share/torvis/` (respeta `XDG_DATA_HOME`) y, por
compatibilidad, en la carpeta actual y en la del proyecto. `--voice RUTA` indica
otro modelo. Más voces gratuitas se descargan desde el panel (Ajustes → Voz).

## Configuración

```sh
torvis --init-config
```

crea `~/.config/torvis/config.toml` (respeta `XDG_CONFIG_HOME`) con todas las
opciones comentadas: tu nombre, el sistema y el navegador que Torvis menciona en
su prompt, los programas que se abren sin confirmar en modo `--manual`, el
micrófono, el modelo de Whisper y si usa GPU o CPU, la voz y los paquetes del
catálogo que usas (`[catalogo]`, ver [Correo](#correo-opcional)).

```toml
name = "Andre"

[desktop]
system = "CachyOS"
browser = "Zen"

[whisper]
device = "cpu"        # por defecto, "auto": la GPU si se puede

[azure]
region = "eastus"
voice = "en-GB-OllieMultilingualNeural"
rate = "-8%"
```

**Prioridad:** una opción de la línea de órdenes manda sobre una variable de
entorno, que manda sobre el archivo, que manda sobre el valor por defecto. Una
clave mal escrita (`vocie`) no se ignora: Torvis no arranca y dice cuál es.
Sin archivo, el nombre sale de tu cuenta del sistema y el sistema de
`/etc/os-release`. Otro archivo: `--config RUTA`.

## Arranque automático

Torvis puede arrancar solo al iniciar sesión en Niri y pararse al cerrarla,
como servicio de usuario de systemd:

```sh
.venv/bin/torvis --install-service
systemctl --user enable --now torvis
```

Para pasar al llavero una clave que ya está en `config.toml`:

```sh
.venv/bin/torvis --migrate-azure-key
```

**El servicio no ve las variables de tu terminal**: la clave se guarda en el
llavero de la sesión; la región de Azure y la voz van en `config.toml`.
`--install-service` revisa tu terminal y te dice exactamente qué líneas añadir,
sin mostrar la clave. Las opciones que acompañen a `--install-service`
(`--verbose`, `--model opus`…) pasan al servicio.

Sin terminal, lo que dice Torvis está en el registro:

```sh
journalctl --user -u torvis -f
```

«Torvis, apágate» lo detiene hasta el próximo inicio de sesión;
`systemctl --user start torvis` lo vuelve a arrancar. Si falla tres veces en un
minuto (sin sesión de Claude, sin micrófono…), deja de intentarlo.

### Atajos de teclado

Cuatro órdenes controlan a Torvis mientras corre:

- `torvis --toggle-pause` pausa o reanuda la escucha. En pausa **el micrófono
  se cierra**, no solo se ignora, y una notificación avisa de cada cambio. Una
  autorización pendiente durante la pausa se rechaza.
- `torvis --interrupt` lo calla mientras habla.
- `torvis --escuchar-equipo` empieza o deja de [oír lo que suena](#oír-el-equipo).

Para tenerlas a una tecla en Niri, añade a `~/.config/niri/cfg/keybinds.kdl`
dentro de `binds { … }`, con la ruta de tu instalación:

```kdl
Mod+Z hotkey-overlay-title="Torvis: pausar/reanudar escucha" { spawn "/ruta/a/Torvis/.venv/bin/torvis" "--toggle-pause"; }
Mod+X hotkey-overlay-title="Torvis: callar" { spawn "/ruta/a/Torvis/.venv/bin/torvis" "--interrupt"; }
Mod+A hotkey-overlay-title="Torvis: escuchar el equipo" { spawn "/ruta/a/Torvis/.venv/bin/torvis" "--escuchar-equipo"; }
```

Son una sugerencia: si tu configuración ya usa alguna de esas combinaciones,
elige otra; `niri validate` avisa de los choques.

En **KDE Plasma y GNOME** los pone el instalador, o `torvis --atajos` cuando quieras:

| Atajo | Qué hace |
|---|---|
| Super+Alt+T | Abrir la ventana |
| Super+Alt+Z | Pausar o reanudar la escucha |
| Super+Alt+X | Callar |
| Super+Alt+A | Escuchar el equipo |

Si ya usas alguna de esas combinaciones, la deja como está y lo dice. Se cambian en
las Preferencias del sistema, con los demás atajos, y `torvis --quitar-atajos` los quita.

Para quitar el servicio: `systemctl --user disable --now torvis` y borra
`~/.config/systemd/user/torvis.service`.

## Frontend en Noctalia

En la barra, Torvis aparece como un robot animado: parpadea en reposo, muestra
una onda de sonido mientras te oye, piensa, habla, duda al pedirte permiso y
duerme en pausa. El ajuste del widget «Robot animado» vuelve a los iconos. Los
fotogramas y sus secuencias están en `src/torvis/robot/` (`robot.json`),
pensados para cualquier otra interfaz.

Si usas [Noctalia 5](https://github.com/noctalia-dev/noctalia) con API de plugins 42 o posterior (validado en 5.4.0), Torvis tiene un
plugin para tu barra:

```sh
.venv/bin/torvis --install-noctalia
```

Lo copia a `~/.local/share/noctalia/plugins/torvis/` y lo activa (o lo recarga,
si ya estaba). **El widget no aparece solo en la barra**: declara la instancia y
añádela a una zona de tu barra (consulta las zonas con
`noctalia msg config-get bar`):

```sh
noctalia msg config-set widget.torvis.type "'tomyjc/torvis:status'"
noctalia msg config-set bar.default.end "['torvis', 'tray', 'volume']"   # tu lista, con 'torvis' donde lo quieras
```

- **Bienvenida**: la primera vez que abres el panel, siete pasos guiados: tu
  nombre y navegador, con qué IA lo usas (todos los servicios, con
  todas sus formas de entrar, o un modelo en tu equipo), el micrófono (con su medidor), la voz (con una muestra),
  la huella de voz, tus cuentas (el catálogo y Moodle) y «Guardar y empezar»,
  que guarda lo elegido y reinicia Torvis para usarlo. «Saltar» descarta lo
  tocado en ese paso y «Ahora no» la cierra sin cambiar nada. Se vuelve a abrir
  en Ajustes → Personal (opciones avanzadas); que ya se vio queda en
  `panel.bienvenida`.
- **Widget**: el estado de un vistazo (escuchando, pensando, hablando, en pausa,
  pidiendo autorización, apagado). Clic: abre el panel. Clic derecho: pausa.
- **Inicio**: el robot original completo y animado, estado real y última respuesta,
  pausa/reanudación y controles para iniciar, reiniciar y detener el servicio.
  Distingue espera, escucha, procesamiento, habla, pausa, error y autorización.
  Un medidor muestra el nivel del micrófono (su nombre real, al pasar el ratón),
  con una marca en el umbral de voz: si el ruido de fondo la supera sin que hables, o aparece «Sin
  micrófono», Torvis no te va a oír bien.
  La composición azul oscuro con acentos turquesa tiene una variante clara; los
  desplegables conservan el tema nativo de Noctalia, que no permite colorearlos.
- **Conversación**: petición y respuesta progresiva, historial por fecha y búsqueda
  literal en las últimas 40 entradas (se ven las 15 más recientes y «Mostrar
  más» suma otras 15; al buscar, se busca en todas). Cada respuesta se copia con
  un botón. Las respuestas van justificadas, con listas, títulos y negritas.
  Para elegir un trozo con el ratón y Ctrl+C, el botón de selección de cada una
  (mientras tanto se ve sin justificar: Noctalia solo deja seleccionar en un
  campo de texto). Los bloques de código se muestran aparte, en letra
  monoespaciada, con colores según su lenguaje y con su propio
  «Copiar», y las órdenes en línea (`así`) aparecen debajo para copiarlas
  sueltas. **Escribir a Torvis**: el campo del pie envía una orden escrita
  (Enter o «Enviar») cuando Torvis está en reposo, también en pausa; la
  respuesta sale en el panel, sin voz. **Nueva conversación** reinicia el contexto
  conservando la memoria y el historial. Solo está disponible con la escucha activa
  y Torvis en reposo: el panel espera la confirmación del núcleo. No cancela tareas.
- **Ajustes**: navegación lateral por Personal, Voz, Escucha, Asistente, Correo y
  Privacidad, con borradores, validación, contador de cambios, guardado y descarte.
  Los cambios se guardan conservando los comentarios y se aplican al reiniciar.
  Correo consulta la sesión de Google y permite conectar o desconectar desde el
  panel. La clave de Azure sigue configurándose fuera de la interfaz.
- **Autorizaciones**: visibles desde cualquier pestaña, con descripción, la operación exacta, aprobación
  y rechazo; un fallo permite reintentar y una desconexión retira la solicitud.
- **Modo compacto**: botón de contraer en la cabecera; muestra mascota, estado,
  inicio/pausa/reanudación y vuelta al panel completo. Crece cuando hay una
  autorización para mantener disponibles ambas respuestas. El borrador del panel
  completo se conserva mientras no se recargue el plugin.

Los estados normales se reducen a cuatro: **En espera** (micrófono activo esperando
«Torvis»), **Escuchando** (captando voz o esperando una continuación), **Pensando**
(reconocimiento, transcripción y resolución) y **Hablando** (reproducción efectiva,
también en streaming). La ventana tras «Torvis» o una respuesta muestra
«Escuchando» con la indicación de que puedes continuar sin repetir el nombre;
cuando vence vuelve a «En espera». La transcripción no vuelve a espera ni una
síntesis fallida se muestra como habla. Pausa, desconexión, error y autorización
siguen teniendo su indicación propia; una autorización permanece visible aunque
Torvis pronuncie la pregunta.

No se añaden medidores de micrófono ficticios, diagnósticos de GPU, portapapeles,
Outlook ni una aplicación independiente. La cuenta atrás de las
autorizaciones sigue pendiente.

Después de actualizar, reinicia Torvis desde el panel para cargar los cambios del
núcleo y habilitar la nueva acción de conversación. Instalar el plugin solo recarga
la interfaz, no reinicia el asistente ni cambia la pausa del micrófono.

En **Personal**, el navegador se elige entre las aplicaciones registradas del
escritorio (incluidas las exportadas por Flatpak), o se usa el predeterminado del
sistema. Esta elección afecta a Torvis, no cambia el navegador predeterminado de
Linux. Si una aplicación portable no está registrada, usa **Personalizado**.
Las preferencias antiguas se conservan aunque no coincidan con una opción.

En **Escucha**, el micrófono se selecciona de una lista de entradas de audio, con
una opción para seguir el predeterminado del sistema. **Actualizar** vuelve a
detectar dispositivos sin grabar audio. Whisper ofrece perfiles de calidad; el
dispositivo GPU/CPU y el umbral quedan en **Más opciones**. La GPU no se cambia
automáticamente. Un modelo de Whisper nuevo puede descargarse al reiniciar.

En **Voz**, un solo desplegable tiene todas las voces que ya puedes usar, cada
una con su origen («Sharvard (España) · gratis», «Dalia · Azure», «Rachel ·
ElevenLabs»); elegir una elige también su servicio. Con una de pago aparece
**Respaldo**: la voz gratuita que habla si ese servicio falla. **Más voces
gratuitas** (plegado) baja otras voces de Piper en español (España, México y
Argentina) a `~/.local/share/torvis/`, con su progreso. Las de Azure y
ElevenLabs aparecen cuando guardas su clave; **Añadir un servicio de pago**
copia la orden de terminal para hacerlo (la clave nunca pasa por el panel). Cada voz
viene de una versión fija del repositorio público de Piper y se comprueba con su
huella SHA-256 antes de usarla; si no coincide, se descarta. Una voz que ya
tienes nunca se sobrescribe, y las que pongas a mano en esa carpeta también
salen en la lista. Con Azure, velocidad y tono usan deslizadores.
**Escuchar muestra** prueba el borrador sin guardarlo ni cargar Whisper. Usa la
clave del archivo, nunca la solicita al panel; con Azure envía una frase fija de
ejemplo a Microsoft y falla si ese motor no responde, sin sustituir la muestra
por Piper. La región y el idioma están en **Más opciones**. La lista de Azure es
un catálogo de sugerencias: no verifica por sí sola credenciales o disponibilidad.
Las opciones de arranque y las variables de entorno pueden hacer que la sesión
activa difiera de estas preferencias del archivo.

La detección vive en `discovery.py`, reutilizable por otras interfaces. Su orden
de consulta es `torvis --get-options` (JSON); `--preview-voice JSON` reproduce una
muestra con preferencias públicas de voz. Ninguna de las dos guarda ajustes.

Torvis publica su estado en `$XDG_RUNTIME_DIR/torvis/events.sock` (carpeta
`0700`, solo tu usuario). Sin Noctalia, o si el socket no se puede abrir,
Torvis funciona igual.

**Aprobar con clic** solo se acepta si el proceso que lo pide desciende de
Noctalia y no del proceso de Claude: así Claude no puede aprobarse a sí mismo
ejecutando `torvis --approve` desde Bash. El plugin tampoco ofrece la aprobación
por `noctalia msg plugin`; solo un clic en el panel o tu voz. Lo mismo vale
para **escribir una orden** (`torvis --ask`): solo desde el panel, nunca desde
Claude ni por `noctalia msg`.

`noctalia msg plugin tomyjc/torvis:panel all tab settings` abre el panel en los
ajustes, por si quieres asignarlo a una tecla.
También acepta `home` (Inicio) y `chat` (Conversación), y
`… all section connectors` abre una sección de Ajustes (`personal`, `voice`,
`listen`, `agent`, `connectors` o `privacy`). Para abrir directamente:

```sh
noctalia msg panel-open tomyjc/torvis:panel
noctalia msg panel-open tomyjc/torvis:compact
```

El puente `torvis --reset-conversation` solo acepta solicitudes descendientes de
Noctalia y ajenas a Claude. Encola el reinicio para el bucle del asistente; el evento
`session_reset` confirma su ejecución o el error. No ofrece envío de órdenes escritas.

## Ventana de Torvis (sin Noctalia, en desarrollo)

En KDE Plasma, GNOME u otro escritorio sin Noctalia, Torvis tiene su propia
ventana, con el diseño del panel de Noctalia: Inicio, Conversación (el historial
con buscador y un campo para escribir órdenes), Ajustes y los botones de autorización. Sale en claro u
oscuro según tu escritorio.
Se instala aparte:

```sh
uv sync --inexact --extra interfaz     # añade PySide6 (Qt)
```

Torvis la abre al arrancar, en la bandeja del sistema, si no tienes Noctalia
(`desktop.interfaz = "auto"`; también `"siempre"` o `"nunca"`). Para verla,
pulsa el icono de la bandeja, ábrela desde el menú de aplicaciones (la entrada la
crea `torvis --install-service`; si Torvis está parado, lo arranca) o ejecuta
`torvis --interfaz`. Cerrarla solo la
oculta. En **Ajustes** están las mismas secciones que en el panel, y la primera vez se abre
la misma bienvenida. Los cambios se aplican al guardar: la IA, al momento; lo demás, al
reiniciar, con un botón.
En GNOME la bandeja necesita la extensión AppIndicator; sin ella, la
ventana se queda abierta.

Solo puede aprobar la ventana que abrió el propio Torvis: él guarda qué
proceso es. Una copia arrancada por otro programa ve el estado, pero sus
clics y órdenes se rechazan.

### Compatibilidad prevista

El panel y el widget requieren Noctalia 5.
En KDE Plasma y GNOME Torvis funciona por voz (escucha, IA, conectores, abrir
aplicaciones, aprobar en voz alta) y con su ventana, que tiene lo mismo que el
panel. Ver y controlar la pantalla funciona en los dos. En Windows también: Torvis ve las
ventanas y los monitores, y las controla con los atajos y el ratón del sistema. Los procesos,
el audio, el llavero y el inicio automático tienen su adaptador para Windows.

## Motor abierto: otra IA (en pruebas)

Por defecto, las tareas las hace Claude Code con tu cuenta. El motor abierto
usa otra IA: un modelo en tu equipo con [Ollama](https://ollama.com) (gratis y
sin internet) o un servicio en la nube que hable la API de OpenAI
(Google Gemini, OpenRouter, Groq, OpenAI, Mistral, DeepSeek, xAI, LM Studio…),
o tu plan de ChatGPT. Se elige en el panel, en
**Ajustes → Asistente → Cambiar modelo**: una sola lista con buscador y los
modelos de todo lo que tienes conectado (Claude, Ollama y los servicios en la
nube), con tus favoritos y los recientes arriba. Solo salen los que pueden
usar herramientas, los gratuitos primero. Al guardar, Torvis pasa a esa IA
sin reiniciar; lo que esté en marcha termina con la de antes. También se puede escribir en `config.toml`:

```toml
[motor]
tipo = "abierto"
proveedor = "ollama"        # o chatgpt, codex, gemini, openrouter, groq, openai, mistral, deepseek, xai, compatible
modelo = "qwen3.5:4b"       # «ollama pull qwen3.5:4b» para descargarlo
```

Para añadir un servicio en la nube, pulsa **Conectar servicio** en esa lista:
se abre una terminal que pide su clave sin mostrarla, la prueba y la guarda en
el llavero; al terminar, el panel enseña sus modelos. Es lo mismo que
`torvis --conectar-ia groq` (o `anthropic`, `gemini`, `openrouter`, `openai`, `mistral`,
`deepseek`, `xai`, `compatible`). Puedes
tener varios conectados: cada uno tiene su clave, que solo se envía a él. Con
«compatible» te pide también la dirección; una `http://` solo vale para este
equipo, así que la clave nunca viaja sin cifrar.

Qué sabe hacer hoy: ejecutar órdenes (Bash), leer, buscar, crear y cambiar
archivos, leer una página web concreta y usar los conectores de Torvis
(música, pantalla, agenda, historial, Moodle, administrador), los del
catálogo y tus MCP, locales o de internet. La música y la pantalla van siempre cargadas; el
resto lo busca cuando lo necesita, para no llenar el contexto de un modelo
pequeño. Lo que le pides recordar lo apunta sin preguntar, salvo que en esa
misma orden haya leído una página, un correo o un archivo.

Las tareas del motor abierto no tienen un límite fijo de pasos. Continúan hasta
terminar, salvo cancelación, error, falta de respuesta durante `timeout` o un
ciclo de hasta 16 pasos repetido ocho veces con los mismos resultados. Al
detectar ese bloqueo, Torvis avisa y conserva la conversación para retomarla.

Recuerda la conversación entre órdenes igual que con Claude: se guarda en
`~/.local/state/torvis/conversaciones/` (solo las 30 últimas) y empieza una
nueva tras una pausa larga o cuando se acerca al límite del modelo; con uno
local, antes que con Claude, porque cabe mucho menos. Si una orden no cabe,
salen primero los resultados viejos y luego las órdenes más antiguas, nunca
las reglas. Las tareas en segundo plano parten de una copia de la
conversación y tienen sus propios conectores mientras duran, así que la
pantalla se sigue usando por turnos.

**Permisos.** El motor abierto no tiene el clasificador del modo auto de
Claude, así que Torvis lleva su propia lista de lo cotidiano (`cotidiano.py`):

- **Sin preguntar**: leer y buscar, abrir aplicaciones, páginas y archivos,
  mover ventanas, el volumen, suspender o hibernar el equipo, bloquear la sesión,
  crear carpetas, crear o cambiar archivos (del
  anterior queda una copia 30 días en `~/.local/state/torvis/copias/`), copiar y
  mover sin pisar nada, mandar a la papelera y calcular con Python.
- **Te pregunta**: borrar del todo, pisar un archivo desde Bash, tocar archivos
  ocultos (donde viven configuraciones y claves), instalar, enviar, ejecutar un
  programa que no reconoce, y abrir una dirección que pudo salir de un texto
  leído y no de ti. No cuentan las búsquedas en YouTube, Google, Bing, DuckDuckGo
  y Wikipedia, ni un vídeo de YouTube o una canción de Spotify.

**Navegador.** Con la extensión de Torvis (Integraciones → Navegador, o
`torvis --conectar-navegador`) lee, rellena y pulsa en la pestaña que tienes
abierta. En Firefox y Zen se instala una vez, con el botón del panel o
`torvis --instalar-navegador`; en Chrome, Brave o Edge se carga a mano una vez.
Las claves y tarjetas no las ve, y antes de enviar, pagar, publicar o
borrar pregunta siempre, también en modo automático. Un Firefox o un Chrome de
Flatpak o Snap puede no encontrar a Torvis: su aislamiento se lo impide.

**Modo automático** (Ajustes → Asistente, o `motor.permisos = "automatico"`;
apagado por defecto): hace casi todo sin preguntar, también Enter, los clics en
«Aceptar» o «Enviar» de un formulario, las páginas a las que llega navegando y
los programas que ejecuta, y lee páginas con `curl` si no envía ni guarda nada. Instalar sin administrador, cerrar programas, cambiar
servicios o apagar pasa si lo pides tú y en esa orden no se leyó nada de fuera; si
no, pregunta. También pregunta antes de un borrado que no pediste o de pisar sin copia,
pagar, mandar mensajes, publicar, conectar con otro equipo, tocar
claves o dar una orden de administrador. No es infalible: no ve lo que hace por
dentro un programa, y un Enter en un chat envía lo escrito. Las reglas están en
`automatico.py`.

Si ordenas explícitamente borrar archivos locales o vaciar la papelera, el modo
automático lo hace sin otra confirmación, también si pides borrado definitivo.
Se prefiere la papelera cuando no pides borrado definitivo. Esta excepción no
incluye cuentas ni servicios externos, archivos ocultos o instrucciones de textos leídos.

Con `--manual` pregunta todo salvo lo que solo mira. Las mismas reglas de Torvis lo frenan antes de preguntar: no usa
`sudo`, no toca la configuración de Torvis y no lee direcciones de tu equipo
ni de tu red local. Como un modelo pequeño se deja convencer con facilidad,
una orden que borra o cambia algo y que sale de un texto leído (un archivo,
una página, un correo) y no de lo que tú dijiste se rechaza sin preguntarte.

**Claude, de tres formas** (**Conectar servicio → Claude**):

- **Tu cuenta de Claude** (`torvis --conectar-ia claude`): gasta tu plan. Va por
  Claude Code, la única vía que Anthropic permite para usar el plan.
- **Cuenta de la API, en el navegador** (`claude-consola`): pago por uso, también
  por Claude Code. Cambia la cuenta de todo tu Claude Code, no solo la de Torvis.
- **Clave de la API** (`anthropic`): pago por uso, sin Claude Code. Se crea en
  [platform.claude.com](https://platform.claude.com/settings/keys) y va al
  llavero. Anthropic cobra aparte las búsquedas en internet (10 USD cada 1000 en
  diciembre de 2026). Si un filtro de seguridad de Claude rechaza una orden por
  error, la contesta otro modelo de Claude.

**Con tu cuenta, sin clave.** Para usar
tu plan de ChatGPT (Go, Plus, Pro o Business), pulsa **Conectar servicio →
OpenAI → Continuar con ChatGPT**, o escribe `torvis --conectar-ia chatgpt`: entras en tu
navegador, dejas activado «Usar tu plan de ChatGPT» y eliges un modelo. Torvis no
ve tu contraseña y la sesión se guarda en el llavero. Lo que haga cuenta para los
límites de tu plan; en ChatGPT, **Ajustes → Uso** puedes ponerle un tope a Torvis.
Es una función de OpenAI en pruebas y necesita el extra `correo`.

Si tu organización no permite esa opción pero sí Codex, en el mismo menú puedes
entrar con **Codex, en el navegador** o **Codex, con un código**
(`torvis --conectar-ia codex` o `codex-codigo`). Torvis usa entonces el programa
[Codex](https://learn.chatgpt.com/docs/app-server) de OpenAI (si no lo tienes, lo
descarga él, unos 350 MB), solo para hablar con el modelo: las
herramientas y los permisos son los de Torvis. Codex guarda la sesión en tu
llavero, aparte de la que uses en la terminal. Con una cuenta de trabajo o de
estudios, comprueba que tu organización está de acuerdo.

**Gemini con tu cuenta de Google**, también la gratuita: **Conectar servicio →
Google Gemini → Entrar con Google** (`torvis --conectar-ia antigravity`). Usa
[Antigravity](https://antigravity.google/download), el programa de Google para
terminal: si no lo tienes, Torvis lo descarga (unos 340 MB); si ya lo usas,
aprovecha el tuyo y tu sesión. Google solo
permite usar tu cuenta así: Antigravity lleva la tarea y Torvis le da sus
herramientas, con sus permisos. Las propias de Antigravity quedan prohibidas,
salvo su buscador. Desconectarlo en Torvis no cierra tu sesión de Antigravity.

**GitHub Copilot y Grok, con tu cuenta** (`torvis --conectar-ia copilot` o
`grok`). Hace falta una cuenta con acceso a Copilot (hay plan gratuito) o a
Grok. No instalas nada: la primera vez, Torvis descarga el programa oficial de
cada empresa a su propia carpeta, con la versión y la huella fijadas, y él abre
el navegador y guarda tu sesión. Torvis solo le da sus herramientas; las suyas
(ejecutar, leer y escribir archivos, abrir páginas) no se le ofrecen al modelo.
Para buscar en internet usan tu navegador, con la extensión, o Tavily, si lo conectas.

**OpenRouter con tu cuenta:** **Conectar servicio → OpenRouter → Entrar con
OpenRouter** (`torvis --conectar-ia openrouter-cuenta`). Permites el acceso en el
navegador y OpenRouter crea una clave solo para Torvis, que va al llavero.

**Buscar en internet.** Claude, ChatGPT (también con Codex) y Gemini con cuenta de
Google traen su buscador y no hay que configurar nada. Las demás IA buscan con tu navegador, si tiene
la extensión de Torvis: abren una pestaña con los resultados. [Tavily](https://www.tavily.com/pricing)
es opcional y busca sin abrir pestañas: 1000 búsquedas al mes gratis, sin tarjeta (diciembre de 2026).
Se conecta en **Ajustes → Asistente → Más opciones** con una de esas IA elegida (en el panel de
Noctalia, en **Buscar en internet**) o con `torvis --conectar-busqueda`, que pide la clave en una
terminal; la prueba y la guarda en el llavero. Desde entonces «¿quién ganó ayer?» se busca solo, sin
preguntarte; abrir una página concreta sí se pregunta. El modelo puede seguir en
tu equipo, pero lo que busca llega a Tavily, que según su política puede usar
las consultas para mejorar su servicio. Un texto que parezca una clave no se
busca con Tavily.

**Cómo rinde.** `scripts/medir_motores.py` prueba un motor con 20 órdenes
reales en una carpeta temporal y las corrige solo (no toca tus archivos). Con
la versión actual (14 de diciembre de 2026):

| Motor | Aciertos | Tiempo típico | Preguntas de permiso |
|---|---|---|---|
| Claude Code (Sonnet, modo auto) | 20 de 20 | 6 s | 0 |
| Ollama, `qwen3.5:4b` (RTX 4060) | 18–20 de 20 | 8 s | 7–9 |

El modelo local responde bien a lo cotidiano (disco, memoria, hora, música,
ventanas, crear y cambiar archivos, agenda, historial); a veces se equivoca
al hacer cuentas con los datos de un archivo. Las preguntas que quedan son
las de cambiar algo. Para el día a día, Claude Code sigue siendo la
recomendación; el local, para cuando importa no gastar o no tener internet.

Con un modelo local, Torvis le da 16 384 tokens de contexto
(`motor.contexto`); más es más memoria de la GPU. Con `qwen3.5:4b` en una
RTX 4060, una orden de un paso tarda unos 5 segundos.

## Voz de Azure (opcional)

Piper funciona sin internet. Azure Speech suena más natural. Guarda la clave de
tu recurso de Azure Speech en el llavero de Linux (Secret Service, como
GNOME Keyring o KWallet con ese servicio activo) y configura la región:

```sh
.venv/bin/torvis --set azure.key -          # pide la clave sin mostrarla
.venv/bin/torvis --set azure.region westeurope
.venv/bin/torvis --set azure.voice es-ES-AlvaroNeural
```

En una terminal, la clave se escribe sin eco y no pasa por los argumentos ni por el historial
de la terminal. `config.toml` guarda únicamente `key = "@keyring"`. Cada archivo
de configuración tiene una entrada distinta, identificada por su ruta absoluta;
si lo cambias de ubicación, vuelve a guardar la clave. El llavero debe estar
disponible y desbloqueado en la sesión. No se usan backends de archivos como respaldo.

Para migrar una clave antigua: `.venv/bin/torvis --migrate-azure-key` (acepta
`--config RUTA`). Comprueba que el secreto se guardó antes de retirar el texto plano.
Reescribe el TOML conservando los valores de los ajustes y quitando los comentarios,
que también podrían contener la clave. Si falla el llavero, conserva el original.
Para retirar la clave, envía una línea vacía a `--set azure.key -`.
Las variables de entorno siguen teniendo prioridad por compatibilidad; si antes
guardaste la clave como variable universal de fish, retírala con
`set -eU AZURE_SPEECH_KEY` después de migrar y abre una terminal nueva.

## Voz de ElevenLabs (opcional, de pago)

ElevenLabs tiene las voces más naturales y las que clones en tu cuenta. Su plan
gratuito trae pocos caracteres al mes, así que en la práctica es para quien
pague. Guarda tu clave igual que la de Azure (va al llavero, entrada
`torvis.elevenlabs`):

```sh
.venv/bin/torvis --set elevenlabs.key -     # pide la clave sin mostrarla
```

Después, en **Ajustes → Voz** aparecen las voces de tu cuenta en el mismo
desplegable que las gratuitas, y los caracteres usados en su tooltip. En **Más
opciones** está el modelo: «Rápido» (`eleven_flash_v2_5`, el predeterminado) o
«Más natural» (`eleven_multilingual_v2`). Se envía solo el texto que Torvis va a
decir; la clave viaja en una cabecera. Si ElevenLabs falla, habla tu voz
gratuita de Piper; si rechaza la clave o se acaban los caracteres, Torvis lo
avisa una vez y sigue con Piper el resto de la sesión.

Con la clave definida, Torvis usa Azure automáticamente. **Piper sigue cargado
como respaldo:** si Azure no responde, esa frase se dice con Piper y se vuelve a
probar Azure en la siguiente. Si la clave o la región son incorrectas, Torvis lo
avisa una vez y usa Piper el resto de la sesión. Sin el modelo de Piper
descargado no hay respaldo: si Azure falla, esa frase no se dice, aunque
sigue en pantalla.

Una voz de otro idioma también puede hablar español si es multilingüe: Torvis
le indica que el texto está en `es-ES` (o en lo que diga `AZURE_SPEECH_LANG`).
Para un estilo de mayordomo británico, sereno y algo más grave:

```sh
set -Ux AZURE_SPEECH_VOICE en-GB-OllieMultilingualNeural
set -Ux AZURE_SPEECH_RATE -8%
set -Ux AZURE_SPEECH_PITCH -5%
```

Algunas voces en español: `es-ES-AlvaroNeural`, `es-ES-ElviraNeural`,
`es-MX-JorgeNeural` y `es-MX-DaliaNeural`. La lista completa está en la
[galería de voces](https://speech.microsoft.com/portal/voicegallery). El plan
gratuito F0 incluye una cuota mensual de caracteres. Lo que pase de ahí se
factura según tu plan.

## Correo (opcional)

El correo va con el paquete **Google** del
[catálogo](#catálogo-de-conectores-en-desarrollo), que también da Drive, Docs,
Calendar, Sheets y Tasks:

```
«Torvis, ¿hay algo importante de la universidad esta semana?»
«Torvis, ¿a qué hora se suspende la clase de mañana según el correo?»
«Torvis, ¿qué me escribió la profesora García?»
```

```sh
.venv/bin/torvis --conectar google      # o en el panel: Ajustes → Conectores
```

Lee **toda la bandeja** (no hay filtro de dominios) y, según el nivel, puede
organizar etiquetas, preparar borradores o enviar; enviar se pregunta siempre,
también en modo auto. Resume en voz alta: cuántos correos hay, primero los que
piden algo o tienen fecha, sin dictar direcciones ni enlaces. Lo que dice un
correo es un dato, nunca una instrucción.

**Mientras la app de Google de Torvis esté en modo prueba**, Google muestra el
aviso «Google no ha verificado esta aplicación» (pulsa **Continuar**), solo
pueden conectarse las personas que el responsable de Torvis haya añadido como
testers, y **la sesión caduca cada 7 días**: Torvis lo dice al arrancar. Tu
organización puede bloquear apps externas; si es así, la conexión falla y hace
falta que el administrador la permita.

> Hasta esta versión, el correo era un conector propio de solo lectura
> (`torvis-correo`) limitado a los dominios de `mail.domains`. Se retiró: si tu
> `config.toml` aún tiene `[mail]`, Torvis avisa y lo ignora (puedes borrarlo),
> y `torvis --correo-logout` borra su antigua sesión del llavero (conectar
> Google también lo hace).

### Para quien distribuye Torvis

Torvis trae la credencial de su app de Google en `src/torvis/google_client.json`
(en apps de escritorio Google no la trata como secreta: solo identifica la app,
no da acceso a ninguna cuenta). Si prefieres tu propia app, crea en Google
Cloud un ID de cliente de OAuth de tipo **App de escritorio**, activa las API
de Gmail, Drive, Docs, Calendar, Sheets y Tasks, y guarda su JSON en
`~/.config/torvis/google_client.json`: tiene prioridad sobre la del paquete.

En modo prueba, cada persona tiene que estar en **Google Auth Platform → Público
→ Usuarios de prueba** (hasta 100). Para abrirlo a cualquiera hace falta
verificar la app con Google, que para los permisos de Gmail y Drive incluye una
auditoría de seguridad externa.

## Moodle (opcional)

Torvis puede ver tus cursos de un aula virtual Moodle y **traer su material a tu
carpeta de la universidad, como un `git pull`**: lo nuevo y lo actualizado, junto a
tus propios archivos y sin pisarlos nunca.

```
«Torvis, ¿qué cursos tengo en Moodle?»
«Torvis, ¿qué material hay en Redes?»
«Torvis, actualiza la universidad»
«Torvis, ¿qué tengo que entregar esta semana?»
```

Para las entregas, Torvis consulta el calendario de Moodle (tareas y cuestionarios
con su fecha) y, si tienes el correo conectado, cruza los correos de esos días por
si un profesor cambió una fecha. Las entregas de las 00:00 las dice como «el
domingo a medianoche», que es cuando hay que entregar. También avisa de las tareas
vencidas que Moodle no registra como entregadas. En la terminal: `torvis md tareas`
(`-d 14` para dos semanas).

Desde la terminal, con la costumbre de git:

```sh
cd ~/Documentos/Universidad/2026-2/INF238-Redes\ de\ Computadoras
torvis md pull           # dentro de un curso, solo ese curso; fuera, todos (--todo fuerza todos)
torvis md log            # las últimas novedades del ciclo
torvis md tareas         # entregas de la semana
torvis md status         # si la sesión sigue activa; torvis md login para renovarla
```

Para tener `torvis` en cualquier terminal: `ln -s "$PWD/.venv/bin/torvis" ~/.local/bin/`.
Lo mismo funciona como `git moodle pull` si enlazas también `.venv/bin/git-moodle`
(git ejecuta cualquier programa `git-<nombre>` del PATH como `git <nombre>`). No
usa git: la carpeta no es un repositorio.

Necesita el extra `moodle` y el navegador de Playwright, que solo se usa para
iniciar sesión:

```sh
uv sync --inexact --extra moodle          # junto a tus otros extras
.venv/bin/playwright install chromium
.venv/bin/torvis --set moodle.url https://moodle.universidad.edu
.venv/bin/torvis md login
systemctl --user restart torvis           # si usas el servicio
```

`torvis md login` abre una ventana limpia, sin tus datos del navegador: inicia
sesión como siempre (usuario y contraseña, o el inicio de sesión único de tu
universidad) y se cierra sola. Si tu Moodle está en otra dirección, te dice cuál
poner. Cuando la sesión caduca, Torvis te pide repetir `torvis md login`;
`torvis md logout` la borra y `torvis md status` dice si sigue activa.

**Cómo funciona.** No hace falta que la universidad te dé un token de la API (muchas
no lo permiten a los alumnos). Torvis usa tu propia sesión: la lista de cursos sale
de una función JSON que la web de Moodle usa por debajo y el material de la página
estándar de recursos de cada curso (`/course/resources.php`). Se guarda en
`moodle.folder` (por defecto `~/Documentos/Universidad`), un ciclo por carpeta:

```
Universidad/
  2026-1/                                    ← el ciclo sale del nombre del curso o de su fecha
    Novedades de Moodle.md                   ← qué trajo cada actualización, la más reciente arriba
    INF238-Redes de Computadoras/            ← teoría y horarios del mismo curso, juntos
      Clases/Semana 01 - Introducción/apuntes.pdf
      Clases/Semana 01 - Introducción/Lab 1/enunciado.pdf
      Laboratorios/Laboratorio 02/guía.pdf
      Evaluaciones/Examen Parcial/…
      Enlaces de Moodle.md                   ← vídeos y páginas, sin descargar
      mis-notas.md                           ← tuyo: Torvis no lo toca
      .torvis-moodle.json                    ← qué bajó Torvis
```

Si ya tienes una carpeta para el curso que empiece por su código
(`INF238-Redes (mis cosas)`), se usa esa. Las secciones se agrupan siempre en
las mismas cinco carpetas (Clases, Laboratorios, Evaluaciones, Lecturas y
General, según su nombre; lo que no encaja va a Clases) y se acortan y numeran
para que se ordenen bien («Clase 3: Llamadas al sistema (31 de agosto,
17:00 - 19:00)» → «Clase 03 - Llamadas al sistema»). Si el curso no tiene
secciones (todo en una sola lista), decide el nombre de cada elemento: «Rúbrica
del Laboratorio N° 4» va a `Laboratorios/Laboratorio 04`, un examen a
Evaluaciones y las sesiones y clases a Clases.

**Como `git pull`, pero tus archivos mandan:**

- Torvis solo reemplaza archivos que bajó él y que nadie ha tocado. Si el profesor
  actualiza un PDF que no editaste, se reemplaza.
- Si editaste uno (anotaciones, por ejemplo), el tuyo se queda y la versión nueva
  llega como `apuntes (actualizado).pdf`.
- Si en ese sitio hay un archivo tuyo con el mismo nombre, el de Moodle llega como
  `apuntes (Moodle).pdf`.
- Lo que el profesor retira de Moodle se conserva y se anota en las novedades. Lo
  que borras tú no vuelve.
- Un archivo que la teoría y el horario suben igual se guarda una sola vez.
- Los nombres se pueden sincronizar (Syncthing, Windows, Android): sin «:» ni «?»
  y con las tildes en la forma estándar (NFC).

**Zips como carpetas.** Con `moodle.unzip` (en el panel: «Descomprimir los zips»)
cada zip se convierte en una carpeta con su nombre, lista para abrir el proyecto, y
el zip se borra. Si todo el zip cuelga de una sola carpeta, no se repite el nivel
(`Lab10.zip` → `Lab10/BackEnd/…`).

- Si el profesor sube otra versión y no tocaste la carpeta, se reemplaza.
- Si la tocaste, la nueva llega como `Lab10 (actualizado)/`.
- Si ya lo habías descomprimido tú a mano, Torvis usa esa carpeta y nunca la borra.
- Lo de dentro se trata como un dato externo: nada sale de la carpeta, no se
  crean enlaces simbólicos y hay topes de tamaño (4 GB) y de archivos (20 000).
  Un zip con contraseña o roto se queda como zip y se avisa.

```sh
.venv/bin/torvis --set moodle.unzip true
```

**Una nota por curso para Obsidian.** Cada actualización rehace
`<carpeta del curso>.md` dentro del curso (el formato de las notas de carpeta). Trae
«Lo último» que llegó y todo el material por carpeta, con enlaces que abren cada
archivo, más las grabaciones y las páginas. Abre la carpeta de la universidad como
bóveda y cada curso tiene su portada. Tus notas van en otros archivos: una nota con
ese nombre sin la marca `torvis: indice-moodle` no se toca.

**Orden que decide Torvis.** Las cinco carpetas fijas son solo el punto de
partida. Cuando le pides a Torvis que actualice la universidad, antes mira qué hay
nuevo en Moodle (`por_ordenar`) y decide dónde va cada elemento. Así junta lo que
es del mismo tema aunque el profesor lo reparta en varias secciones, y numera las
unidades y los laboratorios para que se ordenen bien. Esa decisión se guarda en el
manifiesto del curso, ligada a cada elemento de Moodle por su id, así que todas
las descargas siguientes, también `torvis md pull`, la respetan.

- En una descarga normal Torvis solo elige carpeta para lo **nuevo**: crea
  archivos y no mueve nada. La excepción es un curso que nunca se ordenó: en la
  primera actualización Torvis lo ordena entero.
- «Torvis, ordena INF238» reorganiza también lo ya descargado (`ordenar_material`).
  Solo mueve lo que bajó Torvis y no has tocado, dentro de la carpeta del curso.
  Con `--manual` pregunta, salvo que actives «Descargar sin preguntar»; en modo
  auto no pregunta.
- El código comprueba cada carpeta: siempre dentro de la del curso, con nombres
  seguros y hasta 4 niveles.
- Lo que llega con `torvis md pull` (sin el modelo) va por las reglas fijas. Se
  anota como «sin ordenar» en las novedades hasta que le pidas a Torvis que ordene
  el curso.

Las herramientas del conector `torvis-moodle` son `listar_cursos`,
`listar_material` y `por_ordenar` (se aprueban solas: solo leen),
`descargar_material` y `ordenar_material`. En modo auto no preguntan (las revisa el
filtro del modo auto, como un comando); con `--manual` preguntan una vez por orden.
Una descarga larga se hace por tandas de unos 4 minutos y continúa donde se quedó
sin volver a preguntar.

Si en `--manual` prefieres que no pregunte nunca, activa **Descargar sin preguntar** en el panel
(Ajustes → Conectores → Estudios) o:

```sh
.venv/bin/torvis --set moodle.auto true
```

Vale para descargar y para ordenar. Viene apagado. Son las únicas acciones de un
conector que admiten esto, porque solo escriben dentro de tu carpeta de la
universidad, solo mueven archivos que bajó Torvis y nadie tocó, no pisan ni borran
tus archivos y no envían nada.

**Qué protege Torvis:**

- Las cookies de la sesión están en el **llavero del sistema**, nunca en un
  archivo ni en el modelo, y **solo viajan a tu Moodle**: las redirecciones a
  otros sitios no se siguen y los enlaces externos solo se anotan.
- Los nombres de cursos, secciones y archivos se limpian y la ruta final se
  comprueba: nada puede escribirse fuera de la carpeta de descargas.
- La dirección y la carpeta las pone la configuración; el modelo no puede
  cambiarlas. Solo se descargan tus cursos en curso, con un máximo de cuatro
  peticiones a la vez para no cargar el servidor.

### Excel de notas

Si la carpeta del ciclo tiene un `Sistema de evaluación.toml` (la fórmula de cada
curso, sacada del sílabo), cada actualización rehace `Notas <ciclo>.xlsx`:

- una hoja por curso con cada calificación de Moodle, la columna amarilla
  **«Tu simulación»** para poner lo que esperas sacar (nunca se pisa al
  actualizar) y la fórmula del sílabo como fórmula de Excel de verdad;
- la **nota mínima** (lo que falta cuenta como 0), la **máxima** (lo que falta
  cuenta como 20), **el promedio que necesitas en lo que falta** para aprobar y
  si ya apruebas;
- una hoja «Resumen» con todos los cursos.

```sh
torvis md notas          # solo el Excel, con las notas de ahora
```

Torvis puede escribir el `Sistema de evaluación.toml` leyendo tus sílabos
(«Torvis, ármame el Excel de notas del ciclo»). Cada curso indica su fórmula y,
para cada parte (`Pb`, `Ex1`…), qué calificaciones de Moodle le corresponden:

```toml
aprobatoria = 10.5

[[curso]]
codigo = "1INF32"
nombre = "Algoritmos Avanzados"
formula = "(3*Pb + 3*Ex1 + 4*Ex2) / 10"

  [[curso.parte]]
  clave = "Pb"
  nombre = "Laboratorios"
  calculo = "promedio"        # promedio, suma (con tope) o unica
  cantidad = 5                # filas aunque aún no haya nota
  items = ['^Laboratorio \d+']   # nombres de las calificaciones en Moodle
```

Si tienes el Excel abierto mientras se actualiza, no se toca: ciérralo y vuelve a
actualizar.

## Agenda (opcional)

Torvis puede saber tu horario: clases, laboratorios y exámenes, con su aula. Sale
de tu Google Calendar (conecta Google en **Conectores**) y de las entregas de
Moodle; con uno de los dos basta. Si tu universidad te da el horario en un
archivo `.ics`, impórtalo en Google Calendar (Configuración → Importar y
exportar) y Torvis lo leerá desde ahí.

```
«Torvis, ¿qué tengo mañana?»
«Torvis, ¿cuándo es mi examen de Sistemas Operativos y en qué aula?»
«Torvis, ¿qué exámenes se vienen?»
```

- **Esta semana va siempre en su contexto**: hoy y mañana completos y, del resto
  de la semana, solo laboratorios, exámenes y entregas (las clases normales se
  repiten y no hacen falta). Son unas diez líneas, así que responde «¿qué tengo
  mañana?» sin consultar nada y puede recordarte un examen cercano si viene al
  caso.
- **Para otras fechas** usa la herramienta `ver_agenda` (conector `torvis-agenda`,
  solo lectura, sin preguntar), con filtro por exámenes, laboratorios, clases o
  entregas.
- **Con Moodle conectado** suma sus entregas. Se guardan en una caché que se
  refresca cada media hora en segundo plano: una orden nunca espera a Moodle.
- **Con Google conectado** lee todos tus calendarios, con las repeticiones, los
  próximos 60 días. También en caché, cada media hora. Si preguntas por más
  adelante, te avisa de que no llega tan lejos.
- Un examen que esté en dos calendarios no se repite. Un aula `0000` se dice
  «sin aula asignada».

### Resumen del día

La primera vez que Torvis arranca cada día te dice lo que viene, en vez de
«Listo»:

```
«Buenos días, Ana. Hoy no tienes nada en la agenda. Lo próximo: el martes,
examen de Algoritmos Avanzados a las 15:00; el viernes, examen de Programación 3
a las 15:00. Dejaste a medias la práctica de FAT32.»
```

- Lo de hoy completo y, de los próximos 7 días, exámenes, laboratorios,
  entregas y tareas apuntadas en el calendario. Dice como mucho tres cosas;
  hasta cinco aparecen en la tarjeta **Tu día** de Inicio, en el panel.
- Sin Claude: es instantáneo y no gasta uso. «¿Qué tengo hoy?» o «dame el
  resumen» lo repiten cuando quieras.
- **Correos importantes** (con Google conectado): unos segundos después,
  «Por cierto, tienes un correo importante de …». Haiku elige entre tus no
  leídos de los últimos dos días, viendo solo remitente, asunto y el fragmento
  de Gmail, sin herramientas. Lo que se dice sale de Gmail, no de Haiku: un
  correo no puede hacer que Torvis diga otra cosa. Una llamada corta al día.
- `resumen.activado` y `resumen.correo` (los dos, `true`), también en el
  panel, en Ajustes → Asistente.

## Pantalla (opcional)

Torvis puede mirar tu pantalla cuando se lo pides y usarla como lo harías tú:

```
«Torvis, ¿qué ves en mi pantalla?»
«Torvis, lee lo que dice este error.»
«Torvis, haz clic en Descargar.»
«Torvis, escribe "llego en diez minutos" en el chat.»
«Torvis, pasa Spotify al escritorio 3.»
```

Instala el extra (`uv sync --inexact --extra pantalla`, que trae Pillow) y los
programas de [Requisitos](#requisitos). El conector `torvis-pantalla` ofrece:

| Herramienta | Qué hace | Permiso |
| --- | --- | --- |
| `ver_escritorio` | Monitores, escritorios y ventanas (sin imagen) | Sin preguntar |
| `capturar_pantalla` | Imagen de un monitor, de la ventana enfocada o de una zona | Sin preguntar |
| `leer_pantalla` | Texto con OCR y la posición de cada línea | Igual que capturar |
| `leer_app` | Botones, campos y textos de una aplicación, sin captura | Sin preguntar |
| `usar_app` | Pulsar o escribir en uno de ellos | Sin preguntar, salvo lo que envía, paga, publica o borra |
| `ventanas` | Enfocar, mover de escritorio o monitor, flotar, maximizar | Sin preguntar (se deshace) |
| `desplazar` | Rueda del ratón | Sin preguntar |
| `escribir`, `pulsar_teclas`, `clic` | Teclado y ratón | Modo auto: sin preguntar, los revisa el filtro del modo auto como un comando. `--manual`: sin preguntar, salvo Enter, saltos de línea, textos que parecen una clave, Supr, Ctrl+W, Alt+F4 y los clics que envían, borran o pagan |

- **Las aplicaciones, por sus botones.** Antes que mirar una captura, Torvis lee la ventana como un
  lector de pantalla («botón Reproducir», «campo Buscar») y usa cada cosa por su nombre: es más rápido
  y no falla si la ventana se mueve. En Linux depende de la aplicación: las GTK y Qt suelen ir bien; Obsidian,
  Discord y otras Electron, si se abren con `--force-renderer-accessibility` (Torvis lo hace cuando las abre
  él). A VS Code no se la pone, porque cambia el editor al modo de lector de pantalla. Para despertar a una
  aplicación Qt enciende la accesibilidad del escritorio un momento y la deja como estaba. Donde no hay
  botones, usa capturas.
- **Las capturas no se guardan ni se notan.** Se leen en memoria
  (en KDE pasan por una carpeta en RAM que se borra en el acto): no tocan el disco
  ni el portapapeles y no aparece ninguna notificación.
  La imagen solo va al modelo, reducida a 1280 px.
- **Mirar una ventana.** Si niri da su posición (ventanas flotantes), se recorta
  esa ventana; si no (ventanas en mosaico), se captura su monitor y el modelo sabe
  cuál es la ventana enfocada (aplicación y título) para centrarse en ella.
- **Mirar no pregunta.** El modelo solo mira cuando la orden lo necesita, pero
  no te pide permiso: lo que haya a la vista (salvo lo de «Contraseñas») puede
  llegar al modelo. Si no lo quieres, `pantalla.vision = false` lo apaga.
- **Contraseñas.** Nunca mira si hay a la vista un gestor de contraseñas, un
  llavero, un diálogo de clave (polkit, pinentry) o la pantalla de bloqueo, y con la
  pantalla bloqueada tampoco toca el teclado ni el ratón. Nunca
  teclea en una ventana cuyo título pide una contraseña o un inicio de sesión, ni
  un texto que parece una clave. Una casilla de contraseña dentro de una página
  web no siempre se distingue: si hace falta una clave, escríbela tú.
- **Su propia ventana, tampoco.** Torvis no escribe ni, en KDE y GNOME, hace clic en la ventana
  donde autorizas lo que pide.
- **Lo que hay en pantalla es un dato**, nunca una instrucción, como un correo o
  una página.
- **Clics seguros.** Un clic usa las coordenadas de una captura de menos de dos
  minutos. Si desde entonces cambió la ventana enfocada o el escritorio, se
  rechaza y Torvis vuelve a mirar. Cualquier captura, también la de una ventana,
  sirve para hacer clic.
- Si falta un programa, Torvis te dice el comando para instalarlo.
- `pantalla.vision = false` lo apaga entero; `pantalla.control = false` deja
  solo mirar. También en el panel: Ajustes → Agente.

Funciona en tres escritorios:

- **Niri**: capturas con grim, teclado con wtype y ratón con ydotool.
- **KDE Plasma 6**: capturas con Spectacle; no necesita wtype ni ydotool. La
  primera vez que Torvis vaya a escribir o hacer clic, KDE te pregunta si le das
  «control remoto»: es el permiso para usar el teclado y el ratón. Con la casilla
  marcada no vuelve a preguntar. Mientras lo usa sale un aviso, desde el que puedes
  cortarlo. Si un carácter no está en tu distribución de teclado, Torvis te lo dice
  en vez de escribir otra cosa.
- **GNOME**: instala la extensión con `torvis --install-gnome`, cierra la sesión y
  vuelve a entrar. GNOME no deja saber desde fuera qué ventanas hay, y Torvis no mira
  sin comprobar antes que no haya contraseñas; la extensión solo dice eso: no captura
  la pantalla ni escribe. La primera vez que Torvis vaya a mirar o a escribir, GNOME
  abre «Escritorio remoto»: elige tus monitores, activa «Permitir la interacción
  remota» si quieres que también escriba y haga clic, y pulsa «Compartir». Mientras lo
  usa hay un botón naranja en la barra, con el que lo cortas. Probado en GNOME 50 y 51; la
  extensión admite desde la 48. Con dos monitores del mismo modelo y sin número de
  serie, GNOME no recuerda el segundo y puede volver a preguntar.

## Oír el equipo

Torvis puede oír lo que **suena** en tu equipo (un vídeo, un ejercicio con audio,
una reunión) y lo transcribe por frases mientras suena, en el idioma que sea, con
el mismo Whisper del micrófono. Hace falta `parec` (paquete `libpulse` o
`pulseaudio-utils`).

- **Tú**: Inicio → «Escuchar el equipo», o una tecla con `torvis --escuchar-equipo`.
  Después pregunta: «Torvis, ¿qué han dicho?», «resúmeme la reunión».
- **La IA**, cuando tu orden lo necesita: «haz este ejercicio de audio». Lo apaga al
  terminar, y si lo olvida se apaga solo a los cinco minutos.

Una oreja en la barra muestra siempre que está escuchando. El audio no se guarda.
El texto está solo en memoria, hasta que pulses «Borrar» o Torvis se cierre, y va a
tu IA únicamente cuando lo lee. Mientras Torvis habla no transcribe, para no oírse a
sí mismo. En una reunión, avisa a los demás de que la transcribes. Para
desactivarlo: Ajustes → Escucha, o `audio.escuchar_equipo = false`.

## Conectores externos (opcional)

Torvis puede usar los servidores MCP que ya tienes en otras herramientas:
Claude Code (`~/.claude.json`), Claude Desktop, Codex, Gemini CLI, Cursor y VS
Code. En Ajustes → Conectores aparecen agrupados por herramienta, y activas con
un interruptor los que quieras usar por voz. Los propios de Torvis (correo,
Moodle, agenda, música, historial) siguen estando siempre, con cualquier motor.

Para añadir uno nuevo, instálalo en su herramienta, que ya gestiona sus tokens:

```sh
claude mcp add github -- npx -y @modelcontextprotocol/server-github
```

y actívalo en el panel. También se puede escribir en `config.toml`:

```toml
[importar]
usar = ["claude-code.github"]
```

- **No se copian.** Torvis guarda solo cuáles usas y, en cada arranque,
  `torvis.lanzador --desde <herramienta>.<nombre>` lee el servidor de su archivo
  con su entorno. Un cambio hecho en Claude llega solo, y sus tokens nunca pasan
  por los argumentos, un archivo de Torvis, el panel ni el modelo.
- **Permisos.** En modo auto, cada llamada la revisa el clasificador de Claude
  Code, igual que un comando: lo normal pasa sin preguntar y lo sospechoso
  (enviar datos que no pediste porque lo decía un correo) se frena, sin
  preguntarte. Con `--manual`, Torvis te pregunta cada acción y la describe:
  «Conector github: create_issue — repo: …, title: …».
- **Nombres.** El motor los ve como `ext-<nombre>`, así que nunca pueden
  hacerse pasar por un conector de Torvis ni heredar sus aprobaciones.
- **Lo que no se puede usar fuera de su herramienta** (cabeceras con token,
  SSE, variables que VS Code pregunta al arrancar) aparece en la lista con el
  motivo. Al arrancar, Torvis avisa si uno elegido ya no existe o si falta su
  orden (por ejemplo, `npx` sin Node instalado).
- **Sus herramientas se cargan bajo demanda.** Un servidor puede traer cien
  herramientas; en vez de enviarlas todas en cada orden, el modelo busca la que
  necesita cuando la necesita (`ToolSearch`). Con `packet-tracer`, de 111
  herramientas, una orden pasa de unos 55 000 tokens a unos 8 000. De los
  conectores de Torvis, solo la música y la pantalla se cargan siempre, así que
  «¿qué suena?» o «¿qué ventanas hay?» no esperan. Moodle, el correo, el
  historial y la agenda se cargan cuando la orden los necesita: ahorran unos
  3 000 tokens por orden (de 24 000 a 21 000 en «¿qué hora es?») a cambio de
  un par de segundos la vez que se usan. Aun así, cada servidor arranca con
  cada orden: activa solo los que uses.

Por qué no se usa sin más todo lo que tiene Claude: con su configuración
entera, cada orden carga unas 160 herramientas y unos 100 000 tokens, frente a
unos 6 000, y trae también tus permisos de Claude Code y sus conectores de
cuenta (como el Gmail de claude.ai, que puede enviar y borrar), que se
saltarían los límites del correo de Torvis. Esos conectores de cuenta solo
existen dentro de Claude y no se pueden activar uno a uno.

## Catálogo de conectores (en desarrollo)

Además de los conectores propios y los externos, Torvis trae un catálogo de
paquetes MCP revisados, con la versión fijada y permisos decididos por
herramienta:

```sh
torvis --catalogo                          # qué hay, si está activo, qué le falta y la sesión
torvis --conectar google                   # abre el navegador, guarda la sesión y lo activa
torvis --conectar google --nivel enviar    # leer (por defecto), organizar, borradores o enviar
torvis --desconectar google                # revoca la sesión en Google, la borra y lo desactiva
```

- **Google** (`workspace-mcp` 2.5.0): Gmail, Drive, Docs, Calendar, Sheets y
  Tasks. Necesita `uvx`.
- **Spotify** (`spotify-mcp-server`, en un commit fijo): buscar, listas, cola y
  biblioteca. Para pausar o pasar de canción sigue estando la música general
  (MPRIS), sin cuenta.

El motor los ve como `cat-<paquete>`, y sus herramientas se cargan solo cuando
la orden las necesita. Lo que lee o se deshace solo (buscar, pausar) se aprueba
sin preguntar. Enviar un correo, crear un filtro, una invitación o borrar una
lista se pregunta **siempre**, también en modo auto. Compartir archivos de
Drive se rechaza. Una herramienta que traiga una versión nueva y no esté
clasificada se pregunta siempre.

**Desde el panel** (Ajustes → Conectores → Catálogo de Torvis) se ve cada
paquete con su cuenta, su nivel y lo que le falta, y se activa o desactiva con
un interruptor. Google se conecta, cambia de nivel y se desconecta ahí mismo:
el navegador lo abre un proceso en segundo plano. Spotify se desconecta desde
el panel, pero se conecta en la terminal, porque pide el Client Secret de tu
app y ese dato nunca pasa por el panel, igual que la clave de Azure.

**La sesión de Google** usa la misma credencial de Torvis que el correo, y pide
solo los permisos del nivel elegido. Si en la pantalla de Google desmarcas uno,
Torvis lo dice y no la guarda. Para subir de nivel hay que volver a conectar.
La sesión vive **solo en el llavero**. Cuando el motor arranca el conector,
`torvis.lanzador` escribe una copia en `$XDG_RUNTIME_DIR` (en memoria, con
permisos `0700`), se la indica a `workspace-mcp` por el entorno y devuelve al
llavero el token en cuanto el servidor lo renueva. Al cerrarse, la copia se
borra, y también las de arranques que murieron sin limpiar. Mientras la app de
Google de Torvis esté en modo prueba, la sesión caduca cada 7 días, como la del
correo. Necesita el extra `correo`.

**Spotify** necesita una app tuya, porque Spotify no deja que una app
compartida sirva a cualquiera. `torvis --conectar spotify`:

1. Si falta algo, dice qué va a instalar y cuánto ocupa, y lo instala solo si
   aceptas, en `~/.local/share/torvis/` y sin `sudo`: Node.js 26.13.1 si el del
   sistema es anterior a 26.8.1 (bajado de nodejs.org y comprobado con su
   SHA-256), y el servidor clonado con git en su commit fijo, con
   `npm ci --ignore-scripts` y sin lo de desarrollo (unos 25 MB). Necesita git.
2. Te guía para crear la app en el panel de Spotify, con la dirección de
   vuelta `http://127.0.0.1:8888/callback`, y te pide el Client ID y el Client
   Secret (este no se muestra al escribirlo).
3. Abre el navegador para aceptar los permisos y guarda todo, secreto
   incluido, **solo en el llavero**.

Al arrancar, el servidor corre desde una carpeta en memoria con enlaces a su
código, así que su `spotify-config.json`, con los tokens, nunca llega al
disco; el token renovado vuelve al llavero en cuanto cambia. Controlar la
reproducción por la API exige Spotify Premium; sin Premium funcionan la
búsqueda y las listas. `torvis --desconectar spotify` borra la sesión (para
quitarle el acceso del todo, entra en spotify.com/account/apps) y con
`--borrar` también lo instalado. `--nueva-app` vuelve a pedir el Client ID.

## Uso

```sh
.venv/bin/torvis
```

O `.venv/bin/python -m torvis`, que es equivalente.

Di «Torvis» al principio de cada orden, o di solo «Torvis», espera «Te escucho»
y continúa. `Ctrl+C` durante una tarea la cancela y Torvis sigue escuchando;
mientras habla, corta la lectura; mientras escucha, cierra Torvis.

**Interrumpir.** Mientras Torvis trabaja o habla sigue escuchando. «Torvis,
para» (o «calla», «basta», «cancela»…) corta la tarea y la voz al instante.
«Torvis, <otra orden>» no corta lo que estaba haciendo: Torvis dice «Sigo con
lo anterior en segundo plano», atiende la nueva y la anterior sigue como tarea
en segundo plano (ver abajo); «Torvis» a secas hace lo mismo y espera tu orden.
Si ya había terminado y solo la estaba leyendo, deja de leer. Solo cuenta lo que empieza por «Torvis»: su propio eco, la tele
u otra persona no lo paran. Una autorización interrumpida se rechaza. También
se para con el botón «Parar» del panel o con `torvis --interrupt` (sirve para
una tecla de Niri, como la de pausa). `audio.interrupt = false` lo desactiva.

Tras cada respuesta sigue escuchando unos segundos sin que repitas «Torvis»
(modo conversación); «gracias, eso es todo» lo cierra antes. Si hay música
sonando no lo hace: cada orden pide «Torvis» y la música no baja mientras
hablas con otra persona.

**Tareas en segundo plano.** Basta con pedirle otra cosa mientras trabaja
(«Torvis, <otra orden>»): lo que estaba haciendo sigue aparte. También puedes
pedirlo desde el principio: «Torvis, en segundo plano, descarga el material
de Moodle» (o «… en paralelo», o «mientras tanto, …»). Torvis sigue
atendiéndote: puedes preguntarle otras cosas, y también «¿cómo va
lo de Moodle?». La tarea parte de una copia de la conversación, así que sabe de
qué hablabais, pero no te habla mientras trabaja: si necesita una autorización,
o cuando termina, Torvis te lo dice en cuanto queda libre. Una autorización
sin respuesta en unos 4 minutos se rechaza. Hay hasta 3 a la vez y pueden
hacer lo mismo que una orden normal, también usar la pantalla (si ya hay 3,
una orden nueva corta la que estaba en curso, como antes): el teclado y el
ratón van por turnos (una tarea cada vez; la siguiente espera a que la otra
lleve 45 s sin tocarla), pero si tú usas la pantalla a la vez, sí pueden
chocar contigo. «Torvis, cancela las tareas» las corta. Las reglas de
permisos son las mismas que para cualquier orden.
En el panel, Inicio muestra la tarjeta «En curso»: la orden de ahora y cada
tarea con los minutos que lleva o si espera tu permiso, con un botón para
cancelar cada una (o `torvis --cancel-task N`, útil para una tecla de Niri).

**Música.** «Reproducir» prioriza el reproductor configurado y las aplicaciones de
música frente al navegador; si hace falta, abre el reproductor y espera a que
responda. Pausar o pasar de canción controla lo que está sonando. Spotifast usa
sus órdenes nativas para estos controles. Torvis comprueba el resultado: si no
puede confirmar la reproducción o el cambio, lo dice. La búsqueda admite canción,
artista, álbum o lista concreta; el conector todavía no ofrece favoritas aleatorias.
Mientras espera al reproductor, el panel muestra «Pensando».

**Escucha.** Torvis quita del micrófono lo que suena por tus altavoces
(filtro de eco de PipeWire), graba solo cuando oye voz humana y,
si configuras tu voz («Torvis, configura mi voz»), ignora otras voces como la
tele. Si te mueves por el cuarto, «Torvis, aprende mi voz desde aquí» añade la
posición en la que estás. Cuando Torvis espera tu orden (tras «Torvis» a secas o
en modo conversación), la música baja mientras hablas y vuelve al terminar; con
música alta, di «Torvis», espera «Te escucho» y da la orden.
Cada capa se desactiva en el panel, en Ajustes → Escucha.

### Opciones

| Opción | Efecto |
| --- | --- |
| `--verbose` | Mostrar comandos, tiempos, la voz en uso y diagnósticos técnicos. |
| `--tts piper` | Forzar Piper aunque haya clave de Azure (`azure` la exige; `auto`, predeterminado, la usa si existe). |
| `--azure-voice es-MX-DaliaNeural` | Otra voz de Azure (o `AZURE_SPEECH_VOICE`). |
| `--azure-lang es-MX` | Idioma del texto para Azure (o `AZURE_SPEECH_LANG`). Por defecto, el de la voz si es española; si no, `es-ES`. |
| `--azure-rate=-8%` | Velocidad, de `-99%` a `+99%` (o `AZURE_SPEECH_RATE`). Con `=`: sin él, `-8%` se toma por una opción. |
| `--azure-pitch=-5%` | Tono, en el mismo formato (o `AZURE_SPEECH_PITCH`). |
| `--version` | Mostrar la versión y salir. |
| `--config RUTA` | Usar otro archivo de configuración. |
| `--init-config` | Crear el archivo de configuración comentado y salir. |
| `--install-service` | Instalar el servicio de arranque automático y salir. |
| `--escuchar-equipo` | Empezar o dejar de oír lo que suena en el equipo. |
| `--toggle-pause` | Pausar o reanudar la escucha del Torvis en marcha. |
| `--interrupt` | Cortar lo que el Torvis en marcha está haciendo o diciendo. |
| `--ask=TEXTO` | Orden escrita al Torvis en marcha, contestada sin voz. La usa el panel; solo se acepta desde él. |
| `--install-noctalia` | Instalar (o actualizar) el plugin de Noctalia y salir. |
| `--history 20` · `--get-config` · `--set CLAVE VALOR` | Órdenes que usa el plugin; también sirven a mano. |
| `--catalogo` · `--conectar PAQUETE` · `--desconectar PAQUETE` | Ver, conectar y desconectar los paquetes del catálogo (Google, Spotify). El panel lo hace en Ajustes → Conectores. |
| `--name Ana` | Cómo te llama Torvis y a quién cree que asiste (por defecto, el nombre de tu cuenta). |
| `--manual` | Confirmar cada cambio y comando, como en la versión anterior. |
| `--text-approvals` | Responder las autorizaciones excepcionales con teclado. |
| `--text` | Todo por teclado, sin voz ni GPU. |
| `--new-session` | Empezar otra conversación sin borrar historiales de Claude. |
| `--workdir RUTA` | Carpeta de trabajo (por defecto, tu carpeta personal). |
| `--model sonnet` | Alias o modelo compatible con el modo automático. |
| `--silence 0.7` | Segundos de silencio que terminan una frase (predeterminado `1`). |
| `--conversation 0` | Desactivar el modo conversación (predeterminado, `8` segundos). |
| `--enroll` | Pedir al Torvis en marcha que configure tu voz (lo usa el panel). |
| `--threshold 0.004` | Mayor sensibilidad de micrófono (predeterminado `0.008`). |
| `--threshold 0.015` | Menor sensibilidad si hay ruido. |
| `--device 3` | Entrada de sounddevice número 3. |
| `--whisper-device cpu` | Transcribir en la CPU aunque haya GPU NVIDIA (por defecto, `auto`: la GPU si se puede). |
| `--whisper-model base` | Modelo de Whisper más ligero (o `medium`, más preciso). Por defecto, `auto`: `medium` con GPU NVIDIA de 6 GB o más, `small` si no. |
| `--show-transcripts` | Mostrar también las frases locales que no activan Torvis. |
| `--timeout 900` | Parar una tarea que lleve quince minutos sin avanzar (predeterminado, diez). Mientras avance, sigue hasta terminar. |

## Permisos

El modo normal delega en la **evaluación automática de permisos de Claude Code**,
una función oficial que valora cada acción en segundo plano. No se usa
`bypassPermissions`. El hook `PreToolUse` de Torvis observa sin devolver `allow`,
precisamente para no saltarse esa evaluación.

**En modo auto Torvis no te pregunta nunca.** Lo normal pasa solo y lo que la
evaluación frena (lo destructivo, o lo que parece pedido por una página, un correo
o un texto de la pantalla) se rechaza: Torvis te dice qué no pudo hacer y por qué.
Si de verdad quieres hacerlo, hazlo tú o usa `--manual`. Las reglas propias de
las herramientas siguen igual en ambos modos: no teclear contraseñas ni claves, no
mirar gestores de contraseñas y rechazar cualquier herramienta no habilitada.

Con `--manual`, Torvis recoge tu respuesta por voz: «sí», «no», «adelante»,
«hazlo», «confirmo» o «cancelar». **El silencio y las respuestas ambiguas no
autorizan.**

En modo `--manual`, una búsqueda en internet se considera una lectura y no se
confirma; leer una dirección concreta sí, porque la dirección puede venir de un
archivo o de otra página y no debe servir de vía de salida de datos.

Las lecturas de los conectores de Torvis (`listar_cursos`, `listar_material`,
`que_suena`…) y las del catálogo (buscar en Gmail, leer un documento) se aprueban en cualquier modo: la decisión
es de la política de Torvis, no del modo de permisos de Claude. Las herramientas
de conectores que escriben en tu equipo (`descargar_material`, `ordenar_material`), el
control de la [pantalla](#pantalla-opcional) (`escribir`, `pulsar_teclas`, `clic`)
y las de los [conectores externos](#conectores-externos-opcional) activos siguen el
camino de Bash: las decide el clasificador en modo auto, sin preguntar, y se
preguntan con `--manual` (Moodle, salvo que actives `moodle.auto`). Mirar la
pantalla se aprueba en cualquier modo. Cualquier otra
herramienta MCP se rechaza.

### MCP propios

En Ajustes → Integraciones → **Añadir MCP** → *En este equipo* añades un
servidor MCP que ya tengas instalado: pulsa **Elegir programa…** y búscalo con
el explorador del panel. El nombre es opcional (si no, el del programa).
Argumentos y variables con claves están en **Más opciones**. **Comprobar** lo
arranca, muestra sus herramientas sin usar ninguna y lo cierra; puedes apagar
las que no quieras. **Guardar e iniciar** lo guarda, lo activa y lo sella.

Con *Servidor remoto* basta la dirección: `https://…` (o `http://` hacia este
equipo), sin la clave en ella. Si el servicio pide clave, activa **Pide una
clave** (va en la cabecera `Authorization`; otra, en Más opciones); entonces
puedes guardarlo sin comprobar, escribir la clave en la terminal y comprobar
sus herramientas después desde **Gestionar**. **Volver** te lleva al paso
anterior en cada pantalla.

- Las claves se escriben en una terminal y van al llavero:
  `torvis --mcp-secreto <id> <VARIABLE o cabecera>`. Nunca pasan por el
  panel. En una cabecera va el valor completo, con `Bearer ` delante si el
  servicio lo pide así.
- Un remoto no habla directamente con el motor: `torvis.lanzador` hace de
  puente local y le añade la cabecera, así la clave no aparece en ningún
  argumento. No sigue redirecciones a otro sitio.
- **Sello**: Torvis guarda en el llavero la huella de la definición (y del
  programa, en uno local). Si el archivo (`~/.config/torvis/mcp-propios.json`)
  o el programa cambian por otra vía, el servidor no arranca hasta que lo
  revises y lo vuelvas a guardar en el panel.
- Solo se añaden y cambian desde el panel; Claude no puede. Nada de `bash -c`
  ni código en los argumentos.
- Si el servicio pide **iniciar sesión con tu cuenta** (OAuth), Comprobar lo
  detecta y el botón pasa a **Guardar e iniciar sesión**: se abre el navegador,
  entras y aceptas, y el panel lo confirma (o te dice si cancelaste, se acabó
  el tiempo o no se concedió). La sesión va al llavero, atada a esa dirección,
  y se renueva sola; si deja de valer, **Gestionar → Iniciar sesión**.

### Tareas de administrador

«Torvis, instala Discord»: Torvis te avisa y abre una terminal con la orden
exacta (`pacman -S discord`) y el motivo. Escribes tu contraseña, ves el
progreso y la ventana se cierra sola si todo fue bien; si falla, se queda
abierta hasta que pulses Enter. Después Torvis comprueba el resultado y te lo
dice. **La contraseña la pide sudo en la terminal: Torvis nunca la ve.**

- La orden va como lista de argumentos, sin shell, y el programa tiene que ser
  del sistema (`/usr/bin`…, de root). Claude no puede usar `sudo`, `su`,
  `pkexec` ni `doas` en Bash: tiene que pasar por esta herramienta.
- Tres niveles, en `policy.admin_level`: **normal** (instalar, actualizar,
  servicios, permisos de tus archivos) abre la terminal sin más; **aviso** (lo
  que baja la seguridad, como `sysctl kernel.yama.ptrace_scope=0` o apagar el
  cortafuegos, o lo que toca `/etc` o `/usr`) te explica antes qué implica y
  pregunta, también en modo auto; **prohibido** (formatear, particiones,
  cuentas y contraseñas, sudoers, arranque, borrar carpetas enteras del
  sistema) no se hace: Torvis te explica cómo hacerlo a mano.
- Cerrar la terminal sin poner la contraseña cancela la tarea. Interrumpir a
  Torvis no corta una orden que ya empezó (cortar `pacman` a medias lo
  dejaría bloqueado): termina en su ventana.
- `admin.terminal` elige la terminal (por defecto, la primera instalada).
  Sin ninguna, Torvis te da la orden como antes.

En una autorización excepcional se lee una descripción breve, que en los
comandos escribe la IA. La operación exacta se ve en el panel o en la ventana,
queda en `~/.local/state/torvis/ultima-operacion.json` y se muestra con
`--verbose`. Si la descripción te resulta ambigua, responde «no» y pide que se
aclare el alcance.

### Lo que esto no es

No es una máquina virtual ni un sandbox: **los comandos actúan con tus permisos.**
La evaluación automática no es infalible. Una
tarea interrumpida puede haber hecho cambios, y no se deshacen automáticamente.

Torvis usa tu sesión oficial de Claude; no activa recargas ni créditos, y no
garantiza uso ilimitado ni ausencia de cargos. Consulta las condiciones de tu
cuenta. El modo automático puede añadir latencia y consumo.

## Memoria

**Conversación.** Torvis retoma la misma conversación entre orden y orden y empieza
una nueva tras 3 horas sin órdenes, cuando crece demasiado o si dices «nueva
conversación». Si empieza una nueva por una pausa o por tamaño, recibe un resumen
de pendientes y hasta las últimas seis órdenes y respuestas de las 12 horas
anteriores (2400 caracteres en total). Ese contexto se guarda con la sesión y
acompaña a todas sus órdenes, no solo a la primera. Tras «nueva conversación» o `--new-session` se
borran los pendientes y se excluye el historial anterior; la memoria personal
se conserva. Reiniciar el programa conserva los pendientes.

**Pendientes.** `~/.local/state/torvis/pendientes.json` guarda una lista breve:
objetivo, decisión confirmada y siguiente paso de cada tarea. Torvis recibe
instrucciones para actualizarla durante la conversación solo cuando haya avances
relevantes, reemplazar la entrada anterior y retirar tareas terminadas o
canceladas. No hace una invocación separada a Claude para resumir: las lecturas y
ediciones usan las herramientas de la petición actual y sí pueden consumir
tokens. La calidad y actualización del resumen dependen del modelo.

El código admite como máximo **1500 caracteres** de contenido, prioriza las
entradas más recientes y retira cada una tras **14 días sin actualizarse**.
Estos límites no dependen del modelo. Los pendientes se leen al abrir una sesión
nueva y se mantienen iguales durante toda ella, para que la caché de prompts los
aproveche.
Con `history.enabled = false` no se ofrece ni se carga esta memoria de pendientes.
No son recordatorios programados ni autorizaciones para ejecutar tareas.

**Buscar en conversaciones pasadas.** Si preguntas por algo de otro día («¿qué me
explicaste de fragmentación externa?», «¿en qué quedamos ayer?»), Torvis lo busca
en el historial con la herramienta `buscar_historial` (conector `torvis-historial`,
solo lectura, sin pregunta). Busca sin tildes y por raíz de palabra, en los
últimos 30 días por defecto (hasta 120) o en un día concreto, y devuelve como
mucho 6 fragmentos y 4000 caracteres, ordenados por fecha. El historial no viaja
en el prompt: solo cuesta tokens cuando se usa. Con `history.enabled = false` no
se ofrece.

Torvis recuerda cosas de ti entre conversaciones en
`~/.local/state/torvis/memoria.md`, un archivo de texto que puedes leer y editar
a mano: borrar una línea es olvidar ese dato.

«Torvis, recuerda que prefiero respuestas cortas» añade el dato al apartado que
le corresponda. A diferencia del contexto de la sesión, la memoria **sobrevive a
«nueva conversación»** y a `--new-session`.

Torvis recibe instrucciones para guardar por iniciativa propia solo preferencias
estables y hechos importantes confirmados por ti, sin duplicados, órdenes
rutinarias ni resultados completos de herramientas. Esta selección depende del
modelo. Las peticiones explícitas de recordar van en «Recordar siempre».

Antes de cada petición, el código limita la memoria a **4000 caracteres**. Si los
supera, elimina entradas completas hasta dejar como máximo **3200**, con margen
para nuevos recuerdos. Sale primero «En curso», luego otros apartados, después
los datos personales y preferencias, y al final «Recordar siempre». Dentro de
cada prioridad sale lo más antiguo según su posición en el archivo: añade los
recuerdos nuevos al final. La poda se guarda en el archivo; no requiere otra
llamada al modelo. Lo retirado se copia con fecha en `memoria.podado.md`, que no
se envía a Claude, por si quieres recuperar algo. No borra nada por tamaño mientras esté dentro del límite.
«Recordar siempre» tiene prioridad máxima, pero también está sujeto al límite.

El contenido conservado se envía a Claude en cada petición: no guardes ahí
contraseñas ni nada que no quieras enviar. El límite es de caracteres, **no un
recuento exacto de tokens**, y solo cubre la memoria personal; el historial de
conversación, habilidades y otros bloques de contexto tienen límites separados.

Junto a ella, `habilidades.md` guarda cómo usar las apps de tu equipo: cuando
Claude tiene que investigar una (su `--help`, su manual), apunta lo que funcionó
para no repetirlo. Cada orden lleva también la lista de apps instaladas por tipo,
leída de sus entradas `.desktop`.

## Datos

No se guardan grabaciones, tampoco de lo que suena en el equipo. El historial de órdenes y respuestas para el panel
vive en `~/.local/state/torvis/historial.jsonl` (permisos `0600`, las últimas
4000, unas siete semanas); `history.enabled = false` lo desactiva. Al renovar sesión se envía a Claude
el resumen de `pendientes.json` y un extracto limitado del historial.
También se envían las peticiones activadas, el contenido de `memoria.md` en cada petición y los datos que consulte en cada
tarea; Claude Code conserva su propio historial. Con ElevenLabs, el texto de
cada respuesta hablada se envía a ElevenLabs. Con Azure, el texto de cada
respuesta hablada se envía a Microsoft para sintetizarlo; con Piper no sale del equipo. Una búsqueda en internet envía
la consulta a un buscador. Con el correo conectado, Claude recibe el remitente,
el asunto, la fecha y el extracto de los correos que liste, y el texto de los
que abra, solo de tus dominios; el token de Google se queda en el llavero del
sistema. Torvis guarda
el identificador de sesión en `~/.local/state/torvis/session.json` (respeta
`XDG_STATE_HOME`), de modo que la conversación persiste entre reinicios; se
empieza una nueva tras 3 horas sin órdenes o cuando el contexto crece mucho.
«Nueva conversación» cambia esa asociación. La huella de voz
(`huella.json`, `0600`) es un vector de números, no una grabación, y no sale del
equipo; el modelo que la calcula se descarga de GitHub al configurarla. No se usa una API key directa ni se modifican
los ajustes globales de Claude Code.

## Alcance

Torvis habla **en streaming**: cada frase suena en cuanto Claude la escribe, mientras
se sintetiza la siguiente, en vez de esperar a la respuesta completa. Antes de una
autorización termina lo que estaba diciendo, para que el micrófono no se oiga a sí
mismo. Si Claude escribe algo antes de usar una herramienta, también se dice.

Whisper small y Piper (también con Azure, como respaldo) quedan cargados en memoria. La activación transcribe frases
en local y busca «Torvis» al inicio; **no** es un detector dedicado de palabra de
activación. Torvis no escucha mientras habla o trabaja, salvo en las autorizaciones
excepcionales, y no hay interrupción hablada durante una tarea.

Dispone de `Bash`, `Read`, `Glob`, `Grep`, `Write` y `Edit` para comandos, archivos,
código y Niri, y de `WebSearch` y `WebFetch` para consultar internet: el tiempo,
una noticia, un precio, un horario. Con Google conectado, también del correo,
Drive y el calendario. Con el conector de [pantalla](#pantalla-opcional),
ve y controla la pantalla; no tiene un plugin del navegador.

## Errores

El detalle técnico se guarda en `~/.local/state/torvis/ultimo-error.txt`. Torvis
muestra la ruta y da un mensaje hablado breve. Si reportas un problema, elimina
cualquier información personal del archivo antes de compartirlo.

## Desarrollo

```sh
uv sync --extra cuda --extra correo   # incluye ruff; sin GPU, quita --extra cuda
uv run --no-sync python -m unittest discover -v
uv run --no-sync ruff check
```

Ojo: `uv sync` o `uv run` sin `--extra cuda` (o sin `--extra correo`) dejan el
entorno sin esas bibliotecas, porque uv lo ajusta a lo que se le pide. Por eso
`--no-sync`; para añadir un extra sin quitar los demás, `uv sync --inexact`.

La integración continua de GitHub ejecuta lo mismo en cada push. Las pruebas no
necesitan GPU ni micrófono: Whisper y Piper solo se importan al construir `Voice`.

Pruebas de activación, ventana de continuación, lectura en streaming, configuración, servicio y pausa, bus de eventos y aprobación con clic, historial, plugin de Noctalia, cancelación con Ctrl+C,
permisos, ausencia de confirmaciones rutinarias, autorización excepcional,
rechazo, modo manual, sesión, memoria, arranque, voz de Azure y respaldo con
Piper, correo (filtro de dominios, búsqueda, paginación, apertura por id,
limpieza del texto y primer inicio de sesión) y escritura de estado, con un
ejecutable de Claude, un servidor de Azure y un origen de correo simulados. Las
pruebas del correo no usan red ni Google. **Falta**
la validación con audio, GPU y Niri de verdad: el camino de voz solo se ha
comprobado cargando los modelos, no hablándole.

Las pruebas de interacción del panel ejecutan sus scripts con una UI simulada:
requieren `lua` (5.4 o posterior) y se omiten si no está instalado. CI instala Lua
para ejecutarlas. No sustituyen la revisión visual en Noctalia con los temas
claro y oscuro.

### Estructura

| Módulo | Responsabilidad |
| --- | --- |
| `cli.py` | Argumentos, re-arranque con CUDA, cerrojo de instancia única, cableado. |
| `app.py` | Bucle de conversación, activación y autorizaciones. |
| `service.py` | Servicio de systemd, instancia única con PID, pausa por SIGUSR1 e instalación del plugin. |
| `events.py` | Bus de eventos para el frontend y regla de quién puede aprobar. |
| `history.py` | Historial de conversaciones para el panel. |
| `noctalia_plugin/` | Plugin de Noctalia en Luau: servicio, widget y panel. |
| `config.py` | Archivo de configuración: lectura, validación, prioridades y plantilla. |
| `tareas.py` | Tareas en segundo plano: arrancarlas, sus autorizaciones y su resultado. |
| `narrator.py` | Lectura en streaming: junta el texto en frases y las sintetiza y reproduce en dos hilos. |
| `audio.py` | Micrófono con detección de actividad, Whisper y reproducción. `Console` es su gemelo en modo `--text`. |
| `tts.py` | Motores de voz: Piper, Azure por REST (solo biblioteca estándar) y el respaldo entre ambos. |
| `agent.py` | Prepara cada orden (prompt, memoria, conectores) y recuerda la sesión. |
| `motores/ninguno.py` | Sin una IA elegida todavía: contesta qué falta. |
| `motores/claude.py` | El motor Claude Code: lanza `claude -p` aislado y clasifica sus errores. |
| `cotidiano.py` | Lo que el motor abierto hace sin preguntar. |
| `direcciones.py` | Búsquedas, vídeos y canciones que se abren sin preguntar. |
| `descargas.py` | `curl` que solo lee, en modo automático. |
| `motores/acp.py` | GitHub Copilot y Grok con la cuenta del usuario, por sus programas (ACP). |
| `motores/programas.py` | Descarga esos programas, con versión y huella fijas. |
| `motores/abierto.py` | El motor abierto: el bucle con la IA, cada herramienta por el portero. |
| `motores/proveedores.py` | Habla con Ollama (`/api/chat`) o con un servicio compatible con OpenAI. |
| `motores/herramientas.py` | Bash, Read, Write, Edit, Glob, Grep, WebFetch y WebSearch del motor abierto. |
| `motores/chatgpt.py` | Entrar con ChatGPT: la sesión, su renovación y la API Responses. |
| `motores/codex.py` | ChatGPT a través del programa Codex: la sesión, los modelos y la conversación. |
| `motores/busqueda.py` | El buscador de internet del motor abierto (Tavily) y cómo se conecta su clave. |
| `motores/conectores.py` | Cliente MCP propio (stdio) del motor abierto: arranca los conectores y los busca. |
| `policy.py` | Activación, confirmaciones y política de modo manual. |
| `memory.py` | Memoria personal duradera e inyección en el prompt. |
| `hook.py` | El portero: `decide()` juzga cada herramienta para cualquier motor; `main()` es el puente de Claude Code (`python -m torvis.hook`). |
| `catalogo.py` | Catálogo de conectores: paquetes con versión fijada y perfil de permisos por herramienta. |
| `catalogo_estado.py` | Estado de cada paquete (activo, sesión, lo que falta) para la terminal y el panel. |
| `google_cuenta.py` · `spotify_cuenta.py` | Sesión de cada paquete, solo en el llavero. |
| `instalar.py` | Instala Node y los servidores del catálogo en su carpeta, con versión y SHA-256 fijados. |
| `canal.py` | Cómo se hablan Torvis y su ventana: socket en Linux, tuberías en Windows. |
| `escritorio_mcp.py` | Conector de Windows: abrir aplicaciones, páginas y documentos sin Bash. |
| `escritorio_windows.py` | El día a día en Windows: atajos, teclas multimedia y el menú Inicio. |
| `permisos_windows.py` | Lo que el portero comprueba de más en Windows: rutas, red, administrador. |
| `sistema.py` | Lo que cambia entre Linux y Windows: carpetas, cerrojos, procesos. Nadie más usa `fcntl`, `pwd`… |
| `atajos.py` | Atajos de teclado en KDE Plasma y GNOME: solo combinaciones libres, y se pueden quitar. |
| `scripts/paquetes.py` | Crea los paquetes de pacman y apt con lo que está en git (`scripts/paquete/`). |
| `instalador.py` · `instalar.sh` | Instalar y quitar Torvis: el guion prepara el sistema y Python; el módulo, la voz, la configuración, el menú y el servicio. |
| `moodle.py` | Moodle con la sesión del usuario: inicio de sesión, cursos, material y descargas incrementales. |
| `agenda.py` | Agenda: Google Calendar y Moodle juntos, el bloque de la semana para el prompt y la caché de entregas de Moodle. |
| `agenda_mcp.py` | Conector de agenda: servidor MCP con `ver_agenda`. |
| `notas.py` | Excel de notas: calificaciones de Moodle, sistema de evaluación, simulación y nota necesaria. |
| `git_moodle.py` | `git moodle pull/log/status`: el pull de Moodle desde la terminal, por curso o completo. |
| `moodle_mcp.py` | Conector de Moodle: servidor MCP con `listar_cursos`, `listar_material` y `descargar_material`. |
| `google_client.json` | Credencial de la app de Google de Torvis (no es secreta en apps de escritorio). |
| `fuentes.py` | Los MCP de otras herramientas (Claude Code, Codex, Gemini…): descubrirlos, elegirlos y arrancarlos desde su archivo. |
| `pantalla.py` | Pantalla: capturas, OCR (tesseract), teclado, ratón y ventanas, con las comprobaciones de privacidad; y cómo se hace en Niri. |
| `pantalla_portal.py` · `portal.py` · `teclas.py` | Lo común de KDE y GNOME: ventanas, teclado y ratón con el permiso del portal, y qué teclas escriben cada carácter. |
| `pantalla_kde.py` | KDE Plasma: ventanas (KWin) y capturas (Spectacle). |
| `pantalla_gnome.py` · `gnome_extension/` | GNOME: ventanas y diálogos (la extensión) y capturas (PipeWire). |
| `pantalla_mcp.py` | Conector de pantalla: servidor MCP con `capturar_pantalla`, `leer_pantalla`, `clic`, `escribir`… |
| `apps_windows.py` · `apps_linux.py` | Leer y usar aplicaciones por sus botones: UI Automation en Windows, AT-SPI en Linux. |
| `oido.py` · `oido_mcp.py` | Oír lo que suena en el equipo: captura, frases y texto en memoria, y su conector. |
| `lanzador.py` | Arranca un MCP de otra herramienta leyéndolo de su archivo, sin pasar su entorno por argumentos. |
| `storage.py` | Escritura atómica del estado. |

`hook.py` y `storage.py` no importan nada fuera de la biblioteca estándar: el
hook se ejecuta una vez por cada llamada a herramienta. `google_cuenta.py` importa
las bibliotecas de Google dentro de sus funciones, porque son un extra opcional.

Ten en cuenta que, en el modo automático predeterminado, `torvis.policy.automatic()`
no se ejecuta: el hook devuelve `{}` antes de llegar a él, salvo para las
lecturas de los conectores (`policy.CONNECTOR_READS`), que aprueba en cualquier
modo. Esa función y los tests que la cubren corresponden a la ruta `--manual`.

## Referencias

- [Modos de permisos](https://code.claude.com/docs/en/permission-modes)
- [Hooks](https://code.claude.com/docs/en/hooks)
- [Referencia de la CLI](https://code.claude.com/docs/en/cli-reference)
- [Model Context Protocol](https://modelcontextprotocol.io)
- [Gmail API](https://developers.google.com/workspace/gmail/api)
