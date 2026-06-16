# bot/database.py
"""
Слой работы с базой данных (SQLite через aiosqlite).

Содержит:
- инициализацию схемы;
- функции для работы с записями на занятия (lessons);
- функции для работы с заблокированными слотами (blocked_slots).

Все даты хранятся в формате ISO 'YYYY-MM-DD', время — 'HH:MM'.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import aiosqlite

from .config import config

# Возможные статусы записи
STATUS_ACTIVE = "active"        # активная (предстоящая или прошедшая) запись
STATUS_CANCELLED = "cancelled"  # отменённая запись


# ---------------------------------------------------------------------------
# Модели данных (удобные обёртки над строками БД)
# ---------------------------------------------------------------------------
@dataclass
class Lesson:
    id: int
    user_id: int
    username: str | None
    full_name: str
    subject: str          # код предмета
    fmt: str              # код формата
    date: str             # 'YYYY-MM-DD'
    time: str             # 'HH:MM'
    price: int
    status: str
    created_at: str
    reminder_24_sent: int
    reminder_1_sent: int

    @property
    def start_dt(self) -> dt.datetime:
        """Дата и время начала занятия как datetime."""
        return dt.datetime.strptime(f"{self.date} {self.time}", "%Y-%m-%d %H:%M")


@dataclass
class BlockedSlot:
    id: int
    date: str
    time: str
    reason: str | None


# ---------------------------------------------------------------------------
# Инициализация схемы
# ---------------------------------------------------------------------------
async def init_db() -> None:
    """Создаёт таблицы, если они ещё не существуют."""
    async with aiosqlite.connect(config.db_path) as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS lessons (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id          INTEGER NOT NULL,
                username         TEXT,
                full_name        TEXT NOT NULL,
                subject          TEXT NOT NULL,
                fmt              TEXT NOT NULL,
                date             TEXT NOT NULL,
                time             TEXT NOT NULL,
                price            INTEGER NOT NULL,
                status           TEXT NOT NULL DEFAULT 'active',
                created_at       TEXT NOT NULL,
                reminder_24_sent INTEGER NOT NULL DEFAULT 0,
                reminder_1_sent  INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS blocked_slots (
                id     INTEGER PRIMARY KEY AUTOINCREMENT,
                date   TEXT NOT NULL,
                time   TEXT NOT NULL,
                reason TEXT,
                UNIQUE(date, time)
            )
            """
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Вспомогательная функция: преобразование строки БД в объект Lesson
# ---------------------------------------------------------------------------
def _row_to_lesson(row: aiosqlite.Row) -> Lesson:
    return Lesson(
        id=row["id"],
        user_id=row["user_id"],
        username=row["username"],
        full_name=row["full_name"],
        subject=row["subject"],
        fmt=row["fmt"],
        date=row["date"],
        time=row["time"],
        price=row["price"],
        status=row["status"],
        created_at=row["created_at"],
        reminder_24_sent=row["reminder_24_sent"],
        reminder_1_sent=row["reminder_1_sent"],
    )


# ---------------------------------------------------------------------------
# Проверки занятости слотов
# ---------------------------------------------------------------------------
async def is_slot_taken(date: str, time: str) -> bool:
    """
    Проверяет, занят ли слот: либо уже есть активная запись,
    либо репетитор заблокировал это время.
    """
    async with aiosqlite.connect(config.db_path) as db:
        db.row_factory = aiosqlite.Row
        # Активная запись на это время
        async with db.execute(
            "SELECT 1 FROM lessons WHERE date = ? AND time = ? AND status = ?",
            (date, time, STATUS_ACTIVE),
        ) as cur:
            if await cur.fetchone():
                return True
        # Заблокированный слот
        async with db.execute(
            "SELECT 1 FROM blocked_slots WHERE date = ? AND time = ?",
            (date, time),
        ) as cur:
            if await cur.fetchone():
                return True
    return False


async def taken_times_for_date(date: str) -> set[str]:
    """
    Возвращает множество занятых времён на указанную дату
    (активные записи + блокировки). Удобно для отрисовки клавиатуры.
    """
    result: set[str] = set()
    async with aiosqlite.connect(config.db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT time FROM lessons WHERE date = ? AND status = ?",
            (date, STATUS_ACTIVE),
        ) as cur:
            async for row in cur:
                result.add(row["time"])
        async with db.execute(
            "SELECT time FROM blocked_slots WHERE date = ?",
            (date,),
        ) as cur:
            async for row in cur:
                result.add(row["time"])
    return result


# ---------------------------------------------------------------------------
# Создание записи
# ---------------------------------------------------------------------------
async def create_lesson(
    *,
    user_id: int,
    username: str | None,
    full_name: str,
    subject: str,
    fmt: str,
    date: str,
    time: str,
    price: int,
) -> int | None:
    """
    Создаёт запись на занятие.

    Возвращает id новой записи или None, если слот уже занят
    (защита от гонки/двойной записи на одно время).
    """
    async with aiosqlite.connect(config.db_path) as db:
        db.row_factory = aiosqlite.Row
        # Финальная проверка занятости непосредственно перед вставкой
        async with db.execute(
            "SELECT 1 FROM lessons WHERE date = ? AND time = ? AND status = ?",
            (date, time, STATUS_ACTIVE),
        ) as cur:
            if await cur.fetchone():
                return None
        async with db.execute(
            "SELECT 1 FROM blocked_slots WHERE date = ? AND time = ?",
            (date, time),
        ) as cur:
            if await cur.fetchone():
                return None

        created_at = dt.datetime.now().isoformat(timespec="seconds")
        cursor = await db.execute(
            """
            INSERT INTO lessons
                (user_id, username, full_name, subject, fmt, date, time, price,
                 status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, username, full_name, subject, fmt, date, time, price,
             STATUS_ACTIVE, created_at),
        )
        await db.commit()
        return cursor.lastrowid


# ---------------------------------------------------------------------------
# Получение записей
# ---------------------------------------------------------------------------
async def get_lesson(lesson_id: int) -> Lesson | None:
    """Возвращает запись по её id или None."""
    async with aiosqlite.connect(config.db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM lessons WHERE id = ?", (lesson_id,)
        ) as cur:
            row = await cur.fetchone()
            return _row_to_lesson(row) if row else None


async def get_upcoming_lessons(user_id: int) -> list[Lesson]:
    """Активные предстоящие занятия ученика (с этого момента и далее)."""
    now = dt.datetime.now()
    lessons = await _get_user_lessons(user_id)
    return sorted(
        [l for l in lessons if l.status == STATUS_ACTIVE and l.start_dt >= now],
        key=lambda l: l.start_dt,
    )


async def get_past_lessons(user_id: int) -> list[Lesson]:
    """История: активные занятия, которые уже прошли."""
    now = dt.datetime.now()
    lessons = await _get_user_lessons(user_id)
    return sorted(
        [l for l in lessons if l.status == STATUS_ACTIVE and l.start_dt < now],
        key=lambda l: l.start_dt,
        reverse=True,
    )


async def _get_user_lessons(user_id: int) -> list[Lesson]:
    """Все записи конкретного пользователя."""
    async with aiosqlite.connect(config.db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM lessons WHERE user_id = ?", (user_id,)
        ) as cur:
            return [_row_to_lesson(r) for r in await cur.fetchall()]


async def get_lessons_between(start: str, end: str) -> list[Lesson]:
    """
    Активные занятия в диапазоне дат [start, end] включительно.
    Используется в админском расписании.
    """
    async with aiosqlite.connect(config.db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT * FROM lessons
            WHERE status = ? AND date BETWEEN ? AND ?
            ORDER BY date, time
            """,
            (STATUS_ACTIVE, start, end),
        ) as cur:
            return [_row_to_lesson(r) for r in await cur.fetchall()]


async def get_all_active_lessons() -> list[Lesson]:
    """Все активные записи (нужно планировщику напоминаний)."""
    async with aiosqlite.connect(config.db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM lessons WHERE status = ?", (STATUS_ACTIVE,)
        ) as cur:
            return [_row_to_lesson(r) for r in await cur.fetchall()]


# ---------------------------------------------------------------------------
# Отмена и обновление
# ---------------------------------------------------------------------------
async def cancel_lesson(lesson_id: int) -> None:
    """Помечает запись как отменённую."""
    async with aiosqlite.connect(config.db_path) as db:
        await db.execute(
            "UPDATE lessons SET status = ? WHERE id = ?",
            (STATUS_CANCELLED, lesson_id),
        )
        await db.commit()


async def mark_reminder_sent(lesson_id: int, kind: str) -> None:
    """
    Отмечает, что напоминание отправлено.
    kind: '24' (за сутки) или '1' (за час).
    """
    column = "reminder_24_sent" if kind == "24" else "reminder_1_sent"
    async with aiosqlite.connect(config.db_path) as db:
        await db.execute(
            f"UPDATE lessons SET {column} = 1 WHERE id = ?", (lesson_id,)
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Ученики (для админа)
# ---------------------------------------------------------------------------
async def get_all_students() -> list[dict]:
    """
    Возвращает список уникальных учеников с количеством их занятий.
    Каждый элемент: {user_id, full_name, username, lessons_count}.
    """
    async with aiosqlite.connect(config.db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT user_id,
                   MAX(full_name) AS full_name,
                   MAX(username)  AS username,
                   COUNT(*)       AS lessons_count
            FROM lessons
            GROUP BY user_id
            ORDER BY full_name
            """
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]


# ---------------------------------------------------------------------------
# Блокировка слотов (для админа)
# ---------------------------------------------------------------------------
async def block_slot(date: str, time: str, reason: str | None = None) -> bool:
    """
    Блокирует слот. Возвращает False, если слот уже занят активной записью
    или уже заблокирован.
    """
    if await is_slot_taken(date, time):
        return False
    async with aiosqlite.connect(config.db_path) as db:
        try:
            await db.execute(
                "INSERT INTO blocked_slots (date, time, reason) VALUES (?, ?, ?)",
                (date, time, reason),
            )
            await db.commit()
        except aiosqlite.IntegrityError:
            return False
    return True


async def unblock_slot(date: str, time: str) -> None:
    """Снимает блокировку со слота."""
    async with aiosqlite.connect(config.db_path) as db:
        await db.execute(
            "DELETE FROM blocked_slots WHERE date = ? AND time = ?", (date, time)
        )
        await db.commit()


async def get_blocked_slots(date: str) -> list[BlockedSlot]:
    """Заблокированные слоты на конкретную дату."""
    async with aiosqlite.connect(config.db_path) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM blocked_slots WHERE date = ? ORDER BY time", (date,)
        ) as cur:
            return [
                BlockedSlot(r["id"], r["date"], r["time"], r["reason"])
                for r in await cur.fetchall()
            ]
