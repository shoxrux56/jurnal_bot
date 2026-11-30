# Jurnal bot (BSB Hisobchi)

Elektron jurnal rasmlari → AI o'qiydi (Groq / OpenRouter, bepul API) → tekshiruv → formulali Excel fayllar.

## Ishga tushirish
`.env` ga faqat ikkita qiymat yoziladi:
```
TELEGRAM_TOKEN=...
ADMIN_IDS=sizning_telegram_id
```
```
pip install -r requirements.txt
python bot.py          # hostingda: main.py
```

## Sozlash (botning ichidan)
Admin botga `/admin` yozadi: karta raqami, narxlar, limitlar, aloqa, Groq va OpenRouter kalitlari (istalgancha) shu paneldan kiritiladi.
Sozlamalar `data/settings.json` da saqlanadi; hosting qayta o'rnatilganda yo'qolmasligi uchun `data/` papkasidan zaxira oling.

## Foydalanuvchi uchun
1. «Sinf qo'shish» → chorak → sinf nomi → rasmlar → «Bo'ldi» → «Ha».
2. Hamma sinf tugagach «Tugatish» → Excel fayllar keladi.
3. Birinchi foydalanish bepul, keyin to'lov (chek rasmini yuboradi, admin «Ha» bosadi).
