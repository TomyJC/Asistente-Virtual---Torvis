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

NOW = 1794500000          # jueves 12 de noviembre de 2026, hacia el mediodía en Lima
REDES = {"fullname": "2026-1 REDES DE COMPUTADORAS (INF238-0783)"}
EVENTS = [
    {"name": "Se cierra Cuestionario 4", "activityname": "Cuestionario 4", "modulename": "quiz",
     "eventtype": "close", "timesort": NOW + 3 * 86400, "overdue": False, "course": REDES},
    {"name": "Vencimiento de Lab 5", "activityname": "Buzón del Lab 5", "modulename": "assign",
     "eventtype": "due", "timesort": NOW - 3600, "overdue": True, "course": REDES},
    {"name": "Actividades en Clase", "activityname": "Actividades en Clase", "modulename": "zoom",
     "eventtype": "zoom", "timesort": NOW + 86400, "overdue": False, "course": REDES},
    {"name": "Vencimiento de Informe", "activityname": "Informe del  Lab 7", "modulename": "assign",
     "eventtype": "due", "timesort": NOW + 86400, "overdue": False, "course": REDES},
]

# La otra versión del curso (horario) sube el mismo archivo y tiene su sección General.
LAB = """
<table class="generaltable mod_index"><tbody>
<tr><td class="cell c0">Semana 1: Introducción</td>
    <td class="cell c1"><a href="https://aula.example.edu/mod/resource/view.php?id=21">Apuntes</a></td></tr>
<tr><td class="cell c0">General</td>
    <td class="cell c1"><a href="https://aula.example.edu/mod/url/view.php?id=22">Sílabo</a></td></tr>
</tbody></table>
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
        self.revision, self.resource = 2, b"%PDF apuntes"   # el profesor puede cambiarlos
        self.folder = FOLDER
        self.files = {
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
            assert "sesskey=abc123" in query
            call = json.loads(request.data)[0]
            if call["methodname"] == "core_calendar_get_action_events_by_timesort":
                self.calendar_args = call["args"]
                return Response(url, json.dumps([{"error": False, "data": {"events": EVENTS}}]))
            assert call["methodname"].startswith("core_course_")
            courses = [{"id": 5, "fullname": "2026-1 REDES   DE COMPUTADORAS (INF238-0783)"},
                       {"id": 6, "fullname": "2026-1 REDES DE COMPUTADORAS (INF238)"},
                       {"id": 7, "fullname": "Programación/Avanzada", "startdate": 1773532800}]
            return Response(url, json.dumps([{"error": False, "data": {"courses": courses}}]))
        if path == "/course/resources.php":
            pages = {"id=5": RESOURCES, "id=6": LAB}
            return Response(url, pages.get(query, "<table class='generaltable'></table>"))
        if path == "/mod/resource/view.php" and query.startswith("id=21"):
            raise redirect(url, BASE + "/pluginfile.php/19/mod_resource/content/1/apuntes%20tema1.pdf")
        if path == "/pluginfile.php/19/mod_resource/content/1/apuntes%20tema1.pdf":
            return Response(url, self.resource, headers={"Content-Length": str(len(self.resource))})
        if path == "/mod/resource/view.php":
            raise redirect(url, BASE + f"/pluginfile.php/9/mod_resource/content/{self.revision}/apuntes%20tema1.pdf")
        if path == f"/pluginfile.php/9/mod_resource/content/{self.revision}/apuntes%20tema1.pdf":
            return Response(url, self.resource, headers={"Content-Length": str(len(self.resource))})
        if path == "/mod/folder/view.php":
            return Response(url, self.folder)
        if path == "/mod/url/view.php":
            raise redirect(url, "https://videos.example.com/watch?v=clase1")
        if path in self.files:
            return Response(url, self.files[path], headers={"Content-Length": str(len(self.files[path]))})
        raise urllib.error.HTTPError(url, 404, "Not Found", email.message.Message(), None)


class MoodleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "Universidad"
        self.course = self.root / "2026-1" / "INF238-Redes de Computadoras"
        self.week1 = self.course / "Clases" / "Semana 01 - Introducción"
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
        self.assertEqual(result["cursos"][0], {"id": 5, "nombre": "2026-1 REDES DE COMPUTADORAS (INF238-0783)"})
        self.assertIn("datos externos", result["aviso"])

    def test_deadlines_come_sorted_with_their_weekday(self):
        result = moodle.deadlines(self.session, 7, now=NOW)
        self.assertEqual([i["que"] for i in result["proximas"]], ["Informe del Lab 7", "Cuestionario 4"])
        first = result["proximas"][0]
        self.assertEqual((first["curso"], first["tipo"]), ("INF238 Redes de Computadoras", "tarea"))
        self.assertRegex(first["cuando"], r"^(lunes|martes|miércoles|jueves|viernes|sábado|domingo) \d+ de ")
        self.assertEqual(result["proximas"][1]["momento"], "cierra")
        self.assertEqual(self.server.calendar_args["timesortto"], NOW + 7 * 86400)

    def test_midnight_is_the_end_of_the_previous_day(self):
        monday = time.mktime((2026, 11, 16, 0, 0, 0, 0, 0, -1))
        self.assertEqual(moodle.spoken_date(monday), "domingo 15 de noviembre, a medianoche")
        self.assertEqual(moodle.spoken_date(monday + 8 * 3600 + 21 * 60), "lunes 16 de noviembre, 08:21")

    def test_overdue_tasks_are_flagged_without_claiming_anything(self):
        result = moodle.deadlines(self.session, 7, now=NOW)
        self.assertEqual([i["que"] for i in result["vencidas_sin_entrega"]], ["Buzón del Lab 5"])
        self.assertIn("no registra", result["vencidas_sin_entrega"][0]["estado"])
        self.assertIn("No afirmes", result["nota"])

    def test_classes_only_when_asked_and_days_are_bounded(self):
        self.assertNotIn("clase por Zoom", [i["tipo"] for i in moodle.deadlines(self.session, now=NOW)["proximas"]])
        self.assertIn("clase por Zoom",
                      [i["tipo"] for i in moodle.deadlines(self.session, classes=True, now=NOW)["proximas"]])
        for bad in (0, 61, True, "7"):
            with self.assertRaises(moodle.MoodleError):
                moodle.deadlines(self.session, bad)

    def test_material_is_listed_without_downloading(self):
        result = moodle.materials(self.session, 5)
        self.assertEqual([m["tipo"] for m in result["material"]], ["archivo", "carpeta", "enlace"])
        self.assertFalse(any("pluginfile" in url for url, _ in self.server.requests))

    def test_download_builds_cycle_course_and_section_folders(self):
        report = self.download()
        self.assertEqual((self.week1 / "apuntes tema1.pdf").read_bytes(), b"%PDF apuntes")
        self.assertEqual((self.week1 / "Laboratorio 1" / "codigo" / "main.c").read_bytes(), b"int main(){}")
        self.assertIn("https://videos.example.com/watch?v=clase1", (self.course / moodle.LINKS_FILE).read_text(encoding="utf-8"))
        self.assertIn("Semana 02", (self.course / moodle.LINKS_FILE).read_text(encoding="utf-8"))
        self.assertEqual(report["cursos"][0]["nuevos"], 4)
        self.assertFalse(report["pendiente"])
        news = (self.root / "2026-1" / moodle.NEWS_FILE).read_text(encoding="utf-8")
        self.assertIn("INF238-Redes de Computadoras**: 4 nuevos", news)

    def test_both_versions_of_a_course_share_its_folder(self):
        report = self.download((5, 6))
        self.assertEqual(len(report["cursos"]), 1)
        self.assertIn("## General", (self.course / moodle.LINKS_FILE).read_text(encoding="utf-8"))
        self.assertEqual([p.name for p in (self.root / "2026-1").iterdir() if p.is_dir()],
                         ["INF238-Redes de Computadoras"])

    def test_the_same_file_in_both_versions_is_kept_once(self):
        self.download((5, 6))
        self.assertTrue((self.week1 / "apuntes tema1.pdf").exists())
        self.assertFalse(list(self.week1.glob("apuntes tema1 (*")))

    def test_the_same_file_is_kept_once_even_if_its_copy_arrives_first(self):
        fetch = moodle.Pull.fetch

        def late_original(pull, url, target):
            if target.name == "apuntes tema1.pdf":
                time.sleep(0.3)           # la copia «(2)» termina antes que el original
            return fetch(pull, url, target)

        with patch.object(moodle.Pull, "fetch", late_original):
            self.download((5, 6))
        self.assertTrue((self.week1 / "apuntes tema1.pdf").exists())
        self.assertFalse(list(self.week1.glob("apuntes tema1 (*")))
        manifest = json.loads((self.course / moodle.MANIFEST).read_text(encoding="utf-8"))
        self.assertTrue(all("(" not in e["ruta"] for e in manifest["archivos"].values()))

    def test_files_move_when_the_naming_changes_unless_touched(self):
        self.download()
        manifest_path = self.course / moodle.MANIFEST
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        old = self.course / "Viejo"
        old.mkdir()
        for name in ("apuntes tema1.pdf", "Laboratorio 1"):
            (self.week1 / name).rename(old / name)
        for entry in manifest["archivos"].values():
            entry["ruta"] = entry["ruta"].replace("Clases/Semana 01 - Introducción", "Viejo")
        manifest_path.write_text(json.dumps(manifest))
        (old / "Laboratorio 1" / "codigo" / "main.c").write_text("lo edité", encoding="utf-8")
        self.download()
        self.assertTrue((self.week1 / "apuntes tema1.pdf").exists())
        self.assertTrue((self.week1 / "Laboratorio 1" / "enunciado.pdf").exists())
        self.assertEqual((old / "Laboratorio 1" / "codigo" / "main.c").read_text(encoding="utf-8"), "lo edité")
        self.assertFalse((old / "apuntes tema1.pdf").exists())

    def test_accents_are_stored_the_way_syncthing_leaves_them(self):
        decomposed = "Ru\u0301brica.pdf"
        self.assertEqual(moodle.safe_name(decomposed), "R\u00fabrica.pdf")
        self.download()
        manifest_path = self.course / moodle.MANIFEST
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in manifest["archivos"].values():
            entry["ruta"] = entry["ruta"].replace("ó", "o\u0301")   # como lo guardaba antes
        manifest_path.write_text(json.dumps(manifest))
        report = self.download()
        self.assertEqual(report["cursos"][0]["sin_cambios"], 4)
        self.assertTrue(all("o\u0301" not in e["ruta"] for e in
                            json.loads(manifest_path.read_text(encoding="utf-8"))["archivos"].values()))

    def test_the_users_own_course_folder_is_used(self):
        mine = self.root / "2026-1" / "INF238-Redes (mis cosas)"
        mine.mkdir(parents=True)
        (mine / "notas.md").write_text("mías", encoding="utf-8")
        self.download()
        self.assertTrue((mine / "Clases" / "Semana 01 - Introducción" / "apuntes tema1.pdf").exists())
        self.assertEqual((mine / "notas.md").read_text(encoding="utf-8"), "mías")

    def test_a_file_of_the_user_is_never_overwritten(self):
        self.week1.mkdir(parents=True)
        (self.week1 / "apuntes tema1.pdf").write_bytes(b"mis apuntes")
        self.download()
        self.assertEqual((self.week1 / "apuntes tema1.pdf").read_bytes(), b"mis apuntes")
        self.assertEqual((self.week1 / "apuntes tema1 (Moodle).pdf").read_bytes(), b"%PDF apuntes")

    def test_an_update_replaces_the_untouched_file(self):
        self.download()
        self.server.revision, self.server.resource = 3, b"%PDF corregido"
        report = self.download()
        self.assertEqual((self.week1 / "apuntes tema1.pdf").read_bytes(), b"%PDF corregido")
        self.assertEqual(report["cursos"][0]["actualizados"], 1)
        self.assertFalse(list(self.week1.glob("*(actualizado)*")))
        self.assertIn("actualizado: apuntes tema1.pdf", (self.root / "2026-1" / moodle.NEWS_FILE).read_text(encoding="utf-8"))

    def test_an_update_never_overwrites_what_the_user_edited(self):
        self.download()
        (self.week1 / "apuntes tema1.pdf").write_bytes(b"%PDF con mis anotaciones")
        self.server.revision, self.server.resource = 3, b"%PDF corregido"
        self.download()
        self.assertEqual((self.week1 / "apuntes tema1.pdf").read_bytes(), b"%PDF con mis anotaciones")
        self.assertEqual((self.week1 / "apuntes tema1 (actualizado).pdf").read_bytes(), b"%PDF corregido")

    def test_what_moodle_removes_is_kept_and_noted(self):
        self.download()
        self.server.folder = FOLDER.replace("enunciado.pdf", "otro.pdf")
        self.server.files["/pluginfile.php/10/mod_folder/content/3/otro.pdf"] = b"otro"
        report = self.download()
        self.assertTrue((self.week1 / "Laboratorio 1" / "enunciado.pdf").exists())
        self.assertEqual(report["cursos"][0]["retirados"], 1)
        self.assertIn("retirado de Moodle: enunciado.pdf", (self.root / "2026-1" / moodle.NEWS_FILE).read_text(encoding="utf-8"))

    def test_a_file_the_user_deleted_does_not_come_back(self):
        self.download()
        (self.week1 / "apuntes tema1.pdf").unlink()
        self.download()
        self.assertFalse((self.week1 / "apuntes tema1.pdf").exists())

    def test_files_already_downloaded_elsewhere_are_moved_not_fetched(self):
        old = Path(self.temp.name) / "viejo.pdf"
        old.write_bytes(b"%PDF apuntes")
        url = BASE + "/pluginfile.php/9/mod_resource/content/2/apuntes%20tema1.pdf"
        self.download(adopt={url: old})
        self.assertFalse(old.exists())
        self.assertEqual((self.week1 / "apuntes tema1.pdf").read_bytes(), b"%PDF apuntes")
        self.assertNotIn(url + "?forcedownload=1", [u for u, _ in self.server.requests])

    def test_names_of_cycle_course_and_section(self):
        self.assertEqual(moodle.identity({"fullname": "2026-2 FUNDAMENTOS DE SISTEMAS DE INFORMACIÓN (1INF28-0583)"}),
                         {"ciclo": "2026-2", "codigo": "1INF28", "grupo": "0583",
                          "titulo": "Fundamentos de Sistemas de Información"})
        self.assertEqual(moodle.identity({"fullname": "Cálculo II", "startdate": 1786942800})["ciclo"], "2026-2")
        self.assertEqual(moodle.identity({"fullname": "PROGRAMACIÓN 3 (1INF30)"})["titulo"], "Programación 3")
        cases = {
            "Clase 3: Llamadas al sistema: manejo de procesos, manejo de archivos (31 de agosto, 17:00 - 19:00)":
                "Clase 03 - Llamadas al sistema - manejo de procesos, manejo de archivos",
            "Laboratorio 1: el jueves 27 de agosto, de 10:00 a 12:00": "Laboratorio 01",
            "Unidad 02 - Sistemas de Información Conceptos y Clasificación":
                "Unidad 02 - Sistemas de Información Conceptos y Clasificación",
            "Lecturas Complementarias": "Lecturas Complementarias",
            "Clase 13: Archivos (parte 2) (16 de noviembre, 17:00 - 19:00, no hay clase":
                "Clase 13 - Archivos (parte 2)",
            "": "General",
        }
        for text, expected in cases.items():
            self.assertEqual(moodle.short_section(text), expected, text)
        self.assertEqual(moodle.short_section("S1 - Medidas descriptivas"), "S01 - Medidas descriptivas")
        self.assertEqual(moodle.short_section("Sistemas embebidos"), "Sistemas embebidos")
        self.assertEqual(moodle.short_section("Clase 3: Llamadas al sistema: procesos, archivos (parte 1)"),
                         "Clase 03 - Llamadas al sistema - procesos, archivos (parte 1)")
        self.assertEqual(moodle.safe_name('¿Qué es "x"? <a|b>*'), "¿Qué es x ab")
        long = "Clase 3: Llamadas al sistema: manejo de procesos, manejo de archivos y señales (parte 1)"
        self.assertEqual(moodle.short_section(long),
                         "Clase 03 - Llamadas al sistema - manejo de procesos, manejo de archivos")

    def test_sections_fall_into_five_fixed_folders(self):
        cases = {
            "Clase 3: Llamadas al sistema": "Clases", "S10 - Diseños factoriales pxq": "Clases",
            "Unidad 02 - Conceptos": "Clases", "Capítulo 4": "Clases", "ALGORITMOS EVOLUTIVOS": "Clases",
            "Laboratorio 1: el jueves 27 de agosto": "Laboratorios", "Prácticas dirigidas": "Laboratorios",
            "Examen Parcial": "Evaluaciones", "Tarea Académica 2": "Evaluaciones",
            "AA2 y AA3 - propuesta de un experimento": "Evaluaciones", "Práctica calificada 1": "Evaluaciones",
            "Lecturas Obligatorias - Examen Parcial": "Lecturas", "Materiales adicionales": "Lecturas",
            "General": "General", "Información General": "General", "Equipos del Curso": "General",
            "Lista de grupos de estudios": "General", "": "General",
        }
        for section, expected in cases.items():
            self.assertEqual(moodle.category(section), expected, section)

    def test_files_come_several_at_a_time_but_never_more_than_four(self):
        import threading
        for n in range(12):
            self.server.files[f"/pluginfile.php/10/mod_folder/content/3/extra{n}.pdf"] = b"x"
        original_open = self.server.open
        self.server.folder += "".join(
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
        report = self.download()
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
        self.assertEqual(report["cursos"][0]["sin_cambios"], 4)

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
        self.assertEqual([c["carpeta"] for c in report["cursos"]],
                         ["INF238-Redes de Computadoras", "Programación Avanzada"])
        self.assertTrue((self.root / "2026-1" / "Programación Avanzada").is_dir())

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


class OrderPlanTests(unittest.TestCase):
    """El modelo elige las carpetas; el código las comprueba, las guarda y las sigue."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "Universidad"
        self.course = self.root / "2026-1" / "INF238-Redes de Computadoras"
        self.session = moodle.Session(BASE + "/", {"MoodleSession": "secreta"}, opener=FakeMoodle())

    def tearDown(self):
        self.temp.cleanup()

    def download(self, **kwargs):
        return moodle.download(self.session, self.root, (5,), **kwargs)

    def manifest(self):
        return json.loads((self.course / moodle.MANIFEST).read_text(encoding="utf-8"))

    def test_a_new_course_lists_everything_as_new_without_touching_the_disk(self):
        result = moodle.pending_order(self.session, self.root, (5,))
        course = result["cursos"][0]
        self.assertEqual(course["cursos"], [5])
        self.assertEqual([(m["id"], m["estado"]) for m in course["material"]],
                         [(11, "nuevo"), (12, "nuevo"), (13, "nuevo")])
        self.assertEqual(course["material"][0]["carpeta"], "Clases/Semana 01 - Introducción")
        self.assertFalse(self.root.exists(), "por_ordenar solo lee")

    def test_the_first_pull_lands_in_the_chosen_folders_and_stays_linked(self):
        orden = {"11": "Unidad 1 - Fundamentos/Teoría", "12": "Unidad 1 - Fundamentos/Lab 01",
                 "13": "Unidad 1 - Fundamentos"}
        report = self.download(orden=orden)
        unit = self.course / "Unidad 1 - Fundamentos"
        self.assertEqual((unit / "Teoría" / "apuntes tema1.pdf").read_bytes(), b"%PDF apuntes")
        self.assertTrue((unit / "Lab 01" / "codigo" / "main.c").exists())
        self.assertFalse((self.course / "Clases").exists())
        self.assertIn("## Unidad 1 - Fundamentos", (self.course / moodle.LINKS_FILE).read_text(encoding="utf-8"))
        self.assertEqual(report["orden"], {"aplicado": 3})
        self.assertEqual(self.manifest()["orden"]["12"], "Unidad 1 - Fundamentos/Lab 01")
        self.assertEqual(self.manifest()["vistos"], ["11", "12", "13"])
        # Un pull sin orden (la terminal) sigue el plan y no tiene nada nuevo que ordenar.
        again = self.download()
        self.assertEqual(again["cursos"][0]["sin_cambios"], 4)
        self.assertTrue((unit / "Teoría" / "apuntes tema1.pdf").exists())
        self.assertEqual(moodle.pending_order(self.session, self.root, (5,))["cursos"], [])

    def test_repeating_the_same_call_to_continue_is_not_a_refusal(self):
        orden = {"11": "Teoría"}
        self.download(orden=orden)
        self.assertNotIn("ya_descargados", self.download(orden=orden)["orden"])

    def test_a_normal_download_cannot_move_what_is_already_there(self):
        self.download()
        report = self.download(orden={"11": "Otra"})
        self.assertEqual(report["orden"]["ya_descargados"], ["11"])
        self.assertIn("ordenar_material", report["orden"]["nota"])
        self.assertTrue((self.course / "Clases" / "Semana 01 - Introducción" / "apuntes tema1.pdf").exists())
        self.assertFalse((self.course / "Otra").exists())

    def test_old_manifests_count_what_they_downloaded_as_seen(self):
        self.download()
        manifest = self.manifest()
        del manifest["vistos"], manifest["orden"]
        (self.course / moodle.MANIFEST).write_text(json.dumps(manifest))
        self.assertEqual(self.download(orden={"12": "Otra"})["orden"]["ya_descargados"], ["12"])

    def test_reordering_moves_only_untouched_files_and_can_go_back(self):
        self.download()
        week1 = self.course / "Clases" / "Semana 01 - Introducción"
        (week1 / "Laboratorio 1" / "codigo" / "main.c").write_text("lo edité", encoding="utf-8")
        report = self.download(orden={"11": "Unidad 1", "12": "Unidad 1/Lab 01"}, replan=True)
        self.assertEqual(report["orden"], {"aplicado": 2})
        self.assertTrue((self.course / "Unidad 1" / "apuntes tema1.pdf").exists())
        self.assertTrue((self.course / "Unidad 1" / "Lab 01" / "enunciado.pdf").exists())
        self.assertEqual((week1 / "Laboratorio 1" / "codigo" / "main.c").read_text(encoding="utf-8"), "lo edité")
        self.assertFalse((week1 / "apuntes tema1.pdf").exists())
        self.download(orden={"11": ""}, replan=True)
        self.assertTrue((week1 / "apuntes tema1.pdf").exists())
        self.assertNotIn("11", self.manifest()["orden"])

    def test_new_material_without_a_folder_is_reported(self):
        report = self.download(orden={"11": "Teoría"})
        self.assertEqual(report["cursos"][0]["sin_ordenar"], 2)
        self.assertIn("sin ordenar: 2", (self.root / "2026-1" / moodle.NEWS_FILE).read_text(encoding="utf-8"))

    def test_a_course_never_ordered_comes_whole_until_it_has_a_plan(self):
        self.download()
        course = moodle.pending_order(self.session, self.root, (5,))["cursos"][0]
        self.assertTrue(course["sin_plan"])
        self.assertEqual([m["estado"] for m in course["material"]], ["por reglas"] * 3)
        self.download(orden={"11": "Teoría"}, replan=True)
        self.assertEqual(moodle.pending_order(self.session, self.root, (5,))["cursos"], [])

    def test_without_sections_the_name_decides_the_folder(self):
        cases = {"Rúbrica del Laboratorio N° 4.xlsx": ("Laboratorios", "Laboratorio 04"),
                 "Laboratorio07_PROG3_2026-2.zip": ("Laboratorios", "Laboratorio 07"),
                 "spotipucp_solution_LAB05.zip": ("Laboratorios", "Laboratorio 05"),
                 "1INF30 - Laboratorio 00 - 2026 - 2.pdf": ("Laboratorios", "Laboratorio 00"),
                 "1INF30_EXA_PAR_20262.zip": ("Evaluaciones",),
                 "Sesión 05 - Librerías.pdf": ("Clases",),
                 "Codigo Fuente - Clase 18-08-26.zip": ("Clases",),
                 "Colaboración 2 en equipo": ("General",),
                 "Horarios, Lineamientos y Cronograma": ("General",)}
        for name, place in cases.items():
            self.assertEqual(moodle.rule_place({"seccion": "", "nombre": name}), place, name)
        self.assertEqual(moodle.rule_place({"seccion": "Semana 1", "nombre": "Lab 3"}), ("Clases", "Semana 01"))

    def test_folders_from_the_model_cannot_escape_or_hide(self):
        for bad in ("../fuera", "..", "a\\..\\..\\b", ".oculto/x", "a/b/c/d/e", "", 7, moodle.MANIFEST):
            with self.assertRaises(moodle.MoodleError, msg=repr(bad)):
                moodle.order_map({"11": bad})
        with self.assertRaises(moodle.MoodleError):
            moodle.order_map({"../11": "x"})
        self.assertEqual(moodle.order_map({"11": " Unidad 1 : Redes // Lab? "}), {"11": "Unidad 1 - Redes/Lab"})
        self.assertEqual(moodle.order_map({"11": ""}, replan=True), {"11": ""})
        with self.assertRaises(moodle.MoodleError):
            self.download(orden={"11": "../../fuera"})
        self.assertFalse(self.root.exists(), "un orden inválido no descarga nada")


def make_zip(entries, links=()):
    """Un zip en memoria: {ruta: contenido}; links son enlaces simbólicos."""
    import zipfile
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
        for name in links:
            info = zipfile.ZipInfo(name)
            info.external_attr = (0o120777 << 16)
            archive.writestr(info, "/etc/passwd")
    return buffer.getvalue()


class UnzipTests(unittest.TestCase):
    """Con unzip, los zips llegan como carpetas listas para usar."""

    PROJECT = {"proyecto/src/Main.java": "class Main {}", "proyecto/.mvn/wrapper.properties": "x=1",
               "proyecto/README.md": "# Lab", "__MACOSX/proyecto/._Main.java": "basura"}

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "Universidad"
        self.lab = self.root / "2026-1" / "INF238-Redes de Computadoras" / "Clases" / "Semana 01 - Introducción" \
            / "Laboratorio 1"
        self.server = FakeMoodle()
        self.serve(self.PROJECT)
        self.session = moodle.Session(BASE + "/", {"MoodleSession": "secreta"}, opener=self.server)

    def tearDown(self):
        self.temp.cleanup()

    def serve(self, entries, revision=3, links=()):
        path = f"/pluginfile.php/10/mod_folder/content/{revision}/codigo.zip"
        self.server.folder = f'<div class="foldertree"><a href="{BASE}{path}">codigo.zip</a></div>'
        self.server.files[path] = make_zip(entries, links)

    def download(self, **kwargs):
        return moodle.download(self.session, self.root, (5,), unzip=True, **kwargs)

    def test_a_zip_becomes_a_ready_folder(self):
        report = self.download()
        folder = self.lab / "codigo"
        self.assertEqual((folder / "src" / "Main.java").read_text(encoding="utf-8"), "class Main {}")
        self.assertTrue((folder / ".mvn" / "wrapper.properties").exists(), "los .mvn y .idea se conservan")
        self.assertFalse((folder / "__MACOSX").exists())
        self.assertFalse((self.lab / "codigo.zip").exists())
        self.assertIn("descomprimido: codigo.zip", report["cursos"][0]["cambios"])
        again = self.download()
        self.assertEqual(again["cursos"][0]["sin_cambios"], 2)   # el PDF y el zip
        self.assertEqual(again["cursos"][0]["errores"], [])

    def test_without_the_setting_the_zip_stays(self):
        moodle.download(self.session, self.root, (5,))
        self.assertTrue((self.lab / "codigo.zip").is_file())

    def test_an_untouched_folder_takes_the_new_version(self):
        self.download()
        self.serve({"proyecto/src/Main.java": "class Main { int v2; }"}, revision=4)
        self.download()
        self.assertEqual((self.lab / "codigo" / "src" / "Main.java").read_text(encoding="utf-8"), "class Main { int v2; }")
        self.assertFalse((self.lab / "codigo" / "README.md").exists())

    def test_an_edited_folder_is_kept_and_the_update_arrives_beside_it(self):
        self.download()
        (self.lab / "codigo" / "src" / "Main.java").write_text("mi solución", encoding="utf-8")
        self.serve({"proyecto/src/Main.java": "v2"}, revision=4)
        self.download()
        self.assertEqual((self.lab / "codigo" / "src" / "Main.java").read_text(encoding="utf-8"), "mi solución")
        self.assertEqual((self.lab / "codigo (actualizado)" / "src" / "Main.java").read_text(encoding="utf-8"), "v2")

    def test_a_folder_unzipped_by_hand_is_reused(self):
        moodle.download(self.session, self.root, (5,))
        for name, data in self.PROJECT.items():
            if not name.startswith("__MACOSX"):
                target = self.lab / "codigo" / name.removeprefix("proyecto/")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(data, encoding="utf-8")
        (self.lab / "codigo" / "target.class").write_text("mío", encoding="utf-8")
        self.download()
        self.assertFalse((self.lab / "codigo.zip").exists())
        self.assertFalse((self.lab / "codigo (Moodle)").exists())
        self.serve({"proyecto/src/Main.java": "v2"}, revision=4)
        self.download()
        self.assertEqual((self.lab / "codigo" / "target.class").read_text(encoding="utf-8"), "mío", "lo adoptado nunca se borra")
        self.assertTrue((self.lab / "codigo (actualizado)").is_dir())

    def test_a_planned_folder_moves_with_its_unzipped_content(self):
        self.download()
        self.download(orden={"12": "Laboratorios/Lab 01"}, replan=True)
        course = self.root / "2026-1" / "INF238-Redes de Computadoras"
        self.assertTrue((course / "Laboratorios" / "Lab 01" / "codigo" / "src" / "Main.java").exists())
        self.assertFalse(self.lab.exists())

    def test_hostile_zips_cannot_escape_or_link(self):
        self.serve({"../../fuera.txt": "x"})
        report = self.download()
        self.assertIn("no se pudo descomprimir", report["cursos"][0]["errores"][0])
        self.assertTrue((self.lab / "codigo.zip").is_file(), "si falla, el zip se queda")
        self.assertFalse(list(Path(self.temp.name).rglob("fuera.txt")))
        self.serve({"a/ok.txt": "bien"}, revision=4, links=["a/enlace"])
        self.download()
        self.assertTrue((self.lab / "codigo" / "ok.txt").exists())
        self.assertFalse((self.lab / "codigo" / "enlace").exists())

    def test_each_course_gets_an_obsidian_note_with_working_links(self):
        import re as regex
        self.download()
        course = self.root / "2026-1" / "INF238-Redes de Computadoras"
        note = (course / "INF238-Redes de Computadoras.md").read_text(encoding="utf-8")
        self.assertTrue(note.startswith("---\n" + moodle.INDEX_MARK))
        self.assertIn("## Lo último", note)
        self.assertIn("## Clases", note)
        self.assertIn("### Semana 01 - Introducción", note)
        self.assertIn("(carpeta)", note)
        self.assertIn("https://videos.example.com/watch?v=clase1", note)
        targets = [urllib.parse.unquote(t) for t in regex.findall(r"\]\(([^)]+)\)", note) if "://" not in t]
        self.assertTrue(targets)
        for target in targets:
            self.assertTrue((course / target).exists(), target)
        (course / "INF238-Redes de Computadoras.md").write_text("# Mis apuntes del curso", encoding="utf-8")
        self.download()
        self.assertEqual((course / "INF238-Redes de Computadoras.md").read_text(encoding="utf-8"), "# Mis apuntes del curso")

    def test_windows_zips_keep_their_accents(self):
        import zipfile
        info = zipfile.ZipInfo("Lección.txt".encode().decode("cp437"))
        self.assertEqual(moodle.zip_name(info), "Lección.txt")


class GitMoodleTests(unittest.TestCase):
    """«git moodle pull»: dentro de un curso, solo ese curso."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "Universidad"
        self.server = FakeMoodle()
        self.session = moodle.Session(BASE, {"MoodleSession": "s"}, opener=self.server)
        self.course = self.root / "2026-1" / "INF238-Redes de Computadoras"

    def tearDown(self):
        self.temp.cleanup()

    def run_git(self, argv, here):
        from torvis import git_moodle
        said = []
        with patch.object(git_moodle, "settings", return_value=(BASE, str(self.root), False)), \
                patch.object(moodle, "stored_session", return_value=self.session), \
                patch.object(git_moodle, "say", said.append):
            git_moodle.main(argv, here=here)
        return said

    def test_inside_a_course_only_that_course_is_pulled(self):
        moodle.download(self.session, self.root)
        (self.root / "2026-1" / "Programación Avanzada").mkdir(exist_ok=True)
        self.assertEqual(moodle.courses_here(self.session, self.root, self.course / "Clases"), [5, 6])
        self.assertEqual(moodle.courses_here(self.session, self.root, self.root), [])
        self.assertEqual(moodle.courses_here(self.session, self.root, Path(self.temp.name)), [])
        said = self.run_git(["pull"], here=self.course)
        self.assertEqual(said[0], "Actualizando este curso…")
        self.assertEqual(len([line for line in said if line.startswith("  ")]), 1)

    def test_outside_a_course_everything_is_pulled(self):
        said = self.run_git(["pull"], here=self.root)
        self.assertTrue(said[0].startswith("Actualizando " + str(self.root)))
        self.assertTrue((self.course / "Clases" / "Semana 01 - Introducción" / "apuntes tema1.pdf").exists())

    def test_torvis_md_reaches_the_same_commands(self):
        from torvis import cli, git_moodle
        with patch.object(git_moodle, "main") as md, patch.object(cli, "run") as run:
            self.assertEqual(cli.main(["md", "pull"]), 0)
            cli.main(["moodle", "status"])
        self.assertEqual(md.call_args_list[0].args[0], ["pull"])
        self.assertEqual(md.call_args_list[0].kwargs["prog"], "torvis md")
        self.assertEqual(md.call_args_list[1].kwargs["prog"], "torvis moodle")
        run.assert_not_called()

    def test_log_shows_the_latest_news_of_the_cycle(self):
        self.run_git(["pull"], here=self.root)
        said = self.run_git(["log", "-n", "1"], here=self.course)
        self.assertIn("INF238-Redes de Computadoras", said[0])


class MoodlePolicyTests(unittest.TestCase):
    def test_reading_is_automatic_downloading_is_not(self):
        self.assertTrue(policy.automatic("mcp__torvis-moodle__listar_cursos", {}))
        self.assertTrue(policy.automatic("mcp__torvis-moodle__proximas_entregas", {"dias": 7}))
        self.assertTrue(policy.automatic("mcp__torvis-moodle__listar_material", {"curso": 5}))
        tool = "mcp__torvis-moodle__descargar_material"
        self.assertIn(tool, policy.ALLOWED)
        self.assertNotIn(tool, policy.CONNECTOR_AUTO)
        self.assertFalse(policy.automatic(tool, {"cursos": [5]}))
        self.assertTrue(policy.automatic("mcp__torvis-moodle__por_ordenar", {"cursos": [5]}))

    def test_reordering_asks_unless_unattended_moodle_is_on(self):
        tool = "mcp__torvis-moodle__ordenar_material"
        self.assertIn(tool, policy.CONNECTOR_CONFIRM)
        self.assertNotIn(tool, policy.CONNECTOR_AUTO)
        self.assertFalse(policy.automatic(tool, {"orden": {"11": "x"}}))
        self.assertEqual(policy.opted_in(tool), {tool})
        title, detail = policy.describe(tool, {"orden": {"11": "Unidad 1", "12": "Unidad 1/Lab"}})
        self.assertEqual(title, "Ordenar el material de Moodle")
        self.assertIn("2 elementos en 2 carpetas", detail)
        self.assertIn("1 elemento nuevo", policy.describe("mcp__torvis-moodle__descargar_material",
                                                           {"orden": {"11": "x"}})[1])

    def test_the_panel_describes_the_download(self):
        self.assertEqual(policy.describe("mcp__torvis-moodle__descargar_material", {})[1],
                         "Todos tus cursos en curso. Solo lo nuevo, sin tocar tus archivos")
        self.assertIn("2 cursos: 5, 6", policy.describe("mcp__torvis-moodle__descargar_material",
                                                        {"cursos": [5, 6]})[1])

    def test_manual_mode_asks_before_downloading(self):
        with tempfile.TemporaryDirectory() as directory:
            hook = subprocess.Popen([sys.executable, "-m", "torvis.hook", directory, "manual"],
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


    def test_auto_mode_leaves_the_download_to_the_engine(self):
        """En modo auto Torvis no pregunta: decide el modo auto del motor."""
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, "-m", "torvis.hook", directory, "auto"],
                                    input=json.dumps({"hook_event_name": "PreToolUse",
                                                      "tool_name": "mcp__torvis-moodle__descargar_material",
                                                      "tool_input": {"cursos": [5]}}),
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(json.loads(result.stdout), {})
            self.assertFalse(list(Path(directory).glob("*.request")))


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

    def test_with_the_setting_reordering_does_not_ask_either(self):
        root = Path(tempfile.mkdtemp())
        with patch("torvis.agent.moodle_available", return_value=True):
            agent = Agent("claude", root, root / "s", moodle_url=BASE, moodle_auto=True)
        launched = []

        def capture(command, **kwargs):
            launched.append(command)
            raise OSError("sin motor en las pruebas")
        with patch("torvis.motores.claude.subprocess.Popen", side_effect=capture), \
                patch("torvis.motores.claude.subprocess.run", side_effect=capture):
            try:
                agent.run("hola", lambda *a: False, progress=lambda *a: None)
            except Exception:
                pass
        settings = json.dumps(launched)
        self.assertIn("mcp__torvis-moodle__ordenar_material", settings)
        self.TOOL = "mcp__torvis-moodle__ordenar_material"
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(self.hook(directory, ",".join(sorted(policy.CONNECTOR_OPT_IN))), "allow")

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
        self.assertIn("proximas_entregas", agent.system_prompt())
        self.assertIn("por_ordenar", agent.system_prompt())
        self.assertNotIn("{mail}", agent.system_prompt())
        with patch("torvis.agent.moodle_available", return_value=True):
            both = Agent("claude", self.root, self.root / "s4", moodle_url=BASE, catalog=["google"])
        self.assertIn("revisa también con search_gmail_messages", both.system_prompt())

    def test_without_an_address_there_is_no_connector(self):
        agent = Agent("claude", self.root, self.root / "s")
        self.assertNotIn("torvis-moodle", json.loads(agent.mcp_config())["mcpServers"])
        self.assertNotIn("descargar_material", agent.system_prompt())

    def test_the_address_must_be_https(self):
        path = self.root / "config.toml"
        path.write_text('[moodle]\nurl = "http://aula.example.edu"\n', encoding="utf-8")
        with self.assertRaises(config.ConfigError):
            config.resolve(path, {})
        path.write_text('[moodle]\nurl = "https://aula.example.edu/moodle"\nfolder = "~/Aula"\n', encoding="utf-8")
        values = config.resolve(path, {})[0]
        self.assertEqual((values["moodle_url"], values["moodle_folder"]), ("https://aula.example.edu/moodle", "~/Aula"))

    def test_tool_errors_say_when_to_log_in(self):
        from torvis import moodle_mcp
        self.assertTrue(moodle_mcp.failure(moodle.LoginNeeded("x"))["iniciar_sesion"])
        self.assertFalse(moodle_mcp.failure(moodle.MoodleError("x"))["iniciar_sesion"])


if __name__ == "__main__":
    unittest.main()
