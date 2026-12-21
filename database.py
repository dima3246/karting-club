import sqlite3
from pathlib import Path

# Файл базы лежит в той же папке, что и программа.
DB_FILE = Path(__file__).with_name("virazh.sqlite3")


def connect_db():
    db = sqlite3.connect(DB_FILE)
    db.row_factory = sqlite3.Row  # К полям строки можно обращаться по имени.
    db.execute("PRAGMA foreign_keys = ON")
    return db


# При первом запуске создаём таблицы и заполняем справочники.
def init_db():
    db = connect_db()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS tracks (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            city TEXT NOT NULL,
            address TEXT NOT NULL,
            length INTEGER NOT NULL CHECK (length > 0),
            summary TEXT NOT NULL,
            description TEXT NOT NULL,
            image TEXT NOT NULL,
            lat REAL NOT NULL CHECK (lat BETWEEN -90 AND 90),
            lon REAL NOT NULL CHECK (lon BETWEEN -180 AND 180)
        );
        CREATE TABLE IF NOT EXISTS tariffs (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            minutes INTEGER NOT NULL CHECK (minutes > 0),
            price INTEGER NOT NULL CHECK (price > 0),
            description TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            track_id INTEGER NOT NULL REFERENCES tracks(id),
            tariff_id INTEGER NOT NULL REFERENCES tariffs(id),
            ride_date TEXT NOT NULL,
            ride_time TEXT NOT NULL
        );
    """)
    # Фиксированные ключи позволяют запускать инициализацию повторно.
    # Уже имеющиеся строки и заявки не перезаписываем.
    with db:
        db.executemany("INSERT OR IGNORE INTO tracks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (1, "Волжская", "Самара", "Московское шоссе, 18-й км", 850,
             "Широкая трасса с плавными поворотами и длинной прямой.",
             "На старте удобно привыкнуть к управлению. После прямой идёт связка "
             "поворотов, где можно потренироваться выбирать траекторию. "
             "Со зрительской площадки видна вся трасса.",
             "samara.jpg", 53.2786, 50.2632),
            (2, "Лесная", "Тольятти", "Лесопарковое шоссе, 12", 1100,
             "Скоростная трасса у леса с крутыми шпильками и перепадами высот.",
             "После разгона на стартовой прямой нужно притормозить перед узким "
             "поворотом. На дальней части круга два поворота подряд сменяются "
             "коротким подъёмом к финишу.",
             "togliatti.jpg", 53.4792, 49.3651),
        ])
        db.executemany("INSERT OR IGNORE INTO tariffs VALUES (?, ?, ?, ?, ?)", [
            (1, "Детский", 10, 600, "Для юных пилотов. Инструктор подберёт детский карт и покажет, как им управлять."),
            (2, "Взрослый", 10, 900, "Один заезд на взрослом карте. Подходит для первого знакомства с трассой."),
            (3, "Двойной", 20, 1600, "Два заезда по 10 минут для одного пилота. Между ними можно отдохнуть и разобрать первый круг."),
        ])
    db.close()
