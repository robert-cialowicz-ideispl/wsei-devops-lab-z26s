import ast
import json
from pathlib import Path

RULES = Path(__file__).with_name("rules.json")
CASES = ("catalog", "payment", "discount", "orders")
LABELS = ("Katalog", "Płatności", "Rabaty", "Zamówienia")
PRODUCTS = {"laptop": 5900, "mysz": 12000, "monitor": 47000}
NAMES = {"catalog": {"incident"}, "payment": {"price_pln", "incident"},
         "discount": {"incident"}, "orders": {"order_id", "request_id", "incident"}}
SYNTAX = (ast.Expression, ast.IfExp, ast.Name, ast.Load, ast.Constant, ast.BinOp,
          ast.Add, ast.Sub, ast.Mult, ast.FloorDiv, ast.Compare, ast.Eq, ast.NotEq)

def validate(rules):
    if not isinstance(rules, dict) or set(rules) != set(CASES):
        raise ValueError("Oczekiwano czterech wyrażeń zgodnych z warsztatem.")
    for case, formula in rules.items():
        if not isinstance(formula, str) or not 1 <= len(formula) <= 120:
            raise ValueError(f"{case}: niepoprawne wyrażenie.")
        tree = ast.parse(formula, mode="eval")
        nodes = list(ast.walk(tree))
        if len(nodes) > 24 or any(not isinstance(node, SYNTAX) for node in nodes):
            raise ValueError(f"{case}: użyj wyłącznie warunków, liczb i prostych działań.")
        for node in nodes:
            if isinstance(node, ast.Name) and node.id not in NAMES[case]:
                raise ValueError(f"{case}: nieznana zmienna {node.id}.")
            if isinstance(node, ast.Constant) and (type(node.value) not in (int, bool)
                                                   or abs(node.value) > 10000):
                raise ValueError(f"{case}: niedozwolona stała.")
    return rules

class Engine:
    def __init__(self, rules=None):
        config = validate(json.loads(RULES.read_text(encoding="utf-8")) if rules is None else rules)
        self.rules = {case: compile(expr, "rules.json", "eval") for case, expr in config.items()}

    def value(self, case, enabled, **variables):
        return eval(self.rules[case], {"__builtins__": {}}, dict(incident=case in enabled, **variables))

    def quote(self, total, coupon, enabled):
        bps = self.value("discount", enabled) if coupon else 0
        if type(bps) is not int or not 0 <= bps <= 10000:
            raise ValueError("Niepoprawna wartość rabatu.")
        return total * (10000 - bps) // 10000

    def authorize(self, cents, enabled):
        # The test payment gateway checks units only. All demo prices use integer PLN.
        sent = self.value("payment", enabled, price_pln=cents//100)
        return sent == cents, sent

    def catalog(self, enabled):
        return self.value("catalog", enabled) == 8080

    def order_key(self, enabled, order_id, request_id):
        output = self.value("orders", enabled, order_id=order_id, request_id=request_id)
        if output not in (order_id, request_id):
            raise ValueError("Klucz zapisu musi identyfikować zamówienie lub żądanie.")
        return output

    def probes(self, enabled):
        catalog = self.catalog(enabled)
        paid, sent = self.authorize(5900, enabled)
        quote = self.quote(20000, True, enabled)
        key1 = self.order_key(enabled, "O-93", "R-11")
        key2 = self.order_key(enabled, "O-93", "R-12")
        return {
            "catalog": (catalog, f"nasłuch 8080, klient port {self.value('catalog', enabled)}"),
            "payment": (paid, f"operator: amount={sent} gr, oczekiwano 5900 gr"),
            "discount": (quote == 18000, f"LAB10 od 200 PLN daje {quote/100:.2f} PLN; oczekiwano 180 PLN"),
            "orders": (key1 == key2, f"O-93 po ponowieniu: klucze {key1}, {key2}"),
        }

def cart(round_id, number):
    product = list(PRODUCTS)[number % len(PRODUCTS)]
    return dict(order_id=f"{round_id}-{number}", sku=product, units=number % 3 + 1,
                coupon=number % 3 == 0, cached=number % 4 == 0,
                cod=number % 4 == 0, retry=number % 5 == 0)
