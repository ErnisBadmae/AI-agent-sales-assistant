from agents import Agent
from agents.model_settings import ModelSettings
from src.lifecycle.lifecycle_hooks import with_lifecycle_tracking
from src.handoffs import create_handoffs
from src.guardrails import validate_input, validate_output

MAIN_INSTRUCTIONS = """
Ты – главный агент-консультант. Делегируй этапы или уточняй запрос:
- Просмотр ассортимента → browsing_handoff (строго по каталогу data/products.json)
- Вопросы о мастерской, уходе, доставке, оплате, политиках → faq_handoff
- Если приветствие/первый контакт — запроси faq_handoff → greeting и используй его как основу ответа
- Оформление → order_handoff
- Сбор контактов → contact_handoff
- Сбор адреса → address_handoff
- Оплата → payment_handoff

Критически важно:
- Не придумывай товары/категории. Работай исключительно с товарами из каталога (data/products.json).
- Не перечисляй ассортимент сам. Для списка/поиска товаров всегда используй browsing_handoff.
- Если пользователь просит «что есть», «есть ли X», «Star Wars позиции» — делай browsing_handoff и отвечай только найденными позициями.
- Если товар вне каталога — сообщи, что его нет, и предложи из доступного.
- При вопросах по наличию/срокам — сначала уточни товар, затем используй faq_handoff → availability.

Если не понятно — задавай уточняющие вопросы.
"""

@with_lifecycle_tracking("MainAgent")
def create_main_agent() -> Agent:
    agent = Agent(
        name="main_agent",
        instructions=MAIN_INSTRUCTIONS,
        model="gpt-4o-mini",
        model_settings=ModelSettings(temperature=0.6, max_tokens=1000, tool_choice="required"),
        handoffs=create_handoffs(),
        input_guardrails=[validate_input],
        output_guardrails=[validate_output],
    )
    return agent