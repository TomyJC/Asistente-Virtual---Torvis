"""Conector de Moodle contra un servidor simulado: lectura, descargas y límites."""
import email.message
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest.mock import patch

from torvis import config, moodle, policy
from torvis.agent import Agent

BASE = "https://aula.example.edu"

RESOURCES = """
<html><body id="page-course-resources"><table class="generaltable mod_index">
<thead><tr><th>Sección</th><th>Nombre</th><th>Descripción</th></tr></thead>
<tbody>
<tr><td class="cell c0">Semana 1: Introducción</td>
    <td class="cell c1"><a href="https://aula.example.edu/mod/resource/view.php?id=11">
    <img alt="Archivo"> Apuntes &amp; ejercicios</a></td><td class="cell c2"><p>Lee esto</p></td></tr>
<tr><td class="cell c0"></td>
    <td class="cell c1"><a href="https://aula.example.edu/mod/folder/view.php?id=12">Laboratorio 1</a></td>
    <td class="cell c2"><table><tr><td>Bloque</td><td><a href="/mod/quiz/view.php?id=99">x</a></td></tr>
    </table></td></tr>
<tr><td colspan="3"><div class="tabledivider"></div></td></tr>
<tr><td class="cell c0">Semana 2</td>
    <td class="cell c1"><a href="https://aula.example.edu/mod/url/view.php?id=13">Vídeo de la clase</a></td>
    <td class="cell c2"></td></tr>
</tbody></table></body></html>
"""

FOLDER = """
<div class="foldertree"><ul>
<li><a href="https://aula.example.edu/pluginfile.php/10/mod_folder/content/3/enunciado.pdf?forcedownload=1">
enunciado.pdf</a></li>
<li><a href="https://aula.example.edu/pluginfile.php/10/mod_folder/content/3/codigo/main.c?forcedownload=1">
main.c</a></li>
<li><a href="https://aula.example.edu/pluginfile.php/10/mod_folder/content/3/..%2F..%2F..%2Fescape.txt">x</a></li>
<li><a href="https://otro.example.com/pluginfile.php/10/mod_folder/content/3/ajeno.pdf">ajeno</a></li>
</ul></div>
"""


def redirect(url, location):
    headers = email.message.Message()
    headers["Location"] = location
    return urllib.error.HTTPError(url, 303, "See Other", headers, None)


class Response(io.BytesIO):
    def __init__(self, url, body, status=200, headers=None):
        super().__init__(body.encode() if isinstance(body, str) else body)
        self.url, self.status, self.code = url, status, status
        self.headers = headers or {}

    def geturl(self):
        return self.url


class FakeMoodle:
    """Un Moodle mínimo: responde por ruta y anota cada petición."""

    def __init__(self, logged_in=True):
        self.logged_in = logged_in
        self.requests = []
        self.files = {
            "/pluginfile.php/9/mod_resource/content/2/apuntes%20tema1.pdf": b"%PDF apuntes",
            "/pluginfile.php/10/mod_folder/content/3/enunciado.pdf": b"%PDF enunciado",
            "/pluginfile.php/10/mod_folder/content/3/codigo/main.c": b"int main(){}",
            "/pluginfile.php/10/mod_folder/content/3/..%2F..%2F..%2Fescape.txt": b"fuera",
        }

    def open(self, request, timeout=None):
        url = request.full_url
        parts = urllib.parse.urlsplit(url)
        self.requests.append((url, request.get_header("Cookie")))
        if parts.netloc != "aula.example.edu":
            raise AssertionError("petición a otro dominio: " + url)
        if not self.logged_in:
            raise redirect(url, BASE + "/login/index.php")
        path, query = parts.path, parts.query
        if path == "/my/":
            return Response(url, '<script>M.cfg = {"wwwroot":"x","sesskey":"abc123"};</script>')
        if path == "/lib/ajax/service.php":
            assert json.loads(request.data)[0]["methodname"].startswith("core_course_")
            assert "sesskey=abc123" in query
            courses = [{"id": 5, "fullname": "2026-1 Redes   de Computadoras"},
                       {"id": 6, "fullname": "Programación/Avanzada"}]
            return Response(url, json.dumps([{"error": False, "data": {"courses": courses}}]))
        if path == "/course/resources.php":
            return Response(url, RESOURCES if query == "id=5" else "<table class='generaltable'></table>")
        if path == "/mod/resource/view.php":
            raise redirect(url, BASE + "/pluginfile.php/9/mod_resource/content/2/apuntes%20tema1.pdf")
        if path == "/mod/folder/view.php":
            return Response(url, FOLDER)
        if path == "/mod/url/view.php":
            raise redirect(url, "https://videos.example.com/watch?v=clase1")
        if path in self.files:
            return Response(url, self.files[path], headers={"Content-Length": str(len(self.files[path]))})
        raise urllib.error.HTTPError(url, 404, "Not Found", email.message.Message(), None)


class MoodleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "Moodle"
        self.server = FakeMoodle()
        self.session = moodle.Session(BASE + "/", {"MoodleSession": "secreta"}, opener=self.server)

    def tearDown(self):
        self.temp.cleanup()

    def download(self, wanted=(5,), **kwargs):
        return moodle.download(self.session, self.root, wanted, **kwargs)

    def test_resources_keep_their_section_and_type(self):
        items = moodle.parse_resources(RESOURCES)
        self.assertEqual([(i["seccion"], i["modulo"], i["id"]) for i in items], [
            ("Semana 1: Introducción", "resource", 11), ("Semana 1: Introducción", "folder", 12),
            ("Semana 2", "url", 13)])
        self.assertEqual(items[0]["nombre"], "Apuntes & ejercicios")

    def test_courses_come_from_the_json_function(self):
        result = moodle.courses(self.session)
        self.assertEqual(result["cursos"][0], {"id": 5, "nombre": "2026-1 Redes de Computadoras"})
        self.assertIn("datos externos", result["aviso"])

    def test_material_is_listed_without_downloading(self):
        result = moodle.materials(self.session, 5)
        self.assertEqual([m["tipo"] for m in result["material"]], ["archivo", "carpeta", "enlace"])
        self.assertFalse(any("pluginfile" in url for url, _ in self.server.requests))

    def test_download_builds_course_and_section_folders(self):
        report = self.download()
        course = self.root / "2026-1 Redes de Computadoras"
        self.assertEqual((course / "Semana 1: Introducción" / "apuntes tema1.pdf").read_bytes(), b"%PDF apuntes")
        self.assertEqual((course / "Semana 1: Introducción" / "Laboratorio 1" / "codigo" / "main.c").read_bytes(),
                         b"int main(){}")
        self.assertIn("https://videos.example.com/watch?v=clase1", (course / moodle.LINKS_FILE).read_text())
        self.assertEqual(report["cursos"][0]["nuevos"], 4)
        self.assertFalse(report["pendiente"])

    def test_files_come_several_at_a_time_but_never_more_than_four(self):
        import threading
        for n in range(12):
            self.server.files[f"/pluginfile.php/10/mod_folder/content/3/extra{n}.pdf"] = b"x"
        global FOLDER
        original_folder, original_open = FOLDER, self.server.open
        FOLDER = FOLDER + "".join(
            f'<a href="{BASE}/pluginfile.php/10/mod_folder/content/3/extra{n}.pdf">e</a>' for n in range(12))
        active, peak, lock = [0], [0], threading.Lock()

        def slow(request, timeout=None):
            if "pluginfile" not in request.full_url:
                return original_open(request, timeout)
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            time.sleep(0.05)
            with lock:
                active[0] -= 1
            return original_open(request, timeout)
        self.server.open = slow
        try:
            report = self.download()
        finally:
            FOLDER = original_folder
        self.assertEqual(report["cursos"][0]["nuevos"], 16)
        self.assertGreater(peak[0], 1)
        self.assertLessEqual(peak[0], moodle.WORKERS)

    def test_names_from_moodle_cannot_leave_the_folder(self):
        self.download()
        inside = {p.resolve() for p in self.root.rglob("*") if p.is_file()}
        self.assertTrue(all(self.root.resolve() in p.parents for p in inside))
        self.assertFalse((Path(self.temp.name) / "escape.txt").exists())
        self.assertEqual(moodle.safe_name("../.."), "sin nombre")
        self.assertEqual(moodle.safe_name("a/b\\c\x00d"), "a b c d")
        self.assertEqual(moodle.inside(self.root, "..", "x").parent, self.root.resolve() / "sin nombre")

    def test_a_second_download_only_brings_what_is_new(self):
        self.download()
        before = len(self.server.requests)
        report = self.download()
        fetched = [url for url, _ in self.server.requests[before:] if "pluginfile" in url]
        self.assertEqual(fetched, [])
        self.assertEqual(report["cursos"][0]["nuevos"], 0)
        self.assertEqual(report["cursos"][0]["ya_estaban"], 4)

    def test_the_session_cookie_never_leaves_moodle(self):
        self.download()
        hosts = {urllib.parse.urlsplit(url).netloc for url, _ in self.server.requests}
        self.assertEqual(hosts, {"aula.example.edu"})
        self.assertFalse(any("ajeno" in url for url, _ in self.server.requests))

    def test_an_expired_session_asks_to_log_in_again(self):
        self.server.logged_in = False
        with self.assertRaises(moodle.LoginNeeded):
            moodle.courses(self.session)

    def test_a_rejected_sesskey_asks_to_log_in_again(self):
        def ajax_error(request, timeout=None):
            if "/lib/ajax/" in request.full_url:
                return Response(request.full_url, json.dumps(
                    [{"error": True, "exception": {"errorcode": "invalidsesskey"}}]))
            return FakeMoodle.open(self.server, request, timeout)
        self.server.open = ajax_error
        with self.assertRaises(moodle.LoginNeeded):
            moodle.courses(self.session)

    def test_only_enrolled_courses_are_downloaded(self):
        with self.assertRaises(moodle.MoodleError):
            self.download((99,))
        for bad in ("5", True, -1):
            with self.assertRaises(moodle.MoodleError):
                moodle.course_id(bad)

    def test_an_empty_list_means_every_current_course(self):
        report = self.download(())
        self.assertEqual([c["curso"] for c in report["cursos"]],
                         ["2026-1 Redes de Computadoras", "Programación/Avanzada"])

    def test_time_runs_out_and_the_rest_is_pending(self):
        ticks = iter([0] + [1000] * 1000)
        report = self.download(budget=5, clock=lambda: next(ticks))
        self.assertTrue(report["pendiente"])
        self.assertIn("continuar", report)

    def test_after_single_sign_on_the_window_returns_to_moodle(self):
        host = "aula.example.edu"
        for url in ("https://aula.example.edu/my/", "https://idp.example.edu/login?service=x",
                    "https://login.microsoftonline.com/abc", "https://sso.example.edu/saml2"):
            self.assertTrue(moodle.sign_in_page(url, host), url)
        self.assertFalse(moodle.sign_in_page("https://portal.example.edu/inicio/", host))

    def test_only_https_addresses(self):
        with self.assertRaises(moodle.MoodleError):
            moodle.normalized_base("http://aula.example.edu")
        self.assertEqual(moodle.normalized_base("https://aula.example.edu/moodle/"),
                         "https://aula.example.edu/moodle")


class MoodlePolicyTests(unittest.TestCase):
    def test_reading_is_automatic_downloading_is_not(self):
        self.assertTrue(policy.automatic("mcp__torvis-moodle__listar_cursos", {}))
        self.assertTrue(policy.automatic("mcp__torvis-moodle__listar_material", {"curso": 5}))
        tool = "mcp__torvis-moodle__descargar_material"
        self.assertIn(tool, policy.ALLOWED)
        self.assertNotIn(tool, policy.CONNECTOR_AUTO)
        self.assertFalse(policy.automatic(tool, {"cursos": [5]}))

    def test_the_panel_describes_the_download(self):
        self.assertEqual(policy.describe("mcp__torvis-moodle__descargar_material", {})[1],
                         "Todos tus cursos en curso. Solo lo nuevo, a tu carpeta de Moodle")
        self.assertIn("2 cursos: 5, 6", policy.describe("mcp__torvis-moodle__descargar_material",
                                                        {"cursos": [5, 6]})[1])

    def test_auto_mode_still_asks_before_downloading(self):
        with tempfile.TemporaryDirectory() as directory:
            hook = subprocess.Popen([sys.executable, "-m", "torvis.hook", directory, "auto"],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            hook.stdin.write(json.dumps({"hook_event_name": "PreToolUse",
                                         "tool_name": "mcp__torvis-moodle__descargar_material",
                                         "tool_input": {"cursos": [5]}}))
            hook.stdin.close()
            deadline = time.monotonic() + 10
            while not list(Path(directory).glob("*.request")) and time.monotonic() < deadline:
                time.sleep(0.05)
            requests = list(Path(directory).glob("*.request"))
            self.assertEqual(len(requests), 1, "el hook debe preguntar al usuario")
            requests[0].with_suffix(".response").write_text(json.dumps({"approved": False}))
            out = json.loads(hook.stdout.read())
            hook.stdout.close()
            hook.wait(5)
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")


class UnattendedDownloadTests(unittest.TestCase):
    TOOL = "mcp__torvis-moodle__descargar_material"

    def hook(self, directory, extra):
        result = subprocess.run([sys.executable, "-m", "torvis.hook", directory, "auto", "zen", extra],
                                input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": self.TOOL,
                                                  "tool_input": {}}),
                                capture_output=True, text=True, timeout=10)
        return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"]

    def test_with_the_setting_the_download_does_not_ask(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.hook(directory, self.TOOL), "allow")
            self.assertFalse(list(Path(directory).glob("*.request")))

    def test_the_argument_cannot_widen_what_skips_the_question(self):
        self.assertEqual(policy.opted_in("Bash,Write,mcp__torvis-correo__enviar," + self.TOOL), {self.TOOL})
        self.assertEqual(policy.opted_in(""), set())
        with tempfile.TemporaryDirectory() as directory:
            # Con «Bash» en el argumento, Bash sigue en manos del modo auto ({}), no aprobado.
            result = subprocess.run([sys.executable, "-m", "torvis.hook", directory, "auto", "zen", "Bash"],
                                    input=json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                                      "tool_input": {"command": "rm -rf x"}}),
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(json.loads(result.stdout), {})

    def test_the_setting_is_off_by_default_and_reaches_the_hook(self):
        root = Path(tempfile.mkdtemp())
        self.assertFalse(config.resolve(root / "no.toml", {})[0]["moodle_auto"])
        with patch("torvis.agent.moodle_available", return_value=True):
            on = Agent("claude", root, root / "s", moodle_url=BASE, moodle_auto=True)
            off = Agent("claude", root, root / "s2", moodle_url=BASE)
            nothing = Agent("claude", root, root / "s3", moodle_auto=True)
        self.assertTrue(on.moodle_auto)
        self.assertFalse(off.moodle_auto)
        self.assertFalse(nothing.moodle_auto, "sin Moodle configurado no hay nada que aprobar")


class OneApprovalPerOrderTests(unittest.TestCase):
    TOOL = "mcp__torvis-moodle__descargar_material"

    def test_the_next_batch_of_the_same_download_does_not_ask_again(self):
        asked, granted = [], set()

        def approve(tool, data):
            asked.append(tool)
            return True
        for _ in range(3):
            self.assertTrue(Agent.decide({"tool": self.TOOL, "input": {"cursos": [5]}}, approve, granted))
        self.assertEqual(len(asked), 1)

    def test_other_data_other_tools_and_refusals_ask_again(self):
        asked, granted = [], set()

        def approve(tool, data):
            asked.append((tool, data))
            return tool != "Bash"
        Agent.decide({"tool": self.TOOL, "input": {"cursos": [5]}}, approve, granted)
        Agent.decide({"tool": self.TOOL, "input": {"cursos": [6]}}, approve, granted)
        for _ in range(2):
            Agent.decide({"tool": "Bash", "input": {"command": "rm x"}}, approve, granted)
            Agent.decide({"tool": "Write", "input": {"file_path": "x"}}, approve, granted)
        self.assertEqual(len(asked), 6)


class MoodleWiringTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_the_connector_reaches_the_engine_and_the_prompt(self):
        with patch("torvis.agent.moodle_available", return_value=True):
            agent = Agent("claude", self.root, self.root / "s", moodle_url=BASE, moodle_folder="~/Aula")
        server = json.loads(agent.mcp_config())["mcpServers"]["torvis-moodle"]
        self.assertEqual(server["args"][2:4], ["--url", BASE])
        self.assertEqual(server["args"][-1], str(Path("~/Aula").expanduser()))
        self.assertIn("descargar_material", agent.system_prompt())

    def test_without_an_address_there_is_no_connector(self):
        agent = Agent("claude", self.root, self.root / "s")
        self.assertNotIn("torvis-moodle", json.loads(agent.mcp_config())["mcpServers"])
        self.assertNotIn("descargar_material", agent.system_prompt())

    def test_the_address_must_be_https(self):
        path = self.root / "config.toml"
        path.write_text('[moodle]\nurl = "http://aula.example.edu"\n')
        with self.assertRaises(config.ConfigError):
            config.resolve(path, {})
        path.write_text('[moodle]\nurl = "https://aula.example.edu/moodle"\nfolder = "~/Aula"\n')
        values = config.resolve(path, {})[0]
        self.assertEqual((values["moodle_url"], values["moodle_folder"]), ("https://aula.example.edu/moodle", "~/Aula"))

    def test_tool_errors_say_when_to_log_in(self):
        from torvis import moodle_mcp
        self.assertTrue(moodle_mcp.failure(moodle.LoginNeeded("x"))["iniciar_sesion"])
        self.assertFalse(moodle_mcp.failure(moodle.MoodleError("x"))["iniciar_sesion"])


if __name__ == "__main__":
    unittest.main()
