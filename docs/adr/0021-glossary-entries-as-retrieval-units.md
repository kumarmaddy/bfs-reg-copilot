# ADR-0021: Glossary entries as retrieval units, indexed once

- Status: **Accepted (2026-12-07, rc-2).** It takes effect only if candidate G passes the rule fixed in doc 22
  (Appendices O and P) and the sealed definition items are then opened once. If G fails, this ADR is
  marked Rejected and ADR-0012 is unchanged.
- Date: 2026-11-29
- Deciders: Project owner
- Amends: [ADR-0012](0012-section-aware-chunking.md) (for one kind of section only)

## Context

FINTRAC's three guidance pages in the corpus (CPR, RBA, STR) each end with the same "Definitions"
section: about 150 entries, one 57,714-character section, identical text on all three. ADR-0012 cuts it
into 1,800-character windows, so a window holds several unrelated entries, and the same windows exist
three times.

Measured on 22 development questions asking what a defined term means (gold v5, doc 22 Appendix O):
- rc-1 puts the right entry in its top 5 for 13 of 22 questions. Short, common terms fail most: "Facts"
  is outside the top 20 and "Third party" ranks 14th.
- 40 of the 110 top-5 slots hold text identical to another slot: the three copies crowd out other
  candidates.
- The full pipeline answers 12 of 22 correctly and refuses 8 of 22 questions it could answer.
- The old section-level retrieval metric reads 21 of 22 here, because a glossary is one section. It
  cannot see this problem, which is why the rule uses the content of the entry.

A probe outside the repo (60 term questions drawn from the same text) suggested one unit per term
would lift hit@1 from 39 to 59 of 60. The probe is the source of the idea and is not the evidence;
the rule in doc 22 is.

## Decision (proposed)

1. **One chunk per glossary entry.** In a section headed "Definitions" that has at least five
   "Reference:" lines, an entry (term line, definition, French line, reference) is one chunk. Term lines
   are recognised by starting with a capital letter or digit and by alphabetical order, so a list item or
   a French fragment that looks like a term stays inside the entry it belongs to. Entries are never
   merged; an entry longer than the size limit is cut by the standard rules. Every other section is
   chunked exactly as before.
2. **Still verbatim.** Chunk text is `section.text[start:end]` and the entries tile the section, apart
   from whitespace between them. Chunk ids keep the form `<source>:<hash12>:s<section>:c<chunk>`, with
   the chunk number counting entries. A test checks coverage and verbatim text for every glossary.
3. **Index the glossary once.** When the same glossary text occurs on more than one page, only the
   page that sorts first by source id (CPR) is chunked and embedded. The others are recorded as
   `duplicate_of` the indexed section and have no chunks. Equality is checked by hash at ingest; if
   the copies ever differ, each is indexed on its own, so nothing is lost silently.
4. **Citation.** An answer that uses a glossary entry cites the indexed page and section. The chunk's
   lineage lists the other pages that carry the same section (`also_on`), so a later change can show
   them. The evaluation harness already counts any copy as the same support (doc 22 Appendix P).
5. **Version.** `CHUNKER_VERSION` becomes 2. A test asserts that every non-glossary chunk keeps its id
   and text. Only the three FINTRAC pages are re-chunked and re-embedded.
6. **Gold.** The 30 definition items name chunks by old window ids. They are remapped to the new entry
   ids (ids only; question, key points and pass rule untouched) as gold v6, recorded in doc 22, because
   `validate --require-chunks` would otherwise fail. Scoring is by section and is unaffected.

Not changed: the query path, the embedding model, k = 5, the prompt, the guard and all other pages.

## Alternatives considered

| Option | Why not |
|---|---|
| Entries as chunks, all three copies kept | Fixes mixing but not crowding: one entry would still take three of the five slots |
| Retrieval-time duplicate removal (Phase 3b candidate A0) | Acts on every question, and failed its rule on non-glossary items (doc 22) |
| A separate exact-term lookup, or hybrid retrieval | A second pathway and more moving parts; hybrid is built but off (ADR-0017); revisit if G falls short |
| Larger k | Raises answer time and prompt size for every question; the 21 s p95 limit is already tight |
| Do nothing | Leaves one in three definition questions refused |

## Consequences

- Chunk count goes from 624 to 663: 150 entry chunks replace 111 window chunks (37 windows on each of
  three pages).
- Entries average about 380 characters, shorter than a typical chunk. Short chunks have embedded
  poorly before (B-13), so the offline stage tests exactly this; it is the main risk.
- The CPR page is named for text that also appears on the RBA and STR pages. The text is the same; the
  page a user was reading is not preserved in the citation.
- A new glossary on a new page is detected by the structural rule, not by a list of pages.
- One more kind of section has its own rule. If more appear, the rule should be generalised, not copied.

## How it will be tested

Rule in doc 22 Appendices O and P, fixed before any run: offline stage on definition items and on the 59
existing items (no item newly incomplete), then the full pipeline (M1 on definition items at least
16 of 22, original dev within one question of 27 of 32, latency limits), then the 8 sealed definition
items once. The offline stage runs in memory first, with the production splitter and nothing written to
the database.

## Revisit when

G fails the rule, a glossary appears on a page where the copies differ, FINTRAC changes the glossary
(re-check entry boundaries), or evaluation shows entry-sized chunks hurting questions that are not
about definitions.
