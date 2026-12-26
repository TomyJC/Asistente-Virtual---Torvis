"""Google Calendar en la agenda: conversión, lectura, caché y repetidos."""
import json
import tempfile
import time
import types
import unittest
from datetime import datetime
from pathlib import Path

from torvis import agenda
from torvis import google_calendario as gcal


class Reply:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status

    def json(self):
        return self.data

    def raise_for_status(self):
        if self.status_code != 200:
            raise RuntimeError(self.status_code)


class FakeHttp:
    """La API de Calendar con dos calendarios visibles, uno oculto y uno que ya no se puede leer."""

    def __init__(self):
        self.asked = []

    def get(self, url, params=None, timeout=None):
        self.asked.append((url, params))
        if url.endswith("/calendarList"):
            return Reply({"items": [{"id": "ana@x.org"}, {"id": "festivos#es@group"},
                                    {"id": "oculto", "hidden": True}, {"id": "roto"}]})
        if "/roto/" in url:
            return Reply({}, 403)
        if "festivos" in url:
            return Reply({"items": [{"summary": "Inmaculada Concepción", "start": {"date": "2026-12-08"}}]})
        return Reply({"items": [
            {"summary": "Examen de Programación 3", "location": "Aulas V205",
             "start": {"dateTime": "2026-12-04T15:00:00-05:00"}, "end": {"dateTime": "2026-12-04T18:00:00-05:00"}},
            {"summary": "Cancelado", "status": "cancelled", "start": {"dateTime": "2026-12-05T10:00:00-05:00"}},
        ]})


class ConversionTests(unittest.TestCase):
    def test_a_timed_event_becomes_local_time(self):
        event = gcal.to_event({"summary": "Examen de Redes", "start": {"dateTime": "2026-12-11T20:00:00Z"}})
        expected = datetime.fromisoformat("2026-12-11T20:00:00+00:00").astimezone().replace(tzinfo=None)
        self.assertEqual(event["inicio"], expected)
        self.assertEqual((event["tipo"], event["curso"]), ("examen", "Redes"))

    def test_all_day_cancelled_and_empty_events(self):
        day = gcal.to_event({"summary": "Feriado", "start": {"date": "2026-12-08"}})
        self.assertTrue(day["todo_el_dia"])
        self.assertIsNone(gcal.to_event({"summary": "x", "status": "cancelled", "start": {"date": "2026-12-08"}}))
        self.assertIsNone(gcal.to_event({"start": {"date": "2026-12-08"}}))
        self.assertIsNone(gcal.to_event({"summary": "x", "start": {"dateTime": "no es una fecha"}}))
        self.assertIsNone(gcal.to_event("basura"))

    def test_tasks_and_deliveries_count_as_important(self):
        task = gcal.to_event({"summary": "Tarea: Tarea Académica", "start": {"dateTime": "2026-11-28T23:58:00-05:00"}})
        self.assertTrue(task["importante"])
        self.assertFalse(gcal.to_event({"summary": "Inglés", "start": {"date": "2026-12-01"}})["importante"])


class FetchTests(unittest.TestCase):
    def test_visible_calendars_are_read_and_broken_ones_skipped(self):
        http, saved = FakeHttp(), []
        session = {"token": "t", "refresh_token": "r", "client_id": "c", "client_secret": "s",
                   "token_uri": "https://oauth2.googleapis.com/token"}
        events = gcal.fetch(session, datetime(2026, 11, 28), datetime(2026, 12, 13), http=http, save=saved.append)
        self.assertEqual(sorted(e["curso"] for e in events), ["Inmaculada Concepción", "Programación 3"])
        urls = [url for url, _ in http.asked]
        self.assertFalse(any("oculto" in url for url in urls))
        params = next(p for url, p in http.asked if "ana%40x.org" in url)
        self.assertEqual(params["singleEvents"], "true")   # las repeticiones, como eventos sueltos
        self.assertEqual(saved, [], "sin token renovado no se escribe el llavero")


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
        self.event = gcal.to_event({"summary": "Examen de Redes", "start": {"dateTime": "2026-12-11T15:00:00-05:00"}})

    def test_a_stale_cache_is_refreshed_and_kept_on_failure(self):
        calls = []

        def fetcher(session, start, end):
            calls.append(session)
            return [self.event]
        events = gcal.cached(self.dir, lambda: {"token": "t"}, wait=5, fetcher=fetcher)
        self.assertEqual([e["curso"] for e in events], ["Redes"])
        saved = json.loads((self.dir / gcal.CACHE).read_text("utf-8"))
        self.assertEqual(len(saved["eventos"]), 1)
        # Fresca: no se vuelve a pedir.
        gcal.cached(self.dir, lambda: {"token": "t"}, wait=5, fetcher=fetcher)
        self.assertEqual(len(calls), 1)
        # Vieja y Google falla: se sigue con lo guardado.
        events = gcal.cached(self.dir, lambda: {"token": "t"}, now=time.time() + 3600, wait=5,
                             fetcher=lambda *a: 1 / 0)
        self.assertEqual([e["curso"] for e in events], ["Redes"])

    def test_without_a_session_nothing_is_asked(self):
        calls = []
        self.assertEqual(gcal.cached(self.dir, lambda: None, wait=5, fetcher=lambda *a: calls.append(a)), [])
        self.assertEqual(calls, [])

    def test_disconnecting_leaves_no_calendar_behind(self):
        """Ni aunque Google contestara justo después de desconectar."""
        gcal.cached(self.dir, lambda: {"token": "t"}, wait=5, fetcher=lambda *a: [self.event])
        gcal.forget(self.dir)
        gcal.forget(self.dir)       # sin nada que borrar tampoco falla
        sessions = [{"token": "t"}, None]
        gcal.cached(self.dir, lambda: sessions.pop(0), wait=5, fetcher=lambda *a: [self.event])
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_a_damaged_cache_is_ignored(self):
        (self.dir / gcal.CACHE).write_text("no es json", encoding="utf-8")
        self.assertEqual(gcal.load_cache(self.dir), [])


class MergeTests(unittest.TestCase):
    def test_the_same_exam_in_two_calendars_is_not_repeated(self):
        start = {"dateTime": datetime(2026, 12, 4, 15).astimezone().isoformat()}
        copies = [gcal.to_event({"summary": title, "start": start}) for title in
                  ("Examen de Programación 3", "EXAMEN DE PROGRAMACION 3 (2026-2, 1INF30)")]
        self.assertEqual(len(agenda.combined(None, copies)), 1)

    def test_two_months_are_asked(self):
        asked = []
        with tempfile.TemporaryDirectory() as state:
            gcal.cached(state, lambda: {"token": "t"}, wait=5, fetcher=lambda s, a, b: asked.append((b - a).days) or [])
        self.assertEqual(asked, [61])

    def test_google_reaches_the_prompt_section(self):
        google = gcal.to_event({"summary": "Examen de Redes",
                                "start": {"dateTime": datetime(2026, 12, 1, 15).astimezone().isoformat()}})
        text = agenda.section(today=datetime(2026, 12, 1).date(), calendar=[google])
        self.assertIn("EXAMEN de Redes", text)


class AgentGoogleTests(unittest.TestCase):
    def test_only_with_the_google_package(self):
        from torvis.agent import Agent
        with tempfile.TemporaryDirectory() as root:
            agent = Agent("claude", root, Path(root) / "estado", recall=False)
            self.assertEqual(agent.google_events(), [])
            agent.catalog = {"google": types.SimpleNamespace()}
            self.assertIn("torvis-agenda", json.loads(agent.mcp_config())["mcpServers"])


if __name__ == "__main__":
    unittest.main()
