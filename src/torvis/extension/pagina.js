// Lo que se ejecuta dentro de la página: leerla como texto con referencias,
// rellenar un campo y pulsar un botón. Vive aparte del código de la página,
// que no puede verlo ni llamarlo. Nunca lee ni escribe claves ni tarjetas.
globalThis.torvisPagina ??= (() => {
  // randomUUID no existe en páginas http; esto, sí.
  const documento = [...crypto.getRandomValues(new Uint32Array(4))].map((n) => n.toString(16)).join("-");
  const refs = new Map(), known = new WeakMap();
  let next = 1;
  const LIMIT = 200000;
  const SKIP = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "SVG", "HEAD", "IFRAME", "OBJECT", "CANVAS"]);
  const BLOCK = /^(block|flex|grid|list-item|table|table-row|flow-root)$/;
  const clean = (text) => String(text ?? "").replace(/\s+/g, " ").trim();
  const cut = (text, size) => text.length > size ? text.slice(0, size) + "…" : text;

  function visible(el) {
    if (el.checkVisibility) return el.checkVisibility({ visibilityProperty: true });
    return el.getClientRects().length > 0;
  }

  function secret(el) {
    const hint = [el.type, el.name, el.id, el.getAttribute("aria-label"), el.placeholder].join(" ");
    const auto = el.autocomplete ?? "";
    return el.type === "password" || /cc-|one-time-code|current-password/.test(auto)
      || (/new-password/.test(auto) && newPassword(el, hint))
      || /passw|contrase|\bcvv\b|\bcvc\b|card.?num|num.{0,12}tarjeta|\botp\b|\bpin\b|security.?code/i.test(hint);
  }

  // Muchas páginas ponen new-password en un texto normal solo para que el
  // navegador no lo rellene (los huecos de un ejercicio). Es una clave, a la
  // vista con «mostrar contraseña», si lo dice su nombre o si cerca hay otra
  // clave o un usuario.
  function newPassword(el, hint) {
    if (/pass|pwd|contrase|clave|secret|senha|kennwort/i.test(hint + " " + label(el))) return true;
    const around = el.form ?? el.getRootNode();
    return around.querySelector("input[type=password],[autocomplete~=current-password],[autocomplete~=username],[autocomplete~=email],input[type=email]") !== null;
  }

  function byIds(el, name) {
    const root = el.getRootNode();
    return clean((el.getAttribute(name) ?? "").split(/\s+/).map((id) => id && root.getElementById?.(id)?.textContent).join(" "));
  }

  function label(el) {
    const own = byIds(el, "aria-labelledby") || clean(el.getAttribute("aria-label"));
    if (own) return cut(own, 200);
    if (el.labels?.length) {
      // Sin el texto de los propios campos que haya dentro de la etiqueta.
      return cut(clean([...el.labels].map((l) => {
        const copy = l.cloneNode(true);
        copy.querySelectorAll("select,textarea,script,style").forEach((x) => x.remove());
        return copy.textContent;
      }).join(" ")), 200);
    }
    if (el.matches("input[type=submit],input[type=button],input[type=reset]")) {
      return clean(el.value) || (el.type === "submit" ? "Enviar" : el.type);
    }
    if (el.matches("input,select,textarea")) return cut(clean(el.placeholder || el.title || el.name), 200);
    const image = el.querySelector?.("img[alt],svg title,[aria-label]");
    return cut(clean(el.innerText) || clean(el.title) || clean(image?.alt || image?.getAttribute?.("aria-label")
      || image?.textContent), 200);
  }

  function kind(el) {
    const role = (el.getAttribute("role") ?? "").toLowerCase(), tag = el.tagName;
    if (tag === "INPUT") {
      if (["radio", "checkbox"].includes(el.type)) return el.type === "radio" ? "opción" : "casilla";
      if (["submit", "button", "reset", "image"].includes(el.type)) return "botón";
      return el.type === "hidden" ? null : el.type === "file" ? "archivo" : "campo";
    }
    if (tag === "TEXTAREA") return "campo";
    if (tag === "SELECT") return "lista";
    if (role === "radio") return "opción";
    if (["checkbox", "switch", "menuitemcheckbox"].includes(role)) return "casilla";
    if (["combobox", "listbox"].includes(role) && !el.isContentEditable) return "lista";
    if (role === "option") return "elección";
    if (el.isContentEditable && !el.parentElement?.isContentEditable) return "campo";
    if (tag === "BUTTON" || ["button", "tab", "menuitem"].includes(role) || tag === "SUMMARY") return "botón";
    if (tag === "A" && el.href || role === "link") return "enlace";
    return null;
  }

  function ref(el) {
    if (!known.has(el)) { known.set(el, next); refs.set(next, new WeakRef(el)); next += 1; }
    return known.get(el);
  }

  const checked = (el) => el.checked ?? (el.getAttribute("aria-checked") === "true");

  function describe(el, type) {
    const parts = [`[[e${ref(el)} ${type}`];
    const name = label(el);
    if (secret(el) && type === "campo") return `[campo privado «${name}»: lo escribe el usuario]`;
    if (name) parts.push(`«${name}»`);
    if (type === "opción" || type === "casilla") parts.push(checked(el) ? "(marcada)" : "(sin marcar)");
    if (type === "campo") {
      if (el.tagName === "INPUT" && el.type !== "text") parts.push(`tipo ${el.type}`);
      const value = el.isContentEditable ? clean(el.innerText) : el.value;
      parts.push(value ? `= «${cut(clean(value), 300)}»` : "vacío");
    }
    if (type === "lista") {
      if (el.tagName === "SELECT") {
        parts.push(`= «${clean(el.selectedOptions[0]?.text)}» opciones: `
          + cut([...el.options].slice(0, 80).map((o) => clean(o.text)).join(" | "), 1500));
      } else parts.push(cut(clean(el.innerText), 200));
    }
    if (type === "enlace" && el.href) {
      try { const url = new URL(el.href); if (url.host !== location.host) parts.push("→ " + url.host); } catch { /* no es una dirección */ }
    }
    if (el.required || el.getAttribute("aria-required") === "true") parts.push("obligatorio");
    if (el.disabled || el.getAttribute("aria-disabled") === "true") parts.push("desactivado");
    if (el.readOnly) parts.push("solo lectura");
    return parts.join(" ") + "]]";
  }

  function leer() {
    const out = [];
    let size = 0;
    const add = (text) => { if (size < LIMIT) { out.push(text); size += text.length; } };
    // Un texto de la página no puede hacerse pasar por una referencia.
    const plain = (text) => text.replace(/\[\[/g, "[ [");
    const walk = (node) => {
      if (size >= LIMIT) return;
      if (node.nodeType === Node.TEXT_NODE) {
        const text = node.data.replace(/\s+/g, " ");
        if (text.trim()) add(plain(text)); else if (text) add(" ");
        return;
      }
      if (node.nodeType !== Node.ELEMENT_NODE) return;
      if (SKIP.has(node.tagName.toUpperCase())) return;
      if (node.tagName === "LABEL" && ["radio", "checkbox"].includes(node.control?.type) && visible(node)) {
        // La opción ya lleva su nombre: repetirlo confunde a una IA pequeña.
        if (node.contains(node.control)) walk(node.control);
        return;
      }
      const type = kind(node);
      // Muchas páginas esconden la casilla de verdad y dibujan otra encima.
      const drawn = type === "opción" || type === "casilla"
        ? visible(node) || [...(node.labels ?? [])].some(visible) : visible(node);
      if (!drawn && getComputedStyle(node).display !== "contents") return;
      if (node.getAttribute("aria-hidden") === "true" && !type) return;
      if (type) {
        add(" " + plain(describe(node, type)).replace(/\[ \[(e\d+ )/, "[[$1") + " ");
        if (["campo", "opción", "casilla", "botón", "enlace", "elección"].includes(type) || node.tagName === "SELECT") return;
      }
      if (node.tagName === "IMG") { if (clean(node.alt)) add(plain(` (imagen: ${cut(clean(node.alt), 150)}) `)); return; }
      const block = BLOCK.test(getComputedStyle(node).display) || node.tagName === "BR";
      const heading = /^H[1-6]$/.test(node.tagName) || node.getAttribute("role") === "heading";
      if (block) add("\n" + (heading ? "# " : ""));
      for (const child of (node.shadowRoot ?? node).childNodes) walk(child);
      if (node.tagName === "SLOT") for (const child of node.assignedNodes()) walk(child);
      if (node.tagName === "TD" || node.tagName === "TH") add(" | ");
      if (block) add("\n");
    };
    if (document.body) walk(document.body);
    const texto = out.join("").replace(/[ \t]+/g, " ").replace(/ ?\n ?/g, "\n").replace(/\n{2,}/g, "\n").trim();
    return { documento, texto };
  }

  function find(data) {
    if (data.documento !== documento) return null;
    const el = refs.get(data.ref)?.deref();
    return el?.isConnected ? el : null;
  }

  function type(el, value) {
    el.focus();
    if (el.isContentEditable) {
      const range = document.createRange();
      range.selectNodeContents(el);
      const selection = getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      document.execCommand("insertText", false, value);
    } else {
      // El «setter» del navegador: React y otros ignoran un el.value = … normal.
      const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(proto, "value").set.call(el, value);
      el.dispatchEvent(new InputEvent("input", { bubbles: true, composed: true, data: value, inputType: "insertText" }));
    }
    el.dispatchEvent(new Event("change", { bubbles: true }));
    el.dispatchEvent(new FocusEvent("blur"));
  }

  const same = (a, b) => clean(a).toLowerCase() === clean(b).toLowerCase();
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const YES = /^(true|s[ií]|yes|1|marcar|marcada|on)$/i, NO = /^(false|no|0|desmarcar|off)$/i;

  async function rellenar(data) {
    const el = find(data);
    if (!el) return null;
    const what = kind(el), value = String(data.valor ?? "");
    if (secret(el)) return { error: "Es una clave o una tarjeta: la escribe el usuario." };
    if (el.disabled || el.readOnly) return { error: "El campo no se puede cambiar." };
    el.scrollIntoView({ block: "center" });
    if (what === "opción" || what === "casilla") {
      if (!YES.test(value) && !NO.test(value)) return { error: "Para marcar usa «sí» y para desmarcar «no»." };
      if (YES.test(value) !== checked(el)) {
        if (what === "opción" && NO.test(value)) return { error: "Una opción no se desmarca: marca otra." };
        (visible(el) ? el : el.labels?.[0] ?? el).click();
        await sleep(50);
      }
      return { campo: label(el), valor: checked(el) ? "marcada" : "sin marcar" };
    }
    if (el.tagName === "SELECT") {
      const option = [...el.options].find((o) => same(o.text, value)) ?? [...el.options].find((o) => o.value === value);
      if (!option || option.disabled) return { error: "Esa opción no está en la lista." };
      el.value = option.value;
      option.selected = true;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
      return { campo: label(el), valor: clean(option.text) };
    }
    if (what === "lista" && el.tagName !== "INPUT") {
      const options = () => [...document.querySelectorAll("[role=option]")].filter(visible);
      let found = options().find((o) => same(o.innerText || o.getAttribute("aria-label"), value) && el.contains(o) && el.getAttribute("aria-expanded") === "true");
      if (!found) {
        for (const event of ["mousedown", "mouseup", "click"]) el.dispatchEvent(new MouseEvent(event, { bubbles: true, cancelable: true, view: window }));
        for (let i = 0; i < 15 && !found; i++) { await sleep(100); found = options().find((o) => same(o.innerText || o.getAttribute("aria-label"), value)); }
      }
      if (!found) return { error: "Esa opción no está en la lista. Hay: " + cut(options().map((o) => clean(o.innerText)).join(" | "), 600) };
      for (const event of ["mousedown", "mouseup", "click"]) found.dispatchEvent(new MouseEvent(event, { bubbles: true, cancelable: true, view: window }));
      await sleep(250);
      return { campo: label(el), valor: value };
    }
    if (what !== "campo") return { error: "Eso no es un campo que se rellene." };
    const searching = data.buscar === true;
    if (searching && !isSearch(el)) return { error: "No es un buscador: para enviar, pulsa su botón." };
    type(el, el.maxLength > 0 ? value.slice(0, el.maxLength) : value);
    await sleep(30);
    const now = el.isContentEditable ? clean(el.innerText) : el.value;
    if (value && !now) return { error: "El campo no aceptó ese texto; revisa el formato." + (el.type === "date" ? " Una fecha va como 2026-12-31." : "") };
    const result = { campo: label(el), valor: cut(now, 300) };
    const problem = el.validationMessage;
    if (problem) result.aviso = problem;
    if (searching) {
      const key = { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true };
      el.focus();
      const go = el.dispatchEvent(new KeyboardEvent("keydown", key));
      el.dispatchEvent(new KeyboardEvent("keyup", key));
      if (go && el.form) el.form.requestSubmit();
    }
    return result;
  }

  function isSearch(el) {
    const form = el.form, words = [el.type, el.name, el.id, el.placeholder, el.getAttribute("aria-label"), el.getAttribute("role")].join(" ");
    if (form && form.method !== "get" && form.getAttribute("role") !== "search") return false;
    return el.type === "search" || /^(q|s|query)$/i.test(el.name ?? "") || form?.getAttribute("role") === "search"
      || /\b(buscar|busca|search|searchbox|pesquisar)\b/i.test(words);
  }

  function describir(data) {
    const el = find(data);
    if (!el) return null;
    const what = kind(el), form = el.form ?? el.closest?.("form");
    const submits = what === "botón" && form != null && (el.type === "submit" || el.type === "image");
    return { etiqueta: label(el), tipo: what, envia: submits && form.method !== "get",
      clave: form != null && form.querySelector("input[type=password]") !== null && submits };
  }

  async function pulsar(data) {
    const el = find(data);
    if (!el) return null;
    if (label(el) !== data.etiqueta) return { error: "El botón cambió desde que lo miraste. Vuelve a leer la página." };
    if (el.disabled || el.getAttribute("aria-disabled") === "true") return { error: "Está desactivado: quizá falta rellenar algo." };
    if (kind(el) === "archivo") return { error: "Elegir un archivo lo hace el usuario." };
    el.scrollIntoView({ block: "center" });
    await sleep(80);
    // Después de contestar: el clic puede cambiar de página y cortar la respuesta.
    setTimeout(() => {
      el.focus?.();
      const options = { bubbles: true, cancelable: true, composed: true, view: window, button: 0 };
      el.dispatchEvent(new PointerEvent("pointerdown", options));
      el.dispatchEvent(new MouseEvent("mousedown", options));
      el.dispatchEvent(new PointerEvent("pointerup", options));
      el.dispatchEvent(new MouseEvent("mouseup", options));
      el.click();
    }, 30);
    return { pulsado: data.etiqueta };
  }

  function bajar() {
    window.scrollTo(0, document.documentElement.scrollHeight);
    return { hecho: true };
  }
  return { leer, rellenar, describir, pulsar, bajar };
})();
