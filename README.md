# 🤖 AI Agent для керамической мастерской

Интеллектуальный агент-консультант для обработки заказов керамических кружек ручной работы. Работает в VK, использует гибридный подход: детерминированный матчинг товаров + LLM для понимания намерений.

## ✨ Возможности

- 🎯 **Умный поиск товаров**: fuzzy matching с поддержкой алиасов, транслитерации и опечаток
- 🛒 **Автоматизация заказов**: резерв товара, сбор контактов, запись в Google Sheets
- 💬 **Естественный диалог**: распознавание намерений через гибрид правил + LLM
- 📦 **FAQ и консультация**: мгновенные ответы по уходу, доставке, оплате
- 🔄 **Контекстная память**: сохранение состояния диалога и заказа между сообщениями
- ⏱️ **Таймаут неактивности**: автосброс контекста после 30 минут простоя

## 🏗️ Архитектура

### Ключевые принципы

1. **Каталог — источник правды**: все операции только с товарами из `data/products.json` и остатками из Google Sheets
2. **Детерминизм**: резерв и запись заказа — атомарные операции с retry
3. **Пороговые решения**:
   - score ≥ 0.85 → автоматический резерв
   - 0.60–0.85 → уточнение у пользователя
   - < 0.60 → показ вариантов
4. **Локализация**: все тексты из `data/templates.json`

### Компоненты

```
src/
├── agents/           # LLM-агенты (intent, browsing, faq)
├── handlers/         # Обработчики сообщений
├── integrations/     # VK API, Google Sheets
├── utils/            # Нормализация, fuzzy match
├── persistence.py    # Контекст пользователя
└── config.py         # Конфигурация и флаги
```

## 🚀 Быстрый старт

### Требования

- Python 3.11+
- OpenAI API ключ
- VK API токен (для группы/сообщества)
- Google Service Account (для интеграции с таблицами)

### Установка

1. Клонируйте репозиторий:
```bash
git clone <repo-url>
cd тест-агент
```

2. Создайте виртуальное окружение:
```bash
python -m venv env
source env/bin/activate  # Linux/Mac
# env\Scripts\activate   # Windows
```

3. Установите зависимости:
```bash
pip install -r requirements.txt
```

4. Создайте `.env` файл в корне проекта:
```env
# Окружение (dev/prod)
APP_ENV=dev

# API ключи
OPENAI_API_KEY=sk-...
VK_API_TOKEN=vk1.a....

# Опционально: прокси
PROXY_URL=

# Режимы тестирования (prod: все false)
RESET_ON_GREETING=false
ALLOW_TEST_RESET_COMMAND=true
RESET_DB_ON_START=false

# Лимиты и таймауты
MAX_VK_MESSAGE_LEN=3500
SESSION_TIMEOUT_MINUTES=30
```

5. Положите `credentials.json` (Google Service Account) в корень проекта

6. Настройте данные:
   - `data/products.json` — каталог товаров
   - `data/templates.json` — шаблоны ответов

### Запуск

```bash
python src/run.py
```

## 📊 Данные

### Формат товара (`data/products.json`)

```json
{
  "id": "zvezda_smerti",
  "name": "Звезда Смерти",
  "base": "Star Wars",
  "price": 3490,
  "material": "Керамика",
  "volume": "0.5 л",
  "description": "Кружка по мотивам культовой саги",
  "aliases": [
    "zvezda smerti",
    "death star",
    "звезда смэрти",
    "звездасмерти"
  ]
}
```

### Шаблоны (`data/templates.json`)

Все пользовательские тексты вынесены в шаблоны для централизованного управления и локализации.

## 🧪 Тестирование

### Dev-режим

В `.env` установите:
```env
APP_ENV=dev
ALLOW_TEST_RESET_COMMAND=true
RESET_DB_ON_START=true  # сброс БД при каждом старте
```

Команды для сброса:
- `reset` или `/reset` — очистить контекст диалога
- `сброс` или `/сброс` — то же самое

### Логирование

Включите DEBUG для детальных логов:
```python
import logging
logging.getLogger("src.handlers.product_mention").setLevel(logging.DEBUG)
logging.getLogger("src.handlers.message_handler").setLevel(logging.DEBUG)
```

## 🔧 Конфигурация

### Флаги окружения

| Переменная | Описание | Dev | Prod |
|------------|----------|-----|------|
| `APP_ENV` | Режим работы | `dev` | `prod` |
| `RESET_ON_GREETING` | Сброс по "привет" | `false` | `false` |
| `ALLOW_TEST_RESET_COMMAND` | Команда reset | `true` | `false` |
| `RESET_DB_ON_START` | Очистка БД при старте | `false` | `false` |
| `SESSION_TIMEOUT_MINUTES` | Таймаут неактивности | `30` | `30` |

### Пороги совпадений

В `src/handlers/order_flow.py`:
```python
HIGH_CONF = 0.85  # автоматический резерв
MID_CONF = 0.60   # запрос подтверждения
```

## 📁 Структура проекта

```
тест-агент/
├── data/                    # Данные
│   ├── products.json       # Каталог товаров
│   └── templates.json      # Шаблоны ответов
├── src/
│   ├── agents/             # LLM-агенты
│   ├── handlers/           # Обработчики логики
│   ├── integrations/       # Внешние API
│   ├── utils/              # Утилиты
│   ├── config.py           # Конфигурация
│   ├── persistence.py      # Контекст пользователя
│   └── run.py              # Точка входа
├── user_contexts/          # Персональные данные (не в git)
├── .env                    # Переменные окружения (не в git)
├── .gitignore
├── requirements.txt
└── README.md
```

## 🤝 Contributing

1. Fork репозитория
2. Создайте feature-ветку: `git checkout -b feature/amazing-feature`
3. Commit изменений: `git commit -m 'Add amazing feature'`
4. Push в ветку: `git push origin feature/amazing-feature`
5. Откройте Pull Request

### Правила кода

- Все строки для пользователя — через `TEMPLATES`
- Явная типизация (без `any`/`unknown`)
- Короткие, понятные функции
- DEBUG-логи для диагностики

## 📝 Лицензия

MIT License

## 🙏 Благодарности

- OpenAI за API и agents framework
- Керамической мастерской за вдохновение
- Сообществу за фидбек

---

**Важно**: Не коммитьте `.env`, `credentials.json` и `user_contexts/` — это конфиденциальные данные.
