#!/usr/bin/env python3
"""
Lifecycle hooks для агентов
Обеспечивает логирование, трейсинг и аудит работы агентов
"""

import logging
import time
import json
import uuid
from datetime import datetime
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, asdict
from agents import Agent, Runner
from agents.run_context import RunContextWrapper
import traceback

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('agent_lifecycle.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

@dataclass
class AgentEvent:
    """Событие агента для трейсинга"""
    event_id: str
    timestamp: datetime
    agent_name: str
    event_type: str  # start, end, error, handoff
    user_id: Optional[str] = None
    input_data: Optional[str] = None
    output_data: Optional[str] = None
    duration_ms: Optional[float] = None
    error_message: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

class AgentLifecycleTracker:
    """Трекер жизненного цикла агентов"""
    
    def __init__(self):
        self.events: List[AgentEvent] = []
        self.active_sessions: Dict[str, Dict[str, Any]] = {}
    
    def log_event(self, event: AgentEvent):
        """Логирует событие агента"""
        self.events.append(event)
        
        # Логируем в файл
        log_entry = {
            "event_id": event.event_id,
            "timestamp": event.timestamp.isoformat(),
            "agent_name": event.agent_name,
            "event_type": event.event_type,
            "user_id": event.user_id,
            "duration_ms": event.duration_ms,
            "error_message": event.error_message,
            "metadata": event.metadata
        }
        
        if event.input_data:
            log_entry["input_length"] = len(event.input_data)
        if event.output_data:
            log_entry["output_length"] = len(event.output_data)
        
        logger.info(f"Agent Event: {json.dumps(log_entry, ensure_ascii=False)}")
    
    def start_session(self, session_id: str, user_id: str, agent_name: str):
        """Начинает сессию агента"""
        self.active_sessions[session_id] = {
            "user_id": user_id,
            "agent_name": agent_name,
            "start_time": time.time(),
            "events": []
        }
        
        event = AgentEvent(
            event_id=str(uuid.uuid4()),
            timestamp=datetime.now(),
            agent_name=agent_name,
            event_type="session_start",
            user_id=user_id,
            metadata={"session_id": session_id}
        )
        self.log_event(event)
    
    def end_session(self, session_id: str, success: bool = True, error_message: Optional[str] = None):
        """Завершает сессию агента"""
        if session_id not in self.active_sessions:
            return
        
        session = self.active_sessions[session_id]
        duration_ms = (time.time() - session["start_time"]) * 1000
        
        event = AgentEvent(
            event_id=str(uuid.uuid4()),
            timestamp=datetime.now(),
            agent_name=session["agent_name"],
            event_type="session_end",
            user_id=session["user_id"],
            duration_ms=duration_ms,
            error_message=error_message,
            metadata={
                "session_id": session_id,
                "success": success,
                "total_events": len(session["events"])
            }
        )
        self.log_event(event)
        
        # Удаляем сессию
        del self.active_sessions[session_id]
    
    def get_session_stats(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Получает статистику сессии"""
        if session_id not in self.active_sessions:
            return None
        
        session = self.active_sessions[session_id]
        duration_ms = (time.time() - session["start_time"]) * 1000
        
        return {
            "session_id": session_id,
            "user_id": session["user_id"],
            "agent_name": session["agent_name"],
            "duration_ms": duration_ms,
            "event_count": len(session["events"]),
            "is_active": True
        }
    
    def get_all_stats(self) -> Dict[str, Any]:
        """Получает общую статистику"""
        total_events = len(self.events)
        active_sessions = len(self.active_sessions)
        
        # Группируем события по типам
        event_types = {}
        for event in self.events:
            event_types[event.event_type] = event_types.get(event.event_type, 0) + 1
        
        # Группируем события по агентам
        agent_stats = {}
        for event in self.events:
            if event.agent_name not in agent_stats:
                agent_stats[event.agent_name] = {
                    "total_events": 0,
                    "total_duration_ms": 0,
                    "error_count": 0
                }
            
            agent_stats[event.agent_name]["total_events"] += 1
            if event.duration_ms:
                agent_stats[event.agent_name]["total_duration_ms"] += event.duration_ms
            if event.error_message:
                agent_stats[event.agent_name]["error_count"] += 1
        
        return {
            "total_events": total_events,
            "active_sessions": active_sessions,
            "event_types": event_types,
            "agent_stats": agent_stats
        }

# Глобальный трекер
lifecycle_tracker = AgentLifecycleTracker()

def create_lifecycle_hooks(agent_name: str):
    """Создает lifecycle hooks для агента"""
    
    def on_agent_start(context: RunContextWrapper, agent: Agent, input_data: str) -> None:
        """Hook при запуске агента"""
        try:
            session_id = str(uuid.uuid4())
            user_id = "unknown"
            
            # Пытаемся извлечь user_id из контекста
            if hasattr(context, 'context') and hasattr(context.context, 'user_states'):
                # Берем первого пользователя из контекста
                user_ids = list(context.context.user_states.keys())
                if user_ids:
                    user_id = user_ids[0]
            
            # Начинаем сессию
            lifecycle_tracker.start_session(session_id, user_id, agent_name)
            
            # Сохраняем session_id в контексте
            if hasattr(context, 'context'):
                context.context.metadata = getattr(context.context, 'metadata', {})
                context.context.metadata['session_id'] = session_id
                context.context.metadata['start_time'] = time.time()
            
            event = AgentEvent(
                event_id=str(uuid.uuid4()),
                timestamp=datetime.now(),
                agent_name=agent_name,
                event_type="agent_start",
                user_id=user_id,
                input_data=input_data[:500],  # Ограничиваем длину для логирования
                metadata={"session_id": session_id}
            )
            lifecycle_tracker.log_event(event)
            
            logger.info(f"🚀 Агент {agent_name} запущен для пользователя {user_id}")
            
        except Exception as e:
            logger.error(f"Ошибка в on_agent_start: {e}")
    
    def on_agent_end(context: RunContextWrapper, agent: Agent, output_data: str, success: bool = True) -> None:
        """Hook при завершении агента"""
        try:
            session_id = None
            start_time = None
            
            # Получаем данные из контекста
            if hasattr(context, 'context'):
                metadata = getattr(context.context, 'metadata', {})
                session_id = metadata.get('session_id')
                start_time = metadata.get('start_time')
            
            duration_ms = None
            if start_time:
                duration_ms = (time.time() - start_time) * 1000
            
            user_id = "unknown"
            if hasattr(context, 'context') and hasattr(context.context, 'user_states'):
                user_ids = list(context.context.user_states.keys())
                if user_ids:
                    user_id = user_ids[0]
            
            event = AgentEvent(
                event_id=str(uuid.uuid4()),
                timestamp=datetime.now(),
                agent_name=agent_name,
                event_type="agent_end",
                user_id=user_id,
                output_data=output_data[:500],  # Ограничиваем длину
                duration_ms=duration_ms,
                metadata={"session_id": session_id, "success": success}
            )
            lifecycle_tracker.log_event(event)
            
            # Завершаем сессию
            if session_id:
                lifecycle_tracker.end_session(session_id, success)
            
            logger.info(f"✅ Агент {agent_name} завершен для пользователя {user_id} за {duration_ms:.2f}ms")
            
        except Exception as e:
            logger.error(f"Ошибка в on_agent_end: {e}")
    
    def on_agent_error(context: RunContextWrapper, agent: Agent, error: Exception) -> None:
        """Hook при ошибке агента"""
        try:
            session_id = None
            if hasattr(context, 'context'):
                metadata = getattr(context.context, 'metadata', {})
                session_id = metadata.get('session_id')
            
            user_id = "unknown"
            if hasattr(context, 'context') and hasattr(context.context, 'user_states'):
                user_ids = list(context.context.user_states.keys())
                if user_ids:
                    user_id = user_ids[0]
            
            event = AgentEvent(
                event_id=str(uuid.uuid4()),
                timestamp=datetime.now(),
                agent_name=agent_name,
                event_type="agent_error",
                user_id=user_id,
                error_message=str(error),
                metadata={
                    "session_id": session_id,
                    "error_type": type(error).__name__,
                    "traceback": traceback.format_exc()
                }
            )
            lifecycle_tracker.log_event(event)
            
            # Завершаем сессию с ошибкой
            if session_id:
                lifecycle_tracker.end_session(session_id, success=False, error_message=str(error))
            
            logger.error(f"❌ Ошибка агента {agent_name} для пользователя {user_id}: {error}")
            
        except Exception as e:
            logger.error(f"Ошибка в on_agent_error: {e}")
    
    def on_handoff(context: RunContextWrapper, agent: Agent, handoff_name: str, handoff_data: Dict[str, Any]) -> None:
        """Hook при передаче управления другому агенту"""
        try:
            session_id = None
            if hasattr(context, 'context'):
                metadata = getattr(context.context, 'metadata', {})
                session_id = metadata.get('session_id')
            
            user_id = "unknown"
            if hasattr(context, 'context') and hasattr(context.context, 'user_states'):
                user_ids = list(context.context.user_states.keys())
                if user_ids:
                    user_id = user_ids[0]
            
            event = AgentEvent(
                event_id=str(uuid.uuid4()),
                timestamp=datetime.now(),
                agent_name=agent_name,
                event_type="handoff",
                user_id=user_id,
                metadata={
                    "session_id": session_id,
                    "handoff_name": handoff_name,
                    "handoff_data": handoff_data
                }
            )
            lifecycle_tracker.log_event(event)
            
            logger.info(f"🔄 Handoff {handoff_name} от агента {agent_name} для пользователя {user_id}")
            
        except Exception as e:
            logger.error(f"Ошибка в on_handoff: {e}")
    
    return {
        "on_start": on_agent_start,
        "on_end": on_agent_end,
        "on_error": on_agent_error,
        "on_handoff": on_handoff
    }

# Декоратор для автоматического добавления hooks
def with_lifecycle_tracking(agent_name: str):
    """Декоратор для добавления lifecycle tracking к агенту"""
    def decorator(agent_func):
        def wrapper(*args, **kwargs):
            # Убрали подробный отладочный вывод
            
            try:
                agent = agent_func(*args, **kwargs)
                # Без подробного вывода
                
                # Добавляем hooks к агенту
                hooks = create_lifecycle_hooks(agent_name)
                
                # В реальной реализации SDK это делается через параметры агента
                # Пока сохраняем hooks в атрибуте агента
                agent._lifecycle_hooks = hooks
                
                return agent
            except Exception as e:
                logger.error(f"with_lifecycle_tracking error: {e}")
                raise
        return wrapper
    return decorator

# Функция для получения статистики
def get_agent_statistics() -> Dict[str, Any]:
    """Получает статистику работы агентов"""
    return lifecycle_tracker.get_all_stats()

def get_session_statistics(session_id: str) -> Optional[Dict[str, Any]]:
    """Получает статистику конкретной сессии"""
    return lifecycle_tracker.get_session_stats(session_id)

# Функция для экспорта событий
def export_events_to_file(filename: str = "agent_events.json"):
    """Экспортирует события в JSON файл"""
    events_data = []
    for event in lifecycle_tracker.events:
        event_dict = asdict(event)
        event_dict['timestamp'] = event.timestamp.isoformat()
        events_data.append(event_dict)
    
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(events_data, f, ensure_ascii=False, indent=2)
    
    logger.info(f"Экспортировано {len(events_data)} событий в {filename}")

# Функция для очистки старых событий
def cleanup_old_events(max_events: int = 10000):
    """Очищает старые события, оставляя только последние max_events"""
    if len(lifecycle_tracker.events) > max_events:
        lifecycle_tracker.events = lifecycle_tracker.events[-max_events:]
        logger.info(f"Очищены старые события, оставлено {max_events}")

# Пример использования с улучшенным агентом
def create_tracked_agent(agent_name: str, agent_func):
    """Создает агента с lifecycle tracking"""
    agent = agent_func()
    
    # Добавляем hooks
    hooks = create_lifecycle_hooks(agent_name)
    agent._lifecycle_hooks = hooks
    
    return agent

# Тестовая функция
async def test_lifecycle_tracking():
    """Тестирует lifecycle tracking"""
    print("🧪 Тестирование lifecycle tracking...")
    
    # Создаем тестового агента с tracking
    from open_agent_sdk_agent import create_improved_agent
    
    agent = create_tracked_agent("Test Agent", create_improved_agent)
    
    # Тестируем обработку сообщения
    try:
        result = await Runner.run(agent, input="Привет! Покажи ассортимент")
        print(f"✅ Результат: {result.final_output[:100]}...")
    except Exception as e:
        print(f"❌ Ошибка: {e}")
    
    # Показываем статистику
    stats = get_agent_statistics()
    print(f"📊 Статистика: {json.dumps(stats, ensure_ascii=False, indent=2)}")
    
    # Экспортируем события
    export_events_to_file("test_events.json")
    print("📁 События экспортированы в test_events.json")

if __name__ == "__main__":
    import asyncio
    asyncio.run(test_lifecycle_tracking()) 