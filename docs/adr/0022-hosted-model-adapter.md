# ADR-0022: A hosted-model adapter behind the gateway, off by default and fail-closed

- Status: Proposed
- Date: 2026-12-08
- Deciders: Project owner

## Context

Every result so far (rc-1, rc-2) was measured with one generator, `qwen2.5:7b`, running locally. A
bank is unlikely to run a 7B model on a laptop, and the local setup answers in 23 to 25 seconds
against an M3 target of under 10 (p95). Slice 4-6 makes a hosted model *possible* without making it
the default. Per the owner's decision, it is built and tested against a fake hosted server only: no
real provider is called, no key is created and no text is sent anywhere.

## Decision

1. **One more adapter behind `LLMGateway`** (`HostedGateway`), for providers that offer the common
   OpenAI-style chat API (`POST {base}/chat/completions`, bearer key, JSON-schema response format).
   The pipeline, guard, prompts and evaluation code are unchanged (ADR-0018 point 1).
2. **Off by default.** `BFS_LLM_PROVIDER` is `ollama` unless set. A mistyped value is an error, never
   a quiet fall-back to the local model, because the two are different evidence (docs/25, F-2).
3. **Fail closed, before the first request.** A hosted model starts only with a base URL, a model, a
   key and a reviewed-models list; the model must be on that list; the URL must be https (http only
   for this machine, so tests can run), without credentials or a query; the key must be a single
   token. Any failure stops the server from starting (exit 2), and the chart refuses to render.
4. **The key is a Secret, never a value:** `secretKeyRef` with `optional: false`. It is held in
   memory, never logged, never in `describe()`, `/status`, `/metrics` or an error message.
5. **No redirects.** A redirect could carry the key to another host.
6. **Errors do not echo the reply.** A failed call reports the HTTP status, not the provider's body,
   which can contain the prompt.
7. **Readiness makes no provider call.** Probes run every 10 seconds; a call each time would cost
   money and send data. The consequence is that a provider outage does not turn `/ready` red: it
   shows as failed questions (503 `dependency_unavailable`) and, from slice 4-8, in the canary.
8. **The approval record is the reviewed list.** A model is usable only if it is named in
   `reviewedModels` (Helm values, under change control), which must be backed by an I-14 licence and
   model-risk entry. The adapter cannot check that the review happened; a reviewer must.
9. **Egress is opened per provider type, by port.** With a hosted model the chart adds one outbound
   rule (TCP 443). It cannot name the provider's address, so it is wider than the local rule.

## What leaves the boundary

Every question and the retrieved passages (public regulatory text) go to the provider on every
call. The *question* is the sensitive part: a user may type confidential context into it. Before a
real provider is used, the bank must decide: data residency (region), retention and training terms,
whether prompts are logged by the provider, and whether a private endpoint is required. None of this
is verified here. The embedding of the question stays local (bge-m3 through Ollama).

## Alternatives considered

| Option | Why not now |
|---|---|
| LiteLLM as a proxy (ADR-0006) | A sound route for several providers and budgets, and Azure OpenAI's path and headers differ from this adapter. Not built because there is one adapter to test and no provider chosen. Revisit when a real provider is chosen |
| Provider SDKs in the code | Spreads provider details through the code; the gateway interface exists to avoid that |
| Calling the provider in `check_ready` | Costs money and sends data every 10 seconds; see point 7 |
| Putting the approved model list in code | Safer against a config slip, but a code release per model; the chart's values are already the change-controlled place |

## Consequences

- **Not done, and must be before a hosted model is used for anything real:** run the dev gates on
  that model (M1, M2, M5, M6; docs/22 rules), record its licence and model-risk entries (I-14), and
  decide the label (a new candidate, not rc-2). The eval command still builds its own local
  gateway; running the gates on a hosted model needs a small change to it, to be made then.
- `strict` JSON-schema mode is requested; providers differ in what they accept. `[to verify]` with
  the chosen provider. A provider that rejects the schema fails visibly (503), not silently.
- `max_tokens` is used for the output limit; some providers have renamed it. `[to verify]`.
- Latency and cost per question for a hosted model are unmeasured (M3, M7). The fake server says
  nothing about either.
- `BFS_LLM_PROVIDER` also affects any command that builds the pipeline from the environment, such as
  an evaluation run. The model and endpoint host are written into the run's settings, so it is
  visible, but evidence runs should be made with the variable unset.
