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
| 6 API specification | Each module owner adds their endpoints. Yavuz owns the conventions. |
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
| Credits | Credit ledger and the monthly AI limit (WBS-11.1) | Amr | backend module | in review (#88) |
| Notifications | In-app notifications (WBS-12.1) | Najib | backend module | planned |
| University data | Dummy university service and data agent (WBS-13.1, 13.2) | Amr | separate service; job | 13.1 in review (#40), 13.2 in review (#63) |
| AI foundation | LLM gateway, embedding client, usage records (WBS-14.5) | Ahmed Said | `app/ai` | in dev; tracing planned |
| Database | Schema design and baseline (WBS-14.7, 14.3) | Amr | `docs/database-design/` | design in dev; baseline in review (#49) |
| UI shell | Layout, design system, TR and EN texts (WBS-14.4) | Ahmet Yusuf | `frontend/` | planned |
| CI/CD | Lint and tests in CI, branch protection, deployment workflow (WBS-14.2) | Furkan | `.github/workflows/` | in dev |
| Deployment | Staging, production, backups (WBS-14.6) | Ahmed Said, Amr | Docker, Compose | Compose in review (#45) |
| Evaluation harness | Matching baselines and metrics (WBS-15.4) | Furkan, Amr | `backend/evaluation/` | in dev |

### 2.4 Architecture rules

| Rule | Text | Source |
|---|---|---|
| R1 | Each module is one backend package with its own router, schemas, service and tests. | NFR-27; ADR-0004 |
| R2 | A module owns its tables. Other modules read that data only through the interface of the owner, never from the tables. | NFR-27; ADR-0003 |
| R3 | A module gets data of another module through a port that it defines, and the owner of the data writes the adapter. The app never wires stand-in data: until the adapter exists, the endpoint answers "not configured". In-memory fakes are for tests only. | NFR-27; ADR-0003 |
| R4 | Every LLM and embedding call goes through `app/ai` (WBS-14.5). No feature calls a provider directly, and there is no shared search service. | Plan Section 2, key dependencies |
| R5 | A failure never looks like an empty result. Each AI feature has its fallback, and "no data" and "error" are different answers. Details in Section 5. | NFR-17, FR-39, FR-54 |
| R6 | A component that calls an AI provider gets only the allowed fields, never the user record. Details in Section 5. | NFR-07 |
| R7 | The LLM reads platform data only through fixed read-only tools, and every LLM output is checked against a schema. Details in Section 5. | FR-53, NFR-22 |
| R8 | All endpoints use one error format and one current-user dependency. | NFR-19; ADR-0004 |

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

| ADR | Decision | Status on 2026-12-06 | Where | Replaces |
|---|---|---|---|---|
| 0001 | LLM: Qwen3.5 9B, fallback Gemma 4 12B, on DeepInfra | Accepted | `dev` | Plan 4.4: Claude API |
| 0002 | Embeddings: Qwen3-Embedding-0.6B (1024 dimensions), fallback bge-m3, on DeepInfra | Accepted | `dev` | Plan 4.4: Voyage embeddings |
| 0003 | Database access from the backend | Accepted (2026-12-05) | `dev` | — |
| 0004 | API conventions | Accepted (2026-12-05) | `dev` | — |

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

### 3.1 Executable foundation (WBS-14.3)

Status on 2026-12-06: built (revision `001`).

PostgreSQL stores structured application data. Alembic tracks schema changes in one revision chain. Revision `001` enables pgvector and creates the baseline tables in `dev` ([#49](https://github.com/yalcinfu22/SynapseITU/pull/49), [#62](https://github.com/yalcinfu22/SynapseITU/pull/62)).

| Area | Tables and keys | Rules |
|---|---|---|
| Identity | `institutions.id`, `institution_domains.domain`, `users.id` | Institutional domains and unique user emails use normalized lowercase values. User roles are student, owner or admin. |
| Student profile | `student_profiles.user_id` is a primary key and a foreign key to `users.id` | At most one profile per user. Education, skills, projects and interests are JSON arrays. Preferences are a JSON object. |
| Opportunities | `opportunities.id`, institution FK, optional owner FK | Titles contain text. Deadlines are timezone-aware. Status is draft, open, closed or archived. |
| Opportunity retrieval | `opportunity_embeddings` keyed by opportunity and model | Each 1,024-dimensional vector belongs to a model and content hash. Keyword search uses a GIN index on the opportunity's generated search document. |

The agreed sequence after `001` is `002`–`006` (WBS-5.1, WBS-9.1 and WBS-6.1), followed by catalogue revision `007` (#63, `down_revision = "006"`) and credit revisions `008`–`009` (#88). Revision `008` follows `007`.

### 3.2 Feature schemas (WBS-14.7)

Status on 2026-12-06.

| Area | Main data structures and constraints | Status |
|---|---|---|
| Opportunity requirements | Each typed requirement belongs to one opportunity. Its payload is validated according to its rule type. | Executable revision `002` is in review in [#68](https://github.com/yalcinfu22/SynapseITU/pull/68). |
| Boards and posts | `group_boards` has one board per scope target. A reply in `posts` shares its parent's board and `author_role` preserves the role at posting time (FR-50). | `003` in review ([#70](https://github.com/yalcinfu22/SynapseITU/pull/70)). |
| Votes, answers, membership and reports | `post_votes` permits one vote per user and post. A composite FK in `accepted_answers` requires a reply to the same question. `memberships` records scoped membership. `reports` permits one open report per reporter and target. | `004` in review ([#71](https://github.com/yalcinfu22/SynapseITU/pull/71)). |
| Applications and history | `applications` permits one application per student and opportunity. `application_events.seq` orders changes. | `005` in review ([#73](https://github.com/yalcinfu22/SynapseITU/pull/73)). |
| Interest requests | `interest_requests` permits one pending request per opportunity, student and owner. | `006` in review ([#74](https://github.com/yalcinfu22/SynapseITU/pull/74)). |
| University catalogue | The source, record type and external ID identify a record. Links connect positions to a required lab and an optional programme. Run and source-run rows retain outcomes and counts. An archival timestamp keeps retired records out of active search (FR-65–FR-69). | `007` in review ([#63](https://github.com/yalcinfu22/SynapseITU/pull/63)). |
| Credits and AI usage | Monthly usage is keyed by student and UTC month. Reserved and settled runs occupy capacity. Ledger entries balance each movement and user or escrow accounts cannot overdraw (FR-56–FR-60, FR-72). | `008`–`009` in review ([#88](https://github.com/yalcinfu22/SynapseITU/pull/88)). |
| Notifications | The logical schema deduplicates inbox records per recipient and event key. Producers write durable events with the originating transaction. | Delivery contract in review ([#86](https://github.com/yalcinfu22/SynapseITU/pull/86)). PostgreSQL adapter and worker planned. |

The [schema design and relationship diagrams](https://github.com/yalcinfu22/SynapseITU/blob/dev/docs/database-design/schema-design.md) give the remaining tables and links. The [data contract](https://github.com/yalcinfu22/SynapseITU/blob/dev/docs/database-design/data-contract.md) defines transaction boundaries, status history and per-domain deletion rules. The [migration plan](https://github.com/yalcinfu22/SynapseITU/blob/dev/docs/database-design/migration-plan.md) defines review and upgrade checks. Confirm each new revision against the current chain before merging it.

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

### 4.4 Eligibility, AI search and chatbot tools

*(Furkan)* Status on 2026-12-03. The module has three parts. The conversation flow that calls the chatbot tools is in Section 4.5.

| Part | WBS | Package | Page | Status |
|---|---|---|---|---|
| Eligibility search | 7.1 | `eligibility` | `/search` | In review (PR #47 engine, #55 endpoint and page) |
| AI search "Most fitting for me" | 8.2 | `ai_search` | `/most-fitting` | In review (PR #52 ranking, #56 endpoint and page) |
| Chatbot tools | 10.3 (tools) | `chatbot_tools` | — | In review (PR #59) |

#### 4.4.1 Responsibility

The eligibility part compares a student's profile with the structured requirements of each open opportunity and gives one verdict: eligible, not eligible or cannot be checked, with one reason for each requirement that is not met (FR-35, FR-36). It also gives the eligible pool to the AI search (FR-37). The AI search ranks the eligible pool by the fit with the student's CV summary and gives one reason for each result (FR-38); when an AI call fails, it gives a simpler order and says so (FR-39). The chatbot tools are five read-only functions over the open opportunities and the university records; the LLM of the chatbot reads platform data only through them (FR-53). The module does not store opportunities or profiles (Sections 4.3, 4.2), does not make the CV summary (4.2), does not count AI runs (4.6) and does not run the conversation (4.5).

#### 4.4.2 Class diagram

```mermaid
classDiagram
    direction LR
    class EligibilityService {
        search(student_id, query, filters, eligible_only) SearchResult
        eligible_pool(student_id) Evaluation[]
    }
    class Store {
        <<port>>
        open_opportunities()
        profile(student_id)
    }
    class Evaluation {
        opportunity
        verdict
        blockers
        unmet
        cannot_check
        missing_plus
    }
    class AISearchService {
        run(student_id, key) Result
    }
    class Ranker {
        rank(summary, pool) Ranking
    }
    class CvSummaries {
        <<port, 4.2>>
        text(student_id)
    }
    class FeatureSwitch {
        <<port, 4.1>>
        is_on(feature)
    }
    class Allowance {
        <<port, 4.6>>
        reserve(student_id, feature, key)
        settle(reservation)
        release(reservation)
    }
    class EmbeddingClient {
        <<Section 5>>
    }
    class LLMGateway {
        <<Section 5>>
    }
    class ChatbotTools {
        definitions
        call(name, arguments) dict
    }
    class Opportunities {
        <<port>>
        open_opportunities()
        opportunity(id)
    }
    class UniversityRecords {
        <<port, 4.6>>
        active(kind)
        get(id)
        links(id)
    }

    EligibilityService --> Store
    EligibilityService ..> Evaluation : rules.evaluate
    AISearchService --> EligibilityService : eligible pool
    AISearchService --> CvSummaries
    AISearchService --> FeatureSwitch
    AISearchService --> Allowance
    AISearchService --> Ranker
    Ranker --> EmbeddingClient
    Ranker --> LLMGateway
    ChatbotTools --> Opportunities
    ChatbotTools --> UniversityRecords
    ChatbotTools ..> Evaluation : accepts_applications
```

A class with `<<port>>` is an interface that this module defines (Section 1.4). The owner of the data writes the adapter (R3). `Store` and `Opportunities` have the same method names, so one adapter of WBS-5.1 serves the three parts.

#### 4.4.3 Detailed design

**Verdict (FR-36).** The rules are pure functions in `eligibility/rules.py`: one function for each rule type of the data contract (WBS-14.7): `degree_level`, `field_of_study`, `skill`, `language`, `grade`. Each function returns met, not met or cannot be checked. `evaluate(opportunity, profile, today)` puts the results together:

```mermaid
flowchart TD
    A["Opportunity and profile"] --> B{"Open, and the deadline has not passed?"}
    B -- no --> N["Not eligible<br/>blocker: not_open or deadline_passed"]
    B -- yes --> C{"A must-have requirement is not met?"}
    C -- yes --> N2["Not eligible<br/>one reason for each unmet requirement"]
    C -- no --> D{"A must-have requirement cannot be checked?"}
    D -- yes --> X["Cannot be checked<br/>reason: missing_profile_data or invalid_requirement"]
    D -- no --> E["Eligible"]
```

- Plus requirements (`must_have = false`) never change the verdict. The results that are not met are kept as `missing_plus` for the AI search page.
- Text values are compared in one normal form: the Turkish letters are folded, the case does not matter, and the word order does not matter. A skill is met when all words of the required skill are in one skill of the student. A field of study must have the same words: a wrong "met" would put an opportunity into the eligible pool.
- A profile entry with an unknown level is not used. A requirement with an invalid threshold gives cannot be checked with the reason `invalid_requirement` and one warning in the log, with no profile data (NFR-19).
- The search keeps opportunities that share a term with the keywords, most shared terms first, and applies the institution filter. With no result, it returns the hint `relax_filters` (UC-06 A1).

**One AI search run (UC-07).** The page sends a new key for each run. The service reserves one run before the work, settles it only after an LLM ranking, and releases it in every other case, so a fallback does not use a run (FR-59, data contract of WBS-14.7).

```mermaid
sequenceDiagram
    actor Student
    participant API as ai_search/api.py
    participant S as AISearchService
    participant AL as Allowance (4.6)
    participant ES as EligibilityService
    participant R as Ranker
    participant AI as app/ai (5)
    Student->>API: POST /ai-search/runs with a key
    API->>S: run(student_id, key)
    S->>S: switch on? CV summary ready?
    S->>AL: reserve(student_id, "ai_search", key)
    alt limit reached
        S-->>Student: outcome limit_reached
    else reserved
        S->>ES: eligible_pool(student_id)
        alt empty pool
            S->>AL: release
            S-->>Student: outcome empty_pool
        else pool has opportunities
            S->>R: rank(summary, pool)
            R->>AI: embed the CV summary and the new opportunity texts (4 s)
            R->>R: shortlist: the 20 most similar
            R->>AI: score batches of 5 in parallel, schema checked (12 s)
            alt LLM ranking
                S->>AL: settle
                S-->>Student: outcome ok, mode llm, a reason for each item
            else LLM failed
                S->>AL: release
                S-->>Student: outcome ok, mode similarity
            else embedding failed
                S->>AL: release
                S-->>Student: outcome ok, mode full_text
            end
        end
    end
```

| Design point | How | Why |
|---|---|---|
| Shortlist | Cosine similarity between the CV summary vector and the opportunity vectors; the best 20 go to the LLM | NFR-09: the LLM reads a fixed, small number of texts |
| Batches | The shortlist is cut into batches of 5 with a similar mix; one LLM call for each batch, all in parallel; the first error stops the others | NFR-09; one bad batch must not give a half ranking |
| Output check | Each batch has its own schema: only the ids of the batch, each exactly once, score 0–100, a reason of 1–400 characters | NFR-22 |
| Order | By score; equal scores keep the similarity order | The same input gives the same order |
| What the LLM gets | The CV summary; for each opportunity the id, title, institution and the first 1000 characters of the description. No user record | NFR-07, R6 |
| Vector cache | Opportunity vectors are kept in memory by model and text hash (at most 5000). The CV summary vector is never kept | NFR-09. NFR-06: no copy of personal data outside the private storage |
| Fallbacks | LLM fails: similarity order, no reasons. Embedding fails: order by shared terms. The response gives the mode, and the page shows a note | FR-39, NFR-17, R5 |

The page runs the search when it opens, shows the missing plus requirements of each result, and has a "Run again" button. It keeps a result in the session storage of the tab for 15 minutes, by user, and uses it only on a reload or on "back", so a reload does not use a second run.

**One tool call (FR-53, FR-54).** The conversation flow (Section 4.5) gives the tool definitions to the LLM and calls `ChatbotTools.call(name, arguments)` for each tool call of the LLM.

```mermaid
sequenceDiagram
    participant F as Conversation flow (4.5)
    participant T as ChatbotTools
    participant P as Opportunities or UniversityRecords
    F->>T: call(name, arguments)
    alt unknown tool or invalid arguments
        T-->>F: found false, error unknown_tool or invalid_arguments
    else valid call
        T->>P: read
        alt the store fails
            P--xT: exception
            T--xF: exception (not "no data")
        else data read
            T->>T: keep the allowed fields
            T-->>F: found, results, sources
        end
    end
```

| Tool | Input | Result |
|---|---|---|
| `search_opportunities` | `query`, `institution`, `deadline_from`, `limit` (1–10) | Open opportunities: id, title, institution, deadline, summary |
| `get_opportunity` | `id` | One open opportunity with its description and requirements |
| `compare_opportunities` | `ids` (2–5, different) | The same fields for each id; `not_found` lists the other ids |
| `search_university_records` | `query`, `kind`, `institution`, `limit` | Programs, labs and positions: id, kind, name, institution, summary, source URL |
| `get_university_record` | `id` | One record with its allowed details and its links (a position to its lab and program) |

- Every answer has the same frame: `found`, `results`, `sources`. `sources` names each record that the answer used (type, id, title, source URL), so the chat can link to it (NFR-24). `found: false` means that no record matches; the chat then says "not in our data" (FR-54).
- The tools take no user data and return no personal data. `details` of a university record has only the allowed fields of its kind: program (`department`, `degree_level`), lab (`research_areas`), position (`position_type`, `status`, `application_deadline`). All other keys are dropped (NFR-07, R6).
- The tools search by keywords only and make no AI call. They show only opportunities that accept applications, by the same rule as the blockers of the verdict (`accepts_applications`).

#### 4.4.4 Interfaces

| Direction | Interface | With | Purpose |
|---|---|---|---|
| Gives | `EligibilityService.eligible_pool(student_id)` | AI search (inside 4.4) | The one way to the eligible pool (FR-37) |
| Gives | `rules.evaluate(opportunity, profile, today)` | 4.3 applications | The verdict before applying (FR-30) |
| Gives | `ChatbotTools.definitions` and `call(name, arguments)` | 4.5 chatbot | Fixed read-only tools (FR-53) |
| Gives | `GET /eligibility/opportunities`, `POST /ai-search/runs` | Frontend | Section 6.2 |
| Uses | `Store` / `Opportunities`: open opportunities with requirements; the student's profile | 4.3 (WBS-5.1), 4.2 (WBS-3.1) | Input of the rules |
| Uses | `CvSummaries.text(student_id)` | 4.2 (WBS-4.2) | The ready CV summary |
| Uses | `FeatureSwitch.is_on("ai_search")` | 4.1 (WBS-2.2) | The admin switch (FR-15) |
| Uses | `Allowance.reserve`, `settle`, `release` | 4.6 (WBS-11.1) | The monthly AI limit (FR-59) |
| Uses | `UniversityRecords.active`, `get`, `links` | 4.6 (WBS-13.2) | Active university records |
| Uses | `EmbeddingClient`, `LLMGateway` | Section 5 (WBS-14.5) | Every AI call (R4) |
| Uses | `get_current_user`, `ApiError` | 4.1; Section 6.1 | Current user and error format (R8) |

The discovery section of the AI search page (FR-42) is planned. The adapters of the ports are planned too; until they exist, both endpoints answer 503 `not_configured` (R3).

#### 4.4.5 Errors

| What fails | What the module does |
|---|---|
| Not logged in; suspended account; not a student; AI search without a verified e-mail | 401; 403 `account_suspended` (Section 6.1); 403 `forbidden`; 403 `not_verified` |
| The student has no profile | 404 `profile_not_found`; the page links to the profile page |
| A port has no adapter yet | 503 `not_configured` |
| The profile does not have the data for a requirement | Cannot be checked, reason `missing_profile_data`; the page asks the student to complete the profile |
| A requirement has an invalid threshold | Cannot be checked, reason `invalid_requirement`; one warning in the log; the search continues |
| The AI switch is off, no CV summary, the limit is reached, or the pool is empty | 200 with the outcome `switch_off`, `no_cv_summary`, `limit_reached` or `empty_pool`. These are the alternative flows of UC-07, not errors |
| The LLM call fails, times out (12 s) or returns an invalid output | Similarity order with a note; the run is released (FR-39) |
| The embedding call fails or times out (4 s) | Order by shared terms with a note; the run is released (FR-39) |
| The LLM calls a tool that does not exist, or with invalid arguments | The answer has `error` with `unknown_tool` or `invalid_arguments`, so the LLM can correct the call |
| A store fails | The exception goes up: 500 `internal_error` with no details for an endpoint; an exception to the conversation flow for a tool. It is never an empty result (R5) |

#### 4.4.6 Coupling and cohesion

Each part is one package with one task. The rules are pure functions with no database, no HTTP and no AI call, so they are tested alone and used again by the search, the eligible pool, applications and the tools. The three parts get all data of other modules through small ports and have no table of their own, so they were built and tested before the modules that own the data. The AI search knows the eligibility part only through `eligible_pool`, and the provider only through `app/ai`. One coupling is deliberate: the AI search and the tools use the read models of the eligibility part (`Opportunity`, `Requirement`), so one adapter serves all three.

### 4.6 University data agent, credits and notifications

#### University data agent (WBS-13.2)

**Responsibility.** The Data Agent keeps programmes, labs and positions current and preserves provenance (FR-65–FR-69, UC-18, UC-25). Status on 2026-12-06: in review ([#63](https://github.com/yalcinfu22/SynapseITU/pull/63)). The integration smoke test covers live MIT import through local Ollama.

```mermaid
classDiagram
    ImportAgent --> ImportSource : reads enabled sources
    ImportAgent --> CatalogueStore : stores validated snapshots
    CatalogueStore --> UniversityRecord : persists records and links
    ImportAgent --> ImportRun : records outcomes
```

**Detailed design.** PR #63 runs the agent in its own Compose service, `university-agent`, with `python -m app.university_import.agent --interval-seconds 3600` by default. The shared deployment decision is tracked in Section 10.2 (O1). A PostgreSQL advisory lock prevents overlapping runs. The Dummy University adapter reads all three catalogue endpoints, validates ownership and links, then stores parents before positions in one transaction. Only a complete, authoritative catalogue can archive missing records. The MIT adapter asks the LLM gateway to select a numbered passage and stores the selected source text with its URL.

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

**Interfaces.**

| Direction | Interface | Consumer or dependency |
|---|---|---|
| Uses | HTTP catalogue and public page | WBS-13.1 and configured university sources |
| Provides | Active records, typed links and source URLs | Chatbot tools (4.4). The adapter strips email addresses and phone numbers from text and caps descriptions at 300 characters before forwarding them (NFR-07). |
| Provides | Import run status | Admin routes (6.2, FR-69) |

**Errors.** A source gets one initial attempt and up to three retries (NFR-18). Exhaustion keeps stored records and the last success timestamp intact and does not stop the other sources. The smoke test in #63 covers repeat imports, update and archival, chatbot reads, and an HTTP 503 during a partial snapshot.

**Coupling and cohesion.** The worker owns ingestion and provenance. Shared authentication, the API connection dependency, and the mounted chatbot store are integration points.

#### Credits and AI allowance (WBS-11.1)

**Responsibility.** AI features share a monthly allowance (FR-59). The credit ledger records rewards, boosts and confirmed paid CV Adaptor runs (FR-56–FR-60, FR-72, UC-16, UC-24). Status on 2026-12-06: allowance and ledger in review ([#88](https://github.com/yalcinfu22/SynapseITU/pull/88)). PostgreSQL tests cover concurrent reservations and credit spending. Shared app wiring is planned.

```mermaid
classDiagram
    class Allowance {
        reserve(student_id, feature, key)
        settle(reservation)
        release(reservation)
    }
    InMemoryAllowance ..|> Allowance
    PostgresAllowance ..|> Allowance
    AISearch ..> Allowance : feature ai_search
    ChatService ..> Allowance : feature chatbot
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

**Interfaces.**

| Direction | Interface | Consumer or dependency |
|---|---|---|
| Provides | `Allowance.reserve`, `settle`, `release` | One adapter serves AI Search (4.4, `ai_search`) and the planned chatbot integration (4.5, `chatbot`). |
| Uses | Credit policy and feature switches | WBS-2.2 ([#84](https://github.com/yalcinfu22/SynapseITU/pull/84)) |
| Uses | Vote, post, acceptance and profile events | Community and profile modules |
| Provides | Question settlement outbox event | Notification delivery (WBS-12.1). The handoff is planned (O7). |

**Errors.** An exhausted allowance returns no reservation. The ledger refuses overdrafts and conflicting reuses of a credit event key. Failed or cancelled work releases its allowance or refunds the paid hold.

**Coupling and cohesion.** Policy reading, credit posting and feature execution use separate interfaces. Recovery of abandoned reservations needs the feature runner's durable result.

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

#### Eligibility search (WBS-7.1)

Code: `backend/app/eligibility/` (PR #47, #55). Design: Section 4.4.

| Method | Path | What it does | Login | Request | Success | Errors |
|---|---|---|---|---|---|---|
| `GET` | `/eligibility/opportunities` | Search the open opportunities; each result has its verdict and reasons (FR-35, FR-36) | Student, not suspended (verification not needed) | Query: `q` (at most 200 characters), `institution`, `eligible_only` (default false) | 200 `SearchOut` | 401, 403, 404, 422, 503 |

`SearchOut` has `items` and `hint`. `hint` is `relax_filters` when there is no result, otherwise `null`. Each item is a `SearchItemOut`:

| Field | Content |
|---|---|
| `opportunity` | An `OpportunityBrief`: `id`, `title`, `description`, `institution`, `deadline` (a date or `null`) |
| `verdict` | `eligible`, `not_eligible` or `cannot_check` |
| `blockers` | `not_open`, `deadline_passed`; empty for an opportunity that accepts applications |
| `unmet` | Must-have requirements that are not met |
| `cannot_check` | Must-have requirements that cannot be checked |

Each requirement in `unmet` and `cannot_check` is a `RequirementResult`. It has `requirement_id`, `rule_type`, `threshold`, `status` (`not_met` or `cannot_check`) and `reason`. The page builds the text from these fields in Turkish or English.

**Reason codes:** `degree_too_low`, `field_not_accepted`, `skill_missing`, `language_missing`, `language_too_low`, `grade_too_low` (not met); `grade_scale_differs`, `missing_profile_data`, `invalid_requirement` (cannot be checked).

**Module error codes:** `forbidden` (403: not a student), `profile_not_found` (404), `not_configured` (503).

#### AI search (WBS-8.2)

Code: `backend/app/ai_search/` (PR #52, #56). Design: Section 4.4.

| Method | Path | What it does | Login | Request body | Success | Errors |
|---|---|---|---|---|---|---|
| `POST` | `/ai-search/runs` | Run "Most fitting for me" once (FR-38, FR-39) | Verified student, not suspended | `RunIn` | 200 `RunOut` | 401, 403, 404, 422, 503 |

`RunIn` has `key`: a UUID that the page makes new for each run. `RunOut` has `outcome`, `mode` and `items`.

| `outcome` | Meaning | `mode` and `items` |
|---|---|---|
| `ok` | A ranked list | `mode` is `llm` (AI ranking), `similarity` or `full_text` (fallbacks, FR-39); `items` in rank order |
| `switch_off` | An admin turned the feature off (FR-15) | `null`, empty |
| `no_cv_summary` | The student has no ready CV summary | `null`, empty |
| `limit_reached` | The monthly limit is reached (FR-59) | `null`, empty |
| `empty_pool` | The student is eligible for no open opportunity | `null`, empty |

Every outcome is a 200: the last four are the alternative flows of UC-07, not errors. Each item has `opportunity` (an `OpportunityBrief`), `reason` (text of the LLM; `null` in a fallback) and `missing_plus` (plus requirements that are not met or cannot be checked, each a `RequirementResult`). Only an `ok` with the mode `llm` uses one run of the monthly limit.

**Module error codes:** `forbidden` and `not_verified` (403), `profile_not_found` (404), `not_configured` (503).

For both endpoints, a suspended account gets 403 `account_suspended` from the current-user dependency before the module runs (Section 6.1).

The chatbot tools (WBS-10.3) have no HTTP endpoint: the conversation flow calls them in the process (Section 4.4).

#### Data Agent and credit options (WBS-13.2 and WBS-11.1)

Status on 2026-12-06: the import status routes are in review ([#63](https://github.com/yalcinfu22/SynapseITU/pull/63)) and shared app mounting is planned. The credit options route is in review ([#88](https://github.com/yalcinfu22/SynapseITU/pull/88)).

| Endpoint | Access and request | 200 response | Current errors |
|---|---|---|---|
| `GET /admin/university-import/runs` | Active admin. Optional `limit` from 1 to 100, default 20. | Array of runs, newest first, with timestamps, outcome and successful and failed source counts. | 401 login required, 403 forbidden, 422 invalid limit, 503 store unavailable. |
| `GET /admin/university-import/runs/{run_id}` | Active admin. `run_id` is a UUID. | Run summary and per-source status, source URL, attempts, counts and last successful sync. | 401 login required, 403 forbidden, 404 unknown run, 422 invalid UUID, 503 store unavailable. |
| `GET /credits/ai-allowance` | Active, verified student. Uses identity from the shared login. | `remaining_runs`, `credit_balance`, `extra_cv_adaptor_run_cost`, `can_buy_extra_cv_adaptor_run`. | 401 login required, 403 forbidden or unverified, 503 credit options unavailable. |

The table describes the route code in the cited branches. The import router's error envelopes and list response still need review against ADR-0004 and verification in the shared app's generated OpenAPI once mounted.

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
| O5 | One function removes contact data from texts for AI providers in `app/redaction.py` (WBS-8.2, 10.3), and the CV summary has its own function in PR #65. Do we keep one shared function, and where? | Furkan, Ahmet Yusuf | NFR-07 asks for one rule for all AI inputs. Two functions can remove different things. |
| O6 | Sections 5.4 and 8.1 (PR #89): local Ollama for the demo is the proposal #43, and the TA has not answered it; the approved Plan has cloud servers. The default model setting (Qwen3.5 4B) differs from ADR-0001 (Qwen3.5 9B, hosted provider). Which model and which place do the demo and the NFR-26 measurement use? | Ahmed Said, the team | The Plan and ADR-0001 are the approved sources. A change needs the TA's answer to #43 and an update of the ADR. |
| O7 | How does the credit settlement outbox map to the notification worker's event identity and transaction boundary? | Amr, Najib | Credit events and notification delivery must use a consistent deduplication key. |
