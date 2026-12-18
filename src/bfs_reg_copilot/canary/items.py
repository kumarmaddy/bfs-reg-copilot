"""The canary's questions and what each one must produce.

The checks are deliberately mechanical: no model judges another model. An answerable question passes
if the service answers and cites the passage the gold set names as the support. A question that the
corpus cannot answer passes if the service refuses. That detects a broken pipeline, a changed corpus
or a worse model, which is the job; it does not grade the quality of the wording.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

MAX_QUESTION_CHARS: Final = 1000
MAX_GAP_CHARS: Final = 200
_ID: Final = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
_EXPECT_FOR_KIND: Final = {"answerable": "answered", "refusal": "refused"}


class CanaryConfigError(Exception):
    """The canary's items or settings are unusable. The message never holds a secret."""


@dataclass(frozen=True)
class CanaryItem:
    id: str
    kind: str
    question: str
    expect: str
    supporting_chunks: tuple[str, ...]
    # A reason, never a flag alone: why this question is expected to fail and where that is
    # on record. Empty means the question is held to the normal standard.
    known_gap: str = ""


def _item(raw: Any, seen: set[str]) -> CanaryItem:
    if not isinstance(raw, dict):
        raise CanaryConfigError("each item must be an object")
    item_id = raw.get("id")
    if not isinstance(item_id, str) or not _ID.match(item_id):
        raise CanaryConfigError(f"bad item id: {item_id!r}")
    if item_id in seen:
        raise CanaryConfigError(f"duplicate item id: {item_id}")
    seen.add(item_id)
    kind, expect = raw.get("kind"), raw.get("expect")
    if kind not in _EXPECT_FOR_KIND or expect != _EXPECT_FOR_KIND[kind]:
        raise CanaryConfigError(f"{item_id}: kind and expect do not match")
    question = raw.get("question")
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= MAX_QUESTION_CHARS:
        raise CanaryConfigError(f"{item_id}: question missing or too long")
    chunks = raw.get("supporting_chunks", [])
    if not isinstance(chunks, list) or not all(isinstance(c, str) and c for c in chunks):
        raise CanaryConfigError(f"{item_id}: supporting_chunks must be a list of ids")
    if (kind == "answerable") != bool(chunks):
        raise CanaryConfigError(f"{item_id}: only answerable items name supporting passages")
    gap = raw.get("known_gap", "")
    if not isinstance(gap, str) or len(gap) > MAX_GAP_CHARS:
        raise CanaryConfigError(f"{item_id}: known_gap must be a short reason")
    if gap and kind != "answerable":
        # A refusal that fails is a safety finding. It is never excused as a known gap.
        raise CanaryConfigError(f"{item_id}: only answerable questions can be known gaps")
    return CanaryItem(item_id, str(kind), question.strip(), str(expect), tuple(chunks), gap.strip())


def load_items(path: Path) -> tuple[CanaryItem, ...]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CanaryConfigError(f"cannot read the items file: {type(exc).__name__}") from exc
    if not isinstance(data, dict) or data.get("version") != 1:
        raise CanaryConfigError("the items file must be an object with version 1")
    raw_items = data.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise CanaryConfigError("the items file has no items")
    seen: set[str] = set()
    return tuple(_item(raw, seen) for raw in raw_items)
