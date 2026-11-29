"""Candidate A0+A1 of Phase 3b (doc 22, Appendices B, E and F): collapse exact duplicates, then pull
same-section siblings forward.

A0. The shared FINTRAC Definitions section is stored three times (CPR, RBA, STR), so one passage
can take several of the five slots. Results whose text is identical to a higher-ranked result are
dropped; the highest-ranked copy stays and is the one that is cited.

A1. A multi-chunk answer is often split across chunks of one section. After A0, a retrieved chunk
among the first `anchors` results brings forward the other chunks of its section that are already in
the candidate pool, directly behind it. Nothing is fetched beyond the pool, so no unrelated text is
added; hits from other sections move down and the list is cut at k.

No re-embedding and no change to any chunk id. The design is fixed in doc 22 Appendix F before it
is run; the numbers (depth, pool, anchors) are not tuned afterwards.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final, Protocol

from bfs_reg_copilot.retrieve.types import Hit, Retriever

DEPTH: Final = 15  # results fetched from the inner retriever before duplicates are removed
POOL: Final = 10  # distinct results considered after duplicates are removed
ANCHORS: Final = 3  # how many of the best results may pull their section siblings forward


class _HasText(Protocol):
    @property
    def chunk_id(self) -> str: ...
    @property
    def text(self) -> str: ...


class TextSource(Protocol):
    def fetch(self, chunk_ids: Sequence[str]) -> Sequence[_HasText]: ...


def section_of(chunk_id: str) -> str:
    """`<source>:<page hash>:s###`, the section a chunk belongs to."""
    return ":".join(chunk_id.split(":")[:3])


def collapse_duplicates(ids: Sequence[str], text_of: Mapping[str, str]) -> list[str]:
    """Keep the first of each identical text. A chunk whose text is unknown is never collapsed."""
    seen: set[str] = set()
    kept: list[str] = []
    for chunk_id in ids:
        key = text_of.get(chunk_id, f"id:{chunk_id}")
        if key in seen:
            continue
        seen.add(key)
        kept.append(chunk_id)
    return kept


def pull_siblings(pool: Sequence[str], k: int, anchors: int = ANCHORS) -> list[str]:
    """Pool order, except that each anchor is followed by the pool chunks of its own section."""
    anchor_ids = set(pool[:anchors])
    ordered: list[str] = []
    for chunk_id in pool:
        if chunk_id not in ordered:
            ordered.append(chunk_id)
        if chunk_id in anchor_ids:
            section = section_of(chunk_id)
            ordered.extend(
                c for c in pool if section_of(c) == section and c not in ordered and c != chunk_id
            )
        if len(ordered) >= k:
            break
    return ordered[:k]


class CollapsingRetriever:
    def __init__(
        self,
        inner: Retriever,
        texts: TextSource,
        *,
        pull: bool = False,
        depth: int = DEPTH,
        pool: int = POOL,
        anchors: int = ANCHORS,
    ) -> None:
        self._inner = inner
        self._texts = texts
        self._pull = pull
        self._depth = depth
        self._pool = pool
        self._anchors = anchors
        self.name = f"{inner.name}+dedupe" + ("+pull" if pull else "")
        self.is_test_double = inner.is_test_double

    def retrieve(self, question: str, k: int) -> list[Hit]:
        raw = self._inner.retrieve(question, max(self._depth, k))
        ids = [h.chunk_id for h in raw]
        text_of = {c.chunk_id: c.text for c in self._texts.fetch(ids)}
        distinct = collapse_duplicates(ids, text_of)[: max(self._pool, k)]
        ordered = pull_siblings(distinct, k, self._anchors) if self._pull else distinct[:k]
        score = {h.chunk_id: h.score for h in raw}
        return [Hit(c, score[c]) for c in ordered]
