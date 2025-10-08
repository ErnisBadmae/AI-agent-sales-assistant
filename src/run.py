import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(__file__)))

import aiohttp
import asyncio

from agents import Runner
from src.config import RESET_DB_ON_START, APP_ENV
from src.utils.reset import reset_persistent_state
from src.integrations.vk_handler import VKBot
from src.agents.mainAgent import create_main_agent
from src.handlers.message_handler import get_message_handler

async def main():
    # Optional DB/context reset for testing
    if RESET_DB_ON_START and APP_ENV != "prod":
        reset_persistent_state()
    bot = VKBot()
    agent = create_main_agent()
    handler = get_message_handler(agent)

    async with aiohttp.ClientSession() as sess:
        await bot.run(sess, handler)

if __name__ == "__main__":
    asyncio.run(main())


from src.utils.normalize import find_best_product_match
from data.products import PRODUCTS  # или from src.config import PRODUCTS
print(find_best_product_match("Ваха Хаос", PRODUCTS))
print(find_best_product_match("кружка Ваха Хаос", PRODUCTS))
print(find_best_product_match("хочу купить Ваха Хаос", PRODUCTS))