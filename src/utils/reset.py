import os
import glob
from typing import List
from src.config import logger


DEFAULT_DB_FILES: List[str] = [
    os.path.join("data", "agent_states.db"),
    os.path.join("data", "dialogs.db"),
]


def _remove_file(path: str) -> None:
    try:
        if os.path.exists(path):
            os.remove(path)
            logger.info(f"reset: removed file {path}")
    except Exception as e:
        logger.warning(f"reset: failed to remove {path}: {e}")


def reset_persistent_state(extra_paths: List[str] | None = None) -> None:
    """
    Удаляет локальные файлы состояния (БД) и очищает user_contexts/*.json.
    Использовать только в тестовом окружении.
    """
    paths: List[str] = list(DEFAULT_DB_FILES)
    if extra_paths:
        paths.extend(extra_paths)

    for p in paths:
        _remove_file(p)

    # очистка пользовательских контекстов
    for fp in glob.glob(os.path.join("user_contexts", "*_context.json")):
        _remove_file(fp)

    logger.info("reset: persistent state cleared")

