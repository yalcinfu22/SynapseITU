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

## 5. AI pipeline design

*(Ahmed Said)* LLM gateway, embeddings, prompts and schemas, fallbacks, tracing and the personal-data rules.

## 6. API specification

*(Yavuz: conventions; module owners: their endpoints)*

### 6.1 Conventions

Every endpoint follows [ADR-0004](https://github.com/yalcinfu22/SynapseITU/blob/dev/docs/adr/0004-api-conventions.md) (status: *Proposed*). The main rules:

| Topic | Rule |
|---|---|
| URLs | Plural nouns (`/opportunities/{id}`). A state change that is more than a field update is an action: `POST /opportunities/{id}/close`. The current user's own records: `/opportunities/mine`. |
| Methods | `POST` creates (201), `GET` reads (200), `PATCH` changes only the fields that are sent (200), `DELETE` removes (204). |
| JSON | `snake_case` names, UUID IDs made by the backend, ISO 8601 times with a time zone. A list is `{"items": [...]}`. |
| Errors | One body for every error: `{"error": {"code", "message", "fields"}}` (NFR-19). `code` is stable; the frontend shows the Turkish or English text for it. `fields` lists each invalid field by its path in the request, for example `requirements.1.threshold`, so the form shows the error next to the field (FR-25). |
| Status codes | 401 not logged in, 403 not allowed (FR-08), 404 not found or not visible to this user, 409 the record's state does not allow the action, 422 invalid field, 500 unexpected error. |
| Current user | Routes get the user from `get_current_user` (login required) or `get_optional_user` (login optional). The Auth system (WBS-1.1) implements both; routes do not change. |
| Code structure | One package for each module in `backend/app/<module>/`: `schemas.py` (API contract), `models.py`, `service.py` (rules), `repository.py` (storage, ADR-0003), `api.py` (routes). |

**API document.** FastAPI generates the OpenAPI document from the code at `/openapi.json` (interactive view: `/docs`). It is the reference; the tables below are taken from it. Every error response in it uses the `ErrorBody` schema above.

### 6.2 Endpoints

#### Opportunities (WBS-5.1)

Code: `backend/app/opportunities/` (PR #54). Status changes: Section 4.3.

| Method | Path | What it does | Login | Request body | Success | Errors |
|---|---|---|---|---|---|---|
| `POST` | `/opportunities` | Create a draft, or publish it as open (FR-25) | Verified owner | `OpportunityCreate` | 201 `OpportunityOut` | 401, 403, 422 |
| `GET` | `/opportunities/mine` | The owner's opportunities, drafts included, newest first | Required | — | 200 `OpportunityList` | 401 |
| `GET` | `/opportunities/{opportunity_id}` | Read one; a draft only by its owner | Optional | — | 200 `OpportunityOut` | 404, 422 |
| `PATCH` | `/opportunities/{opportunity_id}` | Change the sent fields; `requirements` replaces the list (FR-26) | Owner of the record | `OpportunityUpdate` | 200 `OpportunityOut` | 401, 403, 404, 409, 422 |
| `POST` | `/opportunities/{opportunity_id}/publish` | Draft → open; requests the board (FR-27) | Owner of the record | — | 200 `OpportunityOut` | 401, 403, 404, 409, 422 |
| `POST` | `/opportunities/{opportunity_id}/close` | Open → closed (FR-26) | Owner of the record | — | 200 `OpportunityOut` | 401, 403, 404, 409, 422 |
| `POST` | `/opportunities/{opportunity_id}/reopen` | Closed → open; needs a future deadline (FR-26) | Owner of the record | — | 200 `OpportunityOut` | 401, 403, 404, 409, 422 |
| `POST` | `/opportunities/{opportunity_id}/archive` | Draft, open or closed → archived; no more edits (FR-26) | Owner of the record | — | 200 `OpportunityOut` | 401, 403, 404, 409, 422 |

A 422 on a route with `{opportunity_id}` also covers an ID that is not a UUID.

**Request bodies.** `OpportunityCreate` has `title`, `description`, `institution_id`, `deadline` (with a time zone), `requirements` (at most 30) and `publish` (true: open; false: draft). `OpportunityUpdate` has the same fields except `publish`, all optional; a field that is sent cannot be `null`. Unknown fields are rejected.

Each requirement has `rule_type`, `threshold`, `must_have` (default true) and `weight` (0–100, default 1). The threshold depends on the rule type (data contract of WBS-14.7, Section 3; evaluated by eligibility, Section 4.4):

| `rule_type` | `threshold` | Example |
|---|---|---|
| `degree_level` | `min`: a degree level | `{"min": "bachelor_student"}` |
| `field_of_study` | `fields`: 1–20 accepted fields | `{"fields": ["Computer Engineering"]}` |
| `skill` | `skill`: one term | `{"skill": "PyTorch"}` |
| `language` | `code` (ISO 639-1) and `min` (CEFR A1–C2) | `{"code": "tr", "min": "C1"}` |
| `grade` | `min` and `scale`; `min` ≤ `scale` | `{"min": 3.0, "scale": 4.0}` |

**Module error codes** (in addition to ADR-0004): `opportunity_not_found` (404), `not_owner` and `not_verified` (403), `invalid_status_change` and `opportunity_archived` (409), `invalid_threshold`, `unknown_institution` and `deadline_in_past` (422 field errors).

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
