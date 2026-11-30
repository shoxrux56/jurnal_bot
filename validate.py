import config as C
from names import fix_name, match_bsb, norm


def _num(x):
    if x is None or isinstance(x, bool):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return int(v) if v.is_integer() else v


def process(results: list[dict], bsb_list: list[dict]) -> tuple[list[dict], list[str]]:
    """Rasmlardan o'qilgan natijalarni birlashtiradi, takrorlarni olib tashlaydi va tekshiradi."""
    warns: list[str] = []
    bsb_names = [b["name"] for b in bsb_list]
    rows, seen, seen_no, dups = [], set(), set(), 0

    bad_q = {"blurry": "xira", "tilted": "qiya", "cropped": "kesilgan", "too_small": "juda mayda"}
    for i, res in enumerate(results, 1):
        q = res.get("quality")
        if q in bad_q:
            warns.append(f"📷 {i}-rasm {bad_q[q]}. Yaxshiroq (yaqinroq, tik, yorug') tushirib qayta yuboring.")
        for s in res.get("students", []):
            name = fix_name(s.get("name") or "")
            key, no = norm(name), s.get("no")
            if key:
                if key in seen:
                    dups += 1
                    continue
                seen.add(key)
            elif no is not None and no in seen_no:
                dups += 1
                continue
            if no is not None:
                seen_no.add(no)
            rows.append({
                "no": no,
                "name": match_bsb(name, bsb_names),
                "bsb": _num(s.get("bsb")), "fb": _num(s.get("fb")), "chsb": _num(s.get("chsb")),
                "jami_img": _num(s.get("jami")), "grade": _num(s.get("grade")),
                "unclear": bool(s.get("unclear")),
            })

    if rows and all(r["no"] is not None for r in rows):
        rows.sort(key=lambda r: r["no"])

    if dups:
        warns.append(f"ℹ️ {dups} ta takrorlangan qator qo'shilmadi.")
    # modelning umumiy izohlari (notes) foydalanuvchiga ko'rsatilmaydi: faqat aniq tekshiruvlar ogohlantiradi

    nos = [r["no"] for r in rows if r["no"] is not None]
    if nos:
        missing = sorted(set(range(1, max(nos) + 1)) - set(nos))
        if missing:
            warns.append(f"⚠️ Jurnalda №{max(nos)} gacha raqam bor, lekin {len(rows)} ta qator o'qildi. "
                         f"Topilmagan raqamlar: {', '.join(map(str, missing))}")

    tasks = {norm(b["name"]): b for b in bsb_list}
    matched = set()
    for i, r in enumerate(rows, 1):
        shown = r["name"] or "(ism yo'q)"
        lab = f"№{r['no'] or i} {shown}"
        missing = [lbl for lbl, v in (("ism", r["name"] or None), ("BSB", r["bsb"]), ("FB", r["fb"]),
                                      ("CHSB", r["chsb"]), ("baho", r["grade"])) if v is None]
        if missing or r["unclear"]:
            what = f" ({', '.join(missing)} o'qilmadi)" if missing else ""
            warns.append(f"🌫 {lab}: bu qator xira{what}. Yaxshiroq tushirib qayta yuboring yoki Excelda qo'lda to'ldiring.")
        for k, label, mx in (("bsb", "BSB", C.MAX_BSB), ("fb", "FB", C.MAX_FB), ("chsb", "CHSB", C.MAX_CHSB)):
            v = r[k]
            if v is not None and (v > mx or v < 0):
                warns.append(f"⚠️ {lab}: {label}={v} (maks. {mx}) — tekshiring")
        if r["grade"] is not None and r["grade"] not in (2, 3, 4, 5):
            warns.append(f"⚠️ {lab}: choraklik baho noto'g'ri ({r['grade']}) — tekshiring")
        if None not in (r["bsb"], r["fb"], r["chsb"]) and r["grade"] in (2, 3, 4, 5):
            tot = r["bsb"] + r["fb"] + r["chsb"]
            exp = 5 if tot >= 86 else 4 if tot >= 66 else 3 if tot >= 30 else 2
            if exp != r["grade"]:
                warns.append(f"⚠️ {lab}: jami {tot:g} ball bo'yicha baho {exp} bo'lishi kerak, jurnalda {r['grade']} — tekshiring")
        if None not in (r["bsb"], r["fb"], r["chsb"]) and r["jami_img"] is not None:
            if abs(r["bsb"] + r["fb"] + r["chsb"] - r["jami_img"]) > 1e-9:
                warns.append(f"⚠️ {lab}: rasmdagi jami {r['jami_img']} ≠ BSB+FB+CHSB "
                             f"({r['bsb'] + r['fb'] + r['chsb']}) — tekshiring")
        t = tasks.get(norm(r["name"]))
        if t:
            matched.add(norm(r["name"]))
            parts = [t["t1"], t["t2"], t["t3"]]
            if r["bsb"] is not None and abs(sum(parts) - r["bsb"]) > 1e-9:
                warns.append(f"⚠️ {lab}: BSB faylida topshiriqlar yig'indisi {sum(parts)}, jurnalda {r['bsb']} — tekshiring")
        elif bsb_list and r["name"]:
            warns.append(f"⚠️ {lab}: BSB faylida topilmadi")
        r.pop("jami_img", None)
        r.pop("unclear", None)

    if bsb_list:
        extra = [b["name"] for b in bsb_list if norm(b["name"]) not in {norm(r["name"]) for r in rows}]
        if extra:
            warns.append("⚠️ BSB faylida bor, jurnal rasmlarida yo'q: " + ", ".join(extra))
    return rows, warns
