"""Simple HTTP API for Mini App admin panel."""
import json
import logging
import traceback
from pathlib import Path
from aiohttp import web

import db

log = logging.getLogger("aromatbot.api")

ADMIN_SECRET = "aromat-admin-2026"
CATALOG_PATH = Path(__file__).resolve().parent.parent / "webapp" / "data" / "catalog.json"

def is_admin_request(request) -> bool:
    token = request.headers.get("X-Admin-Token") or request.query.get("token")
    return token == ADMIN_SECRET

def safe(handler):
    async def wrapper(request):
        try:
            return await handler(request)
        except Exception as e:
            log.exception("API error")
            return web.json_response({"error": str(e), "trace": traceback.format_exc()}, status=500)
    return wrapper

@safe
async def handle_products(request):
    if not is_admin_request(request):
        return web.json_response({"error": "forbidden"}, status=403)
    products = await db.get_products(limit=100)
    return web.json_response(products)

@safe
async def handle_add_product(request):
    if not is_admin_request(request):
        return web.json_response({"error": "forbidden"}, status=403)
    data = await request.json()
    variants = data.get("variants") or []
    price = int(data.get("price") or (variants[0]["price"] if variants else 0))
    pid = await db.add_product(
        data.get("name", "").strip(),
        price,
        data.get("description", ""),
        data.get("photo_url"),
        variants
    )
    return web.json_response({"id": pid})

@safe
async def handle_update_product(request):
    if not is_admin_request(request):
        return web.json_response({"error": "forbidden"}, status=403)
    pid = int(request.match_info["id"])
    data = await request.json()
    fields = {k: v for k, v in data.items() if k in ("name", "price", "description", "photo_url", "variants")}
    if "price" in fields:
        fields["price"] = int(fields["price"])
    await db.update_product(pid, **fields)
    return web.json_response({"ok": True})

@safe
async def handle_delete_product(request):
    if not is_admin_request(request):
        return web.json_response({"error": "forbidden"}, status=403)
    pid = int(request.match_info["id"])
    await db.delete_product(pid)
    return web.json_response({"ok": True})

@safe
async def handle_users(request):
    if not is_admin_request(request):
        return web.json_response({"error": "forbidden"}, status=403)
    users = await db.get_users(limit=100)
    return web.json_response(users)

@safe
async def handle_catalog_search(request):
    if not is_admin_request(request):
        return web.json_response({"error": "forbidden"}, status=403)
    q = (request.query.get("q") or "").lower().strip()
    limit = min(int(request.query.get("limit") or 100), 200)
    if not CATALOG_PATH.exists():
        return web.json_response([])
    try:
        cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return web.json_response([])
    brands = cat.get("brands") or []
    items = cat.get("items") or []
    result = []
    for r in items:
        brand = brands[r[2]] if r[2] < len(brands) else ""
        name = r[3]
        if not q or q in brand.lower() or q in name.lower():
            result.append({
                "id": r[0],
                "brand": brand,
                "name": name,
                "price": r[4],
                "img": r[5],
            })
            if len(result) >= limit:
                break
    return web.json_response(result)

async def start_api():
    app = web.Application()
    app.router.add_get("/api/admin/products", handle_products)
    app.router.add_post("/api/admin/products", handle_add_product)
    app.router.add_patch("/api/admin/products/{id}", handle_update_product)
    app.router.add_delete("/api/admin/products/{id}", handle_delete_product)
    app.router.add_get("/api/admin/users", handle_users)
    app.router.add_get("/api/admin/catalog", handle_catalog_search)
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
