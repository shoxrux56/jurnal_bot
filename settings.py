"""Admin paneldan o'zgartiriladigan sozlamalar (data/settings.json). .env faqat TELEGRAM_TOKEN va ADMIN_IDS uchun."""
import json
import os

import config as C

_F = C.DATA_DIR / "settings.json"


def _all() -> dict:
    try:
        return json.loads(_F.read_text("utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def get(key: str, default=None):
    return _all().get(key, default)


def put(key: str, value) -> None:
    d = _all()
    d[key] = value
    tmp = _F.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), "utf-8")
    os.replace(tmp, _F)
    apply()


def keys(kind: str) -> list[str]:
    """kind: 'groq' yoki 'or' — admin paneldan qo'shilgan kalitlar."""
    return list(get(f"{kind}_keys", []))


def mask(k: str) -> str:
    return k[:6] + "…" + k[-4:] if len(k) > 12 else "…"


def apply() -> None:
    """Saqlangan sozlamalarni config modulida amalga oshiradi (bot ishlayotganda ham darhol ta'sir qiladi)."""
    d = _all()
    for key, attr, cast in (("pay_card", "PAY_CARD", str), ("price_use", "PRICE_PER_USE", int), ("pack_n", "PACK_N", int),
                            ("price_pack", "PRICE_PACK", int), ("max_classes", "MAX_CLASSES", int),
                            ("free_uses", "FREE_USES", int), ("contact", "CONTACT", str)):
        if key in d:
            setattr(C, attr, cast(d[key]))
    C.GROQ_API_KEYS = list(dict.fromkeys(C.ENV_GROQ_KEYS + keys("groq")))
    C.OPENROUTER_API_KEYS = list(dict.fromkeys(C.ENV_OPENROUTER_KEYS + keys("or")))
    try:
        import openai_extractor
        openai_extractor.rebuild()
    except Exception:  # noqa: BLE001
        pass
