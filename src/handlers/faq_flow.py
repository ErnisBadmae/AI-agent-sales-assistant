# src/handlers/faq_flow.py
from typing import Optional
from src.config import TEMPLATES, PRODUCTS
from src.integrations.google_sheets import get_available_products, get_product_stock
from src.utils.normalize import normalize_text

# universe utilities may be optional
try:
    from src.universe_mapping import get_universe_info, get_universe_by_product_name, search_products_by_universe
except Exception:
    get_universe_info = None
    get_universe_by_product_name = None
    search_products_by_universe = None

def handle_faq_intent(text: str) -> Optional[str]:
    q = (text or "").lower()
    # расширенные приветствия
    if any(k in q for k in ("привет", "здравствуйте", "здраст", "здрасти", "добрый", "hi", "hello", "хай", "здарова", "дарова")):
        return TEMPLATES.get("greeting_availability", "Привет! Чем могу помочь?")
    if any(k in q for k in ("мастерск", "мы делаем", "о нас", "мастерская")):
        return TEMPLATES.get("workshop_about", "Мы – керамическая мастерская ручной работы.")
    if any(k in q for k in ("уход", "мыть", "посудомоеч", "посудомойк", "микроволнов", "микроволновк", "свч", "трес", "температур")):
        return TEMPLATES.get("care_instructions", "Ополаскивайте горячей водой, избегайте резких перепадов температуры. СВЧ — только без металлических добавок в глазури; посудомойка — для глазури без акрила.")
    if any(k in q for k in ("достав", "сдэк", "почт", "срок", "когда прид", "сколько по времени")):
        parts = [TEMPLATES.get("delivery_options", "Доставка: СДЭК или Почта России."),
                 TEMPLATES.get("lead_time_brief", "Если в наличии — быстро; изготовление — 2–5 недель.")]
        return "\n\n".join(parts)
    if any(k in q for k in ("оплат", "карта", "перевод", "чек", "реквизит", "vk pay", "вк пей")):
        parts = [TEMPLATES.get("payment", "Оплата переводом на карту."),
                 TEMPLATES.get("receipt_after_payment", "По оплате отправляем чек из налоговой."),
                 TEMPLATES.get("alternative_platforms", "Также доступны альтернативные площадки.")]
        return "\n\n".join(parts)
    if any(k in q for k in ("упаков", "хрупк", "короб", "пленк", "пузыр")):
        return TEMPLATES.get("packaging", "Надёжная многоуровневая упаковка для сохранности изделия.")
    if any(k in q for k in ("налич", "есть ли", "в наличии", "сколько", "наличие")):
        for p in PRODUCTS or []:
            name = p.get("name") or ""
            if name and (normalize_text(name) in normalize_text(q) or normalize_text(q) in normalize_text(name)):
                stock = get_product_stock(name) or {}
                if stock.get("available"):
                    return TEMPLATES.get("stock_available", "В наличии: {product_name} — {quantity} шт.").format(product_name=name, quantity=stock.get("quantity", 0))
                return TEMPLATES.get("stock_unavailable", "{product_name} сейчас нет. Срок изготовления 2–5 недель.").format(product_name=name)
        avail = get_available_products() or []
        if avail:
            lines = [f"• {r['name']} — {r.get('quantity', 0)} шт." for r in avail[:12]]
            return "Сейчас в наличии:\n" + "\n".join(lines)
        return TEMPLATES.get("lead_time_brief", "Если в наличии — отправка сегодня-завтра; изготовление — 2–5 недель.")
    if any(k in q for k in ("вселен", "фандом", "игр", "бренд")):
        # try product->universe
        for p in PRODUCTS or []:
            if normalize_text(p.get("name")) in normalize_text(q):
                if get_universe_by_product_name:
                    uni = get_universe_by_product_name(p.get("name"))
                    if uni:
                        info = get_universe_info(uni) if get_universe_info else {}
                        return f"Вселенной товара '{p.get('name')}' является {uni}. {info.get('description','')}"
        if search_products_by_universe:
            uni_query = q.strip()
            items = search_products_by_universe(uni_query) or []
            if items:
                head = f"Товары по вселенной '{uni_query}':"
                lines = [f"• {n}" for n in items[:20]]
                return "\n".join([head] + lines)
        return "Уточните, пожалуйста, название вселенной или модель — покажу, что есть."
    return None
