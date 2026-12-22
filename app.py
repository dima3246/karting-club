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
    # Выбираем все трассы по порядку.
    tracks = db.execute("SELECT * FROM tracks ORDER BY id").fetchall()
    db.close()
    return tracks


def get_tariffs():
    db = connect_db()
    # Сначала показываем самые дешёвые тарифы.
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


# Приводим номера с 8 и +7 к одному виду, чтобы не создавать дубликаты.
def normalize_phone(phone):
    for symbol in " ()-":
        phone = phone.replace(symbol, "")
    if phone.startswith("8"):
        phone = "+7" + phone[1:]
    return phone


# Проверяем поля формы на сервере. Возвращаем текст ошибки или пустую строку.
def check_booking(form, tracks, tariffs, karts, now, db):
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
    phone = normalize_phone(phone)
    if not phone.startswith("+7"):
        return "Начните номер с +7 или 8."
    if len(phone) != 12 or not phone.isascii() or not phone[2:].isdigit():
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

    # Проверяем выбор заново, даже если страницу открыли до поломки карта.
    found = False
    for kart in karts:
        if str(kart["id"]) == form.get("kart_id"):
            found = True
    if not found:
        return "Выберите исправный карт из списка."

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

    # Находим другие заезды на этом карте в выбранный день.
    rides = db.execute("""
        SELECT bookings.time, tariffs.minutes
        FROM bookings JOIN tariffs ON bookings.tariff_id = tariffs.id
        WHERE bookings.kart_id = ? AND bookings.date = ?
    """, (form["kart_id"], date)).fetchall()
    end = start + timedelta(minutes=minutes)
    for ride in rides:
        ride_start = datetime.strptime(date + " " + ride["time"], "%Y-%m-%d %H:%M")
        ride_end = ride_start + timedelta(minutes=ride["minutes"])
        if start < ride_end and ride_start < end:
            return "На это время карт уже занят. Выберите другой карт или время."
    return ""


@app.route("/booking", methods=["GET", "POST"])
def booking():
    tracks = get_tracks()
    tariffs = get_tariffs()
    db = connect_db()
    if request.method == "POST":
        # Пока проверяем и сохраняем заезд, другая запись подождёт.
        db.execute("BEGIN IMMEDIATE")
    # В форму попадают только исправные карты.
    karts = db.execute("SELECT * FROM karts WHERE status = 'исправен' ORDER BY id").fetchall()
    # Во всех трёх городах местное время — UTC+4.
    now = datetime.now(timezone(timedelta(hours=4))).replace(tzinfo=None)
    error = ""

    # При переходе со страницы трассы или цен берём выбор из адреса.
    form = request.args
    if request.method == "POST":
        form = request.form
        error = check_booking(form, tracks, tariffs, karts, now, db)
        if not error:
            phone = normalize_phone(form["phone"].strip())
            # Ищем клиента по телефону.
            client = db.execute("SELECT id FROM clients WHERE phone = ?", (phone,)).fetchone()
            if client is None:
                # Для нового клиента берём id только что добавленной строки.
                result = db.execute("INSERT INTO clients (name, phone) VALUES (?, ?)",
                                    (form["name"].strip(), phone))
                client_id = result.lastrowid
            else:
                client_id = client["id"]

            # В заявке храним номера связанных записей, дату и время.
            db.execute("""
                INSERT INTO bookings (client_id, track_id, tariff_id, kart_id, date, time)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (client_id, form["track_id"], form["tariff_id"], form["kart_id"],
                  form["ride_date"], form["ride_time"]))
            db.commit()
            db.close()

            # Перенаправление защищает от повторной записи при обновлении страницы.
            flash("Вы записаны на заезд")
            return redirect("/booking")

    db.close()
    return render_template("booking.html", tracks=tracks, tariffs=tariffs, karts=karts,
                           form=form, error=error, today=now.date())


@app.route("/bookings", methods=["GET", "POST"])
def bookings():
    # Имена и телефоны можно просматривать только с этого компьютера.
    if request.remote_addr not in ("127.0.0.1", "::1"):
        return "Страница доступна только локально.", 403

    db = connect_db()
    if request.method == "POST":
        # После подтверждения удаляем только заявку. Клиент остаётся в базе.
        db.execute("DELETE FROM bookings WHERE id = ?", (request.form.get("confirm"),))
        db.commit()
        db.close()
        return redirect("/bookings")

    # JOIN подставляет данные клиента, трассы, тарифа и карта по их id.
    rows = db.execute("""
        SELECT bookings.id, clients.name, clients.phone, tracks.name AS track,
               tariffs.name AS tariff, karts.model, bookings.date, bookings.time
        FROM bookings
        JOIN clients ON bookings.client_id = clients.id
        JOIN tracks ON bookings.track_id = tracks.id
        JOIN tariffs ON bookings.tariff_id = tariffs.id
        JOIN karts ON bookings.kart_id = karts.id
        ORDER BY bookings.date, bookings.time, bookings.id
    """).fetchall()
    db.close()
    return render_template("bookings.html", bookings=rows, delete_id=request.args.get("delete"))


if __name__ == "__main__":
    app.run()
