import io
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cloud.mission_control.controller import Round
from cloud.store.engine import CASES, Engine, cart, validate
from cloud.store.shop_server import Handler, Store

GOOD = dict(catalog="8080", payment="price_pln * 100", discount="1000", orders="order_id")

class InProcess:
    url = "https://shop.invalid"

    def __init__(self,role):
        with patch.dict(os.environ,{"LAB10_TOKEN":"test","LAB10_ROLE":role,"LAB10_VERSION":"local"}):
            self.store=Store()
        self.store.room,self.store.team,self.store.submissions="",{},[]

    def send(self,path,body=None,token="test",expected=200):
        result=io.BytesIO()
        data=json.dumps(body).encode() if body is not None else b""
        method="POST" if body is not None else "GET"
        request=(f"{method} {path} HTTP/1.1\r\nHost: test\r\n"
                 f"Authorization: Bearer {token}\r\nContent-Length: {len(data)}\r\n\r\n").encode()+data
        class Transport:
            def makefile(self,*args):
                return io.BytesIO(request)
            def sendall(self,payload):
                result.write(payload)
        Handler(Transport(),("127.0.0.1",1),SimpleNamespace(store=self.store))
        head,content=result.getvalue().split(b"\r\n\r\n",1)
        if int(head.split()[1])!=expected:
            raise AssertionError(result.getvalue())
        return json.loads(content) if content.startswith((b"{",b"[")) else content

    def apply(self,rules,version=None):
        self.store.engine=Engine(rules)
        self.store.version=version or "new"
        return self.store.version

class CloudTests(unittest.TestCase):
    def setUp(self):
        self.a,self.b=InProcess("students"),InProcess("ai")

    def test_equal_traffic_60_orders(self):
        sales=[0,0]
        for n in range(1,61):
            body=dict(round="round1",order=cart("round1",n),faults=[])
            for i,shop in enumerate((self.a,self.b)):
                data=shop.send("/api/orders",body)
                self.assertTrue(data["ok"])
                sales[i]+=data["cash"]
        self.assertEqual(sales[0],sales[1])
        self.assertEqual(len(self.a.store.sessions["round1"][0]),60)

    def test_fault_specific_probes(self):
        path="/control/probe"
        for case in CASES:
            states=self.a.send(path,{"faults":[case]})["probes"]
            self.assertEqual([k for k,v in states.items() if not v[0]],[case])
        body={"faults":list(CASES)}
        self.assertFalse(any(row[0] for row in self.a.send(path,body)["probes"].values()))
        self.a.apply(GOOD)
        self.assertTrue(all(row[0] for row in self.a.send(path,body)["probes"].values()))
        self.assertFalse(any(row[0] for row in self.b.send(path,body)["probes"].values()))

    def test_public_views_and_isolation(self):
        self.assertIn(b"Lab 10",self.a.send("/team"))
        self.b.send("/team",expected=404)
        self.a.send("/api/catalog",{"faults":[]},token="wrong",expected=403)
        self.a.send("/control/team",dict(room="r",team={"sha":"base"}))
        self.a.send("/team/poll",{"room":"bad"},expected=403)
        self.assertEqual(self.a.send("/team/poll",{"room":"r"}),{"sha":"base"})
        self.a.send("/team/patch",{"room":"r","sha":"base"},expected=400)

    def test_controller_recovery_and_redaction(self):
        game=Round([self.a,self.b],None)
        self.addCleanup(game.pool.shutdown)
        game.id,game.room="t01","secret"
        game.phase="preparing"
        game.prepare(game.id,0)
        game.phase="arming"
        game.active=list(CASES)
        game.arm(game.id)
        self.assertEqual(game.phase,"live")
        self.assertEqual(game.view(False)["room"],"")
        self.assertEqual(game.view(False)["lanes"][0]["probes"]["catalog"],[False])
        game.submit(0,dict(sha="local",rules=GOOD,reason="Evidence"),game.id)
        game.sync(0,game.id)
        self.assertEqual(game.phase,"end")
        self.assertEqual(set(game.player[0]["scores"]),set(CASES))
        self.assertFalse(game.player[1]["scores"])
        self.assertTrue(all(row[0] for row in self.a.store.engine.probes(CASES).values()))
        self.assertFalse(any(row[0] for row in self.b.store.engine.probes(CASES).values()))
        game.reset()
        game.pool.shutdown(wait=True)
        self.assertEqual(game.phase,"ready")
        self.assertEqual(game.player[0]["scores"],{})

    def test_rule_schema(self):
        for bad in ("(1).__class__","open('x')","[1]*9000","price_pln * foo",
                    "(lambda: 1)()", "'x'", "1 ** 2"):
            with self.assertRaises((ValueError,SyntaxError)):
                validate(dict(GOOD,payment=bad))

if __name__=="__main__":
    unittest.main()
