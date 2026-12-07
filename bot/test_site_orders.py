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
        await db.save(15, dict(brand='Brand', name='Rose', v=[['Парфюмерная вода, 50 мл', 750], ['5 мл пробник', 100]]))
        self.client = TestClient(TestServer(api.application()))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.client.session.headers['Origin'] = 'https://aromatno.shop'
        self.data = dict(requestId='a'*32, name='Тест', phone='+70000000000', city='СПб',
                         contact='Telegram', delivery='СДЭК', address='Пункт 1', comment='<тест>',
                         items=[dict(id='15',variant='Парфюмерная вода, 50 мл',qty=2,price=750,name='Fake')],total=1500)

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
        for value in ['Brand Rose','50 мл','1500 ₽','+70000000000','Пункт 1','<тест>']:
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

    async def test_promo(self):
        self.data.update(promo='2027',sample='Another brand')
        self.assertEqual((await self.post()).status,200)
        text=self.send.await_args.args[1]
        for value in ['2027','Доставка 0 ₽','Another brand','Итого 1500 ₽']:
            self.assertIn(value,text)

    async def test_unknown_promo(self):
        self.data.update(promo='2026')
        self.assertEqual((await self.post()).status,400)
        self.send.assert_not_awaited()

    async def test_mini(self):
        import main
        user=SimpleNamespace(id=5,username=None)
        shop=dict(delivery=[dict(code='post',title='Почта',cost=400,address=True)],free_delivery_from=5000)
        payload=dict(i=[[15,0,1,750,"Парфюмерная вода, 50 мл"]],d='post')
        with patch.object(catalog,'shop',AsyncMock(return_value=shop)):
            ordinary,_=await main.build_order(payload,user)
            self.assertEqual(ordinary['total'],1150)
            payload.update(promo='2027',sample='A & B')
            order,notes=await main.build_order(payload,user)
            self.assertEqual(order['total'],750)
            self.assertEqual(order['delivery_cost'],0)
            self.assertIn('A &amp; B',main.order_text(order,admin=True))
            self.assertIn('2027',notes[0])
            payload['sample']=''
            self.assertEqual((await main.build_order(payload,user))[0]['gift'],'Уточнить у покупателя')
            payload['promo']='wrong'
            with self.assertRaises(ValueError):
                await main.build_order(payload,user)

    async def test_signed_menu_order(self):
        import main, json, hmac, time
        from urllib.parse import urlencode
        fields=dict(auth_date=str(int(time.time())),query_id='test',user=json.dumps(dict(id=12,first_name='Test')))
        secret=hmac.digest(b'WebAppData',config.BOT_TOKEN.encode(),'sha256')
        fields['hash']=hmac.digest(secret,'\n'.join(f'{k}={v}' for k,v in sorted(fields.items())).encode(),'sha256').hex()
        bot=AsyncMock()
        async def handler(request):
            return await main.promo_order(request,bot)
        shop=dict(delivery=[dict(code='post',title='Почта',cost=400,address=True)])
        path='/api/telegram/promo-order'
        payload=dict(t='order',i=[[15,0,1,750,"Парфюмерная вода, 50 мл"]],d='post',promo='2027',sample='Rose')
        with patch.object(catalog,'shop',AsyncMock(return_value=shop)),patch.object(main.reminders,'event',AsyncMock()):
            async with TestClient(TestServer(api.application(handler))) as client:
                self.assertEqual((await client.post(path,json=dict(initData='invalid',order=payload))).status,401)
                old = dict(payload, i=[[15,0,1,750]])
                rejected = await client.post(path,json=dict(initData=urlencode(fields),order=old))
                self.assertEqual(rejected.status,409)
                self.assertIn('Корзина устарела', (await rejected.json())["error"])
                bot.send_message.assert_not_awaited()
                self.assertEqual((await client.post(path,json=dict(initData=urlencode(fields),order=payload))).status,200)
        self.assertEqual(bot.send_message.await_args_list[0].args[0],-100123)
        self.assertIn('Доставка: бесплатно',bot.send_message.await_args_list[0].args[1])
        self.assertIn('Rose',bot.send_message.await_args_list[1].args[1])

    async def test_sample_only_and_mixed(self):
        bottle = self.data['items'][0]
        self.data.update(promo='2027', items=[dict(id='15',variant='5 мл пробник',qty=20,price=100,fullBottle=True)],total=2000)
        self.assertEqual((await self.post()).status,422)
        self.send.assert_not_awaited()
        self.data['items'].append(bottle)
        self.data['total'] += 1500
        self.assertEqual((await self.post()).status,200)
        self.assertIn('Доставка 0 ₽',self.send.await_args.args[1])

    async def test_mini_sample_only(self):
        import main
        from promotion import BottleRequired
        shop=dict(delivery=[dict(code='post',title='Почта',cost=400,address=True)])
        with patch.object(catalog,'shop',AsyncMock(return_value=shop)):
            with self.assertRaises(BottleRequired):
                await main.build_order(dict(i=[[15,1,20,100,"5 мл пробник"]],promo='2027'),SimpleNamespace(id=5,username=None))

    async def test_old_volume_orders_and_overrides(self):
        import main
        from catalog_rules import StaleCart
        shop=dict(delivery=[dict(code='post',title='Почта',cost=400,address=True)])
        await db.save(15,dict(brand='Brand',name='Rose',v=[['2 мл',100],['3 мл',100],['Парфюмерная вода, 50 мл',750]]))
        await db.save(16,dict(brand='Brand',name='Sample',v=[['1,5 мл',100]]))
        changes=await (await self.client.get('/api/changes')).json()
        self.assertEqual(changes['15']['v'],[['3 мл',100],['Парфюмерная вода, 50 мл',750]])
        self.assertIsNone(changes['16'])
        self.data.update(items=[dict(id='15',variant='2 мл',qty=1,price=100)],total=100)
        self.assertEqual((await self.post()).status,409)
        self.send.assert_not_awaited()
        user=SimpleNamespace(id=5,username=None)
        with patch.object(catalog,'shop',AsyncMock(return_value=shop)):
            with self.assertRaises(StaleCart):
                await main.build_order(dict(i=[[15,0,1,100,'2 мл']]),user)
            # Old positional index of 3 ml is now occupied by 50 ml.
            order,_=await main.build_order(dict(i=[[15,1,1,100,'3 мл']]),user)
            self.assertEqual(order['items'][0]['variant'],'3 мл')
        with patch.object(api.website, 'admin', lambda request: None):
            data=dict(brand='Brand',name='Test',section=0,ph=[],d='',v=[['2',100]],c={})
            rejected=await self.client.post('/api/admin/products',json=data)
            self.assertEqual(rejected.status,400)
            self.assertIn('3 мл',await rejected.text())
            data['v']=[['3 мл',100]]
            self.assertEqual((await self.client.post('/api/admin/products',json=data)).status,200)

    def test_formats(self):
        from promotion import full_bottle
        for label in ['Духи, 30 мл','Парфюмерная вода, 50 мл','Туалетная вода 100 мл','Флакон']:
            self.assertTrue(full_bottle(label),label)
        for label in ['Распив 50 мл','Духи, 10 мл пробник','Одеколон, 100 мл тестер',
                      'Духи, 20 мл (миниатюра)','Набор: духи 30 мл','Духи 50 мл (сменный флакон)',
                      'Крем для тела, 100 мл','5 мл','Дорожный флакон','Духи, 5 мл','Духи, 30 мл (тревел-флакон)']:
            self.assertFalse(full_bottle(label),label)
