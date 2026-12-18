# Phase 4 review and project closure

Written 2026-12-18. Status: **Draft, for the owner to accept.** This is the Gate 5 note for Phase 4 and the
closing record of the project. It is written for the owner's own record: plain language, what is true, what is
not done. Numbers come from the measurements in docs/25 and from the live runs of 2026-12-09. Anything not
measured is marked `[to verify]`.

## 1. Decision and status

On 2026-12-18 the owner closed the project. Phases 0 to 3 are complete (`rc-2`). Phase 4 was run on a local
Kubernetes cluster (kind) and closed **partly done**. Phase 5 (the shadow pilot) was not started. Section 5 lists
everything that is not done, so nothing is claimed by silence.

## 2. What was planned and what happened

| Slice | Plan | Outcome | Evidence |
|---|---|---|---|
| 4-1 | Container image | Done | docs/25 sections 4, 13 |
| 4-2 | Web page, `/status`, `/metrics` | Done | docs/25 section 12 |
| 4-3 | Helm chart and kind | Done (Helm runs in a container because of Smart App Control) | section 13a |
| 4-4 | Corpus into the cluster database | Done: fingerprint `663:412609395f5a` matched, data survived a database pod restart | section 16 |
| 4-5 | Access key, rate limit, network rules | Done (a bot's fix to the key check had to be replaced, F-19) | sections 17 to 19a |
| 4-6 | Hosted-model adapter | Built and tested against a fake server only | section 20 |
| 4-7 | Build, scan and record the image in CI | Done, with a time-boxed exception (I-17) | sections 21 to 21b |
| 4-8 | Metrics, dashboard, alerts, canary | Done as 4-8a, 4-8a2, 4-8b and 4-8c; tracing (4-8d) not done | sections 22 to 24 |
| 4-9 | Load test, 100 requests | **Not run** | section 5 below |
| 4-10, 4-11 | Terraform and AKS | **Not built**, by the scope decision in section 14 | section 14 |
| 4-12 | This review | This document | |

## 3. Exit criteria and measured numbers

Exit criteria from docs/25 section 1: M3 p95 under 10 s on the deployed version, teardown tested, cost within
budget.

| Criterion | Result |
|---|---|
| M3, p95 under 10 s | **Not met, and not formally measured.** The 100-request test was not run. The evidence below says the target would fail on this laptop |
| Teardown tested | The command is written (`kind delete cluster --name bfs`, docs/25 section 13). No recorded test of it `[to verify]` |
| Cost within budget | Yes: no Azure account was created, so the cost is 0 CAD |
| Gate 5 | Not passed: Phase 5 was not started |

What was measured, all on one laptop with `qwen2.5:7b` on CPU through Ollama:

| What | Value | Where |
|---|---|---|
| First question after a cold start | 23.5 s (page, 4-2); 25.1 s through the cluster (4-5c) | docs/25 sections 12, 19a |
| First question after a pod restart | about 20 s | live run, 2026-12-09 |
| Warm question, model time | about 13 s | section 22b |
| Prefill speed, decode speed | 204 to 309 tokens a second, 10.6 to 12.3 tokens a second | section 22b |
| Share of latency that is the model | about 99% | section 22b |
| p95 on the dashboard, 3-hour window | above the 10 s line the whole time, roughly 15 to 30 s | dashboard, 2026-12-09 |
| Tokens per question | about 1.3 to 1.5 thousand in, about 100 out | dashboard, 2026-12-09 |
| Canary, first pass | 7 of 10 passed; 3 of 3 refusals passed; 3 answerable questions failed with the wrong passage | section 24, F-34 |
| Tests | 748 passed, 28 skipped (database tests need `BFS_TEST_DATABASE_URL`); fix 2 added 8 more | local run, 2026-12-09 |

The model is almost the whole latency, so no code change in this project can reach 10 s. Only a smaller model, a
GPU or a hosted model can, and each would be a new release candidate with its own evidence (docs/25 F-2).

## 4. What broke, and what it taught

| Finding | What happened | The lesson |
|---|---|---|
| F-8 | The API ran without the output guard that the evidence assumed | Check that what you deploy is what you measured |
| F-19 | A bot's automatic security fix made rejected requests cost 130 ms of CPU each, a denial-of-service weakness | An automatic fix is a contribution. Review it like one |
| F-24, F-25 | Readiness never ran a database query; the first question after a database restart failed | A health check must test the thing it claims. Prove it by breaking the dependency |
| F-33 | The canary pod crashed because Kubernetes sets `BFS_CANARY_PORT` for a Service named `bfs-canary` | Tests on a laptop cannot see what the platform adds. Run it on the platform early |
| F-34 | The canary reproduced three known retrieval misses on the live system | A canary earns its place on day one. Separate known gaps from regressions, and never hide a gap |
| F-35 | A wrong definition went out with verified citations | Verified citations show where an answer came from, not that it is right. A person must stay in the loop |
| I-17 | The first image scan found fixes that the pinned base image did not yet carry | Pinning freezes the problems as well. A pin needs someone who owns its update |
| F-26 | There is no Alertmanager, so alerts have no recipient | A dashboard shows trouble. Only a recipient makes it an alert |

Smaller costs: Windows Smart App Control blocked `uv` and `helm` (F-12), so anything that had to be reproducible
moved into a pinned container; the first pull of the Grafana image took 4 minutes 15 seconds, which looked like a
stuck rollout; a wrong secret key name and lost terminal variables cost time more than once (`bfs-env.ps1` now
reloads them).

## 5. What was not done, and why

| Not done | Why | Tracked |
|---|---|---|
| 4-9 load test (100 warm requests) | Closed before it was run. The result is already predictable from section 3, and the formal number does not change any decision | I-20 |
| 4-8d request tracing (OpenTelemetry) | Deferred; metrics, the dashboard and the canary were judged enough for a one-person local project | I-21 |
| 4-10 and 4-11, Terraform and AKS | Skipped by the owner's scope decision (docs/25 section 14) | I-21 |
| The cloud design document that was to replace 4-10 and 4-11 | Not written. If the cloud question returns, start from docs/25 section 14 and the F-15 and F-26 to F-28 notes | I-21 |
| A real hosted model (cost, latency, quality, I-14 entry, residency) | The adapter was tested against a fake server only | I-16 |
| Alertmanager, several replicas, persistent metrics | Not needed for a local single-pod setup | I-18 |
| TLS and per-user identity | The key is shared, so it is a gate and not an identity | I-7, F-17 |
| Phase 5: model card, inventory entry, runbook, restore drill, demo, credential wording, B-10 and B-13 dates, the licence question for bank use | The project was closed before it | I-15 and docs/24 section 7 |
| Re-fetch of the corpus (B-10 may be stale) | Not done; a corpus change is a new release candidate | docs/24 section 4 |
| A new sealed test set | Only needed before the next change to model, prompt or retrieval | D-14, I-12 |
| Hours tracking | Never kept (section 7) | |

## 6. Risks that stand at closure

- **A confident wrong answer with real citations** (F-35, I-19). The reason a human reviewer must stay in any
  use of this system.
- **Quality below target** (I-9, I-10): M1 and M6 under their targets, multi-part questions weak.
- **Licence for bank use** (I-15): the regulators' terms allow non-commercial reproduction only. Ask Legal before
  any use at work.
- **The corpus is a snapshot** from 2026-11-19, with B-10 possibly out of date.
- **The image-scan exception expires on 2026-12-22** (I-17). See section 8.
- **Files kept only on the laptop** (I-13): `backups/`, `data/`, `eval/runs/` and the database dump of the
  cluster (SHA-256 `EBCB0D7F...6DA8`, docs/25 section 16). None of them is in git, on purpose.
- **No independent reviewer** (R-17, I-4), accepted at the start.

## 7. Effort and cost

Hours were not recorded, so there is no effort figure to quote. That is the first lesson for a next project:
write down the hours at the end of every session, because the owner's goal for Phase 4 was to learn what
production costs in effort. Money: 0 CAD, since no Azure account was created. Software cost: none; every tool
used was free or open source.

## 8. Before you walk away

Do these in order. Tick each one when done.

- [ ] **Commit the observability work first.** Slices 4-8b and 4-8c and their fixes are not committed yet. Run
      the checks, commit, push, open the pull request, wait for green CI including the `image` job, and merge
      with a merge commit.
- [ ] **Then commit this closure** on its own branch the same way.
- [ ] **Decide the image-scan exception before 2026-12-22.** On that day Trivy stops ignoring three findings and
      the CI `image` job fails (I-17).
  1. `docker pull python:3.12-slim`, then
     `docker image inspect python:3.12-slim --format '{{index .RepoDigests 0}}'`.
  2. If the digest differs from `5b5fe805...` in the `Dockerfile`: replace it in both `FROM` lines, run the scan
     as in docs/25 section 21, delete the three entries in `ci/trivyignore`, and mark I-17 closed.
  3. If it is the same, the base image still has no fix. Either extend each entry by changing its `exp:` date
     (at most 90 days ahead, and add a comment line with the new decision and date), or leave it and accept a
     red `image` job on the first change after 2026-12-22. The first is the better choice if the repository stays
     in use.
- [ ] **Confirm `image` is a required check** in the `protect-main` rule (docs/25 section 21).
- [ ] **Back up privately** `backups/`, `data/`, `eval/runs/` and the database dump, outside the repository
      (docs/24 section 7).
- [ ] **Tag the end of the project**: `git tag phase-4-closed` on the merge commit of the closure, then push the
      tag. (Earlier tags: `rc-1`, `rc-2`, `phase-2-complete`.)
- [ ] **Switch off the cluster** when you no longer need it: stop the port-forwards, then
      `kind delete cluster --name bfs`. This deletes the cluster database; the dump and the corpus files remain
      on the laptop.
- [ ] **Accept this document**: change its status to Accepted in `docs/00-index.md` once you have read it.
- [ ] Optional: archive the repository on GitHub (Settings, then Archive). That makes it read-only and ends
      Dependabot and the expiry problem together.

## 9. How to pick it up again

From the record, not re-tested on 2026-12-18. For each step the detail is in docs/25.

1. Start Docker Desktop and Ollama (models `bge-m3`, `qwen2.5:7b`). Reload the terminal variables:
   `. "$env:USERPROFILE\bfs-env.ps1"`.
2. Cluster: if it was deleted, `kind create cluster --config deploy/kind/kind-config.yaml` (section 13). Build
   and load the image: `docker build --build-arg UV_VERSION=$uv -t bfs-reg-copilot:dev .`, then
   `kind load docker-image bfs-reg-copilot:dev --name bfs`.
3. Database: apply `deploy/k8s/postgres-*.yaml`, restore the private dump and check 663 current chunks (section 15
   and 16). The cluster fingerprint must be `663:412609395f5a`.
4. App: render the chart and apply it (section 13); create the Secrets (`bfs-api` with key `key`,
   `bfs-database`, `bfs-postgres`, `bfs-grafana`), and restart the pod after any Secret change.
5. Monitoring and the canary: create the three ConfigMaps (`bfs-prometheus-config`, `bfs-grafana-dashboards`,
   `bfs-canary-items`) from `deploy/observability/`, then `kubectl apply -f deploy/k8s/observability/` (sections
   23 and 24). Grafana is `admin` with the password in Secret `bfs-grafana`, reached by port-forward on 3000.
6. Check: `/ready` returns 200, Prometheus shows three targets up, and the canary's first pass reports 7 of 10
   with the three known gaps flagged.

If the rebuilt system differs from what this record says, believe the live system and correct the record.

## 10. Lessons learned

1. **Measure before you promise.** M3 was set as a target before anyone knew the model's speed. The model is
   99% of the latency, which no engineering around it could change.
2. **A green test is not a working platform.** The canary passed every test and still crashed in the cluster
   (F-33). Run on the real platform early.
3. **Prove a health check by breaking the thing it watches.** The two worst findings in observability (F-24,
   F-25) appeared only when the database was taken away on purpose.
4. **An automatic fix is a change like any other** (F-19).
5. **Pins need owners.** A pinned image is stable and also stale. Someone has to own the update, and a deadline
   in the file keeps the exception honest.
6. **Alerts need recipients, and quality needs a canary.** Health numbers can be perfect while the answers get
   worse. The canary found the retrieval gaps on day one.
7. **Keep known gaps visible and named.** Flag them with a reason, alert on regressions, and never excuse a
   failed refusal.
8. **Verified citations are not correct answers** (F-35). A human reviewer is part of the design.
9. **Write the hours down.** The goal was to learn the effort of production. There is no effort figure to show.
10. **Where a tool is blocked, move the work to a pinned container or CI** (F-12), rather than fighting the
    laptop.

## 11. What to say

To a tech lead or client, in two sentences: "A governed regulatory assistant for seven Canadian pages was taken
from a prototype to a monitored service on a local Kubernetes cluster, with access control, network rules, image
scanning, a dashboard, alerts and a canary that watches answer quality. It is not production-ready: the latency
target is not met on this hardware, a person must review answers, and the cloud build, load test and pilot were
not done."
