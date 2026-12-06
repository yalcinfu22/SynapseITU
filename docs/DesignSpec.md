# Software Engineering — Design Specification

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG411E Software Engineering (2026–2027 Fall) |
| **Report name** | Design Specification |
| **Project title** | SynapseITU |
| **Group name / number** | The Goats |
| **Group members** | Yavuz Selim Yağlıca — 150220103, Furkan Yalçın — 150220116, Ahmed Said Gülşen — 150220044, Ahmet Yusuf Kurukız — 150240716, Najib Attar — 150220905, Amr Naweel Zuhdi Taweel — 150220937 |
| **Instructor** | Assoc. Prof. Dr. Ayşe Tosun |
| **Submission date** | 2026-12-07 |
| **Document version** | 1.0 |
| **Repository** | https://github.com/yalcinfu22/SynapseITU |

## How we write this document

Each section has an owner (Project Plan, Section 4.2, WBS-16.3). Owners add their sections to this PR by **3 December**. Then we have 4 days to review before the release `design-spec-v1.0` (7 December).

| Section | Owner |
|---|---|
| 1, 2, 9, 10 | Furkan (lead) |
| 3 Data design | Amr |
| 4 Behavioral design | Each module owner writes the section of the module |
| 5 AI pipeline design | Ahmed Said |
| 6 API specification | Each module owner adds the endpoints of the module; Yavuz the conventions |
| 7 User interface design | Ahmet Yusuf |
| 8 Deployment design | Ahmed Said |

Rules:

- Write what the system is and how it is built. Do not repeat the Requirements Specification; refer to its IDs (FR-##, NFR-##, UC-##).
- Use short sentences and small tables. Explain each term when it first appears.
- Diagrams are Mermaid, so GitHub draws them.
- The API tables must match the OpenAPI document that the backend generates (`/openapi.json`). Describe code that is in `dev` or in an open PR, and give the PR number until it merges.

## 1. Introduction

### 1.1 Purpose

This document tells how SynapseITU is built: the parts of the system, what each part does, and the rules between the parts. It is for the team and the TA. It is the design output of WBS-16.3 and an input of the Test Specification (WBS-16.4).

### 1.2 Scope

The document covers the design of v1.0 (code freeze: 25 December 2026). The requirements are in the Requirements Specification. This document refers to their IDs and does not repeat them.

One rule applies to the whole document: a part is **built** only when its code is in `dev`. A part in an open PR is **in review**, with the PR number. All other parts are **planned**. Each status table shows its date.

### 1.3 References

| Document | Version | Where |
|---|---|---|
| Project Plan | v1.1 with the Issue 3 amendment | `docs/ProjectPlan.md` on `docs/project-plan` |
| Requirements Specification | v1.0 | release `requirements-spec-v1.0` |
| Requirements Analysis | v1.0 | release `requirements-analysis-v1.0` |
| Database design (WBS-14.7) | in `dev` | `docs/database-design/` |
| Decision records | see 2.7 | `docs/adr/` |
| BLG411E Project Submission and Tracking Guide | course document | — |

The IDs (FR, NFR, UC, UT) are the IDs of Requirements Specification v1.0 and Requirements Analysis v1.0. Where the IDs differ (UT), this document uses the IDs of the Requirements Analysis.

### 1.4 Terms

These are the terms that this document uses and the Requirements Specification does not define.

| Term | Meaning |
|---|---|
| Module | One feature package of the backend, for example `app/eligibility`. Each module has one owner. |
| Port | An interface that a module defines for data or a service that it needs from another module. |
| Adapter | The code that implements a port. The owner of the data writes it. |
| Fallback | The simpler result that a feature gives when an AI call fails or times out (NFR-17). |
| AI run | One use of an AI feature that counts against the monthly limit of a student (FR-59). |
| Eligible pool | The open opportunities that a student is eligible for (FR-37). |
| ADR | Architecture decision record: one decision with its options and reasons, in `docs/adr/`. |

### 1.5 How to read this document

Section 2 shows the whole system. Sections 3 to 8 show the parts; the table at the start of this document gives their owners. Section 9 links each requirement to its component and its tests. Section 10 lists the decisions and the open points.

## 2. Architectural design

Status on 2026-11-28. We update the status columns on the release day.

### 2.1 Context

```mermaid
flowchart LR
    V(["Visitor (UT-01)"]) --> S
    ST(["Student (UT-02)"]) --> S
    O(["Opportunity Owner (UT-03)"]) --> S
    A(["Admin (UT-04)"]) --> S
    S["SynapseITU"]
    S --> LLM["LLM provider (UT-05)<br/>ADR-0001"]
    S --> EMB["Embedding provider (UT-06)<br/>ADR-0002"]
    S -.-> TR["Tracing service (UT-07)<br/>planned"]
    S --> MAIL["E-mail service (UT-08)"]
    S --> UNI["University sources (UT-09)<br/>dummy university API, public pages"]
```

- Students and Opportunity Owners are read-only until their institutional e-mail is verified.
- ADR-0001 and ADR-0002 replace the Claude API and Voyage row of Plan Section 4.4 (approved decision change).
- A dashed line is a planned part. The tracing service is planned; today `app/ai` keeps one usage record for each AI call.

### 2.2 Parts of the system

SynapseITU has one FastAPI backend with one package for each module, one Next.js frontend, and one PostgreSQL database with pgvector and full-text search. Two parts run apart from the backend, as the Plan says: the discovery service (WBS-8.3), with its own API, and the dummy university service (WBS-13.1, one of the university sources, UT-09). The data agent (WBS-13.2) is a scheduled background job.

```mermaid
flowchart LR
    subgraph SYS["SynapseITU"]
        FE["Frontend<br/>Next.js"] --> API["Backend<br/>FastAPI, one package for each module"]
        API --> AI["app/ai<br/>LLM gateway and embedding client"]
        API --> DB[("PostgreSQL<br/>pgvector, full-text search")]
        API -.->|"optional"| DS["Discovery service<br/>WBS-8.3, own API"]
        JOB["Data agent<br/>WBS-13.2, scheduled job"] --> DB
    end
    U(["Browser"]) --> FE
    AI --> P["LLM and embedding providers"]
    JOB --> DU["Dummy university service<br/>WBS-13.1"]
    JOB --> PUB["Public university pages"]
```

The AI search keeps working when the discovery service is off (FR-42). Where the background jobs run is an open point (Section 10).

### 2.3 Sub-systems

| Sub-system | What it does | Owner | Code | Status on 2026-11-28 |
|---|---|---|---|---|
| Access and verification | Accounts, log-in, roles, institutional e-mail (WBS-1.1, 1.2) | Najib; Ahmed Said (1.2) | backend module | planned |
| Administration | Users, reports, AI switches and limits, audit log (WBS-2.2) | Najib | backend module | planned |
| Profiles and CV | Profile, CV summary, CV Adaptor (WBS-3.1, 4.2, 4.1) | Ahmet Yusuf | backend module | planned |
| Opportunities | Opportunities and their requirements (WBS-5.1) | Yavuz | `app/opportunities` | in review (#54) |
| Applications | Applications and interest requests (WBS-6.1) | Yavuz | backend module | planned |
| Eligibility search | Rules, verdicts, filtered search, eligible pool (WBS-7.1) | Furkan | `app/eligibility` | in review (#47, #55) |
| AI search | "Most fitting for me" (WBS-8.2) | Furkan | `app/ai_search` | in review (#52, #56) |
| Discovery service | CV-summary search and interest-based discovery (WBS-8.3) | Ahmet Yusuf | separate service | planned |
| Candidate ranking | Ranking of applicants for owners (WBS-8.4) | Ahmed Said | backend module | planned |
| Boards and knowledge search | Questions & Discussions, AI search over answers (WBS-9.1, 10.1) | Yavuz | backend module | planned |
| Chatbot | Conversation flow, chat API and page; tools over platform data (WBS-10.3) | Ahmed Said; Furkan (tools) | `app/chatbot_tools` | tools in review (#59); flow planned |
| Credits | Credit ledger and the monthly AI limit (WBS-11.1) | Amr | backend module | planned |
| Notifications | In-app notifications (WBS-12.1) | Najib | backend module | planned |
| University data | Dummy university service and data agent (WBS-13.1, 13.2) | Amr | separate service; job | 13.1 in review (#40); 13.2 planned |
| AI foundation | LLM gateway, embedding client, usage records (WBS-14.5) | Ahmed Said | `app/ai` | in dev; tracing planned |
| Database | Schema design and baseline (WBS-14.7, 14.3) | Amr | `docs/database-design/` | design in dev; baseline in review (#49) |
| UI shell | Layout, design system, TR and EN texts (WBS-14.4) | Ahmet Yusuf | `frontend/` | planned |
| CI/CD | Lint and tests in CI, branch protection, deployment workflow (WBS-14.2) | Furkan | `.github/workflows/` | in dev |
| Deployment | Staging, production, backups (WBS-14.6) | Ahmed Said, Amr | Docker, Compose | Compose in review (#45) |
| Evaluation harness | Matching baselines and metrics (WBS-15.4) | Furkan, Amr | `backend/evaluation/` | in dev |

### 2.4 Architecture rules

| Rule | Text | Source |
|---|---|---|
| R1 | Each module is one backend package with its own router, schemas, service and tests. | NFR-27; ADR-0004 (Proposed) |
| R2 | A module owns its tables. Other modules read that data only through the interface of the owner, never from the tables. | NFR-27; ADR-0003 (Proposed) |
| R3 | A module gets data of another module through a port that it defines, and the owner of the data writes the adapter. The app never wires stand-in data: until the adapter exists, the endpoint answers "not configured". In-memory fakes are for tests only. | NFR-27; ADR-0003 (Proposed) |
| R4 | Every LLM and embedding call goes through `app/ai` (WBS-14.5). No feature calls a provider directly, and there is no shared search service. | Plan Section 2, key dependencies |
| R5 | A failure never looks like an empty result. Each AI feature has its fallback, and "no data" and "error" are different answers. Details in Section 5. | NFR-17, FR-39, FR-54 |
| R6 | A component that calls an AI provider gets only the allowed fields, never the user record. Details in Section 5. | NFR-07 |
| R7 | The LLM reads platform data only through fixed read-only tools, and every LLM output is checked against a schema. Details in Section 5. | FR-53, NFR-22 |
| R8 | All endpoints use one error format and one current-user dependency. | NFR-19; ADR-0004 (Proposed) |

### 2.5 Module dependencies

An arrow means "gives data or a service to". The CI/CD setup (14.2), the test setup (15.1), the schema design (14.7) and the database baseline (14.3) come before every module; the diagram does not show them.

```mermaid
flowchart LR
    CV["4.2 CV summary"] --> AIS["8.2 AI search"]
    CV --> DIS["8.3 Discovery"]
    CV --> RANK["8.4 Candidate ranking"]
    CV --> ADP["4.1 CV Adaptor"]
    ELIG["7.1 Eligibility"] -->|"eligible pool"| AIS
    DIS -.->|"results, optional"| AIS
    AGENT["13.2 Data agent"] -->|"university records"| CHAT["10.3 Chatbot"]
    ADMIN["2.2 Admin settings"] -->|"limits"| CRED["11.1 Credits"]
    ADMIN -->|"AI switches"| AIF["AI features"]
    FOUND["14.5 AI foundation"] --> AIF
    APP["6.1 Applications"] -->|"events"| NOTE["12.1 Notifications"]
    BOARD["9.1 Boards"] -->|"events"| NOTE
```

Sources: Plan Section 2 (key dependencies) and Requirements Specification v1.0, N-12.

### 2.6 Deployment

The system runs in local Docker Compose, on staging and on production, as the approved Plan says (WBS-14.6). #43 is an open proposal to change this. Section 8 gives the details.

### 2.7 Decision records

| ADR | Decision | Status on 2026-11-28 | Where | Replaces |
|---|---|---|---|---|
| 0001 | LLM: Qwen3.5 9B, fallback Gemma 4 12B, on DeepInfra | Accepted | `dev` | Plan 4.4: Claude API |
| 0002 | Embeddings: Qwen3-Embedding-0.6B (1024 dimensions), fallback bge-m3, on DeepInfra | Accepted | `dev` | Plan 4.4: Voyage embeddings |
| 0003 | Database access from the backend | Proposed | PR #54 | — |
| 0004 | API conventions | Proposed | PR #54 | — |

### 2.8 How the main NFRs are met

| Quality | NFR | Design means | Details | Status on 2026-11-28 |
|---|---|---|---|---|
| Security | 01–05 | One current-user dependency and a role check on each endpoint (R8); authorization tests for each endpoint | 4, 6 | checks in review; auth planned |
| Privacy | 06, 07 | AI components get only the allowed fields (R6); account deletion follows the 14.7 data contract | 3, 5 | in review (8.2, 10.3); rest planned |
| Performance | 08–12 | Parallel AI calls with timeouts, keyword fallbacks, light page bodies; measured in WBS-15.5 | 4, 5 | planned |
| Usability | 13–16 | One UI shell and design system; all texts in Turkish and English | 7 | planned |
| Reliability | 17–21 | Fallbacks (R5), one error format (R8), job retries, daily backups | 5, 8 | 8.2 fallbacks in review; rest planned |
| AI quality and safety | 22–26 | Schema check of each LLM output and fixed tools (R7); admin switches; evaluation harness (WBS-15.4) | 5 | gateway and harness in dev; trace checks planned |
| Maintainability | 27 | One package for each module (R1–R3); lint and tests in CI | 2.4 | CI in dev |

NFR-28 belongs to the contingent WBS-6.2 and is not in v1.0.

## 3. Data design

*(Amr)* Database design from WBS-14.7: tables, keys, rules and the main data structures.

## 4. Behavioral design

One section for each module, with this template:

1. **Responsibility:** what the module does (one paragraph).
2. **Class diagram:** the main classes and their relations.
3. **Detailed design:** the main flows as sequence, state or activity diagrams.
4. **Interfaces:** what the module gives to other modules and what it uses from them.
5. **Errors:** what can fail and what the module does then.
6. **Coupling and cohesion:** a short note.

| Section | Module | Owner |
|---|---|---|
| 4.1 | Access, roles and administration | Najib |
| 4.2 | Profiles, CV summary, CV Adaptor and discovery | Ahmet Yusuf |
| 4.3 | Opportunities, applications, boards and knowledge search | Yavuz |
| 4.4 | Eligibility, AI search and chatbot tools | Furkan |
| 4.5 | Chatbot and candidate ranking | Ahmed Said |
| 4.6 | University data agent, credits and notifications | Amr, Najib |

### 4.1 Access, roles and administration

#### 4.1.1 Responsibility

Najib owns authentication (WBS-1.1) and administration (WBS-2.2). Ahmed Said owns institutional verification (WBS-1.2). The actors are Visitor (UT-01), Student (UT-02), Owner (UT-03), Admin (UT-04) and e-mail service (UT-08), using the Requirements Analysis IDs.

Implementation status as of 2026-12-06.

| Part | Source | Status |
|---|---|---|
| Identity foundation | Revision `001`: `users`, `institution_domains`, `institutions` and `student_profiles` | Merged in `dev` |
| Current-user guards and unified errors | [#54](https://github.com/yalcinfu22/SynapseITU/pull/54) | Merged in `dev`. The shared `authenticate()` is still a placeholder. |
| Password policy and hashing | [#77](https://github.com/yalcinfu22/SynapseITU/pull/77) | Open PR for minimum length, Argon2id hashing and verification |
| Access JWTs and opaque credentials | [#80](https://github.com/yalcinfu22/SynapseITU/pull/80) | Open PR for token primitives and expiry policies |
| Shared async SMTP adapter | [#96](https://github.com/yalcinfu22/SynapseITU/pull/96) | Open draft PR. The adapter attempts delivery once. Workers own retries. Live Mailpit verification is pending. |
| Registration, sessions, recovery and browser transport | Local auth integration at `b20d7c6` | Implemented locally for review, unpublished. Session resolution uses live database state. Prepared auth routes remain unmounted. Verification storage ports are local. |
| Settings, credit parameters and AI feature switches | [#84](https://github.com/yalcinfu22/SynapseITU/pull/84) | Open PR for Admin-only service operations, consumer reads and atomic audit contracts. Persistence, HTTP integration and end-to-end LLM call prevention remain pending. |
| User management and moderation | Local commits `0db754c` and `9f0d7e1` | Unpublished services for confirmed user changes, report resolution, audit and notification intent. Production adapters and UI remain pending. |
| Import-status router | Amr's [#63](https://github.com/yalcinfu22/SynapseITU/pull/63) | Open PR. Mounting in the shared app is pending. |
| Manual verification, deletion, audit viewer and AI usage viewer | WBS-1.2, WBS-2.2 and record owners | Planned. Confirm the shared delivery and migration contracts before exposure. |

ADR-0003 and ADR-0004 are Accepted in `dev` following #54. Sources for the built parts are [current-user guards](https://github.com/yalcinfu22/SynapseITU/blob/43153913d55fb66091a289525ad8657e6ef42711/backend/app/auth/current_user.py) and [baseline SQL](https://github.com/yalcinfu22/SynapseITU/blob/43153913d55fb66091a289525ad8657e6ef42711/backend/migrations/001_baseline.up.sql). Proposed storage follows the [schema design](https://github.com/yalcinfu22/SynapseITU/blob/43153913d55fb66091a289525ad8657e6ef42711/docs/database-design/schema-design.md) and [data contract](https://github.com/yalcinfu22/SynapseITU/blob/43153913d55fb66091a289525ad8657e6ef42711/docs/database-design/data-contract.md).

#### 4.1.2 Class diagram

`CurrentUser` is the existing frozen request principal. The service names describe design responsibilities. The durable session and credential adapter exists in the local integration. The team still needs to review migration placement. `AuthToken` follows the proposed `auth_tokens` table. It is absent from revision `001`.

```mermaid
classDiagram
    class CurrentUser {
        UUID id
        Role role
        bool verified
        bool suspended
    }
    class User {
        UUID id
        string email
        string password_hash
        Role role
        datetime verified_at
        datetime suspended_at
    }
    class AuthToken {
        string token_digest
        string purpose
        datetime expires_at
        datetime consumed_at
        datetime revoked_at
        UUID refresh_family_id
    }
    class Report {
        <<proposed>>
        UUID id
        string reason
        string status
        datetime created_at
        datetime resolved_at
    }
    class AdminAuditEvent {
        <<proposed>>
        UUID id
        string action
        datetime occurred_at
    }
    class AppSetting {
        <<proposed>>
        string key
        json value
        datetime updated_at
    }
    class AuthService
    class AdminService
    class VerificationService
    User "1" --> "0..*" AuthToken : proposed credentials
    AuthService --> User
    AuthService --> CurrentUser : resolves
    AdminService --> User : authorized changes
    AdminService --> VerificationService : manual decision
    AdminService --> Report : reviews and resolves
    AdminService --> AdminAuditEvent : records completed actions
    AdminService --> AppSetting : validates and updates
```

`User` also has name and an optional institution reference. Its timestamps above are nullable, as are token consumption, revocation and family fields. Role values remain `student`, `owner`, `admin`. The diagram shows the shared logical token record, including verification owned by WBS-1.2. Persistence and migration details require review with Amr.

The proposed administration records map to `reports` (Report), `admin_audit_events` (AdminAuditEvent) and `app_settings` (AppSetting). Report resolution time is nullable. The logical schema also gives reports optional reporter, post and target-user references, with exactly one target for an open report. Audit events have an optional administrator reference, target type, opaque target reference and allow-listed details. Settings use `key` as the primary key and validate their JSON value by key. These tables remain proposed.

#### 4.1.3 Detailed design

| Flow | Design and implementation boundary | Trace |
|---|---|---|
| Register | Normalize the e-mail consistently with the unique lowercase database constraint. Validate name, a password of at least 10 characters and public Student/Owner role. Store an Argon2id hash and create a pending, unverified account and its verification-delivery intent in one transaction. The local registration flow issues no session. The read-only restriction still applies at login and requires verification-dependent checks in each module. Team-created Admin accounts use a separate provisioning process whose details remain open. | FR-01, FR-70 (Analysis), NFR-02, UC-01 |
| Verify | WBS-1.1 supplies the SMTP adapter and the local transaction-scoped proof storage. The local proof expires after 24 hours. WBS-1.2 owns the domain allow-list, verification lifecycle, resend, delivery retries and manual-review handoff. Keep the account read-only until verification. WBS-2.2 owns the Admin approval/denial interface and audit. Agree the request and decision interface with Ahmed Said. | FR-02 to FR-04, N-08 (Specification), UC-01 |
| Log in | Verify the stored hash, block suspension, resolve role and issue JWT access and rotating refresh credentials. Open the role's home page. Access lifetime is at most 15 minutes. The local transport uses memory-only access credentials and a Secure, HttpOnly refresh cookie under a same-origin HTTPS policy. The absolute refresh lifetime and deployment policy still require review. | FR-05, NFR-01, UC-02 |
| Refresh and logout | Serialize refresh consumption and replacement so concurrent requests cannot spend the same credential twice. Expiry or reuse revokes the session. Logout revokes credentials and returns to login. The local implementation defaults ordinary logout to all sessions and can be configured to end only the current session. Confirm the policy before mounting the routes. | FR-06, NFR-01, UC-02 |
| Reset password | Send a single-use link valid for 30 minutes. Atomically consume it and replace the password hash. The local service revokes all existing sessions and outstanding reset proofs in the password-change transaction. Reset delivery needs the shared worker. See US-03. | FR-07, NFR-01, UC-02 |
| Authorize | Implement identity resolution through `authenticate()`. Keep `CurrentUser(id, role, verified, suspended)` and both guards. Required auth rejects missing or suspended users. Optional auth treats suspension as anonymous. Each module checks role, ownership and verification for its own operation. Admin actions and reads require the Admin role. | FR-03, FR-08, FR-16, NFR-03 |
| Delete account | Confirm password, revoke sessions and coordinate erasure with WBS-3.1 and record owners. Retained posts become anonymous. Keep a durable cleanup job when file deletion fails and show deletion in progress. Confirmation ordering and outstanding credit settlement require agreement. | FR-09, NFR-06, NFR-07, NFR-18, UC-20 |
| Manage users | List users with their role, verification state and suspension state, with search and filtering (FR-10). Confirm a role change, suspension or reactivation before applying it. Read current status for subsequent authorization. Local auth rechecks live role and status. The production suspension adapter must revoke credentials in the same transaction as suspension and audit. Commit the change with its audit entry. | FR-10, FR-12, UC-22 |
| Moderate | Show a report queue with each report's reason, post context and author history, using the owning module's interface. Apply hide/remove, warn/suspend or dismissal, resolve the report and write the audit entry together. Emit the applicable notification event. | FR-11, FR-12, UC-13 |
| Audit and settings | Expose filterable read-only audit records. Validate settings by key, commit each change with an audit entry and apply it to new requests. Give limits/credit parameters to WBS-11.1 and switches to AI features. FR-15 requires disabling a feature to prevent its LLM call. #84 exposes the switch reader. Provider-call prevention still requires wiring and integration tests. Usage reads stay read-only. | FR-12 to FR-15, UC-19, UC-23 |
| Import status | The Admin UI reads Amr's run summaries and source details. Mount #63 with the shared principal and request-scoped database access after coordination. Report-read failure leaves university records intact. | FR-69, N-07 (Specification), UC-25 |

Refresh transaction in the unpublished authentication integration. The deployment transport and ordinary logout policy still require approval.

```mermaid
sequenceDiagram
    participant Client
    participant Auth as Auth service
    participant Store as Session and credential repository
    Client->>Auth: Present refresh credential
    Auth->>Store: Begin transaction and lock user, then session and credential
    alt Valid and unused
        Auth->>Store: Consume token and store replacement
        Store-->>Auth: Commit
        Auth-->>Client: New access and refresh pair
    else Expired or reused
        Auth->>Store: Revoke affected session
        Store-->>Auth: Commit
        Auth-->>Client: Require login
    end
```

The proposed admin transaction groups authorization, the target change, report resolution where relevant, audit and applicable outbox event. A failure rolls back the change. An audit read changes no record. Use module interfaces and one transaction where the operation spans module-owned tables, following ADR-0003 and the data contract.

#### 4.1.4 Interfaces

| Gives or uses | Interface | Owner and status |
|---|---|---|
| Gives identity | `authenticate()`, `get_current_user`, `get_optional_user`, `CurrentUser` | 1.1, Najib; guards merged, persistent identity resolution implemented locally |
| Uses verification | Delivery handoff, pending request and Admin decision | 1.2, Ahmed Said. Local digest-only storage requires a live proof and an authoritative domain match. Durable worker and audited manual-decision integration are pending. |
| Gives settings | Validated limits/credit parameters and feature switches | 2.2, Najib. Service and audit contract in #84. Credit adapter and AI consumer wiring remain pending. |
| Uses moderation data | Reports, post context and authorized post actions | 9.1, Yavuz; coordinate transaction boundary with 2.2 |
| Uses erasure | Profile/CV cleanup, retained-content anonymization and settlement | 3.1, Ahmet Yusuf; record owners including Amr and Yavuz; planned integration |
| Gives events | Applicable moderation and deletion confirmation events | 2.2/1.1 to 12.1; proposed, see 4.6 |
| Uses import reads | `create_admin_import_router(get_current_user, get_connection)` | 13.2, Amr; #63, in review |

#63 expects a connection with `fetch` and `fetchrow`. Its bare-list response, local suspension check and `HTTPException` errors need reconciliation with accepted ADR-0003/0004 during integration. The shared required guard already handles suspension. Preserve the router's ownership and verify its generated OpenAPI after mounting.

#### 4.1.5 Errors

The existing shared guard returns 401 `not_authenticated` or 403 `account_suspended`. Module authorization uses the ADR-0004 error envelope. Local authentication errors follow that envelope. Public route contracts are pending shared router integration and generated OpenAPI review.

| Failure | Required handling in the proposed flows |
|---|---|
| Duplicate e-mail or weak password | Show the field error and create no account (FR-01, FR-70) |
| Wrong login credentials | Generic message without identifying the wrong field (FR-05) |
| Verification expiry or rejected domain | Keep read-only access; reconcile resend behavior with Ahmed Said (FR-02) |
| Unverified write or unauthorized role/owner | Reject without changing data and explain verification where applicable (FR-03, FR-08, FR-16) |
| Invalid reset, expired/reused refresh | Reject credential use; follow reset single-use and session revocation rules (FR-06, FR-07) |
| Admin cancellation, validation or write failure | Keep the prior state; report failure without a partial completed action (FR-10 to FR-14) |
| Import report unavailable | Show the read error and preserve good records (#63, FR-69) |
| File cleanup or background delivery failure | Persist pending work with at most three retries after the initial failed attempt (NFR-18) |

Logs and audit details use only allow-listed operational fields. Passwords, raw credentials, CV content and personal payloads stay out of logs (NFR-07, NFR-19). Audit storage retains administrator/action/target/time under FR-12, with retention and anonymization reviewed against FR-09.

#### 4.1.6 Coupling and cohesion

Authentication resolves identity and sessions. Verification owns institutional proof. Administration owns confirmed management actions, settings and their audit. Routers consume the shared principal without coupling to token storage. Repositories follow accepted ADR-0003. Cross-module changes use owner-provided interfaces. Proposed token, audit and settings tables extend the reviewed migration chain after agreement with Amr and Yavuz.

Coordination remains open for browser deployment and logout policy, the suspension adapter's transactional revocation, verification retry and manual requests, deletion confirmation and retention, and migration order. Main FR-06/UC-02 describe session revocation while Analysis FR-06/UC-02 explicitly end all sessions at logout. Main UC-01 distinguishes expiry from domain rejection while Analysis groups both with resend. Main UC-20 sends confirmation after erasure/revocation while N-05 and Analysis UC-20 put confirmation before erasure or use the confirmed e-mail channel. These differences require team resolution before public integration (#29, #31).

### 4.3 Opportunities, applications, boards and knowledge search

*(Yavuz)* The module has four parts. Each part is a package in `backend/app/` with the structure of Section 6.1.

| Part | WBS | Package | State |
|---|---|---|---|
| Opportunities | 5.1 | `opportunities` | In review (PR #54, PR #68) |
| Applications and interest requests | 6.1 | `applications` | Planned (WBS-6.1) |
| Questions & Discussions boards | 9.1 | `boards` | In review (PR #70, part 1 of 2) |
| Knowledge search | 10.1 | `knowledge_search` | Planned (WBS-10.1) |

#### 4.3.1 Responsibility

Owners publish opportunities with structured requirements and manage their status (FR-25 to FR-27). Students apply, and owners move each application through its statuses; either side can send an interest request (FR-30 to FR-33). Everyone reads the Questions & Discussions boards; verified users post, vote, accept answers and report posts (FR-46 to FR-51). The knowledge search answers a typed question with snippets from the boards, each linked to its post (FR-52). The module does not decide eligibility (Section 4.4), send notifications (Section 4.6) or move credits (Section 4.6); it uses them through the interfaces in 4.3.4.

#### 4.3.2 Class diagram

Each service holds the rules of its part and reads and writes only through its repository (ADR-0003). Services do not import FastAPI; the routes in `api.py` call them. Every public service method runs in one repository transaction (`transaction()`), and a change locks its record (`SELECT ... FOR UPDATE`) until the transaction ends. `SqlOpportunityRepository` stores opportunities in PostgreSQL (migrations 001 and 002). Without a database (`DATABASE_URL`), the endpoints answer 503 `not_configured`; the in-memory repository is for tests only (Section 2, R3).

```mermaid
classDiagram
    direction LR
    class Opportunity {
        id
        owner_id
        institution_id
        title
        description
        deadline
        status
        published_at
        accepts_applications(now) bool
        visible_to(user) bool
    }
    class Requirement {
        rule_type
        threshold
        must_have
        weight
    }
    class OpportunityService {
        create(user, data)
        update(user, id, data)
        publish(user, id)
        close(user, id)
        reopen(user, id)
        archive(user, id)
        get(user, id)
        list_open()
    }
    class OpportunityRepository {
        <<interface>>
        transaction()
        get(id, for_update)
        list_open()
    }
    class SqlOpportunityRepository {
        PostgreSQL
    }
    class OpportunityEvents {
        <<interface>>
        opportunity_published(opportunity)
    }
    class Application {
        opportunity_id
        student_id
        status
    }
    class InterestRequest {
        opportunity_id
        student_id
        owner_id
        initiator
        status
    }
    class ApplicationService {
        apply(student, opportunity_id)
        change_status(user, id, status)
        send_interest(user, data)
        decide_interest(user, id, decision)
    }
    class Board {
        scope
        institution_id
        opportunity_id
    }
    class Post {
        board_id
        author_id
        parent_id
        kind
        body
        visibility
    }
    class BoardService {
        post(user, board_id, data)
        vote(user, post_id, value)
        accept_answer(user, question_id, answer_id)
        report(user, post_id, reason)
    }
    class KnowledgeSearchService {
        search(question) Snippets
        index(post)
    }
    class EligibilityService {
        <<Section 4.4>>
    }
    class EmbeddingClient {
        <<Section 5>>
    }
    class Outbox {
        <<Section 4.6>>
    }

    Opportunity "1" *-- "0..30" Requirement
    OpportunityService --> OpportunityRepository
    SqlOpportunityRepository ..|> OpportunityRepository
    OpportunityService --> OpportunityEvents
    BoardService ..|> OpportunityEvents : creates the board
    ApplicationService --> OpportunityService : reads opportunity
    ApplicationService --> EligibilityService : verdict
    ApplicationService --> Outbox : events
    Opportunity "1" -- "0..*" Application
    Opportunity "1" -- "0..*" InterestRequest
    Board "1" *-- "0..*" Post
    BoardService --> Outbox : events
    KnowledgeSearchService --> EmbeddingClient
    KnowledgeSearchService ..> Post : indexes visible posts
```

#### 4.3.3 Detailed design

**Opportunity status (FR-25, FR-26, FR-73).** An opportunity that was never published is visible only to its owner; after the first publication (`published_at`), anyone can read it, also when it is closed or archived, so that discovery still finds it. Only `open` before the deadline accepts applications (`accepts_applications`).

```mermaid
stateDiagram-v2
    [*] --> draft : create (publish = false)
    [*] --> open : create (publish = true)
    draft --> open : publish (deadline in the future)
    open --> closed : close
    closed --> open : reopen (deadline in the future, FR-73)
    draft --> archived : archive
    open --> archived : archive
    closed --> archived : archive
    archived --> [*]
```

An action from any other status returns 409 `invalid_status_change`. An archived opportunity cannot be edited (409 `opportunity_archived`).

**Publishing and the board (FR-27).** The opportunity and its board are written in one transaction (WBS-14.7), so an open opportunity always has a board.

```mermaid
sequenceDiagram
    actor Owner
    participant API as opportunities/api.py
    participant OS as OpportunityService
    participant Repo as OpportunityRepository
    participant BS as BoardService
    Owner->>API: POST /opportunities/{id}/publish
    API->>OS: publish(user, id)
    OS->>Repo: get(id, for_update) locks the opportunity
    OS->>OS: owner? draft? deadline in the future?
    OS->>Repo: update(status = open, published_at)
    OS->>BS: opportunity_published(opportunity)
    BS->>BS: create the opportunity board (scope = opportunity)
    Note over OS,BS: one database transaction (repository.transaction()); a failure undoes both
    API-->>Owner: 200 OpportunityOut
```

**Application status (FR-31).** Only the owner sets `under_review`, `accepted` or `rejected`; only the student withdraws, and only before a decision. Each change locks the application row, writes an `application_events` row and an outbox event in the same transaction (data contract of WBS-14.7).

```mermaid
stateDiagram-v2
    [*] --> submitted : student applies
    submitted --> under_review : owner
    submitted --> accepted : owner
    submitted --> rejected : owner
    under_review --> accepted : owner
    under_review --> rejected : owner
    submitted --> withdrawn : student
    under_review --> withdrawn : student
    accepted --> [*]
    rejected --> [*]
    withdrawn --> [*]
```

**Applying (FR-30).** The AI never applies for a student; only the student's own request creates an application.

```mermaid
sequenceDiagram
    actor Student
    participant AS as ApplicationService
    participant OS as OpportunityService
    participant ES as EligibilityService (4.4)
    participant DB as Repository and outbox
    Student->>AS: apply(opportunity_id)
    AS->>AS: verified? (else 403 not_verified)
    AS->>OS: get(opportunity_id)
    AS->>AS: accepts_applications(now)? (else 409 opportunity_not_open)
    AS->>DB: existing application for this student?
    alt already applied
        AS-->>Student: 200 the existing application
    else new
        AS->>ES: rules.evaluate(opportunity, profile, today)
        alt not eligible or cannot be checked
            AS-->>Student: 409 not_eligible, one field error per unmet requirement
        else eligible
            AS->>DB: insert application (submitted) + history row + outbox event
            AS-->>Student: 201 the new application
        end
    end
```

**Interest requests (FR-33).** A request is `pending` until the receiver accepts or declines it, or the sender withdraws it. Only one pending request may exist for each opportunity, student and owner (partial unique index, WBS-14.7); a second request returns the pending one. Every new request and every decision writes an outbox event.

**Boards (FR-46 to FR-51).**

| Rule | Design |
|---|---|
| Which boards exist | One general board (seeded by a migration), one per institution (created with the institution) and one per opportunity (created on its first publication, above). Each board has a Questions tab and a Discussions tab: `posts.kind` is `question` or `discussion`; replies have a parent. |
| Reading | Anyone, without an account; only posts with `visibility = visible` are shown (FR-46). |
| Posting | Verified users only; published without an AI check (FR-47). A visitor gets 401 and an unverified user 403 `not_verified`, so the page asks them to log in or verify. |
| Voting | One row per post and voter (`post_votes`). The same value again withdraws the vote; the other value changes it. A vote on one's own post is rejected with 403 `self_vote` (FR-48). An upvote on an answer emits an event for the credits (FR-56). |
| Best answer | Only the asker accepts, and the answer must be a reply to that question (`accepted_answers`). The service locks the question row, so two acceptances cannot run at the same time (WBS-14.7). Acceptance emits an event for the credits and the boost (FR-49, FR-57). |
| Author role and member label | Every post shows the author's role (`users.role`). The member label is shown only when `memberships` has a current or former record of the author for the board's opportunity or institution (FR-50). |
| Owner answers | On an opportunity board, a reply by the opportunity's owner is marked as an owner answer (FR-49). |
| Reporting | Verified users only. One open report per reporter and post (partial unique index); a second one returns 409 `already_reported`. A new report goes to the admin queue (FR-11, Section 4.1). |

**Knowledge search (FR-52).** It uses the embedding client of Section 5 and PostgreSQL full-text search; it does not call the LLM.

- *Indexing.* When a post is created, edited or hidden, an outbox event starts a background job. The job embeds the post text and stores it with its model and content hash (WBS-14.7, semantic retrieval); a post whose content hash has not changed is not embedded again. Hidden and removed posts are taken out of the index.
- *Searching.* The question is embedded with a 4 s timeout (MC-12). The service takes the closest visible posts by vector similarity and the best full-text matches, and merges the two lists. Each snippet is a short excerpt of a post with a link that opens the post inside its board. If nothing is relevant, the page shows "no answer found" and offers to post the question.

```mermaid
sequenceDiagram
    actor User
    participant KS as KnowledgeSearchService
    participant EC as EmbeddingClient (5)
    participant DB as PostgreSQL
    User->>KS: search(question)
    KS->>EC: embed(question), timeout 4 s
    alt embedding returned
        KS->>DB: nearest visible posts (pgvector) + full-text matches
        KS->>KS: merge and keep the relevant results
    else timeout or error
        KS->>DB: full-text matches only
    end
    KS-->>User: snippets with links, or "no answer found"
```

#### 4.3.4 Interfaces

| Direction | Interface | With | Purpose |
|---|---|---|---|
| Gives | `OpportunityService.get` and `Opportunity.accepts_applications` | 4.4, 4.5, 4.2 (discovery) | Read opportunities and their requirements; know whether one accepts applications |
| Gives | `OpportunityService.list_open()` | 4.4 (eligibility, AI search), 4.5 (chatbot tools) | Every open opportunity with its requirements, newest first |
| Gives | `OpportunityEvents.opportunity_published` | Boards (inside 4.3) | Create the opportunity's board (FR-27), in the same transaction as the publication |
| Gives | Outbox events: `application.status_changed`, `interest_request.sent`, `interest_request.decided`, `post.reply_created` | 4.6 notifications | The four core notification types of FR-61 that come from this module |
| Gives | Outbox events: `post.upvoted`, `answer.accepted` | 4.6 credits | Credit for upvoted and accepted answers, and the boost (FR-56, FR-57) |
| Gives | Reports | 4.1 admin panel | The admin queue (FR-11) |
| Uses | `get_current_user`, `get_optional_user` | 4.1 (WBS-1.1) | The current user, role and verification; a suspended account is refused before any route (Section 6.1) |
| Uses | `rules.evaluate(opportunity, profile, today)` | 4.4 | The eligibility verdict before applying (FR-30) |
| Uses | `EmbeddingClient` | Section 5 | Embeddings of posts and questions |

The event names are a proposal; they are agreed with the owners of notifications and credits before WBS-6.1 and WBS-9.1 are built.

#### 4.3.5 Errors

All errors use the format of Section 6.1.

| What fails | What the module does |
|---|---|
| A field is invalid | 422 with one error per field, so the form shows it next to the field (FR-25) |
| Not logged in, suspended, not verified, or not the owner | 401, 403 `account_suspended`, 403 `not_verified`, 403 `not_owner` |
| An action that the current status does not allow | 409 `invalid_status_change`; nothing changes |
| Applying to a closed opportunity, or when not eligible | 409 `opportunity_not_open`, or 409 `not_eligible` with the unmet requirements |
| Applying twice, or a second pending interest request | 200 with the existing record, as FR-30 and FR-33 require |
| Voting on one's own post, or reporting a post twice | 403 `self_vote`, 409 `already_reported` |
| Two changes to the same opportunity, application or question at the same time | Row lock; the second waits and then sees the new state |
| No database configured (`DATABASE_URL` not set) | 503 `not_configured` on every endpoint; no stand-in data (Section 2, R3) |
| The database fails during a change | The transaction rolls back: no half-saved opportunity, application or event; 500 `internal_error` |
| The embedding call times out (4 s) or fails | The knowledge search uses full-text search only (FR-52, MC-12) |
| An outbox event cannot be delivered | It stays in the outbox and a background job retries it (FR-61, MC-13) |

#### 4.3.6 Coupling and cohesion

Each part is cohesive: one package for one group of requirements, and its service holds all of its rules. The coupling to other modules is low and goes through narrow interfaces: the services read and write only their own tables, call eligibility through one function, and tell notifications and credits about changes through outbox events instead of calling them. Opportunities do not import boards: boards implement `OpportunityEvents`, so WBS-5.1 was built and tested before WBS-9.1 exists. The one strong coupling is deliberate: publishing an opportunity and creating its board share one database transaction (WBS-14.7).

### 4.6 University data agent, credits and notifications

#### Notifications (WBS-12.1)

Najib owns in-app delivery, preferences, inbox and read state (FR-61 to FR-63, UC-17). Amr owns the university data agent and credits. Amr documents those modules separately in [#90](https://github.com/yalcinfu22/SynapseITU/pull/90). The in-app service and repository contracts are in the open [#86](https://github.com/yalcinfu22/SynapseITU/pull/86). PostgreSQL persistence, the outbox worker, scheduler, producer adapters, API and frontend remain planned. The notification, preference and outbox tables are absent from executable revision `001`.

```mermaid
flowchart LR
    APP["Applications and interest requests (6.1)"] --> O["Proposed durable outbox"]
    BOARD["Answers (9.1)"] --> O
    ADMIN["Moderation (2.2)"] --> O
    CREDIT["Boost settlement (11.1)"] --> O
    DEADLINE["Deadline producer (12.1)"] --> O
    O --> WORK["Notification consumer (12.1)"]
    PREF["Per-type preferences"] --> WORK
    WORK --> INBOX["Notifications and read state"]
```

| Responsibility | Design and implementation boundary | Source |
|---|---|---|
| Event production | The owning module writes a stable event key and minimal validated payload with the originating change. Agree recipient/object references and payload shape with each producer. | FR-31, FR-33, FR-61, N-12; data contract |
| Delivery | A consumer reads durable events, checks recipient existence and per-type preference, then inserts once per recipient/event key. The proposed repository contract makes delivery atomic. Outbox completion or an equivalent terminal receipt prevents retries from reviving previously skipped events. | FR-61, FR-63; schema design |
| Unread state | Use nullable `read_at` as the source of truth. Derive the recipient's unread count from unread rows. Mark-read is idempotent and scoped to that recipient. | FR-61, FR-62; proposed `notifications` table |
| Inbox | Read only the caller's notifications, newest first, with object links. Recheck access to the linked object through its module. #86 defines recipient-scoped pagination and safe object references. Agree the frontend navigation contract. | FR-62, NFR-03, UC-17 |
| Preferences | Store per-user/per-event-type enabled state. A disabled type produces no notification. #86 checks preferences at delivery and proposes enabled when no row exists. Review the default and persistent contract. | FR-63; proposed `notification_preferences` table |
| Deadlines | A scheduled producer identifies eligible recipients and deadlines within the next 48 hours. Use a stable key for each reminder event. Agree recipients, deadline changes and timezone handling with 5.1/6.1. | FR-61, UC-17 |
| Retry | Retain failed work and count attempts, allowing at most three retries after the initial failed attempt (NFR-18). Keep failed delivery observable for recovery without losing the event. Recovery ownership and scheduling remain open. | FR-61, NFR-18; proposed `outbox_events` table |
| Deletion | Coordinate confirmation before erasure/token revocation or through the confirmed e-mail channel as N-05 permits. Do not retain erased personal data for later notification delivery. Scrub affected payloads with record owners. | FR-09, FR-61, N-05, NFR-07; data contract |

#86 implements service contracts for six event categories: application status, answers, interest requests, approaching deadlines, moderation outcomes and paid question boosts. It provides inbox pagination, unread counts, idempotent mark-read and per-category preferences. US-47, US-48 and SC-FR-62 remain acceptance targets for the integrated system.

Core producers cover application status, answers, interest requests and approaching deadlines. Moderation and boost outcomes use the same delivery boundary. Opportunity announcements enter this flow only if WBS-5.2 is selected. WBS-12.2 e-mail copies are contingent. Registration/reset mail remains with WBS-1.1/1.2.

Background-job placement is still Section 10 O1. Queue technology, scheduler, retry timing and recovery operation need agreement with Amr and Ahmed Said. This proposal follows the [WBS-14.7 notification and outbox design](https://github.com/yalcinfu22/SynapseITU/blob/43153913d55fb66091a289525ad8657e6ef42711/docs/database-design/schema-design.md) and [deletion contract](https://github.com/yalcinfu22/SynapseITU/blob/43153913d55fb66091a289525ad8657e6ef42711/docs/database-design/data-contract.md).

## 5. AI pipeline design

*(Ahmed Said)* LLM gateway, embeddings, prompts and schemas, fallbacks, tracing and the personal-data rules.

## 6. API specification

*(Yavuz: conventions; module owners: their endpoints)*

### 6.1 Conventions

Every endpoint follows ADR-0004, API conventions (status: *Accepted*; added by [PR #54](https://github.com/yalcinfu22/SynapseITU/pull/54), file `docs/adr/0004-api-conventions.md`). The main rules:

| Topic | Rule |
|---|---|
| URLs | Plural nouns (`/opportunities/{id}`). A state change that is more than a field update is an action: `POST /opportunities/{id}/close`. The current user's own records: `/opportunities/mine`. |
| Methods | `POST` creates (201), `GET` reads (200), `PATCH` changes only the fields that are sent (200), `DELETE` removes (204). |
| JSON | `snake_case` names, UUID IDs made by the backend, ISO 8601 times with a time zone. A list is `{"items": [...]}`. |
| Errors | One body for every error: `{"error": {"code", "message", "fields"}}` (NFR-19). `code` is stable; the frontend shows the Turkish or English text for it. `fields` lists each invalid field by its path in the request, for example `requirements.1.threshold`, so the form shows the error next to the field (FR-25). |
| Status codes | 401 not logged in, 403 not allowed (FR-08) or account suspended (FR-05), 404 not found or not visible to this user, 409 the record's state does not allow the action, 422 invalid field, 500 unexpected error, 503 a service the endpoint needs is not configured or not available (`not_configured`). |
| Current user | Two layers in `backend/app/auth/current_user.py`. `authenticate` finds out who sends the request; the Auth system (WBS-1.1) implements it, and tests replace it. On top of it, `get_current_user` (login required) answers 401 `not_authenticated` without a user and 403 `account_suspended` for a suspended account (FR-05, NFR-03); `get_optional_user` (login optional) treats a suspended account as a visitor. Routes use only these two and never check suspension themselves. |
| Code structure | One package for each module in `backend/app/<module>/`: `schemas.py` (API contract), `models.py`, `service.py` (rules), `repository.py` (storage, ADR-0003), `api.py` (routes). |

**API document.** FastAPI generates the OpenAPI document from the code at `/openapi.json` (interactive view: `/docs`). It is the reference; the tables below are taken from it. Every error response in it uses the `ErrorBody` schema above.

### 6.2 Endpoints

#### Opportunities (WBS-5.1)

Code: `backend/app/opportunities/` (API: PR #54; PostgreSQL storage: PR #68). Status changes: Section 4.3.

| Method | Path | What it does | Login | Request body | Success | Errors |
|---|---|---|---|---|---|---|
| `POST` | `/opportunities` | Create a draft, or publish it as open (FR-25) | Verified owner | `OpportunityCreate` | 201 `OpportunityOut` | 401, 403, 422, 503 |
| `GET` | `/opportunities/mine` | The owner's opportunities, drafts included, newest first | Required | — | 200 `OpportunityList` | 401, 403, 503 |
| `GET` | `/opportunities/{opportunity_id}` | Read one; a draft only by its owner | Optional | — | 200 `OpportunityOut` | 404, 422, 503 |
| `PATCH` | `/opportunities/{opportunity_id}` | Change the sent fields; `requirements` replaces the list (FR-26) | Owner of the record | `OpportunityUpdate` | 200 `OpportunityOut` | 401, 403, 404, 409, 422, 503 |
| `POST` | `/opportunities/{opportunity_id}/publish` | Draft → open; requests the board (FR-27) | Owner of the record | — | 200 `OpportunityOut` | 401, 403, 404, 409, 422, 503 |
| `POST` | `/opportunities/{opportunity_id}/close` | Open → closed (FR-26) | Owner of the record | — | 200 `OpportunityOut` | 401, 403, 404, 409, 422, 503 |
| `POST` | `/opportunities/{opportunity_id}/reopen` | Closed → open; needs a future deadline (FR-73) | Owner of the record | — | 200 `OpportunityOut` | 401, 403, 404, 409, 422, 503 |
| `POST` | `/opportunities/{opportunity_id}/archive` | Draft, open or closed → archived; no more edits (FR-26) | Owner of the record | — | 200 `OpportunityOut` | 401, 403, 404, 409, 422, 503 |

A 422 on a route with `{opportunity_id}` also covers an ID that is not a UUID. Every route answers 503 `not_configured` while no database is configured (Section 2, R3).

**Request bodies.** `OpportunityCreate` has `title`, `description`, `institution_id`, `deadline` (with a time zone), `requirements` (at most 30) and `publish` (true: open; false: draft). `OpportunityUpdate` has the same fields except `publish`, all optional; a field that is sent cannot be `null`. Unknown fields are rejected.

Each requirement has `rule_type`, `threshold`, `must_have` (default true) and `weight` (0–100, default 1). The threshold depends on the rule type (data contract of WBS-14.7, Section 3; evaluated by eligibility, Section 4.4):

| `rule_type` | `threshold` | Example |
|---|---|---|
| `degree_level` | `min`: a degree level | `{"min": "bachelor_student"}` |
| `field_of_study` | `fields`: 1–20 accepted fields | `{"fields": ["Computer Engineering"]}` |
| `skill` | `skill`: one term | `{"skill": "PyTorch"}` |
| `language` | `code` (ISO 639-1) and `min` (CEFR A1–C2) | `{"code": "tr", "min": "C1"}` |
| `grade` | `min` and `scale`; `min` ≤ `scale` | `{"min": 3.0, "scale": 4.0}` |

**Module error codes** (in addition to ADR-0004 and the `account_suspended` and `not_configured` codes of Section 6.1): `opportunity_not_found` (404), `not_owner` and `not_verified` (403), `invalid_status_change` and `opportunity_archived` (409), `invalid_threshold`, `unknown_institution` and `deadline_in_past` (422 field errors).

#### Access, administration and notifications (WBS-1.1, 2.2, 12.1)

The merged current-user guards in [#54](https://github.com/yalcinfu22/SynapseITU/pull/54) are internal dependencies. The local authentication integration prepares registration, session and recovery routers for review. These routers are unmounted in the shared app and are not deployed. [#84](https://github.com/yalcinfu22/SynapseITU/pull/84) and [#86](https://github.com/yalcinfu22/SynapseITU/pull/86) expose service and repository contracts. Endpoint tables for these modules remain pending integration and generated OpenAPI from the mounted app.

Amr owns the import-status endpoints in [#63](https://github.com/yalcinfu22/SynapseITU/pull/63) (WBS-13.2, FR-69, UC-25). They remain unmounted in the shared app. See his endpoint documentation in [#90](https://github.com/yalcinfu22/SynapseITU/pull/90). WBS-2.2 owns the Admin UI integration with that router.

#### Other modules

Each module owner adds a table in the same form. The discovery API contract (FR-42) belongs to WBS-8.3.

## 7. User interface design

*(Ahmet Yusuf)* Page map, the UI principles we apply, and links to the WBS-14.4 design system and the Requirements Analysis wireframes.

## 8. Deployment design

*(Ahmed Said)* Docker images, Compose, staging and production, continuous deployment and backups. It follows the approved Project Plan (WBS-14.6). If the team accepts #43, update the Plan first.

## 9. Traceability

Requirement → component → test. The IDs are the IDs of Requirements Specification v1.0 and Requirements Analysis v1.0. FR-70 to FR-73 are only in the Requirements Analysis. The task-to-requirement mapping is the use case coverage matrix of those documents (Section 3.4.1); this section adds the component and the tests.

How to read the tables:

- **Status** uses three words. **built**: the code is in `dev`. **in review (#n)**: the code is in the open PR #n. **planned**: no code yet.
- The status is the status of the component. It does not say that each requirement of the row is complete.
- **Tests** are paths under `tests/`. `b/` means `tests/backend/`, `f/` means `tests/frontend/`. A test file is listed only when it is in `dev` or in an open PR. "planned" means that the Test Specification (WBS-16.4) will name the tests.
- "not reviewed" marks the test files of an open PR that this section only lists: the review of that PR decides what they prove.
- Owners are the owners of Project Plan Section 4.2.

### 9.1 Functional requirements

Status on 2026-12-05.

| Requirements | Use cases | Component (WBS, owner) | Tests | Status |
|---|---|---|---|---|
| FR-01, FR-05 to FR-08, FR-70 | UC-01, UC-02 | Auth system (1.1, Najib). The current-user dependency `app/auth` is its entry point | `b/unit/test_opportunity_api.py` (the dependency only) | dependency built; rest planned |
| FR-02 to FR-04 | UC-01 | E-mail verification (1.2, Ahmed Said) | planned | planned |
| FR-09 | UC-20 | Account deletion (1.1, Najib; 3.1, Ahmet Yusuf) | planned | planned |
| FR-10 to FR-16 | UC-13, UC-19, UC-22, UC-23 | Admin panel (2.2, Najib) | planned | planned |
| FR-17 to FR-19, FR-71 | UC-03, UC-21 | Profile management (3.1, Ahmet Yusuf) | planned | planned |
| FR-21 | UC-03 | CV summary, `app/cv_summary` (4.2, Ahmet Yusuf) | test files in #65 (not reviewed): `b/unit/test_cv_summary.py`, `test_cv_summary_evaluation.py` | in review (#65) |
| FR-22 to FR-24, FR-60 | UC-04, UC-24 | CV Adaptor (4.1, Ahmet Yusuf) | planned | planned |
| FR-25 to FR-27, FR-73 | UC-05 | Opportunities, `app/opportunities` (5.1, Yavuz) | `b/unit/test_opportunity_service.py`, `test_opportunity_requirements.py`, `test_opportunity_api.py`; `b/acceptance/test_opportunity_scenarios.py`; in #68 (not reviewed): `b/integration/test_opportunity_storage.py` | built; PostgreSQL store in review (#68) |
| FR-30 to FR-33 | UC-09, UC-10 | Applications and interest requests, `app/applications` (6.1, Yavuz) | test files in #73 and #74 (not reviewed): `b/unit/test_application_service.py`, `test_application_api.py`, `test_interest_requests.py`; `b/acceptance/test_application_scenarios.py`, `test_interest_request_scenarios.py` | in review (#73, #74) |
| FR-35, FR-36 | UC-06 | Eligibility search, `app/eligibility` (7.1, Furkan); page `frontend/src/app/search` | `b/unit/test_eligibility_rules.py`, `test_eligibility_verdict.py`; `b/acceptance/test_eligibility_scenarios.py`; `b/unit/test_eligibility_api.py` and `f/search-page.test.tsx` (#55) | rules, verdicts and search service built; endpoint and page in review (#55) |
| FR-37 | UC-06, UC-07 | Eligible pool, `EligibilityService.eligible_pool` in `app/eligibility` (7.1, Furkan) | `b/acceptance/test_eligibility_scenarios.py`; `b/unit/test_ai_search_service.py` (#52) | built; its use by 8.2 in review (#52) |
| FR-38, FR-39 | UC-07 | AI search, `app/ai_search` (8.2, Furkan); page `frontend/src/app/most-fitting` | `b/unit/test_ai_search_ranking.py`, `test_ai_search_service.py`; `b/acceptance/test_ai_search_scenarios.py` (#52); `b/unit/test_ai_search_api.py`, `f/most-fitting-page.test.tsx` (#56) | in review (#52, #56) |
| FR-40, FR-41 | UC-08 | Discovery service (8.3, Ahmet Yusuf), separate service | planned | planned |
| FR-42 | UC-07, UC-08 | Discovery section of the AI search page (8.2, Furkan) over the discovery API (8.3, Ahmet Yusuf) | `b/acceptance/test_ai_search_scenarios.py` (#52): the AI search works without discovery | section planned |
| FR-43 | UC-11 | Candidate ranking (8.4, Ahmed Said) | planned | planned |
| FR-27, FR-46 to FR-51 | UC-12, UC-13 | Boards, `app/boards` (9.1, Yavuz) | test files in #70 and #71 (not reviewed): `b/unit/test_board_service.py`, `test_board_api.py`, `test_board_reactions.py`; `b/acceptance/test_board_scenarios.py`, `test_board_reaction_scenarios.py` | in review (#70, #71) |
| FR-52 | UC-14 | Knowledge search (10.1, Yavuz) | planned | planned |
| FR-53, FR-54 | UC-15 | Chatbot: tools `app/chatbot_tools` (10.3, Furkan); conversation flow, API and page (10.3, Ahmed Said) | `b/unit/test_chatbot_tools.py` (#59) | tools in review (#59); flow planned |
| FR-18, FR-24, FR-48, FR-49, FR-56 to FR-60, FR-72 | UC-16, UC-24 | Credits and the monthly AI limit (11.1, Amr) | planned | planned |
| FR-61 to FR-63 | UC-17 | Notifications (12.1, Najib) | planned | planned |
| FR-65 | UC-18 | Dummy university service, `app/dummy_university` (13.1, Amr), separate service | test file in #40 (not reviewed): `b/unit/test_dummy_university.py` | in review (#40) |
| FR-66 to FR-69 | UC-18, UC-25 | Data agent, `app/university_import` (13.2, Amr) | test files in #63 (not reviewed): `b/unit/test_university_agent.py`, `test_university_program_import.py`, `test_university_import_admin_api.py` | in review (#63) |

The contingent requirements FR-20, FR-28, FR-29, FR-34, FR-44, FR-45, FR-55 and FR-64 (WBS-3.2, 5.2, 5.3, 6.2, 8.5, 8.8, 10.2, 12.2) are not in a sprint. They have no component in this document.

### 9.2 Non-functional requirements

Section 2.8 gives the design means for each quality. This table adds the component and the test or measurement. Status on 2026-12-05.

| NFR | Component (WBS, owner) | Test or measurement | Status |
|---|---|---|---|
| 01, 02 Tokens, password hash | Auth system (1.1, Najib) | planned | planned |
| 03 Access control | Current-user dependency `app/auth` (R8); role check in each router | `b/unit/test_opportunity_api.py`; `test_eligibility_api.py` (#55), `test_ai_search_api.py` (#56); security checklist (15.3) | dependency built; our routes in review |
| 04, 05 HTTPS, secrets, scans | Deployment (14.6, Ahmed Said, Amr); security checklist (15.3) | planned | planned |
| 06, 07 Private storage and consent, allowed fields | Profile management (3.1); each AI feature (R6) | `b/unit/test_ai_search_ranking.py`, `test_ai_search_service.py` (#52); `test_chatbot_tools.py` (#59) | 8.2 and tools in review; rest planned |
| 08 to 12 Performance | Each module; measured in 15.5 | load test and traces (15.5) | planned |
| 13 to 16 Usability, language | UI shell (14.4, Ahmet Yusuf); each page | `f/search-page.test.tsx` (#55): Turkish and English texts; measurements in 15.5 | planned; our pages in review |
| 17 Fallbacks and timeouts | `app/ai` (14.5, Ahmed Said); each AI feature (R5) | `b/unit/test_ai_llm.py`; `test_ai_search_ranking.py` (#52) | gateway built; 8.2 in review |
| 18 Job retries | Notifications (12.1), data agent (13.2), e-mail (1.2) | planned | planned |
| 19 One error format | `app/errors.py` (5.1, Yavuz; ADR-0004) | `b/unit/test_errors.py` | built |
| 20, 21 Backups, availability | Deployment (14.6) | restore test, uptime monitor | planned |
| 22 Schema check of LLM output | `app/ai` (14.5); each AI feature (R7) | `b/unit/test_ai_llm.py`; `test_ai_search_ranking.py` (#52) | gateway built; 8.2 in review (#52), 4.2 in review (#65) |
| 23 No invented CV content | CV summary (4.2), CV Adaptor (4.1), candidate ranking (8.4) | planned | 4.2 in review (#65); rest planned |
| 24 Chatbot answers from platform data | Chatbot tools and flow (10.3) | `b/unit/test_chatbot_tools.py` (#59) | tools in review; flow planned |
| 25 Humans decide; admin switches | Admin panel (2.2); each AI feature | `b/unit/test_ai_search_service.py` (#52): switch-off of the AI search; the other parts planned | 8.2 in review; rest planned |
| 26 AI search precision@5 | Evaluation harness `backend/evaluation` (15.4, Furkan, Amr) | `b/unit/test_evaluation.py`, `test_labelled_set.py`; `test_evaluation_ai_search.py` (#52); the measured run | harness built; AI search system in review (#52); run planned |
| 27 Module structure, CI | One package for each module (R1 to R3); `.github/workflows/ci.yml` (14.2, Furkan) | lint and tests in CI on each PR | built |

NFR-28 belongs to the contingent WBS-6.2 and is not in v1.0.

## 10. Decisions and open points

### 10.1 Decisions of this document

| # | Decision | Where | Source |
|---|---|---|---|
| D1 | A part is **built** only when its code is in `dev`. A part in an open PR is **in review** with the PR number. All other parts are **planned**. Each status table shows its date. | 1.2, 2.3, 2.8, 9 | Submission guide: the documents must match the repository |
| D2 | The IDs are those of Requirements Specification v1.0 and Requirements Analysis v1.0. Where the two differ, the document follows the Requirements Analysis: the user types (UT), FR-19, NFR-06, and FR-70 to FR-73. | 1.3, 2.1, 9 | Released documents |
| D3 | Architecture rules R1 to R8. | 2.4 | NFR-07, NFR-17, NFR-19, NFR-22, NFR-27; ADR-0003, ADR-0004; Plan Section 2 |
| D4 | The LLM and embedding models are those of ADR-0001 and ADR-0002. They replace the Claude API and Voyage row of Plan Section 4.4. ADR-0003 (database access) and ADR-0004 (API conventions) are Accepted. | 2.7 | `docs/adr/` in `dev` |
| D5 | The deployment view is in Section 8. Section 2.6 names only the environments of the approved Plan. | 2.6, 8 | Plan, WBS-16.3 and WBS-14.6 rows |
| D6 | The API tables match `/openapi.json`. A route lists only the status codes that it really returns. | 6 | ADR-0004 |
| D7 | Fallbacks: a failure never looks like an empty result. Each AI feature names its fallback in its Section 4 part, the response says which mode gave the result, and a fallback does not use an AI run. | 2.4 (R5), 4.4, 5 | NFR-17, FR-39, FR-54, FR-59 |
| D8 | Until the adapter of a port exists, the endpoint answers 503 `not_configured`. The app never wires stand-in data. | 2.4 (R3), 4.4 | NFR-27; ADR-0003 |
| D9 | `InMemoryStore` stays in `app/eligibility`. ADR-0003 gives each repository one in-memory version for unit tests, and `app/opportunities` keeps its version in the module in the same way. The app does not wire it (R3). | 4.4 | ADR-0003 |
| D10 | The contingent activities and NFR-28 are not in the design of v1.0. | 2.8, 9 | Plan, contingent WBS items |

### 10.2 Open points

| # | Question | Owner | Reason |
|---|---|---|---|
| O1 | Where do the background jobs run (data agent, notification jobs, retries)? For example, the backend image with a second start command, or inside the API process. | Amr, Najib, Ahmed Said | The Plan has background work (WBS-13.2, 12.1; NFR-18), and Section 8 must show where it runs. |
| O2 | Do the log lines (and, if agreed, the error body) carry one request id? | Yavuz, Ahmed Said | NFR-19 asks for errors that are logged without personal data. One id for each request lets us join the lines of one request. |
| O3 | Which text does a page show for a suspended account (403 `account_suspended`)? Until a decision, each page shows the unified error text. | Ahmet Yusuf, Najib | The text is the same on every page, so it belongs to the UI shell (WBS-14.4) and the Auth system (WBS-1.1). |
| O4 | The CV consent text of WBS-3.1: it must name DeepInfra and the processing in the US, and ADR-0001 asks for the approval of the TA for the changed name. Who writes the text, and when do we ask the TA? | Ahmet Yusuf, Ahmed Said | FR-19 of the Requirements Analysis: the consent names every external service that receives CV data. ADR-0001 lists the two actions (the name, and the transfer abroad under KVKK). |
