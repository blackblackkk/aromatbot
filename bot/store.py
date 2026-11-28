"""Заказы и покупатели в SQLite."""
import sqlite3

import config

STATUSES = {
    "new": "🆕 Новый",
    "accepted": "✅ Принят",
    "shipped": "🚚 Отправлен",
    "done": "🎉 Доставлен",
    "cancelled": "✖️ Отменён",
}

_db = sqlite3.connect(config.DB_PATH)
_db.row_factory = sqlite3.Row
_db.executescript("""
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY, user_id INTEGER, username TEXT,
    name TEXT, phone TEXT, delivery TEXT, address TEXT, comment TEXT,
    items_total INTEGER, delivery_cost INTEGER, total INTEGER,
    status TEXT DEFAULT 'new', created_at TEXT DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS order_items (
    order_id INTEGER, product_id INTEGER, product TEXT, variant TEXT, price INTEGER, qty INTEGER
);
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);
""")


def touch_user(uid: int, username: str | None, first_name: str | None) -> None:
    _db.execute("INSERT INTO users(user_id, username, first_name) VALUES (?, ?, ?) ON CONFLICT(user_id) "
                "DO UPDATE SET username = excluded.username, first_name = excluded.first_name", (uid, username, first_name))
    _db.commit()


def create_order(o: dict) -> int:
    cur = _db.execute(
        "INSERT INTO orders(user_id, username, name, phone, delivery, address, comment, items_total, delivery_cost, total) "
        "VALUES (:user_id, :username, :name, :phone, :delivery, :address, :comment, :items_total, :delivery_cost, :total)", o)
    oid = cur.lastrowid
    _db.executemany("INSERT INTO order_items VALUES (?, ?, ?, ?, ?, ?)",
                    [(oid, i["id"], i["product"], i["variant"], i["price"], i["qty"]) for i in o["items"]])
    _db.commit()
    return oid


def order(oid: int) -> dict | None:
    row = _db.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
    if not row:
        return None
    o = dict(row)
    o["items"] = [dict(r) for r in _db.execute("SELECT * FROM order_items WHERE order_id = ?", (oid,))]
    return o


def set_status(oid: int, status: str) -> None:
    _db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, oid))
    _db.commit()


def user_orders(uid: int, limit: int = 10) -> list[dict]:
    return [dict(r) for r in _db.execute("SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?", (uid, limit))]


def recent(limit: int = 15) -> list[dict]:
    return [dict(r) for r in _db.execute("SELECT * FROM orders ORDER BY id DESC LIMIT ?", (limit,))]


def stats() -> dict:
    q = lambda sql: _db.execute(sql).fetchone()[0]  # noqa: E731
    return {
        "users": q("SELECT COUNT(*) FROM users"),
        "orders": q("SELECT COUNT(*) FROM orders"),
        "today": q("SELECT COUNT(*) FROM orders WHERE date(created_at) = date('now', 'localtime')"),
        "revenue": q("SELECT COALESCE(SUM(total), 0) FROM orders WHERE status != 'cancelled'"),
    }
