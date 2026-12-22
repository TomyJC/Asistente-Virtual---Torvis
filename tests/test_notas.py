"""Excel de notas: calificaciones de Moodle, sistema de evaluación y simulación."""
import csv
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from torvis import notas

PAGE = """
<table class="user-grade"><tbody>
<tr><th class="column-itemname">Tarea Laboratorio 1 - Entrega</th><td>-</td><td>18,00</td><td>0–20</td></tr>
<tr><th class="column-itemname">Tarea Laboratorio 2 - Entrega</th><td>-</td><td>-</td><td>0–20</td><td></td></tr>
<tr><th class="column-itemname">Cuestionario Evaluación Continua 1</th><td>-</td><td>2,50 Acciones</td><td>0–5</td></tr>
<tr><td>1.a</td><td>Una operación</td><td>4</td><td>4</td></tr>
<tr><th class="column-itemname">Tarea Preguntas de la clase 2</th><td>-</td><td>1,00</td><td>0–3</td></tr>
<tr><th class="column-itemname">Tarea Preguntas de la clase 3</th><td>-</td><td>2,00</td><td>0–3</td></tr>
<tr><th class="column-itemname">Tarea Examen Parcial</th><td>-</td><td>14,00</td><td>0–20</td></tr>
</tbody></table>
"""

CONFIG = """
aprobatoria = 10.5

[[curso]]
codigo = "1INF99"
nombre = "Curso de Prueba"
formula = "(3*Pb + 1*Ac + 3*Ex1 + 3*Ex2) / 10"

  [[curso.parte]]
  clave = "Pb"
  nombre = "Laboratorios"
  calculo = "promedio"
  cantidad = 3
  items = ['^Laboratorio \\d+']

  [[curso.parte]]
  clave = "Ac"
  calculo = "suma"
  tope = 20
  items = ['^Preguntas']

  [[curso.parte]]
  clave = "Ex1"
  items = ['^Examen Parcial']

  [[curso.parte]]
  clave = "Ex2"
  nombre = "Examen final"
  items = ['^Examen Final']

[[curso]]
codigo = "1INF98"
nombre = "Sin Fórmula"
"""


class GradesTests(unittest.TestCase):
    def test_only_real_grades_are_read(self):
        items = notas.parse_grades(PAGE)
        self.assertEqual([i["nombre"] for i in items][:3],
                         ["Laboratorio 1 - Entrega", "Laboratorio 2 - Entrega", "Evaluación Continua 1"])
        self.assertEqual([i["nota"] for i in items][:3], [18.0, None, 2.5])
        self.assertEqual(items[2]["max"], 5.0)
        self.assertNotIn("1.a", [i["nombre"] for i in items], "las rúbricas no son calificaciones")

    def test_rows_are_scaled_and_completed_up_to_the_planned_count(self):
        items = notas.parse_grades(PAGE)
        rows = notas.rows_for({"clave": "Ec", "calculo": "promedio", "cantidad": 3, "items": ["^Evaluación"]},
                              items)
        self.assertEqual([(r["nombre"], r["nota"], r["clave"]) for r in rows],
                         [("Evaluación Continua 1", 10.0, "Ec#1"), ("Ec 2", None, "Ec#2"), ("Ec 3", None, "Ec#3")])
        raw = notas.rows_for({"clave": "Ac", "calculo": "suma", "items": ["^Preguntas"]}, items)
        self.assertEqual([(r["nota"], r["max"]) for r in raw], [(1.0, 3.0), (2.0, 3.0)])


class ConfigTests(unittest.TestCase):
    def write(self, text):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / notas.CONFIG
        path.write_text(text, encoding="utf-8")
        return path

    def test_a_valid_system_is_loaded(self):
        config = notas.load_config(self.write(CONFIG))
        self.assertEqual(config["aprobatoria"], 10.5)
        self.assertEqual([c["codigo"] for c in config["cursos"]], ["1INF99", "1INF98"])

    def test_mistakes_are_explained(self):
        cases = {
            'formula = "(3Pb + 1*Ex1)/4"': "con * entre peso y parte",
            'formula = "(3*Pb + 1*Zz)/4"': "Zz",
            'formula = "__import__(1)"': "solo admite",
        }
        for formula, message in cases.items():
            text = (f'[[curso]]\ncodigo = "X"\nnombre = "X"\n{formula}\n'
                    '  [[curso.parte]]\n  clave = "Pb"\n  [[curso.parte]]\n  clave = "Ex1"\n')
            with self.assertRaises(notas.NotesError) as error:
                notas.load_config(self.write(text))
            self.assertIn(message, str(error.exception))

    def test_formulas_point_at_cells(self):
        self.assertEqual(notas.excel_formula("(3*Pb + 2,5*Ex1)/10", {"Pb": "G5", "Ex1": "G9"}),
                         "(3*G5 + 2.5*G9)/10")


class WorkbookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)
        self.config = notas.load_config(Path(self._config()))
        self.path = self.dir / "Notas 2026-1.xlsx"
        self.grades = {"1INF99": notas.parse_grades(PAGE)}

    def tearDown(self):
        self.temp.cleanup()

    def _config(self):
        path = Path(tempfile.mkdtemp()) / notas.CONFIG
        path.write_text(CONFIG, encoding="utf-8")
        return path

    def sheet(self):
        from openpyxl import load_workbook
        return load_workbook(self.path)["1INF99 Curso de Prueba"]

    def test_simulations_survive_an_update(self):
        notas.build(self.path, self.config, self.grades)
        from openpyxl import load_workbook
        book = load_workbook(self.path)
        sheet = book["1INF99 Curso de Prueba"]
        row = next(r for r in range(4, 40) if sheet[f"F{r}"].value == "Ex1#1")
        sheet[f"D{row}"] = 16
        book.create_sheet("Mis cuentas")["A1"] = "mío"
        book.save(self.path)
        notas.build(self.path, self.config, self.grades)
        book = load_workbook(self.path)
        self.assertEqual(book["1INF99 Curso de Prueba"][f"D{row}"].value, 16)
        self.assertEqual(book["Mis cuentas"]["A1"].value, "mío", "las hojas del usuario se quedan")
        self.assertEqual(book.sheetnames[0], "Resumen")

    def test_moodle_fills_its_column_and_pending_rows_stay_empty(self):
        notas.build(self.path, self.config, self.grades)
        sheet = self.sheet()
        values = {sheet[f"F{r}"].value: sheet[f"C{r}"].value for r in range(4, 40) if sheet[f"F{r}"].value}
        self.assertEqual(values["Pb#1"], 18.0)
        self.assertIsNone(values["Pb#3"])
        self.assertEqual(values["Ex1#1"], 14.0)
        self.assertIn('IF(C', sheet["E4"].value, "sin nota la fila queda vacía, no en 0")

    def test_an_open_workbook_is_not_touched(self):
        notas.build(self.path, self.config, self.grades)
        self.path.with_name(f".~lock.{self.path.name}#").write_text("x", encoding="utf-8")
        with self.assertRaises(notas.NotesError) as error:
            notas.build(self.path, self.config, self.grades)
        self.assertEqual(str(error.exception), notas.LOCKED)

    @unittest.skipUnless(shutil.which("soffice"), "LibreOffice no está instalado")
    def test_the_numbers_are_right_once_calculated(self):
        notas.build(self.path, self.config, self.grades)
        subprocess.run(["soffice", "--headless", "--convert-to",
                        "csv:Text - txt - csv (StarCalc):59,34,76,1,,0,false,true,false,false,false,-1",
                        "--outdir", str(self.dir), str(self.path)], capture_output=True, timeout=120)
        with (self.dir / "Notas 2026-1-Resumen.csv").open() as file:
            rows = list(csv.reader(file, delimiter=";"))
        course = next(r for r in rows if r[0].startswith("1INF99"))
        # Pb = 18 (lo pendiente no cuenta) · Ac = 3 · Ex1 = 14 · Ex2 pendiente.
        # Mínima: (3·(18+0+0)/3 + 3 + 3·14 + 0)/10 = 6,3; máxima: (3·(18+20+20)/3 + 3 + 42 + 60)/10 = 16,3.
        self.assertAlmostEqual(float(course[1]), 6.3, places=2)
        self.assertAlmostEqual(float(course[2]), 16.3, places=2)
        self.assertAlmostEqual(float(course[3]), 8.4, places=2)
        self.assertEqual(course[4], "Depende de lo que falta")
        self.assertEqual(next(r for r in rows if r[0].startswith("1INF98"))[4], "Sin fórmula")


if __name__ == "__main__":
    unittest.main()
