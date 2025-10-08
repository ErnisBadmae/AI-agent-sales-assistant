#!/usr/bin/env python3
"""Создаёт .env.example с шаблоном конфигурации"""

ENV_TEMPLATE = """# ===== Режим работы =====
APP_ENV=dev

# ===== API ключи =====
OPENAI_API_KEY=sk-your-openai-key-here
VK_API_TOKEN=vk1.a.your-vk-token-here

# ===== Прокси (опционально) =====
PROXY_URL=

# ===== Флаги тестирования (prod: все false) =====
# Сброс контекста при приветствии (рекомендуется false в prod)
RESET_ON_GREETING=false

# Разрешить команду reset/сброс (рекомендуется false в prod)
ALLOW_TEST_RESET_COMMAND=true

# Очищать БД при старте (только для dev!)
RESET_DB_ON_START=false

# ===== Лимиты и таймауты =====
# Максимальная длина сообщения VK (по умолчанию 3500)
MAX_VK_MESSAGE_LEN=3500

# Таймаут сессии в минутах (после неактивности контекст сбрасывается)
SESSION_TIMEOUT_MINUTES=30
"""

if __name__ == "__main__":
    with open(".env.example", "w", encoding="utf-8") as f:
        f.write(ENV_TEMPLATE)
    print("✅ Создан файл .env.example")

