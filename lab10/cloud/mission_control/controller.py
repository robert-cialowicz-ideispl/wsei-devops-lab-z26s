import argparse
import base64
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from urllib.request import Request, urlopen
import webbrowser

from ..store.engine import CASES, LABELS, PRODUCTS, RULES, Engine, cart, validate
from ..store.shop_server import Handler as HttpHandler, Server, Store

BASE = Path(__file__).resolve().parent
RULES_PATH = "lab10/cloud/store/rules.json"
GH = shutil.which("gh")
CODEX = shutil.which("codex.cmd" if os.name == "nt" else "codex")
CONTRACT = """Katalog nasłuchuje na 8080. Płatność przyjmuje grosze. Kod LAB10 daje 10% rabatu
w jednostkach 0,01% (bps). Ponowienie musi używać tego samego identyfikatora zamówienia.
Edytuj wyłącznie rules.json. Zachowaj cztery klucze i wartości jako wyrażenia.
"""

class AzureShop:
    def __init__(self, url, token):
        if not url.startswith("https://"):
            raise ValueError("Adres sklepu musi używać HTTPS.")
        self.url = url.rstrip("/")
        self.token = token

    def send(self, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        request = Request(self.url+path,data=data,headers={
            "Content-Type":"application/json","Authorization":"Bearer "+self.token})
        with urlopen(request,timeout=4) as response:
            return json.load(response)

class Github:
    def __init__(self, repo, default, baseline):
        self.repo, self.default, self.baseline = repo, default, baseline
        if not GH:
            raise RuntimeError("Brak GitHub CLI.")

    def call(self, args, data=None):
        result = subprocess.run([GH,*args],input=json.dumps(data).encode() if data is not None else None,
                                capture_output=True,timeout=25)
        if result.returncode:
            raise RuntimeError(result.stderr.decode("utf-8","replace").strip()[-320:])
        if result.stdout.strip():
            return json.loads(result.stdout)

    def api(self, path, method="GET", data=None):
        return self.call(["api","--method",method,f"repos/{self.repo}/{path}"]+
                         (["--input","-"] if data is not None else []),data)

    def branch(self, rid, side):
        name = f"lab10/{rid}/{side}"
        self.api("git/refs","POST",dict(ref="refs/heads/"+name,sha=self.baseline))
        return name

    def rules(self, ref):
        result = self.api(f"contents/{RULES_PATH}?ref="+ref)
        return json.loads(base64.b64decode(result["content"]))

    def publish(self, branch, expected, rules):
        ref = self.api("git/ref/heads/"+branch)
        if ref["object"]["sha"] != expected:
            raise ValueError("Branch się zmienił. Pobierz aktualny kod.")
        original = self.api(f"contents/{RULES_PATH}?ref="+expected)
        updated = self.api("contents/"+RULES_PATH,"PUT",
                           dict(branch=branch,sha=original["sha"],
                                message="Lab 10 repair",content=base64.b64encode(
                                    json.dumps(rules,indent=2).encode()).decode()))
        return updated["commit"]["sha"]

    def dispatch(self, side, ref, sha):
        self.api("actions/workflows/lab10.yml/dispatches","POST",dict(
            ref=self.default,inputs=dict(side=side,source=ref,sha=sha)))

    def status(self, side, sha):
        runs = self.api("actions/workflows/lab10.yml/runs?event=workflow_dispatch&per_page=30")
        title = f"Lab 10 · {side} · {sha}"
        found = next((r for r in runs["workflow_runs"] if r["display_title"] == title),None)
        if not found:
            return "queued", None
        if found["status"] == "completed":
            return found["conclusion"], found["html_url"]
        if found["status"] == "in_progress":
            jobs = self.api(f"actions/runs/{found['id']}/jobs")
            steps = jobs["jobs"][0].get("steps",[]) if jobs["jobs"] else []
            step = next((s["name"] for s in steps if s["status"]=="in_progress"),"CI")
            return step, found["html_url"]
        return found["status"], found["html_url"]

def ask_agent(rules, findings, report, valid):
    if not CODEX:
        raise RuntimeError("Brak Codex CLI.")
    with tempfile.TemporaryDirectory(prefix="lab10-agent-") as work:
        path = Path(work)
        for name, content in {"rules.json":rules,"telemetry.json":findings}.items():
            (path/name).write_text(json.dumps(content,ensure_ascii=False),encoding="utf-8")
        (path/"schema.json").write_text(json.dumps({
            "type":"object","properties":{
                "rules":{"type":"object","properties":{c:{"type":"string"} for c in CASES},
                         "required":list(CASES),"additionalProperties":False},
                "reason":{"type":"string"}},
            "required":["rules","reason"],"additionalProperties":False}),encoding="utf-8")
        prompt = ("Jesteś w rundzie Lab 10. Użyj wyłącznie rules.json i telemetry.json. "
                  "Zaproponuj nowe pełne rules i krótką diagnozę dla obecnych usterek. "
                  "Zapisz odpowiedź w ustrukturyzowanym formacie.\n"+CONTRACT)
        cmd = [CODEX,"exec","--skip-git-repo-check","--ephemeral","--sandbox","read-only",
               "--json","--output-schema","schema.json","-o","result.json",prompt]
        with (path/"output.jsonl").open("wb") as stream:
            proc = subprocess.Popen(cmd,cwd=work,stdout=stream,stderr=subprocess.STDOUT)
            deadline = time.monotonic()+145
            try:
                with (path/"output.jsonl").open("r",encoding="utf-8",errors="replace") as events:
                    while True:
                        marker = events.tell()
                        line = events.readline()
                        if line.endswith("\n"):
                            try:
                                event = json.loads(line)
                                item = event.get("item",{})
                                if event.get("type") == "item.completed":
                                    if item.get("type")=="command_execution":
                                        report("AI wykonało polecenie", item.get("command",""))
                                    elif item.get("type")=="agent_message":
                                        report("AI zapisało wniosek", item.get("text",""))
                                elif event.get("type") in ("error","turn.failed"):
                                    report("CLI zgłosiło zdarzenie", str(event.get("message","")))
                            except ValueError:
                                pass
                            continue
                        events.seek(marker)
                        if proc.poll() is not None:
                            break
                        if not valid() or time.monotonic()>deadline:
                            raise TimeoutError("Przerwano analizę AI.")
                        time.sleep(.25)
            finally:
                if proc.poll() is None:
                    if os.name == "nt":
                        subprocess.run(["taskkill.exe","/PID",str(proc.pid),"/T","/F"],
                                       capture_output=True,timeout=5)
                    else:
                        proc.terminate()
                    proc.wait(timeout=5)
        if proc.returncode or not (path/"result.json").exists():
            raise RuntimeError(f"Codex CLI zakończył pracę z kodem {proc.returncode}.")
        return json.loads((path/"result.json").read_text(encoding="utf-8-sig"))

class Round:
    def __init__(self, shops, github):
        self.shops, self.github = shops, github
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=10)
        self.events = deque(maxlen=50)
        self.samples = [deque(maxlen=240),deque(maxlen=240)]
        self.phase, self.error = "ready",""
        self.id, self.room = secrets.token_hex(5), ""
        self.since, self.time_used, self.duration = 0,0,900
        self.sides = ("students","ai")
        self.sequence, self.auto, self.warm_count = 0,False,0
        self.flags, self.active = [],[]
        self.order_running = [0,0]
        self.player = [{},{}]
        self.setup_players()

    def setup_players(self):
        for lane in self.player:
            lane.update(version="",sha="",rules={},probes={},pending=None,branch="",
                        scores={},diagnosis={},orders=0,ok=0,cash=0,loss=0,history=deque(maxlen=20),
                        stage="Oczekiwanie",failures=0,gap=0, last_status=0,agent=False)

    def log(self, label, detail="", side=None):
        with self.lock:
            self.events.appendleft(dict(at=self.elapsed(),label=label,detail=str(detail)[:2200],side=side))

    def elapsed(self):
        if self.phase=="live":
            return min(self.duration,self.time_used+time.monotonic()-self.since)
        return self.time_used

    def start(self, minutes, filters, auto, warm=30):
        if type(minutes) is not int or not 1<=minutes<=60 or not filters or any(c not in CASES for c in filters):
            raise ValueError("Wybierz usterki oraz czas od 1 do 60 minut.")
        if self.phase!="ready" or any(p["pending"] for p in self.player):
            raise ValueError("Poczekaj na gotowość obu sklepów.")
        if auto and not CODEX:
            raise ValueError("Brak Codex CLI.")
        self.phase, self.auto = "preparing",auto
        self.active, self.duration, self.room = list(set(filters)),minutes*60,secrets.token_urlsafe(7)
        self.pool.submit(self.prepare,self.id,warm)

    def prepare(self,rid,warm):
        try:
            responses = [shop.send("/control/probe",{"faults":[]}) for shop in self.shops]
            baseline = responses[0]["version"]
            if ((responses[1]["version"] != baseline) or
                (self.github and self.github.baseline != baseline) or
                not all(all(result[0] for result in data["probes"].values()) for data in responses)):
                raise ValueError("Sklepy muszą wystartować z tego samego zdrowego commita bazowego.")
            rules = self.github.rules(baseline) if self.github else json.loads(RULES.read_text(encoding="utf-8"))
            branches = [self.github.branch(rid,side) if self.github else side for side in self.sides]
            with self.lock:
                for i,lane in enumerate(self.player):
                    lane.update(sha=baseline,version=baseline,rules=rules.copy(),branch=branches[i],probes=responses[i]["probes"])
                self.warm_count,self.phase = warm,"warmup"
                self.log("Rozgrzewka")
        except Exception as exc:
            with self.lock:
                self.phase,self.error="end",str(exc)
                self.log("Przygotowanie nie powiodło się",exc)

    def finish(self, phase):
        self.time_used=self.elapsed()
        self.phase=phase

    def run(self):
        while True:
            tick = time.monotonic()
            with self.lock:
                if self.phase=="live" and self.elapsed()>=self.duration:
                    self.finish("end")
                    self.log("Koniec rundy")
                if self.phase=="warmup" and self.warm_count<=0:
                    self.phase="arming"
                    self.pool.submit(self.arm,self.id)
                if self.phase in ("live","warmup"):
                    self.sequence += 1
                    if self.phase=="warmup":
                        self.warm_count -= 1
                    rid = self.id if self.phase=="live" else self.id+"-warm"
                    order = cart(rid,self.sequence)
                    for i in range(2):
                        if self.order_running[i] < 4:
                            self.order_running[i]+=1
                            self.pool.submit(self.send_order,i,self.id,rid,order,self.flags.copy())
                        else:
                            self.player[i]["gap"]+=1
                if self.phase not in ("ready","preparing","resetting"):
                    for i,lane in enumerate(self.player):
                        if not lane.get("syncing"):
                            lane["syncing"]=True
                            self.pool.submit(self.sync,i,self.id)
            time.sleep(max(.05,1-(time.monotonic()-tick)))

    def arm(self,rid):
        try:
            probes = [shop.send("/control/probe",{"faults":self.active})["probes"] for shop in self.shops]
            if any(row[case][0] for row in probes for case in self.active):
                raise ValueError("Nie udało się potwierdzić aktywacji wszystkich usterek.")
            with self.lock:
                if self.id!=rid or self.phase!="arming":
                    return
                self.flags=self.active.copy()
                for lane,one in zip(self.player,probes):
                    lane.update(probes=one,orders=0,ok=0,cash=0,loss=0,gap=0,failures=0)
                self.phase,self.since="live",time.monotonic()
                self.log("Incydent rozpoczęty")
                if self.auto:
                    self.launch_ai()
        except Exception as exc:
            with self.lock:
                self.error=str(exc)
                self.finish("end")

    def send_order(self,i,game_id,rid,order,faults):
        t = time.monotonic()
        try:
            shop=self.shops[i]
            body=dict(round=rid,order=order,faults=faults)
            catalog=shop.send("/api/catalog",body) if not order["cached"] else {"available":True}
            if catalog["available"]:
                shop.send("/api/quote",body)
                data=shop.send("/api/orders",body)
            else:
                total=PRODUCTS[order["sku"]]*order["units"]
                data=dict(ok=False,stage="Katalog",cash=0,
                          expected=total*(90 if order["coupon"] else 100)//100)
        except (OSError,ValueError) as exc:
            with self.lock:
                if game_id==self.id:
                    lane=self.player[i]
                    lane["gap"]+=1
                    lane["failures"]+=1
                    if lane["failures"]>=8 and self.phase=="live" and not lane["pending"]:
                        self.error="Brak pomiaru sklepu. Wznów po przywróceniu połączenia."
                        self.finish("paused")
            return
        finally:
            with self.lock:
                self.order_running[i]-=1
        with self.lock:
            if game_id!=self.id or (rid.endswith("-warm") and self.phase not in ("warmup","arming")):
                return
            lane=self.player[i]
            lane["orders"]+=1
            lane["failures"]=0
            lane["ok"]+=int(data["ok"])
            lane["cash"]+=data["cash"]
            lane["loss"]+=max(0,data["expected"]-data["cash"])
            ms=round((time.monotonic()-t)*1000)
            self.samples[i].append((time.monotonic(),int(data["ok"]),ms))
            lane["history"].appendleft(dict(order=order["order_id"],stage=data["stage"],cash=data["cash"],ms=ms))

    def submit(self,i,body,rid):
        with self.lock:
            lane=self.player[i]
            if self.phase!="live" or rid!=self.id or lane["pending"] or body.get("sha")!=lane["sha"]:
                raise ValueError("Trwa wdrożenie albo zgłoszenie dotyczy starej wersji.")
            rules=validate(body["rules"])
            patched=Engine(rules)
            if not all(item[0] for item in patched.probes([]).values()):
                raise ValueError("Poprawka psuje działający sklep.")
            matches=patched.probes(self.flags)
            eligible=[case for case in self.flags if matches[case][0] and not lane["probes"][case][0]]
            if rules==lane["rules"] or not eligible:
                raise ValueError("Zmiana nie usuwa aktywnej usterki.")
            explanation=str(body.get("reason",""))[:400].strip()
            if not explanation:
                raise ValueError("Podaj diagnozę i dowód z logów.")
            for case in eligible:
                lane["diagnosis"].setdefault(case,self.elapsed())
            lane["pending"]={"rules":rules,"start":time.monotonic(),"sha":None,"checks":0}
            lane["stage"]="Przygotowanie commita"
            details = json.dumps({k:[lane["rules"][k],rules[k]] for k in CASES if rules[k]!=lane["rules"][k]},ensure_ascii=False)
            self.log("Zgłoszono poprawkę",explanation+"\n"+details,i)
            branch,previous=lane["branch"],lane["sha"]
        if not self.github:
            version=self.shops[i].apply(rules)
            with self.lock:
                lane["pending"]["sha"]=version
            return
        try:
            sha=self.github.publish(branch,previous,rules)
            with self.lock:
                lane.update(sha=sha,rules=rules)
                lane["pending"]["sha"]=sha
            self.github.dispatch(self.sides[i],branch,sha)
        except Exception as exc:
            with self.lock:
                # The dispatch reply can be lost. If a SHA exists, keep reconciling until CI responds.
                if not lane["pending"]["sha"]:
                    lane["pending"]=None
                lane["stage"]="Błąd wysłania"
                self.log("GitHub zgłosił błąd",exc,i)
            raise

    def sync(self,i,rid):
        lane=self.player[i]
        try:
            with self.lock:
                flags=self.flags.copy()
            data=self.shops[i].send("/control/probe",{"faults":flags})
            with self.lock:
                if self.id!=rid or flags!=self.flags:
                    return
                current=data["version"]
                lane.pop("sync_error",None)
                lane["version"],lane["probes"]=current,data["probes"]
                desired=lane["pending"]
                if self.phase=="live":
                    for case in self.active:
                        if not lane["probes"][case][0]:
                            lane["scores"].pop(case,None)
                if desired and desired["sha"]==current:
                    lane.update(rules=desired["rules"],sha=current,pending=None,stage="Wdrożenie zweryfikowane")
                    if self.phase in ("live","paused") and self.elapsed()<self.duration:
                        for case in self.active:
                            if lane["probes"][case][0] and case in lane["diagnosis"] and case not in lane["scores"]:
                                lane["scores"][case]=self.elapsed()
                                self.log("Próba po wdrożeniu OK",case,i)
                    if self.phase=="live" and len(self.player[0]["scores"])==len(self.active) and (
                            not self.auto or len(self.player[1]["scores"])==len(self.active)):
                        self.finish("end")
                    elif i==1 and len(lane["scores"])<len(self.active):
                        self.launch_ai()
                if desired is lane["pending"] and desired and desired["sha"] and self.github and (
                        time.monotonic()-lane["last_status"]>=7):
                    lane["last_status"]=time.monotonic()
                else:
                    desired=None
            if desired:
                stage,url=self.github.status(self.sides[i],desired["sha"])
                with self.lock:
                    if self.id==rid and lane["pending"] is desired:
                        lane["stage"]=stage
                        if stage in ("failure","cancelled","timed_out","skipped","action_required") or (
                                stage=="queued" and time.monotonic()-desired["start"]>120):
                            lane["pending"]=None
                            self.log("CI nie wdrożyło wersji",url or stage,i)
            if i==0:
                self.mirror_team(rid)
        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
            with self.lock:
                if self.id==rid and not lane.get("sync_error"):
                    lane["sync_error"]=str(exc)
                    self.log("Błąd synchronizacji",exc,i)
        finally:
            with self.lock:
                lane["syncing"]=False

    def mirror_team(self,rid):
        with self.lock:
            if rid!=self.id:
                return
            lane=self.player[0]
            room=self.room
            snapshot={k:lane[k] for k in ("sha","rules","probes")}
            snapshot.update(status=lane["stage"], editable=self.phase=="live" and not lane["pending"],
                            expires=time.time()+6)
        requests=self.shops[0].send("/control/team",dict(room=room,team=snapshot))
        for request in requests:
            try:
                self.submit(0,request,rid)
            except Exception as exc:
                with self.lock:
                    lane["stage"]="Odrzucono poprawkę"
                    self.log("Odrzucono poprawkę",exc,0)

    def launch_ai(self):
        lane=self.player[1]
        if not self.auto or not CODEX or self.phase!="live" or lane["pending"] or lane["agent"]:
            return
        lane["agent"]=True
        rid,sha=self.id,lane["sha"]
        rules,probes=lane["rules"].copy(),deepcopy(lane["probes"])
        def valid():
            with self.lock:
                return self.id==rid and self.phase=="live"
        def report(label,detail):
            if valid():
                self.log(label,detail,1)
        def work():
            submitted=False
            try:
                report("AI analizuje telemetrię","")
                result=ask_agent(rules,probes,report,valid)
                self.submit(1,dict(sha=sha,**result),rid)
                submitted=True
            except Exception as exc:
                report("Próba AI zakończona",exc)
            finally:
                with self.lock:
                    lane["agent"]=False
                    if submitted and not lane["pending"] and len(lane["scores"])<len(self.active):
                        self.launch_ai()
        self.pool.submit(work)

    def reset(self):
        if self.phase not in ("paused","end") or any(p["pending"] for p in self.player):
            raise ValueError("Zatrzymaj rundę i poczekaj na zakończenie wdrożeń.")
        self.phase="resetting"
        self.room=""
        def work():
            try:
                if self.github:
                    sha=self.github.baseline
                    try:
                        already_on_baseline=all(s.send("/health")["version"]==sha for s in self.shops)
                    except OSError:
                        already_on_baseline=False
                    if not already_on_baseline:
                        self.github.dispatch("both",self.github.default,sha)
                    deadline=time.monotonic()+900
                    while time.monotonic()<deadline:
                        try:
                            if all(s.send("/health")["version"]==sha for s in self.shops):
                                break
                        except OSError:
                            pass
                        time.sleep(5)
                    else:
                        raise TimeoutError("Wdrożenie obrazu bazowego nie zostało potwierdzone.")
                else:
                    rules=json.loads(RULES.read_text(encoding="utf-8"))
                    for shop in self.shops:
                        shop.apply(rules,"local")
                self.shops[0].send("/control/team",dict(room="",team={}))
                with self.lock:
                    self.id=secrets.token_hex(5)
                    self.phase,self.error,self.flags,self.active,self.time_used="ready","",[],[],0
                    self.sequence=0
                    for p in self.player:
                        p.clear()
                    self.setup_players()
                    self.events.clear()
                    for samples in self.samples:
                        samples.clear()
            except Exception as exc:
                with self.lock:
                    self.phase,self.error="end",str(exc)
        self.pool.submit(work)

    def view(self,host):
        now=time.monotonic()
        lanes=[]
        for i,p in enumerate(self.player):
            recent=[(ts,ok,ms) for ts,ok,ms in self.samples[i] if now-ts<=60]
            buckets=[sum(ok for t,ok,_ in recent if int((now-t)//5)==j) for j in reversed(range(12))]
            times=sorted(ms for _,_,ms in recent)
            lanes.append(dict(**{key:p[key] for key in ("orders","ok","cash","loss","gap","scores","diagnosis","stage","version")},
                              probes={k:v if host or self.phase=="end" else [v[0]] for k,v in p["probes"].items()},
                              series=buckets,p95=times[int((len(times)-1)*.95)] if times else None,
                              history=list(p["history"])[:5],busy=bool(p["pending"]),agent=p["agent"]))
        winner=None
        if self.phase=="end" and self.auto and self.active:
            rank=[(-len(p["scores"]),max(p["scores"].values(),default=0)) for p in self.player]
            winner="Remis" if rank[0]==rank[1] else "Studenci" if rank[0]<rank[1] else "AI"
        return dict(phase=self.phase,left=round(self.duration-self.elapsed()),duration=self.duration,
                    room=self.room if host else "",cli=bool(CODEX),cases=list(zip(CASES,LABELS)),
                    active=self.active,lanes=lanes,error=self.error,warm=self.warm_count,winner=winner,
                    student_url=self.shops[0].url if host else "",
                    events=[dict(e,detail=e["detail"] if host or self.phase=="end" else "")
                            for e in list(self.events)[:16]])

class LocalShop:
    """Executes the same HTTP handlers in the local rehearsal servers."""
    def __init__(self, port, role, token):
        self.url=f"http://127.0.0.1:{port}"
        self.token=token
        self.client=AzureShop.__new__(AzureShop)
        self.client.url,self.client.token=self.url,token
        self.store=Store()
        self.store.token,self.store.role,self.store.version=token,role,"local"
        self.store.room,self.store.team,self.store.submissions="",{},[]
        from ..store.shop_server import Handler
        server=Server(("127.0.0.1",port),Handler)
        server.store=self.store
        threading.Thread(target=server.serve_forever,daemon=True).start()

    def send(self,path,body=None):
        return self.client.send(path,body)

    def apply(self,rules,version=None):
        with self.store.lock:
            self.store.engine=Engine(rules)
            self.store.version=version or secrets.token_hex(20)
            return self.store.version

class Handler(HttpHandler):
    def allowed(self):
        host=f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host")==host and self.headers.get("Origin","http://"+host)=="http://"+host

    def host(self):
        return secrets.compare_digest(self.headers.get("X-Host","").encode(),self.server.token.encode())

    def do_GET(self):
        if not self.allowed():
            return self.send(403,{})
        if self.path in ("/","/host"):
            return self.send(200,(BASE/"mission.html").read_bytes())
        if self.path=="/state":
            with self.server.game.lock:
                return self.send(200,self.server.game.view(self.host()))
        self.send(404,{})

    def do_POST(self):
        if not self.allowed() or not self.host() or self.path!="/action":
            return self.send(403,{})
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<2500:
                raise ValueError("Niepoprawne żądanie.")
            data=json.loads(self.rfile.read(length))
            game=self.server.game
            with game.lock:
                action=data["action"]
                if action=="start":
                    game.start(data["minutes"],data["faults"],data.get("auto") is True,self.server.warm)
                elif action=="pause" and game.phase=="live":
                    game.finish("paused")
                elif action=="resume" and game.phase=="paused":
                    game.phase,game.since,game.error="live",time.monotonic(),""
                elif action=="end" and game.phase in ("live","paused","warmup","arming"):
                    game.finish("end")
                elif action=="reset":
                    game.reset()
                elif action=="ai" and game.phase=="live":
                    game.launch_ai()
                else:
                    raise ValueError("Akcja jest teraz niedostępna.")
            self.send(200,{})
        except (ValueError,KeyError,TypeError) as exc:
            self.send(400,dict(error=str(exc)))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--config",type=Path)
    parser.add_argument("--local",action="store_true")
    parser.add_argument("--port",type=int,default=8710)
    parser.add_argument("--warm",type=int,default=30)
    parser.add_argument("--open",action="store_true")
    options=parser.parse_args()
    sides=("students","ai")
    if options.local:
        os.environ.setdefault("LAB10_TOKEN",secrets.token_urlsafe(24))
        shops=[LocalShop(options.port+i+1,side,secrets.token_urlsafe(24)) for i,side in enumerate(sides)]
        github=None
    elif options.config:
        cfg=json.loads(options.config.read_text(encoding="utf-8-sig"))
        shops=[AzureShop(cfg[side],os.environ["LAB10_TOKEN_"+side.upper()]) for side in sides]
        github=Github(cfg["repo"],cfg["default"],cfg["baseline"])
    else:
        parser.error("Use --local for rehearsal or --config PATH for Azure.")
    game=Round(shops,github)
    server=Server(("127.0.0.1",options.port),Handler)
    server.game,server.token,server.warm=game,secrets.token_urlsafe(24),max(0,min(60,options.warm))
    threading.Thread(target=game.run,daemon=True).start()
    base=f"http://127.0.0.1:{options.port}"
    print("Projektor",base,"\nProwadzący",base+"/host#"+server.token,
          "\nStudenci",shops[0].url+"/team",flush=True)
    if options.open:
        webbrowser.open(base)
        webbrowser.open(base+"/host#"+server.token)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        game.pool.shutdown(wait=False,cancel_futures=True)

if __name__=="__main__":
    main()
