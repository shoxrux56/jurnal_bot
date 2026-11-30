import asyncio
import html as _h
import functools
import logging
from telegram.error import BadRequest
import re
import tempfile

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

import bsbfile
import chorak as ch
import config as C
import excel_out
import settings
import storage
from provider import extract_all
from names import class_sort_key, free_class, is_class_only, norm_class
from validate import process

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bot")
logging.getLogger("httpx").setLevel(logging.WARNING)  # httpx so'rov manzilini (bot tokeni bilan) logga yozmasin
logging.getLogger("httpcore").setLevel(logging.WARNING)

HELP = (
    "Assalomu alaykum! Men elektron jurnal rasmidan Excel hisobot tayyorlayman.\n\n"
    "Qanday ishlatiladi:\n"
    "1️⃣ «➕ Sinf qo'shish» tugmasini bosing.\n"
    "2️⃣ Chorakni tanlang (1–4-chorak).\n"
    "3️⃣ Sinf nomini yozing (masalan: 6-a).\n"
    "4️⃣ Shu sinfning jurnal rasmlarini yuboring (10 tagacha, aniq va to'liq). Rasmlar tugagach «✅ Bo'ldi»ni bosing.\n"
    "5️⃣ Men o'qiganimni ko'rsataman: to'g'ri bo'lsa «Ha»ni bosing.\n"
    "6️⃣ Boshqa sinf bo'lsa, yana «Sinf qo'shish». Hamma sinf tugagach (15 tagacha) «🏁 Tugatish»ni bosing, Excel fayllar keladi.\n\n"
    "💡 BSB .xlsx faylingiz bo'lsa, shuni ham yuboring: 1-, 2-, 3-topshiriq ballari to'ladi.\n"
    "🎁 Birinchi foydalanish bepul. Keyin: /tolov. Qolgan limit: /limit. Do'st taklif qilish: /taklif"
)


def menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("➕ Sinf qo'shish", callback_data="next"),
                                  InlineKeyboardButton("🏁 Tugatish", callback_data="natija")]])


def guard(fn):
    @functools.wraps(fn)
    async def wrapper(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if C.ALLOWED and update.effective_user.id not in C.ALLOWED:
            await update.effective_message.reply_text(f"Ruxsat yo'q. Sizning ID: {update.effective_user.id}")
            return
        storage.touch(update.effective_user.id)
        return await fn(update, ctx)
    return wrapper


@guard
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if ctx.args and ctx.args[0].startswith("ref_") and ctx.args[0][4:].isdigit():
        storage.set_referrer(update.effective_user.id, int(ctx.args[0][4:]))
    extra = "\n\n⚙️ Admin paneli: /admin" if is_admin(update.effective_user.id) else ""
    await update.message.reply_text(HELP + extra, reply_markup=menu())


def switch_quarter(db: dict, new_key: str) -> None:
    """Joriy chorak ma'lumotlarini arxivga qo'yib, new_key ning arxivdagi ma'lumotini (bo'lsa) qaytaradi."""
    old = db.get("qkey")
    arch = db.setdefault("archive", {})
    if old:
        arch[old] = {"classes": db["classes"], "bsb": db["bsb"]}
    restored = arch.pop(new_key, {"classes": {}, "bsb": {}})
    db["classes"], db["bsb"], db["qkey"] = restored["classes"], restored["bsb"], new_key


def load_db(uid: int) -> dict:
    """Foydalanuvchi bazasi; kalendar bo'yicha yangi chorak boshlangan bo'lsa, o'zi yangi chorakka o'tadi."""
    db = storage.load(uid)
    cur = ch.current()[1]
    if db.get("cal") != cur:
        switch_quarter(db, cur)
        db["cal"] = cur
        storage.save(uid, db)
    return db


def is_admin(uid: int) -> bool:
    return uid in C.ADMIN_IDS


def _sum(x: int) -> str:
    return f"{x:,}".replace(",", " ")


def pay_text() -> str:
    return (f"💳 Bepul foydalanish tugadi.\n"
            f"• 1 marta (15 tagacha sinf) — {_sum(C.PRICE_PER_USE)} so'm\n"
            f"• {C.PACK_N} marta — {_sum(C.PRICE_PACK)} so'm (tejamli)\n\n"
            + (f"Karta: {C.PAY_CARD}\n\n" if C.PAY_CARD else f"To'lov uchun bog'laning: {C.CONTACT}\n\n")
            + "Qaysi biri kerak? Tanlang, keyin to'lov chekini (skrinshot) yuboring.")


def pay_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(f"1 marta — {_sum(C.PRICE_PER_USE)}", callback_data="pay1"),
                                  InlineKeyboardButton(f"{C.PACK_N} marta — {_sum(C.PRICE_PACK)}", callback_data="payN")]])


async def need_pay(update: Update, ctx: ContextTypes.DEFAULT_TYPE, m) -> None:
    await m.reply_text(pay_text(), reply_markup=pay_kb() if (C.PAY_CARD and C.ADMIN_IDS) else None)


async def on_pay(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    n = 1 if q.data == "pay1" else C.PACK_N
    ctx.user_data["await_receipt"] = n
    price = C.PRICE_PER_USE if n == 1 else C.PRICE_PACK
    await q.message.reply_text(f"✅ {n} marta — {_sum(price)} so'm.\nKartaga o'tkazing: {C.PAY_CARD}\n\nKeyin chek (skrinshot) rasmini shu yerga yuboring.")


def can_start(uid: int, db: dict) -> tuple[bool, str]:
    """(mumkinmi, sabab): 'full' — bir foydalanishdagi sinflar limiti to'ldi; 'pay' — foydalanish qolmagan."""
    if is_admin(uid):
        return True, ""
    if len(db["classes"]) >= C.MAX_CLASSES:
        return False, "full"
    if storage.session(uid) or storage.can_use(uid):
        return True, ""
    return False, "pay"


async def deny(update: Update, ctx: ContextTypes.DEFAULT_TYPE, m, why: str) -> None:
    if why == "full":
        await m.reply_text(f"Bir foydalanishda {C.MAX_CLASSES} tagacha sinf ishlanadi, limit to'ldi. "
                           "«🏁 Tugatish»ni bosib fayllarni oling, keyin yangi ish boshlang.", reply_markup=menu())
    else:
        await need_pay(update, ctx, m)


async def _send_receipt(update: Update, ctx: ContextTypes.DEFAULT_TYPE, n: int = 1):
    m, u = update.message, update.effective_user
    if not C.ADMIN_IDS:
        await m.reply_text(f"Chekni qabul qiladigan admin sozlanmagan. Aloqa: {C.CONTACT}")
        return
    price = C.PRICE_PER_USE if n == 1 else C.PRICE_PACK
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Ha", callback_data=f"ap|{u.id}|{n}|{m.message_id}"),
                                InlineKeyboardButton("❌ Yo'q", callback_data=f"ar|{u.id}|{n}|{m.message_id}")]])
    cap = f"💳 To'lov cheki\n{u.full_name} (ID {u.id})\nPaket: {n} marta ({_sum(price)} so'm)\n\nTo'lov kelganmi?"
    for admin in C.ADMIN_IDS:
        await ctx.bot.copy_message(admin, m.chat_id, m.message_id, caption=cap, reply_markup=kb)
    await m.reply_text("✅ Chek adminga yuborildi. Tasdiqlangach sizga xabar keladi.")


@guard
async def on_image(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    m = update.message
    n = ctx.user_data.pop("await_receipt", 0)
    if n:
        await _send_receipt(update, ctx, int(n))
        return
    ok, why = can_start(update.effective_user.id, load_db(update.effective_user.id))
    if not ok:
        await deny(update, ctx, m, why)
        return
    f = await (m.photo[-1] if m.photo else m.document).get_file()
    data = bytes(await f.download_as_bytearray())
    photos = ctx.user_data.setdefault("photos", [])
    if len(photos) >= C.MAX_PHOTOS:
        await m.reply_text(f"Bir sinfga ko'pi bilan {C.MAX_PHOTOS} ta rasm. Biroz kuting.")
        return
    photos.append(data)
    if not ctx.user_data.get("chorak"):
        if len(photos) == 1:
            await m.reply_text("📷 Rasm qabul qilindi. Qaysi chorak bo'yicha ishlaymiz?", reply_markup=chorak_kb())
        return
    if not ctx.user_data.get("cls"):
        if len(photos) == 1:
            await m.reply_text("📷 Rasm qabul qilindi. Bu qaysi sinf? Sinf nomini o'zingiz xohlagancha yozing (masalan: 6-a)")
        return
    await m.reply_text(f"📷 {len(photos)}-rasm qabul qilindi. Boshqa rasm bormi? Bo'lsa yuboring, yo'q bo'lsa «Bo'ldi»ni bosing.",
                       reply_markup=done_kb())


def done_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("✅ Bo'ldi", callback_data="done")]])


async def on_done(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if ctx.user_data.get("busy"):
        return
    if not ctx.user_data.get("photos"):
        await q.message.reply_text("Hali rasm yo'q. Sinf rasmlarini yuboring.")
        return
    if not ctx.user_data.get("cls"):
        await q.message.reply_text("Sinf nomini o'zingiz xohlagancha yozing (masalan: 6-a)")
        return
    try:
        await auto_process(update, ctx)
    except Exception as e:  # noqa: BLE001
        log.exception("auto_process")
        ctx.user_data["busy"] = False
        await q.message.reply_text(f"❌ Xatolik: {type(e).__name__}: {str(e)[:200]}\nRasmlarni qayta yuboring.")


def _jami(s: dict):
    parts = [s.get("bsb"), s.get("fb"), s.get("chsb")]
    return None if any(p is None for p in parts) else sum(parts)


def _table(students: list[dict]) -> list[str]:
    """O'qilgan natijani o'qituvchiga ko'rsatish uchun matn jadvali (35 qatordan bo'laklarga)."""
    def v(x):
        return "?" if x is None else str(x)
    lines = [f"{'№':>2} {'F.I.Sh.':<24} {'BSB':>3} {'FB':>3} {'CH':>3} {'Jami':>4} {'B':>2}"]
    for s in students:
        lines.append(f"{v(s.get('no')):>2} {(s.get('name') or '— o‘qilmadi —')[:24]:<24} {v(s.get('bsb')):>3} {v(s.get('fb')):>3} "
                     f"{v(s.get('chsb')):>3} {v(_jami(s)):>4} {v(s.get('grade')):>2}")
    return ["\n".join(lines[i:i + 36]) for i in range(0, len(lines), 36)]


async def auto_process(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    m, uid = update.effective_message, update.effective_user.id
    photos, cls = ctx.user_data.get("photos", []), ctx.user_data.get("cls")
    if not photos or not cls:
        return
    ctx.user_data["busy"] = True
    try:
        await m.reply_text(f"⏳ {cls} sinf: {len(photos)} ta rasm o'qilmoqda...")
        try:
            pages = await extract_all(photos)
        except Exception as e:  # noqa: BLE001
            log.exception("extract")
            await m.reply_text(f"❌ Rasmlarni o'qishda xato: {e}\nBir ozdan keyin rasmlarni qayta yuboring.")
            ctx.user_data["photos"] = []
            return
        ctx.user_data["photos"] = []
        db = load_db(uid)
        students, warns = process(pages, db["bsb"].get(cls, []))
        if not students:
            await m.reply_text("❌ Rasmdan o'quvchi topa olmadim. Iltimos, jurnalni aniq, to'liq va yorug' qilib qayta tushiring.")
            return
        ctx.user_data["draft"] = {"cls": cls, "students": students}
        await m.reply_text(f"👀 {cls} sinf: {len(students)} ta o'quvchi o'qidim. Mana shu:")
        for chunk in _table(students):
            await m.reply_text(f"<pre>{_h.escape(chunk)}</pre>", parse_mode="HTML")
        if warns:
            await m.reply_text(f"🔎 Diqqat ({len(warns)} ta):")
            await _send_chunks(m, warns)
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Ha, to'g'ri", callback_data="ok"),
                                    InlineKeyboardButton("❌ Yo'q", callback_data="no")]])
        await m.reply_text("Rasmdagi bilan solishtiring. To'g'rimi?", reply_markup=kb)
    finally:
        ctx.user_data["busy"] = False


async def on_confirm(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid, m = update.effective_user.id, q.message
    draft = ctx.user_data.pop("draft", None)
    if not draft:
        await m.reply_text("Bu natija allaqachon hal qilingan. Sinf rasmlarini yuboring.")
        return
    cls = draft["cls"]
    if q.data == "no":
        ctx.user_data["cls"] = cls
        await m.reply_text(f"Tushunarli. {cls} sinfning to'g'ri va aniq rasmlarini qaytadan yuboring "
                           "(yaqinroq, tik, yorug'; kesilgan yoki xira joy bo'lmasin).")
        return
    db = load_db(uid)
    db["classes"][cls] = draft["students"]
    storage.save(uid, db)
    storage.add_used(uid)
    if not is_admin(uid) and storage.session_add(uid, cls):
        ref = storage.reward_referrer(uid)
        if ref:
            try:
                await ctx.bot.send_message(ref, "🎁 Taklif qilgan do'stingiz botdan foydalandi: hisobingizga 1 ta bepul foydalanish qo'shildi.")
            except Exception:  # noqa: BLE001
                pass
    ctx.user_data["cls"] = None
    note = "" if db["bsb"].get(cls) else (
        "\n\n📎 Shu sinfning BSB .xlsx faylini ham yuborishingiz mumkin (1-, 2-, 3-topshiriq ballari uchun). "
        "Rasm ham, fayl ham yuboravering, o'zim ajratib olaman.")
    kb = menu()
    await m.reply_text(
        f"✅ {cls} saqlandi. Tayyor sinflar: {len(db['classes'])} ta.{note}\n\n"
        "➕ Yana sinf bo'lsa «Sinf qo'shish»ni bosing.\n"
        "🏁 «Tugatish»ni faqat BARCHA sinflarni qo'shib bo'lgandan keyin bosing, shunda fayllar beriladi.",
        reply_markup=kb)


def chorak_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(f"{i}-chorak", callback_data=f"ch{i}") for i in (1, 2, 3, 4)]])


async def on_next(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    ok, why = can_start(update.effective_user.id, load_db(update.effective_user.id))
    if not ok:
        await deny(update, ctx, q.message, why)
        return
    if not ctx.user_data.get("chorak"):
        await q.message.reply_text("Qaysi chorak bo'yicha ishlaymiz?", reply_markup=chorak_kb())
        return
    await q.message.reply_text("Sinf nomini o'zingiz xohlagancha yozing (masalan: 6-a). Keyin shu sinfning jurnal rasmlarini yuboring (10 tagacha, aniq va to'liq).")


async def on_chorak(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    n = int(q.data[2])
    uid = update.effective_user.id
    db = load_db(uid)
    db["qkey"] = f"{ch.year_of(db.get('qkey') or ch.current()[1])}-{n}"
    db["cal"] = ch.current()[1]  # chorakni o'qituvchi tanladi: kalendar uni o'zgartirmasin
    storage.save(uid, db)
    ctx.user_data["chorak"] = n
    cls, np_ = ctx.user_data.get("cls"), len(ctx.user_data.get("photos", []))
    if cls and np_:
        await q.message.reply_text(f"{n}-chorak. Sinf: {cls}. {np_} ta rasm bor. Boshqa rasm bormi? Bo'lsa yuboring, yo'q bo'lsa «Bo'ldi»ni bosing.", reply_markup=done_kb())
    elif cls:
        await q.message.reply_text(f"{n}-chorak. Sinf: {cls}. Endi shu sinfning jurnal rasmlarini yuboring (10 tagacha, aniq va to'liq).")
    else:
        await q.message.reply_text(f"{n}-chorak. Sinf nomini o'zingiz xohlagancha yozing (masalan: 6-a). Keyin shu sinfning jurnal rasmlarini yuboring.")


@guard
async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""
    what = ctx.user_data.get("await_set")
    if what and is_admin(update.effective_user.id):
        await admin_input(update, ctx, what)
        return
    low = text.lower()
    if any(k in low for k in ("token=", "api_key", "gsk_", "sk-or-", "admin_ids=", "pay_card=")):
        try:
            await update.message.delete()
        except Exception:  # noqa: BLE001
            pass
        await update.effective_chat.send_message("⚠️ Xabaringizda maxfiy kalitlar bor edi, o'chirdim. Bunday narsalarni hech kimga yubormang: darhol yangilab oling.")
        return
    if "\n" in text.strip() or len(text.strip()) > 20:
        await update.message.reply_text("Sinf nomi qisqa bo'lsin (20 belgigacha, bir qatorda), masalan: 6-a")
        return
    cls = free_class(text)
    if not cls:
        await update.message.reply_text("Sinf nomini yozing (istalgancha, masalan: 6-a yoki 5-sinf Alfa). Yordam: /start")
        return
    ctx.user_data["cls"] = cls
    if not ctx.user_data.get("chorak"):
        await update.message.reply_text("Qaysi chorak bo'yicha ishlaymiz?", reply_markup=chorak_kb())
        return
    n = len(ctx.user_data.get("photos", []))
    if n:
        await update.message.reply_text(f"Sinf: {cls}. {n} ta rasm bor. Boshqa rasm bormi? Bo'lsa yuboring, yo'q bo'lsa «Bo'ldi»ni bosing.",
                                        reply_markup=done_kb())
    else:
        await update.message.reply_text(f"Sinf: {cls}. Endi shu sinfning jurnal rasmlarini yuboring (10 tagacha, aniq va to'liq).")


@guard
async def on_bsb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    f = await update.message.document.get_file()
    data = bytes(await f.download_as_bytearray())
    try:
        parsed = bsbfile.parse(data)
    except Exception as e:  # noqa: BLE001
        log.exception("bsb parse")
        await update.message.reply_text(f"❌ BSB faylini o'qib bo'lmadi: {e}")
        return
    if not parsed:
        await update.message.reply_text(
            "❌ Faylda sinf topilmadi. Varaq nomi sinf nomi bo'lishi kerak (6-a, 7-b ...) "
            "va har qatorda ism, undan keyin kamida 3 ta ball bo'lishi kerak.")
        return
    db = load_db(update.effective_user.id)
    for cls, rows in parsed.items():
        db["bsb"][cls] = rows
    storage.save(update.effective_user.id, db)
    lines = [f"{c}: {len(r)} o'quvchi" for c, r in sorted(parsed.items(), key=lambda x: class_sort_key(x[0]))]
    await update.message.reply_text("✅ BSB fayli saqlandi:\n" + "\n".join(lines))


@guard
async def tozalash(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    await update.message.reply_text("Tozalandi. Yangi sinf rasmlarini yuboring.")


@guard
async def sinflar(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    db = load_db(update.effective_user.id)
    if not db["classes"]:
        await update.message.reply_text("Hali sinf yo'q.")
        return
    lines = [f"{c}: {len(db['classes'][c])} o'quvchi" + (" · BSB bor" if c in db["bsb"] else "")
             for c in sorted(db["classes"], key=class_sort_key)]
    await update.message.reply_text("Saqlangan sinflar:\n" + "\n".join(lines))


@guard
async def ochir(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    cls = free_class(" ".join(ctx.args)) if ctx.args else None
    db = load_db(update.effective_user.id)
    if not cls or cls not in db["classes"]:
        await update.message.reply_text("Masalan: /ochir 6-a")
        return
    del db["classes"][cls]
    storage.save(update.effective_user.id, db)
    await update.message.reply_text(f"{cls} o'chirildi.")


async def _send_chunks(m, lines):
    buf = ""
    for ln in lines:
        if len(buf) + len(ln) > 3500:
            await m.reply_text(buf)
            buf = ""
        buf += ln + "\n"
    if buf:
        await m.reply_text(buf)


@guard
async def tayyor(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Zaxira buyruq: rasmlar yuborilgan bo'lsa, kutmasdan o'qishni boshlaydi (odatda bot o'zi boshlaydi)."""
    if ctx.args:
        ctx.user_data["cls"] = free_class(" ".join(ctx.args)) or ctx.user_data.get("cls")
    if not ctx.user_data.get("photos"):
        await update.message.reply_text("Avval sinf nomini yozing va jurnal rasmlarini yuboring.")
    elif not ctx.user_data.get("cls"):
        await update.message.reply_text("Sinf nomini o'zingiz xohlagancha yozing (masalan: 6-a)")
    else:
        await auto_process(update, ctx)


async def _send_files(m, ctx, paths: list):
    """Fayllarni 10 tadan albom qilib yuboradi (20 sinf = 43 ta alohida xabar bo'lib ketmasligi uchun)."""
    from telegram import InputMediaDocument
    for i in range(0, len(paths), 10):
        chunk = paths[i:i + 10]
        if len(chunk) == 1:
            with open(chunk[0], "rb") as fh:
                await m.reply_document(fh, filename=chunk[0].name)
            continue
        media = [InputMediaDocument(media=p.read_bytes(), filename=p.name) for p in chunk]
        await ctx.bot.send_media_group(m.chat_id, media=media)


async def _deliver(update: Update, ctx: ContextTypes.DEFAULT_TYPE, m):
    uid = update.effective_user.id
    db = load_db(uid)
    if not db["classes"]:
        await m.reply_text("Hali sinf yo'q. Avval sinf rasmlarini yuboring.")
        return
    if ctx.user_data.get("busy"):
        await m.reply_text("Hozir ishlayapman, kuting...")
        return
    ctx.user_data["busy"] = True
    try:
        await m.reply_text("⏳ Fayllar tayyorlanmoqda...")
        with tempfile.TemporaryDirectory() as tmp:
            paths = await asyncio.to_thread(excel_out.build_outputs, db, list(db["classes"]), tmp)
            per_class = [p for p in paths if p.name.split("_")[0] in db["classes"]]
            common = [p for p in paths if p not in per_class]  # chorak natijalari, BSB papkasi, o'rtacha ballar hisoboti
            await _send_files(m, ctx, per_class + common)  # hamma sinf fayllari ochiq, alohida-alohida
        storage.session_close(uid)  # foydalanish tugadi: keyingi ish yangi foydalanish hisoblanadi
        db["classes"] = {}  # shu guruh tugadi: keyingi sinflar bunga qo'shilmaydi, alohida ish bo'ladi
        storage.save(uid, db)
        for k in ("chorak", "cls", "photos", "draft"):
            ctx.user_data.pop(k, None)
        await m.reply_text("✅ Tayyor. Yangi ish boshlash uchun «Sinf qo'shish»ni bosing.", reply_markup=menu())
    finally:
        ctx.user_data["busy"] = False


@guard
async def natija(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await _deliver(update, ctx, update.message)


@guard
async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await _deliver(update, ctx, q.message)


@guard
async def limit(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if is_admin(uid):
        await update.message.reply_text("Siz adminsiz: cheklov yo'q.")
        return
    free, bonus, paid = storage.uses(uid)
    await update.message.reply_text(
        f"Qolgan foydalanishlar: bepul {free}, taklif bonusi {bonus}, to'langan {paid}.\n"
        f"1 foydalanish = {C.MAX_CLASSES} tagacha sinf ({_sum(C.PRICE_PER_USE)} so'm; {C.PACK_N} marta — {_sum(C.PRICE_PACK)}). To'lov: /tolov")


@guard
async def tolov(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if is_admin(update.effective_user.id):
        await update.message.reply_text("Siz adminsiz, to'lov kerak emas.")
        return
    await update.message.reply_text(pay_text().replace("💳 Bepul foydalanish tugadi.\n", "💳 Narxlar:\n"),
                                    reply_markup=pay_kb() if (C.PAY_CARD and C.ADMIN_IDS) else None)


async def on_verdict(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(update.effective_user.id):
        await q.answer("Ruxsat yo'q", show_alert=True)
        return
    act, uid, n, mid = q.data.split("|")
    uid, n = int(uid), int(n)
    done = ctx.application.bot_data.setdefault("done", set())
    key = (uid, mid)
    if key in done:
        await q.answer("Bu chek allaqachon ko'rib chiqilgan.", show_alert=True)
        return
    done.add(key)
    await q.answer()
    ok = act == "ap"
    if ok:
        storage.add_paid(uid, n)
    verdict = f"✅ Tasdiqlandi: {n} marta qo'shildi" if ok else "❌ Rad etildi"
    try:
        await q.edit_message_caption(f"{q.message.caption}\n\n{verdict}")
    except Exception:  # noqa: BLE001
        pass
    try:
        if ok:
            await ctx.bot.send_message(uid, f"✅ To'lov tasdiqlandi. Hisobingizga {n} marta qo'shildi. «Sinf qo'shish»ni bosing.", reply_markup=menu())
        else:
            await ctx.bot.send_message(uid, f"❌ To'lov tasdiqlanmadi. Chek noto'g'ri bo'lsa, qayta yuboring yoki bog'laning: {C.CONTACT}")
    except Exception:  # noqa: BLE001
        pass


async def _open(update: Update, ctx: ContextTypes.DEFAULT_TYPE, reward: bool):
    if not is_admin(update.effective_user.id):
        return
    if not ctx.args or not ctx.args[0].isdigit():
        await update.message.reply_text("Masalan: /ruxsat 123456789 [foydalanish soni, standart 1]")
        return
    uid = int(ctx.args[0])
    n = int(ctx.args[1]) if len(ctx.args) > 1 and ctx.args[1].isdigit() and 0 < int(ctx.args[1]) <= 50 else 1
    (storage.add_paid if reward else storage.add_free)(uid, n)
    await update.message.reply_text(f"✅ {uid} hisobiga {n} ta foydalanish qo'shildi.")
    try:
        await ctx.bot.send_message(uid, f"✅ {'To`lov tasdiqlandi. ' if reward else ''}Hisobingizga {n} ta foydalanish qo'shildi. «Sinf qo'shish»ni bosing.",
                                   reply_markup=menu())
    except Exception:  # noqa: BLE001
        await update.message.reply_text("Foydalanuvchiga xabar yuborib bo'lmadi.")


@guard
async def ruxsat(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await _open(update, ctx, reward=True)


@guard
async def sovga(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await _open(update, ctx, reward=False)


@guard
async def taklif(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    me = await ctx.bot.get_me()
    await update.message.reply_text(
        f"Do'stingizni taklif qiling:\nhttps://t.me/{me.username}?start=ref_{update.effective_user.id}\n\n"
        "Do'stingiz shu havola orqali kirib, botdan birinchi marta foydalansa, sizga 1 ta BEPUL foydalanish.")


# ---------------- ADMIN PANEL (/admin): karta, narx, limit, AI kalitlari — hammasi botdan ----------------
def admin_kb() -> InlineKeyboardMarkup:
    B = InlineKeyboardButton
    return InlineKeyboardMarkup([
        [B("💳 Karta", callback_data="adm|card"), B("💰 Narxlar", callback_data="adm|price")],
        [B("🔑 Groq kalitlari", callback_data="adm|groq"), B("🔑 OpenRouter", callback_data="adm|or")],
        [B("⚙️ Limitlar", callback_data="adm|limit"), B("📞 Aloqa", callback_data="adm|contact")],
        [B("📊 Holat", callback_data="adm|info")],
    ])


def _status() -> str:
    n_users = len(storage._acc())
    return (f"📊 Holat\n"
            f"Foydalanuvchilar: {n_users}\n"
            f"Karta: {C.PAY_CARD or '— yo`q —'}\n"
            f"Narx: 1 marta {_sum(C.PRICE_PER_USE)} so'm; {C.PACK_N} marta {_sum(C.PRICE_PACK)} so'm\n"
            f"Limit: {C.MAX_CLASSES} sinf/foydalanish; bepul: {C.FREE_USES} marta\n"
            f"Aloqa: {C.CONTACT}\n"
            f"Groq kalitlari: {len(C.GROQ_API_KEYS)}; OpenRouter kalitlari: {len(C.OPENROUTER_API_KEYS)}")


@guard
async def admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await unknown(update, ctx)  # oddiy foydalanuvchi uchun /admin mavjud emasdek ko'rinadi
        return
    ctx.user_data.pop("await_set", None)
    await update.message.reply_text("⚙️ Admin paneli. Nimani o'zgartiramiz?\n\n" + _status(), reply_markup=admin_kb())


@guard
async def bekor(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.pop("await_set", None)
    await update.message.reply_text("Bekor qilindi.")


def _keys_kb(kind: str) -> InlineKeyboardMarkup:
    B = InlineKeyboardButton
    rows = [[B("➕ Kalit qo'shish", callback_data=f"adm|add{kind}")]]
    for i, k in enumerate(settings.keys(kind)):
        rows.append([B(f"🗑 {settings.mask(k)}", callback_data=f"adm|del{kind}|{i}")])
    rows.append([B("« Orqaga", callback_data="adm|back")])
    return InlineKeyboardMarkup(rows)


def _keys_text(kind: str) -> str:
    name = "Groq" if kind == "groq" else "OpenRouter"
    env = C.ENV_GROQ_KEYS if kind == "groq" else C.ENV_OPENROUTER_KEYS
    mine = settings.keys(kind)
    lines = [f"🔑 {name} kalitlari (jami {len(env) + len(mine)} ta)"]
    lines += [f"• {settings.mask(k)} (.env)" for k in env]
    lines += [f"• {settings.mask(k)}" for k in mine]
    lines.append("\nKalitlar navbat bilan ishlatiladi: biri limitga tushsa, keyingisiga o'tadi. 🗑 bosib o'chirasiz.")
    return "\n".join(lines)


async def on_admin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not is_admin(update.effective_user.id):
        await q.answer("Ruxsat yo'q", show_alert=True)
        return
    await q.answer()
    parts = q.data.split("|")
    act, m = parts[1], q.message
    ask = {
        "card": ("card", "💳 Karta raqami va egasini bitta xabarda yuboring.\nMasalan: 8600 1234 5678 9012 Ism Familiya"),
        "price": ("price", f"💰 Hozir: 1 marta {_sum(C.PRICE_PER_USE)}, {C.PACK_N} marta {_sum(C.PRICE_PACK)}.\n"
                           "Yangisini 3 ta son bilan yuboring: 1 marta narxi, paket soni, paket narxi.\nMasalan: 12000 3 25000"),
        "limit": ("limit", f"⚙️ Hozir: {C.MAX_CLASSES} sinf/foydalanish, bepul {C.FREE_USES} marta.\n"
                            "Yangisini 2 ta son bilan yuboring: maksimal sinf soni, bepul foydalanish soni.\nMasalan: 15 1"),
        "contact": ("contact", f"📞 Hozir: {C.CONTACT}\nYangi aloqa (masalan @username) yuboring."),
        "addgroq": ("groq", "🔑 Groq kalitini yuboring (gsk_ bilan boshlanadi). Bir nechta bo'lsa, har birini yangi qatordan yozing.\n"
                            "Xabaringizni men o'chirib yuboraman."),
        "addor": ("or", "🔑 OpenRouter kalitini yuboring (sk-or- bilan boshlanadi). Bir nechta bo'lsa, har birini yangi qatordan yozing.\n"
                        "Xabaringizni men o'chirib yuboraman."),
    }
    if act in ask:
        ctx.user_data["await_set"] = ask[act][0]
        await m.reply_text(ask[act][1] + "\n\nBekor qilish: /bekor")
    elif act in ("groq", "or"):
        await m.reply_text(_keys_text(act), reply_markup=_keys_kb(act))
    elif act in ("delgroq", "delor"):
        kind, lst = act[3:], settings.keys(act[3:])
        i = int(parts[2])
        if i < len(lst):
            lst.pop(i)
            settings.put(f"{kind}_keys", lst)
        await m.reply_text("🗑 O'chirildi.\n\n" + _keys_text(kind), reply_markup=_keys_kb(kind))
    elif act == "info":
        await m.reply_text(_status(), reply_markup=admin_kb())
    else:
        await m.reply_text("⚙️ Admin paneli:", reply_markup=admin_kb())


async def admin_input(update: Update, ctx: ContextTypes.DEFAULT_TYPE, what: str) -> None:
    """Admin tugma bosgandan keyin yuborgan matnini qabul qiladi."""
    msg, text = update.message, (update.message.text or "").strip()
    if what in ("groq", "or"):
        try:
            await msg.delete()  # kalit chatda qolmasin
        except Exception:  # noqa: BLE001
            pass
        pref = "gsk_" if what == "groq" else "sk-or-"
        new = [k for k in re.split(r"[\s,;]+", text) if k]
        bad = [k for k in new if not k.startswith(pref) or len(k) < 20]
        if not new or bad:
            await update.effective_chat.send_message(f"❌ Kalit noto'g'ri ({pref} bilan boshlanishi kerak). Qayta yuboring yoki /bekor.")
            return
        have = settings.keys(what) + (C.ENV_GROQ_KEYS if what == "groq" else C.ENV_OPENROUTER_KEYS)
        add = [k for k in dict.fromkeys(new) if k not in have]
        settings.put(f"{what}_keys", settings.keys(what) + add)
        ctx.user_data.pop("await_set", None)
        await update.effective_chat.send_message(f"✅ {len(add)} ta kalit qo'shildi.\n\n" + _keys_text(what), reply_markup=_keys_kb(what))
        return
    nums = [int(x) for x in re.findall(r"\d+", text.replace(" ", " "))]
    if what == "card":
        if sum(ch.isdigit() for ch in text) < 12:
            await msg.reply_text("❌ Karta raqami topilmadi (kamida 12 ta raqam). Qayta yuboring yoki /bekor.")
            return
        settings.put("pay_card", text[:80])
    elif what == "price":
        spaced = re.findall(r"\d+", re.sub(r"(?<=\d)[ ,](?=\d{3}\b)", "", text))
        nums = [int(x) for x in spaced]
        if len(nums) != 3 or nums[0] <= 0 or nums[1] < 1 or nums[2] <= 0:
            await msg.reply_text("❌ 3 ta son kerak: 1 marta narxi, paket soni, paket narxi. Masalan: 12000 3 25000")
            return
        settings.put("price_use", nums[0]); settings.put("pack_n", nums[1]); settings.put("price_pack", nums[2])
    elif what == "limit":
        if len(nums) != 2 or not 1 <= nums[0] <= 50 or not 0 <= nums[1] <= 20:
            await msg.reply_text("❌ 2 ta son kerak: sinf soni (1–50), bepul foydalanish (0–20). Masalan: 15 1")
            return
        settings.put("max_classes", nums[0]); settings.put("free_uses", nums[1])
    elif what == "contact":
        settings.put("contact", text[:60])
    ctx.user_data.pop("await_set", None)
    await msg.reply_text("✅ Saqlandi.\n\n" + _status(), reply_markup=admin_kb())


async def unknown(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Bunday buyruq yo'q. Boshlash uchun /start ni bosing.")


def main():
    asyncio.set_event_loop(asyncio.new_event_loop())  # Python 3.14 uchun kerak
    app = (Application.builder().token(C.TELEGRAM_TOKEN).concurrent_updates(False)
           .connect_timeout(30).read_timeout(60).write_timeout(60).pool_timeout(30).build())
    app.add_handler(CommandHandler(["start", "help"], start))
    app.add_handler(CommandHandler("tayyor", tayyor))
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(CommandHandler("bekor", bekor))
    app.add_handler(CallbackQueryHandler(on_admin, pattern=r"^adm\|"))
    app.add_handler(CallbackQueryHandler(on_verdict, pattern=r"^a[pr]\|"))
    app.add_handler(CallbackQueryHandler(on_pay, pattern="^pay(1|N)$"))
    for name, fn in (("limit", limit), ("tolov", tolov), ("ruxsat", ruxsat), ("sovga", sovga), ("taklif", taklif)):
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(CommandHandler("natija", natija))
    app.add_handler(CallbackQueryHandler(on_button, pattern="^natija$"))
    app.add_handler(CallbackQueryHandler(on_confirm, pattern="^(ok|no)$"))
    app.add_handler(CallbackQueryHandler(on_next, pattern="^next$"))
    app.add_handler(CallbackQueryHandler(on_chorak, pattern="^ch[1-4]$"))
    app.add_handler(CallbackQueryHandler(on_done, pattern="^done$"))
    app.add_handler(CommandHandler("tozalash", tozalash))
    app.add_handler(CommandHandler("sinflar", sinflar))
    app.add_handler(CommandHandler("ochir", ochir))
    app.add_handler(MessageHandler(filters.Document.FileExtension("xlsx"), on_bsb))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.IMAGE, on_image))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    settings.apply()
    log.info("Bot ishga tushdi")
    app.add_handler(MessageHandler(filters.COMMAND, unknown))
    async def on_error(update, context):
        e = context.error
        if isinstance(e, BadRequest) and "not found" in str(e).lower():
            return  # eski/o'chirilgan xabarga javob: e'tibor bermaymiz
        log.error("Xatolik: %s", e)
    app.add_error_handler(on_error)
    app.run_polling()


if __name__ == "__main__":
    main()
