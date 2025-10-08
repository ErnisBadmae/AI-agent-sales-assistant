from agents import input_guardrail, output_guardrail, GuardrailFunctionOutput
from src.config import PRODUCTS
import re
from typing import Dict, Any


@input_guardrail
def validate_input(context, agent, input_data) -> GuardrailFunctionOutput:
    # Извлекаем текст из str или списка input items
    if isinstance(input_data, str):
        txt = input_data.strip()
    else:
        txt = ""
        try:
            # Берем последнее пользовательское сообщение
            for item in reversed(input_data):
                if isinstance(item, dict) and item.get("role") == "user":
                    content = item.get("content", "")
                    if isinstance(content, str):
                        txt = content.strip()
                        break
        except Exception:
            txt = ""

    # Quiet mode: avoid noisy debug prints in production logs
    if not txt:
        return GuardrailFunctionOutput(tripwire_triggered=True, output_info="Пустой запрос")
    if len(txt) > 500:
        return GuardrailFunctionOutput(tripwire_triggered=True, output_info="Слишком длинный запрос")
    # Если собираем контакты — валидируем email и телефон
    if getattr(agent, 'name', '') == 'contact_agent':
        txt = txt.strip()
        # простая проверка: обязательно телефон и ФИО (имя/фамилия)
        phone_match = re.search(r"\+?\d[\d\s\-\(\)]{7,}\d", txt)
        name_parts = txt.split()
        if not phone_match or len(name_parts) < 2:
            return GuardrailFunctionOutput(tripwire_triggered=True, output_info="Нужно ФИО и телефон (email опционален)")
    return GuardrailFunctionOutput(tripwire_triggered=False, output_info="OK")


@output_guardrail
def validate_output(context, agent, output_text: str) -> GuardrailFunctionOutput:
    # Сначала ищем потенциальные упоминания товаров. Если их нет — не трогаем Sheets.
    pattern = re.compile(r"[Тт]овар(?:а|ы)?\s+'([^']+)'|кружк[аи]\s+'([^']+)'|•\s+([^\n]+)")
    candidates: list[str] = []
    for match in pattern.finditer(output_text or ""):
        name = next((g for g in match.groups() if g), None)
        if name:
            candidates.append(name.strip())

    # Quiet mode

    if not candidates:
        return GuardrailFunctionOutput(tripwire_triggered=False, output_info="OK: no product mentions")

    # Проверяем кандидатов строго по каталогу data/products.json
    available = {str(p.get('name', '')).lower() for p in (PRODUCTS or [])}
    if not available:
        # Каталог пуст/не загружен — ничего не блокируем
        return GuardrailFunctionOutput(tripwire_triggered=False, output_info="SKIPPED: no catalog data")
    for name in candidates:
        if name.lower() not in available:
            return GuardrailFunctionOutput(
                tripwire_triggered=True,
                output_info=f"Упомянут несуществующий товар: '{name}'"
            )

    return GuardrailFunctionOutput(tripwire_triggered=False, output_info="OK")