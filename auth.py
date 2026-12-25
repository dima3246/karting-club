"""Вход, регистрация и проверка прав."""
import secrets
from functools import wraps
from flask import Blueprint, abort, flash, g, redirect, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash
from database import get_db

auth = Blueprint("auth", __name__)
ROLES = {"client": "Клиент", "staff": "Сотрудник", "admin": "Администратор"}


@auth.before_app_request
def load_user():
    if request.endpoint == "static":
        return
    # Для POST сверяем скрытое поле формы со случайной строкой в сеансе.
    if "token" not in session:
        session["token"] = secrets.token_hex(16)
    if request.method == "POST" and request.form.get("token") != session["token"]:
        abort(400, "Обновите страницу и повторите действие.")
    g.user = get_db().execute("""
        SELECT users.*, clients.id AS client_id, clients.phone
        FROM users LEFT JOIN clients ON clients.user_id=users.id
        WHERE users.id=? AND active=1
    """, (session.get("user_id"),)).fetchone()


def roles(*allowed):
    """Декоратор перед обработчиком страницы проверяет роль на сервере."""
    def decorate(view):
        @wraps(view)
        def checked(*args, **kwargs):
            if not g.user:
                return redirect("/login")
            if g.user["role"] not in allowed:
                abort(403)
            return view(*args, **kwargs)
        return checked
    return decorate


def account_error(login, password, name):
    if not 3 <= len(login) <= 30 or not login.replace("_", "").isalnum():
        return "Логин должен содержать от 3 до 30 букв, цифр или знаков подчёркивания."
    if not 6 <= len(password) <= 80:
        return "Введите пароль длиной от 6 до 80 символов."
    if not 2 <= len(name) <= 60 or not all(c.isalpha() or c in " -'’" for c in name) or not name[0].isalpha():
        return "Проверьте имя. Нужно от 2 до 60 символов."
    if get_db().execute("SELECT id FROM users WHERE login=?", (login,)).fetchone():
        return "Такой логин уже занят."


def normalize_phone(phone):
    for char in " ()-":
        phone = phone.replace(char, "")
    if phone.startswith("8"):
        phone = "+7" + phone[1:]
    if phone.startswith("+7") and len(phone) == 12 and phone[2:].isdigit() and phone.isascii():
        return phone


@auth.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        db = get_db()
        name = request.form["name"].strip()
        login = request.form["login"].strip().lower()
        password = request.form["password"]
        phone = normalize_phone(request.form["phone"])
        db.execute("BEGIN IMMEDIATE")
        error = account_error(login, password, name)
        if error:
            flash(error, "error")
        elif not phone:
            flash("Введите телефон в формате +7 000 000-00-00.", "error")
        elif db.execute("SELECT id FROM clients WHERE phone=?", (phone,)).fetchone():
            flash("Этот телефон уже зарегистрирован.", "error")
        else:
            result = db.execute("""INSERT INTO users(login,password_hash,name,role)
                                   VALUES (?,?,?,'client')""", (login, generate_password_hash(password), name))
            db.execute("INSERT INTO clients(user_id,phone) VALUES (?,?)", (result.lastrowid, phone))
            db.commit()
            target = session.get("after_login", "/bookings")
            session.clear()
            session["user_id"] = result.lastrowid
            return redirect(target)
        db.rollback()
    return render_template("login.html", register=True)


@auth.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = get_db().execute("SELECT * FROM users WHERE login=? AND active=1",
                                (request.form["login"].strip().lower(),)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form["password"]):
            target = session.get("after_login", "/bookings")
            session.clear()
            session["user_id"] = user["id"]
            return redirect(target if user["role"] == "client" else "/bookings")
        flash("Проверьте логин и пароль или обратитесь к администратору.", "error")
    return render_template("login.html", register=False)


@auth.post("/logout")
def logout():
    session.clear()
    return redirect("/")

