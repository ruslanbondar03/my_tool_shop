#keyboards.py
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram import types
from aiogram.filters.callback_data import CallbackData

# Создаем саму фабрику
# Логика категорий (просмотр, удаление, добавление).
class CategoryCallback(CallbackData, prefix="cat"):
    action: str  # view, manage, delete, edit, add_item, add_sub
    id: int

# Логика товаров (инфо, правка, корзина).
class ProductCallback(CallbackData, prefix="prod"):
    action: str  # info, edit_field, set_avail, delete, buy, add, sub, remove
    id: int
    value: str = "none" # Для передачи доп. данных (например, статус или имя поля)

# Управление заказами
class OrderCallback(CallbackData, prefix="order"):
    action: str  # view, set_status
    id: int
    status: str = "none"

# Быстрая смена наличия
class AvailCallback(CallbackData, prefix="setavail"):
    item_id: int
    status_flag: int

# Выбор статуса при создании товара
class AddAvailCallback(CallbackData, prefix="addavail"):
    status: str

# Главное меню обычного пользователя
main_kb = ReplyKeyboardMarkup(keyboard=[
    [KeyboardButton(text="🛒 Каталог"), KeyboardButton(text="🔍 Поиск")],
    [KeyboardButton(text="📦 Корзина"), KeyboardButton(text="👤 Личный кабинет")],
    [KeyboardButton(text="❓ Помощь")]
], resize_keyboard=True)

# Главная панель администратора
admin_kb = ReplyKeyboardMarkup(keyboard=[
    [KeyboardButton(text="➕ Добавить товар"), KeyboardButton(text="📂 Добавить категорию")],
    [KeyboardButton(text="📊 Управление товарами"), KeyboardButton(text="📁 Управление категориями")], # Новая кнопка
    [KeyboardButton(text="📢 Рассылка"), KeyboardButton(text="📦 Управление заказами")],
    [KeyboardButton(text="📥 Импорт из Excel")]
], resize_keyboard=True)

# Универсальная кнопка «Отмена» для выхода из состояний (FSM).
cancel_kb = ReplyKeyboardMarkup(keyboard=[
    [KeyboardButton(text="Отмена")]
], resize_keyboard=True)

#Запрос номера телефона при оформлении
phone_kb = ReplyKeyboardMarkup(keyboard=[
    [KeyboardButton(text="📱 Отправить номер телефона", request_contact=True)],
    [KeyboardButton(text="Отмена")]
], resize_keyboard=True)


#Блок Пользовательских Inline-клавиатур
#Интерфейс для покупателя.
# Отображение списка категорий для пользователя
def category_keyboard(categories, parent_id=None, is_admin=False):
    builder = InlineKeyboardBuilder()

    for cat_id, name in categories:
        builder.row(types.InlineKeyboardButton(
            text=name,
            callback_data=CategoryCallback(action="view", id=cat_id).pack())
        )

    if parent_id:
        # Если мы внутри подкатегории — возвращаемся в корень каталога
        builder.row(types.InlineKeyboardButton(text="⬅️ Назад", callback_data=CategoryCallback(action="view", id=0).pack()))
    else:
        # Если мы в корне каталога и это админ — можно добавить кнопку возврата в админку
        if is_admin:
            builder.row(types.InlineKeyboardButton(text="⬅️ В админ-панель", callback_data="admin_panel"))

    builder.adjust(1) # Делаем кнопки в один столбец для красоты
    return builder.as_markup()

#Список товаров в категории (с кнопкой «Инфо»).
def items_keyboard(items):
    builder = InlineKeyboardBuilder()

    for item_id, name, description, price, photo, availability in items: # Добавили avail
        # Формат: Название — Статус
        status_icon = "🟢" if availability == "В наличии" else "🟡"
        builder.add(InlineKeyboardButton(
            text=f"{name} — {status_icon} {availability}",
            callback_data=ProductCallback(action="info", id=item_id).pack())
        )
    builder.adjust(1)
    builder.row(InlineKeyboardButton(text="⬅️ Назад", callback_data=CategoryCallback(action="view", id=0).pack()))
    return builder.as_markup()

#Управление корзиной (изменение количества, оформление).
def cart_keyboard(cart_summary):
    builder = InlineKeyboardBuilder()

    for name, price, item_id, qty in cart_summary:
        # Первая строка: кнопки управления количеством
        builder.row(
            InlineKeyboardButton(text="➖", callback_data=ProductCallback(action="cart_minus", id=item_id).pack()),
            InlineKeyboardButton(text=f"{name} ({qty} шт.)",callback_data=ProductCallback(action="info", id=item_id).pack()),
            InlineKeyboardButton(text="➕", callback_data=ProductCallback(action="cart_plus", id=item_id).pack())
        )

    # Кнопки действия внизу
    builder.row(InlineKeyboardButton(text="✅ Оформить заказ", callback_data="checkout"))
    builder.row(
        InlineKeyboardButton(text="🗑 Очистить", callback_data="clear_cart"),
        InlineKeyboardButton(text="⬅️ В каталог", callback_data="back_to_categories")
    )

    return builder.as_markup()

#Меню личного кабинета
def personal_cabinet_kb():
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="📜 Мои заказы", callback_data="my_orders"))
    builder.row(InlineKeyboardButton(text="⬅️ На главную", callback_data="back_to_main"))
    return builder.as_markup()

#Кнопка быстрого возврата в кабинет
def back_to_cabinet_kb():
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⬅️ В личный кабинет", callback_data="personal_cabinet"))
    return builder.as_markup()

#Блок Административных Inline-клавиатур (Управление контентом)
#Интерфейс для управления каталогом.
#Навигация админа по папкам категорий
def admin_navigation_keyboard(categories, parent_id=None):
    builder = InlineKeyboardBuilder()

    # Генерируем кнопки категорий
    for cat_id, name in categories:
        builder.row(types.InlineKeyboardButton(
            text=f"📂 {name}",
            callback_data=CategoryCallback(action="admin_view", id=cat_id).pack()
        ))
    if parent_id:
        builder.row(types.InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_catalog_root"))
    else:
        builder.row(types.InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_features"))
    builder.adjust(2) # Кнопки в 2 столбца
    return builder.as_markup()

#Управление конкретным уровнем категорий (+ добавление подкатегорий).
def admin_category_keyboard(categories, parent_id=None):
    builder = InlineKeyboardBuilder()

    for cat_id, name in categories:
        builder.add(types.InlineKeyboardButton(
            text=name,
            callback_data=CategoryCallback(action="admin_view", id=cat_id).pack()
        ))

    builder.adjust(2)

    # Кнопка для добавления подкатегории именно в этот уровень
    safe_parent_id = parent_id if parent_id else 0
    builder.row(types.InlineKeyboardButton(
        text="➕ Добавить подкатегорию сюда",
        callback_data=CategoryCallback(action="add_subcat_to", id=safe_parent_id).pack()
    ))

    builder.row(types.InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_manage_items"))
    return builder.as_markup()

#Кнопки для пустой категории (чтобы добавить в неё что-то).
def admin_empty_category_kb(category_id):
    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(
        text="➕ Добавить товар сюда",
        callback_data=CategoryCallback(action="add_item", id=category_id).pack())
    )
    builder.row(types.InlineKeyboardButton(
        text="➕ Добавить подкатегорию",
        callback_data=CategoryCallback(action="add_sub", id=category_id).pack())
    )
    builder.row(types.InlineKeyboardButton(text="⬅️ Назад", callback_data=CategoryCallback(action="view", id=0).pack()))
    return builder.as_markup()

#Кнопки редактирования категории (переименовать/удалить).
def edit_category_keyboard(category_id):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="✏️ Переименовать", callback_data=CategoryCallback(action="rename", id=int(category_id)).pack()))
    builder.row(InlineKeyboardButton(text="🗑 Удалить категорию", callback_data=CategoryCallback(action="delete", id=int(category_id)).pack()))
    builder.row(InlineKeyboardButton(text="⬅️ Назад", callback_data="📁 Управление категориями"))
    return builder.as_markup()

#Список товаров для админа (с кнопкой «Добавить товар»).
def admin_items_keyboard(items, category_id):
    builder = InlineKeyboardBuilder()

    for item in items:
        # item[0] - id, item[1] - name, item[3] - price
        builder.row(types.InlineKeyboardButton(
            text=f"📦 {item[1]} ({item[3]}₽)",
            # ВАЖНО: action должен быть "admin_edit", чтобы не улететь к юзеру
            callback_data=ProductCallback(action="admin_edit", id=item[0]).pack()
        ))

    builder.row(types.InlineKeyboardButton(
        text="➕ Добавить товар сюда",
        callback_data=CategoryCallback(action="add_item", id=category_id).pack()
    ))
    builder.row(types.InlineKeyboardButton(text="⬅️ Назад", callback_data="admin_catalog_root"))
    builder.adjust(1)
    return builder.as_markup()

#Альтернативный плоский список товаров для правки
def admin_items_list_keyboard(items):
    builder = InlineKeyboardBuilder()
    for item_id, name, description, price, photo, availability in items:
        builder.add(InlineKeyboardButton(
            text=f"⚙️ {name} ({availability})",
            callback_data=ProductCallback(action="admin_edit", id=item_id).pack()
        ))
    builder.adjust(1)
    builder.row(InlineKeyboardButton(text="⬅️ Назад к категориям", callback_data="admin_manage_items"))
    return builder.as_markup()

#Главная карточка правки товара (цена, описание, фото, удаление).
def edit_item_keyboard(item_id):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="💰 Изменить цену", callback_data=ProductCallback(action="edit_field", id=item_id, value="price").pack()))
    builder.row(InlineKeyboardButton(text="📝 Изменить описание", callback_data=ProductCallback(action="edit_field", id=item_id, value="description").pack()))
    builder.row(InlineKeyboardButton(text="🖼 Изменить фото",callback_data=ProductCallback(action="edit_field", id=item_id, value="photo").pack()))
    builder.row(InlineKeyboardButton(text="📦 Изменить наличие", callback_data=ProductCallback(action="edit_avail", id=item_id).pack()))
    builder.row(InlineKeyboardButton(text="🗑 УДАЛИТЬ ТОВАР",callback_data=ProductCallback(action="admin_delete", id=item_id).pack()))

    builder.row(InlineKeyboardButton(text="⬅️ Назад к списку", callback_data="admin_manage_items"))
    return builder.as_markup()

#Список товаров с кнопками быстрого удаления.
def delete_item_keyboard(items):
    builder = InlineKeyboardBuilder()
    for item_id, name, price in items:
        builder.add(InlineKeyboardButton(
            text=f"❌ {name}",
            callback_data=ProductCallback(action="delete", id=item_id).pack()
        ))
    builder.adjust(1) # Делаем кнопки в столбик
    return builder.as_markup()

#Выбор статуса наличия (используется при создании/правке)
def availability_kb():
    builder = InlineKeyboardBuilder()
    builder.add(InlineKeyboardButton(text="✅ В наличии", callback_data=AddAvailCallback(status="В наличии").pack()))
    builder.add(InlineKeyboardButton(text="⏳ Под заказ", callback_data=AddAvailCallback(status="Под заказ").pack()))
    return builder.as_markup()


#Блок Управления заказами (Для админа)
#Работа с продажами.
#Выбор между активными заказами и историей
def admin_orders_main_kb():
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔥 Активные заказы", callback_data="orders_active"))
    builder.row(InlineKeyboardButton(text="📜 История заказов", callback_data="orders_history"))
    builder.row(InlineKeyboardButton(text="⬅️ В админку", callback_data="admin_panel"))
    return builder.as_markup()

#Список конкретных заказов для выбора
def admin_orders_kb(orders, back_to="admin_manage_orders"):
    builder = InlineKeyboardBuilder()
    for order_id, user_id, total, status, date in orders:
        builder.row(InlineKeyboardButton(
            text=f"№{order_id} | {total}₽ | {status}",
            callback_data=OrderCallback(action="view", id=order_id).pack()
        ))
    builder.row(InlineKeyboardButton(text="⬅️ Назад", callback_data=back_to))
    return builder.as_markup()

#Кнопки для смены статуса заказа (В пути/Выполнен).
def order_status_kb(order_id):
    builder = InlineKeyboardBuilder()
    # Статусы, которые мы можем назначить
    statuses = ["В пути 🚚", "Выполнен ✅", "Отменен ❌"]
    for s in statuses:
        builder.row(InlineKeyboardButton(text=s,callback_data=OrderCallback(action="set_status", id=int(order_id), status=s).pack()))

    builder.row(InlineKeyboardButton(text="⬅️ К списку заказов", callback_data="admin_manage_orders"))
    return builder.as_markup()





