# SynapseITU integration and release checks

Run the commands from the root of the checkout that contains the feature being
verified. Use a separate Compose project and unused host port values when a
local SynapseITU deployment is already running.

## WBS-13.2 · University catalogue (PR #63)

```bash
(cd backend && uv run --locked --group test python -m pytest -c pyproject.toml -q \
  ../tests/backend/unit/test_university_program_import.py \
  ../tests/backend/unit/test_university_import_admin_api.py)
docker compose up -d --wait db
docker compose --profile university up -d --build dummy-university
docker compose build migrate
bash tests/backend/integration/smoke_university_catalogue_import.sh
```

The standalone test uses a disposable database and exercises repeated imports,
search updates, archival, source links and failures. The integrated test uses
Alembic instead of direct SQL. Run it when the checkout contains revisions
`001`–`007`, including the interest-request predecessor `006`.

```bash
SYNAPSEITU_CATALOGUE_ALEMBIC=1 bash tests/backend/integration/smoke_university_catalogue_import.sh
```

With real LLM provider settings and public network access, run the same smoke
script with `--public-page-only` to capture the live-source result. The deployed
admin dashboard also needs the authenticated route and request-scoped DB wiring.

## WBS-11.1 · Shared allowance and credits (PR #88)

```bash
(cd backend && uv run --locked --group test python -m pytest -c pyproject.toml -q \
  ../tests/backend/unit/test_ai_search_api.py \
  ../tests/backend/unit/test_credit_allowance.py \
  ../tests/backend/unit/test_credit_allowance_api.py \
  ../tests/backend/unit/test_credit_ledger.py)
bash tests/backend/integration/run_postgres_allowance.sh
```

The PostgreSQL suite verifies the shared quota and balance, concurrency, replay,
paid-run confirmation and reversals. The combined app must still receive its
real settings reader, verified profile and community events, and CV runner.

## WBS-14.6 · Migration and recovery

On the integrated checkout, inspect the graph and render both directions before
running the live tests. The assembled release candidate must report exactly one
current Alembic head. Use that revision as the offline rollback start.

```bash
(
  cd backend || exit 1
  heads=$(uv run --locked --group migrations alembic heads) || exit 1
  printf '%s\n' "$heads"
  release_head=$(printf '%s\n' "$heads" | awk 'NF { head = $1; count++ } END { if (count != 1) exit 1; print head }') || exit 1
  uv run --locked --group migrations alembic upgrade head --sql > /tmp/synapseitu-upgrade.sql &&
    uv run --locked --group migrations alembic downgrade "${release_head}:006" --sql > /tmp/synapseitu-rollback.sql
)
docker compose up -d --wait db
docker compose build migrate
bash tests/backend/integration/smoke_database_restore.sh --rollback 006
```

For the live rollback command, select an isolated Compose project and unused
DB port before starting the database (for example, set
`COMPOSE_PROJECT_NAME=synapseitu-release-check` and an available `DB_PORT`).
The restore smoke script creates and removes separate disposable databases
inside that PostgreSQL instance. Record the tested head and rollback revision.

For a release backup verification, run `smoke_database_restore.sh --backup DUMP`
against an isolated Compose instance using the matching revision. Record the
backup timestamp and restored revision. See the [migration guide](../../backend/migrations/README.md).

## WBS-15.4 · Matching evaluation

```bash
(cd backend && uv run --locked --group test python -m pytest -c pyproject.toml -q \
  ../tests/backend/unit/test_evaluation.py \
  ../tests/backend/unit/test_evaluation_ai_search.py \
  ../tests/backend/unit/test_labelled_set.py)
```

Set the approved `LLM_*` and `EMBEDDING_*` provider settings securely in the
shell, then run the labelled benchmark. The JSON is written on either outcome.

```bash
(cd backend && uv run --locked python -m evaluation.harness \
  --data evaluation/data/labelled_set_v1.json \
  --check-nfr26 --out /tmp/synapseitu-nfr26.json)
```

Pass requires LLM ranking on every query and precision@5 strictly above both
baselines. Save the JSON with the tested commit and provider configuration.

## WBS-15.2 and WBS-16.4 · Demo deployment and Test Report

```bash
bash tests/backend/integration/smoke_deployment.sh "$BACKEND_URL" "$FRONTEND_URL"
```

Run cases E01 through E10 in the [Test Specification](TestSpecification.md).
Health checks establish reachability and service identity. Complete workflow
and metric results go in the report with a link to the demo evidence. Record the
machine, model, timeout settings and measurement window for AI results.
