"""Read official regional statistics, enacted budget and investment register."""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile

from .common import ROOT, read_json, run_id, sha256, stable_id, utcnow, write_json

CBR_URL = "https://www.cbr.ru/saratov/ekonom_profil/"
INVEST_PAGE = "https://investinsaratov.ru/ru/about/investitsionnye-proekty/detail.php?ID=3850"
INVEST_FILE = "https://investinsaratov.ru/upload/iblock/4ed/djw8a0u090w80l1eh5bsovx3anbj7k6l.xlsx"
BUDGET_PAGE = "https://minfin.saratov.gov.ru/budget/zakon-o-byudzhete/ispolnenie-byudzheta/ispolnenie-byudzheta-2025-god"
BUDGET_FILES = {"law": "https://minfin.saratov.gov.ru/index.php?on=8381&option=com_acrfilestorage&task=download",
                "expenses": "https://minfin.saratov.gov.ru/index.php?on=8384&option=com_acrfilestorage&task=download",
                "revenues": "https://minfin.saratov.gov.ru/index.php?on=8382&option=com_acrfilestorage&task=download"}


def compact(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def number(value):
    try:
        result = Decimal(re.sub(r"\s+", "", str(value)).replace(",", "."))
        return result if result.is_finite() else None
    except InvalidOperation:
        return None


def kopecks(value):
    result = number(value)
    if result is None or result * 100 != (result * 100).to_integral_value():
        raise ValueError(f"Invalid ruble amount: {value}")
    return int(result * 100)


def xlsx_rows(path):
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as archive:
        strings = ["".join(row.itertext()) for row in ET.fromstring(archive.read("xl/sharedStrings.xml")).findall("m:si", ns)]
        sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
    rows = []
    for row in sheet.findall("m:sheetData/m:row", ns):
        record = {"source_row": int(row.get("r"))}
        for cell in row.findall("m:c", ns):
            column = re.sub(r"\d", "", cell.get("r"))
            if column not in list("ABCDEFG"):
                continue
            value = cell.find("m:v", ns)
            if cell.find("m:f", ns) is not None and (column != "A" or value is None):
                raise ValueError(f"Unexpected formula in source field {cell.get('r')}")
            value = value.text if value is not None else ""
            if cell.get("t") == "s":
                value = strings[int(value)]
            elif cell.get("t") == "inlineStr":
                value = "".join(cell.find("m:is", ns).itertext())
            record[column] = compact(value)
        if any(record.get(column) for column in "ABCDEFG"):
            rows.append(record)
    return rows


def district_name(value):
    value = compact(value).replace("Пугачевский", "Пугачёвский").replace("Федоровский", "Фёдоровский")
    value = value.replace("Энгельский", "Энгельсский")
    if value == "Духовницкий":
        return "Духовницкий район"
    if "Саратов" in value and not "Саратовский" in value:
        return "Город Саратов"
    if value in ("-", "—", ""):
        return None
    if value.endswith("ский"):
        return value + " район"
    return value


def normalize_projects(rows, snapshot):
    result, seen, duplicates = [], {}, []
    for row in rows:
        if not str(row.get("A", "")).isdigit() or not row.get("B") or not row.get("C"):
            continue
        fields = [compact(row.get(column)) for column in "BCDEF"]
        key = tuple(value.lower().replace("ё", "е") for value in fields)
        jobs_raw = row.get("G", "")
        jobs = int(jobs_raw) if re.fullmatch(r"\d+", jobs_raw) else None
        if key in seen:
            if seen[key]["planned_jobs"] != jobs:
                raise ValueError("Conflicting duplicate investment project")
            duplicates.append(row["source_row"])
            continue
        start, end = int(row["E"]), int(row["F"])
        if not 1900 <= start <= end <= 2100:
            raise ValueError(f"Invalid project years: row {row['source_row']}")
        territories = sorted({name for part in re.split(r"[,;]", row.get("D", "")) if (name := district_name(part))})
        project = {
            "id": stable_id("investment", *key), "source_number": int(row["A"]),
            "title": fields[0], "investor": fields[1], "location_text": compact(row.get("D")),
            "territories": territories, "start_year": start, "planned_end_year": end,
            "planned_jobs": jobs, "planned_jobs_raw": jobs_raw,
            "investment_amount": None, "sector": None,
            "status": "В реестре реализуемых", "status_period": "III квартал 2026",
            "source_id": "invest_register", "snapshot_id": snapshot,
            "source_url": INVEST_PAGE, "source_file_url": INVEST_FILE,
            "source_locator": f"РЕАЛИЗУЕМЫЕ!A{row['source_row']}:G{row['source_row']}",
            "organization_id": None, "facility_id": None,
        }
        seen[key] = project
        result.append(project)
    return result, {"rows_read": len(rows), "project_rows": len(result) + len(duplicates), "exact_duplicates_removed": duplicates,
                    "projects": len(result), "planned_jobs_known": sum(p["planned_jobs"] is not None for p in result),
                    "planned_jobs_missing": sum(p["planned_jobs"] is None for p in result)}


def docx_rows(path):
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with zipfile.ZipFile(path) as archive:
        document = ET.fromstring(archive.read("word/document.xml"))
    return [[compact(" ".join("".join(t.text or "" for t in p.findall(".//w:t", ns))
                              for p in cell.findall(".//w:p", ns))) for cell in row.findall("w:tc", ns)]
            for row in document.findall(".//w:tr", ns)]


def parse_budget(law, expenses, revenues, snapshot):
    match = re.search(r"доходов в сумме ([\d\s,]+) рубля, расходов в сумме ([\d\s,]+) рубля и дефицита в сумме ([\d\s,]+) рубля", law)
    if not match:
        raise ValueError("Cannot find enacted budget totals")
    income, expenditure, deficit = [kopecks(value) for value in match.groups()]
    if expenditure - income != deficit:
        raise ValueError("Law totals do not reconcile")
    sections, subsections = [], []
    for index, row in enumerate(expenses, 1):
        if len(row) != 4 or not re.fullmatch(r"\d{2}", row[1]):
            continue
        record = {"label": row[0], "section_code": row[1], "subsection_code": row[2] or None,
                  "code": row[1] + (row[2] or "00"), "amount_kopecks": kopecks(row[3]),
                  "source_locator": f"Приложение 3, таблица 1, строка {index}"}
        (subsections if row[2] else sections).append(record)
    if sum(row["amount_kopecks"] for row in sections) != expenditure:
        raise ValueError("Expense sections do not equal enacted total")
    for section in sections:
        if sum(row["amount_kopecks"] for row in subsections if row["section_code"] == section["section_code"]) != section["amount_kopecks"]:
            raise ValueError("Expense subsections do not equal parent section")
    income_roots, income_groups, income_details = [], [], []
    for index, row in enumerate(revenues, 1):
        if len(row) != 3 or not re.fullmatch(r"\d{3} [12] \d{2} \d{5} \d{2} \d{4} \d{3}", row[1]):
            continue
        record = {"label": row[0], "code": row[1], "amount_kopecks": kopecks(row[2]),
                  "source_locator": f"Приложение 1, таблица 1, строка {index}"}
        income_details.append(record)
        if re.fullmatch(r"000 [12] 00 00000 00 0000 000", row[1]):
            income_roots.append(record)
        elif re.fullmatch(r"000 [12] \d{2} 00000 00 0000 000", row[1]):
            income_groups.append(record)
    if sum(row["amount_kopecks"] for row in income_roots) != income:
        raise ValueError("Income roots do not equal enacted total")
    if sum(row["amount_kopecks"] for row in income_groups) != income:
        raise ValueError("Income groups do not equal enacted total")
    return {"id": "RU-SAR-budget-2025-actual", "territory_id": "RU-SAR", "budget_level": "regional",
            "budget_label": "Областной бюджет", "period": "2025 год", "year": 2025,
            "period_start": "2025-01-01", "period_end": "2025-12-31", "basis": "actual",
            "basis_label": "Исполнение", "unit": "копеек", "income_kopecks": income,
            "expenditure_kopecks": expenditure, "deficit_kopecks": deficit,
            "balance_kopecks": income - expenditure,
            "expense_sections": sections, "expense_subsections": subsections,
            "income_roots": income_roots, "income_groups": income_groups, "income_details": income_details,
            "law": "Закон Саратовской области от 30.06.2026 № 51-ЗСО", "source_id": "minfin_budget_2025",
            "source_url": BUDGET_PAGE, "source_files": BUDGET_FILES, "snapshot_id": snapshot,
            "precision": "Exact integer kopecks; display rounding only"}


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip -= 1

    def handle_data(self, value):
        if not self.skip and value.strip():
            self.parts.append(value.strip())


def class_value(fragment, name):
    match = re.search(r'<div class="' + re.escape(name) + r'[^\"]*"[^>]*>(.*?)</div>', fragment, re.S)
    return compact(unescape(re.sub(r"<[^>]+>", "", match[1]))) if match else None


def parse_indicators(html, snapshot):
    text = VisibleText()
    text.feed(html)
    text = "\n".join(text.parts)
    pop = re.search(r"Население на (\d{2}\.\d{2}\.\d{4})\s+[-+\d,.]+%\s+г/г\s+([\d\s,]+)\s+тыс\. человек", text)
    inflation = re.search(r"Годовая инфляция\s+([А-Яа-я]+ \d{4})(?: года)?\s+Регион\s+([\d,]+)\s*%\s+Россия\s+([\d,]+)\s*%", text)
    if not pop or not inflation:
        raise ValueError("Cannot locate population or inflation with explicit period")
    rows = []
    def add(code, label, value, unit, period, kind, definition, locator):
        rows.append({"id": code, "label": label, "value": float(value), "unit": unit, "period": period,
                     "value_type": kind, "definition": definition, "territory_id": "RU-SAR",
                     "source_id": "cbr_profile", "original_source": "Росстат", "source_url": CBR_URL,
                     "source_locator": locator, "snapshot_id": snapshot})
    add("population", "Население", number(pop[2]), "тыс. человек", "на " + pop[1], "level",
        "Численность населения области на указанную дату.", "Общая характеристика, Население")
    add("inflation", "Годовая инфляция", number(inflation[2]), "%", inflation[1], "annual_inflation_rate",
        "Рост потребительских цен к тому же месяцу предыдущего года.", "Инфляция, Регион")
    by_title = {class_value(block, "economic-indicator_title"): block for block in re.findall(r'<a class="economic-indicator".*?</a>', html, re.S)}
    for code, title, label, kind, definition in [
        ("industry", "Промышленное производство", "Промышленное производство", "yoy_change_percent", "Изменение физического объёма к аналогичному периоду предыдущего года."),
        ("investment", "Инвестиции в основной капитал", "Инвестиции в основной капитал", "yoy_change_percent", "Изменение физического объёма к аналогичному периоду предыдущего года."),
        ("unemployment", "Уровень безработицы по МОТ", "Безработица по МОТ", "rate", "Доля безработных в рабочей силе по выборочному обследованию; это уровень, а не темп изменения."),
    ]:
        block = by_title[title]
        value = number(class_value(block, "economic-indicator_dynamics").replace("%", ""))
        add(code, label, value, "%", class_value(block, "economic-indicator_date"), kind, definition, title + ", карточка показателя")
    retail = by_title["Оборот розничной торговли"]
    retail_value = class_value(retail, "economic-indicator_value")
    if not retail_value.endswith("млн рублей"):
        raise ValueError("Unexpected retail unit")
    add("retail", "Оборот розничной торговли", number(retail_value.removesuffix("млн рублей")), "млн ₽",
        class_value(retail, "economic-indicator_date"), "level", "Объём оборота за указанный период в текущих ценах.", "Оборот розничной торговли, карточка показателя")
    return rows


def build_economy(root, source):
    root, source = Path(root), Path(source)
    snapshot = run_id("economy")
    projects, project_report = normalize_projects(xlsx_rows(source / "investment_register.xlsx"), snapshot)
    budget = parse_budget((source / "budget_law_2025.txt").read_text(), docx_rows(source / "budget_expenses_2025.bin"), docx_rows(source / "budget_revenues_2025.bin"), snapshot)
    indicators = parse_indicators((source / "cbr_profile.html").read_text(), snapshot)
    if len(projects) < 10 or len(indicators) < 5:
        raise ValueError("Insufficient real data for requested sections")
    sources = [
        {"id": "cbr_profile", "name": "Банк России: профиль Саратовской области", "url": CBR_URL,
         "original_source": "Росстат", "scope": "region", "periods": sorted({i["period"] for i in indicators}),
         "limitations": ["Периоды показателей различаются", "Областные показатели не пересчитываются фильтром города"]},
        {"id": "minfin_budget_2025", "name": "Минфин Саратовской области: исполнение бюджета за 2025 год", "url": BUDGET_PAGE,
         "source_files": BUDGET_FILES, "scope": "regional_budget", "period": "2025 год", "basis": "actual",
         "limitations": ["Областной бюджет; муниципальные бюджеты отдельно не суммируются", "Факт за полный год; план и текущий год не подмешиваются"]},
        {"id": "invest_register", "name": "Инвестиционный портал: реестр реализуемых проектов", "url": INVEST_PAGE,
         "file_url": INVEST_FILE, "scope": "region_register", "period": "III квартал 2026", "records": len(projects),
         "limitations": ["Рабочие места и сроки — плановые", "Отрасль и объём инвестиций в реестре не указаны", "Публикация в реестре не подтверждает завершение проекта", "Инвесторы не связаны автоматически с работодателями и объектами OSM"]},
    ]
    acquisition = {"cbr_profile.html": CBR_URL, "investment_projects.html": INVEST_PAGE, "investment_register.xlsx": INVEST_FILE,
                   "budget_execution_2025.html": BUDGET_PAGE, "budget_law_2025.bin": BUDGET_FILES["law"],
                   "budget_expenses_2025.bin": BUDGET_FILES["expenses"], "budget_revenues_2025.bin": BUDGET_FILES["revenues"]}
    raw_files = {name: {"url": url, "sha256": sha256(source / name), "bytes": (source / name).stat().st_size,
                        "retrieved_at": datetime.fromtimestamp((source / name).stat().st_mtime, timezone.utc).isoformat(timespec="seconds")}
                 for name, url in acquisition.items()}
    write_json(source / "manifest.json", {"id": snapshot, "source_files": raw_files, "built_at": utcnow()})
    for record in sources:
        record["snapshot_id"] = snapshot
        record["retrieved_on"] = "2026-12-08"
    bundle = {"id": snapshot, "schema_version": "1.0", "built_at": utcnow(), "indicators": indicators,
              "budget": budget, "projects": projects, "sources": sources, "project_report": project_report}
    target = root / "data/processed" / snapshot
    public = root / "site/data/economy" / snapshot
    files = {"economy.json": bundle, "budget_2025.json": budget, "investment_projects.json": projects, "regional_indicators.json": indicators}
    metadata = {}
    for filename, value in files.items():
        write_json(target / filename, value)
        write_json(public / filename, value)
        metadata[filename] = {"path": snapshot + "/" + filename, "sha256": sha256(public / filename), "bytes": (public / filename).stat().st_size}
    manifest = {"id": snapshot, "built_at": utcnow(), "files": metadata, "raw_manifest": str((source / "manifest.json").relative_to(root))}
    write_json(target / "manifest.json", manifest)
    write_json(root / "site/data/economy/manifest.json", manifest)
    write_json(root / "data/checks/economy_validation.json", {"passed": True, "snapshot_id": snapshot, "projects": project_report,
        "budget": {"sections": len(budget["expense_sections"]), "subsections": len(budget["expense_subsections"]), "income_groups": len(budget["income_groups"]), "all_totals_reconciled_to_kopeck": True}, "indicators": len(indicators)})
    return manifest
