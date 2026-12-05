"""Storefront checkout. Only Telegram's acknowledgement counts as delivery."""
import asyncio
import hashlib
import json
import logging
import re
import time

import aiosqlite
from aiogram import Bot
from aiohttp import web

import catalog
import config
import db
from promotion import BottleRequired, gift_for

log = logging.getLogger(__name__)
lock = asyncio.Lock()


def configured():
    return bool(config.BOT_TOKEN and config.ORDERS_CHAT_ID)


async def init(app):
    async with aiosqlite.connect(db.DB_PATH) as con:
        await con.execute("""CREATE TABLE IF NOT EXISTS site_receipts(
            id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, sent INTEGER NOT NULL)""")
        await con.commit()


def field(data, key, limit, minimum=0):
    value = data.get(key, "")
    if not isinstance(value, str):
        raise ValueError
    value = " ".join(value.split())
    if not minimum <= len(value) <= limit:
        raise ValueError
    return value


async def message(data, number):
    name = field(data, "name", 120, 2)
    phone = field(data, "phone", 40, 10)
    city = field(data, "city", 120, 2)
    delivery = field(data, "delivery", 120, 1)
    address = field(data, "address", 300)
    contact = field(data, "contact", 20, 1)
    comment = field(data, "comment", 800)
    if contact not in ("Telegram", "WhatsApp", "Звонок") or not re.fullmatch(r"[+0-9 ()-]+", phone) or not 10 <= len(re.sub(r"\D", "", phone)) <= 15:
        raise ValueError
    rows = data["items"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 40:
        raise ValueError
    products = await catalog.items()
    lines = [f"🛍 Заказ с aromatno.shop №{number}", ""]
    titles = []
    total = 0
    for row in rows:
        qty = row["qty"]
        if type(qty) is not int or not 1 <= qty <= 999 or not re.fullmatch(r"-?\d{1,16}", str(row["id"])):
            raise ValueError
        product = products.get(int(row["id"]))
        if not product:
            raise web.HTTPConflict(text="catalog")
        variants = await catalog.variants(product)
        variant = next((v for v in variants if str(v[0]) == row["variant"]), None)
        if not variant or variant[1] != row["price"] or variant[1] <= 0:
            raise web.HTTPConflict(text="catalog")
        titles.append(variant[0])
        price = variant[1]
        total += price * qty
        lines.append(f"{product['brand']} {product['name']} — {variant[0]}, {qty} × {price} ₽ = {price * qty} ₽")
    if total != data["total"]:
        raise web.HTTPConflict(text="catalog")
    try:
        gift = gift_for(data, titles)
    except BottleRequired as exc:
        raise web.HTTPUnprocessableEntity(text=str(exc)) from None
    if gift:
        lines.extend(["", "Промокод 2027", "Доставка 0 ₽", f"🎁 Пробник в подарок — {gift} (0 ₽)", f"Итого {total} ₽"])
    else:
        lines.extend(["", f"Итого без доставки: {total} ₽"])
    lines.extend([f"Покупатель: {name}",
                  f"Телефон: {phone}", f"Связь: {contact}", f"Город: {city}", f"Доставка: {delivery}"])
    if address:
        lines.append("Адрес: " + address)
    if comment:
        lines.append("Комментарий: " + comment)
    text = "\n".join(lines)
    if len(text) > 4000:
        raise web.HTTPRequestEntityTooLarge(max_size=4000, actual_size=len(text))
    return text


async def send(text):
    async with Bot(config.BOT_TOKEN) as bot:
        result = await bot.send_message(config.ORDERS_CHAT_ID, text, parse_mode=None,
                                        disable_web_page_preview=True, request_timeout=15)
        if not result.message_id:
            raise RuntimeError("Telegram did not acknowledge delivery")


async def checkout(request):
    if not configured():
        raise web.HTTPServiceUnavailable()
    if request.content_type != "application/json":
        raise web.HTTPUnsupportedMediaType()
    if request.content_length is None or request.content_length > 65536:
        raise web.HTTPRequestEntityTooLarge(max_size=65536, actual_size=request.content_length or 0)
    try:
        data = await request.json()
        key = data["requestId"]
        if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{32}", key):
            raise ValueError
        fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        number = key[:12].upper()
        async with lock, aiosqlite.connect(db.DB_PATH) as con:
            receipt = await (await con.execute("SELECT fingerprint FROM site_receipts WHERE id=?", (key,))).fetchone()
            if receipt:
                if receipt[0] != fingerprint:
                    raise web.HTTPConflict()
            else:
                now = int(time.time())
                count = await (await con.execute("SELECT count(*) FROM site_receipts WHERE sent>?", (now-60,))).fetchone()
                if count[0] >= 30:
                    raise web.HTTPTooManyRequests(headers={"Retry-After":"60"})
                text = await message(data, number)
                try:
                    await send(text)
                except Exception as exc:
                    log.warning("Website order %s delivery failed (%s)", number, type(exc).__name__)
                    raise web.HTTPBadGateway() from None
                await con.execute("DELETE FROM site_receipts WHERE sent<?", (now-30*86400,))
                await con.execute("INSERT INTO site_receipts VALUES(?,?,?)", (key, fingerprint, now))
                await con.commit()
        return web.json_response({"ok": True, "order": number})
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise web.HTTPBadRequest() from None
