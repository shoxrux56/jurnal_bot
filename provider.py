import config as C


async def extract_all(images: list[bytes]) -> list[dict]:
    if C.PROVIDER == "claude":
        from extractor import extract_all as run
    elif C.PROVIDER == "ocr":
        from ocr_extractor import extract_all as run
    else:  # groq / openrouter (ikkalasi bo'lsa, ketma-ket sinaladi)
        from openai_extractor import extract_all as run
    return await run(images)


async def extract_each(images: list[bytes], progress=None) -> list[dict]:
    """Rasmlarni birma-bir o'qiydi (har biri uchun alohida natija); progress(i, n) — jarayon haqida xabar uchun."""
    out = []
    for i, img in enumerate(images, 1):
        out.append((await extract_all([img]))[0])
        if progress:
            await progress(i, len(images))
    return out
