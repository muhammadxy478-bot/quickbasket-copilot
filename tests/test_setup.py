import json
from unittest.mock import Mock

from langchain_core.tools import tool

from copilot.config import get_embeddings, get_model, get_vector_client, store_today
from tests.fakes import FakeChatModel, fake_embeddings, memory_qdrant


def test_data_files_load_expected_counts() -> None:
    with open("data/orders.json", encoding="utf-8") as orders_file:
        orders = json.load(orders_file)
    with open("data/products.json", encoding="utf-8") as products_file:
        products = json.load(products_file)

    assert len(orders) == 25
    assert len(products) == 20


def test_fake_model_calls_tool_inside_agent() -> None:
    from langchain.agents import create_agent

    @tool
    def ping(value: str) -> str:
        """Return the supplied value."""
        return f"pong: {value}"

    model = FakeChatModel(
        replies=[
            {"name": "ping", "args": {"value": "setup"}},
            "Tool call completed.",
        ]
    )
    agent = create_agent(model, [ping])
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "Run the setup tool"}]}
    )

    assert "Tool call completed." in result["messages"][-1].text
    assert len(model.received_messages) == 2
    assert model.bound_tools


def test_settings_are_read_from_environment(monkeypatch) -> None:
    monkeypatch.setenv("STORE_TODAY", "2026-12-21")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.setenv("MODEL", "google_genai:test-model")
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "6")

    assert store_today() == "2026-12-21"
    model = get_model()
    assert model.model == "test-model"
    assert model.max_retries == 5


def test_missing_api_key_stops_with_clear_message(monkeypatch) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("MODEL", "google_genai:test-model")

    try:
        get_model()
    except RuntimeError as exc:
        assert "GOOGLE_API_KEY" in str(exc)
    else:
        raise AssertionError("get_model should reject a missing API key")


def test_get_embeddings_uses_environment_settings(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def fake_constructor(**kwargs: object) -> Mock:
        captured.update(kwargs)
        return Mock()

    monkeypatch.setattr("copilot.config.GoogleGenerativeAIEmbeddings", fake_constructor)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.setenv("EMBEDDING_DIM", "768")

    get_embeddings()

    assert captured == {
        "model": "gemini-embedding-001",
        "google_api_key": "test-key",
        "output_dimensionality": 768,
    }


def test_get_vector_client_uses_cloud_settings(monkeypatch) -> None:
    client = Mock()
    constructor = Mock(return_value=client)
    monkeypatch.setattr("copilot.config.QdrantClient", constructor)
    monkeypatch.setenv("QDRANT_URL", "https://qdrant.example")
    monkeypatch.setenv("QDRANT_API_KEY", "test-qdrant-key")

    assert get_vector_client() is client
    constructor.assert_called_once_with(
        url="https://qdrant.example",
        api_key="test-qdrant-key",
    )


def test_get_vector_client_uses_local_path(monkeypatch) -> None:
    client = Mock()
    constructor = Mock(return_value=client)
    monkeypatch.setattr("copilot.config.QdrantClient", constructor)
    monkeypatch.setenv("QDRANT_URL", "")
    monkeypatch.setenv("QDRANT_PATH", "qdrant_data")

    assert get_vector_client() is client
    constructor.assert_called_once_with(path="qdrant_data")


def test_fake_embeddings_are_deterministic() -> None:
    embeddings = fake_embeddings()

    assert embeddings.embed_query("same text") == embeddings.embed_query("same text")
    assert embeddings.embed_query("same text") != embeddings.embed_query(
        "different text"
    )


def test_memory_qdrant_uses_in_memory_storage() -> None:
    client = memory_qdrant()
    try:
        assert client.get_collections().collections == []
    finally:
        client.close()
