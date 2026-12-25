"""Выбор времени, личный кабинет и расписание для сотрудников."""
from datetime import datetime, timedelta, timezone
from flask import Blueprint, abort, flash, g, redirect, render_template, request, session
from auth import roles
from database import get_db

booking = Blueprint("booking", __name__)


def now():
    # Самара, Тольятти и Ижевск живут по UTC+4.
    return datetime.now(timezone(timedelta(hours=4))).replace(tzinfo=None)


def free_times(day, minutes, busy):
    """Идём с шагом в 10 минут. Конец одного заезда может совпадать с началом другого."""
    result = []
    start = datetime.combine(day, datetime.min.time()).replace(hour=10)
    closing = start.replace(hour=22)
    current = now()
    while start + timedelta(minutes=minutes) <= closing:
        end = start + timedelta(minutes=minutes)
        free = start > current
        for ride in busy:
            other = datetime.fromisoformat(ride["start"])
            other_end = other + timedelta(minutes=ride["minutes"])
            if start < other_end and other < end:
                free = False
                break
        if free:
            result.append(start.strftime("%H:%M"))
        start += timedelta(minutes=10)
    return result


@booking.route("/booking", methods=["GET", "POST"])
@booking.route("/booking/<int:move_id>", methods=["GET", "POST"])
def choose(move_id=None):
    if not g.user:
        if request.method == "GET" and not move_id:
            session["after_login"] = request.full_path
        return redirect("/login")
    if g.user["role"] != "client":
        return redirect("/bookings")
    db = get_db()
    client = g.user["client_id"]
    # Сначала блокируем запись, потом повторно проверяем свободное время.
    # Так два клиента не займут один карт одновременно.
    if request.method == "POST":
        db.execute("BEGIN IMMEDIATE")

    old = None
    if move_id:
        old = db.execute("""SELECT b.*, k.track_id FROM bookings b JOIN karts k ON k.id=b.kart_id
            WHERE b.id=? AND b.client_id=? AND b.status IN ('Новая','Подтверждена')
            AND NOT EXISTS (SELECT 1 FROM payments WHERE booking_id=b.id)""",
            (move_id, client)).fetchone()
        if not old or old["start"] <= now().isoformat(" ", "minutes"):
            abort(403)

    tracks = db.execute("SELECT * FROM tracks ORDER BY id").fetchall()
    tariffs = db.execute("SELECT * FROM tariffs ORDER BY price").fetchall()
    form = request.form if request.method == "POST" else request.args
    track_id = form.get("track_id", old["track_id"] if old else 1, type=int)
    tariff_id = form.get("tariff_id", old["tariff_id"] if old else 2, type=int)
    tariff = db.execute("SELECT * FROM tariffs WHERE id=?", (tariff_id,)).fetchone()
    selected_track = db.execute("SELECT * FROM tracks WHERE id=?", (track_id,)).fetchone()
    if not tariff or not selected_track:
        abort(400)
    if request.method == "POST" and (form.get("track_id", type=int) != track_id or
                                     form.get("tariff_id", type=int) != tariff_id or "day" not in form):
        abort(400)
    today = now().date()
    default_day = old["start"][:10] if old else str(today + timedelta(days=1))
    try:
        day = datetime.strptime(form.get("day", default_day), "%Y-%m-%d").date()
    except ValueError:
        abort(400)
    if day.year > 9998:
        abort(400)
    if day < today:
        flash("Прошедшую дату выбрать нельзя.", "error")
        return redirect(request.path)

    karts = db.execute("""SELECT * FROM karts WHERE track_id=? AND kind=?
        AND id NOT IN (SELECT kart_id FROM maintenance WHERE ended IS NULL)
        ORDER BY id""", (track_id, tariff["kind"])).fetchall()
    slots = {}
    for kart in karts:
        # Занят либо выбранный карт, либо сам клиент. При переносе пропускаем старую запись.
        busy = db.execute("""SELECT start, minutes FROM bookings
            WHERE date(start)=? AND status!='Отменена' AND id!=?
            AND (kart_id=? OR client_id=?)""", (str(day), move_id or 0, kart["id"], client))
        slots[kart["id"]] = free_times(day, tariff["minutes"], busy.fetchall())

    if request.method == "POST":
        kart = form.get("kart_id", type=int)
        time = form.get("time")
        if time not in slots.get(kart, []):
            db.rollback()
            flash("Это время или карт уже недоступны. Выберите другой вариант.", "error")
        elif form.get("price", type=int) != tariff["price"] or form.get("minutes", type=int) != tariff["minutes"]:
            db.rollback()
            flash("Тариф изменился. Проверьте стоимость и время.", "error")
        else:
            values = (kart, tariff_id, f"{day} {time}", tariff["minutes"], tariff["price"])
            if old:
                db.execute("""UPDATE bookings SET kart_id=?, tariff_id=?, start=?, minutes=?,
                              price=?, status='Новая' WHERE id=?""", (*values, move_id))
            else:
                db.execute("""INSERT INTO bookings(kart_id,tariff_id,start,minutes,price,client_id)
                              VALUES (?,?,?,?,?,?)""", (*values, client))
            db.commit()
            flash("Запись изменена." if old else "Вы записаны на заезд.")
            return redirect("/bookings")
    return render_template("booking.html", tracks=tracks, track_id=track_id, tariffs=tariffs,
                           tariff=tariff, karts=karts, slots=slots, day=day, today=today, old=old,
                           selected_track=selected_track)


@booking.get("/bookings")
@roles("client", "staff", "admin")
def schedule():
    db = get_db()
    sql = """SELECT b.*, u.name, c.phone, t.name AS track, k.model, f.name AS tariff,
                    p.id AS paid, v.rating, v.comment
             FROM bookings b JOIN clients c ON c.id=b.client_id JOIN users u ON u.id=c.user_id
             JOIN karts k ON k.id=b.kart_id JOIN tracks t ON t.id=k.track_id
             JOIN tariffs f ON f.id=b.tariff_id LEFT JOIN payments p ON p.booking_id=b.id
             LEFT JOIN rides r ON r.booking_id=b.id LEFT JOIN reviews v ON v.ride_id=r.id
             WHERE 1=1"""
    params = []
    if g.user["role"] == "client":
        sql += " AND c.id=?"
        params.append(g.user["client_id"])
    if request.args.get("day"):
        sql += " AND date(b.start)=?"
        params.append(request.args["day"])
    if request.args.get("track"):
        sql += " AND t.id=?"
        params.append(request.args["track"])
    sql += " ORDER BY b.status IN ('Завершена','Отменена'), b.start"
    return render_template("bookings.html", rows=db.execute(sql, params).fetchall(),
                           tracks=db.execute("SELECT * FROM tracks").fetchall(),
                           current=now().isoformat(" ", "minutes"))


@booking.post("/bookings/<int:number>/<action>")
@roles("client", "staff", "admin")
def change(number, action):
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("""SELECT b.*, p.id AS paid, r.id AS ride, v.id AS review,
        datetime(b.start, '+' || b.minutes || ' minutes') AS finish
        FROM bookings b LEFT JOIN payments p ON p.booking_id=b.id
        LEFT JOIN rides r ON r.booking_id=b.id LEFT JOIN reviews v ON v.ride_id=r.id
        WHERE b.id=?""", (number,)).fetchone()
    if not row:
        abort(404)
    staff = g.user["role"] in ("staff", "admin")
    if not staff and row["client_id"] != g.user["client_id"]:
        abort(403)
    stamp = now().isoformat(" ", "minutes")
    status = row["status"]
    if action == "cancel" and status in ("Новая", "Подтверждена") and not row["paid"] and (staff or row["start"] > stamp):
        status = "Отменена"
    elif action == "confirm" and staff and status == "Новая":
        status = "Подтверждена"
    elif action == "pay" and staff and status == "Подтверждена" and not row["paid"]:
        db.execute("INSERT INTO payments(booking_id,employee_id,amount,paid) VALUES (?,?,?,?)",
                   (number, g.user["id"], row["price"], stamp))
    elif action == "finish" and staff and status == "Подтверждена" and row["paid"]:
        if row["finish"][:16] > stamp:
            flash("Дождитесь окончания заезда.", "error")
            return redirect("/bookings")
        db.execute("INSERT INTO rides(booking_id,employee_id,finished) VALUES (?,?,?)",
                   (number, g.user["id"], stamp))
        status = "Завершена"
    elif action == "review" and not staff and row["ride"] and not row["review"]:
        rating = request.form.get("rating", type=int)
        comment = request.form["comment"].strip()
        if rating not in range(1, 6) or not 1 <= len(comment) <= 300:
            abort(400)
        db.execute("INSERT INTO reviews(ride_id,rating,comment) VALUES (?,?,?)", (row["ride"], rating, comment))
    else:
        abort(403)
    db.execute("UPDATE bookings SET status=? WHERE id=?", (status, number))
    db.commit()
    flash("Изменения сохранены.")
    return redirect("/bookings")
