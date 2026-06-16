# bot/main.py
"""
Точка входа в приложение.

Инициализирует бота и диспетчер, подключает роутеры, создаёт схему БД,
запускает планировщик напоминаний и стартует long-polling.

Запуск из корня проекта:
    python -m bot.main
"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from .config import config
from .database import init_db
from .handlers import admin, student
from .schedulers.reminders import setup_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


async def _set_commands(bot: Bot) -> None:
    """Регистрирует команды бота, видимые в меню Telegram."""
    commands = [
        BotCommand(command="start", description="Главное меню"),
        BotCommand(command="my_lessons", description="Мои занятия"),
        BotCommand(command="history", description="История занятий"),
        BotCommand(command="cancel", description="Отменить занятие"),
    ]
    await bot.set_my_commands(commands)


async def main() -> None:
    # Проверяем, что токен задан
    if config.bot_token in ("", "[ВСТАВЬ_ТОКЕН_СЮДА]"):
        raise RuntimeError(
            "Не задан токен бота. Укажите BOT_TOKEN в файле .env "
            "(см. .env.example)."
        )

    # Создаём базу данных, если её ещё нет
    await init_db()

    # HTML по умолчанию для всех сообщений
    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    # Храним состояния FSM в памяти (для продакшена можно заменить на Redis)
    dp = Dispatcher(storage=MemoryStorage())

    # ВАЖНО: админский роутер подключаем первым, чтобы его фильтр доступа
    # перехватывал команды (/admin) до общих хэндлеров.
    dp.include_router(admin.router)
    dp.include_router(student.router)

    # Команды в меню Telegram
    await _set_commands(bot)

    # Запускаем планировщик напоминаний
    scheduler = setup_scheduler(bot)

    logger.info("Бот запущен. Репетитор: %s", config.tutor_name)
    try:
        # Сбрасываем накопившиеся апдейты и стартуем поллинг
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown(wait=False)
        await bot.session.close()
        logger.info("Бот остановлен.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Завершение работы по сигналу пользователя.")
