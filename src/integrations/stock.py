import gspread
from oauth2client.service_account import ServiceAccountCredentials
from config import logger
from typing import Dict, List, Optional
import os
import time
import asyncio
from functools import wraps

# Константы для кэширования и повторных попыток
CACHE_DURATION = 300  # 5 минут
MAX_RETRIES = 3
RETRY_DELAY = 2

# Глобальный кэш для данных
_cache = {
    'products': None,
    'products_timestamp': 0,
    'stock': None,
    'stock_timestamp': 0
}

class GoogleSheetsClient:
    def __init__(self):
        self._client = None
        self._sheets = {}
        self._credentials_path = 'credentials.json'
        self._scope = ['https://spreadsheets.google.com/feeds', 'https://www.googleapis.com/auth/drive']

    def _authorize(self):
        if not os.path.exists(self._credentials_path):
            logger.warning('Файл credentials.json не найден. Используем mock данные.')
            logger.info('См. GOOGLE_SHEETS_SETUP.md для настройки Google Sheets')
            return False
        try:
            creds = ServiceAccountCredentials.from_json_keyfile_name(self._credentials_path, self._scope)
            self._client = gspread.authorize(creds)
            logger.info('✅ Успешно авторизованы в Google Sheets')
            return True
        except Exception as e:
            logger.error(f'Ошибка при авторизации в Google Sheets: {e}')
            return False

    def get_sheet(self, sheet_name: str, worksheet_name: str) -> Optional[gspread.Worksheet]:
        if not self._client and not self._authorize():
            return None
        cache_key = f'{sheet_name}:{worksheet_name}'
        if cache_key in self._sheets:
            logger.debug(f'Используем кэшированный объект Worksheet для {cache_key}')
            return self._sheets[cache_key]
        try:
            sheet = self._client.open(sheet_name).worksheet(worksheet_name)
            self._sheets[cache_key] = sheet
            logger.info(f'✅ Успешно подключились к листу Google Sheets: {sheet_name} - {worksheet_name}')
            return sheet
        except gspread.WorksheetNotFound:
            logger.error(f'Лист {worksheet_name} не найден в таблице {sheet_name}')
            logger.info('Убедитесь, что лист существует и правильно назван')
            return None
        except gspread.SpreadsheetNotFound:
            logger.error(f'Таблица {sheet_name} не найдена в Google Sheets')
            logger.info('Создайте таблицу и предоставьте доступ Service Account')
            return None
        except Exception as e:
            logger.error(f'Ошибка при подключении к Google Sheets: {e}')
            logger.info('Проверьте настройки в GOOGLE_SHEETS_SETUP.md')
            return None

    def clear_cache(self):
        self._sheets = {}
        logger.info('Кэш объектов Worksheet очищен')

# Создаем глобальный клиент
sheets_client = GoogleSheetsClient()

def retry_on_error(max_retries=MAX_RETRIES, delay=RETRY_DELAY):
    '''Декоратор для повторных попыток при ошибках'''
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    logger.warning(f'Попытка {attempt + 1}/{max_retries} для {func.__name__} не удалась: {e}')
                    if attempt < max_retries - 1:
                        time.sleep(delay * (attempt + 1))
            logger.error(f'Все попытки для {func.__name__} не удались: {last_exception}')
            raise last_exception
        return wrapper
    return decorator

# Mock данные вынесены наружу для удобства обновления
MOCK_STOCK = {
    # Star Wars
    'звезда смерти': {'available': True, 'quantity': 5, 'product_name': 'Звезда Смерти'},
    'шлем дарта вейдера': {'available': True, 'quantity': 3, 'product_name': 'Шлем Дарта Вейдера'},
    'мандо': {'available': True, 'quantity': 3, 'product_name': 'Мандо'},
    'малыш грогу': {'available': True, 'quantity': 4, 'product_name': 'Малыш грогу'},
    # Warhammer 40000
    'ваха череп': {'available': False, 'quantity': 0, 'product_name': 'Ваха Череп'},
    'ваха1': {'available': True, 'quantity': 2, 'product_name': 'Ваха1'},
    'ваха xaoс': {'available': True, 'quantity': 1, 'product_name': 'Ваха Xaoс'},
    # Dark Souls
    'демонический кубок': {'available': True, 'quantity': 2, 'product_name': 'Демонический кубок'},
    # Deep Rock Galactic
    'крушитель глифидов': {'available': True, 'quantity': 1, 'product_name': 'Крушитель глифидов'},
    # Лавкрафт
    'ночник/светильник ктулху': {'available': True, 'quantity': 1, 'product_name': 'Ночник/светильник КТУЛХУ'},
    # Без вселенной
    'черепок': {'available': True, 'quantity': 3, 'product_name': 'Черепок'},
    'кубок оборотня': {'available': True, 'quantity': 2, 'product_name': 'Кубок Оборотня'},
}

@retry_on_error()
def get_google_sheet(sheet_name: str, worksheet_name: str = 'заказы текущие') -> Optional[gspread.Worksheet]:
    '''Получает доступ к указанному листу Google таблицы с повторными попытками'''
    return sheets_client.get_sheet(sheet_name, worksheet_name)

def get_cached_stock() -> Dict[str, Dict]:
    '''Получает кэшированные данные об остатках'''
    global _cache
    current_time = time.time()
    
    if (_cache['stock'] is not None and 
        current_time - _cache['stock_timestamp'] < CACHE_DURATION):
        logger.debug('Используем кэшированные данные об остатках')
        return _cache['stock']
    
    # Обновляем кэш
    logger.info('Обновляем кэш данных об остатках...')
    _cache['stock'] = get_all_stock()
    _cache['stock_timestamp'] = current_time
    
    return _cache['stock']

@retry_on_error()
def get_product_stock(product_name: str) -> Dict[str, any]:
    '''Получает информацию об остатках товара с кэшированием'''
    try:
        # Сначала проверяем кэш
        cached_stock = get_cached_stock()
        if cached_stock:
            product_key = product_name.lower()
            if product_key in cached_stock:
                return cached_stock[product_key]
            else:
                return {'available': False, 'quantity': 0, 'error': 'Товар не найден в таблице остатков'}
        
        # Если кэш недоступен, обращаемся напрямую к Google Sheets
        sheet = get_google_sheet('клиенты', 'заказы текущие')
        if not sheet:
            logger.info('Google Sheets недоступен, используем mock данные')
            return MOCK_STOCK.get(product_name.lower(), {'available': False, 'quantity': 0, 'error': 'Товар не найден в таблице остатков'})
        
        all_values = sheet.get_all_values()
        for row in all_values[1:]:  # Пропускаем заголовки
            if len(row) >= 3:  # Проверяем, что есть колонки A и C
                sheet_product_name = row[0].strip().lower()  # Колонка A - название товара
                
                # Пропускаем пустые строки и заголовки
                if not sheet_product_name or sheet_product_name in ['вид сборки', 'на полке', 'на производстве', 'заказано', 'не выкуплено', 'примечание', 'гравировка - гр']:
                    continue
                    
                if sheet_product_name == product_name.lower():
                    try:
                        # Проверяем, что в колонке C есть числовое значение
                        quantity_str = row[2].strip() if len(row) > 2 else '0'
                        if quantity_str and quantity_str.isdigit():
                            quantity = int(quantity_str)
                            return {'available': quantity > 0, 'quantity': quantity, 'product_name': row[0]}
                        else:
                            return {'available': False, 'quantity': 0, 'error': 'Некорректное количество'}
                    except ValueError:
                        return {'available': False, 'quantity': 0, 'error': 'Некорректное количество'}
        return {'available': False, 'quantity': 0, 'error': 'Товар не найден в таблице остатков'}
        
    except Exception as e:
        logger.error(f'Ошибка при получении остатков товара {product_name}: {e}')
        return MOCK_STOCK.get(product_name.lower(), {'available': False, 'quantity': 0, 'error': 'Ошибка при получении остатков товара'})

@retry_on_error()
def get_all_stock() -> Dict[str, Dict]:
    '''Получает информацию об остатках всех товаров с кэшированием'''
    try:
        sheet = get_google_sheet('клиенты', 'заказы текущие')
        if not sheet:
            logger.info('Google Sheets недоступен, используем mock данные')
            return MOCK_STOCK
        
        all_values = sheet.get_all_values()
        stock_info = {}
        logger.info(f'Обрабатываем {len(all_values)} строк из Google Sheets')
        
        for i, row in enumerate(all_values[1:], start=2):  # Пропускаем заголовки
            if len(row) >= 3:  # Проверяем, что есть колонки A и C
                product_name = row[0].strip()  # Колонка A - название товара
                
                # Пропускаем пустые строки и заголовки
                if not product_name or product_name.lower() in ['вид сборки', 'на полке', 'на производстве', 'заказано', 'не выкуплено', 'примечание', 'гравировка - гр']:
                    continue
                    
                try:
                    # Проверяем, что в колонке C есть числовое значение
                    quantity_str = row[2].strip() if len(row) > 2 else '0'
                    if quantity_str and quantity_str.isdigit():
                        quantity = int(quantity_str)
                        stock_info[product_name.lower()] = {'available': True, 'quantity': quantity, 'product_name': product_name}
                        logger.debug(f'Товар: {product_name}, количество: {quantity}, доступен: True')
                    else:
                        # Если количество не указано, считаем товар доступным (возможно, на производстве или заказан)
                        stock_info[product_name.lower()] = {'available': True, 'quantity': 0, 'product_name': product_name}
                        logger.debug(f'Товар: {product_name}, количество не указано, но доступен')
                except ValueError:
                    # Если ошибка парсинга, все равно считаем товар доступным
                    stock_info[product_name.lower()] = {'available': True, 'quantity': 0, 'product_name': product_name}
                    logger.debug(f'Товар: {product_name}, ошибка парсинга количества, но доступен')
        
        logger.info(f'Всего обработано товаров: {len(stock_info)}')
        return stock_info
        
    except Exception as e:
        logger.error(f'Ошибка при получении всех остатков: {e}')
        return MOCK_STOCK

def check_product_availability(product_name: str) -> str:
    '''Проверяет наличие товара и возвращает текстовое описание'''
    stock_info = get_product_stock(product_name)
    if stock_info.get('error'):
        return f'Не удалось проверить наличие товара {product_name}: {stock_info["error"]}'
    if stock_info['available']:
        quantity = stock_info['quantity']
        if quantity == 1:
            return f'Товар {product_name} в наличии (последний экземпляр)'
        elif quantity < 5:
            return f'Товар {product_name} в наличии (осталось {quantity} шт.)'
        else:
            return f'Товар {product_name} в наличии ({quantity} шт.)'
    return f'Товар {product_name} отсутствует на складе'

def get_available_products() -> List[Dict]:
    '''Получает список всех доступных товаров с кэшированием'''
    try:
        # Используем кэшированные данные
        stock_info = get_cached_stock()
        if not stock_info:
            # Fallback на mock данные
            return [{'name': info['product_name'], 'quantity': info['quantity']} 
                   for product_name, info in MOCK_STOCK.items() if info['available']]
        
        return [{'name': info['product_name'], 'quantity': info['quantity']} 
               for product_name, info in stock_info.items() if info['available']]
    except Exception as e:
        logger.error(f'Ошибка при получении доступных товаров: {e}')
        # Fallback на mock данные
        return [{'name': info['product_name'], 'quantity': info['quantity']} 
               for product_name, info in MOCK_STOCK.items() if info['available']]

@retry_on_error()
def reserve_product(product_name: str, quantity: int = 1) -> bool:
    '''Резервирует товар (уменьшает количество на складе) с повторными попытками'''
    try:
        sheet = get_google_sheet('клиенты', 'заказы текущие')
        if not sheet:
            return False
        
        all_values = sheet.get_all_values()
        
        for i, row in enumerate(all_values[1:], start=2):  # Начинаем с 2, так как пропускаем заголовки
            if len(row) >= 3:  # Проверяем, что есть колонки A и C
                sheet_product_name = row[0].strip().lower()  # Колонка A - название товара
                if sheet_product_name == product_name.lower():
                    try:
                        current_quantity = int(row[2])  # Колонка C - количество в наличии
                        if current_quantity >= quantity:
                            new_quantity = current_quantity - quantity
                            sheet.update_cell(i, 3, new_quantity)  # Обновляем количество в колонке C
                            logger.info(f'Товар {product_name} зарезервирован. Осталось: {new_quantity}')
                            
                            # Инвалидируем кэш
                            global _cache
                            _cache['stock'] = None
                            _cache['stock_timestamp'] = 0
                            
                            return True
                        else:
                            logger.warning(f'Недостаточно товара {product_name} для резервирования')
                            return False
                    except ValueError:
                        logger.error(f'Некорректное количество товара {product_name}')
                        return False
        
        logger.warning(f'Товар {product_name} не найден в таблице остатков')
        return False
        
    except Exception as e:
        logger.error(f'Ошибка при резервировании товара {product_name}: {e}')
        return False

def clear_cache():
    '''Очищает кэш данных'''
    global _cache
    _cache = {
        'products': None,
        'products_timestamp': 0,
        'stock': None,
        'stock_timestamp': 0
    }
    sheets_client.clear_cache()
    logger.info('Кэш данных очищен')

def get_cache_status() -> Dict:
    '''Возвращает статус кэша'''
    global _cache
    current_time = time.time()
    
    return {
        'stock_cache_age': current_time - _cache['stock_timestamp'] if _cache['stock_timestamp'] > 0 else None,
        'stock_cache_valid': _cache['stock'] is not None and current_time - _cache['stock_timestamp'] < CACHE_DURATION,
        'cache_duration': CACHE_DURATION
    }