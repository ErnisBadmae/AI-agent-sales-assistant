import random
import time
import aiohttp
import asyncio
from typing import List, Dict
from src.config import VK_API_TOKEN, VK_API_VERSION, logger
from src.utils.vk_send import async_safe_vk_send

MAX_RETRIES = 3
RETRY_DELAY = 5
LONG_POLL_TIMEOUT = 30
API_TIMEOUT = 15

VK_API_BASE = "https://api.vk.com/method/"

class LongPollClient:
    def __init__(self):
        self.cache = {'server': None, 'key': None, 'ts': None, 'expiry': 0}

    async def get_server(self):
        if self.cache['server'] and time.time() < self.cache['expiry']:
            return self.cache
        url = VK_API_BASE + "messages.getLongPollServer"
        params = {"access_token": VK_API_TOKEN, "v": VK_API_VERSION, "need_pts": 1}
        for attempt in range(MAX_RETRIES):
            try:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(API_TIMEOUT)) as sess:
                    resp = await sess.get(url, params=params)
                    data = await resp.json()
                if 'response' in data:
                    r = data['response']
                    self.cache.update({
                        'server': r['server'], 'key': r['key'], 'ts': r['ts'],
                        'expiry': time.time() + 300
                    })
                    return self.cache
                raise Exception(data.get('error', 'Unknown VK error'))
            except Exception as e:
                logger.warning(f"LongPollServer fetch failed ({attempt+1}/{MAX_RETRIES}): {e}")
                await asyncio.sleep(RETRY_DELAY)
        return None

    async def fetch(self) -> List[Dict]:
        srv = await self.get_server()
        if not srv:
            return []
        url = f"https://{srv['server']}?act=a_check&key={srv['key']}&ts={srv['ts']}&wait=25&mode=2&version=3"
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(LONG_POLL_TIMEOUT)) as sess:
                resp = await sess.get(url)
                data = await resp.json()
            if 'failed' in data:
                # сбрасываем кэш и повторяем
                self.cache.update({'server': None, 'expiry': 0})
                return await self.fetch()
            srv['ts'] = data['ts']
            messages = []
            for upd in data.get('updates', []):
                if upd[0] == 4:
                    msg = {'id': upd[1], 'flags': upd[2], 'peer_id': upd[3], 'text': upd[5]}
                    if not (msg['flags'] & 2):
                        messages.append(msg)
            return messages
        except Exception as e:
            logger.error(f"LongPoll fetch error: {e}")
            return []

class VKMessenger:
    async def send(self, peer_id: int, text: str) -> None:
        url = VK_API_BASE + "messages.send"

        async def _send_chunk(chunk: str):
            params = {
                "access_token": VK_API_TOKEN, "v": VK_API_VERSION,
                "peer_id": peer_id, "message": chunk,
                "random_id": random.randint(0, 2**31-1)
            }
            for attempt in range(MAX_RETRIES):
                try:
                    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(API_TIMEOUT)) as sess:
                        resp = await sess.post(url, data=params)
                        data = await resp.json()
                    if 'error' not in data:
                        return data
                    raise Exception(data['error'])
                except Exception as e:
                    logger.warning(f"VK send attempt {attempt+1} failed: {e}")
                    await asyncio.sleep(RETRY_DELAY)
            logger.error("VK send permanently failed for one chunk")
            return None

        await async_safe_vk_send(peer_id, text, _send_chunk, sleep_between=0.3)

class VKBot:
    def __init__(self):
        self.lp = LongPollClient()
        self.msgr = VKMessenger()
        self.history: Dict[int, List] = {}
        self.processed = set()

    async def run(self, session, handler):
        while True:
            for msg in await self.lp.fetch():
                peer = msg['peer_id']
                key = (peer, msg['id'])
                if key in self.processed:
                    continue
                self.processed.add(key)
                text = msg['text'].strip() or " "
                hist = self.history.get(peer, [])
                try:
                    reply, new_hist = await handler(peer, text, hist)
                    self.history[peer] = new_hist
                except Exception as e:
                    logger.error(f"Handler error: {e}")
                    reply = "Ошибка агента, попробуйте позже."
                await self.msgr.send(peer, reply)
            await asyncio.sleep(1)
