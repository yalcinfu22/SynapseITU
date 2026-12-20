# Matching evaluation harness (WBS-15.4)

The harness measures two simple search methods. The AI search (WBS-8.2) must get a better score than both (D-04, NFR-26).

| Part of WBS-15.4 | Owner | Status |
|---|---|---|
| Baselines and metrics (code in `backend/evaluation/`) | Furkan | Done |
| Labelled set and the CI job | Amr | Labelled set merged. Pull requests validate it, and the hosted baseline report runs on demand. |

## What it measures

| Method | How it ranks the opportunities |
|---|---|
| **Keyword** | It counts the shared words (BM25). It removes Turkish letters and cuts each word to 5 letters, so "görüntü işlemede" matches "goruntu isleme". |
| **Embedding** | It compares meanings with the embedding model (ADR-0002). |

Terms:

- **Baseline**: a simple method that a better method must beat.
- **precision@5**: the share of correct opportunities in the first 5 results. Example: 3 correct in the first 5 gives 0.6. If a student has fewer than 5 correct opportunities, we divide by that number. Thus a perfect list always gets 1.0.
- **MRR@10**: 1 divided by the position of the first correct result. Example: the first correct result is at position 2, so the value is 0.5. We use it only to find problems.
- **Candidates**: the opportunities that the student can apply to (the eligible pool). The harness ranks only these, because the AI search shows only these.

## Labelled set format

The labelled set is a JSON file:

```json
{
  "documents": [{"id": "opp-1", "text": "title, description and requirements"}],
  "queries": [
    {
      "id": "student-1",
      "text": "CV summary: skills and interests",
      "candidates": ["opp-1", "opp-2"],
      "relevant": ["opp-1"]
    }
  ]
}
```

- `relevant` contains the correct opportunities for the student. Write them before you run the harness. Do not change them after you see the results.
- If you do not give `candidates`, the harness uses all documents.
- If an id in `candidates` or `relevant` is not in `documents`, the harness stops with an error.

## Starter set

[Version 1](../backend/evaluation/data/labelled_set_v1.json) contains 10 fictional
student CV summaries (5 English, 5 Turkish) and 24 fictional opportunities
(12 English, 12 Turkish). Every student has 18 synthetic eligible
candidates, with 1–3 relevant matches. Labels describe fit for the role
and include paraphrases and relevant matches in both language directions.
The larger pools include eligible distractors. A uniformly random ranking
has expected precision@5 of `5/18` (about 0.278) under the harness's
normalization. MRR@10 is reported alongside precision@5 to show where the
first relevant result appears. Precision@5 remains the NFR-26 criterion.

## Additional labelled batches

| Batch | Coverage |
|---|---|
| [Computing](../backend/evaluation/data/labelled_set_computing.json) | Systems, compilers, digital archives, data visualization and computing education |
| [Engineering](../backend/evaluation/data/labelled_set_engineering.json) | Acoustics, materials, manufacturing, transport and environmental measurements |
| [Interdisciplinary](../backend/evaluation/data/labelled_set_interdisciplinary.json) | Social research, digital humanities, environmental science and astronomy |

Each batch contains 10 new synthetic profiles and 24 new synthetic opportunities,
with the same English and Turkish split and pool size as v1. Each profile has
two labelled matches, one in each language. Pools include related roles with
different work, such as library outreach for a student interested in loan-policy
assessment. Labels were assigned before running the harness based on the profile's
skills and stated research interests. Candidate eligibility is synthetic.

The additional batches use fixed, randomly assigned UUIDs for opportunity IDs.
The LLM sees the IDs when ranking, so the UUIDs carry no topic or language hint.
The ID correction preserved every document text and the ordered candidate and
relevant lists after translating their IDs. The historical v1 file is unchanged.

Offline keyword results after the ID correction:

| Batch | Harness precision@5 | MRR@10 |
|---|---:|---:|
| v1 | 0.4667 | 0.6143 |
| Computing | 0.6000 | 1.0000 |
| Engineering | 0.7000 | 1.0000 |
| Interdisciplinary | 0.5500 | 1.0000 |

Equal retrieval scores can be ordered by ID, so use the corrected datasets for
new comparisons. The table records keyword-only diagnostics. Embedding and LLM
scores for these corrected batches still need provider runs.

Compare both baseline scores by batch and use the per-query scores to identify
profiles that need a closer look. Keep v1 as the historical reference.
From `backend/`, with the embedding provider configured, run:

```bash
for batch in computing engineering interdisciplinary; do
  uv run --locked python -m evaluation.harness \
    --data "evaluation/data/labelled_set_${batch}.json" \
    --out "/tmp/synapseitu-${batch}-baselines.json" || break
done
```

## How to run it

Run the command in `backend/`. The harness uses the embedding client of the product (`app.ai`), so it reads the same settings: `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL` and `EMBEDDING_API_KEY` (see `backend/.env.example`). The defaults use Ollama on your computer. Keep the API key in a secret, not in a file. The example below uses DeepInfra (ADR-0002).

```bash
EMBEDDING_BASE_URL=https://api.deepinfra.com/v1/openai \
EMBEDDING_MODEL=Qwen/Qwen3-Embedding-0.6B \
EMBEDDING_API_KEY=$KEY \
  uv run --locked python -m evaluation.harness --data evaluation/data/labelled_set_v1.json --out report.json
```

Add `--ai-search` to also run the AI search of WBS-8.2 as a third system. It needs the LLM (`LLM_BASE_URL`, `LLM_MODEL`). NFR-26 passes when its precision@5 is higher than both baselines. The report also gives the mode of each AI search query (`ai_search_modes`). If the LLM fails, the AI search uses the similarity order, which is the order of the embedding baseline. Thus a run counts for NFR-26 only when all queries have the mode `llm`.

- The harness keeps the embeddings in `backend/evaluation/.cache/`. It does not send the same text twice. Git ignores this folder.

## Ranking time of the AI search (WBS-15.5)

`evaluation.latency` measures the time of the ranking part of the AI search for each query of the labelled sets. MC-04 asks for 20 s at the 95th percentile over at least 30 requests. The script does not measure HTTP, login, the eligibility check or the database. Thus its result is component evidence, not the MC-04 result.

Run it in `backend/` with the same settings as the harness:

    uv run --locked python -m evaluation.latency --data evaluation/data/labelled_set_v1.json evaluation/data/labelled_set_computing.json evaluation/data/labelled_set_engineering.json evaluation/data/labelled_set_interdisciplinary.json --out latency.json --commit <hash> --machine "<CPU, RAM, GPU>"

- The four sets give 40 requests.
- The report names the models and the two timeouts of the run. NFR-17 sets 12 s for the LLM and 4 s for the embedding. A run with longer timeouts is not evidence for MC-04 or MC-12.
- A request that falls back is fast. Thus the report gives the mode counts, the share of LLM answers and the 95th percentile of the LLM answers next to the 95th percentile of all requests.
- The percentile is the nearest rank: with 40 requests, the 95th percentile is the 38th value.
- The Ranker keeps the vector of each document text that it embedded with success. A request sends to the embedding server only the document texts that the Ranker does not have: the texts of a first request, of a request after an embedding failure, and the texts that left the Ranker's cache. Each sample has `embedded_documents`: the number of document texts that the request sent to the embedding server, also when that call failed. The script counts them at the embedding client of the Ranker. The table has one line for the requests with such texts and one for the requests with none; a 0 means that the request sent no document text to the embedding server (the CV summary of the query is always embedded and is not in the number).
- The run uses the model settings of the Most Fitting ranker of the application: `AI_SEARCH_LLM_*` when `AI_SEARCH_LLM_BASE_URL` is set, else `LLM_*`. The report names the settings that the run used (`AI_SEARCH_LLM_*` or `LLM_*`), the model, the host and the timeout of each of the two servers, and the reasoning effort and the temperature of the LLM. It names no key and no full address.
- The script does not start the keep-warm loop of the application (`AI_SEARCH_KEEP_WARM_SECONDS`). With a cold embedding model, the first request also has the load time of the model: send one embedding request before a run that is to show the loaded state.
- The script ranks the invented texts of the labelled sets with the models of the settings. It is a tool of a developer, not a part of the application: do not give it data of a student.

## GitHub Actions

The **Matching evaluation** workflow runs offline dataset and metric tests for
pull requests that change evaluation inputs or code. Those tests use fixture
embeddings and need no provider credentials.

After the workflow is merged, configure the repository Actions secret
`EMBEDDING_API_KEY` with a DeepInfra key. In **Actions → Matching evaluation**,
select **Run workflow** on `dev` or `main`. The hosted job runs the keyword and
embedding baselines against the 10 fictional student queries. It caches
embeddings by provider, model, dataset and embedding code, writes the aggregate
scores to the run summary, and uploads the full JSON report as
`matching-baselines`.

The workflow records the two baseline scores. The final NFR-26 comparison is
part of WBS-8.2 and also needs the production AI Search ranking.

### Record the NFR-26 decision

Configure the approved LLM and embedding providers in your shell using the
settings above. From `backend/`, run the labelled set through all three systems.

```bash
uv run --locked python -m evaluation.harness \
  --data evaluation/data/labelled_set_v1.json \
  --check-nfr26 --out matching-nfr26.json
```

The report records `nfr26_passed`, precision@5 for each system, and the count
of queries by ranking mode. A tie, a fallback, or missing LLM results returns
exit status 1 and still writes the report. Attach the JSON and record the
commit, provider model names, and run date for release evidence.
