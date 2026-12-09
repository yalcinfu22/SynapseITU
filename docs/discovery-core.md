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
| service.py | Discovery orchestration |
| api.py | HTTP endpoints and authorization |
| main.py | Independent ASGI application |

The service consumes explicitly injected interfaces for:

- Ready CV summaries.
- Stored profile interests.
- Published opportunity candidates.
- Administrative feature switches.
- Embedding generation.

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

When embedding generation is unavailable or returns an unusable
response, Discovery falls back to deterministic lexical ranking.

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

Results contain opportunity identifiers, titles, institution names,
publication status, deadlines when available and detail links.

### 4.2 Failure behavior

- 401: Authentication required.
- 403: Insufficient authorization.
- 422: Invalid search request.
- 503: Unconfigured service or rejected unsafe search data.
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

Unsafe text in a published opportunity can currently prevent a
search from completing. A production policy for safe public
opportunity text preparation remains necessary.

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

Verified on December 10, 2026:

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

## 9. Live synthetic embedding evaluation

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
5. Consent enforcement and authorized provider destinations.
6. Coordination of feature disablement, consent withdrawal and
   requests already in flight.
7. Safe preparation of published opportunity descriptions.
8. Scalable public opportunity embedding retrieval and storage.
9. Provider readiness, warm-up and operational monitoring.
10. Frontend integration, feature visibility and acceptance testing.
11. Broader multilingual, retrieval-quality and load evaluation.
12. Shared embedding infrastructure review.

The standalone implementation re-embeds candidate documents for
each semantic search. This is not a scalable production indexing
strategy.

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
