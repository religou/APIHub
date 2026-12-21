"""大模型接入层的假实现，用于让 AI 相关的测试可以重复。"""

from collections.abc import Callable
from typing import Any

from apihub.llm.client import LlmKind, LlmNotConfigured

ChatHandler = Callable[[str, str], Any]


class FakeLlm:
    """按顺序返回预设的对话结果；也可以传一个函数根据提示词决定返回什么。

    向量化默认按关键词生成：文本里出现 vocabulary 中第 i 个词，向量第 i 维就是 1。
    """

    def __init__(
        self,
        *,
        chat_replies: list[Any] | None = None,
        chat_handler: ChatHandler | None = None,
        vocabulary: list[str] | None = None,
        configured: set[LlmKind] | None = None,
    ) -> None:
        self.chat_replies = list(chat_replies or [])
        self.chat_handler = chat_handler
        self.vocabulary = vocabulary or []
        self.configured = configured if configured is not None else {"chat", "embedding"}
        self.chat_calls: list[tuple[str, str]] = []
        self.embed_calls: list[list[str]] = []

    def is_configured(self, kind: LlmKind) -> bool:
        return kind in self.configured

    def chat_json(self, system: str, user: str) -> Any:
        if "chat" not in self.configured:
            raise LlmNotConfigured("chat")
        self.chat_calls.append((system, user))
        if self.chat_handler is not None:
            return self.chat_handler(system, user)
        if not self.chat_replies:
            raise AssertionError("FakeLlm 没有更多预设的对话结果")
        reply = self.chat_replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def embed(self, texts: list[str]) -> list[list[float]]:
        if "embedding" not in self.configured:
            raise LlmNotConfigured("embedding")
        self.embed_calls.append(list(texts))
        dims = max(len(self.vocabulary), 1)
        vectors = []
        for t in texts:
            v = [1.0 if word in t else 0.0 for word in self.vocabulary] or [0.0]
            # 避免全零向量
            v = v + [0.01] if len(v) == dims else v
            vectors.append(v)
        return vectors
