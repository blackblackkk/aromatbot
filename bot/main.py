"""Бот «Ароматно и точка»: открывает мини-приложение и принимает из него заказы.

Запуск: python main.py (из папки bot)
"""
import asyncio
import json
import logging
import re
import sys
from html import escape
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (BotCommand, CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup,
                           KeyboardButton, Message, ReplyKeyboardMarkup, WebAppInfo)

import catalog
import config
import store

log = logging.getLogger("aromatbot")
router = Router()
LOGO = Path(__file__).resolve().parent.parent / "webapp" / "assets" / "logo.jpg"
BTN_SHOP, BTN_ORDERS, BTN_HELP = "🛍 Открыть магазин", "📦 Мои заказы", "💬 Помощь"


def money(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " ₽"


def menu() -> ReplyKeyboardMarkup:
    # Важно: заказ из мини-приложения можно отправить только если оно открыто кнопкой клавиатуры
    return ReplyKeyboardMarkup(resize_keyboard=True, is_persistent=True, keyboard=[
        [KeyboardButton(text=BTN_SHOP, web_app=WebAppInfo(url=config.WEBAPP_URL))],
        [KeyboardButton(text=BTN_ORDERS), KeyboardButton(text=BTN_HELP)],
    ])


# ---------- покупатель ----------

@router.message(CommandStart())
async def start(message: Message):
    u = message.from_user
    store.touch_user(u.id, u.username, u.first_name)
    shop = await catalog.shop()
    text = (f"Здравствуйте{', ' + escape(u.first_name) if u.first_name else ''}!\n\n"
            f"<b>{escape(shop['name'])}</b> — оригинальная парфюмерия: от пробника 2 мл до полного флакона.\n\n"
            f"Нажмите «{BTN_SHOP}» внизу, выберите аромат и объём — доставим курьером, в пункт выдачи или почтой.")
    if LOGO.exists():
        await message.answer_photo(FSInputFile(LOGO), caption=text, reply_markup=menu())
    else:
        await message.answer(text, reply_markup=menu())


@router.message(F.text == BTN_HELP)
@router.message(Command("help"))
async def help_(message: Message):
    shop = await catalog.shop()
    ways = "\n".join(f"• {escape(d['title'])} — {money(d['cost']) if d['cost'] else 'бесплатно'}" for d in shop["delivery"])
    free = f"\nПри заказе от {money(shop['free_delivery_from'])} доставка бесплатная." if shop.get("free_delivery_from") else ""
    await message.answer(
        f"<b>Как заказать</b>\n1. Нажмите «{BTN_SHOP}»\n2. Выберите аромат и объём, добавьте в корзину\n"
        f"3. Оформите заказ — менеджер свяжется для подтверждения и оплаты\n\n<b>Доставка</b>\n{ways}{free}\n\n"
        f"Вопросы: {escape(shop.get('manager', ''))}", reply_markup=menu())


@router.message(F.text == BTN_ORDERS)
async def my_orders(message: Message):
    orders = store.user_orders(message.from_user.id)
    if not orders:
        await message.answer("Заказов пока нет. Загляните в магазин 🛍", reply_markup=menu())
        return
    lines = ["<b>Ваши заказы</b>\n"]
    lines += [f"№{o['id']} от {o['created_at'][:10]} — {money(o['total'])} · {store.STATUSES.get(o['status'])}" for o in orders]
    await message.answer("\n".join(lines), reply_markup=menu())


async def build_order(payload: dict, user) -> tuple[dict, list[str]]:
    """Проверяет заказ из приложения и пересчитывает суммы по актуальному каталогу."""
    shop, items = await catalog.shop(), await catalog.items()
    notes, lines = [], []
    for row in payload.get("i", [])[:50]:
        pid, vi, qty = int(row[0]), int(row[1]), max(1, min(50, int(row[2])))
        item = items.get(pid)
        variants = await catalog.variants(item) if item else []
        if not item or vi >= len(variants):
            notes.append("Часть товаров больше не продаётся — мы убрали их из заказа.")
            continue
        title, price = variants[vi][0], variants[vi][1]
        lines.append({"id": pid, "product": f"{item['brand']} {item['name']}", "variant": title, "price": price, "qty": qty})
    if not lines:
        raise ValueError("empty")
    method = next((d for d in shop["delivery"] if d["code"] == payload.get("d")), shop["delivery"][0])
    items_total = sum(i["price"] * i["qty"] for i in lines)
    free = shop.get("free_delivery_from") or 0
    dcost = 0 if free and items_total >= free else method["cost"]
    total = items_total + dcost
    if payload.get("s") and int(payload["s"]) != total:
        notes.append(f"Цены обновились — итоговая сумма {money(total)}.")
    phone = re.sub(r"[^\d+]", "", str(payload.get("p", "")))[:16]
    address = str(payload.get("a", ""))[:400] if method.get("address") else f"Самовывоз: {shop.get('pickup_address', '')}"
    order = {"user_id": user.id, "username": user.username, "name": str(payload.get("n", ""))[:80], "phone": phone,
             "delivery": method["title"], "address": address, "comment": str(payload.get("c", ""))[:500],
             "items_total": items_total, "delivery_cost": dcost, "total": total, "items": lines}
    return order, list(dict.fromkeys(notes))


def order_text(o: dict, admin: bool = False) -> str:
    rows = [f"<b>Заказ №{o['id']}</b> · {store.STATUSES.get(o['status'], o['status'])}\n"]
    rows += [f"• {escape(i['product'])}\n   {escape(i['variant'])} — {money(i['price'])} × {i['qty']}" for i in o["items"]]
    rows += ["", f"Товары: {money(o['items_total'])}",
             f"Доставка: {money(o['delivery_cost']) if o['delivery_cost'] else 'бесплатно'}",
             f"<b>Итого: {money(o['total'])}</b>", "",
             f"👤 {escape(o['name'])}", f"📱 {escape(o['phone'])}", f"🚚 {escape(o['delivery'])}"]
    if o.get("address"):
        rows.append(f"📍 {escape(o['address'])}")
    if o.get("comment"):
        rows.append(f"💬 {escape(o['comment'])}")
    if admin:
        who = f"@{o['username']}" if o.get("username") else "профиль"
        rows.append(f"\nПокупатель: <a href=\"tg://user?id={o['user_id']}\">{escape(who)}</a> · id {o['user_id']}")
    return "\n".join(rows)


def admin_kb(oid: int) -> InlineKeyboardMarkup:
    s = store.STATUSES
    b = lambda k: InlineKeyboardButton(text=s[k], callback_data=f"os:{oid}:{k}")  # noqa: E731
    return InlineKeyboardMarkup(inline_keyboard=[[b("accepted"), b("shipped")], [b("done"), b("cancelled")]])


@router.message(F.web_app_data)
async def web_app_order(message: Message, bot: Bot):
    try:
        payload = json.loads(message.web_app_data.data)
        assert payload.get("t") == "order"
        order, notes = await build_order(payload, message.from_user)
    except ValueError:
        await message.answer("Корзина пуста или товары закончились. Откройте магазин и соберите заказ заново.", reply_markup=menu())
        return
    except Exception:
        log.exception("bad order payload")
        await message.answer("Не получилось принять заказ. Попробуйте ещё раз или напишите менеджеру.", reply_markup=menu())
        return
    oid = store.create_order(order)
    saved = store.order(oid)
    extra = ("\n\n" + "\n".join(notes)) if notes else ""
    await message.answer(f"🎉 Спасибо! Заказ принят.\n\n{order_text(saved)}{extra}\n\n"
                         "Менеджер свяжется с вами для подтверждения и оплаты.", reply_markup=menu())
    for chat_id in ([config.ORDERS_CHAT_ID] if config.ORDERS_CHAT_ID else config.ADMIN_IDS):
        try:
            await bot.send_message(chat_id, "🔔 <b>Новый заказ</b>\n\n" + order_text(saved, admin=True), reply_markup=admin_kb(oid))
        except Exception as e:
            log.error("не отправил заказ %s в %s: %s", oid, chat_id, e)


# ---------- администратор ----------

def is_admin(uid: int) -> bool:
    return uid in config.ADMIN_IDS


@router.message(Command("myid"))
async def myid(message: Message):
    await message.answer(f"Ваш ID: <code>{message.from_user.id}</code>\nID чата: <code>{message.chat.id}</code>")


@router.message(Command("stats"))
async def stats(message: Message):
    if is_admin(message.from_user.id):
        s = store.stats()
        await message.answer(f"Покупателей: {s['users']}\nЗаказов: {s['orders']} (сегодня {s['today']})\n"
                             f"Сумма без отменённых: {money(s['revenue'])}")


@router.message(Command("orders"))
async def orders(message: Message):
    if not is_admin(message.from_user.id):
        return
    rows = store.recent()
    await message.answer("\n".join(f"/order_{o['id']} · {o['created_at'][5:16]} · {money(o['total'])} · "
                                   f"{store.STATUSES.get(o['status'])}" for o in rows) or "Заказов пока нет.")


@router.message(F.text.regexp(r"^/order_(\d+)$"))
async def order_detail(message: Message):
    if not is_admin(message.from_user.id):
        return
    o = store.order(int(message.text.split("_")[1]))
    if o:
        await message.answer(order_text(o, admin=True), reply_markup=admin_kb(o["id"]))
    else:
        await message.answer("Заказ не найден.")


@router.callback_query(F.data.startswith("os:"))
async def set_status(cb: CallbackQuery, bot: Bot):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для администраторов", show_alert=True)
        return
    _, oid, status = cb.data.split(":")
    o = store.order(int(oid))
    if not o or status not in store.STATUSES or o["status"] == status:
        await cb.answer()
        return
    store.set_status(o["id"], status)
    o = store.order(o["id"])
    await cb.answer(store.STATUSES[status])
    try:
        await cb.message.edit_text("🔔 <b>Заказ</b>\n\n" + order_text(o, admin=True), reply_markup=admin_kb(o["id"]))
    except Exception:
        pass
    try:
        await bot.send_message(o["user_id"], f"Заказ №{o['id']}: {store.STATUSES[status]}")
    except Exception as e:
        log.warning("не уведомил покупателя: %s", e)


@router.message()
async def fallback(message: Message):
    await message.answer(f"Каталог, корзина и оформление — в магазине. Нажмите «{BTN_SHOP}» внизу 👇", reply_markup=menu())


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not config.BOT_TOKEN:
        sys.exit("Укажите BOT_TOKEN в bot/.env")
    if not config.ADMIN_IDS:
        log.warning("ADMIN_IDS не задан — заказы некому отправлять. Напишите боту /myid")
    bot = Bot(config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    await bot.set_my_commands([BotCommand(command="start", description="Открыть магазин"),
                               BotCommand(command="help", description="Доставка и оплата")])
    await bot.delete_webhook(drop_pending_updates=True)
    log.info("Мини-приложение: %s", config.WEBAPP_URL)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
