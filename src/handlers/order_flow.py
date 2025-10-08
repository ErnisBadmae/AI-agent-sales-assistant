# src/handlers/order_flow.py
import uuid
from typing import Tuple, Optional, List, Dict
from src.utils.normalize import find_best_product_match, normalize_text
from src.config import logger, PRODUCTS, TEMPLATES
from src.integrations.google_sheets import reserve_product, get_available_products, get_product_stock
from src.persistence import PersistentAgentContext

# thresholds
HIGH_CONF = 0.85
MID_CONF = 0.60

def _format_avail_lines(avail: List[dict], limit: int = 8) -> str:
    lines = [f"• {r['name']} — {r.get('quantity', 0)} шт." for r in avail[:limit]]
    return "\n".join(lines) if lines else "—"

async def handle_confirmation_answer(user_ctx: PersistentAgentContext, text: str) -> Tuple[Optional[str], Optional[dict]]:
    pending = user_ctx.get("pending_confirmation")
    if not pending:
        return None, None
    t = (text or "").strip().lower()
    if any(tok in t for tok in ("да", "давай", "подтвер", "ok", "хочу", "куплю", "confirm")):
        prod_name = pending.get("product_name")
        product_id = pending.get("product_id")
        qty = pending.get("qty", 1)
        ok = reserve_product(product_id or prod_name, qty)
        user_ctx.set("pending_confirmation", None)
        if ok:
            order_id = str(uuid.uuid4())
            order_state = {
                "stage": "awaiting_contact",
                "order_id": order_id,
                "product_id": product_id,
                "product_name": prod_name,
                "reserved_qty": qty,
            }
            user_ctx.set("order_state", order_state)
            user_ctx.set("last_selected_product", prod_name)
            reply = f"✅ Резерв выполнен для «{prod_name}». Номер заказа: {order_id}. Пожалуйста, укажите ФИО и телефон."
            return reply, order_state
        else:
            avail = get_available_products() or []
            return f"К сожалению, не удалось зарезервировать «{prod_name}». Сейчас в наличии:\n{_format_avail_lines(avail)}", None
    if any(tok in t for tok in ("нет", "не", "отмена")):
        user_ctx.set("pending_confirmation", None)
        return "Понял, отменяю. Могу предложить похожие позиции — напишите, что интересно.", None
    return None, None

async def handle_purchase_intent(user_ctx: PersistentAgentContext, text: str) -> Tuple[str, Dict]:
    q = (text or "").strip()
    last_selected = user_ctx.get("last_selected_product")
    avail = get_available_products() or []
    candidate = None
    for row in avail:
        if normalize_text(row.get("name","")) in normalize_text(q) or normalize_text(q) in normalize_text(row.get("name","")):
            candidate = row.get("name")
            break
    product_obj = None
    score = None
    if not candidate:
        product_obj, score = find_best_product_match(q, PRODUCTS)
        if product_obj:
            candidate = product_obj.get("name")
    if not candidate and last_selected:
        candidate = last_selected
        product_obj, score = find_best_product_match(candidate, PRODUCTS)

    if not candidate:
        avail_lines = _format_avail_lines(get_available_products() or [])
        tmpl = TEMPLATES.get("ask_exact_name_with_avail", "Чтобы оформить заказ, напишите точное название модели. Сейчас в наличии:\n{available_list}")
        return tmpl.format(available_list=avail_lines or "Пока нет данных по наличию."), {}

    if product_obj and score is not None:
        product_id = product_obj.get('id') or normalize_text(product_obj.get('name'))
        if score >= HIGH_CONF:
            logger.info(f"purchase_decision: HIGH user={user_ctx.get('user_id')} product_id={product_id} name='{product_obj.get('name')}' score={score:.2f}")
            ok = reserve_product(product_id, 1)
            if ok:
                order_id = str(uuid.uuid4())
                state = {"stage":"awaiting_contact","order_id":order_id,"product_id":product_id,"product_name":product_obj.get("name"),"reserved_qty":1}
                user_ctx.set("order_state", state)
                user_ctx.set("last_selected_product", product_obj.get("name"))
                return TEMPLATES.get("reserve_success", "✅ Резерв выполнен для ‘{product_name}’. Номер заказа: {order_id}.\nПожалуйста, укажите ФИО и телефон.").format(product_name=product_obj.get('name'), order_id=order_id), state
            else:
                avail_lines = _format_avail_lines(get_available_products() or [])
                return TEMPLATES.get("reserve_failed_with_avail", "К сожалению, ‘{product_name}’ закончился.\nСейчас в наличии:\n{available_list}").format(product_name=product_obj.get('name'), available_list=avail_lines), {}
        elif MID_CONF <= score < HIGH_CONF:
            user_ctx.set("pending_confirmation", {"product_name": product_obj.get("name"), "product_id": product_id, "qty":1, "score": score})
            return TEMPLATES.get("confirm_product", "Я нашёл «{product_name}». Вы имели в виду её? (да / нет)").format(product_name=product_obj.get('name')), {}
        else:
            candidates = []
            for p in PRODUCTS:
                if normalize_text(q) in normalize_text(p.get("name")) or normalize_text(q) in normalize_text(p.get("base","")):
                    candidates.append(p.get("name"))
            if not candidates:
                candidates = [r['name'] for r in (get_available_products() or [])[:8]]
            if not candidates:
                return TEMPLATES.get("low_conf_no_candidates", "К сожалению, не могу точно понять, что вы хотите. Напишите модель точно или выберите из каталога."), {}
            cand_str = "\n".join(f"• {c}" for c in candidates[:8])
            return TEMPLATES.get("low_conf_candidates", "Не совсем уверен, имелось в виду одно из этих: \n{candidates}").format(candidates=cand_str), {}
    else:
        ok = reserve_product(candidate, 1)
        if ok:
            order_id = str(uuid.uuid4())
            state = {"stage":"awaiting_contact","order_id":order_id,"product_name":candidate,"reserved_qty":1}
            user_ctx.set("order_state", state)
            user_ctx.set("last_selected_product", candidate)
            return TEMPLATES.get("reserve_success", "✅ Резерв выполнен для ‘{product_name}’. Номер заказа: {order_id}.\nПожалуйста, укажите ФИО и телефон.").format(product_name=candidate, order_id=order_id), state
        else:
            avail_lines = _format_avail_lines(get_available_products() or [])
            return TEMPLATES.get("reserve_failed_with_avail", "К сожалению, ‘{product_name}’ закончился.\nСейчас в наличии:\n{available_list}").format(product_name=candidate, available_list=avail_lines), {}
