from __future__ import annotations

from copy import deepcopy
from typing import Any, Sequence

from langchain_core.embeddings.fake import DeterministicFakeEmbedding
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient


def fake_embeddings() -> DeterministicFakeEmbedding:
    return DeterministicFakeEmbedding(size=64)


def memory_qdrant() -> QdrantClient:
    return QdrantClient(":memory:")


class FakeChatModel(BaseChatModel):
    replies: list[Any] = Field(default_factory=list)
    received_messages: list[list[BaseMessage]] = Field(default_factory=list)
    structured_replies: list[BaseModel] = Field(default_factory=list)
    bound_tools: list[Any] = Field(default_factory=list)

    def __init__(
        self,
        replies: list[Any] | None = None,
        structured_replies: list[BaseModel] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            replies=list(replies or []),
            structured_replies=list(structured_replies or []),
            received_messages=[],
            bound_tools=[],
            **kwargs,
        )

    @property
    def _llm_type(self) -> str:
        return "quickbasket-scripted-fake"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "FakeChatModel":
        self.bound_tools = list(tools)
        return self

    def with_structured_output(
        self, schema: type[BaseModel], **kwargs: Any
    ) -> "StructuredFake":
        return StructuredFake(model=self, schema=schema)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.received_messages = self.received_messages + [deepcopy(messages)]
        if not self.replies:
            raise RuntimeError("FakeChatModel has no scripted reply")

        reply = self.replies.pop(0)
        if isinstance(reply, str):
            message = AIMessage(content=reply)
        elif isinstance(reply, dict):
            tool_call = {
                "name": reply["name"],
                "args": reply["args"],
                "id": reply.get("id", "call-1"),
                "type": "tool_call",
            }
            message = AIMessage(content="", tool_calls=[tool_call])
        else:
            raise TypeError("Scripted replies must be text or a tool-call dict")

        return ChatResult(generations=[ChatGeneration(message=message)])


class StructuredFake:
    def __init__(self, model: FakeChatModel, schema: type[BaseModel]) -> None:
        self.model = model
        self.schema = schema

    def invoke(self, text: str) -> BaseModel:
        if not self.model.structured_replies:
            raise RuntimeError("FakeChatModel has no structured reply")
        reply = self.model.structured_replies.pop(0)
        if not isinstance(reply, self.schema):
            raise TypeError("Structured reply does not match the requested schema")
        return reply
