-- Роль хранится в учётной записи. Телефон нужен только клиенту.
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    login TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('client','staff','admin')),
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE clients (
    id INTEGER PRIMARY KEY,
    user_id INTEGER UNIQUE NOT NULL REFERENCES users(id),
    phone TEXT UNIQUE NOT NULL
);
CREATE TABLE tracks (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    city TEXT NOT NULL,
    address TEXT NOT NULL,
    length INTEGER NOT NULL CHECK(length > 0),
    summary TEXT NOT NULL,
    description TEXT NOT NULL,
    image TEXT NOT NULL,
    lat REAL NOT NULL, lon REAL NOT NULL
);
CREATE TABLE tariffs (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    minutes INTEGER NOT NULL CHECK(minutes BETWEEN 10 AND 120 AND minutes % 10 = 0),
    price INTEGER NOT NULL CHECK(price > 0),
    description TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('детский','взрослый'))
);
CREATE TABLE karts (
    id INTEGER PRIMARY KEY,
    model TEXT NOT NULL,
    power INTEGER NOT NULL CHECK(power > 0),
    track_id INTEGER NOT NULL REFERENCES tracks(id),
    kind TEXT NOT NULL CHECK(kind IN ('детский','взрослый')),
    UNIQUE(track_id, model)
);
-- Трассу узнаём по карту. Цену и длительность фиксируем при записи.
CREATE TABLE bookings (
    id INTEGER PRIMARY KEY,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    kart_id INTEGER NOT NULL REFERENCES karts(id),
    tariff_id INTEGER NOT NULL REFERENCES tariffs(id),
    start TEXT NOT NULL,
    minutes INTEGER NOT NULL,
    price INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'Новая'
        CHECK(status IN ('Новая','Подтверждена','Завершена','Отменена'))
);
CREATE TABLE rides (
    id INTEGER PRIMARY KEY,
    booking_id INTEGER UNIQUE NOT NULL REFERENCES bookings(id),
    employee_id INTEGER NOT NULL REFERENCES users(id),
    finished TEXT NOT NULL
);
CREATE TABLE payments (
    id INTEGER PRIMARY KEY,
    booking_id INTEGER UNIQUE NOT NULL REFERENCES bookings(id),
    employee_id INTEGER NOT NULL REFERENCES users(id),
    amount INTEGER NOT NULL CHECK(amount > 0),
    paid TEXT NOT NULL
);
CREATE TABLE maintenance (
    id INTEGER PRIMARY KEY,
    kart_id INTEGER NOT NULL REFERENCES karts(id),
    employee_id INTEGER NOT NULL REFERENCES users(id),
    reason TEXT NOT NULL,
    started TEXT NOT NULL,
    ended TEXT
);
CREATE UNIQUE INDEX one_repair ON maintenance(kart_id) WHERE ended IS NULL;
CREATE TABLE reviews (
    id INTEGER PRIMARY KEY,
    ride_id INTEGER UNIQUE NOT NULL REFERENCES rides(id),
    rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
    comment TEXT NOT NULL
);
