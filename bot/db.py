"""SQLite storage for admin products and user activity."""
import aiosqlite
import json
from pathlib import Path
from datetime import datetime

DB_PATH = Path(__file__).resolve().parent / "admin.db"

async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                price INTEGER NOT NULL DEFAULT 0,
                description TEXT DEFAULT '',
                photo_url TEXT,
                variants TEXT DEFAULT '[]',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # safe migrations
        for col, typ in [("photo_url", "TEXT"), ("variants", "TEXT DEFAULT '[]'")]:
            try:
                await db.execute(f"ALTER TABLE products ADD COLUMN {col} {typ}")
            except Exception:
                pass
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                last_name TEXT,
                last_activity TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.commit()

async def add_product(name: str, price: int, description: str = "", photo_url: str = None, variants: list = None) -> int:
    variants = variants or []
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "INSERT INTO products (name, price, description, photo_url, variants) VALUES (?, ?, ?, ?, ?)",
            (name, price, description, photo_url, json.dumps(variants, ensure_ascii=False))
        )
        await db.commit()
        return cur.lastrowid

async def update_product(pid: int, **fields):
    if not fields:
        return
    if "variants" in fields and isinstance(fields["variants"], list):
        fields["variants"] = json.dumps(fields["variants"], ensure_ascii=False)
    sets = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [pid]
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE products SET {sets}, updated_at = CURRENT_TIMESTAMP WHERE id = ?", values)
        await db.commit()

async def delete_product(pid: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM products WHERE id = ?", (pid,))
        await db.commit()

async def get_products(limit: int = 50, offset: int = 0):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM products ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)
        )
        rows = []
        for r in await cur.fetchall():
            d = dict(r)
            try:
                d["variants"] = json.loads(d.get("variants") or "[]")
            except Exception:
                d["variants"] = []
            d.setdefault("photo_url", None)
            rows.append(d)
        return rows

async def get_product(pid: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM products WHERE id = ?", (pid,))
        row = await cur.fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            d["variants"] = json.loads(d.get("variants") or "[]")
        except Exception:
            d["variants"] = []
        d.setdefault("photo_url", None)
        return d

async def upsert_user(user_id: int, username: str = None, first_name: str = None, last_name: str = None):
    now = datetime.utcnow().isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO users (user_id, username, first_name, last_name, last_activity)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name,
                last_name = excluded.last_name,
                last_activity = excluded.last_activity
        """, (user_id, username, first_name, last_name, now))
        await db.commit()

async def get_users(limit: int = 100):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM users ORDER BY last_activity DESC LIMIT ?", (limit,)
        )
        return [dict(r) for r in await cur.fetchall()]
