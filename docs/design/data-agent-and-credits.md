# University Data Agent and credits

Part of the [Design Specification](../DesignSpec.md) (WBS-16.3).

## 4.6 Behavioral design

### University data agent (WBS-13.2)

**Responsibility.** The Data Agent keeps programmes, labs and positions current and preserves their provenance. [#63](https://github.com/yalcinfu22/SynapseITU/pull/63) contains the worker, PostgreSQL catalogue, search, admin router and chatbot adapter. The live MIT smoke test exercised the approved public-page adapter with Ollama.

```mermaid
classDiagram
    ImportAgent --> ImportSource : reads enabled sources
    ImportAgent --> CatalogueStore : stores validated snapshots
    CatalogueStore --> UniversityRecord : persists records and links
    ImportAgent --> ImportRun : records outcomes
```

**Detailed design.** A separate Compose service runs the agent on startup and at a configured interval. A PostgreSQL advisory lock prevents overlapping runs. The Dummy University adapter reads all three catalogue endpoints, validates ownership and links, then stores parents before positions in one transaction. Only a complete, authoritative catalogue can archive missing records. The MIT adapter asks the LLM gateway to select a numbered passage and stores the selected source text with its URL.

```mermaid
sequenceDiagram
    participant Agent
    participant Source
    participant DB as PostgreSQL
    Agent->>DB: Acquire run lock and read sources
    Agent->>Source: Fetch catalogue
    Agent->>Agent: Validate the complete snapshot
    alt Valid snapshot
        Agent->>DB: Upsert, archive and record source success
    else Fetch or validation fails
        Agent->>Agent: Retry with bounded backoff
        Agent->>DB: Record exhausted attempts
    end
```

**Interfaces.** The worker reads HTTP sources and writes catalogue and run records. The admin router reads run status. The chatbot adapter returns active records, source URLs and typed links.

**Errors.** A source gets one initial attempt and up to three retries. Exhaustion keeps stored records and the last success timestamp intact and does not stop the other sources. The smoke test in #63 covers repeat imports, update and archival, chatbot reads, and an HTTP 503 during a partial snapshot.

**Coupling and cohesion.** The worker owns ingestion and provenance. Shared authentication, the API connection dependency, and the mounted chatbot store are integration points.

### Credits and AI allowance (WBS-11.1)

**Responsibility.** AI features reserve, settle or release monthly runs. The credit ledger records rewards, boost holds and payouts, and confirmed paid CV Adaptor runs. The in-memory allowance is on the AI Search branch through [#61](https://github.com/yalcinfu22/SynapseITU/pull/61). [#88](https://github.com/yalcinfu22/SynapseITU/pull/88) adds PostgreSQL persistence and the ledger. Seven isolated PostgreSQL tests passed. Shared app wiring and the complete Alembic round trip are pending.

```mermaid
classDiagram
    class Allowance {
        reserve(student_id, feature, key)
        settle(reservation)
        release(reservation)
    }
    InMemoryAllowance ..|> Allowance
    PostgresAllowance ..|> Allowance
    AISearch ..> Allowance : uses
    CVRunCredits --> PostgresCredits : uses policy and ledger
```

**Detailed design.** The PostgreSQL reservation operation checks used and reserved runs while updating the student's month row. Repeated reservation keys reuse the active or settled reservation. Settlement moves one reserved run to used. Release returns capacity. The credit posting transaction updates account balances and inserts two balanced entries. Paid CV runs reserve funds only after cost confirmation and settle or refund on completion.

```mermaid
stateDiagram-v2
    [*] --> Reserved : Run capacity available
    Reserved --> Settled : Successful AI result
    Reserved --> Released : Fallback, failure or cancellation
    Settled --> [*]
    Released --> [*]
```

**Interfaces.** WBS-2.2 owns policy and feature switches ([#84](https://github.com/yalcinfu22/SynapseITU/pull/84)). AI Search uses the allowance interface. Community and profile modules supply authoritative reward events. On question settlement, the credit service can write an outbox event for notification delivery. The worker handoff and event identity are being coordinated with WBS-12.1.

**Errors.** An exhausted allowance returns no reservation. The ledger refuses overdrafts and conflicting reuses of a credit event key. Failed or cancelled work releases its allowance or refunds the paid hold.

**Coupling and cohesion.** Policy reading, credit posting and feature execution use separate interfaces. Recovery of abandoned reservations needs the feature runner's durable result.

## 6. API specification

The import routes are defined in [#63](https://github.com/yalcinfu22/SynapseITU/pull/63) and remain unmounted in the shared app. The credit options route is on the AI Search branch ([#61](https://github.com/yalcinfu22/SynapseITU/pull/61)). Its PostgreSQL wiring is in [#88](https://github.com/yalcinfu22/SynapseITU/pull/88).

| Endpoint | Access and request | 200 response | Current errors |
|---|---|---|---|
| `GET /admin/university-import/runs` | Active admin. Optional `limit` from 1 to 100, default 20. | Array of runs, newest first, with timestamps, outcome and successful and failed source counts. | 401 login required, 403 forbidden, 422 invalid limit, 503 store unavailable. |
| `GET /admin/university-import/runs/{run_id}` | Active admin. `run_id` is a UUID. | Run summary and per-source status, source URL, attempts, counts and last successful sync. | 401 login required, 403 forbidden, 404 unknown run, 422 invalid UUID, 503 store unavailable. |
| `GET /credits/ai-allowance` | Active, verified student. Uses identity from the shared login. | `remaining_runs`, `credit_balance`, `extra_cv_adaptor_run_cost`, `can_buy_extra_cv_adaptor_run`. | 401 login required, 403 forbidden or unverified, 503 credit options unavailable. |

The table describes the route code in the cited branches. The import router's error envelopes and list response still need review against ADR-0004 and verification in the shared app's generated OpenAPI once mounted.
