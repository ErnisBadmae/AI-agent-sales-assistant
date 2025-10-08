# src/config_universe_helpers.py  (пример)
import re
from typing import Dict, List, Optional
from src.utils.normalize import normalize_text  # возьмите вашу функцию нормализации

# ваша исходная структура (можно вынести в data/universes.json)
UNIVERSE_RAW = {
    'Star Wars': ['Звезда Смерти', 'Шлем Дарта Вейдера', 'Мандо', 'Малыш Грогу'],
    'Warhammer 40000': ['Ваха Череп', 'Ваха1', 'Ваха Xaoс', 'Ваха Хаос', 'Ваха Chaos'],
    'Dark Souls': ['Демонический кубок'],
    'Deep Rock Galactic': ['Крушитель глифидов'],
    'Лавкрафт': ['Ночник/светильник КТУЛХУ']
}

# построим нормализованную карту
_universe_to_products: Dict[str, List[str]] = {}
_product_to_universe: Dict[str, str] = {}

for uni, items in UNIVERSE_RAW.items():
    _universe_to_products[uni] = list(items)
    for name in items:
        _product_to_universe[normalize_text(name)] = uni

def get_universe_by_product_name(product_name: str) -> Optional[str]:
    if not product_name:
        return None
    key = normalize_text(product_name)
    return _product_to_universe.get(key)

def search_products_by_universe(query: str) -> List[str]:
    if not query:
        return []
    qn = normalize_text(query)
    # exact universe match
    for uni in _universe_to_products:
        if qn in normalize_text(uni):
            return _universe_to_products[uni]
    # otherwise try product-name containment
    results = []
    for uni, items in _universe_to_products.items():
        for name in items:
            if qn in normalize_text(name) or normalize_text(name) in qn:
                results.append(name)
    return results


# Опциональная информация по вселенным
_universe_info: Dict[str, Dict[str, str]] = {
    'Star Wars': {"description": "Звёздные войны — культовая космическая сага."},
    'Warhammer 40000': {"description": "Мрачное далёкое будущее вселенной Warhammer 40k."},
    'Dark Souls': {"description": "Фэнтези-мир серии Dark Souls."},
    'Deep Rock Galactic': {"description": "Кооперативный шутер о космических гномах и ресурсах."},
    'Лавкрафт': {"description": "Мифы Ктулху по мотивам Говарда Лавкрафта."},
}

def get_universe_info(universe_name: str) -> Dict[str, str]:
    """Возвращает словарь с метаданными вселенной, минимум {description}.
    Если неизвестно — возвращает пустой словарь.
    """
    if not universe_name:
        return {}
    return _universe_info.get(universe_name, {})
