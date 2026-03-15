#admin_private.py

from aiogram import Router, F, types, Bot
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder


from config import ADMIN_ID
import keyboards as kb
from db import Database
import asyncio
import pandas as pd
import os

admin_router = Router()
admin_router.message.filter(F.from_user.id == ADMIN_ID)
admin_router.callback_query.filter(F.from_user.id == ADMIN_ID)

# --- СОСТОЯНИЯ ---
# Шаги для добавления товара
class AddProduct(StatesGroup):
    category = State()
    name = State()
    description = State()
    price = State()
    availability = State()
    photo = State()
    waiting_for_edit_value = State()

# Шаги для создания категории
class AddCategory(StatesGroup):
    name = State()

# Шаги для массовой рассылки сообщений
class Mailing(StatesGroup):
    text = State()

# Шаги для изменения данных товара
class EditProduct(StatesGroup):
    item_id = State()
    field = State()
    new_value = State()

# Шаги для переименования категории
class EditCategory(StatesGroup):
    category_id = State()
    new_name = State()

class ImportState(StatesGroup):
    waiting_for_file = State()

# --- ГЛАВНОЕ МЕНЮ И НАВИГАЦИЯ ---
# Для чего: Вход в админ-панель.
# За что отвечает: Ловит команду /admin и выдает главную reply-клавиатуру администратора.
@admin_router.message(Command("admin"))
async def admin_panel(message: types.Message):
    await message.answer("Панель управления:", reply_markup=kb.admin_kb)

# Для чего: Возврат в главное меню из вложенных инлайн-меню.
# За что отвечает: Удаляет текущее сообщение с кнопками и присылает обычную клавиатуру админа.
@admin_router.callback_query(F.data == "admin_panel")
async def back_to_admin_menu(callback: types.CallbackQuery):
    await callback.message.delete()

    await callback.message.answer(
        "Вы вернулись в панель администратора:",
        reply_markup=kb.admin_kb
    )
    await callback.answer()

# --- УПРАВЛЕНИЕ КАТЕГОРИЯМИ ---
# Для чего: Старт процесса добавления категории.
# За что отвечает: Показывает выбор — создать главную категорию или подкатегорию (кнопка "📂 Добавить категорию").
@admin_router.message(F.text == "📂 Добавить категорию")
async def add_cat_start(message: types.Message, state: FSMContext, db: Database):

    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(text="🔝 Главная категория", callback_data="add_cat_root"))
    builder.row(types.InlineKeyboardButton(text="📁 Подкатегория", callback_data="add_cat_sub"))

    await message.answer("Какую категорию вы хотите создать?", reply_markup=builder.as_markup())

# Для чего: Ввод имени новой категории.
# За что отвечает: Сохраняет parent_id (если создаем подкатегорию), переводит бота в состояние AddCategory.name и просит ввести текст.
@admin_router.callback_query(F.data == "add_cat_root")
async def add_cat_root_step(callback: types.CallbackQuery, state: FSMContext):
    # Мы сразу знаем, что родителя нет (None), так как это Корень
    await state.update_data(parent_id=None)
    await state.set_state(AddCategory.name)
    await callback.message.answer("Введите название главной категории:", reply_markup=kb.cancel_kb)
    await callback.answer()


# Для чего: Выбор родителя для будущей подкатегории.
# За что отвечает: Запрашивает у БД список главных категорий и выводит их кнопками, чтобы админ выбрал, куда вложить подкатегорию.
@admin_router.callback_query(F.data == "add_cat_sub")
async def add_subcat_choose_parent(callback: types.CallbackQuery, db: Database):
    # Получаем только главные категории (у которых нет parent_id)
    categories = await db.get_main_categories()

    if not categories:
        # Если главных категорий нет, то подкатегорию создавать не в чем
        await callback.answer("Сначала создайте хотя бы одну главную категорию!", show_alert=True)
        return

    builder = InlineKeyboardBuilder()

    for cat_id, name in categories:
        # Каждая кнопка отправляет CategoryCallback с action="select_parent"
        builder.add(types.InlineKeyboardButton(
            text=f"📁 {name}",
            callback_data=kb.CategoryCallback(action="select_parent", id=cat_id).pack()
        ))

    # Кнопка возврата, если передумали
    builder.row(types.InlineKeyboardButton(text="⬅️ Отмена", callback_data="admin_panel"))
    builder.adjust(1)  # Кнопки в один столбец

    await callback.message.edit_text(
        "<b>Выбор родительской категории</b>\n\n"
        "Выберите основную категорию, в которую будет добавлена новая подкатегория:",
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


@admin_router.callback_query(kb.CategoryCallback.filter(F.action.in_(["select_parent", "add_subcat_to"])))
async def add_cat_sub_step(callback: types.CallbackQuery, state: FSMContext, callback_data: kb.CategoryCallback):
    # Извлекаем ID категории прямо из callback_data (то, что мы выбрали в списке)
    parent_id = callback_data.id

    await state.update_data(parent_id=parent_id)
    await state.set_state(AddCategory.name)
    await callback.message.answer("Введите название подкатегории:", reply_markup=kb.cancel_kb)
    await callback.answer()


# Для чего: Завершение создания категории.
# За что отвечает: Принимает текстовое имя, сохраняет новую (под)категорию в БД и сбрасывает состояние FSM.
@admin_router.message(AddCategory.name)
async def add_cat_finish(message: types.Message, state: FSMContext, db: Database):
    if message.text == "Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=kb.admin_kb)
        return

    data = await state.get_data()
    parent_id = data.get('parent_id')

    await db.add_category(name=message.text, parent_id=parent_id)
    await state.clear()

    msg = f"✅ Категория '{message.text}' создана!" if not parent_id else f"✅ Подкатегория '{message.text}' добавлена!"
    await message.answer(msg, reply_markup=kb.admin_kb)

# Для чего: Общее меню управления категориями.
# За что отвечает: Показывает список всех категорий, чтобы выбрать одну для удаления или переименования.
@admin_router.message(F.text == "📁 Управление категориями")
@admin_router.callback_query(F.data == "📁 Управление категориями")
async def admin_manage_cats(event: types.Message | types.CallbackQuery, db: Database):
    categories = await db.get_categories()
    text = "Выберите категорию для редактирования или удаления:"
    kb_markup = kb.admin_category_keyboard(categories)

    builder = InlineKeyboardBuilder()
    for cat_id, name in categories:
        builder.add(InlineKeyboardButton(
            text=name,
            callback_data=kb.CategoryCallback(action="manage", id=cat_id).pack()
        ))
    builder.adjust(2)

    if isinstance(event, types.Message):
        await event.answer(text, reply_markup=builder.as_markup())
    else:
        await event.message.edit_text(text, reply_markup=builder.as_markup())

# Для чего: Выбор действия над категорией.
# За что отвечает: Выводит кнопки "Переименовать" и "Удалить" для конкретной категории.
@admin_router.callback_query(kb.CategoryCallback.filter(F.action == "manage"))
async def admin_cat_edit_choice(callback: types.CallbackQuery, callback_data: kb.CategoryCallback):
    category_id = callback_data.id

    await callback.message.edit_text(f"Что сделать с категорией?", reply_markup=kb.edit_category_keyboard(category_id))

# Для чего: Начало переименования категории.
# За что отвечает: Переводит бота в состояние EditCategory.new_name и сохраняет ID категории в память.
@admin_router.callback_query(kb.CategoryCallback.filter(F.action == "rename"))
async def rename_cat_start(callback: types.CallbackQuery, state: FSMContext, callback_data: kb.CategoryCallback):
    category_id = callback_data.id

    await state.update_data(category_id=category_id)
    await state.set_state(EditCategory.new_name)
    await callback.message.answer("Введите новое название категории:", reply_markup=kb.cancel_kb)
    await callback.answer()

# Для чего: Завершение переименования категории.
# За что отвечает: Обновляет имя категории в базе данных, сбрасывает FSM и оповещает об успехе.
@admin_router.message(EditCategory.new_name)
async def rename_cat_finish(message: types.Message, state: FSMContext, db: Database):
    if message.text == "Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=kb.admin_kb)
        return

    data = await state.get_data()
    await db.update_category_name(data['category_id'], message.text)
    await state.clear()
    await message.answer(f"✅ Категория переименована в '{message.text}'", reply_markup=kb.admin_kb)

# Для чего: Удаление категории.
# За что отвечает: Полностью удаляет категорию (и связанные с ней товары) из базы данных.
@admin_router.callback_query(kb.CategoryCallback.filter(F.action == "delete"))
async def delete_cat_finish(callback: types.CallbackQuery, db: Database, callback_data: kb.CategoryCallback):
    category_id = callback_data.id
    await db.delete_category(category_id)
    await callback.answer("Категория и её товары удалены", show_alert=True)
    await callback.message.delete()


# --- ДОБАВЛЕНИЕ НОВОГО ТОВАРА (FSM цепочка) ---
# Для чего: Старт процесса добавления товара.
# За что отвечает: Выводит список главных категорий для выбора (шаг 1).
@admin_router.message(F.text == "➕ Добавить товар")
async def add_product_start(message: types.Message, state: FSMContext, db: Database):
    categories = await db.get_main_categories()
    if not categories:
        await message.answer("Сначала создайте категории!")
        return

    await state.set_state(AddProduct.category)
    await message.answer("Выберите ГЛАВНУЮ категорию:", reply_markup=kb.category_keyboard(categories))

# Для чего: Универсальная кнопка отмены при добавлении товара.
# За что отвечает: Прерывает процесс добавления на любом из этапов машины состояний (FSM).
@admin_router.message(StateFilter(AddProduct), F.text == "Отмена")
async def cancel_add_product(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("Добавление товара отменено.", reply_markup=kb.admin_kb)

# Для чего: Обработка выбора категории.
# За что отвечает: Решает, показать ли подкатегории (если есть) или перейти к вводу имени товара (если это конечная категория).
@admin_router.callback_query(AddProduct.category, kb.CategoryCallback.filter(F.action == "view"))
async def category_chosen(callback: types.CallbackQuery, state: FSMContext, db: Database,callback_data: kb.CategoryCallback):
    # Наш keyboard_category возвращает 0, если это кнопка "Назад"
    cat_id = callback_data.id

    if cat_id == 0:
        categories = await db.get_main_categories()
        await callback.message.edit_text(
            "Выберите ГЛАВНУЮ категорию:",
            reply_markup=kb.category_keyboard(categories)
        )
        await callback.answer()
        return

    subcategories = await db.get_subcategories(cat_id)

    if subcategories:
        await callback.message.edit_text(
            "Теперь выберите ПОДКАТЕГОРИЮ:",
            reply_markup=kb.category_keyboard(subcategories, parent_id=cat_id)
        )
    else:
        await state.update_data(category_id=cat_id)
        await state.set_state(AddProduct.name)

        await callback.message.delete()
        await callback.message.answer(
            "Категория выбрана. Теперь введите название товара:",
            reply_markup=kb.cancel_kb
        )

    await callback.answer()

# Для чего: Старт добавления товара напрямую из пустой категории.
# За что отвечает: Сразу перекидывает пользователя на этап ввода имени товара, минуя выбор категории.
@admin_router.callback_query(kb.CategoryCallback.filter(F.action == "add_item"))
async def add_item_from_empty(callback: types.CallbackQuery, state: FSMContext, callback_data: kb.CategoryCallback):
    # Было: category_id = callback.data.split("_")[3]
    category_id = callback_data.id

    await state.update_data(category_id=category_id)

    await state.set_state(AddProduct.name)
    await callback.message.answer("Введите название товара:", reply_markup=kb.cancel_kb)
    await callback.answer()

# Для чего: Ввод имени товара.
# За что отвечает: Сохраняет имя товара в State и переводит к вводу описания.
@admin_router.message(AddProduct.name)
async def add_name(message: types.Message, state: FSMContext):
    await state.update_data(name=message.text)
    await state.set_state(AddProduct.description)
    await message.answer("Введите описание:")

# Для чего: Ввод описания товара.
# За что отвечает: Сохраняет описание товара в State и переводит к вводу цены.
@admin_router.message(AddProduct.description)
async def add_desc(message: types.Message, state: FSMContext):
    await state.update_data(description=message.text)
    await state.set_state(AddProduct.price)
    await message.answer("Введите цену:")

# Для чего: Ввод цены товара.
# За что отвечает: Валидирует введенный текст на число, сохраняет в State и переводит к выбору наличия.
@admin_router.message(AddProduct.price)
async def add_prod_price(message: types.Message, state: FSMContext):

    raw_price = message.text.replace(',', '.').strip()

    try:
        price = float(raw_price)
        if price <= 0:
            await message.answer("Цена должна быть больше нуля!")
            return
        if price > 1_000_000:
            await message.answer("Цена слишком большая. Проверьте правильность ввода!")
            return
    except ValueError:
        await message.answer("Пожалуйста, введите корректное число (например: 500 или 1250.50)")
        return

    await state.update_data(price=message.text)
    await message.answer("Выберите наличие товара:", reply_markup=kb.availability_kb())
    await state.set_state(AddProduct.availability)

# Для чего: Выбор статуса наличия товара при его создании.
# За что отвечает: Принимает инлайн-колбек с наличием, сохраняет в State и просит прислать фото.
@admin_router.callback_query(AddProduct.availability, kb.AddAvailCallback.filter())
async def add_item_availability(callback: types.CallbackQuery, state: FSMContext, callback_data: kb.AddAvailCallback):
    status = callback_data.status

    await state.update_data(availability=status)
    await callback.message.edit_text(f"Выбрано: {status}. Теперь отправьте фото товара:")
    await state.set_state(AddProduct.photo)

# Для чего: Завершение создания товара (фото).
# За что отвечает: Забирает file_id картинки, берет все данные из State и делает финальную запись (INSERT) в БД.
@admin_router.message(AddProduct.photo, F.photo)
async def add_photo(message: types.Message, state: FSMContext, db: Database):
    data = await state.get_data()
    photo_id = message.photo[-1].file_id

    await db.add_item(
        name=data['name'],
        description=data['description'],
        price=data['price'],
        photo=message.photo[-1].file_id,
        category_id=data['category_id'],
        availability=data['availability']
    )

    await state.clear()
    await message.answer("✅ Товар добавлен!", reply_markup=kb.admin_kb)


# --- УПРАВЛЕНИЕ ТОВАРАМИ (Каталог и Редактирование) ---
# Для чего: Старт управления каталогом товаров.
# За что отвечает: Выводит список главных категорий как точку входа для поиска товаров (кнопка "📊 Управление товарами").
@admin_router.message(F.text == "📊 Управление товарами")
@admin_router.callback_query(F.data == "admin_catalog_root")
async def admin_manage_products(event: types.Message | types.CallbackQuery, db: Database):
    categories = await db.get_main_categories()  # Берем только корень

    text = "📂 <b>Управление каталогом</b>\nВыберите раздел:"
    reply_markup = kb.admin_navigation_keyboard(categories)

    if isinstance(event, types.Message):
        await event.answer(text, reply_markup=reply_markup, parse_mode="HTML")
    else:
        await event.message.edit_text(text, reply_markup=reply_markup, parse_mode="HTML")

# Для чего: Навигация вглубь каталога (Подкатегории или Товары).
# За что отвечает: При нажатии на категорию выводит либо вложенные подкатегории, либо список товаров в этой категории.
@admin_router.callback_query(kb.CategoryCallback.filter(F.action == "admin_view"))
async def admin_open_category(callback: types.CallbackQuery, db: Database, callback_data: kb.CategoryCallback):
    category_id = callback_data.id
    has_sub = await db.has_subcategories(category_id)

    if has_sub:
        subcategories = await db.get_subcategories(category_id)
        await callback.message.edit_text(
            "📁 Выберите подкатегорию:",
            reply_markup=kb.admin_navigation_keyboard(subcategories, parent_id=category_id)
        )
    else:
        items = await db.get_items_by_category(category_id)

        text = "Список товаров в категории:" if items else "В этой категории товаров пока нет."
        await callback.message.edit_text(
            text,
            reply_markup=kb.admin_items_keyboard(items, category_id)
        )

# Для чего: Возврат к выбору категорий при управлении товарами.
# За что отвечает: Удаляет карточку товара (фото) и возвращает админа к текстовому списку категорий.
@admin_router.callback_query(F.data == "admin_manage_items")
async def back_to_categories(callback: types.CallbackQuery, db: Database):
    categories = await db.get_main_categories()

    await callback.message.delete()

    await callback.message.answer("Выберите раздел для управления:",
                                  reply_markup=kb.admin_category_keyboard(categories))
    await callback.answer()

# Для чего: Повторный показ карточки (при возврате из редактирования).
# За что отвечает: Аналогичен admin_item_detail, обновляет/показывает меню товара с актуальными данными.
@admin_router.callback_query(kb.ProductCallback.filter(F.action == "admin_edit"))
async def admin_edit_choice(callback: types.CallbackQuery, db: Database, callback_data: kb.ProductCallback):
    item_id = callback_data.id
    item = await db.get_item_by_id(item_id)

    if not item:
        await callback.answer("Товар не найден")
        return

    name, description, price, photo, cat_id, availability = item

    await callback.message.delete()

    caption_text = (
        f"⚙️ <b>Редактирование:</b> {name}\n\n"
        f"📝 Описание: {description}\n"
        f"💰 Цена: {price} руб.\n"
        f"📦 Статус: <b>{availability}</b>"
    )

    await callback.message.answer_photo(
        photo=photo,
        caption=caption_text,
        parse_mode="HTML",
        reply_markup=kb.edit_item_keyboard(item_id)
    )

# Для чего: Выбор поля для редактирования товара (Текст, Цена, Фото).
# За что отвечает: Переводит бота в состояние ожидания нового значения и подсказывает, что именно вводить.
@admin_router.callback_query(kb.ProductCallback.filter(F.action == "edit_field"))
async def start_edit_item_field(callback: types.CallbackQuery, state: FSMContext, callback_data: kb.ProductCallback):
    field = callback_data.value
    item_id = callback_data.id

    await state.update_data(item_id=item_id, field=field)
    await state.set_state(EditProduct.new_value)

    hints = {
        "price": "Введите новую цену товара (число):",
        "description": "Введите новое описание товара:",
        "photo": "Отправьте новую фотографию товара:"
    }

    await callback.message.answer(hints.get(field, "Введите новое значение:"), reply_markup=kb.cancel_kb)
    await callback.answer()

# Для чего: Сохранение нового значения поля товара.
# За что отвечает: Принимает текст или фото, валидирует (цену проверяет на число), отправляет UPDATE в базу и очищает состояние.
@admin_router.message(EditProduct.new_value)
async def save_edit_value(message: types.Message, state: FSMContext, db: Database):
    if message.text == "Отмена":
        await state.clear()
        await message.answer("Действие отменено", reply_markup=kb.admin_kb)
        return

    data = await state.get_data()
    item_id = data['item_id']
    field = data['field']

    if field == "photo":
        if not message.photo:
            await message.answer("Пожалуйста, пришлите фото!")
            return
        value = message.photo[-1].file_id

    elif field == "price":

        if not message.text:
            await message.answer("Пожалуйста, введите цену текстом (число)!")
            return

        try:
            value = float(message.text.replace(',', '.').strip())
        except ValueError:
            await message.answer("Ошибка! Цена должна быть числом. Попробуйте еще раз.")
            return
    else:

        if not message.text:
            await message.answer("Пожалуйста, отправьте текст!")
            return
        value = message.text

    await db.update_item(item_id, field, value)
    await state.clear()
    await message.answer("✅ Данные обновлены!", reply_markup=kb.admin_kb)

# Для чего: Кнопки инлайн-редактирования наличия.
# За что отвечает: Вместо текстового ввода сразу предлагает 2 кнопки для изменения статуса ("В наличии" / "Под заказ").
@admin_router.callback_query(kb.ProductCallback.filter(F.action == "edit_avail"))
async def change_availability_choice(callback: types.CallbackQuery, callback_data: kb.ProductCallback):
    item_id = callback_data.id

    builder = InlineKeyboardBuilder()

    builder.row(types.InlineKeyboardButton(text="✅ В наличии",
                                           callback_data=kb.AvailCallback(item_id=item_id, status_flag=1).pack()))
    builder.row(types.InlineKeyboardButton(text="⏳ Под заказ",
                                           callback_data=kb.AvailCallback(item_id=item_id, status_flag=0).pack()))
    builder.row(types.InlineKeyboardButton(text="⬅️ Отмена",
                                           callback_data=kb.ProductCallback(action="admin_edit", id=item_id).pack()))

    if callback.message.photo or callback.message.document:
        await callback.message.edit_caption(
            caption="Выберите новый статус для товара:",
            reply_markup=builder.as_markup()
        )
    else:
        await callback.message.edit_text(
            text="Выберите новый статус для товара:",
            reply_markup=builder.as_markup()
        )
    await callback.answer()

# Для чего: Финал редактирования наличия товара.
# За что отвечает: Принимает решение админа с кнопок, отправляет запрос на UPDATE в базу и возвращает в карточку товара.
@admin_router.callback_query(kb.AvailCallback.filter())
async def set_availability_finish(callback: types.CallbackQuery, callback_data: kb.AvailCallback, db: Database):
    item_id = callback_data.item_id
    status_flag = callback_data.status_flag
    new_status = "В наличии" if status_flag == 1 else "Под заказ"

    await db.update_item(item_id, "availability", new_status)
    await callback.answer(f"Статус изменен на: {new_status}")

    fake_callback_data = kb.ProductCallback(action="admin_edit", id=item_id)
    await admin_edit_choice(callback, db, fake_callback_data)

# Для чего: Удаление товара.
# За что отвечает: Обрабатывает нажатие на "Удалить товар" и навсегда стирает его (и из корзин, если настроен CASCADE) из БД.
@admin_router.callback_query(kb.ProductCallback.filter(F.action == "admin_delete"))
async def admin_delete_item(callback: types.CallbackQuery, db: Database, callback_data: kb.ProductCallback):
    item_id = callback_data.id

    await db.delete_item(item_id)
    await callback.answer("Товар полностью удален!")
    await callback.message.edit_caption(caption="🗑 Товар удален из базы данных.")

# --- УПРАВЛЕНИЕ ЗАКАЗАМИ ---
# Для чего: Главное меню заказов.
# За что отвечает: Предоставляет выбор между просмотром активных заказов или истории (завершенных/отмененных).
@admin_router.message(F.text == "📦 Управление заказами")
@admin_router.callback_query(F.data == "admin_manage_orders")
async def admin_orders_main_menu(event: types.Message | types.CallbackQuery):
    text = "Выберите категорию заказов:"
    reply_markup = kb.admin_orders_main_kb()

    if isinstance(event, types.Message):
        await event.answer(text, reply_markup=reply_markup)
    else:
        await event.message.edit_text(text, reply_markup=reply_markup)

# Для чего: Список активных заказов.
# За что отвечает: Вытаскивает из базы заказы в статусах "Принят" / "В пути" и рисует список инлайн-кнопок.
@admin_router.callback_query(F.data == "orders_active")
async def admin_active_orders(callback: types.CallbackQuery, db: Database):
    orders = await db.get_active_orders()
    if not orders:
        await callback.answer("Активных заказов нет 🤷‍♂️", show_alert=True)
        return

    await callback.message.edit_text(
        "🔥 <b>Активные заказы</b> (в работе):",
        reply_markup=kb.admin_orders_kb(orders),
        parse_mode="HTML"
    )

# Для чего: Список завершенных заказов (история).
# За что отвечает: Аналогично, но вытаскивает заказы со статусами "Выполнен" / "Отменен".
@admin_router.callback_query(F.data == "orders_history")
async def admin_history_orders(callback: types.CallbackQuery, db: Database):
    orders = await db.get_history_orders()
    if not orders:
        await callback.answer("История заказов пуста", show_alert=True)
        return

    await callback.message.edit_text(
        "📜 <b>История заказов</b> (завершенные):",
        reply_markup=kb.admin_orders_kb(orders),
        parse_mode="HTML"
    )

# Для чего: Карточка конкретного заказа.
# За что отвечает: Показывает полные детали заказа (покупатель, номер, список товаров, сумма) и кнопки для смены статуса.
@admin_router.callback_query(kb.OrderCallback.filter(F.action == "view"))
async def admin_order_details(callback: types.CallbackQuery, db: Database, callback_data: kb.OrderCallback):
    order_id = callback_data.id
    order, items = await db.get_order_details(order_id)

    user_id, name, phone, total, status = order

    text = (f"📑 <b>Заказ №{order_id}</b>\n"
            f"👤 Покупатель: {name} (ID: {user_id})\n"
            f"📞 Телефон: {phone}\n"
            f"--- --- ---\n")
    for item_name, price in items:
        text += f"▪️ {item_name} — {price}₽\n"

    text += f"--- --- ---\n💰 <b>Итого: {total}₽</b>\n"
    text += f"📊 Статус: <b>{status}</b>"

    await callback.message.edit_text(text, reply_markup=kb.order_status_kb(order_id), parse_mode="HTML")

# Для чего: Смена статуса заказа.
# За что отвечает: Меняет статус заказа в БД и (важно!) автоматически отправляет уведомление пользователю об изменении.
@admin_router.callback_query(kb.OrderCallback.filter(F.action == "set_status"))
async def set_order_status(callback: types.CallbackQuery, db: Database, bot: Bot, callback_data: kb.OrderCallback):
    order_id = callback_data.id
    new_status = callback_data.status

    user_id = await db.update_order_status(order_id, new_status)

    if user_id:
        try:
            msg = f"🔔 <b>Обновление по заказу №{order_id}</b>\n\nСтатус изменен на: <b>{new_status}</b>"
            await bot.send_message(chat_id=user_id, text=msg, parse_mode="HTML")
        except Exception as e:
            print(f"Не удалось отправить уведомление пользователю {user_id}: {e}")

    await callback.answer(f"Статус заказа №{order_id} обновлен!")

    fake_callback_data = kb.OrderCallback(action="view", id=order_id)
    await admin_order_details(callback, db, fake_callback_data)


# --- МАССОВАЯ РАССЫЛКА ПОЛЬЗОВАТЕЛЯМ ---
# Для чего: Старт процесса рассылки.
# За что отвечает: Переводит бота в состояние Mailing.text и ждет сообщение админа (можно вместе с фото).
@admin_router.message(F.text == "📢 Рассылка")
async def start_mailing(message: types.Message, state: FSMContext):
    await state.set_state(Mailing.text)
    await message.answer("Введите текст рассылки (можно с фото):", reply_markup=kb.cancel_kb)

# Для чего: Запуск рассылки по всем пользователям.
# За что отвечает: Копирует (copy_to) сообщение админа и рассылает всем user_id из БД. Ведет счет успешных отправок.
@admin_router.message(Mailing.text)
async def process_mailing(message: types.Message, state: FSMContext, db: Database):
    if message.text == "Отмена":
        await state.clear()
        await message.answer("Рассылка отменена.", reply_markup=kb.admin_kb)
        return

    users = await db.get_all_users()
    count = 0
    await message.answer(f"Начинаю рассылку на {len(users)} пользователей...")

    for user_id in users:
        try:
            await message.copy_to(chat_id=user_id)
            count += 1
            await asyncio.sleep(0.05)
        except Exception as e:
            print(f"Ошибка {user_id}: {e}")

    await state.clear()
    await message.answer(f"✅ Рассылка завершена! Получили: {count} чел.", reply_markup=kb.admin_kb)



# 1. Кнопка старта импорта
@admin_router.message(F.text == "📥 Импорт из Excel")
async def import_excel_start(message: types.Message, state: FSMContext):
    await state.set_state(ImportState.waiting_for_file)
    text = (
        "📊 <b>Импорт товаров через Excel</b>\n\n"
        "Пришлите файл .xlsx, где колонки идут в таком порядке:\n"
        "<code>Категория | Подкатегория | Название | Описание | Цена | Фото</code>\n\n"
        "<i>Если подкатегории нет, оставьте ячейку пустой или напишите '-'</i>"
    )
    await message.answer(text, reply_markup=kb.cancel_kb, parse_mode="HTML")


# 2. Обработка полученного файла
@admin_router.message(ImportState.waiting_for_file, F.document)
async def process_excel_import(message: types.Message, state: FSMContext, db: Database, bot: Bot):
    if not message.document.file_name.endswith(('.xlsx', '.xls')):
        await message.answer("Ошибка! Файл должен быть в формате Excel (.xlsx)")
        return

    # Скачиваем файл
    file_id = message.document.file_id
    file = await bot.get_file(file_id)
    temp_path = f"import_{message.from_user.id}.xlsx"
    await bot.download_file(file.file_path, temp_path)

    status_msg = await message.answer("⏳ Читаю файл и обновляю базу данных...")

    try:
        # Читаем Excel. Названия колонок должны совпадать или идти по порядку.
        # Мы будем читать по индексам колонок (0, 1, 2...), так надежнее.
        df = pd.read_excel(temp_path)

        items_added = 0
        for _, row in df.iterrows():
            # Извлекаем данные (fillna заменяет пустые ячейки на None/строку)
            cat_name = str(row.iloc[0]).strip()
            subcat_name = str(row.iloc[1]).strip()
            item_name = str(row.iloc[2]).strip()
            item_desc = str(row.iloc[3]).strip()
            item_price = float(row.iloc[4])
            item_photo = str(row.iloc[5]).strip()

            # 1. Работаем с категориями
            main_id = await db.get_or_create_category(cat_name)

            # Если указана подкатегория (не пустая и не дефис)
            target_cat_id = main_id
            if subcat_name and subcat_name not in ["nan", "-", "None", ""]:
                target_cat_id = await db.get_or_create_category(subcat_name, parent_id=main_id)

            # 2. Добавляем товар
            await db.add_item(
                name=item_name,
                description=item_desc,
                price=item_price,
                photo=item_photo,
                category_id=target_cat_id,
                availability="Под заказ"
            )
            items_added += 1

        await status_msg.edit_text(f"✅ Успешно! Добавлено товаров: <b>{items_added}</b>", parse_mode="HTML")

    except Exception as e:
        await status_msg.edit_text(f"❌ Ошибка при импорте: {e}")
        print(f"Excel Import Error: {e}")

    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        await state.clear()

# Универсальный хендлер для отмены любого состояния
#@admin_router.message(F.text == "Отмена")
#async def universal_cancel_handler(message: types.Message, state: FSMContext):
#    current_state = await state.get_state()
#    if current_state is None:
#        return
#
#    await state.clear()
#    await message.answer("Действие отменено.", reply_markup=kb.admin_kb)