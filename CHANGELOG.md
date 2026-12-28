# Registro de cambios

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).

## [No publicado]

## [2.2.0-beta.8] - 2026-12-28

- **Integraciones sin terminal en la ventana de Torvis.** Spotify se conecta pegando el Client ID y el
  Client Secret de tu app (con los pasos para crearla y la dirección de vuelta para copiar); lo que falta
  se instala al conectar. Moodle tiene «Iniciar sesión», que abre su ventana y avisa al terminar, y
  «Cerrar sesión». Las claves de un MCP propio se pegan en su diálogo, que dice cuáles faltan. Todo va
  al llavero por la entrada estándar, nunca en los argumentos, y solo desde la ventana: la IA sigue sin
  poder escribirlas. En la terminal todo sigue igual, y en el panel de Noctalia, Spotify sigue en ella.
  Si un inicio de sesión se corta (se apaga el equipo, se cierra a la fuerza), se dice y se puede repetir.
- **Windows: «pon música» es casi el doble de rápido con Spotify conectado.** Busca y reproduce por la
  API de Spotify (1,7 s de mediana frente a 3,1 s pulsando en la aplicación, medido con canciones de
  verdad). Si la sesión caducó, no hay ningún Spotify abierto, la cuenta no es Premium o Spotify no
  contesta en 3,5 s, usa la aplicación como antes; antes de reintentar mira qué suena, para no repetir
  una orden que sí llegó. Nunca elige un móvil o un altavoz parado, y si suena en otro aparato lo dice.
  `scripts/medir_musica.py` mide los dos caminos.
- **Windows: Torvis instala, actualiza y quita programas con winget.** Antes lo rechazaba, porque winget no
  está en Program Files. Usa el de Microsoft, sin permisos de administrador, solo con el Id exacto del
  paquete y su fuente oficial. Ves el paquete y pulsas Enter.
- **Torvis sube a Drive archivos de tu equipo sin abrir el navegador**, y los adjunta a correos. El conector de
  Google rechazaba todo lo que no fuera su propia carpeta. Ahora alcanza las carpetas visibles de tu carpeta
  personal (Documentos, Descargas…); nunca las ocultas ni `AppData`, donde están las sesiones y contraseñas.
- Windows: las tareas de administrador habituales ya no se preguntan de viva voz además del aviso de Windows:
  una consola muestra la orden y espera un Enter. Con «No preguntar nunca», ni eso. Borrar como administrador
  se pregunta siempre.
- Windows: pedir administrador desde la terminal de la IA (`sudo`, `gsudo`, `runas`) y tocar la configuración de
  Torvis se rechazan, como en Linux. Antes se preguntaba.

## [2.2.0-beta.7] - 2026-12-26

- **Windows: Torvis ya puede usar Gmail, Drive y lo demás de Google.** Al pedírselo no arrancaba: exigía una
  carpeta que solo hay en Linux, y un programa que el instalador no trae. Spotify tenía el primer problema.
- Windows: caben en el llavero las sesiones largas, como la de Google con permiso para enviar. Pasaban del
  límite de Windows y no se podían guardar.
- Google se descarga al conectar la cuenta. Antes, la primera petición podía cansarse de esperar y quedarse sin
  Google hasta reiniciar Torvis.
- Al desconectar Google se borra también la agenda que Torvis tenía guardada en el equipo.
- **El aviso de correos importantes funciona con cualquier IA.** Los elige la que uses; con Ollama no salen del
  equipo. Antes los elegía siempre Claude, si estaba instalado, aunque hubieras elegido otra.

## [2.2.0-beta.6] - 2026-12-26

- **Windows sin Git: Torvis con Claude ya hace cosas.** El portero que revisa cada acción no arrancaba y se
  bloqueaba todo, hasta abrir una aplicación. Lo que sí necesita Git (ejecutar órdenes) ahora lo explica.
- **En un Windows 11 recién instalado, Git ya se instala.** Fallaba por un certificado de la tienda de Windows.
- **Al abrir Torvis desde el menú, su ventana sale.** Si Torvis estaba cerrado, arrancaba solo en la bandeja y
  parecía que no había pasado nada.
- Windows en inglés: Torvis ya lee el texto de la pantalla. Se rendía si no tenía el mismo idioma que tú.
- Al pedirte permiso, Torvis entiende «no, déjalo», «mejor no» o «cancélalo», y no solo «no». Para el «sí»
  sigue haciendo falta una frase clara.
- Windows: el comando `torvis` de la terminal funciona aunque tu usuario lleve tildes o eñes. Al desinstalar,
  Torvis dice también dónde queda Whisper, que es lo que más ocupa.
- Windows: lo que abre Torvis queda delante; por voz se quedaba detrás de la ventana que estuvieras usando.
  También la bienvenida, al terminar el instalador.

## [2.2.0-beta.5] - 2026-12-26

- **Linux: Torvis maneja más rápido Discord, Obsidian y otras aplicaciones hechas como una web.** Ve sus
  botones en vez de ir por capturas, las abra él o tú: prepara su entrada del menú sin tocar la original.
  Viene encendido, lo dice en la bienvenida (o una vez, si ya usabas Torvis) y se quita en Ajustes → Personal,
  que deja el menú como estaba. Quedan fuera los navegadores y VS Code.

## [2.2.0-beta.4] - 2026-12-25

- **Usar páginas web va más rápido.** Al pulsar algo o buscar, Torvis recibe la página como quedó (de una
  larga, solo lo que cambió) en vez de volver a leerla entera.
- En una orden larga, Torvis dice a los 8 segundos qué está haciendo («Lo estoy buscando en internet»), y
  después solo de vez en cuando. En las rápidas no dice nada de más, ni mientras oye lo que suena en el equipo.
- Lo que la IA dice antes de ponerse a trabajar se oye en el momento; antes esperaba al final.

## [2.2.0-beta.3] - 2026-12-25

- **Manejar la pantalla va más rápido.** Cada clic, texto o tecla devuelve la pantalla como quedó, sin
  otra captura aparte, y varias acciones seguidas («pulsa el buscador, escribe y Enter») van en una sola
  llamada. Se para si aparece otra ventana o el sitio ya no se ve igual, y lo que envía, borra o paga
  sigue yendo aparte.
- Si un programa no enseña sus botones, Torvis recibe su captura en esa misma respuesta y empieza antes.
- Seguridad: si una IA mandaba «true» entre comillas al pedir Enter o avisar de un clic que envía, Torvis
  no preguntaba. Ahora pregunta.

## [2.2.0-beta.2] - 2026-12-25

- En la bienvenida, al probar a hablarle, Torvis responde «Orden correcta» en pantalla y en voz alta, y
  el medidor del micrófono se ve como en Inicio.

## [2.2.0-beta.1] - 2026-12-25

- **Torvis es software libre,** con licencia GPL-3.0. README más corto, con la instalación arriba; el
  detalle pasa a un [manual](docs/README.md).
- La bienvenida enseña a usar Torvis: qué decirle, cómo cortarlo y cómo contestar a un permiso.
  Ahí mismo puedes probar: enseña lo que oyó, sin hacerlo.
- El medidor del micrófono vuelve a moverse en la bienvenida: al callar Torvis, dejó de medir.
- **Linux: instalar con una línea** (`curl … | sh`). Baja el paquete de Arch o Debian, o el código en
  las demás, comprueba que es el publicado y sigue con el instalador de siempre.
- **Windows: el instalador dice por dónde va**, con una barra y su porcentaje, también en la barra de
  tareas. Avanza con lo que se descarga y se copia de verdad.
- **La ventana, para cualquiera.** En pantallas pequeñas o con zoom, los botones de abajo quedaban
  fuera. Ahora la ventana se abre con el tamaño que cabe, y una pregunta larga ya no empuja
  «Sí, hazlo» y «No» fuera de la vista: se recorta arriba y se lee entera debajo.
- La letra sigue el tamaño del sistema (Windows, KDE, GNOME y Cinnamon), y en Ajustes → Personal se
  puede cambiar (`desktop.letra`, hasta el doble). Antes no hacía caso a ninguno.
- Con el teclado: se ve siempre qué botón está elegido y la página se mueve hasta él. Los lectores
  de pantalla reciben también las explicaciones y los avisos.
- «Abrir la terminal» en Spotify, Moodle y los secretos de los servidores MCP: ya no hay que copiar
  la orden. Y para las tareas de administrador valen las terminales de XFCE, MATE, LXQt, LXDE,
  Terminator y COSMIC; en esos escritorios Torvis podía no encontrar ninguna.
- Si el navegador no se abre al entrar en una cuenta, «Reintentar» y «Cancelar»; el código y la
  dirección se copian con un botón. Al volver a la ventana, los ajustes se releen solos.
- «Detener» pide un segundo toque y está también en la bandeja. La primera vez que cierras la
  ventana, un aviso dice que Torvis sigue escuchando.
- Windows: Ajustes ya no enseña la terminal ni el filtro de eco, que allí no existen; explica el
  permiso de administrador de Windows, y el código se ve con letra de ancho fijo.

- **Windows recién instalado, probado de principio a fin** (Windows 10 en una máquina virtual):
  - Con tildes o eñes en el nombre de usuario, Torvis se cerraba al decir la primera frase.
  - «Entrar» en Claude y los demás botones que abren una consola no hacían nada.
  - La voz no se descargaba (certificados) y Whisper no cargaba (faltaban bibliotecas de Visual C++).
  - La ventana abierta con un atajo o desde el menú Inicio sale ya con el teclado puesto en ella.
  - Si Claude necesita Git, se instala al entrar en la cuenta o se dice dónde está.
- Claude ya no sale «Elegida» si está instalado pero nadie entró en su cuenta: Torvis se quedaba
  sin contestar.
- Al arrancar, la ventana ya no dice que falta el micrófono, y el aviso flotante no repite la
  respuesta anterior mientras te entiende.

- La bienvenida ya no se pisa con la voz: mientras está abierta, Torvis no habla ni atiende, y al
  terminar saluda una vez.
- Claude Code se instala desde Torvis («Instalar y entrar») en la bienvenida, los ajustes y los tres
  instaladores. Ollama también: «Instalar» o «Encender» lo deja listo, con un modelo.
- Las claves de Azure y ElevenLabs se pegan en la ventana y van al llavero, sin terminal.
- Windows: conectar una cuenta desde la ventana ya no da «La orden falló»; Antigravity, Codex,
  Copilot y Grok arrancan; Torvis descarga el Node de Windows, y los conectores de Google y Spotify
  funcionan con un usuario normal. Las tildes se ven bien al abrir Torvis desde el instalador y en
  el aviso de correos.

- **«No preguntar nunca»** (Ajustes → Asistente, apagado de serie; `motor.permisos = "sin_preguntar"`):
  con cualquier IA, Torvis hace lo que le pides sin pedir autorización, tampoco para borrar, pagar,
  enviar o publicar. Lo prohibido sigue prohibido (contraseñas, formatear el equipo) y las tareas de
  administrador siguen pidiendo tu contraseña. `--manual` manda sobre él.

- Atajos en Niri, Hyprland, Sway y otros escritorios: Ajustes → Atajos dejaba elegir una combinación
  que no hacía nada. Ahora da la línea ya escrita para tu configuración, con un botón para copiarla y
  el archivo donde va; Torvis sigue sin tocarlo. En los demás escritorios da la orden que hay que
  asignar. `torvis --atajos` enseña lo mismo en la terminal.

- Linux: Torvis te entiende mejor mientras suena algo. El filtro del micrófono resta el eco de los
  altavoces, pero ya no suprime el ruido ni recorta los graves, que deformaban la voz: en una prueba
  con Torvis hablando, las palabras mal entendidas bajaron de 21 a 11 de 69. Con silencio no cambia.

- Modo automático: solo pregunta por lo delicado (enviar, pagar, borrar, publicar y tocar
  claves o archivos de arranque). Instalar sin administrador, cerrar programas, cambiar
  servicios, `chmod` y apagar pasan si lo pides tú y en esa orden no se leyó nada de fuera.
  También abre las páginas a las que llega navegando.
- Los artículos de Wikipedia se abren sin preguntar, también en modo normal. En cambio,
  tras leer algo se pregunta por una dirección que borra, paga o cierra sesión al abrirla.

- **Windows: instalador con doble clic.** `Torvis-….exe` instala, actualiza y quita Torvis sin
  terminal ni administrador, y aparece en las aplicaciones instaladas. Enseña lo que descarga, deja
  reintentar si se corta y guarda el detalle en un archivo. Se crea con `scripts/paquetes.py exe`;
  `instalar.ps1` sigue para quien usa el código.

- Al descargar Whisper, el instalador dice cuánto lleva cada 20 segundos, también en Linux.

- La extensión del navegador 0.2.0 ya está firmada por Mozilla: en Firefox y Zen se instala una vez.

- Un programa de Python de varias líneas que solo lee y calcula ya no pregunta cuando va
  entre comillas dobles; antes solo se reconocía entre comillas simples.

- Tras buscar en internet o leer algo, una orden que solo mira ya no se rechaza por
  llevar `2>/dev/null`: tirar la salida no cuenta como escribir en un archivo.

- Lo básico ya no pide permiso según la IA que uses. Tras buscar en internet, Gemini,
  ChatGPT, Codex y Claude por API preguntaban por abrir una búsqueda o un vídeo de
  YouTube. Ahora pasan las búsquedas en sitios conocidos (YouTube, Google, Bing,
  DuckDuckGo y Wikipedia), un vídeo o una canción de Spotify y los documentos con
  corchetes o llaves en el nombre. En modo automático, también `curl` cuando solo
  lee páginas. Borrar, instalar, enviar o abrir una dirección donde quepan datos
  se decide como antes, y `--manual` no cambia.

- El modo automático ya pregunta antes de pisar un archivo con espacios en el nombre
  (`> 'Informe final.txt'`) o seguido de otra orden (`> nota.txt; ls`). Antes no lo veía.

- **Linux: las aplicaciones, por sus botones.** Torvis lee la ventana de un programa («botón Guardar»,
  «campo Buscar») y lo usa sin capturas ni coordenadas, como ya hacía en Windows y con las mismas reglas:
  nada de contraseñas ni de tocar su ventana, y pregunta antes de enviar, pagar, publicar o borrar. Si una
  aplicación no enseña sus botones, sigue con la pantalla.

- Una orden que lee de `/dev/tcp` o `/dev/udp` (`cat < /dev/tcp/equipo/80`) ya no pasa
  sin preguntar con el motor abierto: abre una conexión, no lee un archivo.

- En modo automático, una orden explícita de borrar archivos locales o vaciar
  la papelera se ejecuta sin confirmación adicional, incluido el borrado definitivo.

- Suspender, hibernar y bloquear la sesión ya no piden confirmación con el motor
  abierto, tanto en modo normal como automático; `--manual` conserva la pregunta.
  Antes se confundían con apagar el equipo o cambiar servicios.

- La instalación funciona en sistemas con Python 3.15, como Fedora 45: `uv sync`
  descarga por su cuenta un Python compatible (de 3.12 a 3.14).

- Torvis arranca de fábrica sin GPU NVIDIA: `whisper.device` es ahora `auto`, que
  usa la GPU si puede y, si no, la CPU. Antes había que escribir `cpu` a mano.
  Quien tenga `cuda` o `cpu` en su configuración lo conserva.

- Reiniciar o parar Torvis ya no cierra las aplicaciones que abrió él en KDE y
  GNOME, ni, en cualquier escritorio, el reproductor de música o el navegador
  que abre para instalar la extensión.

### Añadido

- **Ajustes → Atajos**: pulsa «Cambiar» y teclea la combinación que quieras (Ctrl, Alt, Mayús o la
  tecla Windows con una letra, un número, F1–F12 o Espacio), en KDE, GNOME y Windows. Torvis dice al momento
  si ya la usa otro programa, si la necesitan los demás (Ctrl + C) o si escribe un carácter en tu
  teclado (Alt Gr + Q). También se puede quitar un atajo. Se aplican al guardar, sin reiniciar.

- **Aviso flotante** en Windows (y en Linux con X11; en Wayland no): mientras Torvis te escucha, piensa o habla, enseña
  qué hace sin abrir la ventana, y ahí se para o se aprueba. Se quita en Ajustes → Personal
  (`desktop.flotante`).

- **Las claves de una IA o del buscador se pegan en la ventana** de Torvis, sin terminal, también en
  la bienvenida. Van directas al llavero.

- **Torvis en Windows 11**: pantalla (monitores, ventanas, capturas, ratón, teclado y OCR de Windows),
  oír lo que suena en el equipo, tareas de administrador con el aviso de UAC, la extensión del navegador
  con el registro de Windows, Copilot, Grok, Codex y Antigravity desde sus paquetes de Windows, y el motor
  de Claude con sus herramientas y conectores. `instalar.ps1` lo prepara todo; la GPU de NVIDIA se usa si la hay.
  Arranca sin consola a la vista, con sus propios avisos; dice qué suena en cualquier reproductor, lo
  controla y baja la música mientras le hablas. Quedan sin hacer los escritorios virtuales y el filtro de eco.

- **Paquetes para pacman y apt**: `python3 scripts/paquetes.py` los crea. Se instalan con
  `sudo pacman -U` o `sudo apt install ./…`, y `torvis` lo prepara para cada usuario.

- **Atajos de teclado en KDE Plasma y GNOME**: abrir la ventana, pausar, callar y
  escuchar el equipo. Los pone el instalador o `torvis --atajos`, sin quitar los tuyos.

- **Instalador**: `./instalar.sh` prepara Torvis en Arch, Fedora, Debian y Ubuntu:
  paquetes del sistema, dependencias, voz, menú e inicio de sesión. Repetirlo tras un
  `git pull` lo actualiza, y `--desinstalar` lo quita sin borrar tus datos.

- **Torvis arranca sin una IA elegida** si puede abrir su ventana, y ahí la eliges.
  Antes se cerraba, y en KDE y GNOME la ventana no llegaba a salir.

- **Ver y controlar la pantalla en GNOME**, con un solo permiso para la imagen, el
  teclado y el ratón. Necesita una extensión que le dice a Torvis qué ventanas y
  diálogos hay: `torvis --install-gnome` y volver a entrar en la sesión.

- **Ver y controlar la pantalla en KDE Plasma 6**: capturas, lectura con OCR,
  ventanas, teclado y ratón. KDE pide permiso para el teclado y el ratón la primera
  vez; no hace falta ydotool. En cualquier escritorio, Torvis ya no escribe en su
  propia ventana ni toca el teclado o el ratón mientras se pide una contraseña del
  sistema, y descarta una captura si durante ella apareció una.

- **Al pedir autorización se ve la operación exacta** (el comando, el archivo y su
  contenido o los datos que recibe el conector), en el panel, en el modo compacto y
  en la ventana. Antes solo salía la descripción, que en los comandos escribe la IA.
  En voz alta se sigue leyendo solo la descripción.

- **Ventana de Torvis** para escritorios sin Noctalia (KDE, GNOME…), con el extra
  `interfaz` (Qt): estado, conversación, órdenes escritas y autorizaciones, en la
  bandeja. Tiene el diseño del panel de Noctalia (robot, tareas en curso, tu día y
  medidor del micrófono en Inicio; historial con buscador, código con colores y
  botones de copiar en Conversación; los mismos Ajustes, con Integraciones, y la
  bienvenida, que se abre sola la primera vez),
  en claro u oscuro según el sistema. Torvis la abre al arrancar si no hay
  Noctalia (`desktop.interfaz`), y `torvis --interfaz` la muestra. Solo la copia
  que arranca Torvis puede aprobar acciones o escribir órdenes. Con
  `--install-service` aparece en el menú de aplicaciones, que arranca Torvis si
  estaba parado. Desde Ajustes también se conectan una IA, tus
  cuentas y servidores MCP: las claves se escriben en una terminal, nunca en la
  ventana.
- **KDE Plasma y GNOME**: Torvis detecta el escritorio y deja de dar por hecho
  Niri. La IA abre las aplicaciones con la orden de cada escritorio, y las de tu
  lista se abren sin preguntar también fuera de Niri. El panel sigue
  siendo de Noctalia, y ver y controlar la pantalla funciona en Niri y KDE.
  Para escribir claves y para las tareas de administrador, Torvis también usa las
  terminales de GNOME (Ptyxis y la Consola).
- **Torvis oye lo que suena en el equipo** (un vídeo, un ejercicio con audio, una
  reunión) y lo transcribe mientras suena. Se enciende en Inicio, con una tecla
  (`torvis --escuchar-equipo`) o solo, cuando la orden lo necesita. No guarda el
  audio, y una oreja en la barra avisa de que está escuchando.
- **Extensión para el navegador** (Integraciones → Navegador): Torvis lee y
  rellena la página que tienes abierta, con tu sesión y sin mover el ratón:
  «responde este formulario». Nunca toca contraseñas ni tarjetas y pregunta antes de
  enviar, pagar, publicar o borrar. Probada en Zen y en Chrome. En la familia
  de Firefox (140 o posterior) se instala una vez, con un botón, firmada por Mozilla;
  en la de Chrome se carga a mano, porque no está en su tienda.
- **Modo automático** (Ajustes → Asistente, apagado por defecto): con Gemini,
  ChatGPT y las demás IA, Torvis hace casi todo sin preguntar. Solo pregunta
  antes de lo que no tiene vuelta atrás o saca datos: borrar, pisar, pagar,
  instalar, enviar mensajes, publicar o tocar claves. Se aplica sin reiniciar.
- **«Recuerda que…» ya no pide permiso con Gemini, ChatGPT y las demás IA.**
  Torvis lo apunta en su memoria y en sus pendientes directamente. Si en esa
  orden leyó una página, un correo o un archivo, sí pregunta: un texto ajeno no
  puede colarse en tu memoria.
- **Los conectores de internet de otros programas funcionan con todas las IA**,
  no solo con Claude. Los textos del panel ya no hablan solo de Claude.
- **Conversación más cómoda de leer**: las respuestas van justificadas, con
  listas, títulos y negritas, y el código lleva colores según su lenguaje. La
  última conversación ya no sale dos veces («Ahora» y «Historial»). Los mensajes
  van más juntos y cabe más texto. Para elegir un trozo con el ratón, el botón
  «Seleccionar» de cada respuesta.
- **Si pides código, sale en la conversación**, con colores, en vez de crear un
  archivo; el archivo, solo si pides guardarlo o ejecutarlo.
- **La respuesta en curso conserva sus saltos de línea y su sangría**: el código
  llegaba al panel en una sola línea y, si era largo, sin el principio.
- **Ajustes ya no se ve mal al abrirse**: Asistente heredaba a veces fondos,
  iconos o el desplazamiento de otra sección. Al guardar, la pantalla ya no
  parpadea.
- **Cambiar de IA sin reiniciar.** Al guardar otra IA en el panel, Torvis la
  prepara y la usa desde la siguiente orden; lo que esté en marcha termina con la
  de antes. Si no puede usarla, sigue con la anterior y dice por qué.
- **Motor abierto: GitHub Copilot y Grok con tu cuenta.** Se entra en el
  navegador, sin claves ni nada que instalar: Torvis descarga el programa
  oficial de cada empresa la primera vez. Están en «Conectar servicio» y en la
  bienvenida.
- **Torvis descarga también Codex y Antigravity.** Entrar con ChatGPT (Codex) o
  con Google ya no pide instalar nada: si falta el programa, lo baja al
  conectar, a su carpeta y sin `sudo`, con la versión y la huella fijadas. Si ya
  lo tienes, usa el tuyo.

### Cambiado

- **Cada orden empieza antes**: los conectores propios están listos en 0,2 segundos y no en casi 1,
  en Linux y en Windows. En Windows, leer la pantalla y poner música en Spotify ya no abren un
  PowerShell nuevo cada vez.

- **Claude, ChatGPT y Gemini van primero** en la bienvenida y al conectar una IA. Los demás, también
  Ollama, están en «Otros servicios».

- «Sistema de escritorio» y «Aplicaciones permitidas en modo manual» ya no están en Ajustes: Torvis detecta
  el sistema y la lista solo cuenta con `--manual`. Siguen en `config.toml` (`desktop.system`, `desktop.apps`).

- **Tavily pasa a ser opcional**: las IA sin buscador propio buscan con tu navegador, si tiene la extensión.
  En Ajustes → Asistente, Tavily está ahora en «Más opciones».

- Torvis abre su ventana antes de cargar el reconocimiento de voz: se ve que está arrancando.

- El motor abierto ya no interrumpe las tareas al llegar a 1000 pasos ni pide
  «sigue» por su duración. Detecta también ciclos de varias herramientas que
  se repiten sin cambios; las imágenes nuevas cuentan como progreso.

- Un programa de Python que solo lee y calcula ya no pide permiso aunque tenga
  varias líneas (por ejemplo, cuánto has usado Torvis).
- En el navegador, los huecos de un ejercicio que la página marca como «contraseña
  nueva» para que no se rellenen solos ya se pueden escribir. Las contraseñas de
  verdad siguen siendo solo tuyas (extensión 0.1.1).
- La extensión del navegador también funciona en páginas sin `https`.
- Una tarea larga (un ejercicio de muchas preguntas) ya no se corta a los 30
  pasos ni a los diez minutos: sigue hasta terminar. Para si lleva ese tiempo sin
  avanzar (`timeout`) o si la IA repite lo mismo sin que cambie nada.
- En el navegador, abrir una lista para elegir respuesta y comprobar un ejercicio
  («Check», «Comprobar respuestas») ya no pide permiso. Entregar o enviar, sí.
- Mirar si un programa está instalado o existe (`pacman -Qi`, `flatpak list`…) ya
  no pide permiso. Instalar o quitar, sí.
- **Motor abierto, con más libertad.** Con Gemini, ChatGPT y las demás IA,
  abrir una página o una aplicación, mover ventanas, crear, copiar o mover
  archivos, mandar a la papelera o calcular ya no pide permiso. Se pregunta lo
  que borra, pisa, instala, envía o ejecuta algo desconocido, y las direcciones
  que pudo dictar un texto leído. Al cambiar un archivo se guarda una copia del
  anterior 30 días. Con `--manual` se pregunta como antes.
- **Corregido**: una orden como `ls a#;touch b` pasaba por una lectura, porque
  Torvis tomaba la `#` por un comentario y no miraba el resto.
- **El motor, aparte (primer paso para usar otras IA).** Lo que hace Claude
  Code vive ahora en `motores/claude.py`, y el portero de permisos es una
  función (`hook.decide`) que podrá usar cualquier motor. Para el usuario no
  cambia nada: Claude se lanza con los mismos argumentos y cada herramienta
  recibe la misma decisión que antes.
- **Ajustes → Escucha y Voz, más sencillos.** Una lista con una línea por
  ajuste y su explicación en el tooltip, sin tarjetas. La sensibilidad es un
  deslizador junto al medidor en vivo (la barra debe pasar la línea al
  hablar); el silencio y la conversación, deslizadores en vez de números; el
  motor de voz, tres botones con «Probar» debajo de la voz. El modelo de
  Whisper, la región y el idioma van en «Más opciones». Ningún ajuste cambia.
- **Añadir MCP, más sencillo.** En este equipo: «Elegir programa…» abre un
  explorador de archivos dentro del panel (accesos a Inicio, `~/.local/bin` y
  `/usr/bin`, buscar en la carpeta, subir) en vez de escribir la ruta. Remoto:
  la dirección y un interruptor «Pide una clave». El nombre es opcional (se
  toma del programa o de la dirección) y argumentos, variables y cabeceras
  van plegados en «Más opciones». «Volver» en cada pantalla, y Comprobar se
  activa en cuanto hay programa o dirección.

- **Ajustes → Integraciones, con el diseño del mockup V2** (antes
  «Conectores» y «Correo y Moodle»). Explorar: tarjetas con el logo de cada
  servicio, agrupadas por para qué sirven (Cuentas y calendario, Música,
  Estudios…), una acción cada una, y «Incluido en Torvis» (escritorio,
  pantalla, agenda). Conectadas · N: cuenta, nivel y Gestionar. Conectar y
  Gestionar abren un diálogo con los permisos reales del nivel, la espera del
  navegador y el resultado del núcleo: nada aparece conectado hasta que el
  núcleo lo confirma. Moodle se configura en su diálogo y la carpeta de la
  agenda pasa a Asistente. Ningún ajuste cambia de valor.

- **Ajustes ordenados para cualquier uso, no solo para estudiar.**
  Desaparece la sección «Correo y Moodle»: todos los servicios están en
  Conectores, agrupados por para qué sirven (Cuentas y calendario, Música,
  Estudios y, cuando los haya, Trabajo y Proyectos; un grupo vacío no se
  muestra). Google sale una sola vez y Moodle es una tarjeta más, con sus
  ajustes dentro. La carpeta de la agenda pasa a Asistente. Ningún ajuste
  cambia: solo dónde está.

- **Plugin 1.4.0.** Textos del panel revisados en los dos idiomas: fuera los
  que ya no se usaban (dominios del correo antiguo, ejemplos y deslizadores
  retirados), y al día los de la agenda (Google Calendar), el control de la
  pantalla en modo auto y los conectores. README del plugin al día con la
  bienvenida, el catálogo, copiar, escribir y Tu día.

- **Menos preguntas con Google Calendar.** Crear o cambiar un evento tuyo,
  sin invitados ni avisos a nadie, ya no pregunta en cada uno: en modo auto
  lo decide el filtro de seguridad, como un comando. Subir siete exámenes ya
  no son siete «¿lo hago?». Invitar, avisar a invitados y borrar se siguen
  preguntando, pero una sola vez por orden y por acción: borrar siete eventos
  es una pregunta. Enviar correos se sigue preguntando uno a uno.

- **Menos tokens por orden.** Solo la música y la pantalla se cargan siempre;
  Moodle, el correo, el historial y la agenda se cargan cuando la orden los
  necesita. «¿Qué hora es?» pasa de unos 24 000 tokens a unos 21 000 con el
  mismo tiempo de respuesta; la primera vez que una orden usa uno de esos
  conectores tarda un par de segundos más. Un paquete del catálogo al que le
  falta la sesión, sus permisos o un programa ya no arranca para fallar en cada
  orden: Torvis avisa al empezar y lo deja fuera.
- **El modo auto ya no pregunta nunca.** Torvis deja que el modo auto de Claude
  Code decida también el control de la pantalla (Enter, Supr, clics) y las
  descargas y el orden de Moodle. Si el motor pide una confirmación, se rechaza
  sin preguntar y Torvis explica qué no pudo hacer. `--manual` sigue
  preguntando como antes. El rechazo de claves y de ventanas de contraseñas no
  cambia.
- **Menos falsos positivos al teclear.** Un texto con estructura (nombre de
  equipo como `usuario-VirtualBox`, MAC `08:00:27:dd:1f:df`, IP, archivo,
  versión, fecha ISO) ya no se toma por una clave aunque mezcle mayúsculas,
  números y símbolos. Las mezclas al azar y los textos con `! # $ & *…` se
  siguen rechazando.

### Eliminado

- **La carpeta de archivos `.ics` (`agenda.folder`).** Un `.ics` es una copia
  que se queda vieja; la agenda sale ahora de Google Calendar, que se lee hasta
  60 días por delante (antes, 14), y de las entregas de Moodle, y basta con
  tener uno de los dos. Un horario en `.ics` se puede importar en Google
  Calendar. Si el ajuste sigue en `config.toml`, Torvis avisa y lo ignora; los
  archivos no se tocan.
- **Las órdenes rápidas** (`rapidas.py`, `quick.enabled`). «Pausa», «sube el
  volumen», «escritorio 3» o «qué hora es» van ahora a Claude como cualquier
  otra orden. Si `[quick]` sigue en `config.toml`, Torvis avisa y lo ignora.
- **El conector de correo propio (`torvis-correo`)**. El correo va ahora con el
  paquete Google del catálogo (`torvis --conectar google`, o en el panel,
  Ajustes → Correo), que lee toda la bandeja sin filtro de dominios y suma
  Drive, Docs, Calendar, Sheets y Tasks. `mail.domains` deja de existir: si
  sigue en `config.toml`, Torvis avisa y lo ignora. `--correo-login` explica el
  cambio y `--correo-logout` borra la sesión antigua del llavero, como hace
  también conectar Google. El aviso de sesión caducada al arrancar es ahora el
  de Google. Las pautas para resumir correos en voz alta pasan a las
  instrucciones del paquete Google.
- **`google-api-python-client` del extra `correo`**, que solo usaba el
  conector retirado: el extra baja 8 paquetes y el inicio de sesión de Google
  sigue con `google-auth-oauthlib`.

### Añadido

- **Claude, de tres formas.** Conectar servicio → Claude: con tu cuenta (tu plan,
  por Claude Code), con una cuenta de la API en el navegador (pago por uso,
  también por Claude Code) o con una clave de la API, que no necesita Claude
  Code. Con la clave, Claude usa las herramientas y los permisos de Torvis y su
  propio buscador.
- **Entrar con Google para usar Gemini.** Con la cuenta de Google, también la
  gratuita, a través de Antigravity, el programa de Google. Antigravity solo
  recibe las herramientas de Torvis, que siguen pidiendo permiso; las suyas
  están prohibidas salvo el buscador, y si usara otra se corta la orden.
- **Entrar con OpenRouter**, en el navegador y sin copiar ninguna clave.
- **La bienvenida pregunta con qué IA usas Torvis:** todos los servicios, cada
  uno con todas sus formas de entrar, o un modelo en tu equipo. El modelo lo
  elige Torvis. Sin Claude Code instalado, Torvis ya no se queda en un error que solo
  habla de Claude: dice cómo entrar con otra cuenta.
- **OpenAI, de cuatro formas.** Conectar servicio → OpenAI reúne entrar con
  ChatGPT, Codex en el navegador, Codex con un código y una clave de API. Las
  de Codex usan el programa de OpenAI instalado en el equipo y sirven cuando la
  organización no permite «Entrar con ChatGPT». Codex solo pone el modelo: sus
  herramientas se apagan y las de Torvis siguen pidiendo permiso.
- **Cuatro servicios más con clave:** Google Gemini, Mistral, DeepSeek y xAI.
- **Entrar con ChatGPT.** Con un plan Go, Plus, Pro o Business, Torvis puede
  usar los modelos de ChatGPT sin clave: «Continuar con ChatGPT» abre el
  navegador y la sesión va al llavero (`torvis --conectar-ia chatgpt`). Lo que
  haga cuenta para los límites del plan. Desconectarlo cierra también la
  sesión en OpenAI.
- **Buscar en internet con cualquier IA.** Con Ollama o un servicio en la
  nube, Torvis puede ahora buscar noticias, resultados o precios con Tavily
  (1000 búsquedas al mes gratis, sin tarjeta). Se conecta en Ajustes →
  Asistente o con `torvis --conectar-busqueda`: la clave se escribe en una
  terminal, se prueba y va al llavero. Claude y ChatGPT
  (también con Codex) usan su propio buscador: Tavily solo se ofrece a las IA
  que no tienen.
  Cada orden lleva ahora también el año: sin él, un modelo local buscaba
  noticias de hace dos años.
- **Motor abierto (en pruebas): Torvis con otra IA.** Con `[motor] tipo =
  "abierto"`, las tareas las hace un modelo en tu equipo con Ollama (gratis y
  sin internet) o un servicio compatible con OpenAI (OpenRouter, Groq,
  OpenAI…), con la clave en el llavero. Sabe ejecutar órdenes, leer y
  escribir archivos y leer una página; cada acción pasa por el mismo portero
  de Torvis y, sin el clasificador de Claude, lo que no es una lectura simple
  se pregunta. Usa los conectores de Torvis, los del catálogo y los MCP
  locales: la música y la pantalla siempre cargadas, el resto lo busca cuando
  hace falta. Recuerda la conversación entre órdenes y hace tareas en
  segundo plano, cada una con sus conectores. Se elige en Ajustes →
  Asistente con un solo selector: los modelos de todos los servicios
  conectados, con buscador, favoritos y recientes. «Conectar servicio» abre
  una terminal que pide la clave, la prueba y la guarda en el llavero; cada
  servicio tiene la suya (`torvis --conectar-ia`). Aún sin conectores remotos. Claude Code sigue siendo el motor
  por defecto. Una orden destructiva que sale de un texto leído, y no de lo
  que pidió el usuario, se rechaza sin preguntar. `scripts/medir_motores.py`
  compara motores con 20 órdenes reales. Las órdenes de Bash que solo
  miran (`df`, `free`, `wc`, `grep`, `ls`, un `awk` que solo calcula…) pasan
  sin preguntar en el motor abierto.
- **Voces de pago junto a las gratuitas: Azure y ElevenLabs.** Ajustes → Voz
  tiene un solo desplegable con todas las voces que puedes usar: las
  gratuitas de Piper y, cuando guardas su clave, las de Azure y las de tu
  cuenta de ElevenLabs. Elegir una voz elige su servicio; con una de pago,
  «Respaldo» dice qué voz gratuita habla si falla. Las voces gratuitas que
  faltan se descargan desde «Más voces gratuitas», plegado. «Añadir un servicio de pago» copia la orden de terminal
  para guardar la clave, que va al llavero y nunca pasa por el panel.
  ElevenLabs es un motor nuevo (`voice.engine = "elevenlabs"`,
  `elevenlabs.voice`, `elevenlabs.model`). `--set <clave> -` en una terminal
  pide ahora la clave sin mostrarla.
- **Voces gratuitas desde el panel.** Ajustes → Voz permite descargar con
  un clic más voces de Piper en español (España, México y Argentina), con su
  progreso. Se bajan de una versión fija del
  repositorio de Piper y se comprueba la huella SHA-256 de cada archivo; lo
  que no coincide se descarta, y una voz ya instalada no se toca. Es el
  primer paso para tener todas las voces, gratuitas y de pago, en una lista.

- **Tareas en segundo plano.** «Torvis, en segundo plano, <tarea>» (o «… en
  paralelo», o «mientras tanto, …») hace la tarea en su propio proceso de
  Claude y Torvis sigue escuchándote: puedes preguntarle otras cosas y
  también por la tarea. Parte de una copia de la conversación, pero no la
  cambia. No habla mientras trabaja: su autorización (con el nombre de la
  tarea) y su resultado se dicen en cuanto Torvis queda libre; una
  autorización sin respuesta se rechaza. Hasta 3 a la vez, y pueden hacer lo
  mismo que una orden normal (también poner música y usar la pantalla); el
  teclado y el ratón se usan por turnos, para que dos tareas no escriban una
  encima de otra. «Torvis, cancela las tareas» las corta. También desde el
  panel, escribiendo la orden.
- **Pedir otra cosa ya no corta lo que estaba haciendo.** Mientras Torvis
  trabaja, «Torvis, <otra orden>» (o «Torvis» a secas) deja la orden en
  curso trabajando en segundo plano —«Sigo con lo anterior en segundo
  plano»— y atiende la nueva; su resultado se anuncia al terminar. «Torvis,
  para» sigue cortándolo todo. La orden nueva parte de una copia de la
  conversación, para que dos procesos no escriban en la misma sesión.
- **Tarjeta «En curso» en Inicio.** Una línea por cosa: la orden de ahora y
  cada tarea en segundo plano con los minutos que lleva o si espera tu
  permiso, y una ✕ para cancelar cada una por separado (también `torvis --cancel-task N`,
  que Claude no puede usar).
- **Cuántas cosas está haciendo, en el icono de la barra.** Un círculo con
  un número sobre la esquina del icono de Torvis cuenta la orden en curso y
  las tareas en segundo plano (una orden normal sale como 1), y el tooltip
  dice cuáles son.
- **MCP remotos con inicio de sesión (OAuth).** Si un servicio pide entrar
  con tu cuenta, Comprobar lo detecta y el formulario cambia solo a
  «Guardar e iniciar sesión»: Torvis abre el navegador, espera la vuelta en
  `127.0.0.1` (cinco minutos) y el panel muestra el estado real (en curso,
  cancelado, denegado, tiempo agotado, conectado) con un botón Cancelar. Lo
  hace el SDK de MCP (descubrimiento, registro del cliente, PKCE); la sesión
  va al llavero, atada a la dirección del servicio, y solo si el intento no
  se canceló: un retorno tardío del navegador no conecta. El puente renueva
  el token solo, sin abrir el navegador. Cambiar la dirección o eliminar el
  servidor olvida la sesión.

- **MCP remotos, desde el panel.** Integraciones → Añadir MCP → Servidor
  remoto: nombre, dirección (`https://…`, o `http://` hacia este equipo) y,
  si el servicio pide clave, el nombre de su cabecera (por ejemplo
  `Authorization`). La clave se escribe en una terminal
  (`torvis --mcp-secreto <id> <cabecera>`) y va al llavero. El motor no
  habla con el servicio directamente: `torvis.lanzador` hace de puente local
  y añade la cabecera, así la clave no aparece en `--mcp-config` ni en
  ningún argumento. Una redirección a otro sitio no se sigue, para que la
  clave no viaje allí. El sello cubre la dirección y las cabeceras: si
  alguien las cambia fuera del panel, no arranca. Comprobar explica los
  fallos comunes (pide clave, clave rechazada, ruta sin servidor, redirige).

- **MCP propios, desde el panel.** Integraciones → Añadir MCP → En este
  equipo: el programa del servidor, sus argumentos y sus variables;
  Comprobar lista sus herramientas sin usarlas y Guardar lo activa. Las
  claves se escriben en una terminal (`torvis --mcp-secreto`) y van al
  llavero. Cada servidor queda sellado con la huella de su definición y de su
  programa: si algo los cambia fuera del panel, no arranca. Las herramientas
  que apagues van a `--disallowedTools` del motor. Claude no puede añadir ni
  cambiar servidores, ni escribir en `~/.config/torvis/`.

- **Resumen del día al arrancar.** La primera vez de cada día, en vez de
  «Listo», Torvis te saluda y te dice lo que viene: lo de hoy y los
  exámenes, laboratorios y entregas de la semana, y tus tareas a medias.
  Sin Claude, al instante; «¿qué tengo hoy?» lo repite. Con Google
  conectado, Haiku elige además los correos importantes entre los no leídos
  (solo remitente, asunto y fragmento) y Torvis los dice unos segundos
  después, con los datos de Gmail. Tarjeta nueva **Tu día** en Inicio y
  ajustes `resumen.activado` y `resumen.correo`.
- **Google Calendar en la agenda.** Con el paquete Google, tus calendarios
  de Google (los próximos 60 días) entran en la agenda de cada orden y en
  `ver_agenda`, sin repetir lo que esté en dos calendarios.

- **Tareas de administrador sin copiar comandos.** «Torvis, instala
  Discord»: Torvis abre una terminal con la orden exacta, tú escribes tu
  contraseña (Torvis nunca la ve), la ventana se cierra sola y Torvis
  comprueba el resultado. Antes respondía «ejecuta tú este comando». Lo que
  baja la seguridad del equipo se explica y se pregunta antes, también en
  modo auto, y lo que puede destrozarlo (formatear, particiones, cuentas,
  arranque) no se hace. `sudo`, `su`, `pkexec` y `doas` en Bash se rechazan.
  Ajuste nuevo `admin.terminal` (también en el panel, en Ajustes →
  Asistente).

- **Escribir a Torvis desde el panel.** El campo de la pestaña Conversación
  ya funciona: escribe la orden y pulsa Enter o «Enviar». La respuesta sale
  en el panel, sin voz, para cuando no puedes hablar (en clase, en una
  llamada). Va al mismo agente y con los mismos permisos que la voz; no hace
  falta decir «Torvis» y las frases de control por voz («apágate») no
  aplican. Solo se acepta con Torvis en reposo, también en pausa (la pausa
  cierra el micrófono, no el asistente), y solo desde el panel de Noctalia:
  igual que aprobar, una orden que venga de Claude se rechaza. Nueva orden
  `torvis --ask=TEXTO`, que usa el plugin.

- **Interrumpir a Torvis** (`audio.interrupt`, activado). Mientras trabaja o
  habla sigue escuchando: «Torvis, para» corta la tarea de Claude y la voz al
  instante, «Torvis, <otra orden>» la corta y hace la nueva, y «Torvis» a secas
  la corta y espera la orden. Solo cuenta lo que empieza por «Torvis». Una
  autorización interrumpida se rechaza. También con el botón «Parar» del panel
  (Inicio y vista compacta), `torvis --interrupt` o `noctalia msg … interrupt`;
  el propio Claude no puede interrumpirse.
- **Copiar desde la conversación del panel**: cada respuesta tiene su botón de
  copiar; los bloques de código (```…```) se muestran aparte, en letra
  monoespaciada y con su propio «Copiar», y las órdenes en línea (`…`) salen
  debajo para copiarlas sueltas. Usa el portapapeles de Noctalia, sin lanzar
  procesos.
  La respuesta más reciente se selecciona arrastrando el ratón y se copia con
  Ctrl+C (un campo sin marco: las etiquetas de Noctalia no dejan
  seleccionar); las anteriores, con su botón de selección. Fuera de Inicio,
  la animación del robot ya no redibuja el panel.
  El historial muestra las 15 entradas más recientes, con «Mostrar más»: cada
  entrada dibujada cuesta en cada fotograma y Noctalia corta el panel que se
  pasa de su presupuesto de CPU.
- **Bienvenida en el panel**: la primera vez que se abre, seis pasos guiados
  (nombre y navegador, micrófono con su medidor, voz con muestra, huella de
  voz, cuentas del catálogo y Moodle, y «Guardar y empezar», que guarda y
  reinicia Torvis). Usa los mismos campos que Ajustes; «Saltar» descarta lo
  tocado en ese paso y «Ahora no» la cierra sin cambios. Nuevo ajuste
  `panel.bienvenida`; se vuelve a abrir desde Ajustes → Personal.
- **Catálogo de conectores** (`catalogo.py`, primera fase): paquetes MCP
  revisados por Torvis, con la versión fijada y un perfil de permisos por
  herramienta. Hoy, Google (`workspace-mcp` 2.5.0: Gmail, Drive, Docs,
  Calendar, Sheets y Tasks, con nivel `leer`, `organizar`, `borradores` o
  `enviar`) y Spotify (`spotify-mcp-server` en un commit fijo). El motor los ve
  como `cat-<paquete>` y sus herramientas se cargan bajo demanda. Lo que lee se
  aprueba solo; enviar un correo, crear un filtro o borrar una lista se
  pregunta siempre, también en modo auto; compartir en Drive se rechaza. Una
  herramienta sin clasificar se pregunta siempre. Se activan con
  `catalogo.activos` y se listan con `torvis --catalogo`.
- **Conectar Google desde Torvis**: `torvis --conectar google [--nivel …]` abre
  el navegador con la credencial de Torvis, pide solo los permisos del nivel y
  activa el paquete; `--desconectar google` revoca la sesión y lo desactiva.
  La sesión vive solo en el llavero. Al arrancar, el lanzador deja una copia
  en memoria (`$XDG_RUNTIME_DIR`) para `workspace-mcp` y guarda en el llavero
  el token renovado en cuanto cambia; al cerrar la borra. `--catalogo` muestra
  la cuenta y el nivel, nunca el token, y Torvis avisa al arrancar si falta la
  sesión o sus permisos no alcanzan para el nivel. Con Google conectado y sin
  `torvis-correo`, las entregas de Moodle se cruzan con la búsqueda de Gmail.
- **Conectar Spotify desde Torvis**: `torvis --conectar spotify` instala, si
  aceptas, Node.js 26.13.1 (solo si el del sistema no llega a 26.8.1,
  comprobado con su SHA-256) y el servidor en su commit fijo (git, `npm ci
  --ignore-scripts`, sin dependencias de desarrollo), todo en
  `~/.local/share/torvis/` y sin `sudo`. Guía la creación de tu app de
  Spotify, inicia la sesión y la guarda, secreto incluido, solo en el llavero.
  El servidor corre desde una carpeta en memoria con enlaces a su código
  (`node --preserve-symlinks`), así que su configuración con los tokens no
  toca el disco, y el token renovado vuelve al llavero en cuanto cambia.
  `--desconectar spotify [--borrar]` y `--nueva-app`.
- **El catálogo en el panel** (Ajustes → Conectores): cada paquete con su
  cuenta, su nivel y lo que le falta, y un interruptor para activarlo. Google
  se conecta (en segundo plano, con `--conectar google --segundo-plano`),
  cambia de nivel y se desconecta desde el panel; Spotify se desconecta allí y
  se conecta en la terminal, porque su Client Secret nunca pasa por el panel.
  `--get-config` incluye el estado del catálogo, sin tokens.
- **Ver y controlar la pantalla** (conector `torvis-pantalla`, extra `pantalla`):
  `ver_escritorio` (ventanas y escritorios), `capturar_pantalla` (un monitor, la
  ventana enfocada o una zona, que el modelo ve como imagen), `leer_pantalla`
  (OCR con tesseract y la posición de cada línea, para hacer clic en un texto
  sin gastar una imagen), `escribir` y `pulsar_teclas` (wtype), `clic` y
  `desplazar` (ydotool, con coordenadas de una captura reciente) y `ventanas`
  (niri). Mirar no pregunta. En modo auto, escribir, pulsar teclas y hacer clic
  tampoco: los decide el modo auto del motor, como un comando. Con `--manual`
  solo se confirman Enter, los saltos de línea, un texto que parece una clave,
  Supr, Ctrl+W, Alt+F4 y los clics que envían, borran o pagan. Las capturas se
  hacen con grim, en memoria, sin notificación ni portapapeles; la de una
  ventana se recorta si niri da su posición y, si no, es su monitor con la
  ventana enfocada indicada, y sirve para hacer clic. Nunca mira
  gestores de contraseñas ni diálogos de clave, ni teclea en una ventana que
  pide una contraseña. Si falta un programa, dice el comando de pacman. `pantalla.vision` y
  `pantalla.control` lo apagan, también desde el panel.

- **Usar los MCP que ya tienes en otras herramientas** (`importar.usar`):
  Torvis encuentra los servidores de Claude Code, Claude Desktop, Codex, Gemini
  CLI, Cursor y VS Code y los activas con un interruptor en Ajustes →
  Conectores. No se copian: `torvis.lanzador --desde <herramienta>.<nombre>`
  los arranca leyendo su archivo en ese momento, con su entorno, que nunca
  pasa por Torvis ni por el motor. El motor los ve como `ext-<nombre>`, así
  que no suplantan a los de Torvis; en modo auto sus llamadas las decide el
  clasificador de Claude Code, como Bash, y con `--manual` se preguntan, con
  una descripción legible. Los que no se pueden usar fuera de su herramienta
  se listan con el motivo, y al arrancar se avisa de los elegidos que ya no
  existen o cuya orden falta. Sus herramientas se cargan bajo demanda
  (`ToolSearch`), así un servidor de cien herramientas no ocupa contexto en
  cada orden (con `packet-tracer`, de unos 55 000 a unos 8 000 tokens); los de
  Torvis llevan `alwaysLoad` y se usan sin ese paso.

- **Continuidad breve entre sesiones**: `pendientes.json` recoge objetivos,
  decisiones y siguientes pasos durante la petición normal, sin una invocación
  separada para resumir. El código limita el contenido a 1500 caracteres y retira
  entradas con 14 días sin avances. Al renovar sesión se adjuntan los pendientes
  y las últimas seis órdenes y respuestas (2400 caracteres en total).
  «Nueva conversación»
  borra los pendientes y conserva la memoria personal; desactivar el historial
  desactiva la lectura y las instrucciones de escritura de pendientes.

- **Memoria selectiva con poda automática**: instrucciones para recordar solo
  hechos importantes confirmados, actualizar sin duplicar y priorizar recuerdos
  explícitos. Antes de cada petición, si supera 4000 caracteres, elimina entradas
  completas hasta 3200, primero las temporales y antiguas. La poda queda guardada
  de forma atómica; no necesita llamadas adicionales al modelo. Lo podado se
  copia, con fecha, en `memoria.podado.md`, que no viaja en el prompt.

- **Buscar en conversaciones pasadas** (`buscar_historial`, conector
  `torvis-historial`): Torvis consulta el historial cuando le preguntas por algo
  de otro día, en vez de decir que no lo recuerda. Busca sin tildes y por raíz,
  por días o en una fecha («ayer»), y devuelve como mucho 6 fragmentos y 4000
  caracteres. Solo lectura y sin pregunta; no gasta tokens si no se usa.
- **El historial guarda 4000 órdenes en vez de 500** (unas siete semanas), para
  que haya dónde buscar. No viaja en el prompt.

### Corregido

- **Un modelo local ya no se inventa la hora.** `qwen3.5:4b` convertía «14:14»
  en «las 14:14 y cuarto». Torvis le da ahora la hora ya dicha («Son las dos y
  catorce de la tarde») y le quita un ajuste de fábrica que castiga repetir
  palabras.
- **Decir «Torvis» a secas ya no parece el modo conversación.** Tras un
  «Torvis» sin orden, Torvis espera unos segundos tu orden; el panel y la
  barra lo mostraban como «Conversación activa» aunque el modo conversación
  estuviera desactivado. Ahora dicen «Te escucho: di tu orden» y el modo
  conversación solo aparece cuando está encendido.
- **La voz ya no cambia a Piper a mitad de una respuesta larga.** Azure
  limita las peticiones por minuto y Torvis hacía una por frase: al pasarse,
  Azure respondía HTTP 429 y esas frases salían con Piper. Ahora las frases
  que ya esperan se sintetizan juntas (la primera sigue sola, para empezar a
  hablar enseguida) y, ante un 429, Torvis espera lo que pide Azure (como
  mucho 4 s) y reintenta antes de usar Piper.
- **Los mensajes largos ya no se cortan a los 20 segundos.** Una orden se
  grababa como mucho 20 s aunque siguieras hablando, y bajar el silencio lo
  empeoraba. Ahora la termina el silencio (Ajustes → Escucha), con un tope de
  dos minutos. Si te corta en las pausas, sube ese silencio.
- **Torvis ya no da por pendiente un examen que ya hiciste.** Al dejarlo
  abierto y suspender el equipo, el modelo veía «Hoy: 15:00 examen» sin saber
  la hora. Ahora cada orden lleva la fecha y la hora, y lo de hoy que ya
  terminó va marcado «ya pasó» (sin la hora exacta en el prompt de sistema,
  para no romper la caché). La tarjeta «Tu día» del panel se recalcula cada
  cinco minutos y al volver de una suspensión.
- **Inicio ya no se desborda con «Tu día».** Con varios elementos en la
  tarjeta, el contenido centrado se salía del panel por arriba y por abajo, y
  la última respuesta tapaba Reiniciar, Detener y Ver conversación. Ahora
  Inicio se desplaza.
- **Interrumpir a Torvis mientras habla ya no lo cuelga.** Al decir «Torvis…»
  mientras leía una respuesta, el hilo de escucha y el de voz cerraban a la vez
  el mismo flujo de audio y Torvis se quedaba sin responder. Ahora solo el
  hilo de voz toca el altavoz y se calla en unos 0,2 s.
- **«Torvis, para» se oye aunque el micrófono capte su voz.** Si la frase
  empezaba con el eco de lo que decía Torvis y tu «Torvis…» iba detrás, no
  contaba como interrupción. Ahora vale el último «Torvis» de la frase, salvo
  que Torvis acabe de decir su propio nombre.

- **El inicio de sesión en Moodle a veces no se detectaba**: Playwright solo
  actualiza `page.url` durante una llamada, así que tras entrar seguía
  pareciendo la página de acceso. Ahora se comprueba el host en la propia página.
- **Torvis olvidaba lo que estaban haciendo tras una pausa**: al empezar una
  conversación nueva, el resumen de lo anterior solo llegaba a la primera orden.
  `--append-system-prompt` se sustituye en cada orden, así que a la segunda el
  modelo ya no lo tenía, e incluso se disculpaba por haberlo mencionado. Ahora
  el contexto con el que empieza la sesión se guarda en `session.json` y se
  reenvía idéntico en todas sus órdenes, lo que además aprovecha la caché.
- **Renovar por tamaño espera 5 minutos de pausa en vez de 2**: coincide con la
  caché de prompts. Mientras sigue caliente, reanudar sale barato; cortar antes
  tiraba la caché y el contexto sin ahorrar nada.

- **Moodle ordenado por Torvis**: antes de cada descarga, Torvis mira el material
  nuevo (`por_ordenar`) y elige su carpeta. Por ejemplo, junta por unidad lo que
  Moodle tiene en secciones distintas. El plan se guarda en el manifiesto de cada
  curso, ligado al id del elemento de Moodle, y lo siguen todas las descargas
  siguientes, también `torvis md pull`. Una descarga normal solo elige carpeta para
  lo nuevo. `ordenar_material` reorganiza lo ya bajado sin mover archivos tuyos ni
  los que hayas tocado; pregunta salvo con `moodle.auto`, que ahora vale también
  para ordenar. Lo que entra sin plan se anota
  como «sin ordenar». Un curso que nunca se ordenó se ordena entero en la
  primera actualización.
- **Zips descomprimidos** (`moodle.unzip`): cada zip de Moodle llega como una
  carpeta lista para usar y el zip se borra. Una carpeta que editaste no se
  reemplaza: la versión nueva llega aparte. Si ya estaba descomprimida a mano, se
  reutiliza. Las rutas se comprueban, sin enlaces simbólicos y con topes de tamaño.
- **Nota del curso para Obsidian**: cada pull rehace `<curso>.md` con lo último
  que llegó y todo el material enlazado por carpeta, junto con las grabaciones.
- **Cursos sin secciones**: si el profesor sube todo en una sola lista, las reglas
  fijas ya no lo mandan todo a «General». Deciden por el nombre del elemento:
  laboratorios numerados (`Laboratorios/Laboratorio 04`), evaluaciones y clases.

- **Retomar tras una pausa**: una conversación ya no se corta a los 30 minutos sin
  órdenes, sino a las 3 horas. Y si empieza una nueva por una pausa o por tamaño,
  Torvis recibe las últimas cuatro órdenes y respuestas de las 12 horas anteriores
  para poder seguir con lo que estaban haciendo. «Nueva conversación» sigue
  empezando de cero.

- **Excel de notas**: con un `Sistema de evaluación.toml` en la carpeta del ciclo
  (la fórmula de cada curso, del sílabo), cada actualización de Moodle rehace
  `Notas <ciclo>.xlsx`: una hoja por curso con las calificaciones de Moodle, una
  columna «Tu simulación» que nunca se pisa, la fórmula como fórmula de Excel, la
  nota mínima y máxima posibles y el promedio que necesitas en lo que falta para
  aprobar, más un resumen. `torvis md notas` lo rehace a mano. No toca el Excel si
  está abierto. Nueva dependencia del extra `moodle`: `openpyxl`.

- **Agenda**: con `agenda.folder` apuntando a los `.ics` de tu horario (campus
  virtual, Google Calendar u Outlook), Torvis sabe tus clases, laboratorios y
  exámenes con su aula. Lo de esta semana va siempre en su contexto (hoy y mañana
  completos; del resto, solo laboratorios, exámenes y entregas) y para otras
  fechas usa la nueva herramienta de solo lectura `ver_agenda`. Con Moodle
  conectado suma sus entregas, desde una caché que se refresca en segundo plano.

- **Entregas de Moodle**: «Torvis, ¿qué tengo esta semana?» lee el calendario de
  Moodle (tareas y cuestionarios con fecha y día de la semana) y, con el correo
  conectado, lo cruza con los correos de esos días. Avisa de las tareas vencidas
  que Moodle no registra como entregadas, sin afirmar que no las entregaste. Las
  de las 00:00 se dicen como el día anterior a medianoche. Nueva herramienta de
  solo lectura `proximas_entregas` y orden `torvis md tareas`.

- **`torvis md pull`** (también `git moodle pull`): el pull de Moodle con la costumbre de git. Dentro de la
  carpeta de un curso actualiza solo ese curso; fuera, todos. También `git moodle
  log` (novedades del ciclo), `status`, `login` y `logout`. Para `git moodle`
  hay que enlazar `.venv/bin/git-moodle` en `~/.local/bin`.

- **Modo conversación con música**: si hay un reproductor sonando, Torvis no abre
  la ventana de escucha tras responder. Cada orden pide «Torvis» y la música no
  baja mientras hablas con otra persona. Sin música, todo sigue igual.

- **Moodle (aula virtual)**: «Torvis, actualiza la universidad» (o
  `torvis --moodle-pull`) trae el material de tus cursos como un `git pull` a
  `~/Documentos/Universidad/<ciclo>/<código-Curso>/<Sección>/`: archivos sueltos y
  contenido de carpetas, con los enlaces en `Enlaces de Moodle.md` y un resumen de
  cada actualización en `Novedades de Moodle.md`. Teoría y horarios de un curso
  comparten carpeta, se reutiliza tu carpeta del curso si ya existe y las secciones
  se agrupan en Clases, Laboratorios, Evaluaciones, Lecturas y General, con
  nombres cortos y numerados. Trae lo nuevo y lo actualizado, conserva lo que
  el profesor retira y **nunca pisa tus archivos**: si editaste uno, la versión
  nueva llega como «(actualizado)», y si el nombre lo ocupa un archivo tuyo, como
  «(Moodle)». Un archivo que teoría y horario suben igual se guarda una vez. Los
  nombres sirven para sincronizar con Syncthing a Windows o Android (sin «:» ni
  «?», tildes en NFC), y si cambia la forma de nombrar, lo que bajó Torvis y no
  tocaste se reubica solo.
  Funciona aunque la universidad no deje a los alumnos crear un token de la API:
  inicias sesión una vez en una ventana (`torvis --moodle-login`, sirve con inicio
  de sesión único) y Torvis guarda la sesión en el llavero. Nuevo conector MCP
  `torvis-moodle` con `listar_cursos` y `listar_material` (lecturas, sin preguntar)
  y `descargar_material`, que **pide confirmación, también en modo auto**.
  Las cookies solo viajan a tu Moodle y ningún nombre puede salir de la carpeta de
  descargas. Baja hasta cuatro archivos a la vez. Una descarga larga va por tandas
  y solo pregunta una vez por orden: las tandas siguientes no vuelven a pedir
  autorización. Con `moodle.auto = true` (o «Descargar sin preguntar» en el panel,
  apagado por defecto) no pregunta nunca. Ajustes `moodle.url`, `moodle.folder` y
  `moodle.auto`, también en el panel; extra opcional `moodle`.

### Corregido

- **Última respuesta en Inicio**: una respuesta de varios párrafos ya no desborda
  la tarjeta ni tapa los botones del pie; se muestra en un solo párrafo de hasta
  cuatro líneas. La respuesta completa sigue en Conversación.

- **Colores del panel**: botones, campos de texto, burbujas y tarjetas usan el
  turquesa y las superficies de Torvis, no el color del tema del sistema (que
  podía ser morado). Los desplegables siguen el tema: Noctalia no permite
  colorearlos.

- **Detalles del panel (Inicio)**: «Privacidad» ya no se corta; el botón de pausa
  usa el turquesa de Torvis en vez del color del tema; el pie no repite el estado
  que ya se ve bajo el robot; el contenido se centra en vertical y la última
  respuesta va en una tarjeta con borde. Al volver de Ajustes, Inicio ya no se
  descoloca: cada pestaña se construye de nuevo en lugar de heredar los controles
  de la anterior.

- **Nombre mal transcrito**: «Torris» y «Tolvis» también activan a Torvis, y el texto
  inicial de Whisper ya no es una frase completa («Torvis es mi asistente»), que se
  colaba en lo que decías. Antes la frase se descartaba sin aviso.

- **Clave de Azure en el llavero de Linux**: `--set azure.key -` usa Secret Service
  y verifica la lectura antes de guardar la referencia en `config.toml`.
  `--migrate-azure-key` traslada la clave antigua y elimina el texto plano del
  archivo, incluidos sus comentarios. Errores sin secretos y sin respaldo en
  archivos. El panel solo consulta la presencia de la referencia, sin abrir el
  llavero. `keyring` pasa a ser una dependencia básica, independiente del correo.

- **Servicio de Noctalia**: el resumen de respuestas largas respeta los caracteres
  UTF-8, también al reconectar. Evita el error del callback que dejaba de actualizar
  el panel al recortar una tilde o un emoji.
- **Multimedia**: reproducir prioriza el reproductor preferido y las aplicaciones
  de música frente al navegador. La apertura espera una interfaz del reproductor
  solicitado, sin confundir otras aplicaciones que aparezcan en el bus. Spotifast
  usa sus controles nativos; se verifica el estado resultante y no se anuncia éxito
  cuando no se confirma la orden o la canción sigue en pausa. Las órdenes rápidas
  publican el pedido y «Pensando» antes de esperar al reproductor.

- **Estados del asistente**: cuatro estados normales (En espera, Escuchando,
  Pensando y Hablando). La transcripción y el reconocimiento ya no se presentan
  como reposo. La reproducción real, incluida la voz en streaming, determina
  «Hablando»; sintetizar texto o fallar sin audio no lo activa. La ventana de
  conversación se publica como contexto de Escuchando, se conserva al reconectar
  y desaparece al vencer. Las autorizaciones conservan prioridad durante la voz.

### Añadido

- **Medidor del micrófono en Inicio**: rótulo «Micrófono» con el nombre real del
  que usa Torvis en el tooltip (con el filtro de eco, el que alimenta a
  `torvis_mic`) y su nivel en decibelios
  con una marca en el umbral de voz. La barra se anima como un vúmetro (sube rápido,
  baja despacio, hasta ~30 fps). Si el micrófono se desconecta, el panel avisa
  «Sin micrófono». El nivel llega cada ~90 ms, solo con el panel suscrito, y no
  republica el estado; el micrófono se vuelve a comprobar cada 15 s. Se limpian los nombres con
  bytes basura que envían algunos micrófonos USB.

- **Rediseño del panel**: Inicio con robot completo original, animación por estado,
  última respuesta real y controles del servicio; Conversación con búsqueda y nueva
  sesión; Ajustes con navegación lateral, borrador, validación y descarte. Diseño
  azul/turquesa con variante clara y controles nativos de Noctalia.
- **Modo compacto**: mascota, estado, inicio/pausa/reanudación y acceso al panel;
  las autorizaciones siguen visibles y se pueden aprobar o rechazar. Requiere API
  de plugins 42 por la altura ajustada al contenido, validado en Noctalia 5.4.0.
- **Nueva conversación desde el panel**: petición autenticada y procesada por el
  bucle del asistente en reposo, conservando memoria e historial. El evento
  `session_reset` confirma el resultado; enviar la petición no implica éxito.
- **Estado de error persistente en el snapshot** y apariencia coherente entre
  panel, compacto y barra. Fallos de historial y correo visibles, reintento de
  autorizaciones fallidas y manejo de fallos al lanzar controles del servicio.
- **Detener el servicio desde Inicio**, sin cambiar la configuración de arranque.
  Las funciones futuras permanecen pendientes; el chat escrito está deshabilitado.

- **Escucha en tres capas**: micrófono sin eco ni ruido (un proceso de PipeWire
  aparte, `eco.conf`, crea `torvis_mic` sin cambiar el micrófono de otras apps),
  detector de voz humana (Silero VAD, incluido en faster-whisper) y, con el extra
  opcional `huella`, reconocimiento de la voz del usuario. La huella se configura
  diciendo «Torvis, configura mi voz» o desde el panel: se repiten cinco frases y
  se guarda solo un vector en `huella.json`, nunca las grabaciones. El umbral
  depende de la exigencia (baja, media, alta) y se adapta a cuánto se parece la
  voz a sí misma. Solo el panel o la voz pueden pedir una huella nueva.
- **Robot animado de Torvis**: la barra muestra al robot de Torvis como un
  personaje, animado por fotogramas según el estado: en reposo parpadea y mira
  a los lados, mientras **te oye** su pantalla muestra una onda de sonido
  (estado nuevo `hearing`, que se publica en cuanto empiezas a hablar), al
  pensar le salen puntos, al hablar mueve la boca, duda al pedir permiso y
  duerme en pausa o sin conexión. Los fotogramas (cabeza para iconos y cuerpo
  entero) y las secuencias son de Torvis (`src/torvis/robot/`, contrato
  `robot.json`) para que cualquier interfaz los use; el plugin de Noctalia
  recibe una copia y lleva la tabla generada con `service.robot_lua()`. La
  cabecera del panel muestra la cara del estado. Sin imágenes o con el ajuste
  «Robot animado» desactivado, los iconos de siempre.
- **Estado del correo en el panel**: conectado, caducado o sin conectar, con la
  cuenta, y botones para conectar, volver a conectar o desconectar. Conectar abre
  el navegador en segundo plano (Noctalia corta las órdenes a los ~5 s).
  `--correo-status` da el estado en JSON, nunca el token. Si la sesión caducó,
  Torvis lo dice al arrancar.
- **Huella desde varias posiciones**: «Torvis, aprende mi voz desde aquí» (o el
  botón del panel) suma tres frases desde otro punto del cuarto; basta con
  parecerse a una de las posiciones (hasta cuatro). Si una frase con «Torvis» se
  rechaza por poco, Torvis pregunta si debe aprender esa posición: nunca aprende
  sin preguntar, para que la tele no se cuele en la huella.
- **Bajar la música mientras hablas** (`audio.duck`): cuando Torvis espera tu
  orden (modo conversación, tras «Torvis» a secas, una autorización o al
  configurar la voz) y el detector oye voz, el reproductor que suena baja al 30 %
  de su volumen (MPRIS) y vuelve al terminar la frase, siempre. Fuera de esas
  ventanas no se toca: cantar o hablar con alguien no la bajaría y subiría cada
  vez. Si el usuario cambia el volumen mientras tanto, se respeta.
- **Modo conversación**: tras cada respuesta Torvis escucha unos segundos sin
  «Torvis» (`audio.conversation`, 8 s; 0 lo desactiva); «gracias, eso es todo»
  lo cierra. El silencio que termina una frase se ajusta (`audio.silence`). Se
  ignoran las frases que Whisper inventa con ruido y se aceptan las variantes
  del nombre («Torbis», «Thorvis»…).
- **Órdenes rápidas sin Claude** (`quick.enabled`): música, volumen, escritorios
  de Niri, hora y fecha se resuelven en milisegundos. Piden «Torvis» también en
  modo conversación; lo compuesto, lo vago o lo que falle va a Claude.
- **Conector de multimedia** (`torvis.multimedia_mcp`): qué suena, controlar la
  reproducción y poner música en cualquier reproductor por MPRIS; buscar lo añade
  un adaptador por reproductor (hoy Spotifast). `media.player` elige el preferido.
- **Apps instaladas y habilidades aprendidas**: cada orden lleva las apps del
  equipo por tipo (de sus `.desktop`) y `habilidades.md`, donde Claude apunta cómo
  usar una app que tuvo que investigar. Sobrevive a la renovación de sesión.

### Cambiado

- Las autorizaciones por voz aceptan el nombre delante: «Torvis, sí, hazlo» o
  «Torvis, no» ya no se rechazan por no entenderse. También «dale» y «no lo
  hagas». Sigue sin aprobarse una frase que solo contenga «sí» de pasada.
- El modelo de Whisper por defecto es `auto`: `medium` con una GPU NVIDIA de al
  menos 6 GB y `small` en los demás casos. Con voz real desde la cama, `small`
  falló 3 de 6 frases (una sin oír «Torvis») y `medium` ninguna, por unos 120 ms
  más por frase. Un modelo elegido a mano se respeta.
- La sesión de Claude se renueva tras 30 min sin órdenes, al pasar de 40 000
  tokens tras una pausa de 2 min o al llegar a 120 000: reanudar siempre la misma
  duplicaba el tiempo hasta el primer texto. La memoria sigue en `memoria.md`.
- La voz ya no lee el formato Markdown (asteriscos, listas, enlaces, código); el
  texto en pantalla no cambia. Los correos se resumen sin perder fechas, horas,
  lugares, montos ni lo que se pide al usuario.
- El micrófono se abre una sola vez y queda abierto: abrirlo en cada frase
  reconfiguraba el audio y daba un tirón en los juegos. La pausa lo cierra.

- **Ajustes seleccionables en Noctalia (1.2.0)**: navegador predeterminado y
  aplicaciones registradas, entradas de audio, modelos locales de Piper, voces
  sugeridas de Azure y perfiles de Whisper; siempre con opción personalizada.
  Velocidad y tono se ajustan con deslizadores y los parámetros técnicos se
  agrupan en «Más opciones». La detección conserva elecciones y borradores.
- `--get-options` publica opciones locales desde `discovery.py`, sin grabar audio
  ni ejecutar las entradas de escritorio. `--preview-voice JSON` prueba una frase
  fija con el borrador de voz, sin guardarlo, cargar Whisper o revelar claves.
  La muestra de Azure no usa Piper como respaldo para evitar falsear la prueba.
- **Rediseño del panel de Noctalia (1.1.0)**: Inicio con accesos a las funciones
  principales y ejemplos, conversación en tarjetas con búsqueda y fechas, y
  ajustes en seis categorías con todas las preferencias públicas existentes.
  Marca los cambios pendientes, permite descartarlos y valida el umbral y el
  tiempo máximo antes de guardar. Correo muestra los dominios configurados y
  las instrucciones de conexión, sin afirmar que exista una sesión activa.
- Pruebas de interacción del panel y widget con Lua y una UI simulada; CI
  instala Lua para ejecutarlas. Se comprueban guardado, descarte, validación,
  búsqueda, reintentos y autorizaciones, además del lint oficial de Noctalia.
- Dirección de compatibilidad documentada: aplicación independiente del shell
  para otros escritorios Linux y, después, Windows, con adaptadores de plataforma.
- **Correo de solo lectura** (extra opcional `correo`): un conector MCP propio,
  `torvis.correo_mcp`, que Torvis ofrece a Claude con `leer_correos` (lista con
  extractos, 30 por llamada, búsqueda, remitente y marcador para continuar) y
  `leer_correo` (abre uno completo, sin respuestas citadas, hasta 4000
  caracteres). Al ser MCP estándar no depende de Claude Code. Primer origen:
  Gmail API con permiso `gmail.readonly`; la interfaz es neutral para añadir
  Outlook después.
- Solo se leen los dominios de `mail.domains`, filtrados en la consulta y otra
  vez sobre la dirección real del remitente, también al abrir por id; los
  correos enviados por el usuario no se listan.
- `torvis --correo-login` conecta la cuenta con el navegador y guarda el token
  en el llavero del sistema, nunca en un archivo ni en el prompt;
  `--correo-logout` lo borra. Tras el primer inicio de sesión, si no hay
  dominios, se usa el de la cuenta, salvo en cuentas personales (gmail.com,
  outlook.com…).
- La credencial de la app de Google de Torvis viaja en el paquete, de modo que
  cada persona solo inicia sesión; una propia en
  `~/.config/torvis/google_client.json` tiene prioridad.
- Las lecturas de los conectores se aprueban en cualquier modo; cualquier otra
  herramienta MCP se rechaza.
- **Frontend en Noctalia 5**: plugin en Luau (`torvis --install-noctalia`) con
  un widget de estado en la barra y un panel con la conversación en vivo, la
  autorización pendiente con botones Sí / No, el historial y los ajustes.
- **Bus de eventos** en `$XDG_RUNTIME_DIR/torvis/events.sock` (solo el usuario,
  `SO_PEERCRED`): estado, frases dichas, autorizaciones y pausa. Un fallo del
  bus nunca detiene a Torvis.
- **Aprobación con clic**, que compite con la voz: la primera respuesta gana y
  el clic corta la escucha. Solo se acepta desde un proceso que desciende de
  Noctalia y no del proceso de Claude, para que Claude no pueda aprobarse a sí
  mismo; el plugin no la expone por IPC.
- **Historial** en `historial.jsonl` (0600, recortado a 500 entradas;
  `history.enabled` lo desactiva).
- `torvis --set azure.key -` guarda la clave de Azure leyéndola de la entrada
  estándar, sin que aparezca en los argumentos ni en la lista de procesos.
- `torvis --set CLAVE VALOR` (repetible, en un solo proceso para no perder
  cambios) edita `config.toml` conservando comentarios y validando antes de
  escribir; `--get-config` lo muestra sin secretos; `--history`, `--subscribe`
  y `--approve` completan lo que usa el plugin.
- **Arranque automático** como servicio de usuario de systemd ligado a
  `graphical-session.target`: `torvis --install-service` lo genera (sin
  sobrescribir un servicio ajeno) y avisa de las variables de la terminal que
  el servicio no verá, con la línea que las sustituye en `config.toml` y sin
  mostrar la clave. `SIGTERM` termina también la tarea de Claude en curso.
- **Tecla de pausa**: `torvis --toggle-pause` manda `SIGUSR1` a la instancia en
  marcha, cuyo PID guarda ahora el cerrojo. En pausa el micrófono se cierra y
  una notificación avisa de cada cambio. `SIGUSR1` se ignora mientras carga
  Whisper, porque su acción por defecto es terminar el proceso.
- **Archivo de configuración** `~/.config/torvis/config.toml`, con
  `torvis --init-config` para crearlo comentado (permisos 600, sin
  sobrescribir uno existente) y `--config` para usar otro. Prioridad: línea de
  órdenes, entorno, archivo, valor por defecto. Las claves desconocidas, los
  tipos erróneos y los textos de varias líneas (que llegarían al prompt) son
  errores. Una clave de Azure en un archivo legible por otros usuarios genera un
  aviso.
- **Whisper en CPU** (`whisper.device = "cpu"` o `--whisper-device cpu`), con
  `int8`, y modelo configurable (`--whisper-model`). En CPU no se reinicia el
  proceso para cargar CUDA.
- **Respuesta hablada en streaming.** La CLI se invoca con `stream-json` y
  `--include-partial-messages`; el texto llega a trozos, `narrator.py` lo junta
  en frases y un hilo sintetiza la siguiente mientras otro reproduce la actual.
  La primera frase suena en cuanto está escrita. Antes de una autorización se
  termina lo pendiente; Ctrl+C corta la voz y la tarea; el límite hablado de
  1800 caracteres se mantiene, con el texto completo en pantalla. Si no llega
  texto en streaming, se dice la respuesta completa como antes.
- **Voz de Azure Speech**, opcional, por la API REST y sin dependencias nuevas.
  Se activa sola si existe `AZURE_SPEECH_KEY` (con `AZURE_SPEECH_REGION`), o con
  `--tts azure`; la voz se elige con `--azure-voice` o `AZURE_SPEECH_VOICE`.
  Piper queda de respaldo: un fallo de red se cubre con Piper en esa frase y se
  reintenta Azure en la siguiente, y una clave rechazada pasa a Piper el resto
  de la sesión, con un único aviso. El texto se escapa antes de meterlo en el
  SSML y la región se valida, porque forma parte del nombre de host.
- Voces multilingües de otro idioma, como `en-GB-OllieMultilingualNeural`:
  Torvis les indica que el texto está en español (`--azure-lang`, por defecto
  `es-ES`, o la variante de la voz si ya es española). Velocidad y tono
  ajustables con `--azure-rate` y `--azure-pitch`, validados antes de entrar
  en el SSML.
- `tts.py` separa la síntesis de la reproducción: `Voice` recibe un motor y ya
  no carga Piper por su cuenta.
- **Acceso a internet.** `WebSearch` y `WebFetch` se suman a las herramientas, de
  modo que Torvis puede consultar el tiempo, una noticia, un precio o un horario.
  Hasta ahora su mundo acababa en los archivos del equipo y en Niri. La lista que
  recibe Claude se deriva de `policy.TOOLS`, así que ya no puede desincronizarse
  de la que acepta el hook. En modo `--manual`, una búsqueda se autoaprueba como
  lectura y leer una dirección concreta se confirma, porque la dirección puede
  venir de un archivo o de otra página.
- Integración continua en GitHub Actions: pruebas y `ruff` en cada push.
- `ruff` como linter, configurado en `pyproject.toml`, y `uv.lock` versionado
  para que el entorno de desarrollo sea reproducible.
- Pruebas de `cli.py`, que no tenía ninguna: argumentos y búsqueda de la voz.
- **Memoria personal duradera** en `memoria.md`, inyectada en el prompt del
  sistema en cada petición. Sobrevive a «nueva conversación», que es lo que la
  distingue del contexto de la sesión. Es un archivo de texto que el usuario
  puede leer y editar; borrar una línea es olvidar ese dato. Tiene un tope de
  8000 caracteres, con aviso al arrancar si lo pasa, para que una memoria que
  crece sin control no encarezca cada orden.
- `--system-prompt-snapshot off`, para que editar la memoria a mano surta efecto
  en el turno siguiente y no a la conversación siguiente.
- 21 pruebas del bucle de conversación, que no tenía ninguna: activación por
  palabra clave, ventana de continuación, parada, reinicio, y las ramas de
  autorización hablada, por teclado, ambigua y por silencio.
- Opciones `--version` y `--name`, que saca de los fuentes el nombre del usuario.
- Repositorio git, con `.gitignore` para el entorno virtual, los caches de
  Python y los modelos de voz `.onnx`.
- `pyproject.toml` con las dependencias fijadas a las versiones verificadas
  contra el entorno en funcionamiento, y el runtime CUDA como extra `cuda`.
- `README.md` y este registro de cambios, en sustitución de `LEEME_V2.txt`.

### Cambiado

- El silencio que cierra una frase pasa de unos 0,7 s a 1 s
  (`SILENCE_BLOCKS` de 24 a 33): una pausa para pensar ya no corta lo que se
  está diciendo.
- El código pasa a un paquete instalable en `src/torvis/`, con el comando
  `torvis` como punto de entrada. El `main()` de 246 líneas de `torvis2.py`
  queda repartido en `cli.py` (arranque), `app.py` (bucle de conversación) y
  `audio.py` (micrófono, Whisper y Piper), con `Console` como gemelo de `Voice`
  para el modo `--text`: el bucle es el mismo en voz y en teclado.
- Los módulos dejan de llevar la versión en el nombre, de modo que una versión
  nueva ya no obliga a renombrar archivos ni a reescribir la documentación. La
  versión vive solo en `src/torvis/__init__.py` y la expone `torvis --version`.
- `atomic_json` se muda de `hook.py` a `storage.py`: es estado, no permisos.
- El hook se invoca como `python -m torvis.hook`, no por ruta, así que funciona
  desde cualquier carpeta de trabajo.
- Las pruebas se reparten en `tests/`, una por módulo.
- `Ctrl+C` durante una tarea la cancela y Torvis sigue escuchando; durante la
  lectura de la respuesta solo la corta. Antes cerraba Torvis en cualquier caso,
  aunque el README decía que detenía la ejecución activa.
- El modelo de voz se busca primero en `~/.local/share/torvis/`. Antes solo se
  encontraba en la carpeta actual o en la del proyecto, así que una instalación
  no editable no arrancaba.

### Corregido

- Descartar cambios restaura también el texto visible de los campos de Noctalia,
  que solo toman su valor inicial al crearse. Los fallos al iniciar la detección
  o la muestra permiten volver a intentarlo.
- El panel y el widget muestran el mismo estado de pausa, también durante el
  arranque. Las autorizaciones permanecen visibles en todas las pestañas y su
  texto aparece en la barra aunque se haya ocultado la etiqueta habitual.
- El borrador admite los valores booleanos y de texto del interruptor de
  historial; los fallos de autorización permiten reintentar y un reinicio
  fallido conserva el aviso de cambios por aplicar.
- Pulsar «Reiniciar Torvis» varias veces seguidas bloqueaba el servicio
  («start of the service was attempted too often»): systemd cuenta también los
  reinicios manuales para el límite pensado para fallos en bucle. El panel
  ejecuta ahora `systemctl --user reset-failed` antes de arrancar o reiniciar.
- El botón «Arrancar Torvis» del panel fallaba con «Unit torvis.service not
  found» si el servicio no estaba instalado. Ahora lo instala y lo activa antes
  de arrancarlo.
- `azure.rate`, `azure.pitch`, `azure.language` y `azure.region` no se
  validaban en el archivo de configuración: un valor como `"rápido"` solo
  fallaba al arrancar el servicio. Ahora se comprueba su formato al leerlo.
- El cerrojo de instancia única se abría truncando el archivo, así que una
  segunda instancia borraba el contenido antes de comprobar que no podía
  arrancar.
- La sección de desarrollo del README recomendaba `uv sync` y `uv run`, que
  desinstalan las bibliotecas CUDA del extra `cuda`.
- El prompt daba por hecho al usuario («Andre»), el sistema («CachyOS») y el
  navegador («Zen»), y la lista de programas del modo manual estaba fijada en
  el código. Ahora salen de la configuración; sin ella, el nombre viene de la
  cuenta del sistema y el sistema de `/etc/os-release`, y no se supone ningún
  navegador.
- `--name` solo cambiaba el saludo: el prompt del sistema decía siempre
  «asistente personal por voz de Andre». Ahora usa el nombre configurado.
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

### Corregido

- Moodle ya no deja a veces una copia «(2)» de un archivo que está en las dos
  versiones de un curso: pasaba cuando la copia terminaba de bajar antes que el original.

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
[2.2.0-beta.8]: #220-beta8---2026-12-28
[2.2.0-beta.7]: #220-beta7---2026-12-26
[2.2.0-beta.6]: #220-beta6---2026-12-26
[2.2.0-beta.5]: #220-beta5---2026-12-26
[2.2.0-beta.4]: #220-beta4---2026-12-25
[2.2.0-beta.3]: #220-beta3---2026-12-25
[2.2.0-beta.2]: #220-beta2---2026-12-25
[2.2.0-beta.1]: #220-beta1---2026-12-25
[2.1.0]: #210
