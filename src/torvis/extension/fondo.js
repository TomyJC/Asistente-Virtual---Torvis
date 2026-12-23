// El puente entre Torvis y la pestaña que el usuario está viendo. Solo contesta
// a lo que pide Torvis por el canal nativo del navegador: no hay puertos
// abiertos, ni servidores, ni nada que se lea sin que el usuario lo pida.
const api = globalThis.browser ?? globalThis.chrome;
const HOST = "torvis.navegador";
// Aquí no se mira ni se toca nada: son bóvedas de contraseñas.
const PRIVATE = /(^|\.)(vault\.bitwarden\.(com|eu)|passwords\.google\.com|my\.1password\.(com|eu|ca)|lastpass\.com|app\.dashlane\.com|pass\.proton\.me|keepersecurity\.(com|eu))$/i;
const LOST = "La página cambió desde que la leíste. Vuelve a leerla.";

let port = null, wait = 1000, focused = 0, error = null;

async function paused() {
  return (await api.storage.local.get("pausa")).pausa === true;
}

function mark() {
  api.action.setBadgeText({ text: port ? "" : "!" });
}

async function connect() {
  if (port || await paused() || port) return;   // dos avisos a la vez: una sola conexión
  let opened;
  try {
    opened = api.runtime.connectNative(HOST);
  } catch (exc) {
    error = String(exc?.message ?? exc);
    return;
  }
  port = opened;
  opened.onMessage.addListener(async (message) => {
    if (message?.hola) {
      error = null; wait = 1000; mark();
      // Torvis trae una versión nueva (ya copiada en su carpeta): se recarga sola. Solo la
      // familia de Chrome carga la carpeta; la de Firefox se actualiza con su paquete.
      if (message.version && message.version !== api.runtime.getManifest().version
          && api.runtime.getURL("").startsWith("chrome-extension:")) api.runtime.reload();
      return;
    }
    let reply;
    try {
      reply = { id: message.id, datos: await answer(message) };
    } catch (exc) {
      reply = { id: message.id, error: String(exc?.message ?? exc) };
    }
    try { opened.postMessage(reply); } catch { /* se cerró mientras tanto */ }
  });
  opened.onDisconnect.addListener((gone) => {
    error = (gone?.error ?? api.runtime.lastError)?.message ?? null;
    if (port !== opened) return;
    port = null;
    mark();
    setTimeout(connect, wait);
    wait = Math.min(wait * 2, 60000);
  });
  mark();
}

async function current() {
  const window = await api.windows.getLastFocused({ windowTypes: ["normal"] }).catch(() => null)
    ?? await api.windows.getLastFocused();
  const [tab] = await api.tabs.query({ active: true, windowId: window.id });
  if (!tab) throw new Error("No hay ninguna pestaña abierta.");
  return tab;
}

function allowed(tab) {
  let url;
  try { url = new URL(tab.url); } catch { throw new Error("El navegador no deja leer esta pestaña."); }
  if (!["http:", "https:"].includes(url.protocol)) {
    throw new Error("El navegador no deja leer esta pestaña: es una página interna, un archivo o un PDF.");
  }
  if (PRIVATE.test(url.hostname)) throw new Error("Es un gestor de contraseñas: ahí no miro ni escribo.");
  return tab;
}

async function run(tab, frameIds, op, data) {
  const target = frameIds ? { tabId: tab, frameIds } : { tabId: tab, allFrames: true };
  try {
    await api.scripting.executeScript({ target, files: ["pagina.js"] });
    return await api.scripting.executeScript({
      target, func: (o, d) => globalThis.torvisPagina[o](d), args: [op, data],
    });
  } catch (exc) {
    throw new Error("No pude entrar en la página (" + String(exc?.message ?? exc).slice(0, 150)
      + "). Puede que el navegador no dé permiso a Torvis en este sitio.");
  }
}

function settle(tabId, time = 8000) {
  // Tras un clic: un momento para que empiece a cargar, y hasta que termine.
  return new Promise((resolve) => {
    const start = Date.now();
    const look = async () => {
      const tab = await api.tabs.get(tabId).catch(() => null);
      if (!tab || (tab.status === "complete" && Date.now() - start > 700) || Date.now() - start > time) resolve(tab);
      else setTimeout(look, 150);
    };
    setTimeout(look, 400);
  });
}

// «f0e12» → marco 0, elemento 12 (las referencias que da leer).
function split(ref) {
  const found = /^f(\d+)e(\d+)$/.exec(String(ref));
  if (!found) throw new Error(`«${ref}» no es una referencia de la última lectura.`);
  return [Number(found[1]), Number(found[2])];
}

async function reading(message) {
  const saved = (await api.storage.session.get("lectura")).lectura;
  if (!saved || saved.id !== message.lectura) throw new Error(LOST);
  const tab = await api.tabs.get(saved.tab).catch(() => null);
  if (!tab) throw new Error("Esa pestaña ya se cerró.");
  return { tab: allowed(tab), saved };
}

async function one(message, op, data) {
  const { tab, saved } = await reading(message);
  const [frame, element] = split(message.ref);
  const [result] = await run(tab.id, [frame], op, { ...data, documento: saved.marcos[frame], ref: element });
  if (!result?.result) throw new Error(LOST);
  if (result.result.error) throw new Error(result.result.error);
  return { tab, value: result.result };
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Abre una pestaña nueva en la ventana que el usuario usó último y la pone delante:
// lo que tenía abierto no se pierde.
async function show(tab) {
  await api.windows.update(tab.windowId, { focused: true }).catch(() => null);
  const after = await settle(tab.id, 15000);
  if (!after) throw new Error("La pestaña se cerró.");
  return { pestana: after.id, titulo: after.title, direccion: after.url };
}

async function go(url) {
  let parsed;
  try { parsed = new URL(url); } catch { throw new Error("Esa dirección no es válida."); }
  if (!["http:", "https:"].includes(parsed.protocol)) throw new Error("Solo abro direcciones http o https.");
  if (PRIVATE.test(parsed.hostname)) throw new Error("Es un gestor de contraseñas: ahí no entro.");
  const window = await api.windows.getLastFocused({ windowTypes: ["normal"] }).catch(() => null);
  return show(await api.tabs.create({ url: parsed.href, active: true, ...(window ? { windowId: window.id } : {}) }));
}

async function search(text) {
  text = String(text ?? "").trim();
  if (!text) throw new Error("¿Qué busco?");
  if (!api.search?.query) return go("https://duckduckgo.com/?q=" + encodeURIComponent(text));
  // Con el buscador que el usuario eligió en su navegador.
  const before = new Set((await api.tabs.query({})).map((t) => t.id));
  await api.search.query({ text, disposition: "NEW_TAB" });
  for (let i = 0; i < 50; i++) {
    const fresh = (await api.tabs.query({})).find((t) => !before.has(t.id));
    if (fresh) return show(fresh);
    await sleep(150);
  }
  throw new Error("El navegador no abrió la búsqueda.");
}

async function answer(message) {
  if (await paused()) throw new Error("El usuario puso en pausa la extensión.");
  if (message.op === "estado") {
    const window = await api.windows.getLastFocused().catch(() => null);
    return { foco: window?.focused ? Date.now() : focused };
  }
  if (message.op === "leer") {
    const tab = allowed(message.pestana ? await api.tabs.get(message.pestana) : await current());
    if (message.bajar) {
      await run(tab.id, [0], "bajar", {});
      await new Promise((resolve) => setTimeout(resolve, 1200));
    }
    const results = await run(tab.id, null, "leer", {});
    const frames = results.filter((r) => r.result?.texto).sort((a, b) => a.frameId - b.frameId);
    const id = crypto.randomUUID().slice(0, 8);
    await api.storage.session.set({ lectura: { id, tab: tab.id,
      marcos: Object.fromEntries(frames.map((f) => [f.frameId, f.result.documento])) } });
    return { lectura: id, pestana: tab.id, titulo: tab.title, direccion: tab.url,
      texto: frames.map((f) => f.result.texto.replaceAll("[[e", `[[f${f.frameId}e`)).join("\n\n--- marco ---\n") };
  }
  if (message.op === "rellenar") {
    const out = [];
    for (const field of message.campos) {
      try {
        const { value } = await one({ ...message, ref: field.ref }, "rellenar", { valor: field.valor, buscar: field.buscar });
        out.push({ ref: field.ref, ...value });
        if (field.buscar) await settle(message.pestana ?? (await reading(message)).tab.id);
      } catch (exc) {
        out.push({ ref: field.ref, error: exc.message });
      }
    }
    return { campos: out };
  }
  if (message.op === "ir") return go(message.direccion);
  if (message.op === "buscar") return search(message.texto);
  if (message.op === "describir") return (await one(message, "describir", {})).value;
  if (message.op === "pulsar") {
    const before = await api.tabs.query({});
    // La etiqueta que se aprobó: si el botón ya es otro, no se pulsa.
    const { tab, value } = await one(message, "pulsar", { etiqueta: message.etiqueta });
    const after = await settle(tab.id);
    const known = new Set(before.map((t) => t.id));
    const fresh = (await api.tabs.query({})).find((t) => !known.has(t.id) && t.openerTabId === tab.id);
    return { ...value, titulo: after?.title, direccion: after?.url, cambio: after?.url !== tab.url,
      ...(fresh ? { pestana_nueva: fresh.title || fresh.pendingUrl || fresh.url } : {}) };
  }
  throw new Error("Esta versión de la extensión no sabe hacer eso: actualízala.");
}

api.windows.onFocusChanged.addListener((id) => { if (id !== api.windows.WINDOW_ID_NONE) focused = Date.now(); });
api.runtime.onStartup.addListener(connect);
api.runtime.onInstalled.addListener(connect);
// El navegador duerme la extensión cuando no se usa: la alarma la despierta.
api.alarms.create("conectar", { periodInMinutes: 1 });
api.alarms.onAlarm.addListener(connect);
api.runtime.onMessage.addListener((message, sender, reply) => {
  if (sender.id !== api.runtime.id || sender.tab) return false;
  (async () => {
    if (message?.op === "pausa") {
      await api.storage.local.set({ pausa: message.valor === true });
      if (message.valor) { const old = port; port = null; old?.disconnect(); } else { wait = 1000; await connect(); }
    } else if (!port) await connect();
    await new Promise((resolve) => setTimeout(resolve, 400));
    reply({ conectado: port !== null && error === null, pausa: await paused(), error });
  })();
  return true;
});
connect();
