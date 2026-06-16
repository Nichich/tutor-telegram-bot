# bot/keyboards/student_kb.py
"""
Inline-клавиатуры для ученика: главное меню, выбор предмета, формата,
даты, времени и подтверждение записи.

Формат callback_data строится по схеме '<префикс>:<значение>',
чтобы хэндлеры могли легко фильтровать нажатия.
"""

from __future__ import annotations

import datetime as dt

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from ..config import config
from ..utils import format_date_short

# Префиксы callback_data
CB_MENU = "menu"        # действия главного меню
CB_SUBJECT = "subj"     # выбор предмета
CB_FORMAT = "fmt"       # выбор формата
CB_DATE = "date"        # выбор даты
CB_TIME = "time"        # выбор времени
CB_CONFIRM = "confirm"  # подтверждение / отмена записи
CB_CANCEL_LESSON = "cancellesson"  # отмена конкретного занятия


def main_menu_kb() -> InlineKeyboardMarkup:
    """Главное меню ученика."""
    builder = InlineKeyboardBuilder()
    builder.button(text="📝 Записаться на занятие", callback_data=f"{CB_MENU}:book")
    builder.button(text="📋 Мои занятия", callback_data=f"{CB_MENU}:my")
    builder.button(text="🕓 История", callback_data=f"{CB_MENU}:history")
    builder.button(text="❓ Помощь", callback_data=f"{CB_MENU}:help")
    builder.adjust(1)
    return builder.as_markup()


def subjects_kb() -> InlineKeyboardMarkup:
    """Клавиатура выбора предмета с указанием цены."""
    builder = InlineKeyboardBuilder()
    for code, subject in config.subjects.items():
        price = config.price_for(code)
        builder.button(
            text=f"{subject.title} — {price} ₽",
            callback_data=f"{CB_SUBJECT}:{code}",
        )
    builder.button(text="« Отмена", callback_data=f"{CB_MENU}:home")
    builder.adjust(1)
    return builder.as_markup()


def formats_kb() -> InlineKeyboardMarkup:
    """Клавиатура выбора формата занятия."""
    builder = InlineKeyboardBuilder()
    for code, title in config.formats.items():
        builder.button(text=title, callback_data=f"{CB_FORMAT}:{code}")
    builder.button(text="« Назад", callback_data=f"{CB_MENU}:book")
    builder.adjust(1)
    return builder.as_markup()


def dates_kb(dates: list[dt.date]) -> InlineKeyboardMarkup:
    """Клавиатура выбора даты (по 2 кнопки в ряд)."""
    builder = InlineKeyboardBuilder()
    for date in dates:
        builder.button(
            text=format_date_short(date),
            callback_data=f"{CB_DATE}:{date.isoformat()}",
        )
    builder.adjust(2)
    # Отдельным рядом — кнопка назад
    builder.row(
        InlineKeyboardButton(text="« Назад", callback_data=f"{CB_MENU}:book")
    )
    return builder.as_markup()


def times_kb(slots: list[tuple[str, bool]], date_iso: str) -> InlineKeyboardMarkup:
    """
    Клавиатура выбора времени.

    slots: список (время, свободно?). Занятые слоты показываем
    перечёркнутыми и некликабельными (callback ведёт на 'занято').
    """
    builder = InlineKeyboardBuilder()
    for slot, is_free in slots:
        if is_free:
            builder.button(text=f"🟢 {slot}", callback_data=f"{CB_TIME}:{slot}")
        else:
            # Занятый слот: нажатие даёт всплывающее уведомление
            builder.button(text=f"🔴 {slot}", callback_data=f"{CB_TIME}:busy")
    builder.adjust(3)
    builder.row(
        InlineKeyboardButton(text="« К выбору даты", callback_data=f"{CB_MENU}:dates")
    )
    return builder.as_markup()


def confirm_kb() -> InlineKeyboardMarkup:
    """Клавиатура подтверждения записи."""
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Подтвердить", callback_data=f"{CB_CONFIRM}:yes")
    builder.button(text="❌ Отменить", callback_data=f"{CB_CONFIRM}:no")
    builder.adjust(2)
    return builder.as_markup()


def my_lessons_kb(lessons: list) -> InlineKeyboardMarkup:
    """
    Клавиатура со списком предстоящих занятий — каждая кнопка позволяет
    отменить соответствующее занятие.
    """
    builder = InlineKeyboardBuilder()
    for lesson in lessons:
        builder.button(
            text=f"❌ Отменить {lesson.date} {lesson.time}",
            callback_data=f"{CB_CANCEL_LESSON}:{lesson.id}",
        )
    builder.button(text="« В меню", callback_data=f"{CB_MENU}:home")
    builder.adjust(1)
    return builder.as_markup()


def back_home_kb() -> InlineKeyboardMarkup:
    """Простая клавиатура с кнопкой возврата в меню."""
    builder = InlineKeyboardBuilder()
    builder.button(text="« В меню", callback_data=f"{CB_MENU}:home")
    return builder.as_markup()
