import os
import sys

from dotenv import load_dotenv
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_google_genai import (
    ChatGoogleGenerativeAI,
    GoogleGenerativeAIEmbeddings,
)
from qdrant_client import QdrantClient


load_dotenv()


def _api_secrets() -> tuple[str, ...]:
    return tuple(
        value
        for value in (
            os.getenv("GOOGLE_API_KEY", "").strip(),
            os.getenv("QDRANT_API_KEY", "").strip(),
        )
        if value
    )


def get_model():
    api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY is missing")

    model_setting = os.getenv("MODEL", "").strip()
    if not model_setting:
        raise RuntimeError("MODEL is missing")
    if model_setting.startswith("google_genai:"):
        model_name = model_setting[len("google_genai:") :]
    else:
        model_name = model_setting
    if not model_name:
        raise RuntimeError("MODEL is missing")

    try:
        requests_per_minute = int(os.getenv("REQUESTS_PER_MINUTE", "").strip())
    except ValueError as exc:
        raise RuntimeError("REQUESTS_PER_MINUTE must be a positive integer") from exc
    if requests_per_minute <= 0:
        raise RuntimeError("REQUESTS_PER_MINUTE must be a positive integer")

    rate_limiter = InMemoryRateLimiter(
        requests_per_second=requests_per_minute / 60,
        check_every_n_seconds=0.1,
        max_bucket_size=requests_per_minute,
    )
    return ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=api_key,
        max_retries=5,
        rate_limiter=rate_limiter,
    )


def store_today():
    today = os.getenv("STORE_TODAY", "").strip()
    if not today:
        raise RuntimeError("STORE_TODAY is missing")
    return today


def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    api_key = os.getenv("GOOGLE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY is missing")

    model = os.getenv("EMBEDDING_MODEL", "").strip()
    if not model:
        raise RuntimeError("EMBEDDING_MODEL is missing")

    try:
        embedding_dim = int(os.getenv("EMBEDDING_DIM", "").strip())
    except ValueError as exc:
        raise RuntimeError("EMBEDDING_DIM must be a positive integer") from exc
    if embedding_dim <= 0:
        raise RuntimeError("EMBEDDING_DIM must be a positive integer")

    return GoogleGenerativeAIEmbeddings(
        model=model,
        google_api_key=api_key,
        output_dimensionality=embedding_dim,
    )


def get_vector_client() -> QdrantClient:
    url = os.getenv("QDRANT_URL", "").strip()
    if url:
        api_key = os.getenv("QDRANT_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("QDRANT_API_KEY is missing")
        return QdrantClient(url=url, api_key=api_key)

    path = os.getenv("QDRANT_PATH", "qdrant_data").strip()
    if not path:
        raise RuntimeError("QDRANT_PATH is missing")
    return QdrantClient(path=path)


if __name__ == "__main__":
    if sys.argv[1:] == ["rag"]:
        embeddings = get_embeddings()
        print(len(embeddings.embed_query("QuickBasket setup check")))
        client = get_vector_client()
        client.get_collections()
        print("Qdrant OK")
    else:
        model = get_model()
        response = model.invoke("Reply with the word 'ready'.")
        print(response.text)
