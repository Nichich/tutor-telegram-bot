# bot/utils.py
"""
Вспомогательные функции: генерация доступных дат и слотов,
форматирование карточек занятий для вывода пользователю.
"""

from __future__ import annotations

import datetime as dt

from .config import config
from .database import Lesson

# Русские названия дней недели и месяцев для красивого вывода
WEEKDAYS_RU = [
    "понедельник", "вторник", "среда", "четверг",
    "пятница", "суббота", "воскресенье",
]
MONTHS_RU = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]


def available_dates() -> list[dt.date]:
    """
    Список ближайших дат, доступных для записи: на config.booking_days_ahead
    дней вперёд, начиная с сегодняшнего дня, исключая воскресенья.
    """
    today = dt.date.today()
    dates: list[dt.date] = []
    for offset in range(config.booking_days_ahead):
        day = today + dt.timedelta(days=offset)
        if day.weekday() == 6:  # 6 — воскресенье
            continue
        dates.append(day)
    return dates


def all_slots() -> list[str]:
    """
    Все возможные времена начала занятия в течение рабочего дня
    (с config.work_start до config.work_end включительно, шаг slot_step_min).
    Возвращает список строк 'HH:MM'.
    """
    slots: list[str] = []
    current = dt.datetime.combine(dt.date.today(), config.work_start)
    end = dt.datetime.combine(dt.date.today(), config.work_end)
    step = dt.timedelta(minutes=config.slot_step_min)
    while current <= end:
        slots.append(current.strftime("%H:%M"))
        current += step
    return slots


def available_slots_for_date(date: dt.date, taken: set[str]) -> list[tuple[str, bool]]:
    """
    Для указанной даты возвращает список (время, свободно?).

    Учитывает:
    - уже занятые/заблокированные слоты (taken);
    - для сегодняшнего дня — слоты, которые ещё не наступили.
    """
    now = dt.datetime.now()
    result: list[tuple[str, bool]] = []
    for slot in all_slots():
        slot_dt = dt.datetime.strptime(
            f"{date.isoformat()} {slot}", "%Y-%m-%d %H:%M"
        )
        # Прошедшее время сегодня считаем недоступным
        is_past = slot_dt <= now
        is_free = (slot not in taken) and not is_past
        result.append((slot, is_free))
    return result


def format_date_human(date: dt.date) -> str:
    """Форматирует дату как 'понедельник, 17 июня'."""
    return f"{WEEKDAYS_RU[date.weekday()]}, {date.day} {MONTHS_RU[date.month - 1]}"


def format_date_short(date: dt.date) -> str:
    """Короткий формат для кнопок: 'Пн 17.06'."""
    short_wd = WEEKDAYS_RU[date.weekday()][:2].capitalize()
    return f"{short_wd} {date.strftime('%d.%m')}"


def end_time(time_str: str) -> str:
    """По времени начала возвращает время окончания занятия 'HH:MM'."""
    start = dt.datetime.strptime(time_str, "%H:%M")
    finish = start + dt.timedelta(minutes=config.lesson_duration_min)
    return finish.strftime("%H:%M")


def lesson_card(lesson: Lesson) -> str:
    """
    Текстовая карточка занятия для вывода ученику.
    """
    subject = config.subjects[lesson.subject].title
    fmt = config.formats[lesson.fmt]
    date_obj = dt.date.fromisoformat(lesson.date)
    return (
        f"📚 <b>Предмет:</b> {subject}\n"
        f"💻 <b>Формат:</b> {fmt}\n"
        f"📅 <b>Дата:</b> {format_date_human(date_obj)}\n"
        f"🕐 <b>Время:</b> {lesson.time}–{end_time(lesson.time)}\n"
        f"💰 <b>Стоимость:</b> {lesson.price} ₽"
    )


def lesson_line_for_admin(lesson: Lesson) -> str:
    """Строка занятия для админского расписания."""
    subject = config.subjects[lesson.subject].title
    fmt = "💻" if lesson.fmt == "online" else "🏠"
    username = f"@{lesson.username}" if lesson.username else f"id{lesson.user_id}"
    return (
        f"🕐 {lesson.time}–{end_time(lesson.time)} {fmt} "
        f"<b>{subject}</b> — {lesson.full_name} ({username})"
    )
