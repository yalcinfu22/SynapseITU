# CV Summary Evaluation — WBS-4.2

- **Issue:** #64
- **Requirements:** FR-21, US-15, NFR-07, NFR-22, NFR-23
- **Date:** 2026-11-29

## Environment

- Model: qwen3.5:4b-q4_K_M
- Provider: Local Ollama
- CPU: AMD Ryzen 5 4600H
- GPU: NVIDIA GTX 1650 Ti
- RAM: 16 GB
- Timeout: 12 seconds
- Dataset: 10 synthetic bilingual CV text samples

## Results

| Metric | Run 1 | Run 2 |
|---|---:|---:|
| Ready summaries | 8/10 | 10/10 |
| Exact matches | 8/10 | 10/10 |
| Unexpected items | 0 | 0 |
| Missing items | 7 | 0 |
| Timeouts | 2 | 0 |
| Reported prompt tokens | 993 | 1234 |
| Reported completion tokens | 160 | 201 |

## Observations

The first two requests in Run 1 timed out and correctly returned pending results. All remaining summaries matched the expected labels.

After warming the model, Run 2 produced ten exact matches without changing the implementation or timeout. The average gateway execution time was 2.40 seconds.

Model initialization overhead is a suspected cause of the initial timeouts.

## Automated Verification

- CV Summary core tests: 28 passed.
- CV Summary evaluation tests: 3 passed.
- Complete backend suite: 78 passed.
- Ruff linting: passed.

## Limitations

The dataset consists of synthetic CV text samples rather than complete uploaded PDF documents. Privacy filtering and semantic grounding are best-effort safeguards. Persistence, background retries, feature switches and CV lifecycle integration remain outside this core implementation.

Reported token counts may exclude computation performed during timed-out requests.

## Reproduction

From the backend directory:

```powershell
uv run --locked python -m evaluation.cv_summary_eval
```

Raw evaluation results are available in `run1.json` and `run2.json`.

## PR #65 Review Corrections — 2026-12-07

### Implementation Changes

- Synchronized the feature branch with the latest dev branch.
- Corrected Unicode normalization for Turkish dotted and dotless I characters.
- Improved English and Turkish negation handling in mixed skill lists.
- Preserved partial-word matching and prompt-injection safeguards.
- Added 21 regression test cases.
- Added regression coverage for labeled student IDs and contact information.
- Introduced `cv_summary_samples_v2.json` with additional Turkish capitalization and mixed-negation scenarios.
- Preserved the original V1 dataset and evaluation reports.

### Automated Verification

| Verification | Result |
|---|---|
| Original CV Summary tests | 28 passed |
| Additional regression tests | 21 passed |
| Evaluation tests | 3 passed |
| Total CV Summary tests | 52 passed |
| Backend regression suite | 319 passed, 6 skipped |
| Failed tests | 0 |
| Ruff linting | Passed |

### Updated Real-Model Evaluation


- Model: `qwen3.5:4b-q4_K_M`
- Provider: Local Ollama
- Dataset: V2 — 10 synthetic bilingual CV text samples
- Timeout: 12 seconds


| Metric | Run 3 | Run 4 |
|---|---:|---:|
| Ready summaries | 0/10 | 10/10 |
| Exact matches | 0/10 | 9/10 |
| Unexpected items | 0 | 0 |
| Missing items | 34 | 1 |
| Timeouts | 10 | 0 |
| Reported prompt tokens | 0 | 1273 |
| Reported completion tokens | 0 | 213 |

### Runtime Observations

Run 3 encountered ten request timeouts. All requests correctly returned pending results.

A subsequent direct Ollama diagnostic reported a cold-start response time of approximately 135.95 seconds, including 75.16 seconds of model loading. After warming the model and disabling thinking mode, a short diagnostic request completed in approximately 0.85 seconds.

Run 4 produced ten ready summaries with an average gateway execution time of approximately 2.42 seconds. All requests completed within the configured timeout.

The model returned 33 of the 34 expected items without producing unexpected items. The single missing item was Python in CV07. Deterministic regression tests confirm that the validation layer retains Python when supplied as a candidate for the corresponding mixed-negation sentence.

### Remaining Limitations

- Model cold-start latency can exceed the configured timeout.
- Extraction accuracy depends on the underlying language model.
- Negation detection and phrase grounding remain heuristic.
- Contact filtering is not a complete PII anonymization mechanism.
- Consent and data minimization must be enforced by the CV upload integration.
- Valid empty summaries remain ready under the existing service contract.
- Evaluation uses synthetic text rather than uploaded PDF documents.

Run 4 predates the final addition of the Turkish negation pattern `bilmiyorum`. The final revision passed all 52 CV Summary tests.

Raw evaluation reports are preserved in `run3.json` and `run4.json`.