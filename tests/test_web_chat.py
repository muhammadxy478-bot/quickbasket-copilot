from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

import copilot.api as customer_api
from copilot.customer_agent import load_customers
from copilot.store import Store
from copilot.tickets import TicketDesk
from tests.fakes import FakeChatModel, fake_embeddings, memory_qdrant


class FakeSearch:
    def search(self, query: str) -> dict[str, object]:
        return {
            "found": True,
            "results": [
                {
                    "text": "Delivery runs daily from 9:00 AM to 9:00 PM.",
                    "source": "Delivery times and fees › Delivery hours",
                    "file": "03-delivery-times-and-fees.md",
                    "score": 0.99,
                }
            ],
            "error": None,
        }


def _client(tmp_path: Path, *, search: object | None = None) -> TestClient:
    app = customer_api.create_app(
        model=FakeChatModel(replies=["Delivery is available daily."]),
        store=Store(today="2026-12-21"),
        desk=TicketDesk(":memory:"),
        search=search if search is not None else FakeSearch(),
        customers=load_customers(),
        log_path=str(tmp_path / "web-chat.jsonl"),
    )
    return TestClient(app)


def test_W1_login_page_and_same_origin_assets_are_served(tmp_path: Path) -> None:
    client = _client(tmp_path)

    page = client.get("/")
    script = client.get("/web/app.js")
    styles = client.get("/web/styles.css")

    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert 'id="login-form"' in page.text
    assert "Customer Support" in page.text
    assert script.status_code == 200
    assert styles.status_code == 200
    assert "text/javascript" in script.headers["content-type"]
    assert "text/css" in styles.headers["content-type"]


def test_W2_to_W7_web_assets_expose_required_customer_controls(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path)
    page = client.get("/").text
    script = client.get("/web/app.js").text

    for label in ("Typing...", "My tickets", "Talk to a person", "New chat", "Log out"):
        assert label in page or label in script
    assert "sources" in script.lower()
    assert "/api/login" in script
    assert "/api/chat" in script
    assert "/api/tickets" in script
    assert "/api/logout" in script


def test_W8_web_assets_have_no_secrets_or_external_dependencies(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("GOOGLE_API_KEY", "WEB_TEST_GOOGLE_SECRET")
    monkeypatch.setenv("QDRANT_API_KEY", "WEB_TEST_QDRANT_SECRET")
    client = _client(tmp_path)
    assets = "\n".join(
        (
            client.get("/").text,
            client.get("/web/app.js").text,
            client.get("/web/styles.css").text,
        )
    )

    assert "WEB_TEST_GOOGLE_SECRET" not in assets
    assert "WEB_TEST_QDRANT_SECRET" not in assets
    assert "localStorage" not in assets
    assert "sessionStorage" not in assets
    assert "https://" not in assets


def test_W3_default_search_uses_configured_help_dependencies(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import copilot.config as config
    from copilot.knowledge import HelpSearch

    embeddings = fake_embeddings()
    client = memory_qdrant()
    monkeypatch.setattr(config, "get_embeddings", lambda: embeddings)
    monkeypatch.setattr(config, "get_vector_client", lambda: client)
    monkeypatch.setenv("QDRANT_COLLECTION", "web-help")
    monkeypatch.setenv("MIN_SCORE", "0.72")

    app = customer_api.create_app(
        model=FakeChatModel(replies=["Ready."]),
        store=Store(today="2026-12-21"),
        desk=TicketDesk(":memory:"),
        customers=load_customers(),
        log_path=str(tmp_path / "configured-search.jsonl"),
    )

    assert isinstance(app.state.help_search, HelpSearch)
    assert app.state.help_search.client is client
    assert app.state.help_search.embeddings is embeddings
    assert app.state.help_search.collection == "web-help"
    assert app.state.help_search.min_score == 0.72
    client.close()


def test_W3_injected_search_skips_default_search_setup(
    tmp_path: Path,
    monkeypatch,
) -> None:
    search = FakeSearch()
    monkeypatch.setattr(
        customer_api,
        "_build_default_search",
        lambda: (_ for _ in ()).throw(AssertionError("unexpected default search")),
        raising=False,
    )

    app = customer_api.create_app(
        model=FakeChatModel(replies=["Ready."]),
        store=Store(today="2026-12-21"),
        desk=TicketDesk(":memory:"),
        search=search,
        customers=load_customers(),
        log_path=str(tmp_path / "injected-search.jsonl"),
    )

    assert app.state.help_search is search


def test_W3_missing_search_configuration_keeps_app_available(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        customer_api,
        "_build_default_search",
        lambda: (_ for _ in ()).throw(RuntimeError("configuration unavailable")),
        raising=False,
    )
    app = customer_api.create_app(
        model=FakeChatModel(replies=["Ready."]),
        store=Store(today="2026-12-21"),
        desk=TicketDesk(":memory:"),
        customers=load_customers(),
        log_path=str(tmp_path / "unavailable-search.jsonl"),
    )
    client = TestClient(app)

    assert client.get("/api/health").status_code == 200
    assert app.state.help_search.search("delivery")["found"] is False
    assert app.state.help_search.search("delivery")["error"]


def test_W3_W5_W6_help_sources_handover_and_staff_reply_flow(
    tmp_path: Path,
) -> None:
    desk = TicketDesk(":memory:")
    model = FakeChatModel(
        replies=[
            {
                "name": "search_help",
                "args": {"query": "delivery hours"},
                "id": "search-1",
            },
            "We deliver from 9:00 AM to 9:00 PM.",
        ]
    )
    app = customer_api.create_app(
        model=model,
        store=Store(today="2026-12-21"),
        desk=desk,
        search=FakeSearch(),
        customers=load_customers(),
        log_path=str(tmp_path / "web-flow.jsonl"),
    )
    client = TestClient(app)
    login = client.post(
        "/api/login",
        json={"customer_id": "C-101", "last4": "4567"},
    ).json()
    headers = {"Authorization": f"Bearer {login['token']}"}

    answer = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "web-chat", "message": "What are your delivery hours?"},
    )
    assert answer.status_code == 200
    assert answer.json()["sources"] == ["Delivery times and fees › Delivery hours"]

    handover = client.post(
        "/api/chat",
        headers=headers,
        json={"chat_id": "web-chat", "message": "I want to talk to a person."},
    )
    assert handover.status_code == 200
    ticket = handover.json()["ticket"]
    assert ticket["ticket_id"].startswith("T-")
    assert ticket["status"] == "open"
    assert "Our team replies within 24 hours." in handover.json()["reply"]

    assert desk.reply(ticket["ticket_id"], "We are checking this for you.")["ok"]
    tickets = client.get("/api/tickets", headers=headers)
    assert tickets.status_code == 200
    rows = tickets.json()["tickets"]
    assert len(rows) == 1
    assert rows[0]["ticket_id"] == ticket["ticket_id"]
    assert rows[0]["status"] == "waiting_on_customer"
    assert rows[0]["summary"]
    assert rows[0]["order_id"] is None
    assert rows[0]["staff_reply"] == "We are checking this for you."
