import os, secrets, site_password
import tempfile
import unittest
from pathlib import Path
from aiohttp.test_utils import TestClient, TestServer
import api, config, db, website

class Site(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        db.DB_PATH=Path(self.tmp.name)/'test.db'
        config.ADMIN_IDS=[123]
        website.sessions.clear()
        website.attempts.clear()
        site_password.FILE=Path(self.tmp.name)/'password'
        self.password=secrets.token_urlsafe(16)
        site_password.save(self.password,os.getuid())
        await db.init_db()
        self.client=TestClient(TestServer(api.application()))
        await self.client.start_server()
        self.h={'Origin':'https://aromatno.shop'}

    async def asyncTearDown(self):
        await self.client.close()
        self.tmp.cleanup()

    async def test_flow(self):
        c=self.client
        url='/api/admin/visitors'
        self.assertEqual((await c.get(url,headers=self.h)).status,401)
        code=self.password
        r=await c.post('/api/site/login',data=code,headers=self.h)
        self.assertEqual(r.status,200)
        self.assertEqual(r.headers['Access-Control-Allow-Credentials'],'true')
        self.assertEqual((await c.post('/api/site/login',data=code,headers=self.h)).status,200)
        cookie=r.cookies[website.COOKIE]
        self.assertTrue(cookie['secure'] and cookie['httponly'])
        h={**self.h,'Cookie':website.COOKIE+'='+cookie.value}
        self.assertEqual((await c.get(url,headers={**h,'Origin':'https://example.org'})).status,403)
        for i in ['31','42']:
            r=await c.post('/api/site/visit',headers=self.h,json=dict(visitor='a'*32,product=i,cart=[['31','5 мл',2]],source='vk'))
            self.assertEqual(r.status,200)
        data=await (await c.get(url,headers=h)).json()
        self.assertEqual(data['counts'],[1,1,1,1])
        self.assertEqual(data['users'][0]['viewed'],['42','31'])
        self.assertEqual(data['users'][0]['cart'],[['31','5 мл',2]])
        path='/api/admin/products'
        product=dict(brand='Brand',name='Test',section=0,ph=[],d='',c={},v=[['5 мл',500]])
        key=str((await (await c.post(path,headers=h,json=product)).json())['id'])
        product['v'][0][1]=700
        await c.patch(path+'/'+key,headers=h,json=product)
        self.assertEqual((await (await c.get('/api/changes')).json())[key],product)
        await c.delete(path+'/'+key,headers=h)
        self.assertIsNone((await (await c.get('/api/changes')).json())[key])
        await c.post('/api/site/logout',headers=h)
        self.assertEqual((await c.get(url,headers=h)).status,401)

    async def test_limit_and_rotation(self):
        self.assertEqual(site_password.FILE.stat().st_mode & 0o777,0o600)
        site_password.save(secrets.token_urlsafe(16),os.getuid())
        self.assertFalse(site_password.verify(self.password))
        for _ in range(5):
            r=await self.client.post('/api/site/login',data=self.password,headers=self.h)
            self.assertEqual(r.status,401)
        r=await self.client.post('/api/site/login',data=self.password,headers=self.h)
        self.assertEqual(r.status,429)
        self.assertIn('Retry-After',r.headers)

if __name__=='__main__':unittest.main()
