"""The dashboard page and the /health engine report it relies on."""
import re

from fastapi.testclient import TestClient

from src.upi.api.app import create_app


def test_health_reports_configured_engines(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    client = TestClient(create_app())
    assert client.get("/health").json()["engines"] == {"cloud": False, "local": False, "template": True}

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("OLLAMA_MODEL", "test-model")
    assert client.get("/health").json()["engines"] == {"cloud": True, "local": True, "template": True}


def test_page_has_tabs_help_and_operator_view():
    page = TestClient(create_app()).get("/").text
    assert 'role="tablist"' in page
    tabs = re.findall(r'role="tab" id="tabbtn-(\w+)"', page)
    assert tabs == ["recs", "districts", "categories", "upload", "ask"]
    for name in tabs:
        assert f'id="tab-{name}" class="panel" role="tabpanel"' in page
    assert '<dialog id="help-dialog"' in page
    assert 'id="operator-view"' in page


def test_page_speaks_to_merchants_not_developers():
    page = TestClient(create_app()).get("/").text
    assert "HTTP 200 Success" not in page
    assert "Rejected:" not in page
    assert "Demand outpacing merchants" in page          # readable flag name, not the raw code
    assert "(not set up)" in page                        # engines missing on the server are labelled
