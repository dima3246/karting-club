"""Подключение к готовой базе клуба."""
import sqlite3
from pathlib import Path

from flask import g

DB_FILE = Path(__file__).with_name("club.sqlite3")


def get_db():
    # g хранит одно соединение на время обработки запроса.
    if "db" not in g:
        # mode=rw разрешает чтение и запись, но запрещает создавать файл.
        address = DB_FILE.resolve().as_uri() + "?mode=rw"
        g.db = sqlite3.connect(address, uri=True)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def check_database():
    """При запуске проверяем наличие файла и таблиц без изменения данных."""
    if not DB_FILE.is_file():
        raise SystemExit("Нет файла club.sqlite3. Верните готовую базу в папку с app.py.")
    try:
        rows = get_db().execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = {row["name"] for row in rows}
    except sqlite3.Error:
        raise SystemExit("Не удалось открыть club.sqlite3. Проверьте файл и права доступа.") from None
    required = {"users", "clients", "tracks", "tariffs", "karts", "bookings",
                "rides", "payments", "maintenance", "reviews"}
    if not required.issubset(tables):
        raise SystemExit("В club.sqlite3 нет нужных таблиц. Проверьте, что это база «Виража».")
