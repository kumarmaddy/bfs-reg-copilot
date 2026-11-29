"""Glossary entries as chunks (ADR-0021, proposed; doc 22 Appendices O and P).

A "Definitions" section lists entries as term line, definition, "Reference:" line and citation. The
standard chunker cuts such a section into 1,800-character windows, so one window holds several
unrelated entries. This module cuts it by entry instead: one chunk per entry, an entry longer than
the size limit cut by the standard rules. Chunk text is still an exact slice of the section text and
the chunk id keeps its form; only the chunk numbers now count entries.

The same glossary appears on several FINTRAC pages. `glossary_duplicates` finds the later copies so
that the caller can leave them out and index the text once.

Nothing here is used by the pipeline until ADR-0021 is accepted.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from typing import Final

from bfs_reg_copilot.ingest.chunking import Chunk, ChunkingConfig, _pieces, _windows, chunk_document
from bfs_reg_copilot.ingest.clean import Section
from bfs_reg_copilot.ingest.cleaned_store import CleanedDocument

GLOSSARY_HEADING: Final = "Definitions"
MIN_REFERENCE_LINES: Final = 5
_REFERENCE: Final = "Reference:"
_FRENCH_TAIL: Final = re.compile(r"\.\s*\([^)]*\)$")


def _line_spans(text: str) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    pos = 0
    for line in text.split("\n"):
        out.append((pos, pos + len(line)))
        pos += len(line) + 1
    return out


def _looks_like_term(line: str) -> bool:
    s = line.strip()
    return (
        bool(s)
        and len(s) <= 80
        and not s.endswith((".", ";", ":", ","))
        and not _FRENCH_TAIL.search(s)
        and s != _REFERENCE
    )


def entry_spans(text: str) -> list[tuple[int, int]]:
    """Character spans of the entries of a glossary text; empty if the text is not a glossary.

    A line that only looks like a term (a list item, a French equivalent, a label such as
    "Terrorist group" inside a definition) stays inside the entry it belongs to. A glossary is in
    alphabetical order, so the real terms are the longest run of candidate lines whose first
    letters never go backwards; the other candidates are folded into the entry before them.
    """
    lines = text.split("\n")
    spans = _line_spans(text)
    candidates: list[int] = []
    after_reference = False
    for i, line in enumerate(lines):
        if line.strip() == _REFERENCE:
            after_reference = True
            continue
        if after_reference:  # the citation line after "Reference:" is never a term
            after_reference = False
            continue
        s = line.strip()
        if _looks_like_term(line) and (s[0].isupper() or s[0].isdigit()) and i + 1 < len(lines):
            candidates.append(i)
    if not candidates or candidates[0] != 0:
        return []
    keys = [lines[i].strip()[0].casefold() for i in candidates]
    best = [1] * len(candidates)
    prev = [-1] * len(candidates)
    for j in range(len(candidates)):
        for i in range(j):
            if keys[i] <= keys[j] and best[i] + 1 > best[j]:
                best[j], prev[j] = best[i] + 1, i
    j = max(range(len(candidates)), key=lambda k: (best[k], -k))
    chosen: list[int] = []
    while j != -1:
        chosen.append(candidates[j])
        j = prev[j]
    starts = sorted(chosen)
    ends = [*starts[1:], len(lines)]
    return [(spans[a][0], spans[b - 1][1]) for a, b in zip(starts, ends, strict=True)]


def is_glossary_section(section: Section) -> bool:
    return (
        section.heading == GLOSSARY_HEADING
        and section.text.count(_REFERENCE) >= MIN_REFERENCE_LINES
        and bool(entry_spans(section.text))
    )


def _glossary_windows(text: str, config: ChunkingConfig) -> list[tuple[int, int]]:
    windows: list[tuple[int, int]] = []
    for start, end in entry_spans(text):
        if end - start <= config.max_chars:
            windows.append((start, end))
            continue
        entry = text[start:end]
        windows.extend(
            (start + a, start + b) for a, b in _windows(_pieces(entry, config.max_chars), config)
        )
    return windows


def _glossary_chunks(doc: CleanedDocument, section: Section, config: ChunkingConfig) -> list[Chunk]:
    windows = _glossary_windows(section.text, config)
    return [
        Chunk(
            chunk_id=f"{doc.source_id}:{doc.raw_sha256[:12]}:s{section.index:03d}:c{number:03d}",
            source_id=doc.source_id,
            raw_sha256=doc.raw_sha256,
            retrieved_at=doc.retrieved_at,
            final_url=doc.final_url,
            page_title=doc.page_title,
            date_modified=doc.date_modified,
            section_index=section.index,
            section_heading=section.heading,
            section_path=section.path,
            anchor=section.anchor,
            chunk_index=number,
            chunk_count=len(windows),
            section_start=start,
            section_end=end,
            text=section.text[start:end],
        )
        for number, (start, end) in enumerate(windows)
    ]


def chunk_with_glossary(
    doc: CleanedDocument,
    config: ChunkingConfig | None = None,
    *,
    skip_sections: frozenset[int] = frozenset(),
) -> tuple[Chunk, ...]:
    """The page's chunks: glossary sections by entry, every other section exactly as before.

    Sections in `skip_sections` (later copies of a glossary indexed elsewhere) get no chunks.
    """
    config = config or ChunkingConfig()
    standard: dict[int, list[Chunk]] = {}
    for chunk in chunk_document(doc, config):
        standard.setdefault(chunk.section_index, []).append(chunk)
    out: list[Chunk] = []
    for section in doc.sections:
        if section.index in skip_sections:
            continue
        if is_glossary_section(section):
            out.extend(_glossary_chunks(doc, section, config))
        else:
            out.extend(standard.get(section.index, []))
    return tuple(out)


def glossary_duplicates(docs: Iterable[CleanedDocument]) -> dict[tuple[str, int], tuple[str, int]]:
    """Later copies of an identical glossary section, mapped to the copy that is kept.

    The kept copy is the one on the page that sorts first by source id. Copies are compared by the
    hash of their text, so a glossary that differs on one page is not a duplicate and stays indexed.
    """
    seen: dict[str, tuple[str, int]] = {}
    duplicates: dict[tuple[str, int], tuple[str, int]] = {}
    for doc in sorted(docs, key=lambda d: d.source_id):
        for section in doc.sections:
            if not is_glossary_section(section):
                continue
            key = hashlib.sha256(section.text.encode("utf-8")).hexdigest()
            if key in seen:
                duplicates[(doc.source_id, section.index)] = seen[key]
            else:
                seen[key] = (doc.source_id, section.index)
    return duplicates


def skipped_glossary_sections(docs: Iterable[CleanedDocument], source_id: str) -> frozenset[int]:
    """Section indexes of `source_id` that are copies of a glossary indexed on another page.

    `docs` is every page that is available; the copy kept is the one on the page that sorts first by
    source id, so the result depends on which pages are present.
    """
    return frozenset(index for (source, index) in glossary_duplicates(docs) if source == source_id)


def verify_glossary_chunks(doc: CleanedDocument, chunks: Iterable[Chunk]) -> list[str]:
    """Problems found; empty means every chunk is a verbatim slice and no text is left out.

    Checked for sections that have chunks: whitespace-only gaps between chunks are allowed.
    """
    by_index = {s.index: s for s in doc.sections}
    spans: dict[int, list[tuple[int, int]]] = {}
    problems: list[str] = []
    for chunk in chunks:
        section = by_index[chunk.section_index]
        if chunk.text != section.text[chunk.section_start : chunk.section_end]:
            problems.append(f"{chunk.chunk_id}: not an exact slice of its section")
        spans.setdefault(chunk.section_index, []).append((chunk.section_start, chunk.section_end))
    for index, found in spans.items():
        text = by_index[index].text
        pos = 0
        for start, end in sorted(found):
            if start > pos and text[pos:start].strip():
                problems.append(f"s{index:03d}: characters {pos} to {start} are in no chunk")
            pos = max(pos, end)
        if text[pos:].strip():
            problems.append(f"s{index:03d}: characters {pos} to {len(text)} are in no chunk")
    return problems
