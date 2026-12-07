import website
import reminders
import secrets
import time
from aiohttp import web
from aiogram.utils.web_app import safe_parse_webapp_init_data
import config
import db
from catalog_rules import allows_volume

@web.middleware
async def cors(request, handler):
    try:
        response = web.Response() if request.method == "OPTIONS" else await handler(request)
    except web.HTTPException as exc:
        response = web.Response(status=exc.status,text=exc.text,headers=exc.headers)
    response.headers.update({"Access-Control-Allow-Origin":"*",
        "Access-Control-Allow-Headers":"Content-Type, X-Telegram",
        "Access-Control-Allow-Methods":"GET, POST, PATCH, DELETE, OPTIONS",
        "Cache-Control":"no-store"})
    origin=request.headers.get("Origin")
    if origin in website.ORIGINS:
        response.headers["Access-Control-Allow-Origin"]=origin
        response.headers["Access-Control-Allow-Credentials"]="true"
    response.headers["Vary"]="Origin"
    return response

async def handle(request):
    if request.path == "/api/changes":
        return web.json_response(await db.changes())
    if request.path.startswith("/api/admin/") and "X-Telegram" not in request.headers:
        website.admin(request)
        return await manage(request)
    try:
        data = safe_parse_webapp_init_data(config.BOT_TOKEN, request.headers["X-Telegram"])
        user = data.user
        if not user or not 0 <= time.time()-data.auth_date.timestamp() <= 86400:
            raise ValueError()
    except Exception:
        raise web.HTTPUnauthorized(text="Откройте магазин заново в Telegram")
    if request.path == "/api/visit":
        kind = await request.text()
        if kind not in ("cart","browse","ordered"):
            raise web.HTTPBadRequest()
        await reminders.event(user.id,kind)
        return web.json_response({"ok":True})
    if request.path == "/api/activity":
        await db.upsert_user(user.id,user.username,user.first_name,user.last_name)
        return web.json_response({"admin":user.id in config.ADMIN_IDS})
    if user.id not in config.ADMIN_IDS:
        raise web.HTTPForbidden()
    return await manage(request)

async def manage(request):
    if request.path.endswith("/users"):
        return web.json_response(await db.get_users(-1))
    key = int(request.match_info["id"]) if "id" in request.match_info else 5000000000+secrets.randbelow(10**12)
    p = None
    if request.method != "DELETE":
        try:
            p = await request.json()
            p = {k:p[k] for k in ("brand","name","section","ph","d","v","c")}
            if not (p["name"].strip() and isinstance(p["brand"],str) and isinstance(p["d"],str)
                    and p["section"] in (0,1) and isinstance(p["c"],dict)
                    and isinstance(p["ph"],list) and all(isinstance(f,str) and not any(ch in f for ch in '"<>') and (": " not in f and (":" not in f or f.startswith("https://"))) for f in p["ph"])
                    and p["v"] and all(v[0].strip() and type(v[1]) is int and v[1]>0 for v in p["v"])):
                raise ValueError()
            if any(not allows_volume(v[0]) for v in p["v"]):
                raise web.HTTPBadRequest(text="Минимальный объём — 3 мл")
        except (ValueError,KeyError,TypeError,IndexError,AttributeError):
            raise web.HTTPBadRequest(text="Проверьте название, фото, объёмы и цены")
    await db.save(key,p)
    return web.json_response({"id":key})

def application(promo_handler=None):
    app = web.Application(middlewares=[cors])
    website.register(app)
    if promo_handler is not None:
        app.router.add_post("/api/telegram/promo-order", promo_handler)
    app.router.add_post("/api/visit",handle)
    app.router.add_get("/api/changes",handle)
    app.router.add_post("/api/activity",handle)
    app.router.add_get("/api/admin/users",handle)
    path = "/api/admin/products"
    app.router.add_post(path,handle)
    app.router.add_patch(path+"/{id:[0-9]+}",handle)
    app.router.add_delete(path+"/{id:[0-9]+}",handle)
    return app

async def start_api(promo_handler=None):
    runner = web.AppRunner(application(promo_handler))
    await runner.setup()
    await web.TCPSite(runner,"127.0.0.1",8080).start()
