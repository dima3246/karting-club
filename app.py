"""Общедоступные страницы. Каждый модуль добавляет свои маршруты во Flask."""
import secrets
from markupsafe import Markup
from flask import Flask, render_template, request, session
from database import close_db, get_db, check_database
from project_api import weather
from auth import auth, ROLES
from booking import booking
from admin import admin

app = Flask(__name__)
app.secret_key = secrets.token_hex(32)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.teardown_appcontext(close_db)
app.register_blueprint(auth)
app.register_blueprint(booking)
app.register_blueprint(admin)
app.jinja_env.globals["roles"] = ROLES


@app.errorhandler(400)
def invalid(error):
    return render_template("error.html", message="Обновите страницу и проверьте данные формы."), 400


@app.errorhandler(403)
def forbidden(error):
    return render_template("error.html", message="Проверьте права доступа и текущий статус записи."), 403


@app.template_global()
def csrf():
    return Markup('<input type="hidden" name="token" value="{}">').format(session["token"])


with app.app_context():
    check_database()


def get_tracks():
    return get_db().execute("SELECT * FROM tracks ORDER BY id").fetchall()


def get_tariffs():
    return get_db().execute("SELECT * FROM tariffs ORDER BY price").fetchall()


@app.get("/")
def index():
    return render_template("index.html", tracks=get_tracks(), tariffs=get_tariffs())


@app.get("/tracks")
def tracks():
    return render_template("tracks.html", tracks=get_tracks())


@app.get("/tracks/<int:track_id>")
def track(track_id):
    db = get_db()
    row = db.execute("SELECT * FROM tracks WHERE id=?", (track_id,)).fetchone()
    if not row:
        return render_template("404.html"), 404

    # Запрашиваем погоду только по кнопке. Адрес и телефон клиента не нужны.
    extra = None
    if request.args.get("extra") == "1":
        extra = weather(row["lat"], row["lon"])

    reviews = db.execute("""
        SELECT v.rating, v.comment FROM reviews v
        JOIN rides r ON r.id=v.ride_id JOIN bookings b ON b.id=r.booking_id
        JOIN karts k ON k.id=b.kart_id WHERE k.track_id=?
        ORDER BY v.id DESC LIMIT 5
    """, (track_id,)).fetchall()
    return render_template("track.html", track=row, extra=extra, tariffs=get_tariffs(), reviews=reviews)


@app.get("/prices")
def prices():
    return render_template("prices.html", tariffs=get_tariffs())


@app.get("/contacts")
def contacts():
    return render_template("contacts.html", tracks=get_tracks())


if __name__ == "__main__":
    app.run(port=5083)

