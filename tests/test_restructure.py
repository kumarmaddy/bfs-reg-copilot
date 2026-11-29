"""Heading-tree packing (doc 22 Appendix K): merge small subtrees, change no words."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from bfs_reg_copilot.ingest.clean import Section
from bfs_reg_copilot.ingest.cleaned_store import CleanedDocument
from bfs_reg_copilot.ingest.restructure import pack, verify_blocks


def _doc(*specs: tuple[tuple[str, ...], str]) -> CleanedDocument:
    sections = tuple(
        Section(index=i, level=len(path), heading=path[-1], path=path, anchor=None, text=text)
        for i, (path, text) in enumerate(specs)
    )
    return CleanedDocument(
        source_id="A-TEST",
        raw_sha256="a" * 64,
        retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
        final_url="https://example.test/x",
        cleaner_version="1",
        page_title="t",
        date_modified=None,
        sections=sections,
    )


def test_small_subtree_becomes_one_block_with_child_headings() -> None:
    doc = _doc(
        (("2.4",), "Principle text."),
        (("2.4", "2.4.1 First"), "Do the first thing."),
        (("2.4", "2.4.2 Second"), "Do the second thing."),
    )
    blocks = pack(doc)
    assert len(blocks) == 1
    block = blocks[0]
    assert block.merged
    assert [m.section_index for m in block.members] == [0, 1, 2]
    assert block.text == (
        "Principle text.\n2.4.1 First\nDo the first thing.\n2.4.2 Second\nDo the second thing."
    )
    assert block.section_path == ("2.4",)


def test_single_section_is_left_to_the_standard_chunker() -> None:
    doc = _doc((("A",), "x" * 2000), (("B",), "short"))
    blocks = pack(doc)
    assert not any(b.merged for b in blocks)
    assert [b.members[0].section_index for b in blocks][-1] == 1
    assert max(len(b.text) for b in blocks) <= 1800


def test_large_subtree_is_not_merged_but_its_small_children_are() -> None:
    doc = _doc(
        (("3",), "intro"),
        (("3", "3.1"), "a" * 1500),
        (("3", "3.1", "3.1.1 x"), "b" * 300),
        (("3", "3.1", "3.1.2 y"), "c" * 300),
        (("3", "3.2"), "d" * 1500),
    )
    blocks = pack(doc, max_merge_chars=2400)
    merged = [b for b in blocks if b.merged]
    assert len(merged) == 1
    assert [m.section_index for m in merged[0].members] == [1, 2, 3]
    assert verify_blocks(doc, blocks) == []


def test_excluded_section_is_not_indexed_and_the_rest_still_verifies() -> None:
    doc = _doc((("cover",), "metadata"), (("1",), "text one"))
    blocks = pack(doc, exclude=frozenset({0}))
    assert [m.section_index for b in blocks for m in b.members] == [1]
    assert verify_blocks(doc, blocks, frozenset({0})) == []
    assert verify_blocks(doc, blocks) != []  # without the exclusion, s000 is reported missing


def test_verify_catches_reworded_text() -> None:
    doc = _doc((("1",), "Alpha."), (("1", "1.1 B"), "Beta."))
    block = pack(doc)[0]
    tampered = replace(block, text=block.text + " extra")
    assert any("not the page text" in p for p in verify_blocks(doc, (tampered,)))


def test_unmerged_text_is_chunked_exactly_as_before() -> None:
    from bfs_reg_copilot.ingest.chunking import chunk_document

    doc = _doc((("A",), "word " * 600), (("B",), "tail"))
    old = [c.text for c in chunk_document(doc)]
    new = [b.text for b in pack(doc)]
    assert new == old
