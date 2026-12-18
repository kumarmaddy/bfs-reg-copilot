# Phase 4: productionise

Written 2026-12-07. **Closed 2026-12-18, partly done: the outcome is in [doc 26](26-phase-4-review-and-project-closure.md).** Original status: **Plan, owner-approved scope**: `kind` first, then one timed AKS run; a hosted model
behind the gateway; **a web page where a user asks a question and reads the cited answer, and a view of the
service's health and performance** (owner request, 2026-12-07). Purpose, in the owner's words: understand the effort
of taking a solution to production, so the experience is complete. So the phase keeps an **effort and cost log**
(section 6) next to the technical work.

## 1. Entry state and exit criteria

Entry: `rc-2` tagged, doc 24 merged, no deployment files in the repository (no Dockerfile, Helm chart or Terraform),
no web page (the API is JSON only). Exit (doc 06): M3 p95 under 10 s on the deployed version (100 requests, warm,
single user); teardown tested; cost within the budget in section 5. Gate 5 follows.

## 2. Findings from reading the code before planning

| # | Finding | Consequence |
|---|---|---|
| F-1 | The model gateway is an interface (`LLMGateway`); the only adapter is for Ollama | A hosted-model adapter is new work, not a switch |
| F-2 | A hosted generator is not the model that was validated (qwen2.5:7b). All rc-2 evidence is for that model | Before the deployed system is described as rc-2, re-run the dev gates on the hosted model, record its licence and model-risk entries (I-14), and decide the label (a new candidate, not rc-2) |
| F-3 | Stored vectors are bge-m3 and query embedding uses the same model through Ollama | A small Ollama pod for bge-m3 stays in the cluster (CPU is enough for one short query); changing the embedding model means re-embedding and re-running the gates |
| F-4 | The API has no authentication and refuses non-loopback addresses without `--allow-remote` (I-7) | Authentication and a rate limit come before anything leaves the cluster; until then the service is ClusterIP only and reached by port-forward |
| F-5 | The database holds regulator text as chunks | The data is loaded from a private dump at deploy time, never baked into an image or committed (ADR-0007). Hosting it in a cloud demo is reproduction beyond a personal laptop: keep the demo private and non-commercial, and raise I-15 before any wider use |
| F-6 | CI checks code only; nothing builds or scans an image | A CI slice adds image build, vulnerability scan and SBOM |
| F-7 | Answers are model output shown to a person; the regulator terms ask for the title, the author and a statement that a copy matches the version at the original URL (doc 23, F2) | The page shows, for every cited chunk, the page title, regulator, link and retrieval date, and a fixed notice that the source must be checked. This closes the F2 item in the interface |

## 3. The web page and the health and performance view

**Page.** One static HTML file with a small script, served by the API itself (same origin, no framework, no build
step, no third-party scripts). A question box; the answer; the outcome (answered, refused, withheld by the guard);
the citations with section, title, regulator, link and retrieval date; the check-the-source notice. Safety rules:
model output is inserted as text, never as HTML; a strict Content-Security-Policy and other security headers; the
question text is never logged (existing rule); no cookies; the page needs the API key and rate limit (slice 4-5)
before it is reachable by anyone but the owner.

**What "health" and "performance" mean, and where each is measured.** Runtime metrics say the service is up and
fast. They do not say the answers are still good. Both are needed.

| Question | Signal | Where |
|---|---|---|
| Is it up and able to answer? | `/health` (process), `/ready` (database, embedding model, generator reachable) | Probes, status panel on the page |
| Is it fast? | Request latency p50 and p95, split into retrieval and generation time | `/metrics`, dashboard; M3 |
| Is it failing? | Error rate by kind (502, 503, 500), guard withholds, refusals | `/metrics`, dashboard |
| What does it cost? | Prompt and completion tokens per question, estimated cost | `/metrics`, load test |
| Is it still good? | A fixed canary set of about 10 gold items sent to the deployed service on a schedule; chart cited-answer rate, hit@5, refusal rate against the rc-2 baseline | Scheduled job, dashboard |
| Which version is running? | Release tag, model name and version, corpus fingerprint (`663:412609395f5a`), chunker version | Status panel, `/status` |

The canary matters most when the generator is hosted: a provider can change a model without notice, and only a fixed
question set shows it.

**Tools.** Prometheus (Apache 2.0) for metrics and Grafana for dashboards are the standard pair and light enough
for `kind`. Grafana's core is AGPLv3, which adds network copyleft obligations; a bank may want a policy check
before using it `[to verify with the bank]`. LLM-specific tracing tools exist: Langfuse (MIT core, needs ClickHouse,
Postgres and object storage, heavy for a laptop) and Arize Phoenix (Elastic License 2.0, source-available, not
OSI open source). They add prompt and trace inspection, not a better health signal. Decision for this phase:
OpenTelemetry in the app, Prometheus and Grafana for health and performance, the canary for quality; Langfuse or
Phoenix only if prompt-level debugging proves necessary.

## 4. Slices (each its own branch, PR and green CI; stop at any slice)

| Slice | Content | Done when |
|---|---|---|
| 4-1 | This plan; Dockerfile (two stages, non-root, lockfile, pinned installer); `.dockerignore`; guard tests | Image builds; runs; `/health` answers; tests green |
| 4-2 | Web page served by the API; `/status`; `/metrics` (Prometheus text format); security headers; tests including the model-output-as-text rule | Ask a question in a browser on localhost and see a cited answer, the status panel and the metrics |
| 4-3 | Helm chart and `kind`: API, pgvector Postgres, Ollama (bge-m3), probes, resource limits, non-root, NetworkPolicy, ClusterIP | `helm install` on kind; `/ready` green; the page works through port-forward |
| 4-4 | Load the corpus into the cluster database from a private dump (script, not in git) | Cluster fingerprint equals `663:412609395f5a` |
| 4-5 | API key and rate limit (I-7), tests; secrets from a Kubernetes Secret, no defaults in the chart | Unauthenticated calls get 401; limit returns 429; no secret in git or image |
| 4-6 | Hosted-model adapter behind `LLMGateway`; configuration switch; ADR; dev gates on that model; I-14 entries | Evidence recorded; the label decided (F-2) |
| 4-7 | CI/CD: build, scan, SBOM, push on tag; deploy to kind in a job | Tagged build produces a scanned image |
| 4-8 | Observability stack on kind: Prometheus, Grafana dashboard, OpenTelemetry traces, scheduled canary | Dashboard shows latency, errors, outcomes, tokens and canary scores; one request is one trace |
| 4-9 | Load test: 100 requests, warm, single user; p50, p95, errors; token use and cost per question | M3 measured and recorded, met or not |
| 4-10 | Terraform: resource group, registry, AKS, secret store, budget alert, tags; Canada Central. **The Azure account is created here, not before** | `terraform plan` reviewed; budget alert active |
| 4-11 | Timed AKS deployment, smoke test, load test, then teardown; check that nothing is left billing | Teardown tested; cost recorded |
| 4-12 | Phase 4 review (doc 26): effort log, cost, M3, what broke, what to do differently | Gate 5 note |

## 5. Cost and safety rules

- No Azure account until slice 4-10 (the 30-day credit starts at sign-up). Budget alert at 50%, 80% and 100% of the
  limit the owner sets before 4-10 `[owner to set]`. All resources tagged `project=bfs-reg-copilot`.
- Teardown is written and tested on kind before AKS exists, then used for AKS. End of every session on AKS:
  `terraform destroy`, then check the portal for leftovers.
- Nothing from `data/`, `backups/`, `eval/runs/` or any secret enters an image, the repository, a CI log or a
  Terraform state that is stored remotely without encryption.
- Public data only. The hosted-model exception (ADR-0008) applies to the learning environment only.
- The page is not exposed beyond the owner's machine or cluster until slice 4-5 is merged.

## 6. Effort and cost log (closed 2026-12-18)

Hours were never recorded, so the estimate and actual columns are empty by fact, not by omission. No
Azure account was created, so every cost is zero. The last column is the useful one.

| Slice | Estimate (h) | Actual (h) | Azure cost (CAD) | What surprised us |
|---|---|---|---|---|
| 4-1 | not recorded | not recorded | 0 | A pinned installer version has to be passed to every build (F-22) |
| 4-2 | not recorded | not recorded | 0 | The API ran without the output guard that all the evidence assumed (F-8); `/ready` waited behind a running question (F-9) |
| 4-3 | not recorded | not recorded | 0 | Smart App Control blocked `helm.exe` (F-12); the readiness log did not say which dependency failed (F-11) |
| 4-4 | not recorded | not recorded | 0 | A running pod does not re-read a changed Secret; the cluster fingerprint matched at the first try |
| 4-5 | not recorded | not recorded | 0 | A bot's automatic security fix created a denial-of-service weakness (F-19); a shared key is a gate, not an identity (F-17) |
| 4-6 | not recorded | not recorded | 0 | Built and tested against a fake server only, so cost and latency on a hosted model stay unmeasured |
| 4-7 | not recorded | not recorded | 0 | The first scan found 7 HIGH findings and the base image had no fix yet, so a time-boxed exception (I-17); Dependabot proposed Python 3.15 (F-23) |
| 4-8 | not recorded | not recorded | 0 | Readiness did not test the database (F-24); the first question after a database restart failed (F-25); the canary pod crashed on a variable name Kubernetes also uses (F-33); the canary found three known retrieval misses (F-34) |
| 4-9 | not run | not run | 0 | The load test was not run (doc 26 section 5) |
| 4-10 | not built | not built | 0 | Cloud implementation skipped by decision (section 14) |
| 4-11 | not built | not built | 0 | Same; the design document that was to replace it was not written |
| 4-12 | n/a | n/a | 0 | [Doc 26](26-phase-4-review-and-project-closure.md) |

## 12. Notes added during slice 4-2

- Finding F-8: the API ran **without the output guard**, but the rc-2 evidence assumed it on. The API now
  builds the pipeline with the guard on by default; `BFS_GUARD=0` is the only way to switch it off.
- Finding F-9: `/ready` waited behind a running question, so a Kubernetes probe could time out and restart
  a healthy pod. It now waits at most 2 s and reports ready when the pipeline is simply busy.
- `/status` and `/metrics` are unauthenticated. Slice 4-5 must restrict them (NetworkPolicy or allow-list).
- Metrics are hand-written Prometheus text, so there is no new dependency and `uv.lock` is unchanged.
- The corpus fingerprint is read when the backend is first built, so `/status` shows it after the first question.
- Question text is never logged and never appears in metrics.
- First measured latency on the laptop (qwen2.5:7b, cold start): 23.5 s for one question. Baseline for 4-6.

## 13. Slice 4-3 runbook: Helm chart on kind

Findings:

- F-10: `db.py` falls back to a development database URL when `BFS_DATABASE_URL` is unset. In a cluster that
  would be a silent wrong-database failure. The chart therefore reads the URL from a Secret with
  `optional: false`, so a missing Secret stops the pod from starting.
- The chart creates no Secret and holds no credentials. Secrets come from outside (a dummy value now; a
  vault or the cloud's secret store in slice 4-10).
- Pod hardening: non-root uid 10001, read-only root file system (writable `/tmp` only), no capabilities,
  no privilege escalation, seccomp `RuntimeDefault`, no service-account token mounted.
- Probes: startup and liveness use `/health` (the process is up); readiness uses `/ready` (dependencies
  reachable). A pod without a database must stay running but not ready. That is the expected result in 4-3.

Steps (PowerShell, repository root):

```
kind create cluster --config deploy/kind/kind-config.yaml
kubectl config current-context            # expect kind-bfs
kind load docker-image bfs-reg-copilot:dev --name bfs
kubectl create secret generic bfs-database --from-literal=url="postgresql://bfs:unused@127.0.0.1:5433/bfs"
helm lint deploy/helm/bfs-reg-copilot
helm template bfs deploy/helm/bfs-reg-copilot | kubectl apply --dry-run=client -f -
helm install bfs deploy/helm/bfs-reg-copilot
kubectl get pods -w                       # Running, READY 0/1
kubectl describe pod -l app.kubernetes.io/instance=bfs   # readiness probe failing on /ready, nothing else
kubectl port-forward svc/bfs-bfs-reg-copilot 8082:80
```

Expected: pod `Running` with `0/1` ready; `/health` ok and the page loads on http://127.0.0.1:8082;
`/ready` returns 503. Remove everything with `kind delete cluster --name bfs`.

## 13a. Slice 4-3 results (what actually happened)

Measured on the laptop, 2026-12-07:

- Cluster: kind v0.33.0, node image kindest/node v1.37.0, one node. `kubectl` client was v1.36.1 (within the
  supported one-minor-version skew).
- Helm 4.3.3 could not run on this laptop: Windows Smart App Control blocked `helm.exe`. Helm therefore runs in a
  pinned container (`alpine/helm:3.16.2`): `helm lint` passed (0 failed; only an icon hint) and the rendered
  chart is applied with `kubectl`. This loses `helm install`, `upgrade` and `rollback`; CI (slice 4-7) runs
  Helm in a Linux container anyway. Compatibility of Helm 3.16 output with Helm 4 is `[to verify]`.
- The Service is named `bfs-bfs-reg-copilot` (release name `bfs` plus chart name). The runbook above had the
  wrong name; the corrected command is used.
- `kubectl apply --dry-run=server` accepted all three objects; the pod then started: `Running`, `0/1` ready,
  0 restarts. Liveness and startup (`/health`) passed; readiness (`/ready`) returned 503 as designed,
  because the dummy database URL points nowhere.
- The page loaded through port-forward and showed "Ready: no", "Corpus: not loaded yet".
- Self-healing: deleting the pod produced a replacement running in about 1 second, twice.
- `kubectl exec ... kill 1` failed because the image has no `kill` binary: the minimal image is working as
  intended, and the demo was dropped.

Findings:

- F-11: the readiness warning in the log says only `InterfaceError`, not which dependency (database, embedding
  model, generator) failed, and the page says only "a dependency is unavailable". Slice 4-8 should log which
  check failed (without secrets) so that an on-call person can act on it.
- F-12: tools that Smart App Control blocks (uv, helm) are a recurring cost on this laptop. Anything that must be
  reproducible runs in a pinned container or in CI, not on this laptop.

## 14. Scope decision: cloud implementation skipped

The owner chose to skip building on the cloud (slices 4-10 Terraform and 4-11 AKS deployment). In their place
a design deep dive will be written as a document: what each cloud step would involve, the order, the risks,
the controls a bank would expect, and a cost estimate. Nothing in the plan after slice 4-9 depends on a live
cloud environment. The effort log needs a note that the cloud rows are estimates, not measurements.

## 15. Slice 4-4b runbook: Postgres with pgvector in the cluster

Why a StatefulSet: the database needs a stable name and a disk that survives the pod being replaced; a
Deployment gives neither. The image is the one in `docker-compose.yml`, so the database version matches the one
the rc-2 evidence was produced on. The Service is `ClusterIP`, so nothing outside the cluster can reach it.

Finding F-13: the local database holds embeddings from more than one model (the key is `chunk_id` plus `model`)
and rows for superseded chunk versions. The dump copies all of it; completeness is checked by running the same
grouped count on both databases after the restore (4-4c), not by assuming 663.

Steps (PowerShell, repository root, the kind cluster running):

```
$pw = -join ((48..57 + 65..90 + 97..122) | Get-Random -Count 24 | ForEach-Object { [char]$_ })
kubectl create secret generic bfs-postgres --from-literal=password=$pw
kubectl apply -f deploy/k8s/postgres-service.yaml -f deploy/k8s/postgres-statefulset.yaml
kubectl rollout status statefulset/bfs-postgres --timeout=240s
kubectl get pods,pvc
kubectl exec bfs-postgres-0 -- psql -U bfs -d bfs -c "SELECT version()"
```

The password is generated on the laptop and lives only in the cluster Secret; the next step reuses it, so keep
this terminal open or read it back from the Secret.

## 16. Slice 4-4 results: database in the cluster

Measured on the laptop, 2026-12-08:

- Dump: `pg_dump -Fc` of the local `bfs` database, 6,735,657 bytes, SHA-256
  `EBCB0D7FB0A7A2336446863CE635D40B099512F33D6423E03832B2242C846DA8`, kept outside the repository in a private
  folder. `git status` was empty afterwards.
- Transfer check: the hash inside the pod equalled the hash on the laptop.
- Restore: `pg_restore --no-owner --exit-on-error` into the empty `bfs` database of the StatefulSet pod; no
  errors; pgvector 0.8.0 present; the dump was deleted from the pod afterwards.
- Reconciliation (identical on the local and the cluster database):

  | model | superseded chunk | rows |
  |---|---|---|
  | bge-m3 | yes | 74 |
  | bge-m3 | no | 663 |
  | qwen3-embedding:0.6b | yes | 74 |
  | qwen3-embedding:0.6b | no | 513 |

  The app uses bge-m3 only; the qwen3 rows are a partial earlier experiment (513 of 663 current chunks).
- Persistence: deleting the database pod and waiting for its replacement left 663 current chunks in place.
- Wiring: the app Secret was re-created with the in-cluster address `bfs-postgres:5432` and the app pod
  restarted (a running pod does not re-read a changed Secret). `/ready` returned 200 for the first time:
  database, bge-m3 and qwen2.5:7b reachable; Ollama on the laptop is reachable from a kind pod as
  `host.docker.internal:11434`.
- End to end through the cluster: one answered question and one correctly refused question; counters in
  `/metrics` matched.

Findings and decisions:

- F-13 (closed): extra embedding rows are explained by a second model and by superseded chunk versions.
- F-14: the dump holds regulator text under licence conditions (I-15). It stays outside git and outside every
  image. `.gitignore` now ignores `*.dump` and `backups/` as a second guard.
- F-15: a database pod in the cluster is a learning setup. A production deployment would use a managed
  PostgreSQL service (backups, patching, failover and encryption become the provider's job; pgvector support
  `[to verify]` for the chosen provider). Only the connection string in the Secret changes.
- The app password is random and exists only in the cluster Secrets; the old development password
  (`bfs_dev`) is not used anywhere in the cluster.

## 17. Slice 4-5a: access key (RAID I-7, part 1)

What changed: one shared access key (`BFS_API_KEY`, at least 24 characters) now protects `/ask`, `/status`
and `/metrics`, sent as `Authorization: Bearer <key>`. `/health`, `/ready` and the page stay open, because
Kubernetes cannot send a key to its probes and the page holds no data. The key is checked in a middleware,
before the request body is parsed, with a constant-time comparison. The interactive API docs are off whenever
a key is set. Refusals are counted in `bfs_auth_failures_total`. The page has a password field; the key stays in
that field only (no storage, no cookie).

Fail closed: the server will not listen on a network address unless `--allow-remote` is given **and** a
strong key is set; the chart requires the key from a Secret (`optional: false`).

Findings:

- F-16: until now anyone who could reach the service could spend model time and read the deployment details.
- F-17: a shared key is a gate, not an identity. It cannot say who asked, so it cannot support per-user audit
  or per-user limits. For a bank, user sign-in (single sign-on) belongs in front of this service; the key
  remains useful as service-to-service protection.
- F-18: the database password in slice 4-4b was generated with `Get-Random`, which is not a cryptographically
  secure generator. Acceptable for a throwaway kind cluster; anything shared must use the method below.

Steps (PowerShell, repository root, kind cluster running; the Secret must exist before the chart is applied):

```
$bytes = New-Object byte[] 32
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$key = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')
kubectl create secret generic bfs-api --from-literal=key=$key
$uv = (uv --version).Split(" ")[1]
docker build --build-arg UV_VERSION=$uv -t bfs-reg-copilot:dev .
kind load docker-image bfs-reg-copilot:dev --name bfs
$helm = 'docker run --rm -v "${PWD}:/work" -w /work alpine/helm:3.16.2'
Invoke-Expression "$helm template bfs deploy/helm/bfs-reg-copilot" | kubectl apply -f -
kubectl rollout status deployment/bfs-bfs-reg-copilot --timeout=180s
kubectl port-forward svc/bfs-bfs-reg-copilot 8082:80
curl.exe -s -o NUL -w "%{http_code}`n" http://127.0.0.1:8082/status
curl.exe -s -o NUL -w "%{http_code}`n" -H "Authorization: Bearer $key" http://127.0.0.1:8082/status
```

Expected: `401` without the key, `200` with it; the page asks for the key before it can ask or show status.

## 17a. Slice 4-5a follow-up: a bot-suggested fix that had to be replaced

CodeQL flagged SHA-256 on the access key. GitHub's automatic "Potential fix" commit replaced it with
PBKDF2 at 600,000 rounds and was merged with the PR. Measured on the laptop-class sandbox: about 130 ms of CPU
for every rejected request, so roughly 8 bad requests per second saturate one core; and because the check runs
inside the event loop, 8 concurrent bad callers raised `/health` latency from 2 ms to about 2.5 s, close to the
3 s liveness timeout, so Kubernetes could restart a healthy pod.

Finding F-19: an automatic security fix is a contribution like any other and needs the same review. The rule
it satisfied (slow hashes for human-chosen passwords) does not apply to a 256-bit random token, and applying it
created a denial-of-service weakness. The access key is now compared directly, in constant time, over a fixed
width, with the length checked separately and keys limited to 24 to 200 characters. A regression test requires
200 rejections to finish in under a second.

## 18. Slice 4-5b: the rate limit

**Why.** One question costs about 20 s of model time and the pipeline answers one at a time. Without a
limit, one caller (or a loop) can make everyone else wait or get `503 busy`. The limit is a cost and
availability control, not just a security one.

**What.** A token bucket per client address on `POST /ask`: a burst of 3, then 2 a minute
(`rateLimit.burst`, `rateLimit.perMinute` in the chart; `BFS_RATE_LIMIT=off` disables it for the load
test in 4-9). A refused question gets `429 rate_limited` with `Retry-After`, before the body is parsed
and before the model. It runs after the key check, so strangers cannot use up a real user's allowance.
Only `/ask` is limited; probes, the page, `/status` and `/metrics` are not. Metric: `bfs_rate_limited_total`.

**Limits, stated honestly.**
- In memory, per pod: with N replicas the real allowance is N times larger. A shared limit needs a
  gateway or Redis (cloud design document).
- The client is the network address. Behind an ingress, all callers look like the proxy until the
  forwarded address is trusted. That is a deployment step, to be done with TLS/ingress.
- The key is shared (F-17), so a per-key limit would equal a global one. Per-client keys fix that.
- Rotating addresses or flooding more than 10,000 addresses can evade it (bounded memory by design).

**Cluster check.** With the key set, send 4 empty-body POSTs to `/ask`: the first 3 return 422 (they
passed the limit, then failed validation), the 4th returns 429 with a `Retry-After` header.

**Cluster result (rate limit).** Four empty-body POSTs to `/ask` with the key returned `422, 422, 422, 429`;
`bfs_rate_limited_total` read 1; the pod showed `BFS_RATE_BURST=3` and `BFS_RATE_PER_MINUTE=2`.

## 19. Slice 4-5c: network rules (NetworkPolicy)

**Why.** By default every pod in a cluster can talk to every other pod. If any one pod is compromised, it
can try the database. A NetworkPolicy turns that into "deny, except what is listed". It is the cluster's
version of a firewall rule, and the layer under the access key and the database password.

**What.**
- `deploy/k8s/postgres-networkpolicy.yaml`: the database accepts connections only from the application
  pods, only on port 5432, and starts no connections of its own.
- `templates/networkpolicy.yaml` (switch: `networkPolicy.enabled`): the application pod accepts traffic on
  8000 from pods in its namespace, and may send only name lookups (kube-dns), database traffic (5432) and
  traffic to the model port (11434).

**Limits, stated honestly.**
- NetworkPolicy works on addresses and ports. It cannot separate `/ask` from `/metrics`. Those paths stay
  protected by the access key; the earlier plan to "restrict /metrics" by network rule is dropped.
- Any pod in the namespace can reach the application port (the key still applies). Tighten when an ingress
  controller or Prometheus is installed.
- The model rule is by port only, because Ollama runs on the host, outside the cluster. A hosted model
  (slice 4-6) needs its own rule, and that rule is a data-flow decision for the bank's review.
- A policy does nothing unless the cluster's network plugin enforces it. [to verify] on kind: the
  before/after check below is the proof.

**Check (PowerShell, repository root).** Prove it was open first, then closed.

```
$probe = "kubectl run netcheck --rm -i --restart=Never --image=pgvector/pgvector:0.8.0-pg17 --image-pull-policy=IfNotPresent --command -- pg_isready -h bfs-postgres -p 5432 -t 5"
Invoke-Expression $probe
kubectl apply -f deploy/k8s/postgres-networkpolicy.yaml
$helm = 'docker run --rm -v "${PWD}:/work" -w /work alpine/helm:3.16.2'
Invoke-Expression "$helm template bfs deploy/helm/bfs-reg-copilot" | kubectl apply -f -
kubectl get networkpolicy
Invoke-Expression $probe
kubectl get pods
```

Expected: the first probe says `accepting connections`; the second says `no response`. The pods stay `1/1`
with no new restarts. If the second probe still says `accepting connections`, the plugin does not enforce
policies: record that as a finding and do not claim the control works.

Then confirm the application still works through the policy (port-forward running, key in `$key`):

```
'{"question":"What does OSFI E-23 require for a model inventory?"}' | Set-Content "$env:TEMP\q.json" -Encoding ascii
curl.exe -s -H "Authorization: Bearer $key" -H "Content-Type: application/json" -d "@$env:TEMP\q.json" http://localhost:8084/ask
```

To undo: `kubectl delete networkpolicy bfs-postgres bfs-bfs-reg-copilot`.

## 19a. Slice 4-5c results (what actually happened)

Evidence from the kind cluster, 2026-12-08:

- Before the policy, a throwaway pod ran `pg_isready -h bfs-postgres`: `accepting connections`.
- After `kubectl apply` of both policies, the same probe: `no response`. So kind's network plugin
  enforces NetworkPolicy, and a pod without the application's label cannot reach the database.
- `kubectl get pods`: application and database both `1/1`, 0 restarts, so the kubelet's probes still
  pass under the policy.
- The application log showed the readiness check reaching Ollama on the host
  (`GET http://host.docker.internal:11434/api/tags` returning 200) every 10 seconds, and `/ready`
  returning 200, which includes a database check, so the outbound rules for names, database and model
  port are enough.
- A real question through the port-forward returned `200`, outcome `answered`, 3 citations, 0
  unverified, in 25 053 ms. This is the latency baseline for the load test (M3).

`kubectl run` reported "terminated (Error)" for the second probe. That is expected: `pg_isready`
exits non-zero when it gets no response.

## 20. Slice 4-6: a hosted-model adapter (built and tested against a fake server only)

**Why.** Everything measured so far used the local `qwen2.5:7b`, which answers in about 25 s against
an M3 target of under 10 s at p95. A bank would not run this model on a laptop, so the route to a
hosted model has to exist and has to be safe before it is ever used. The owner chose to build and
test it against a fake hosted server only. No provider is called, no key exists, and no text leaves
the machine.

**What was built.** `gateway/hosted.py` (the adapter), `gateway/select.py` (the switch),
ADR-0022 (the decisions), chart settings under `llm:` and a conditional outbound rule. Tests run
against a real HTTP server on 127.0.0.1 that records requests and replies from a script.

**How to read the design.** The default is unchanged (local model). A hosted model needs a base
URL, a model, a key from a Secret, and a reviewed-models list that names the model. Any mistake stops
the server from starting; nothing falls back to the local model quietly.

**What this does not show.**
- Latency, cost and answer quality of any real hosted model. M3 and M7 on a hosted model remain
  unmeasured.
- That a provider accepts the request shape (strict JSON schema, `max_tokens`, `seed`). `[to verify]`
- That the dev gates pass on a hosted model. They have not been run; F-2 stands: a hosted answer is
  not an rc-2 answer.
- Data handling. Questions and retrieved passages leave the cluster on every call. The questions
  are the sensitive part. Residency, retention, training and logging terms are a decision for the
  bank, not something this code can settle.

**To use it for real later** (not now): create the I-14 entry for the model; decide the label; create
the Secret `bfs-llm`; set `llm.provider`, `baseUrl`, `model` and `reviewedModels`; run the gates;
re-measure M3.

**Check on the cluster (the local model must keep working, and the chart must refuse mistakes).**

```
$helm = 'docker run --rm -v "${PWD}:/work" -w /work alpine/helm:3.16.2'
Invoke-Expression "$helm lint deploy/helm/bfs-reg-copilot"
Invoke-Expression "$helm template bfs deploy/helm/bfs-reg-copilot" | Select-String "BFS_LLM"
Invoke-Expression "$helm template bfs deploy/helm/bfs-reg-copilot --set llm.provider=openai-compatible"
Invoke-Expression "$helm template bfs deploy/helm/bfs-reg-copilot --set llm.provider=typo"
```

Expected: lint passes; the default render has no `BFS_LLM` lines; the hosted render without an
address stops with `llm.baseUrl is required for a hosted model`; the typo stops with
`llm.provider must be ollama or openai-compatible`. Then rebuild and redeploy as usual and ask one
question: the answer must be unchanged, and `/status` must still say `qwen2.5:7b`.

## 21. Slice 4-7: build, scan and record the image in CI

**Why.** A release should answer three questions: what is in it, is any of it known to be
vulnerable, and can it be rebuilt. We also have to say what we trust to answer them. The trust
question became concrete on 2026-03-19, when the Trivy GitHub Action's version tags were re-pointed
to credential-stealing code (advisory GHSA-69fq-xp46-6x23). Pipelines that used the action by tag ran
it. The lesson for this slice: a tag is a name, a digest is content.

**What.** A new `image` job in `.github/workflows/ci.yml`: build, container smoke test, scan,
software bill of materials. See ADR-0023 for the decisions and alternatives.

- The scanner is `ghcr.io/aquasecurity/trivy:0.69.3`, referenced **by digest**, run as a container.
  No third-party action is used in the job.
- A fixable HIGH or CRITICAL finding fails the build. Exceptions go in `ci/trivyignore` with a reason
  and an expiry.
- The SBOM (CycloneDX JSON) is uploaded as the `sbom-cyclonedx` artefact of each run.
- The Dockerfile's two base images and its frontend are pinned by digest (taken from the owner's own
  build log of 2026-12-08). Dependabot now watches the Dockerfile.
- The chart accepts `image.digest`; when set it replaces the tag. kind keeps using the local `dev` tag
  until an image is pushed to a registry.
- **Not done: pushing.** No registry or deployment target exists. Recorded as a decision, not a gap.

**Findings.**
- F-20: the existing workflow references `astral-sh/setup-uv@v7` by tag. It is third-party, and the
  Trivy case shows why that is a weakness. Follow-up: pin every action by commit SHA, taking the SHAs
  from an authenticated `gh api` call, and let Dependabot keep them current.
- F-21: the base image was `python:3.12-slim` by tag and the Dockerfile said so as a `[to verify]`.
  It is now a digest, which freezes the operating-system packages until Dependabot or a scan failure
  prompts an update.
- F-22: `UV_VERSION` had to be remembered for every build (it caused a failed build on 2026-12-08).
  The workflow now sets it once. The local command is unchanged.

**Limits, stated honestly.**
- A clean scan means no *known, fixable* HIGH or CRITICAL finding according to the scanner's database
  today. It is not a statement that the image is secure.
- The Trivy version is the highest the advisory lists as safe, as read on 2026-12-08 from a stored
  copy of the page. `[to verify]` whether a newer safe release exists before the next bump.
- The first CI run is the first real run of the scan. Run it by hand first (below).

**Steps (PowerShell, repository root, Docker running).**

1. Get the scanner's digest from your own machine and check it a second way.

```
docker pull ghcr.io/aquasecurity/trivy:0.69.3
docker image inspect ghcr.io/aquasecurity/trivy:0.69.3 --format "{{index .RepoDigests 0}}"
docker buildx imagetools inspect ghcr.io/aquasecurity/trivy:0.69.3
```

The two digests must be identical. Then apply the slice with it:

```
& $py "$env:USERPROFILE\Downloads\apply_phase4_slice7.py" --trivy-digest sha256:<the digest>
```

2. Run the same scan the pipeline will run, before pushing.

```
$uv = (uv --version) -replace '^uv\s+','' -replace '\s.*',''
docker build --build-arg UV_VERSION=$uv -t bfs-reg-copilot:ci .
docker save bfs-reg-copilot:ci -o "$env:TEMP\image.tar"
$trivy = "ghcr.io/aquasecurity/trivy:0.69.3@sha256:<the digest>"
docker run --rm -v "${env:TEMP}:/work:ro" -v "${PWD}/ci/trivyignore:/ci/trivyignore:ro" $trivy image --input /work/image.tar --ignorefile /ci/trivyignore --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 --no-progress
```

Exit code 0 and an empty table is a pass. A finding names a package and a fixed version: bump the
base-image digest or the dependency; do not add an exception first.

3. After the first green CI run on the pull request, make the `image` job a required check
   (repository settings, branch protection `protect-main`), so a red scan blocks a merge.

## 21a. Slice 4-7 results: the first scan, and a time-boxed exception

**What happened (2026-12-08, by hand, before the first CI run).** The scan of the image built from the
digest-pinned `python:3.12-slim` (Debian 13.8) exited 1 with 7 HIGH findings, all fixable, all in the
operating-system layer: OpenSSL (`openssl`, `libssl3t64`, `openssl-provider-legacy`, 3.5.9 to 3.5.10)
for CVE-2026-107494 and CVE-2026-124709, and `libzstd1` for CVE-2026-124851. The 33 Python packages had
no findings and no secrets were found. The pin had frozen the packages at the base image's build date;
Debian has published fixes since.

**The planned fix did not work.** Pulling `python:3.12-slim` again returned the same digest
(`sha256:5b5fe805...`, Python 3.12.16, built 2026-11-24). The upstream image has not been rebuilt with
the fixed packages, so there was nothing newer to pin. Lesson: "bump the digest" is the first answer
but depends on the upstream publisher; the scan can find a fix that the base image does not yet carry.

**Decision (owner, 2026-12-08): a time-boxed exception, not a hidden one.** Three entries in
`ci/trivyignore`, each with a reason and an expiry of 2026-12-22 (14 days). The reasoning: the
OpenSSL findings are denial of service in QUIC handling, and this service uses TLS over TCP only; the
zstd finding is an information disclosure in decompression the service does not perform. `[to verify]`
that Python's `ssl` module does not use OpenSSL's QUIC code, and that nothing in the image
decompresses zstd data from outside. Rejected: `apt-get upgrade` in the Dockerfile (a build would then
depend on the day it runs, which defeats the pin).

**What closes it.** When Dependabot proposes a new base digest, merge it, rescan, and delete the three
entries. If that has not happened by 2026-12-22, Trivy stops ignoring them and CI fails: the
exception cannot be forgotten. RAID I-17 tracks it.

## 21b. Slice 4-7 follow-up: Dependabot proposed a different Python (PR #102)

**What happened (2026-12-08).** Once the Dockerfile was digest-pinned and Dependabot's Docker
ecosystem was on, Dependabot opened "bump python from 3.12-slim to 3.15-slim". Two checks failed on
it, and both were right to:

- `test_the_base_images_and_the_frontend_are_pinned_by_digest` failed, because the Dockerfile no
  longer said `python:3.12-slim`. That test exists so the image's Python cannot change by accident.
- The scan failed with 5 HIGH findings in Python packaging tooling that comes with the 3.15 image
  (msgpack, setuptools, urllib3), not in the application's own 33 dependencies, which were clean.
  `[to verify]` exactly which files carry them; it does not matter for the decision below.

**Why the bump is wrong, not just failing.** A tag change from 3.12 to 3.15 changes the language
version the service runs on. Everything measured so far (the tests, mypy, ruff, the evaluation
evidence) was done on 3.12. Moving Python is a deliberate change with its own slice: update
`.python-version`, `requires-python`, the lock file, ruff and mypy targets, the CI interpreter and the
Dockerfile together, then run the gates. A dependency bot cannot do that, and a green merge of it would
have shipped an untested interpreter.

**Finding F-23.** Dependabot treats `python:3.12-slim` as a version to be raised, not a moving tag to be
re-pinned. Fix: `.github/dependabot.yml` now ignores major and minor Python updates for the Docker
ecosystem, so only digest updates for 3.12-slim are proposed. `[to verify]` when the first digest-only
pull request arrives: the 2026-12-22 exception expiry (RAID I-17) depends on it. If Dependabot does
not propose it, bump the digest by hand as in section 21a.

**Decision.** PR #102 was closed without merging. The strict test stays as it is: when Python is
upgraded on purpose, the test changes in the same slice, which is the point of having it.

## 22. Slice 4-8: seeing the running system (roadmap)

**Why.** A deployed service has to answer four questions without anyone opening a terminal: is it
up, is it fast, what does it cost, is it still giving good answers. Section 3 listed the signals. This
section says how they are built, in four slices, each reviewable on its own.

| Slice | What | Why this order |
|---|---|---|
| 4-8a | The app reports more about itself: which dependency failed (F-11), tokens and model time per question, questions in progress | Everything after it only displays or alerts on these numbers |
| 4-8b | Prometheus and Grafana on kind: scrape `/metrics` with the access key, a dashboard and alert rules kept as files | Needs 4-8a's numbers; images pinned by digest, as in 4-7 |
| 4-8c | The canary: about 10 gold questions sent to the running service on a schedule, results exposed as metrics | Health shows the service is fast; only the canary shows the answers are still good |
| 4-8d | Traces (OpenTelemetry): one question, one trace | Optional: the model-time metric already shows where the time goes. Decide after seeing the dashboard |

## 22a. Slice 4-8a: what the service reports about itself

**Why.** Before this slice, a failed readiness check said "a dependency is unavailable" and nothing
more: finding F-11. An operator at 2 a.m. had to guess among the database, the embedding model and the
generator. And nothing said what a question cost, which M7 and the hosted-model decision (slice 4-6)
both need.

**What.**
- **Which dependency failed.** The log line now reads `dependency=database error=OperationalError`
  (the fixed name plus the exception's type, never its message, which can contain addresses or
  passwords). The same fixed name is a metric label: `bfs_dependency_failures_total{dependency=...}`.
  The response to the caller is unchanged and says nothing about internals.
- **What a question cost.** `bfs_model_tokens_total{kind="prompt"|"completion"}`,
  `bfs_model_calls_total` and the histogram `bfs_model_duration_seconds`. They count every question that
  called the model, including refused ones and ones whose reply was unusable: those cost tokens too.
  Retrieval time is the difference: total duration minus model duration.
- **How busy.** `bfs_asks_in_progress` counts questions accepted and not finished, including any
  waiting for their turn (the service answers one at a time).
- **Readiness.** `bfs_last_ready_ok` is 1 or 0 for the latest check, so an alert can say "not ready".
- `/status` gains `model`, `dependency_failures` and `in_progress`. Its existing fields are unchanged.

**What does not change.** No question or answer text enters any metric or log (a test checks it).
Labels have a fixed, small set of values, so a failure cannot create endless new series.

**Limits.** Counters reset when the pod restarts; Prometheus handles that. "Model time" is what the
gateway measured, so for a hosted model it includes the network. Cost in money needs a price per token,
which depends on the provider and is not set here.

## 22b. Slice 4-8a2: what the live check of 4-8a showed

**What we saw (2026-12-08, kind).** With Postgres scaled to 0, `/ready` stayed `200` for over 15 s.
After Postgres came back, the first question failed with `503` and the next one worked.

**Finding F-24: readiness did not test the database.** `/ready` asked the model server only. The
database was checked when the service first connected, never again, so a connection that had
died was reported as ready. In Kubernetes the readiness probe decides whether traffic is sent to the
pod, so a pod with a dead database stayed in service and every question failed. The alert planned
for slice 4-8b (`bfs_last_ready_ok == 0`) could not have caught a database outage.
**Fix:** readiness now runs `SELECT 1` on the open connection, under the same lock as questions, so
it cannot interrupt one. It ends its own transaction.

**Finding F-25: the first question after a database restart failed.** The held connection was dead;
the first query found out, the service dropped it, and the next question reconnected. A user saw one
avoidable `503`. **Fix:** a database failure that happens *before the model was called* is retried
once on a fresh connection. Retrieval only reads, so repeating it is safe.
It is not retried when:
- the failure is not the database (a model failure is not made better by asking twice);
- the model was already called (a retry would pay for a second answer, 20 s on local hardware);
- the pipeline cannot tell us whether the model was called (no totals: we do not guess).
If the database is really down, the retry fails and the caller gets the `503` as before: one extra
attempt, not a loop.

**Reading speed and writing speed.** Ollama reports how long it spent reading the prompt and writing
the reply. The gateway now keeps them (`Completion.prefill_s`, `decode_s`; `None` means "not
reported", never zero). Totals are kept as tokens and seconds *together*, only for calls that
reported them, so the speed is never computed from a mix of timed and untimed calls. Metrics:
`bfs_model_prefill_{tokens,seconds}_total` and `bfs_model_decode_{tokens,seconds}_total`; speed is
`rate(tokens) / rate(seconds)` in Prometheus. `/status` shows `prefill_tokens_per_s` and
`decode_tokens_per_s` (`null` until something has been timed). A hosted model that reports no split
leaves these empty; the blended figure from 4-8a still works there.

**Limits.**
- Ollama can report a small prompt count when part of the prompt was cached from the previous call,
  which makes the reading speed look low or high `[to verify]` on this setup. Decode speed is not
  affected.
- The retry hides one stale connection from the caller but not from the operator: it is logged as
  `retrying once on a fresh connection`.
- Readiness now fails when the database blips. With one replica that changes little (questions fail
  either way), and it makes the alert truthful.

## 23. Slice 4-8b: Prometheus and Grafana on kind

**Why.** Slice 4-8a made the service report numbers. Numbers nobody looks at do not run a service. This
slice adds the two standard tools that collect them and show them: Prometheus keeps the history (it
asks the service for its numbers every 15 seconds), Grafana draws it. Alert rules say in advance what
"something is wrong" means, so it is decided calmly and not at 2 a.m.

**Versions chosen (checked 2026-12-09, `[to verify]` that the tags exist when you pull them).**
- Prometheus **3.13.5**: 3.13 is the long-term-support line, with security fixes to 2027-07-31. A bank
  pilot should not have to upgrade every six weeks. Source: endoflife.date, a stored copy. 3.13.6
  (released 2026-12-04, with Go and dependency security fixes) was not yet on Docker Hub, Quay or GHCR
  when checked on 2026-12-09, so 3.13.5 is pinned. See finding F-30.
- Grafana **13.3.2**: supported to 2027-07-20. Grafana has no long-term line, so expect to move it.
- Both images are pinned by digest, as in slice 4-7. The tag is there so a person can read it.

**What is where.**

| File | What it is |
|---|---|
| `deploy/observability/prometheus/prometheus.yml` | What to scrape, how often, and the key (read from a file, never written down) |
| `deploy/observability/prometheus/rules.yml` | Eight alert rules, each with what, why and where to look first |
| `deploy/observability/grafana/datasources/datasource.yml` | The one data source: Prometheus |
| `deploy/observability/grafana/dashboards/` | The dashboard as a JSON file, and the file that tells Grafana to load it |
| `deploy/k8s/observability/prometheus.yaml`, `grafana.yaml` | The two Deployments and Services, hardened like the app |
| `deploy/k8s/observability/networkpolicy.yaml` | Who may talk to them |
| `tests/test_observability.py` | Checks all of the above, with no cluster |

**Choices worth defending.**
- *The dashboard is code.* The JSON file is the only copy; Grafana is told not to keep browser edits. A
  reviewer reads a change as a diff, and a deleted dashboard comes back on the next apply.
- *Every alert and panel is checked against the metrics the service really exposes* (a test). A renamed
  metric breaks the build instead of silently emptying a graph.
- *The scrape key comes from the existing Secret `bfs-api`*, mounted read-only as a file. Prometheus
  needs no second copy of it and the key is in no ConfigMap.
- *Nothing leaves the cluster.* Grafana's update checks, usage reports and news feed are off, and
  its network rule allows only Prometheus and name lookups. Prometheus may reach only the service.
- *The alert for slow answers is expected to fire on this hardware.* The target is 10 seconds and the
  local model needs about 13 to 20. That is the M3 result, shown on the dashboard, not a defect.

**Run it (PowerShell, from the repo root).**

1. Get and record the digests, as you did for Trivy. Use the first `Digest:` line of each:

```powershell
docker pull prom/prometheus:v3.13.5
docker buildx imagetools inspect prom/prometheus:v3.13.5
docker pull grafana/grafana:13.3.2
docker buildx imagetools inspect grafana/grafana:13.3.2
```

2. Apply the slice, passing the two digests: `& $py <path>\apply_phase4_slice8b.py --prometheus-digest sha256:... --grafana-digest sha256:...`
3. Check the alert rules and the configuration with Prometheus's own checker:

```powershell
docker run --rm -v "${PWD}/deploy/observability/prometheus:/p:ro" --entrypoint promtool prom/prometheus:v3.13.5 check rules /p/rules.yml
```

4. Create the Grafana password (a Secret, never a file) and load the configuration:

```powershell
$b = New-Object byte[] 24; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
$gp = [Convert]::ToBase64String($b)
kubectl create secret generic bfs-grafana --from-literal=admin-password=$gp
$gp   # store it in your password manager now; it can be read back from the Secret later
kubectl create configmap bfs-prometheus-config --from-file=deploy/observability/prometheus --dry-run=client -o yaml | kubectl apply -f -
kubectl create configmap bfs-grafana-datasources --from-file=deploy/observability/grafana/datasources --dry-run=client -o yaml | kubectl apply -f -
kubectl create configmap bfs-grafana-dashboards --from-file=deploy/observability/grafana/dashboards --dry-run=client -o yaml | kubectl apply -f -
```

5. Start both and open them:

```powershell
kubectl apply -f deploy/k8s/observability/
kubectl rollout status deploy/bfs-prometheus
kubectl rollout status deploy/bfs-grafana
kubectl port-forward svc/bfs-prometheus 9090:9090     # one terminal
kubectl port-forward svc/bfs-grafana 3000:3000        # another terminal
```

**What to see.** Prometheus, `http://localhost:9090/targets`: `bfs-reg-copilot` is UP. The Alerts page
lists the eight rules. Grafana, `http://localhost:3000` (user `admin`, the password above): the
dashboard "BFS Reg Copilot - service overview". Ask two questions through the service; the panels fill.
Then break it on purpose: scale Postgres to 0 and wait three minutes. `BfsNotReady` fires, the Ready tile
turns red, and the alerts table lists it. Scale Postgres back and it clears.

**Changing something later.** Edit the file, then repeat the matching `kubectl create configmap ... |
kubectl apply` line and `kubectl rollout restart deploy/bfs-prometheus` (or `bfs-grafana`).

**Findings.**
- **F-26: no Alertmanager.** Alerts exist and are visible, but nothing sends them to a person. A real
  deployment routes them to the bank's on-call tool. Left to the cloud design document, because the
  receiver is a bank choice.
- **F-27: the scrape target is one Service.** With several replicas each scrape would reach a different
  pod and the graphs would mix them. At that point scrape pods individually. Today there is one pod.
- **F-28: history is lost when the Prometheus pod is replaced** (the data volume is temporary). Fine for
  kind; production needs a persistent volume or a managed service.
- **F-30: Prometheus is one patch behind.** 3.13.6 fixes a Go `net/http` vulnerability, several
  dependency vulnerabilities and an open redirect in the web page; 3.13.5 does not. The risk is limited
  here: Prometheus has no external address (ClusterIP only, reached by port-forward), its network rule
  admits only Grafana, and the admin and lifecycle endpoints are off (a test checks it). **Action:** when
  3.13.6 appears on Docker Hub, take its first `Digest:` line, change the tag and digest in
  `deploy/k8s/observability/prometheus.yaml` and apply. Run the image scan from section 21 against the
  pinned image first if you want evidence rather than reasoning.
- **F-29: the image tags were checked against a stored copy of the release pages.** The digest you
  verify at step 1 is what is actually trusted.

**Limits.** Grafana runs with a read-only root filesystem and no plugins; if a future Grafana version
needs another writable folder, the symptom is a crash-looping pod and the fix is one more temporary
volume. Network rules do nothing on a cluster without a policy-enforcing network plugin (section 19).

**What to say to a tech lead.** "Prometheus collects the service's numbers and Grafana shows them on one
dashboard that lives in the repository. Eight alert rules say what is wrong, why it matters and where to
look. Everything is pinned by digest, runs as non-root, and can reach only what it needs."

## 24. Slice 4-8c: the canary

**Why.** The dashboard from 4-8b says the service is up, fast and not erroring. A service can be all
three and still be wrong: a changed corpus, a different model build or a broken retrieval step all
produce confident, cited, fast, *worse* answers. Nothing in the health numbers shows that. A canary
(the bird miners carried to detect bad air) asks a few questions with known good behaviour, on a
schedule, and says when the behaviour changes.

**What it is.** A small program (`python -m bfs_reg_copilot.canary`) in its own pod, using the same
image as the service. Every six hours it sends ten questions to the service, 35 seconds apart (the
service allows two a minute), and exposes the result as metrics on port 9100, which Prometheus
scrapes. The ten questions are in `deploy/observability/canary/items.json`: seven answerable (one
from each of the seven source pages) and three the corpus cannot answer (a US rule, a central-bank
rate, a capital ratio).

**How a question is judged: mechanically, with no model as the judge.**
- Answerable: pass if the service answers *and cites the passage the gold set names*.
- Cannot be answered: pass if the service refuses.
- Three results, kept apart. `pass`; `fail` (it replied and the reply was wrong); `error` (no usable
  reply: unreachable, wrong key, rate limited, busy). Errors are not counted against quality, because
  a service that is down is an availability problem the other alerts already cover.

**What this does not do.** It does not grade the wording of an answer. It detects that the pipeline
still finds the right passage and still refuses what it should. A subtle quality drop inside a correct
citation will not show. The full gold-set run remains the instrument for that.

**Choices worth defending.**
- *Dev split only.* The holdout questions are never used for routine monitoring, so they stay unseen
  for the final measurement. A test checks the shipped items against the gold file.
- *The chunk ids are content hashes.* If the corpus is re-ingested and a page changed, the canary's
  expected passages no longer exist and the canary fails. That is intended: it is the signal that the
  corpus moved and the items must be re-baselined deliberately, not silently.
- *Six hours, not one.* The service answers one question at a time, so a pass (under ten minutes)
  makes real users wait. See finding F-31.
- *Same key, read from the same Secret.* No new credential.

**Run it (PowerShell, from the repo root).**

```powershell
# Rebuild the image if the code is new, because the canary runs the service's image:
docker build --build-arg UV_VERSION=$uv -t bfs-reg-copilot:dev .
kind load docker-image bfs-reg-copilot:dev --name bfs
kubectl rollout restart deploy/bfs-bfs-reg-copilot
kubectl create configmap bfs-canary-items --from-file=deploy/observability/canary/items.json --dry-run=client -o yaml | kubectl apply -f -
kubectl create configmap bfs-prometheus-config --from-file=deploy/observability/prometheus --dry-run=client -o yaml | kubectl apply -f -
kubectl create configmap bfs-grafana-dashboards --from-file=deploy/observability/grafana/dashboards --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f deploy/k8s/observability/
kubectl rollout restart deploy/bfs-prometheus
kubectl rollout restart deploy/bfs-grafana
kubectl rollout status deploy/bfs-canary
```

The first pass starts one minute after the pod starts and takes about ten minutes. Watch it:
`kubectl logs deploy/bfs-canary -f` prints one line per question (`result=pass detail=ok seconds=21.3`).
Then look at the Canary row of the dashboard, and at `http://localhost:9090/alerts`.

**The first pass is the baseline, and it may not be perfect.** The ten items were chosen from the
gold set, not from a run of this pipeline, so one or two may fail on the first pass. That is a finding
about the pipeline or the item, to be understood and recorded, not hidden by swapping the item.

**Findings.**
- **F-31: a canary pass competes with real users.** The service handles one question at a time, so
  during a pass (under ten minutes) a user's question may wait for its turn or receive "busy". The
  canary's questions also appear in the service's own request, latency and token numbers. Acceptable for
  a pilot with no live users; before real use, either send canary traffic with a marker the service
  records separately, or run the canary against a second copy of the service.
- **F-32: the canary has no memory of its own.** Its numbers reset when its pod restarts; Prometheus
  keeps the history. The alert for a stale canary (no pass for 13 hours) covers a canary that stopped.

**What to say to a tech lead.** "Health says it is fast and up. The canary says it is still right: ten
fixed questions every six hours, checked by rule, not by another model, and an alert when it stops
finding the right passage or stops refusing what it should."

**F-33 - the canary would not start (found live).** A Service named `bfs-canary`
makes Kubernetes put `BFS_CANARY_PORT=tcp://10.x.x.x:9100` into every pod in the
namespace. The canary read that name as its own port setting and stopped with
"BFS_CANARY_PORT must be a number". Fixed twice: the setting is now
`BFS_CANARY_METRICS_PORT`, and the pod sets `enableServiceLinks: false`, so
Kubernetes stops injecting those variables. The tests did not catch it because
they do not run inside Kubernetes. Lesson: a name that works on a laptop can be
taken by the platform.

**F-34 - the canary's first pass: 7 of 10 (found live, 2026-12-09).** All three refusal questions
passed: nothing was answered that should have been refused. Four of the seven answerable questions
passed. Three failed with `wrong_passage`: **G-E23-003** (how E-23 defines a model), **G-E21-002**
(E-21 "critical operations") and **G-RBA-D03** (representative for service). The service answered
each, but cited none of the passages the gold set names. A live check of G-E23-003 cited `s011`
(Model Inventory) and `s016` (Model User) instead of `s005`, and the cited ids carried the same
document hash as the gold id, so this is not an id mismatch. The Phase 3b record (docs/22) already
lists the three as retrieval misses: G-E23-003 was not in the top 5 and no variant moved it;
G-E21-002's gold passage sat at rank 5, the last slot; G-RBA-D03 was at rank 8. Which retrieval
setup the live service runs was not checked `[to verify]`. The canary therefore reproduced three
documented misses on the running system. Retrieval is not changed in Phase 4: Phase 3b showed that
changes move failures between items.

**What changed in the canary (fix 2).** The three questions are marked `known_gap`, each with a
reason that points here. Only answerable questions can be marked: a refusal that fails is a safety
finding and is never excused. The pass ratio that the alert uses now leaves the known gaps out, and
`BfsCanaryQualityDrop` fires when any other question fails (`bfs_canary_pass_ratio < 1`; the earlier
0.8 would have let one regression through among seven questions). A second number,
`bfs_canary_pass_ratio_all`, counts everything and sits beside it on the dashboard, so the gaps stay
visible (70% at this baseline). A test fails if a known gap has no record in this document. When a
gap is fixed, its flag is removed by hand; nothing removes it silently.

**F-35 - a wrong answer with verified citations.** For G-E23-003 the service said a model is "a unit
or units that rely on the model's outputs", which is the definition of a model *user*, and the
response reported `unverified_citations: 0`. As understood, that check confirms the cited passages
are real and were retrieved `[to verify]`; it does not check that they answer the question. A
fluent, cited, wrong definition is the risk a regulated user cannot see. It is why the Phase 5 shadow
pilot keeps a human reviewer, and why abstaining on weak evidence is a design option to weigh there.
