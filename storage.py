import json
import os
import time

import config as C


def _file(uid: int):
    return C.DATA_DIR / f"user_{uid}.json"


def load(uid: int) -> dict:
    """Har bir foydalanuvchining ma'lumoti alohida faylda: boshqa o'qituvchilar bir-birini ko'rmaydi."""
    f = _file(uid)
    db = json.loads(f.read_text("utf-8")) if f.exists() else {}
    db.setdefault("classes", {})  # {"6-a": [ {no,name,bsb,fb,chsb,grade}, ... ]}
    db.setdefault("bsb", {})      # {"6-a": [ {name,t1,t2,t3}, ... ]}
    return db


def save(uid: int, db: dict) -> None:
    f = _file(uid)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(db, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, f)


# ---- oylik himoya: bu oyda nechta sinf ishlangan
_USAGE = C.DATA_DIR / "usage.json"


def _usage() -> dict:
    return json.loads(_USAGE.read_text("utf-8")) if _USAGE.exists() else {}


def used(uid: int) -> int:
    u = _usage().get(str(uid))
    return u["n"] if u and u["month"] == time.strftime("%Y-%m") else 0


def add_used(uid: int, k: int = 1) -> None:
    data, month = _usage(), time.strftime("%Y-%m")
    cur = data.get(str(uid))
    n = cur["n"] if cur and cur["month"] == month else 0
    data[str(uid)] = {"month": month, "n": n + k}
    tmp = _USAGE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), "utf-8")
    os.replace(tmp, _USAGE)


# ---- foydalanish huquqi: bir foydalanish = bir marta /tayyor (20 tagacha sinf). Bepul, bonus (taklif) yoki to'langan.
_ACC = C.DATA_DIR / "access.json"


def _acc() -> dict:
    return json.loads(_ACC.read_text("utf-8")) if _ACC.exists() else {}


def _put(data: dict) -> None:
    tmp = _ACC.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), "utf-8")
    os.replace(tmp, _ACC)


def touch(uid: int) -> None:
    """Yangi foydalanuvchiga FREE_USES ta bepul foydalanish beriladi."""
    data = _acc()
    if str(uid) not in data:
        data[str(uid)] = {"free": C.FREE_USES, "paid": 0}
        _put(data)


def uses(uid: int) -> tuple[int, int, int]:
    """(bepul, taklif bonusi, to'langan) qolgan foydalanishlar."""
    rec = _acc().get(str(uid)) or {"free": C.FREE_USES, "paid": 0}
    return rec["free"], credits(uid), rec["paid"]


def can_use(uid: int) -> bool:
    return sum(uses(uid)) > 0


def consume_use(uid: int) -> None:
    """Avval bepul, keyin taklif bonusi, oxirida to'langan foydalanish sarflanadi."""
    data = _acc()
    rec = data.setdefault(str(uid), {"free": C.FREE_USES, "paid": 0})
    if rec["free"] > 0:
        rec["free"] -= 1
        _put(data)
    elif not use_credit(uid):
        rec["paid"] = max(0, rec["paid"] - 1)
        _put(data)


def add_paid(uid: int, n: int = 1) -> None:
    data = _acc()
    rec = data.setdefault(str(uid), {"free": C.FREE_USES, "paid": 0})
    rec["paid"] += n
    _put(data)


def add_free(uid: int, n: int = 1) -> None:
    data = _acc()
    rec = data.setdefault(str(uid), {"free": C.FREE_USES, "paid": 0})
    rec["free"] += n
    _put(data)


# ---- seans: birinchi sinf muvaffaqiyatli bo'lganda 1 foydalanish sarflanadi; keyin MAX_CLASSES sinfgacha / SESSION_HOURS soat bepul davom etadi
def session(uid: int) -> dict | None:
    sess = (_acc().get(str(uid)) or {}).get("sess")
    if sess and time.time() - sess["ts"] < C.SESSION_HOURS * 3600:
        return sess
    return None


def session_allows(uid: int, cls: str) -> bool:
    """Ochiq seansda bu sinfni (yangi yoki qayta) ishlash mumkinmi."""
    sess = session(uid)
    return bool(sess) and (cls in sess["classes"] or len(sess["classes"]) < C.MAX_CLASSES)


def session_add(uid: int, cls: str) -> bool:
    """Sinf muvaffaqiyatli ishlangach chaqiriladi. Yangi seans ochilgan bo'lsa True (1 foydalanish sarflandi)."""
    data = _acc()
    rec = data.setdefault(str(uid), {"free": C.FREE_USES, "paid": 0})
    sess = session(uid)
    if sess and cls not in sess["classes"] and len(sess["classes"]) >= C.MAX_CLASSES:
        sess = None  # seans to'lgan: yangi foydalanish bilan yangisi ochiladi
    opened = sess is None
    if opened:
        sess = {"ts": time.time(), "classes": []}
    if cls not in sess["classes"]:
        sess["classes"].append(cls)
    rec["sess"] = sess
    _put(data)
    if opened:
        consume_use(uid)
    return opened


def session_close(uid: int) -> None:
    data = _acc()
    if (data.get(str(uid)) or {}).pop("sess", None) is not None:
        _put(data)


# ---- taklif (referral): do'st birinchi marta foydalanganda taklif qilgan odamga 1 ta bepul foydalanish (kredit) beriladi
_REF = C.DATA_DIR / "referrals.json"
_CRED = C.DATA_DIR / "credits.json"


def _rj(path, default):
    return json.loads(path.read_text("utf-8")) if path.exists() else default


def _wj(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), "utf-8")
    os.replace(tmp, path)


def is_known(uid: int) -> bool:
    return _file(uid).exists() or str(uid) in _rj(_REF, {"by": {}, "done": []})["by"]


def set_referrer(new_uid: int, ref_uid: int) -> bool:
    """Faqat yangi foydalanuvchi uchun, o'zini o'zi taklif qila olmaydi, birinchi taklif qoladi."""
    if new_uid == ref_uid or is_known(new_uid):
        return False
    data = _rj(_REF, {"by": {}, "done": []})
    data["by"][str(new_uid)] = ref_uid
    _wj(_REF, data)
    return True


def reward_referrer(new_uid: int):
    """Do'sti birinchi sinfini ishlatganda bir marta chaqiriladi: taklif qilganga 1 kredit. Taklif qilgan ID yoki None qaytaradi."""
    data = _rj(_REF, {"by": {}, "done": []})
    ref = data["by"].get(str(new_uid))
    if not ref or str(new_uid) in data["done"]:
        return None
    data["done"].append(str(new_uid))
    _wj(_REF, data)
    cr = _rj(_CRED, {})
    cr[str(ref)] = cr.get(str(ref), 0) + 1
    _wj(_CRED, cr)
    return ref


def credits(uid: int) -> int:
    return _rj(_CRED, {}).get(str(uid), 0)


def use_credit(uid: int) -> bool:
    cr = _rj(_CRED, {})
    if cr.get(str(uid), 0) <= 0:
        return False
    cr[str(uid)] -= 1
    _wj(_CRED, cr)
    return True
