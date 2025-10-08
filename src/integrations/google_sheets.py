import time
import os
import gspread
from oauth2client.service_account import ServiceAccountCredentials
from src.config import logger
from typing import Dict, List, Optional
from datetime import datetime
from src.utils.normalize import normalize_text  # noqa: F401    

# Константы для кэширования и повторных попыток
CACHE_DURATION = 300  # 5 минут
MAX_RETRIES = 3
RETRY_DELAY = 2

# Глобальный кэш
_cache = {
    'stock': None,
    'stock_timestamp': 0
}

class GoogleSheetsClient:
    def __init__(self):
        self._client = None
        self._sheets: Dict[str, gspread.Worksheet] = {}
        self._credentials_path = 'credentials.json'
        self._scope = ['https://spreadsheets.google.com/feeds', 'https://www.googleapis.com/auth/drive']

    def _authorize(self):
        if self._client:
            return True
        if not os.path.exists(self._credentials_path):
            logger.warning("credentials.json не найден — работаем с mock-данными")
            return False
        try:
            creds = ServiceAccountCredentials.from_json_keyfile_name(self._credentials_path, self._scope)
            self._client = gspread.authorize(creds)
            logger.debug("✅ Авторизация Google Sheets прошла успешно")
            return True
        except Exception as e:
            logger.error(f"Ошибка авторизации Google Sheets: {e}")
            return False

    def get_sheet(self, sheet_name: str, worksheet_name: str) -> Optional[gspread.Worksheet]:
        if not self._authorize():
            return None
        key = f"{sheet_name}:{worksheet_name}"
        if key in self._sheets:
            return self._sheets[key]
        try:
            ws = self._client.open(sheet_name).worksheet(worksheet_name)
            self._sheets[key] = ws
            logger.debug(f"✅ Открыт лист {sheet_name}/{worksheet_name}")
            return ws
        except Exception as e:
            logger.error(f"Не удалось открыть лист {sheet_name}/{worksheet_name}: {e}")
            return None

    def clear_cache(self):
        self._sheets.clear()
        global _cache
        _cache['stock'] = None
        _cache['stock_timestamp'] = 0
        logger.debug("Кэш Google Sheets очищен")


sheets_client = GoogleSheetsClient()

# ========== STOCK API ==========

def _refresh_stock_cache():
    ws = sheets_client.get_sheet('клиенты', 'заказы текущие')
    if not ws:
        return {}
    rows = ws.get_all_values()[1:]  # пропускаем заголовок
    stock: Dict[str, Dict] = {}
    for row in rows:
        # ожидаем хотя бы: name (A), ??? (B), qty (C)
        if len(row) < 3:
            continue
        name = (row[0] or "").strip()
        qty_raw = (row[2] or "").strip()
        if not name:
            continue
        try:
            q = int(qty_raw) if qty_raw.replace('-', '').isdigit() else 0
        except:
            q = 0
        key = normalize_text(name)
        stock[key] = {
            'product_name': name,
            'available': q > 0,
            'quantity': q,
            # сохраняем номер строки чтобы быстро обновлять при резерве
            # но чтобы это работало, нужно, при формировании stock, знать индекс строки:
            # проще: пересоздать функцию, которая возвращает map name->row_index
        }
    logger.debug(f"🗄 Загружено остатков: {len(stock)} позиций")
    return stock

def get_all_stock() -> Dict[str, Dict]:
    global _cache
    now = time.time()
    if _cache['stock'] is None or now - _cache['stock_timestamp'] > CACHE_DURATION:
        _cache['stock'] = _refresh_stock_cache()
        _cache['stock_timestamp'] = now
    return _cache['stock']

def _build_name_to_row_map(ws: gspread.Worksheet, start_row: int = 2) -> Dict[str, int]:
    """
    Возвращает словарь: normalized_name -> row_index (1-based)
    Считываем весь столбец A (имя) для ускорения поиска.
    """
    try:
        col_a = ws.col_values(1)[start_row-1:]  # начиная со start_row
        mapping = {}
        for i, val in enumerate(col_a, start=start_row):
            if not val:
                continue
            mapping[normalize_text(val)] = i
        return mapping
    except Exception as e:
        logger.error(f"Ошибка при построении map имени->строка: {e}")
        return {}

def get_available_products() -> List[Dict]:
    stock = get_all_stock()
    return [
        {'name': info['product_name'], 'quantity': info['quantity']}
        for info in stock.values() if info['available']
    ]

def reserve_product(product_identifier: str, quantity: int = 1, max_attempts: int = 3) -> bool:
    """
    Попытка зарезервировать товар. Принимает product_identifier — может быть реальным id/slug или имя.
    Возвращает True при успешном резерве.
    Реализован optimistic-lock retry: прочитать текущее значение, попытаться записать новое
    и проверить, что между чтением и записью не случилось изменения.
    """
    ws = sheets_client.get_sheet('клиенты', 'заказы текущие')
    if not ws:
        return False

    # Пробуем найти строку сначала по id/slug (если в PRODUCTS есть id), затем по нормализованному имени
    # Построим маппинг имен в таблице (чтобы знать row index)
    name_to_row = _build_name_to_row_map(ws, start_row=2)

    # Если product_identifier совпадает с id у PRODUCTS — ищем соответствующее имя
    pid = (product_identifier or "").strip()
    normalized_pid = normalize_text(pid)

    # Попробуем найти row по каталогу PRODUCTS (если в PRODUCTS есть id -> name)
    target_row = None
    target_name = None
    # сначала стараемся найти продукт в PRODUCTS по id или по нормализованному имени
    try:
        from src.config import PRODUCTS
        # поиск по id
        for p in PRODUCTS or []:
            if p.get('id') and str(p.get('id')) == pid:
                target_name = p.get('name')
                break
            # также по normalized name
            if normalize_text(p.get('name')) == normalized_pid:
                target_name = p.get('name')
                break
    except Exception:
        # если PRODUCTS не доступен — fallback на идентификатор как имя
        pass

    if target_name:
        target_row = name_to_row.get(normalize_text(target_name))
    else:
        # пытаемся найти прямо по product_identifier как имени в таблице
        target_row = name_to_row.get(normalized_pid)

    if not target_row:
        # не нашли строку — нельзя зарезервировать
        logger.debug(f"reserve_product: не удалось сопоставить '{product_identifier}' с строкой в таблице")
        return False

    qty_col = 3  # C column (колонка количества)
    # Попробуем атомарно обновить с retry
    for attempt in range(1, max_attempts + 1):
        try:
            # прочитать текущую ячейку
            cell = ws.cell(target_row, qty_col)
            cur_val_raw = (cell.value or "").strip()
            try:
                cur = int(cur_val_raw) if cur_val_raw.replace('-', '').isdigit() else 0
            except:
                logger.warning(f"reserve_product: некорректное значение количества '{cur_val_raw}' в строке {target_row}")
                return False
            if cur < quantity:
                logger.info(f"reserve_product: недостаточно на складе для '{product_identifier}': {cur} < {quantity}")
                return False
            new_val = cur - quantity
            # Перед записью ещё раз прочитаем ячейку через API (микро-проверка) и сравним со старым значением,
            # чтобы уменьшить шанс race condition. Это немного увеличивает запросы, но даёт шанс избежать затирания.
            cell_check = ws.cell(target_row, qty_col)
            if (cell_check.value or "").strip() != cur_val_raw:
                # кто-то уже обновил — повторим цикл
                logger.info(f"reserve_product: значение изменилось между чтением и проверкой (attempt {attempt}), повторяю")
                time.sleep(0.2 * attempt)
                continue
            # Выполняем обновление одной операцией
            ws.update_cell(target_row, qty_col, new_val)
            sheets_client.clear_cache()  # инвалидируем кэш
            logger.info(f"reserve_product: успешно зарезервировано {quantity} шт. в строке {target_row} (new={new_val})")
            return True
        except Exception as e:
            logger.warning(f"reserve_product attempt {attempt} failed: {e}")
            time.sleep(0.5 * attempt)
            continue

    logger.error(f"reserve_product: не удалось зарезервировать '{product_identifier}' после {max_attempts} попыток")
    return False

def get_product_stock(product_identifier: str) -> Dict:
    """
    Возвращает словарь {'available': bool, 'quantity': int, 'product_name': str}
    Принимает product_identifier — id/slug или name.
    """
    stock = get_all_stock()
    normalized = normalize_text(product_identifier)
    # сначала прямой поиск
    info = stock.get(normalized)
    if info:
        return info
    # попытаемся найти по другим ключам (если каталог PRODUCTS используется)
    try:
        from src.config import PRODUCTS
        for p in PRODUCTS or []:
            if p.get('id') and str(p.get('id')) == product_identifier:
                key = normalize_text(p.get('name'))
                return stock.get(key, {'available': False, 'quantity': 0, 'product_name': p.get('name')})
            if normalize_text(p.get('name')) == normalized:
                return stock.get(normalized, {'available': False, 'quantity': 0, 'product_name': p.get('name')})
    except Exception:
        pass
    return {'available': False, 'quantity': 0}

# ========== ORDERS API ==========

def create_order_in_sheet(order_data: Dict, sheet_name='клиенты', worksheet_name='заказы текущие') -> bool:
    """
    order_data: список или кортеж значений в том же порядке, что и колонки.
    """
    ws = sheets_client.get_sheet(sheet_name, worksheet_name)
    if not ws:
        return False


# ===== Агентская запись заказов в зарезервированный блок =====
def _find_first_empty_row(ws: gspread.Worksheet, start_row: int, check_col_index: int = 2, max_scan: int = 5000) -> Optional[int]:
    """
    Находит первую пустую строку начиная с start_row, проверяя колонку check_col_index (по умолчанию B — под order_id).
    Ограничивает сканирование max_scan строками на случай очень больших листов.
    """
    try:
        last_row = start_row + max_scan
        # Считываем блок значений сразу для ускорения
        rng = f"{chr(64+check_col_index)}{start_row}:{chr(64+check_col_index)}{last_row}"
        col_vals = ws.get(rng)
        # ws.get возвращает список списков, одна ячейка на строку
        for i, row in enumerate(col_vals, start=start_row):
            val = row[0] if row else ""
            if not str(val).strip():
                return i
        return None
    except Exception as e:
        logger.error(f"Ошибка поиска пустой строки: {e}")
        return None


def create_order_in_reserved_area(order_data: Dict, sheet_name: str = 'клиенты', worksheet_name: str = '2025', start_row: int = 650, max_scan: int = 5000) -> Optional[int]:
    """
    Записывает заказ в таблицу со структурой:
    A: название, B: дата оплаты, C: сумма оплаты, D: имя и соцсеть, E: адрес и ФИО, F: примечания,
    G: распечатан, H: статус отгрузки, I: оповещен

    Поведение:
    - ищем первую строку со свободной колонкой A (название). Если найдена — заполняем её;
    - если не найдена — append_row;
    - не записываем email; в примечаниях проставляем что заказ взял агент и order_id;
    - если клиент сообщает, что оплатил (order_data.get('paid') == True или payment_date задан), ставим B = payment_date (текст) и помечаем в примечаниях "оплатил — проверить".
    Возвращает номер строки (1-based) или None.
    """
    ws = sheets_client.get_sheet(sheet_name, worksheet_name)
    if not ws:
        return None

    # Поля, которые мы будем писать
    product_name = order_data.get('product_name', '')  # для A
    payment_date = order_data.get('payment_date', '')  # для B (строка, если есть)
    amount = order_data.get('amount', '')              # для C
    # D: имя и соцсеть — если есть, соединяем (например: "Иван Иванов @vk")
    name_social = order_data.get('name_social') or order_data.get('full_name') or ''
    # E: адрес и ФИО (по желанию клиента можем поместить в формате "ФИО — Адрес")
    address = order_data.get('address') or ''
    full_name = order_data.get('full_name') or ''
    address_and_fio = ""
    if address and full_name:
        address_and_fio = f"{full_name} — {address}"
    elif address:
        address_and_fio = address
    elif full_name:
        address_and_fio = full_name

    # формируем примечания
    order_id = order_data.get('order_id') or ''
    notes_parts = []
    notes_parts.append("Взял агентом")
    if order_id:
        notes_parts.append(f"order_id:{order_id}")
    # если есть метка оплаты
    paid_flag = order_data.get('paid', False)
    if payment_date:
        notes_parts.append(f"оплатил: {payment_date} (проверить)")
    elif paid_flag:
        notes_parts.append("оплатил (проверить)")
    # добавляем, что нужно проверить оплату независимо, если мы не уверены
    if not payment_date and not paid_flag:
        notes_parts.append("оплата: проверить")
    # можно добавить дополнительные комментарии
    if order_data.get('agent_note'):
        notes_parts.append(order_data.get('agent_note'))

    notes = "; ".join(notes_parts)

    # дефолтные значения для G/H/I
    printed = order_data.get('printed', "")  # можно оставить пустым/False
    ship_status = order_data.get('ship_status', "")
    notified = order_data.get('notified', "")

    # Ищем первую строку с пустой колонкой A (название товара)
    try:
        col_a = ws.col_values(1)  # все значения столбца A
        total = len(col_a)
        # сканируем начиная с start_row (1-based)
        first_candidate = None
        scan_end = min(total, start_row - 1 + max_scan)
        for idx in range(start_row - 1, scan_end):
            val = col_a[idx] if idx < total else ""
            if not str(val).strip():
                first_candidate = idx + 1
                break

        if not first_candidate:
            # если не найден — append
            values = [
                product_name,                # A
                payment_date,                # B
                amount,                      # C
                name_social,                 # D
                address_and_fio,             # E
                notes,                       # F
                printed,                     # G
                ship_status,                 # H
                notified                     # I
            ]
            ws.append_row(values)
            # определим итоговую строку — можно взять len(ws.get_all_values())
            final_row = len(ws.get_all_values())
            logger.info(f"create_order: appended order at row {final_row}")
            sheets_client.clear_cache()
            return final_row

        # Попытка записать в найденную строку
        row_num = first_candidate
        values = [
            product_name,
            payment_date,
            amount,
            name_social,
            address_and_fio,
            notes,
            printed,
            ship_status,
            notified
        ]
        try:
            ws.update(f"A{row_num}:I{row_num}", [values])
            logger.info(f"create_order: wrote order into row {row_num}")
            sheets_client.clear_cache()
            return row_num
        except Exception as e:
            logger.warning(f"create_order: failed to write row {row_num}: {e}")
            # fallback to append
            ws.append_row(values)
            final_row = len(ws.get_all_values())
            logger.info(f"create_order: fallback appended order at row {final_row}")
            sheets_client.clear_cache()
            return final_row

    except Exception as e:
        logger.error(f"create_order: unexpected error: {e}")
        return None