# 🏗️ Архитектура проекта

## Обзор

Агент построен на гибридном подходе: **LLM для понимания + детерминированная логика для действий**.

## Основные принципы

### 1. Каталог — источник правды

- Все товары в `data/products.json` с уникальными `id`
- Операции резерва/заказа только для валидных SKU
- Google Sheets хранит актуальные остатки

### 2. Пороговые решения

```python
score >= 0.85  → автоматический резерв
0.60 ≤ score < 0.85  → запрос подтверждения у пользователя
score < 0.60  → показ вариантов / уточнение
```

### 3. Детерминизм в бизнес-логике

- Резерв товара: атомарная операция с retry и optimistic lock
- Запись заказа: транзакционная с валидацией полей
- Идемпотентность: повторные запросы безопасны

## Компоненты системы

### Обработка сообщений

```
VK Long Poll
    ↓
message_handler (маршрутизация)
    ↓
├─→ Pending confirmation (да/нет)
├─→ Order flow (контакты/адрес)
├─→ FAQ detection (быстрые ответы)
├─→ Product mention (fuzzy match)
└─→ Purchase intent (резерв + оформление)
```

### Intent Detection (гибрид)

1. **Rule-based** (быстро, детерминированно):
   - Regex для телефонов, email, адресов
   - Ключевые слова: "купить", "заказать", "в наличии"
   - Confidence: 0.9–0.99

2. **LLM-classifier** (если правила не уверены):
   - Получает контекст: история + order_state + product_hint
   - Возвращает JSON: `{intent, confidence, explain}`
   - Fallback на правила при ошибке

### Product Matching

```python
find_best_product_match(query, PRODUCTS):
    1. Exact match (normalized name/aliases) → 1.0
    2. All product tokens in query → 0.95
    3. Token overlap ratio → 0.6–0.9
    4. SequenceMatcher (fuzzy) → 0.6–0.8
    5. Latin↔Cyrillic variants → boost
```

Алиасы (`aliases`) расширяют поиск для транслитераций и опечаток.

### Состояние пользователя

```python
PersistentAgentContext:
    user_id: str
    order_state: {
        stage: "awaiting_contact" | "awaiting_address"
        order_id: uuid
        product_id: str
        product_name: str
        full_name?: str
        phone?: str
        email?: str
        address?: str
    }
    pending_confirmation: {
        product_name: str
        product_id: str
        qty: int
        score: float
    }
    last_activity_ts: int  # unix timestamp
```

### Интеграции

#### Google Sheets

- `reserve_product(product_id, qty)`:
  - Атомарное списание со склада
  - Retry с проверкой конкурентного изменения
  - Инвалидация кэша

- `create_order_in_reserved_area(order_data)`:
  - Поиск первой пустой строки в блоке
  - Запись одной операцией (A–I колонки)
  - Логирование номера строки

#### VK API

- Long Poll для получения сообщений
- Автоматическая разбивка длинных ответов (>3500 символов)
- Retry с экспоненциальным backoff

## Потоки данных

### Оформление заказа

```
1. Пользователь: "хочу звезду смерти"
   ↓
2. find_best_product_match → (product, score=0.92)
   ↓
3. score >= 0.85 → автоматический резерв
   ↓
4. reserve_product(product_id, qty=1) → True
   ↓
5. order_state.stage = "awaiting_contact"
   ↓
6. Пользователь: "Иван +79991234567"
   ↓
7. Парсинг контактов → order_state += {full_name, phone}
   ↓
8. order_state.stage = "awaiting_address"
   ↓
9. Пользователь: "Москва ул Ленина 1"
   ↓
10. create_order_in_reserved_area(order_data) → row_num
    ↓
11. Подтверждение + реквизиты оплаты
```

### FAQ запрос во время оформления

```
order_state.stage = "awaiting_contact"
    ↓
Пользователь: "а в микроволновке можно греть?"
    ↓
intent = "faq" (высокий confidence)
    ↓
order_state.paused = True  # пауза оформления
    ↓
faq_answer("микроволновка") → краткий ответ
    ↓
Добавляем: "Когда будете готовы — напишите «продолжить»"
```

## Расширяемость

### Добавление нового intent

1. Добавьте правило в `detect_intent_rules_only` (`src/handlers/intent.py`)
2. Добавьте обработчик в `message_handler.py`
3. Обновите allowed intents в LLM-классификаторе

### Добавление нового шаблона

1. Ключ в `data/templates.json`
2. Использование: `TEMPLATES.get("key", "fallback").format(...)`

### Добавление вселенной

1. `src/universe_mapping.py`:
   ```python
   UNIVERSE_RAW = {
       'New Universe': ['Product 1', 'Product 2']
   }
   ```

2. Товары получат `base` автоматически при старте

### Ключевые события

```
purchase_decision: HIGH user=123 product_id=xyz score=0.92
reserve_product: успешно зарезервировано 1 шт. в строке 42
create_order: wrote order into row 650
context reset by inactivity for user 123
```

## Безопасность

- Таймаут сессии для автоочистки контекста
- Валидация всех пользовательских данных
- Graceful degradation при ошибках API

## Производительность

- Кэш остатков Google Sheets (5 минут)
- Singleton-агенты (создаются один раз)
- Lazy loading для тяжёлых модулей
- Batch-операции при записи в таблицы

---



