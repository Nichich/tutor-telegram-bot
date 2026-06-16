# bot/handlers/admin.py
"""
Хэндлеры для репетитора (администратора).

Доступ только для пользователя с config.admin_id — это проверяется
кастомным фильтром IsAdmin на уровне роутера.

Возможности:
- /admin — открыть админ-меню;
- расписание на сегодня / завтра / неделю;
- список всех учеников;
- блокировка и разблокировка слотов времени.
"""

from __future__ import annotations

import datetime as dt

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from ..config import config
from ..database import (
    block_slot,
    get_all_students,
    get_blocked_slots,
    get_lessons_between,
    taken_times_for_date,
    unblock_slot,
)
from ..keyboards.admin_kb import (
    CB_ADMIN,
    CB_BLOCK_DATE,
    CB_BLOCK_TIME,
    CB_UNBLOCK,
    admin_back_kb,
    admin_menu_kb,
    block_dates_kb,
    block_times_kb,
)
from ..utils import (
    available_dates,
    format_date_human,
    lesson_line_for_admin,
)

# Роутер администратора.
router = Router(name="admin")


# ---------------------------------------------------------------------------
# Фильтр доступа: пропускаем только администратора.
# Навешиваем проверку на оба типа апдейтов этого роутера, поэтому ни один
# хэндлер ниже не выполнится для обычного пользователя.
# ---------------------------------------------------------------------------
router.message.filter(F.from_user.id == config.admin_id)
router.callback_query.filter(F.from_user.id == config.admin_id)


# ---------------------------------------------------------------------------
# /admin — главное меню
# ---------------------------------------------------------------------------
def _admin_greeting() -> str:
    return (
        f"🔧 <b>Панель репетитора</b>\n"
        f"{config.tutor_name}\n\n"
        "Выберите действие:"
    )


@router.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    await message.answer(_admin_greeting(), reply_markup=admin_menu_kb())


@router.callback_query(F.data == f"{CB_ADMIN}:home")
async def admin_home(callback: CallbackQuery) -> None:
    await callback.message.edit_text(_admin_greeting(), reply_markup=admin_menu_kb())
    await callback.answer()


# ---------------------------------------------------------------------------
# Расписание
# ---------------------------------------------------------------------------
def _render_schedule(title: str, lessons: list, by_day: bool = False) -> str:
    """
    Формирует текст расписания.
    Если by_day=True — группирует занятия по датам (для недели).
    """
    if not lessons:
        return f"<b>{title}</b>\n\nЗаписей нет. Можно отдохнуть 😌"

    lines = [f"<b>{title}</b>\n"]
    if by_day:
        current_date = None
        for lesson in lessons:
            if lesson.date != current_date:
                current_date = lesson.date
                date_obj = dt.date.fromisoformat(lesson.date)
                lines.append(f"\n📅 <b>{format_date_human(date_obj)}</b>")
            lines.append(lesson_line_for_admin(lesson))
    else:
        for lesson in lessons:
            lines.append(lesson_line_for_admin(lesson))

    lines.append(f"\n<b>Всего занятий:</b> {len(lessons)}")
    return "\n".join(lines)


@router.callback_query(F.data == f"{CB_ADMIN}:today")
async def schedule_today(callback: CallbackQuery) -> None:
    today = dt.date.today().isoformat()
    lessons = await get_lessons_between(today, today)
    date_obj = dt.date.today()
    text = _render_schedule(
        f"📅 Сегодня, {format_date_human(date_obj)}", lessons
    )
    await callback.message.edit_text(text, reply_markup=admin_back_kb())
    await callback.answer()


@router.callback_query(F.data == f"{CB_ADMIN}:tomorrow")
async def schedule_tomorrow(callback: CallbackQuery) -> None:
    tomorrow = dt.date.today() + dt.timedelta(days=1)
    iso = tomorrow.isoformat()
    lessons = await get_lessons_between(iso, iso)
    text = _render_schedule(
        f"📆 Завтра, {format_date_human(tomorrow)}", lessons
    )
    await callback.message.edit_text(text, reply_markup=admin_back_kb())
    await callback.answer()


@router.callback_query(F.data == f"{CB_ADMIN}:week")
async def schedule_week(callback: CallbackQuery) -> None:
    start = dt.date.today()
    end = start + dt.timedelta(days=6)
    lessons = await get_lessons_between(start.isoformat(), end.isoformat())
    text = _render_schedule("🗓 Расписание на неделю", lessons, by_day=True)
    await callback.message.edit_text(text, reply_markup=admin_back_kb())
    await callback.answer()


# ---------------------------------------------------------------------------
# Список учеников
# ---------------------------------------------------------------------------
@router.callback_query(F.data == f"{CB_ADMIN}:students")
async def list_students(callback: CallbackQuery) -> None:
    students = await get_all_students()
    if not students:
        await callback.message.edit_text(
            "👥 Учеников пока нет.", reply_markup=admin_back_kb()
        )
        await callback.answer()
        return

    lines = ["<b>👥 Список учеников:</b>\n"]
    for i, st in enumerate(students, 1):
        username = f"@{st['username']}" if st["username"] else f"id{st['user_id']}"
        lines.append(
            f"<b>{i}.</b> {st['full_name']} ({username}) — "
            f"{st['lessons_count']} занятий"
        )
    await callback.message.edit_text(
        "\n".join(lines), reply_markup=admin_back_kb()
    )
    await callback.answer()


# ---------------------------------------------------------------------------
# Блокировка слотов
# ---------------------------------------------------------------------------
@router.callback_query(F.data == f"{CB_ADMIN}:block")
async def block_choose_date(callback: CallbackQuery) -> None:
    """Шаг 1 блокировки — выбор даты."""
    await callback.message.edit_text(
        "🚫 <b>Блокировка времени</b>\n\n"
        "Выберите дату, чтобы заблокировать или освободить слоты "
        "(например, для личных дел):",
        reply_markup=block_dates_kb(available_dates()),
    )
    await callback.answer()


async def _render_block_times(callback: CallbackQuery, date_iso: str) -> None:
    """Отрисовывает клавиатуру слотов для блокировки на выбранную дату."""
    date_obj = dt.date.fromisoformat(date_iso)
    # taken — все занятые слоты (записи + блокировки)
    taken = await taken_times_for_date(date_iso)
    blocked = {b.time for b in await get_blocked_slots(date_iso)}
    # Записи учеников = занятые, но не заблокированные репетитором
    booked = taken - blocked

    await callback.message.edit_text(
        f"🚫 <b>{format_date_human(date_obj)}</b>\n\n"
        "🟢 — свободно (нажмите, чтобы заблокировать)\n"
        "🔒 — заблокировано вами (нажмите, чтобы снять)\n"
        "⛔ — занято учеником",
        reply_markup=block_times_kb(date_iso, booked, blocked),
    )


@router.callback_query(F.data.startswith(f"{CB_BLOCK_DATE}:"))
async def block_choose_time(callback: CallbackQuery) -> None:
    """Шаг 2 блокировки — показываем слоты выбранной даты."""
    date_iso = callback.data.split(":", 1)[1]
    await _render_block_times(callback, date_iso)
    await callback.answer()


@router.callback_query(F.data == f"{CB_BLOCK_TIME}:busy")
async def block_time_busy(callback: CallbackQuery) -> None:
    """Попытка заблокировать слот, занятый учеником."""
    await callback.answer(
        "⛔ Это время занято учеником — заблокировать нельзя.",
        show_alert=True,
    )


@router.callback_query(F.data.startswith(f"{CB_BLOCK_TIME}:"))
async def do_block_time(callback: CallbackQuery) -> None:
    """Блокируем выбранный слот."""
    # формат: blktime:<date>:<time>
    _, date_iso, time_str = callback.data.split(":", 2)
    ok = await block_slot(date_iso, time_str, reason="Личные дела")
    if ok:
        await callback.answer(f"🔒 Слот {time_str} заблокирован")
    else:
        await callback.answer("Не удалось заблокировать слот", show_alert=True)
    # Перерисовываем клавиатуру с обновлённым состоянием
    await _render_block_times(callback, date_iso)


@router.callback_query(F.data.startswith(f"{CB_UNBLOCK}:"))
async def do_unblock_time(callback: CallbackQuery) -> None:
    """Снимаем блокировку со слота."""
    # формат: unblk:<date>:<time>
    _, date_iso, time_str = callback.data.split(":", 2)
    await unblock_slot(date_iso, time_str)
    await callback.answer(f"🔓 Слот {time_str} снова свободен")
    await _render_block_times(callback, date_iso)
