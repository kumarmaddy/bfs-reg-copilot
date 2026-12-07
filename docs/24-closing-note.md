# Closing note and handover

Written 2026-12-07 after `rc-2` was tagged. Status: **Final draft.** The decisions in section 5 were taken by the owner
on 2026-12-07, accepting the assistant's recommendations (doc 23 for D-12 to D-14; D-15 is new here).

## 1. What shipped

A governed retrieval-augmented question-answering prototype over seven public Canadian regulatory pages (OSFI E-23,
B-10, B-13, E-21; FINTRAC STR, CPR, RBA). Every answer must cite stored chunks; uncited answers are withheld.

| Part | State |
|---|---|
| Release | `rc-2` (tag on the merge commit that holds the Appendix X record). `rc-1` is kept and never moved |
| Corpus | 663 chunks, `CHUNKER_VERSION` 2, fetched 2026-11-19, all embedded with bge-m3 |
| Generator and retrieval | qwen2.5:7b via Ollama, prompt v1, dense top 5, output guard on |
| Evidence | Gold v7: 166 items (dev, a spent hold-out, cross-section set); harness M1 to M8; pre-registered rules; results in docs 20 and 22 |
| Controls | Branch protection (PR and green CI), pip-audit and tests in CI, source register, data-quality checks, ADRs 0017 to 0021 |
| Review | Gate 4 note and the licence and model-risk review in doc 23 |

Local checks on 2026-12-07: ruff and format clean, mypy clean (73 files), 492 tests passed and 28 skipped (database
tests need `BFS_TEST_DATABASE_URL`), pip-audit clean.

## 2. Results in one paragraph

rc-2 fixed the definition failures (M1 12 to 18 of 22 on dev, over-refusal 8 to 1, sealed definition items 4 to 8 of
8) without changing the 49 existing dev items that already retrieve all their supporting chunks. Cross-section
(multi-part) questions remain weak: 1 of 15 at baseline, and 5 of 15 even when the 7B model is handed the right
chunks, so the generator is the limit, not retrieval. Details and numbers: doc 22 Appendices Q to X and doc 23.

## 3. What was not done, and why

| Not done | Why | Where it is tracked |
|---|---|---|
| Independent validation | One owner; no second reviewer (accepted limitation) | R-17, I-4, I-10 |
| A new sealed test set | The hold-out is spent; a new set is only needed before the next change | D-10, I-12, D-14 |
| Better answers to multi-part questions | Needs a prompt or larger-model test; outside this project's scope | doc 22 Appendix V, doc 23 |
| Authentication, TLS and rate limit on the API | Prototype runs on loopback only | I-7 |
| Latency target (M3 10 s) | About 20 s p95 on the laptop with a 7B model | I-8, D-13 |
| Licence clearance for bank use | Regulator terms need written permission for commercial redistribution | I-15, D-12 |
| Licence review of other models, dependencies, Ollama packaging | Only the two models in rc-2 were checked | I-14 |
| Re-fetch of sources | Snapshot is from 2026-11-19 | section 4 |

## 4. Corpus currency (checked 2026-12-07)

Compared with the stored copies of the live pages (cached copies from the fetch tool, not live reads):

- **A-OSFI-B10: possibly stale.** The page now shows a modified date of 2026-11-19 against your stored 2024-02-20, and
  lists a targeted amendment for consumer-driven banking and consequential amendments with foreign branches. The text
  you hold may predate them. This may also explain I-6 (71 chunks on Windows, 72 in the Codespace) `[to verify]`.
- B-13, E-21, E-23: visible dates match. Their metadata shows 2026-10-15, probably a site-wide change `[to verify]`.
- FINTRAC CPR: date matches, but the page mentions changes effective 2025-03-02 and 2025-10-01 without saying whether
  the text reflects them. STR: date matches; the STR form is being changed. RBA: date matches. For RBA and STR the
  review read only the first part of the page.

Rule for the next owner: re-fetch before any further use, re-run the data-quality check, re-chunk, reload, re-embed,
and re-run the gates in doc 22 Appendix X. A corpus change is a new release candidate, not an edit to rc-2.

## 5. Decisions for the owner

| ID | Decision | Proposed | Owner decision |
|---|---|---|---|
| D-12 | Licence position | rc-2 stays a personal, non-commercial prototype until Legal clears reuse (I-15) and the attribution wording is checked in the interface | **Accepted** 2026-12-07 |
| D-13 | M3 latency target | The laptop prototype is not a service-level system. The 10 s target stays on record as unmet (I-8) and is set again when deployment hardware or a smaller model is chosen; sizing now would be guesswork | **Accepted** 2026-12-07 |
| D-14 | New sealed test set | Open follow-up; build it before the next change to model, prompt or retrieval | **Accepted** 2026-12-07 |
| D-15 | Repository visibility | Keep the repository public for now. It holds no corpus text; the 505 gold key points are short statements (median 13 words, longest 39, checked on gold v7), and the regulators allow non-commercial reproduction with attribution. Make it private if a review finds long verbatim passages, or when work moves toward bank deployment (I-15) | **Accepted** 2026-12-07 |

## 6. How to run, check and roll back

Environment notes (Windows):
- Smart App Control blocks the unsigned `uv`-built venv launcher. The working setup is a venv made with the python.org
  Python 3.12 at `C:\Users\kumarmaddy\dev\.venv-bfs`, selected with the user environment variable
  `UV_PROJECT_ENVIRONMENT`. The pre-commit hook was reinstalled so it points at that venv. If the repo is cloned
  elsewhere, repeat that setup (`py -3.12 -m venv`, `uv sync --python <that venv's python>`, `pre-commit install`).
- Services: `docker start bfs-db` (Postgres on 127.0.0.1:5433), Ollama with `bge-m3` and `qwen2.5:7b`.

Check the live store: `uv run python -m bfs_reg_copilot.store status` must show 663 current chunks and bge-m3 663/663.
Check retrieval: run `gate_live.py` (definition items 20 of 22, MRR 0.889; 49 existing items all-gold) and
`eval validate`. Corpus fingerprint at release: `663:412609395f5a`.

Roll back to rc-1: restore `backups/bfs-pre-rc2.dump` (kept outside git, 6.35 MB) and check out tag `rc-1`.
Files kept outside git on the owner's laptop: `backups/`, `data/curated-archive-c1/` (old chunk files), `eval/runs/`
(I-13), and the corpus text folders. Keep a private copy; none of them may be committed.

## 7. Handover checklist

- [x] Doc 23 and this note read; D-12 to D-15 accepted (2026-12-07)
- [ ] Private backup of `backups/`, `data/` and `eval/runs/` made
- [ ] I-15 raised with the bank's Legal and Compliance before any use beyond a personal prototype
- [ ] Source re-fetch scheduled (section 4), starting with B-10
- [ ] Open RAID items I-4 to I-15 reviewed and each given an owner and a date, or accepted
- [ ] Spot-check the longest gold key points (for example G-CPR-D10, G-E21-X01, G-B10-011) for near-verbatim text,
      and add a README line naming the regulators and sources, saying it is unofficial and not legal advice (D-15)
