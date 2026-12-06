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