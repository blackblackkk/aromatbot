"""Nota-only price, shipping and idempotency rules. No network or bot calls."""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time

ORIGINS = frozenset({
    "https://notavnotu.shop",
    "https://nota-v-notu-parfum.funnypatch16.chatgpt.site",
})
DELIVERY = frozenset({"Ozon", "Яндекс Доставка", "СДЭК"})
CONTACT = frozenset({"Telegram", "WhatsApp", "Звонок"})
MAX_ITEMS = 40
MAX_BOTTLES = 999
MAX_BODY = 65536
_RECEIPT_TTL = 90 * 86400
_RATE_KEY = secrets.token_bytes(32)

class Rejected(ValueError):
    def __init__(self, status, code):
        super().__init__(code)
        self.status, self.code = status, code

def field(data, key, limit, minimum=0):
    v = data.get(key, "")
    if not isinstance(v, str):
        raise Rejected(400, "invalid_order")
    v = " ".join(v.split())
    if not minimum <= len(v) <= limit:
        raise Rejected(400, "invalid_order")
    return v

def catalog_from_json(raw, digest):
    if not re.fullmatch(r"[a-f0-9]{64}", digest or "") or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), digest):
        raise ValueError("Nota catalog hash mismatch")
    data = json.loads(raw)
    brands, types = data["brands"], data["types"]
    out = {}
    seen = set()
    variant_seen = set()
    for pid, brand_id, name, _, _, variants in data["items"]:
        if type(pid) is not int or pid in seen or type(brand_id) is not int or not 0 <= brand_id < len(brands):
            raise ValueError("Bad product identifier")
        seen.add(pid)
        brand = brands[brand_id]
        if not isinstance(brand,str) or not brand.strip() or not isinstance(name,str) or not name.strip():
            raise ValueError("Bad product label")
        for kind_id, ml, price in variants:
            if type(kind_id) is not int or not 0 <= kind_id < len(types) or type(ml) not in (int,float) or not 0 < ml <= 10000:
                raise ValueError("Bad variant")
            vol = format(ml, ".15g").replace(".", ",")
            title = types[kind_id] + ", " + vol + " мл"
            key = (str(pid), title)
            if key in variant_seen:
                raise ValueError("Duplicate variant")
            variant_seen.add(key)
            # Ambiguous prices remain unavailable for online ordering.
            if isinstance(price, list) and price and all(type(p) is int and p > 0 for p in price):
                continue
            if type(price) is not int or not 0 < price <= 10_000_000:
                raise ValueError("Bad price")
            out[key] = (brand, name, price)
    if not out:
        raise ValueError("Empty catalog")
    return out

def validate(data, catalog):
    if not isinstance(data, dict):
        raise Rejected(400, "invalid_order")
    key = data.get("requestId")
    if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{32}", key):
        raise Rejected(400, "invalid_request_id")
    if data.get("consent") is not True:
        raise Rejected(400, "consent_required")
    promo = field(data, "promo", 32)
    if promo:
        raise Rejected(422, "promo_not_supported")
    order = {
        "name": field(data, "name", 120, 2), "phone": field(data, "phone", 40, 10),
        "city": field(data, "city", 120, 2), "address": field(data, "address", 300),
        "delivery": field(data, "delivery", 120, 1),
        "contact": field(data, "contact", 20, 1), "comment": field(data, "comment", 760),
    }
    digits = re.sub(r"\D", "", order["phone"])
    if order["delivery"] not in DELIVERY or order["contact"] not in CONTACT or not re.fullmatch(r"[+0-9 ()-]+", order["phone"]) or not 10 <= len(digits) <= 15:
        raise Rejected(400, "invalid_order")
    rows = data.get("items")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ITEMS:
        raise Rejected(400, "invalid_items")
    lines, seen, total, count = [], set(), 0, 0
    for row in rows:
        if not isinstance(row, dict):
            raise Rejected(400, "invalid_items")
        pid, variant, qty = row.get("id"), row.get("variant"), row.get("qty")
        if not isinstance(pid,str) or not re.fullmatch(r"-?\d{1,16}",pid) or not isinstance(variant,str) or type(qty) is not int or not 1 <= qty <= MAX_BOTTLES:
            raise Rejected(400, "invalid_items")
        variant_key = (pid, variant)
        if variant_key in seen:
            raise Rejected(400, "duplicate_item")
        seen.add(variant_key)
        value = catalog.get(variant_key)
        if value is None:
            raise Rejected(409, "catalog_changed")
        brand, name, price = value
        if type(row.get("price")) is not int or row["price"] != price:
            raise Rejected(409, "catalog_changed")
        count += qty
        if count > MAX_BOTTLES:
            raise Rejected(400, "invalid_quantity")
        total += price * qty
        lines.append((pid, variant, brand, name, price, qty))
    if type(data.get("total")) is not int or data["total"] != total:
        raise Rejected(409, "catalog_changed")
    order.update(items=lines, total=total, count=count)
    number = "N-" + key[:12].upper()
    lines = sorted(lines, key=lambda x:(x[0],x[1]))
    message = [f"🛍 Нота в ноту · заказ №{number}", "Парфюмерные копии во флаконах", ""]
    message.extend(f"{brand} {name} — {variant}, {qty} × {price} ₽ = {price * qty} ₽" for _,variant,brand,name,price,qty in lines)
    if count >= 2:
        shipping = "free"
        message.extend([f"Товары: {total} ₽", "Доставка: бесплатно", f"Итого: {total} ₽"])
    else:
        shipping = "quote"
        message.extend([f"Сумма товаров: {total} ₽", "Доставка: от 200 ₽; точную стоимость уточняет менеджер"])
    message.extend(["Оплата будет согласована менеджером; заказ ещё не оплачен.", "",
                    f"Покупатель: {order['name']}", f"Телефон: {order['phone']}", f"Связь: {order['contact']}",
                    f"Город: {order['city']}", f"Способ доставки: {order['delivery']}"])
    if order["address"]:
        message.append("Адрес: " + order["address"])
    if order["comment"]:
        message.append("Комментарий покупателя: " + order["comment"])
    text = "\n".join(message)
    if len(text.encode("utf-16-le"))//2 > 4000:
        raise Rejected(413, "order_too_long")
    # Bind request identity to normalized inputs, including server-calculated prices. The order number is not a payment token.
    order["items"] = lines
    normalized = json.dumps(order, sort_keys=True, ensure_ascii=False, separators=(",",":"))
    fingerprint = hashlib.sha256(normalized.encode()).hexdigest()
    phone_key = hmac.new(_RATE_KEY, digits.encode(), hashlib.sha256).hexdigest()
    receipt = {"ok": True, "order": number, "store": "nota", "itemsTotal": total, "shipping": shipping, "payment": "not_paid"}
    return key, fingerprint, phone_key, text, receipt

def initialize(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS nota_receipts (
        id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, phone_key TEXT NOT NULL,
        created INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','sent','uncertain')),
        receipt TEXT NOT NULL
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS nota_receipts_created ON nota_receipts(created)")
    conn.commit()

def reserve(conn, key, fingerprint, phone_key, receipt, now=None):
    """Atomically reserve BEFORE delivery. Never automatically resend an uncertain request."""
    now = int(time.time()) if now is None else now
    conn.execute("BEGIN IMMEDIATE")
    try:
        existing = conn.execute("SELECT fingerprint,state,receipt FROM nota_receipts WHERE id=?", (key,)).fetchone()
        if existing:
            if existing[0] != fingerprint:
                raise Rejected(409, "request_conflict")
            if existing[1] == "sent":
                conn.commit()
                return json.loads(existing[2])
            raise Rejected(503, "delivery_unconfirmed")
        conn.execute("DELETE FROM nota_receipts WHERE created < ?", (now - _RECEIPT_TTL,))
        if conn.execute("SELECT count(*) FROM nota_receipts WHERE created>?", (now-60,)).fetchone()[0] >= 30:
            raise Rejected(429, "rate_limit")
        if conn.execute("SELECT count(*) FROM nota_receipts WHERE created>? AND phone_key=?", (now-60, phone_key)).fetchone()[0] >= 3:
            raise Rejected(429, "rate_limit")
        conn.execute("INSERT INTO nota_receipts VALUES (?,?,?,?,?,?)", (key,fingerprint,phone_key,now,"pending",json.dumps(receipt)))
        conn.commit()
        return None
    except BaseException:
        conn.rollback()
        raise

def finish(conn, key, state):
    if state not in ("sent","uncertain"):
        raise ValueError("Invalid receipt state")
    result = conn.execute("UPDATE nota_receipts SET state=? WHERE id=? AND state='pending'", (state,key))
    conn.commit()
    if result.rowcount != 1:
        raise RuntimeError("Receipt state conflict")
