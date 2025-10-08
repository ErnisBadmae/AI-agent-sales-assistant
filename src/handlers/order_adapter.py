# src/handlers/order_adapter.py
from src.handlers.order_flow import handle_purchase_intent, handle_confirmation_answer
from src.persistence import PersistentAgentContext

async def process_pending_confirmation(user_ctx: PersistentAgentContext, text: str):
    """
    Thin wrapper to call existing handle_confirmation_answer.
    Returns (reply, state) same shape as handle_confirmation_answer.
    """
    return await handle_confirmation_answer(user_ctx, text)

async def start_purchase_flow(user_ctx: PersistentAgentContext, text: str):
    """
    Thin wrapper to call handle_purchase_intent (existing).
    Returns (reply, state)
    """
    return await handle_purchase_intent(user_ctx, text)
