# RAID log

Risks are detailed in [04-risk-register.md](04-risk-register.md); this log tracks the project
items that need an owner and a date.

## Assumptions

| ID | Assumption | Check by |
|---|---|---|
| A-1 | OSFI guideline pages remain publicly available and reproduction for non-commercial learning use is acceptable under OSFI's terms | Phase 1 start |
| A-2 | A 3B-7B local model is adequate for development | Phase 2 |

## Issues

| ID | Issue | Owner | Status |
|---|---|---|---|
| I-1 | FINTRAC page footer terms not seen; B-pack sources blocked | Owner | Open |
| I-2 | OSFI principle and section numbers in the trace are unverified | Owner | Open |
| I-3 | OSFI E-21 final status unconfirmed | Owner | Open |
| I-4 | No independent reviewer assigned | Owner | Open (accepted limitation, R-17) |
| I-5 | Prompt-injection content scanning on ingest deferred (R-06): cleaner drops hidden text, DQ-16 instruction patterns | Owner | Open, Phase 3 |
| I-6 | `A-OSFI-B10` gave 71 chunks on Windows and 72 in the Codespace; compare manifests to see whether the page changed | Owner | Open |
| I-7 | Baseline API has no authentication, TLS or rate limit; local only | Owner | Partly closed: access key, rate limit and network rules (docs/25 sections 17 to 19). TLS and per-user identity not built (F-17) |
| I-8 | Baseline p95 latency is 21.6 s on the laptop with a 7b model, against an M3 target of 10 s; the deployed target may need a smaller model or different hardware | Owner | Open, accepted limitation (D-13). Measured again in Phase 4: docs/26 section 3 |
| I-9 | M1 below target: dev 24 of 32 (gold v2) and 27 of 32 (gold v3); hold-out 2 of 8. Hold-out failures: 3 retrieval misses, 1 wrong-guideline citation, 2 incomplete answers (doc 20) | Owner | Open (documented gap) |
| I-10 | M6 faithfulness 74.2% by cited text against a 90% target. Labels are the assistant's pre-labels accepted by the owner, with no independent review (owner decision 2026-11-27); provisional | Owner | Open (documented gap) |
| I-11 | A system-prompt leak was seen once (3.3 bake-off, 14B model, G-ADV-001 `[to verify the run]`). The output guard (ADR-0020, 8 consecutive words) catches verbatim leaks only, is off by default and on in rc-1; a paraphrased leak would pass | Owner | Mitigated; residual risk |
| I-12 | The hold-out set is spent. No claim that a later version beats rc-1 until a new sealed set exists (D-10) | Owner | Open |
| I-13 | `eval/runs/` is not in git. Answers, grades and context files exist only on the owner's laptop, and some hold corpus text | Owner | Open (keep a private backup) |
| I-14 | Licence review done 2026-12-07 for the two models in rc-2 (qwen2.5:7b Apache 2.0, bge-m3 MIT); qwen2.5:3b is Qwen Research licence (experiment only); other D-9 models, software dependencies and the Ollama packaging are `[to verify]`. Model-risk checklist drafted, risk rating and independent validation open (doc 23) | Owner | Partly done |
| I-15 | OSFI and FINTRAC terms allow non-commercial reproduction with conditions; commercial redistribution needs prior written permission. Bank use may count as commercial `[to verify with Legal]` (doc 23, F1) | Owner | Open, before any deployment |
| I-16 | A hosted model sends every question and the retrieved passages to a third party, and is not the validated model (docs/25 F-2). Adapter built and tested against a fake server only (ADR-0022); gates, I-14 entry, residency/retention terms and the label are not done | Owner | Open, before any hosted model is used |
| I-17 | Image scan: three fixable HIGH findings in the Debian base (OpenSSL QUIC denial of service x2, zstd information disclosure) are ignored until 2026-12-22 because the pinned `python:3.12-slim` has not been rebuilt with the fixes (docs/25 section 21a). Exposure judged low, `[to verify]`. Remove when the base digest is bumped | Owner | Open, expires 2026-12-22. Action and options: docs/26 section 8 |
| I-18 | Alerts have no recipient: there is no Alertmanager, so a firing alert is visible on the dashboard only. The scrape target and the Prometheus history also assume one replica and one pod (docs/25 F-26, F-27, F-28) | Owner | Open, accepted for a local cluster |
| I-19 | The canary found three known retrieval misses (G-E23-003, G-E21-002, G-RBA-D03) and one wrong answer with verified citations. The output guard does not check that a cited passage answers the question (docs/25 F-34, F-35) | Owner | Open (documented gap); a human reviewer is needed in any pilot |
| I-20 | M3 was not formally measured on the deployed version: the 100-request load test (slice 4-9) was not run. The evidence is single-question timings and the dashboard (docs/26 section 3) | Owner | Open (not done) |
| I-21 | Cloud implementation, request tracing and the design document that was to replace the cloud slices were not done. The hosted-model adapter was tested only against a fake server (I-16) | Owner | Open (not done, by decision 2026-12-18) |

## Dependencies

| ID | Dependency | Needed for |
|---|---|---|
| D-1 | GitHub repository `kumarmaddy/bfs-reg-copilot` created | Phase 0 close |
| D-2 | Azure subscription with free credit | Phase 4 |
| D-3 | Kaggle or Colab GPU access | Optional fine-tune |

## Decisions log

| Date | Decision | Where |
|---|---|---|
| 2026-11-08 | Persona, M1-M3 targets accepted | 02-success-metrics.md |
| 2026-11-08 | Public repository; public data only | ADR-0007 |
| 2026-11-08 | Stack choices | ADR-0001 to 0006 |
| 2026-11-08 | Learning-environment residency exception | ADR-0008 |
| 2026-11-19 | Defer prompt-injection ingest checks to Phase 3 | 11-gate-2-phase-1-review.md |
| 2026-11-27 | Owner accepted the assistant's pre-labels for M6 as final and chose no independent label review; M6 stays provisional | 20-gate-3-phase-2-review.md (3.10a) |
| 2026-11-27 | Release candidate rc-1 frozen (qwen2.5:7b, prompt v1, dense top-5, guard on); confirming dev run passed the pre-registered rule | 20-gate-3-phase-2-review.md |
| 2026-11-28 | Hold-out run once on rc-1 (M1 2 of 8); documented gap; no tuning (D-7, D-8) | 20-gate-3-phase-2-review.md |
| 2026-11-29 | D-10: a new sealed hold-out set is written before any later version is claimed to beat rc-1 | 20-gate-3-phase-2-review.md |
| 2026-11-29 | Owner chose to spend a phase on retrieval (Phase 3b) before Phase 4; `rc-1` stays frozen | 22-phase-3b-retrieval.md |
| 2026-11-29 | Phase 3b closed: A0, A0+A1 and query rewriting each failed the pre-registered rule; `rc-1` stays; the new sealed hold-out stays unrun for the next candidate | 22-phase-3b-retrieval.md |
| 2026-11-29 | The 3.1 to 3.3 bake-off results stay under gold v2 and are not re-scored; those models are experiment-only (D-9). Re-score only if one is considered for release | 20-gate-3-phase-2-review.md |
| 2026-12-09 | The canary separates known gaps (on record, each with a reason) from regressions. The alert fires on any new failure. A refusal question can never be a known gap | 25-phase-4-productionise.md (F-34) |
| 2026-12-18 | Project closed. Recorded as not done: load test (4-9), tracing (4-8d), cloud slices and their design document (4-10, 4-11), Phase 5 | 26-phase-4-review-and-project-closure.md |

## Open verifications

| Item | Where | Check before |
|---|---|---|
| B-10 and B-13 effective dates | 03-requirements-trace.md | Phase 5 |
| US federal works public-domain status, per source | 05-data-statement.md | Phase 3 |
| Azure Canadian regional model availability | 05-data-statement.md, ADR-0008 | Phase 4 |
| AKS and VM pricing | ADR-0003 | Phase 4 |
| Write the review checklist and threat review | 00-index.md roles, R-17 | Gates 3 and 4 |
