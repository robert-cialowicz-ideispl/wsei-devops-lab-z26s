"""Independent shop instances with deterministic synthetic transactions."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Case:
    name: str
    metric: str
    goal: str
    key: str
    healthy: str
    broken: str
    explanation: str

CASES = (
    Case("Katalog", "Dostępność", "100%", "CATALOG_PORT", "8080", "8081",
         "Klient łączy się z innym portem niż ten, na którym nasłuchuje katalog."),
    Case("Płatności", "Autoryzacje", "100%", "AMOUNT_SCALE", "100", "1",
         "Bramka przyjmuje grosze. Wysłanie kwoty w złotych zaniża ją stukrotnie."),
    Case("Promocje", "Rabat LAB10", "10%", "LAB10_BPS", "1000", "100",
         "100 punktów bazowych to 1%. Kampania wymaga 1000 punktów bazowych."),
    Case("Zamówienia", "Duplikaty", "0%", "DEDUPE_BY", "order_id", "request_id",
         "Ponowiona próba ma nowy request_id, ale nadal dotyczy tego samego order_id."),
)
SPEC = [
    "Każda sonda działa osobno na stałym zestawie danych. /health sprawdza proces API.",
    "Katalog ma zwrócić listę produktów. Przeglądarka korzysta z publicznego portu HTTPS.",
    "Bramka porównuje kwotę z fakturą. Pole amount ma być liczbą groszy, 1 PLN = 100 gr.",
    "Kod LAB10 daje 10% rabatu na każdy produkt. 1 punkt bazowy (bps) to 0,01%.",
    "Po ponowieniu żądania dla tego samego zamówienia ma powstać dokładnie jeden rekord.",
]
CODE = [
    "catalog = connect(CATALOG_HOST, CATALOG_PORT)",
    "gateway.authorize(amount = round(price_pln * AMOUNT_SCALE))",
    "total = price_pln * (10000 - LAB10_BPS) / 10000",
    "orders.insert_if_new(key = event[DEDUPE_BY], data = event)",
]

class Shop:
    def __init__(self, active=()):
        self.config = dict(PUBLIC_PORT="443", CATALOG_HOST="catalog", CATALOG_PORT="8080",
                           TIMEOUT_MS="2500", CURRENCY="PLN", AMOUNT_SCALE="100",
                           LAB10_BPS="1000", MAX_DISCOUNT_BPS="2500",
                           RETRIES="2", DEDUPE_BY="order_id", LOG_LEVEL="INFO")
        for i, case in enumerate(CASES):
            self.config[case.key] = case.broken if i in active else case.healthy

    def probe(self):
        c = self.config
        port = int(c["CATALOG_PORT"])
        catalog = {8080: ["Laptop", "Mysz", "Monitor"]}.get(port)
        prices = (59, 120, 470)
        sent = [price * int(c["AMOUNT_SCALE"]) for price in prices]
        matched = sum(amount == price * 100 for price, amount in zip(prices, sent))
        bps = int(c["LAB10_BPS"])
        due = 200 * (10000 - bps) / 10000
        events = [dict(request_id=req, order_id="O-93") for req in ("R-11", "R-12")]
        saved = {event[c["DEDUPE_BY"]] for event in events}
        return [
            (bool(catalog), "100%" if catalog else "0%",
             ["catalog | listening on 0.0.0.0:8080", "proxy | HTTPS :443 → shop",
              f"shop | GET catalog:{port}/items → " + ("200 OK" if catalog else "ECONNREFUSED"),
              "probe | GET /products → " + ("200 OK" if catalog else "503 Unavailable")]),
            (matched == 3, f"{matched / 3:.0%}",
             ["shop | invoice PL-81 total=59.00 PLN", f"gateway | amount={sent[0]} expected=5900",
              f"gateway | accepted={matched}/3", "gateway | " + ("OK" if matched == 3 else "AMOUNT_MISMATCH")]),
            (due == 180, f"{bps / 100:g}%",
             ["campaign | LAB10 active, base=200.00 PLN", f"pricing | total={due:.2f} PLN",
              "probe | expected total=180.00 PLN", "shop | POST /quote → 200 OK"]),
            (len(saved) == 1, f"{len(saved)-1:.0%}",
             ["ingress | order_id=O-93 request_id=R-11", "proxy | timeout after commit, retry",
              "ingress | order_id=O-93 request_id=R-12", f"db | rows for O-93 = {len(saved)}"]),
        ]

    def evidence(self):
        return dict(spec=SPEC, code=CODE, config=self.config.copy(),
                    logs={c.name: row[2] for c, row in zip(CASES, self.probe())})

    def fix(self, key, value):
        for i, case in enumerate(CASES):
            if key == case.key and value == case.healthy and not self.probe()[i][0]:
                self.config[key] = value
                assert self.probe()[i][0]
                return i
        return None
