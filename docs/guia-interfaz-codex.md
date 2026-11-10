# Guía: mejorar la interfaz de Torvis con Codex

La interfaz gráfica de Torvis es el plugin de Noctalia 5 en
`src/torvis/noctalia_plugin/`:

| Archivo | Qué hace |
|---|---|
| `service.luau` | Único sitio que lanza procesos (`torvis --subscribe`, `--history`, `--get-config`, `--set`, `--approve`, systemd). Publica `torvis.snap`, `torvis.history`, `torvis.config`, `torvis.result`. |
| `widget.luau` | Icono y texto en la barra según el estado. Clic: panel. Clic derecho: pausa. |
| `panel.luau` | Pestañas Conversación (tarjeta actual, autorización Sí/No, historial) y Ajustes (formulario que escribe `config.toml`). |
| `translations/{es,en}.json` | Textos. |
| `src/torvis/events.py` | Bus de eventos (socket) del que lee `--subscribe`; snapshot y eventos `state`, `heard`, `approval`, `approval_done`… |

## Cómo está hoy (diagnóstico)

1. **La conversación no parece una conversación.** Solo se ve la última orden
   («Tú: …») y la respuesta en gris. El historial es una lista plana de 40
   entradas, sin agrupar por día ni buscar.
2. **Sin entrada de texto.** Si no puedes hablar (biblioteca, reunión), el panel
   no sirve para dar una orden.
3. **La autorización da poco contexto.** Solo `summary`; no dice qué
   herramienta, qué archivo u orden exacta, ni cuánto falta para que caduque.
4. **Ajustes en una sola columna larga.** Mezcla identidad, voz y transcripción;
   la lista de voces de Azure está escrita en el código; no hay «probar voz»,
   ni micrófono, ni modelo de Whisper, ni estado del correo; no hay «descartar
   cambios».
5. **Incoherencias pequeñas:** el widget muestra «En pausa» en `listening` y
   `starting`; el panel solo en `listening`, y su tabla `STATES` no tiene
   `paused`. Los tres archivos repiten la lógica de «qué estado mostrar».
6. **Nada comprueba las traducciones:** una clave que falta en `en.json` o un
   `tr("…")` mal escrito solo se ve al abrir el panel.

## Propuesta, por fases

Cada fase es un PR pequeño. Orden recomendado: 0 → 1 → 2 → 3 → 5 → 4 → 6.
La fase 4 toca el núcleo y la seguridad: déjala para cuando el resto esté
estable.

### Fase 0 — Preparar el repo para Codex
- `AGENTS.md` ya existe en la raíz (Codex lo lee solo): reglas, órdenes e
  invariantes de seguridad.
- Test `tests/test_translations.py`: `es.json` y `en.json` tienen las mismas
  claves, y cada `tr("clave")` / `noctalia.tr("clave")` de los `.luau` existe
  (regex sobre los archivos; las claves construidas como `"tab." .. id` se
  listan a mano en el test).

### Fase 1 — Estado coherente y visible
- Un solo módulo de «apariencia por estado» (glifo, color, texto) usado por
  widget y panel, o al menos la misma tabla y la misma función `current()` en
  ambos. Corregir `paused`.
- Cabecera del panel: el glifo y el color del estado actual (no un robot fijo),
  y el texto debajo.
- Widget: en `approval`, texto siempre visible aunque `show_label` sea falso,
  para que no pase desapercibido.

### Fase 2 — La conversación como chat
- Mostrar el turno actual como dos burbujas: la tuya (alineada a la derecha,
  `primary_container`) y la de Torvis (izquierda, `surface_container`), con la
  respuesta creciendo mientras habla (ya llega en `snap.answer`).
- Indicador de «pensando» dentro de la burbuja de Torvis.
- Historial agrupado por día («Hoy», «Ayer», fecha), con las mismas burbujas,
  las fallidas con borde `error`, y un botón para copiar una respuesta si el
  API de Noctalia ofrece portapapeles.
- Campo de búsqueda que filtra el historial en el propio panel.

### Fase 3 — Autorización con contexto
- Mostrar la herramienta (`tool`) con un icono (terminal, archivo, web, correo)
  y el detalle exacto en un bloque monoespaciado, plegable si es largo.
- Cuenta atrás hasta que caduque. Ojo: `APPROVAL_TIMEOUT` (15 s, en `app.py`)
  es lo que espera **cada intento** de escuchar la voz, y si Torvis no entiende
  la respuesta pregunta «¿Sí o no?» y espera otros 15 s. Por eso `expires_at`
  (nuevo en `Approval.public()`, `events.py`) debe renovarse en cada intento
  y publicarse en un evento, no calcularse una vez al crear la autorización.
- No cambiar las reglas de quién puede aprobar (ver «Invariantes»).

### Fase 4 — Escribir una orden desde el panel (toca el núcleo)
- Entrada de texto al pie de la pestaña Conversación.
- Necesita una orden nueva en el bus, p. ej. `{"cmd": "ask", "text": "…"}`, y
  `torvis --ask TEXTO` en `cli.py`, que entre en la misma cola que la voz y pase
  por la misma política de permisos.
- **Seguridad:** aplicar la misma comprobación de origen que `approve`
  (`approval_allowed`: desciende de Noctalia y no de Claude), para que Claude no
  pueda darse órdenes a sí mismo por esta vía. Tests en `test_frontend.py`.
- Mientras Torvis está en pausa, la orden escrita sí se acepta (la pausa cierra
  el micrófono, no el asistente): decidirlo explícitamente y documentarlo.

### Fase 5 — Ajustes por secciones
- Secciones plegables o subpestañas: **Tú** (nombre, navegador), **Voz**
  (motor, voz, velocidad, tono, botón «Probar voz»), **Escucha** (micrófono,
  modelo y dispositivo de Whisper), **Correo** (conectado/no, dominios
  permitidos, botones conectar/desconectar que lanzan `--correo-login` /
  `--correo-logout` desde `service.luau`), **Privacidad** (historial).
- La sección Correo necesita dos cosas que hoy no existen:
  - **Estado:** una orden `torvis --correo-status` que escriba en JSON si hay
    sesión, con qué cuenta y si caducó, mirando el llavero **sin mostrar nunca
    el token**. Con su prueba, simulando el llavero.
  - **Conectar sin bloquear:** `--correo-login` abre el navegador y espera a
    que la persona inicie sesión, a veces minutos. `service.luau` debe lanzarlo
    sin bloquear el panel, mostrar «Esperando inicio de sesión…» y el enlace
    que imprime (por si el navegador no se abre), y refrescar el estado al
    terminar. Tras conectar o cambiar dominios, Torvis necesita reinicio.
- La lista de voces sale de `--get-config` (nueva clave `voices`, con las de
  `config.toml` más un valor por defecto), no del `.luau`.
- Botón «Descartar cambios» y marca en los campos modificados.
- Indicar qué campos necesitan reinicio y cuáles no.
- «Probar voz» necesita `torvis --say TEXTO` (usa los valores del borrador sin
  guardarlos, o los guardados).

### Fase 6 — Pulido
- Textos en inglés revisados, sin nada específico de una universidad o persona.
- Revisar el panel con el tema claro y el oscuro de Noctalia, y a 440 px.
- Actualizar `noctalia_plugin/README.md`, `README.md` y `CHANGELOG.md`.
- Subir `version` en `plugin.toml`.

## Reglas para los agentes

Están en `AGENTS.md`, en la raíz del repo: idioma, alcance general, órdenes
(con `--no-sync`, que si no se desinstalan los extras `cuda` y `correo`), git
sin atribuciones ni push, reglas del plugin e invariantes de seguridad, también
los del correo. Si una regla cambia, se cambia allí y no aquí.

## Cómo trabajar con Codex

1. Abre Codex en la raíz del proyecto (`codex` en
   `~/Proyectos/Torvis-AsistenteVirtual-Linux-Niri`). Empieza en modo que pida
   aprobación para ejecutar órdenes.
2. Una fase por sesión y una rama por fase (`git switch -c ui/fase-1`).
3. Pídele primero un plan sin tocar nada, revísalo, y luego que lo haga.
4. Revisa tú el diff y pruébalo en la barra antes de hacer commit.

### Prompts listos para pegar

**Fase 0**
> Lee `AGENTS.md` y la Fase 0 de `docs/guia-interfaz-codex.md`. Añade
> `tests/test_translations.py` como se describe. Ejecuta ruff y las pruebas
> con las órdenes de `AGENTS.md`. Si encuentras claves que faltan, dime cuáles
> antes de añadirlas.

**Fase 1**
> Lee `AGENTS.md` y la Fase 1 de `docs/guia-interfaz-codex.md`. Primero
> explícame en qué archivos y funciones vas a tocar y cómo vas a unificar la
> apariencia por estado entre `widget.luau` y `panel.luau`. No edites todavía.

**Fase 2**
> Implementa la Fase 2 de la guía en `panel.luau`. Mantén `historyList()` y
> `nowCard()` como funciones separadas y pequeñas. Añade las claves nuevas a
> ambos JSON. No cambies `service.luau` salvo que sea imprescindible y
> explícame por qué.

**Fase 3**
> Implementa la Fase 3. Añade `expires_at` a `Approval.public()` en
> `events.py` con su test, y muéstralo en `approvalCard()`. No cambies quién
> puede aprobar.

**Fase 4**
> Diseña (sin implementar) la Fase 4: orden `ask` en el bus, `--ask` en la CLI,
> la comprobación de origen y los tests. Dame el plan y los riesgos.

**Fase 5**
> Implementa la Fase 5 por partes: primero las secciones y «Descartar
> cambios»; luego `voices` en `--get-config`; luego `--correo-status` con su
> prueba; luego la sección Correo, con el inicio de sesión sin bloquear el
> panel. Para cada parte, ruff y las pruebas, y para.

## Cómo comprobar cada fase

- `uv run --no-sync ruff check && uv run --no-sync python -m unittest discover`
- `.venv/bin/torvis --install-noctalia`, abrir el panel y recorrer: apagado →
  arrancar → orden por voz → autorización Sí y No → pausa → ajustes, guardar,
  reiniciar.
- Ver errores del plugin en el registro de Noctalia y de Torvis con
  `journalctl --user -u torvis -f`.
