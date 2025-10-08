import os
import json
import logging
from dotenv import load_dotenv

# Загружаем переменные из .env ПЕРЕД всем остальным
load_dotenv()

# Устанавливаем переменные окружения до импорта openai-agents
os.environ["OPENAI_AGENTS_TRACING"] = "false"

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Получаем API-ключ
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    # Для тестирования используем заглушку
    OPENAI_API_KEY = "sk-dummy-key-for-testing"
    logger.warning("OPENAI_API_KEY не найден, используется заглушка для тестирования")

# Устанавливаем OPENAI_API_KEY для openai-agents
os.environ["OPENAI_API_KEY"] = OPENAI_API_KEY

# Отключаем болтливые логи
logging.getLogger("httpx").setLevel(logging.CRITICAL)
logging.getLogger("httpcore").setLevel(logging.CRITICAL)
logging.getLogger("openai.agents").setLevel(logging.CRITICAL)
logging.getLogger("openai").setLevel(logging.CRITICAL)

# Получаем URL прокси из .env
PROXY_URL = os.getenv("PROXY_URL")
if PROXY_URL:
    os.environ["HTTP_PROXY"] = PROXY_URL
    os.environ["HTTPS_PROXY"] = PROXY_URL
else:
    logger.warning("PROXY_URL не найден в переменных окружения, прокси не будет использоваться")

# Получаем VK API токен
VK_API_TOKEN = os.getenv("VK_API_TOKEN")
VK_API_VERSION = "5.131"  # Актуальная версия VK API
if not VK_API_TOKEN:
    # Для тестирования используем заглушку
    VK_API_TOKEN = "vk1.a.your-valid-vk-token-here"
    logger.warning("VK_API_TOKEN не найден, используется заглушка для тестирования")

# Загрузка данных о товарах и шаблонов
try:
    with open("data/products.json", "r", encoding="utf-8") as f:
        PRODUCTS = json.load(f)
except FileNotFoundError:
    logger.warning("Файл data/products.json не найден, используются пустые данные")
    PRODUCTS = []

try:
    with open("data/templates.json", "r", encoding="utf-8") as f:
        TEMPLATES = json.load(f)
except FileNotFoundError:
    logger.warning("Файл data/templates.json не найден, используются пустые данные")
    TEMPLATES = {}

# Режимы/флаги окружения (для тестирования и продакшена)
APP_ENV = os.getenv("APP_ENV", "dev").lower()
RESET_ON_GREETING = os.getenv("RESET_ON_GREETING", "false").lower() in ("1", "true", "yes", "y")
ALLOW_TEST_RESET_COMMAND = os.getenv("ALLOW_TEST_RESET_COMMAND", "true").lower() in ("1", "true", "yes", "y")
RESET_DB_ON_START = os.getenv("RESET_DB_ON_START", "false").lower() in ("1", "true", "yes", "y")

# Лимиты и таймауты
def _parse_int_env(name: str, default: int) -> int:
    try:
        val = int(os.getenv(name, str(default)))
        return val if val > 0 else default
    except Exception:
        return default

MAX_VK_MESSAGE_LEN = _parse_int_env("MAX_VK_MESSAGE_LEN", 3500)
SESSION_TIMEOUT_MINUTES = _parse_int_env("SESSION_TIMEOUT_MINUTES", 30)

# Обогащение PRODUCTS полем base (вселенная), если можно вывести из маппинга
try:
    from src.universe_mapping import get_universe_by_product_name
    for p in PRODUCTS:
        try:
            if not p.get("base"):
                uni = get_universe_by_product_name(p.get("name"))
                if uni:
                    p["base"] = uni
        except Exception:
            continue
except Exception:
    # universe helpers не критичны для старта
    pass