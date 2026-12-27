import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

from aiohttp import web
import nota_api, nota_checkout as rules, config

class Request:
    def __init__(self,data=None,origin="https://notavnotu.shop",method="POST",path="/api/nota/order"):
        self.data=data
        self.content_type="application/json"
        self.content_length=200
        self.headers={"Origin":origin}
        self.method=method
        self.path=path
    async def json(self):
        return self.data

class MockBot:
    count=0
    fail=False
    def __init__(self, token):
        pass
    async def __aenter__(self):
        return self
    async def __aexit__(self,*args):
        return False
    async def send_message(self, chat, text, **kwargs):
        self.__class__.count+=1
        self.__class__.last=(chat,text,kwargs)
        if self.__class__.fail:
            raise TimeoutError("mock uncertainty")
        return SimpleNamespace(message_id=55)

class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db=sqlite3.connect(":memory:",check_same_thread=False)
        self.addCleanup(self.db.close)
        rules.initialize(self.db)
        self.data=dict(requestId="a"*32,consent=True,name="Test",phone="+70000000000",address="",city="Test",
                       delivery="Ozon",contact="Telegram",comment="<test>",
                       items=[dict(id="-1",variant="Парфюмерная вода, 30 мл",qty=1,price=3000)],total=3000)
        self.patches=[
            patch.object(nota_api,"settings",return_value=({("-1","Парфюмерная вода, 30 мл"):("Brand","Test",3000)},"fake","a"*64)),
            patch.object(nota_api,"database_reserve",side_effect=lambda _,key,fp,phone,receipt:rules.reserve(self.db,key,fp,phone,receipt)),
            patch.object(nota_api,"database_finish",side_effect=lambda _,key,state:rules.finish(self.db,key,state)),
            patch.object(nota_api,"Bot",MockBot),
            patch.object(config,"BOT_TOKEN","FAKE"),
            patch.object(config,"ORDERS_CHAT_ID",-100123),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        MockBot.count=0
        MockBot.fail=False
    async def request(self,request=None):
        return await nota_api.cors(request or Request(self.data),nota_api.checkout)
    async def test_real_route_logic_mocked_sender(self):
        first=await self.request()
        second=await self.request()
        self.assertEqual((first.status,second.status),(200,200))
        self.assertEqual(json.loads(first.body),json.loads(second.body))
        self.assertEqual(MockBot.count,1)
        chat,text,kwargs=MockBot.last
        self.assertEqual(chat,-100123)
        self.assertIn("Нота в ноту",text)
        self.assertIn("от 200 ₽",text)
        self.assertIn("<test>",text)
        self.assertIsNone(kwargs["parse_mode"])
        self.assertEqual(first.headers["Access-Control-Allow-Origin"],"https://notavnotu.shop")
    async def test_wrong_origin_rejected(self):
        for origin in ("https://aromatno.shop","https://example.test"):
            response=await self.request(Request(self.data,origin))
            self.assertEqual(response.status,403)
            self.assertNotIn("Access-Control-Allow-Origin",response.headers)
        self.assertEqual(MockBot.count,0)
    async def test_preflight_has_no_side_effect(self):
        response=await self.request(Request(method="OPTIONS"))
        self.assertEqual(response.status,204)
        self.assertEqual(MockBot.count,0)
    async def test_shared_routes_pass_through(self):
        handler=AsyncMock(return_value=web.Response(status=201))
        response=await nota_api.cors(Request(path="/api/site/order"),handler)
        self.assertEqual(response.status,201)
        handler.assert_awaited_once()
    async def test_failure_is_not_replayed(self):
        MockBot.fail=True
        first=await self.request()
        MockBot.fail=False
        retry=await self.request()
        self.assertEqual((first.status,retry.status),(503,503))
        self.assertEqual(MockBot.count,1)
    async def test_invalid_request_no_sender(self):
        self.data["items"][0]["price"]=1
        response=await self.request()
        self.assertEqual(response.status,409)
        self.assertEqual(MockBot.count,0)
    async def test_configuration_failure(self):
        with patch.object(nota_api,"settings",side_effect=ValueError("not configured")):
            response=await self.request()
        self.assertEqual(response.status,503)
        self.assertEqual(MockBot.count,0)
    async def test_no_live_status_send(self):
        response=await nota_api.cors(Request(method="GET",path="/api/nota/status"),nota_api.status)
        self.assertEqual(response.status,200)
        self.assertEqual(json.loads(response.body)["store"],"nota")
        self.assertEqual(MockBot.count,0)

if __name__=="__main__":
    unittest.main()
