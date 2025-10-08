# src/handoffs/handoff.py
from typing import List
from agents import handoff
from src.agents.subagents import (
    create_browsing_agent,
    create_order_agent,
    create_contact_agent,
    create_address_agent,
    create_payment_agent,
    create_faq_agent,
)
from src.models import (
    OrderHandoffInput,
    ContactHandoffInput,
    AddressHandoffInput,
    PaymentHandoffInput,
)
from agents.run_context import RunContextWrapper

# Добавляем PRODUCTS из центрального конфига (каталог = единственный источник правды)
from src.config import PRODUCTS


def create_handoffs() -> List:
    """
    Возвращает список handoff-обёрток для Open Agent SDK.
    Эти handoffs используются главным агентом для делегирования задач суб-агентам.
    """
    # Создаем экземпляры субагентов (фабрики создают/возвращают экземпляры)
    browsing_agent = create_browsing_agent()
    order_agent = create_order_agent()
    contact_agent = create_contact_agent()
    address_agent = create_address_agent()
    payment_agent = create_payment_agent()
    faq_agent = create_faq_agent()

    # Обработчики входа (заполняют контекст; агент возвращается из параметра handoff)
    def on_order(ctx: RunContextWrapper, inp: OrderHandoffInput):
        # На уровне handoff — лучшая практика делать локальный импорт вспомогательных утилит,
        # чтобы избежать потенциальных циклических импортов при старте приложения.
        from src.utils.normalize import normalize_text

        prod_name = (inp.product_name or "").strip()
        # ищем канонический продукт по normalized name
        product = next(
            (p for p in (PRODUCTS or []) if normalize_text(p.get('name') or "") == normalize_text(prod_name)),
            None
        )
        if product:
            ctx.set_many({
                "product_name": product.get('name'),
                "product_id": product.get('id') or normalize_text(product.get('name')),
            })
        else:
            # если не нашли — сохраняем как текст, чтобы агент мог спросить уточнение
            ctx.set("product_name", prod_name)

    def on_contact(ctx: RunContextWrapper, inp: ContactHandoffInput):
        # Нормализуем e-mail (убираем пробелы/мусор внутри, приводим к нижнему регистру)
        email = (inp.email or "").strip().lower()
        email = email.replace(" ", "")
        ctx.set_many({
            "full_name": inp.full_name.strip(),
            "phone": inp.phone.strip(),
            "email": email,
        })

    def on_address(ctx: RunContextWrapper, inp: AddressHandoffInput):
        ctx.set("address", inp.address.strip())

    def on_payment(ctx: RunContextWrapper, inp: PaymentHandoffInput):
        ctx.set_many({
            "order_id": inp.order_id,
            "amount": inp.amount,
        })

    return [
        handoff(
            browsing_agent,
            tool_name_override="browsing_handoff",
            tool_description_override="Просмотр ассортимента",
        ),
        handoff(
            order_agent,
            on_handoff=on_order,
            input_type=OrderHandoffInput,
            tool_name_override="order_handoff",
            tool_description_override="Оформление заказа",
        ),
        handoff(
            contact_agent,
            on_handoff=on_contact,
            input_type=ContactHandoffInput,
            tool_name_override="contact_handoff",
            tool_description_override="Сбор контактов",
        ),
        handoff(
            address_agent,
            on_handoff=on_address,
            input_type=AddressHandoffInput,
            tool_name_override="address_handoff",
            tool_description_override="Сбор адреса",
        ),
        handoff(
            payment_agent,
            on_handoff=on_payment,
            input_type=PaymentHandoffInput,
            tool_name_override="payment_handoff",
            tool_description_override="Оплата заказа",
        ),
        handoff(
            faq_agent,
            tool_name_override="faq_handoff",
            tool_description_override="Ответы на вопросы о мастерской, уходе, доставке и оплате",
        ),
    ]
