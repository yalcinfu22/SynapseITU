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

## 5. AI pipeline design

*(Ahmed Said)* LLM gateway, embeddings, prompts and schemas, fallbacks, tracing and the personal-data rules.

## 6. API specification

*(Yavuz: conventions; module owners: their endpoints)* The conventions of ADR-0004, one table for each endpoint generated from `/openapi.json`, and the discovery API contract (FR-42).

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
