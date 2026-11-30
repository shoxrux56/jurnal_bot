import asyncio
import base64
import io
import logging

from anthropic import AsyncAnthropic
from PIL import Image, ImageOps

import config as C

log = logging.getLogger(__name__)
client = AsyncAnthropic(api_key=C.ANTHROPIC_API_KEY)

_NUM = {"type": ["number", "null"]}
TOOL = {
    "name": "journal_data",
    "description": "Elektron jurnal rasmidagi o'quvchilar qatorlari.",
    "input_schema": {
        "type": "object",
        "properties": {
            "students": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "no": {"type": ["integer", "null"], "description": "Jurnaldagi tartib raqami (№)"},
                        "name": {"type": ["string", "null"], "description": "Familiya va ism, rasmda qanday yozilgan bo'lsa shunday"},
                        "bsb": {**_NUM, "description": "BSB ning umumiy bali (maks. 50)"},
                        "fb": {**_NUM, "description": "FB bali (maks. 10)"},
                        "chsb": {**_NUM, "description": "CHSB bali (maks. 40)"},
                        "jami": {**_NUM, "description": "Rasmda alohida 'jami/umumiy ball' ustuni bo'lsa, o'sha qiymat; bo'lmasa null"},
                        "grade": {"type": ["integer", "null"], "description": "Choraklik baho (2, 3, 4 yoki 5)"},
                        "unclear": {"type": "boolean", "description": "Shu qatorni ishonch bilan o'qib bo'lmasa (xira, kesilgan, yaqqol emas) true"},
                    },
                    "required": ["no", "name", "bsb", "fb", "chsb", "jami", "grade", "unclear"],
                },
            },
            "quality": {"type": "string", "enum": ["good", "blurry", "tilted", "cropped", "too_small"],
                        "description": "Rasmning umumiy sifati: yaxshi, xira, qiya, kesilgan yoki juda mayda"},
            "notes": {"type": "string", "description": "O'qishdagi qiyinchiliklar haqida qisqa izoh"},
            "sinf": {"type": ["string", "null"], "description": "Rasmda sinf nomi ko'rinsa (masalan 6-a), aks holda null"},
        },
        "required": ["students", "quality"],
    },
}

PROMPT = (
    "Bu maktab elektron jurnalining skrinshoti/fotosi. Rasmdagi HAR BIR o'quvchi qatorini tartib bilan o'qing. "
    "Faqat choraklik ustunlarni oling: BSB, FB, CHSB va choraklik baho. Kundalik baholarni e'tiborsiz qoldiring. "
    "Ustun nomlari o'zbek yoki rus tilida bo'lishi mumkin. Ism kirillda yozilgan bo'lsa, o'zgartirmasdan ko'chiring. "
    "MUHIM: taxmin qilmang. Qiymat bo'sh yoki o'qib bo'lmaydigan bo'lsa null qo'ying. "
    "Biror qatorni ishonch bilan o'qiy olmasangiz (xira, mayda, kesilgan), shu qator uchun unclear=true qo'ying. "
    "Rasmning umumiy sifatini ham baholang (quality). "
    "Rasmda sinf nomi ko'rinsa (masalan «6-a sinf»), uni sinf maydoniga yozing; ko'rinmasa null. "
    "Hech qaysi qatorni o'tkazib yubormang va qo'shib yozmang. journal_data vositasi orqali javob bering."
)


def prepare(raw: bytes) -> str:
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    img.thumbnail((2200, 2200))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return base64.standard_b64encode(buf.getvalue()).decode()


async def _one(raw: bytes) -> dict:
    b64 = await asyncio.to_thread(prepare, raw)
    last = None
    for attempt in range(3):
        try:
            resp = await client.messages.create(
                model=C.MODEL,
                max_tokens=8000,
                tools=[TOOL],
                tool_choice={"type": "tool", "name": "journal_data"},
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}},
                        {"type": "text", "text": PROMPT},
                    ],
                }],
            )
            for block in resp.content:
                if block.type == "tool_use":
                    return block.input
            raise RuntimeError("Model natija qaytarmadi")
        except Exception as e:  # noqa: BLE001
            last = e
            log.warning("extract attempt %s failed: %s", attempt + 1, e)
            await asyncio.sleep(2 * (attempt + 1))
    raise last


async def extract_all(images: list[bytes]) -> list[dict]:
    return await asyncio.gather(*[_one(b) for b in images])
