import asyncio
import tempfile
import unittest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer
import api, catalog, config, db, site_orders


class Checkout(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        tmp = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch.object(db, 'DB_PATH', tmp+'/orders.db'))
        stack.enter_context(patch.object(config, 'BOT_TOKEN', '123456:fake'))
        stack.enter_context(patch.object(config, 'ORDERS_CHAT_ID', -100123))
        stack.enter_context(patch.object(catalog, '_get', AsyncMock(return_value={'items':[], 'brands':[]})))
        self.send = stack.enter_context(patch.object(site_orders.Bot, 'send_message', new_callable=AsyncMock))
        self.send.return_value = SimpleNamespace(message_id=55)
        await db.init_db()
        await db.save(15, dict(brand='Brand', name='Rose', v=[['5 мл', 750]]))
        self.client = TestClient(TestServer(api.application()))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.client.session.headers['Origin'] = 'https://aromatno.shop'
        self.data = dict(requestId='a'*32, name='Тест', phone='+70000000000', city='СПб',
                         contact='Telegram', delivery='СДЭК', address='Пункт 1', comment='<тест>',
                         items=[dict(id='15',variant='5 мл',qty=2,price=750,name='Fake')],total=1500)

    async def post(self):
        return await self.client.post('/api/site/order', json=self.data)

    async def test_delivery_and_duplicate(self):
        a,b = await asyncio.gather(self.post(),self.post())
        self.assertEqual((a.status,b.status),(200,200))
        self.assertEqual(await a.json(),dict(ok=True,order='A'*12))
        self.assertEqual(a.headers['Access-Control-Allow-Origin'],'https://aromatno.shop')
        self.send.assert_awaited_once()
        chat,text = self.send.await_args.args
        self.assertEqual(chat,-100123)
        for value in ['Brand Rose','5 мл','1500 ₽','+70000000000','Пункт 1','<тест>']:
            self.assertIn(value,text)
        self.assertNotIn('Fake',text)
        self.assertIsNone(self.send.await_args.kwargs['parse_mode'])

    async def test_failure_can_retry(self):
        self.send.side_effect = RuntimeError('offline')
        self.assertEqual((await self.post()).status,502)
        self.send.side_effect = None
        self.assertEqual((await self.post()).status,200)

    async def test_reject_invalid(self):
        with patch.object(config,'ORDERS_CHAT_ID',None):
            self.assertEqual((await self.post()).status,503)
        self.data['items'][0]['price']=1
        self.assertEqual((await self.post()).status,409)
        self.data['items'][0]['qty']=-1
        self.assertEqual((await self.post()).status,400)
        self.client.session.headers['Origin']='https://example.org'
        self.assertEqual((await self.post()).status,403)
        self.send.assert_not_awaited()
