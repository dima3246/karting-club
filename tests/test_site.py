"""Запуск из папки проекта: python -m tests.test_site"""
import sqlite3
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import requests
import database
import project_api
from booking import now


def post(client, url, **data):
    with client.session_transaction() as session:
        data["token"] = session["token"]
    return client.post(url, data=data, follow_redirects=True)


def login(role):
    client = app.test_client()
    client.get("/login")
    assert post(client, "/login", login=role, password="virazh26").status_code == 200
    return client


def weather_tests(client):
    project_api.MODE = "demo"
    assert "Учебный пример" not in client.get("/tracks/1").text
    assert "0.0 °C" in client.get("/tracks/1?extra=1").text
    project_api.MODE = "live"
    with patch("project_api.requests.get") as get:
        client.get("/tracks/2")
        get.assert_not_called()
        response = get.return_value
        response.json.return_value = {"current": {"temperature_2m": 0}}
        for track, lat in [(1, 53.2786), (2, 53.4792), (3, 56.861)]:
            assert "0 °C" in client.get(f"/tracks/{track}?extra=1&lat=0").text
            assert get.call_args.kwargs["params"]["latitude"] == lat
        for data in [None, {}, {"current": {}}, {"current": {"temperature_2m": "нет"}}]:
            response.json.return_value = data
            assert "корректную температуру" in client.get("/tracks/1?extra=1").text
        response.json.side_effect = ValueError()
        assert "корректную температуру" in client.get("/tracks/1?extra=1").text
        response.raise_for_status.side_effect = requests.HTTPError()
        assert "Нет связи" in client.get("/tracks/1?extra=1").text
        get.side_effect = requests.ConnectionError()
        assert "Нет связи" in client.get("/tracks/1?extra=1").text
    project_api.MODE = "offline"
    assert "Время ожидания истекло" in client.get("/tracks/1?extra=1").text
    print("Погода и обработка ошибок — успешно.")


def check():
    guest = app.test_client()
    for path in ["/", "/prices", "/tracks", "/contacts", "/login", "/register"]:
        assert guest.get(path).status_code == 200
    assert guest.get("/tracks/99").status_code == 404
    assert guest.get("/bookings").status_code == 302
    assert guest.post("/register").status_code == 400
    assert "Заезд" in guest.get("/prices").text
    weather_tests(guest)
    guest.get("/booking?track_id=3")
    result = post(guest, "/register", login="test", password="testing", name="Тест", phone="8 000 000-00-02")
    assert "Парковая ·" in result.text and "Иван Орлов" not in result.text
    user = login("client")
    staff = login("staff")
    admin = login("admin")
    assert user.get("/garage").status_code == 403
    assert staff.get("/admin").status_code == 403
    assert user.get("/edit/tracks").status_code == 403
    duplicate = post(applicant(), "/register", name="Тест", phone="+70000000002",
                     password="testing", login="other")
    assert "уже зарегистрирован" in duplicate.text
    print("Регистрация, телефон и права — успешно.")

    day = str(now().date() + timedelta(days=1))
    form = dict(track_id=1, tariff_id=3, kart_id=2, day=day, time="14:00", minutes=20, price=1600)
    for wrong in [dict(kart_id=1), dict(kart_id=5), dict(time="21:50"), dict(time="09:50"),
                  dict(time="14:01"), dict(track_id=3, kart_id=9), dict(day="2000-01-01"), dict(price=1)]:
        assert "Вы записаны" not in post(user, "/booking", **(form | wrong)).text
    assert "Вы записаны" in post(user, "/booking", **form).text
    assert "уже недоступны" in post(guest, "/booking", **(form | dict(time="14:10"))).text
    assert "уже недоступны" in post(user, "/booking", **(form | dict(kart_id=3))).text
    assert "Вы записаны" in post(guest, "/booking", **(form | dict(track_id=2,kart_id=5))).text
    assert "№ 3 " not in guest.get("/bookings").text
    assert post(guest, "/bookings/3/cancel").status_code == 403
    assert guest.get("/booking/3").status_code == 403
    assert "изменена" in post(guest, "/booking/4", **(form | dict(time="14:20"))).text
    assert "Отменена" in post(guest, "/bookings/4/cancel").text
    assert "активные записи" in post(staff, "/garage", kart=2, action="repair", reason="Шины").text
    assert "Шины" in post(staff, "/garage", kart=3, action="repair", reason="Шины").text
    assert "Dino Leisure" not in user.get("/booking").text
    assert "Шины" not in post(staff, "/garage", kart=3, action="return").text
    print("Интервалы, перенос, разные города, отмена и ремонт — успешно.")

    assert post(user, "/bookings/3/confirm").status_code == 403
    assert post(staff, "/bookings/3/pay").status_code == 403
    assert "Подтверждена" in post(staff, "/bookings/3/confirm").text
    assert post(staff, "/bookings/3/pay").status_code == 200
    assert post(staff, "/bookings/3/pay").status_code == 403
    assert post(user, "/bookings/3/cancel").status_code == 403
    assert "Дождитесь" in post(staff, "/bookings/3/finish").text
    with patch("booking.now", return_value=now()+timedelta(days=2)):
        assert post(staff, "/bookings/3/finish").status_code == 200
    assert "Отлично" in post(user, "/bookings/3/review", rating=5, comment="Отлично").text
    assert post(user, "/bookings/3/review", rating=3, comment="Ещё").status_code == 403
    assert "2500 ₽" in admin.get("/admin").text
    assert "Сохранено" in post(admin, "/edit/tariffs/3", name="Двойной", minutes=20, price=1700,
                              kind="взрослый", description="Заезд").text
    assert "1600 ₽" in user.get("/bookings").text
    assert "Сохранено" in post(admin, "/edit/tracks", name="Новая", city="Самара", address="Парк",
        summary="Круг", description="Трасса", image="samara.jpg", length=900, lat=53, lon=50).text
    assert "Сохранено" in post(admin, "/edit/karts", track_id=4, model="Карт", power=5, kind="детский").text
    assert "Сотрудник Тест" in post(admin, "/users", login="helper", name="Сотрудник Тест", password="testing").text
    post(admin, "/users", toggle=4)
    assert guest.get("/bookings").status_code == 302
    with app.app_context():
        database.check_database()
        db = database.get_db()
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 4
    print("Оплата, завершение, отзывы, отчёты и администрирование — успешно.")


def applicant():
    visitor = app.test_client()
    visitor.get("/register")
    return visitor


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        database.DB_FILE = Path(folder) / "test.sqlite3"
        # Даже при прямом подключении SQLite не должна создавать отсутствующий файл.
        from flask import Flask
        with Flask("check").app_context():
            try:
                database.get_db()
            except sqlite3.OperationalError:
                pass
            assert not database.DB_FILE.exists()

        # Схему и вымышленные строки загружает только тест во временную папку.
        folder_tests = Path(__file__).parent
        db = sqlite3.connect(database.DB_FILE)
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript((folder_tests.parent / "schema.sql").read_text(encoding="utf-8"))
        db.executescript((folder_tests / "seed.sql").read_text(encoding="utf-8"))
        db.close()
        from app import app
        app.testing = True
        check()
