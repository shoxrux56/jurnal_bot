import re
from difflib import SequenceMatcher

_CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "'", "ь": "", "ы": "i", "э": "e", "ю": "yu",
    "я": "ya", "ў": "o'", "қ": "q", "ғ": "g'", "ҳ": "h",
}
_APOS = str.maketrans({"ʻ": "'", "ʼ": "'", "’": "'", "‘": "'", "`": "'", "´": "'"})


def translit(s: str) -> str:
    s = (s or "").translate(_APOS)
    return "".join(_CYR.get(ch, ch) for ch in s.lower())


def fix_name(raw: str) -> str:
    """Kirill -> lotin, ortiqcha belgilarni olib tashlash, har bir so'z bosh harf bilan."""
    s = re.sub(r"[^\w'\- ]", " ", translit(raw), flags=re.UNICODE)
    s = re.sub(r"\d+", " ", s).replace("_", " ")
    words = [w for w in s.split() if w]
    return " ".join(w[:1].upper() + w[1:] for w in words)


def norm(name: str) -> str:
    """Taqqoslash uchun: kichik harf, faqat harf-raqam."""
    return re.sub(r"[^a-z0-9]", "", translit(name))


def _key(name: str) -> str:
    toks = sorted(re.sub(r"[^a-z0-9 ]", "", translit(name)).split())
    return " ".join(toks)


def match_bsb(name: str, bsb_names: list[str], threshold: float = 0.8) -> str:
    """Ismni foydalanuvchining BSB faylidagi imloga moslaydi."""
    if not name or not bsb_names:
        return name
    k = _key(name)
    best, score = None, 0.0
    for cand in bsb_names:
        r = SequenceMatcher(None, k, _key(cand)).ratio()
        if r > score:
            best, score = cand, r
    return best if best and score >= threshold else name


_CLS_RE = re.compile(r"(\d{1,2})\s*[-–—]?\s*(?:sinf)?\s*([A-Za-zА-Яа-я])(?![A-Za-zА-Яа-я])", re.I)


def norm_class(text: str) -> str | None:
    m = _CLS_RE.search(text or "")
    if not m:
        return None
    letter = translit(m.group(2))[:1]
    return f"{int(m.group(1))}-{letter}"


def is_class_only(text: str) -> bool:
    return bool(re.fullmatch(r"\s*\d{1,2}\s*[-–—]?\s*(?:sinf)?\s*[A-Za-zА-Яа-я]\s*(?:sinf)?\s*", text or "", re.I))


def class_sort_key(c: str):
    m = re.match(r"(\d+)-(.*)", c)
    return (int(m.group(1)), m.group(2)) if m else (999, c)


def free_class(text: str) -> str | None:
    """Sinf nomi: oddiy "6-a" bo'lsa normallashtiriladi, boshqacha yozilsa o'qituvchi yozganicha
    (Excel varaq/fayl nomiga yaroqsiz belgilarsiz, 25 belgigacha) qabul qilinadi."""
    t = (text or "").strip()
    if is_class_only(t):
        return norm_class(t)
    t = re.sub(r"[\\/*?:\[\]'\"<>|\n\r\t]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()[:25].strip()
    t = re.sub(r"(?i)\s*sinf$", "", t).strip()
    return t or None
