"""Barcha Excel fayllar. Hisob-kitoblar formula bilan yoziladi."""
import contextvars

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import chorak
import config as C
from names import class_sort_key, norm

_thin = Side(style="thin")
BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
HFILL = PatternFill("solid", fgColor="D9E1F2")
SFILL = PatternFill("solid", fgColor="F2F2F2")
_Q = contextvars.ContextVar("quarter", default=None)


def _q() -> str:
    return _Q.get() or C.QUARTER


PCT = '0.0"%"'
AVG = "0.0"


def _c(ws, r, c, v=None, bold=False, fill=None, fmt=None, align="center", border=True):
    cell = ws.cell(row=r, column=c, value=v)
    cell.font = Font(bold=bold)
    cell.alignment = Alignment(horizontal=align, vertical="center", wrap_text=True)
    if border:
        cell.border = BORDER
    if fill:
        cell.fill = fill
    if fmt:
        cell.number_format = fmt
    return cell


def _title(ws, ncols, title):
    ws.row_dimensions[1].height = 6  # maktab/fan nomi yozilmaydi (o'qituvchi o'zi qo'yadi); qator joyi formulalar uchun saqlanadi
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ncols)
    cell = ws.cell(row=2, column=1, value=title)
    cell.font = Font(bold=True, size=13)
    cell.alignment = Alignment(horizontal="center")
    return 4


def _headers(ws, row, heads, widths):
    for i, (h, w) in enumerate(zip(heads, widths), 1):
        _c(ws, row, i, h, bold=True, fill=HFILL)
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[row].height = 32


def _signatures(ws, row, ncols):
    """Imzolar fayllarga yozilmaydi (o'qituvchi o'zi qo'yadi)."""
    return


def _label(ws, r, text, ncols_before=2):
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=ncols_before)
    _c(ws, r, 1, text, bold=True, fill=SFILL, align="left")
    ws.cell(row=r, column=2).border = BORDER


# ---------------------------------------------------------------- sinf natijasi
def class_result_sheet(ws, cls, students):
    _title(ws, 7, f"{cls} sinf — choraklik natijalar")
    hr = 4
    _headers(ws, hr, ["№", "F.I.Sh.", f"BSB\n(maks. {C.MAX_BSB})", f"FB\n(maks. {C.MAX_FB})",
                      f"CHSB\n(maks. {C.MAX_CHSB})", f"Jami ball\n(maks. {C.MAX_TOTAL})", "Choraklik\nbaho"],
             [5, 34, 11, 11, 11, 13, 12])
    first = hr + 1
    for i, s in enumerate(students):
        r = first + i
        _c(ws, r, 1, i + 1)
        _c(ws, r, 2, s["name"], align="left")
        _c(ws, r, 3, s["bsb"])
        _c(ws, r, 4, s["fb"])
        _c(ws, r, 5, s["chsb"])
        _c(ws, r, 6, f"=SUM(C{r}:E{r})")
        _c(ws, r, 7, s["grade"])
    last = first + len(students) - 1
    rng = lambda col: f"{col}{first}:{col}{last}"  # noqa: E731

    avg = last + 2
    _label(ws, avg, "O'rtacha")
    for col in "CDEFG":
        _c(ws, avg, "ABCDEFG".index(col) + 1, f"=AVERAGE({rng(col)})", bold=True, fmt=AVG)
    pct = avg + 1
    _label(ws, pct, "O'rtacha foiz")
    for col, mx in zip("CDEFG", (C.MAX_BSB, C.MAX_FB, C.MAX_CHSB, C.MAX_TOTAL, C.MAX_GRADE)):
        _c(ws, pct, "ABCDEFG".index(col) + 1, f"={col}{avg}*100/{mx}", bold=True, fmt=PCT)
    cnt = {}
    r = pct + 1
    for g in (5, 4, 3, 2):
        _label(ws, r, f"«{g}» baho olganlar soni")
        _c(ws, r, 7, f"=COUNTIF({rng('G')},{g})", bold=True)
        cnt[g] = r
        r += 1
    n = f"COUNT({rng('A')})"
    _label(ws, r, "Sifat foizi (5 va 4)")
    _c(ws, r, 7, f"=(G{cnt[5]}+G{cnt[4]})*100/{n}", bold=True, fmt=PCT)
    sifat = r
    r += 1
    _label(ws, r, "O'zlashtirish foizi (3 va yuqori)")
    _c(ws, r, 7, f"=(G{cnt[5]}+G{cnt[4]}+G{cnt[3]})*100/{n}", bold=True, fmt=PCT)
    ozl = r
    _signatures(ws, r, 7)
    pass  # freeze panes olib tashlandi: Himoyalangan ko'rinishda ikkilanib ko'rinardi
    return {"first": first, "last": last, "avg": avg, "pct": pct, "sifat": sifat, "ozl": ozl}


# ---------------------------------------------------------------- BSB jadvali
def _tasks_map(bsb_list):
    return {norm(b["name"]): b for b in (bsb_list or [])}


def class_bsb_sheet(ws, cls, students, bsb_list):
    _title(ws, 9, f"{cls} sinf — BSB natijalari")
    hr = 4
    _headers(ws, hr, ["№", "F.I.Sh.", "1-topshiriq", "2-topshiriq", "3-topshiriq", "Jami ball", "Foiz %",
                      "Maksimal\nball", "O'zlashtirish"], [5, 34, 12, 12, 12, 11, 10, 11, 14])
    tm = _tasks_map(bsb_list)
    first = hr + 1
    for i, s in enumerate(students):
        r = first + i
        _c(ws, r, 1, i + 1)
        _c(ws, r, 2, s["name"], align="left")
        t = tm.get(norm(s["name"]))
        if t:
            for j, k in enumerate(("t1", "t2", "t3")):
                _c(ws, r, 3 + j, t[k])
            _c(ws, r, 6, f"=SUM(C{r}:E{r})")
        else:  # topshiriq ballari yo'q: jurnaldagi umumiy BSB ball
            for j in range(3):
                _c(ws, r, 3 + j, None)
            _c(ws, r, 6, s["bsb"])
        _c(ws, r, 7, f"=F{r}*100/H{r}", fmt=AVG)
        _c(ws, r, 8, C.MAX_BSB)
        _c(ws, r, 9, f'=IF(G{r}>={C.PASS_PERCENT},"+","-")')
    last = first + len(students) - 1
    avg = last + 2
    _label(ws, avg, "O'rtacha")
    for col in range(3, 7):
        L = "ABCDEF"[col - 1]
        _c(ws, avg, col, f"=IFERROR(AVERAGE({L}{first}:{L}{last}),\"\")", bold=True, fmt=AVG)
    _c(ws, avg, 7, f"=IFERROR(F{avg}*100/{C.MAX_BSB},\"\")", bold=True, fmt=PCT)
    ozl = avg + 1
    _label(ws, ozl, "O'zlashtirish foizi")
    _c(ws, ozl, 9, f'=COUNTIF(I{first}:I{last},"+")*100/COUNT(A{first}:A{last})', bold=True, fmt=PCT)
    _signatures(ws, ozl, 9)
    pass  # freeze panes olib tashlandi: Himoyalangan ko'rinishda ikkilanib ko'rinardi
    return {"first": first, "last": last, "avg": avg, "ozl": ozl}


# ---------------------------------------------------------------- fayllar
def _sorted(classes: dict):
    return sorted(classes, key=class_sort_key)


def build_class_result(cls, students, path):
    wb = Workbook()
    ws = wb.active
    ws.title = cls
    class_result_sheet(ws, cls, students)
    wb.save(path)


def build_class_bsb(cls, students, bsb_list, path):
    wb = Workbook()
    ws = wb.active
    ws.title = cls
    class_bsb_sheet(ws, cls, students, bsb_list)
    wb.save(path)


def build_quarter(classes: dict, path):
    wb = Workbook()
    wb.remove(wb.active)
    info = {}
    for cls in _sorted(classes):
        info[cls] = class_result_sheet(wb.create_sheet(cls), cls, classes[cls])
    ws = wb.create_sheet("Xulosa")
    _title(ws, 8, f"{_q()} bo'yicha xulosa")
    _headers(ws, 4, ["№", "Sinf", "O'quvchilar\nsoni", "O'rtacha\njami ball", "O'rtacha\nfoiz", "O'rtacha\nbaho",
                     "Sifat\nfoizi", "O'zlashtirish\nfoizi"], [5, 10, 13, 13, 11, 11, 11, 15])
    for i, cls in enumerate(_sorted(classes)):
        r, q = 5 + i, f"'{cls}'"
        m = info[cls]
        _c(ws, r, 1, i + 1)
        _c(ws, r, 2, cls)
        _c(ws, r, 3, f"=COUNT({q}!A{m['first']}:A{m['last']})")
        _c(ws, r, 4, f"={q}!F{m['avg']}", fmt=AVG)
        _c(ws, r, 5, f"={q}!F{m['pct']}", fmt=PCT)
        _c(ws, r, 6, f"={q}!G{m['avg']}", fmt=AVG)
        _c(ws, r, 7, f"={q}!G{m['sifat']}", fmt=PCT)
        _c(ws, r, 8, f"={q}!G{m['ozl']}", fmt=PCT)
    _signatures(ws, 4 + len(classes), 8)
    wb.save(path)


def build_bsb_folder(classes: dict, bsb_db: dict, path):
    wb = Workbook()
    wb.remove(wb.active)
    for cls in _sorted(classes):
        class_bsb_sheet(wb.create_sheet(cls), cls, classes[cls], bsb_db.get(cls))
    wb.save(path)


def build_averages(classes: dict, path):
    wb = Workbook()
    hs = wb.active
    hs.title = "Hisobot"
    bs, cs, qs = (wb.create_sheet(n) for n in ("BSB", "CHSB", "Chorak"))
    data = wb.create_sheet("Malumot")
    for i, h in enumerate(["Sinf", "F.I.Sh.", "BSB", "FB", "CHSB", "Baho"], 1):
        _c(data, 1, i, h, bold=True, fill=HFILL)
    r = 2
    for cls in _sorted(classes):
        for s in classes[cls]:
            for j, v in enumerate([cls, s["name"], s["bsb"], s["fb"], s["chsb"], s["grade"]], 1):
                data.cell(row=r, column=j, value=v)
            r += 1
    lastd = max(r - 1, 2)
    for col, w in zip("ABCDEF", (8, 34, 8, 8, 8, 8)):
        data.column_dimensions[col].width = w

    cl = _sorted(classes)

    def simple(ws, title, col, mx, rounding, fmt):
        _title(ws, 3, title)
        _headers(ws, 4, ["Sinf", "O'rtacha ball" if mx != C.MAX_GRADE else "O'rtacha baho", "Foiz %"], [10, 16, 12])
        for i, cls in enumerate(cl):
            rr = 5 + i
            _c(ws, rr, 1, cls)
            _c(ws, rr, 2, f"=IFERROR(ROUND(AVERAGEIFS(Malumot!${col}$2:${col}${lastd},Malumot!$A$2:$A${lastd},A{rr}),{rounding}),0)", fmt=fmt)
            _c(ws, rr, 3, f"=B{rr}*100/{mx}", fmt=PCT)
        rr = 5 + len(cl)
        _c(ws, rr, 1, "Umumiy", bold=True, fill=SFILL)
        _c(ws, rr, 2, f"=IFERROR(ROUND(AVERAGE(Malumot!${col}$2:${col}${lastd}),{rounding}),0)", bold=True, fmt=fmt)
        _c(ws, rr, 3, f"=B{rr}*100/{mx}", bold=True, fmt=PCT)
        _signatures(ws, rr, 3)

    simple(bs, f"BSB bo'yicha o'rtacha ball ({_q()})", "C", C.MAX_BSB, 0, "0")
    simple(cs, f"CHSB bo'yicha o'rtacha ball ({_q()})", "E", C.MAX_CHSB, 0, "0")
    simple(qs, f"Choraklik o'rtacha baho ({_q()})", "F", C.MAX_GRADE, 1, AVG)

    _title(hs, 7, f"O'rtacha ballar hisoboti ({_q()})")
    _headers(hs, 4, ["Sinf", "BSB\nball", "BSB\nfoiz %", "CHSB\nball", "CHSB\nfoiz %", "Chorak\nbaho", "Baho\nfoiz %"],
             [10, 11, 11, 11, 11, 11, 11])
    for i in range(len(cl) + 1):
        rr = 5 + i
        bold = i == len(cl)
        _c(hs, rr, 1, f"=BSB!A{rr}", bold=bold, fill=SFILL if bold else None)
        for col, (sh, src, fmt) in enumerate((("BSB", "B", "0"), ("BSB", "C", PCT), ("CHSB", "B", "0"),
                                              ("CHSB", "C", PCT), ("Chorak", "B", AVG), ("Chorak", "C", PCT)), 2):
            _c(hs, rr, col, f"={sh}!{src}{rr}", bold=bold, fmt=fmt)
    _signatures(hs, 5 + len(cl), 7)
    wb.save(path)


def recalc(paths) -> None:
    """Formulalar natijasini faylga saqlaydi, shunda fayl himoyalangan ko'rinishda ham, telefonda ham to'liq ko'rinadi."""
    import calc
    for p in paths:
        try:
            calc.embed(p)
        except Exception:  # noqa: BLE001 — hisoblab bo'lmasa, fayl formulalar bilan qoladi (Excelda o'zi hisoblanadi)
            import logging
            logging.getLogger(__name__).exception("calc.embed %s", p)


def build_combined(db: dict, outdir) -> list:
    """Umumiy 3 ta fayl: chorak natijalari, BSB papkasi, o'rtacha ballar hisoboti (hamma saqlangan sinflar)."""
    from pathlib import Path
    _Q.set(chorak.label(db.get("qkey")))
    out = Path(outdir)
    paths = [out / f"{_q().replace(' ', '_')}_natijalari.xlsx", out / "BSB_papkasi.xlsx", out / "Ortacha_ballar_hisoboti.xlsx"]
    build_quarter(db["classes"], paths[0])
    build_bsb_folder(db["classes"], db["bsb"], paths[1])
    build_averages(db["classes"], paths[2])
    return paths


def build_outputs(db: dict, classes: list, outdir) -> list:
    """Har bir sinf uchun alohida 2 ta fayl (natija + BSB), oxirida umumiy 3 ta fayl."""
    from pathlib import Path
    _Q.set(chorak.label(db.get("qkey")))
    out, paths = Path(outdir), []
    for cls in sorted(classes, key=class_sort_key):
        p1, p2 = out / f"{cls}_sinf_natijasi.xlsx", out / f"{cls}_sinf_BSB.xlsx"
        build_class_result(cls, db["classes"][cls], p1)
        build_class_bsb(cls, db["classes"][cls], db["bsb"].get(cls), p2)
        paths += [p1, p2]
    paths += build_combined(db, out)
    recalc(paths)
    return paths


def build_all(db: dict, cls: str, outdir) -> list:
    return build_outputs(db, [cls], outdir)
