# src/agents/subagents.py
from typing import Optional
import asyncio
import uuid
import logging

from agents import Agent, function_tool
from agents.model_settings import ModelSettings
from pydantic import BaseModel, Field
from agents.run_context import RunContextWrapper

from src.config import PRODUCTS, TEMPLATES
from src.integrations.google_sheets import (
    reserve_product,
    get_available_products,
    create_order_in_reserved_area,
    get_product_stock,
)
from src.universe_mapping import (
    get_universe_info,
    get_universe_by_product_name,
    search_products_by_universe,
)

logger = logging.getLogger(__name__)

# Настройки: вынесены в константы. tool_choice="required" — заставляет агент использовать инструменты.
DEFAULT_SUBAGENT_SETTINGS = ModelSettings(temperature=0.0, max_tokens=300, tool_choice="required")

INSTR = {
    'browsing': "Ты — суб-агент просмотра ассортимента. Отвечай строго по каталогу, не выдумывай товары.",
    'order':    "Ты — суб-агент оформления заказа. Делай только резерв и заполнение контекста; не делай финальной оплаты.",
    'contact':  "Ты — суб-агент сбора контактов. Сохраняй только то, что прислал пользователь.",
    'address':  "Ты — суб-агент сбора адреса доставки.",
    'payment':  "Ты — суб-агент симуляции оплаты (в демо).",
    'faq':      "Ты — суб-агент FAQ. Отвечай дружелюбно и по-человечески, кратко и точно. Всегда вызывай подходящий инструмент и возвращай только его вывод.",
}

# ----- browsing agent (singleton factory) -----
_browsing_agent: Optional[Agent] = None

def _search_products_local(query: str) -> str:
    from src.utils.normalize import normalize_text, find_best_product_match
    q = (query or "").strip()
    if not q:
        return "Уточните, что искать."
    qn = normalize_text(q)
    matches = []
    for p in PRODUCTS or []:
        if qn in normalize_text(p.get('name') or "") or qn in normalize_text(p.get('base') or ""):
            matches.append(p)
    if not matches:
        best, score = find_best_product_match(q, PRODUCTS)
        if best:
            matches = [best]
    if not matches:
        return "Ничего не найдено в каталоге. Уточните, пожалуйста."
    lines = []
    for p in matches[:20]:
        pid = p.get('id') or normalize_text(p.get('name'))
        price = p.get('price') or '-'
        base = p.get('base') or ''
        lines.append(f"{pid} — {p.get('name')} — {price} ₽ — {base}")
    return "\n".join(lines)

@function_tool
def get_assortment() -> str:
    lines = [f"• {p['name']}" for p in PRODUCTS[:20]]
    return "\n".join(lines)

@function_tool
def search_products(query: str) -> str:
    return _search_products_local(query)

def create_browsing_agent():
    global _browsing_agent
    if _browsing_agent:
        return _browsing_agent
    _browsing_agent = Agent(
        name="browsing_agent",
        instructions=INSTR['browsing'],
        model="gpt-4o-mini",
        model_settings=DEFAULT_SUBAGENT_SETTINGS,
        tools=[get_assortment, search_products],
        tool_use_behavior="stop_on_first_tool",  # обязать использовать инструмент
    )
    return _browsing_agent

# ----- order agent -----
_order_agent: Optional[Agent] = None

class OrderHandoffInput(BaseModel):
    product_name: str = Field(..., description="Название товара для оформления заказа")

@function_tool
def find_and_reserve(context: RunContextWrapper, product_name: str, qty: int = 1) -> str:
    from src.utils.normalize import find_best_product_match, normalize_text
    product, score = find_best_product_match(product_name, PRODUCTS)
    if not product:
        return f"Товар '{product_name}' не найден в каталоге."
    product_id = product.get('id') or normalize_text(product.get('name'))
    success = reserve_product(product_id, qty)
    if not success:
        return f"К сожалению, '{product.get('name')}' сейчас недоступен."
    order_id = str(uuid.uuid4())
    context.set_many({
        "order_id": order_id,
        "product_id": product_id,
        "product_name": product.get('name'),
        "reserved_qty": qty,
    })
    logger.info(f"Reserved '{product.get('name')}' (id={product_id}), order_id={order_id}")
    return f"✅ Резерв выполнен для '{product.get('name')}'. Номер заказа: {order_id}. Далее: собираем ваши данные."

@function_tool
def start_order_process() -> str:
    return "📝 Укажите ФИО и телефон (email — опционально)."

def create_order_agent():
    global _order_agent
    if _order_agent:
        return _order_agent
    _order_agent = Agent(
        name="order_agent",
        instructions=INSTR['order'],
        model="gpt-4o-mini",
        model_settings=DEFAULT_SUBAGENT_SETTINGS,
        tools=[find_and_reserve, start_order_process],
        tool_use_behavior="stop_on_first_tool",
    )
    return _order_agent

# ----- contact agent -----
_contact_agent: Optional[Agent] = None

class ContactHandoffInput(BaseModel):
    full_name: str = Field(..., min_length=2, description="ФИО клиента")
    phone: str = Field(..., description="Номер телефона клиента")
    email: Optional[str] = Field(None, description="Email клиента (опционально)")

@function_tool
def collect_contact_info(context: RunContextWrapper, full_name: str, phone: str, email: Optional[str] = None) -> str:
    context.set_many({"full_name": full_name, "phone": phone, "email": email})
    return "Контакты сохранены. Пожалуйста, укажите адрес: город, улица, дом, кв."

def create_contact_agent():
    global _contact_agent
    if _contact_agent:
        return _contact_agent
    _contact_agent = Agent(
        name="contact_agent",
        instructions=INSTR['contact'],
        model="gpt-4o-mini",
        model_settings=DEFAULT_SUBAGENT_SETTINGS,
        tools=[collect_contact_info],
        tool_use_behavior="stop_on_first_tool",
    )
    return _contact_agent

# ----- address agent -----
_address_agent: Optional[Agent] = None

class AddressHandoffInput(BaseModel):
    address: str = Field(..., min_length=5, description="Адрес доставки")

@function_tool
def collect_address(context: RunContextWrapper, address: str) -> str:
    context.set("address", address)
    return "Адрес сохранён. Если оплатили — сообщите сумму и дату, я отмечу (менеджер подтвердит оплату)."

def create_address_agent():
    global _address_agent
    if _address_agent:
        return _address_agent
    _address_agent = Agent(
        name="address_agent",
        instructions=INSTR['address'],
        model="gpt-4o-mini",
        model_settings=DEFAULT_SUBAGENT_SETTINGS,
        tools=[collect_address],
        tool_use_behavior="stop_on_first_tool",
    )
    return _address_agent

# ----- payment agent -----
_payment_agent: Optional[Agent] = None

class PaymentHandoffInput(BaseModel):
    order_id: str = Field(..., description="Идентификатор заказа")
    amount: int = Field(..., ge=1, description="Сумма к оплате")

@function_tool
async def process_payment(context: RunContextWrapper, order_id: str, amount: int) -> str:
    await asyncio.sleep(0.5)
    order_data = {
        "order_id": order_id,
        "product_name": context.get("product_name"),
        "full_name": context.get("full_name"),
        "phone": context.get("phone"),
        "email": context.get("email") or "",
        "address": context.get("address") or "",
        "amount": amount,
        "source": "AGENT",
        "user_id": context.get("user_id"),
    }
    row = create_order_in_reserved_area(order_data, sheet_name='клиенты', worksheet_name='2025', start_row=650)
    if row:
        return f"Оплата {amount} ₽ по заказу #{order_id} зафиксирована (строка {row}). Менеджер проверит оплату."
    return f"Оплата {amount} ₽ по заказу #{order_id} зафиксирована, но не удалось записать в таблицу."

def create_payment_agent():
    global _payment_agent
    if _payment_agent:
        return _payment_agent
    _payment_agent = Agent(
        name="payment_agent",
        instructions=INSTR['payment'],
        model="gpt-4o-mini",
        model_settings=DEFAULT_SUBAGENT_SETTINGS,
        tools=[process_payment],
        tool_use_behavior="stop_on_first_tool",
    )
    return _payment_agent

# ----- faq agent -----
_faq_agent: Optional[Agent] = None

@function_tool
def faq_greeting() -> str:
    return TEMPLATES.get("greeting_availability", "Привет! Чем могу помочь?")

@function_tool
def faq_workshop_about() -> str:
    return TEMPLATES.get("workshop_about", "Мы – керамическая мастерская ручной работы.")

@function_tool
def faq_care_instructions() -> str:
    return TEMPLATES.get("care_instructions", "Ополаскивайте горячей водой, избегайте резких перепадов температур.")

@function_tool
def faq_delivery_info() -> str:
    parts = [
        TEMPLATES.get("delivery_options", "Доставка: СДЭК или Почта России."),
        TEMPLATES.get("lead_time_brief", "Если в наличии — быстро; изготовление — 2–5 недель."),
    ]
    return "\n\n".join(parts)

@function_tool
def faq_payment_options() -> str:
    parts = [
        TEMPLATES.get("payment", "Оплата переводом на карту."),
        TEMPLATES.get("receipt_after_payment", "По оплате отправляем чек из налоговой."),
        TEMPLATES.get("alternative_platforms", "Также доступны альтернативные площадки."),
    ]
    return "\n\n".join(parts)

@function_tool
def faq_packaging_info() -> str:
    return TEMPLATES.get("packaging", "Надёжная многоуровневая упаковка для сохранности изделия.")

@function_tool
def faq_availability(product_name: str = "") -> str:
    name = (product_name or "").strip()
    if not name:
        avail = get_available_products()
        if not avail:
            return "Пока нет данных по наличию."
        lines = [f"• {p['name']} — {p['quantity']} шт." for p in avail[:20]]
        return "Доступно сейчас:\n" + "\n".join(lines)
    stock = get_product_stock(name)
    if stock.get('available'):
        return TEMPLATES.get("stock_available", "В наличии: {product_name} — {quantity} шт.").format(product_name=name, quantity=stock.get('quantity', 0))
    return TEMPLATES.get("stock_unavailable", "{product_name} сейчас нет. Срок изготовления 2–5 недель.").format(product_name=name)

@function_tool
def faq_universe_details(q: str) -> str:
    q = (q or "").strip()
    if not q:
        return "Уточните, пожалуйста, вселенную или модель."
    if get_universe_by_product_name:
        uni = get_universe_by_product_name(q)
        if uni:
            info = get_universe_info(uni) or {}
            return f"Вселенной товара '{q}' является {uni}. {info.get('description','')}"
    items = search_products_by_universe(q) or []
    if items:
        lines = [f"• {n}" for n in items[:20]]
        return "Товары по вселенной:\n" + "\n".join(lines)
    return "По запросу ничего не найдено."

def create_faq_agent():
    global _faq_agent
    if _faq_agent:
        return _faq_agent
    # Важно: tool_use_behavior="stop_on_first_tool" — чтобы агент не "философствовал" сам
    _faq_agent = Agent(
        name="faq_agent",
        instructions=INSTR['faq'],
        model="gpt-4o-mini",
        model_settings=DEFAULT_SUBAGENT_SETTINGS,
        tools=[
            faq_greeting, faq_workshop_about, faq_care_instructions,
            faq_delivery_info, faq_payment_options, faq_packaging_info,
            faq_availability, faq_universe_details
        ],
        tool_use_behavior="stop_on_first_tool",
    )
    return _faq_agent

# Backwards-compatible factory wrappers
__all__ = [
    "create_browsing_agent", "create_order_agent", "create_contact_agent",
    "create_address_agent", "create_payment_agent", "create_faq_agent",
]
