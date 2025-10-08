# src/handlers/product_mention.py
import re
import logging
from typing import Tuple, Optional
from src.utils.normalize import normalize_text, find_best_product_match
from src.integrations.google_sheets import get_product_stock, get_available_products
from src.handlers.order_flow import handle_purchase_intent  # async
from src.config import PRODUCTS, TEMPLATES

logger = logging.getLogger(__name__)

# thresholds
HIGH_CONF = 0.85
MID_CONF = 0.6

# simple heuristics to detect "buy intent" words in the user's message
_BUY_PAT = re.compile(r'\b(хочу|куплю|купить|закажу|заказать|беру|оформить|готов\W*оплатить|оплачу|взять)\b', flags=re.I)

async def handle_product_mention(user_ctx, text: str) -> Tuple[Optional[str], Optional[dict], bool]:
    """
    Попытка обработать упоминание товара в сообщении.
    Возвращает (reply_text, optional_state, handled_bool).
    Если не уверены — возвращаем (None, None, False).
    """
    q = (text or "").strip()
    if not q:
        return None, None, False

    # quick normalization
    qn = normalize_text(q)

    # Quick fast-path: check if any product normalized name token appears as substring in message
    for p in PRODUCTS or []:
        pname = p.get("name") or ""
        pn_norm = normalize_text(pname)
        if pn_norm and pn_norm in qn:
            # direct match inside message — very confident
            product = p
            score = 1.0
            logger.debug("product_mention: direct substring match %r in %r", pn_norm, qn)
            break
    else:
        # fallback to fuzzy matcher
        product, score = find_best_product_match(q, PRODUCTS, cutoff=0.45)

    if not product:
        logger.info("product_mention: no candidate for text=%r", q[:200])
        return None, None, False

    pname = product.get("name")
    logger.info("product_mention: candidate=%r score=%.3f for text=%r", pname, score or 0.0, q[:200])

    # gather info lines
    info_lines = []
    if product.get("price"):
        info_lines.append(f"Цена: {product.get('price')} ₽")
    if product.get("base"):
        info_lines.append(f"Серия: {product.get('base')}")
    if product.get("material"):
        info_lines.append(f"Материал: {product.get('material')}")
    if product.get("description"):
        info_lines.append(product.get("description"))

    # availability
    try:
        stock = get_product_stock(pname) or {}
    except Exception as e:
        logger.debug("product_mention: get_product_stock failed %s", e)
        stock = {}

    if stock and stock.get("available") is not None:
        if stock.get("available"):
            qty = stock.get("quantity") if isinstance(stock.get("quantity"), int) else None
            if qty == 1:
                avail = f"В наличии: последний экземпляр."
            elif isinstance(qty, int):
                avail = f"В наличии: {qty} шт."
            else:
                avail = "В наличии."
        else:
            avail = "Сейчас нет в наличии. Срок изготовления ≈ 2–5 недель."
    else:
        try:
            avail_list = get_available_products() or []
            if avail_list:
                avail = "Сейчас в наличии: " + ", ".join([a["name"] for a in avail_list[:6]])
            else:
                avail = "Данных по наличию сейчас нет."
        except Exception:
            avail = "Данных по наличию сейчас нет."

    # compose reply base
    parts = [f"Я нашёл «{pname}»."] + [l for l in info_lines if l] + [avail]
    base_reply = "\n".join(parts)

    # If user clearly expresses buy intent or we have very high score -> start purchase flow or prompt reserve
    wants_buy = bool(_BUY_PAT.search(q))

    if (score or 0.0) >= HIGH_CONF:
        if wants_buy:
            # try start purchase flow (may return reply,state)
            try:
                rp, state = await handle_purchase_intent(user_ctx, pname)
                logger.info("product_mention: started purchase flow for %s", pname)
                return (rp, state or None, True)
            except Exception as e:
                logger.exception("product_mention: failed to start purchase flow: %s", e)
                # fallback to propose reserve
                return (base_reply + "\n\nХотите, чтобы я зарезервировал(а) её для вас? (да / нет)", None, True)
        else:
            return (base_reply + "\n\nХотите, чтобы я зарезервировал(а) её для вас или прислать реквизиты для оплаты?", None, True)

    # medium confidence -> ask confirm (set pending confirmation)
    if (score or 0.0) >= MID_CONF:
        # set pending confirmation in user context so subsequent "да" triggers reserve
        try:
            pending = {"product_name": pname, "product_id": product.get("id"), "score": float(score or 0.0)}
            user_ctx.set("pending_confirmation", pending)
        except Exception:
            logger.debug("product_mention: cannot set pending_confirmation in context")

        confirm_msg = TEMPLATES.get("confirm_product", "Я нашёл «{product_name}». Вы имели в виду её? (да / нет)").format(product_name=pname)
        # add short info after confirm
        short = base_reply.split("\n", 1)[0]
        return (confirm_msg + "\n\n" + short, None, True)

    # low confidence — do not handle; let other handlers process
    logger.info("product_mention: low confidence (%.3f) for %r — not handling", score or 0.0, q[:120])
    return None, None, False
