"""Heading-tree packing: keep a numbered subsection together when it is small enough.

The standard chunker (chunking.py) never crosses a section, so a requirement that the page splits
into several short sub-sections (a principle and its numbered expectations, say) becomes several
tiny chunks, each carrying a long heading path and little text. This module builds *blocks*
instead: the largest subtree of the heading tree that fits `max_merge_chars` becomes one block.
A subtree that is a single section is left to the standard chunker, so unmerged text is chunked
exactly as before.

Nothing is reworded. A block's text is the section texts in page order, with each descendant's
own heading line in front of its text (the heading is page text too). `verify_blocks` checks this.
This is an experiment (doc 22 Appendix K); the pipeline does not use it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Final

from bfs_reg_copilot.ingest.chunking import ChunkingConfig, chunk_document
from bfs_reg_copilot.ingest.clean import Section
from bfs_reg_copilot.ingest.cleaned_store import CleanedDocument

MAX_MERGE_CHARS: Final = 2400  # about 530 tokens; chosen after seeing B-10's sizes (doc 22 App. K)


@dataclass(frozen=True)
class Member:
    """A span of one section that a block contains."""

    section_index: int
    start: int
    end: int


@dataclass(frozen=True)
class Block:
    block_id: str
    section_path: tuple[str, ...]
    members: tuple[Member, ...]
    text: str
    merged: bool

    def contextualised(self) -> str:
        """What to embed: same shape as Chunk.contextualised()."""
        return " > ".join(self.section_path) + "\n" + self.text


@dataclass
class _Node:
    path: tuple[str, ...]
    own: list[Section] = field(default_factory=list)
    children: dict[str, _Node] = field(default_factory=dict)


def _build_tree(sections: Iterable[Section]) -> _Node:
    root = _Node(path=())
    for section in sections:
        node = root
        for depth, part in enumerate(section.path, start=1):
            node = node.children.setdefault(part, _Node(path=section.path[:depth]))
        node.own.append(section)
    return root


def _subtree(node: _Node) -> list[Section]:
    out = list(node.own)
    for child in node.children.values():
        out.extend(_subtree(child))
    return out


def render(node_path: tuple[str, ...], sections: list[Section]) -> str:
    """Page text of a subtree: own text first, then each descendant's heading line and text."""
    parts: list[str] = []
    for section in sections:
        if tuple(section.path) != node_path:
            parts.append(section.heading)
        parts.append(section.text)
    return "\n".join(parts)


def pack(
    doc: CleanedDocument,
    *,
    exclude: frozenset[int] = frozenset(),
    max_merge_chars: int = MAX_MERGE_CHARS,
    config: ChunkingConfig | None = None,
) -> tuple[Block, ...]:
    """Blocks for a page. Sections in `exclude` are left out of the index on purpose."""
    config = config or ChunkingConfig()
    kept = [s for s in doc.sections if s.index not in exclude]
    standard: dict[int, list[Block]] = {}
    for chunk in chunk_document(doc, config):
        if chunk.section_index in exclude:
            continue
        standard.setdefault(chunk.section_index, []).append(
            Block(
                block_id=chunk.chunk_id,
                section_path=tuple(chunk.section_path),
                members=(Member(chunk.section_index, chunk.section_start, chunk.section_end),),
                text=chunk.text,
                merged=False,
            )
        )
    sha = doc.raw_sha256[:12]
    emitted: list[tuple[int, Block]] = []  # (first section index, block), sorted at the end

    def emit(node: _Node) -> None:
        sections = _subtree(node)
        if len(sections) > 1 and len(render(node.path, sections)) <= max_merge_chars:
            first = sections[0].index
            emitted.append(
                (
                    first,
                    Block(
                        block_id=f"{doc.source_id}:{sha}:s{first:03d}:m000",
                        section_path=node.path,
                        members=tuple(Member(s.index, 0, len(s.text)) for s in sections),
                        text=render(node.path, sections),
                        merged=True,
                    ),
                )
            )
            return
        for own in node.own:
            emitted.extend((own.index, b) for b in standard.get(own.index, []))
        for child in node.children.values():
            emit(child)

    root = _build_tree(kept)
    for top in root.children.values():
        emit(top)
    emitted.sort(key=lambda pair: (pair[0], pair[1].block_id))
    return tuple(b for _, b in emitted)


def verify_blocks(
    doc: CleanedDocument, blocks: tuple[Block, ...], exclude: frozenset[int] = frozenset()
) -> list[str]:
    """Problems found; empty means: nothing reworded, nothing silently dropped."""
    by_index = {s.index: s for s in doc.sections}
    problems: list[str] = []
    covered: dict[int, list[tuple[int, int]]] = {}
    for block in blocks:
        member_sections = [by_index[m.section_index] for m in block.members]
        if block.merged:
            if block.text != render(block.section_path, member_sections):
                problems.append(f"{block.block_id}: text is not the page text in order")
            if any(
                m.start != 0 or m.end != len(by_index[m.section_index].text) for m in block.members
            ):
                problems.append(f"{block.block_id}: a merged member is not a whole section")
        else:
            m = block.members[0]
            if block.text != by_index[m.section_index].text[m.start : m.end]:
                problems.append(f"{block.block_id}: not an exact slice of its section")
        for m in block.members:
            covered.setdefault(m.section_index, []).append((m.start, m.end))
    for section in doc.sections:
        spans = sorted(covered.get(section.index, []))
        if section.index in exclude:
            if spans:
                problems.append(f"s{section.index:03d}: excluded but indexed")
            continue
        pos = 0
        for start, end in spans:
            if start > pos and section.text[pos:start].strip():
                problems.append(
                    f"s{section.index:03d}: characters {pos} to {start} are in no block"
                )
            pos = max(pos, end)
        if section.text[pos:].strip():
            problems.append(
                f"s{section.index:03d}: characters {pos} to {len(section.text)} are in no block"
            )
    return problems
