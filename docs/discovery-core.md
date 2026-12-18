# Discovery Core — WBS-8.3

Tracking issue: #125

## 1. Scope

This implementation provides an independently deployable Discovery
matching core for SynapseITU.

Related requirements:

- FR-40: CV-summary-based discovery.
- FR-41: Interest-based discovery.
- FR-42: Independent Discovery feature control.
- NFR-07: Personal-data protection.
- NFR-17: Embedding timeout and fallback.
- NFR-27: Independent service architecture.
- US-35, US-36 and UC-08.

This document describes the standalone implementation and its
verification evidence. It does not claim completion of production
integration or frontend acceptance.

## 2. Architecture

The Discovery application is separated from the main backend.

| Component | Responsibility |
|---|---|
| models.py | Request and response contracts |
| ports.py | Data-access and feature-switch interfaces |
| privacy.py | Search-text minimization and validation |
| ranking.py | Semantic and lexical retrieval |
| service.py | Discovery orchestration and processing authorization |
| recipient.py | Restricted local embedding recipient |
| api.py | HTTP endpoints and authorization |
| main.py | Independent ASGI application |

The service consumes explicitly injected interfaces for:

- Ready CV summaries.
- Stored profile interests.
- Published opportunity candidates.
- Administrative feature switches.
- Embedding generation.
- Explicit current-source and embedding-recipient authorization.

Discovery does not directly access another module's database tables.

No production repositories, simulated authentication or real
student records are installed in the default application.

## 3. Discovery behavior

### 3.1 CV-summary-based discovery

The service obtains structured skills and interests from the
student's ready CV summary and uses them as retrieval terms.

A missing ready summary produces the no_cv_summary outcome.

### 3.2 Interest-based discovery

Stored profile interests take precedence. When these are empty,
the service attempts to obtain interests from a ready CV summary.

When neither source provides usable interests, the service returns
the no_interests outcome.

### 3.3 Opportunity visibility

Previously published open, closed and archived opportunities are
eligible for Discovery retrieval.

Draft and unpublished opportunities are excluded before ranking
and before embedding-provider dispatch.

Discovery is not an eligibility decision mechanism. It does not
guarantee that a student satisfies an opportunity's application
requirements.

### 3.4 Semantic retrieval

The standalone implementation uses:

- The shared WBS-14.5 embedding client.
- 1,024-dimensional normalized embedding vectors.
- Cosine similarity.
- A provisional inclusive similarity threshold of 0.50.
- Deterministic tie-breaking using opportunity identifiers.
- A four-second embedding time budget.

A valid semantic search with no sufficiently similar candidates
returns an empty result rather than forcing a lexical match.

### 3.5 Lexical fallback

When an authorized embedding request fails with an expected provider
error or timeout, Discovery may fall back to deterministic lexical
ranking after fresh authorization checks. Authorization denial or
unavailability is not an ordinary provider failure and does not
authorize lexical fallback.

The lexical implementation performs boundary-aware matching and
basic Turkish character normalization.

This standalone fallback is not PostgreSQL full-text search.
It does not provide general synonym expansion or translation.

## 4. HTTP API

Discovery exposes its own FastAPI application.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /health | Process liveness |
| POST | /discovery/search | CV-summary-based retrieval |
| POST | /discovery/interests | Interest-based retrieval |

Search endpoints require an authenticated, verified, non-suspended
student.

Identity is obtained through the shared authentication dependency.
Client-supplied identity headers do not authenticate requests.

The CV search endpoint accepts an optional limit between 1 and 20,
with a default of 10.

### 4.1 Response outcomes

- ok
- empty
- no_interests
- no_cv_summary
- switch_off

Retrieval modes:

- similarity
- full_text

No-search outcomes have no retrieval mode.

The strict boolean coverage_degraded defaults to false. It is true
for successful or empty searches that exclude unsafe visible documents.
It cannot be true for inactive outcomes. A wholly unsafe visible
catalogue remains unavailable rather than reporting an ordinary empty
result. Frontend consumers must distinguish degraded coverage from
complete no-match results.

Results contain opportunity identifiers, titles, institution names,
publication status, deadlines when available and detail links.

### 4.2 Failure behavior

- 401: Authentication required.
- 403: Insufficient authorization.
- 422: Invalid search request.
- 503: Unconfigured service, rejected unsafe search data, exhausted
  capacity, or unavailable processing/recipient authorization.
- 500: Unexpected internal failure.

The default application fails closed when authentication or
production service dependencies have not been configured.

All Discovery HTTP responses passing through its cache boundary
use Cache-Control: no-store.

## 5. Security and privacy

Implemented controls include:

- Shared authentication and verified-student authorization.
- Exclusion of unpublished and draft opportunities.
- Rejection of detected contact information and unsafe search text.
- Bounded search terms and provider-bound document fields.
- No full CV document in the Discovery embedding request.
- No explicit student or opportunity identifiers in the tested
  embedding request payloads.
- Sanitized unexpected HTTP error responses.
- Containment of unexpected exceptions before response start.
- Sanitized post-response-start exception propagation.
- Preservation of asynchronous cancellation.
- Prevention of duplicate HTTP responses.
- Non-root container execution.

Mock HTTP transport tests inspect actual serialized embedding
requests and verify exclusion of nonpublic opportunity content
and rejection of the tested unsafe contact data before dispatch.

These controls are defense-in-depth measures, not a comprehensive
personal-data detection or anonymization guarantee.

Unsafe visible opportunities are excluded individually from both
semantic and lexical ranking. Mixed catalogues report degraded coverage.
Wholly unsafe visible catalogues remain unavailable. Duplicate visible
identifiers still fail as catalogue-integrity errors. Diagnostics report
aggregate exclusion counts without document contents or identifiers.
The opportunity owner must approve the production public-text policy.

The application does not guarantee that third-party libraries,
upstream telemetry systems or providers never log personal data.

## 6. Shared embedding-client hardening

Discovery provider-boundary testing identified two reproducible
failure cases in the existing WBS-14.5 embedding infrastructure:

- Invalid JSON escaping as JSONDecodeError.
- Nonnumeric vector components escaping as TypeError.

The shared embedding client was hardened to convert unusable
provider responses into AIResponseError.

Additional validation covers:

- Invalid JSON and encoding.
- Invalid response and vector containers.
- Nonnumeric and boolean components.
- Nonfinite numeric components.
- Numerically stable vector normalization.
- Response cardinality.
- Unique integer indices in the expected range.
- Nonnegative integer prompt-token counts.
- Correct reporting of unsuccessful vector processing.

Existing zero-vector behavior is preserved at the shared-client
boundary. Discovery applies its own zero-vector rejection.

Missing or null usage metadata remains compatible with providers
that do not supply usage information.

The shared HTTP helper and LLM gateway are unchanged.

These changes affect shared infrastructure and require review by
the WBS-14.5 owner before integration.

## 7. Independent deployment

Discovery has a separate ASGI entry point:

    app.discovery.main:app

Run from backend/:

    uv run --locked uvicorn app.discovery.main:app --host 127.0.0.1 --port 8001

The backend Dockerfile provides:

- test: Existing lint, format and test stage.
- runtime-base: Shared production dependencies and non-root user.
- discovery: Independent Discovery runtime.
- runtime: Existing default backend runtime.

Build from the repository root:

    docker build -f backend/Dockerfile --target discovery -t synapseitu-discovery:local .

Start the container:

    docker run --rm -p 127.0.0.1:8001:8001 synapseitu-discovery:local

Health endpoint:

    http://127.0.0.1:8001/health

Swagger documentation:

    http://127.0.0.1:8001/docs

The main backend remains on port 8000 by default.

Container smoke testing verified:

- Independent application startup.
- Separate OpenAPI contracts.
- Healthy runtime containers.
- Non-root UID 1001.
- Anonymous and forged-header authorization rejection.
- Cache-control protection.
- Main backend health after Discovery termination.
- Continued reachability of the main AI Search endpoint.

The health endpoint represents process liveness, not complete
production integration readiness.

## 8. Automated verification

Historical baseline verified on December 10, 2026.
See Section 12 for the integrated December 11 correction evidence:

| Test category | Passed |
|---|---:|
| Model contracts | 54 |
| Data-access boundaries | 35 |
| Privacy preparation | 58 |
| Lexical ranking | 47 |
| Semantic ranking and timeout | 52 |
| Service orchestration | 36 |
| HTTP API and authorization | 60 |
| Independent application | 33 |
| ASGI error containment | 6 |
| Outbound provider boundary | 6 |
| Dedicated Discovery total | 387 |
| New shared embedding hardening | 24 |

The existing shared embedding suite also passed all 11 tests.

Full PostgreSQL-enabled backend regression:

- 826 passed.
- Zero failed.
- Zero skipped.
- Execution time: 48.50 seconds.

Repository-wide Ruff checks passed.
All 114 Python files checked were correctly formatted.

Run from backend/:

    uv run --locked ruff check . ../tests/backend
    uv run --locked ruff format --check . ../tests/backend
    uv run --locked python -m pytest -q

On PowerShell, enable the existing PostgreSQL integration tests
with:

    $env:SYNAPSEITU_TEST_POSTGRES = "1"
    uv run --locked python -m pytest -q -rs
    Remove-Item Env:SYNAPSEITU_TEST_POSTGRES

The local Compose database must be running.

## 9. Historical live synthetic embedding evaluation

These measurements precede the December 11 authorization, resource
and restricted-recipient corrections. They are not new measurements
of the corrected service or its per-dispatch HTTP-client lifecycle.

### 9.1 Environment

- Ollama version: 0.40.21.
- Model: qwen3-embedding:0.6b.
- Model identifier: ac6da0dfba84.
- Quantization: Q8_0.
- Embedding dimensions: 1,024.
- Provider endpoint: http://127.0.0.1:11434/v1/embeddings.
- Observed model placement: 100% GPU.
- Observed loaded model footprint: 1.2 GB.
- Embedding time budget: 4 seconds.
- Similarity threshold: 0.50.

The evaluation uses eight synthetic opportunity records, including
six public records and two nonpublic records, and eight manually
specified synthetic relevance scenarios.

No real CV or student data is used.

### 9.2 Reproduction

Ensure local Ollama is running and the embedding model is available.

    ollama list

If necessary:

    ollama pull qwen3-embedding:0.6b

Run from backend/:

    uv run --locked python -m evaluation.discovery_live --rounds 2

Warm-model measurements require successful inference through the
OpenAI-compatible endpoint before running the evaluation.

The runner explicitly uses the loopback provider address and
disables environment-derived HTTP proxy configuration and
redirect following.

### 9.3 Results

| Metric | Lexical baseline | Initial live | Warm live | Hardened live |
|---|---:|---:|---:|---:|
| Searches | 8 | 16 | 16 | 16 |
| Semantic completions | N/A | 0 | 16 | 16 |
| Lexical fallbacks | N/A | 16 | 0 | 0 |
| Exact result sets | 6 | 12 | 12 | 12 |
| Relevant top result | 71.4% | 71.4% | 85.7% | 85.7% |
| Mean recall | 71.4% | 71.4% | 78.6% | 78.6% |
| Mean precision | 100% | 100% | 100% | 100% |
| Mean latency | 0.001s | 4.012s | 0.244s | 0.246s |
| Reported input tokens | 0 | 0 | 2144 | 2144 |
| Nonpublic result exposure | 0 | 0 | 0 | 0 |

Precision is averaged over nonempty responses.
Recall is averaged over cases with relevant opportunities.
Top-result relevance excludes the no-match scenario.

The hardened evaluation had a median latency of 0.223 seconds
and a maximum latency of 0.596 seconds.

The final shared embedding-client changes preserved the measured
retrieval behavior on this synthetic dataset.

### 9.4 Initialization findings

The initial evaluation completed no semantic searches within the
four-second budget.

A separate direct Ollama diagnostic observed:

- Total request latency: 44.814 seconds.
- Provider model loading duration: 44.730 seconds.
- Remaining provider processing: approximately 24.3 milliseconds.

An OpenAI-compatible endpoint diagnostic subsequently measured
23.644 seconds for its first request and approximately 52 and
47 milliseconds for the next two requests.

After successful warm-up, all 16 semantic searches completed
within the configured budget in both warm evaluations.

Provider readiness and warm-up require infrastructure coordination.
The four-second application budget remains unchanged.

### 9.5 Known retrieval limitations

- D02: Semantic retrieval correctly associates autonomous vehicles
  with autonomous driving and robotics.
- D05: The Turkish query "Makine öğrenmesi" misses the English
  machine learning opportunity.
- D07: The combined Python and machine learning query retrieves
  only the Python opportunity.

The threshold remains provisional and was not tuned to these
eight scenarios.

This evaluation does not establish general retrieval accuracy,
production latency, concurrency capacity or complete multilingual
retrieval support.

### 9.6 Runtime token accounting

Across the three evaluation runs:

- 48 provider-assisted searches.
- 80 attempted embedding calls.
- 64 completed provider batches.
- 4,288 reported embedding input tokens.

These totals exclude separate warm-up and diagnostic requests.
Unsuccessful calls may have consumed unreported tokens.

Runtime model tokens are distinct from AI-assisted development
tokens.

## 10. Production integration blockers

The standalone implementation is not a completed production
Discovery feature.

Remaining work includes:

1. Real authentication and trusted cross-service identity propagation.
2. Production CV-summary and profile-interest adapters.
3. Production opportunity access through owner-provided interfaces.
4. Production administrative feature-switch integration.
5. Authoritative consent and source-revision adapters, approved
   production provider destinations, and verified deployment telemetry.
6. Shared authorization and erasure fences for consent withdrawal,
   account invalidation, source replacement and already-admitted work.
7. Opportunity-owner approval of safe public-text preparation and
   degraded-coverage handling.
8. Scalable public opportunity embedding retrieval and storage.
9. Provider readiness, warm-up and operational monitoring.
10. Bilingual frontend integration, feature visibility, degraded
    coverage, and end-to-end independent failure acceptance testing.
11. Broader multilingual, retrieval-quality and load evaluation.
12. Shared embedding infrastructure review.

The standalone implementation re-embeds bounded candidate batches
for each semantic search. This is not a scalable production indexing
strategy. Reusable public-document embeddings, content revisions,
model identity, stale-index handling and shared provider capacity
remain coordinated integration responsibilities.

Discovery does not persist student query embeddings or introduce
new database migrations.

Issue #125 should remain open until the remaining integration
and acceptance requirements are satisfied.

## 11. AI-assisted development disclosure

Development tool: ChatGPT GPT-6.2.

AI assistance included:

- Architecture and contract implementation.
- Matching and privacy logic.
- Automated regression tests.
- HTTP and container implementation.
- Evaluation harness and synthetic relevance cases.
- Exception containment and embedding hardening.
- Technical documentation.

Human contributor responsibilities included:

- Local implementation and file review.
- RED/GREEN test execution.
- Lint and formatting verification.
- Docker and PostgreSQL regression execution.
- Real-model evaluation and diagnostics.
- Git diff inspection and commit management.

Identified and corrected issues included:

- Duplicate ranking implementation during file editing.
- Incorrect PowerShell working directory.
- PowerShell JSON command-line quoting.
- Unexpected exception propagation.
- Malformed embedding JSON and numeric components.
- Invalid provider indices and usage metadata.

Actual human review effort must be recorded by the contributor.
Development token counts are unavailable.

The runtime evaluation token counts are recorded separately
in Section 9.6.

## 12. December 11 security correction

Review reference:
https://github.com/yalcinfu22/SynapseITU/pull/126#pullrequestreview-6274277072

Correction checkpoint:
103be3882fc21a6262c04d98b17ef546247fe5bf

Integrated dev revision:
662e3b3c706b7c55e3a55c04451777dbad6c0ec4

Verified local merge:
0cc37dedc7c25297a82fe5bd96c352730c55b8ec

### 12.1 Dispatch authorization

The feature switch is read freshly before each query or document
embedding dispatch, including subsequent document batches.
Observed disablement stops additional dispatches and suppresses
the result even if the feature is subsequently re-enabled.

An authorization-read failure is not treated as an ordinary provider
failure. A final result check alone is not a dispatch fence.
Already-admitted provider work cannot be recalled by these checks.

### 12.2 Standalone resource budgets

| Resource | Provisional limit |
|---|---:|
| Visible candidate records | 128 |
| Raw catalogue records (defensive scan bound) | 4096 |
| Concurrent requests per service instance | 4 |
| Documents per embedding batch | 16 |
| Raw term length | 512 characters |
| Raw title or institution length | 1024 characters |
| Raw description length | 8192 characters |
| Ranking vector dimension limit | 4096 |
| Returned opportunity limit | 20 |
| Shared semantic embedding budget | 4 seconds |
| Individual processing-policy decision | 2 seconds |

Capacity exhaustion is explicit unavailability, not a silently
truncated catalogue. Admission slots are released on failure and
cancellation. Semantic ranking does not publish incomplete batches
as complete semantic results.

The limits bound standalone preparation and ranking work; they do
not bound allocations already performed by upstream repositories,
provider response decoding, or deployment-wide concurrency.

### 12.3 Catalogue isolation

Only expected UnsafeSearchText failures are isolated at individual
visible-document preparation boundaries. Rejected documents do not
enter either semantic ranking or lexical fallback.

Mixed catalogues carry coverage_degraded=true, including when no
safe document matches. All-unsafe catalogues still produce sanitized
HTTP 503 responses. Nonpublic records do not count as degraded
coverage. Unexpected failures and duplicate identifiers propagate.

The response contract addition requires frontend and opportunity-owner
coordination. Contact and URL filtering is not anonymization.

### 12.4 Processing authorization

DiscoveryService requires an explicit processing policy before
accessing student sources. Missing, denied, malformed or unavailable
decisions fail closed.

The policy receives the owner identity, source kind and exact prepared
terms. CV-summary fallback requires authorization separate from the
profile-interest source. Both the observed empty profile source and
the fallback source are checked again.

Source and embedding permissions are checked before additional
dispatches, provider fallback and release of ranked results.
Authorization errors produce sanitized, non-cacheable HTTP 503
responses with code discovery_processing_unavailable.

Synthetic policy adapters exist only in tests. No authoritative
production consent implementation is supplied by this correction.
The policy must bind current account status, consent revision,
source revision, ownership and permitted values. The standalone
interface does not itself prove revision identity or establish an
atomic distributed authorization or erasure fence.

### 12.5 Restricted embedding recipient

Mounted Discovery services reject arbitrary embedding adapters.
The restricted LocalDiscoveryEmbedder uses AISettings.from_env()
and the shared build_embedding_client factory.

- Base URL and model: shared AI environment configuration.
- Exact URL/model pairs: DISCOVERY_EMBEDDING_ALLOWED_RECIPIENTS,
  a JSON array of two-string arrays.
- Default recipients: localhost and loopback with the shared default model.
- API key: empty in the standalone adapter.
- Dimensions: shared database-column size, currently 1024.
- Per-call timeout: shared embedding environment configuration.
- Semantic ranking deadline: four seconds.
- Application-owned fresh HTTP client per dispatch.
- Environment proxy configuration disabled.
- Redirect following disabled.
- No injected clients or custom usage sinks.
- Shared metadata-only usage logging.
- No automatic alternate-provider dispatch.

Mock HTTP regressions verify actual serialized request payloads,
denied recipients, redirect containment, configuration changes and
the tested telemetry boundary.

The configured recipient allow-list is a deployment trust
boundary, not consent or proof of provider identity. Host and
container-network aliases require explicit allow-list approval.

For example, a synthetic Docker development configuration may use:

    EMBEDDING_BASE_URL=http://ollama:11434/v1
    EMBEDDING_MODEL=qwen3-embedding:0.6b
    DISCOVERY_EMBEDDING_ALLOWED_RECIPIENTS=[["http://ollama:11434/v1","qwen3-embedding:0.6b"]]

This configuration does not authorize real student data processing.
Provider retention, forwarding, log routing, trusted network
identity and current source consent remain activation gates.

No real student records were used. No production processing adapter
or new database migration was introduced.

### 12.6 RED/GREEN evidence

| Correction area | Original RED | Supplementary/control cases | Total GREEN |
|---|---:|---:|---:|
| Dispatch authorization | 6 | 7 | 13 |
| Resource bounds | 9 | 13 | 22 |
| Catalogue isolation | 12 | 19 | 31 |
| Processing authorization | 23 | 21 | 44 |
| Recipient boundary | 16 | 15 | 31 |
| Total | 66 | 75 | 141 |

Catalogue isolation supplementary/control cases include five
existing-behavior controls that passed during the RED run.

Final correction checkpoint scope: 12 files, 2068 insertions,
60 deletions. The correction was verified before integrating the
12 incoming dev commits. The merge had no overlapping changed
files and no conflicts.

### 12.7 Integrated verification

Executed locally on December 11, 2026.

| Verification | Observed result |
|---|---|
| Focused Discovery unit regression | 529 passed |
| Shared embedding regression | 40 passed |
| Standard integrated backend | 1099 passed, 6 PostgreSQL skips |
| PostgreSQL-enabled backend | 1105 passed, zero skipped |
| PostgreSQL-enabled backend duration | 58.20 seconds |
| Frontend unit regression | 66 passed in 9 files |
| Frontend unit duration | 4.92 seconds |
| Backend Ruff lint and format | Passed, 128 files |
| Frontend ESLint | Passed |
| Frontend TypeScript | Passed before and after build |
| Frontend production build | Passed |

The full PostgreSQL backend and frontend suites account for 1171
distinct passing cases. Focused and Docker repetitions are not
added again.

| Docker build | Observed duration |
|---|---:|
| Backend test image | 32.0 seconds |
| Frontend test image | 12.9 seconds |
| Main backend runtime | 3.4 seconds |
| Independent Discovery runtime | 1.3 seconds |
| Frontend runtime | 1.1 seconds |

Docker builds reused cached layers, including the frontend test
and frontend production build layers. These durations are not
uncached build benchmarks.

Runtime verification used temporary network-isolated containers.
Both backend processes became healthy under UID 1001. Both Discovery
POST endpoints returned HTTP 401 and Cache-Control: no-store for
unauthenticated requests. Main backend health remained HTTP 200
after stopping Discovery. The temporary containers were removed.

The frontend runtime image was built but was not started during
this correction verification.

These checks establish standalone process isolation and regression
evidence, not authenticated end-to-end production acceptance.

### 12.8 AI-assisted correction and limitations

ChatGPT GPT-6.2 assisted with regression design, implementation
patches, repository inspection, PowerShell verification commands
and documentation.

The contributor executed local RED/GREEN tests, reviewed terminal
results, performed the local merge and ran PostgreSQL, frontend
and Docker verification.

Intermediate corrections included:

- Full commit-SHA verification instead of an abbreviated SHA.
- Scoped Ruff import sorting after resource-bound changes.
- Updating a previously missed exact response-field assertion
  while preserving vector and score privacy checks.
- Regenerating ignored Next.js route types left over from another
  branch after stale generated types caused TypeScript failures.

The inherited npm installation reported eight development
dependency findings (seven moderate and one critical). Dependency
remediation remains tracked separately under #118/#121; no
automatic audit fix was applied.

No new live Ollama evaluation was performed during the December 11
correction. Historical Section 9 metrics are not evidence of
corrected-service latency or production retrieval accuracy.
No new runtime model token consumption is claimed.

Human effort and AI development-token totals have not been
measured here. Production integration and reviewer approval
remain outstanding. Issue #125 remains open.


### 13. Shared configuration and deadline review correction

The semantic deadline is no longer allowed to interrupt processing
authorization. Policy and feature-switch reads have independent
bounds. If authorization completes after the semantic deadline,
no further embedding request is sent. Lexical fallback requires
fresh authorization; denial or unavailable authorization fails closed.

Visible candidates consume the ranking budget. Nonvisible records
are excluded before that budget is applied, while a separate raw
catalogue bound protects scanning. This is not production pagination.
The opportunity owner must supply a bounded published-candidate
reader or indexed retrieval before activation.

Malformed individual token counts are recorded as zero without
discarding valid embeddings. Malformed provider response containers,
indices and vector values retain their existing validation.

Invalid switch decisions, unavailable dispatch authorization and
duplicate catalogue identities produce controlled HTTP 503 responses.

Local verification on December 18, 2026:

| Check | Observed result |
|---|---|
| RED review regression | 23 failed, 1 passed |
| GREEN review regression | 24 passed in 1.46 s |
| Discovery and shared embedding suite | 584 passed in 7.36 s |
| Ruff lint | Passed |
| Ruff formatting | 128 files correctly formatted |
| Dependency lock | Passed |
| Git whitespace check | Passed |

The 24 GREEN cases are included in the focused suite.
The RED failures include new configuration/interface expectations,
not 23 independent production incidents.

The Docker recipient tests use mock HTTP transport and synthetic
data. They establish request configuration and policy behavior,
not real network identity or production consent.

ChatGPT GPT-6.2 assisted review analysis, correction implementation,
regression design and documentation. The contributor executed
the local checks and inspected their results. Exact human review
minutes and AI development-token counts were not recorded.

Renewed shared AI owner review and integrated verification remain
required. Historical live-model
metrics are not measurements of this revision.
