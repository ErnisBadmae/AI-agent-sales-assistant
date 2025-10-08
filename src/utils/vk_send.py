# src/utils/vk_send.py
import math
import time
from typing import List
import asyncio

# В VK ограничение ~4096, для страховки используем 3500
VK_MAX_CHARS = 3500

def _split_into_chunks(text: str, max_len: int = VK_MAX_CHARS) -> List[str]:
    if not text:
        return []
    text = text.strip()
    if len(text) <= max_len:
        return [text]
    # Разбиваем на абзацы/предложения, пытаемся не резать внутри предложения
    chunks = []
    start = 0
    n = len(text)
    while start < n:
        if n - start <= max_len:
            chunks.append(text[start:].strip())
            break
        # ищем границу в пределах max_len: сначала '\n\n', затем '.', '!', '?', затем просто край
        end = start + max_len
        seg = text[start:end]
        # try paragraph break
        br = seg.rfind('\n\n')
        if br > int(max_len * 0.4):
            cut = start + br + 2
            chunks.append(text[start:cut].strip())
            start = cut
            continue
        # try sentence punctuation
        for punct in ('.', '!', '?'):
            br = seg.rfind(punct)
            if br > int(max_len * 0.4):
                cut = start + br + 1
                chunks.append(text[start:cut].strip())
                start = cut
                break
        else:
            # fallback: hard cut
            cut = start + max_len
            chunks.append(text[start:cut].strip() + "…")
            start = cut
    return chunks

def safe_vk_send(api, peer_id: int, text: str, random_id: int = None, sleep_between: float = 0.3, **kwargs):
    """
    api: vk api client instance that has messages.send(...)
    peer_id: recipient id
    text: message
    kwargs: additional params passed to messages.send (ключи token/version и т.п. должны быть в api)
    Возвращает list of responses or raises last exception.
    """
    chunks = _split_into_chunks(text)
    results = []
    for i, chunk in enumerate(chunks):
        # call api.messages.send; assume API wrapper function signature is the same as before
        params = dict(kwargs)
        params.update({"peer_id": peer_id, "message": chunk})
        # ensure a random_id present, vary it so VK won't deduplicate
        if random_id is None:
            params["random_id"] = int(time.time() * 1000) + i
        else:
            params["random_id"] = int(random_id) + i
        # actual call may vary depending on your vk wrapper; adapt if necessary
        resp = api.messages.send(**params)
        results.append(resp)
        # short delay to avoid rate limits
        if i < len(chunks) - 1:
            time.sleep(sleep_between)
    return results


async def async_safe_vk_send(peer_id: int, text: str, send_func, sleep_between: float = 0.3):
    """
    Асинхронная безопасная отправка длинных сообщений в VK.
    - peer_id: получатель
    - text: исходный текст; будет разбит на части с учётом лимита
    - send_func: async function(chunk_text: str) -> None/Dict — функция, отправляющая один кусок
    - sleep_between: пауза между кусками
    """
    chunks = _split_into_chunks(text)
    results = []
    for i, chunk in enumerate(chunks):
        res = await send_func(chunk)
        results.append(res)
        if i < len(chunks) - 1:
            await asyncio.sleep(sleep_between)
    return results
