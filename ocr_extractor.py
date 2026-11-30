"""Bepul, offlayn o'quvchi: EasyOCR + OpenCV.

Ish tartibi: rasm → tekislash → OCR (so'z qutilari) → sarlavhadagi BSB/FB/CHSB/baho
ustunlari x-koordinatasi bo'yicha → qatorlarga ajratish → har bir qatordan ism va ballar.
Sarlavha topilmasa, har qatordagi oxirgi 4 ta son = BSB, FB, CHSB, baho deb olinadi.
"""
import asyncio
import io
import logging
import re
import statistics

import cv2
import numpy as np
from PIL import Image, ImageOps

import config as C

log = logging.getLogger(__name__)
_reader = None
_lock = asyncio.Lock()

HEAD_KEYS = {
    "bsb": ("bsb", "бсб"),
    "fb": ("fb", "фб"),
    "chsb": ("chsb", "csb", "чсб"),
}
GRADE_PREFIX = ("baho", "baxo", "chorak", "choraklik", "оценк", "четверт")
SKIP_WORDS = ("bsb", "fb", "chsb", "baho", "chorak", "jami", "o'rtacha", "ortacha", "f.i", "fish", "sinf", "o'quvchi",
              "oquvchi", "бсб", "фб", "чсб", "оценк", "итог", "ф.и", "фио")


def get_reader():
    global _reader
    if _reader is None:
        import easyocr
        gpu = C.OCR_GPU
        if gpu is None:
            try:
                import torch
                gpu = torch.cuda.is_available()
            except Exception:  # noqa: BLE001
                gpu = False
        _reader = easyocr.Reader(C.OCR_LANGS, gpu=gpu, verbose=False)
    return _reader


# ------------------------------------------------------------------ rasm tayyorlash
def load_image(raw: bytes) -> np.ndarray:
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    arr = np.array(img)
    h, w = arr.shape[:2]
    if w < 1600:  # mayda rasmni kattalashtirish OCR'ni yaxshilaydi
        k = 1600 / w
        arr = cv2.resize(arr, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    elif w > 3000:
        k = 3000 / w
        arr = cv2.resize(arr, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    return arr


def deskew(arr: np.ndarray) -> tuple[np.ndarray, float]:
    """Jadval chiziqlari bo'yicha qiyalikni topib, to'g'rilaydi."""
    try:
        gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
        edges = cv2.Canny(gray, 60, 160)
        lines = cv2.HoughLinesP(edges, 1, np.pi / 360, 200, minLineLength=arr.shape[1] // 4, maxLineGap=15)
        if lines is None:
            return arr, 0.0
        angles = []
        for x1, y1, x2, y2 in lines[:, 0]:
            a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
            if abs(a) < 15:
                angles.append(a)
        if not angles:
            return arr, 0.0
        ang = float(np.median(angles))
        if abs(ang) < 0.4:
            return arr, ang
        h, w = arr.shape[:2]
        M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0)
        return cv2.warpAffine(arr, M, (w, h), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255)), ang
    except Exception:  # noqa: BLE001
        return arr, 0.0


def quality_of(raw_arr: np.ndarray, angle: float) -> tuple[str, str]:
    gray = cv2.cvtColor(raw_arr, cv2.COLOR_RGB2GRAY)
    sharp = cv2.Laplacian(gray, cv2.CV_64F).var()
    h, w = gray.shape
    if sharp < C.BLUR_MIN:
        return "blurry", f"aniqlik={sharp:.0f}"
    if abs(angle) > 6:
        return "tilted", f"qiyalik={angle:.1f}°"
    return "good", f"aniqlik={sharp:.0f}"


# ------------------------------------------------------------------ OCR natijasini tahlil qilish
class Item:
    __slots__ = ("x0", "x1", "y0", "y1", "cx", "cy", "h", "text", "conf")

    def __init__(self, box, text, conf):
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        self.x0, self.x1, self.y0, self.y1 = min(xs), max(xs), min(ys), max(ys)
        self.cx, self.cy, self.h = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2, self.y1 - self.y0
        self.text, self.conf = text.strip(), float(conf)


_DIGIT_FIX = str.maketrans({"O": "0", "o": "0", "О": "0", "о": "0", "l": "1", "I": "1", "|": "1", "!": "1"})


def to_num(t: str):
    s = t.strip().replace(",", ".").translate(_DIGIT_FIX)
    if re.fullmatch(r"\d{1,3}(\.\d+)?", s):
        v = float(s)
        return int(v) if v.is_integer() else v
    return None


def is_num(t: str) -> bool:
    return to_num(t) is not None


def head_key(text: str):
    t = re.sub(r"[^\w]", "", text.lower())
    for k, names in HEAD_KEYS.items():
        if t in names:
            return k
    if any(t.startswith(p) for p in GRADE_PREFIX) and len(t) <= 14:
        return "grade"
    return None


def group_rows(items: list[Item]) -> list[list[Item]]:
    if not items:
        return []
    med = statistics.median(i.h for i in items) or 10
    items = sorted(items, key=lambda i: i.cy)
    rows, cur = [], [items[0]]
    for it in items[1:]:
        ref = statistics.mean(i.cy for i in cur)
        if abs(it.cy - ref) <= 0.6 * med:
            cur.append(it)
        else:
            rows.append(sorted(cur, key=lambda i: i.x0))
            cur = [it]
    rows.append(sorted(cur, key=lambda i: i.x0))
    return rows


def find_columns(items: list[Item]) -> dict[str, tuple[float, float]]:
    cols: dict[str, tuple[float, float]] = {}
    for it in sorted(items, key=lambda i: i.cx):  # o'ngdagisi yutadi: choraklik ustunlar odatda oxirida
        k = head_key(it.text)
        if k:
            cols[k] = (it.x0, it.x1)
    return cols


def _dist(x: float, span: tuple[float, float]) -> float:
    return 0.0 if span[0] <= x <= span[1] else min(abs(x - span[0]), abs(x - span[1]))


def parse_rows(rows: list[list[Item]], cols: dict[str, float]):
    students, notes = [], []
    use_cols = all(k in cols for k in ("bsb", "fb", "chsb"))
    if use_cols:
        keys = [k for k in ("bsb", "fb", "chsb", "grade") if k in cols]
        spans = sorted(cols[k] for k in keys)
        gaps = [b[0] - a[1] for a, b in zip(spans, spans[1:])]
        tol = max(20.0, 0.5 * (min(gaps) if gaps and min(gaps) > 0 else 40))
        name_limit = min(sp[0] for sp in spans)
    else:
        notes.append("Sarlavha (BSB/FB/CHSB) topilmadi: oxirgi 4 ta son ustun deb olindi")

    for row in rows:
        text_all = " ".join(i.text for i in row).lower()
        if any(w in text_all for w in SKIP_WORDS) and not any(is_num(i.text) and i.cx > 0 for i in row[2:3]):
            if sum(is_num(i.text) for i in row) < 3:
                continue
        nums = [i for i in row if is_num(i.text)]
        vals = {"bsb": None, "fb": None, "chsb": None, "grade": None}
        low_conf = False
        if use_cols:
            name_items = [i for i in row if not is_num(i.text) and i.cx < name_limit and re.search(r"[^\W\d_]", i.text)]
            no_item = next((i for i in row if is_num(i.text) and i.cx < name_limit and i.x0 <= row[0].x0 + 1), None)
            for it in nums:  # har bir son eng yaqin sarlavha ustuniga tegishli
                k = min(keys, key=lambda kk: _dist(it.cx, cols[kk]))
                if _dist(it.cx, cols[k]) <= tol and vals[k] is None:
                    vals[k] = to_num(it.text)
                    low_conf |= it.conf < C.OCR_MIN_CONF
        else:
            if len(nums) < 4:
                continue
            tail = nums[-4:]
            for k, it in zip(("bsb", "fb", "chsb", "grade"), tail):
                vals[k] = to_num(it.text)
                low_conf |= it.conf < C.OCR_MIN_CONF
            first_tail_x = tail[0].x0
            name_items = [i for i in row if i.x1 <= first_tail_x and not is_num(i.text) and re.search(r"[^\W\d_]", i.text)]
            no_item = next((i for i in row if is_num(i.text) and i is row[0]), None)

        name = " ".join(i.text for i in name_items).strip()
        if len(re.findall(r"[^\W\d_]+", name)) < 2:
            continue
        low_conf |= any(i.conf < C.OCR_MIN_CONF for i in name_items)
        if vals["grade"] not in (2, 3, 4, 5):
            if vals["grade"] is not None:
                low_conf = True
            vals["grade"] = None
        no = to_num(no_item.text) if no_item else None
        students.append({
            "no": int(no) if isinstance(no, (int, float)) and no == int(no) else None,
            "name": name, **vals, "jami": None, "unclear": bool(low_conf),
        })
    return students, notes


def read_one(raw: bytes) -> dict:
    arr = load_image(raw)
    arr, angle = deskew(arr)
    q, qnote = quality_of(arr, angle)
    results = get_reader().readtext(arr, detail=1, paragraph=False, width_ths=0.4)
    items = [Item(b, t, c) for b, t, c in results if t.strip()]
    cols = find_columns(items)
    rows = group_rows(items)
    students, notes = parse_rows(rows, cols)
    notes.append(qnote)
    if not students:
        notes.append("Qatorlar topilmadi")
    sinf = None
    for it in items:  # "6-a sinf" kabi yozuvni qidirish
        mm = re.search(r"(\d{1,2})\s*[-–]?\s*([A-Za-zА-Яа-я])\s*(?:sinf|синф|класс)", it.text, re.I)
        if mm:
            sinf = f"{mm.group(1)}-{mm.group(2)}"
            break
    return {"students": students, "quality": q, "notes": "; ".join(notes), "sinf": sinf}


async def extract_all(images: list[bytes]) -> list[dict]:
    async with _lock:  # EasyOCR reader parallel chaqiruvga mo'ljallanmagan
        out = []
        for b in images:
            out.append(await asyncio.to_thread(read_one, b))
        return out
