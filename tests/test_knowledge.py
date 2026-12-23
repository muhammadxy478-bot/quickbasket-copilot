from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest
from langchain_core.embeddings import Embeddings
from langchain_core.documents import Document

from tests.fakes import fake_embeddings, memory_qdrant


def _knowledge_module() -> Any:
    return importlib.import_module("copilot.knowledge")


def _page_for_title(pages: list[Document], title: str) -> Document:
    return next(page for page in pages if page.metadata["title"] == title)


def _chunk_for_heading(chunks: list[Document], heading: str) -> Document:
    return next(chunk for chunk in chunks if chunk.metadata["heading"] == heading)


class _ConfiguredFakeEmbeddings(Embeddings):
    def __init__(self) -> None:
        self._base = fake_embeddings()

    @staticmethod
    def _to_configured_size(vector: list[float]) -> list[float]:
        return vector + [0.0] * (768 - len(vector))

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [
            self._to_configured_size(vector)
            for vector in self._base.embed_documents(texts)
        ]

    def embed_query(self, text: str) -> list[float]:
        return self._to_configured_size(self._base.embed_query(text))


def test_K1_a_load_help_pages_uses_help_center_articles() -> None:
    knowledge = _knowledge_module()

    pages = knowledge.load_help_pages()
    help_files = {path.name for path in Path("data/help").glob("*.md")}
    refund_page = _page_for_title(pages, "Refund time limits")

    assert len(pages) == 20
    assert {page.metadata["file"] for page in pages} == help_files
    assert refund_page.metadata["file"] == "08-refund-time-limits.md"
    assert "within 1 day of delivery" in refund_page.page_content
    assert all("policies.md" not in page.metadata["file"] for page in pages)


def test_K2_a_split_pages_preserves_section_metadata() -> None:
    knowledge = _knowledge_module()

    pages = knowledge.load_help_pages()
    refund_page = _page_for_title(pages, "Refund time limits")
    electronics = _chunk_for_heading(
        knowledge.split_pages([refund_page]),
        "Electronics",
    )

    assert "Kettles, irons, blenders, bulbs and power banks" in electronics.page_content
    assert len(electronics.page_content) <= 800
    assert electronics.metadata["file"] == "08-refund-time-limits.md"
    assert electronics.metadata["title"] == "Refund time limits"
    assert electronics.metadata["heading"] == "Electronics"
    assert electronics.metadata["source"] == "Refund time limits › Electronics"


def test_K2_b_split_pages_limits_length_with_overlap() -> None:
    knowledge = _knowledge_module()

    pages = knowledge.load_help_pages()
    refund_page = _page_for_title(pages, "Refund time limits")
    before_heading, section = refund_page.page_content.split("## Electronics", 1)
    _, _, original_body = section.partition("\n")
    original_body = original_body.strip()
    repeated_sections = []
    while len("\n".join(repeated_sections)) < 801:
        repeated_sections.append(
            f"Continuation {len(repeated_sections):03d}: {original_body}"
        )
    extended_body = "\n".join(repeated_sections)
    extended_body = extended_body[:801]
    extended_page = Document(
        page_content=f"{before_heading}## Electronics\n\n{extended_body}",
        metadata=refund_page.metadata,
    )

    chunks = knowledge.split_pages([extended_page])
    electronics_chunks = [
        chunk for chunk in chunks if chunk.metadata["heading"] == "Electronics"
    ]

    assert len(electronics_chunks) >= 2
    assert all(len(chunk.page_content) <= 800 for chunk in electronics_chunks)
    assert all(
        chunk.metadata["file"] == "08-refund-time-limits.md"
        and chunk.metadata["title"] == "Refund time limits"
        and chunk.metadata["source"] == "Refund time limits › Electronics"
        for chunk in electronics_chunks
    )
    first_text = electronics_chunks[0].page_content
    second_text = electronics_chunks[1].page_content
    overlap = max(
        (
            size
            for size in range(1, min(101, len(first_text), len(second_text)))
            if first_text.endswith(second_text[:size])
        ),
        default=0,
    )
    assert 0 < overlap <= 100


def test_K3_a_index_and_search_use_configured_embeddings(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    knowledge = _knowledge_module()
    config = importlib.import_module("copilot.config")
    embeddings = _ConfiguredFakeEmbeddings()
    constructor = Mock(return_value=embeddings)
    monkeypatch.setattr(config, "GoogleGenerativeAIEmbeddings", constructor)
    monkeypatch.setenv("GOOGLE_API_KEY", "offline-test-key")
    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.setenv("EMBEDDING_DIM", "768")

    configured_embeddings = config.get_embeddings()
    assert configured_embeddings is embeddings
    assert len(configured_embeddings.embed_query("Can I report damaged milk?")) == 768
    constructor.assert_called_once_with(
        model="gemini-embedding-001",
        google_api_key="offline-test-key",
        output_dimensionality=768,
    )

    refund_page = _page_for_title(
        knowledge.load_help_pages(),
        "Refund time limits",
    )
    (tmp_path / "08-refund-time-limits.md").write_text(
        refund_page.page_content,
        encoding="utf-8",
    )
    fresh_items = _chunk_for_heading(
        knowledge.split_pages([refund_page]),
        "Fresh items",
    )
    client = memory_qdrant()
    try:
        knowledge.build_index(
            client,
            configured_embeddings,
            collection="k3_help",
            folder=str(tmp_path),
        )
        assert client.get_collection("k3_help").config.params.vectors.size == 768
        search = knowledge.HelpSearch(
            client,
            configured_embeddings,
            collection="k3_help",
            min_score=0.6,
        )
        result = search.search(fresh_items.page_content)
    finally:
        client.close()

    assert result["found"] is True
    assert result["results"][0]["source"] == "Refund time limits › Fresh items"


def test_K4_a_build_index_uses_cloud_client_when_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    knowledge = _knowledge_module()
    config = importlib.import_module("copilot.config")
    client = memory_qdrant()
    constructor = Mock(return_value=client)
    monkeypatch.setattr(config, "QdrantClient", constructor)
    monkeypatch.setenv("QDRANT_URL", "https://qdrant.example.test:6333")
    monkeypatch.setenv("QDRANT_API_KEY", "offline-test-key")

    try:
        cloud_client = config.get_vector_client()
        result = knowledge.build_index(
            cloud_client,
            fake_embeddings(),
            collection="k4_cloud_help",
        )

        constructor.assert_called_once_with(
            url="https://qdrant.example.test:6333",
            api_key="offline-test-key",
        )
        assert result["pages"] == 20
        assert client.count(collection_name="k4_cloud_help").count == 53
    finally:
        client.close()


def test_K4_b_build_index_uses_local_client_without_cloud_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    knowledge = _knowledge_module()
    config = importlib.import_module("copilot.config")
    client = memory_qdrant()
    constructor = Mock(return_value=client)
    monkeypatch.setattr(config, "QdrantClient", constructor)
    monkeypatch.setenv("QDRANT_URL", "")
    monkeypatch.setenv("QDRANT_PATH", "qdrant_data")

    try:
        local_client = config.get_vector_client()
        result = knowledge.build_index(
            local_client,
            fake_embeddings(),
            collection="k4_local_help",
        )

        constructor.assert_called_once_with(path="qdrant_data")
        assert result["pages"] == 20
        assert client.count(collection_name="k4_local_help").count == 53
    finally:
        client.close()


def test_K5_a_rebuild_reports_counts_without_duplicates(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = memory_qdrant()
    embeddings = fake_embeddings()
    config = importlib.import_module("copilot.config")
    monkeypatch.setattr(config, "get_embeddings", lambda: embeddings)
    monkeypatch.setattr(config, "get_vector_client", lambda: client)
    monkeypatch.setenv("QDRANT_COLLECTION", "k5_help")
    monkeypatch.setattr(sys, "argv", ["copilot.cli", "rebuild-index"])

    try:
        cli = importlib.import_module("copilot.cli")
        cli.main()
        first_output = capsys.readouterr().out
        cli.main()
        second_output = capsys.readouterr().out

        assert re.search(r"\b20\b", first_output)
        assert re.search(r"\b53\b", first_output)
        assert re.search(r"\b20\b", second_output)
        assert re.search(r"\b53\b", second_output)
        assert client.count(collection_name="k5_help").count == 53
    finally:
        client.close()


def test_K6_a_search_returns_three_best_results_with_sources() -> None:
    knowledge = _knowledge_module()
    pages = knowledge.load_help_pages()
    chunks = knowledge.split_pages(pages)
    delivery_fee = _chunk_for_heading(chunks, "Delivery fee")
    client = memory_qdrant()
    embeddings = fake_embeddings()
    try:
        knowledge.build_index(client, embeddings, collection="k6_help")
        results = knowledge.HelpSearch(
            client,
            embeddings,
            collection="k6_help",
            min_score=0.0,
        ).search(delivery_fee.page_content)
    finally:
        client.close()

    search_results = results["results"]
    assert results["found"] is True
    assert 1 <= len(search_results) <= 3
    assert search_results[0]["source"] == "Delivery times and fees › Delivery fee"
    assert all(
        {"text", "source", "file", "score"} <= result.keys()
        for result in search_results
    )
    assert [result["score"] for result in search_results] == sorted(
        (result["score"] for result in search_results),
        reverse=True,
    )


def test_K7_a_search_returns_not_found_below_cutoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    knowledge = _knowledge_module()
    pages = knowledge.load_help_pages()
    chunks = knowledge.split_pages(pages)
    fresh_items = _chunk_for_heading(chunks, "Fresh items")
    client = memory_qdrant()
    embeddings = fake_embeddings()
    try:
        knowledge.build_index(client, embeddings, collection="k7_help")
        point = SimpleNamespace(
            score=0.59,
            payload={
                "page_content": fresh_items.page_content,
                "metadata": fresh_items.metadata,
            },
        )
        monkeypatch.setattr(
            client,
            "query_points",
            lambda **kwargs: SimpleNamespace(points=[point]),
        )
        result = knowledge.HelpSearch(
            client,
            embeddings,
            collection="k7_help",
            min_score=0.6,
        ).search("Can I report damaged milk?")
    finally:
        client.close()

    assert result["found"] is False
    assert result["results"] == []
    assert result["error"] is None


def test_K8_a_search_returns_error_when_qdrant_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    knowledge = _knowledge_module()
    pages = knowledge.load_help_pages()
    client = memory_qdrant()
    embeddings = fake_embeddings()
    try:
        knowledge.build_index(client, embeddings, collection="k8_help")

        def fail_query(**kwargs: Any) -> None:
            raise RuntimeError("Qdrant connection refused")

        monkeypatch.setattr(client, "query_points", fail_query)
        result = knowledge.HelpSearch(
            client,
            embeddings,
            collection="k8_help",
        ).search("When will my delivery arrive?")
    finally:
        client.close()

    assert result["found"] is False
    assert result["results"] == []
    assert result["error"]
    assert "Qdrant" in result["error"]
