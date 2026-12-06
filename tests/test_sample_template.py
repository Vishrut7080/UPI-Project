"""The downloadable template shows every finding; a pair is only suggested when it beats chance."""
from fastapi.testclient import TestClient

from src.upi.api.app import create_app
from src.upi.clean.report_text import FINDING_GAPS, missing_finding_notes
from src.upi.customer.sample import HEADER, sample_sales_csv
from tests.test_api import _make_sample_indian_csv

CSV = {"Content-Type": "text/csv"}
ALL_FINDINGS = {metric for metric, _ in FINDING_GAPS}


def test_sample_is_served_as_a_download():
    resp = TestClient(create_app()).get("/sample.csv")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert 'filename="sales_template.csv"' in resp.headers["content-disposition"]
    assert resp.text.splitlines()[0] == HEADER
    assert resp.text == sample_sales_csv()


def test_sample_produces_every_finding_with_a_real_bundle():
    body = TestClient(create_app()).post("/upload", content=sample_sales_csv().encode(), headers=CSV).json()
    rows = {r["metric"]: r for r in body["recommendations"]}
    assert set(rows) == ALL_FINDINGS
    assert body["missing_findings"] == []
    assert rows["top_pair_lift"]["value"] > 1
    assert body["data_quality_notes"][0].startswith("We used 383 of your 383 rows: 40 customers")


def test_sample_answers_the_best_customer_question_directly():
    client = TestClient(create_app())
    client.post("/upload", content=sample_sales_csv().encode(), headers=CSV)
    body = client.post("/ask", json={"question": "What share of revenue comes from my best customers?",
                                     "engine": "template"}).json()
    assert "rec:revenue_share_champions" in body["looked_up_numbers"]
    assert {c["source"] for c in body["citations"] if c["id"].startswith("rec:")} == {"merchant_upload"}


def test_no_bundle_is_suggested_when_no_pair_beats_chance():
    # Here one item is on every bill, so every pair with it has lift exactly 1: nothing to bundle.
    body = TestClient(create_app()).post("/upload", content=_make_sample_indian_csv(8).encode(), headers=CSV).json()
    assert "top_pair_lift" not in {r["metric"] for r in body["recommendations"]}
    assert any(n.startswith("No bundle suggestion") for n in body["missing_findings"])


def test_missing_notes_name_only_what_is_missing():
    assert missing_finding_notes(ALL_FINDINGS) == []
    notes = missing_finding_notes(ALL_FINDINGS - {"month1_retention"})
    assert len(notes) == 1 and notes[0].startswith("No first-month return rate")
    assert all("_" not in n for n in missing_finding_notes(set()))       # plain words, no field names


def test_page_uses_the_served_template_and_shows_missing_findings():
    page = TestClient(create_app()).get("/").text
    assert 'fetch("/sample.csv")' in page and 'link.href = "/sample.csv"' in page
    assert "What your file can’t show yet" in page
    assert "MASALA CHAI PACK,2," not in page                   # the old 8-customer generator is gone
