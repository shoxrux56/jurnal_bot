"""Barcha AI provayderlar uchun umumiy: sxema, so'rov matni, rasm tayyorlash."""
import io
from typing import Literal, Optional

from PIL import Image, ImageOps
from pydantic import BaseModel, Field

class Row(BaseModel):
    no: Optional[int] = Field(None, description="Jurnaldagi tartib raqami (№)")
    name: Optional[str] = Field(None, description="Familiya va ism, rasmda qanday yozilgan bo'lsa shunday")
    bsb: Optional[float] = Field(None, description="BSB ning umumiy bali (maks. 50)")
    fb: Optional[float] = Field(None, description="FB bali (maks. 10)")
    chsb: Optional[float] = Field(None, description="CHSB bali (maks. 40)")
    jami: Optional[float] = Field(None, description="Rasmda alohida jami/umumiy ball ustuni bo'lsa o'sha qiymat, aks holda null")
    grade: Optional[int] = Field(None, description="Choraklik baho (2, 3, 4 yoki 5)")
    unclear: bool = Field(False, description="Shu qatorni ishonch bilan o'qib bo'lmasa true")


class Page(BaseModel):
    students: list[Row]
    quality: Literal["good", "blurry", "tilted", "cropped", "too_small"]
    notes: str = ""
    sinf: Optional[str] = Field(None, description="Rasmda sinf nomi ko'rinsa (masalan 6-a), aks holda null")


PROMPT = (
    "Bu maktab elektron jurnalining skrinshoti/fotosi. Rasmdagi HAR BIR o'quvchi qatorini tartib bilan o'qing. "
    "Faqat choraklik ustunlarni oling: BSB, FB, CHSB va choraklik baho. Kundalik baholarni e'tiborsiz qoldiring. "
    "Ustun nomlari o'zbek yoki rus tilida bo'lishi mumkin. Ism kirillda yozilgan bo'lsa, o'zgartirmasdan ko'chiring. "
    "MUHIM: taxmin qilmang. Qiymat bo'sh yoki o'qib bo'lmaydigan bo'lsa null qo'ying. "
    "Biror qatorni ishonch bilan o'qiy olmasangiz (xira, mayda, kesilgan), shu qator uchun unclear=true qo'ying. "
    "Rasmning umumiy sifatini ham baholang (quality). "
    "Rasmda sinf nomi ko'rinsa (masalan «6-a sinf»), uni sinf maydoniga yozing; ko'rinmasa null. "
    "Hech qaysi qatorni o'tkazib yubormang va qo'shib yozmang."
)


def prepare(raw: bytes) -> bytes:
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    img.thumbnail((2200, 2200))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()
