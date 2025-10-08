# src/handlers/faq_adapter.py
from src.handlers.faq_flow import handle_faq_intent

def faq_answer(text: str) -> str | None:
    """Wrapper for faq_flow — keep for future extension."""
    return handle_faq_intent(text)
