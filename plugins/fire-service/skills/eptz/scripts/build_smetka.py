#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_smetka.py — попълва СМЕТКА по чл. 23, ал. 3 от Наредба № Н-1/14.02.2023 г.
(възнаграждение за ЕПТЗ) върху шаблона assets/smetka_template.xlsx и я записва като .xlsx (по подразбиране).
Шаблонът е оригиналният образец на дирекцията (Приложение № 1) – шапката е текст в A2, както в
образеца, на три реда; получерът е като в образеца (изключение от правилото „без получер“);
директорът се попълва от списъка на служителите.

Употреба:
    python3 build_smetka.py smetka.json -o /mnt/user-data/outputs/Smetka_....xlsx

smetka.json:
{
  "ekspertiza_no": "",                     // рег. № на експертизата — празно = остават точки
  "ekspertiza_year": "2026",
  "naznachil": "разследващ полицай Георги Георгиев",
  "pri": "Първо РУ – Плевен",
  "delo_vid": "ДП",                        // ДП / НОХД / гр.дело / адм.дело / изп.дело
  "naznachena_s": "постановление за назначаване на експертиза",
                                           // по съдебно дело – „определение на съда“
  "vazlozhena_na": "12.01.2027",           // датата на възлагане (на постановлението или определението) – по нея е ставката
  "delo_no": "1234/2025",
  "po_opisa_na": "РП – Плевен",
  "izvarshena_ot": "Иван Петров",            // име и фамилия на експерта (без бащино)
  "expert_title": "инспектор",               // пред името: „извършена от инспектор …“, „/ инспектор И. Петров /“
  "expert_position": "инспектор IV ст. в група ОЦ към РДПБЗН – Плевен",
                                           // длъжността след тирето – expert_position от профила на експерта
  "pages": 6,                              // страници на ЕПТЗ → часове труд = pages - 2 (ако няма "hours")
  "copies": 2,                             // екземпляри – не влияе на листата (вж. a4_bw)
  "hours": 4,                              // часове труд — по подразбиране pages - 2
  "a4_bw": 6,                              // отпечатани листа А4 черно-бяло — по подразбиране = pages (само екземплярът за възложителя)
  "a4_color": 0,
  "a3_bw": 0,
  "ogled": false,                          // true → ред 3.4 (ръкавици, дезинфектант, маска) = 1
  "hours_weekend": 0,
  "hours_holiday": 0,
  "complex_addon": 0,                      // сума за особено сложна експертиза (EUR), по избор
  "izgotvil_short": "И. Петров",           // инициал и фамилия под „Изготвил“
  "director": {"rank": "КОМИСАР", "name": "Име Фамилия"},   // по подразбиране – директорът от списъка на служителите
  "date": "25.09.2026"
}

Сумите се смятат по формулите на шаблона (ставка на час = 3,5 % × минималната работна
заплата към датата на възлагане – чл. 24, ал. 1 от Наредбата, таблицата MRZ; режийни 10 % от труда, консумативи по единични цени), а общата сума се изписва словом. Жълтото
оцветяване на полетата за попълване се изчиства. .xlsx не изисква нищо допълнително; .xls (само при изрично
искане) изисква LibreOffice (soffice).
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import openpyxl
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.styles import PatternFill

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_shared", "scripts"))
from docx_common import stamp, typo  # noqa: E402  (the common typography rules; the file's author)

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "..", "assets", "smetka_template.xlsx")

# Minimum monthly wage, EUR, by the year the expertise was ASSIGNED (чл. 24, ал. 1 of the Наредба: 3,5 % of the
# wage „към датата на възлагане на експертизата“) – not the year of the сметка. Add a row when the new
# ПМС is published; the template's E11 holds the newest year (the test compares the two).
# 2026: 620,20; 2027: 660 (ПМС № 235/29.10.2026 г., ДВ, бр. 100/2026 г.).
MRZ = {2026: 620.2, 2027: 660}
PERCENT = 3.5
NUMBERS = ("pages", "copies", "hours", "a4_bw", "a4_color", "a3_bw", "hours_weekend", "hours_holiday", "complex_addon")

# Данните на експерта по подразбиране (_shared/profile.md); другият експерт подава своите.
DEFAULT_TITLE = "инспектор"
DEFAULT_POSITION = "[длъжност на експерта]"
PRICE = {"a4_bw": 0.35, "a4_color": 1.0, "a3_bw": 0.35, "ogled": 1.0}

# ---------- числа словом ----------
_UNITS_N = ["нула", "едно", "две", "три", "четири", "пет", "шест", "седем", "осем", "девет",
            "десет", "единадесет", "дванадесет", "тринадесет", "четиринадесет", "петнадесет",
            "шестнадесет", "седемнадесет", "осемнадесет", "деветнадесет"]
_TENS = ["", "", "двадесет", "тридесет", "четиридесет", "петдесет", "шестдесет", "седемдесет",
         "осемдесет", "деветдесет"]
_HUND = ["", "сто", "двеста", "триста", "четиристотин", "петстотин", "шестстотин", "седемстотин",
         "осемстотин", "деветстотин"]


def _unit(n, gender):
    if n == 1:
        return {"n": "едно", "m": "един", "f": "една"}[gender]
    if n == 2:
        return {"n": "две", "m": "два", "f": "две"}[gender]
    return _UNITS_N[n]


def _parts_under_1000(n, gender):
    parts = []
    h, r = divmod(n, 100)
    if h:
        parts.append(_HUND[h])
    if r:
        if r < 20:
            parts.append(_unit(r, gender))
        else:
            t, u = divmod(r, 10)
            parts.append(_TENS[t])
            if u:
                parts.append(_unit(u, gender))
    return parts


def _join(parts):
    if len(parts) <= 1:
        return "".join(parts)
    return " ".join(parts[:-1]) + " и " + parts[-1]


def words(n, gender="n"):
    """Цяло число 0–999 999 словом. gender: n (евро), m (евроцент), f."""
    if n == 0:
        return "нула"
    th, rest = divmod(n, 1000)
    out = []
    if th:
        out.append("хиляда" if th == 1 else _join(_parts_under_1000(th, "f")) + " хиляди")
    rest_parts = _parts_under_1000(rest, gender)
    if not rest_parts:
        return out[0]
    if not out:
        return _join(rest_parts)
    if len(rest_parts) == 1:
        return out[0] + " и " + rest_parts[0]
    return out[0] + " " + _join(rest_parts)


def amount_words(total):
    cents_total = int(round(total * 100))
    eur, cents = divmod(cents_total, 100)
    s = f"{words(eur, 'n')} евро"
    if cents:
        s += f" и {words(cents, 'm')} {'евроцент' if cents == 1 else 'евроцента'}"
    return s[0].upper() + s[1:] + "."


# ---------- сметка ----------
def _date(value, key):
    """дд.мм.гггг (with or without „г.“) or гггг-мм-дд."""
    s = re.sub(r"\s*г\.?$", "", str(value).strip())
    for f in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(s, f).date()
        except ValueError:
            pass
    sys.exit(f"BAD_INPUT: „{key}“ трябва да е дата дд.мм.гггг, а е „{value}“")


def mrz(d):
    """The minimum wage at the date of assignment. Without that date only a сметка from the first year
    of the table is accepted; later the assignment may be from the previous year, so the date is asked for."""
    if d.get("vazlozhena_na"):
        year = _date(d["vazlozhena_na"], "vazlozhena_na").year
    elif d.get("date") and _date(d["date"], "date").year == min(MRZ):
        year = min(MRZ)
    else:
        sys.exit("BAD_INPUT: няма „vazlozhena_na“ – датата на възлагане на експертизата (от постановлението или "
                 "определението); по нея се определя ставката (чл. 24, ал. 1 от Наредба № Н-1/2023)")
    if year not in MRZ:
        sys.exit(f"BAD_INPUT: няма минимална работна заплата за {year} г. в таблицата MRZ (има за "
                 f"{', '.join(map(str, sorted(MRZ)))} г.) – провери „vazlozhena_na“ или допълни таблицата")
    return MRZ[year]


def rate(d):
    return mrz(d) * PERCENT / 100


def apply_defaults(d):
    """Правило на експерта: часове труд = страниците на ЕПТЗ - 2 (напр. 6 стр. → 4 ч.);
    листа А4 = страниците на заключението – само екземплярът за възложителя (клиента), не всички
    екземпляри. Изрично подадени "hours"/"a4_bw" имат предимство."""
    d = dict(d)
    for k in NUMBERS:                      # numbers may come as text ("4", "4,5") or as null
        v = d.get(k)
        if v is None or v == "":
            d.pop(k, None)
            continue
        try:
            d[k] = float(str(v).replace(",", ".")) if not isinstance(v, (int, float)) else v
        except ValueError:
            sys.exit(f"BAD_INPUT: „{k}“ трябва да е число, а е „{v}“")
        if d[k] < 0:
            sys.exit(f"BAD_INPUT: „{k}“ не може да е отрицателно ({v})")
        if d[k] == int(d[k]):
            d[k] = int(d[k])
    pages = int(d.get("pages") or 0)
    if pages and "hours" not in d:
        d["hours"] = max(pages - 2, 1)
    if pages and "a4_bw" not in d:
        d["a4_bw"] = pages                 # only the client's copy is charged
    if not d.get("hours"):
        sys.exit('BAD_INPUT: няма часове труд – подай "pages" (страниците на заключението) или "hours"')
    return d


def staff_director():
    """The director of РДПБЗН – Плевен from the staff list, or None (no key, no answer)."""
    import importlib.util
    path = os.path.join(HERE, "..", "_shared", "scripts", "sluzhiteli.py")
    try:
        spec = importlib.util.spec_from_file_location("sluzhiteli", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.direktor()
    except Exception:  # noqa: BLE001
        return None


def compute(d):
    r = rate(d)
    labour = d.get("hours", 0) * r
    overhead = labour * 0.1
    cons = sum(d.get(k, 0) * PRICE[k] for k in ("a4_bw", "a4_color", "a3_bw"))
    cons += (1 if d.get("ogled") else 0) * PRICE["ogled"]
    addons = d.get("hours_weekend", 0) * r * 0.5 + d.get("hours_holiday", 0) * r * 1 \
        + d.get("complex_addon", 0)
    return round(labour + overhead + cons + addons, 2)


def fill(d, xlsx_out):
    # rich_text=True keeps the header in A2 as in the original form (three lines, 16/12/10 pt)
    wb = openpyxl.load_workbook(TEMPLATE, rich_text=True)
    ws = wb.active
    dots = lambda v, fallback: v if v else fallback
    title = (d.get("expert_title") or DEFAULT_TITLE).strip()
    ws["A7"] = (
        "по чл.23, ал.3 от Наредба № Н-1/14.02.2023г. за вписването, квалификацията и "
        "възнагражденията на вещите лица за направените разходи за труд, консумативи и режийни "
        f"разноски по експертиза № {dots(d.get('ekspertiza_no'), '………….......................')}"
        f"/{dots(d.get('ekspertiza_year'), '…….…….')} г., назначена от {d.get('naznachil', '……………')} "
        f"при {d.get('pri', '……………')} с {d.get('naznachena_s') or 'постановление за назначаване на експертиза'} по "
        f"{d.get('delo_vid', 'ДП')} № {d.get('delo_no', '……………')} по описа на "
        f"{d.get('po_opisa_na', '……………')} извършена от {title} {d.get('izvarshena_ot', '……………')} – "
        f"{d.get('expert_position') or DEFAULT_POSITION}"
    )
    ws["D11"] = d.get("hours", 0)
    ws["E11"] = f"={PERCENT}%*{mrz(d)}"
    ws["D16"] = d.get("a4_bw", 0)
    ws["D17"] = d.get("a4_color", 0)
    ws["D18"] = d.get("a3_bw", 0)
    ws["D19"] = 1 if d.get("ogled") else 0
    if d.get("hours_weekend"):
        ws["D23"] = d["hours_weekend"]
    if d.get("hours_holiday"):
        ws["D24"] = d["hours_holiday"]
    if d.get("complex_addon"):
        ws["D25"], ws["E25"] = 1, d["complex_addon"]
    total = compute(d)
    ws["A30"] = f"         Обща стойност (словом): {amount_words(total)}"
    ws["A43"] = f"/ {title} {d.get('izgotvil_short', '[И. Фамилия]')} /"
    dr = d.get("director") or staff_director() or {}
    if not dr.get("name"):
        print("MISSING: director – подай \"director\": {\"rank\", \"name\"} (инструментът staff, dl „директор“)", file=sys.stderr)
    ws["D44"] = (dr.get("rank") or "[ЗВАНИЕ]").upper()
    ws["D45"] = "   " + (dr.get("name") or "[Име Фамилия]")
    if d.get("date"):
        ws["A45"] = f"{d['date']} г." if not str(d["date"]).endswith("г.") else d["date"]
    # изчисти жълтото
    for row in ws.iter_rows():
        for c in row:
            if c.fill is not None and c.fill.fill_type and str(c.fill.fgColor.rgb).upper() == "FFFFFF00":
                c.fill = PatternFill(fill_type=None)
    # типографски правила (_shared/conventions.md): тирето е „–“ (не „-“ и не „—“), „№ 4“.
    # Получерът остава както в образеца – сметката е изключение от правилото „без получер“.
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and not c.value.startswith("="):
                c.value = typo(c.value)
            elif isinstance(c.value, CellRichText):
                for part in c.value:
                    if isinstance(part, TextBlock):
                        part.text = typo(part.text)
    fit_one_page(ws)
    wb.save(xlsx_out)
    stamp(xlsx_out)
    return total


def fit_one_page(ws):
    """One A4 page even where „fit to page“ is ignored (Google Sheets, Numbers, the phone's preview):
    at 100 % the form is 821.5 pt high and with the margins 864 pt – more than A4 (842 pt), so it
    stayed on one page only through fitToPage. The empty spacer rows are made lower and the two empty
    rows at the bottom are dropped; the text and the table keep their heights."""
    for r in range(1, ws.max_row + 1):
        empty = all(c.value in (None, "") for c in ws[r])
        h = ws.row_dimensions[r].height
        if empty and r > 45:
            ws.row_dimensions[r].height = 2
        elif empty and h is not None and h > 4:
            ws.row_dimensions[r].height = 4
    ws.sheet_properties.pageSetUpPr.fitToPage = True      # the original setting stays as well
    ws.page_setup.fitToWidth = ws.page_setup.fitToHeight = 1


def natural_height(ws):
    """The height of the form at 100 % with the top and bottom margins, in pt."""
    dh = ws.sheet_format.defaultRowHeight or 12.75
    rows = sum(ws.row_dimensions[r].height or dh for r in range(1, ws.max_row + 1))
    return rows + (ws.page_margins.top + ws.page_margins.bottom) * 72


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data")
    ap.add_argument("-o", "--out", required=True, help=".xlsx изходен файл (.xls само при изрично искане — изисква LibreOffice)")
    a = ap.parse_args()
    d = apply_defaults(json.load(open(a.data, encoding="utf-8")))
    out = os.path.abspath(a.out)
    if out.lower().endswith(".xlsx"):
        total = fill(d, out)
    else:
        tmp = tempfile.mkdtemp()
        x = os.path.join(tmp, os.path.splitext(os.path.basename(out))[0] + ".xlsx")
        total = fill(d, x)
        soffice = shutil.which("soffice") or shutil.which("libreoffice")
        if not soffice:
            sys.exit("NO_LIBREOFFICE: запиши като .xlsx или инсталирай LibreOffice")
        subprocess.run([soffice, "--headless", "--convert-to", "xls", "--outdir", tmp, x],
                       check=True, capture_output=True)
        shutil.move(os.path.join(tmp, os.path.splitext(os.path.basename(x))[0] + ".xls"), out)
    print(f"✅ {out}  обща сума: {total:.2f} EUR – {amount_words(total)} "
          f"Ставка: {PERCENT}% × {mrz(d):.2f} EUR = {rate(d):.2f} EUR/ч.")


if __name__ == "__main__":
    main()
