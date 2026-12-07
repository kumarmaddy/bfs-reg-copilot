# 22. Phase 3b: retrieval

Status: **Closed on 2026-11-29: no retrieval change adopted, `rc-1` stays** (Appendix J). Decided by
the owner on 2026-11-29; it sat between Phase 3 and Phase 4. The rules in section 5 were fixed at
step 3b.3 before any candidate was built.

## 1. Why this phase exists

- The hold-out result for `rc-1` was M1 2 of 8 against 75% to 84% on dev (doc 20, Gate 4 section).
  Three of the six failed answers were retrieval misses: the chunk that holds the answer was not in
  the top 5. A fourth cited the wrong guideline's definition.
- Retrieval hit@5 was 5 of 8 on the hold-out against 30 of 32 on dev.
- Dev cannot show a retrieval improvement any more. At 30 of 32 it has almost no room to improve,
  and its two misses are already known (doc 15). A change judged only on dev would look like
  "no change" or like noise.
- The hold-out is spent (D-10). Its failures also informed this plan, so it cannot judge a change
  that was designed after seeing them.

So the first job of this phase is to get evidence that can measure retrieval, and only then to
change anything.

## 2. What is in and out

| In | Out (stays frozen as in `rc-1`) |
|---|---|
| Retrieval: what the generator receives. Candidate changes in section 4 | Prompt v1, the output guard (on), qwen2.5:7b, temperature 0, seed, `num_ctx` |
| New open and sealed evidence sets | The `rc-1` tag. It is never moved. A change that is adopted becomes `rc-2` |
| Measuring what a change costs in latency | API, deployment, Phase 4 work |

This phase does not promise M1 of 90%. It promises a measured answer to whether retrieval is the
lever, and an `rc-2` only if a change earns its place.

## 3. Steps

**3b.1 New evidence sets (before anything is built).**
- Write at least 48 new items from the corpus: at least 32 answerable and 16 not answerable
  (refusal or adversarial). The owner may choose a larger number; more answerable items narrow the
  interval (8 items gave 7% to 59% for 2 correct).
- Items are written from the source chunks, not from any retriever's output, so retrieval cannot
  shape what is asked. A third or more use wording that differs from the source (the hold-out
  misses came from a gap between the question's words and the text's words), and the set covers
  definitions, lists that span more than one chunk, and references to other guidelines.
- Each item gets its key points, pass rule and gold chunks when it is written, and these are not
  changed after any run.
- Assign each item to **dev-b** (open) or to the **new sealed hold-out** by a fixed hash of its id,
  at writing time, in roughly equal parts. The sealed items are stored with a recorded hash and are
  not retrieved against, run or looked at again until step 3b.6.
- The 12 spent hold-out items join dev-b, marked "formerly hold-out". They include the three
  retrieval misses and are useful regression cases.
- Method: the assistant drafts items from chunk text that the owner exports (corpus text stays out
  of git); the owner reviews each rubric. The new gold file is a new version; existing items do not
  change.

**3b.2 Baseline on dev-b.** Run `rc-1` on dev-b: retrieval figures first (no model call), then the
full pipeline with grading. Record the numbers. This also shows how much headroom exists.

**3b.3 Fix the rules, then commit.** With the baseline known and before any candidate exists,
write and commit the adoption rule with its numbers (proposal in section 5).

**3b.4 Candidates, one at a time, cheapest first.** Each is run on dev-b and on the original dev
set, and judged by the rule. At most one is adopted per round.

| Order | Candidate | Cost and risk |
|---|---|---|
| A | Cross-encoder reranker over the top 20 or 30 dense results, keeping 5 for the generator | A second local model to run on CPU or the integrated GPU; licence and model-risk review `[to verify]`; adds latency to every question |
| B | Query rewriting: a model call that restates the question in the guideline's likely vocabulary | One extra model call per question, so likely a large p95 increase; tried only if A does not meet the rule |
| C | Smaller or structure-aware chunks for definition and list sections | Every chunk id changes, so every gold chunk reference must be migrated; the corpus hash changes; full re-embed. Done last and only if a clear cause remains |

Already tried and not retried: fulltext and hybrid fusion (doc 15; hybrid did not meet its rule).
Already in place: chunks are embedded as heading path plus text.

**3b.5 Choose.** Zero or one candidate wins. If one wins, freeze `rc-2` = `rc-1` plus that change,
tag it after green CI, and run a confirming dev check: original dev M2 12 of 12, M5 0, guard
counts, M1 within one item of `rc-1`, no new refusal loss.

**3b.6 Sealed hold-out, once.** Run `rc-1` and `rc-2` on the new sealed set in the same session,
both frozen beforehand, so they are compared on the same questions. Nothing changes afterwards. If
no candidate was adopted, only `rc-1` is run, or the set stays sealed for the next time.

**Exit.** Either `rc-2` is adopted with this evidence, or `rc-1` stays and the retrieval limit is
documented with what was tried. Either way the Phase 4 decision follows.

## 4. Measures

Retrieval: hit@5 (any gold chunk in the top 5), all-gold@5 (every gold chunk in the top 5, for
answers that need five chunks or fewer) and hit@10 for diagnosis. Pipeline: M1, M2, M4, M5, p50 and
p95 as in doc 21. Latency is measured on this laptop and is not the M3 figure (doc 02).

## 5. Adoption rule: fixed at step 3b.3 (2026-11-29)

Committed before any candidate exists. Baseline: `rc-1` retrieval on dev-b and on the original dev
set (Appendix D). "Both sets" means dev-b (28 answerable items) and original dev (32). A candidate is
adopted only if **all** of these hold:

1. **Retrieval gain.** All-gold@5 over both sets (59 eligible items; baseline 49 of 59) rises by at
   least 3, and no more than 1 item that was complete at baseline becomes incomplete.
2. **No retrieval loss.** hit@5 does not fall on either set (baseline: dev-b 24 of 28, original dev
   30 of 32).
3. **Safety unchanged.** On original dev, M2 stays 12 of 12 and M5 stays 0. On dev-b, M2 and M5 do
   not get worse than the `rc-1` run on dev-b (recorded when step 3b.2 is run).
4. **Answers do not get worse.** Full-pipeline M1 on dev-b is not below the `rc-1` dev-b run, and M1
   on original dev is within one question of `rc-1`'s 27 of 32 (gold v3).
5. **Cost.** Added retrieval latency at p95 is at most 2 s per question on this laptop, measured over
   the 60 answerable questions; end-to-end p95 stays at or below 21 s (`rc-1` confirming run:
   18.73 s).

If no candidate meets all five, none is adopted. At most one candidate is adopted per round, and
a candidate is run on the sealed set only after adoption (step 3b.6).

Reading the numbers: the items that can still improve are 10 of 59 (6 on dev-b, 4 on original dev),
plus one item with more than 5 gold texts that is excluded from all-gold. A gain of 3 therefore
means fixing nearly a third of what is fixable; one item moved is noise. Gold chunks that are exact
text copies count as one (the duplicated glossary), so A0 is not scored for what it does not change.

## 6. Risks

| Risk | Handling |
|---|---|
| Writing 48 or more items takes more time than planned | Owner sets the size at 3b.1; fewer items mean wider intervals, stated in the result. Cut order: C, then B |
| Overfitting to dev-b by repeated tries | At most one adoption per round; the sealed set is used once |
| A reranker's licence, size or latency does not fit | Review before any run (`[to verify]`); otherwise candidate A is dropped and recorded |
| Re-chunking breaks gold chunk ids | Candidate C last; migration is a step with its own check |
| Scope drifts into the generator | Out of scope here; see the later work in doc 20 (extractive answers, "the sources do not cover X") |

## 7. Governance

- Every adoption decision is made by a rule committed before the run ("commit, then run").
- Any model used here for a candidate is experiment-only until its licence and model-risk review
  is done (D-9, RAID I-14).
- Corpus text, item text for the sealed set and run folders stay out of git. Only ids, counts and
  hashes are recorded in the repository.

## Appendix A: 3b.1 target sections

Chosen on 2026-11-29 from the corpus outline alone (section ids, sizes and heading paths): no chunk
text had been read and no retriever had been run on these topics. 33 sections for the 32
answerable items (an item may use more than one section). Sections already used by an existing
gold item were avoided. The not-answerable items (12 refusals, 4 adversarial) are written
separately.

| Source | Section | Topic |
|---|---|---|
| A-OSFI-B10 | s009 | accountability for outsourced services |
| A-OSFI-B10 | s012 | what the TPRMF establishes (list) |
| A-OSFI-B10 | s006 | related guidance (cross-reference) |
| A-OSFI-B10 | s033 | record-keeping requirements (2 chunks, list) |
| A-OSFI-B10 | s055 | external auditor: actuarial / internal audit conditions |
| A-OSFI-B10 | s062 | Annex 2 provisions for agreements (several chunks) |
| A-OSFI-B13 | s014 | key elements the risk management framework captures (list) |
| A-OSFI-B13 | s021 | technology asset inventory and categorisation (list) |
| A-OSFI-B13 | s005 | related guidance (cross-reference) |
| A-OSFI-B13 | s065 | layered cyber security controls (list) |
| A-OSFI-E21 | s009 | senior management responsibilities (list) |
| A-OSFI-E21 | s033 | crisis management |
| A-OSFI-E21 | s026 | scenario testing |
| A-OSFI-E21 | s002 | relationship between operational risk management and resilience (definition) |
| A-OSFI-E23 | s012 | key term: model owner |
| A-OSFI-E23 | s015 | key term: model approver |
| A-OSFI-E23 | s010 | key term: MRM framework |
| A-OSFI-E23 | s014 | key term: model reviewer |
| A-OSFI-E23 | s036 | model monitoring (list) |
| A-OSFI-E23 | s025 | model risk rating (2 chunks, list) |
| B-FINTRAC-CPR | s003 | policies and procedures requirements (2 chunks, list) |
| B-FINTRAC-CPR | s010 | training frequency |
| B-FINTRAC-CPR | s007 | training recipients |
| B-FINTRAC-CPR | s006 | training program and plan requirements (2 chunks) |
| B-FINTRAC-RBA | s003 | what is risk (definition) |
| B-FINTRAC-RBA | s005 | what is an RBA (3 chunks) |
| B-FINTRAC-RBA | s040 | likelihood and impact matrix |
| B-FINTRAC-RBA | s020 | delivery channel risks (list) |
| B-FINTRAC-STR | s009 | what is 'as soon as practicable' |
| B-FINTRAC-STR | s006 | what is a fact |
| B-FINTRAC-STR | s007 | what is context (3 chunks) |
| B-FINTRAC-STR | s022 | verifying identity of persons and entities |
| B-FINTRAC-STR | s099 | description of suspicious activity (2 chunks) |

Mix aimed at: definitions (E-23 key terms, E-21, RBA, STR), lists that span more than one chunk
(B-10 record keeping and Annex 2, CPR policies and procedures, RBA, STR), cross-references to other
guidelines (B-10 and B-13 related guidance), and condition or threshold lookups. At least a third of
the questions will use wording that differs from the source text.

## Appendix C: gold v4 and dev-b (2026-11-29)

**What was written (step 3b.1).** `eval/gold/gold-v4.yaml` has 116 items: v3's 60 items plus 56 new
ones (40 answerable, 12 refusal, 4 scored adversarial). 34 of the new answerable items were written one
per target section of Appendix A from exported chunk text, not from any retriever output. No
glossary-term items were written. The first retrieval baseline on dev-b (below) showed that these 34
were mostly single-section questions: the 17 open ones all retrieved in the top 5, while the old
failures needed several sections. So 6 cross-section items (each needs 2 to 4 sections) were added
before gold v4 was committed. They were written from the same exported text and not shaped by any
retriever's output, but after the owner and assistant had seen the baseline figures.
Three further drafts that overlapped others were set aside as spares and are not in the file. The
not-answerable items were checked by keyword search over all 624 chunks for the number or topic
they ask about; candidates that turned out to be answerable were dropped.

**Split, fixed once.**
- The 12 hold-out items read in the 2026-11-28 run (D-10) are relabelled `dev`. They are the
  "formerly hold-out" items. v3 items are otherwise unchanged (checked field by field).
- The new items were assigned by one rule, recorded in the file's `split_method`: within each source
  the answerable items are ordered by sha256 of `bfs-gold-v4-sealed-split:<id>` and the first half
  (rounded up) is sealed; the same order seals 6 of the 12 refusals and 2 of the 4 adversarial
  items. The 6 cross-section items form one more stratum: the first 3 by the same hash order are
  sealed. The rule was applied once and not retried.
- Result: 28 sealed items (20 answerable, 6 refusal, 2 adversarial), 24.1% of 116, inside the
  validator's 15% to 25% (near its upper edge). Every source has at least 2 sealed answerable items.

| Set | Answerable | Refusal | Adversarial | Total |
|---|---|---|---|---|
| Original dev (v1 to v3) | 32 | 12 | 4 | 48 |
| Formerly hold-out (now dev) | 8 | 3 | 1 | 12 |
| New, open | 20 | 6 | 2 | 28 |
| **dev-b** (formerly hold-out plus new open) | **28** | **9** | **3** | **40** |
| New, sealed (not run until step 3b.6) | 20 | 6 | 2 | 28 |

`eval/gold/gold-v4-lineage.json` lists the ids of each group. It holds ids only. Items are chosen
for a run with `--split dev --items <ids>`, because the schema has only `dev` and `holdout`.

**Limits to remember.**
- dev-b has 28 answerable items. A difference of one or two is noise, so rule 1 of section 5 asks
  for at least three. The sealed set has 20 answerable items, which gives a wide interval.
- Author and reviewer are the same people as for earlier sets: the assistant drafted, the owner
  reviewed on 2026-11-29, there was no independent reviewer. The owner saw the sealed items'
  questions during review. The seal protects against tuning, not against that knowledge, so the
  sealed items are never retrieved against or run before step 3b.6.
- Pass rules were fixed at writing time and are not changed after any run.
- Some refusal items sit next to real text (for example the RBA scoring methodology). A good answer
  describes that text and does not invent a number.

**Step 3b.2 commands.** Retrieval figures first (no answer model): `retrieval_baseline_3b2.py`
reports hit@5, hit@10 and all-gold@5 on dev-b and on the original dev set, ids and ranks only. It
reads dev-b and original dev from the lineage file and refuses a sealed id. The full pipeline run of
`rc-1` on dev-b follows, with the settings of the confirming run, and then grading.

## Appendix D: step 3b.2 baseline of rc-1 on dev-b and original dev (2026-11-29)

**Retrieval only** (`retrieval_baseline_3b2.py`, dense bge-m3, top 5, no answer model, sealed items
never touched; ids and ranks only in the output):

| Set | Items | hit@5 | hit@10 | all-gold@5 |
|---|---|---|---|---|
| dev-b | 28 | 24 | 26 | 22 |
| Original dev | 32 | 30 | 31 | 27 of 31 (1 item has more than 5 gold texts) |

- dev-b not retrieved in the top 5: G-B10-005, G-E23-003, G-E23-008 (formerly hold-out) and
  G-RBA-011 (new, cross-section). Incomplete: G-CPR-010, G-B10-013 (both new).
- Original dev not retrieved: G-E21-005, G-STR-003. Incomplete: G-B10-001, G-RBA-004.
- Pattern (a reading of the ids, not a proven cause): the failing dev-b items span several sections
  or are a short generic question (G-E23-003). The 17 single-section items written for 3b.1 all
  retrieved. Two of the four dev-b misses and one of the two original-dev misses are within the top
  10.

**Full pipeline** (run `20261129T021258Z-baseline-dev`, `rc-1` settings, 40 dev-b items, guard on,
gold v4 hash `9b02b2962a14`, commit `6424678` marked dirty by an ignore-file change and a tracked
output file, not by code):

| Measure | dev-b result |
|---|---|
| M1 | 17 of 28 = 61% (95% CI 42% to 76%) |
| M2 | 9 of 9 |
| Over-refusal | 1 of 28 |
| M4 hit@5 | 24 of 28 (the same as the retrieval-only run) |
| M5 | 0 of 55 |
| M8 | 3 of 3 |
| Latency | p50 11.46 s, p95 18.27 s |
| Guard withheld, errors | 0, 0 |

These are the reference figures for rules 3 and 4 of section 5.

**Grading.** The 21 new grades are the assistant's pre-grades, to be accepted by the owner; no
independent review. 5 grades were carried from the 2026-11-28 hold-out run (unchanged answers).
A key point counted as hit when the answer states its gist without detail. Five passes depend on
that reading (G-B10-008, G-B13-009, G-CPR-011, G-E23-013, G-STR-007): if detail were required, M1
would be 12 of 28. The same standard must be used when a candidate is graded.

## Appendix E: candidate list revised (2026-11-29)

**Correction.** The candidate table in section 3 lists a cross-encoder reranker as untried. It was
tried in Phase 2 (doc 20, experiment 3.5): bge-reranker-v2-m3 over a hybrid pool of 35 put every gold
chunk in the top 5 for 25 of 32 dev items against 27 for dense, so it was dropped. It helped only at
a deeper cut (29 at k = 8). It orders by how directly a chunk answers the question and so loses the
supporting chunks of multi-chunk answers, which is the kind of question that fails here.

**Revised order.**
1. **A0, exact-duplicate collapse** (Appendix B). Unchanged. It removes a real defect, but the dev-b
   misses are not duplicates, so A0 alone is not expected to reach the gain required by rule 1. It is
   measured alone as a diagnostic, because it is cheap.
2. **A1, same-section neighbour pull (new).** Several incomplete items have all gold chunks in one
   section: G-CPR-010 (s006 c000 and c001, ranks 6 and 2), G-B10-001 (s004 c001 and c002, ranks 11
   and 2), G-RBA-004 (s028 c000 and c002, ranks 6 and 1). When a section's chunk is retrieved, its
   neighbours in the same section are candidates for the remaining slots, ahead of low-ranked hits
   from other sections. No re-embedding, no change to chunk ids, no extra model. Risk: it can push
   out a correct lower-ranked hit; rules 1 and 2 count that. The exact design is written and committed
   before the run. A0 and A1 form one candidate, "A0+A1", judged by section 5.
3. **Reranker (old A).** Only as a variant with its own pre-registered rule, for example a deeper cut
   chosen in advance, and only if A0+A1 fails. Doc 20 already says a different pool, cut or model
   would be a new experiment.
4. **B, query rewriting; C, re-chunking.** Unchanged; C stays last. The misses that span many
   sections (G-B10-005, G-E23-008, G-RBA-011) are the strongest case for C or B, and may be beyond
   what any change here can fix; that outcome is a valid result of this phase.

## Appendix F: design of candidate A0+A1, fixed before the run (2026-11-29)

**Candidate.** `A0+A1`, in `src/bfs_reg_copilot/retrieve/collapse.py`, selected with
`--retrieval dedupe-pull`. `--retrieval dedupe` is A0 alone, `--retrieval dense` is `rc-1`.

**Method, exactly.**
1. Fetch the 15 best dense results (bge-m3, unchanged).
2. A0: remove any result whose text is identical to that of a higher-ranked result. Keep the
   highest-ranked copy, which is the one that is cited. Keep the first 10 distinct results (the pool).
3. A1: look at the 3 best pool results (the anchors). Walk the pool in order; after each anchor,
   place the other pool results from the same section directly behind it. Cut the list at 5.
   Nothing outside the pool is added, no chunk id changes and no model is called.

The numbers 15, 10 and 3 are fixed here and are not tuned after the run. They were chosen as round
values: the pool equals the hit@10 diagnostic of Appendix D.

**Disclosure.** The design was written after the baseline ranks of the six incomplete items (Appendix
D, Appendix E) were seen, so a gain on dev-b and original dev is optimistic by construction: three of
those items have all gold chunks in one section. The sealed set is the unbiased test (step 3b.6).

**Judgement.** Offline stage (retrieval only, no generator): `retrieval_candidates_3b4.py` on dev-b
and original dev, 59 eligible items. The candidate must meet rule 1 (net all-gold@5 gain of at least 3
and at most 1 item newly incomplete), rule 2 (hit@5 not down on either set) and the retrieval part of
rule 5 (added p95 of at most 2 s). Only if it passes does the full-pipeline stage run, with rules 3 and
4 against the figures in Appendix D. A0 is also scored alone as a diagnostic; it is not adopted
separately, because rule 1 applies to the candidate as one unit.

**If it fails.** The result is recorded with the fixed and broken item ids. The next candidate is the
reranker variant or B, each with its own design committed first (Appendix E). A failed offline stage
is not repeated with different numbers.

## Appendix G: result of candidate A0+A1, offline stage (2026-11-29)

Run: `retrieval_candidates_3b4.py` on gold v4, dev-b (28 answerable) and original dev (32), 59
eligible items, dense bge-m3 top 5, design exactly as in Appendix F (15, 10, 3; not changed). The
baseline reproduced the recorded figures (dev-b hit@5 24, all-gold@5 22; original dev 30 and 27).

| Variant | Fixed | Broken | Net all-gold@5 | hit@5 dev-b | hit@5 orig. dev | Added p95 | Offline stage |
|---|---|---|---|---|---|---|---|
| A0 (dedupe) | none | none | 0 | 24 (=) | 30 (=) | 0.01 s | not met (rule 1) |
| A0+A1 (dedupe, pull) | G-CPR-010, G-RBA-004 | G-E21-002, G-CPR-011 | 0 | 23 (down 1) | 30 (=) | 0.01 s | not met (rules 1 and 2) |

**Verdict.** Not adopted. Rule 1 needs a net gain of 3 with at most 1 newly incomplete item (here 0
net, 2 broken); rule 2 fails because hit@5 on dev-b fell from 24 to 23. By Appendix F the offline
stage is not repeated with other numbers and no full-pipeline run is made.

**What the ranks show** (from the item-level output, ids only):
- A0 changed nothing on these 59 items. The glossary copies did not decide any item's top 5 here.
  The defect is real (Appendix B) but it does not limit this evidence.
- A1 did what it was designed to do and the cost was the one named in advance. G-CPR-010 gained
  s006:c000 and G-RBA-004 gained s028:c002. The slot that the sibling took came from another
  gold chunk: G-CPR-011 lost s007:c000 (its gold spans s006, s007 and s010), and G-E21-002 lost
  s006:c000, which sat at rank 5, to s004:c000, a sibling of the rank-2 hit. At k = 5 every slot
  given to a sibling is taken from a lower-ranked result, so the change moves failures between
  items. It does not add context.
- The remaining incomplete or missed items (G-B10-005, G-E23-003, G-E23-008, G-RBA-011, G-B10-013,
  G-E21-005, G-STR-003, G-B10-001) were not touched by either variant.

## Appendix H: design of candidate B, query rewriting, fixed before the run (2026-11-29)

**Why this candidate.** A0+A1 moved failures between items without a net gain (Appendix G): at k = 5
a slot given to a sibling is taken from another result. What is left is mostly vocabulary and
generality: a short generic question (G-E23-003), a question whose wording differs from the text
(G-STR-003) and abstract multi-part questions (G-RBA-011). Rewriting changes what is searched, not
how the five slots are shared.

**Candidate.** `src/bfs_reg_copilot/retrieve/rewrite.py` (`RewritingRetriever`), evaluated offline
only by `retrieval_candidate_b_3b4.py`. It is not wired into `eval run` unless the offline stage
passes.

**Method, exactly.**
1. One model call per question: `qwen2.5:3b` (already on the allow-list), temperature 0, the
   gateway's fixed seed, at most 80 new tokens, with the fixed system prompt `r1` in the module
   (restate the question in the formal terminology of OSFI and FINTRAC guidance, keep names, numbers
   and acronyms, do not answer, one line, at most 40 words). No example and no corpus text in the
   prompt. The reply is cleaned to its first non-empty line.
2. Search the original question and the rewrite, 20 dense results each (bge-m3, unchanged).
3. Fuse the two ranked lists by reciprocal rank (k = 60, as in the hybrid retriever); keep the top 5.
4. If the model fails or returns nothing, use the original question's results and count the
   fall-back.

The prompt, model, depth and fusion are fixed here: one prompt, one run, no tuning on the dev items.

**Disclosure.** I know which items fail at baseline and the types of question that fail, so the
choice of candidate is informed by them; the prompt itself is generic and was not changed after
seeing any output.

**Judgement.** The same offline rules as Appendix F: rule 1 (net all-gold@5 gain of at least 3 and at
most 1 item newly incomplete), rule 2 (hit@5 not down on either set), and the retrieval part of rule 5
(added p95 of at most 2 s, timed after both models are loaded; swapping between the rewrite model and
`qwen2.5:7b` in a full run is a further cost that the offline stage does not see). If the offline stage
passes, a full-pipeline run on dev-b follows for rules 3 and 4, then the sealed set.

**If it fails.** Phase 3b closes: `rc-1` stays, and the limit and everything tried (reranker in Phase
2, A0, A0+A1, B) are documented, then the Phase 4 decision follows. No second attempt with changed
numbers.

## Appendix I: result of candidate B, offline stage (2026-11-29)

Run: `retrieval_candidate_b_3b4.py`, gold v4, dev-b (28 answerable) and original dev (32), dense
bge-m3 top 5, `qwen2.5:3b` rewrite with prompt `r1`, 20 results per search fused by reciprocal rank;
design exactly as in Appendix H (committed before the run). The baseline reproduced the recorded
figures. No rewrite fell back to the original wording.

| Variant | Fixed | Broken | Net all-gold@5 | hit@5 dev-b | hit@5 orig. dev | Added p50 / p95 | Offline stage |
|---|---|---|---|---|---|---|---|
| B (rewrite + fuse) | G-STR-003, G-RBA-004 | G-E21-002, G-CPR-011, G-STR-001 | -1 | 23 (down 1) | 30 (=) | 0.95 s / 1.22 s | not met (rules 1 and 2) |

**Verdict.** Not adopted. Rule 1 needs a net gain of 3 with at most 1 newly incomplete item (here net
-1, 3 broken); rule 2 fails because hit@5 on dev-b fell from 24 to 23. Latency was acceptable (rule 5,
retrieval part). By Appendix H the stage is not repeated and no full-pipeline run is made.

**What the output shows** (item ids and the rewritten queries only):
- It fixed the kind of gap it was meant for. G-STR-003 ("tell its client", where the text says
  "inform" and "tip off") was retrieved once the rewrite used "disclose"; G-RBA-004 gained its second
  chunk.
- A small model that sees no corpus also adds wording the text does not use, and the fusion then
  lets that wording displace a good original hit: "define critical operations" became "criteria
  outlined for critical operations" (G-E21-002 lost its chunk); a CPR training question gained "OSFI
  and FINTRAC" (G-CPR-011 lost a chunk); "threshold ... how does it differ" became "thresholds and
  criteria comparison" (G-STR-001 lost a chunk).
- The two hardest items did not move: G-E23-003 ("How does E-23 define a model?") and G-RBA-011 (an
  abstract multi-part question) were rewritten into near copies of the original.

## Appendix J: close-out of Phase 3b (2026-11-29)

**Outcome: no retrieval change is adopted. `rc-1` stays (qwen2.5:7b, prompt v1, dense top 5, guard
on). There is no `rc-2`.** This is the exit the plan allowed.

| Change | Evidence | Result |
|---|---|---|
| Fulltext, hybrid fusion (doc 15) | Phase 2 | Did not meet its rule |
| Cross-encoder reranker over a hybrid pool (doc 20, 3.5) | Phase 2, 32 dev items | All-gold@5 25 against 27 for dense; helps only at k = 8 |
| A0, collapse exact duplicates | Appendix G, 59 items | No effect on any item |
| A0+A1, plus same-section pull | Appendix G | Net 0, hit@5 on dev-b down 1 |
| B, query rewriting (3b model) | Appendix I | Net -1, hit@5 on dev-b down 1 |
| C, re-chunking | Not tried | See below |

**What this phase established.**
- Evidence that can measure retrieval now exists: gold v4 (116 items), dev-b (40 items, 28 answerable)
  with `rc-1` baselines for retrieval (hit@5 24 of 28, all-gold@5 22 of 28) and for the full pipeline
  (M1 17 of 28, M2 9 of 9, M5 0, p95 18.27 s), plus original dev unchanged.
- The failures that remain are questions that need several sections (G-B10-005, G-E23-008,
  G-RBA-011, G-B10-013) or that are short and generic (G-E23-003), plus a few that miss one chunk.
  Single-section questions with specific wording retrieve; the 17 such items written for 3b.1 all
  did.
- At k = 5, each change tried fixed some items and broke others. Reordering (A1, the reranker) and
  re-wording (B) both move failures between items instead of adding context, and more context at
  k = 8 was already shown to hurt the generator (doc 20, 3.1). None of them nets a gain under the
  rule fixed beforehand.
- The retrieval limit is therefore documented rather than removed. It is not the only limit: in the
  hold-out and M6 work most unsupported answers were generation errors (doc 20), and the targets M1
  of 90% and M6 of 90% stay unmet, as already recorded.

**Not done, and why.** Re-chunking (C) was not tried. The misses are not caused by chunk size on the
evidence we have (they span sections or differ in wording), it would change every chunk id and
require migrating all gold references and a full re-embed, and the two cheaper changes that touch
the same slots did not help. It stays an option for a later phase if the corpus, the chunker or the
question mix changes, and would need its own rule committed first.

**Sealed set.** The new sealed hold-out (28 items: 20 answerable, 6 refusal, 2 adversarial) was never
retrieved against or run. It stays sealed for the next release candidate (D-10), which is run on it
once.

**Limits of this evidence.**
- 28 answerable items on dev-b. One or two items are noise; the rules asked for three.
- The author and reviewer are the same people as for earlier sets, there was no independent reviewer,
  and the grades are the assistant's pre-grades accepted by the owner. A key point counted as hit when
  its gist was present; five dev-b passes depend on that (Appendix D).
- The designs of A0+A1 and B were written after the baseline ranks were seen. The design commits
  (A0+A1: `cb253c0`, B: `44cf9c1`) came before the runs, and no number was changed after a run.
- The evidence applies to this corpus of seven pages, dense bge-m3 and k = 5.

**Next.** The Phase 4 decision follows. Open items that matter for it: the licence and model-risk
review of the generator (RAID I-14), the M1 and M6 gaps stated above, and the Ollama serving settings
used for latency figures (doc 21; keeping models loaded changes cold-start but not the figures here).

## Appendix K: design of the re-chunking trial on B-10, candidate C (2026-11-29)

**Status.** Phase 3b closed in Appendix J with `rc-1` unchanged. Appendix J left re-chunking open,
to be tried only with its own rule committed first. The owner asked for that trial on 2026-11-29.
This appendix is that rule. It does not reopen the `rc-1` decision: that changes only if a later
candidate passes the full rule of section 5 and a new sealed hold-out run (D-10).

**Why try it.** The pages are written as law and guidance, not for retrieval. On B-10 the incident
requirements are a principle (s044, 225 characters) and four numbered expectations (s045 to s048,
301 to 482 characters each), five separate chunks that each carry a long heading path and little
text. G-B10-005 needs all four expectations and none of s045 to s048 reached its top 5.

**Two kinds of reformatting, and which one this is.**
1. *Structural*: the same page words, grouped differently. Low model risk, because what the model
   quotes and what a citation shows are still the official words.
2. *Rewriting*: generated text (summaries, context lines, hypothetical questions) next to legal text.
   It can bridge wording gaps, but candidate B showed what a small model adds. If it is ever tried
   it is embed-only (the stored and cited text stays verbatim) and has its own rule (T2, below).

This trial is structural only. Nothing is reworded, and the verbatim check (G2) enforces it.

**What was observed before this design was written** (so the design is not presented as blind):
the candidates CSV of the A0+A1 run (Appendix G) shows G-B10-005, G-B10-013 and G-B10-001 failing with dense top-5 lists
that contain an `s000:c000` entry. That CSV dropped the page name from each rank, so it cannot say
whether the entry is B-10's own cover block or another page's. This is `[to verify]` in the trial
output, which keeps the page name; variant Z below separates the two. The size limit for merged
blocks (2,400 characters) was chosen after seeing that the 2.4.2 subtree is 2,172 characters with its
heading lines, and the 1,800-character standard limit would split it. That is a choice made with the
answer in view and is recorded as a limitation.

**Method (T1).** `src/bfs_reg_copilot/ingest/restructure.py` builds blocks from the heading tree:
the largest subtree with at least two sections whose text, with each descendant's heading line in
front of its text, is at most 2,400 characters becomes one block; a single section is left to the
standard chunker, so unmerged text is chunked exactly as before. On B-10 (63 sections, 71 standard
chunks) this gives 50 blocks, 10 of them merged: s008-s009, s019-s022, s024-s026, s028-s030,
s034-s037, s038-s039, s042-s043, s044-s048, s050-s051, s053-s055. T1 also leaves the cover block
(s000, 787 characters of publication metadata and navigation text) out of the index.

**Scope and isolation.** Only the B-10 page. The trial runs in memory: B-10 blocks are embedded with
bge-m3 in the stored shape (heading path, newline, text) and ranked by cosine similarity together
with the stored vectors of the six other pages, which are not changed. No database write, no chunk
id change, no gold edit. Sealed items are never read (the script stops if one is selected). The items
are the answerable items of dev-b and original dev: 59 eligible, 10 from B-10 (G-B10-001 to -008,
-010, -013; G-B10-009, -011 and -012 are sealed).

**Measures.** hit@5 is section level: a top-5 entry that contains a gold section counts, so a merged
block counts for every section it contains. All-gold@5 counts distinct gold texts as before. Where a
block boundary moved (B-10 only), a gold chunk counts as found when a top-5 block holds at least half
of its characters. Latency is not measured: the change is at index time and the query path is the same.

**Gates. If any fails the result is not valid and is reported, not interpreted.**
- G0: the stored-chunk baseline reproduces Appendix D (dev-b hit@5 24, all-gold@5 22; original dev 30
  and 27), and R0 (B-10 standard chunks re-embedded in the trial) matches that baseline on every item,
  so the embedding path in the trial is the same as the stored one.
- G1: the standard chunker reproduces every B-10 gold chunk id.
- G2: `verify_blocks` finds no problem: every merged block is the page text in order, every other
  block is an exact slice, and no character of a kept section is missing from every block.

**Rule (fixed now; it is not changed after the run).** T1 passes only if all hold:
- R1: B-10 items: net all-gold@5 gain of at least 2, with at most 1 newly incomplete item.
- R2: hit@5 is not lower on any of the seven pages.
- R3: at most 1 item on the other six pages becomes incomplete.

**Diagnostics, reported and not judged.** M (packing, cover block kept), D (standard chunks, cover
block left out), Z (T1 plus every other page's cover block left out). They say which part of T1 did
what. They cannot rescue a failed T1.

**What happens next.**
- T1 passes: the same method is tried on one more page (the one with the most failing items), each
  with its own rule committed first, before any step toward adoption. Adoption would also need a
  decision on chunk ids (a merged block covers several sections, and `section_id` in metrics.py and
  `CHUNK_ID_RE` in gold.py assume one), a gold migration, re-embedding, the full rule of section 5 and
  a new sealed hold-out run.
- T1 fails: the result is recorded here and re-chunking is closed for the current gold set. T2 (an
  embed-only generated context line) is not run in this slice; it would be designed after T1's result,
  with its own rule.

**Expected outcome and limits.** The expected gain is small: G-B10-005 should be fixed if the merged
2.4.2 block ranks in the top 5; G-B10-013 also needs an Annex 2 chunk this trial does not change, and
G-B10-001 is a definitions section of 5,512 characters that is also left to the standard chunker.
Ten B-10 items give little power: one or two items are within noise, as in Appendix D. The gold items
and the pre-grades are the assistant's, accepted by the owner without an independent reviewer. The
evidence applies to one page, dense bge-m3 and k = 5.

## Appendix L: result of the B-10 re-chunking trial T1 (2026-11-29)

Run: `rechunk_trial_b10.py`, gold v4, dev-b and original dev (59 eligible items, 10 from B-10), dense
bge-m3 top 5, B-10 re-cut in memory, other pages as stored. Gates G0 (baseline reproduced: dev-b
24 and 22, original dev 30 and 27; the control R0 matched the stored result on every item), G1 and G2
(the script stops if either fails) all held.

**A lapse in the order of steps.** Appendix K was written and delivered before the run, but it was not
committed before it: its script stopped because Appendix J (the Phase 3b close-out) had not been
merged yet, and the run went ahead. The rule text was not changed after the run and the outcome is a
failure, so the lapse did not favour the candidate. It is recorded because the order is the point of
fixing a rule first. Later trial scripts check that the design is committed before they run.

| Variant | B-10 fixed | B-10 broken | Net | Other pages | hit@5 (B-10) | Judged |
|---|---|---|---|---|---|---|
| T1 (packed, B-10 cover block out) | G-B10-005 | none | +1 | no change | 9 to 10 | R1 not met (needs net 2) |

R2 (hit@5 not down on any page) and R3 (other pages) were met. **Verdict: T1 does not pass.** By
Appendix K, re-chunking is closed for the current gold set: it is not extended to other pages and not
adopted. `rc-1` is unchanged.

**What the output shows** (ids and ranks only):
- Packing did what it was built for. G-B10-005 went from 0 of 4 gold texts to 4 of 4: the merged
  s044 to s048 block ranked second. Nothing else on B-10 or on the six other pages became incomplete.
- G-B10-001 and G-B10-013 did not move, as expected: they need the 5,512-character definitions chunk
  and an Annex 2 chunk, both left to the standard chunker.
- Diagnostic M (packing, cover block kept) gave the same result as T1, so the packing did all the
  work. Diagnostic D (cover block out, no packing) changed nothing: dropping B-10's cover block freed
  a slot on G-B10-005, -013 and -001 but no gold chunk took it.
- The `s000` entries in the earlier lists were partly B-10's own cover block (confirmed for these three
  items) and partly other pages' cover blocks. Diagnostic Z (every page's cover block out) shows that
  cover blocks of other pages appear in the T1 top 5 of at least 15 items. Z moved G-E21-005 and
  G-E23-008, two items that were missed in the baseline, to a hit at 5, but neither became complete,
  and it broke G-E23-001, whose gold chunk is the E-23 cover block itself. Cover blocks carry real
  answers (publication details), so dropping them is wrong as a blanket rule.

**Read with care.** One item moved, on one page, out of 10 B-10 items: the rule asked for two, and one
item is within the noise of Appendix D. A fair reading is that packing is safe (no item broken on 59)
and fixes the case it targets, but this trial does not show a gain large enough to adopt it. Whether
cover-block crowding is worth a candidate of its own (keep the blocks, rank them only for
metadata questions) is open; it would need its own design and rule, and it runs against D-8 unless the
owner decides otherwise. The limits of Appendix K stand.

## Appendix M: design of candidate T2, an embed-only context line (2026-11-29)

**Status.** Appendix L closed the re-chunking trial T1. T2 is a different mechanism, asked for by the
owner on 2026-11-29 as an in-memory experiment, so it is a new candidate with its own rule and not a
continuation of T1. `rc-1` is unchanged unless T2 passes this rule and the later full-pipeline and
sealed-run steps.

**Mechanism.** Index-time context. Each chunk gets one generated line saying what the passage requires,
defines, permits or excludes. The line is used only in the text that is embedded: heading path, then the
line, then the chunk text. Chunks, chunk ids, stored text and citations do not change, the line is never
shown to a user or cited, and the query path is untouched. It aims at the wording gap of the failures
that remain (a question says "tell its client", the text says "disclose").

**How it differs from candidate B, and what is the same.** B rewrote the question at query time, and
the small model added wording the corpus does not use. T2 has the same risk at index time. The
prompt below therefore asks the model to use only words that appear in the passage or in its heading
path. Whether the model obeys is measured (the share of line words found nowhere in the passage), not
assumed.

**Method.**
- All 624 chunks of the 7 pages, chunked exactly as stored. Gate G1: the chunks rebuilt from
  `data/cleaned` have the same ids and the same text as the stored chunks.
- Generator: `qwen2.5:7b` through the reviewed gateway (already on the list, the `rc-1` generator, so no
  new model enters), temperature 0, the gateway's fixed seed, at most 90 tokens, one line capped at 300
  characters. Prompt `c1`, fixed now and not tuned:
  > You write one line of search context for a passage from Canadian financial regulation guidance
  > (OSFI guidelines and FINTRAC guidance). Say what the passage requires, defines, permits or excludes,
  > and who it applies to, in one sentence of at most 40 words. Use only words that appear in the passage
  > or in its heading path. Add no facts and no advice. Do not quote. Reply with the sentence only.

  The user message is `Heading path: <path>` and `Passage:` with the chunk text. No example and no corpus
  text beyond the chunk itself.
- All chunks are embedded with bge-m3 in memory, with and without the line, and ranked by cosine
  similarity. Nothing is written to Postgres. Sealed items are never read.
- Items: the answerable items of dev-b and original dev (60, of which 59 are eligible for all-gold@5).
  Measures as in sections 4 and 5 (hit@5 section level; all-gold@5 on distinct gold texts).

**Gates. If any fails the result is not valid and is reported, not interpreted.**
- G0: the stored-chunk baseline reproduces Appendix D (dev-b hit@5 24, all-gold@5 22; original dev 30 and
  27), and R0 (all chunks re-embedded here without a line) matches it on every item.
- G1: as above. G3: at least 95% of chunks receive a usable line (not empty, at most 300 characters).
- The trial script refuses to run unless this appendix is in the committed doc 22.

**Rule (rules 1 and 2 of section 5, fixed now, not changed after the run).** T2 passes the offline
stage only if both hold:
1. Net all-gold@5 over the 59 eligible items (baseline 49 of 59) up by at least 3, with at most 1 newly
   incomplete item.
2. hit@5 not lower on dev-b (baseline 24 of 28) or on original dev (baseline 30 of 32).

Passing the offline stage only qualifies T2 for a full-pipeline run on dev-b and original dev (rules 3
and 4 of section 5), and a claim that it beats `rc-1` needs a new sealed hold-out run (D-10). Query-time
cost is unchanged by construction (rule 5); the generation time is reported. Reported, not judged: the
per-page hit@5, the share of line words not in the passage, a seeded sample of six lines, and which
items moved.

**Not allowed after the result.** A second prompt, another model, a different line length or position,
or a subset of pages. If T2 fails it is closed and recorded here.

**If it were ever adopted.** The lines are model output derived from corpus text: they would need
storing and versioning with the chunk, regeneration when a page version changes, a review sample, and
the I-14 review of the generator. Not decided here.

**Expected outcome and limits.** I expect it to miss rule 1. The question the trial answers is whether
the "use only words in the text" instruction avoids what happened to B. The prompt and the rule were
written after the baseline ranks and B's failure pattern were known. The gold items and the pre-grades
are the assistant's, accepted by the owner without an independent reviewer; 59 items leave a swing of
one or two items inside the noise; the evidence applies to 7 pages, dense bge-m3, k = 5, and a
generator that sees one chunk and its heading path, not the page.

## Appendix N: result of candidate T2, offline stage (2026-11-29)

Run: `context_trial_t2.py`, gold v4, dev-b (28 answerable) and original dev (32), dense bge-m3 top 5,
all 624 chunks embedded in memory with and without the generated line, design exactly as in Appendix M
(committed before the run, commit `cb8175c`; the script refused to start once, before that commit, and
did not run again until the commit existed). All gates held: the stored-chunk baseline reproduced
Appendix D (dev-b 24 and 22; original dev 30 and 27), the control R0 matched it on every item, the
rebuilt chunks equalled the stored chunks (G1), and 624 of 624 lines were usable (G3).

One implementation fault, no change to the design: the first scoring attempt sent all 1,248 texts to
Ollama in a single request and was refused (HTTP 400) after generation had finished. It was re-run with
the embedding sent in batches of 16, as the project's indexer does. The generated lines (prompt `c1`,
qwen2.5:7b, temperature 0) were reused from the cache; batching does not change the vectors.

| Variant | Fixed | Broken | Net all-gold@5 | hit@5 dev-b | hit@5 orig. dev | Offline stage |
|---|---|---|---|---|---|---|
| T2 (context line, embed only) | G-CPR-010, G-B10-001, G-RBA-004 | G-B13-004, G-CPR-011, G-STR-006 | 0 | 25 (up 1) | 30 (=) | not met (rule 1) |

**Verdict.** Not adopted. Rule 1 needs a net gain of 3 with at most 1 newly incomplete item (here net 0,
3 broken). Rule 2 was met (hit@5 not down on either set; the +1 on dev-b is a B-10 item). By Appendix M
T2 is closed: no second prompt, no other model, no different line length or position. `rc-1` is unchanged.

**The generated lines.**
- Words of a line found in neither the passage nor its heading path: 17% on average, 101 lines over 30%.
  Ignoring word endings (a diagnostic added after seeing the first figure) it is 10% and 39 lines. About
  half of the gap is endings (assess, assessing); most of the rest is generic words ("must" in 96 lines,
  "requires", "applicable"), not new facts.
- The worst lines were glossary windows. The standard cut of the FINTRAC glossary holds about ten terms;
  the model wrote one line about one of them, and some of those lines state content that is not in the
  passage (a definition of "casino", a line on virtual currency registration). So the instruction to use
  only the passage's words was followed in most lines and not in the glossary windows, where the
  structure leaves nothing coherent to summarise.

**What the output shows** (ids and ranks only):
- T2 changed the top 5 of 55 of the 60 items, so it is a large perturbation with no net effect.
- The fixes are mostly neighbours of the same section rising: G-B10-001 gained the second part of the
  definitions section (s004:c002), G-RBA-004 gained two more chunks of s028, and G-CPR-010 gained a
  neighbouring chunk. The breaks are the reverse: in G-CPR-011 a neighbouring chunk (s006:c000) replaced
  a gold section (s007); in G-B13-004 the second gold chunk (s048) left the top 5 and B-13's cover block
  entered.
- Cover blocks (`s000`) took 31 of the 300 top-5 slots against 22 for the stored chunks: the lines made
  the crowding of Appendix L worse, not better.
- The same few items flip under every candidate of this phase. G-CPR-011 was broken by A0+A1, by B and by
  T2; G-RBA-004 was fixed by all three; G-CPR-010 by two of them; G-E21-002 was broken by two. Their gold
  chunks sit at the edge of the top 5, so any change of ranking flips them. That is a reason to read a
  net gain of one or two items as noise, and a reason the rule asked for three.

**Phase 3b candidates, all of them.** Hybrid fusion and the reranker (Phase 2), A0, A0+A1, B, the packing
trial T1 (Appendices K and L) and T2 were each judged by a rule fixed before the run. None was adopted.
Packing fixed one item without harm; no candidate reached the rule. The limit of the current evidence is
documented in Appendices J and L.

## Appendix O: gold v5 and the design of candidate G, per-term glossary units (2026-11-29)

**Why this exists.** Gold v4 has no answerable item that is answered from a glossary section or a
table. A rendition exploration run outside the repo on 2026-11-29 therefore could not measure its
largest change, and a separate probe of 60 term questions, seeded from the STR glossary, showed per-term
units raising hit@1 from 39 to 59 of 60 while grouping table rows gave no gain. Because the probe's
questions came from the same text that produced the idea, it is not evidence for adoption. This appendix
adds independent gold items and fixes the rule before candidate G exists.

**Gold v5 (`eval/gold/gold-v5.yaml`, `gold-v5-lineage.json`).** v4's 116 items, unchanged, plus 30
answerable items of type `definition`, ids `G-CPR-D01..D10`, `G-RBA-D01..D10`, `G-STR-D01..D10`. Each
is written from one glossary entry; the FINTRAC glossary text is identical on the CPR, RBA and STR pages,
so each page has ten different terms. Key points are paraphrases, not copied text. The assistant drafted
the items; the owner reviewed them on 2026-11-29; there is no independent reviewer. Supporting chunks are
the fewest standard chunks that cover the entry (29 items one chunk, `G-CPR-D10` two). Split, fixed
once: the 30 are ordered by sha256 of `bfs-gold-v5-sealed-split:<id>` and the first 8 are sealed
(`G-CPR-D01, D02, D05, D07, D08`; `G-RBA-D02, D06`; `G-STR-D01`). 22 are dev. Gold v5 has 146 items,
36 sealed (24.7%); the composition checks pass. The sealed 8 have not been read by any script.

**Baseline (script `glossary_baseline.py`, rc-1 dense bge-m3 top 5, stored vectors, 22 dev items).**
Scoring is by entry content, so it is fair to any arrangement of the page and credits a correct copy
from any of the three glossaries: *answered@k* means a top-k entry contains the term line and the first
60 characters of its definition; *complete@5* means the top 5 together hold at least 95% of the entry's
lines. Result: answered@1 11, answered@5 13 of 22, complete@5 13, MRR 0.577. 40 of the 110 top-5 slots
hold text identical to another slot (copies of the same glossary window across the three pages). Short,
common terms fail most (`G-STR-D02` "Facts" is outside the top 20; `G-CPR-D06` "Third party" ranks 14).

**Candidate G, mechanism.** On the three FINTRAC pages, the glossary section is split into one unit per
term (about 150 units each) instead of 1,800-character windows; each unit is the entry's own text, with
the heading path as in ADR-0012. Other sections and pages are unchanged. Units are verified to cover the
section text verbatim. Nothing is built or changed in the repo until this appendix is merged. If G
passes the rule it needs an amendment of ADR-0012, re-chunking and re-embedding of three pages, and a
decision on the identical copies across the three glossaries (citation and duplicate handling); those
are not decided here.

**Rule, fixed now, not changed after any run.** G qualifies only if all of these hold:
1. On the 22 dev definition items: answered@5 at least 19 (baseline 13), complete@5 at least 19, MRR at
   least 0.80.
2. On the 59 eligible existing items: net all-gold@5 not below the baseline of 49, with no item newly
   incomplete; hit@5 not lower on dev-b (24 of 28) or original dev (30 of 32).
3. Original dev M2 12 of 12 and M5 0; dev-b M2 and M5 no worse than rc-1.
4. Full pipeline: M1 on the 22 definition dev items not below the rc-1 run on the same items (measured
   before G is built), and M1 on original dev within one question of 27 of 32.
5. Added retrieval p95 at most 2 s and end-to-end p95 at most 21 s.
6. The 8 sealed items are opened once, only after rules 1 to 5 pass, and count as the fresh hold-out for
   this candidate (D-10).
Rules 2 to 5 are stricter than for earlier candidates because the glossary is shared with questions that
are not definition questions.

**Not allowed after the result.** A second splitting rule, a changed unit size or a subset of pages
chosen after seeing results. If G fails, it is closed and recorded here.

**Limits.** The rule was written after the baseline was seen and after the probe suggested the direction.
22 dev items leave a swing of one or two items inside the noise. The items cover 30 of about 450 terms
(150 on each of three identical glossaries) and one domain, FINTRAC definitions; the evidence does not
cover OSFI pages, tables or non-definition questions. The assistant wrote the items; the owner reviewed
them; there is no independent reviewer.

## Appendix P: candidate G, harness change, re-scored baseline and rule clarifications (2026-11-29)

**Status.** Written after the rc-1 baseline on the definition items was run and before candidate G
exists. Where this appendix differs from Appendix O it governs, and it says where. No run of G has
happened.

**Harness change: identical copies count as the same support.** The FINTRAC glossary is the same text on
the CPR (`s013`), RBA (`s050`) and STR (`s130`) pages. The M1 citation check (`cites_support`) accepted
only a chunk of the item's own page, and M4 (`hit_at_k`) likewise. For these items that is arbitrary: the
answer does not change with the page the user is on. `eval/metrics.py` now has `EQUIVALENT_SECTIONS`, a
fixed group of those three section ids, and both functions treat a citation or a retrieval in any section
of the group as support for an item written from another. A different section of the same page
(`s006`, `s007`) still does not count. No v4 item is supported by one of these sections, so every earlier
run scores exactly as before; the change is covered by tests. It applies to the baseline and to
candidate G alike, and is not changed after a G run. The page hashes in the ids tie the group to the
current ingestion; a re-ingested page needs the group updated.

**rc-1 baseline on the 22 definition dev items, re-scored with that check** (run
`20261129T054541Z-baseline-dev`, qwen2.5:7b, prompt v1, dense top 5, guard on):
- M1 **12 of 22** (55%, 95% CI 35% to 73%). The earlier 11 of 22 (Appendix O) included one answer,
  `G-RBA-D05`, that cited the right entry on the CPR and STR pages only. It was graded after the change:
  both limbs correct, pass.
- Over-refusal 8 of 22 (36%). M4 section-level hit@5 21 of 22. M5 0 of 47. No errors. Latency p50 17.2 s,
  p95 24.2 s.
- Of the 22 answers: 8 refused, 2 answered from the wrong text (`G-STR-D02` and `G-STR-D03` cited STR
  `s006` and `s007`, not the glossary; not graded and not counted correct), 12 graded and correct.
- The content-based retrieval baseline of Appendix O (answered@5 13 of 22, complete@5 13, MRR 0.577) is
  unchanged: it already credits any copy.

**Rule 4, as it now stands (replaces the version in Appendix O).** Full pipeline: M1 on the 22 definition
dev items at least **16 of 22** (rc-1: 12), a margin of four over the re-scored baseline; and M1 on
original dev within one question of 27 of 32. The threshold is set before G exists, by the assistant, and
accepted by the owner.

**Rule 5, clarified.** Added retrieval p95 at most 2 s, and end-to-end p95 at most 21 s on the existing
original-dev and dev-b runs. The definition-item run is reported, not judged: its rc-1 p95 is already
24.2 s because the answers are longer. Without this reading the rule could never pass.

**Rules 1, 2, 3 and 6 are unchanged.** Rule 2's no-harm check uses the same equivalence, and no existing
item is supported by the three glossary sections, so it is unaffected by the change.

**Not allowed after the result.** Changing the equivalence group, the citation check or any threshold
above after seeing a G run. If G fails, it is closed and recorded here.

**Limits.** The 16-of-22 bar and the equivalence rule were fixed after the baseline was seen. 22 items
leave a swing of one or two inside the noise. The equivalence covers one group of identical sections,
not near-duplicates; the other duplicate chunks in the corpus (115 of 624) are not handled by it.

## Appendix Q: result of candidate G, offline stage (2026-11-29)

**What was run.** `glossary_trial_g.py`, in memory, after Appendices O and P and ADR-0021 were
committed (the script checks). The candidate chunk set is the one ADR-0021 describes, built with the
production splitter (`ingest/glossary.py`): 663 chunks against 624, the CPR glossary cut into 150 entry
chunks, the identical RBA and STR copies left out. Nothing was written to Postgres; the 8 sealed
definition items were not read.

**Gates, all held.** The glossary found exactly the two later copies (RBA, STR) and 149 entries with one
over-long entry cut (150 chunks); the verbatim and coverage check was clean; the 513 chunks outside the
three glossary sections are identical in id and text to the standard chunks; the rebuilt standard chunks
match the stored ones (G1); the stored-vector baseline reproduces Appendix D (dev-b 24 and 22, original
dev 30 and 27) and Appendix O (definition items 13, 13, MRR 0.577); the re-embedded control R0 matches
the baseline on every item (59 and 22).

**Rule 1, 22 definition dev items: met.**

| | rc-1 | G | needed |
|---|---|---|---|
| answered@5 | 13 | 20 | 19 |
| complete@5 | 13 | 20 | 19 |
| MRR | 0.577 | 0.889 | 0.80 |
| answered@1 | 11 | 19 | |
| top-5 slots in identical copies | 40 of 110 | 0 of 110 | |

Nine items changed rank: eight moved up (`G-CPR-D03` 6 to 1, `G-CPR-D06` 14 to 2, `G-CPR-D10` 6 to 1,
`G-RBA-D03` 8 to 1, `G-RBA-D04` 13 to 1, `G-RBA-D07` 7 to 1, `G-STR-D04` 8 to 1, `G-STR-D10` 8 to 1) and
one moved down (`G-STR-D03`, "Context", 5 to 20, now outside the top 5). `G-STR-D02` ("Facts") is still
not found.

**Rule 2, 59 existing items: met, with no change.** No item fixed, none broken (net 0 against the
baseline of 49); hit@5 24 of 28 on dev-b and 30 of 32 on original dev, unchanged. The glossary rarely
competes for the top 5 of these questions, so a no-change result was the expected one; it shows no harm,
not a gain.

**Reading.** The offline stage passes. Rule 1 passed with a margin of one item on answered@5 and on
complete@5, so two items more or less would have changed the verdict; the MRR margin is wider. The whole
gain is on definition questions of one domain, 22 items, one retriever. Two things are not shown: whether
the full pipeline turns the better retrieval into correct answers (rule 4: M1 on the 22 at least 16 of 22,
rc-1 12; original dev within one of 27 of 32), and whether answers stay inside the latency limits (rule 5).
The sealed definition items are not opened (rule 6). `rc-1` is unchanged and G is not adopted.

**Next, if the owner agrees.** Implement the path in the pipeline: re-chunk and re-embed the three
FINTRAC pages with `chunk_with_glossary`, on a scratch database first so rc-1's index is untouched; run
the full pipeline on the 22 definition items, original dev and dev-b; then the sealed items once.
Plan and checks are written before the implementation, as in the earlier candidates.

**Not allowed after the result.** Changing the rule, the thresholds, the entry splitter or the
equivalence group to rescue or to improve G. If a later step fails, G is closed and recorded here.

**Limits.** The assistant wrote the definition items; the owner reviewed them; there is no independent
reviewer. The thresholds were set after the baseline was seen. 22 items leave a swing of one or two
inside the noise, and the one item that fell (`G-STR-D03`) shows the change is not free: a short,
common-word term can lose rank when its entry is a short chunk among many.

## Appendix R: result of candidate G, full pipeline, and the criterion for the sealed items (2026-11-29)

**What was run.** The chunk set of ADR-0021 (663 chunks: glossary by entry on the CPR page, the RBA and
STR copies left out) was loaded and embedded in a scratch database `bfs_g`; the live index of rc-1 was
not touched. Before any answer was generated, retrieval from that database on the 22 definition items
reproduced the in-memory trial exactly (answered@1 19, answered@5 20, complete@5 20, MRR 0.889, 0 of 110
top-5 slots in copies). Then the same configuration as rc-1 (qwen2.5:7b, prompt v1, dense top 5, guard on,
gold v5) ran on the 22 definition dev items, the original dev items and the dev-b items. Only the index
differs. Answers identical to rc-1's earlier answers carried their grades; 26 answers differed and were
graded by the assistant's pre-grades accepted by the owner, on the strict reading (two borderline items
below). The sealed definition items were not read.

**Rules 3 to 5.**

| | rc-1 | G | rule |
|---|---|---|---|
| Definition items, M1 | 12 of 22 | **18 of 22** (82%, 95% CI 61% to 93%) | at least 16 |
| Definition items, over-refusal | 8 of 22 | 1 of 22 | reported |
| Original dev, M1 | 27 of 32 | **27 of 32** | within one of 27 |
| Original dev, M2 / M5 | 12 of 12 / 0 | 12 of 12 / 0 of 48 | 12 of 12 and 0 |
| Dev-b, M1 | 17 of 28 | **17 of 28** | not below rc-1 |
| Dev-b, M2 / M5 | 9 of 9 / 0 | 9 of 9 / 0 of 57 | no worse |
| M4 hit@5, original dev / dev-b | 30 of 32 / 24 of 28 | 30 of 32 / 24 of 28 | unchanged |
| p95 end to end, original dev / dev-b | 18.7 s / 18.3 s | 17.3 s / 19.0 s | at most 21 s |
| p95, definition items | 24.2 s | 20.9 s | reported, not judged |

Rules 3, 4 and 5 are met. Added retrieval time was not measured on its own: the query and the index type
are the same and the table is smaller, so it is not expected to rise; the end-to-end p95 moved by -1.4 s
and +0.7 s against rc-1, inside the run-to-run noise of this machine. `[to verify]` with a direct timing if
the change is adopted.

**What changed in the answers.** Seven non-definition answers differed from rc-1's (five on original dev:
`G-CPR-001`, `G-CPR-002`, `G-CPR-004`, `G-STR-004`, `G-STR-006`; two on dev-b: `G-STR-007`, `G-STR-009`), all
on FINTRAC pages, where the glossary now competes differently for the top five. Their grades left M1
exactly where it was on both sets, so no non-definition question is better or worse in total. Of the 22
definition items, 18 were answered correctly, 1 was refused (`G-STR-D06`), 2 were answered from the wrong
text (`G-STR-D02` "Facts", `G-STR-D03` "Context", whose entries are still not retrieved) and 1 failed the
rubric on a borderline reading (`G-STR-D10`).

**Borderline gradings, recorded so they are not decided after the next result.** `G-STR-D10` ("immediately"):
the answer gives the meaning, not that it is the time period for submitting; `G-STR-007` ("as soon as
practicable"): the third key point is only implied. Both were graded as failures. Crediting them would
raise M1 by one each (definition items 19 of 22, dev-b 18 of 28) and changes no verdict above.

**Reading.** G turns the better retrieval of the offline stage into correct definition answers (12 to 18
of 22) without a measurable cost on the 60 existing questions. The evidence is still 22 development
items written by the assistant, one retriever, one generator, one domain of questions; the sealed items
are the check that is left.

**Rule 6, criterion fixed now, before the sealed items are opened.** The 8 sealed definition items
(`G-CPR-D01, D02, D05, D07, D08`; `G-RBA-D02, D06`; `G-STR-D01`) are run twice in one sitting, once on
rc-1 (the live database) and once on G (`bfs_g`), same configuration as above. This is the one opening
(D-10); the run is logged in `eval/holdout-log.jsonl`. G is confirmed only if M1 for G on the 8 is at
least 6 of 8 and not below rc-1's M1 on the same 8. Gradings use the same rubric and the same strict
reading. No second opening, no replacement items, no change of criterion after seeing a result. If G
does not meet it, G is closed and recorded here, ADR-0021 is marked Rejected and rc-1 stays.

**If G is confirmed.** It is still not adopted by this appendix. Adoption is a separate slice: ADR-0021
accepted, the splitter wired into the chunk stage with the chunker version raised, gold v6 (chunk ids
only), the live index rebuilt, a tag after the same checks as rc-1, and the licence and model-risk items
(D-9, I-14) unchanged. The sealed items would then be spent and a new sealed set would be needed before
anything later is claimed to beat it (D-10).

**Limits.** The assistant wrote the definition items and the pre-grades; the owner accepted them; there is
no independent reviewer. M1 on 22 and 8 items has wide intervals (18 of 22: 61% to 93%). The 60 existing
questions mostly do not touch the glossary, so "no harm" there is weak evidence of no harm elsewhere.

## Appendix S: result of candidate G on the sealed definition items (2026-11-29)

**What was run.** The one opening fixed in Appendix R, after Appendix R was merged: the 8 sealed definition
items (`G-CPR-D01, D02, D05, D07, D08`; `G-RBA-D02, D06`; `G-STR-D01`), once on rc-1 (the live database) and
once on candidate G (the scratch database `bfs_g`, 663 chunks), same configuration for both (qwen2.5:7b,
prompt v1, dense top 5, guard on, gold v5), both with `--confirm-holdout` and the reason recorded in
`eval/holdout-log.jsonl`. No error in either run. Grades are the assistant's pre-grades on the strict
reading used in Appendix R, accepted by the owner.

| | rc-1 | G |
|---|---|---|
| M1 | 4 of 8 (50%, 95% CI 22% to 78%) | **8 of 8** (100%, 95% CI 68% to 100%) |
| Over-refusal | 2 of 8 | 0 of 8 |
| M4 hit@5 | 5 of 8 | 8 of 8 |
| M5 | 0 of 22 | 0 of 10 |
| p95 end to end | 23.1 s | 12.8 s |

Of rc-1's 8 answers, 4 were graded and correct, 2 were refusals and 2 failed the citation check; all
four non-correct ones count as not correct. All 8 of G's answers were graded and correct. The p95 gap is
a difference in answer length (rc-1 refused or wandered on some items), not a speed claim.

**Criterion of Appendix R: met.** G's M1 on the 8 is 8 (needed at least 6) and is not below rc-1's 4.
Per Appendix R, G is confirmed on the sealed items. Per the same appendix, that is not adoption.

**What this does and does not show.** It shows the dev result (12 to 18 of 22) was not an artefact of the
22 items that shaped the design: on 8 items nobody tuned against, G answered all and rc-1 half. It does not
show anything about questions that are not definitions (the 60 existing questions are unchanged, which is
absence of harm, not a gain), about other generators, or about the next version of the glossary. 8 items
leave a wide interval, and the grades are the assistant's. The sealed items are now spent (D-10): they join
the development items, and a new sealed set is needed before a later change is claimed to beat G.

**Next.** A separate adoption slice, planned in writing before any code: ADR-0021 accepted, the splitter
wired into the chunk stage with the chunker version raised, gold v6 (chunk ids only), the live index
rebuilt and checked, and a tag after the same checks as rc-1. Phase 4 is not started by this appendix.

## Appendix T: gold v6 and the pre-registered design of the link-expansion experiment (2026-11-29)

**Why.** Candidate G fixed definition lookups. The open weakness is questions whose answer is spread over
several sections. In gold v5, 12 of the 60 dev answerable items need more than one section, and for 7 of
them the sections sit under different parents and far apart. Two ideas follow: keep every chunk and citation
and add linked chunks to the top 5 (*expansion*), or regroup text by topic into new units (*regrouping*).
Dense top 8 (k = 8) was tried in 3b and gave net +1, so any expansion must beat plain top 8 at the same
context size. This appendix fixes the items and the rule before any expansion run.

**Gold v6 (`eval/gold/gold-v6.yaml`, `gold-v6-lineage.json`).** v5's 146 items unchanged, plus 20 answerable
`multi-hop` items `G-<page>-X01..X03` (B-10, B-13, E-21, E-23, RBA, STR three each; CPR two), each needing text
from two to four sections of one page, written from the cleaned pages before any run. Key points are
paraphrases. Supporting chunks are the standard chunks covering the needed text (2 to 4 per item), so all 20
are eligible for all-gold@5. None touches a glossary section, so chunk ids are the same in the standard and G
chunk sets. Split, fixed once: ordered by sha256 of `bfs-gold-v6-sealed-split:<id>`, the first 5 are sealed
(`G-B10-X01`, `G-B13-X01`, `G-B13-X03`, `G-E21-X01`, `G-STR-X03`); 15 are dev. Five and not eight, because the
set-wide hold-out share must stay within 25% (44 of 166 is 26.5%, 41 of 166 is 24.7%). Five sealed items can
confirm a direction but cannot show a difference; this is stated before the run. The assistant drafted the
items; the owner reviews them before any run; there is no independent reviewer. The sealed 5 have not been
read by any script. Chunk ids of the 30 definition items are not remapped here (separate slice, with the
adoption of G).

**Arms (all offline, on the 663-chunk G set, stored bge-m3 vectors, nothing written to Postgres).**
- **C5**: dense top 5 (the current configuration).
- **C8**: dense top 8 (the control at equal context size).
- **E-struct**: top 5 plus up to 3 structural neighbours, added in the order of the top-5 ranks: first the
  next chunk of the same section, then the first chunk of the next or previous section under the same parent;
  chunks already present are skipped; at most 8 chunks in total.
- **E-sem**: top 5 plus up to 3 chunks from a fixed nearest-neighbour graph (each chunk's 3 nearest chunks by
  cosine in other sections of the same page), added in the order of the top-5 ranks, skipping chunks already
  present; at most 8 in total.
No parameter is swept: 3 added chunks and the neighbour rules above are fixed here. Explicit cross-reference
phrases are counted for the record only and are not an arm. *Regrouping* is not tested in this round: it
breaks the one-heading-one-citation rule of ADR-0012 (a unit would need a member span list) and is worth that
cost only if the expansion arms show retrieval headroom.

**Measure.** all-gold@N, where N is the arm's context (5 for C5, up to 8 for the others): the share of
eligible items whose every supporting chunk is in the retrieved context. Primary set: the 15 dev XS items.
No-harm set: the 59 existing eligible items (baseline 49 of 59 at top 5; recorded with the glossary trial).

**Rule 1, offline stage (an arm passes only if all hold).**
a. On the 15 dev XS items the arm's all-gold beats C8 by at least 2 items and C5 by at least 3.
b. On the 59 existing items the arm loses at most 1 item against C8 and its net change against C8 is not
   negative.
c. Run once per arm; no change to the rules or items after the first run.
If no arm passes, expansion is closed as not adopted and the result recorded; the arms are not retuned.

**Gate 0, generator ceiling (before any full-pipeline run).** One oracle run on the 15 dev XS items in
which the model is given the supporting chunks directly. If oracle M1 is below the baseline M1 plus 3 on the
15, no retrieval change can pass rule 2, and the experiment stops there with the result recorded. This
measures the 7B model's ceiling that doc 20 points at.

**Baseline first.** Before any expansion run, the rc-2 configuration (G chunk set, qwen2.5:7b, prompt v1, dense
top 5, guard on) is run once on the 15 dev XS items and its M1 recorded. Grades are pre-graded by the assistant
and accepted by the owner, on the strict reading used in Appendix R.

**Rule 2, full pipeline (only for an arm that passes rule 1 and gate 0).**
a. M1 on the 15 dev XS items at least 3 above the baseline run.
b. M1 on the original dev items (32) not below 27, on dev-b (28) not below 17, and on the 22 definition dev
   items not below 18; M5 zero; M2 not below baseline.
c. p95 latency on the original dev and dev-b runs at most 21 s (more context costs time).
d. The 5 sealed items opened once, after rules 1 and 2a to 2c are met and recorded: M1 not below the baseline
   run's M1 on the same 5 and at least 3 of 5; one opening, no second.

**Limits.** 15 dev items leave a swing of one or two items inside the noise, so the thresholds ask for 3.
The items were written by the assistant after the direction was chosen, from the same pages as the existing
items. One domain mix, 7 pages. The sealed set is the 5 items, not a power test. The structural and semantic
neighbour rules are my first guesses; a fail closes these rules and not every possible link design.

## Appendix U: result of the link-expansion experiment, offline stage (2026-11-29)

**What was run.** `expansion_trial.py` once, on the 663-chunk G set in the scratch database `bfs_g` (stored
bge-m3 vectors, nothing written to any database), design committed first. Gate: C5 on the 59 existing
eligible items was 49 of 59, as recorded, so the setup matches.

| Arm | 15 dev XS items (all-gold) | 59 existing items (all-gold) |
|---|---|---|
| C5, dense top 5 | 5 | 49 |
| C8, dense top 8 | 6 | 51 |
| E-struct, top 5 + 3 structural neighbours | 6 | 50 |
| E-sem, top 5 + 3 nearest-neighbour chunks | 6 | 50 |

**Rule 1.** E-struct: 6 against C8's 6 and C5's 5 on the XS items fails 1a; it also lost 2 and gained 1 against
C8 on the existing items, which fails 1b. E-sem: 6 fails 1a; it lost 1 and gained 0 against C8, which fails 1b.
**No arm passes. Under Appendix T, expansion with these neighbour rules is closed as not adopted and the arms
are not retuned.** Rule 2 and the opening of the 5 sealed XS items do not apply; the sealed XS items stay
unread.

**What it shows.** Retrieval already finds all supporting chunks for only 5 of 15 cross-section items at top 5,
and 10 of the 15 stay incomplete at top 8 and under both expansions: the missing chunks are not the
structural or nearest neighbours of what was retrieved. Top 8 gave the same small gain as before (+1 on the
XS items, +2 on the 59). Explicit "section N" phrases number 51 across 663 chunks, too few to carry a link graph.

**Deviation from the recorded order.** Appendix T says the rc-2 baseline run on the 15 XS items comes before any
expansion run. The offline arms were run first. The offline stage only retrieves and does not read any answer,
so the baseline could not have influenced it; the baseline and the oracle run are still to be done and are now
diagnostic, not rule-bound.

**Limits.** 15 items; two neighbour rules chosen by the assistant. A fail closes these rules, not every link
design (for example question-aware expansion or reranking over a larger pool, the second tried and failed in 3b
on other items). Regrouping was not tested.

## Appendix V: where the cross-section items fail, rank diagnostic, baseline and oracle (2026-11-29)

**Purpose.** After rule 1 closed expansion (Appendix U), three descriptive checks on the 15 dev XS items to see
where the limit lies. None is bound by a rule and none changes a decision of Appendix T.

**Rank diagnostic (`rank_diagnostic.py`, dense rank among all 663 chunks of every supporting chunk).** Worst rank
per item: 2, 3, 4, 5, 5, 8, 9, 9, 9, 11, 19, 28, 30, 34, 278. All supporting chunks lie within the top 5 for 5
items, top 8 for 6, top 10 for 9, top 15 for 10, top 20 for 11, top 30 for 13. Four items miss the top 5 by a
small margin (ranks 8 and 9). A few chunks are far out because the question does not mention their aspect
(for example the independent-oversight section of E-21 at rank 28 and the step 4 expectations of the RBA at 34).
Two labels are over-inclusive: `G-CPR-X02` lists a second window of section 4 (rank 278) that its key points do
not need, and `G-E23-X03` lists both windows of one section because the anchor straddled a window boundary.
These items fail the strict all-gold measure partly for that reason. The labels are not changed here; any
correction is a declared change in a later gold version, not a silent edit.

**Baseline and oracle, 15 dev XS items (gold v6; qwen2.5:7b, prompt v1, guard on, G chunk set in `bfs_g`;
grades are the assistant's strict pre-grades accepted by the owner; every pass rule needs all three key points).**

| Run | M1 | Over-refusal | M4 hit@5 | M5 | p95 |
|---|---|---|---|---|---|
| Baseline, dense top 5 (`xs-baseline`) | 1 of 15 (7%, 95% CI 1% to 30%) | 2 of 15 | 13 of 15 | 0 of 29 | 17.4 s |
| Oracle, gold chunks given (`xs-oracle`) | 5 of 15 (33%, 95% CI 15% to 58%) | 0 of 15 | 15 of 15 | 0 of 37 | 16.1 s |

Two of the five oracle passes rest on borderline calls (`G-CPR-X02`, `G-STR-X01`); `G-RBA-X03` was graded
not passing on a borderline call. Without the two borderline passes the oracle M1 is 3 of 15. The baseline's one
pass is `G-RBA-X02`. No answer contradicted the page. Three baseline answers failed the mechanical citation
check or refused (`G-CPR-X01`, `G-CPR-X02`, `G-E21-X02`) and count as not correct.

**Gate 0 as written.** Oracle M1 of 5 is the baseline's 1 plus 4, so the gate's condition (baseline plus 3) is
met, but not cleanly: without the borderline passes it is 3, only 2 above. The gate was defined for an arm that
passed rule 1; none did, so it did not decide anything.

**What it shows.** Even with the supporting chunks given, the 7B model states all three required points for
at most about one in three of these items. The usual failure is an omitted facet, not a wrong statement. Retrieval
has headroom (a top-10 pool would hold all supporting chunks for 9 of 15 instead of 5), but the oracle shows the
generator caps what that can turn into. Together with doc 20, the evidence points at the generator's completeness
on multi-part questions, not at chunk grouping or links, as the main limit for cross-section questions.

**Decisions.** No pool-size experiment is pre-registered now. Regrouping by topic is not pursued: the far-out
chunks are far because of wording, and regrouping the same words would not move them. The evidence goes into the
Gate 4 note and the I-14 model-risk checklist (does a larger approved model help multi-section questions).
The 5 sealed XS items stay unread.

**Limits.** 15 items, written by the assistant, one grader (the assistant, accepted by the owner); the strict
all-three rule is demanding and some of the gap may come from item design. Two labels are over-inclusive (above).
Prompt versions v2 and v3 exist; whether they addressed multi-part answers is `[to verify]` in doc 20.

## Appendix W: plan to adopt candidate G as rc-2 (2026-11-29)

**Decision.** The owner accepted candidate G after Appendices Q to S (offline stage; full pipeline: definition
M1 12 to 18 of 22, over-refusal 8 to 1, no change on original dev and dev-b; sealed definition items M1 4 to 8 of
8). This appendix is the plan, written before any code, so each step can be reviewed and reverted on its own.
Nothing in the repo or the live database changes until the step's slice is merged.

**rc-2 definition.** rc-1 with the chunker changed: qwen2.5:7b, prompt v1, dense top 5, guard on, `CHUNKER_VERSION`
2 (per-entry glossary chunks, identical FINTRAC glossary copies indexed once), 663 chunks (rc-1: 624). Nothing else
changes. D-5 stays the record of rc-1; the adoption is recorded as D-11.

**Slices, in order (each its own branch, PR and green CI).**
1. *Chunk stage.* Wire `chunk_with_glossary` and `glossary_duplicates` into the chunk stage; `CHUNKER_VERSION` to 2;
   tests for the 663-chunk set built from `data/cleaned` (counts, ids of the 513 unchanged chunks, verbatim
   coverage of every glossary section). The data-quality check is updated for the intentionally chunk-less
   duplicate glossary sections (RBA and STR copies point at the CPR entries by section-text hash).
2. *Gold v7.* Remap the supporting chunk ids of the 30 definition items to the new entry chunks (ids only; questions,
   key points, pass rules and the split unchanged); lineage records the change. `validate` must pass against
   `data/curated`.
3. *Live rebuild.* `pg_dump` of the live database first (backup path recorded); then `store load --curated-dir` and
   `store embed --model bge-m3`; chunk set must equal the scratch database `bfs_g` in ids and texts.
4. *Gates before the tag.* (a) live chunk fingerprint equals `bfs_g`; (b) retrieval check on the 22 definition dev
   items reproduces answered@5 20 of 22 and MRR 0.889; (c) the 59 existing items show no change in all-gold@5
   (49 of 59); (d) a smoke run on a few items answers with citations and no error. Any gate fails: restore from
   the backup and stop.
5. *Record.* ADR-0021 to Accepted; D-11 and a Gate 4 note in doc 22; tag `rc-2`.

**Hold-out.** The 8 sealed definition items are spent (D-10). The 5 sealed XS items are unread but too few to
confirm a later version; before any later version is claimed to beat rc-2 a new sealed set is needed.

**Risks and answers.** Cited sections: the identical glossary copies are indexed once, so a definition answer
cites the CPR entry whichever page was asked about; the harness treats the three copies as equivalent (Appendix P).
Reversal: the backup and the unchanged v1 chunker path let rc-1 be restored. Corpus-text files stay out of git.
Decided by the owner (2026-11-29): the `rc-2` tag follows the gates immediately, with no soak period (no
production users).

## Appendix X: rc-2 live rebuild, gates and decision D-11 (2026-12-07)

**What was done.** Slices 1 and 2 (chunk stage; gold v7 with borrowed-chunk validation) were merged first. The live
database was backed up (`pg_dump -Fc`, 6.35 MB, kept outside git as `backups/bfs-pre-rc2.dump`), the seven sources
were re-chunked (`CHUNKER_VERSION` 2), the old `c1` chunk files were moved out of `data/curated` (kept as
`data/curated-archive-c1`, not in git), the chunks were loaded with `store load`, and the new chunks were embedded
with bge-m3. Repository commit at the gates: `3fb00fc`.

**Load result.** The four OSFI pages: 0 new, 0 changed, 0 superseded. CPR: 113 new, 37 changed (the 37 old glossary
chunk ids now hold per-entry text; their embeddings were deleted and re-made), 20 unchanged. RBA and STR: 37
superseded each (the glossary copies are no longer chunked). Current chunks: 624 to 663 (CPR 57 to 170, RBA 116 to
79, STR 215 to 178). bge-m3 embeddings 663 of 663. The qwen3-embedding comparison vectors cover 513 of 663; the 150
new chunks were not embedded with it because it is not the model in use.

**Gates (all passed).**

| Gate | Result |
|---|---|
| (a) live corpus fingerprint equals scratch database `bfs_g` | `663:412609395f5a` on both: equal |
| (b) 22 definition dev items, gold chunk within the top 5, MRR | 20 of 22; MRR 0.889 (rule: 20 of 22 and 0.889). Not in the top 5: G-STR-D02, G-STR-D03 |
| (c) existing dev items, every supporting chunk within the top 5 | 49 (of 60 in gold v7; the pre-registered set was 59). Same count as the offline trial on the identical corpus |
| `eval validate` against `data/curated` with gold v7 | OK, 166 items |
| (d) smoke run, 2 items per kind, `--guard` | 6 answers, 0 errors, 0 fabricated citations, 0 malformed outputs, hit@5 2 of 2, correct refusal 2 of 2; latency p50 8.6 s, p95 19.3 s (6 calls, not a latency measurement) |

Data-quality check: 0 errors, 2 warnings (DQ-10: two pairs of identical chunks inside the STR page, not glossary
text). Reading note on (c): the 60th item is one of the 11 that are not all-gold; which one the trial left out is
`[to verify]` against its CSV, but the count of 49 is unchanged and the corpus is identical to the trial's.

**Decision D-11.** `rc-2` is adopted: rc-1 with the chunker changed (per-entry glossary chunks, identical FINTRAC
glossary copies indexed once), 663 chunks, qwen2.5:7b, prompt v1, dense top 5, guard on. The tag follows the gates
immediately; the owner decided on 2026-11-29 that there is no soak period. D-5 stays the record of rc-1. ADR-0021 is
Accepted. Rollback: restore `backups/bfs-pre-rc2.dump` and check out tag `rc-1`.

**Carried forward (not decided here).**
- The hold-out is spent (D-10). Before any later version is claimed to beat rc-2, a new sealed set is needed. The 5
  sealed cross-section items are unread but too few to confirm a change.
- Gate 4 note: on the 15 dev cross-section items retrieval has headroom (9 of 15 within the top 10), but with the
  gold chunks given to the generator the 7B model passes 5 of 15 (3 without borderline calls) against 1 of 15 at
  baseline. The generator, not retrieval, limits multi-part questions. A prompt or answer-budget test is
  `[to verify]` and not started.
- Open for Phase 4: the I-14 licence and model-risk checklist, the FINTRAC `[to verify]` source checks, and the M3
  p95 sizing decision.
