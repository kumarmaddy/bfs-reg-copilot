"""Candidate B: rewrite the question, search both wordings, fuse by reciprocal rank."""

from __future__ import annotations

from typing import Any

from bfs_reg_copilot.gateway.types import Completion, GatewayError, Message, Usage
from bfs_reg_copilot.retrieve.rewrite import SYSTEM, RewritingRetriever, clean_rewrite
from bfs_reg_copilot.retrieve.types import Hit


class _Inner:
    name = "dense:x"
    is_test_double = True

    def __init__(self, by_query: dict[str, list[str]]) -> None:
        self._by_query = by_query
        self.queries: list[str] = []

    def retrieve(self, question: str, k: int) -> list[Hit]:
        self.queries.append(question)
        return [Hit(c, 1.0) for c in self._by_query.get(question, [])[:k]]


class _Gateway:
    name = "fake-3b"
    is_test_double = True

    def __init__(self, reply: str | Exception) -> None:
        self._reply = reply
        self.usage = Usage()
        self.calls: list[list[Message]] = []

    def describe(self) -> dict[str, str]:
        return {}

    def check_ready(self) -> None:
        return None

    def complete(
        self,
        messages: list[Message],
        *,
        schema: dict[str, Any] | None = None,
        max_tokens: int = 512,
    ) -> Completion:
        self.calls.append(messages)
        if isinstance(self._reply, Exception):
            raise self._reply
        return Completion(self._reply, "fake-3b", 1, 1, "stop", 0.0)


def test_clean_takes_the_first_line_and_strips_quotes() -> None:
    assert clean_rewrite('\n  "model   risk\tdefinition"  \nsecond line') == "model risk definition"
    assert clean_rewrite("") == ""
    assert clean_rewrite("   \n  ") == ""


def test_both_wordings_are_searched_and_fused() -> None:
    inner = _Inner({"q": ["a", "b", "c"], "rewritten q": ["d", "b", "e"]})
    r = RewritingRetriever(inner, _Gateway("rewritten q"))
    ids = [h.chunk_id for h in r.retrieve("q", 3)]
    assert inner.queries == ["q", "rewritten q"]
    assert ids[0] == "b"  # found by both wordings, so it leads
    assert set(ids) <= {"a", "b", "c", "d", "e"}
    assert len(ids) == 3


def test_a_result_only_the_rewrite_finds_can_enter_the_top_k() -> None:
    inner = _Inner({"q": ["a", "b", "c", "d", "e"], "rw": ["z", "a"]})
    ids = [h.chunk_id for h in RewritingRetriever(inner, _Gateway("rw")).retrieve("q", 3)]
    assert "z" in ids
    assert ids[0] == "a"


def test_model_failure_falls_back_to_the_original_wording() -> None:
    inner = _Inner({"q": ["a", "b", "c"]})
    r = RewritingRetriever(inner, _Gateway(GatewayError("down")))
    assert [h.chunk_id for h in r.retrieve("q", 2)] == ["a", "b"]
    assert r.fallbacks == 1
    assert inner.queries == ["q"]


def test_empty_rewrite_falls_back_too() -> None:
    inner = _Inner({"q": ["a", "b"]})
    r = RewritingRetriever(inner, _Gateway("  \n"))
    assert [h.chunk_id for h in r.retrieve("q", 2)] == ["a", "b"]
    assert r.fallbacks == 1


def test_the_rewrite_is_asked_once_per_question_with_the_fixed_prompt() -> None:
    gateway = _Gateway("rw")
    r = RewritingRetriever(_Inner({"q": ["a"], "rw": ["b"]}), gateway)
    r.retrieve("q", 2)
    r.retrieve("q", 2)
    assert len(gateway.calls) == 1
    assert gateway.calls[0] == [Message("system", SYSTEM), Message("user", "q")]
    assert r.name == "dense:x+rewrite:fake-3b:r1"
