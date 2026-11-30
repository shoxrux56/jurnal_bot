# Jurnal bot

Jurnal rasmlari → OCR (EasyOCR + OpenCV, bepul) yoki Claude → tekshiruv → formulali Excel fayllar.

`PROVIDER=groq,openrouter` (standart): bepul API'lar, avval Groq, limitga tushsa OpenRouter. Kalitlar: console.groq.com va openrouter.ai. `PROVIDER=ocr` — offlayn EasyOCR (katta, ~2 GB; kutubxonalarini requirements.txt'da izohdan chiqaring). `PROVIDER=claude` — pullik, eng aniq.

## Ishga tushirish
```
pip install -r requirements.txt
cp .env.example .env     # TELEGRAM_TOKEN va GROQ_API_KEYS / OPENROUTER_API_KEYS (vergul bilan bir nechta) ni yozing
python bot.py
```
Railway: shu papkani deploy qiling, Variables'ga `.env` dagi qiymatlarni kiriting, `DATA_DIR=/data` va /data ga volume ulang (aks holda qayta ishga tushganda saqlangan sinflar yo'qoladi).

## Foydalanish
1. BSB faylini (.xlsx) botga bir marta yuboring (varaq nomi = sinf: `6-a`).
2. Sinf rasmlarini yuboring → `6-a` deb yozing → `/tayyor`.
3. Bot 5 ta fayl qaytaradi; keyingi sinfda birgalikdagi fayllar yangilanadi.

## Sozlamalar (config.py / env)
SCHOOL, SUBJECT, TEACHER, QUARTER, PASS_PERCENT (BSB "o'zlashtirdi" chegarasi, hozir 55%).
