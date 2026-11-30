"""Foydalanuvchining BSB Excel faylidan 1-, 2-, 3-topshiriq ballarini o'qish.

Qoida: har bir varaq nomida (yoki tepadagi 6 qatorda) sinf nomi bo'ladi (masalan, "6-a").
Qatorda ism (kamida 2 so'z) topilsa, undan keyingi dastlabki 3 ta son = 1-, 2-, 3-topshiriq.
"""
import io
import re

from openpyxl import load_workbook

from names import fix_name, norm_class

_SKIP = ("f.i", "fish", "topshiriq", "o'quvchi", "oquvchi", "jami", "o'rtacha", "ortacha", "sinf", "maktab")


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        s = v.strip().replace(",", ".")
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _clean(x):
    return int(x) if isinstance(x, float) and x.is_integer() else x


def parse(data: bytes) -> dict[str, list[dict]]:
    wb = load_workbook(io.BytesIO(data), data_only=True)
    out: dict[str, list[dict]] = {}
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        cls = norm_class(ws.title)
        if not cls:
            for r in rows[:6]:
                for v in r:
                    if isinstance(v, str) and norm_class(v):
                        cls = norm_class(v)
                        break
                if cls:
                    break
        if not cls:
            continue
        found = []
        for r in rows:
            for i, v in enumerate(r):
                if not isinstance(v, str):
                    continue
                low = v.lower()
                words = re.findall(r"[^\W\d_]+", v)
                if len(words) < 2 or any(s in low for s in _SKIP):
                    continue
                nums = [n for n in (_num(x) for x in r[i + 1:]) if n is not None]
                if len(nums) >= 3:
                    found.append({"name": fix_name(v), "t1": _clean(nums[0]), "t2": _clean(nums[1]), "t3": _clean(nums[2])})
                break
        if found:
            out.setdefault(cls, []).extend(found)
    return out
