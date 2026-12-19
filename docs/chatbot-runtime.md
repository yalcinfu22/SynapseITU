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
and opportunities, and run the backend and approved model in the same host
or network namespace. Set SYNAPSEITU_CHATBOT_ENABLED=1 and LLM_BASE_URL to
http://127.0.0.1:11434/v1 (localhost also allowed), with no API key. Enable the
persisted ai_feature.chatbot switch through approved admin provisioning.
The ordinary Compose host alias and external endpoints are not supported in
this narrow candidate. Do not send real student chat data before recipient,
retention and deployment decisions are approved.

## Limits and acceptance

A turn holds a database transaction and student row lock while the bounded
model call runs (45-second turn limit, local model settings limited to 12
seconds per call). A 90-second local development setting must be reduced to 12
seconds or less for chatbot activation. This serializes per-student requests across workers and
keeps quota, messages and replay receipts atomic. Concurrent requests receive
409. The tradeoff is connection occupancy and possible delays for other
account updates; measure concurrency and latency before production, and move
to a durable leased-turn design if required. Account changes wait for the
bounded transaction. Source link and no-fabrication checks remain the existing
ChatService behavior, not proof that every textual claim is true. Browser
history on reload and retention/cleanup policies are outside this candidate.
Verify real PostgreSQL upgrade/downgrade/re-upgrade, authorization, no-store,
duplicate/retry and quota behavior, and browser acceptance with local model
and seeded records. Do not claim complete UC-15 acceptance until then.
