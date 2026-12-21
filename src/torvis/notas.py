"""Excel de notas del ciclo: lo que da Moodle, lo que simula el usuario y la
fórmula de cada curso.

El sistema de evaluación de cada curso vive en un archivo legible, junto al
ciclo («Sistema de evaluación.toml»): la fórmula del sílabo y, para cada parte
(Pb, Ex1…), qué calificaciones de Moodle le corresponden. Lo escribe una vez
Torvis (o el usuario) leyendo el sílabo; a partir de ahí todo es automático:

- read_grades() lee la página estándar de calificaciones de cada curso
  (/grade/report/user/index.php), la misma que ve el usuario.
- build() escribe «Notas <ciclo>.xlsx»: una hoja por curso y un resumen. La
  fórmula es una fórmula de Excel de verdad; la columna «Tu simulación» es del
  usuario y nunca se pisa al actualizar.

Los nombres de las calificaciones vienen de Moodle: son datos, no órdenes.
openpyxl se importa dentro de build(): es parte del extra opcional «moodle».
"""
import html
import re
import tomllib
from pathlib import Path

CONFIG = "Sistema de evaluación.toml"
SHEET_LIMIT = 31          # Excel no admite nombres de hoja más largos
FORMULA = re.compile(r"[A-Za-z][A-Za-z0-9]*|\d+(?:[.,]\d+)?|[-+*/() ]")
HEADERS = ("Parte", "Evaluación", "Moodle", "Tu simulación", "Usada")
CALCULATIONS = {"promedio", "suma", "unica"}
LOCKED = "Excel abierto: ciérralo y vuelve a actualizar las notas."


class NotesError(RuntimeError):
    """No se pudo preparar el Excel. El mensaje se puede decir al usuario."""


# --- Calificaciones de Moodle -------------------------------------------------

_TYPES = re.compile(r"^(Tarea|Cuestionario|Calificación calculada|Cálculo total|Foro|Taller|Lección|"
                    r"Assignment|Quiz|Calculated grade|Course total|Category total)\s+")
_RANGE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*[–-]\s*(\d+(?:[.,]\d+)?)$")


def _number(text):
    text = text.replace("Acciones", "").strip()
    match = re.fullmatch(r"-?\d+(?:[.,]\d+)?", text)
    return float(match.group(0).replace(",", ".")) if match else None


def parse_grades(page):
    """Las calificaciones de la página de un curso: [{nombre, nota, max}]. Solo
    filas con rango («0–20»): así quedan fuera las rúbricas y los comentarios."""
    items = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        cells = [" ".join(html.unescape(re.sub(r"<[^>]+>", " ", c)).split())
                 for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S)]
        if len(cells) < 4:
            continue
        span = _RANGE.match(cells[3])
        if not span:
            continue
        items.append({"nombre": _TYPES.sub("", cells[0]).strip(), "nota": _number(cells[2]),
                      "max": float(span.group(2).replace(",", "."))})
    return items


def read_grades(session, course_ids):
    """Las calificaciones de varias versiones de un curso (teoría y horario), juntas."""
    items = []
    for course in course_ids:
        items += parse_grades(session.page(f"/grade/report/user/index.php?id={course}"))
    return items


# --- Sistema de evaluación ----------------------------------------------------

def load_config(path):
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise NotesError(f"No pude leer «{Path(path).name}»: {exc}") from None
    courses = data.get("curso", [])
    for course in courses:
        if not course.get("codigo") or not course.get("nombre"):
            raise NotesError("Cada curso necesita «codigo» y «nombre».")
        keys = set()
        for part in course.get("parte", []):
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", part.get("clave", "")):
                raise NotesError(f"{course['codigo']}: cada parte necesita una «clave» como Pb o Ex1.")
            if part.get("calculo", "unica") not in CALCULATIONS:
                raise NotesError(f"{course['codigo']}: «calculo» es promedio, suma o unica.")
            keys.add(part["clave"])
        formula = course.get("formula", "")
        if formula:
            if re.search(r"\d\s*[A-Za-z]", formula):
                raise NotesError(f"{course['codigo']}: escribe la fórmula con * entre peso y parte: 3*Pb, no 3Pb.")
            if "".join(FORMULA.findall(formula)) != formula:
                raise NotesError(f"{course['codigo']}: la fórmula solo admite números, claves y + - * / ( ).")
            unknown = {t for t in re.findall(r"[A-Za-z][A-Za-z0-9]*", formula)} - keys
            if unknown:
                raise NotesError(f"{course['codigo']}: la fórmula usa {', '.join(sorted(unknown))} sin definirlas.")
    return {"aprobatoria": float(data.get("aprobatoria", 10.5)), "cursos": courses}


def matching(items, patterns):
    """Las calificaciones cuyo nombre encaja con alguno de los patrones, en el
    orden de Moodle y sin repetir."""
    found, seen = [], set()
    for item in items:
        if item["nombre"] in seen:
            continue
        if any(re.search(p, item["nombre"], re.I) for p in patterns):
            seen.add(item["nombre"])
            found.append(item)
    return found


def rows_for(part, items):
    """Las filas de una parte: una por calificación de Moodle y, hasta llegar a
    «cantidad», filas vacías para lo que aún no tiene nota. La clave de cada
    fila es su posición: así una simulación se conserva cuando la nota llega."""
    found = matching(items, part.get("items", []))
    scale = part.get("escala", 20 if part.get("calculo", "unica") != "suma" else None)
    rows = []
    for item in found:
        value = item["nota"]
        if value is not None and scale and item["max"]:
            value = round(value / item["max"] * scale, 2)
        rows.append({"nombre": item["nombre"], "nota": value, "max": scale or item["max"] or 20})
    total = max(int(part.get("cantidad", 1 if part.get("calculo", "unica") == "unica" else 0)), len(rows))
    default = part.get("nombre", part["clave"])
    for n in range(len(rows), total):
        rows.append({"nombre": default if total == 1 else f"{default} {n + 1}", "nota": None,
                     "max": scale or (rows[-1]["max"] if rows else 20)})
    for n, row in enumerate(rows):
        row["clave"] = f"{part['clave']}#{n + 1}"
    return rows


# --- Excel --------------------------------------------------------------------

def excel_formula(formula, refs):
    """La fórmula del sílabo con la celda de cada parte en lugar de su clave."""
    def swap(match):
        token = match.group(0)
        return refs[token] if token in refs else token.replace(",", ".")
    return re.sub(r"[A-Za-z][A-Za-z0-9]*|\d+,\d+", swap, formula)


def sheet_name(course, taken):
    name = re.sub(r"[\[\]:*?/\\']", " ", f"{course['codigo']} {course['nombre']}")[:SHEET_LIMIT].strip()
    base, n = name, 2
    while name in taken:
        name = f"{base[:SHEET_LIMIT - 3]} {n}"
        n += 1
    return name


def build(path, config, grades, now_text=""):
    """Escribe el Excel. grades: {código: [calificaciones]}. Las simulaciones que
    ya había se conservan por su clave. Devuelve {código: nota proyectada o None}."""
    try:
        from openpyxl import Workbook, load_workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.worksheet.datavalidation import DataValidation
    except ImportError:
        from .service import extra_command
        raise NotesError(f"Falta el extra de Moodle. Instálalo con: {extra_command('moodle')}") from None
    path = Path(path)
    if path.with_name(f".~lock.{path.name}#").exists():
        raise NotesError(LOCKED)
    kept = {}
    if path.exists():
        workbook = load_workbook(path)
        for sheet in workbook.worksheets:
            if sheet["F3"].value != "clave":
                continue
            for row in sheet.iter_rows(min_row=4, values_only=True):
                if len(row) >= 6 and row[5] and row[3] not in (None, ""):
                    kept[(sheet["A1"].value, row[5])] = row[3]
        for sheet in list(workbook.worksheets):
            if sheet.title == "Resumen" or sheet["F3"].value == "clave":
                workbook.remove(sheet)
    else:
        workbook = Workbook()
        workbook.remove(workbook.active)

    bold = Font(bold=True)
    title = Font(bold=True, size=14)
    muted = Font(italic=True, color="666666")
    mine = PatternFill("solid", fgColor="FFF4C2")
    head = PatternFill("solid", fgColor="D9EEF0")
    passing = config["aprobatoria"]
    summary = workbook.create_sheet("Resumen", 0)
    summary.append(["Notas del ciclo"])
    summary["A1"].font = title
    summary.append([f"Apruebas con {passing:g}. Escribe en la columna amarilla de cada curso para simular. "
                    + now_text])
    summary["A2"].font = muted
    summary.append(["Curso", "Nota mínima", "Nota máxima", "Necesitas en lo que falta", "¿Apruebas?"])
    for cell in summary[3]:
        cell.font, cell.fill = bold, head
    results, taken = {}, {"Resumen"}
    for course in config["cursos"]:
        name = sheet_name(course, taken)
        taken.add(name)
        sheet = workbook.create_sheet(name)
        label = f"{course['codigo']} {course['nombre']}"
        sheet["A1"], sheet["A1"].font = label, title
        sheet["A2"] = (f"Fórmula: {course['formula']}" if course.get("formula")
                       else "Sin sistema de evaluación todavía: escribe tus notas en la columna amarilla.")
        if course.get("nota"):
            sheet["A2"] = sheet["A2"].value + f"   ·   {course['nota']}"
        sheet["A2"].font = muted
        for col, text in enumerate((*HEADERS, "clave", "si 0", "si 20"), start=1):
            cell = sheet.cell(row=3, column=col, value=text)
            cell.font, cell.fill = bold, head
        for col in "FGH":   # clave de la fila y lo pendiente como 0 y como 20: para los cálculos
            sheet.column_dimensions[col].hidden = True
        number = DataValidation(type="decimal", operator="between", formula1="0", formula2="100",
                                allow_blank=True, error="Escribe una nota entre 0 y 20.")
        sheet.add_data_validation(number)
        low_refs, high_refs, row = {}, {}, 4
        for part in course.get("parte", []):
            rows = rows_for(part, grades.get(course["codigo"], []))
            first = row
            for item in rows:
                sheet.cell(row=row, column=1, value=part["clave"])
                sheet.cell(row=row, column=2, value=item["nombre"])
                sheet.cell(row=row, column=3, value=item["nota"])
                cell = sheet.cell(row=row, column=4, value=kept.get((label, item["clave"])))
                cell.fill = mine
                number.add(cell)
                # Sin nota ni simulación queda vacía: no cuenta en el promedio de lo que hay.
                sheet.cell(row=row, column=5, value=f'=IF(D{row}<>"",D{row},IF(C{row}<>"",C{row},""))')
                sheet.cell(row=row, column=6, value=item["clave"])
                sheet.cell(row=row, column=7, value=f'=IF(E{row}="",0,E{row})')
                sheet.cell(row=row, column=8, value=f'=IF(E{row}="",{item["max"]:g},E{row})')
                row += 1
            last = row - 1
            calc = part.get("calculo", "unica")
            sheet.cell(row=row, column=2, value=f"{part['clave']}: {part.get('nombre', '')}".strip(": ")
                       + (f" ({calc})" if calc != "unica" else "")).font = bold
            for col in "EGH":
                span = f"{col}{first}:{col}{last}"
                if calc == "promedio":
                    total = (f'=IF(COUNT({span})=0,"",AVERAGE({span}))' if col == "E"
                             else f"=AVERAGE({span})")
                elif calc == "suma":
                    total = f"SUM({span})"
                    total = f"MIN({part['tope']},{total})" if part.get("tope") else total
                    total = f'=IF(COUNT({span})=0,"",{total})' if col == "E" else "=" + total
                else:
                    total = f"={col}{first}"
                sheet[f"{col}{row}"] = total
            sheet[f"E{row}"].font = bold
            if part.get("nota"):
                sheet.cell(row=row, column=3, value=part["nota"]).font = muted
            low_refs[part["clave"]], high_refs[part["clave"]] = f"G{row}", f"H{row}"
            row += 2
        if course.get("formula"):
            low = excel_formula(course["formula"], low_refs)
            high = excel_formula(course["formula"], high_refs)
            final = row
            lines = [
                ("Nota mínima (lo que falta cuenta como 0)", f"={low}", title),
                ("Nota máxima (lo que falta cuenta como 20)", f"={high}", bold),
                # Lineal: si todo lo pendiente vale g, la nota es mínima + g·(máxima − mínima)/20.
                ("Necesitas, en promedio, en lo que falta",
                 f'=IF(E{final}>={passing},"Ya apruebas",IF(E{final + 1}<{passing},"Ya no alcanza",'
                 f"ROUND(({passing}-E{final})*20/(E{final + 1}-E{final}),2)))", bold),
                ("¿Apruebas?", f'=IF(E{final}>={passing},"Sí, asegurado",IF(E{final + 1}<{passing},'
                               f'"No alcanza","Depende de lo que falta"))', bold),
            ]
            for offset, (text, formula, font) in enumerate(lines):
                sheet.cell(row=row + offset, column=2, value=text).font = bold
                sheet.cell(row=row + offset, column=5, value=formula).font = font
            sheet.cell(row=row + 4, column=2, value="Escribe en «Tu simulación» lo que esperas sacar: deja de "
                                                    "contar como pendiente.").font = muted
            summary.append([label] + [f"='{name}'!E{final + k}" for k in range(4)])
            results[course["codigo"]] = final
        else:
            summary.append([label, "—", "—", "—", "Sin fórmula"])
        for col, width in zip("ABCDE", (8, 46, 10, 15, 14), strict=True):
            sheet.column_dimensions[col].width = width
        sheet.freeze_panes = "A4"
        for cells in sheet.iter_rows(min_row=4, max_col=8):
            for cell in cells:
                if cell.column >= 3:
                    cell.alignment = Alignment(horizontal="center")
                    cell.number_format = "0.00"
    for col, width in zip("ABCDE", (44, 13, 13, 24, 22), strict=True):
        summary.column_dimensions[col].width = width
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    workbook.save(partial)
    partial.replace(path)
    return results


def workbook_path(cycle_dir):
    return Path(cycle_dir) / f"Notas {Path(cycle_dir).name}.xlsx"


def update(session, cycle_dir, course_ids_by_code, now_text=""):
    """Lee las notas de Moodle y rehace el Excel del ciclo, si el ciclo tiene
    su «Sistema de evaluación.toml». Devuelve la ruta del Excel o None."""
    config_path = Path(cycle_dir) / CONFIG
    if not config_path.exists():
        return None
    config = load_config(config_path)
    grades = {course["codigo"]: read_grades(session, course_ids_by_code.get(course["codigo"], []))
              for course in config["cursos"]}
    path = workbook_path(cycle_dir)
    build(path, config, grades, now_text)
    return path
