import hmac
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .engine import CASES, PRODUCTS, Engine

def purchase(engine, row, enabled, seen):
    subtotal = PRODUCTS[row["sku"]] * row["units"]
    expected = subtotal * (90 if row["coupon"] else 100) // 100
    if not row["cached"] and not engine.catalog(enabled):
        return dict(ok=False, stage="Katalog", expected=expected, cash=0, duplicate=False)
    if row["retry"]:
        # Retry an already authorized order without charging the customer twice.
        first = engine.order_key(enabled, row["order_id"], row["order_id"]+"-A")
        retry = engine.order_key(enabled, row["order_id"], row["order_id"]+"-B")
    else:
        first = engine.order_key(enabled, row["order_id"], row["order_id"]+"-A")
        retry = first
    total = engine.quote(subtotal, row["coupon"], enabled)
    # The mock card gateway receives a separate integer-PLN invoice for the payment
    # scenario. Coupon carts exercise pricing and storage with cash on delivery.
    paid = row["cod"] or row["coupon"] or engine.authorize(total, enabled)[0]
    if not paid:
        return dict(ok=False, stage="Płatność", expected=expected, cash=0, duplicate=False)
    fresh = first not in seen
    seen.add(first)
    duplicate = row["retry"] and retry not in seen
    seen.add(retry)
    return dict(ok=total == expected and not duplicate, stage="Duplikat" if duplicate else
                "Zły rabat" if total != expected else "Zapisano",
                cash=total if fresh else 0, expected=expected, duplicate=duplicate)

class Store:
    def __init__(self):
        self.engine = Engine()
        self.version = os.getenv("LAB10_VERSION", "local")
        self.role = os.getenv("LAB10_ROLE", "students")
        self.token = os.environ["LAB10_TOKEN"]
        self.lock = threading.Lock()
        self.sessions = {}

    def order(self, rid, row, enabled):
        with self.lock:
            if rid not in self.sessions and len(self.sessions) >= 4:
                self.sessions.pop(next(iter(self.sessions)))
            seen, results = self.sessions.setdefault(rid, (set(), {}))
            if row["order_id"] not in results:
                if len(results) >= 7200:
                    raise ValueError("Limit zamówień w tej rundzie.")
                results[row["order_id"]] = purchase(self.engine, row, enabled, seen)
            return results[row["order_id"]]

    def probe(self, enabled):
        return self.engine.probes(enabled)

class Server(ThreadingHTTPServer):
    daemon_threads = True

class Handler(BaseHTTPRequestHandler):
    def send(self, code, payload):
        if isinstance(payload, bytes):
            body, content_type = payload, "text/html; charset=utf-8"
        else:
            body, content_type = json.dumps(payload,ensure_ascii=False).encode(), "application/json; charset=utf-8"
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        return hmac.compare_digest(self.headers.get("Authorization","").encode(),
                                   ("Bearer "+self.server.store.token).encode())

    def do_GET(self):
        route = urlsplit(self.path).path
        if route == "/health":
            self.send(200, dict(status="ok", version=self.server.store.version))
        elif route in ("/", "/team") and self.server.store.role == "students":
            self.send(200, Path(__file__).with_name("team.html").read_bytes())
        else:
            self.send(404, {})

    def do_POST(self):
        route = urlsplit(self.path).path
        store = self.server.store
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16000:
                raise ValueError("Niepoprawna długość danych.")
            body = json.loads(self.rfile.read(length))
            with store.lock:
                if route == "/team/poll" and store.role == "students":
                    if not store.room or not hmac.compare_digest(
                            str(body.get("room","")).encode(), store.room.encode()):
                        return self.send(403, dict(error="Wpisz kod podany przez prowadzącego."))
                    self.send(200, store.team)
                    return
                if route == "/team/patch" and store.role == "students":
                    if not store.room or not hmac.compare_digest(
                            str(body.get("room","")).encode(), store.room.encode()):
                        return self.send(403, dict(error="Wpisz kod rundy."))
                    if not store.team.get("editable") or time.time() > store.team.get("expires", 0):
                        raise ValueError("Runda nie przyjmuje poprawek.")
                    if body.get("sha") != store.team.get("sha"):
                        raise ValueError("Pobierz aktualną wersję kodu.")
                    if len(store.submissions) >= 6:
                        raise ValueError("Kolejka jest pełna.")
                    store.submissions.append({k:body.get(k) for k in ("sha","rules","reason")})
                    return self.send(202, dict(message="Prowadzący odebrał zgłoszenie do przetworzenia."))
            if not self.authorized():
                return self.send(403, dict(error="Brak dostępu."))
            if route == "/control/team":
                with store.lock:
                    if store.room != body["room"]:
                        store.submissions.clear()
                    store.room = body["room"]
                    store.team = body["team"]
                    result, store.submissions = store.submissions, []
                return self.send(200, result)
            enabled = body.get("faults", [])
            if not isinstance(enabled, list) or any(case not in CASES for case in enabled):
                raise ValueError("Nieznany scenariusz.")
            if route == "/control/probe":
                return self.send(200, dict(version=store.version, probes=store.probe(enabled)))
            if route == "/api/catalog":
                available=store.engine.catalog(enabled)
                return self.send(200,dict(available=available,products=PRODUCTS if available else {}))
            if route == "/api/quote":
                total=PRODUCTS[body["order"]["sku"]]*body["order"]["units"]
                return self.send(200,dict(cash=store.engine.quote(total,body["order"]["coupon"],enabled)))
            if route == "/api/orders":
                rid, row = body["round"], body["order"]
                if (not re.fullmatch(r"[a-z0-9-]{1,48}", rid) or
                    not re.fullmatch(re.escape(rid)+r"-[0-9]{1,6}", row["order_id"]) or
                    type(row["units"]) is not int or not 1 <= row["units"] <= 3 or
                    any(type(row[k]) is not bool for k in ("coupon","cached","cod","retry"))):
                    raise ValueError("Niepoprawny koszyk.")
                return self.send(200, store.order(rid,row,enabled))
            self.send(404, {})
        except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError, SyntaxError):
            self.send(400, dict(error="Niepoprawne dane, nieaktualna wersja lub niedostępna akcja."))

    def log_message(self, fmt, *args):
        if str(args[1]) not in ("200","202"):
            super().log_message(fmt,*args)

def serve():
    store = Store()
    store.room, store.team, store.submissions = "", {}, []
    server = Server(("0.0.0.0", int(os.getenv("PORT","8080"))), Handler)
    server.store = store
    server.serve_forever()

if __name__ == "__main__":
    serve()
