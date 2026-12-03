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

One rule applies to the whole document: a part is **built** only when its code is in `dev`. All other parts are **planned**. Each status table shows its date.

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
| Not logged in; not a student, or suspended; AI search without a verified e-mail | 401; 403 `forbidden`; 403 `not_verified` |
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

## 5. AI pipeline design

*(Ahmed Said)* LLM gateway, embeddings, prompts and schemas, fallbacks, tracing and the personal-data rules.

## 6. API specification

*(Yavuz: conventions; module owners: their endpoints)* The conventions of ADR-0004, one table for each endpoint generated from `/openapi.json`, and the discovery API contract (FR-42).

### 6.2 Endpoints

#### Eligibility search (WBS-7.1)

Code: `backend/app/eligibility/` (PR #47, #55). Design: Section 4.4.

| Method | Path | What it does | Login | Request | Success | Errors |
|---|---|---|---|---|---|---|
| `GET` | `/eligibility/opportunities` | Search the open opportunities; each result has its verdict and reasons (FR-35, FR-36) | Student, not suspended (verification not needed) | Query: `q` (at most 200 characters), `institution`, `eligible_only` (default false) | 200 `SearchOut` | 401, 403, 404, 422, 503 |

`SearchOut` has `items` and `hint`. `hint` is `relax_filters` when there is no result, otherwise `null`. Each item has:

| Field | Content |
|---|---|
| `opportunity` | `id`, `title`, `description`, `institution`, `deadline` (a date or `null`) |
| `verdict` | `eligible`, `not_eligible` or `cannot_check` |
| `blockers` | `not_open`, `deadline_passed`; empty for an opportunity that accepts applications |
| `unmet` | Must-have requirements that are not met |
| `cannot_check` | Must-have requirements that cannot be checked |

Each requirement in `unmet` and `cannot_check` has `requirement_id`, `rule_type`, `threshold`, `status` (`not_met` or `cannot_check`) and `reason`. The page builds the text from these fields in Turkish or English.

**Reason codes:** `degree_too_low`, `field_not_accepted`, `skill_missing`, `language_missing`, `language_too_low`, `grade_too_low` (not met); `grade_scale_differs`, `missing_profile_data`, `invalid_requirement` (cannot be checked).

**Module error codes:** `forbidden` (403: not a student, or suspended), `profile_not_found` (404), `not_configured` (503).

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

Every outcome is a 200: the last four are the alternative flows of UC-07, not errors. Each item has `opportunity` (the fields of the eligibility search), `reason` (text of the LLM; `null` in a fallback) and `missing_plus` (plus requirements that are not met or cannot be checked, in the requirement form of the eligibility search). Only an `ok` with the mode `llm` uses one run of the monthly limit.

**Module error codes:** `forbidden` and `not_verified` (403), `profile_not_found` (404), `not_configured` (503).

The chatbot tools (WBS-10.3) have no HTTP endpoint: the conversation flow calls them in the process (Section 4.4).

## 7. User interface design

*(Ahmet Yusuf)* Page map, the UI principles we apply, and links to the WBS-14.4 design system and the Requirements Analysis wireframes.

## 8. Deployment design

*(Ahmed Said)* Docker images, Compose, staging and production, continuous deployment and backups. It follows the approved Project Plan (WBS-14.6). If the team accepts #43, update the Plan first.

## 9. Traceability

*(Furkan)* Requirement → component → test.

## 10. Decisions and open points

*(Furkan)* The decisions of this document and the points that are still open. The list grows until the release.

### Open points

| # | Question | Owner | Reason |
|---|---|---|---|
| O1 | Where do the background jobs run (data agent, notification jobs, retries)? For example, the backend image with a second start command, or inside the API process. | Amr, Najib, Ahmed Said | The Plan has background work (WBS-13.2, 12.1; NFR-18), and Section 8 must show where it runs. |
| O2 | Do the log lines (and, if agreed, the error body) carry one request id? | Yavuz, Ahmed Said | NFR-19 asks for errors that are logged without personal data. One id for each request lets us join the lines of one request. |
| O3 | `InMemoryStore` in `app/eligibility`: keep it in the module or move it to `tests/`, by the rule of ADR-0003 when the team accepts it. | Furkan | R3 is about wiring, and the app does not wire it. ADR-0003 (Proposed) allows one in-memory version for unit tests. |
