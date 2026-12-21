# SynapseITU

Course project repository for SynapseITU.

Project documentation, team roles, and the project charter are prepared through pull requests.

## Team

The Goats, BLG411E Software Engineering, Fall 2026. Roles from the Project Plan (Section 4.1).

| Member | Development role (owned module) | Technical role | Management role |
| --- | --- | --- | --- |
| Yavuz Selim Yağlıca | Opportunities, Applications, Questions & Discussions, Knowledge Search | Backend & API Manager | Project Manager |
| Furkan Yalçın | Eligibility & AI Search | Designer-Architect | GitHub Workflow Manager |
| Ahmed Said Gülşen | Chatbot & Candidate Ranking | AI Manager | DevOps Manager |
| Ahmet Yusuf Kurukız | Profiles, CV Adaptor & Discovery | UI Manager | Scrum Master |
| Najib Attar | Authentication, Administration & Notifications | QA Tester | Requirement Document Manager |
| Amr Naweel Zuhdi Taweel | University Data Agent & Credits | Database Manager | Test Manager |

## Repository layout

| Path | Contents |
| --- | --- |
| `backend/` | FastAPI service (Python 3.13.6, uv 0.13.0). Feature modules add their routers under `backend/app/`. |
| `backend/app/eligibility/` | Eligibility engine and filtered search (WBS-7.1). |
| `backend/app/profiles/` | Student profiles and private CV lifecycle (WBS-3.1). See [module documentation](docs/profile-management.md) and [opt-in synthetic-data demo](docs/student-profile-integration.md). |
| `backend/evaluation/` | Matching evaluation harness (WBS-15.4). See `docs/evaluation-harness.md`. |
| `backend/app/ai_search/` | "Most fitting for me" AI search (WBS-8.2). |
| `backend/app/chatbot_tools/` | Tools over platform data for the university chatbot (WBS-10.3). No HTTP API: the chat flow calls them in the backend. |
| `backend/app/redaction.py` | Shared: removes contact data from a text before it goes to an AI model (NFR-07). |
| `backend/app/text.py` | Shared: Turkish and English normalization of a text for the keyword search. |
| `frontend/` | Next.js app (TypeScript, Tailwind CSS, Vitest; Node 22). |
| `tests/` | All tests (course rule): `tests/backend/` (pytest, pytest-bdd) and `tests/frontend/` (Vitest, Playwright). |
| `docs/` | All documents (course rule). `docs/adr/` has the architecture decision records. |
| `.github/workflows/` | `ci.yml` (lint and tests on every PR), `deploy.yml` (staging and production) and `evaluation.yml` (matching evaluation; see `docs/evaluation-harness.md`). |

## Development workflow

Create an issue, branch from `dev`, implement and test your changes, then open a pull request back to `dev`. Request a teammate's review before merging. When a release is ready, open a separate PR from `dev` to `main`. `dev` and `main` are protected: they accept changes only through pull requests with a green CI.

| Stage | When | How |
| --- | --- | --- |
| Inner loop | While writing code, after small changes | Run the linters and tests locally (uv for the backend, npm for the frontend). |
| Local Docker check | Before requesting review, and after further changes | Build the `test` stage of each Dockerfile. |
| Outer loop / CI | When a PR targeting `dev` or `main` is opened, reopened, or updated | GitHub Actions runs the same checks automatically. |

Backend commands run from `backend/` and frontend commands from `frontend/`, unless a step says otherwise.

## First-time setup

### 1. Clone the repository and start a task branch

Install [Git](https://git-scm.com/downloads), then run:

```bash
git clone https://github.com/yalcinfu22/SynapseITU.git
cd SynapseITU
git switch dev
git pull --ff-only
```

Create a branch for your issue. Replace `42-short-description` with your issue number and a short task description:

```bash
git switch -c 42-short-description
```

If you already cloned the repository, use your existing checkout. Before switching branches, commit or stash any unfinished changes. For each new task, update `dev` and create a new task branch from it.

### 2. Install uv and prepare Python

We use **uv 0.13.0** and **Python 3.13.6** to match the versions in the Dockerfile. Follow the [official uv installation guide](https://docs.astral.sh/uv/getting-started/installation/), or use the installer for your operating system below.

**Windows: run this in PowerShell** (even if you normally use Git Bash):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/0.13.0/install.ps1 | iex"
```

**macOS or Linux:**

```bash
curl -LsSf https://astral.sh/uv/0.13.0/install.sh | sh
```

Open a new terminal after installation, go to the repository's `backend/` directory, and run:

```bash
uv --version
uv python install 3.13.6
uv sync --locked --all-groups --python 3.13.6
uv run --locked python -m pytest
```

Check that `uv --version` reports `0.13.0`. The Python installation command lets uv install the required interpreter; a separate manual Python installation is unnecessary. The sync command creates `backend/.venv` with Python 3.13.6 and installs the locked dependencies, with all dependency groups (`test`, `lint` and `migrations`). All tests should pass.

### 3. Install Node.js for the frontend

Install [Node.js 22](https://nodejs.org/) (npm comes with it), then run from `frontend/`:

```bash
npm ci
npm test
```

`npm ci` installs the exact versions in `package-lock.json` into `frontend/node_modules`.

### 4. Understand the local environment

- `backend/.venv` is the backend's isolated Python environment. uv creates and manages it; you do not need to run `python -m venv` separately.
- `uv run` uses that environment automatically. You do not need to activate or deactivate `.venv` in your terminal.
- If your editor asks for a Python interpreter, select `backend/.venv/Scripts/python.exe` on Windows or `backend/.venv/bin/python` on macOS/Linux.
- `.venv` and `node_modules` stay on your machine and are ignored by Git. Each teammate creates their own environment from the same project files.

See the [uv project guide](https://docs.astral.sh/uv/guides/projects/) for more about environments and lockfiles.

## Inner loop: develop and test locally

Write or update a test for the behavior you are implementing, change the code, then run the same checks that CI runs:

```bash
# in backend/
uv run --locked ruff check . ../tests/backend
uv run --locked ruff format --check . ../tests/backend   # without --check, it fixes formatting
uv run --locked python -m pytest

# in frontend/
npm run lint
npm run typecheck
npm test
```

Repeat this after small changes. **Docker does not need to be running for local tests.** Fix failing checks before preparing the PR for review.

For faster feedback on one test file:

```bash
uv run --locked python -m pytest -c pyproject.toml ../tests/backend/unit/test_health.py
```

Run the full suite before the Docker check. All tests are in the root `tests/` folder (course rule): backend tests in `tests/backend/`, frontend tests in `tests/frontend/`. Use `test_*.py` and `test_` function names for Python, and `*.test.ts(x)` for TypeScript.

### Dependencies and the lockfile

`pyproject.toml` declares the dependencies and Python requirement; `uv.lock` records the resolved package versions. `--locked` checks that these files agree and fails if the lockfile would need to change.

After pulling someone else's dependency changes, the normal `uv run --locked ...` command updates your local environment from the committed lockfile. No manual package installation is needed.

When your task intentionally adds a dependency, use `uv add PACKAGE` (or `uv add --group test PACKAGE` for a test dependency), replacing `PACKAGE` with the actual package name. If you edit dependencies in `pyproject.toml` manually, run `uv lock`. Review and commit both files when they change, then rerun the tests. Do not edit `uv.lock` by hand.

See the [test plan](docs/test-plan.md) for requirements, test levels and how to record evidence. The backend pytest command includes Gherkin tests. To run the separate browser smoke test from the frontend directory:

```sh
npm exec -- playwright install --only-shell chromium
npm run test:e2e
```

Playwright starts and stops Next.js on 127.0.0.1:3100 and needs no backend services. The browser check runs in its own CI job.

## Run the whole app with Docker Compose

`compose.yml` starts the backend, the frontend, PostgreSQL with pgvector and Mailpit (it catches the e-mails the app sends in development). We use it for development and for the demo (WBS-14.6). Start Docker Desktop first. From the repository root:

```bash
cp .env.example .env          # once; all values have defaults
docker compose up --build -d  # build and start in the background
docker compose run --rm --build migrate upgrade head   # create or update the tables
docker compose ps             # all services should be "healthy"
docker compose logs -f backend
docker compose down           # stop; the data stays
docker compose down -v        # stop and delete the data
```

| Service | Address on your computer |
| --- | --- |
| Frontend | http://localhost:3000 |
| Backend API docs | http://localhost:8000/docs |
| Mailpit (caught e-mails) | http://localhost:8025 |
| PostgreSQL | `localhost:5432`, user and password from `.env` |

**University data demo (UC-18).** After migrations, start the independent Dummy University API and explicitly register its import source:

```bash
docker compose --profile university up -d --build --wait dummy-university
docker compose run --rm --entrypoint python migrate -m app.university_import.demo_sources
docker compose up -d --build university-agent
```

See [university data import](docs/university-program-import.md) for optional public-page setup, one-off runs and retry settings. The dummy source needs no AI model.

**AI models.** The backend uses Ollama on your computer by default: install it from ollama.com, run `ollama serve`, then `ollama pull qwen3.5:4b-q4_K_M` and `ollama pull qwen3-embedding:0.6b`. To run Ollama in a container instead, set `LLM_BASE_URL=http://ollama:11434/v1` in `.env` and start with `docker compose --profile ollama up -d`. Unit tests never need Ollama. Both `.env.example` files set `LLM_TIMEOUT_SECONDS=90` and `EMBEDDING_TIMEOUT_SECONDS=30` for a slow local model. The limits of NFR-17 are 12 s and 4 s; they are the defaults in `backend/app/ai/config.py`, and a latency measurement must use them.

**Warm models for a demo or a measurement.** Ollama unloads a model 5 minutes after its last use. With no model loaded, the first embedding request is slower than the 4 s limit of NFR-17 (4.2 s to 5.3 s on a development computer on 16 December 2026; 0.04 s with the model loaded), and a request that is cancelled at the limit does not load the model. The application can keep the embedding model loaded with `AI_SEARCH_KEEP_WARM_SECONDS` (see `backend/.env.example`); it does not load the chat model. Before a demo or a measurement, load each model once and keep it loaded:

```bash
curl http://localhost:11434/api/embed -d '{"model": "qwen3-embedding:0.6b", "input": "warm-up", "keep_alive": -1}'
curl http://localhost:11434/api/generate -d '{"model": "qwen3.5:4b-q4_K_M", "prompt": "", "stream": false, "keep_alive": -1}'
```

`keep_alive: -1` keeps the model loaded until Ollama stops, also for the later requests of the application. Use the model names of your `.env`. The server setting `OLLAMA_KEEP_ALIVE=-1` does the same for every model (Ollama FAQ).

The Most Fitting ranker can use its own model server, apart from `LLM_*`: set `AI_SEARCH_LLM_BASE_URL`, `AI_SEARCH_LLM_MODEL` and, if the server needs it, `AI_SEARCH_LLM_API_KEY` (see `backend/.env.example`). The ranker gets only the student's CV summary (the lists of skills and interests) and the texts of the eligible opportunities, and it sends these to that model and to the embedding model. It does not get the CV, the profile or the account of the student, so it cannot send them. The summary has no name and no contact data for two reasons: the summary worker of the profile module stores only terms of its fixed list (`backend/app/profiles/cv_summary_evidence.py`), and the ranker removes e-mail addresses and phone numbers from each text before it sends it (`backend/app/redaction.py`). The ranker itself does not check a summary for names. The CV summary and the other AI features stay on `LLM_*`.

A local model server unloads a model that nobody uses (Ollama: after 5 minutes). The first Most Fitting run after that waits for the load, and when the embedding limit (`EMBEDDING_TIMEOUT_SECONDS`) ends first, the result comes in the full-text order with a notice. Set `AI_SEARCH_KEEP_WARM_SECONDS=240` (see `backend/.env.example`): the backend then sends one small embedding request at its start and each 240 seconds. It sends no request to the chat model. The loop sends only the fixed text "warm-up", no data of a student or an opportunity. It starts with the setting, so it also runs when the AI search is switched off in the admin panel. Each backend process has its own loop: a hosted embedding provider gets one request each interval for each process.

To run Python inside the backend container, use its environment: `docker compose exec backend /app/backend/.venv/bin/python`.

If a port is already in use, change it in `.env` (for example `BACKEND_PORT=8001`).

### Run the backend with no Docker

From `backend/`, `uv run --locked uvicorn app.main:app` starts the API on http://127.0.0.1:8000 with no database. The API documents are at `/docs`; the machine-readable document is at `/openapi.json`.

### What works today

State of `dev` at `f7ec3bb` (21 December 2026), read from `backend/app/main.py` and the routers it includes. Change this table in the pull request that connects a route.

| Part | State |
| --- | --- |
| `GET /health` | Answers 200. |
| `/docs` and `/openapi.json` | Generated from the routers that `backend/app/main.py` includes. |
| Login and registration (WBS-1.1, 1.2) | With `DATABASE_URL` and `AUTH_SIGNING_KEY` set, `/auth/sessions`, `/auth/sessions/refresh` and `/auth/sessions/me` are mounted. `/auth/registrations` is mounted when a mailer is set (`SMTP_HOST`); a loop of the application sends the verification mail. With `AUTH_RESET_DELIVERY_KEY` set too, `/auth/password-resets` and `/auth/password-resets/complete` are mounted (#197). |
| Institutions and domains | `python -m app.verification.allow_list "<institution>" <domain>` adds a domain to the allow-list (in Compose: in the backend image, see the module). Without a row, a verified student stays read-only. |
| `GET /eligibility/opportunities` (WBS-7.1) | Reads PostgreSQL: the open opportunities and the student profile. The `institution` filter finds a part of the name, in any case. Needs a login as a student. |
| Hide and show (`POST /eligibility/opportunities/{id}/hide`, `.../show`) | Stored in PostgreSQL. Need a login as a verified student. |
| `POST /ai-search/runs` (WBS-8.2) | With a database the application builds the AI search from the real parts (#185). The stored switch `ai_feature.ai_search` in `app_settings` is off by default, so a run answers 200 with the outcome `switch_off` until an administrator sets it to true (`PATCH /admin/settings/ai_feature.ai_search`). The ranker can have its own model settings (`AI_SEARCH_LLM_*`), and `AI_SEARCH_KEEP_WARM_SECONDS` keeps the embedding model loaded. Needs a login as a verified student. |
| `GET /credits/ai-allowance` | With a database, answers from the stored monthly allowance and credit balance. |
| `/profiles/me`, `/profiles/me/cv` and the CV summary | The routers are mounted. They work when the profile runtime is on (`SYNAPSEITU_PROFILES_ENABLED=1` with its settings, see `docs/student-profile-integration.md`); otherwise they answer 503 `not_configured`. The CV summary worker starts with `SYNAPSEITU_CV_SUMMARY_ENABLED=1` (#205). It accepts only a model at `http://127.0.0.1:11434/v1` (`backend/app/cv_summary/local_backend.py`), so not the model address of Compose, and it makes a summary only when the switch `ai_feature.cv_summary` is on. Without the worker the summary of an uploaded CV stays `pending`, and Most Fitting answers `no_cv_summary`. |
| Notifications | With `DATABASE_URL` and `AUTH_SIGNING_KEY` set, `/notifications`, `/notifications/unread-count`, `/notifications/{id}/read` and `/notifications/preferences` are mounted (#199). They need a login. With `SYNAPSEITU_NOTIFICATION_DELIVERY=enabled`, boards, applications and interest requests write notification events, and the worker `python -m app.delivery_worker` delivers them (in Compose: the profile `notifications`; see `docs/notifications.md`). The default is `disabled`: then the inbox stays empty. |
| Administration (WBS-2.2) | With `DATABASE_URL` and `AUTH_SIGNING_KEY` set, `/admin/users`, `/admin/settings`, `/admin/audit-events` and `/admin/university-import/runs` are mounted (#200, #213). They need a login as an administrator. `python -m app.admin.grant <e-mail>` makes a registered and verified account an administrator (#196, see the module). |
| Discovery (WBS-8.3) | With `SYNAPSEITU_DISCOVERY_GATEWAY_ENABLED=1`, `backend/app/main.py` mounts `POST /discovery/availability`, `/discovery/search` and `/discovery/interests` (#209). They pass the request to the separate application `app.discovery.main:app` on `http://127.0.0.1:8001`, which works with `SYNAPSEITU_DISCOVERY_ENABLED=1`. Both are off by default, and Compose has no service for that application. |
| CV Adaptor (WBS-4.1) | The `/cv-adaptations` routes are mounted (#189). They work with `SYNAPSEITU_CV_ADAPTOR_ENABLED=1` and the profile runtime, with a model at `http://127.0.0.1:11434/v1` only; otherwise they answer 503 `not_configured`. |
| University data (WBS-13.2) | `python -m app.university_import.agent` imports the registered sources on a schedule; in Compose it is the service `university-agent` (#215, see "University data demo" above). |
| AI usage | With a database, the backend writes the AI calls of its own process to the table `ai_usage` (#232): counts only, no user and no text. No route reads the table yet. |
| `/opportunities/...`, boards, boosts, applications, interest requests, knowledge search | Connected to PostgreSQL when `DATABASE_URL` is set; they need a login. |
| Chat (`/chat/...`) and candidate ranking | The routes are mounted, but no service is connected: each chat route answers 503 `not_configured` to a verified student (`backend/app/chatbot/api.py`), and the candidate ranking answers 503 `not_configured` to a verified owner. The `/chat` page also sends no login with its requests. |
| Pages | `/` (for a student, the dashboard of #198: it reads `/profiles/me`, `/credits/ai-allowance` and `/notifications/unread-count`), `/login`, `/register`, `/verify`, `/profile`, `/search`, `/most-fitting`, `/chat`, `/account`, `/inbox`, `/administration`, the owner, application, board and post pages and the others under `frontend/src/app`. |

The tests do not depend on this state: they give each route an in-memory store or a test database.

### First run with real accounts

The order of a first run with Compose, real accounts and no SQL.

Before you start:

- Set `AUTH_SIGNING_KEY` in `.env` (see `.env.example`). Without it, the application has no login.
- The frontend of Compose is a production build, and it does not log in on `http://localhost:3000`. Use the development frontend on the host, as step 5 of `docs/student-profile-integration.md` shows.
- The application has no setting for an SMTP user name or password (`mailer_from_env` in `backend/app/auth/runtime.py`). So the verification mail needs a mail server that takes mail with no login: in Compose, Mailpit (http://localhost:8025).

1. **Tables.** `docker compose run --rm --build migrate upgrade head`.
2. **Allow-list (operator).** Add the e-mail domain of the institution: `docker compose run --rm --no-deps --entrypoint /app/backend/.venv/bin/python backend -m app.verification.allow_list "<institution>" <domain>`. Without it, the link of the verification mail answers 403 `domain_not_allowed`, and the account stays read-only.
3. **Register and verify.** Register on `/register` as a student or an owner, then open the link of the mail in Mailpit. Do this for the future administrator, the owner and the student.
4. **First administrator (operator).** `docker compose run --rm --no-deps --entrypoint /app/backend/.venv/bin/python backend -m app.admin.grant <e-mail>`. The account must be registered and verified.
5. **Switches (administrator).** In `/administration/settings`, turn on the AI features to use, for example `ai_search` for Most Fitting. A switch that is not stored is off.
6. **Opportunity (owner).** On `/owner/opportunities/new`, fill the form and publish. A published opportunity is open at once.
7. **Student.** Turn on the profile runtime (`compose.profile-demo.yml` and a private CV folder, see `docs/student-profile-integration.md`). On `/profile`, fill the profile and upload the CV. `/search` then shows the open opportunities and whether the student meets their requirements. `/most-fitting` needs a CV summary. With the model address of Compose the CV summary worker cannot be on (see the table above), so there the summary stays `pending` and the page answers `no_cv_summary`.

## Local Docker check: verify the shared test environment

Install [Docker Desktop](https://docs.docker.com/get-started/get-docker/), or Docker Engine on Linux. Start Docker before this step; on Windows, use Linux containers.

The backend Dockerfile supplies Python 3.13.6, uv 0.13.0 and the locked dependencies; the frontend Dockerfile supplies Node 22 and the locked npm packages. Docker does not use your host's `.venv` or `node_modules`, so you can run this check without installing Python, uv or Node on the host.

From the repository root, run:

```bash
docker build -f backend/Dockerfile --target test -t synapseitu-backend:test .
docker build -f frontend/Dockerfile --target test -t synapseitu-frontend:test .
```

Each command builds the `test` stage of that Dockerfile, which runs the linters and tests while the image is built. A failing check fails the build. Without `--target test`, the same Dockerfiles build the production images that `deploy.yml` deploys.

**Rebuild after changing code, tests, dependencies, or a Dockerfile.** An image contains a snapshot of the files at build time.

The Dockerfiles describe how to prepare the test and production images. `.github/workflows/ci.yml` describes when GitHub runs the checks.

## Outer loop: pull requests and CI

Once local tests and the Docker check pass:

1. Review your changes with `git diff` and `git status`. Stage the intended files and commit them on your task branch.
2. Push the branch. On the first push, use `git push -u origin HEAD`; later pushes can use `git push`.
3. Open a PR with **base: `dev`** and **compare: your task branch**. Include the related issue, a short description, and how you tested the change. Add the appropriate assignee, labels, and a teammate as reviewer.
4. Fill in the PR template, including the **AI usage** section. Check that all CI jobs pass and address review feedback before merging. Release PRs from `dev` target `main` instead.

CI runs when a PR targeting `dev` or `main` is opened, reopened, or updated with new commits. Pushing a branch without an open PR does not trigger this workflow. No manual CI command is needed.

GitHub Actions checks out the PR code and runs four jobs: **Backend lint and tests** and **Frontend lint, typecheck and tests** build the `test` stages (the same commands as the local check). **Production images build** builds both production images after those jobs. **Playwright Chromium smoke** runs independently. Any failure fails the check.

### Deployment

`deploy.yml` deploys a merge to `dev` to the **staging** environment and a release merge to `main` to **production**. Until the servers are connected (WBS-14.6 sets the `DEPLOY_HOST`, `DEPLOY_USER` and `DEPLOY_SSH_KEY` secrets of each GitHub environment), every run is a dry run: it builds the images and reports what it would deploy.

### View results and fix a failed check

- Open the PR's **Checks** tab and select the failing job.
- Alternatively, open the repository's **Actions** tab, select **CI**, and open the relevant run.
- Expand the failing step to inspect its logs.

If CI fails, use the logs to identify the cause, reproduce the problem locally, fix it, and repeat the local tests and Docker check. Commit and push the fix to the **same PR branch**. GitHub reruns CI automatically; you do not need a new PR.

## Common setup problems

| Problem | What to check |
| --- | --- |
| `uv` is not found | Open a new terminal after installation and check `uv --version`. |
| `--locked` reports an outdated lockfile | Check whether dependency changes were intentional. Update the lockfile with `uv lock` for intentional changes; otherwise restore the unintended dependency edits. |
| Docker cannot connect to its daemon | Start Docker Desktop or Docker Engine and wait until it is ready. On Windows, check that Linux containers are enabled. |
| Container tests appear to use old code | Rebuild the image successfully before running the container again. |
| No CI run appears after a push | Check that the pushed branch has an open PR targeting `dev` or `main`. |
| Ruff reports formatting differences | Run `uv run --locked ruff format . ../tests/backend` in `backend/` and commit the result. |
| `npm ci` fails with a lockfile mismatch | Run `npm install` in `frontend/` only for an intentional dependency change, then commit `package.json` and `package-lock.json` together. |
