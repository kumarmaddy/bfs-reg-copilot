"""Glossary entries as chunks (ADR-0021): one chunk per entry, nothing reworded, copies found."""

from __future__ import annotations

from datetime import UTC, datetime

from bfs_reg_copilot.ingest.chunking import ChunkingConfig, chunk_document
from bfs_reg_copilot.ingest.clean import Section
from bfs_reg_copilot.ingest.cleaned_store import CleanedDocument
from bfs_reg_copilot.ingest.glossary import (
    chunk_with_glossary,
    entry_spans,
    glossary_duplicates,
    is_glossary_section,
    verify_glossary_chunks,
)

TERMS = ["Accountant", "Bank", "Cash", "Director", "Entity", "Facts", "Group", "Hospital"]


def _entry(term: str, definition: str) -> str:
    return f"{term}\n{definition} (french)\nReference:\nRegulations, s. 1(2)."


def _glossary(extra: str = "") -> str:
    parts = [_entry(t, f"Meaning of {t.lower()}.") for t in TERMS]
    parts[2] += extra
    return "\n".join(parts)


def _doc(source: str, *sections: tuple[str, str]) -> CleanedDocument:
    built = tuple(
        Section(index=i, level=1, heading=h, path=(h,), anchor=None, text=t)
        for i, (h, t) in enumerate(sections)
    )
    return CleanedDocument(
        source_id=source,
        raw_sha256="a" * 64,
        retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
        final_url="https://example.test/x",
        cleaner_version="1",
        page_title="t",
        date_modified=None,
        sections=built,
    )


def test_one_span_per_term_in_order() -> None:
    text = _glossary()
    spans = entry_spans(text)
    assert len(spans) == len(TERMS)
    assert [text[a:b].split("\n")[0] for a, b in spans] == TERMS
    assert all(text[b : b + 1] in ("\n", "") for _, b in spans)


def test_a_label_inside_a_definition_stays_in_its_entry() -> None:
    # "Alpha group" looks like a term but is out of alphabetical order inside the entry "Cash"
    text = _glossary("\nAlpha group\nsome words.")
    spans = entry_spans(text)
    assert len(spans) == len(TERMS)
    assert "Alpha group" in text[spans[2][0] : spans[2][1]]


def test_text_that_is_not_a_glossary_gives_no_spans() -> None:
    assert entry_spans("just a paragraph.\nanother one.") == []
    assert entry_spans("lowercase start\nReference:\nx") == []


def test_only_a_definitions_section_with_enough_references_counts() -> None:
    assert is_glossary_section(_doc("A-X", ("Definitions", _glossary())).sections[0])
    assert not is_glossary_section(_doc("A-X", ("Scope", _glossary())).sections[0])
    few = "\n".join(_entry(t, "m.") for t in TERMS[:3])
    assert not is_glossary_section(_doc("A-X", ("Definitions", few)).sections[0])


def test_chunks_are_whole_entries_and_verbatim() -> None:
    doc = _doc("A-X", ("Definitions", _glossary()))
    chunks = chunk_with_glossary(doc)
    assert len(chunks) == len(TERMS)
    assert [c.text.split("\n")[0] for c in chunks] == TERMS
    assert [c.chunk_id.rsplit(":", 1)[1] for c in chunks] == [
        f"c{i:03d}" for i in range(len(TERMS))
    ]
    assert {c.chunk_count for c in chunks} == {len(TERMS)}
    assert verify_glossary_chunks(doc, chunks) == []


def test_a_long_entry_is_cut_by_the_standard_rules_and_never_exceeds_the_limit() -> None:
    long_def = " ".join(f"Sentence number {n} of a long definition." for n in range(120))
    text = _glossary().replace("Meaning of cash.", long_def)
    doc = _doc("A-X", ("Definitions", text))
    chunks = chunk_with_glossary(doc)
    assert len(chunks) > len(TERMS)
    assert max(len(c.text) for c in chunks) <= ChunkingConfig().max_chars
    assert verify_glossary_chunks(doc, chunks) == []


def test_other_sections_are_chunked_exactly_as_before() -> None:
    doc = _doc(
        "A-X", ("Scope", "word " * 600), ("Definitions", _glossary()), ("Annex", "tail text")
    )
    old = {c.chunk_id: c.text for c in chunk_document(doc) if c.section_index != 1}
    new = {c.chunk_id: c.text for c in chunk_with_glossary(doc) if c.section_index != 1}
    assert new == old


def test_a_skipped_section_gets_no_chunks() -> None:
    doc = _doc("A-X", ("Scope", "text"), ("Definitions", _glossary()))
    chunks = chunk_with_glossary(doc, skip_sections=frozenset({1}))
    assert {c.section_index for c in chunks} == {0}


def test_identical_glossaries_are_found_and_the_first_page_is_kept() -> None:
    a = _doc("B-FINTRAC-CPR", ("Scope", "x"), ("Definitions", _glossary()))
    b = _doc("B-FINTRAC-RBA", ("Definitions", _glossary()))
    c = _doc("B-FINTRAC-STR", ("Intro", "y"), ("Intro 2", "z"), ("Definitions", _glossary()))
    assert glossary_duplicates([c, a, b]) == {
        ("B-FINTRAC-RBA", 0): ("B-FINTRAC-CPR", 1),
        ("B-FINTRAC-STR", 2): ("B-FINTRAC-CPR", 1),
    }


def test_a_glossary_that_differs_is_not_a_duplicate() -> None:
    a = _doc("B-FINTRAC-CPR", ("Definitions", _glossary()))
    b = _doc("B-FINTRAC-RBA", ("Definitions", _glossary(" It was changed.")))
    assert glossary_duplicates([a, b]) == {}


def test_verify_reports_text_left_out() -> None:
    doc = _doc("A-X", ("Definitions", _glossary()))
    chunks = chunk_with_glossary(doc)
    assert any("no chunk" in p for p in verify_glossary_chunks(doc, chunks[1:]))


# -- the chunk stage and the data-quality check (slice 1 of the adoption, doc 22 Appendix W) -------


def test_skipped_sections_are_the_later_copies_on_other_pages() -> None:
    from bfs_reg_copilot.ingest.glossary import skipped_glossary_sections

    docs = [
        _doc(s, ("Scope", "text."), ("Definitions", _glossary())) for s in ("B-C", "B-A", "B-B")
    ]
    assert skipped_glossary_sections(docs, "B-A") == frozenset()
    assert skipped_glossary_sections(docs, "B-B") == frozenset({1})
    assert skipped_glossary_sections(docs, "B-C") == frozenset({1})
    assert skipped_glossary_sections(docs, "B-Z") == frozenset()


def test_a_page_alone_skips_nothing() -> None:
    from bfs_reg_copilot.ingest.glossary import skipped_glossary_sections

    doc = _doc("B-B", ("Definitions", _glossary()))
    assert skipped_glossary_sections([doc], "B-B") == frozenset()


def test_integrity_accepts_a_skipped_glossary_copy_and_still_checks_the_rest() -> None:
    from bfs_reg_copilot.ingest.dq import DqConfig, check_chunk_integrity

    doc = _doc(
        "B-B", ("Scope", "Some scope text that is long enough. " * 4), ("Definitions", _glossary())
    )
    chunks = chunk_with_glossary(doc, skip_sections=frozenset({1}))
    config = DqConfig(min_total_chars=10)
    assert [f.code for f in check_chunk_integrity("B-B", doc, chunks, config, frozenset({1}))] == []
    # without telling the check, the missing glossary text is reported as lost
    lost = check_chunk_integrity("B-B", doc, chunks, config)
    assert any(f.code == "DQ-08" and "no chunk" in f.message for f in lost)


def test_integrity_rejects_a_skip_that_is_not_a_glossary_or_has_chunks() -> None:
    from bfs_reg_copilot.ingest.dq import DqConfig, check_chunk_integrity

    doc = _doc(
        "B-B", ("Scope", "Some scope text that is long enough. " * 4), ("Definitions", _glossary())
    )
    config = DqConfig(min_total_chars=10)
    chunks = chunk_with_glossary(doc)
    found = check_chunk_integrity("B-B", doc, chunks, config, frozenset({0, 1}))
    messages = " ".join(f.message for f in found)
    assert "section 0 is skipped but is not a glossary copy" in messages
    assert "section 1 is a glossary copy but has chunks" in messages
