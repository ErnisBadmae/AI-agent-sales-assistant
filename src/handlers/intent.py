# src/handlers/intent.py
import re
import json
from typing import Optional, Tuple, List, Dict
from agents import Runner
from src.agents.intent_agent import create_intent_agent
from src.utils.normalize import find_best_product_match
from src.config import PRODUCTS, logger

# thresholds
INTENT_LLM_CONF_THRESHOLD = 0.70
LLM_MIN_LENGTH = 8

# create singleton INTENT_AGENT
INTENT_AGENT = create_intent_agent()

def detect_intent_rules_only(text: str) -> Tuple[str, float]:
    txt = (text or "").strip()
    q = txt.lower()
    # yes/no confirmations
    if re.fullmatch(r'\s*(?:да|ага|куплю|хочу|подтверждаю|ok|ок)[\.\!\?]?\s*', q):
        return "confirm_order", 0.99
    if re.fullmatch(r'\s*(?:нет|не|отмена|отменить)[\.\!\?]?\s*', q):
        return "cancel", 0.99
    if re.search(r"\bвопрос\b", q):
        return "faq", 0.9
    if re.search(r"\b(всё понятно|всё,? спасибо|всё спасибо|все понятно|все,? спасибо|нет,? всё)\b", q):
        return "resume_order", 0.95
    if re.search(r"\+?\d[\d\s\-\(\)]{7,}\d", txt) or re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", txt):
        return "provide_contact", 0.95
    if re.search(r"\b(ул|улиц|просп|пр-т|дом|кв|квартира|город|адрес)\b", q):
        return "provide_address", 0.9
    if any(tok in q for tok in ("что есть", "каталог", "покажи", "есть ли", "ассорт", "в ассортименте")):
        return "browse", 0.9
    # question-like -> try fuzzy product match
    if "?" in txt or re.search(r'\b(что|как|сколько|где|когда|почему|можно|нужно|подойд|подходит|расскаж|опиш)\b', q):
        try:
            best, score = find_best_product_match(txt, PRODUCTS)
        except Exception:
            best, score = None, 0.0
        if best and score >= 0.45:
            return "product_question", 0.8
        return "faq", 0.8
    return "other", 0.0

async def detect_intent_fast_then_llm(user_id: str, text: str, history: List[Dict], order_state: Optional[dict] = None, product_hint: Optional[Dict] = None) -> Tuple[str, float]:
    """
    Hybrid detector: rules first, then optional LLM classifier when rules are uncertain.
    Returns (intent, confidence).
    """
    rule_intent, rule_conf = detect_intent_rules_only(text)

    # accept obvious rules immediately
    if rule_conf >= 0.8 or rule_intent in ("provide_contact","provide_address","confirm_order","cancel","browse","resume_order"):
        return rule_intent, rule_conf

    if len((text or "").strip()) < LLM_MIN_LENGTH:
        return rule_intent, rule_conf

    if INTENT_AGENT is None:
        logger.debug("INTENT_AGENT not available — fallback to rules")
        return rule_intent, rule_conf

    # prepare compact payload (history + order_state). Keep short to avoid token blowup.
    recent = []
    try:
        for item in (history or [])[-6:]:
            recent.append({"role": item.get("role","user"), "text": item.get("content","")})
    except Exception:
        recent = [{"role":"user","text": text}]
    recent.append({"role":"user","text": text})

    ctx_payload = {
        "history": recent,
        "last_message": text,
        "order_state": {
            "order_id": (order_state or {}).get("order_id"),
            "stage": (order_state or {}).get("stage"),
            "product_name": (order_state or {}).get("product_name"),
        } if order_state else None,
        "product_hint": {
            "name": product_hint.get("name"),
            "score": product_hint.get("score")
        } if product_hint else None,
    }

    try:
        res = await Runner.run(INTENT_AGENT, input=json.dumps(ctx_payload, ensure_ascii=False))
        out = getattr(res, "final_output", "") or ""
    except Exception as e:
        logger.warning(f"Intent agent run failed: {e}")
        return rule_intent, rule_conf

    # parse JSON
    try:
        m = re.search(r'\{.*\}', out, flags=re.S)
        src = m.group(0) if m else out
        parsed = json.loads(src)
    except Exception:
        logger.warning(f"intent_agent returned unparsable output: {out!r}")
        return rule_intent, rule_conf

    intent = parsed.get("intent") if isinstance(parsed.get("intent"), str) else "other"
    confidence = float(parsed.get("confidence") or 0.0)
    explain = parsed.get("explain") or ""

    allowed = {"product_question","faq","browse","provide_contact","provide_address","confirm_order","cancel","other","resume_order"}
    if intent not in allowed:
        logger.warning(f"intent_agent suggested unknown intent {intent!r}, fallback to rules")
        return rule_intent, rule_conf

    if confidence >= INTENT_LLM_CONF_THRESHOLD:
        logger.debug(f"Intent LLM accepted: {intent} (conf={confidence:.2f}) explain={explain}")
        return intent, confidence
    if confidence > rule_conf and confidence >= 0.6:
        return intent, confidence

    return rule_intent, rule_conf
