"""La interfaz propia: solo la copia que arranca Torvis puede aprobar."""
import contextlib
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from torvis import cli, events, interfaz, sistema
from torvis.events import EventBus, approval_allowed
from torvis.interfaz import ajustes, conectores, ia, mensajes
from torvis.interfaz.estado import Estado, language, tr, translations


class OwnFrontendTrustTests(unittest.TestCase):
    TREE = {
        900: (1, "systemd"),
        700: (900, "python3"),        # Torvis
        710: (700, "python3"),        # la interfaz que arrancó Torvis
        711: (710, "torvis"),         # una orden que lanza la interfaz
        701: (700, "claude"),         # Claude Code
        702: (701, "python3"),        # Claude arranca otra «interfaz»
        720: (900, "python3"),        # una copia desprendida (setsid -f) de Claude
    }
    STARTS = {710: 5000, 702: 5100, 720: 5200}

    def allowed(self, pid, own=((710, 5000),), forbidden=(701,), start=None):
        return approval_allowed(pid, set(forbidden),
                                parent=lambda p: self.TREE.get(p, (None,))[0],
                                exe=lambda p: self.TREE.get(p, (None, None))[1],
                                session=lambda p: p, own=own,
                                start=start or self.STARTS.get)

    def test_the_interface_torvis_started_is_trusted_with_its_children(self):
        self.assertTrue(self.allowed(710))
        self.assertTrue(self.allowed(711))

    def test_a_copy_started_by_anyone_else_is_not(self):
        self.assertFalse(self.allowed(720))
        self.assertFalse(self.allowed(702))
        self.assertFalse(self.allowed(710, own=()))

    def test_a_reused_pid_is_not_the_interface(self):
        """Mismo PID, otra hora de inicio: el proceso de confianza ya terminó."""
        self.assertFalse(self.allowed(710, start=lambda p: 9999))

    def test_claude_is_refused_even_if_registered(self):
        self.assertFalse(self.allowed(702, own=((702, 5100),)))

    def test_the_start_time_of_this_process_is_read(self):
        self.assertIsInstance(events.start_of(os.getpid()), int)
        self.assertIsNone(events.start_of(2 ** 22 + 12345))


class BusRegistryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "torvis" / "events.sock"
        self.bus = EventBus(self.path, out=lambda *_: None).start()
        self.addCleanup(self.bus.stop)

    def test_a_registered_process_can_approve_and_is_forgotten(self):
        approval = self.bus.request_approval("Bash", "Borrar x")
        reply = events.request({"cmd": "approve", "id": approval.id, "answer": True}, self.path)
        self.assertFalse(reply["ok"])
        self.bus.trust_frontend(os.getpid())
        reply = events.request({"cmd": "approve", "id": approval.id, "answer": True}, self.path)
        self.assertEqual(reply, {"ok": True})
        self.bus.forget_frontend(os.getpid())
        self.assertFalse(self.bus.from_frontend(os.getpid()))

    def test_a_registered_process_is_refused_while_it_is_claude(self):
        self.bus.forbidden = lambda: {os.getpid()}
        self.bus.trust_frontend(os.getpid())
        self.assertFalse(self.bus.from_frontend(os.getpid()))

    def test_show_interface_needs_the_launcher_and_refuses_claude(self):
        reply = events.request({"cmd": "show_interface"}, self.path)
        self.assertFalse(reply["ok"])
        self.bus.show_interface = lambda: {"ok": True, "running": False}
        self.assertEqual(events.request({"cmd": "show_interface"}, self.path), {"ok": True, "running": False})
        with patch("torvis.events.from_engine", return_value=True):
            self.assertFalse(events.request({"cmd": "show_interface"}, self.path)["ok"])


    def subscribed(self):
        """Los eventos que recibe quien se suscribe desde este proceso."""
        got = queue.Queue()

        def read():
            with contextlib.suppress(OSError):
                events.subscribe(lambda line: got.put(json.loads(line)["event"]), self.path)
        threading.Thread(target=read, daemon=True).start()
        self.assertEqual(got.get(timeout=5), "snapshot")
        return got

    def test_a_window_still_loading_is_shown_when_it_connects(self):
        """Al abrir Torvis desde el menú, se pide la ventana antes de que cargue: no salía nada."""
        self.bus.trust_frontend(os.getpid())
        self.bus.show_window()
        self.assertEqual(self.subscribed().get(timeout=5), "show_interface")
        late = self.subscribed()            # otra que se conecta después no hereda el aviso
        self.bus.show_window()
        self.assertEqual(late.get(timeout=5), "show_interface")
        self.assertTrue(late.empty())

    def test_others_do_not_take_the_notice_of_the_window(self):
        self.bus.show_window()
        self.assertTrue(self.subscribed().empty())
        self.assertTrue(self.bus.show_pending)


class FakeBus:
    def __init__(self):
        self.trusted, self.events = set(), []

    def trust_frontend(self, pid):
        self.trusted.add(pid)

    def forget_frontend(self, pid):
        self.trusted.discard(pid)

    def show_window(self):
        self.events.append({"event": "show_interface"})

    def serve_window(self, source, sink):
        self.served = (source, sink)


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.bus = FakeBus()
        self.spawned = []

        def popen(argv, **kwargs):
            self.spawned.append((argv, kwargs))
            return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                    stdin=subprocess.DEVNULL)
        self.launcher = interfaz.Launcher(self.bus, popen=popen, piped=False)
        self.addCleanup(self.launcher.stop)

    def test_a_piped_window_is_served_on_its_own_pipes(self):
        self.launcher.piped = True
        self.launcher.show()
        self.assertEqual(self.bus.served, (self.launcher.process.stdout, self.launcher.process.stdin))
        self.assertEqual(self.bus.trusted, set())

    def test_it_starts_once_trusts_it_and_then_only_shows_it(self):
        self.assertEqual(self.launcher.show(), {"ok": True, "running": False})
        pid = self.launcher.process.pid
        self.assertEqual(self.bus.trusted, {pid})
        self.assertEqual(self.launcher.show(), {"ok": True, "running": True})
        self.assertEqual(len(self.spawned), 1)
        self.assertEqual(self.bus.events, [{"event": "show_interface"}])

    def test_closing_torvis_closes_and_forgets_it(self):
        self.launcher.show()
        process = self.launcher.process
        self.launcher.stop()
        self.assertIsNotNone(process.poll())
        self.assertEqual(self.bus.trusted, set())

    def test_a_closed_interface_is_forgotten_and_started_again(self):
        self.launcher.show()
        first = self.launcher.process
        first.kill()
        first.wait()
        self.launcher.show()
        self.assertEqual(self.bus.trusted, {self.launcher.process.pid})
        self.assertEqual(len(self.spawned), 2)

    def test_the_command_is_fixed_isolated_and_without_loader_tricks(self):
        self.assertEqual(interfaz.command(), [sys.executable, "-I", "-m", "torvis.interfaz"])
        self.assertEqual(interfaz.command(hidden=True)[-1], "--oculta")
        env = interfaz.clean_env({"HOME": "/home/ana", "WAYLAND_DISPLAY": "wayland-1", "LD_PRELOAD": "/tmp/x.so",
                                  "PYTHONPATH": "/tmp/evil", "PYTHONSTARTUP": "/tmp/s.py"})
        self.assertEqual(env, {"HOME": "/home/ana", "WAYLAND_DISPLAY": "wayland-1"})
        self.launcher.show()
        self.assertNotIn("LD_PRELOAD", self.spawned[0][1]["env"])
        kwargs = self.spawned[0][1]
        self.assertTrue(kwargs.get("start_new_session") or kwargs.get("creationflags"))


class EstadoTests(unittest.TestCase):
    def setUp(self):
        self.estado = Estado()

    def feed(self, *events_):
        for event in events_:
            self.estado.apply(event)

    def test_offline_until_the_snapshot_and_after_losing_torvis(self):
        self.assertEqual(self.estado.shown, "offline")
        self.assertFalse(self.estado.can_ask)
        self.feed({"event": "snapshot", "state": "listening", "heard": "hola", "answer": "Hola.", "paused": False})
        self.assertEqual(self.estado.shown, "listening")
        self.assertTrue(self.estado.can_ask)
        self.assertEqual(self.estado.turns, [{"orden": "hola", "respuesta": "Hola.", "error": ""}])
        self.estado.disconnected()
        self.assertEqual((self.estado.shown, self.estado.turns), ("offline", []))

    def test_a_conversation_builds_turns_with_their_gaps(self):
        self.feed({"event": "snapshot", "state": "listening"},
                  {"event": "heard", "text": "dame un ejemplo"}, {"event": "state", "state": "speaking"},
                  {"event": "say", "text": "Aquí tienes:", "gap": " "},
                  {"event": "say", "text": "print(1)", "gap": "\n"},
                  {"event": "state", "state": "listening"},
                  {"event": "heard", "text": "y otro"}, {"event": "error", "text": "sin conexión"})
        self.assertEqual(self.estado.turns, [
            {"orden": "dame un ejemplo", "respuesta": "Aquí tienes:\nprint(1)", "error": ""},
            {"orden": "y otro", "respuesta": "", "error": "sin conexión"}])

    def test_paused_shows_while_idle_and_writing_waits_for_idle(self):
        self.feed({"event": "snapshot", "state": "listening"}, {"event": "paused", "paused": True})
        self.assertEqual(self.estado.shown, "paused")
        self.assertTrue(self.estado.can_ask)      # la pausa cierra el micrófono, no el asistente
        self.feed({"event": "state", "state": "thinking"})
        self.assertEqual(self.estado.shown, "thinking")
        self.assertTrue(self.estado.busy)
        self.assertFalse(self.estado.can_ask)

    def test_home_shows_the_same_state_as_the_noctalia_panel(self):
        self.feed({"event": "snapshot", "state": "listening", "conversation": True})
        self.assertEqual(self.estado.shown, "hearing")
        self.feed({"event": "error", "text": "sin conexión"})
        self.assertEqual((self.estado.shown, self.estado.error), ("error", "sin conexión"))
        self.feed({"event": "approval", "id": "a1", "tool": "Bash", "summary": "x"})
        self.assertEqual(self.estado.shown, "approval")      # manda sobre todo lo demás
        self.feed({"event": "approval_done", "id": "a1", "answer": False}, {"event": "heard", "text": "otra"})
        self.assertEqual((self.estado.shown, self.estado.error), ("hearing", ""))

    def test_home_data_from_the_snapshot_and_its_events(self):
        self.feed({"event": "snapshot", "state": "listening", "order": "busca", "microphone": "USB", "day": None,
                   "listening": None, "tasks": [{"id": 1, "texto": "resumir", "minutos": 2, "espera": False}]})
        self.assertEqual((self.estado.order, self.estado.microphone, len(self.estado.tasks)), ("busca", "USB", 1))
        self.feed({"event": "tasks", "tasks": [], "order": None}, {"event": "microphone", "name": None},
                  {"event": "day", "items": [{"tipo": "entrega", "texto": "Informe", "dia": "hoy", "hora": "23:59"},
                                             {"tipo": "otro", "texto": "Cita", "dia": "hoy", "hora": ""}],
                   "correos": [{"de": "Ana", "asunto": "Notas"}]},
                  {"event": "listening", "active": True, "since": "10:00", "error": None,
                   "lines": [{"texto": str(n)} for n in range(5)]},
                  {"event": "heard", "text": "hola"}, {"event": "say", "text": "uno\n\n dos"})
        self.assertEqual((self.estado.order, self.estado.microphone, self.estado.tasks), ("", "", []))
        self.assertEqual(self.estado.day, {
            "items": [{"glyph": "clock", "texto": "Informe", "detalle": "hoy · 23:59"},
                      {"glyph": "calendar", "texto": "Cita", "detalle": "hoy"}],
            "correos": [{"glyph": "mail", "texto": "Notas", "detalle": "Ana"}]})
        self.assertEqual(self.estado.listening, {"active": True, "since": "10:00", "lines": ["2", "3", "4"],
                                                 "error": ""})
        self.assertEqual(self.estado.last_answer, "uno dos")

    def test_an_approval_comes_and_goes_by_its_id(self):
        self.feed({"event": "snapshot", "state": "approval"},
                  {"event": "approval", "id": "a1", "tool": "Bash", "summary": "Borrar x", "detail": "rm x"})
        self.assertEqual(self.estado.approval, {"id": "a1", "tool": "Bash", "summary": "Borrar x", "detail": "rm x"})
        self.feed({"event": "approval_done", "id": "otra", "answer": True})
        self.assertIsNotNone(self.estado.approval)
        self.feed({"event": "approval_done", "id": "a1", "answer": True})
        self.assertIsNone(self.estado.approval)

    def test_a_new_conversation_clears_the_turns_and_unknown_events_change_nothing(self):
        self.feed({"event": "snapshot", "state": "listening"}, {"event": "heard", "text": "hola"})
        self.assertFalse(self.estado.apply({"event": "level", "rms": 0.1}))
        self.assertFalse(self.estado.apply("basura"))
        self.feed({"event": "session_reset", "ok": False})
        self.assertEqual(len(self.estado.turns), 1)
        self.feed({"event": "session_reset", "ok": True})
        self.assertEqual(self.estado.turns, [])

    def test_the_turns_are_capped(self):
        self.feed({"event": "snapshot", "state": "listening"})
        for n in range(60):
            self.feed({"event": "heard", "text": str(n)})
        self.assertEqual(len(self.estado.turns), 40)
        self.assertEqual(self.estado.turns[-1]["orden"], "59")

    def test_the_texts_are_the_plugins_in_both_languages(self):
        self.assertEqual(language({"LANG": "en_US.UTF-8"}), "en")
        self.assertEqual(language({"LANG": "es_PE.UTF-8"}), "es")
        self.assertEqual(language({}), "es")
        es, en = translations("es"), translations("en")
        self.assertEqual(tr(es, "approval.yes"), "Sí, hazlo")
        self.assertNotEqual(tr(en, "approval.yes"), "Sí, hazlo")
        self.assertEqual(tr(es, "approval.tool", tool="Bash"), "Herramienta: Bash")
        self.assertEqual(tr(es, "clave.que.no.existe"), "clave.que.no.existe")

    def test_every_key_the_window_uses_is_translated(self):
        qml = "".join(p.read_text("utf-8") for p in (Path(interfaz.__file__).parent / "qml").glob("*.qml"))
        python = "".join(p.read_text("utf-8") for p in Path(interfaz.__file__).parent.glob("*.py"))
        used = {k for k in re.findall(r'tr\((?:self\.table, )?"([a-z_.]+)"', qml + python) if not k.endswith(".")}
        keys = used | {f"state.{s}" for s in (
            "offline", "starting", "listening", "paused", "thinking", "speaking", "approval", "hearing", "enrolling")}
        for lang in ("es", "en"):
            table = translations(lang)
            self.assertEqual({k for k in keys if k not in table}, set(), lang)


CONFIG = {"motor.tipo": "claude", "model": "sonnet", "motor.proveedor": "codex", "motor.modelo": "gpt-a",
          "audio.device": None, "whisper.model": "auto", "voice.engine": "auto", "voice.piper_model": None,
          "azure_key_set": False, "elevenlabs_key_set": False}
MODELOS = {"grupos": [
    {"id": "claude", "nombre": "Claude", "modelos": [{"value": "sonnet", "label": "Claude Sonnet"}]},
    {"id": "codex", "nombre": "ChatGPT", "modelos": [{"value": "gpt-a", "label": "A"},
                                                     {"value": "gpt-b", "label": "B", "recomendado": True}]},
    {"id": "ollama", "nombre": "Ollama", "modelos": []}], "recientes": ["claude/sonnet"]}
OPTIONS = {"microphones": {"items": [{"value": "USB", "label": "USB"}]},
           "voces": [{"id": "es_ES-sharvard-medium", "nombre": "Sharvard", "pais": "España", "estado": "instalada",
                      "ruta": "/v/s.onnx"},
                     {"id": "es_MX-otra-high", "nombre": "Otra", "pais": "México", "estado": "disponible"}],
           "piper": [{"value": "/v/s.onnx", "label": "s"}, {"value": "/v/mia.onnx", "label": "mia"}],
           "azure_voices": [{"value": "es-X", "label": "Equis"}]}


class AjustesTests(unittest.TestCase):
    def vista(self, config=None, options=OPTIONS, draft=None, eleven=None):
        draft = draft or {}
        return ajustes.vista({**CONFIG, **(config or {}), **draft}, draft, options, eleven, set(), lambda key: key)

    def chosen(self, fila):
        return fila["opciones"][fila["actual"]]["value"] if fila["actual"] >= 0 else None

    def test_the_lists_show_what_is_in_use(self):
        vista = self.vista()
        self.assertEqual([self.chosen(vista[k]) for k in ("microfono", "transcripcion")], ["", ""])
        self.assertEqual(self.chosen(vista["voz"]["lista"]), "piper:/v/s.onnx")
        self.assertEqual(len(vista["voz"]["lista"]["opciones"]), 2)      # sin repetir ni ofrecer la no instalada
        self.assertEqual(len(vista["voz"]["faltan"]), 1)
        self.assertEqual(self.chosen(self.vista({"whisper.model": "auto"})["transcripcion"]), "")

    def test_a_value_set_by_hand_is_kept_in_the_list(self):
        vista = self.vista({"whisper.model": "tiny", "audio.device": "Otro", "desktop.browser": "raro"})
        self.assertEqual([self.chosen(vista[k]) for k in ("transcripcion", "microfono", "navegador")],
                         ["tiny", "Otro", "raro"])

    def test_a_microphone_saved_by_number_is_recognised(self):
        options = {"microphones": {"status": "ok", "items": [{"value": "USB", "label": "USB", "index": "3"}]}}
        vista = self.vista({"audio.device": "3"}, options)
        self.assertEqual(self.chosen(vista["microfono"]), "USB")
        self.assertEqual(vista["microfono_aviso"], "")
        self.assertEqual(self.vista(options={})["microfono_aviso"], "discovery.unavailable")
        self.assertEqual(self.vista(options=None)["microfono_aviso"], "discovery.loading")

    def test_paid_voices_need_their_key_and_name_their_service(self):
        self.assertFalse([o for o in self.vista()["voz"]["lista"]["opciones"] if o["value"].startswith("azure")])
        voz = self.vista({"azure_key_set": True, "azure.voice": "es-X"})["voz"]
        self.assertEqual((self.chosen(voz["lista"]), voz["pago"], voz["pista"]), ("azure:es-X", True, "voices.privacy"))
        self.assertTrue(all(o["value"].startswith("piper:") for o in voz["respaldo"]["opciones"]))

    def test_choosing_a_voice_chooses_its_service(self):
        self.assertEqual(ajustes.elegir_voz("piper:/v/mia.onnx", CONFIG), {"voice.piper_model": "/v/mia.onnx"})
        self.assertEqual(ajustes.elegir_voz("azure:es-X", CONFIG), {"azure.voice": "es-X", "voice.engine": "azure"})
        self.assertEqual(ajustes.elegir_voz("raro:x", CONFIG), {})

    def test_values_are_written_as_the_command_expects(self):
        self.assertEqual([ajustes.texto(v) for v in (None, True, False, ["a", "b"], 8)],
                         ["", "true", "false", "a, b", "8"])
        self.assertTrue(ajustes.igual("0.0050", 0.005))
        self.assertFalse(ajustes.igual("", 0))
        self.assertEqual(ajustes.problema({"timeout": "10"}, str), "settings.timeout_hint")
        self.assertEqual(ajustes.problema({"timeout": "60", "name": ""}, str), "")

    def test_every_key_on_the_page_exists(self):
        from torvis import config
        source = "".join(p.read_text("utf-8") for p in LookTests.QML.glob("*.qml"))
        keys = set(re.findall(r'\bkey: "([\w.]+)"', source)) | set(ajustes.VOICE_KEYS)
        keys |= set(ia.elegir("ollama", "x")) | set(ia.elegir("claude", "x"))
        self.assertGreater(len(keys), 30)
        self.assertEqual(keys - set(config.BY_KEY), set())


class IaTests(unittest.TestCase):
    def setUp(self):
        table = translations("es")
        self.t = lambda key, **values: tr(table, key, **values)

    def rows(self, query="", only="", shown=None, data=None, **config):
        return ia.modelos({"ok": True, **MODELOS, **(data or {})}, {**CONFIG, **config}, self.t, query, only, shown)

    def test_favourites_and_recents_go_first_without_repeating(self):
        rows = self.rows(data={"favoritos": ["codex/gpt-b"], "recientes": ["codex/gpt-b", "claude/sonnet", "x/no"]})
        self.assertEqual([(r["tipo"], r["texto"]) for r in rows[:1]], [("titulo", "Favoritos")])
        models = [(r["proveedor"], r["valor"]) for r in rows if r["tipo"] == "modelo"]
        self.assertEqual(models[:2], [("codex", "gpt-b"), ("claude", "sonnet")])
        self.assertEqual(len(models), len(set(models)))
        self.assertEqual([r["valor"] for r in rows if r.get("usado")], ["sonnet"])

    def test_the_search_needs_every_word_and_offers_unlisted_models(self):
        self.assertEqual([r["valor"] for r in self.rows("chatgpt gpt-b")], ["gpt-b"])
        rows = self.rows("claude-nuevo-9")
        self.assertEqual([r["tipo"] for r in rows], ["nota", "usar"])
        self.assertEqual(self.rows("no; rm")[1:], [])

    def test_long_lists_are_cut_and_errors_are_shown(self):
        many = {"grupos": [{"id": "groq", "modelos": [{"value": f"m{n}"} for n in range(30)]},
                           {"id": "mistral", "error": "sin conexión"}, {"id": "ollama", "error": "apagado"}]}
        rows = self.rows(data=many)
        self.assertEqual(sum(r["tipo"] == "modelo" for r in rows), ia.PAGE)
        self.assertEqual(next(r for r in rows if r["tipo"] == "mas")["hasta"], ia.PAGE + ia.RESULTS)
        self.assertEqual([r["texto"] for r in rows if r["tipo"] == "error"], ["sin conexión"])   # Ollama no estorba
        self.assertEqual(sum(r["tipo"] == "modelo" for r in self.rows(data=many, shown={"groq": 20})), 20)
        self.assertEqual(ia.modelos(None, CONFIG, self.t)[0]["tipo"], "nota")
        self.assertEqual(ia.modelos({"ok": False, "error": "mal"}, CONFIG, self.t), [{"tipo": "error", "texto": "mal"}])

    def test_connecting_offers_what_makes_sense(self):
        config = {"engine_key_codex_set": True, "engine_key_groq_set": True, "engine_programs": {"claude": False}}
        rows = {r["id"]: r for r in ia.conectar(config, None, self.t)}
        self.assertTrue(rows["openai-menu"]["conectado"])
        self.assertEqual((rows["groq"]["quitar"], rows["mistral"]["quitar"]), (True, False))
        ways = {r["id"]: r for r in ia.conectar(config, None, self.t, "openai-menu")}
        self.assertEqual((ways["codex"]["conectado"], ways["codex-codigo"]["conectado"]), (True, False))
        ways = ia.conectar(config, None, self.t, "claude-menu")
        self.assertEqual([r["boton"] for r in ways if r["id"] in ia.OWN_LOGIN],        # falta Claude Code: lo instala
                         [self.t("engine.install_claude")] * 2)

    def guia(self, choosing="", **config):
        return {r["id"]: r for r in ia.guia({**CONFIG, **config}, self.t, choosing)}

    def test_the_guide_offers_what_is_ready_and_claude_only_if_it_works(self):
        rows = self.guia(engine_programs={"claude": False, "ollama": False}, engine_key_codex_set=True)
        self.assertFalse(any(r["elegida"] for r in rows.values()))      # de fábrica es Claude, pero no está
        self.assertEqual((rows["openai-menu"]["usar"], rows["groq"]["usar"]), ("codex", ""))
        self.assertEqual((rows["ollama"]["estado"], rows["ollama"]["boton"]),
                         (self.t("engine.guided_missing"), self.t("engine.install_ollama")))   # se instala desde aquí
        claude = self.guia(engine_programs={"claude": True}, engine_claude_session=False)["claude-menu"]
        self.assertEqual((claude["elegida"], claude["usar"], claude["boton"]), (False, "", "Entrar"),
                         "instalado pero sin entrar en la cuenta, Torvis se quedaría mudo")
        rows = self.guia("ollama", engine_programs={"claude": True, "ollama": True})
        self.assertEqual([k for k, r in rows.items() if r["elegida"]], ["claude-menu"])
        self.assertEqual((rows["ollama"]["usar"], rows["ollama"]["cargando"]), ("ollama", True))

    def test_tavily_is_only_needed_without_the_browser_extension(self):
        def search(**config):
            found = ia.resumen({**CONFIG, "motor.tipo": "abierto", "motor.proveedor": "groq", **config}, {}, self.t)
            return found["falta_buscador"], found["tavily"], found["buscador"]
        self.assertEqual(search(), (True, False, self.t("engine.search_missing")))
        self.assertEqual(search(navegador={"preparada": True}), (False, False, self.t("engine.search_browser")))
        self.assertEqual(search(engine_key_tavily_set=True), (False, True, self.t("engine.search_on")))

    def test_claude_chatgpt_and_gemini_go_first(self):
        rows = list(self.guia().values())
        self.assertEqual([r["id"] for r in rows if r["principal"]], ["claude-menu", "openai-menu", "gemini-menu"])
        self.assertEqual([r["id"] for r in rows][:3], ["claude-menu", "openai-menu", "gemini-menu"])
        self.assertEqual(rows[-1]["id"], "ollama")
        ollama = lambda config, data=None: ia.conectar(config, data, self.t)[-1]["boton"]      # noqa: E731
        self.assertEqual(ollama({}), self.t("engine.install_ollama"))
        self.assertEqual(ollama({"engine_programs": {"ollama": True}}, {"grupos": [{"id": "ollama", "error": "x"}]}),
                         self.t("engine.prepare_ollama"))
        running = {"grupos": [{"id": "ollama", "modelos": []}]}
        self.assertEqual(ollama({"engine_programs": {"ollama": True}}, running), "")
        self.assertTrue(self.guia(engine_key_groq_set=True)["groq"]["principal"], "conectado: a la vista")
        self.assertEqual([r["id"] for r in ia.conectar({}, None, self.t)][:3],
                         ["claude-menu", "openai-menu", "gemini-menu"])

    def test_torvis_picks_the_recommended_model(self):
        self.assertEqual(ia.recomendado(MODELOS, "codex"), ("gpt-b", ""))
        self.assertEqual(ia.recomendado({"grupos": [{"id": "groq", "error": "sin red"}]}, "groq"), ("", "sin red"))
        self.assertEqual(ia.recomendado(None, "groq"), ("", ""))

    def test_the_code_is_only_shown_for_this_attempt(self):
        config = {"engine_login": {"codex": {"estado": "en curso", "codigo": "AB-12", "direccion": "https://x"}}}
        self.assertNotEqual(ia.espera("codex-codigo", False, config, self.t)["codigo"], "AB-12")
        self.assertEqual(ia.espera("codex-codigo", True, config, self.t)["codigo"], "AB-12")

    def test_the_services_are_those_of_the_panel_and_the_command_line(self):
        panel = (LookTests.PLUGIN / "panel.luau").read_text("utf-8")
        self.assertEqual(tuple(re.findall(r'"([\w-]+)"', re.search(r"motor.CLOUD = \{(.*?)\}", panel)[1])), ia.CLOUD)
        block = re.search(r"motor.MENUS = \{(.*?)\n\}", panel, re.S)[1]
        menus = {name: tuple(re.findall(r'"([\w-]+)"', ways)) for name, ways in
                 re.findall(r'\["([\w-]+)"\] = \{(.*?)\}', block)}
        self.assertEqual(menus, ia.MENUS)
        for provider in {*ia.CLOUD, *sum(ia.MENUS.values(), ())} - set(ia.MENUS):
            self.assertIn(f'"{provider}"', (LookTests.QML.parent.parent / "cli.py").read_text("utf-8"))
            for row in ia.conectar({}, None, self.t, next((m for m, w in ia.MENUS.items() if provider in w), "")):
                self.assertNotIn("engine.", row["pista"] + row["nombre"] + row["boton"])
            self.assertNotIn("engine.", json.dumps(ia.espera(provider, True, {}, self.t)))


class ReopenTests(unittest.TestCase):
    def test_the_window_asks_once_to_be_shown_again(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"XDG_RUNTIME_DIR": directory}):
            (Path(directory) / "torvis").mkdir()
            self.assertFalse(interfaz.reopen())
            interfaz.ask_reopen()
            self.assertTrue(interfaz.reopen())
            self.assertFalse(interfaz.reopen())

    def test_the_window_edits_the_file_of_its_torvis(self):
        resolved = str(Path("/a/c.toml").resolve())
        self.assertEqual(interfaz.command(config="/a/c.toml")[-2:], ["--config", resolved])


class OpenAtStartTests(unittest.TestCase):
    def test_auto_opens_only_without_noctalia(self):
        self.assertTrue(cli.open_interface("auto", noctalia=""))
        self.assertFalse(cli.open_interface("auto", noctalia="/usr/bin/noctalia"))
        self.assertTrue(cli.open_interface("siempre", noctalia="/usr/bin/noctalia"))
        self.assertFalse(cli.open_interface("nunca", noctalia=""))

    def test_the_setting_only_takes_its_choices(self):
        from torvis import config
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            path.write_text('[desktop]\ninterfaz = "nunca"\n', encoding="utf-8")
            self.assertEqual(config.resolve(path, {})[0]["interface"], "nunca")
            path.write_text('[desktop]\ninterfaz = "a veces"\n', encoding="utf-8")
            with self.assertRaises(config.ConfigError):
                config.resolve(path, {})
        self.assertEqual(config.resolve(Path(directory) / "no-existe.toml", {})[0]["interface"], "auto")

def qt_available():
    try:
        import PySide6.QtWidgets  # noqa: F401
    except ImportError:          # sin el extra «interfaz» o sin las bibliotecas del sistema
        return False
    return True


def wait(condition, timeout=10):
    from PySide6.QtWidgets import QApplication
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


@unittest.skipUnless(qt_available(), "sin PySide6")
class MensajesTests(unittest.TestCase):
    def setUp(self):
        self.estado = Estado()
        self.table = translations("es")

    def tr(self, key):
        return tr(self.table, key)

    def test_a_message_splits_into_text_and_code_even_unfinished(self):
        self.assertEqual(mensajes.segments("Mira:\n```py\nx = 1\n```\nListo\n```\nsin cerrar"),
                         [(None, "Mira:"), ("py", "x = 1"), (None, "Listo"), ("", "sin cerrar")])
        self.assertEqual(mensajes.segments("  "), [])
        self.assertEqual(mensajes.inline_code("usa `ls -la`, `ls -la` o `x`\n```\n`no`\n```"), ["ls -la"])

    def test_nothing_from_a_message_reaches_the_window_as_html(self):
        bad = '<img src="http://x/a.png"> **<a href="x">y</a>** `<b>` '
        for text in (bad, "# " + bad, "- " + bad, "```html\n" + bad + "\n```", "```\n" + bad):
            html = "".join(part["html"] for part in mensajes.parts(text, True))
            self.assertEqual(set(re.findall(r"<(\w+)", html)) - {"p", "b", "span", "div", "br"}, set())
            self.assertIn("&lt;img", re.sub(r"</?span[^>]*>", "", html))

    def test_code_keeps_its_text_and_gets_its_colours(self):
        for lang, code, expected in (
                ("python", '@a\ndef f(x):  # nota\n    return "a#b"', [("def", "keyword"), ("f", "call"),
                                                                    ("# nota", "comment"), ('"a#b"', "string")]),
                ("bash", 'ls -la | sudo rm $HOME', [("ls", "call"), ("-la", "number"), ("rm", "call"),
                                                    ("$HOME", "name")]),
                ("", '{"a": true}', [('"a"', "name"), ("true", "number")]),
                ("inventado", "a 'b", [])):
            found = list(mensajes.tokens(code, mensajes.code_kind(lang, code)))
            self.assertEqual("".join(text for text, _ in found), code)
            for token in expected:
                self.assertIn(token, found)

    def test_long_and_odd_messages_are_quick(self):
        start = time.monotonic()
        for text in ("*" * 20000, "`" * 20001, "[" * 20000, " " * 20000 + "x", "a" * 20000, "```\n" + '"\\' * 10000,
                     "```bash\n" + "- " * 10000, "```js\n" + "/*" * 10000, "```\n" + " \n" * 10000):
            mensajes.parts(text, True)
        self.assertLess(time.monotonic() - start, 5)

    def test_the_history_goes_by_days_newest_first_without_repeating_now(self):
        entries = [{"time": 86400 * n, "you": f"orden {n}", "torvis": f"respuesta {n}", "ok": n != 19}
                   for n in range(1, 21)]
        rows, hidden = mensajes.history(entries, self.estado, self.tr)
        self.assertEqual((hidden, rows[0]["tipo"], rows[1]["texto"], rows[2]["texto"]),
                         (5, "dia", "orden 20", "respuesta 20"))
        self.assertTrue(rows[5]["fallo"])
        self.assertEqual(mensajes.history(entries, self.estado, self.tr, shown=30)[1], 0)
        self.estado.apply({"event": "snapshot", "state": "listening", "heard": "orden 20", "answer": "respuesta 20"})
        self.assertEqual([m["texto"] for m in mensajes.now(self.estado, self.tr)], ["orden 20", "respuesta 20"])
        self.assertEqual(mensajes.history(entries, self.estado, self.tr)[0][1]["texto"], "orden 19")
        rows, hidden = mensajes.history(entries, self.estado, self.tr, search="ORDEN 2")
        self.assertEqual(([r["texto"] for r in rows if r.get("propio")], hidden), (["orden 20", "orden 2"], 0))

    def test_a_new_conversation_waits_for_torvis(self):
        self.estado.apply({"event": "snapshot", "state": "listening", "reset_pending": True})
        self.assertFalse(self.estado.can_ask)
        self.estado.apply({"event": "session_reset", "ok": True})
        self.assertTrue(self.estado.can_ask)


def google(**changes):
    return {"id": "google", "nombre": "Google", "categoria": "cuentas", "panel": True, "nivel": "leer", "falta": [],
            "activo": False, "sesion": {}, "login": {}, **changes}


OWN = {"id": "notas", "nombre": "Mis notas", "transporte": "local", "comando": sys.executable,
       "args": ["--dir", "/n"], "variables": ["API_KEY"], "desactivadas": ["borrar"]}
OWN_ROW = {"id": "torvis.notas", "fuente": "torvis", "fuente_nombre": "Torvis", "nombre": "Mis notas",
           "detalle": "/usr/bin/notas", "motivo": None, "propio": OWN}
LINKED = {"connected": True, "account": "ana@example.com", "level": "leer"}


class ConectoresTests(unittest.TestCase):
    def setUp(self):
        table = translations("es")
        self.t = lambda key, **values: tr(table, key, **values)

    def cuenta(self, row, level="", pending=False, managing=False):
        return conectores.vista_cuenta(row, level, pending, managing, self.t)

    def test_an_account_is_connected_only_when_torvis_says_so(self):
        def google_card(row):
            groups = conectores.explorar({"catalogo": [row]}, self.t)
            return next(c for g in groups for c in g["filas"] if c["id"] == "google")
        self.assertFalse(google_card(google(activo=True))["conectado"])
        self.assertFalse(google_card(google(login={"estado": "en curso"}))["conectado"])
        self.assertEqual(google_card(google(sesion=LINKED))["estado"], "ana@example.com · Leer")

    def test_a_new_kind_of_account_is_not_lost(self):
        groups = conectores.explorar({"catalogo": [google(categoria="nueva")]}, self.t)
        self.assertEqual(groups[-1]["titulo"], self.t("connectors.group.otros"))

    def test_the_steps_of_an_account(self):
        steps = [self.cuenta(google()), self.cuenta(google(), pending=True), self.cuenta(google(sesion=LINKED)),
                 self.cuenta(google(sesion=LINKED), managing=True),
                 self.cuenta(google(panel=False, terminal="torvis x"))]
        self.assertEqual([s["paso"] for s in steps], ["conectar", "espera", "hecho", "gestionar", "terminal"])
        self.assertEqual(steps[4]["orden"], "torvis x")
        # Un intento que se cortó a medias no deja la cuenta bloqueada.
        stuck = {"estado": "en curso"}
        self.assertTrue(self.cuenta(google(login=stuck))["boton"])
        self.assertEqual(self.cuenta(google(login=stuck, sesion=LINKED), managing=True)["paso"], "gestionar")

    def test_other_permissions_ask_to_connect_again(self):
        row = google(sesion=LINKED)
        self.assertFalse(self.cuenta(row, managing=True)["cambia"])
        view = self.cuenta(row, "enviar", managing=True)
        self.assertTrue(view["cambia"])
        self.assertEqual((len(view["filas"]), view["aviso"]), (5, self.t("catalog.send_hint")))

    def test_spotify_is_connected_here_with_the_users_app(self):
        row = google(id="spotify", nombre="Spotify", panel=False, ventana=True, falta=["Node.js 26.8.1"])
        view = self.cuenta(row)
        self.assertEqual((view["paso"], view["app"], len(view["pasos"])), ("conectar", True, 4))
        self.assertEqual(view["redireccion"], "http://127.0.0.1:8888/callback")
        self.assertIn(view["redireccion"], view["pasos"][2])
        # Lo que falta se instala al conectar: no bloquea el botón.
        self.assertEqual((view["falta"], view["nota"]), ("", self.t("integ.spotify_install")))
        failed = self.cuenta({**row, "login": {"estado": "error", "error": "rechazó el Client ID"}})
        self.assertEqual((failed["error"], failed["boton"]), ("rechazó el Client ID", self.t("integ.retry")))
        # Cortado a medias: vuelven los campos, porque para reintentar hacen falta los datos de la app.
        self.assertTrue(self.cuenta({**row, "login": {"estado": "en curso"}})["app"])

    def test_moodle_signs_in_from_here(self):
        url = {"moodle.url": "https://moodle.u.edu"}
        self.assertEqual(conectores.vista_moodle({}, False, self.t)["estado"], "sin_url")
        self.assertEqual(conectores.vista_moodle(url, False, self.t)["boton"], self.t("mcp.login_start"))
        self.assertEqual(conectores.vista_moodle(url, True, self.t)["estado"], "espera")
        done = conectores.vista_moodle({**url, "moodle_sesion": True, "moodle_login": {"estado": "conectado",
                                        "cuenta": "Aula U"}}, False, self.t)
        self.assertEqual((done["estado"], done["texto"]), ("hecha", self.t("integ.moodle_connected", site="Aula U")))
        failed = conectores.vista_moodle({**url, "moodle_login": {"estado": "error", "error": "Se cerró"}},
                                         False, self.t)
        self.assertEqual((failed["estado"], failed["error"]), ("nueva", "Se cerró"))
        # Esperando a este intento no hay botón; uno que se cortó a medias se puede repetir.
        self.assertEqual(conectores.vista_moodle(url, True, self.t)["boton"], "")
        stuck = conectores.vista_moodle({**url, "moodle_login": {"estado": "en curso"}}, False, self.t)
        self.assertEqual((stuck["estado"], stuck["boton"]), ("espera", self.t("integ.retry")))

    def test_the_keys_of_a_saved_server_are_named_never_shown(self):
        form = conectores.formulario(OWN)
        view = conectores.vista_mcp({"importables": [{**OWN_ROW, "faltan": ["API_KEY"]}]}, form, None, False, False,
                                    "", self.t)
        self.assertEqual(view["secretos"], [{"nombre": "API_KEY", "falta": True}])
        view = conectores.vista_mcp({"importables": [{**OWN_ROW, "faltan": []}]}, form, None, False, False, "", self.t)
        self.assertEqual(view["secretos"], [{"nombre": "API_KEY", "falta": False}])
        new = conectores.vista_mcp({}, conectores.formulario(), None, False, False, "", self.t)
        self.assertEqual(new["secretos"], [])

    def test_what_a_connection_lacks_is_said(self):
        view = self.cuenta(google(falta=["uvx"], login={"estado": "error", "error": "caducó"}))
        self.assertIn("uvx", view["falta"])
        self.assertEqual((view["error"], view["boton"]), ("caducó", self.t("integ.retry")))

    def test_the_screen_is_not_promised_where_it_does_not_work(self):
        rows = conectores.incluido({"pantalla.vision": True}, False, False, self.t)
        self.assertEqual([r["activo"] for r in rows], [True, False, False])
        self.assertEqual(rows[1]["pista"], self.t("settings.screen_unavailable"))
        self.assertTrue(conectores.incluido({}, True, True, self.t)[1]["activo"])

    def test_a_server_is_described_without_its_keys(self):
        form = conectores.formulario(OWN)
        self.assertEqual(conectores.definicion(form), {k: v for k, v in OWN.items() if k != "transporte"})
        form = {**conectores.formulario(remote=True), "url": " https://www.docs.example.com/mcp ", "clave": True}
        self.assertEqual(conectores.definicion(form), {"nombre": "docs.example.com", "transporte": "remoto",
                         "url": "https://www.docs.example.com/mcp", "cabeceras": ["Authorization"], "desactivadas": []})
        self.assertNotIn("cabeceras", {k: v for k, v in conectores.definicion({**form, "oauth": True}).items() if v})
        self.assertEqual(conectores.nombre_por_defecto({**form, "url": "https://["}), "")

    def test_torvis_accepts_what_the_window_describes(self):
        from torvis import mcp_propios
        for form in (conectores.formulario(OWN), {**conectores.formulario(remote=True), "url": "https://example.com/mcp"}):
            self.assertTrue(mcp_propios.validate(conectores.definicion(form))["id"])

    def test_a_server_is_checked_before_saving(self):
        def ready(form, tools=None):
            return conectores.vista_mcp({}, form, tools, False, False, "", self.t)["puede_guardar"]
        form = conectores.formulario(OWN)
        self.assertFalse(ready(form))
        self.assertTrue(ready(form, []))
        remote = {**conectores.formulario(remote=True), "url": "https://example.com"}
        self.assertFalse(ready(remote))
        self.assertTrue(ready({**remote, "clave": True}))        # sin la clave no se puede comprobar aún

    def test_the_levels_and_capabilities_are_those_of_the_panel(self):
        from torvis import catalogo
        panel = (LookTests.PLUGIN / "panel.luau").read_text("utf-8")
        block = re.search(r"local CAPABILITIES = \{(.*?)\n\}", panel, re.S)[1]
        for level, keys in conectores.CAPABILITIES["google"].items():
            found = re.search(level + r" = \{(.*?)\}", block)[1]
            self.assertEqual(tuple(re.findall(r'"(\w+)"', found)), keys)
        self.assertEqual(set(conectores.LEVELS), set(catalogo.GOOGLE.niveles))


class LookTests(unittest.TestCase):
    """La ventana usa los colores del panel de Noctalia y textos que existen."""
    QML = Path(__file__).resolve().parent.parent / "src/torvis/interfaz/qml"
    PLUGIN = QML.parent.parent / "noctalia_plugin"

    def test_the_colours_are_those_of_the_panel(self):
        theme, panel = (self.QML / "Tema.qml").read_text("utf-8"), (self.PLUGIN / "panel.luau").read_text("utf-8")
        for name in ("accent", "backdrop", "surface", "surfaceAccent"):
            dark, light = re.search(rf'function {name}\(\) return noctalia.isDarkMode\(\) and "(#\w+)" or "(#\w+)"',
                                    panel).groups()
            self.assertIn(f'color {name}: dark ? "{dark}" : "{light}"', theme)

    def test_the_code_colours_are_those_of_the_panel(self):
        panel = (self.PLUGIN / "panel.luau").read_text("utf-8")
        dark, light = re.search(r"function chat.palette.*?and \{(.*?)\}.*?or \{(.*?)\}", panel, re.S).groups()
        for name, colors in mensajes.COLORS.items():
            if name != "accent":
                self.assertIn(f'{name} = "{colors[0]}"', dark)
                self.assertIn(f'{name} = "{colors[1]}"', light)

    def test_the_theme_follows_the_desktop_even_if_the_palette_does_not(self):
        # En GNOME el modo oscuro llega por colorScheme y la paleta sigue clara.
        code = """
import sys
from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtQml import QQmlComponent, QQmlEngine
app = QGuiApplication([])
app.setPalette(QPalette(QColor("#faf9f8")))
engine = QQmlEngine()
component = QQmlComponent(engine)
component.setData(b"import QtQuick; QtObject { property int scheme; onSchemeChanged: Tema.scheme = scheme;"
                  b"property bool dark: Tema.dark }", QUrl.fromLocalFile(sys.argv[1]))
item = component.create()
for scheme in (2, 1, 0):    # Qt.ColorScheme: Dark, Light, Unknown
    item.setProperty("scheme", scheme)
    print(item.property("dark"))
"""
        done = subprocess.run([sys.executable, "-c", code, str(self.QML / "Prueba.qml")], capture_output=True,
                              text=True, timeout=30, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
        self.assertEqual(done.stdout.splitlines(), ["True", "False", "False"], done.stderr)

    def test_changing_desktop_is_only_suggested_in_niri(self):
        source = (self.QML / "Inicio.qml").read_text("utf-8")
        self.assertIn('integraciones.niri ? ["layout", "home.example.desktop"] : ["world", "home.example.browser"]',
                      source)
        texts = json.loads((self.PLUGIN / "translations/es.json").read_text("utf-8"))
        self.assertIn("home.example.browser", texts)
        self.assertIn('"world": "', (self.QML / "Tema.qml").read_text("utf-8"))

    def test_every_text_and_icon_exists(self):
        from torvis import config
        texts = json.loads((self.PLUGIN / "translations/es.json").read_text("utf-8"))
        source = "".join(path.read_text("utf-8") for path in self.QML.glob("*.qml"))
        groups = "welcome|catalog|mcp|browser|connectors|settings|voices|voice|engine|integ|listen|discovery|window|" \
                 "choice|copy|home|hear|tasks|mic|chat|approval|action|service|history|tab|brand"
        keys = set(re.findall(rf'"((?:{groups})\.\w[\w.]*)"', source))
        self.assertGreater(len(keys), 40)
        self.assertEqual({key for key in keys if key not in texts and key not in config.BY_KEY}, set())
        glyphs = set(re.findall(r'^ +"([\w-]+)": "', (self.QML / "Tema.qml").read_text("utf-8"), re.M))
        self.assertEqual(set(re.findall(r'glyph: "([\w-]+)"', source)) - glyphs, set())


class WindowTests(unittest.TestCase):
    """La ventana de verdad, sin pantalla (QT_QPA_PLATFORM=offscreen)."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patcher = patch.dict(os.environ, {"XDG_RUNTIME_DIR": temp.name, "QT_QPA_PLATFORM": "offscreen"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.bus = EventBus(out=lambda *_: None).start()
        self.addCleanup(self.bus.stop)
        self.bus.set_state("listening")

    def test_the_launcher_starts_the_real_window_and_it_subscribes(self):
        launcher = interfaz.Launcher(self.bus)
        self.addCleanup(launcher.stop)
        self.assertTrue(launcher.show(hidden=True)["ok"])
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not self.bus.subscribers:
            time.sleep(0.1)
        self.assertEqual(len(self.bus.subscribers), 1, "la ventana no llegó a suscribirse")
        self.assertIsNone(launcher.process.poll())

    def test_the_window_answers_an_approval_when_torvis_trusts_it(self):
        from PySide6.QtWidgets import QApplication

        from torvis.interfaz.ventana import Puente
        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)
        approval = self.bus.request_approval("Bash", "Borrar x")
        self.bus.set_state("approval")
        self.bus.trust_frontend(os.getpid())
        puente = Puente()
        puente.start()
        self.assertTrue(wait(lambda: puente.approval is not None))
        self.assertEqual(puente.state, "approval")
        puente.answer(False)
        self.assertTrue(approval.done.wait(5))
        self.assertFalse(approval.answer)

    def page(self, replies):
        """La página con un «torvis» de mentira: orden → respuesta."""
        from PySide6.QtWidgets import QApplication

        from torvis.interfaz.ventana import Ajustes, Puente
        self.app = QApplication.instance() or QApplication([])
        self.calls, self.sent, self.notices = [], [], []

        self.inputs = {}

        def run(argv, **kwargs):
            args = argv[4:]
            self.calls.append(args)
            if kwargs.get("input") is not None:
                self.inputs[args[0]] = kwargs["input"]
            reply = replies.get(args[0], {"ok": True})
            return subprocess.CompletedProcess(argv, 0, json.dumps(reply(args) if callable(reply) else reply), "")
        self.puente = Puente(request=lambda payload, path: self.sent.append(payload) or {"ok": True})
        self.puente.notice.connect(self.notices.append)
        page = Ajustes(self.puente, run=run)
        page.cargar()
        self.assertTrue(wait(lambda: not page.loading and page.lista))
        return page

    def test_settings_wait_in_a_draft_until_saved(self):
        page = self.page({"--get-config": CONFIG, "--get-options": OPTIONS,
                          "--set": lambda args: {"ok": "mal" not in args, "error": "valor no válido"}})
        page.cambiar("name", "Ana")
        page.cambiar("audio.vad", False)
        self.assertEqual((page.pendientes, page.valores["name"]), (2, "Ana"))
        page.cambiar("name", CONFIG.get("name"))        # como estaba: ya no cuenta
        self.assertEqual(page.pendientes, 1)
        self.assertNotIn("--set", [c[0] for c in self.calls])
        page.guardar()
        page.cambiar("name", "tarde")       # mientras se guarda, el borrador no cambia
        self.assertTrue(wait(lambda: page.reiniciar and not page.guardando))
        self.assertIn(["--set", "audio.vad", "false"], self.calls)
        self.assertEqual((page.pendientes, self.sent), (0, []))
        page.cambiar("name", "mal")
        page.guardar()
        self.assertTrue(wait(lambda: page.fallo))
        self.assertEqual((page.fallo, page.pendientes), ("valor no válido", 1))     # se conserva para corregirlo
        page.descartar()
        self.assertEqual((page.fallo, page.pendientes), ("", 0))

    def test_a_shortcut_is_typed_checked_and_saved(self):
        page = self.page({"--get-config": CONFIG, "--get-options": OPTIONS})
        ctrl, alt = 0x04000000, 0x08000000
        with patch.object(sistema, "WINDOWS", True), patch.object(ajustes, "_escribe", return_value=""), \
                patch.object(ajustes.teclas, "busy", side_effect=lambda keys: keys == "Ctrl+Alt+B"):
            page.grabarAtajo("pausa")
            page.teclaAtajo(0x01000023, ctrl | alt, 0)          # aún sin la última tecla
            self.assertEqual(page.atajo["teclas"], ["Ctrl", "Alt"])
            for key, mods in (("C", ctrl), ("B", ctrl | alt)):
                page.teclaAtajo(ord(key), mods, 0)
                self.assertTrue(page.atajo["error"], key)       # se dice y se sigue esperando otra
                self.assertEqual(page.pendientes, 0)
            page.teclaAtajo(ord("K"), ctrl | alt, 0)
            self.assertEqual((page.atajo, page.valores["shortcuts.pausa"]), ({}, "Ctrl+Alt+K"))
            page.teclaAtajo(ord("J"), ctrl | alt, 0)            # ya no se graba
            self.assertEqual(page.valores["shortcuts.pausa"], "Ctrl+Alt+K")
            self.assertTrue(wait(lambda: len(self.sent) == 2))
        self.assertEqual({p["cmd"] for p in self.sent}, {"release_shortcuts", "reload_shortcuts"})
        page.guardar()
        self.assertTrue(wait(lambda: ["--aplicar-atajos"] in self.calls))
        self.assertIn(["--set", "shortcuts.pausa", "Ctrl+Alt+K"], self.calls)
        self.assertFalse(page.reiniciar)

    def test_the_ai_changes_on_saving_without_a_restart(self):
        page = self.page({"--get-config": CONFIG, "--get-options": OPTIONS,
                          "--modelos-motor": {"ok": True, **MODELOS}})
        page.verModelos()
        self.assertTrue(wait(lambda: any(r["tipo"] == "modelo" for r in page.iaVista["filas"])))
        page.elegirModelo("codex", "gpt-b")
        self.assertEqual((page.iaVista["vista"], page.ia["modelo"]), ("", "gpt-b"))
        page.guardar()
        self.assertTrue(wait(lambda: self.sent))
        self.assertEqual((self.sent, page.reiniciar, page.ia["cambiando"]), ([{"cmd": "change_engine"}], False, True))
        self.puente._on_line(json.dumps({"event": "engine", "ok": True, "name": "ChatGPT"}))
        self.assertFalse(page.ia["cambiando"])

    def test_signing_in_waits_for_this_attempt_and_shows_its_models(self):
        login = {"estado": "conectado"}         # de una sesión anterior
        page = self.page({"--get-config": lambda args: {**CONFIG, "engine_login": {"codex": dict(login)}},
                          "--get-options": OPTIONS, "--modelos-motor": {"ok": True, **MODELOS},
                          "--conectar-ia": lambda args: login.update(estado="en curso") or {"ok": True}})
        page.conectar("openai-menu")
        self.assertEqual(page.iaVista["vista"], "conectar")
        page.conectar("codex")
        self.assertEqual(page.iaVista["vista"], "espera")
        self.assertTrue(wait(lambda: page.started))
        page._on_poll()
        self.assertTrue(wait(lambda: not page.loading))
        self.assertEqual(page.iaVista["vista"], "espera")
        login["estado"] = "conectado"
        page._on_poll()
        self.assertTrue(wait(lambda: page.iaVista["vista"] == "modelos"))
        self.assertFalse(page.poll.isActive())
        page.conectar("codex")
        page.volver()                           # cancelar corta el inicio de sesión
        self.assertTrue(wait(lambda: ["--cancelar-ia"] in self.calls))

    def test_trying_again_cancels_first_and_then_starts_over(self):
        login = {}
        page = self.page({"--get-config": lambda args: {**CONFIG, "engine_login": {"codex": dict(login)}},
                          "--get-options": OPTIONS,
                          "--conectar-ia": lambda args: login.update(estado="en curso") or {"ok": True},
                          "--cancelar-ia": lambda args: login.update(estado="cancelado") or {"ok": True}})
        page.conectar("codex")
        self.assertTrue(wait(lambda: page.started))
        page.reintentar()
        self.assertFalse(page.iaVista["empezado"])      # el botón no se puede pulsar dos veces
        self.assertTrue(wait(lambda: page.started and not page.loading))
        orders = [c[0] for c in self.calls if c[0] in ("--conectar-ia", "--cancelar-ia")]
        self.assertEqual(orders, ["--conectar-ia", "--cancelar-ia", "--conectar-ia"])
        self.assertEqual((page.iaVista["vista"], page.iaVista["cuenta"]), ("espera", True))

    def test_a_key_is_checked_once_and_the_button_says_so(self):
        page = self.page({"--get-config": CONFIG, "--get-options": OPTIONS,
                          "--clave-ia": {"ok": False, "error": "no vale"}})
        page.conectar("groq")
        page.conectarClave("groq", "gsk_x", "")
        self.assertTrue(page.comprobando)
        page.conectarClave("groq", "gsk_x", "")
        self.assertTrue(wait(lambda: not page.comprobando))
        self.assertEqual((len([c for c in self.calls if c[0] == "--clave-ia"]), self.notices), (1, ["no vale"]))
        self.assertEqual(page.iaVista["vista"], "clave")        # se queda para corregirla

    def test_the_terminal_button_only_runs_what_the_window_shows(self):
        page = self.page({"--get-config": CONFIG, "--get-options": OPTIONS})
        page.enTerminal("torvis --conectar spotify")
        page.enTerminal("rm -r algo")
        self.assertTrue(wait(lambda: self.notices))
        self.assertEqual([c for c in self.calls if c[0] == "--en-terminal"], [["--en-terminal", "spotify"]])

    def test_the_window_opens_inside_the_screen(self):
        from PySide6.QtCore import QRect

        from torvis.interfaz.ventana import encajar

        class Window:
            low = [340, 360]

            def minimumWidth(self):
                return self.low[0]

            def minimumHeight(self):
                return self.low[1]

            def setMinimumWidth(self, width):
                self.low = [width, self.low[1]]

            def setMinimumHeight(self, height):
                self.low = [self.low[0], height]

            def resize(self, *size):
                self.size = size

            def setPosition(self, *corner):
                self.box = QRect(*corner, *self.size)
        for whole, free in ((QRect(0, 0, 1280, 720), QRect(0, 0, 1280, 672)), (QRect(0, 0, 1280, 720),) * 2,
                            (QRect(1920, 0, 911, 512), QRect(1920, 30, 911, 434)),
                            (QRect(0, 0, 480, 320), QRect(0, 0, 480, 320))):
            window = Window()
            encajar(window, 1.5, Mock(availableGeometry=lambda f=free: f, geometry=lambda w=whole: w))
            self.assertTrue(free.contains(window.box), (free, window.box))
            self.assertTrue(window.low[0] <= window.size[0] and window.low[1] <= window.size[1])

    def integrations(self, config, **replies):
        """Integraciones con un «torvis» de mentira que guarda lo que se le pide."""
        from torvis.interfaz.integraciones import Integraciones
        config = {**CONFIG, **config}

        def put(args):
            config[args[1]] = [i for i in args[2].split(",") if i]
            return {"ok": True}
        page = self.page({"--get-config": lambda args: dict(config), "--get-options": OPTIONS, "--set": put, **replies})
        return page, Integraciones(page), config

    def test_a_server_is_used_at_once_and_keeps_the_others(self):
        page, integ, config = self.integrations({"importar.usar": ["codex.a"], "importables": [OWN_ROW]})
        integ.usarMcp("torvis.notas", True)
        self.assertTrue(integ.ocupado)
        self.assertTrue(wait(lambda: not integ.ocupado and page.reiniciar))
        self.assertEqual(config["importar.usar"], ["codex.a", "torvis.notas"])
        self.assertEqual((page.pendientes, integ.importados[0]["usar"]), (0, True))      # sin borrador

    def test_saving_a_server_with_a_key_asks_for_it_here(self):
        page, integ, config = self.integrations({"importables": [OWN_ROW], "importar.usar": []}, **{
            "--mcp-comprobar": {"ok": True, "herramientas": [{"nombre": "buscar"}, {"nombre": "borrar"}]},
            "--mcp-guardar": {"ok": True, "id": "notas"}})
        integ.gestionarMcp("torvis.notas")
        self.assertFalse(integ.mcp["puede_guardar"])
        integ.comprobarMcp()
        self.assertTrue(wait(lambda: integ.mcp["comprobado"]))
        self.assertEqual([t["activa"] for t in integ.mcp["herramientas"]], [True, False])
        integ.usarHerramienta("borrar", True)
        integ.guardarMcp()
        # Se queda abierto para escribir su clave, que va por la entrada estándar, nunca en los argumentos.
        self.assertTrue(wait(lambda: not integ.ocupado and config["importar.usar"]))
        self.assertEqual((integ.vista, integ.mcp["form"]["id"]), ("mcp", "notas"))
        sent = json.loads(next(c[1] for c in self.calls if c[0] == "--mcp-guardar"))
        self.assertEqual(sent["desactivadas"], [])
        self.assertEqual([s["nombre"] for s in integ.mcp["secretos"]], ["API_KEY"])
        integ.guardarSecreto("API_KEY", " s3creto ")
        self.assertTrue(wait(lambda: "--mcp-secreto" in self.inputs and not integ.ocupado))
        self.assertEqual(next(c for c in self.calls if c[0] == "--mcp-secreto"), ["--mcp-secreto", "notas", "API_KEY"])
        self.assertEqual(json.loads(self.inputs["--mcp-secreto"]), {"valor": "s3creto"})
        self.assertTrue(page.reiniciar)

    def test_spotify_and_moodle_sign_in_from_the_window(self):
        spotify = google(id="spotify", nombre="Spotify", panel=False, ventana=True)
        page, integ, config = self.integrations({"catalogo": [spotify], "moodle.url": "https://moodle.u.edu"})
        integ.abrir("cuenta", "spotify")
        integ.conectarCuenta()                  # Spotify no se conecta sin su app
        integ.conectarSpotify(" abc123 ", "def456")
        self.assertTrue(wait(lambda: "--conectar" in self.inputs))
        self.assertEqual(next(c for c in self.calls if c[0] == "--conectar"),
                         ["--conectar", "spotify", "--segundo-plano"])
        self.assertEqual(json.loads(self.inputs["--conectar"]), {"client_id": "abc123", "client_secret": "def456"})
        self.assertNotIn("def456", json.dumps(self.calls))
        integ.waiting = ""
        integ.abrir("moodle", "")
        integ.iniciarMoodle()
        self.assertTrue(wait(lambda: ["--moodle-login", "--segundo-plano"] in self.calls))
        self.assertEqual(integ.moodle["estado"], "espera")

    def test_a_server_that_asks_to_sign_in_does_so_after_saving(self):
        row = {"id": "torvis.docs", "fuente": "torvis", "fuente_nombre": "Torvis", "nombre": "docs", "motivo": None,
               "propio": {"id": "docs", "nombre": "docs", "transporte": "remoto", "url": "https://example.com/mcp",
                          "acceso": "oauth"}, "sesion": False, "login": {}}

        def save(args):
            config["importables"] = [dict(row)]
            return {"ok": True, "id": "docs"}

        def login(args):
            config["importables"] = [{**row, "login": {"estado": "en curso"}}]
            return {"ok": True}
        page, integ, config = self.integrations({"importables": []}, **{
            "--mcp-comprobar": {"ok": False, "oauth": True, "error": "pide entrar"},
            "--mcp-guardar": save, "--mcp-login": login})
        integ.nuevoMcp(True)
        integ.editar("url", "https://example.com/mcp")
        integ.comprobarMcp()
        self.assertTrue(wait(lambda: integ.mcp["form"]["oauth"]))
        self.assertEqual(integ.mcp["error"], "")
        integ.guardarMcp()
        self.assertTrue(wait(lambda: integ.started and not page.loading))
        self.assertEqual(integ.mcp["sesion"]["estado"], "espera")
        config["importables"] = [{**row, "sesion": True,
                                  "login": {"estado": "conectado", "herramientas": [{"nombre": "leer"}]}}]
        page.cargar()
        self.assertTrue(wait(lambda: not integ.waiting))
        self.assertEqual((integ.mcp["sesion"]["estado"], len(integ.mcp["herramientas"])), ("hecha", 1))
        self.assertFalse(integ.poll.isActive())

    def test_an_account_waits_for_the_browser_and_not_for_an_old_attempt(self):
        def connect(args):
            config["catalogo"] = [google(login={"estado": "en curso"})]
            return {"ok": True}
        page, integ, config = self.integrations(
            {"catalogo": [google(login={"estado": "error", "error": "viejo"})]}, **{"--conectar": connect})
        integ.abrir("cuenta", "google")
        integ.elegirNivel("organizar")
        integ.conectarCuenta()
        self.assertEqual(integ.cuenta["paso"], "espera")
        self.assertTrue(wait(lambda: integ.started and not page.loading))
        self.assertEqual(integ.cuenta["paso"], "espera")
        self.assertIn(["--conectar", "google", "--segundo-plano", "--nivel", "organizar"], self.calls)
        self.assertFalse(page.reiniciar)            # reiniciar ahora cortaría el inicio de sesión
        config["catalogo"] = [google(sesion=LINKED, login={"estado": "conectado"})]
        page.cargar()
        self.assertTrue(wait(lambda: integ.cuenta["paso"] == "hecho" and page.reiniciar))

    def welcome(self, config=None, **replies):
        from torvis.interfaz.bienvenida import Bienvenida
        page, integ, config = self.integrations(config or {}, **replies)
        welcome = Bienvenida(page, integ)
        shown = []
        welcome.first_time.connect(lambda: shown.append(True))
        page.cargar()
        self.assertTrue(wait(lambda: welcome.known and not page.loading))
        page.restarts = []
        page.reiniciarTorvis = lambda: page.restarts.append(True)
        return page, welcome, shown

    def saved(self):
        return [c for c in self.calls if c[0] == "--set"]

    def test_the_welcome_opens_only_the_first_time(self):
        self.assertEqual(self.welcome({"panel.bienvenida": True})[2], [])
        page, welcome, shown = self.welcome()
        self.assertEqual((welcome.abierta, shown), (True, [True]))
        welcome.ahoraNo()
        self.assertFalse(welcome.abierta)
        page.cargar()       # aunque la lectura aún diga que no se vio
        self.assertTrue(wait(lambda: self.saved() and not page.loading))
        self.assertFalse(welcome.abierta)

    def test_skipping_a_step_and_not_now_change_nothing(self):
        page, welcome, _ = self.welcome()
        page.cambiar("name", "Ana")
        welcome.siguiente()
        page.cambiar("motor.tipo", "abierto")
        welcome.saltar()
        self.assertEqual((dict(page.borrador), welcome.paso), ({"name": "Ana"}, "mic"))
        welcome.ahoraNo()
        self.assertTrue(wait(self.saved))
        self.assertEqual((page.pendientes, self.saved(), page.restarts),
                         (0, [["--set", "panel.bienvenida", "true"]], []))

    def test_while_it_is_open_torvis_keeps_quiet_and_greets_after(self):
        welcomes = lambda: [m["open"] for m in self.sent if m.get("cmd") == "welcome"]      # noqa: E731
        page, welcome, _ = self.welcome()
        self.assertEqual(welcomes(), [True])
        welcome.ahoraNo()
        self.assertTrue(wait(lambda: welcomes() == [True, False]))
        welcome.abrir()
        page.cambiar("name", "Ana")
        welcome.terminar()
        self.assertTrue(wait(lambda: page.restarts))
        self.assertEqual(welcomes(), [True, False, True], "al reiniciar saluda el Torvis nuevo, una vez")

    def test_hiding_the_window_halfway_lets_torvis_listen_again(self):
        welcomes = lambda: [m["open"] for m in self.sent if m.get("cmd") == "welcome"]      # noqa: E731
        _, welcome, _ = self.welcome()
        welcome.ventana(False)
        welcome.ventana(False)
        welcome.ventana(True)
        self.assertEqual(welcomes(), [True, False, True])

    def test_finishing_saves_and_restarts_only_if_something_changed(self):
        page, welcome, _ = self.welcome()
        welcome.terminar()
        self.assertTrue(wait(lambda: not welcome.abierta))
        self.assertEqual(page.restarts, [])
        welcome.abrir()
        page.cambiar("name", "Ana")
        welcome.terminar()
        self.assertTrue(wait(lambda: not welcome.abierta))
        self.assertEqual((page.restarts, self.saved()[-1]),
                         ([True], ["--set", "name", "Ana", "--set", "panel.bienvenida", "true",
                                   *([] if sistema.WINDOWS else ["--set", "desktop.botones_web", "true"])]))

    def test_two_steps_let_you_try_the_microphone(self):
        page, welcome, _ = self.welcome()
        listens = lambda: [m["listen"] for m in self.sent if m.get("cmd") == "welcome"]      # noqa: E731
        hears = lambda text: page.puente._on_line(json.dumps(       # noqa: E731
            {"event": "tried", "text": text, "named": True}))
        hears("antes de tiempo")
        self.assertEqual(welcome.oido, {})
        while welcome.paso != "mic":
            welcome.siguiente()
        hears("Torvis, hola")
        self.assertEqual(welcome.oido, {"texto": "Torvis, hola", "nombre": True})
        while welcome.paso != "use":
            welcome.siguiente()
        self.assertEqual(welcome.oido, {}, "cada paso empieza de nuevo")
        welcome.siguiente()
        self.assertTrue(wait(lambda: len(listens()) == 5))
        self.assertEqual(sorted(listens()), [False, False, False, True, True])
        self.assertEqual([m["listen"] for m in self.sent if m.get("reply")], [True], "solo contesta en el último")

    def test_the_welcome_stays_open_if_it_cannot_save(self):
        page, welcome, _ = self.welcome(**{"--set": {"ok": False, "error": "disco lleno"}})
        page.cambiar("name", "Ana")
        welcome.terminar()
        self.assertTrue(wait(lambda: page.fallo))
        self.assertEqual((welcome.abierta, page.pendientes, page.restarts), (True, 1, []))

    def test_in_the_welcome_torvis_picks_the_model(self):
        page, welcome, _ = self.welcome(**{"--modelos-motor": {"ok": True, **MODELOS}})
        welcome.siguiente()
        page.elegirServicio("codex")
        self.assertTrue(page.eligiendo)
        self.assertTrue(wait(lambda: page.ia["modelo"] == "gpt-b"))
        self.assertFalse(page.eligiendo)
        welcome.saltar()
        welcome.atras()
        page.elegirServicio("codex")
        welcome.saltar()                    # ya no se quiere: lo que llegue no cuenta
        self.assertTrue(wait(lambda: not page.loading))
        self.assertEqual(page.pendientes, 0)

    def test_the_steps_are_those_of_the_panel(self):
        from torvis.interfaz import bienvenida
        panel = (LookTests.PLUGIN / "panel.luau").read_text("utf-8")
        block = re.search(r"local WELCOME = \{\n(.*?)\n\}", panel, re.S)[1]
        steps = tuple((name, tuple(re.findall(r'"([\w.]+)"', keys)))
                      for name, keys in re.findall(r'id = "(\w+)", keys = \{(.*?)\}', block))
        self.assertEqual(steps, bienvenida.STEPS)
        texts = translations("es")
        for name, _ in steps:
            self.assertTrue({f"welcome.{name}_title", f"welcome.{name}_text"} <= set(texts))

    def test_orders_that_answer_with_text_are_understood(self):
        page = self.page({"--get-config": CONFIG, "--get-options": OPTIONS})
        for code, out, err, expected in ((0, "Hecho.", "", {"ok": True}),
                                         (1, "", "No pude.\n", {"ok": False, "error": "No pude."}),
                                         (0, '{"ok": false, "error": "no"}', "", {"ok": False, "error": "no"})):
            page.run = lambda argv, out=out, err=err, code=code, **kw: subprocess.CompletedProcess(argv, code, out, err)
            self.assertEqual(page.orden("--x"), expected)

    def test_the_window_can_connect_an_ai_only_if_torvis_trusts_it(self):
        from torvis import mcp_propios
        with patch.object(mcp_propios, "ancestry", return_value=[("python3", "torvis")]):
            self.assertFalse(mcp_propios.from_panel())
            self.bus.trust_frontend(os.getpid())
            self.assertTrue(mcp_propios.from_panel())
        with patch.object(mcp_propios, "ancestry", return_value=[("python3", "torvis"), ("2.1", "claude")]):
            self.assertFalse(mcp_propios.from_panel())
        self.bus.stop()
        with patch.object(mcp_propios, "ancestry", return_value=[("python3", "torvis")]):
            self.assertFalse(mcp_propios.from_panel())

    def test_the_conversation_follows_torvis_and_keeps_its_place(self):
        from PySide6.QtWidgets import QApplication

        from torvis.interfaz.ventana import Conversacion, Puente
        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)
        entries = [{"time": 60 * n, "you": f"o{n}", "torvis": f"r{n}", "ok": True} for n in range(20)]
        replies = [entries, {"error": "x"}]
        sent, failed, resets, inserted = [], [], [], []
        puente = Puente(request=lambda payload, path: sent.append(payload) or {"ok": False, "error": "ocupado"})
        page = Conversacion(puente, lambda *args: replies.pop(0))
        page.historial.modelReset.connect(lambda: resets.append(1))
        puente.askFailed.connect(failed.append)
        puente._on_line(json.dumps({"event": "snapshot", "state": "thinking", "heard": "o19"}))
        puente._on_line(json.dumps({"event": "say", "text": "r19"}))
        puente._on_line(json.dumps({"event": "state", "state": "listening"}))       # acabó: pide el historial
        self.assertTrue(wait(lambda: page.historial.rowCount() == 1 + 15 * 2))
        self.assertEqual([m["texto"] for m in page.ahora], ["o19", "r19"])
        self.assertEqual((page.ocultas, puente.lastAnswer), (4, "r19"))
        page.historial.rowsInserted.connect(lambda parent, first, last: inserted.append(first))
        page.mostrarMas()
        self.assertEqual((page.ocultas, inserted, resets), (0, [31], []))      # se añade al final
        page.buscar("nada de esto")
        self.assertEqual((page.historial.rowCount(), page.aviso), (0, puente.tr("history.no_results")))
        page.buscar("")
        page.recargar()
        self.assertTrue(wait(lambda: page.aviso == puente.tr("history.failed")))
        self.assertGreater(page.historial.rowCount(), 0)       # lo que había se conserva
        self.assertTrue(puente.ask("hola"))
        self.assertTrue(wait(lambda: failed))
        self.assertEqual(failed, ["hola"])
        puente.newConversation()
        self.assertTrue(puente.resetPending)
        self.assertTrue(wait(lambda: not puente.resetPending))

    def test_the_settings_page_loads_without_qml_errors(self):
        env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_FORCE_STDERR_LOGGING": "1"}
        process = subprocess.Popen(interfaz.command(), env=env, stderr=subprocess.PIPE, text=True)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not self.bus.subscribers:
            time.sleep(0.1)
        time.sleep(0.5)
        process.terminate()
        self.assertNotIn(".qml", process.communicate(timeout=10)[1])


if __name__ == "__main__":
    unittest.main()
