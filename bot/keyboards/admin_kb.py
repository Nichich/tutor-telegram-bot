# bot/keyboards/admin_kb.py
"""
Inline-клавиатуры для репетитора (администратора):
главное админ-меню, выбор периода расписания, блокировка слотов.
"""

from __future__ import annotations

import datetime as dt

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from ..utils import all_slots, format_date_short

# Префиксы callback_data для админских кнопок
CB_ADMIN = "admin"          # действия админ-меню
CB_BLOCK_DATE = "blkdate"   # выбор даты для блокировки
CB_BLOCK_TIME = "blktime"   # выбор времени для блокировки
CB_UNBLOCK = "unblk"        # снятие блокировки


def admin_menu_kb() -> InlineKeyboardMarkup:
    """Главное меню администратора."""
    builder = InlineKeyboardBuilder()
    builder.button(text="📅 Расписание на сегодня", callback_data=f"{CB_ADMIN}:today")
    builder.button(text="📆 Расписание на завтра", callback_data=f"{CB_ADMIN}:tomorrow")
    builder.button(text="🗓 Расписание на неделю", callback_data=f"{CB_ADMIN}:week")
    builder.button(text="👥 Список учеников", callback_data=f"{CB_ADMIN}:students")
    builder.button(text="🚫 Заблокировать время", callback_data=f"{CB_ADMIN}:block")
    builder.adjust(1)
    return builder.as_markup()


def admin_back_kb() -> InlineKeyboardMarkup:
    """Кнопка возврата в админ-меню."""
    builder = InlineKeyboardBuilder()
    builder.button(text="« В админ-меню", callback_data=f"{CB_ADMIN}:home")
    return builder.as_markup()


def block_dates_kb(dates: list[dt.date]) -> InlineKeyboardMarkup:
    """Выбор даты для блокировки времени."""
    builder = InlineKeyboardBuilder()
    for date in dates:
        builder.button(
            text=format_date_short(date),
            callback_data=f"{CB_BLOCK_DATE}:{date.isoformat()}",
        )
    builder.adjust(2)
    builder.row(
        InlineKeyboardButton(text="« В админ-меню", callback_data=f"{CB_ADMIN}:home")
    )
    return builder.as_markup()


def block_times_kb(date_iso: str, taken: set[str], blocked: set[str]) -> InlineKeyboardMarkup:
    """
    Выбор времени для блокировки/разблокировки на выбранную дату.

    - 🔒 — уже заблокировано репетитором (нажатие снимет блокировку);
    - ⛔ — занято учеником (заблокировать нельзя);
    - 🟢 — свободно (нажатие заблокирует).
    """
    builder = InlineKeyboardBuilder()
    for slot in all_slots():
        if slot in blocked:
            builder.button(
                text=f"🔒 {slot}",
                callback_data=f"{CB_UNBLOCK}:{date_iso}:{slot}",
            )
        elif slot in taken:
            builder.button(text=f"⛔ {slot}", callback_data=f"{CB_BLOCK_TIME}:busy")
        else:
            builder.button(
                text=f"🟢 {slot}",
                callback_data=f"{CB_BLOCK_TIME}:{date_iso}:{slot}",
            )
    builder.adjust(3)
    builder.row(
        InlineKeyboardButton(text="« К выбору даты", callback_data=f"{CB_ADMIN}:block")
    )
    return builder.as_markup()
