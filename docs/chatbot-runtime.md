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

The new chat_conversations migration follows import_failure_notices on the inspected
dev chain. Recheck the single head against dev before merging. Conversation
and message rows cascade when a student account is deleted; the account-erasure
owner must review this policy. This does not activate the separate #179 route.

## Activation

Default off. Migrate a disposable demo database, seed synthetic university data
and opportunities, and enable the persisted ai_feature.chatbot switch through
approved admin provisioning.

For local Ollama set SYNAPSEITU_CHATBOT_ENABLED=1. The exact allowed URLs are
http://127.0.0.1:11434/v1, http://localhost:11434/v1 and
http://host.docker.internal:11434/v1 (Compose host alias) and
http://ollama:11434/v1 (Compose Ollama service); no API key.

Hosted providers are outside this PR and require a separate ADR and privacy review.

## Limits and acceptance

The answer/model/tool budget is controlled separately by
`SYNAPSEITU_CHATBOT_TURN_TIMEOUT_SECONDS` (default and maximum 45 seconds).
Individual gateway attempts retain the configured timeout up to 90 seconds,
but are cancelled by the shorter whole-answer budget. This leaves time before
the browser's 60-second request timeout for database acquisition and settlement;
under database contention total HTTP latency is not guaranteed. MC-06 remains a
measured target. `FOR NO KEY UPDATE NOWAIT` serializes student turns and account
changes while allowing unrelated foreign-key inserts; read-only history takes
no exclusive row lock. The transaction still occupies a connection until settlement.
Measure concurrency and latency before production and consider a durable leased-turn design.
Short single-record follow-ups about deadlines or language requirements refresh the
previous cited record. Numeric claims must be present in the cited record data,
and clear question-language signals constrain the response. The demo's internal
dummy-university record links use the loopback published port (default 8001,
configured with DUMMY_UNIVERSITY_PORT at Compose build). These checks do not
prove that every textual claim is true; mixed or ambiguous language and
multi-record factual attribution still require manual demo acceptance. Browser
history on reload and retention/cleanup policies are outside this candidate.
Verify real PostgreSQL upgrade/downgrade/re-upgrade, authorization, no-store,
duplicate/retry and quota behavior, and browser acceptance with the configured model
and seeded records. Do not claim complete UC-15 acceptance until then.
