#main.py

import asyncio
import datetime
import logging
import time
from logging.handlers import RotatingFileHandler

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ErrorEvent
from typing import Any, Awaitable, Callable, Dict
from aiogram import BaseMiddleware
from aiogram.types import Message, CallbackQuery
from config import TOKEN, ADMIN_ID
from db import Database
from handlers.admin_private import admin_router
from handlers.user_private import user_router
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from utils import backup_database

# --- 1. ЛОГИРОВАНИЕ С РОТАЦИЕЙ ---
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Настраиваем формат записей
log_format = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")

# Настраиваем ротацию:
# maxBytes=5*1024*1024 (5 Мегабайт)
# backupCount=5 (хранить 5 старых файлов, итого 25 МБ максимум)
file_handler = RotatingFileHandler(
    "bot_errors.log",
    maxBytes=5*1024*1024,
    backupCount=5,
    encoding='utf-8'
)
file_handler.setFormatter(log_format)

# Добавляем вывод в консоль, чтобы видеть логи в терминале
stream_handler = logging.StreamHandler()
stream_handler.setFormatter(log_format)

# Подключаем обработчики к логгеру
logger.addHandler(file_handler)
logger.addHandler(stream_handler)

db = Database('shop_database.db')



# --- 2. ОБРАБОТЧИК ОШИБОК ---
async def global_error_handler(event: ErrorEvent, bot: Bot):
    logger.error(f"❌ Ошибка: {event.exception}", exc_info=True)
    try:
        await bot.send_message(ADMIN_ID, f"⚠️ Ошибка: <code>{event.exception}</code>", parse_mode="HTML")
    except:
        pass

    if event.update.message:
        await event.update.message.answer("⚠️ Произошла ошибка. Мы уже чиним её!")


# --- 3. СТАРТ И СТОП ---
async def on_startup(bot: Bot):
    await db.connect()  # Здесь ОБЯЗАТЕЛЬНО await
    # Запускаем планировщик задач
    scheduler = AsyncIOScheduler(timezone='Europe/Moscow')

    # Добавляем задачу: каждый день в 03:00 ночи (или выбери удобное время)
    # trigger='cron' позволяет гибко настроить время
    # kwargs={'bot': bot} передает бота в функцию
    scheduler.add_job(backup_database, trigger='cron', hour=3, minute=00, kwargs={'bot': bot})

    # --- ДЛЯ ТЕСТА: раскомментируй строку ниже, чтобы проверить бэкап через 10 секунд после запуска ---
    #scheduler.add_job(backup_database, trigger='date', run_date=datetime.datetime.now() + datetime.timedelta(seconds=10), kwargs={'bot': bot})

    scheduler.start()
    logger.info("🚀 Бот запущен, база подключена")


async def on_shutdown(bot: Bot):
    await db.close()
    logger.info("🛑 Бот остановлен")

class ThrottlingMiddleware(BaseMiddleware):
    def __init__(self, slow_mode_delay: float = 0.5):
        self.delay = slow_mode_delay
        self.last_from_user = {}

    async def __call__(
        self,
        handler: Callable[[Message | CallbackQuery, Dict[str, Any]], Awaitable[Any]],
        event: Message | CallbackQuery,
        data: Dict[str, Any]
    ) -> Any:
        user_id = event.from_user.id
        current_time = time.time()

        # Проверяем, когда пользователь писал в последний раз
        if user_id in self.last_from_user:
            last_time = self.last_from_user[user_id]
            if current_time - last_time < self.delay:
                # Если нажал слишком быстро — игнорируем запрос
                return

        self.last_from_user[user_id] = current_time
        return await handler(event, data)

async def main():
    bot = Bot(token=TOKEN)
    dp = Dispatcher(storage=MemoryStorage())
    dp.message.middleware(ThrottlingMiddleware(slow_mode_delay=0.6))
    dp.callback_query.middleware(ThrottlingMiddleware(slow_mode_delay=0.4))

    # Передаем БД в хэндлеры
    dp.workflow_data.update({'db': db})

    # Подключаем роутеры
    dp.include_router(admin_router)
    dp.include_router(user_router)

    # Регистрация событий
    dp.errors.register(global_error_handler)
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass