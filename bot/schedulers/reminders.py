# bot/schedulers/reminders.py
"""
Планировщик напоминаний на APScheduler.

Каждую минуту проверяет активные занятия и отправляет ученику:
- напоминание за 24 часа до занятия;
- напоминание за 1 час до занятия.

Чтобы не дублировать сообщения, факт отправки фиксируется в БД
(поля reminder_24_sent / reminder_1_sent).
"""

from __future__ import annotations

import datetime as dt
import logging

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from ..config import config
from ..database import (
    get_all_active_lessons,
    mark_reminder_sent,
)
from ..utils import end_time, format_date_human

logger = logging.getLogger(__name__)


async def _check_and_send_reminders(bot: Bot) -> None:
    """Основная задача планировщика — проверка и рассылка напоминаний."""
    now = dt.datetime.now()
    lessons = await get_all_active_lessons()

    for lesson in lessons:
        start = lesson.start_dt
        # Сколько осталось до начала занятия
        delta = start - now
        if delta.total_seconds() <= 0:
            continue  # занятие уже началось/прошло — напоминать не нужно

        hours_left = delta.total_seconds() / 3600
        date_obj = dt.date.fromisoformat(lesson.date)
        subject = config.subjects[lesson.subject].title

        # --- Напоминание за 24 часа ---
        # Окно: занятие наступит в пределах ближайших 24 часов.
        if not lesson.reminder_24_sent and hours_left <= 24:
            text = (
                "🔔 <b>Напоминание о занятии завтра</b>\n\n"
                f"📚 {subject}\n"
                f"📅 {format_date_human(date_obj)}\n"
                f"🕐 {lesson.time}–{end_time(lesson.time)}\n\n"
                f"До встречи! — {config.tutor_name}"
            )
            await _safe_send(bot, lesson.user_id, text)
            await mark_reminder_sent(lesson.id, "24")

        # --- Напоминание за 1 час ---
        if not lesson.reminder_1_sent and hours_left <= 1:
            text = (
                "🔔 <b>Занятие совсем скоро!</b>\n\n"
                f"📚 {subject}\n"
                f"🕐 Начало в {lesson.time} "
                f"(через {int(delta.total_seconds() // 60)} мин.)\n\n"
                "Не забудьте подготовиться 😉"
            )
            await _safe_send(bot, lesson.user_id, text)
            await mark_reminder_sent(lesson.id, "1")


async def _safe_send(bot: Bot, chat_id: int, text: str) -> None:
    """Отправка сообщения с защитой от исключений (например, бот заблокирован)."""
    try:
        await bot.send_message(chat_id, text)
    except Exception as exc:  # noqa: BLE001 — логируем любые ошибки доставки
        logger.warning("Не удалось отправить напоминание %s: %s", chat_id, exc)


def setup_scheduler(bot: Bot) -> AsyncIOScheduler:
    """
    Создаёт и запускает планировщик.
    Возвращает объект планировщика, чтобы его можно было корректно остановить.
    """
    scheduler = AsyncIOScheduler(timezone=config.timezone)
    # Проверяем напоминания раз в минуту.
    scheduler.add_job(
        _check_and_send_reminders,
        trigger="interval",
        minutes=1,
        args=(bot,),
        id="reminders",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Планировщик напоминаний запущен.")
    return scheduler
