"""The sample sales file a merchant downloads from the upload screen (served at GET /sample.csv).

It is built so every customer finding can appear: 40 customers in five behaviour groups over 11 months of 2026,
six everyday products, and one real bundle (chai with biscuits). A test runs it through the same pipeline as an
upload and checks all five findings come out, so the template and the pipeline cannot drift apart.
Synthetic data for demonstration only: no real shop or customer.
"""
from __future__ import annotations

HEADER = "Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country"

PRODUCTS = {
    "TEA1": ("MASALA CHAI PACK", 120),
    "BIS1": ("BUTTER BISCUITS", 60),
    "RIC1": ("BASMATI RICE 1KG", 140),
    "DAL1": ("TOOR DAL 1KG", 160),
    "OIL1": ("SUNFLOWER OIL 1L", 180),
    "SOP1": ("BATH SOAP", 45),
}

# Baskets cycle by bill number. Chai and biscuits share 3 of every 8 bills, so they appear together far more
# often than chance (lift above 1): the bundle finding has something real to find.
BASKETS = (("TEA1", "BIS1"), ("RIC1", "DAL1"), ("TEA1", "BIS1"), ("OIL1",),
           ("SOP1", "RIC1"), ("TEA1", "BIS1"), ("DAL1",), ("OIL1", "SOP1"))

# (group, customers, visits as (month, day)). Each group produces one kind of finding.
GROUPS = (
    ("champions", 8, tuple((m, 5) for m in range(1, 12))),               # every month, still buying
    ("loyal", 8, tuple((m, 12) for m in range(1, 12, 2))),               # every other month
    ("at_risk", 8, tuple((m, 18) for m in range(1, 7)) + ((10, 20),)),   # monthly till June, then quiet
    ("new", 8, ((7, 22), (8, 9), (10, 3))),                              # joined in July, back in August
    ("lost", 8, ((2, 25),)),                                             # one visit in February
)


def _visits(group: str, k: int, visits: tuple[tuple[int, int], ...]) -> list[tuple[int, int]]:
    """A little realism: two Champions go quiet after August and one Lost customer comes back."""
    out = list(visits)
    if group == "champions" and k >= 6:
        out = [v for v in out if v[0] <= 8]
    if group == "lost" and k == 0:
        out.append((10, 14))
    return out


def sample_sales_csv() -> str:
    lines, bill, customer = [HEADER], 5001, 101
    for group, n, visits in GROUPS:
        for k in range(n):
            for month, day in _visits(group, k, visits):
                date = f"2026-{month:02d}-{min(day + k % 3, 28):02d}"
                for code in BASKETS[bill % len(BASKETS)]:
                    name, price = PRODUCTS[code]
                    quantity = 1 + (customer + month) % 3
                    lines.append(f"{bill},{code},{name},{quantity},{date},{price},{customer},India")
                bill += 1
            customer += 1
    return "\n".join(lines) + "\n"
