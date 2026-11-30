import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
# "groq", "openrouter" (bepul API; vergul bilan ikkalasi: avval birinchisi, limitga tushsa keyingisi),
# "ocr" (bepul offlayn EasyOCR), "claude" (pullik)
PROVIDERS = [p for p in os.getenv("PROVIDER", "groq,openrouter").lower().replace(" ", "").split(",") if p]


def _list(name, default):
    return [m for m in os.getenv(name, default).replace(" ", "").split(",") if m]


GROQ_API_KEYS = _list("GROQ_API_KEYS", os.getenv("GROQ_API_KEY", ""))  # vergul bilan istalgancha
GROQ_MODELS = _list("GROQ_MODELS", "qwen/qwen3.8-27b")  # to'g'ri nom: console.groq.com/docs/vision
OPENROUTER_API_KEYS = _list("OPENROUTER_API_KEYS", os.getenv("OPENROUTER_API_KEY", ""))
OPENROUTER_MODELS = _list("OPENROUTER_MODELS", "openrouter/free")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")

# Kaliti yo'q provayderlar ro'yxatdan chiqariladi. Kalitlar botdagi /admin paneldan ham qo'shiladi (settings.py)
_keys = {"groq": GROQ_API_KEYS, "openrouter": OPENROUTER_API_KEYS, "claude": ANTHROPIC_API_KEY, "ocr": "ok"}
PROVIDERS = [p for p in PROVIDERS if _keys.get(p)]
PROVIDER = PROVIDERS[0] if PROVIDERS else "groq"
ENV_GROQ_KEYS, ENV_OPENROUTER_KEYS = list(GROQ_API_KEYS), list(OPENROUTER_API_KEYS)

OCR_LANGS = [x for x in os.getenv("OCR_LANGS", "ru,en").replace(" ", "").split(",") if x]
_gpu = os.getenv("OCR_GPU", "").lower()
OCR_GPU = None if _gpu == "" else _gpu in ("1", "true", "yes")  # None = avtomatik
OCR_MIN_CONF = float(os.getenv("OCR_MIN_CONF", "0.5"))  # shundan past ishonchli qator "xira" deb belgilanadi
BLUR_MIN = float(os.getenv("BLUR_MIN", "60"))           # Laplacian dispersiyasi; past bo'lsa rasm xira

# Bo'sh bo'lsa hamma foydalana oladi. API pulini asrash uchun o'z Telegram ID'ingizni yozing.
ALLOWED = {int(x) for x in os.getenv("ALLOWED_USER_IDS", "").replace(" ", "").split(",") if x}

ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x}  # limitsiz
MONTH_LIMIT = int(os.getenv("MONTH_LIMIT", "100"))  # bir foydalanuvchi oyiga ko'pi bilan nechta sinf (suiste'moldan himoya)
# Chorak sanadan o'zi aniqlanadi. 4 ta boshlanish sanasi (1..4-chorak), har o'quv yili boshida yangilanadi.
# Hozirgi: 2026/2027 (Xalq ta'limi vazirligi kalendari). Birinchi ishlatilgan chorak bepul, keyingilari har biri uchun bir marta to'lov.
CHORAK_KALENDAR = [x.strip() for x in os.getenv("CHORAK_KALENDAR", "2026-09-02,2026-11-10,2027-01-11,2027-03-28").split(",") if x.strip()]
PRICE_PER_USE = int(os.getenv("PRICE_PER_USE", "12000"))  # 1 marta narxi
PACK_N = int(os.getenv("PACK_N", "3"))  # paket: necha marta
PRICE_PACK = int(os.getenv("PRICE_PACK", "25000"))  # paket narxi  # bir marta foydalanish narxi (so'm)
FREE_USES = int(os.getenv("FREE_USES", "1"))  # yangi foydalanuvchiga nechta bepul foydalanish
PAY_CARD = os.getenv("PAY_CARD", "")  # to'lov qabul qiladigan karta raqami va egasi
MAX_PHOTOS = int(os.getenv("MAX_PHOTOS", "10"))  # bir foydalanishda jami rasm soni
MAX_CLASSES = int(os.getenv("MAX_CLASSES", "15"))  # bir foydalanish (seans)da ko'pi bilan nechta sinf
SESSION_HOURS = int(os.getenv("SESSION_HOURS", "48"))  # seans ochilgandan keyin necha soat amal qiladi
CONTACT = os.getenv("CONTACT", "admin")          # limit tugaganda ko'rsatiladigan aloqa (masalan @username)

DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

SCHOOL = os.getenv("SCHOOL", "Jondor tuman 21-maktab")
SUBJECT = os.getenv("SUBJECT", "Texnologiya fani")
TEACHER = os.getenv("TEACHER", "S.Jo'rayeva")
QUARTER = os.getenv("QUARTER", "1-chorak")

MAX_BSB, MAX_FB, MAX_CHSB, MAX_TOTAL, MAX_GRADE = 50, 10, 40, 100, 5

# BSB bo'yicha "o'zlashtirdi" chegarasi (foizda). 3 bahoning quyi chegarasi: 55%.
PASS_PERCENT = 55

SIGNATURES = [
    "O'IBDO' — H.Rustamova",
    "Metodbirlashma rahbari — D.Rajabova, F.Norova",
    "Fan o'qituvchisi — S.Jo'rayeva",
]

AUTO_WAIT = int(os.getenv("AUTO_WAIT", "10"))  # oxirgi rasmdan keyin necha soniya kutib, o'qishni boshlash
