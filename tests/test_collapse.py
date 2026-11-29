"""A0 (collapse exact duplicates) and A1 (pull same-section siblings forward)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from bfs_reg_copilot.retrieve.collapse import (
    CollapsingRetriever,
    collapse_duplicates,
    pull_siblings,
    section_of,
)
from bfs_reg_copilot.retrieve.types import Hit


def _id(source: str, section: int, chunk: int) -> str:
    return f"{source}:abc123abc123:s{section:03d}:c{chunk:03d}"


@dataclass(frozen=True)
class _Chunk:
    chunk_id: str
    text: str


class _Inner:
    name = "dense:x"
    is_test_double = True

    def __init__(self, ids: Sequence[str]) -> None:
        self._ids = list(ids)
        self.asked: list[int] = []

    def retrieve(self, question: str, k: int) -> list[Hit]:
        self.asked.append(k)
        return [Hit(c, 1.0 - n / 100) for n, c in enumerate(self._ids[:k])]


class _Texts:
    def __init__(self, text_of: dict[str, str]) -> None:
        self._text_of = text_of

    def fetch(self, chunk_ids: Sequence[str]) -> list[_Chunk]:
        return [_Chunk(c, self._text_of[c]) for c in chunk_ids if c in self._text_of]


def test_section_of_drops_the_chunk_number() -> None:
    assert section_of(_id("S", 4, 2)) == "S:abc123abc123:s004"


def test_collapse_keeps_the_highest_ranked_copy() -> None:
    ids = ["a", "b", "c", "d"]
    text = {"a": "same", "b": "other", "c": "same", "d": "other"}
    assert collapse_duplicates(ids, text) == ["a", "b"]


def test_collapse_never_merges_a_chunk_with_unknown_text() -> None:
    assert collapse_duplicates(["a", "b"], {}) == ["a", "b"]


def test_pull_puts_a_sibling_behind_its_anchor() -> None:
    a, other, b = _id("S", 1, 0), _id("S", 2, 0), _id("S", 1, 1)
    pool = [other, a, "x:abc123abc123:s009:c000", "y:abc123abc123:s008:c000", b]
    # the best result is `other`, an anchor; `a` is an anchor too, so its sibling b follows it
    assert pull_siblings(pool, 5) == [
        other,
        a,
        b,
        "x:abc123abc123:s009:c000",
        "y:abc123abc123:s008:c000",
    ]


def test_a_sibling_of_a_non_anchor_is_not_pulled() -> None:
    first = [_id("S", n, 0) for n in range(1, 4)]  # anchors, three different sections
    late, late_sibling = _id("S", 9, 0), _id("S", 9, 1)
    pool = [*first, _id("S", 7, 0), late, late_sibling]
    assert pull_siblings(pool, 6) == pool[:6]


def test_pull_cuts_at_k_and_adds_nothing_outside_the_pool() -> None:
    pool = [_id("S", 1, 0), _id("S", 2, 0), _id("S", 1, 5), _id("S", 3, 0)]
    out = pull_siblings(pool, 3)
    assert out == [_id("S", 1, 0), _id("S", 1, 5), _id("S", 2, 0)]
    assert set(out) <= set(pool)


def test_retriever_collapses_the_glossary_copies() -> None:
    cpr, rba, str_ = _id("CPR", 13, 29), _id("RBA", 50, 29), _id("STR", 130, 29)
    own = [_id("STR", 4, 0), _id("STR", 5, 0), _id("STR", 6, 0), _id("STR", 7, 0)]
    inner = _Inner([cpr, rba, own[0], str_, own[1], own[2], own[3]])
    text = {c: f"t{c}" for c in own}
    text.update({cpr: "glossary", rba: "glossary", str_: "glossary"})
    r = CollapsingRetriever(inner, _Texts(text))
    assert [h.chunk_id for h in r.retrieve("q", 5)] == [cpr, own[0], own[1], own[2], own[3]]
    assert r.name == "dense:x+dedupe"
    assert inner.asked == [15]


def test_retriever_with_pull_is_named_and_reorders() -> None:
    a, b = _id("S", 1, 0), _id("S", 1, 1)
    others = [_id("S", n, 0) for n in range(2, 8)]
    inner = _Inner([a, *others, b])
    text = {c: c for c in [a, b, *others]}
    r = CollapsingRetriever(inner, _Texts(text), pull=True)
    assert [h.chunk_id for h in r.retrieve("q", 5)][:2] == [a, b]
    assert r.name == "dense:x+dedupe+pull"


def test_k_larger_than_the_depth_is_still_served() -> None:
    ids = [_id("S", n, 0) for n in range(20)]
    r = CollapsingRetriever(_Inner(ids), _Texts({c: c for c in ids}))
    assert len(r.retrieve("q", 18)) == 18
