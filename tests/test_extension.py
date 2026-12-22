"""pagina.js en un navegador de verdad, si está el de Playwright."""
import unittest
from pathlib import Path

from torvis import navegador

try:
    from playwright.sync_api import Error, sync_playwright
except ImportError:
    sync_playwright = None

GAP = '<input type="text" size="10" spellcheck="false" autocomplete="new-password" aria-label="Write your answer">'


@unittest.skipUnless(sync_playwright, "Requiere Playwright")
class SecretTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        try:
            browser = cls.playwright.chromium.launch()
        except Error:
            raise unittest.SkipTest("Requiere el Chromium de Playwright") from None
        cls.addClassCleanup(browser.close)
        cls.page = browser.new_page()

    def load(self, html):
        self.page.set_content(html)
        self.page.evaluate("delete globalThis.torvisPagina")
        self.page.evaluate((Path(navegador.source()) / "pagina.js").read_text(encoding="utf-8"))
        return self.page.evaluate("JSON.stringify(torvisPagina.leer({}))")

    def test_an_exercise_gap_can_be_filled(self):
        for html in (GAP, GAP + GAP, f"<form>{GAP}</form><form><input type=password></form>"):
            self.assertIn("campo «Write your answer»", self.load(html), html)

    def test_the_gap_is_really_written(self):
        self.load(GAP)
        done = self.page.evaluate("""async () => {
            const read = torvisPagina.leer({});
            const ref = JSON.stringify(read).match(/\\[\\[e(\\d+) campo/)[1];
            for (const key of [ref, Number(ref), "e" + ref]) {
                const out = await torvisPagina.rellenar({ documento: read.documento, ref: key, valor: "actors" });
                if (out) return out;
            }
        }""")
        self.assertEqual(done["valor"], "actors")
        self.assertEqual(self.page.evaluate("document.querySelector('input').value"), "actors")

    def test_passwords_are_still_private(self):
        for html in ('<input type="password" aria-label="Hueco">',
                     '<input type="text" autocomplete="new-password" name="password">',
                     '<label>Nueva clave <input type="text" autocomplete="new-password"></label>',
                     '<input type="text" autocomplete="new-password" placeholder="Create a password">',
                     f'<form><input type="password">{GAP}</form>', f'<form><input type="email">{GAP}</form>',
                     f'<form><input autocomplete="username">{GAP}</form>',
                     '<input type="text" autocomplete="current-password">',
                     '<input type="text" autocomplete="one-time-code">',
                     '<input type="text" autocomplete="cc-number">'):
            read = self.load(html)
            self.assertIn("campo privado", read, html)


if __name__ == "__main__":
    unittest.main()
