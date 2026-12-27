"""Dedicated Nota checkout endpoint, isolated from the Aromatno catalog and routes."""
import asyncio
import functools
import json
import logging
import os
from pathlib import Path
import sqlite3

from aiogram import Bot
from aiohttp import web

import config
import db
import nota_checkout as rules

log = logging.getLogger(__name__)

def json_error(status, code):
    headers = {"Cache-Control":"no-store"}
    if status == 429:
        headers["Retry-After"] = "60"
    return web.json_response({"ok":False,"error":code}, status=status, headers=headers)

@functools.lru_cache(maxsize=2)
def load_catalog(path, sha256):
    return rules.catalog_from_json(Path(path).read_bytes(), sha256)

def settings():
    if os.getenv("NOTA_CHECKOUT_ENABLED") != "1" or not config.BOT_TOKEN or not config.ORDERS_CHAT_ID:
        raise ValueError("Nota checkout not configured")
    path = os.getenv("NOTA_CATALOG_PATH","")
    sha = os.getenv("NOTA_CATALOG_SHA256","")
    receipt_db = os.getenv("NOTA_ORDER_DB","")
    if not Path(path).is_absolute() or not Path(receipt_db).is_absolute() or not Path(receipt_db).parent.is_dir() or Path(receipt_db).resolve() == Path(db.DB_PATH).resolve():
        raise ValueError("Nota checkout paths not configured")
    parent = Path(receipt_db).parent
    if not os.access(parent,os.W_OK) or (Path(receipt_db).exists() and (not Path(receipt_db).is_file() or not os.access(receipt_db,os.W_OK))):
        raise ValueError("Nota receipt store unavailable")
    return load_catalog(path,sha), receipt_db, sha

def database_reserve(path, key, fingerprint, phone_key, receipt):
    conn = sqlite3.connect(path, timeout=5)
    try:
        rules.initialize(conn)
        return rules.reserve(conn,key,fingerprint,phone_key,receipt)
    finally:
        conn.close()

def database_finish(path,key,state):
    conn = sqlite3.connect(path, timeout=5)
    try:
        rules.finish(conn,key,state)
    finally:
        conn.close()

def cors_headers(request):
    origin = request.headers.get("Origin")
    if origin not in rules.ORIGINS:
        return None
    return {"Access-Control-Allow-Origin":origin, "Access-Control-Allow-Methods":"GET, POST, OPTIONS",
            "Access-Control-Allow-Headers":"Content-Type", "Vary":"Origin", "Cache-Control":"no-store",
            "X-Content-Type-Options":"nosniff"}

@web.middleware
async def cors(request,handler):
    """Only intercept this new endpoint; leave existing website/API middleware untouched."""
    if request.path not in ("/api/nota/order","/api/nota/status"):
        return await handler(request)
    headers = cors_headers(request)
    if headers is None:
        return json_error(403,"origin_denied")
    if request.method == "OPTIONS":
        return web.Response(status=204,headers=headers)
    try:
        response = await handler(request)
    except web.HTTPException as exc:
        response = json_error(exc.status,"request_rejected")
    response.headers.update(headers)
    return response

async def status(request):
    try:
        catalog, _, digest = await asyncio.to_thread(settings)
    except (OSError,ValueError,TypeError,KeyError):
        return json_error(503,"not_configured")
    return web.json_response({"ok":True,"store":"nota","catalogSha256":digest,"variants":len(catalog)})

async def checkout(request):
    if request.content_type != "application/json":
        return json_error(415,"invalid_content_type")
    if request.content_length is None or request.content_length > rules.MAX_BODY:
        return json_error(413,"order_too_long")
    try:
        catalog, path, _ = await asyncio.to_thread(settings)
    except (OSError,ValueError,TypeError,KeyError):
        return json_error(503,"not_configured")
    try:
        data = await request.json()
        key, fingerprint, phone_key, text, receipt = rules.validate(data,catalog)
        prior = await asyncio.to_thread(database_reserve,path,key,fingerprint,phone_key,receipt)
        if prior is not None:
            return web.json_response(prior)
    except rules.Rejected as exc:
        return json_error(exc.status,exc.code)
    except (json.JSONDecodeError,UnicodeDecodeError):
        return json_error(400,"invalid_order")
    except sqlite3.Error:
        log.warning("Nota receipt reservation failed")
        return json_error(503,"receipt_unavailable")

    # The user selected the existing orders chat. Brand and total are server-generated.
    # No customer payment action or message to customer is issued.
    try:
        async with Bot(config.BOT_TOKEN) as bot:
            result = await bot.send_message(config.ORDERS_CHAT_ID,text,parse_mode=None,
                                            disable_web_page_preview=True,request_timeout=15)
            if not getattr(result,"message_id",None):
                raise RuntimeError("No Telegram acknowledgement")
    except Exception:
        try:
            await asyncio.to_thread(database_finish,path,key,"uncertain")
        except Exception:
            pass  # pending already safely prohibits retry
        log.warning("Nota order delivery unconfirmed")
        return json_error(503,"delivery_unconfirmed")
    try:
        await asyncio.to_thread(database_finish,path,key,"sent")
    except Exception:
        # Receipt is already reserved before the message; do not send twice.
        log.warning("Nota receipt persistence failed after acknowledgement")
        return json_error(503,"delivery_unconfirmed")
    return web.json_response(receipt)

def register(app):
    app.router.add_get("/api/nota/status",status)
    app.router.add_post("/api/nota/order",checkout)
    # Wildcard method permits preflight middleware, but real handlers only accept GET/POST above.
    app.router.add_route("OPTIONS","/api/nota/status",status)
    app.router.add_route("OPTIONS","/api/nota/order",checkout)
