# Demo run guide

**Historical snapshot, not a release runbook.** This guide describes `dev` at `f042321` (2026-12-22); "today" below means that commit. Later changes, for example in Compose, the proxy and the AI features, are not in it: for the release use the code-freeze guide. Issue #233 wants one start command, `docker compose up`; these are the steps that `f042321` supports.

## 1. Before you start

- Docker Desktop, running. Node.js 22, until #157 is merged. uv, for Section 4.
- Ollama on the host: `ollama pull qwen3.5:9b`, `ollama pull qwen3-embedding:0.6b`; check with `ollama list`. The demo uses `qwen3.5:9b`: set `LLM_MODEL=qwen3.5:9b` in `.env`, and in `backend/.env` for Section 4. The default of `.env.example` is `qwen3.5:4b-q4_K_M`.
- Keep ports 3000 and 8000: the local log-in works only with `http://localhost:3000` and `http://localhost:8000`.
- Another SynapseITU stack on the computer: add `-p <name>` to each `docker compose` command, or the commands use its database (`compose.yml` names the project `synapseitu`).
- Git Bash: put `MSYS_NO_PATHCONV=1` before each command that names a path of a container (`--entrypoint /app/...`, and the `docker compose run` of Troubleshooting 1).

## 2. Start

```bash
git fetch origin && git switch --detach f042321
[ -e .env ] || cp .env.example .env    # keeps an existing .env; then set the values below
docker compose up -d --wait db mailpit
docker compose run --rm --build migrate upgrade head
docker compose -f compose.yml -f compose.profile-demo.yml up -d --build backend
cd frontend && npm ci
NEXT_PUBLIC_AUTH_LOCAL_DEVELOPMENT=true NEXT_PUBLIC_API_BASE_URL=http://localhost:8000 npm run dev
```

If you already have a `.env`, keep its keys and its `SYNAPSEITU_PRIVATE_CV_STORAGE_ID`, and add only the values that are missing.

In `.env`: `AUTH_SIGNING_KEY` (`openssl rand -hex 32`; no key, no log-in); `SYNAPSEITU_PRIVATE_CV_HOST_ROOT` and `SYNAPSEITU_PRIVATE_CV_STORAGE_ID` (the private folder: `docs/student-profile-integration.md`, step 2; Windows: Troubleshooting 1); `AI_SEARCH_KEEP_WARM_SECONDS=240`. Keep `LLM_BASE_URL`; do not set `AI_SEARCH_LLM_*`. Two more values, also in `backend/.env` for Section 4:

- Password reset: `AUTH_RESET_DELIVERY_KEY`, a second value from `openssl rand -hex 32`, not the signing key. Without it the reset answers 404.
- Inbox messages: `SYNAPSEITU_NOTIFICATION_DELIVERY=enabled`, and the worker as its own process: `docker compose --profile notifications up -d --build notification-worker`. Without both, the inbox stays empty. A message can take 30 seconds.

**CV summary, CV Adaptor and Discovery in Compose (#242):** in place of the `backend` line above, use `compose.ai-demo.yml` as `docs/compose-ai-demo.md` says, and start `npm run dev` also with `NEXT_PUBLIC_DISCOVERY_ENABLED=true`. Then you do not need Section 4.

- Start the notification worker with the same two files: `docker compose -f compose.yml -f compose.ai-demo.yml --profile notifications up -d --build notification-worker`. Without the second file, Docker suggests `--remove-orphans`: do not use it, it removes Discovery.
- The name of the CV volume is fixed (`synapseitu_cv`). A second stack uses the same volume, also with `-p`.
- After an update with a new consent revision, an old CV has no summary: the student uploads it again.

`dev` has no seed data. Make the accounts in the application:

1. Allow the e-mail domain: `docker compose run --rm --no-deps --entrypoint /app/backend/.venv/bin/python backend -m app.verification.allow_list "Istanbul Technical University" itu.edu.tr`
2. Register a student, an owner and a third account at http://localhost:3000/register. Open the links in Mailpit, http://localhost:8025.
3. Make the third account the Admin: the command of step 1 with `-m app.admin.grant <e-mail>`.
4. As Admin, in Administration, Settings, turn on "YZ fırsat araması", and for the local model features "CV özeti", "CV uyarlayıcı" and "Keşif". A switch that was never set is off. Knowledge search has no switch.

## 3. What works on `dev` today

| Feature | Use case | In Compose today | The way now; what fixes it |
|---|---|---|---|
| Register, verify, log in | UC-01, UC-02 | Backend yes; the Compose frontend refuses the local log-in | `npm run dev`; #157 |
| Opportunities, applications, boards, eligibility search | UC-05, 06, 09, 10, 12 | Yes | |
| Profile, CV upload | UC-21, UC-03 | Yes, with `compose.profile-demo.yml` | |
| Knowledge search; university import | UC-14; UC-18, UC-25 | Yes; the import with the profile `university` (README) | Troubleshooting 2 |
| CV summary | UC-03 | Yes, with `compose.ai-demo.yml`; without it, it stays "Özet bekleniyor" | Section 2 or Section 4 |
| Most Fitting | UC-07 | Ranker yes; with no CV summary the answer is "no CV summary" | The CV summary first |
| CV Adaptor | UC-04, UC-24 | Yes, with `compose.ai-demo.yml` | Section 2 or Section 4 |
| Discovery | UC-08 | Yes, with `compose.ai-demo.yml` | Section 2 or Section 4 |
| Candidate ranking | UC-11 | Not connected (503) | #235 |
| Chatbot | UC-15 | Not connected (503) | #217 |

**After this snapshot:** #217 (chatbot) and #235 (candidate ranking) are merged. Both are wired and configured for `compose.ai-demo.yml` (admin switches "Sohbet asistanı", "Aday sıralama"; see `docs/compose-ai-demo.md`). The combined real-model and browser rehearsal is still open in #233.

## 4. The other way: the backend on the host for CV summary, CV Adaptor and Discovery

Only when you do not use `compose.ai-demo.yml`.

1. Registration on the host backend needs the SMTP port of Mailpit. `compose.yml` does not publish it: give this file as a second `-f`.

   ```yaml
   # compose.mailpit-smtp.yml
   services:
     mailpit:
       ports:
         - "127.0.0.1:1025:1025"
   ```

   Start it: `docker compose -f compose.yml -f compose.mailpit-smtp.yml up -d mailpit` (with `-p <name>` if you use one). In `backend/.env` set `SMTP_HOST=127.0.0.1` and `SMTP_PORT=1025`; do not set `SMTP_SECURITY`. The port must be 1025: on another port the backend does not start ("Plaintext SMTP is restricted to the local Mailpit profile").
2. `docker compose stop backend`. In `backend/.env` (a copy of `backend/.env.example`; do not overwrite an existing file) set `DATABASE_URL=postgresql://synapseitu:synapseitu-local@localhost:5432/synapseitu`, the same `AUTH_SIGNING_KEY`, `LLM_BASE_URL=http://127.0.0.1:11434/v1`, the six profile and CV values of `compose.profile-demo.yml` (database host `localhost`; `SYNAPSEITU_PRIVATE_CV_ROOT` is the private folder), `SYNAPSEITU_CV_SUMMARY_ENABLED=1` and `SYNAPSEITU_CV_ADAPTOR_ENABLED=1`. In `backend/`: `uv run --locked --env-file .env uvicorn app.main:app --port 8000`.
3. Discovery: add `SYNAPSEITU_DISCOVERY_ENABLED=1` and `SYNAPSEITU_DISCOVERY_GATEWAY_ENABLED=1`; start `uv run --locked --env-file .env uvicorn app.discovery.main:app --host 127.0.0.1 --port 8001`; start the backend and `npm run dev` again, the last one also with `NEXT_PUBLIC_DISCOVERY_ENABLED=true`. `dummy-university` has the same default port: set `DUMMY_UNIVERSITY_PORT=8002`.
4. Inbox messages, in place of the Compose worker of Section 2: in a second terminal in `backend/`, `uv run --locked --env-file .env python -m app.delivery_worker`.

## 5. Check that it works

1. http://localhost:8000/health answers 200.
2. The student logs in at http://localhost:3000/login.
3. Search: press "Ara". Each result has a verdict.
4. When the CV summary is ready, open "Bana en uygunlar" (opening it starts one run): each result has a reason, and the limit shows one run less.
5. `docker compose exec db psql -U synapseitu -d synapseitu -c "select feature, kind, model, ok, count(*) from ai_usage group by 1,2,3,4"` shows only the models of `.env`: 0 calls to a hosted model. The table has the calls of the backend only; Discovery runs in its own process and writes no row.

## Troubleshooting

1. **Windows: the backend of Section 2 stops with "Private CV storage identity is unavailable or invalid".** A bound Windows folder cannot keep the owner and mode of the marker file. Use the Docker volume `synapseitu_cv`. All SynapseITU stacks on the computer share it, so look first if it exists:

   ```bash
   docker volume ls -q -f name=synapseitu_cv
   ```

   - **It exists:** do not write to it. Its marker belongs to the CVs in it. Read the original UUID with the command below, and set it as `SYNAPSEITU_PRIVATE_CV_STORAGE_ID` in `.env`:

     ```bash
     docker compose run --rm --no-deps --build --user root -v synapseitu_cv:/cv:ro --entrypoint cat backend /cv/.cv-storage-id
     ```

   - **It does not exist, or it is empty:** make it one time with the commands of `docs/compose-ai-demo.md`, "One-time setup", step 4. They stop when the volume is not empty.

   Then give this file as a third `-f`:

   ```yaml
   # compose.cv-volume.yml
   services:
     backend:
       volumes:
         - {type: volume, source: synapseitu_cv, target: /var/lib/synapseitu/private-cv}
   volumes:
     synapseitu_cv: {external: true}
   ```

   The host backend (Section 4) uses a normal folder with the same `.cv-storage-id`. It does not see a CV of the volume: upload the CV again.
2. **The first knowledge search gives only keyword results.** The embedding model was not loaded. Search again; the keep-warm value prevents it.
3. **The page is in Turkish again.** A page load goes back to Turkish. Choose the language after the last page load, then move with the links of the application.

Tested on Windows 11 with Docker Desktop, Git Bash and `qwen3.5:9b`: on 2026-12-21 with Section 4 (`f7ec3bb`), and on 2026-12-22 with `compose.ai-demo.yml`, from the start to the inbox, with images in the Docker cache (`dev` at `9901c7b` with my changes that were still open). Not tested: a build with no cache, Linux, the Compose frontend, candidate ranking, chatbot.
