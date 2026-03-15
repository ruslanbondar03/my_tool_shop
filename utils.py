# utils.py

import shutil
import os
import datetime
import logging
import sqlite3
import pandas as pd  # Подключаем Pandas для работы с Excel
from aiogram import Bot
from aiogram.types import FSInputFile
from config import ADMIN_ID


async def backup_database(bot: Bot):
    """
    1. Копирует файл .db
    2. Создает .xlsx отчет
    3. Отправляет оба файла админу
    """
    db_file = "shop_database.db"
    backup_dir = "backups"

    # Проверяем наличие базы
    if not os.path.exists(db_file):
        logging.warning("⚠️ Файл базы данных не найден, бэкап отменен.")
        return

    os.makedirs(backup_dir, exist_ok=True)

    # Формируем временную метку
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M")

    # Имена файлов
    backup_db_name = f"{backup_dir}/shop_database_{timestamp}.db"
    backup_xlsx_name = f"{backup_dir}/shop_report_{timestamp}.xlsx"

    try:
        # --- ЭТАП 1: Копирование .db файла ---
        shutil.copy2(db_file, backup_db_name)

        # --- ЭТАП 2: Генерация Excel файла ---
        # Подключаемся через стандартный sqlite3 (pandas любит синхронные подключения)
        conn = sqlite3.connect(db_file)

        # Используем ExcelWriter для записи нескольких листов в один файл
        with pd.ExcelWriter(backup_xlsx_name, engine='openpyxl') as writer:

            # 1. Выгружаем пользователей
            try:
                df_users = pd.read_sql("SELECT * FROM users", conn)
                df_users.to_excel(writer, sheet_name='Users', index=False)
            except Exception as e:
                logging.warning(f"Ошибка выгрузки Users: {e}")

            # 2. Выгружаем товары
            try:
                df_items = pd.read_sql("SELECT * FROM items", conn)
                df_items.to_excel(writer, sheet_name='Products', index=False)
            except Exception as e:
                logging.warning(f"Ошибка выгрузки Items: {e}")

            # 3. Выгружаем категории
            try:
                df_cats = pd.read_sql("SELECT * FROM categories", conn)
                df_cats.to_excel(writer, sheet_name='Categories', index=False)
            except Exception as e:
                logging.warning(f"Ошибка выгрузки Categories: {e}")

            # 4. Выгружаем корзины (кто что хочет купить прямо сейчас)
            try:
                query_cart = '''
                    SELECT cart.id, users.username, items.name as product, items.price 
                    FROM cart 
                    JOIN users ON cart.user_id = users.user_id
                    JOIN items ON cart.item_id = items.item_id
                '''
                df_cart = pd.read_sql(query_cart, conn)
                df_cart.to_excel(writer, sheet_name='Active_Carts', index=False)
            except Exception as e:
                logging.warning(f"Ошибка выгрузки Cart: {e}")

        conn.close()

        # --- ЭТАП 3: Отправка файлов админу ---

        # Отправляем .db
        await bot.send_document(
            chat_id=ADMIN_ID,
            document=FSInputFile(backup_db_name),
            caption=f"🗄 <b>Технический бэкап базы</b>\n📅 {timestamp}",
            parse_mode="HTML"
        )

        # Отправляем .xlsx
        await bot.send_document(
            chat_id=ADMIN_ID,
            document=FSInputFile(backup_xlsx_name),
            caption=f"📊 <b>Excel отчет магазина</b>\n📅 {timestamp}",
            parse_mode="HTML"
        )

        logging.info(f"✅ Бэкап (DB + Excel) успешно отправлен.")

        # Очистка старых файлов (оставляем 14 последних, т.к. теперь файлов в 2 раза больше)
        files = sorted(os.listdir(backup_dir), key=lambda x: os.path.getctime(os.path.join(backup_dir, x)))
        while len(files) > 14:
            file_to_remove = files.pop(0)
            os.remove(os.path.join(backup_dir, file_to_remove))

    except Exception as e:
        logging.error(f"❌ Ошибка при создании бэкапа: {e}", exc_info=True)
        try:
            await bot.send_message(ADMIN_ID, f"⚠️ Сбой бэкапа: {e}")
        except:
            pass