# WBS-10.3 — chatbot runtime integration candidate

UC-15, US-45/46. Mount the existing ChatService and ChatbotTools against the
real PostgreSQL conversation store, opportunity service, university catalogue,
admin switch and shared monthly allowance. The frontend sends the actual
authenticated session and retains successful request keys for safe retries.
Account switches clear conversation UI. A verified student can open the assistant
from the navigation menu; an unconfigured deployment shows an unavailable state. Successful turns are replayable by the
same student and key; a conflicting payload returns 409. Failed provider turns
retain the question and release the reservation. One successful conversation
uses one monthly run under the existing FR-59 rule.

The new chat_conversations migration follows cv_summary_jobs on the inspected
dev chain. Reconcile with other pending migrations before merging. Conversation
and message rows cascade when a student account is deleted; the account-erasure
owner must review this policy. This does not activate the separate #179 route.

## Activation

Default off. Migrate a disposable demo database, seed synthetic university data
and opportunities, and enable the persisted ai_feature.chatbot switch through
approved admin provisioning.

For local Ollama set SYNAPSEITU_CHATBOT_ENABLED=1 and
SYNAPSEITU_CHATBOT_PROVIDER=local. The exact allowed URLs are
http://127.0.0.1:11434/v1, http://localhost:11434/v1 and
http://host.docker.internal:11434/v1 (Compose host alias); no API key.

To use Claude instead, set these in the ignored root .env (Compose):

```dotenv
SYNAPSEITU_CHATBOT_ENABLED=1
SYNAPSEITU_CHATBOT_PROVIDER=anthropic
SYNAPSEITU_CHATBOT_HOSTED_APPROVED=1
SYNAPSEITU_CHATBOT_ANTHROPIC_MODEL=<model ID enabled for your account>
ANTHROPIC_API_KEY=<fresh API key>
```

This opts into the fixed Anthropic Messages API recipient. Only use synthetic
demo data until student notice, recipient, retention and deployment decisions
are approved. The key stays server-side. Do not set global LLM_API_KEY or
LLM_BASE_URL to Claude: other features and embeddings are unchanged.
Recreate the backend after updating the environment. A missing key, missing
model or absent hosted approval prevents hosted startup. Mock tests exercise
the API request/response including tools; live credential and browser acceptance
must be verified separately.

## Limits and acceptance

A turn holds a database transaction and student row lock while the bounded
model call runs (up to 90 seconds per gateway step; the turn budget is
three gateway steps plus 10 seconds for tools). MC-06 remains a measured
latency target, not a promise. This serializes per-student requests across workers and
keeps quota, messages and replay receipts atomic. Concurrent writes receive 409; read-only history does not lock the student row. The tradeoff is connection occupancy and possible delays for other
account updates; measure concurrency and latency before production, and move
to a durable leased-turn design if required. Account changes wait for the
bounded transaction. Source link and no-fabrication checks remain the existing
ChatService behavior, not proof that every textual claim is true. Browser
history on reload and retention/cleanup policies are outside this candidate.
Verify real PostgreSQL upgrade/downgrade/re-upgrade, authorization, no-store,
duplicate/retry and quota behavior, and browser acceptance with the configured model
and seeded records. Do not claim complete UC-15 acceptance until then.
