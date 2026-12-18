import os

from dotenv import load_dotenv
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_google_genai import ChatGoogleGenerativeAI


load_dotenv()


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
        max_retries=3,
        rate_limiter=rate_limiter,
    )


def store_today():
    today = os.getenv("STORE_TODAY", "").strip()
    if not today:
        raise RuntimeError("STORE_TODAY is missing")
    return today


if __name__ == "__main__":
    model = get_model()
    response = model.invoke("Reply with the word 'ready'.")
    print(response.text)
