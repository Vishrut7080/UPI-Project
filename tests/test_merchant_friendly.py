"""Merchant-facing wording: the plain cleaning report, the upload template, and starter questions that answer."""
import re

from fastapi.testclient import TestClient

from src.upi.api.app import create_app
from src.upi.clean.report_text import _indian, plain_quality_notes
from src.upi.rag.answer import default_explainer

CLEAN = {
    "raw_rows": 40, "clean_sales_rows": 40, "clean_unique_customers": 8, "clean_unique_invoices": 20,
    "clean_date_min": "2026-01-12T00:00:00", "clean_date_max": "2026-11-14T00:00:00",
    "clean_total_amount": 1234567.5, "dropped_missing_customer_id_rows": 0, "dropped_bad_date_rows": 0,
    "all_cancelled_invoice_rows": 0, "dropped_nonpositive_price_rows": 0, "dropped_nonpositive_quantity_rows": 0,
}


def test_indian_grouping():
    assert _indian(1234567.5) == "12,34,567.50"
    assert _indian(999) == "999.00"
    assert _indian(100000) == "1,00,000.00"


def test_clean_file_gets_only_the_summary():
    notes = plain_quality_notes(CLEAN)
    assert notes == ["We used 40 of your 40 rows: 8 customers, 20 bills, from 12 Jan 2026 to 14 Nov 2026, "
                     "worth INR 12,34,567.50 in total."]


def test_each_problem_says_what_and_how_to_fix():
    report = {**CLEAN, "raw_rows": 52, "dropped_missing_customer_id_rows": 12, "dropped_bad_date_rows": 1,
              "dropped_nonpositive_price_rows": 2, "all_cancelled_invoice_rows": 3}
    notes = plain_quality_notes(report)
    assert len(notes) == 5
    assert notes[1].startswith("We ignored 12 rows because they had no Customer ID")
    assert "Next time, give every sale a customer number" in notes[1]
    assert notes[2].startswith("We ignored 1 row because")                     # singular
    assert "2026-11-14" in notes[2]
    assert "price" in notes[3]
    assert notes[4].startswith("3 rows had an invoice number starting with C")
    assert not any("dropped_" in n for n in notes)                             # no log-line field names


def test_upload_returns_plain_notes():
    rows = ["Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country"]
    inv = 5001
    for cid in range(1, 7):
        for day in ("2026-01-12", "2026-04-18", "2026-08-22", "2026-11-14"):
            rows.append(f"{inv},TEA1,MASALA CHAI PACK,2,{day},120,{100 + cid},India")
            inv += 1
    rows.append("9999,TEA1,MASALA CHAI PACK,2,2026-11-14,120,,India")       # no customer
    body = TestClient(create_app()).post("/upload", content="\n".join(rows).encode(),
                                         headers={"Content-Type": "text/csv"}).json()
    notes = body["data_quality_notes"]
    assert notes[0].startswith("We used 24 of your 25 rows: 6 customers")
    assert any(n.startswith("We ignored 1 row because they had no Customer ID") for n in notes)


def test_page_has_template_banner_caution_and_ask_entry():
    page = TestClient(create_app()).get("/").text
    for needle in ('id="download-template"', 'id="currency-banner"', "Upload your own sales file",
                   "Treat this one with caution", 'id="open-ask"', "About customers", "is not stored on our server"):
        assert needle in page, needle
    assert page.index("rec-action-head") < page.index("rec-why")             # action leads, finding supports


def test_customer_starter_questions_are_answered():
    page = TestClient(create_app()).get("/").text
    block = page[page.index("About customers"):page.index("About the India market")]
    questions = re.findall(r'data-question="([^"]+)"', block)
    assert len(questions) == 4
    explainer = default_explainer()
    for q in questions:
        answer = explainer.answer(q)
        assert not answer.refused, q
        assert any(c.id.startswith("rec:") for c in answer.citations), q        # cites a finding, not only a definition
