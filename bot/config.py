# bot/config.py
"""
Конфигурация бота.

Все настраиваемые параметры собраны в одном месте.
Секреты (токен, admin_id) читаются из файла .env через python-dotenv.
"""

import os
from dataclasses import dataclass, field
from datetime import time

from dotenv import load_dotenv

# Загружаем переменные окружения из файла .env (если он есть)
load_dotenv()


# ---------------------------------------------------------------------------
# Описание предмета: человекочитаемое название и цена за час
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Subject:
    code: str          # внутренний код (для callback_data и БД)
    title: str         # отображаемое название
    price_per_hour: int  # цена за час в рублях


# Список предметов и цен (цены за один академический час — 60 минут)
SUBJECTS: dict[str, Subject] = {
    "math": Subject("math", "Математика", 1500),
    "physics": Subject("physics", "Физика", 1500),
    "english": Subject("english", "Английский язык", 1200),
    "russian": Subject("russian", "Русский язык", 1000),
    "chemistry": Subject("chemistry", "Химия", 1400),
}


# Форматы занятия: код -> отображаемое название
FORMATS: dict[str, str] = {
    "online": "Онлайн (Zoom / Google Meet)",
    "offline": "Очно",
}


@dataclass
class Config:
    """Главный объект конфигурации, который используется во всём приложении."""

    # Токен берётся из переменной окружения BOT_TOKEN.
    bot_token: str = os.getenv("BOT_TOKEN", "[ВСТАВЬ_ТОКЕН_СЮДА]")

    # ID администратора (репетитора). Заменить на реальный Telegram ID.
    admin_id: int = int(os.getenv("ADMIN_ID", "123456789"))

    # Имя репетитора — выводится в приветствии и карточках.
    tutor_name: str = "Алексей Иванович"

    # Длительность занятия в минутах.
    lesson_duration_min: int = 90

    # Рабочий день: первый и последний час, когда можно НАЧАТЬ занятие.
    work_start: time = time(9, 0)
    work_end: time = time(20, 0)

    # Шаг между слотами в минутах (1.5 часа).
    slot_step_min: int = 90

    # На сколько дней вперёд открыта запись.
    booking_days_ahead: int = 14

    # За сколько часов до занятия можно ещё отменить запись.
    cancel_deadline_hours: int = 12

    # Путь к файлу базы данных SQLite.
    db_path: str = os.getenv("DB_PATH", "tutor_bot.sqlite3")

    # Часовой пояс для планировщика напоминаний.
    timezone: str = os.getenv("TZ", "Europe/Moscow")

    # Предметы и форматы (ссылки на словари выше).
    subjects: dict[str, Subject] = field(default_factory=lambda: SUBJECTS)
    formats: dict[str, str] = field(default_factory=lambda: FORMATS)

    def price_for(self, subject_code: str) -> int:
        """Возвращает итоговую цену занятия с учётом длительности."""
        subject = self.subjects[subject_code]
        # Цена пропорциональна длительности: (минуты / 60) * цена_за_час
        return round(subject.price_per_hour * self.lesson_duration_min / 60)


# Единственный экземпляр конфигурации на всё приложение.
config = Config()
