# Gate 4: Phase 3 review and licence and model-risk review (I-14)

Written 2026-12-07 after `rc-2` was tagged. Status: **Draft for owner review.** This is a project review by the
owner and the assistant. It is not legal advice and not an approval to deploy. Items I could not confirm are marked
`[to verify]`.

## 1. What is being reviewed

`rc-2`: qwen2.5:7b (via Ollama), prompt v1, dense top 5 on bge-m3 vectors, output guard on, 663 chunks of seven
public Canadian regulatory pages (OSFI E-23, B-10, B-13, E-21; FINTRAC STR, CPR, RBA). It differs from `rc-1` only
in the chunker (per-entry glossary chunks, identical glossary copies indexed once). Record: doc 22, Appendices W
and X; ADR-0021 (Accepted); decision D-11.

## 2. Evidence

| Measure | rc-1 | rc-2 | Where |
|---|---|---|---|
| Definition items, M1 (22 dev) | 12 of 22 | 18 of 22 | doc 22, Appendices Q to S |
| Definition items, over-refusal | 8 | 1 | doc 22 |
| Sealed definition items (8), M1 | 4 of 8 | 8 of 8 | doc 22, Appendix S (spent, D-10) |
| Definition retrieval, gold chunk in top 5 | not comparable | 20 of 22, MRR 0.889 | doc 22, Appendix X |
| Existing dev items, every supporting chunk in the top 5 | 49 | 49 | doc 22, Appendix X |
| Cross-section items (15 dev), M1 | 1 of 15 | not re-run on rc-2 | doc 22, Appendices U and V |
| Same items, gold chunks handed to the 7B model | n/a | 5 of 15 (3 without borderline calls) | doc 22, Appendix V |

Reading: rc-2 fixes the definition failures. The remaining weakness is multi-part questions, and the evidence says
the 7B generator, not retrieval, is the limit (retrieval has all supporting chunks within the top 10 for 9 of 15).

## 3. Known limits carried into Phase 4

- Cross-section (multi-part) questions are mostly wrong. A prompt or answer-budget test is `[to verify]` and not started.
- The hold-out set is spent (D-10, I-12). No later version may be claimed better than rc-2 until a new sealed set exists.
- Faithfulness (M6) 74.2% against a 90% target, labels not independently reviewed (I-9, I-10, I-4).
- The guard catches verbatim prompt leaks only (I-11). The API has no authentication, TLS or rate limit (I-7).
- Latency: p95 21.6 s on the laptop at baseline (I-8) against the M3 target of 10 s. The rc-2 smoke run (6 calls) gave
  p95 19.3 s; that is not a latency measurement. The target needs an owner decision (section 6).

## 4. I-14 licence review

Checked on 2026-12-07 against the pages named in section 7.

| Item | Licence or terms found | Status |
|---|---|---|
| qwen2.5:7b (generator in rc-2) | Apache 2.0 (model card and Qwen team announcement) | Confirmed for the Hugging Face release. The Ollama packaging's licence file `[to verify]` |
| bge-m3 (embeddings in rc-2) | MIT (model card) | Confirmed |
| qwen2.5:3b | Qwen Research licence, not Apache 2.0 (Qwen team announcement; the 3B and 72B sizes are the exceptions) | Experiment only. Not deployable on this licence without review |
| qwen3-embedding:0.6b, the 14B model from the bake-off, other D-9 models | Not checked | `[to verify]` before any use beyond experiments |
| Software dependencies (Python packages, Postgres, pgvector, Ollama) | Not reviewed | `[to verify]`: run a licence report on the lock file and check the Ollama and Postgres licences |
| OSFI web content | Terms and conditions: reproduction "in whole or in part, in any format" allowed for non-commercial purposes without further permission, if you check accuracy, give the full title and author where available, and say the copy is of the version at the original URL. **Commercial redistribution needs prior written permission** from OSFI (information@osfi-bsif.gc.ca). The page does not mention the Open Government Licence | Finding F1 |
| FINTRAC web content | Same structure and conditions; commercial redistribution needs prior written permission (information@fintrac-canafe.gc.ca). Third-party material and official symbols are excluded | Finding F1 |

### Findings

**F1: source content reuse.** Both regulators allow non-commercial reproduction with conditions and require written
permission for commercial redistribution. This project is a personal, non-commercial build, and the corpus text is
not committed to the public repository (data folders are ignored; DQ checks cover this). A bank deploying the
system would show regulator text to staff in answers, which may count as commercial use `[to verify with the bank's
Legal and Compliance]`. Action before any deployment: ask Legal whether internal use needs the written permission,
or request it from both regulators. Until then the system must stay a personal prototype.

**F2: the attribution conditions.** Answers already carry citations with page title, URL and retrieval date (the API
returns `page_title`, `final_url` and `retrieved_at` per cited chunk). Whether the interface also states that the
excerpt is a copy of the version at the original URL, and names the regulator as author, is `[to verify]`.

**F3: model choice.** rc-2 uses only models whose licences were confirmed above. The 3B model must not be used
outside experiments. Model weights come through Ollama; whether the weights are checked against a published hash is
`[to verify]`.

## 5. I-14 model-risk checklist

Framed on the expectations of OSFI E-23 (model risk management) and B-10 (third-party risk), which are in the corpus.
Status is the project's own reading, not a regulator's.

| Area | What is in place | Gap |
|---|---|---|
| Inventory and purpose | This document and doc 01 name the model, purpose and scope (retrieval-augmented answers over seven public pages) | A formal model-inventory entry in the bank's own register |
| Risk rating | None | The owner rates materiality and use: decision support only, public data, no customer impact assumed. Needs the bank's criteria |
| Data | Public sources only; no customer or personal data (doc 05) | Source reuse permission (F1) |
| Development and change control | Versioned gold set, pre-registered rules, tagged releases `rc-1` and `rc-2`, rollback by backup and tag, CI on every change | None for the prototype |
| Validation | Owner-labelled gold set; hold-out run once; sealed set spent (D-10) | No independent validation (R-17, I-4); new sealed set needed |
| Performance and monitoring | Offline metrics M1 to M8 on a fixed set | No production monitoring, drift check or user-feedback loop |
| Explainability | Every answer cites chunk ids with section, title, URL and retrieval date; uncited answers are withheld by the guard | Citation correctness is checked by the owner on samples only |
| Human oversight | Design intent: answers support a person who checks the source | A visible "check the source" notice and a rule that no decision rests on an answer alone `[to verify]` in the interface |
| Security and privacy | Local only; loopback database; prompt-injection handling (cleaner, DQ-16, guard) | I-7 authentication, TLS and rate limit; paraphrased leaks (I-11) |
| Third-party and open-weight models | Licences confirmed for the two models in use | Vendor-style due diligence on the model providers (provenance, training data, update policy) as B-10 would expect |
| Fallback | Guard withholds uncited answers; the corpus and the model can be rolled back | A defined behaviour when the model or database is down |

## 6. Decisions for the owner (proposed, not taken)

- **D-12: licence position.** Proposed: rc-2 stays a personal, non-commercial prototype. No deployment in a bank until
  F1 is cleared by Legal or by written permission, and F2 is checked in the interface.
- **D-13: M3 latency target.** Options: (a) keep 10 s and plan a smaller model or a GPU server for deployment; (b)
  state that the laptop prototype is not a service-level system and set the target when the hardware is chosen.
  The measured figure to plan from is about 20 s p95 on this laptop.
- **D-14: new sealed set.** Proposed: record as an open follow-up with an owner. Build it before the next change to
  the model, prompt or retrieval, not now.

## 7. Sources checked on 2026-12-07

- OSFI, Terms and conditions: https://www.osfi-bsif.gc.ca/en/terms-conditions
- FINTRAC, Terms and conditions (section 6, ownership and usage): https://fintrac-canafe.canada.ca/help-aide/no-av-eng
- Qwen team, Qwen2.5 announcement (licence by size): https://www.alibabacloud.com/blog/qwen2-5-a-party-of-foundation-models_601782
- Qwen2.5-7B-Instruct model card, `license: apache-2.0`: https://www.huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/main/README.md?code=true
- Qwen2.5-3B-Instruct, licence `qwen-research`: https://huggingface.co/Qwen/Qwen2.5-3B-Instruct/commits/main/LICENSE
- BAAI bge-m3 model card, `license: mit`: https://huggingface.co/BAAI/bge-m3/blob/main/README.md?code=true
