# src/handlers/message_handler.py
import re
import logging
from agents import Runner
from src.persistence import PersistentAgentContext
from src.config import TEMPLATES, logger, RESET_ON_GREETING, ALLOW_TEST_RESET_COMMAND, MAX_VK_MESSAGE_LEN, SESSION_TIMEOUT_MINUTES
from src.handlers.humanizer import humanize
from src.handlers.intent import detect_intent_fast_then_llm
from src.handlers.product_mention import handle_product_mention
from src.handlers.order_adapter import process_pending_confirmation, start_purchase_flow
from src.handlers.faq_adapter import faq_answer
from typing import List

# enable module-specific debug temporarily
_module_logger = logging.getLogger(__name__)
_module_logger.setLevel(logging.DEBUG)

# helper for trimming long outputs
def safe_trim(text: str, max_len: int = None) -> str:
    if not text:
        return text
    max_len = max_len or MAX_VK_MESSAGE_LEN
    if len(text) <= (max_len or 3500):
        return text
    trimmed = text[: (max_len or 3500)].rsplit(" ", 1)[0]
    return trimmed + "\n\n[Сообщение обрезано — напишите «подробнее», если нужно.]"

def get_message_handler(agent):
    async def handler(user_id: int, text: str, history: List[dict]):
        q_raw = (text or "").replace("<br>", " ").strip()
        tmp_q = q_raw[:120].replace("\\n", " ")
        print(f"[Q][{user_id}] {tmp_q}")

        user_ctx = PersistentAgentContext(str(user_id))
        user_ctx.set("user_id", str(user_id))

        # inactivity-based reset (preferred over auto reset on greeting)
        try:
            import time as _t
            last = user_ctx.get("last_activity_ts")
            if last and (int(_t.time()) - int(last)) > (SESSION_TIMEOUT_MINUTES * 60):
                user_ctx.clear()
                user_ctx.set("user_id", str(user_id))
                logger.info(f"context reset by inactivity for user {user_id}")
        except Exception:
            pass

        # 0) pending yes/no confirmation
        pending_reply, pending_state = await process_pending_confirmation(user_ctx, text)
        if pending_reply:
            friendly = humanize(pending_reply, kind="confirm", ctx={"full_name": user_ctx.get("full_name"), "product_name": (pending_state or {}).get("product_name")})
            friendly = safe_trim(friendly)
            new_history = list(history) + [{"role":"user","content":text},{"role":"assistant","content":friendly}]
            print(f"[A][{user_id}] {friendly[:200]}")
            return friendly, new_history

        # quick reset command in dev
        if ALLOW_TEST_RESET_COMMAND and re.fullmatch(r"\s*(reset|/reset|сброс|/сброс)\s*", q_raw.lower()):
            user_ctx.clear()
            reply = TEMPLATES.get("context_reset_done", "Контекст диалога и оформление сброшены. Начнём с чистого листа. Что подсказать?")
            friendly = humanize(reply, kind="neutral", ctx={})
            friendly = safe_trim(friendly)
            new_history = list(history) + [{"role":"user","content":text},{"role":"assistant","content":friendly}]
            print(f"[A][{user_id}] {friendly[:200]}")
            return friendly, new_history

        # conditional reset on greeting (only short and non-product messages)
        if RESET_ON_GREETING:
            words = [w for w in re.split(r"\s+", q_raw.strip()) if w]
            maybe_greet = re.search(r"\b(привет|здравствуйте|здраст|здрасти|хай|hello|hi|добрый)\b", q_raw.lower())
            has_product_words = bool(re.search(r"\b(кружк|куп|заказ)\w*", q_raw.lower()))
            short = len(words) <= 3
            # try a quick high-cutoff product match to avoid reset if it looks like a product mention
            looks_like_product = False
            if short and not has_product_words:
                from src.utils.normalize import find_best_product_match
                prod, sc = find_best_product_match(q_raw, __import__('src.config').config.PRODUCTS, cutoff=0.9)
                looks_like_product = bool(prod and (sc or 0.0) >= 0.9)
            if maybe_greet and short and not has_product_words and not looks_like_product:
                user_ctx.clear()
                user_ctx.set("user_id", str(user_id))
                reply = TEMPLATES.get("greeting_availability", "Привет! Чем могу помочь?")
                friendly = humanize(reply, kind="neutral", ctx={})
                friendly = safe_trim(friendly)
                new_history = list(history) + [{"role":"user","content":text},{"role":"assistant","content":friendly}]
                print(f"[A][{user_id}] {friendly[:200]}")
                return friendly, new_history

        # load order state
        order_state = user_ctx.get("order_state")

        # detect intent (hybrid)
        # we can pass a product hint by running a quick local product mention probe
        product_hint = None
        try:
            from src.utils.normalize import find_best_product_match
            cand, sc = find_best_product_match(q_raw, __import__('src.config').config.PRODUCTS)
            if cand and sc and sc >= 0.85:
                product_hint = {"name": cand.get("name"), "score": sc}
        except Exception:
            product_hint = None
        intent, intent_conf = await detect_intent_fast_then_llm(user_ctx.get("user_id"), text, history, order_state, product_hint)
        logger.debug(f"intent_debug user={user_id} intent={intent} conf={intent_conf:.2f} text={q_raw!r}")

        # if uncertain and no active order — ask short clarifier
        if (intent_conf < 0.6) and (intent not in ("provide_contact","provide_address","confirm_order","cancel","resume_order")) and (not order_state):
            ask = TEMPLATES.get("ask_clarify_intent", "Хочу уточнить: вы спрашиваете про условия (уход/доставка/оплата) или хотите оформить заказ?")
            pick = TEMPLATES.get("ask_pick_topic", "Что подсказать: уход, оплата, доставка или наличие конкретной модели?")
            combined = f"{ask}\n\n{pick}"
            friendly = humanize(combined, kind="neutral", ctx={"full_name": user_ctx.get("full_name")})
            friendly = safe_trim(friendly)
            new_history = list(history) + [{"role":"user","content":text},{"role":"assistant","content":friendly}]
            print(f"[A][{user_id}] {friendly[:200]}")
            return friendly, new_history

        # === try product mention handler FIRST (useful for "I want X" messages) ===
        logger.debug("product_mention: trying for text=%r", q_raw)
        prod_reply, prod_state, prod_handled = await handle_product_mention(user_ctx, text)
        logger.debug("product_mention: handled=%s state_present=%s", prod_handled, bool(prod_state))
        if prod_handled:
            friendly = humanize(prod_reply or "", kind="neutral", ctx={"full_name": user_ctx.get("full_name")})
            friendly = safe_trim(friendly)
            new_history = list(history) + [{"role":"user","content":text},{"role":"assistant","content":friendly}]
            print(f"[A][{user_id}] {friendly[:200]}")
            return friendly, new_history

        # informational intents (faq/product/browse)
        if intent in ("product_question","faq","browse"):
            # pause order if exists
            if order_state:
                order_state['paused'] = True
                user_ctx.set("order_state", order_state)
                logger.info(f"user {user_id} order paused (order_id={order_state.get('order_id')})")

            # faq/local quick answers
            faq = faq_answer(text)
            if faq:
                friendly = humanize(faq, kind="neutral", ctx={"full_name": user_ctx.get("full_name")})
                friendly = safe_trim(friendly)
                new_history = list(history) + [{"role":"user","content":text},{"role":"assistant","content":friendly}]
                print(f"[A][{user_id}] {friendly[:200]}")
                return friendly, new_history

        # resume order
        if intent == "resume_order" and order_state:
            order_state.pop('paused', None)
            user_ctx.set("order_state", order_state)
            stage = order_state.get("stage")
            if stage == "awaiting_contact":
                reply = "Отлично — вернулись к заказу. Пожалуйста, пришлите ФИО и телефон (email — опционально)."
            elif stage == "awaiting_address":
                reply = "Продолжаем: укажите, пожалуйста, адрес доставки: город, улица, дом, кв."
            else:
                reply = "Продолжаем оформление. Что удобнее: указать контакты или сразу адрес?"
            friendly = humanize(reply, ctx={"full_name": user_ctx.get("full_name")})
            friendly = safe_trim(friendly)
            new_history = list(history) + [{"role":"user","content":text},{"role":"assistant","content":friendly}]
            print(f"[A][{user_id}] {friendly[:200]}")
            return friendly, new_history

        # handle order flow (contact/address/confirm) via start_purchase_flow
        try:
            reply, state = await start_purchase_flow(user_ctx, text)
            if state:
                user_ctx.set("order_state", state)
            friendly = humanize(reply or "", kind="neutral", ctx={"full_name": user_ctx.get("full_name"), "product_name": (state or {}).get("product_name")})
            friendly = safe_trim(friendly)
            new_history = list(history) + [{"role":"user","content":text},{"role":"assistant","content":friendly}]
            print(f"[A][{user_id}] {friendly[:200]}")
            # update last activity
            try:
                import time as _t
                user_ctx.set("last_activity_ts", int(_t.time()))
            except Exception:
                pass
            return friendly, new_history
        except Exception as e:
            logger.exception("start_purchase_flow error")
            fallback = TEMPLATES.get("generic_fallback", "Я пока не понял запрос. Могу показать, что сейчас в наличии, или помочь с оформлением заказа.")
            friendly = humanize(fallback, kind="neutral", ctx={"full_name": user_ctx.get("full_name")})
            friendly = safe_trim(friendly)
            new_history = list(history) + [{"role":"user","content":text},{"role":"assistant","content":friendly}]
            print(f"[A][{user_id}] {friendly[:200]}")
            try:
                import time as _t
                user_ctx.set("last_activity_ts", int(_t.time()))
            except Exception:
                pass
            return friendly, new_history

    return handler
