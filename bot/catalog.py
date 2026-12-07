"""Каталог и настройки магазина берутся с того же адреса, что и мини-приложение.

Так бот всегда пересчитывает заказ по тем же ценам, которые видит покупатель,
и цену нельзя подменить на стороне приложения.
"""
import time

import aiohttp

import config
from catalog_rules import allows_volume

TTL = 600  # секунд держим данные в памяти
_cache: dict[str, tuple[float, object]] = {}


async def _get(path: str):
    hit = _cache.get(path)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as s:
        async with s.get(config.WEBAPP_URL + path, params={"t": int(time.time() // TTL)}) as r:
            r.raise_for_status()
            data = await r.json(content_type=None)
    _cache[path] = (time.time(), data)
    return data


async def shop() -> dict:
    return await _get("data/shop.json")


async def items():
    import db
    cat = await _get("data/catalog.json")
    result = {r[0]: dict(id=r[0],brand=cat["brands"][r[2]],name=r[3],chunk=r[6]) for r in cat["items"]}
    for key, p in (await db.changes()).items():
        if p is None:
            result.pop(key,None)
        else:
            result[key] = dict(id=key, **p)
    return result

async def variants(item):
    if "v" in item:
        variants = item["v"]
    else:
        chunk = await _get(f"data/p/{item['chunk']}.json")
        variants = chunk.get(str(item["id"]), {}).get("v", [])
    # Enforce checkout policy even when the previous Pages catalogue is cached.
    return [v for v in variants if v and allows_volume(v[0])]
