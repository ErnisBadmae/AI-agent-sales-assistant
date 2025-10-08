# src/handlers/humanizer.py
import random
import re
from typing import Optional, Dict

_OPENERS = ["Отлично.", "Здорово.", "Хорошо.", "Спасибо!", "Понял(а)."]
_REQUEST_CONTACT = [
    "Чтобы оформить, пришлите, пожалуйста, ФИО и телефон.",
    "Нужны ФИО и телефон — пришлёте, пожалуйста?"
]
_CONFIRM_ASKS = [
    "Вы имели в виду «{item}»? (да / нет)",
    "То самое «{item}»? Напишите «да», если всё верно."
]
_THANK_AND_NEXT = ["Спасибо — дальше оформлю.", "Отлично, продолжаем."]

def _first_name_from_full(full_name: Optional[str]) -> Optional[str]:
    if not full_name:
        return None
    parts = re.split(r"\s+", full_name.strip())
    return parts[0].capitalize() if parts else None

def _maybe_prepend_name(reply: str, full_name: Optional[str]) -> str:
    name = _first_name_from_full(full_name)
    if not name:
        return reply
    if random.random() < 0.25:
        # небольшая персонализация
        return f"{name}, {reply[0].lower() + reply[1:]}" if reply else reply
    return reply

def humanize(reply: str, kind: str = "neutral", ctx: Optional[Dict] = None) -> str:
    ctx = ctx or {}
    if not reply:
        return ""
    r = re.sub(r"\s+\n", "\n", reply).strip()

    # common rewrites
    if re.search(r"нужн\w*.*телефон.*email", r, flags=re.I):
        r = random.choice(_REQUEST_CONTACT)
    elif re.search(r"резерв выполнен", r, flags=re.I):
        product = ctx.get("product_name")
        order_id = ctx.get("order_id")
        if product and order_id:
            r = f"✅ Готово — я зарезервировал(а) «{product}». Номер заказа: {order_id}. {random.choice(_REQUEST_CONTACT)}"
        else:
            r = r + " " + random.choice(_THANK_AND_NEXT)
    elif kind == "confirm":
        product = ctx.get("product_name")
        if product:
            r = random.choice(_CONFIRM_ASKS).format(item=product)
    else:
        # general friendly polishing
        if random.random() < 0.20:
            r = f"{random.choice(_OPENERS)} {r}"
        if random.random() < 0.15:
            r = f"{r} {random.choice(_THANK_AND_NEXT)}"

    r = _maybe_prepend_name(r, ctx.get("full_name"))
    r = re.sub(r"\s{2,}", " ", r).strip()
    return r
