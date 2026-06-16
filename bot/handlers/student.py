# bot/handlers/student.py
"""
Хэндлеры для ученика: запись на занятие (через FSM), просмотр своих
занятий, история, отмена записи.

Весь процесс записи построен на inline-кнопках и машине состояний (FSM):
предмет → формат → дата → время → подтверждение.
"""

from __future__ import annotations

import datetime as dt
import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from ..config import config
from ..database import (
    cancel_lesson,
    create_lesson,
    get_lesson,
    get_past_lessons,
    get_upcoming_lessons,
    taken_times_for_date,
)
from ..keyboards.student_kb import (
    CB_CANCEL_LESSON,
    CB_CONFIRM,
    CB_DATE,
    CB_FORMAT,
    CB_MENU,
    CB_SUBJECT,
    CB_TIME,
    back_home_kb,
    confirm_kb,
    dates_kb,
    formats_kb,
    main_menu_kb,
    my_lessons_kb,
    subjects_kb,
    times_kb,
)
from ..utils import (
    available_dates,
    available_slots_for_date,
    end_time,
    format_date_human,
    lesson_card,
)

logger = logging.getLogger(__name__)

# Роутер ученика. Подключается в main.py.
router = Router(name="student")


# ---------------------------------------------------------------------------
# Состояния процесса записи (FSM)
# ---------------------------------------------------------------------------
class Booking(StatesGroup):
    subject = State()   # ждём выбор предмета
    fmt = State()       # ждём выбор формата
    date = State()      # ждём выбор даты
    time = State()      # ждём выбор времени
    confirm = State()   # ждём подтверждения


# ---------------------------------------------------------------------------
# Текст приветствия
# ---------------------------------------------------------------------------
def _greeting(name: str) -> str:
    return (
        f"👋 Здравствуйте, {name}!\n\n"
        f"Это бот для записи на занятия к репетитору "
        f"<b>{config.tutor_name}</b>.\n\n"
        "Здесь вы можете записаться на удобное время, "
        "посмотреть свои занятия и историю.\n\n"
        "Выберите действие 👇"
    )


# ---------------------------------------------------------------------------
# /start и возврат в главное меню
# ---------------------------------------------------------------------------
@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    """Приветствие и главное меню."""
    await state.clear()  # на всякий случай сбрасываем незавершённую запись
    await message.answer(
        _greeting(message.from_user.first_name),
        reply_markup=main_menu_kb(),
    )


@router.callback_query(F.data == f"{CB_MENU}:home")
async def back_to_home(callback: CallbackQuery, state: FSMContext) -> None:
    """Возврат в главное меню из любого места."""
    await state.clear()
    await callback.message.edit_text(
        _greeting(callback.from_user.first_name),
        reply_markup=main_menu_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == f"{CB_MENU}:help")
async def show_help(callback: CallbackQuery) -> None:
    """Справка по командам."""
    text = (
        "<b>❓ Помощь</b>\n\n"
        "Доступные команды:\n"
        "/start — главное меню\n"
        "/my_lessons — мои предстоящие занятия\n"
        "/history — история прошедших занятий\n"
        "/cancel — отменить занятие\n\n"
        f"⏰ Отменить занятие можно не позднее чем за "
        f"{config.cancel_deadline_hours} часов до начала.\n"
        f"📅 Запись открыта на {config.booking_days_ahead} дней вперёд "
        "(кроме воскресений)."
    )
    await callback.message.edit_text(text, reply_markup=back_home_kb())
    await callback.answer()


# ---------------------------------------------------------------------------
# Шаг 1. Старт записи → выбор предмета
# ---------------------------------------------------------------------------
@router.callback_query(F.data == f"{CB_MENU}:book")
async def start_booking(callback: CallbackQuery, state: FSMContext) -> None:
    """Начинаем процесс записи — показываем список предметов."""
    await state.set_state(Booking.subject)
    await callback.message.edit_text(
        "📚 <b>Шаг 1 из 4.</b> Выберите предмет:",
        reply_markup=subjects_kb(),
    )
    await callback.answer()


# ---------------------------------------------------------------------------
# Шаг 2. Выбор предмета → выбор формата
# ---------------------------------------------------------------------------
@router.callback_query(Booking.subject, F.data.startswith(f"{CB_SUBJECT}:"))
async def choose_subject(callback: CallbackQuery, state: FSMContext) -> None:
    subject_code = callback.data.split(":", 1)[1]
    if subject_code not in config.subjects:
        await callback.answer("Неизвестный предмет", show_alert=True)
        return

    await state.update_data(subject=subject_code)
    await state.set_state(Booking.fmt)
    await callback.message.edit_text(
        f"✅ Предмет: <b>{config.subjects[subject_code].title}</b>\n\n"
        "💻 <b>Шаг 2 из 4.</b> Выберите формат занятия:",
        reply_markup=formats_kb(),
    )
    await callback.answer()


# ---------------------------------------------------------------------------
# Шаг 3. Выбор формата → выбор даты
# ---------------------------------------------------------------------------
@router.callback_query(Booking.fmt, F.data.startswith(f"{CB_FORMAT}:"))
async def choose_format(callback: CallbackQuery, state: FSMContext) -> None:
    fmt_code = callback.data.split(":", 1)[1]
    if fmt_code not in config.formats:
        await callback.answer("Неизвестный формат", show_alert=True)
        return

    await state.update_data(fmt=fmt_code)
    await _show_dates(callback, state)


async def _show_dates(callback: CallbackQuery, state: FSMContext) -> None:
    """Показывает клавиатуру выбора даты."""
    await state.set_state(Booking.date)
    data = await state.get_data()
    subject_title = config.subjects[data["subject"]].title
    await callback.message.edit_text(
        f"✅ Предмет: <b>{subject_title}</b>\n"
        f"✅ Формат: <b>{config.formats[data['fmt']]}</b>\n\n"
        "📅 <b>Шаг 3 из 4.</b> Выберите дату:",
        reply_markup=dates_kb(available_dates()),
    )
    await callback.answer()


@router.callback_query(Booking.time, F.data == f"{CB_MENU}:dates")
async def back_to_dates(callback: CallbackQuery, state: FSMContext) -> None:
    """Возврат к выбору даты со страницы выбора времени."""
    await _show_dates(callback, state)


# ---------------------------------------------------------------------------
# Шаг 4. Выбор даты → выбор времени
# ---------------------------------------------------------------------------
@router.callback_query(Booking.date, F.data.startswith(f"{CB_DATE}:"))
async def choose_date(callback: CallbackQuery, state: FSMContext) -> None:
    date_iso = callback.data.split(":", 1)[1]
    try:
        date_obj = dt.date.fromisoformat(date_iso)
    except ValueError:
        await callback.answer("Некорректная дата", show_alert=True)
        return

    await state.update_data(date=date_iso)
    await state.set_state(Booking.time)

    # Определяем занятые слоты и формируем клавиатуру
    taken = await taken_times_for_date(date_iso)
    slots = available_slots_for_date(date_obj, taken)

    # Если все слоты заняты/прошли — предупреждаем
    if not any(is_free for _, is_free in slots):
        await callback.answer(
            "На эту дату нет свободного времени. Выберите другую.",
            show_alert=True,
        )
        return

    data = await state.get_data()
    await callback.message.edit_text(
        f"✅ Предмет: <b>{config.subjects[data['subject']].title}</b>\n"
        f"✅ Формат: <b>{config.formats[data['fmt']]}</b>\n"
        f"✅ Дата: <b>{format_date_human(date_obj)}</b>\n\n"
        "🕐 <b>Шаг 4 из 4.</b> Выберите время начала занятия:\n"
        "🟢 — свободно, 🔴 — занято",
        reply_markup=times_kb(slots, date_iso),
    )
    await callback.answer()


# ---------------------------------------------------------------------------
# Выбор времени → карточка подтверждения
# ---------------------------------------------------------------------------
@router.callback_query(Booking.time, F.data == f"{CB_TIME}:busy")
async def time_busy(callback: CallbackQuery) -> None:
    """Нажатие на занятый слот."""
    await callback.answer("⛔ Это время уже занято, выберите другое.", show_alert=True)


@router.callback_query(Booking.time, F.data.startswith(f"{CB_TIME}:"))
async def choose_time(callback: CallbackQuery, state: FSMContext) -> None:
    time_str = callback.data.split(":", 1)[1]
    data = await state.get_data()
    date_iso = data["date"]

    # Повторная проверка занятости — слот могли занять, пока выбирали
    taken = await taken_times_for_date(date_iso)
    if time_str in taken:
        await callback.answer(
            "⛔ Увы, это время только что заняли. Выберите другое.",
            show_alert=True,
        )
        # Перерисуем клавиатуру с актуальными слотами
        date_obj = dt.date.fromisoformat(date_iso)
        slots = available_slots_for_date(date_obj, taken)
        await callback.message.edit_reply_markup(
            reply_markup=times_kb(slots, date_iso)
        )
        return

    price = config.price_for(data["subject"])
    await state.update_data(time=time_str, price=price)
    await state.set_state(Booking.confirm)

    date_obj = dt.date.fromisoformat(date_iso)
    card = (
        "<b>Проверьте данные записи:</b>\n\n"
        f"📚 <b>Предмет:</b> {config.subjects[data['subject']].title}\n"
        f"💻 <b>Формат:</b> {config.formats[data['fmt']]}\n"
        f"📅 <b>Дата:</b> {format_date_human(date_obj)}\n"
        f"🕐 <b>Время:</b> {time_str}–{end_time(time_str)}\n"
        f"💰 <b>Стоимость:</b> {price} ₽\n\n"
        "Всё верно?"
    )
    await callback.message.edit_text(card, reply_markup=confirm_kb())
    await callback.answer()


# ---------------------------------------------------------------------------
# Подтверждение записи
# ---------------------------------------------------------------------------
@router.callback_query(Booking.confirm, F.data == f"{CB_CONFIRM}:no")
async def cancel_booking(callback: CallbackQuery, state: FSMContext) -> None:
    """Ученик отказался от записи на этапе подтверждения."""
    await state.clear()
    await callback.message.edit_text(
        "❌ Запись отменена.",
        reply_markup=main_menu_kb(),
    )
    await callback.answer()


@router.callback_query(Booking.confirm, F.data == f"{CB_CONFIRM}:yes")
async def confirm_booking(
    callback: CallbackQuery, state: FSMContext, bot: Bot
) -> None:
    """Финальное подтверждение: создаём запись в БД и уведомляем репетитора."""
    data = await state.get_data()
    user = callback.from_user

    lesson_id = await create_lesson(
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
        subject=data["subject"],
        fmt=data["fmt"],
        date=data["date"],
        time=data["time"],
        price=data["price"],
    )

    # create_lesson вернёт None, если слот уже заняли (защита от гонки)
    if lesson_id is None:
        await state.clear()
        await callback.message.edit_text(
            "😔 К сожалению, это время только что заняли.\n"
            "Пожалуйста, попробуйте записаться заново.",
            reply_markup=main_menu_kb(),
        )
        await callback.answer()
        return

    await state.clear()
    date_obj = dt.date.fromisoformat(data["date"])

    await callback.message.edit_text(
        "🎉 <b>Вы успешно записаны!</b>\n\n"
        f"📚 {config.subjects[data['subject']].title}\n"
        f"💻 {config.formats[data['fmt']]}\n"
        f"📅 {format_date_human(date_obj)}\n"
        f"🕐 {data['time']}–{end_time(data['time'])}\n"
        f"💰 {data['price']} ₽\n\n"
        "Я пришлю напоминание за 24 часа и за 1 час до занятия. "
        "До встречи! 😊",
        reply_markup=main_menu_kb(),
    )
    await callback.answer("Запись создана ✅")

    # Уведомляем репетитора о новой записи
    await _notify_admin_new(bot, user, data, date_obj)


async def _notify_admin_new(bot: Bot, user, data: dict, date_obj: dt.date) -> None:
    """Отправляет репетитору уведомление о новой записи."""
    username = f"@{user.username}" if user.username else f"id{user.id}"
    text = (
        "🆕 <b>Новая запись!</b>\n\n"
        f"👤 {user.full_name} ({username})\n"
        f"📚 {config.subjects[data['subject']].title}\n"
        f"💻 {config.formats[data['fmt']]}\n"
        f"📅 {format_date_human(date_obj)}\n"
        f"🕐 {data['time']}–{end_time(data['time'])}\n"
        f"💰 {data['price']} ₽"
    )
    try:
        await bot.send_message(config.admin_id, text)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Не удалось уведомить администратора: %s", exc)


# ---------------------------------------------------------------------------
# /my_lessons — предстоящие занятия
# ---------------------------------------------------------------------------
@router.message(Command("my_lessons"))
async def cmd_my_lessons(message: Message) -> None:
    await _send_my_lessons(message.from_user.id, message.answer)


@router.callback_query(F.data == f"{CB_MENU}:my")
async def menu_my_lessons(callback: CallbackQuery) -> None:
    await _send_my_lessons(
        callback.from_user.id,
        lambda text, reply_markup=None: callback.message.edit_text(
            text, reply_markup=reply_markup
        ),
    )
    await callback.answer()


async def _send_my_lessons(user_id: int, sender) -> None:
    """Формирует и отправляет список предстоящих занятий ученика."""
    lessons = await get_upcoming_lessons(user_id)
    if not lessons:
        await sender(
            "📋 У вас нет предстоящих занятий.\n\n"
            "Нажмите «Записаться на занятие», чтобы выбрать время.",
            reply_markup=main_menu_kb(),
        )
        return

    lines = ["<b>📋 Ваши предстоящие занятия:</b>\n"]
    for i, lesson in enumerate(lessons, 1):
        date_obj = dt.date.fromisoformat(lesson.date)
        lines.append(
            f"<b>{i}.</b> {config.subjects[lesson.subject].title} — "
            f"{format_date_human(date_obj)}, "
            f"{lesson.time}–{end_time(lesson.time)} "
            f"({config.formats[lesson.fmt]}), {lesson.price} ₽"
        )
    lines.append("\nЧтобы отменить занятие, нажмите соответствующую кнопку ниже.")
    await sender("\n".join(lines), reply_markup=my_lessons_kb(lessons))


# ---------------------------------------------------------------------------
# /history — прошедшие занятия
# ---------------------------------------------------------------------------
@router.message(Command("history"))
async def cmd_history(message: Message) -> None:
    await _send_history(message.from_user.id, message.answer)


@router.callback_query(F.data == f"{CB_MENU}:history")
async def menu_history(callback: CallbackQuery) -> None:
    await _send_history(
        callback.from_user.id,
        lambda text, reply_markup=None: callback.message.edit_text(
            text, reply_markup=reply_markup
        ),
    )
    await callback.answer()


async def _send_history(user_id: int, sender) -> None:
    """Формирует и отправляет историю прошедших занятий."""
    lessons = await get_past_lessons(user_id)
    if not lessons:
        await sender(
            "🕓 У вас пока нет прошедших занятий.",
            reply_markup=back_home_kb(),
        )
        return

    lines = ["<b>🕓 История занятий:</b>\n"]
    total = 0
    for i, lesson in enumerate(lessons, 1):
        date_obj = dt.date.fromisoformat(lesson.date)
        total += lesson.price
        lines.append(
            f"<b>{i}.</b> {config.subjects[lesson.subject].title} — "
            f"{format_date_human(date_obj)}, {lesson.time} — {lesson.price} ₽"
        )
    lines.append(f"\n<b>Всего занятий:</b> {len(lessons)} на сумму {total} ₽")
    await sender("\n".join(lines), reply_markup=back_home_kb())


# ---------------------------------------------------------------------------
# /cancel и отмена конкретного занятия
# ---------------------------------------------------------------------------
@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    """
    Команда /cancel. Если идёт процесс записи — прерывает его.
    Иначе — показывает список занятий для отмены.
    """
    current_state = await state.get_state()
    if current_state is not None:
        await state.clear()
        await message.answer(
            "❌ Текущая запись прервана.",
            reply_markup=main_menu_kb(),
        )
        return

    lessons = await get_upcoming_lessons(message.from_user.id)
    if not lessons:
        await message.answer(
            "У вас нет предстоящих занятий для отмены.",
            reply_markup=main_menu_kb(),
        )
        return

    lines = ["<b>Выберите занятие для отмены:</b>\n"]
    for lesson in lessons:
        date_obj = dt.date.fromisoformat(lesson.date)
        lines.append(
            f"• {config.subjects[lesson.subject].title} — "
            f"{format_date_human(date_obj)}, {lesson.time}"
        )
    await message.answer("\n".join(lines), reply_markup=my_lessons_kb(lessons))


@router.callback_query(F.data.startswith(f"{CB_CANCEL_LESSON}:"))
async def cancel_lesson_handler(callback: CallbackQuery, bot: Bot) -> None:
    """Отмена конкретного занятия с проверкой дедлайна (12 часов)."""
    lesson_id = int(callback.data.split(":", 1)[1])
    lesson = await get_lesson(lesson_id)

    # Проверки целостности
    if lesson is None or lesson.user_id != callback.from_user.id:
        await callback.answer("Занятие не найдено.", show_alert=True)
        return
    if lesson.status != "active":
        await callback.answer("Это занятие уже отменено.", show_alert=True)
        return

    # Проверка дедлайна отмены
    hours_left = (lesson.start_dt - dt.datetime.now()).total_seconds() / 3600
    if hours_left < config.cancel_deadline_hours:
        await callback.answer(
            f"⛔ Отменить можно не позднее чем за "
            f"{config.cancel_deadline_hours} часов до занятия.\n"
            "Свяжитесь с репетитором напрямую.",
            show_alert=True,
        )
        return

    await cancel_lesson(lesson_id)
    date_obj = dt.date.fromisoformat(lesson.date)
    await callback.message.edit_text(
        "✅ Занятие отменено:\n\n"
        f"📚 {config.subjects[lesson.subject].title}\n"
        f"📅 {format_date_human(date_obj)}, {lesson.time}",
        reply_markup=main_menu_kb(),
    )
    await callback.answer("Занятие отменено")

    # Уведомляем репетитора об отмене
    await _notify_admin_cancel(bot, lesson)


async def _notify_admin_cancel(bot: Bot, lesson) -> None:
    """Уведомление репетитора об отмене занятия."""
    username = f"@{lesson.username}" if lesson.username else f"id{lesson.user_id}"
    date_obj = dt.date.fromisoformat(lesson.date)
    text = (
        "🚫 <b>Отмена записи</b>\n\n"
        f"👤 {lesson.full_name} ({username})\n"
        f"📚 {config.subjects[lesson.subject].title}\n"
        f"📅 {format_date_human(date_obj)}\n"
        f"🕐 {lesson.time}–{end_time(lesson.time)}"
    )
    try:
        await bot.send_message(config.admin_id, text)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Не удалось уведомить администратора об отмене: %s", exc)
