"""Run with python race.py. Only Python's standard library is needed."""
import json
import os
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from shop import CASES, Shop

ROOT = Path(__file__).resolve().parent
CLI = shutil.which("codex.cmd" if os.name == "nt" else "codex")
TOKEN = secrets.token_urlsafe(24)
LOCK = threading.RLock()
SCHEMA = {"type": "object", "additionalProperties": False,
          "properties": {k: {"type": "string"} for k in ("key", "value", "reason")},
          "required": ["key", "value", "reason"]}
PROMPT = """Rywalizujesz ze studentami w diagnozie sklepu. Masz komplet danych w JSON poniżej.
Nie wywołuj narzędzi ani poleceń. Znajdź JEDNĄ nadal obecną awarię, której rozwiązania nie
odrzucono. Zwróć dokładną nazwę klucza konfiguracji, nową wartość jako tekst i krótkie
uzasadnienie po polsku na podstawie logu. Nie rozwiązuj pozostałych usterek w tej odpowiedzi.
"""

class Race:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.reset()

    def reset(self):
        self.run_id = secrets.token_hex(8)
        self.phase, self.active = "ready", []
        self.length = 900
        self.used, self.since = 0, self.clock()
        self.shops = [Shop(), Shop()]
        self.scores = [{}, {}]
        self.attempts = [0, 0]
        self.history = []
        self.auto = False
        self.ai = "Oczekuje na start"
        self.error = ""
        self.rejected = []
        self.generation = 0

    def elapsed(self):
        return min(self.length, self.used + (self.clock()-self.since if self.phase == "live" else 0))

    def stop(self, phase):
        self.used = self.elapsed()
        self.phase = phase
        self.generation += 1
        if self.auto and len(self.scores[1]) < len(self.active):
            self.ai = "Pauza" if phase == "paused" else "Koniec rundy"

    def tick(self):
        if self.phase == "live" and self.elapsed() >= self.length:
            self.stop("end")

    def start(self, ids, minutes, auto):
        if self.phase != "ready" or not ids or not isinstance(ids, list) or not all(
                type(i) is int and i in range(len(CASES)) for i in ids):
            raise ValueError("Wybierz usterki po resecie.")
        if type(minutes) is not int or not 1 <= minutes <= 60:
            raise ValueError("Podaj od 1 do 60 minut.")
        if auto and not CLI:
            raise ValueError("Brak Codex CLI. Wybierz trening.")
        self.active = sorted(set(ids))
        self.length = minutes * 60
        self.shops = [Shop(ids), Shop(ids)]
        self.phase, self.since, self.auto = "live", self.clock(), auto
        self.ai = "Analizuje dane" if auto else "Trening bez AI"

    def submit(self, side, key, value, reason=""):
        self.tick()
        if self.phase != "live" or len(self.scores[side]) == len(self.active):
            raise ValueError("Ta drużyna nie przyjmuje już zgłoszeń.")
        self.attempts[side] += 1
        idx = self.shops[side].fix(str(key).strip().upper(), str(value).strip().lower())
        if idx is None:
            if side:
                self.rejected.append([str(key)[:60], str(value)[:60]])
            return False
        at = self.elapsed()
        self.scores[side][idx] = at
        self.history.append(dict(side=side, idx=idx, at=at, reason=str(reason)[:400]))
        if side and len(self.scores[1]) == len(self.active):
            self.ai = "Wszystkie testy OK"
        if all(len(x) == len(self.active) for x in self.scores[:2 if self.auto else 1]):
            self.stop("end")
        return True

    def winner(self):
        if not self.auto or not self.active:
            return None
        a, b = self.scores
        if self.phase != "end" and max(len(a),len(b)) < len(self.active):
            return None
        rank = lambda s: (-len(s), max(s.values(), default=0))
        return 0 if rank(a) < rank(b) else 1 if rank(b) < rank(a) else 2

    def view(self, mode="board"):
        self.tick()
        state = dict(phase=self.phase, rid=self.run_id, length=self.length, elapsed=self.elapsed(),
                     active=self.active, auto=self.auto, ai=self.ai, scores=self.scores,
                     attempts=self.attempts, winner=self.winner(),
                     cases=[[c.name,c.metric,c.goal] for c in CASES],
                     metrics=[[r[:2] for r in shop.probe()] for shop in self.shops],
                     history=[{k:v for k,v in row.items() if k != "reason"} for row in self.history])
        if mode == "team" and self.phase != "ready":
            state["evidence"] = self.shops[0].evidence()
        if mode == "host":
            state.update(cli=bool(CLI), error=self.error,
                         solutions=[[c.key,c.healthy,c.explanation] for c in CASES], details=self.history)
        return state

GAME = Race()

def run_cli(payload, valid):
    # Only the synthetic evidence is supplied. No checkout or environment dump in the prompt.
    with tempfile.TemporaryDirectory(prefix="lab10-") as tmp:
        schema, output = Path(tmp)/"format.json", Path(tmp)/"result.json"
        schema.write_text(json.dumps(SCHEMA), encoding="utf-8")
        args = [CLI, "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
                "--output-schema", "format.json", "-o", "result.json", "-"]
        with open(Path(tmp)/"cli.log","wb") as stream:
            proc = subprocess.Popen(args, cwd=tmp, stdin=subprocess.PIPE, stdout=stream, stderr=stream,
                                    start_new_session=(os.name != "nt"))
            try:
                proc.stdin.write((PROMPT + json.dumps(payload,ensure_ascii=False)).encode("utf-8"))
                proc.stdin.close()
                deadline = time.monotonic()+120
                while proc.poll() is None:
                    if not valid() or time.monotonic() > deadline:
                        raise TimeoutError("Przekroczono czas lub przerwano próbę.")
                    time.sleep(.25)
            finally:
                if proc.poll() is None:
                    if os.name == "nt":
                        subprocess.run(["taskkill.exe","/PID",str(proc.pid),"/T","/F"],
                                       capture_output=True, timeout=6)
                    else:
                        import signal
                        os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=5)
        if proc.returncode or not output.exists():
            raise ValueError(f"Codex zakończył pracę z kodem {proc.returncode}. Sprawdź logowanie i połączenie.")
        return json.loads(output.read_text(encoding="utf-8-sig"))

def agent(game, rid, generation, runner=run_cli):
    def valid():
        with LOCK:
            game.tick()
            return (game.run_id == rid and game.generation == generation and game.phase == "live"
                    and len(game.scores[1]) < len(game.active))
    for _ in range(8):
        with LOCK:
            if not valid():
                return
            game.ai = f"Analiza • próba {game.attempts[1]+1}"
            payload = game.shops[1].evidence()
            payload["rejected"] = game.rejected.copy()
        try:
            result = runner(payload, valid)
            with LOCK:
                if not valid():
                    return
                game.submit(1,result["key"],result["value"],result["reason"])
        except Exception as exc:
            with LOCK:
                if valid():
                    game.ai = "Błąd CLI • ponów w panelu"
                    game.error = str(exc)[:280]
            return
    with LOCK:
        if valid():
            game.ai, game.error = "Limit prób", "Osiągnięto limit 8 zgłoszeń w tej serii."

def launch():
    if GAME.auto and len(GAME.scores[1]) < len(GAME.active):
        GAME.generation += 1
        GAME.error = ""
        threading.Thread(target=agent, args=(GAME,GAME.run_id,GAME.generation),daemon=True).start()

def command(data, host):
    GAME.tick()
    if data.get("rid") != GAME.run_id:
        raise ValueError("Runda się zmieniła. Odśwież stronę.")
    action = data.get("action")
    if action == "submit":
        return {"ok":GAME.submit(0,data.get("key"),data.get("value"))}
    if not host:
        raise ValueError("Wymagany panel prowadzącego.")
    if action == "start":
        GAME.start(data["ids"], data["minutes"], data.get("auto") is True)
        launch()
    elif action == "reset":
        GAME.reset()
    elif action == "pause" and GAME.phase == "live":
        GAME.stop("paused")
    elif action == "resume" and GAME.phase == "paused":
        GAME.phase, GAME.since = "live", GAME.clock()
        launch()
    elif action == "retry" and GAME.phase == "live" and GAME.error:
        launch()
    elif action == "end" and GAME.phase in ("live","paused"):
        GAME.stop("end")
    else:
        raise ValueError("Akcja jest teraz niedostępna.")
    return {"ok": True}

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        if self.command == "POST" or str(args[1]) != "200":
            super().log_message(fmt,*args)

    def send(self, body, status=200):
        html = isinstance(body,bytes)
        if not html:
            body = json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",("text/html" if html else "application/json")+"; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        addr = "127.0.0.1:"+str(self.server.server_port)
        return self.headers.get("Host")==addr and self.headers.get("Origin","http://"+addr)=="http://"+addr

    def host_auth(self):
        return secrets.compare_digest(self.headers.get("X-Host","").encode(),TOKEN.encode())

    def do_GET(self):
        path = urlsplit(self.path).path
        if not self.allowed():
            return self.send({},403)
        if path in ("/","/team","/host"):
            return self.send((ROOT/"arena.html").read_bytes())
        if path in ("/state/board","/state/team","/state/host"):
            if path == "/state/host" and not self.host_auth():
                return self.send({"error":"Otwórz prywatny adres z terminala."},403)
            with LOCK:
                return self.send(GAME.view(path.split("/")[-1]))
        self.send({},404)

    def do_POST(self):
        if not self.allowed() or self.path!="/action" or self.headers.get("Content-Type")!="application/json":
            return self.send({},403)
        try:
            n = int(self.headers.get("Content-Length","0"))
            if not 0 < n <= 2048:
                raise ValueError("Niepoprawne żądanie.")
            data = json.loads(self.rfile.read(n))
            if not isinstance(data,dict):
                raise ValueError("Oczekiwano obiektu JSON.")
            with LOCK:
                response = command(data,self.host_auth())
            self.send(response)
        except (ValueError,TypeError,KeyError) as exc:
            self.send({"error":str(exc)},400)

if __name__ == "__main__":
    import sys
    server = ThreadingHTTPServer(("127.0.0.1",int(os.environ.get("LAB10_PORT","8710"))),Handler)
    base = f"http://127.0.0.1:{server.server_port}"
    for label, suffix in [("Projektor","/"),("Studenci","/team"),("Prowadzący","/host#"+TOKEN)]:
        print(f"{label:14} {base}{suffix}",flush=True)
        if "--open" in sys.argv and suffix != "/team":
            webbrowser.open_new_tab(base+suffix)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        with LOCK:
            GAME.reset()
        server.server_close()
        for thread in threading.enumerate():
            if thread.name.endswith("(agent)"):
                thread.join(8)
