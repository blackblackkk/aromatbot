"""Бот «Ароматно и точка»: открывает мини-приложение и принимает из него заказы.

Работает без базы данных: заказ со статусом хранится в сообщении, которое приходит администратору,
поэтому бота можно запускать где угодно, в том числе в GitHub Actions.

Запуск: python main.py (из папки bot)
"""
import asyncio
import json
import logging
import re
import secrets
import sys
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (BotCommand, CallbackQuery, ChatMemberUpdated, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup,
                           KeyboardButton, Message, ReplyKeyboardMarkup, WebAppInfo)

import catalog
from catalog_rules import StaleCart, select_variant
import config
import db
import reminders
from api import start_api
from promotion import BottleRequired, gift_for
from aiohttp import web
from aiogram.utils.web_app import safe_parse_webapp_init_data

log = logging.getLogger("aromatbot")
router = Router()
LOGO = Path(__file__).resolve().parent.parent / "webapp" / "assets" / "logo.jpg"
MSK = timezone(timedelta(hours=3))
BTN_SHOP, BTN_HELP = "🛍 Открыть магазин", "💬 Доставка и оплата"
STATUSES = {
    "new": "🆕 Новый",
    "accepted": "✅ Принят",
    "shipped": "🚚 Отправлен",
    "done": "🎉 Доставлен",
    "cancelled": "✖️ Отменён",
}


def money(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " ₽"


def shop_button() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=BTN_SHOP, web_app=WebAppInfo(url=config.WEBAPP_URL))]])


def manager_button(shop: dict) -> InlineKeyboardMarkup | None:
    handle = str(shop.get("manager", "")).strip().lstrip("@").replace("https://t.me/", "")
    if not handle:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="💬 Написать менеджеру", url=f"https://t.me/{handle}")]])


def menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(resize_keyboard=True, is_persistent=True, keyboard=[
        [KeyboardButton(text=BTN_SHOP)],
        [KeyboardButton(text=BTN_HELP)],
    ])


# ---------- покупатель ----------

@router.message(Command("admin"), F.chat.type == "private")
async def website_login(message: Message):
    uid = message.from_user.id
    if uid not in config.ADMIN_IDS:
        await message.answer("Доступ только для администраторов.")
        return
    await message.answer("Вход по паролю на https://aromatno.shop/admin/",
                         disable_web_page_preview=True)


@router.message(CommandStart())
async def start(message: Message):
    u = message.from_user
    if message.chat.type == "private":
        await reminders.event(u.id,"start")
    await db.upsert_user(u.id, u.username, u.first_name, u.last_name)
    shop = await catalog.shop()
    text = (f"Здравствуйте{', ' + escape(u.first_name) if u.first_name else ''}!\n\n"
            f"<b>{escape(shop['name'])}</b> — оригинальная парфюмерия: от пробника 2 мл до полного флакона.\n\n"
            "Выберите аромат и объём — доставим курьером, в пункт выдачи или почтой.")
    if LOGO.exists():
        await message.answer_photo(FSInputFile(LOGO), caption=text, reply_markup=shop_button())
    else:
        await message.answer(text, reply_markup=shop_button())
    await message.answer(f"Магазин всегда под рукой — кнопка «{BTN_SHOP}» под полем ввода 👇", reply_markup=menu())


@router.message(F.text == BTN_SHOP)
async def open_shop(message: Message):
    await message.answer("Откройте каталог 👇",reply_markup=shop_button())


@router.callback_query(F.data == "reminders_off")
async def mute(cb: CallbackQuery):
    await reminders.event(cb.from_user.id,"off")
    await cb.answer("Напоминания отключены. Включить снова — /reminders",show_alert=True)


@router.message(Command("reminders"))
async def enable(message: Message):
    await reminders.event(message.from_user.id,"on")
    await message.answer("Напоминания включены.")


@router.message(F.text == BTN_HELP)
@router.message(Command("help"))
async def help_(message: Message):
    await db.upsert_user(message.from_user.id, message.from_user.username, message.from_user.first_name, message.from_user.last_name)
    shop = await catalog.shop()
    ways = "\n".join(f"• {escape(d['title'])} — {money(d['cost']) if d['cost'] else 'бесплатно'}" for d in shop["delivery"])
    free = f"\nПри заказе от {money(shop['free_delivery_from'])} доставка бесплатная." if shop.get("free_delivery_from") else ""
    await message.answer(
        f"<b>Как заказать</b>\n1. Нажмите «{BTN_SHOP}»\n2. Выберите аромат и объём, добавьте в корзину\n"
        f"3. Оформите заказ — менеджер свяжется для подтверждения и оплаты\n\n<b>Доставка</b>\n{ways}{free}\n\n"
        f"Вопросы: {escape(shop.get('manager', ''))}", reply_markup=manager_button(shop) or menu())


async def build_order(payload: dict, user) -> tuple[dict, list[str]]:
    shop, items = await catalog.shop(), await catalog.items()
    notes, lines = [], []
    for row in payload.get("i", [])[:50]:
        pid, qty = int(row[0]), max(1, min(50, int(row[2])))
        item = items.get(pid)
        if not item:
            raise StaleCart()
        variants = await catalog.variants(item)
        title, price = select_variant(variants, row)[:2]
        lines.append({"product": f"{item['brand']} {item['name']}", "variant": title, "price": price, "qty": qty})
    if not lines:
        raise ValueError("empty")
    method = next((d for d in shop["delivery"] if d["code"] == payload.get("d")), shop["delivery"][0])
    items_total = sum(i["price"] * i["qty"] for i in lines)
    free = shop.get("free_delivery_from") or 0
    gift = gift_for(payload, (line["variant"] for line in lines))
    dcost = 0 if gift or (free and items_total >= free) else method["cost"]
    if gift:
        notes.append(f"Промокод 2027 · Бесплатная доставка\n🎁 Пробник в подарок — {escape(gift)}")
    total = items_total + dcost
    if payload.get("s") and int(payload["s"]) != total:
        notes.append(f"Цены обновились — итоговая сумма {money(total)}.")
    now = datetime.now(MSK)
    order = {
        "no": f"{now:%d%m}-{secrets.randbelow(9000) + 1000}",
        "date": f"{now:%d.%m.%Y %H:%M}",
        "user_id": user.id, "username": user.username,
        "name": str(payload.get("n", ""))[:80],
        "phone": re.sub(r"[^\d+]", "", str(payload.get("p", "")))[:16],
        "delivery": method["title"],
        "address": str(payload.get("a", ""))[:400] if method.get("address") else f"Самовывоз: {shop.get('pickup_address', '')}",
        "comment": str(payload.get("c", ""))[:500],
        "gift": gift, "items": lines, "items_total": items_total, "delivery_cost": dcost, "total": total,
    }
    return order, list(dict.fromkeys(notes))


def order_text(o: dict, status: str = "new", admin: bool = False) -> str:
    rows = [f"<b>Заказ №{o['no']}</b> от {o['date']}", f"Статус: {STATUSES[status]}", ""]
    rows += [f"• {escape(i['product'])}\n   {escape(i['variant'])} — {money(i['price'])} × {i['qty']}" for i in o["items"]]
    if o.get("gift"):
        rows += ["", "<b>Промокод 2027</b>", f"🎁 Пробник в подарок — {escape(o['gift'])} (0 ₽)"]
    rows += ["", f"Товары: {money(o['items_total'])}",
             f"Доставка: {money(o['delivery_cost']) if o['delivery_cost'] else 'бесплатно'}",
             f"<b>Итого: {money(o['total'])}</b>", "",
             f"👤 {escape(o['name'])}", f"📱 {escape(o['phone'])}", f"🚚 {escape(o['delivery'])}"]
    if o.get("address"):
        rows.append(f"📍 {escape(o['address'])}")
    if o.get("comment"):
        rows.append(f"💬 {escape(o['comment'])}")
    if admin:
        who = f"@{o['username']}" if o.get("username") else "написать покупателю"
        rows.append(f"\n<a href=\"tg://user?id={o['user_id']}\">{escape(who)}</a> · id {o['user_id']}")
    return "\n".join(rows)


def admin_kb(user_id: int, no: str) -> InlineKeyboardMarkup:
    b = lambda k: InlineKeyboardButton(text=STATUSES[k], callback_data=f"os:{user_id}:{no}:{k}")
    return InlineKeyboardMarkup(inline_keyboard=[[b("accepted"), b("shipped")], [b("done"), b("cancelled")]])


@router.message(F.web_app_data)
async def web_app_order(message: Message, bot: Bot):
    await db.upsert_user(message.from_user.id, message.from_user.username, message.from_user.first_name, message.from_user.last_name)
    try:
        payload = json.loads(message.web_app_data.data)
        if payload.get("t") != "order":
            raise ValueError("not an order")
        order, notes = await build_order(payload, message.from_user)
    except BottleRequired as exc:
        await message.answer(str(exc), reply_markup=menu())
        return
    except StaleCart as exc:
        await message.answer(str(exc), reply_markup=menu())
        return
    except ValueError:
        await message.answer("Корзина пуста или товары закончились. Откройте магазин и соберите заказ заново.", reply_markup=menu())
        return
    except Exception:
        log.exception("bad order payload")
        await message.answer("Не получилось принять заказ. Попробуйте ещё раз или напишите менеджеру.", reply_markup=menu())
        return
    if not await notify_managers(bot, order):
        await message.answer("Не удалось передать заказ менеджеру. Напишите менеджеру для оформления.", reply_markup=manager_button(await catalog.shop()) or menu())
        return
    await reminders.event(message.from_user.id,"ordered")
    extra = ("\n\n" + "\n".join(notes)) if notes else ""
    shop = await catalog.shop()
    await message.answer(f"✅ <b>Заказ №{order['no']} оформлен</b>\n\n"
                         f"Менеджер свяжется с вами для уточнения деталей.{extra}",
                         reply_markup=manager_button(shop) or menu())
# ---------- администратор ----------

@router.message(Command("myid"))
async def myid(message: Message):
    await message.answer(f"Ваш ID: <code>{message.from_user.id}</code>\nID этого чата: <code>{message.chat.id}</code>")


@router.my_chat_member(F.chat.type.in_({"group", "supergroup"}))
async def added_to_group(event: ChatMemberUpdated, bot: Bot):
    if event.new_chat_member.status not in ("member", "administrator"):
        return
    if config.ORDERS_CHAT_ID == event.chat.id:
        await bot.send_message(event.chat.id, "✅ Заявки из магазина приходят в этот чат.")
        return
    await bot.send_message(
        event.chat.id,
        f"Привет! ID этого чата: <code>{event.chat.id}</code>\n\n"
        "Чтобы заявки из магазина приходили сюда, укажите его в переменной <b>ORDERS_CHAT_ID</b> "
        "(GitHub → Settings → Secrets and variables → Actions → Variables) и перезапустите бота.")


@router.callback_query(F.data.startswith("os:"))
async def set_status(cb: CallbackQuery, bot: Bot):
    in_orders_chat = config.ORDERS_CHAT_ID and cb.message.chat.id == config.ORDERS_CHAT_ID
    if cb.from_user.id not in config.ADMIN_IDS and not in_orders_chat:
        await cb.answer("Только для администраторов", show_alert=True)
        return
    _, user_id, no, status = cb.data.split(":")
    if status not in STATUSES:
        await cb.answer()
        return
    text = cb.message.html_text
    if f"Статус: {STATUSES[status]}" in text:
        await cb.answer("Статус уже такой")
        return
    text = re.sub(r"Статус: [^\n]+", f"Статус: {STATUSES[status]}", text, count=1)
    await cb.answer(STATUSES[status])
    try:
        await cb.message.edit_text(text, reply_markup=cb.message.reply_markup, disable_web_page_preview=True)
    except Exception as e:
        log.warning("не обновил сообщение: %s", e)
    try:
        await bot.send_message(int(user_id), f"Заказ №{no}: {STATUSES[status]}")
    except Exception as e:
        log.warning("не уведомил покупателя: %s", e)


@router.message(F.chat.type == "private")
async def fallback(message: Message):
    await db.upsert_user(message.from_user.id, message.from_user.username, message.from_user.first_name, message.from_user.last_name)
    await message.answer(f"Каталог, корзина и оформление — в магазине. Нажмите «{BTN_SHOP}» внизу 👇", reply_markup=menu())


async def notify_managers(bot, order):
    targets = [config.ORDERS_CHAT_ID] if config.ORDERS_CHAT_ID else config.ADMIN_IDS
    delivered = False
    for chat in targets:
        try:
            await bot.send_message(chat, "🔔 <b>Новый заказ</b>\n\n" + order_text(order, admin=True),
                                   reply_markup=admin_kb(order["user_id"], order["no"]))
            delivered = True
        except Exception as exc:
            log.warning("Order notification failed (%s)", type(exc).__name__)
    return delivered


async def promo_order(request, bot):
    # Menu and inline launches carry signed initData instead of web_app_data.
    try:
        body = await request.json()
        signed = safe_parse_webapp_init_data(config.BOT_TOKEN, body["initData"])
        age = datetime.now(timezone.utc).timestamp() - signed.auth_date.timestamp()
        if not signed.user or not 0 <= age <= 86400:
            raise ValueError()
    except Exception:
        raise web.HTTPUnauthorized()
    user = signed.user
    try:
        payload = body["order"]
        if payload.get("t") != "order" or not payload.get("promo", "").strip():
            raise ValueError()
        order, notes = await build_order(payload, user)
    except BottleRequired as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=422)
    except StaleCart as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=409)
    except (KeyError, ValueError, TypeError, AttributeError, IndexError):
        raise web.HTTPBadRequest()
    if not await notify_managers(bot, order):
        return web.json_response({"ok": False, "error": "Не удалось передать заказ менеджеру"}, status=502)
    try:
        await reminders.event(user.id, "ordered")
        await bot.send_message(user.id, f"✅ Заказ №{order['no']} оформлен\n" + "\n".join(notes))
    except Exception as exc:
        log.warning("Promo confirmation failed (%s)", type(exc).__name__)
    return web.json_response({"ok": True, "no": order["no"]})


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not config.BOT_TOKEN:
        sys.exit("Не задан BOT_TOKEN. Локально — впишите его в bot/.env, "
                 "в GitHub — добавьте секрет BOT_TOKEN в Settings → Secrets and variables → Actions.")
    await db.init_db()
    await reminders.init()
    if config.ORDERS_CHAT_ID:
        log.info("Заявки отправляются в чат %s", config.ORDERS_CHAT_ID)
    elif config.ADMIN_IDS:
        log.info("Заявки отправляются администраторам: %s", config.ADMIN_IDS)
    else:
        log.warning("ADMIN_IDS не задан — заказы некому отправлять. Напишите боту /myid")
    bot = Bot(config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    await bot.set_my_commands([
        BotCommand(command="start", description="Открыть магазин"),
        BotCommand(command="help", description="Доставка и оплата"),
    ])
    await bot.delete_webhook(drop_pending_updates=False)
    me = await bot.get_me()
    log.info("Бот @%s запущен. Мини-приложение: %s", me.username, config.WEBAPP_URL)
    # start admin API in background
    async def handle_promo(request):
        return await promo_order(request, bot)
    asyncio.create_task(start_api(handle_promo))
    worker = asyncio.create_task(reminders.run(bot))
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
