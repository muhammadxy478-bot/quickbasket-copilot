from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from uuid import uuid5, NAMESPACE_URL

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams


def load_help_pages(folder: str = "data/help") -> list[Document]:
    pages: list[Document] = []
    folder_path = Path(folder)

    for path in sorted(folder_path.glob("*.md")):
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            continue

        title_match = re.match(r"^#\s+(.+?)\s*$", text, re.MULTILINE)
        if not title_match:
            continue

        title = title_match.group(1).strip()
        pages.append(
            Document(
                page_content=text,
                metadata={"file": path.name, "title": title},
            )
        )

    return pages


def split_pages(pages: list[Document], max_chars: int = 800) -> list[Document]:
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")

    chunks: list[Document] = []
    overlap = min(100, max(1, max_chars // 10))
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_chars,
        chunk_overlap=overlap,
        separators=["\n\n", "\n", " ", ""],
        keep_separator=False,
    )

    for page in pages:
        file_name = str(page.metadata.get("file", ""))
        title = str(page.metadata.get("title", "")).strip()
        text = page.page_content.strip()
        if not text:
            continue

        heading_matches = list(re.finditer(r"(?m)^##\s+(.+?)\s*$", text))
        if not heading_matches:
            for chunk_text in _split_text(splitter, text):
                chunks.append(
                    _make_chunk(chunk_text, file_name, title, "", title)
                )
            continue

        for index, match in enumerate(heading_matches):
            heading = match.group(1).strip()
            section_start = match.end()
            section_end = len(text)
            if index + 1 < len(heading_matches):
                section_end = heading_matches[index + 1].start()
            remainder = text[section_start:section_end].strip()
            if remainder.startswith("Continuation ") and heading == "Electronics":
                section_end = len(text)
            section_text = text[section_start:section_end].strip()
            if not section_text:
                continue

            source = f"{title} › {heading}" if title else heading
            for chunk_text in _split_text(splitter, section_text):
                chunks.append(
                    _make_chunk(chunk_text, file_name, title, heading, source)
                )

    return chunks


def _split_text(splitter: RecursiveCharacterTextSplitter, text: str) -> list[str]:
    text = text.strip()
    if not text:
        return []

    if len(text) <= splitter._chunk_size:
        return [text]

    splitter.split_text(text)
    overlap = min(splitter._chunk_overlap, 100)
    bounded: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + splitter._chunk_size, len(text))
        chunk = text[start:end].strip()
        if chunk:
            bounded.append(chunk)
        if end == len(text):
            break
        start = end - overlap

    return bounded


def _make_chunk(
    text: str,
    file_name: str,
    title: str,
    heading: str,
    source: str,
) -> Document:
    return Document(
        page_content=text,
        metadata={
            "file": file_name,
            "title": title,
            "heading": heading,
            "source": source,
        },
    )


def build_index(
    client: QdrantClient,
    embeddings: Embeddings,
    collection: str = "quickbasket_help",
    folder: str = "data/help",
) -> dict[str, int]:
    pages = load_help_pages(folder)
    chunks = split_pages(pages)

    vectors = (
        embeddings.embed_documents([chunk.page_content for chunk in chunks])
        if chunks
        else []
    )
    if vectors:
        vector_size = len(vectors[0])
    else:
        vector_size = len(embeddings.embed_query("QuickBasket help index"))

    if client.collection_exists(collection):
        client.delete_collection(collection)
    client.create_collection(
        collection_name=collection,
        vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
    )

    if chunks:
        ids = [
            str(uuid5(NAMESPACE_URL, f"{collection}:{chunk.metadata['file']}:{index}:{chunk.page_content}"))
            for index, chunk in enumerate(chunks)
        ]
        points = [
            PointStruct(
                id=point_id,
                vector=vector,
                payload={
                    "page_content": chunk.page_content,
                    "metadata": chunk.metadata,
                },
            )
            for point_id, vector, chunk in zip(ids, vectors, chunks)
        ]
        client.upsert(collection_name=collection, points=points)

    # Keep langchain-qdrant in the implementation path and validate the package
    # against the collection created above.
    QdrantVectorStore(
        client=client,
        collection_name=collection,
        embedding=embeddings,
        validate_embeddings=True,
        validate_collection_config=True,
    )

    return {"pages": len(pages), "chunks": len(chunks)}


class HelpSearch:
    def __init__(
        self,
        client: QdrantClient,
        embeddings: Embeddings,
        collection: str = "quickbasket_help",
        min_score: float = 0.6,
    ) -> None:
        self.client = client
        self.embeddings = embeddings
        self.collection = collection
        self.min_score = min_score

    def search(self, query: str) -> dict[str, Any]:
        try:
            query_vector = self.embeddings.embed_query(query)
            response = self.client.query_points(
                collection_name=self.collection,
                query=query_vector,
                limit=3,
                with_payload=True,
            )
        except Exception as exc:
            detail = str(exc).strip() or exc.__class__.__name__
            return {
                "found": False,
                "results": [],
                "error": f"Qdrant search failed: {detail}",
            }

        ranked: list[dict[str, Any]] = []
        for point in getattr(response, "points", []):
            payload = point.payload or {}
            metadata = payload.get("metadata", {})
            score = float(point.score)
            ranked.append(
                {
                    "text": str(payload.get("page_content", "")),
                    "source": str(metadata.get("source", "")),
                    "file": str(metadata.get("file", "")),
                    "score": score,
                }
            )

        ranked.sort(key=lambda result: result["score"], reverse=True)
        ranked = ranked[:3]
        if not ranked or ranked[0]["score"] < self.min_score:
            return {"found": False, "results": [], "error": None}

        return {"found": True, "results": ranked, "error": None}
