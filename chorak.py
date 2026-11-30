"""Chorakni sanadan o'zi aniqlash. Kalendar: har chorakning boshlanish sanasi (CHORAK_KALENDAR, yiliga bir marta yangilanadi)."""
import datetime

import config as C


def _starts() -> list[datetime.date]:
    return [datetime.date.fromisoformat(x) for x in C.CHORAK_KALENDAR]


def current(today: datetime.date | None = None) -> tuple[int, str]:
    """(chorak raqami, kalit). Qoida: boshlangan oxirgi chorak (ta'til paytida ham o'sha chorak natijalari tayyorlanadi).
    Kalit yil bilan birga: '2026-2' (2026/27 o'quv yilining 2-choragi)."""
    today = today or datetime.date.today()
    st = _starts()
    year = st[0].year
    done = [i for i, d in enumerate(st) if d <= today]
    if not done:  # yangi o'quv yilidan oldingi yoz: o'tgan yilning 4-choragi
        return 4, f"{year - 1}-4"
    n = done[-1] + 1
    return n, f"{year}-{n}"


def label(key: str | None) -> str:
    return f"{key.split('-')[1]}-chorak" if key else C.QUARTER


def year_of(key: str) -> str:
    return key.split("-")[0]
