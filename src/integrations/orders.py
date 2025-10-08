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

@retry_on_error()
def get_google_sheet(sheet_name: str, worksheet_name: str = 'заказы текущие') -> Optional[gspread.Worksheet]:
    '''Получает доступ к указанному листу Google таблицы с повторными попытками'''
    return sheets_client.get_sheet(sheet_name, worksheet_name)

@retry_on_error()
def update_sheet(order_data, sheet_name: str = 'клиенты', worksheet_name: str = 'заказы текущие'):
    '''Сохраняет заказ в таблицу заказов с повторными попытками'''
    try:
        sheet = get_google_sheet(sheet_name, worksheet_name)
        if sheet:
            sheet.append_row(order_data)
            logger.info('Заказ успешно сохранен в Google Sheets')
            return True
        return False
    except Exception as e:
        logger.error(f'Ошибка при сохранении заказа: {e}')
        return False

def save_order_to_sheet(client_id, order_id, product_name, fio, address, wishes, price):
    '''Сохраняет заказ в Google Sheets'''
    try:
        order_data = [client_id, order_id, product_name, fio, address, wishes, str(price)]
        logger.info(f'Попытка сохранить данные: {order_data}')
        
        if update_sheet(order_data):
            return 'Заказ успешно сохранён в Google Sheets!'
        else:
            return 'Ошибка при сохранении заказа'
            
    except Exception as e:
        logger.error(f'Ошибка при сохранении в Google Sheets: {e}')
        return f'Ошибка при сохранении в Google Sheets: {str(e)}'

@retry_on_error()
def analyze_orders_sheet() -> Dict:
    '''Анализирует структуру листа '2025' для заказов с повторными попытками'''
    try:
        sheet = get_google_sheet('клиенты', '2025')
        if not sheet:
            logger.error('Не удалось получить доступ к листу '2025'')
            return {'error': 'Лист недоступен'}
        
        # Получаем заголовки (первая строка)
        headers = sheet.row_values(1)
        logger.info(f'Заголовки листа '2025': {headers}')
        
        # Находим первую свободную строку
        all_values = sheet.get_all_values()
        first_empty_row = len(all_values) + 1
        
        # Ищем действительно пустую строку
        for i, row in enumerate(all_values, 1):
            if not any(cell.strip() for cell in row):
                first_empty_row = i
                break
        
        logger.info(f'Первая свободная строка: {first_empty_row}')
        
        return {
            'headers': headers,
            'first_empty_row': first_empty_row,
            'total_rows': len(all_values)
        }
        
    except Exception as e:
        logger.error(f'Ошибка при анализе листа '2025': {e}')
        return {'error': str(e)}

@retry_on_error()
def create_order_in_sheet(order_data: Dict) -> Dict:
    '''Создает заказ в листе '2025' начиная с строки 640 с повторными попытками'''
    try:
        sheet = get_google_sheet('клиенты', '2025')
        if not sheet:
            return {'success': False, 'error': 'Лист недоступен'}
        
        # Начинаем с строки 640 для агента
        START_ROW = 640
        
        # Получаем все данные из листа
        all_values = sheet.get_all_values()
        
        # Ищем первую свободную строку начиная с 640
        target_row = START_ROW
        for row_num in range(START_ROW, len(all_values) + 1):
            if row_num > len(all_values):
                # Строка за пределами данных - можно использовать
                target_row = row_num
                break
            
            row_data = all_values[row_num - 1]  # Индексация с 0
            # Проверяем, пустая ли строка (все ячейки пустые или содержат только пробелы)
            if not any(cell.strip() for cell in row_data):
                target_row = row_num
                break
        
        # Подготавливаем данные для записи под реальную структуру листа '2025'
        # Структура: ['название', 'дата оплаты', 'сумма оплаты', 'имя и соцсеть', 'Адрес и ФИО', 'примечания', 'распечатан', 'статус отгрузки', 'оповещен', 'Маги']
        order_row = [
            order_data.get('product', ''),  # название (товар)
            '',  # дата оплаты (пусто, пока не оплачено)
            order_data.get('total', 3000),  # сумма оплаты
            f'{order_data.get("fio", "")} | {order_data.get("phone", "")} | {order_data.get("email", "")}',  # имя и соцсеть
            f'{order_data.get("address", "")} | {order_data.get("fio", "")}',  # Адрес и ФИО
            f'Количество: {order_data.get("quantity", 1)} | тест агента',  # примечания
            'Нет',  # распечатан
            'Новый',  # статус отгрузки
            'Нет',  # оповещен
            ''  # Маги (пусто)
        ]
        
        # Используем update вместо insert_row для избежания проблем с форматированием
        # Обновляем каждую ячейку отдельно
        for col_idx, value in enumerate(order_row, 1):
            sheet.update_cell(target_row, col_idx, value)
        
        logger.info(f'Заказ успешно создан в строке {target_row}')
        
        return {
            'success': True,
            'row': target_row,
            'order_data': order_data
        }
        
    except Exception as e:
        logger.error(f'Ошибка при создании заказа: {e}')
        return {'success': False, 'error': str(e)}

@retry_on_error()
def get_order_by_row(row_number: int) -> Dict:
    '''Получает данные заказа по номеру строки с повторными попытками'''
    try:
        sheet = get_google_sheet('клиенты', '2025')
        if not sheet:
            return {'error': 'Лист недоступен'}
        
        row_data = sheet.row_values(row_number)
        headers = sheet.row_values(1)
        
        order = {}
        for i, header in enumerate(headers):
            if i < len(row_data):
                order[header] = row_data[i]
        
        return order
        
    except Exception as e:
        logger.error(f'Ошибка при получении заказа: {e}')
        return {'error': str(e)}

@retry_on_error()
def update_order_status(row_number: int, status: str) -> bool:
    '''Обновляет статус заказа с повторными попытками'''
    try:
        sheet = get_google_sheet('клиенты', '2025')
        if not sheet:
            return False
        
        # Находим колонку со статусом (предполагаем, что это колонка J или K)
        headers = sheet.row_values(1)
        status_col = None
        
        for i, header in enumerate(headers):
            if 'статус' in header.lower() or 'status' in header.lower():
                status_col = i + 1
                break
        
        if status_col:
            sheet.update_cell(row_number, status_col, status)
            logger.info(f'Статус заказа в строке {row_number} обновлен на {status}')
            return True
        else:
            logger.warning('Колонка статуса не найдена')
            return False
            
    except Exception as e:
        logger.error(f'Ошибка при обновлении статуса заказа: {e}')
        return False