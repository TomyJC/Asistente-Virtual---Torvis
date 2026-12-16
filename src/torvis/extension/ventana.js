const api = globalThis.browser ?? globalThis.chrome;
const status = document.getElementById("estado"), button = document.getElementById("pausa");
async function show(message) {
  const now = await api.runtime.sendMessage(message);
  status.textContent = now.pausa ? "En pausa: Torvis no puede ver ninguna pestaña."
    : now.conectado ? "Conectada. Torvis solo mira la pestaña que tengas delante, y solo cuando se lo pides."
      : "No encuentro a Torvis en este equipo. En su panel: Ajustes → Integraciones → Navegador.";
  button.textContent = now.pausa ? "Reanudar" : "Pausar";
  button.hidden = false;
  button.onclick = () => show({ op: "pausa", valor: !now.pausa });
}
show({ op: "estado" });
