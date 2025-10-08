from typing import Dict, Any, Optional
import time
import json
import os

class PersistentAgentContext:
    def __init__(self, user_id: str, base_path: str = 'user_contexts'):
        """
        Инициализирует контекст для конкретного пользователя.
        
        :param user_id: Уникальный идентификатор пользователя
        :param base_path: Базовый путь для хранения контекстов
        """
        self.user_id = user_id
        self.base_path = base_path
        os.makedirs(base_path, exist_ok=True)
        self.context_file = os.path.join(base_path, f'{user_id}_context.json')
        self.context = self._load_context()

    def _load_context(self) -> Dict[str, Any]:
        """
        Загружает контекст пользователя из файла.
        
        :return: Словарь с контекстом пользователя
        """
        try:
            if os.path.exists(self.context_file):
                with open(self.context_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except (json.JSONDecodeError, IOError):
            pass
        return {}

    def _save_context(self):
        """
        Сохраняет контекст пользователя в файл.
        """
        try:
            with open(self.context_file, 'w', encoding='utf-8') as f:
                json.dump(self.context, f, ensure_ascii=False, indent=2)
        except IOError as e:
            print(f"Ошибка при сохранении контекста: {e}")

    def get(self, key: str, default: Optional[Any] = None) -> Any:
        """
        Получает значение из контекста по ключу.
        
        :param key: Ключ для поиска
        :param default: Значение по умолчанию, если ключ не найден
        :return: Значение из контекста или значение по умолчанию
        """
        return self.context.get(key, default)

    def set(self, key: str, value: Any):
        """
        Устанавливает значение в контексте.
        
        :param key: Ключ для сохранения
        :param value: Значение для сохранения
        """
        self.context[key] = value
        self._save_context()


def should_reset_by_inactivity(ctx: "PersistentAgentContext", timeout_minutes: int = 30) -> bool:
    """
    Возвращает True, если прошло больше timeout_minutes с момента последней активности.
    Хранит метку времени в ключе 'last_activity_ts' (unix timestamp, int).
    """
    try:
        last = ctx.get("last_activity_ts")
        if not last:
            return False
        now = int(time.time())
        return (now - int(last)) > (timeout_minutes * 60)
    except Exception:
        return False

    def set_many(self, updates: Dict[str, Any]):
        """
        Устанавливает несколько значений в контексте.
        
        :param updates: Словарь обновлений
        """
        self.context.update(updates)
        self._save_context()

    def delete(self, key: str):
        """
        Удаляет ключ из контекста.
        
        :param key: Ключ для удаления
        """
        if key in self.context:
            del self.context[key]
            self._save_context()

    def clear(self):
        """
        Полностью очищает контекст пользователя.
        """
        self.context.clear()
        self._save_context()