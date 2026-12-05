import tempfile
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock
from aiohttp.test_utils import TestClient, TestServer
import api, catalog, db

class CatalogTest(unittest.IsolatedAsyncioTestCase):
    async def test_shop(self):
        user = SimpleNamespace(id=42,username="test",first_name="Test",last_name=None)
        signed = SimpleNamespace(user=user,auth_date=datetime.now(timezone.utc))
        base = {"brands":["Test"],"items":[[12,0,0,"Original",99,"",0]]}
        with tempfile.TemporaryDirectory() as tmp, patch.object(db,"DB_PATH",tmp+"/test.db"), patch.object(api.config,"ADMIN_IDS",[42]), patch.object(api,"safe_parse_webapp_init_data",return_value=signed), patch.object(catalog,"_get",AsyncMock(return_value=base)):
            await db.init_db()
            async with TestClient(TestServer(api.application())) as client:
                path="/api/admin/products"
                client.session.headers["Origin"]="https://aromatno.shop"
                self.assertEqual((await client.get("/api/admin/users")).status,401)
                client.session.headers["X-Telegram"]="test"
                await client.post("/api/activity")
                users=await (await client.get("/api/admin/users")).json()
                self.assertTrue(users[0]["last_activity"])
                p=dict(name="New",brand="Test",section=0,v=[["5 мл",123]],ph=[],d="",c={})
                key=(await (await client.post(path,json=p)).json())["id"]
                self.assertIn(key,await catalog.items())
                await client.patch(path+"/12",json=p)
                self.assertEqual(await catalog.variants((await catalog.items())[12]),p["v"])
                await client.delete(path+"/12")
                self.assertNotIn(12,await catalog.items())
                user.id=43
                self.assertEqual((await client.get("/api/admin/users")).status,403)
