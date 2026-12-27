import hashlib
import json
import sqlite3
import unittest

import nota_checkout as orders

class NotaCheckout(unittest.TestCase):
    def setUp(self):
        raw = json.dumps({
            "brands":["Test Brand"],"types":["Парфюмерная вода"],
            "items":[[-77,0,"Nota Only",0,"",[[0,30,3000]]],[42,0,"Other bottle",0,"",[[0,50,4500]]]]
        }).encode()
        self.raw = raw
        self.catalog = orders.catalog_from_json(raw,hashlib.sha256(raw).hexdigest())
        self.data = {"requestId":"a"*32,"consent":True,"name":"Тестовый покупатель","phone":"+70000000000",
                     "city":"Тест","delivery":"Ozon","contact":"Telegram","comment":"Комментарий теста",
                     "items":[{"id":"-77","variant":"Парфюмерная вода, 30 мл","qty":1,"price":3000,"name":"False name","brand":"False brand"}],"total":3000}
        self.db = sqlite3.connect(":memory:")
        orders.initialize(self.db)
        self.addCleanup(self.db.close)
    def validate(self):
        return orders.validate(self.data,self.catalog)
    def assert_rejected(self,status):
        with self.assertRaises(orders.Rejected) as error:
            self.validate()
        self.assertEqual(error.exception.status,status)
    def test_hash_and_catalog(self):
        self.assertIn(("-77","Парфюмерная вода, 30 мл"),self.catalog)
        with self.assertRaises(ValueError):
            orders.catalog_from_json(self.raw,"0"*64)
    def test_one_bottle(self):
        _,_,_,text,receipt = self.validate()
        self.assertEqual(receipt["order"],"N-"+"A"*32)
        self.assertEqual(receipt["itemsTotal"],3000)
        self.assertEqual(receipt["shipping"],"quote")
        self.assertEqual(receipt["payment"],"not_paid")
        self.assertIn("от 200 ₽",text)
        self.assertIn("Test Brand Nota Only",text)
        self.assertNotIn("False",text)
        self.assertIn("Нота в ноту",text)
    def test_two_identical(self):
        self.data["items"][0]["qty"]=2
        self.data["total"]=6000
        *_,text,receipt=self.validate()
        self.assertEqual(receipt["shipping"],"free")
        self.assertIn("Доставка: бесплатно",text)
        self.assertIn("Итого: 6000 ₽",text)
    def test_two_different(self):
        self.data["items"].append({"id":"42","variant":"Парфюмерная вода, 50 мл","qty":1,"price":4500})
        self.data["total"]=7500
        self.assertEqual(self.validate()[-1]["shipping"],"free")
    def test_bad_qty(self):
        for qty in (-1,0,1.5,True,"2",1000):
            self.data["items"][0]["qty"]=qty
            self.assert_rejected(400)
    def test_bad_price_and_total(self):
        self.data["items"][0]["price"]=1
        self.data["total"]=1
        self.assert_rejected(409)
        self.data["items"][0]["price"]=3000
        self.assert_rejected(409)
    def test_bad_id(self):
        self.data["items"][0]["id"]="1234"
        self.assert_rejected(409)
    def test_duplicate_item(self):
        self.data["items"]*=2
        self.data["total"]=6000
        self.assert_rejected(400)
    def test_bad_delivery(self):
        self.data["delivery"]="Неизвестный"
        self.assert_rejected(400)
    def test_missing_consent(self):
        self.data.pop("consent")
        self.assert_rejected(400)
    def test_no_cross_store_promo(self):
        self.data["promo"]="2027"
        self.assert_rejected(422)
    def test_fake_payment_ignored(self):
        self.data["paid"]=True
        self.data["store"]="aromatno"
        *_,text,receipt=self.validate()
        self.assertEqual(receipt["payment"],"not_paid")
        self.assertEqual(receipt["store"],"nota")
        self.assertIn("ещё не оплачен",text)
    def test_receipt_replay_and_conflict(self):
        key,fingerprint,phone,_,receipt=self.validate()
        self.assertIsNone(orders.reserve(self.db,key,fingerprint,phone,receipt,now=100))
        with self.assertRaises(orders.Rejected) as exc:
            orders.reserve(self.db,key,fingerprint,phone,receipt,now=100)
        self.assertEqual(exc.exception.code,"delivery_unconfirmed")
        orders.finish(self.db,key,"sent")
        self.assertEqual(orders.reserve(self.db,key,fingerprint,phone,receipt,now=100),receipt)
        self.data["comment"]="Другой заказ"
        _,newfp,_,_,_=self.validate()
        with self.assertRaises(orders.Rejected) as exc:
            orders.reserve(self.db,key,newfp,phone,receipt,now=100)
        self.assertEqual(exc.exception.status,409)
    def test_uncertain_never_resends(self):
        key,fingerprint,phone,_,receipt=self.validate()
        orders.reserve(self.db,key,fingerprint,phone,receipt,now=100)
        orders.finish(self.db,key,"uncertain")
        with self.assertRaises(orders.Rejected) as exc:
            orders.reserve(self.db,key,fingerprint,phone,receipt,now=100)
        self.assertEqual(exc.exception.code,"delivery_unconfirmed")
    def test_rate_limit(self):
        for n in range(3):
            self.data["requestId"]=f"{n:032x}"
            key,fp,phone,_,receipt=self.validate()
            orders.reserve(self.db,key,fp,phone,receipt,now=100)
            orders.finish(self.db,key,"sent")
        self.data["requestId"]=f"{4:032x}"
        key,fp,phone,_,receipt=self.validate()
        with self.assertRaises(orders.Rejected) as exc:
            orders.reserve(self.db,key,fp,phone,receipt,now=100)
        self.assertEqual(exc.exception.status,429)
    def test_origin_list(self):
        self.assertIn("https://notavnotu.shop",orders.ORIGINS)
        self.assertNotIn("https://aromatno.shop",orders.ORIGINS)

if __name__=="__main__":
    unittest.main()
