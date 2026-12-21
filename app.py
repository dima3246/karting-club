# datetime нужен для проверки даты и времени, secrets — для ключа сообщений Flask.
from datetime import datetime, timedelta, timezone
import secrets

# Flask принимает запросы. request содержит параметры адреса и поля формы.
# render_template подставляет данные в HTML, redirect открывает другую страницу,
# flash сохраняет сообщение об успешной записи до следующего запроса.
from flask import Flask, flash, redirect, render_template, request

# Наши функции для работы с SQLite и получения погоды.
from database import connect_db, init_db
from project_api import weather

app = Flask(__name__)
app.secret_key = secrets.token_hex(16)
init_db()


# На нескольких страницах нужны одни и те же списки из базы.
def get_tracks():
    db = connect_db()
    tracks = db.execute("SELECT * FROM tracks ORDER BY id").fetchall()
    db.close()
    return tracks


def get_tariffs():
    db = connect_db()
    tariffs = db.execute("SELECT * FROM tariffs ORDER BY price").fetchall()
    db.close()
    return tariffs


@app.route("/")
def index():
    return render_template("index.html", tracks=get_tracks(), tariffs=get_tariffs())


@app.route("/tracks")
def tracks():
    return render_template("tracks.html", tracks=get_tracks())


# Число в адресе /tracks/1 Flask передаёт в функцию как track_id.
@app.route("/tracks/<int:track_id>")
def track(track_id):
    # Знак вопроса в запросе SQLite заменит на номер трассы из адреса.
    db = connect_db()
    row = db.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone()
    db.close()

    # Если записи нет, узнать погоду для неё нельзя.
    if row is None:
        return render_template("404.html"), 404

    # При обычном открытии страницы погоду не запрашиваем.
    extra = None

    # Кнопка «Узнать погоду» отправляет форму GET на тот же адрес.
    # К адресу добавляется ?extra=1. Значение параметра приходит как строка.
    if request.args.get("extra") == "1":
        # Координаты берём из найденной строки таблицы tracks.
        # Посетителю не нужно их вводить. Имя и телефон сервису не передаём.
        latitude = row["lat"]
        longitude = row["lon"]

        # Функция из project_api.py вернёт словарь с температурой или ошибкой.
        extra = weather(latitude, longitude)

    # В track.html передаём исходную запись и результат запроса отдельно.
    # Шаблон _project_api.html получает ту же переменную extra при подключении.
    return render_template("track.html", track=row, extra=extra, tariffs=get_tariffs())


@app.route("/prices")
def prices():
    return render_template("prices.html", tariffs=get_tariffs())


@app.route("/contacts")
def contacts():
    return render_template("contacts.html", tracks=get_tracks())


# Проверяем поля формы на сервере. Возвращаем текст ошибки или пустую строку.
def check_booking(form, tracks, tariffs, now):
    name = form.get("name", "").strip()
    if len(name) < 2 or len(name) > 60:
        return "Введите имя длиной от 2 до 60 символов."
    if not name[0].isalpha() or not name[-1].isalpha():
        return "Имя должно начинаться и заканчиваться буквой."
    for letter in name:
        if not letter.isalpha() and letter not in " -'’":
            return "Проверьте написание имени."

    phone = form.get("phone", "").strip()
    if len(phone) > 24:
        return "Номер телефона слишком длинный."
    for symbol in " ()-":
        phone = phone.replace(symbol, "")
    if phone.startswith("+7"):
        phone = phone[2:]
    elif phone.startswith("8"):
        phone = phone[1:]
    else:
        return "Начните номер с +7 или 8."
    if len(phone) != 10 or not phone.isascii() or not phone.isdigit():
        return "После +7 или 8 должно быть 10 цифр."

    # Убеждаемся, что в базе есть выбранная трасса и тариф.
    found = False
    for track in tracks:
        if str(track["id"]) == form.get("track_id"):
            found = True
    if not found:
        return "Выберите трассу из списка."

    minutes = 0
    for tariff in tariffs:
        if str(tariff["id"]) == form.get("tariff_id"):
            minutes = tariff["minutes"]
    if minutes == 0:
        return "Выберите тариф из списка."

    # Соединяем дату и время и проверяем, успеет ли заезд закончиться до закрытия.
    date = form.get("ride_date", "")
    time = form.get("ride_time", "")
    try:
        start = datetime.strptime(date + " " + time, "%Y-%m-%d %H:%M")
    except ValueError:
        return "Укажите правильную дату и время."
    if start.strftime("%Y-%m-%d %H:%M") != date + " " + time:
        return "Проверьте формат даты и времени."
    if start <= now:
        return "Выберите будущую дату и время."
    if start.hour < 10 or start.hour * 60 + start.minute + minutes > 22 * 60:
        return "Весь заезд должен пройти с 10:00 до 22:00."
    return ""


@app.route("/booking", methods=["GET", "POST"])
def booking():
    tracks = get_tracks()
    tariffs = get_tariffs()
    # Обе трассы работают по самарскому времени.
    now = datetime.now(timezone(timedelta(hours=4))).replace(tzinfo=None)
    error = ""

    # При переходе со страницы трассы или цен берём выбор из адреса.
    form = request.args
    if request.method == "POST":
        form = request.form
        error = check_booking(form, tracks, tariffs, now)
        if not error:
            db = connect_db()
            db.execute("""
                INSERT INTO bookings (name, phone, track_id, tariff_id, ride_date, ride_time)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (form["name"].strip(), form["phone"].strip(), form["track_id"],
                  form["tariff_id"], form["ride_date"], form["ride_time"]))
            db.commit()
            db.close()

            # Перенаправление защищает от повторной записи при обновлении страницы.
            flash("Вы записаны на заезд")
            return redirect("/booking")

    return render_template("booking.html", tracks=tracks, tariffs=tariffs,
                           form=form, error=error, today=now.date())


if __name__ == "__main__":
    app.run()
