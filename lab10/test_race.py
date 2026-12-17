import unittest
import io
import json
from types import SimpleNamespace
from unittest.mock import patch
import race
from shop import CASES

class Tests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.g = race.Race(lambda: self.now)
        p = patch.object(race, "CLI", "mock")
        p.start()
        self.addCleanup(p.stop)

    def test_isolation(self):
        self.assertNotIn("evidence",self.g.view("team"))
        self.g.start([0,1,2,3], 12, True)
        a,b = self.g.shops
        self.assertEqual(a.evidence(),b.evidence())
        self.assertFalse(any(row[0] for row in a.probe()))
        self.assertFalse(self.g.submit(0,"CATALOG_PORT","8089"))
        for i,c in enumerate(CASES):
            self.now += 3
            self.assertTrue(self.g.submit(0,c.key,c.healthy))
            self.assertEqual(len(self.g.scores[0]), i+1)
        self.assertFalse(any(row[0] for row in b.probe()))
        self.assertTrue(all(row[0] for row in a.probe()))
        self.assertEqual(self.g.winner(),0)
        self.assertEqual(self.g.phase,"live")
        self.assertNotIn("solutions",self.g.view("team"))

    def test_ai_consumer(self):
        self.g.start([0,1,2,3],10,True)
        def runner(payload, valid):
            self.assertTrue(valid())
            self.now += 4
            i = len(self.g.scores[1])
            return dict(key=CASES[i].key,value=CASES[i].healthy,reason="proof")
        race.agent(self.g,self.g.run_id,self.g.generation,runner)
        self.assertEqual(self.g.winner(),1)
        self.assertNotIn("reason",self.g.view()["history"][0])
        self.assertEqual(self.g.view("host")["details"][0]["reason"],"proof")
        for c in CASES:
            self.now += 10
            self.g.submit(0,c.key,c.healthy)
        self.assertEqual(self.g.phase,"end")
        self.assertEqual(self.g.winner(),1)

    def test_pause_timeout_tie(self):
        self.g.start([0,3],1,True)
        self.now=4
        self.g.submit(1,"DEDUPE_BY","order_id")
        self.g.stop("paused")
        self.now=300
        self.assertEqual(self.g.elapsed(),4)
        with self.assertRaises(ValueError):
            self.g.submit(0,"CATALOG_PORT","8080")
        with patch.object(race,"GAME",self.g),patch.object(race,"launch"):
            race.command(dict(action="resume",rid=self.g.run_id),True)
        self.now=301
        self.g.submit(0,"CATALOG_PORT","8080")
        self.now=357
        self.g.tick()
        self.assertEqual(self.g.phase,"end")
        self.assertEqual(self.g.winner(),1)

    def test_stale_agent(self):
        self.g.start([0],1,True)
        def reset(payload,valid):
            self.g.reset()
            self.g.start([0],1,True)
            return dict(key="CATALOG_PORT",value="8080",reason="")
        race.agent(self.g,self.g.run_id,self.g.generation,reset)
        self.assertFalse(self.g.scores[1])
        self.assertEqual(self.g.attempts[1],0)

    def test_training_and_permissions(self):
        with patch.object(race,"GAME",self.g):
            cmd=dict(action="start",rid=self.g.run_id,ids=[2],minutes=8,auto=False)
            with self.assertRaises(ValueError):
                race.command(cmd,False)
            race.command(cmd,True)
            self.g.submit(0,"LAB10_BPS","1000")
            self.assertEqual(self.g.phase,"end")
            self.assertIsNone(self.g.winner())
            self.g.reset()
            with self.assertRaises(ValueError):
                race.command(cmd,True)

    def test_cli_failure(self):
        self.g.start([0],2,True)
        def fail(*args):
            raise TimeoutError("offline")
        race.agent(self.g,self.g.run_id,self.g.generation,fail)
        self.assertEqual(self.g.error,"offline")
        self.assertFalse(self.g.scores[1])

    def test_http_handlers(self):
        # Feed raw requests to the same parser without a listening socket.
        def request(path, data=None, host=False, expected=200):
            body = json.dumps(data).encode() if data else b""
            verb = "POST" if data else "GET"
            headers = [f"{verb} {path} HTTP/1.1", "Host: 127.0.0.1:8710",
                       "Origin: http://127.0.0.1:8710", "Content-Type: application/json",
                       f"Content-Length: {len(body)}"]
            if host:
                headers.append("X-Host: "+race.TOKEN)
            raw = ("\r\n".join(headers)+"\r\n\r\n").encode() + body
            result = io.BytesIO()
            class Transport:
                def makefile(self,*args):
                    return io.BytesIO(raw)
                def sendall(self,b):
                    result.write(b)
            race.Handler(Transport(), ("127.0.0.1", 1), SimpleNamespace(server_port=8710))
            head,content=result.getvalue().split(b"\r\n\r\n",1)
            self.assertEqual(int(head.split()[1]),expected)
            return json.loads(content) if content.startswith(b"{") else content
        with patch.object(race,"GAME",self.g):
            self.assertIn(b"Studenci vs AI",request("/"))
            request("/state/host",expected=403)
            rid=request("/state/host",host=True)["rid"]
            request("/action",dict(rid=rid,action="start",minutes=5,ids=[2],auto=False),True)
            self.assertEqual(request("/state/team")["evidence"]["config"]["LAB10_BPS"],"100")
            self.assertTrue(request("/action",dict(rid=rid,action="submit",key="LAB10_BPS",value="1000"))["ok"])
            self.assertEqual(request("/state/board")["phase"],"end")

if __name__ == "__main__":
    unittest.main()
