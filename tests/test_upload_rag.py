"""A merchant's upload reaches "Ask a question": replaces the demo, never mixes with it, never leaks between apps."""
from fastapi.testclient import TestClient

from src.upi.api.app import create_app
from src.upi.customer.sample import sample_sales_csv
from src.upi.rag.table import default_table, with_upload
from tests.test_api import _make_sample_indian_csv

CSV = {"Content-Type": "text/csv"}
WIN_BACK = "How do I win back lost customers?"          # retrieves the at-risk revenue row
BUNDLE = "Which products should I bundle?"              # retrieves the product-pair row


def _upload(client, body: str) -> dict:
    resp = client.post("/upload", content=body.encode(), headers=CSV)
    assert resp.status_code == 200
    return {r["metric"]: r for r in resp.json()["recommendations"]}


def _ask(client, question: str) -> dict:
    resp = client.post("/ask", json={"question": question, "engine": "template"})
    assert resp.status_code == 200
    return resp.json()


def _row_sources(body: dict) -> set[str]:
    return {c["source"] for c in body["citations"] if c["id"].startswith("rec:")}


def _doubled_prices(body: str) -> str:
    return body.replace(",120.0,", ",240.0,").replace(",80.0,", ",160.0,")


def test_upload_answers_from_the_file_and_never_mixes_in_the_demo():
    client = TestClient(create_app())
    before = _ask(client, BUNDLE)
    assert _row_sources(before) == {"uci"}

    uploaded = _upload(client, sample_sales_csv())          # has a real bundle (lift above 1)
    after = _ask(client, BUNDLE)
    assert not after["refused"]
    assert _row_sources(after) == {"merchant_upload"}
    # The proof it came from the file: the looked-up number is the upload's own value, not the demo's.
    assert after["looked_up_numbers"]["rec:top_pair_lift"]["value"] == uploaded["top_pair_lift"]["value"]
    assert after["looked_up_numbers"]["rec:top_pair_lift"]["value"] != before["looked_up_numbers"]["rec:top_pair_lift"]["value"]

    # Market answers are unaffected.
    assert _row_sources(_ask(client, "Why is Tarn Taran flagged?")) == {"phonepe"}


def test_a_small_file_never_falls_back_to_the_demo():
    client = TestClient(create_app())
    _upload(client, _make_sample_indian_csv(8))                 # produces only some findings
    # A customer question the small file has no row for must not fall back to the UK demo's numbers.
    for question in (WIN_BACK, BUNDLE, "Which customers are about to stop buying?",
                     "What share of revenue comes from my best customers?"):
        assert "uci" not in _row_sources(_ask(client, question)), question


def test_second_upload_replaces_the_first_and_a_rejected_one_keeps_it():
    client = TestClient(create_app())
    first = _upload(client, _make_sample_indian_csv(8))
    second = _upload(client, _doubled_prices(_make_sample_indian_csv(8)))
    assert second["at_risk_revenue"]["value"] == 2 * first["at_risk_revenue"]["value"]
    value = _ask(client, WIN_BACK)["looked_up_numbers"]["rec:at_risk_revenue"]["value"]
    assert value == second["at_risk_revenue"]["value"]

    assert client.post("/upload", content=b"col1,col2\n1,2\n", headers=CSV).status_code == 422
    value = _ask(client, WIN_BACK)["looked_up_numbers"]["rec:at_risk_revenue"]["value"]
    assert value == second["at_risk_revenue"]["value"]


def test_remove_returns_to_the_demo_and_health_reports_the_upload():
    client = TestClient(create_app())
    assert client.get("/health").json()["merchant_upload"] is False
    assert client.delete("/upload").json()["removed"] is False

    _upload(client, _make_sample_indian_csv(8))
    assert client.get("/health").json()["merchant_upload"] is True
    assert client.delete("/upload").json()["removed"] is True
    assert client.get("/health").json()["merchant_upload"] is False
    assert _row_sources(_ask(client, BUNDLE)) == {"uci"}


def test_an_upload_does_not_leak_into_another_app():
    uploader = TestClient(create_app())
    _upload(uploader, _make_sample_indian_csv(8))
    other = TestClient(create_app())
    assert _row_sources(_ask(other, BUNDLE)) == {"uci"}
    assert other.get("/health").json()["merchant_upload"] is False


def test_published_recommendations_are_unchanged_by_an_upload():
    client = TestClient(create_app())
    before = client.get("/recommendations").json()["rows"]
    _upload(client, _make_sample_indian_csv(8))
    assert client.get("/recommendations").json()["rows"] == before


def test_with_upload_keeps_market_rows_and_drops_every_demo_row():
    base = default_table()
    client = TestClient(create_app())
    resp = client.post("/upload", content=_make_sample_indian_csv(8).encode(), headers=CSV).json()
    from src.upi.schema import Recommendation

    upload_rows = [Recommendation(**r) for r in resp["recommendations"]]
    table = with_upload(base, upload_rows)
    assert [r for r in table.rows if r.track == "market"] == [r for r in base.rows if r.track == "market"]
    assert not any(r.source == "uci" for r in table.rows)
    assert len(table.rows) <= 12
    assert len({r.metric for r in table.rows}) == len(table.rows)              # one row per metric
    for r in table.rows:                                                      # the gate's track rule (RULE-01)
        if r.track == "market":
            assert r.source in ("phonepe", "npci") and r.unit != "GBP"
        else:
            assert r.source == "merchant_upload"


def test_page_says_which_data_answers_and_offers_removal():
    page = TestClient(create_app()).get("/").text
    assert 'id="remove-upload"' in page and 'id="ask-source-note"' in page
    assert "Customer answers now come from your uploaded file" in page
    assert "never the file itself" in page                       # what Cloud AI receives is stated honestly
