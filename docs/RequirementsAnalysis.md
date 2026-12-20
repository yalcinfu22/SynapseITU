# Software Engineering: Requirements Analysis

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG411E Software Engineering (2026–2027 Fall) |
| **Report name** | Requirements Analysis |
| **Project title** | SynapseITU |
| **Group name / number** | The Goats |
| **Group members** | Yavuz Selim Yağlıca — 150220103, Furkan Yalçın — 150220116, Ahmed Said Gülşen — 150220044, Ahmet Yusuf Kurukız — 150240716, Najib Attar — 150220905, Amr Naweel Zuhdi Taweel — 150220937 |
| **Instructor** | Assoc. Prof. Dr. Ayşe Tosun |
| **Submission date** | 2026-11-29 |
| **Document version** | 1.1 (revision of released v1.0) |

---

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 1.0 | 2026-11-08 | The Goats | All | Added | Requirements Specification. |
| 1.0 | 2026-11-29 | The Goats | 1–5 | Added, updated | Added the UI Model, Flow Diagrams and FR-73 (reopen, WBS-5.1); shortened to the word limit; applied the TA review; Issue #48 fixes and behavioral models by Furkan Yalçın. AI providers follow ADR-0001 and ADR-0002. |
| 1.1 | 2026-12-20 | Ahmet Yusuf Kurukız | 2, 3.1–3.2, 4.3, 4.7, 5.3 | Corrected | Addressed the 13 December TA feedback in PR #66: balanced DFDs, completed DFD explanations, corrected mockups and error feedback, restored acceptance-test traceability and documented the v1.0 ID consolidation below. No new functional scope. |

### Identifier changes in the released Requirements Analysis v1.0

To keep references in Design Specification v1.0 and the Test Specification stable, this revision retains the Analysis IDs. The following crosswalk explicitly records the changes from Requirements Specification v1.0; prefix source IDs with RS and Analysis IDs with RA when comparing documents.

| User type in RS v1.0 | Corresponding RA v1.0 user type |
|---|---|
| UT-01 Visitor; UT-02 Student; UT-03 Owner | UT-01; UT-02; UT-03 (unchanged) |
| UT-04 Verified user | Not a separate actor: verified Student or Owner (UT-02/03) |
| UT-05 Admin | UT-04 |
| UT-06 Data Agent | Internal process, not an external actor |
| UT-07 LLM provider; UT-08 Embedding provider; UT-09 Tracing service; UT-10 E-mail service | UT-05; UT-06; UT-07; UT-08 |
| UT-11 Dummy university API; UT-12 Public university pages | Combined as UT-09 University sources |
| UT-13 Discovery service; UT-14 Credit service | Internal platform services, not external actors |

| RA narrative | RS v1.0 scenarios consolidated into it (original IDs) |
|---|---|
| SC-01 Joining | SC-01 Registration; SC-02 Login/logout/reset |
| SC-02 Building a profile | SC-03 CV upload/summary; SC-21 Profile completeness |
| SC-03 Finding opportunities | SC-06 Eligibility search; SC-07 AI search; SC-08 Discovery |
| SC-04 Applying | SC-04 CV Adaptor; SC-09 Application/status; SC-24 Extra CV Adaptor run |
| SC-05 Selecting candidates | SC-05 Publish opportunity; SC-10 Interest requests; SC-11 Candidate ranking |
| SC-06 Asking the community | SC-12 Boards; SC-14 Knowledge search; SC-16 Boost/credits |
| SC-07 Asking the chatbot | SC-15 Chatbot; SC-17 Notifications |
| SC-08 Operating the platform | SC-13 Moderation; SC-18 University import; SC-19 AI settings; SC-22 Manage users; SC-23 Audit log; SC-25 Import failures |
| SC-09 Leaving | SC-20 Account deletion |

RS scenarios SC-26–33 remain contingent: announcements (FR-28), calendar (FR-29), e-mail notifications (FR-64), CV autofill (FR-20), application chat (FR-34), team matching (FR-44), teammate ratings (FR-45), open-web access (FR-55). The contingent UC-26–28 were omitted from the Analysis v1.0 use-case descriptions; the requirements and user story IDs remain listed in Section 2.1. Essential UC-01–25 retain their IDs and detailed flows; the shorter narratives are groupings, not replacement requirement IDs. No contingent feature is promoted to the baseline by this revision. RS NFR-28 (contingent application chat, FR-34/WBS-6.2) is no longer a standalone non-functional requirement row; its at-most-2-second delivery target (MC-15) remains in the note in Section 2.2 and applies only if chat enters a sprint.

---

## 1. Introduction

SynapseITU connects students with research opportunities (lab positions, assistantships, graduate programs, industry projects) and their owners. It checks eligibility, ranks eligible opportunities with AI, adapts CVs, answers questions with a platform-only chatbot, keeps university data current and hosts Questions & Discussions boards with credits.

**Conventions.** T-##, D-##, WBS and MC-## (measurable criteria) IDs come from the Project Plan. "AT US-##" and "AT FR-##" identify the acceptance cases in Section 3.2 (user-story and requirement-specific tests). The change-log crosswalk distinguishes the RS and RA scenario and user type IDs. ADR-0001 and ADR-0002 record the team's AI model decisions.

---

## 2. System Requirements

### 2.1 Functional Requirements

IDs follow version 1.0; split behaviors received FR-70 to FR-72, and the new reopen behavior FR-73.

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-01 | T-01 | D-01 | The system shall register a Visitor as an unverified Student or Owner with name, institutional e-mail and password, and e-mail a verification link. | Must | AT US-01 (A) |
| FR-70 | T-01 | D-01 | The system shall reject a registered e-mail or a password shorter than 10 characters. | Must | AT US-01 (B, C) |
| FR-02 | T-01 | D-01 | The system shall verify an account through a link valid for 24 hours if the e-mail domain is allowed; otherwise it keeps the account read-only and offers a new link. | Must | AT US-04; e-mail reaches a real ITU inbox |
| FR-03 | T-01 | D-01 | The system shall block posting, applying and interest requests for unverified users and explain how to verify. | Must | AT US-05 |
| FR-04 | T-01, T-02 | D-01 | If the verification e-mail fails, the system shall retry it and let an Admin approve the account manually. | Must | AT FR-04 |
| FR-05 | T-01 | D-01 | The system shall log a user in and open the role's home page; wrong credentials get a neutral message and suspended accounts are blocked. | Must | AT US-02, US-07 |
| FR-06 | T-01 | D-01 | The system shall renew an expired session through a single-use refresh and end all sessions at logout. | Must | AT US-02 |
| FR-07 | T-01 | D-01 | The system shall e-mail a single-use reset link valid for 30 minutes and end all sessions after a password change. | Must | AT US-03 |
| FR-08 | T-01 | D-01 | The system shall reject requests for data or functions outside the user's role. | Must | AT US-11 |
| FR-09 | T-01, T-03 | D-01, D-02 | After password confirmation, the system shall delete the user's personal data, profile and CV and end all sessions; remaining posts become anonymous. | Must | AT US-06 |
| FR-10 | T-02 | D-01 | The system shall let an Admin search users and, after confirmation, change a role or suspend or reactivate an account. | Must | AT US-07 |
| FR-11 | T-02 | D-01 | The system shall show an Admin a report queue and apply the chosen action: hide or remove the post, warn or suspend the author, or dismiss. | Must | AT US-08 |
| FR-12 | T-02 | D-01 | The system shall log every completed admin action with administrator, action, target and time. | Must | AT US-09 |
| FR-13 | T-02 | D-01 | The system shall show an Admin a read-only, filterable audit log. | Must | AT FR-13 |
| FR-14 | T-02 | D-01 | The system shall let an Admin set the monthly AI limit and credit values and switch each AI feature, rejecting invalid values. | Must | AT US-10 |
| FR-15 | T-02 | D-01 | When an AI feature is off, the system shall show "feature unavailable" and make no AI call. | Must | AT US-10 |
| FR-16 | T-02 | D-01 | The system shall reject admin requests by non-admins without any change. | Must | AT US-11 |
| FR-17 | T-03 | D-02 | The system shall let a verified Student edit education, skills, projects, interests and preferences, keeping input when a value is invalid. | Must | AT US-12 |
| FR-18 | T-03, T-11 | D-02, D-06 | The system shall show profile completeness and award 10 credits once when four of five sections, including education and skills, are complete. | Must | AT US-14 |
| FR-19 | T-03 | D-02 | Before a CV upload, the system shall ask for consent naming every external service that receives CV data. | Must | AT US-13 |
| FR-71 | T-03 | D-02 | The system shall store a consented PDF CV of at most 10 MB privately and delete it with its summary when replaced or deleted. | Must | AT US-13 |
| FR-21 | T-04 | D-02 | The system shall summarise a CV into skills and interests, drop items not in the CV, and retry later when the AI fails. | Must | AT US-15; 10 sample CVs |
| FR-22 | T-04 | D-02 | The system shall mark each requirement of a chosen opportunity met, partly met or missing and suggest CV changes that invent nothing. | Must | AT US-16; 10 CV–opportunity pairs |
| FR-23 | T-04 | D-02 | The system shall let the Student accept or reject each suggestion and download a CV with the accepted ones only. | Must | AT US-17 |
| FR-24 | T-04, T-11 | D-02, D-06 | The system shall use one monthly AI run per successful CV Adaptor run and none for a failed run. | Must | AT FR-24 |
| FR-25 | T-05 | D-03 | The system shall let a verified Owner create an opportunity with title, description, institution, deadline and weighted must-have or plus requirements, as open or draft. | Must | AT US-19 |
| FR-26 | T-05 | D-03 | The system shall let the Owner edit, close or archive an opportunity; closed ones accept no applications. | Must | AT US-20 |
| FR-73 | T-05 | D-03 | The system shall let the Owner reopen a closed opportunity whose deadline is in the future; an archived opportunity cannot be changed. | Must | AT US-20 |
| FR-27 | T-05, T-09 | D-03 | The system shall create a board for each published opportunity. | Must | AT FR-27 |
| FR-30 | T-06 | D-03 | The system shall let a verified, eligible Student apply once to an open opportunity and notify the Owner. | Must | AT US-21 |
| FR-31 | T-06 | D-03 | The system shall let the Owner change an application's status, let the Student withdraw before a decision, record each change and notify the Student. | Must | AT US-23 |
| FR-32 | T-06 | D-03 | The system shall show the Student each application's status and history. | Must | AT US-22 |
| FR-33 | T-06 | D-03 | The system shall let a verified Student or Owner send one pending interest request per opportunity; the receiver accepts or declines and both are notified. | Must | AT US-24, US-25 |
| FR-35 | T-07 | D-04 | The system shall search opportunities by keywords and filters. | Must | AT US-32 |
| FR-36 | T-07 | D-04 | The system shall mark each result eligible, not eligible or cannot be checked, with a reason for each unmet or unchecked must-have requirement. | Must | AT US-33 |
| FR-37 | T-07 | D-04 | The system shall provide the Student's eligible opportunities to the AI search. | Must | AT FR-37 |
| FR-38 | T-08 | D-04 | The system shall rank up to 20 eligible opportunities by fit with the CV summary, each with a reason and missing plus qualifications. | Must | AT US-34; NFR-26 |
| FR-39 | T-08 | D-04 | If ranking fails, the AI search shall order by similarity; if similarity fails, by full-text search. | Must | AT US-37 |
| FR-40 | T-08 | D-02, D-04 | The system shall let a Student search with the CV summary, linking each result. | Must | AT US-35 |
| FR-41 | T-08 | D-02, D-04 | The system shall show opportunities matching the Student's interests regardless of eligibility or status. | Must | AT US-36 |
| FR-42 | T-08 | D-02, D-04 | The AI search page shall show discovery results separately and work without them. | Must | AT FR-42 |
| FR-43 | T-08 | D-03 | The system shall rank an Owner's candidates from CV summaries and requirements only, with reasons and evidence, and never decide automatically. | Must | AT US-26 |
| FR-46 | T-09 | D-03 | The system shall provide general, opportunity and institution boards that anyone can read. | Must | AT US-38 |
| FR-47 | T-09 | D-03 | The system shall let verified users post questions, discussions and replies. | Must | AT US-39 |
| FR-48 | T-09, T-11 | D-03, D-06 | The system shall allow one vote per user per post, never on one's own post. | Must | AT US-40 |
| FR-49 | T-09, T-11 | D-03, D-06 | The system shall let only the asker mark a best answer and highlight the Owner's answers. | Must | AT US-41 |
| FR-50 | T-09 | D-03 | The system shall show each author's role and a current or former member label. | Must | AT US-43 |
| FR-51 | T-09, T-02 | D-03, D-01 | The system shall let a verified user report a post once, adding it to the admin queue. | Must | AT US-42 |
| FR-52 | T-10 | D-05 | The system shall answer anyone's question with linked snippets from past posts, or "no answer found". | Must | AT US-44 |
| FR-53 | T-10 | D-05 | The chatbot shall answer in the Student's language (Turkish or English) only from platform records, link them and keep the conversation. | Must | AT US-45 |
| FR-54 | T-10 | D-05 | The chatbot shall ask one clarifying question when vague, reply "not in our data" when nothing fits, and keep the conversation after a timeout. | Must | AT US-46 |
| FR-56 | T-11 | D-06 | The system shall award 2 credits per answer upvote, 5 per accepted answer and 1 per verified post; credits cannot be bought. | Must | AT US-51 |
| FR-57 | T-11 | D-06 | The system shall let an asker boost an unanswered question with at least 5 credits, paid to the accepted answer's author. | Must | AT US-52 |
| FR-72 | T-11 | D-06 | If a boosted question closes unaccepted, the boost shall go to the most upvoted other answer, else the earliest, else the asker. | Must | AT US-52 |
| FR-58 | T-11 | D-06 | The system shall record every credit movement and never allow a negative balance. | Must | AT FR-58 |
| FR-59 | T-11, T-02 | D-06, D-01 | The system shall count AI runs against a monthly limit (default 10) and start none beyond it. | Must | AT US-53 |
| FR-60 | T-11, T-04 | D-06, D-02 | After the limit, the system shall offer an extra CV Adaptor run for 10 credits, charged only on success. | Must | AT US-53 |
| FR-61 | T-12 | D-05 | The system shall create one notification per enabled event: status change, answer, interest request, deadline within 48 hours, moderation, boost, deletion confirmation before erasure. | Must | AT US-47 |
| FR-62 | T-12 | D-05 | The system shall list notifications newest first, linked to their objects, and mark them read. | Must | AT FR-62 |
| FR-63 | T-12 | D-05 | The system shall let a user switch off each notification type. | Must | AT US-48 |
| FR-65 | T-13 | D-06 | A standalone dummy university service shall provide programs, labs and positions through an API. | Must | AT US-55 |
| FR-66 | T-13 | D-06 | Every 24 hours the data agent shall fetch the sources, validate records, add, update or archive them and keep source links. | Must | AT US-54 |
| FR-67 | T-13 | D-06 | Repeated data agent runs shall create no duplicates. | Must | AT FR-67 |
| FR-68 | T-13 | D-06 | The data agent shall retry a failing source 3 times, keep its last good records, continue and inform the Admin. | Must | AT US-56 |
| FR-69 | T-13, T-02 | D-06, D-01 | The system shall show an Admin import runs with counts and failure reasons. | Must | AT FR-69 |

**Functional requirement notes:**

- **AI rules.** The AI never decides on applicants or applies for students (NFR-22 to NFR-25).
- **Configurable values.** The monthly AI limit, credit rewards, the minimum boost and the extra-run cost are Admin settings (FR-14); the values above are defaults.
- **Application statuses.** Submitted, under review, accepted, rejected, withdrawn; the last three are final.
- **Contingent features.** The features below are outside the v1.0 baseline. They get use cases and screens only if a sprint takes them in.

| Requirement ID | Related task | Contingent feature (WBS) | Priority | User story |
|---|---|---|---|---|
| FR-20 | T-03 | CV autofill of profile fields after confirmation (3.2) | Could | US-18 |
| FR-28 | T-05 | Owner announcements to followers (5.2) | Should | US-27 |
| FR-29 | T-05 | Opportunity calendar of dates and events (5.3) | Should | US-28 |
| FR-34 | T-06 | Real-time chat between the two parties of an application (6.2) | Could | US-29 |
| FR-44 | T-08 | Team-aware matching with consenting members (8.5) | Should | US-31 |
| FR-45 | T-08 | Teammate ratings, once per pair (8.8) | Could | US-30 |
| FR-55 | T-10 | Open-web sources with cited URLs for AI features (10.2) | Should | US-50 |
| FR-64 | T-12 | E-mail copies of enabled notifications (12.2) | Could | US-49 |

### 2.2 Non-functional Requirements

| Requirement ID | Quality attribute | Non-functional requirement (natural language) | Applies to | Verification / measurement |
|---|---|---|---|---|
| NFR-01 | Security | Sessions shall expire within 15 minutes unless renewed (MC-01). | FR-05, FR-06 | Test |
| NFR-02 | Security | Passwords shall be stored only as a salted, memory-hard hash (MC-02). | FR-01 | Security checklist |
| NFR-03 | Security | Every protected function shall check the user's role. | FR-08, FR-16 | Authorization tests |
| NFR-04 | Security | The system shall use HTTPS only; secrets stay outside the repository. | Whole system | Production check |
| NFR-05 | Security | No high-severity security or dependency finding shall be open at code freeze. | Whole system | CI scan |
| NFR-06 | Privacy (KVKK) | CVs and profiles shall be stored privately and removed with the account. | FR-09, FR-19, FR-71 | Tests |
| NFR-07 | Privacy (KVKK) | Only allowed fields go to AI services; traces mask personal fields; logs hold no personal data. | AI features | Review |
| NFR-08 | Performance | Key non-AI operations shall respond within 800 ms at P95 with 10 concurrent users (MC-03). | Non-AI functions | Load test |
| NFR-09 | Performance | The AI search shall return results within 20 s at P95 (MC-04). | FR-38 | Traces |
| NFR-10 | Performance | The knowledge search shall return results within 5 s at P95 (MC-05). | FR-52 | Traces |
| NFR-11 | Performance | A chatbot answer shall be complete within 20 s at P95 (MC-06). | FR-53 | Traces |
| NFR-12 | Performance | Each main page shall reach Largest Contentful Paint within 2.5 s (MC-07). | Main pages | Lighthouse |
| NFR-13 | Usability | Main pages shall need no horizontal scrolling at 375 px and 1366 px widths (MC-08). | Main pages | Browser test |
| NFR-14 | Accessibility | Main pages shall score at least 90 for accessibility and pass keyboard checks (MC-09). | Main pages | Audit |
| NFR-15 | Usability | Five or more users shall give a mean SUS score of at least 68 (MC-10). | Students, Owners | SUS survey |
| NFR-16 | Usability | All interface text shall exist in Turkish and English and switch at run time (MC-11). | Whole interface | Check |
| NFR-17 | Reliability | AI calls over 12 s and embedding calls over 4 s shall count as failed and start the fallback (MC-12). | FR-39, FR-41, FR-52, FR-54 | Fault injection |
| NFR-18 | Reliability | A failed background job shall be retried at most 3 times (MC-13). | FR-04, FR-21, FR-61, FR-68 | Test |
| NFR-19 | Reliability | Errors shall reach users as clear messages in one format. | Whole system | Tests |
| NFR-20 | Reliability | The database shall be backed up daily, and a restore shall succeed. | Whole system | Restore test |
| NFR-21 | Availability | Production shall pass 99.5% of 5-minute health checks over 7 release days (MC-14). | Production | Uptime monitor |
| NFR-22 | AI quality | Every AI output shall be validated against a schema before use. | AI features | Tests |
| NFR-23 | AI quality | Summaries, suggestions and ranking reasons shall cite nothing absent from the CV or requirements. | FR-21, FR-22, FR-43 | Labelled sets |
| NFR-24 | AI safety | Chatbot answers shall come only from platform data and link the records used. | FR-53, FR-54 | AT US-45, US-46 |
| NFR-25 | AI safety | Humans make every accept or reject decision; Admins can switch off any AI feature. | FR-14, FR-15, FR-43 | AT US-10, US-26 |
| NFR-26 | AI quality | The AI search shall beat the keyword and embedding baselines in precision@5 on the labelled set. | FR-38 | Harness |
| NFR-27 | Maintainability | Every module has automated tests; every change passes review and CI. | Whole system | CI |

**Notes.** P95 is the 95th percentile over at least 30 staging requests. Main pages are home, opportunity list, profile, boards and admin dashboard. Contingent chat (FR-34; former RS NFR-28) shall deliver messages within 2 s (MC-15) only if implemented.

---

## 3. Use Cases

### 3.1 User Types

| User type ID | User type / actor | Description and responsibilities | Goals / typical actions | Related requirement ID(s) |
|---|---|---|---|---|
| UT-01 | Visitor | Not logged in. | Read boards, register | FR-01, FR-46, FR-52 |
| UT-02 | Student | Looks for opportunities. | Profile and CV, searches, applications, chatbot | FR-17 to FR-43, FR-53, FR-54 |
| UT-03 | Opportunity Owner | Academic or industry researcher. | Publish opportunities, decide on applicants | FR-25 to FR-33, FR-43 |
| UT-04 | Admin | Team member who runs the platform. | Moderate, configure, monitor | FR-04, FR-10 to FR-16, FR-69 |
| UT-05 | LLM provider | External AI service (ADR-0001). | Answer schema-checked AI requests | FR-21, FR-22, FR-38, FR-43, FR-53, FR-66 |
| UT-06 | Embedding provider | External AI service (ADR-0002). | Turn texts into vectors for search | FR-38 to FR-41, FR-52 |
| UT-07 | Tracing service | External service. | Store masked AI-call traces | NFR-07, NFR-09 to NFR-11 |
| UT-08 | E-mail service | External service. | Deliver verification and reset e-mails | FR-01, FR-02, FR-04, FR-07 |
| UT-09 | University sources | Dummy university API, public pages. | Provide records | FR-65 to FR-68 |

**Access or role distinctions.** Students and Owners are read-only until verified. Admin accounts are created by the team. Owners see only their own candidates. The data agent, discovery and the credit ledger are parts of the system, not actors.

### 3.2 User Scenarios

#### Personas

| Persona ID | Persona name | User type ID | Goals and context | Relevant needs or constraints |
|---|---|---|---|---|
| P-01 | Elif Kaya | UT-02 | Third-year student seeking an NLP lab position. | Little time. |
| P-02 | Can Aydın | UT-01, UT-02 | Prospective MSc student. | Prefers Turkish. |
| P-03 | Dr. Kaan Demir | UT-03 | Lab leader hiring assistants. | Many applicants. |
| P-04 | Selin Arslan | UT-04 | Platform operator. | Keeps content safe, costs low. |

#### Scenario Narratives

**SC-01 — Joining** (P-01; FR-01 to FR-07, FR-70). Elif registers with her ITU e-mail and can only read until she opens the verification link. She logs in, logs out and can recover a forgotten password with a reset link.

**SC-02 — Building a profile** (P-01; FR-17 to FR-19, FR-21, FR-71). Elif completes her profile and uploads her CV, which is summarised.

**SC-03 — Finding opportunities** (P-01; FR-35 to FR-42). Elif searches by keywords and filters; results explain eligibility. "Most fitting for me" ranks eligible opportunities with reasons, and Discovery separately finds interest matches.

**SC-04 — Applying** (P-01; FR-22 to FR-24, FR-30 to FR-32, FR-60). Elif adapts her CV to an NLP position and applies; she tracks the status, and a later adaptation costs credits.

**SC-05 — Selecting candidates** (P-03; FR-25 to FR-27, FR-73, FR-30 to FR-33, FR-43). Dr. Demir publishes a position, exchanges interest requests with verified users, ranks applicants with AI and decides himself.

**SC-06 — Asking the community** (P-02; FR-46 to FR-52, FR-56 to FR-58, FR-72). Can reads linked past answers, registers, posts and votes; he boosts his question and rewards the best answer.

**SC-07 — Asking the chatbot** (P-02; FR-53, FR-54, FR-61 to FR-63). Can asks in Turkish which MSc programs fit him; after one clarifying question the chatbot answers with links. He receives enabled notifications and manages his preferences.

**SC-08 — Operating the platform** (P-04; FR-10 to FR-16, FR-66 to FR-69). Selin hides a reported post, manages users, lowers the AI limit, checks an audit entry and reviews a failed scheduled import.

**SC-09 — Leaving** (P-01; FR-09). Elif deletes her account; her data is removed after a confirmation.

#### User Stories Linked to the Project Plan

| User story ID | Scenario ID | Project Plan WBS activity ID | User story | Related requirement ID(s) |
|---|---|---|---|---|
| US-01 | SC-01 | WBS-1.1 | As a visitor, I want to register so that I can use the platform. | FR-01, FR-70 |
| US-02 | SC-01 | WBS-1.1 | As a user, I want to log in and out so that my account is protected. | FR-05, FR-06 |
| US-03 | SC-01 | WBS-1.1 | As a user, I want a reset link so that I regain access. | FR-07 |
| US-04 | SC-01 | WBS-1.2 | As a user, I want to verify my institutional e-mail so that I get full access. | FR-02, FR-04 |
| US-05 | SC-01 | WBS-1.2 | As a member, I want unverified accounts read-only so that fake accounts cannot post. | FR-03 |
| US-06 | SC-09 | WBS-1.1, 3.1 | As a user, I want to delete my account so that my data is removed. | FR-09 |
| US-07 | SC-08 | WBS-2.2 | As an admin, I want to manage users so that the platform stays safe. | FR-10 |
| US-08 | SC-08 | WBS-2.2 | As an admin, I want a report queue so that I resolve complaints. | FR-11 |
| US-09 | SC-08 | WBS-2.2 | As an admin, I want admin actions recorded so that moderation can be checked. | FR-12, FR-13 |
| US-10 | SC-08 | WBS-2.2 | As an admin, I want AI limits and switches so that cost and risk stay low. | FR-14, FR-15 |
| US-11 | SC-08 | WBS-1.1 | As a user, I want my data hidden from other roles so that it stays private. | FR-08, FR-16 |
| US-12 | SC-02 | WBS-3.1 | As a student, I want to enter my profile so that I am matched. | FR-17 |
| US-13 | SC-02 | WBS-3.1 | As a student, I want to upload my CV after consent so that I control my data. | FR-19, FR-71 |
| US-14 | SC-02 | WBS-3.1 | As a student, I want to see profile completeness so that I know what to add. | FR-18 |
| US-15 | SC-02 | WBS-4.2 | As a student, I want my CV summarised so that matching is correct. | FR-21 |
| US-16 | SC-04 | WBS-4.1 | As a student, I want requirement checks and suggestions so that my CV is stronger. | FR-22, FR-24 |
| US-17 | SC-04 | WBS-4.1 | As a student, I want to choose suggestions and download the CV so that I stay in control. | FR-23 |
| US-19 | SC-05 | WBS-5.1 | As an owner, I want to publish an opportunity so that suitable students find it. | FR-25, FR-27 |
| US-20 | SC-05 | WBS-5.1 | As an owner, I want to close or reopen an opportunity so that applications stop when it is filled and start again if a place becomes free. | FR-26, FR-73 |
| US-21 | SC-04 | WBS-6.1 | As a student, I want to apply so that the owner considers me. | FR-30 |
| US-22 | SC-04 | WBS-6.1 | As a student, I want to see my application statuses so that I know where I stand. | FR-32 |
| US-23 | SC-05 | WBS-6.1 | As an owner, I want to change statuses so that candidates are informed. | FR-31 |
| US-24 | SC-05 | WBS-6.1 | As a student or owner, I want to send an interest request so that we connect. | FR-33 |
| US-25 | SC-05 | WBS-6.1 | As a receiver, I want to answer requests so that I decide who contacts me. | FR-33 |
| US-26 | SC-05 | WBS-8.4 | As an owner, I want an AI ranking with reasons so that I review faster. | FR-43 |
| US-32 | SC-03 | WBS-7.1 | As a student, I want to see my eligibility so that I find the opportunities I can apply to. | FR-35 |
| US-33 | SC-03 | WBS-7.1 | As a student, I want reasons for ineligibility so that I can improve. | FR-36 |
| US-34 | SC-03 | WBS-8.2 | As a student, I want eligible opportunities ranked by fit so that I see the best first. | FR-38 |
| US-35 | SC-03 | WBS-8.3 | As a student, I want to search with my CV summary so that I find related work. | FR-40 |
| US-36 | SC-03 | WBS-8.3 | As a student, I want interest matches regardless of eligibility so that I learn what exists. | FR-41, FR-42 |
| US-37 | SC-03 | WBS-8.2, 14.5 | As a student, I want results when an AI service fails so that I can continue. | FR-39 |
| US-38 | SC-06 | WBS-9.1 | As a visitor, I want to read boards so that I learn before registering. | FR-46 |
| US-39 | SC-06 | WBS-9.1 | As a verified user, I want to post questions so that I get help. | FR-47 |
| US-40 | SC-06 | WBS-9.1 | As a verified user, I want to reply and vote so that good content rises. | FR-48 |
| US-41 | SC-06 | WBS-9.1 | As an asker, I want to mark a best answer so that others find it. | FR-49 |
| US-42 | SC-08 | WBS-9.1 | As a user, I want to report a post so that an admin reviews it. | FR-51 |
| US-43 | SC-06 | WBS-9.1 | As a reader, I want author roles and member labels so that I can judge answers. | FR-50 |
| US-44 | SC-06 | WBS-10.1 | As a user, I want linked past answers so that I need not ask again. | FR-52 |
| US-45 | SC-07 | WBS-10.3 | As a student, I want to ask the chatbot in Turkish or English so that I find options quickly. | FR-53 |
| US-46 | SC-07 | WBS-10.3 | As a student, I want the chatbot to admit missing data so that I am not misled. | FR-54 |
| US-47 | SC-07 | WBS-12.1 | As a user, I want event notifications so that I react in time. | FR-61, FR-62 |
| US-48 | SC-07 | WBS-12.1 | As a user, I want to switch notification types off so that I get only what matters. | FR-63 |
| US-51 | SC-06 | WBS-11.1 | As a user, I want credits for contributions so that helping is rewarded. | FR-56, FR-58 |
| US-52 | SC-06 | WBS-11.1 | As an asker, I want to boost a question so that it gets attention. | FR-57, FR-72 |
| US-53 | SC-04 | WBS-11.1, 2.2 | As a student, I want extra runs for credits so that I can continue after my limit. | FR-59, FR-60 |
| US-54 | SC-08 | WBS-13.2 | As a student, I want current university data so that answers are true. | FR-66, FR-67 |
| US-55 | SC-08 | WBS-13.1 | As a developer, I want a dummy university API so that the data agent can be shown. | FR-65 |
| US-56 | SC-08 | WBS-13.2 | As an admin, I want to see failed sources so that I can act. | FR-68, FR-69 |

Contingent stories are in Section 2.1; WBS-14 to WBS-17 activities are technical and have no story.

#### Acceptance tests (design scenarios)

The cases below are expected outcomes, not test execution results. They retain the IDs of the [Requirements Specification Appendix A](RequirementsSpec_Appendix_A.md), adjusted to the Analysis baseline, including FR-70–73. Test execution and actual results belong in the Test Specification.

| Test ID | Input/action → expected outcome |
|---|---|
| AT US-01 | A: Valid new registration creates an unverified account and sends a link. B: Existing e-mail + valid password is rejected; no new account. C: Unused e-mail + 9-character password is rejected; no account. |
| AT US-02 | Valid login opens role home; refresh rotates; logout invalidates all sessions. Wrong credentials get a neutral error. |
| AT US-03 | Valid single-use reset link (30 min) changes password and revokes all sessions; reuse or expiry fails. |
| AT US-04 | An unverified account opening a valid, allow-listed link within 24 h becomes verified; expired/disallowed link leaves it read-only. |
| AT US-05 | Unverified user attempts post, application or interest request: reject and explain verification. |
| AT US-06 | Logged-in user confirms deletion with password: personal data and CV removed, sessions revoked and remaining posts anonymous. |
| AT US-07 | Admin searches and confirms role/status change: new state persists, suspended login is rejected and audit entry exists. |
| AT US-08 | Admin resolves a reported post with chosen moderation action; result and queue state reflect that action. |
| AT US-09 | Completed admin action records admin, action, target and time. |
| AT US-10 | Admin sets valid AI settings; invalid values rejected. Disabled feature shows unavailable and makes no AI call. |
| AT US-11 | Student calls admin/foreign-role function: reject without state change. |
| AT US-12 | Verified student saves profile section: valid content persists; invalid fields retain input for correction. |
| AT US-13 | No consent: reject storage/processing. Named-recipient consent + valid PDF ≤10 MB: private storage; invalid/oversized files rejected. Replace/delete removes old file and summary. |
| AT US-14 | Four valid sections including education and skills qualify; show completeness and award configured reward once. |
| AT US-15 | On 10 sample CVs, generated skill/interest items are grounded and schema-valid; provider failure leaves retry pending. |
| AT US-16 | For each of 10 CV–opportunity pairs, assess every requirement and propose no invented experience. |
| AT US-17 | Accept two of three suggestions: download contains only accepted changes. |
| AT US-19 | Verified owner publishes structured requirements: opportunity opens and requirements persist; draft stays hidden. |
| AT US-20 | Close opportunity: no applications; discoverable. Reopen before deadline succeeds; archived stays immutable. |
| AT US-21 | Eligible verified student applies to open opportunity once; application submitted and owner notified. |
| AT US-22 | Student opens applications: current statuses and history shown. |
| AT US-23 | Owner changes application status or student withdraws before decision: history/event recorded and student notified. |
| AT US-24 | Verified sender requests interest: pending, receiver notified; duplicate pending request rejected. |
| AT US-25 | Receiver accepts/declines pending request: decision saved and parties notified. |
| AT US-26 | Owner ranks own candidates: grounded reasons shown, no status changed. |
| AT US-32 | Keyword/filter search returns matching opportunities; eligible-only filter hides other verdicts. |
| AT US-33 | Unmet or unchecked requirement produces the corresponding verdict and reason. |
| AT US-34 | AI search with summary ranks ≤20 eligible results with reasons and missing plus qualifications; compare NFR-26 baselines. |
| AT US-35 | Search from a CV summary: each result links to its opportunity. |
| AT US-36 | Matches to interests include published closed and ineligible opportunities with source links. |
| AT US-37 | LLM fails: similarity order; similarity fails: full-text order; fallback indicated. |
| AT US-38 | Visitor reads Questions and Discussions without signing in. |
| AT US-39 | Verified user submits question/discussion/reply: visible in board/thread. |
| AT US-40 | Verified user votes once on another post; duplicate/self-vote rejected. |
| AT US-41 | Asker marks best answer; non-asker cannot. Owner answers highlighted. |
| AT US-42 | Verified reporter submits reason once; report appears in admin queue. |
| AT US-43 | Post shows author role and member label when recorded; no label for non-member. |
| AT US-44 | Knowledge query returns linked snippets or no-answer message. |
| AT US-45 | Turkish/English question yields same-language platform-grounded answer with links. |
| AT US-46 | Vague question gets one clarification; absent facts get not-in-data; timeout keeps conversation. |
| AT US-47 | Enabled event creates exactly one notification linked to its object. |
| AT US-48 | Disabled notification type produces no notification for that event. |
| AT US-51 | Eligible post/upvote/best-answer events award configured credits with ledger entries. |
| AT US-52 | Asker boosts unanswered question; non-asker rejected. Settlement follows FR-57/72 without creating credits. |
| AT US-53 | Monthly limit blocks ordinary runs; confirmed extra CV run charges configured credits only on success. |
| AT US-54 | Scheduled source changes: records added/updated/archived, validated and linked. |
| AT US-55 | Dummy service API returns seeded programs, labs and positions. |
| AT US-56 | Failing source retried at most three times; good records retained, other sources updated and admin informed. |
| AT FR-04 | Mail failure leaves account unverified; retries and audited manual admin verification available. |
| AT FR-13 | Admin filters audit log; matching entries shown read-only. |
| AT FR-24 | One successful and one failed adaptation deduct exactly one ordinary AI run. |
| AT FR-27 | Publish opportunity: exactly one linked board created. |
| AT FR-37 | Eligible-pool request returns only eligible opportunities. |
| AT FR-42 | Discovery off: section hidden; main AI search still works. |
| AT FR-58 | Debit exceeding balance rejected; ledger remains balanced and nonnegative. |
| AT FR-62 | Inbox newest first with links; marking one read persists. |
| AT FR-67 | Repeated imports over same sources create no duplicates. |
| AT FR-69 | Admin sees source, counts, failure reason and last successful update; no record modified. |

### 3.3 Use Case Diagrams

#### 3.3.1 Whole-System Use Case Diagram

![Whole-system use case diagram](images/uc-00-system.png)

**Whole-system diagram notes:** Four user actors and four external systems take part in the 25 use cases, grouped by deliverable (D-01 to D-06).

#### 3.3.2 Access, Roles and Administration (D-01)

![Access and administration use cases](images/uc-01-access.png)

**Functionality covered:** T-01, T-02; UC-01, UC-02, UC-13, UC-19, UC-20, UC-22, UC-23, UC-25. **Diagram notes:** The E-mail service supports registration and password reset.

#### 3.3.3 Profile, CV and Discovery (D-02)

![Profile and CV use cases](images/uc-02-profile.png)

**Functionality covered:** T-03, T-04; UC-03, UC-04, UC-21, UC-24. **Diagram notes:** UC-24 extends UC-04 when the monthly limit is reached.

#### 3.3.4 Opportunities, Applications and Boards (D-03)

![Opportunity and board use cases](images/uc-03-opportunities.png)

**Functionality covered:** T-05, T-06, T-09; UC-05, UC-09 to UC-13. **Diagram notes:** Reports from UC-13 reach the Admin.

#### 3.3.5 Eligibility and AI Search (D-04)

![Search use cases](images/uc-04-search.png)

**Functionality covered:** T-07, T-08; UC-06 to UC-08. **Diagram notes:** UC-07 includes the eligibility check of UC-06 and uses both the Embedding provider and the LLM provider directly; UC-08 uses the Embedding provider.

#### 3.3.6 Knowledge Search, Chatbot and Notifications (D-05)

![Knowledge and chatbot use cases](images/uc-05-knowledge.png)

**Functionality covered:** T-10, T-12; UC-14, UC-15, UC-17.

#### 3.3.7 University Data and Credits (D-06)

![University data and credit use cases](images/uc-06-data-credits.png)

**Functionality covered:** T-11, T-13; UC-16, UC-18, UC-24, UC-25. **Diagram notes:** UC-18 starts on a 24-hour schedule; the Admin only receives its failure reports.

### 3.4 Use Cases

#### 3.4.1 Use Case Coverage Matrix

| Project Plan task ID | Functional requirement ID(s) | Use case ID(s) | Scenario ID(s) |
|---|---|---|---|
| T-01 | FR-01 to FR-09, FR-16, FR-70 | UC-01, UC-02, UC-20 | SC-01, SC-09 |
| T-02 | FR-04, FR-10 to FR-16, FR-51, FR-59, FR-69 | UC-13, UC-19, UC-22, UC-23, UC-25 | SC-08 |
| T-03 | FR-09, FR-17 to FR-19, FR-71 | UC-03, UC-21 | SC-02 |
| T-04 | FR-21 to FR-24, FR-60 | UC-03, UC-04, UC-24 | SC-02, SC-04 |
| T-05 | FR-25 to FR-27, FR-73 | UC-05 | SC-05 |
| T-06 | FR-30 to FR-33 | UC-09, UC-10 | SC-04, SC-05 |
| T-07 | FR-35 to FR-37 | UC-06 | SC-03 |
| T-08 | FR-38 to FR-43 | UC-07, UC-08, UC-11 | SC-03, SC-05 |
| T-09 | FR-27, FR-46 to FR-51 | UC-12, UC-13 | SC-06 |
| T-10 | FR-52 to FR-54 | UC-14, UC-15 | SC-06, SC-07 |
| T-11 | FR-18, FR-24, FR-48, FR-49, FR-56 to FR-60, FR-72 | UC-16, UC-21, UC-24 | SC-02, SC-04, SC-06 |
| T-12 | FR-61 to FR-63 | UC-17 | SC-07 |
| T-13 | FR-65 to FR-69 | UC-18, UC-25 | SC-08 |

#### 3.4.2 UC-01: Register and Verify E-mail

**Actors:** Visitor, E-mail service; **Task:** T-01; **Requirements:** FR-01 to FR-04, FR-70; **Goal:** a verified account; **Pre-condition:** the visitor has an institutional e-mail.
**Main flow:** 1. Visitor submits name, e-mail, password and role. 2. System creates an unverified account and e-mails a link. 3. User opens the link; System verifies the account.
**Alternative flows:** A1 (2): e-mail taken or weak password; error shown. A2 (3): link expired or domain not allowed; account stays read-only, new link offered.
**Exception:** E1 (2): e-mail fails; retried, Admin may approve.
**Post-condition:** the account is verified.

#### 3.4.3 UC-02: Log In, Log Out and Reset Password

**Actors:** Student, Owner, Admin, E-mail service; **Task:** T-01; **Requirements:** FR-05 to FR-07; **Goal:** safe access; **Pre-condition:** the account exists.
**Main flow:** 1. User enters e-mail and password. 2. System opens the role's home page. 3. User logs out; all sessions end.
**Alternative flows:** A1 (2): wrong credentials; neutral error. A2 (1): user resets the password by e-mail link; all sessions end.
**Exception:** E1 (2): suspended account; login blocked.
**Post-condition:** the user is logged in or out.

#### 3.4.4 UC-03: Upload CV and Generate CV Summary

**Actors:** Student, LLM provider; **Tasks:** T-03, T-04; **Requirements:** FR-19, FR-21, FR-71; **Goal:** a correct skills summary; **Pre-condition:** the Student is verified.
**Main flow:** 1. Student opens CV upload. 2. System shows the consent text. 3. Student consents and selects a PDF. 4. System stores it and creates the summary.
**Alternative flows:** A1 (3): no consent; nothing uploaded. A2 (4): invalid file; rejected.
**Exception:** E1 (4): AI fails; summary "pending" and retried.
**Post-condition:** the summary holds only items from the CV.

#### 3.4.5 UC-04: Adapt CV to an Opportunity

**Actors:** Student, LLM provider; **Task:** T-04; **Requirements:** FR-22 to FR-24; **Goal:** a stronger CV; **Pre-condition:** CV stored, AI run left, feature on.
**Main flow:** 1. Student selects "Adapt my CV". 2. System marks each requirement and lists suggestions. 3. Student accepts or rejects each. 4. System offers the adapted CV.
**Alternative flows:** A1 (1): no run left; UC-24 starts. A2 (3): all rejected; the original CV is offered.
**Exception:** E1 (2): AI fails; error shown, no run used.
**Post-condition:** the original CV is unchanged.

#### 3.4.6 UC-05: Create and Publish an Opportunity

**Actor:** Opportunity Owner; **Tasks:** T-05, T-09; **Requirements:** FR-25 to FR-27; **Goal:** reach suitable students; **Pre-condition:** the Owner is verified.
**Main flow:** 1. Owner fills in the form and requirements. 2. System validates them. 3. Owner publishes. 4. System opens the opportunity and its board.
**Alternative flows:** A1 (2): invalid field; error beside it. A2 (3): Owner saves a hidden draft.
**Exception:** E1 (4): saving fails; form kept.
**Post-condition:** the opportunity is open with a board.

#### 3.4.7 UC-06: Search Eligible Opportunities

**Actor:** Student; **Task:** T-07; **Requirements:** FR-35 to FR-37; **Goal:** opportunities the Student can apply to; **Pre-condition:** logged in.
**Main flow:** 1. Student enters keywords and filters. 2. System lists results marked eligible, not eligible or cannot be checked, with reasons for unmet or unchecked must-have requirements. 3. Student selects "eligible only".
**Alternative flows:** A1 (2): no match; hint to widen filters. A2 (2): profile data missing; "cannot be checked".
**Exception:** E1 (2): search fails; common error message.
**Post-condition:** each result shows its eligibility.

#### 3.4.8 UC-07: Find the Most Fitting Opportunities

**Actors:** Student, Embedding provider, LLM provider; **Task:** T-08; **Requirements:** FR-37 to FR-39, FR-42; **Goal:** best-fitting eligible opportunities; **Pre-condition:** CV summary exists, AI run left, the AI search is switched on.
**Main flow:** 1. Student opens "Most fitting for me". 2. System shortlists the eligible pool by similarity. 3. System ranks the shortlist. 4. System shows the ranked list; each result has a reason and the missing plus qualifications.
**Alternative flows:** A1 (2): empty pool; link to the filtered search. A2 (1): limit reached; credit options shown.
**Exception:** E1 (3): ranking fails; similarity order shown. E2 (2): similarity fails; full-text order shown.
**Post-condition:** only eligible opportunities appear.

#### 3.4.9 UC-08: Discover Opportunities by Interest

**Actors:** Student, Embedding provider; **Task:** T-08; **Requirements:** FR-40 to FR-42; **Goal:** see what exists; **Pre-condition:** interests stored.
**Main flow:** 1. Student opens discovery. 2. System matches interests with all opportunities. 3. System shows results with status labels and links.
**Alternative flows:** A1 (1): no interests; Student asked to add them. A2 (3): no match; empty state.
**Exception:** E1 (2): similarity fails; full-text search used.
**Post-condition:** closed and ineligible matches are included.

#### 3.4.10 UC-09: Apply to an Opportunity and Track Status

**Actors:** Student, Opportunity Owner; **Task:** T-06; **Requirements:** FR-30 to FR-32; **Goal:** apply and follow the decision; **Pre-condition:** eligible, verified Student; open opportunity.
**Main flow:** 1. Student selects "Apply". 2. System creates the application and notifies the Owner. 3. Owner changes the status. 4. System records it and notifies the Student.
**Alternative flows:** A1 (2): already applied; existing application shown. A2 (3): Student withdraws first.
**Exception:** E1 (1): ineligible or closed; reason shown.
**Post-condition:** every change is in the history.

#### 3.4.11 UC-10: Send and Answer Interest Requests

**Actors:** Student, Opportunity Owner; **Task:** T-06; **Requirement:** FR-33; **Goal:** connect directly; **Pre-condition:** both verified.
**Main flow:** 1. Sender sends a request. 2. System notifies the receiver. 3. Receiver accepts or declines. 4. System notifies the sender.
**Alternative flows:** A1 (1): pending request exists; it is shown. A2 (3): no answer; sender may withdraw.
**Post-condition:** the decision is saved.

#### 3.4.12 UC-11: Rank Candidates with AI

**Actors:** Opportunity Owner, LLM provider; **Task:** T-08; **Requirement:** FR-43; **Goal:** faster review; **Pre-condition:** own opportunity; feature on.
**Main flow:** 1. Owner selects "Rank with AI". 2. System ranks candidates from CV summaries and requirements. 3. System shows reasons with evidence. 4. Owner decides manually.
**Alternative flows:** A1 (2): no CV summary; candidate "not ranked".
**Exception:** E1 (2): AI fails; unranked list and error.
**Post-condition:** the AI changed no status.

#### 3.4.13 UC-12: Ask, Answer and Vote on a Board

**Actors:** Visitor, Student, Opportunity Owner; **Task:** T-09; **Requirements:** FR-46 to FR-50; **Goal:** get and give help; **Pre-condition:** verification for posting.
**Main flow:** 1. User opens a board. 2. Verified user posts a question. 3. Others reply and vote. 4. Asker marks the best answer.
**Alternative flows:** A1 (2): not verified; asked to log in or verify. A2 (3): second vote changes the first.
**Exception:** E1 (3): vote on own post; rejected.
**Post-condition:** the best answer is credited.

#### 3.4.14 UC-13: Report and Moderate a Post

**Actors:** Student, Opportunity Owner, Admin; **Tasks:** T-09, T-02; **Requirements:** FR-11, FR-12, FR-51; **Goal:** remove harmful content; **Pre-condition:** verified reporter.
**Main flow:** 1. User reports a post with a reason. 2. System queues it. 3. Admin reviews it and chooses an action. 4. System applies and logs it and notifies the author.
**Alternative flows:** A1 (1): already reported; message shown. A2 (3): dismissed; post stays.
**Post-condition:** the report is closed and logged.

#### 3.4.15 UC-14: Search Past Answers

**Actors:** Visitor, Student, Opportunity Owner, Embedding provider; **Task:** T-10; **Requirement:** FR-52; **Goal:** find an existing answer; **Pre-condition:** none.
**Main flow:** 1. User types a question. 2. System returns snippets. 3. User opens a snippet's post.
**Alternative flows:** A1 (2): nothing relevant; "no answer found" and an offer to post.
**Exception:** E1 (2): similarity fails; full-text search used.
**Post-condition:** every snippet links to its post.

#### 3.4.16 UC-15: Chat with the University Chatbot

**Actors:** Student, LLM provider; **Task:** T-10; **Requirements:** FR-53, FR-54; **Goal:** suitable options quickly; **Pre-condition:** logged in, feature on, AI run left.
**Main flow:** 1. Student asks in Turkish or English. 2. System searches platform records. 3. Chatbot answers in that language with links. 4. Student asks a follow-up.
**Alternative flows:** A1 (2): vague question; one clarifying question. A2 (2): no record fits; "not in our data".
**Exception:** E1 (3): AI times out; error shown, conversation kept.
**Post-condition:** every answer cites its records.

#### 3.4.17 UC-16: Boost a Question and Award Credits

**Actors:** Student, Opportunity Owner; **Task:** T-11; **Requirements:** FR-56 to FR-58, FR-72; **Goal:** attract answers; **Pre-condition:** own question, no accepted answer.
**Main flow:** 1. Asker boosts with at least 5 credits. 2. System reserves them. 3. Asker accepts an answer. 4. System pays the boost to its author.
**Alternative flows:** A1 (1): balance too low; rejected. A2 (3): closed without acceptance; FR-72 applies.
**Post-condition:** the ledger is balanced.

#### 3.4.18 UC-17: Receive In-App Notifications

**Actors:** Student, Opportunity Owner; **Task:** T-12; **Requirements:** FR-61 to FR-63; **Goal:** react in time; **Pre-condition:** an enabled event occurs.
**Main flow:** 1. System creates one notification. 2. User opens the inbox. 3. User opens a notification; it becomes read.
**Alternative flows:** A1 (1): type switched off; none created.
**Exception:** E1 (1): creation fails; retried.
**Post-condition:** no duplicates.

#### 3.4.19 UC-18: Update University Data

**Actors:** University sources, LLM provider, Admin; **Task:** T-13; **Requirements:** FR-65 to FR-68; **Goal:** current records; **Pre-condition:** 24 hours since the last run.
**Main flow:** 1. Data agent fetches each source. 2. It extracts and validates records. 3. It adds, updates or archives them with source links. 4. It writes a run summary.
**Alternative flows:** A1 (2): invalid record; skipped and logged.
**Exception:** E1 (1): source fails; three retries, old records kept, Admin informed.
**Post-condition:** no duplicates.

#### 3.4.20 UC-19: Configure AI Limit and Feature Switches

**Actor:** Admin; **Task:** T-02; **Requirements:** FR-12, FR-14, FR-15; **Goal:** control AI cost and risk; **Pre-condition:** Admin logged in.
**Main flow:** 1. Admin opens settings. 2. Admin changes a value or switch. 3. System stores and logs it; new requests follow it.
**Alternative flows:** A1 (2): invalid value; rejected.
**Post-condition:** the change is logged.

#### 3.4.21 UC-20: Delete Account

**Actors:** Student, Opportunity Owner; **Tasks:** T-01, T-03; **Requirements:** FR-09, FR-61; **Goal:** remove personal data; **Pre-condition:** logged in.
**Main flow:** 1. User selects "Delete account". 2. User confirms with the password. 3. System sends the confirmation. 4. System erases personal data and ends all sessions.
**Alternative flows:** A1 (2): wrong password or cancel; nothing changes.
**Exception:** E1 (4): file deletion fails; retried, "deletion in progress".
**Post-condition:** remaining posts hold no personal data.

#### 3.4.22 UC-21: Manage Student Profile and Completeness

**Actor:** Student; **Tasks:** T-03, T-11; **Requirements:** FR-17, FR-18; **Goal:** a matchable profile; **Pre-condition:** verified Student.
**Main flow:** 1. Student edits sections. 2. System validates and saves. 3. System updates completeness and, at the threshold, awards credits once.
**Alternative flows:** A1 (2): invalid value; highlighted, input kept.
**Exception:** E1 (2): saving fails; input kept, no reward.
**Post-condition:** eligibility uses the saved profile.

#### 3.4.23 UC-22: Manage Users and Account Status

**Actor:** Admin; **Task:** T-02; **Requirements:** FR-10, FR-12; **Goal:** safe accounts; **Pre-condition:** Admin logged in.
**Main flow:** 1. Admin searches users. 2. Admin selects a role or status change and confirms. 3. System applies and logs it.
**Alternative flows:** A1 (1): no match; empty result. A2 (2): cancel; nothing changes.
**Exception:** E1 (3): update fails; old state kept.
**Post-condition:** the change is logged.

#### 3.4.24 UC-23: Review Administrative Audit Log

**Actor:** Admin; **Task:** T-02; **Requirement:** FR-13; **Goal:** check admin actions; **Pre-condition:** Admin logged in.
**Main flow:** 1. Admin opens the log. 2. Admin filters entries. 3. Admin opens an entry.
**Alternative flows:** A1 (2): no match; "No matching records".
**Exception:** E1 (1): log cannot load; error shown.
**Post-condition:** no entry changed.

#### 3.4.25 UC-24: Redeem Credits for an Extra CV Adaptor Run

**Actor:** Student; **Tasks:** T-11, T-04; **Requirements:** FR-59, FR-60; **Goal:** continue after the limit; **Pre-condition:** monthly runs used up.
**Main flow:** 1. System shows the credit cost. 2. Student confirms. 3. System reserves credits and runs UC-04. 4. On success it charges them.
**Alternative flows:** A1 (2): balance too low or declined; no run.
**Exception:** E1 (3): AI fails; credits released.
**Post-condition:** only a successful run is charged.

#### 3.4.26 UC-25: Review University Data Synchronization Failures

**Actor:** Admin; **Tasks:** T-13, T-02; **Requirement:** FR-69; **Goal:** act on failing sources; **Pre-condition:** an import run exists.
**Main flow:** 1. Admin opens the import page. 2. System lists runs with counts. 3. Admin opens a failed source and sees its reason and source link.
**Exception:** E1 (2): report cannot load; error shown.
**Post-condition:** no record changed.

### 3.5 Behavioral Models: Eligibility and AI Search

Models of UC-06 and UC-07 by Furkan Yalçın. *Eligible pool*: the open opportunities the Student is eligible for (FR-37). *Fallback*: a simpler order when an AI step fails (FR-39).

#### 3.5.1 Search Eligible Opportunities (UC-06): Sequence

```mermaid
sequenceDiagram
    actor S as Student
    participant Y as SynapseITU

    S->>Y: Keywords and filters (step 1, FR-35)
    alt Matches
        Y->>Y: Give each result a verdict (step 2, A2, see 3.5.2)
        Y-->>S: Results, each with a verdict and reasons
        opt Student selects "eligible only" (step 3)
            Y-->>S: Eligible results only
        end
    else No match (A1)
        Y-->>S: Hint to widen the filters
    else Search fails (E1)
        Y-->>S: Common error message
    end
```

#### 3.5.2 Activity: the Verdict for One Opportunity (FR-36)

```mermaid
flowchart TD
    A([Start]) --> B{"Open for applications?<br/>(open, deadline not passed)"}
    B -- No --> X["Not eligible,<br/>with the reason"]
    B -- Yes --> C{"Must-have requirement<br/>left to check?"}
    C -- Yes --> D{"Profile has<br/>the data?"}
    D -- No --> E["Mark: cannot be checked"]
    D -- Yes --> F{"Requirement met?"}
    F -- No --> G["Mark: not met,<br/>with one reason"]
    F -- Yes --> H["Mark: met"]
    E --> C
    G --> C
    H --> C
    C -- No --> J{"Any not met?"}
    J -- Yes --> X
    J -- No --> K{"Any cannot<br/>be checked?"}
    K -- Yes --> L["Cannot be checked:<br/>complete the profile"]
    K -- No --> M["Eligible"]
    X --> Z([End])
    L --> Z
    M --> Z
```

- An open opportunity with no must-have requirement is eligible.
- Plus requirements do not change the verdict.

#### 3.5.3 Find the Most Fitting Opportunities (UC-07): Sequence

The pre-conditions of UC-07 hold. If the AI search is off, FR-15 applies.

```mermaid
sequenceDiagram
    actor S as Student
    participant Y as SynapseITU
    participant E as Embedding provider
    participant L as LLM provider

    S->>Y: Open "Most fitting for me" (step 1)
    alt Monthly limit reached (A2)
        Y-->>S: Message and credit options (FR-59)
    else Eligible pool empty (A1)
        Y-->>S: Link to the filtered search (UC-06)
    else Pool has opportunities
        Y->>E: Vector for the CV summary
        alt Similarity fails (E2)
            Y-->>S: Full-text order, with a fallback notice (FR-39)
        else Vector received
            Y->>Y: Shortlist up to 20 by similarity (step 2)
            Y->>L: Rank the shortlist (step 3)
            alt Ranking fails (E1)
                Y-->>S: Similarity order, with a fallback notice (FR-39)
            else Valid ranking
                Y-->>S: Ranked list, each result with a reason and the missing plus qualifications (step 4)
            end
        end
        opt Discovery results exist (FR-42)
            Y-->>S: "Also interesting" section (UC-08)
        end
    end
```

#### 3.5.4 State: Which List the Student Sees

```mermaid
stateDiagram-v2
    state "Full-text order" as FullText
    state "Similarity order" as Similarity
    state "Ranked by AI" as Ranked
    [*] --> Checking
    Checking --> Stopped: limit reached or pool empty
    Checking --> Comparing: pool has opportunities
    Comparing --> FullText: similarity fails
    Comparing --> Ranking: shortlist ready
    Ranking --> Similarity: ranking fails
    Ranking --> Ranked: valid ranking
    Stopped --> [*]
    FullText --> [*]
    Similarity --> [*]
    Ranked --> [*]
```

---


## 4. User Interface Model

Nine wireframes show the main workflows.

| Screen ID | Screen name | User story ID(s) | Project Plan component(s) | Related requirement or use case ID(s) |
|---|---|---|---|---|
| UI-01 | Register and verify | US-01, US-04, US-05 | WBS-1.1, 1.2 | FR-01 to FR-04, FR-70; UC-01 |
| UI-02 | Student profile and CV | US-12 to US-15 | WBS-3.1, 4.2 | FR-17 to FR-19, FR-21, FR-71; UC-03, UC-21 |
| UI-03 | Opportunity search | US-32, US-33 | WBS-7.1 | FR-35 to FR-37; UC-06 |
| UI-04 | Most fitting for me | US-34 to US-37 | WBS-8.2, 8.3 | FR-38 to FR-42; UC-07, UC-08 |
| UI-05 | Opportunity details and CV Adaptor | US-16, US-17, US-21, US-53 | WBS-4.1, 6.1 | FR-22 to FR-24, FR-30, FR-60; UC-04, UC-09, UC-24 |
| UI-06 | Owner: applicants and AI ranking | US-23, US-26 | WBS-6.1, 8.4 | FR-31, FR-43; UC-09, UC-11 |
| UI-07 | Questions & Discussions thread | US-38 to US-44, US-52 | WBS-9.1, 10.1, 11.1 | FR-46 to FR-52, FR-57; UC-12, UC-14, UC-16 |
| UI-08 | University chatbot | US-45, US-46 | WBS-10.3 | FR-53, FR-54; UC-15 |
| UI-09 | Admin panel | US-07 to US-10, US-56 | WBS-2.2 | FR-10 to FR-15, FR-69; UC-13, UC-19, UC-22, UC-25 |

### 4.1 UI-01: Register and Verify

![UI-01 Register and verify](images/ui-01-register.png)

Visitors choose Student or Owner and enter their details; errors appear under each field. A banner then says the account is read-only until the link is opened.

### 4.2 UI-02: Student Profile and CV

![UI-02 Student profile and CV](images/ui-02-profile.png)

The Student edits five sections; a bar shows completeness. "Upload CV" opens the consent text first; the summary panel lists extracted skills or "pending".

### 4.3 UI-03: Opportunity Search

![UI-03 Opportunity search](images/ui-03-search.png)

Filters are on the left; each result has an eligibility badge and a reason for each unmet or unchecked must-have requirement. "Eligible only" (unticked here) hides the other results.

### 4.4 UI-04: Most Fitting for Me

![UI-04 Most fitting for me](images/ui-04-ai-search.png)

Ranked eligible opportunities show a reason; remaining AI runs appear on top. "Also interesting" lists discovery results. A notice marks fallback orders.

### 4.5 UI-05: Opportunity Details and CV Adaptor

![UI-05 Opportunity details and CV Adaptor](images/ui-05-opportunity.png)

The page offers "Apply" and "Adapt my CV". The adaptor marks each requirement and lists suggestions to accept or reject; after the monthly limit the button shows the credit cost.

### 4.6 UI-06: Owner: Applicants and AI Ranking

![UI-06 Owner applicants and AI ranking](images/ui-06-owner.png)

The Owner sees one opportunity's applicants. "Rank with AI" orders them with reasons and CV evidence; candidates without a summary are "not ranked". Status menus are manual only.

### 4.7 UI-07: Questions & Discussions Thread

![UI-07 Questions and Discussions thread](images/ui-07-board.png)

Posts show role, member label, votes and a report button. Only the asker sees the best-answer and boost controls; the illustrated viewer is another verified Student, so those controls are absent. The search box returns linked past answers. On an unverified posting attempt, the post is not saved, the entered text is kept and the screen explains how to verify the institutional e-mail. A failed search or save shows a clear message; the user can retry after checking the thread (FR-03, NFR-19).

### 4.8 UI-08: University Chatbot

![UI-08 University chatbot](images/ui-08-chatbot.png)

Each answer links the records it used. Missing data gets "not in our data"; after a timeout the history stays.

### 4.9 UI-09: Admin Panel

![UI-09 Admin panel](images/ui-09-admin.png)

Tabs hold reports, users, AI settings, the audit log and imports. Every action asks for confirmation and is logged; invalid settings are rejected.

---

## 5. Flow Diagrams

### 5.1 General Data Model

![Entity-relationship diagram](images/er-data-model.png)

| Entities | Purpose and key rules |
|---|---|
| User, StudentProfile, CVDocument, CVSummary | One role per user; at most one profile, current CV and summary. Deletion removes all four. |
| Institution, Opportunity, Requirement | An institution hosts many opportunities; an Owner manages many. Each requirement belongs to one opportunity. |
| Application, ApplicationEvent, InterestRequest | One application per student and opportunity; each status change adds an event. |
| CVAdaptation, Suggestion | An adaptation links one CV and one opportunity and holds many suggestions. |
| Board, Post, Vote, Report | A board belongs to the platform, an institution or an opportunity. One vote per user and post; at most one accepted answer per question. |
| CreditEntry, QuestionBoost | Entries balance; balances never go negative. A boost is settled once. |
| AIRun, Setting, AuditEvent, Notification | An AI run records its feature and funding. Audit events are append-only. |
| ImportSource, ImportRun, UniversityRecord | Records are unique per source and external ID, with a source link. |
| Conversation, Message | A Student's conversation holds ordered messages; answers cite records. |

### 5.2 Important Data Considerations

| Interface or data exchange | Format or mechanism | Reason for choice | Validation or compatibility constraints |
|---|---|---|---|
| Browser ↔ backend | JSON over HTTPS, asynchronous requests | Standard for web apps | Request schemas; common error format |
| CV upload | PDF, at most 10 MB | Students have PDF CVs | Type, size and text checks |
| Backend ↔ LLM provider | JSON; answers must match a JSON schema | Checkable AI output | Schema validation and retries |
| Backend ↔ embedding provider | Text in, 1024-number vectors out | One vector size for all searches | Same model for stored and query vectors |
| Data agent ↔ university sources | JSON from the dummy API, HTML from public pages | Real pages have no API | Records validated before storing |
| Notifications and e-mails | Background queue | Slow delivery must not block users | At most 3 retries |

### 5.3 Data Flow Diagrams

Rectangles: external entities; rounded boxes: processes; cylinders: data stores; arrows: data flows. Two-headed flows group the request and return data (first label in the declared source-to-target direction, second in reverse).

#### 5.3.1 Level 0

![DFD Level 0](images/dfd-0.png)

SynapseITU is one process. Its grouped external data flows are decomposed in Level 1; the provider inputs/outputs, masked traces, e-mail delivery and university-source exchanges retain the same direction.

#### 5.3.2 Level 1

![DFD Level 1](images/dfd-1.png)

Nine processes use eight data stores. External flows pass through processes, not directly to stores. Level 2 details P4.

| Process | Purpose and principal stores |
|---|---|
| P1 Manage accounts | Registration, verification and sessions; D1 |
| P2 Manage profiles and CVs | Profile, private CV, summary and adaptation; D2, D3, D5 |
| P3 Manage opportunities and applications | Opportunities, applicants and status history; D3 |
| P4 Search and match | Eligibility, AI ranking and independent discovery; D2, D3, D5, D8 |
| P5 Run boards and knowledge search | Posts, votes, reports and linked snippets; D4, D8 |
| P6 Answer chat questions | Platform-grounded answers; D2, D3, D7 |
| P7 Manage credits and notifications | Rewards, ledger, AI allowance and inbox; D5, D6 |
| P8 Import university data | Validated records and indexing; D7, D8 |
| P9 Administer platform | Settings, reports, audit and import status; D1, D4, D5, D7 |

D1: users and audit history; D2: profiles, private CVs and summaries; D3: opportunities, applications and interest requests; D4: posts, votes and reports; D5: credits, usage and settings; D6: notifications; D7: university records and import outcomes; D8: search vectors/indexes.

#### 5.3.3 Level 2: P4 Search and Match

![DFD Level 2 for P4](images/dfd-2-search.png)

P4.0 filters opportunities by keywords (D3); P4.1 checks eligibility using D2/D3 and returns verdicts or the eligible AI pool. P4.2 checks the AI switch and allowance (D5) before a rank request; P4.3 shortlists by similarity (D2/D8); P4.4 ranks with the LLM. P4.5 validates ranking or falls back to similarity, then to full-text order from D3, always within the eligible pool. P4.6 independently matches CV summaries/interests against published opportunities, with its switch and fallback; P4.7 ranks an Owner's applicants using consented summaries and requirements, without changing statuses. The tracing flow represents masked traces; applicable AI usage goes to D5. The combined external inputs, outputs and stores match P4 in Level 1.
