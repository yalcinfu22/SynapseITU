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
- The API tables must match the OpenAPI document that the backend generates (`/openapi.json`). Describe only code that is in `dev`.

## 1. Introduction

*(Furkan)* Purpose, scope, references and terms.

## 2. Architectural design

*(Furkan)* Context diagram, sub-system table (sub-system, description, owner), deployment view, list of the decision records (ADR-0001 to ADR-0004), and how the main NFRs are met.

ADR-0004 (API conventions) has the status *Proposed*. This document follows it and marks it as Proposed until the team accepts it.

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
| 4.4 | Eligibility and AI search | Furkan |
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

#### Other modules

Each module owner adds a table in the same form. The discovery API contract (FR-42) belongs to WBS-8.3.

## 7. User interface design

*(Ahmet Yusuf)* Page map, the UI principles we apply, and links to the WBS-14.4 design system and the Requirements Analysis wireframes.

## 8. Deployment design

*(Ahmed Said)* Docker images, Compose, staging and production, continuous deployment and backups. It follows the approved Project Plan (WBS-14.6). If the team accepts #43, update the Plan first.

## 9. Traceability

*(Furkan)* Requirement → component → test.

## 10. Decisions and open points

*(Furkan)* The decisions of this document and the points that are still open.
