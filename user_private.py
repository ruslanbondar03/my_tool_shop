#user_private.py

from aiogram import Router, F, types, Bot
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from keyboards import CategoryCallback, ProductCallback
from db import Database
import keyboards as kb
from config import ADMIN_ID

user_router = Router()

#Состояния FSM для процесса оформления заказа (сбор данных).
class OrderState(StatesGroup):
    waiting_for_phone = State()

class SearchState(StatesGroup):
    waiting_for_query = State()

#Точка входа и Базовые команды
#Обработка команды /start, регистрация пользователя и вывод главного меню.
@user_router.message(CommandStart())
async def start_cmd(message: types.Message, db: Database):
    # Теперь db приходит из main.py автоматически
    await db.add_user(message.from_user.id, message.from_user.username)
    await message.answer(
        f"Привет, {message.from_user.first_name}! Это магазин инструментов.",
        reply_markup=kb.main_kb
    )

#Информационная команда "Помощь" с контактами менеджера
@user_router.message(F.text == "❓ Помощь")
async def help_cmd(message: types.Message):
    await message.answer("Связаться с менеджером: @твой_логин\nДоставка осуществляется СДЭКом или курьером.")

#Возврат пользователя в главное меню из любого раздела
@user_router.callback_query(F.data == "back_to_main")
async def back_to_main_handler(callback: types.CallbackQuery):
    await callback.message.delete()
    await callback.message.answer("Главное меню:", reply_markup=kb.main_kb)

#Путь покупателя: Каталог и Товары
# Вывод корневых категорий (срабатывает на текст "Каталог" или кнопку "Назад").
@user_router.message(F.text == "🛒 Каталог")
@user_router.callback_query(CategoryCallback.filter((F.action == "view") & (F.id == 0)))
async def show_categories(event: types.Message | types.CallbackQuery, db: Database):
    categories = await db.get_main_categories()

    if not categories:
        text = "В магазине пока нет категорий."
        if isinstance(event, types.Message):
            await event.answer(text)
        else:
            await event.message.edit_text(text)
        return

    text = "Выберите раздел инструментов:"
    reply_markup = kb.category_keyboard(categories)

    if isinstance(event, types.Message):
        await event.answer(text, reply_markup=reply_markup)
    else:
        await event.message.edit_text(text, reply_markup=reply_markup)

# Универсальный навигатор. Решает, что показать дальше: подкатегории или список инструментов.
@user_router.callback_query(CategoryCallback.filter(F.action == "view"))
async def show_items_list(callback: types.CallbackQuery, callback_data: CategoryCallback, db: Database):
    category_id = callback_data.id

    # Проверяем, есть ли подкатегории у нажатой категории
    has_sub = await db.has_subcategories(category_id)

    if has_sub:
        # Если есть подкатегории — перерисовываем меню категорий
        subcategories = await db.get_subcategories(category_id)
        await callback.message.edit_text(
            "📁 Выберите подкатегорию:",
            reply_markup=kb.category_keyboard(subcategories, parent_id=category_id)
        )
    else:
        # Если подкатегорий нет — показываем СПИСОК товаров (как было раньше)
        items = await db.get_items_by_category(category_id)

        if not items:
            await callback.answer("В этой категории пока пусто", show_alert=True)
            return

        text = "Выберите интересующий инструмент:"
        reply_markup = kb.items_keyboard(items)

        try:
            await callback.message.edit_text(text, reply_markup=reply_markup)
        except Exception:
            await callback.message.delete()
            await callback.message.answer(text, reply_markup=reply_markup)

    await callback.answer()

# Вывод детальной карточки товара (фото, описание, цена) и кнопки покупки.
@user_router.callback_query(ProductCallback.filter(F.action == "info"))
async def show_single_item(callback: types.CallbackQuery, db: Database, callback_data: ProductCallback):
    item_id = callback_data.id
    item = await db.get_item_by_id(item_id)

    if not item:
        await callback.answer("Товар не найден")
        return

    name, description, price, photo, cat_id, avail = item
    status_emoji = "✅" if avail == "В наличии" else "⏳"

    caption = (f"<b>{name}</b>\n\n"
               f"{status_emoji} Статус: <b>{avail}</b>\n"
               f"💰 Цена: {price} руб.\n\n"
               f"📝 {description}")

    # 1. ОБЯЗАТЕЛЬНО СНАЧАЛА СОЗДАЕМ КЛАВИАТУРУ
    # Теперь переменная reply_markup существует и доступна во всей функции
    reply_markup = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(text="Добавить в корзину 🛒",
                                    callback_data=ProductCallback(action="add_to_cart", id=item_id).pack())],
        [types.InlineKeyboardButton(text="⬅️ Назад к списку",
                                    callback_data=CategoryCallback(action="view", id=cat_id).pack())]
    ])

    await callback.message.delete()

    # 2. ТЕПЕРЬ ПЫТАЕМСЯ ОТПРАВИТЬ ФОТО
    try:
        # Проверяем фото на корректность
        if photo and len(str(photo)) > 5:
            await callback.message.answer_photo(
                photo=photo,
                caption=caption,
                parse_mode="HTML",
                reply_markup=reply_markup
            )
        else:
            # Если строка слишком короткая — сразу идем в except
            raise ValueError("Слишком короткий ID фото")

    except Exception:
        # Сюда бот попадет, если фото битое.
        # Переменная reply_markup здесь уже известна, поэтому ошибки не будет.
        await callback.message.answer(
            f"🖼 (Фото временно отсутствует)\n\n{caption}",
            parse_mode="HTML",
            reply_markup=reply_markup
        )

    await callback.answer()

# Кнопка быстрого возврата из карточки товара в начало каталога.
@user_router.callback_query(F.data == "back_to_categories")
async def back_to_categories_handler(callback: types.CallbackQuery, db: Database):
    categories = await db.get_main_categories()

    # Удаляем старое сообщение с товаром, чтобы не загромождать чат
    await callback.message.delete()

    await callback.message.answer(
        "Выберите раздел инструментов:",
        reply_markup=kb.category_keyboard(categories)
    )
    await callback.answer()

#Работа с корзиной
# Обработка текстовой кнопки "Корзина".
@user_router.message(F.text == "📦 Корзина")
async def show_cart(message: types.Message, db: Database):
    await render_cart(message, db)

#Вспомогательная функция (движок корзины). Формирует текст состава заказа и обновляет его при изменениях.
async def render_cart(message: types.Message, db: Database, user_id: int = None, edit: bool = False):
    if not user_id:
        user_id = message.from_user.id

    cart_summary = await db.get_cart_summary(user_id)

    if not cart_summary:
        text = "Ваша корзина пуста 🛒"
        if edit:
            await message.edit_text(text)
        else:
            await message.answer(text)
        return

    total = sum(price * qty for name, price, item_id, qty in cart_summary)
    res_text = "<b>🛒 Ваша корзина:</b>\n\n"
    for name, price, item_id, qty in cart_summary:
        res_text += f"▪️ {name} x {qty} = {price * qty}₽\n"

    res_text += f"\n💰 <b>Итого: {total}₽</b>"

    if edit:
        await message.edit_text(res_text, reply_markup=kb.cart_keyboard(cart_summary), parse_mode="HTML")
    else:
        await message.answer(res_text, reply_markup=kb.cart_keyboard(cart_summary), parse_mode="HTML")

# Обработка клика "Добавить в корзину" из карточки товара
@user_router.callback_query(ProductCallback.filter(F.action == "add_to_cart"))
async def add_to_cart_handler(callback: types.CallbackQuery, db: Database, callback_data: ProductCallback):
    item_id = callback_data.id
    user_id = callback.from_user.id

    await db.add_to_cart(user_id, item_id)
    await callback.answer("Товар добавлен в корзину! ✅")

# Увеличение количества товара (+1) прямо в корзине.
@user_router.callback_query(ProductCallback.filter(F.action == "cart_plus"))
async def cart_plus(callback: types.CallbackQuery, db: Database, callback_data: ProductCallback):
    item_id = callback_data.id

    await db.add_to_cart(callback.from_user.id, item_id)
    await render_cart(callback.message, db, user_id=callback.from_user.id, edit=True)
    await callback.answer()

# Уменьшение количества товара (-1).
@user_router.callback_query(ProductCallback.filter(F.action == "cart_minus"))
async def cart_minus(callback: types.CallbackQuery, db: Database, callback_data: ProductCallback):
    item_id = callback_data.id

    await db.remove_from_cart(callback.from_user.id, item_id)
    await render_cart(callback.message, db, user_id=callback.from_user.id, edit=True)
    await callback.answer()

# Полная очистка корзины
@user_router.callback_query(F.data == "clear_cart")
async def clear_cart_handler(callback: types.CallbackQuery, db: Database):
    await db.clear_cart(callback.from_user.id)
    await callback.message.edit_text("Корзина очищена 🗑")
    await callback.answer()

#Оформление заказа (FSM)
# Начало оформления. Запрашивает номер телефона и устанавливает состояние ожидания
@user_router.callback_query(F.data == "checkout")
async def checkout_start(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(OrderState.waiting_for_phone)
    await callback.message.answer("Для оформления заказа отправьте ваш номер телефона, нажав на кнопку ниже:",
                                  reply_markup=kb.phone_kb)
    await callback.answer()

# Финальный этап. Получает телефон, сохраняет заказ в базу данных и уведомляет администратора о новой покупке.
@user_router.message(OrderState.waiting_for_phone, F.contact | F.text)
async def process_checkout(message: types.Message, state: FSMContext, bot: Bot, db: Database):
    if message.text == "Отмена":
        await state.clear()
        await message.answer("Оформление отменено.", reply_markup=kb.main_kb)
        return

    # Получаем телефон (из контакта или текстом)
    phone = message.contact.phone_number if message.contact else message.text
    user_id = message.from_user.id
    username = f"@{message.from_user.username}" if message.from_user.username else "Нет юзернейма"

    # 1. Получаем состав корзины
    cart_items = await db.get_cart(user_id)
    if not cart_items:
        await message.answer("Ваша корзина пуста.")
        return

    total = sum(item[1] for item in cart_items)

    # 2. СОХРАНЯЕМ В БД (Личный кабинет)
    order_id = await db.save_order(
        user_id=user_id,
        full_name=message.from_user.full_name,
        phone=phone,
        total_price=total,
        items=cart_items
    )

    # 3. Формируем сообщение для админа
    order_text = f"🚨 <b>НОВЫЙ ЗАКАЗ №{order_id}</b>\n\n"
    order_text += f"👤 Покупатель: {message.from_user.full_name} ({username})\n"
    order_text += f"📞 Телефон: {phone}\n"
    order_text += f"--- --- ---\n"
    for name, price, _ in cart_items:
        order_text += f"▪️ {name} — {price} руб.\n"
    order_text += f"--- --- ---\n💰 <b>Итого: {total} руб.</b>"

    await bot.send_message(chat_id=ADMIN_ID, text=order_text, parse_mode="HTML")

    # 4. Очищаем корзину и закрываем состояние
    await db.clear_cart(user_id)
    await state.clear()
    await message.answer(f"✅ Заказ №{order_id} оформлен! История доступна в личном кабинете.", reply_markup=kb.main_kb)

#Личный кабинет и история
#Информация о профиле пользователя
@user_router.message(F.text == "👤 Личный кабинет")
@user_router.callback_query(F.data == "personal_cabinet")
async def show_cabinet(event: types.Message | types.CallbackQuery, db: Database):
    user_id = event.from_user.id

    # В реальности тут можно выгрузить доп. инфу о юзере из БД
    text = (f"👤 <b>Личный кабинет</b>\n\n"
            f"🆔 Ваш ID: <code>{user_id}</code>\n"
            f"👤 Имя: {event.from_user.full_name}\n"
            f"--- --- ---\n"
            f"Здесь вы можете просмотреть историю ваших заказов.")

    if isinstance(event, types.Message):
        await event.answer(text, reply_markup=kb.personal_cabinet_kb(), parse_mode="HTML")
    else:
        await event.message.edit_text(text, reply_markup=kb.personal_cabinet_kb(), parse_mode="HTML")

#Выгрузка из базы данных списка всех прошлых заказов пользователя с их текущими статусами.
@user_router.callback_query(F.data == "my_orders")
async def show_history(callback: types.CallbackQuery, db: Database):
    orders = await db.get_user_orders(callback.from_user.id)

    if not orders:
        await callback.message.edit_text("У вас еще нет завершенных заказов.",
                                         reply_markup=kb.back_to_cabinet_kb())
        return

    res_text = "<b>📜 Ваши последние заказы:</b>\n\n"
    for order_id, total, status, date in orders:
        # date обычно приходит строкой из SQLite
        res_text += f"📦 <b>Заказ №{order_id}</b> ({date[:10]})\n"
        res_text += f"Статус: {status}\n"
        res_text += f"Сумма: {total} руб.\n\n"

    await callback.message.edit_text(res_text, reply_markup=kb.back_to_cabinet_kb(), parse_mode="HTML")


# --- ПОИСК ТОВАРОВ ---

# Ловим нажатие на кнопку "Поиск"
@user_router.message(F.text == "🔍 Поиск")
async def start_search(message: types.Message, state: FSMContext):
    await state.set_state(SearchState.waiting_for_query)
    # Используем твою универсальную клавиатуру cancel_kb для выхода из стейта
    await message.answer("Введите название инструмента или ключевое слово (например, 'перфоратор'):",
                         reply_markup=kb.cancel_kb)


# Обрабатываем введенный текст
@user_router.message(SearchState.waiting_for_query)
async def process_search(message: types.Message, state: FSMContext, db: Database):
    if message.text == "Отмена":
        await state.clear()
        await message.answer("Поиск отменен.", reply_markup=kb.main_kb)
        return

    query = message.text
    items = await db.search_items(query)

    if not items:
        await message.answer(
            f"По запросу «<b>{query}</b>» ничего не найдено 😔.\nПопробуйте изменить формулировку.",
            reply_markup=kb.main_kb,
            parse_mode="HTML"
        )
        await state.clear()
        return

    text = f"🔎 Найдено <b>{len(items)}</b> товаров по запросу «<b>{query}</b>»:"

    # Идеальный DRY: просто скармливаем результаты поиска в уже готовую генерацию кнопок
    reply_markup = kb.items_keyboard(items)

    await message.answer(text, reply_markup=reply_markup, parse_mode="HTML")

    # Сбрасываем состояние и возвращаем главное меню вниз
    await state.clear()
    await message.answer("Главное меню:", reply_markup=kb.main_kb)