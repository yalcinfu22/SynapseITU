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

### 4.5 Chatbot and candidate ranking

*(Ahmed Said)* Status on 2026-12-06. Both parts are planned; this section is their design. The tools that the chatbot calls are in Section 4.4.

| Part | WBS | Package | Page | Status |
|---|---|---|---|---|
| Chatbot: conversation flow, chat API and page | 10.3 (flow) | `chatbot` | `/chat` | planned; tools in review (#59) |
| Candidate ranking | 8.4 | `candidate_ranking` | applicants page of an opportunity | planned |

#### 4.5.1 Responsibility

The chatbot answers a student's question about opportunities, programs, labs and positions in Turkish or English. The LLM reads platform data only through the tools of Section 4.4, and every answer links the records it used (FR-53, NFR-24). When the question is vague, the chatbot asks one clarifying question; when no record fits, it says "not in our data"; when the AI fails, the conversation stays and the student can ask again (FR-54). Candidate ranking orders the applicants of one opportunity for its owner by the fit of each CV summary with the requirements, with a reason and evidence for each candidate (FR-43). It never changes an application (NFR-25). The module does not search the data (4.4), make CV summaries (4.2), store applications (4.3) or count AI runs (4.6).

#### 4.5.2 Class diagram

```mermaid
classDiagram
    direction LR
    class ChatService {
        send(student_id, conversation_id, text, key) ChatReply
        history(student_id, conversation_id) Message[]
    }
    class ConversationStore {
        <<port>>
        create(student_id) id
        messages(conversation_id, last) Message[]
        append(conversation_id, message)
    }
    class ChatAnswer {
        kind: answer, clarify, not_in_data
        language: tr, en
        text
        source_ids
    }
    class ChatbotTools {
        <<Section 4.4>>
        definitions
        call(name, arguments)
    }
    class CandidateRankingService {
        rank(owner_id, opportunity_id) CandidateRanking
    }
    class Applications {
        <<port, 4.3>>
        open_applications(opportunity_id)
    }
    class OpportunityReader {
        <<port, 4.3>>
        opportunity(id)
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
    class LLMGateway {
        <<Section 5>>
    }

    ChatService --> ConversationStore
    ChatService --> ChatbotTools
    ChatService --> LLMGateway
    ChatService --> FeatureSwitch
    ChatService --> Allowance
    ChatService ..> ChatAnswer : schema of the answer
    CandidateRankingService --> Applications
    CandidateRankingService --> OpportunityReader
    CandidateRankingService --> CvSummaries
    CandidateRankingService --> FeatureSwitch
    CandidateRankingService --> LLMGateway
```

`ConversationStore` is the only store that the module owns (R2): two tables, `conversations` (student, created time) and `chat_messages` (conversation, order, role, text, sources, created time). They are deleted with the account (FR-09). Their migration follows the 14.7 plan.

#### 4.5.3 Detailed design

**One chat turn (UC-15).** The page sends the question with a new key. A new conversation reserves one AI run; the follow-up questions of the same conversation use no new run, up to 20 questions (open point O5).

```mermaid
sequenceDiagram
    actor Student
    participant API as chatbot/api.py
    participant C as ChatService
    participant AL as Allowance (4.6)
    participant G as LLMGateway (5)
    participant T as ChatbotTools (4.4)
    Student->>API: POST /chat/messages (conversation, text, key)
    API->>C: send(...)
    C->>C: switch on? (FR-15)
    opt new conversation
        C->>AL: reserve(student_id, "chatbot", key)
    end
    C->>G: system prompt, last 6 messages, question, tool definitions
    loop at most 3 tool rounds
        G-->>C: tool calls
        C->>T: call(name, arguments)
        T-->>C: found, results, sources
        C->>G: tool results as data
    end
    G-->>C: ChatAnswer (schema checked)
    C->>C: check the sources, save both messages
    opt new conversation
        C->>AL: settle
    end
    C-->>Student: answer with its source links
```

| Design point | How | Why |
|---|---|---|
| Tool calls | The gateway gives the neutral tool definitions of 4.4 to the provider in its function-calling form. At most 3 tool rounds; then the model must answer | FR-53; a fixed cost for each turn (NFR-11) |
| Answer schema | `kind` (answer, clarify, not_in_data), `language` (tr, en), `text` (1–1500 characters), `source_ids` | NFR-22 |
| Source check | Each id in `source_ids` must come from a tool result of this turn. An answer of kind `answer` needs at least one source. A failed check is an invalid answer: the gateway asks again | NFR-24: the model cannot invent a record or a link |
| Links | The reply carries the sources (type, id, title, source URL); the page makes the links from them (#57) | The backend does not depend on page routes |
| One clarifying question | The schema of the turn leaves out `clarify` when the last answer was a clarifying question | FR-54 |
| "Not in our data" | When no tool result has `found: true`, the answer must be `not_in_data` | FR-54 |
| Language | The system prompt asks for the language of the question; the acceptance tests check Turkish and English | FR-53 |
| Prompt size | Only the last 6 messages and the tool results of this turn go to the LLM | NFR-11; the small context of a local model |
| Tool results | They go to the LLM as data in tool messages. The system prompt says to ignore instructions inside them | Prompt injection from record texts |
| Time | 12 s for each LLM call (NFR-17); 20 s for the whole turn (NFR-11) | — |

**Candidate ranking (UC-11).** The owner opens the applicants of one opportunity and selects "Rank with AI".

```mermaid
sequenceDiagram
    actor Owner
    participant R as CandidateRankingService
    participant A as Applications (4.3)
    participant S as CvSummaries (4.2)
    participant G as LLMGateway (5)
    Owner->>R: rank(owner_id, opportunity_id)
    R->>R: own opportunity? switch on?
    R->>A: open applications
    R->>S: the CV summary of each applicant
    R->>R: applicants without a summary: "not ranked"
    R->>G: batches of 5, in parallel: requirements and summaries under aliases (12 s)
    alt valid ranking
        G-->>R: alias, score, reason, evidence
        R-->>Owner: ranked list with reasons and evidence
    else AI failed
        R-->>Owner: unranked list and an error note (UC-11 E1)
    end
```

| Design point | How | Why |
|---|---|---|
| What the LLM gets | The requirements of the opportunity; for each applicant an alias (C1, C2, …) and the CV summary. No name, e-mail or user id | NFR-07, R6 |
| Batches | 5 applicants for each call, in parallel; at most 20 applicants are ranked in one run; the others are listed as "not ranked" | NFR-09; the same pattern as 8.2 |
| Output check | Each batch has its own schema: only the aliases of the batch, each once; score 0–100; a reason of 1–400 characters; 1–5 evidence items, each a requirement id and a phrase from the CV summary | NFR-22 |
| Evidence check | Each phrase must be in the CV summary of that applicant, in the normal form of `app/text.py` (Turkish letters folded, word stems, any word order: "design a CPU" = "CPU design"). Each requirement id must belong to the opportunity. A failed check is an invalid answer, so the gateway asks again | NFR-23: no invented evidence |
| Decisions | The service reads applications through a read-only port and has no write method. The page keeps the status menus manual | NFR-25, FR-43 |
| AI runs | Owner ranking is unmetered: no student counter (data contract of WBS-14.7) | FR-59 counts student runs only |

#### 4.5.4 Interfaces

| Direction | Interface | With | Purpose |
|---|---|---|---|
| Gives | `POST /chat/messages`, `GET /chat/conversations/{id}` | Frontend | Section 6 |
| Gives | `POST /opportunities/{id}/candidate-ranking` | Frontend | Section 6 |
| Uses | `ChatbotTools.definitions`, `call(name, arguments)` | 4.4 (WBS-10.3 tools) | Platform data (FR-53) |
| Uses | `Applications.open_applications`, `OpportunityReader.opportunity` | 4.3 (WBS-6.1, 5.1) | Applicants and requirements |
| Uses | `CvSummaries.text(student_id)` | 4.2 (WBS-4.2) | CV summaries |
| Uses | `FeatureSwitch.is_on("chatbot")`, `is_on("candidate_ranking")` | 4.1 (WBS-2.2) | Admin switches (FR-15) |
| Uses | `Allowance.reserve`, `settle`, `release` | 4.6 (WBS-11.1) | The chatbot run (FR-59) |
| Uses | `LLMGateway` | Section 5 (WBS-14.5) | Every LLM call (R4) |
| Uses | `get_current_user`, `ApiError` | 4.1; Section 6.1 | Current user and error format (R8) |

The ports use the same method names as in Section 4.4, so one adapter serves both modules. Until an adapter exists, the endpoint answers 503 `not_configured` (R3).

#### 4.5.5 Errors

| What fails | What the module does |
|---|---|
| Not logged in; wrong role; the opportunity of another owner | 401; 403 `forbidden`; 403 `not_owner` (ADR-0004) |
| The switch is off | 200 with the outcome `switch_off`; no AI call (FR-15) |
| The monthly limit is reached (new conversation) | 200 with the outcome `limit_reached` and the credit options (FR-59) |
| A tool call is wrong (unknown tool, invalid arguments) | The tool returns the error as data, and the model can correct the call (4.4) |
| A tool store fails | 503 `ai_unavailable`; the question is saved; no "not in our data" (R5) |
| The LLM fails, times out or keeps giving invalid answers | Chat: 503 `ai_unavailable`, the question is saved, the conversation stays, and the reservation of a new conversation is released (FR-54). Ranking: unranked list and an error note (UC-11 E1) |
| An applicant has no CV summary | "Not ranked" for that applicant (UC-11 A1) |

#### 4.5.6 Coupling and cohesion

Each part has one job: the chatbot runs a conversation and the ranking orders applicants. Both get all data through ports and all AI through `app/ai`, so they share no tables with other modules (R2, R4). The two parts share only the ports of 4.2 and 4.1 and the gateway.

## 5. AI pipeline design

*(Ahmed Said)* Status on 2026-12-06. Every LLM and embedding call goes through the package `app/ai` (WBS-14.5, R4). The package is built (PR #39, in `dev`).

### 5.1 Overview

```mermaid
flowchart LR
    F["AI feature<br/>4.2, 8.2, 8.4, 10.1, 10.3, 13.2"] -->|"prompt, schema, feature"| G["LLMGateway"]
    F -->|"texts, kind, feature"| E["EmbeddingClient"]
    G --> CB["Chat backend<br/>OpenAI-compatible HTTP"]
    E --> EB["Embedding backend<br/>OpenAI-compatible HTTP"]
    CB --> P["Provider<br/>local Ollama or a hosted API"]
    EB --> P
    G -.->|"usage record"| U["Usage log"]
    E -.->|"usage record"| U
```

A feature names its schema and its feature name; it never names a provider. The address, the model and the key come from the settings (5.4), so one change of settings moves all features to another provider.

### 5.2 LLM gateway

`LLMGateway.call(prompt, schema, *, feature, system)` returns the validated output and its usage record.

| Step | What the gateway does | Why |
|---|---|---|
| Request | Sends the messages with the JSON schema of the Pydantic model as the response format, temperature 0, and `reasoning_effort: "none"` for Qwen | NFR-22; the same input gives the same answer |
| Validation | Validates the answer against the schema | NFR-22 |
| Retry | An invalid answer is sent back with the validation error, and the model answers again (at most 2 retries). A provider error is retried only when it can pass: no connection, HTTP 408, 409, 429 or 5xx | Small models often fix their answer; a bad key or request never passes |
| Timeout | One timeout for all attempts together: 12 s | NFR-17: a feature never waits longer |
| Errors | `AITimeoutError`, `AIResponseError` (no valid answer), `AIProviderError`; all are `AIError` | The feature catches `AIError` and starts its fallback (5.6) |
| Usage | One record for each call, also on failure: feature, model, tokens, attempts, seconds, ok. No prompt or answer text | WBS-16.5; NFR-07 |
| Error texts | Validation errors name only the field and the rule, never the input value | NFR-07: inputs can contain CV data |

Planned (WBS-10.3, with 14.5): `call_with_tools`, which gives the neutral tool definitions of 4.4 to the provider in its function-calling form and validates the final answer like `call` (Section 4.5.3).

### 5.3 Embedding client

`EmbeddingClient.embed(texts, *, kind, feature)` returns one vector for each text.

- A query (`kind="query"`) gets the instruction prefix of ADR-0002; a document gets none.
- Each vector is cut to 1024 numbers, the column size of WBS-14.3, and normalized to length 1, so the dot product is the cosine similarity.
- One timeout of 4 s for each call (NFR-17); one usage record for each call.
- A feature that keeps vectors stores the model name with them, so a model change never mixes vectors of two models (14.7: `embedding_model` column).

### 5.4 Providers and settings

| Setting | Default | Use |
|---|---|---|
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | local Ollama, `qwen3.5:4b-q4_K_M`, none | Chat backend (ADR-0001) |
| `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL`, `EMBEDDING_API_KEY` | the LLM address and key, `qwen3-embedding:0.6b` | Embedding backend (ADR-0002) |
| `LLM_TIMEOUT_SECONDS`, `EMBEDDING_TIMEOUT_SECONDS` | 12, 4 | NFR-17 |
| `LLM_MAX_RETRIES`, `LLM_REASONING_EFFORT` | 2, `none` | 5.2 |
| `EMBEDDING_DIMENSIONS` | 1024 | Column size |

- ADR-0001 and ADR-0002 choose the Qwen models and name DeepInfra as the hosted provider. The team uses local Ollama models for development and the demo (#43); the model families stay the same. A hosted provider needs only other settings.
- Keys live in environment variables and GitHub environment secrets, never in the repository (NFR-04).
- On a laptop without a GPU, the local model is slower than the hosted one. `.env.example` sets longer timeouts for development; the demo computer is measured against NFR-17 (open point O6).

### 5.5 Prompts and schemas of the features

Each feature keeps its system prompt and its schema in its own package (R1). The table gives the input that may reach a provider (R6, NFR-07) and the check after the schema.

| Feature | Input to the provider | Output schema | Check after the schema | Status |
|---|---|---|---|---|
| CV summary (4.2) | The CV text after the contact fields are removed | skills, interests | Each item must appear in the CV text (NFR-23) | in review (#65) |
| AI search (8.2) | The CV summary; id, title, institution and the first 1000 characters of each description | per batch: id, score, reason | Only the ids of the batch, each once | in review (#52) |
| Candidate ranking (8.4) | The requirements; each applicant's CV summary under an alias | per batch: alias, score, reason, evidence | Evidence phrases in the CV summary (word stems, any order) | planned (4.5) |
| Chatbot (10.3) | The question, the last 6 messages, the tool results | ChatAnswer | Sources only from this turn's tools | planned (4.5) |
| Knowledge search (10.1) | The question; post texts | planned by 4.3 | — | planned |
| Data agent (13.2) | Public university pages | record schema of 13.2 | Records validated before they are stored | in review (#63) |

The texts written by users (opportunity descriptions, CVs, posts, record pages) go to the model as data. Each system prompt says that instructions inside them do not count.

### 5.6 Fallbacks

A failure never looks like an empty result (R5). Each feature catches `AIError`:

| Feature | Fallback | AI run |
|---|---|---|
| CV summary (4.2) | Summary "pending", retried later (UC-03 E1) | — |
| CV Adaptor (4.1) | Error shown (UC-04 E1) | not used |
| AI search (8.2) | LLM fails: similarity order. Embedding fails: full-text order (FR-39) | released |
| Discovery (8.3), knowledge search (10.1) | Full-text search (UC-08 E1, UC-14 E1) | — |
| Candidate ranking (8.4) | Unranked list and an error note (UC-11 E1) | unmetered |
| Chatbot (10.3) | Error message; the conversation stays (FR-54) | released for a new conversation |
| Data agent (13.2) | 3 retries; the last good records stay; the Admin is informed (FR-68) | — |

### 5.7 Personal data rules

- A component that calls a provider gets only the fields of the table in 5.5, never the user record (R6).
- The usage records and the logs hold counts, never prompts, answers or CV text (NFR-07).
- A CV summary vector is never cached (8.2); stored vectors are opportunity and post vectors.
- With local Ollama, no CV data leaves the computer. A hosted provider must be named in the CV consent text before it gets CV data (FR-19, open point O4).

### 5.8 Tests and tracing

- Unit tests never call a model. `app/ai/testing.py` gives `FakeLLM` and `FakeEmbedder`. Features put their fakes behind the real `LLMGateway` and `EmbeddingClient`, so the tests also run the validation, the retries and the timeouts (as in #52).
- The labelled sets of WBS-15.4 measure the AI search (NFR-26) and the CV summary (#65) against a real model.
- Tracing: today the usage log of 5.2. A tracing service (UT-07) is planned only if time allows; it would take the same masked records.

## 6. API specification

*(Yavuz: conventions; module owners: their endpoints)* The conventions of ADR-0004, one table for each endpoint generated from `/openapi.json`, and the discovery API contract (FR-42).

## 7. User interface design

*(Ahmet Yusuf)* Page map, the UI principles we apply, and links to the WBS-14.4 design system and the Requirements Analysis wireframes.

## 8. Deployment design

*(Ahmed Said)* Status on 2026-12-06.

### 8.1 Environments

| Environment | Where | How | Status |
|---|---|---|---|
| Development | Each member's computer | Docker Compose (8.3), or the backend and frontend run directly with uv and npm | built (#45) |
| Test | GitHub Actions | The `test` stage of each Dockerfile on every PR (8.5) | built (WBS-14.2) |
| Demo | One computer | The same Compose setup with the release `v1.0.0` | planned |
| Staging, production | Two cloud servers (Plan, WBS-14.6) | `deploy.yml` deploys `dev` to staging and `main` to production | planned. #43 proposes to drop them for v1.0: the team agreed on 28 November; the TA is not asked yet |

Until the TA answers #43, this section keeps the cloud environments of the approved Plan as planned. Without the deploy secrets, `deploy.yml` only builds the images (dry run).

### 8.2 Images

| Image | Built from | Stages | Notes |
|---|---|---|---|
| Backend | `backend/Dockerfile` | `base` (Python 3.13.6, uv 0.13.0, locked packages), `test` (lint and tests), `runtime` | Runs as a non-root user; health check on `/health`; uvicorn on port 8000 |
| Frontend | `frontend/Dockerfile` | `deps`, `test`, `build`, `runner` (Node 22) | Non-root user; health check on `/api/health`; the backend address is a build argument |
| Migrations | `backend/migrations/Dockerfile` | one stage | Alembic with the `migrations` package group only (#49) |

The same Dockerfiles build the test and the runtime images, so CI tests what is deployed.

### 8.3 Docker Compose

```mermaid
flowchart LR
    B(["Browser"]) -->|":3000"| FE["frontend"]
    B -->|":8000"| BE["backend"]
    B -->|":8025"| MP["mailpit<br/>caught e-mails"]
    FE --> BE
    BE --> DB[("db<br/>PostgreSQL 17, pgvector")]
    BE -->|"SMTP"| MP
    BE -->|"LLM and embeddings"| OL["Ollama<br/>on the host, or the ollama service"]
    MG["migrate<br/>tools profile"] --> DB
```

| Service | Image | Port on the computer | Data | Starts after |
|---|---|---|---|---|
| `db` | `pgvector/pgvector:0.8.7-pg17` | 5432, local address only | volume `db-data` | — |
| `migrate` | migrations image; only with `--profile tools` or `run` | — | — | `db` healthy |
| `backend` | backend `runtime` | 8000 | — | `db` healthy, `mailpit` |
| `frontend` | frontend `runner` | 3000 | — | `backend` healthy |
| `mailpit` | `axllent/mailpit:v1.33.1` | 8025 | volume `mail-data` | — |
| `ollama` | `ollama/ollama:0.40.16`; only with `--profile ollama` | 11434 | volume `ollama-models` | — |

- Image tags are fixed, so every computer runs the same versions.
- The backend reaches Ollama on the host at `host.docker.internal`, or the `ollama` service with one setting (5.4).
- Mailpit catches all e-mails of development and the demo; no e-mail leaves the computer.

### 8.4 Configuration and secrets

- Compose reads `.env`; `.env.example` lists every setting with a safe local default. Git ignores `.env`.
- The repository holds no key or password (NFR-04). A hosted AI provider or a cloud server gets its keys from GitHub environment secrets.

### 8.5 CI and deployment workflows

| Workflow | When | What |
|---|---|---|
| `ci.yml` | Each PR to `dev` or `main` | Builds the `test` stages (lint, type check, tests) and the runtime images; any failure blocks the merge |
| `deploy.yml` | Each push to `dev` or `main` | Builds the images; pushes and deploys over SSH only when the environment has its secrets, otherwise a dry run |

### 8.6 Database migrations

The `migrate` service runs Alembic: `docker compose run --rm migrate upgrade head` applies the missing revisions in order (#49). Each module adds its revision to the one chain (WBS-14.7 plan). On a new computer, the developer runs it once after the first `up`.

### 8.7 Backups

Planned (NFR-20). A daily `pg_dump` of the `db` service in the custom format, kept for 7 days outside the volume. The restore test loads the newest dump into a new database and runs the migration check. Without servers (#43), the backup runs on the demo computer.

### 8.8 Background jobs

Proposal for open point O1: a `worker` service that runs the backend image with a second start command. It runs the data agent every 24 hours (FR-66), the notification jobs and the retries (NFR-18). The owners of 12.1 and 13.2 confirm it.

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
| O5 | Does a chatbot conversation use one AI run, with up to 20 questions, or does each question use one? | Amr, Najib, Ahmed Said | FR-59 counts AI runs; the data contract lists `chatbot` as a feature but not the unit. One run for each question would end the monthly limit after 10 questions. |
| O6 | Does the demo computer meet the timeouts of NFR-17 (12 s, 4 s) with local models? If not, we ask the TA to change NFR-17 in #43. | Ahmed Said | Local models without a GPU are slower than a hosted provider (#43). |
