"""Candidate B of Phase 3b (doc 22, Appendices E and H): restate the question in the guidelines'
likely vocabulary, search with both versions, and fuse the two rankings.

A small local model rewrites the question once, with a fixed generic prompt. The original question
and the rewrite are each searched, and the two ranked lists are fused by reciprocal rank (the same
fusion as the hybrid retriever, k = 60), so a result found by either wording can reach the top 5 and
one found by both is favoured. If the rewrite fails or comes back empty, the original question's
results are used and the fall-back is counted.

The prompt, model, depth and fusion are fixed in doc 22 Appendix H before the run and are not tuned
afterwards. The prompt contains no example and no corpus text.
"""

from __future__ import annotations

from typing import Final

from bfs_reg_copilot.gateway.types import GatewayError, LLMGateway, Message
from bfs_reg_copilot.retrieve.retrievers import rrf
from bfs_reg_copilot.retrieve.types import Hit, Retriever

REWRITE_MODEL: Final = "qwen2.5:3b"
DEPTH: Final = 20  # results taken from each of the two searches before fusion
MAX_REWRITE_TOKENS: Final = 80
MAX_REWRITE_CHARS: Final = 300
PROMPT_VERSION: Final = "r1"
SYSTEM: Final = (
    "You rewrite questions into search queries for a library of Canadian financial regulation "
    "guidance (OSFI guidelines and FINTRAC guidance). Restate the question using the formal "
    "terminology that such guidance would use. Keep every name, number and acronym from the "
    "question. Do not answer the question. Reply with the query only, on one line, in at most 40 "
    "words."
)


def clean_rewrite(text: str) -> str:
    """The first non-empty line, without wrapping quotes, on one line and capped in length."""
    for line in text.splitlines():
        line = " ".join(line.split()).strip("\"'` ")
        if line:
            return line[:MAX_REWRITE_CHARS]
    return ""


class RewritingRetriever:
    def __init__(self, inner: Retriever, gateway: LLMGateway, *, depth: int = DEPTH) -> None:
        self._inner = inner
        self._gateway = gateway
        self._depth = depth
        self._cache: dict[str, str] = {}
        self.fallbacks = 0  # questions answered from the original wording alone
        self.name = f"{inner.name}+rewrite:{gateway.name}:{PROMPT_VERSION}"
        self.is_test_double = inner.is_test_double or gateway.is_test_double

    def rewrite(self, question: str) -> str:
        """The rewritten query, or an empty string if the model failed or said nothing."""
        if question not in self._cache:
            try:
                completion = self._gateway.complete(
                    [Message("system", SYSTEM), Message("user", question)],
                    max_tokens=MAX_REWRITE_TOKENS,
                )
                self._cache[question] = clean_rewrite(completion.text)
            except GatewayError:
                self._cache[question] = ""
        return self._cache[question]

    def retrieve(self, question: str, k: int) -> list[Hit]:
        depth = max(self._depth, k)
        original = [h.chunk_id for h in self._inner.retrieve(question, depth)]
        rewritten = self.rewrite(question)
        if not rewritten:
            self.fallbacks += 1
            return rrf([original])[:k]
        second = [h.chunk_id for h in self._inner.retrieve(rewritten, depth)]
        return rrf([original, second])[:k]
