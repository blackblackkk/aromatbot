"""Simple HTTP API for Mini App admin panel."""
import json
import logging
from aiohttp import web

import config
import db

log = logging.getLogger("aromatbot.api")

ADMIN_SECRET = "aromat-admin-2026"  # simple shared secret; can be moved to .env later

def is_admin_request(request) -> bool:
    token = request.headers.get("X-Admin-Token") or request.query.get("token")
    return token == ADMIN_SECRET

async def handle_products(request):
    if not is_admin_request(request):
        return web.json_response({"error": "forbidden"}, status=403)
    products = await db.get_products(limit=100)
    return web.json_response(products)

async def handle_add_product(request):
    if not is_admin_request(request):
        return web.json_response({"error": "forbidden"}, status=403)
    data = await request.json()
    pid = await db.add_product(
        data.get("name", "").strip(),
        int(data.get("price", 0)),
        data.get("description", ""),
        data.get("photo_file_id")
    )
    return web.json_response({"id": pid})

async def handle_update_product(request):
    if not is_admin_request(request):
        return web.json_response({"error": "forbidden"}, status=403)
    pid = int(request.match_info["id"])
    data = await request.json()
    fields = {k: v for k, v in data.items() if k in ("name", "price", "description", "photo_file_id")}
    if "price" in fields:
        fields["price"] = int(fields["price"])
    await db.update_product(pid, **fields)
    return web.json_response({"ok": True})

async def handle_delete_product(request):
    if not is_admin_request(request):
        return web.json_response({"error": "forbidden"}, status=403)
    pid = int(request.match_info["id"])
    await db.delete_product(pid)
    return web.json_response({"ok": True})

async def handle_users(request):
    if not is_admin_request(request):
        return web.json_response({"error": "forbidden"}, status=403)
    users = await db.get_users(limit=100)
    return web.json_response(users)

async def start_api():
    app = web.Application()
    app.router.add_get("/api/admin/products", handle_products)
    app.router.add_post("/api/admin/products", handle_add_product)
    app.router.add_patch("/api/admin/products/{id}", handle_update_product)
    app.router.add_delete("/api/admin/products/{id}", handle_delete_product)
    app.router.add_get("/api/admin/users", handle_users)
    # CORS for Mini App
    async def cors_middleware(request, handler):
        if request.method == "OPTIONS":
            resp = web.Response()
        else:
            resp = await handler(request)
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Admin-Token"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
        return resp
    app.middlewares.append(cors_middleware)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", 8080)
    await site.start()
    log.info("Admin API listening on :8080")
