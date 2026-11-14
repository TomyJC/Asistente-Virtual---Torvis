"""buscar_historial: encontrar lo que se habló en otra conversación u otro día."""
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from torvis import history, policy
from torvis.agent import Agent

NOW = datetime(2026, 11, 14, 15, 0).timestamp()


def entry(text, answer, hours_ago):
    return {"time": NOW - hours_ago * 3600, "you": text, "torvis": answer, "ok": True}


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.entries = [
            entry("¿Qué es la fragmentación externa?", "Hay memoria libre en total pero no contigua.", 2),
            entry("Pon una canción alegre", "Puse «Happy».", 1.5),
            entry("Revisa la tabla de particiones", "La fila E está mal: va en P1.", 1),
            entry("Lo de redes del lunes", "Vimos subnetting.", 24 * 10),
        ]

    def test_accents_and_word_forms_do_not_matter(self):
        found = history.search(self.entries, "fragmentacion", now=NOW)
        self.assertEqual([f["usuario"] for f in found], ["¿Qué es la fragmentación externa?"])
        found = history.search(self.entries, "partición", now=NOW)
        self.assertIn("fila E", found[0]["torvis"])

    def test_filler_words_alone_do_not_match_everything(self):
        self.assertEqual(history.terms("¿te acuerdas de lo que estábamos haciendo?"), [])
        self.assertEqual(history.terms("lo que estudiamos de sistemas operativos"),
                         ["estudia", "siste", "operati"])

    def test_more_matching_words_rank_first_but_results_are_chronological(self):
        self.entries.append(entry("fragmentación interna en particiones", "Sobra dentro.", 0.5))
        found = history.search(self.entries, "fragmentación particiones", now=NOW)
        self.assertEqual(len(found), 3)
        self.assertEqual([f["fecha"] for f in found], sorted(f["fecha"] for f in found))

    def test_only_the_requested_days_are_searched(self):
        self.assertEqual(history.search(self.entries, "subnetting", days=7, now=NOW), [])
        self.assertEqual(len(history.search(self.entries, "subnetting", days=30, now=NOW)), 1)

    def test_a_given_day_lists_that_day_without_keywords(self):
        found = history.search(self.entries, "", day=date(2026, 11, 4), now=NOW)
        self.assertEqual([f["usuario"] for f in found], ["Lo de redes del lunes"])

    def test_results_have_a_total_budget_and_show_the_relevant_part(self):
        long = "relleno " * 400 + "aquí está la paginación explicada " + "relleno " * 400
        many = [entry(f"orden {n} sobre paginación", long, n) for n in range(30)]
        found = history.search(many, "paginación", now=NOW)
        self.assertLessEqual(len(found), history.SEARCH_RESULTS)
        self.assertLessEqual(sum(len(v) for f in found for v in f.values()), history.SEARCH_BUDGET)
        self.assertIn("paginación explicada", found[0]["torvis"])
        self.assertTrue(found[0]["torvis"].startswith("…"))


class ConnectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_the_connector_is_offered_only_with_history_enabled(self):
        state = self.root / "state"
        servers = json.loads(Agent(self.root / "claude", self.root, state).mcp_config())["mcpServers"]
        self.assertEqual(servers["torvis-historial"]["args"][-1], str(state))
        off = Agent(self.root / "claude", self.root, state, recall=False)
        self.assertNotIn("torvis-historial", json.loads(off.mcp_config())["mcpServers"])
        self.assertNotIn("buscar_historial", off.continuity_prompt(None))

    def test_searching_is_a_read_that_needs_no_approval(self):
        tool = "mcp__torvis-historial__buscar_historial"
        self.assertTrue(policy.automatic(tool, {"consulta": "fragmentación"}))
        self.assertEqual(policy.describe(tool, {"consulta": "fragmentación", "fecha": "ayer"}),
                         ("Buscar en conversaciones pasadas", "«fragmentación» el ayer"))

    def test_the_tool_reads_the_history_file(self):
        from torvis import historial_mcp
        state = self.root / "state"
        state.mkdir()
        log = history.History(state / history.FILENAME)
        log.append("¿Qué es la paginación?", "Divide la memoria en marcos.")
        log.append("¿Y ayer qué vimos?", "Segmentación.", now=(datetime.now() - timedelta(days=1)).timestamp())
        server = historial_mcp.build(state)
        tool = server._tool_manager.get_tool("buscar_historial").fn
        self.assertIn("marcos", json.loads(tool(consulta="paginacion"))["conversaciones"][0]["torvis"])
        self.assertEqual(json.loads(tool(fecha="ayer"))["conversaciones"][0]["torvis"], "Segmentación.")
        self.assertIn("aviso", json.loads(tool(consulta="criptografía")))
        self.assertIn("error", json.loads(tool()))
        self.assertIn("error", json.loads(tool(consulta="¿te acuerdas?")))
        self.assertIn("error", json.loads(tool(consulta="x", dias=500)))


if __name__ == "__main__":
    unittest.main()
