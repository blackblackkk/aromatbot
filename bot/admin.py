"""Admin panel: products CRUD + users list."""
import logging
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
import db

log = logging.getLogger("aromatbot.admin")
admin_router = Router()

class AddProduct(StatesGroup):
    name = State()
    price = State()
    description = State()
    photo = State()

class EditProduct(StatesGroup):
    field = State()
    value = State()

def is_admin(user_id: int) -> bool:
    return user_id in config.ADMIN_IDS

def admin_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📦 Товары", callback_data="adm:products")],
        [InlineKeyboardButton(text="➕ Добавить товар", callback_data="adm:add")],
        [InlineKeyboardButton(text="👥 Пользователи", callback_data="adm:users")],
    ])

@admin_router.message(Command("admin"))
async def cmd_admin(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("Нет доступа")
        return
    await message.answer("<b>Админ-панель</b>", reply_markup=admin_menu())

@admin_router.callback_query(F.data == "adm:products")
async def cb_products(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer()
        return
    products = await db.get_products(limit=20)
    if not products:
        await cb.message.edit_text("Товаров пока нет.", reply_markup=admin_menu())
        await cb.answer()
        return
    text = "<b>Товары</b>\n\n"
    buttons = []
    for p in products:
        text += f"#{p['id']} {p['name']} — {p['price']} ₽\n"
        buttons.append([
            InlineKeyboardButton(text=f"✏️ #{p['id']}", callback_data=f"adm:edit:{p['id']}"),
            InlineKeyboardButton(text=f"🗑 #{p['id']}", callback_data=f"adm:del:{p['id']}"),
        ])
    buttons.append([InlineKeyboardButton(text="⬅ Назад", callback_data="adm:menu")])
    await cb.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await cb.answer()

@admin_router.callback_query(F.data == "adm:menu")
async def cb_menu(cb: CallbackQuery):
    await cb.message.edit_text("<b>Админ-панель</b>", reply_markup=admin_menu())
    await cb.answer()

@admin_router.callback_query(F.data == "adm:add")
async def cb_add(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer()
        return
    await state.set_state(AddProduct.name)
    await cb.message.answer("Введите <b>название</b> товара:")
    await cb.answer()

@admin_router.message(AddProduct.name)
async def add_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text.strip())
    await state.set_state(AddProduct.price)
    await message.answer("Введите <b>цену</b> (только число, в рублях):")

@admin_router.message(AddProduct.price)
async def add_price(message: Message, state: FSMContext):
    try:
        price = int(message.text.strip().replace(" ", ""))
    except ValueError:
        await message.answer("Нужно число. Попробуйте ещё раз:")
        return
    await state.update_data(price=price)
    await state.set_state(AddProduct.description)
    await message.answer("Введите <b>описание</b> (или отправьте «-» чтобы пропустить):")

@admin_router.message(AddProduct.description)
async def add_desc(message: Message, state: FSMContext):
    desc = "" if message.text.strip() == "-" else message.text.strip()
    await state.update_data(description=desc)
    await state.set_state(AddProduct.photo)
    await message.answer("Отправьте <b>фото</b> товара (или «-» чтобы без фото):")

@admin_router.message(AddProduct.photo, F.photo)
async def add_photo(message: Message, state: FSMContext):
    file_id = message.photo[-1].file_id
    data = await state.get_data()
    pid = await db.add_product(data["name"], data["price"], data.get("description", ""), file_id)
    await state.clear()
    await message.answer(f"✅ Товар #{pid} добавлен", reply_markup=admin_menu())

@admin_router.message(AddProduct.photo)
async def add_photo_skip(message: Message, state: FSMContext):
    data = await state.get_data()
    pid = await db.add_product(data["name"], data["price"], data.get("description", ""), None)
    await state.clear()
    await message.answer(f"✅ Товар #{pid} добавлен (без фото)", reply_markup=admin_menu())

@admin_router.callback_query(F.data.startswith("adm:del:"))
async def cb_del(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer()
        return
    pid = int(cb.data.split(":")[2])
    await db.delete_product(pid)
    await cb.answer("Удалено")
    await cb_products(cb)

@admin_router.callback_query(F.data.startswith("adm:edit:"))
async def cb_edit(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer()
        return
    pid = int(cb.data.split(":")[2])
    p = await db.get_product(pid)
    if not p:
        await cb.answer("Не найден")
        return
    await state.update_data(edit_id=pid)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Цена", callback_data=f"adm:efield:price:{pid}")],
        [InlineKeyboardButton(text="Описание", callback_data=f"adm:efield:description:{pid}")],
        [InlineKeyboardButton(text="Фото", callback_data=f"adm:efield:photo:{pid}")],
        [InlineKeyboardButton(text="Назад", callback_data="adm:products")],
    ])
    await cb.message.edit_text(
        f"Редактирование #{pid}\n<b>{p['name']}</b>\nЦена: {p['price']} ₽\n{p.get('description') or ''}",
        reply_markup=kb
    )
    await cb.answer()

@admin_router.callback_query(F.data.startswith("adm:efield:"))
async def cb_efield(cb: CallbackQuery, state: FSMContext):
    _, _, field, pid = cb.data.split(":")
    await state.update_data(edit_id=int(pid), edit_field=field)
    await state.set_state(EditProduct.value)
    prompts = {"price": "Введите новую цену (число):", "description": "Введите новое описание:", "photo": "Отправьте новое фото:"}
    await cb.message.answer(prompts.get(field, "Введите значение:"))
    await cb.answer()

@admin_router.message(EditProduct.value, F.photo)
async def edit_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    if data.get("edit_field") != "photo":
        return
    await db.update_product(data["edit_id"], photo_file_id=message.photo[-1].file_id)
    await state.clear()
    await message.answer("✅ Фото обновлено", reply_markup=admin_menu())

@admin_router.message(EditProduct.value)
async def edit_value(message: Message, state: FSMContext):
    data = await state.get_data()
    field = data.get("edit_field")
    pid = data.get("edit_id")
    if field == "price":
        try:
            val = int(message.text.strip().replace(" ", ""))
        except ValueError:
            await message.answer("Нужно число")
            return
        await db.update_product(pid, price=val)
    elif field == "description":
        await db.update_product(pid, description=message.text.strip())
    else:
        await message.answer("Неизвестное поле")
        return
    await state.clear()
    await message.answer("✅ Обновлено", reply_markup=admin_menu())

@admin_router.callback_query(F.data == "adm:users")
async def cb_users(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer()
        return
    users = await db.get_users(limit=30)
    if not users:
        await cb.message.edit_text("Пользователей пока нет.", reply_markup=admin_menu())
        await cb.answer()
        return
    lines = ["<b>Пользователи (последняя активность)</b>\n"]
    for u in users:
        name = u.get("first_name") or ""
        uname = f"@{u['username']}" if u.get("username") else ""
        act = (u.get("last_activity") or "")[:16].replace("T", " ")
        lines.append(f"{name} {uname} · id <code>{u['user_id']}</code>\n⏱ {act}")
    text = "\n".join(lines)
    if len(text) > 4000:
        text = text[:4000] + "\n..."
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅ Назад", callback_data="adm:menu")]])
    await cb.message.edit_text(text, reply_markup=kb)
    await cb.answer()
