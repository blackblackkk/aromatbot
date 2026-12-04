"""One pending reminder per customer, persisted across bot restarts."""
import asyncio
import logging
import time
import aiosqlite
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
import catalog, config, db

HOUR = 3600
DAY = 86400
log = logging.getLogger(__name__)


async def init():
    async with aiosqlite.connect(db.DB_PATH) as conn:
        await conn.execute("""CREATE TABLE IF NOT EXISTS reminders(
            uid INTEGER PRIMARY KEY, kind TEXT, due INTEGER DEFAULT 0,
            sent INTEGER DEFAULT 0, ordered INTEGER DEFAULT 0,
            disabled INTEGER DEFAULT 0)""")
        await conn.commit()


async def event(uid, kind, now=None):
    now = int(time.time()) if now is None else now
    async with aiosqlite.connect(db.DB_PATH) as conn:
        await conn.execute("INSERT OR IGNORE INTO reminders(uid) VALUES(?)", (uid,))
        if kind in ("off", "on"):
            await conn.execute("UPDATE reminders SET disabled=?,due=0 WHERE uid=?", (kind=="off",uid))
        elif kind == "ordered":
            await conn.execute("UPDATE reminders SET ordered=?,kind=NULL,due=0 WHERE uid=?", (now,uid))
        else:
            # A new cart can follow a purchase. Ignore empty-cart UI events after checkout.
            await conn.execute("""UPDATE reminders SET
                kind=CASE WHEN ?='start' THEN coalesce(kind,'browse') ELSE ? END,
                due=? WHERE uid=? AND disabled=0 AND sent<=?
                AND (ordered<=? OR ?='cart')""",
                (kind,kind,now+HOUR,uid,now-DAY,now-DAY,kind))
        await conn.commit()


def message(kind, manager):
    if kind == "cart":
        text = "🛍 Ваш выбор уже в корзине! Осталось только оформить заказ."
        button = InlineKeyboardButton(text="Открыть корзину", web_app=WebAppInfo(
            url=config.WEBAPP_URL+"?cart=1"))
    else:
        text = ("Не смогли определиться с ароматом?\n\n"
                "Напишите менеджеру, и мы подберём аромат специально для вас 🤍")
        button = InlineKeyboardButton(text="Написать менеджеру",url="https://t.me/"+manager)
    return text, InlineKeyboardMarkup(inline_keyboard=[[button],[
        InlineKeyboardButton(text="Отключить напоминания",callback_data="reminders_off")]])


async def deliver(bot, now=None):
    now = int(time.time()) if now is None else now
    async with aiosqlite.connect(db.DB_PATH) as conn:
        rows = await conn.execute_fetchall(
            "SELECT uid,kind,due FROM reminders WHERE disabled=0 AND due BETWEEN ? AND ? ORDER BY due LIMIT 100",
            (now-DAY,now))
    for uid,kind,due in rows:
        manager = ""
        if kind != "cart":
            manager = (await catalog.shop())["manager"].strip().removeprefix("https://t.me/").lstrip("@")
        text,keyboard = message(kind,manager)
        async with aiosqlite.connect(db.DB_PATH) as conn:
            cur = await conn.execute("""UPDATE reminders SET sent=?,due=0
                WHERE uid=? AND due=? AND kind=? AND disabled=0""",(now,uid,due,kind))
            await conn.commit()
            if not cur.rowcount:
                continue
        try:
            await bot.send_message(uid,text,reply_markup=keyboard)
        except Exception as exc:
            log.warning("Reminder delivery failed: %s",type(exc).__name__)
        await asyncio.sleep(.08)


async def run(bot):
    while True:
        try:
            await deliver(bot)
        except Exception:
            log.exception("Reminder worker")
        await asyncio.sleep(30)
