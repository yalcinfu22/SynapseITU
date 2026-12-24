# AI features demo with Docker Compose

This optional overlay runs the backend and the independent Discovery service on one trusted demo computer, with the local AI features on: CV summary, CV Adaptor, Discovery, the chatbot and candidate ranking. All of them use only the local model; no request leaves the computer (#43). It uses an external named volume for private CVs, including on Windows. Use synthetic data and a separate demo database. Keep the volume and database together. Do not point an existing database at an empty volume.

## One-time setup

1. Follow the normal project setup for a local database, migrations and demo accounts. Use a dedicated Compose project name if the default project contains other data. Start with the root `.env.example` for a new deployment. Preserve existing settings and use the same project name in every command.
2. Set a random `AUTH_SIGNING_KEY` of at least 32 bytes and a nonzero UUID for `SYNAPSEITU_PRIVATE_CV_STORAGE_ID` in the root `.env`. Keep the file private. Leave API keys and hosted model overrides unset. Keep the default model names and local authentication settings for ports 3000 and 8000.
3. Start Ollama on the host with both models installed. Use `LLM_BASE_URL=http://host.docker.internal:11434/v1`. Leave `EMBEDDING_BASE_URL` unset so it follows that choice. For the optional Ollama service use `http://ollama:11434/v1`, enable the `ollama` Compose profile, and install both models in that service. Use only a trusted, isolated demo network where the selected name resolves to your own model.
4. Use an existing provisioned `synapseitu_cv` volume with its original UUID, or run the following **once for a new empty demo volume** from the repository root. The command refuses to initialize a nonempty volume. If you already use the volume from the demo run guide, skip this step.

```powershell
docker volume create synapseitu_cv
docker compose run --rm --no-deps --build --user root -v synapseitu_cv:/cv --entrypoint sh backend -ec 'test -n ${SYNAPSEITU_PRIVATE_CV_STORAGE_ID:?missing} && test 0 -eq $(ls -A /cv | wc -l) && umask 077 && echo $SYNAPSEITU_PRIVATE_CV_STORAGE_ID > /cv/.cv-storage-id && chown 1001 /cv /cv/.cv-storage-id && chmod 700 /cv && chmod 600 /cv/.cv-storage-id'
```

## Start and verify

Use this overlay with the base file only. It replaces the separate host bind-mount workflow. Stop any previous local backend on port 8000 first.

```powershell
docker compose -f compose.yml -f compose.ai-demo.yml config --quiet
docker compose -f compose.yml -f compose.ai-demo.yml up -d --build backend discovery
docker compose -f compose.yml -f compose.ai-demo.yml ps
```

The backend talks to `http://discovery:8001` inside Compose. Only the backend mounts private CVs. The host's port 8001 stays available for the university simulator. The original loopback workflow remains the default outside the overlay. Setting `SYNAPSEITU_DISCOVERY_EMBEDDINGS_ENABLED=0` selects keyword search for the demo.

The frontend build includes the Discovery flag when started with this overlay. Until local sign-in works in the container (#157), start the development frontend in a separate PowerShell session from the repository root after installing frontend dependencies.

```powershell
Set-Location frontend
$env:NEXT_PUBLIC_AUTH_LOCAL_DEVELOPMENT = 'true'
$env:NEXT_PUBLIC_API_BASE_URL = 'http://localhost:8000'
$env:NEXT_PUBLIC_DISCOVERY_ENABLED = 'true'
npm run dev
```

Before you turn on the AI switches, check that the demo stays local:

- No hosted model overrides or API keys in `.env`: `LLM_API_KEY`, `EMBEDDING_API_KEY` and `AI_SEARCH_LLM_*` are unset, and `LLM_BASE_URL` / `EMBEDDING_BASE_URL` are the local addresses of step 3.
- No proxy for the model traffic: `HTTP_PROXY`, `HTTPS_PROXY` and `ALL_PROXY` are unset for the containers. AI search and knowledge search use the shared client, which reads these variables.
- `host.docker.internal` (or `ollama`) is your own computer or container, on a trusted network.
- Only synthetic data.
- The resolved settings: `docker compose -f compose.yml -f compose.ai-demo.yml config` shows the backend and Discovery with only the local model addresses.

Then, as Admin, in Administration, Settings, turn on the switches of the features to show: "CV özeti", "CV uyarlayıcı", "Keşif", "Sohbet asistanı" and "Aday sıralama" (and "YZ fırsat araması"). A switch that was never set is off.

For the chatbot, give the local model an 8192-token context (`num_ctx=8192`, see `docs/chatbot-runtime.md`); a whole answer has at most 45 seconds, and the backend does not start with the chatbot on if `LLM_TIMEOUT_SECONDS` is above 90. Candidate ranking takes its time limit from `CANDIDATE_RANKING_LLM_TIMEOUT_SECONDS` in `.env` (140 in `.env.example`); on a computer without a GPU, one run of 3 applicants took 77–86 s with `qwen3.5:4b-q4_K_M`.

Sign in as a verified student. Upload a synthetic CV and check that the summary becomes ready. Open an opportunity and verify the CV Adaptor assessment. Run both Discovery searches and check the matching mode. Ask the chatbot a question about an opportunity and check its source links. As the owner of an opportunity with applications, press the ranking button on the opportunity page. Health alone checks process liveness. Verify the model calls in the local Ollama logs. If the profile marker fails, verify the volume and UUID before changing any data.
