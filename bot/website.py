"""Website admin sign-in and opt-in, pseudonymous storefront statistics."""
import asyncio
import contextlib
import hashlib
import json
import re
import secrets
import time
import aiosqlite
from aiohttp import web
import config
import db

ORIGINS = {"https://aromatno.shop", "https://www.aromatno.shop"}
COOKIE = "__Host-aromo"
codes, sessions = {}, {}


def digest(value):
    return hashlib.sha256(value.encode()).digest()


def prune():
    now = time.time()
    for pool in (codes, sessions):
        for key, (_, expiry) in list(pool.items()):
            if expiry <= now:
                del pool[key]


def issue(uid):
    if uid not in config.ADMIN_IDS:
        raise PermissionError()
    prune()
    for k, (owner, _) in list(codes.items()):
        if owner == uid:
            del codes[k]
    value = secrets.token_hex(10)
    codes[digest(value)] = (uid, time.time()+300)
    return value


def check_origin(request):
    if request.headers.get("Origin") not in ORIGINS:
        raise web.HTTPForbidden()


def admin(request):
    check_origin(request)
    prune()
    uid, _ = sessions.get(digest(request.cookies.get(COOKIE, "")), (None, 0))
    if uid not in config.ADMIN_IDS:
        raise web.HTTPUnauthorized()
    return uid


async def login(request):
    check_origin(request)
    prune()
    code = (await request.text()).strip()
    uid, _ = codes.pop(digest(code), (None, 0))
    if uid not in config.ADMIN_IDS:
        raise web.HTTPUnauthorized(text="Код неверен или истёк. Отправьте /admin боту ещё раз.")
    token = secrets.token_urlsafe(32)
    sessions[digest(token)] = (uid, time.time()+28800)
    response = web.json_response({"ok":True})
    response.set_cookie(COOKIE, token, secure=True, httponly=True, samesite="Strict", max_age=28800, path="/")
    return response


async def logout(request):
    check_origin(request)
    sessions.pop(digest(request.cookies.get(COOKIE, "")), None)
    response = web.json_response({"ok":True})
    response.set_cookie(COOKIE,"",secure=True,httponly=True,samesite="Strict",max_age=0,path="/")
    return response


async def init(app):
    async with aiosqlite.connect(db.DB_PATH) as con:
        await con.execute("""CREATE TABLE IF NOT EXISTS site_visits(
          visitor TEXT, day INTEGER, seen INTEGER, source TEXT, viewed TEXT, cart TEXT,
          PRIMARY KEY(visitor,day))""")
        await con.execute("CREATE INDEX IF NOT EXISTS site_seen ON site_visits(seen)")
        await con.execute("DELETE FROM site_visits WHERE seen < ?",(int(time.time())-2592000,))
        await con.commit()


def product_id(v):
    if not isinstance(v,str) or not re.fullmatch(r"[0-9]{1,16}",v):
        raise ValueError()
    return v


async def visit(request):
    check_origin(request)
    try:
        body = await request.json()
        visitor = body["visitor"]
        if not re.fullmatch("[a-f0-9]{32}",visitor):
            raise ValueError()
        page = product_id(body["product"]) if body.get("product") else None
        source = str(body.get("source",""))[:80]
        cart = [[product_id(i),str(v)[:180],max(1,min(int(q),999))] for i,v,q in body.get("cart",[])[:60]]
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        raise web.HTTPBadRequest()
    now = int(time.time())
    day = (now+10800)//86400
    async with aiosqlite.connect(db.DB_PATH) as con:
        await con.execute("BEGIN IMMEDIATE")
        row = await (await con.execute("SELECT viewed FROM site_visits WHERE visitor=? AND day=?",(visitor,day))).fetchone()
        viewed = json.loads(row[0]) if row else []
        if page:
            viewed = [page]+[i for i in viewed if i!=page][:29]
        await con.execute("INSERT OR REPLACE INTO site_visits VALUES(?,?,?,?,?,?)",
                          (visitor,day,now,source,json.dumps(viewed),json.dumps(cart)))
        await con.execute("DELETE FROM site_visits WHERE seen < ?",(now-2592000,))
        await con.commit()
    return web.json_response({"ok":True})


async def visitors(request):
    admin(request)
    now=int(time.time())
    async with aiosqlite.connect(db.DB_PATH) as con:
        con.row_factory=aiosqlite.Row
        rows=await (await con.execute("SELECT * FROM site_visits WHERE seen>=? ORDER BY seen DESC",(now-2592000,))).fetchall()
    people={}
    for r in rows:
        key=r["visitor"]
        if key not in people:
            people[key]=dict(id=key[:10],seen=r["seen"],source=r["source"],cart=json.loads(r["cart"]),viewed=[])
        viewed=people[key]["viewed"]
        for i in json.loads(r["viewed"]):
            if len(viewed)<30 and i not in viewed:
                viewed.append(i)
    users=list(people.values())
    return web.json_response(dict(users=users,now=now,counts=[
        sum(u["seen"]>=now-period for u in users) for period in (120,86400,604800,2592000)]))


async def cleanup(app):
    async def expire():
        while True:
            await asyncio.sleep(3600)
            async with aiosqlite.connect(db.DB_PATH) as con:
                await con.execute("DELETE FROM site_visits WHERE seen < ?",(int(time.time())-2592000,))
                await con.commit()
    task=asyncio.create_task(expire())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


async def status(request):
    return web.json_response({"ready":True})


async def session(request):
    admin(request)
    return web.json_response({"ok":True})


def register(app):
    app.on_startup.append(init)
    app.cleanup_ctx.append(cleanup)
    app.router.add_get("/api/site/status",status)
    app.router.add_get("/api/admin/session",session)
    app.router.add_post("/api/site/login",login)
    app.router.add_post("/api/site/logout",logout)
    app.router.add_post("/api/site/visit",visit)
    app.router.add_get("/api/admin/visitors",visitors)
