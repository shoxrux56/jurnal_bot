"""Groq yoki OpenRouter (OpenAI formatidagi API) orqali jurnal rasmini o'qish."""
import asyncio
import base64
import itertools
import json
import logging
import re

from openai import AsyncOpenAI

import config as C
from common import PROMPT, Page, prepare

log = logging.getLogger(__name__)

# Provayderlar tartibida guruhlar; har guruhda har bir kalit alohida backend: (nom, client, modellar)
GROUPS: list[list[tuple]] = []


def rebuild() -> None:
    """Kalitlar ro'yxati (config + admin paneldan qo'shilganlar) o'zgarganda zanjirni qayta quradi."""
    global GROUPS
    groups = []
    for _p, _keys, _url, _models in (
        ("groq", C.GROQ_API_KEYS, "https://api.groq.com/openai/v1", C.GROQ_MODELS),
        ("openrouter", C.OPENROUTER_API_KEYS, "https://openrouter.ai/api/v1", C.OPENROUTER_MODELS),
    ):
        if _keys:
            groups.append([(f"{_p}#{i}", AsyncOpenAI(api_key=k, base_url=_url), _models) for i, k in enumerate(_keys, 1)])
    GROUPS = groups


rebuild()
_turn = itertools.count()


def chain() -> list[tuple]:
    """Har so'rovda guruh ichida kalitlar navbat bilan almashadi (round-robin); xato bo'lsa keyingisiga o'tiladi."""
    n, out = next(_turn), []
    for g in GROUPS:
        k = n % len(g)
        out += g[k:] + g[:k]
    return out


SCHEMA_HINT = (
    "\n\nJavobni FAQAT bitta ixcham JSON obyekt sifatida qaytaring (markdown, izoh, o'ylash matnisiz). Shakl:\n"
    '{"q":"good","s":[[1,"Karimov Jasur",45,9,35,89,5,0],[2,"Aliyeva Madina",null,8,30,null,4,1]]}\n'
    "q — rasm sifati: good, blurry, tilted, cropped yoki too_small. "
    "s — har o'quvchi uchun massiv: [tartib raqami, ism-familiya, BSB, FB, CHSB, jami ball, choraklik baho, xira]. "
    "Qiymat bo'sh/o'qilmasa null. Qator ishonchsiz o'qilgan (xira, kesilgan, mayda) bo'lsa oxirgi son 1, aks holda 0."
)


def _parse(text: str) -> dict:
    text = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    m = re.search(r"\{.*\}", text, re.S)
    obj = json.loads(m.group(0) if m else text)
    students = []
    for r in obj.get("s", []):
        r = (list(r) + [None] * 8)[:8]
        students.append({"no": r[0], "name": r[1], "bsb": r[2], "fb": r[3], "chsb": r[4], "jami": r[5], "grade": r[6], "unclear": bool(r[7])})
    q = obj.get("q") if obj.get("q") in ("good", "blurry", "tilted", "cropped", "too_small") else "good"
    page = Page.model_validate({"students": [{k: v for k, v in st.items() if k != "jami"} for st in students], "quality": q, "notes": ""})
    data = page.model_dump()
    data["students"] = [{**ps, "jami": st["jami"]} for ps, st in zip(data["students"], students)]
    return data


async def _ask(client, model: str, url: str, name: str = "") -> dict:
    kw = dict(
        model=model,
        temperature=0,
        max_tokens=2500,
        response_format={"type": "json_object"},
        messages=[{"role": "user", "content": [
            {"type": "text", "text": PROMPT + SCHEMA_HINT},
            {"type": "image_url", "image_url": {"url": url}},
        ]}],
    )
    if name.startswith("groq") and "qwen" in model:
        kw["extra_body"] = {"reasoning_effort": "none"}  # o'ylash tokenlari chiqish limitini yemasin
    try:
        resp = await client.chat.completions.create(**kw)
    except Exception as e:  # noqa: BLE001 — model reasoning_effort ni qabul qilmasa, usiz qayta urinish
        if "extra_body" in kw and "reasoning" in str(e).lower():
            kw.pop("extra_body")
            resp = await client.chat.completions.create(**kw)
        else:
            raise
    return _parse(resp.choices[0].message.content)


async def _one(raw: bytes) -> dict:
    if not chain():
        raise RuntimeError("AI kalit sozlanmagan. Admin: /admin → Kalitlar")
    url = "data:image/jpeg;base64," + base64.b64encode(await asyncio.to_thread(prepare, raw)).decode()
    last = None
    for attempt in range(2):  # butun zanjirni 2 marta aylanib chiqish
        for name, client, models in chain():
            for model in models:
                try:
                    return await _ask(client, model, url, name)
                except Exception as e:  # noqa: BLE001 — limit (429), model yo'q, JSON buzuq
                    last = e
                    log.warning("%s/%s failed: %s", name, model, e)
        await asyncio.sleep(20 * (attempt + 1))  # bepul daraja limitiga kutish
    raise last


async def extract_all(images: list[bytes]) -> list[dict]:
    out = []
    for b in images:
        out.append(await _one(b))
        await asyncio.sleep(2)
    return out
