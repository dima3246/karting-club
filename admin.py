"""Страницы сотрудников и администратора."""
import sqlite3
from flask import Blueprint, abort, flash, g, redirect, render_template, request
from werkzeug.security import generate_password_hash
from auth import account_error, roles
from database import get_db
from booking import now

admin = Blueprint("admin", __name__)


@admin.route("/garage", methods=["GET", "POST"])
@roles("staff", "admin")
def garage():
    db = get_db()
    if request.method == "POST":
        db.execute("BEGIN IMMEDIATE")
        kart = request.form.get("kart", type=int)
        stamp = now().isoformat(" ", "minutes")
        if not db.execute("SELECT id FROM karts WHERE id=?", (kart,)).fetchone():
            abort(404)
        if request.form["action"] not in ("return", "repair"):
            abort(400)
        if request.form["action"] == "return":
            db.execute("UPDATE maintenance SET ended=? WHERE kart_id=? AND ended IS NULL", (stamp, kart))
        else:
            reason = request.form["reason"].strip()
            if not 1 <= len(reason) <= 100:
                abort(400)
            if db.execute("""SELECT 1 FROM bookings WHERE kart_id=?
                             AND status IN ('Новая','Подтверждена')""", (kart,)).fetchone():
                flash("Сначала разберите активные записи на этот карт.", "error")
                return redirect("/garage")
            db.execute("""INSERT OR IGNORE INTO maintenance(kart_id,employee_id,reason,started)
                          VALUES (?,?,?,?)""", (kart, g.user["id"], reason, stamp))
        db.commit()
        return redirect("/garage")
    rows = db.execute("""SELECT k.*, t.name, m.reason FROM karts k JOIN tracks t ON t.id=k.track_id
                         LEFT JOIN maintenance m ON m.kart_id=k.id AND m.ended IS NULL ORDER BY t.id,k.id""")
    return render_template("garage.html", rows=rows)


@admin.route("/users", methods=["GET", "POST"])
@roles("admin")
def users():
    db = get_db()
    if request.method == "POST":
        db.execute("BEGIN IMMEDIATE")
        if "toggle" in request.form:
            db.execute("UPDATE users SET active=1-active WHERE id=? AND role!='admin'", (request.form["toggle"],))
        else:
            login = request.form["login"].strip().lower()
            name = request.form["name"].strip()
            password = request.form["password"]
            error = account_error(login, password, name)
            if error:
                flash(error, "error")
                return redirect("/users")
            db.execute("""INSERT INTO users(login,password_hash,name,role) VALUES (?,?,?,'staff')""",
                       (login, generate_password_hash(password), name))
        db.commit()
        return redirect("/users")
    return render_template("users.html", rows=db.execute("SELECT id, login, name, role, active FROM users"))


@admin.get("/admin")
@roles("admin")
def reports():
    db = get_db()
    # Считаем только отмеченные оплаты. У каждой записи не больше одной оплаты.
    revenue = db.execute("""SELECT t.name, COUNT(p.id), COALESCE(SUM(p.amount),0)
        FROM tracks t LEFT JOIN karts k ON k.track_id=t.id
        LEFT JOIN bookings b ON b.kart_id=k.id LEFT JOIN payments p ON p.booking_id=b.id
        GROUP BY t.id ORDER BY t.id""").fetchall()
    popular = db.execute("""SELECT f.name, COUNT(r.id) AS total FROM tariffs f
        LEFT JOIN bookings b ON b.tariff_id=f.id LEFT JOIN rides r ON r.booking_id=b.id
        GROUP BY f.id ORDER BY total DESC""").fetchall()
    usage = db.execute("""SELECT t.city, k.model, COALESCE(SUM(b.minutes),0) AS total
        FROM karts k JOIN tracks t ON k.track_id=t.id
        LEFT JOIN bookings b ON b.kart_id=k.id AND b.status='Завершена'
        GROUP BY k.id ORDER BY total DESC""").fetchall()
    regulars = db.execute("""SELECT COUNT(*) FROM (SELECT client_id FROM bookings
        WHERE status='Завершена' GROUP BY client_id HAVING COUNT(*)>=2)""").fetchone()[0]
    return render_template("admin.html", revenue=revenue, popular=popular, usage=usage, regulars=regulars)


def read_fields(section):
    form = request.form
    if section == "tracks":
        values = {key: form[key].strip() for key in ("name","city","address","summary","description","image")}
        values["length"] = int(form["length"])
        values["lat"] = float(form["lat"])
        values["lon"] = float(form["lon"])
        if not (-90 <= values["lat"] <= 90 and -180 <= values["lon"] <= 180):
            raise ValueError
        if values["image"] not in ("race.jpg","samara.jpg","togliatti.jpg","izhevsk.jpg"):
            raise ValueError
    elif section == "tariffs":
        values = dict(name=form["name"].strip(), minutes=int(form["minutes"]), price=int(form["price"]),
                      description=form["description"].strip(), kind=form["kind"])
    else:
        values = dict(model=form["model"].strip(), power=int(form["power"]),
                      track_id=int(form["track_id"]), kind=form["kind"])
    for value in values.values():
        if isinstance(value, str) and not 1 <= len(value) <= 500:
            raise ValueError
        if isinstance(value, int) and not 1 <= value <= 1000000:
            raise ValueError
    return values


@admin.route("/edit/<section>", methods=["GET","POST"])
@admin.route("/edit/<section>/<int:number>", methods=["GET","POST"])
@roles("admin")
def edit(section, number=None):
    # Имена таблиц и полей задаём сами. Значения из формы передаём через ?.
    titles = {"tracks": "Трассы", "tariffs": "Тарифы", "karts": "Карты"}
    if section not in titles:
        abort(404)
    db = get_db()
    if request.method == "POST":
        db.execute("BEGIN IMMEDIATE")
    item = db.execute(f"SELECT * FROM {section} WHERE id=?", (number,)).fetchone()
    if number is not None and not item:
        abort(404)
    if request.method == "POST":
        try:
            values = read_fields(section)
            if item and section == "karts" and (values["track_id"] != item["track_id"] or values["kind"] != item["kind"]):
                if db.execute("SELECT id FROM bookings WHERE kart_id=?", (number,)).fetchone():
                    flash("У карта с записями нельзя менять трассу или тип.", "error")
                    return redirect(request.path)
            if item:
                fields = ", ".join(key + "=?" for key in values)
                db.execute(f"UPDATE {section} SET {fields} WHERE id=?", (*values.values(), number))
            else:
                fields = ", ".join(values)
                marks = ", ".join("?" for key in values)
                db.execute(f"INSERT INTO {section} ({fields}) VALUES ({marks})", tuple(values.values()))
            db.commit()
            flash("Сохранено.")
            return redirect("/edit/" + section)
        except (ValueError, sqlite3.IntegrityError):
            db.rollback()
            flash("Проверьте значения полей. Возможно, такое название уже есть.", "error")
    rows = db.execute(f"SELECT * FROM {section} ORDER BY id").fetchall()
    tracks = db.execute("SELECT * FROM tracks").fetchall()
    return render_template("edit.html", title=titles[section], section=section, rows=rows,
                           item=item or {}, tracks=tracks)
