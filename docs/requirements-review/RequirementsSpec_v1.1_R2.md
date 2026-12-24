# SynapseITU — Requirements Specification v1.1 (review candidate)

| Cover field | Value |
|---|---|
| Course | BLG411E Software Engineering (2026–2027 Fall) |
| Report | Requirements Specification |
| Project | SynapseITU |
| Group | The Goats |
| Group members | Yavuz Selim Yağlıca — 150220103, Furkan Yalçın — 150220116, Ahmed Said Gülşen — 150220044, Ahmet Yusuf Kurukız — 150240716, Najib Attar — 150220905, Amr Naweel Zuhdi Taweel — 150220937 |
| Instructor | Assoc. Prof. Dr. Ayşe Tosun |
| Submission date | 8 November 2026 |
| Document version | 1.1 review candidate R4, 12 December 2026 (not released; file names keep the R2 prefix) |
| Repository | https://github.com/yalcinfu22/SynapseITU |

[Acceptance appendix](RequirementsSpec_v1.1_R2_acceptance.md) · [Reconciliation and review log](RequirementsSpec_v1.1_R2_reconciliation.md)

**Status:** Proposed revision for team review, not a released specification. It retains the FR-01–69 families and FR-70–73 from Requirements Analysis v1.0. Dotted IDs are independently testable clauses, not new top-level feature IDs; a reference to a parent includes its clauses, and the original FR-01, FR-19 and FR-57 references also include FR-70, FR-71 and FR-72. Priority is inherited. Contingent requirements activate only through an explicit sprint decision. Clauses marked "[Proposed; O10 open]" are not approved; the decision gates and the clause-to-decision map are in the reconciliation log. No acceptance test is claimed executed.

Sources: [Requirements Specification baseline](https://github.com/yalcinfu22/SynapseITU/blob/ac34cae208e91d79f2f6eafd3b3dc20936ce8b35/docs/RequirementsSpec.md), [original acceptance appendix](https://github.com/yalcinfu22/SynapseITU/blob/ac34cae208e91d79f2f6eafd3b3dc20936ce8b35/docs/RequirementsSpec_Appendix_A.md), [released Requirements Analysis v1.0](https://github.com/yalcinfu22/SynapseITU/blob/requirements-analysis-v1.0/docs/RequirementsAnalysis.md), [Project Plan](https://github.com/yalcinfu22/SynapseITU/blob/main/docs/ProjectPlan.md), [TA feedback #29](https://github.com/yalcinfu22/SynapseITU/issues/29), [#30](https://github.com/yalcinfu22/SynapseITU/issues/30), [#31](https://github.com/yalcinfu22/SynapseITU/issues/31). Open decisions and technical-obligation destinations are tracked in the reconciliation log; execution evidence belongs in the Test Specification.

## 1. Purpose and scope

SynapseITU connects students with academic and research opportunities. It supports institutional verification, student profiles and CVs, opportunity management, eligibility and AI-assisted matching, applications, boards, knowledge search, a platform-only chatbot, credits, notifications, and university catalogue import. Human users make all application and selection decisions. The Project Plan defines scope, priorities, WBS and deliverables; the Requirements Analysis provides user stories, models and UI wireframes. This specification defines observable behavior and acceptance conditions.

## 2. Functional requirements

Each rule has a stable proposed clause ID and matching acceptance case in the companion appendix. Existing task and deliverable IDs are recorded once per parent in the traceability table. Must = baseline; Should/Could = contingent where listed in §4.2.


### Access, roles and administration

| ID | Priority | Requirement | Check |
|---|---|---|---|
| FR-01.1 | Must | Visitor can register as Student or Owner with name, institutional e-mail and password. | AC-FR-01.1 |
| FR-01.5 | Must | A newly registered account starts unverified and read-only, with a read-only session. | AC-FR-01.5 |
| FR-01.2 | Must | Admin accounts are provisioned by the team, not self-registration. | AC-FR-01.2 |
| FR-01.3 | Must | Registration sends an institutional verification link. | AC-FR-01.3 |
| FR-01.4 | Must | Passwords are stored according to NFR-02. | AC-FR-01.4 |
| FR-70.1 | Must | Reject a previously registered e-mail. | AC-FR-70.1 |
| FR-70.2 | Must | Reject a password shorter than 10 characters. | AC-FR-70.2 |
| FR-02.1 | Must | Verify an account only with a valid, unexpired link and an allowed institutional domain; show confirmation on success. | AC-FR-02.1 |
| FR-02.2 | Must | Verification links expire 24 hours after issue; offer a replacement when expired. | AC-FR-02.2 |
| FR-02.3 | Must | Reject verification for a disallowed domain, explain why and retain read-only access. | AC-FR-02.3 |
| FR-03 | Must | Reject posting, applying and interest requests by unverified users, with verification guidance. | AC-FR-03 |
| FR-04.1 | Must | If verification mail fails, keep the account unverified and retry delivery under NFR-18. | AC-FR-04.1 |
| FR-04.2 | Must | Allow an Admin to decide a documented manual verification request; approval verifies the account. | AC-FR-04.2 |
| FR-05.1 | Must | Valid credentials open the role's home page with a session satisfying NFR-01. | AC-FR-05.1 |
| FR-05.2 | Must | Wrong credentials receive a generic error that does not identify the incorrect field. | AC-FR-05.2 |
| FR-05.3 | Must | Block a suspended account's login and show a suspension message. | AC-FR-05.3 |
| FR-06.1 | Must | Renew an expired access session by rotating a valid refresh credential. | AC-FR-06.1 |
| FR-06.2 | Must | Revoke the affected session when refresh is expired or reused, and require login. | AC-FR-06.2 |
| FR-06.3 | Must | Logout revokes all of the user's sessions and returns the user to login. | AC-FR-06.3 |
| FR-07.1 | Must | Password recovery e-mails a single-use reset link valid for 30 minutes. | AC-FR-07.1 |
| FR-07.2 | Must | Successful password reset revokes all old credentials. | AC-FR-07.2 |
| FR-08 | Must | Protect restricted functions and other users' private data by role and record authorization. | AC-FR-08 |
| FR-09.1 | Must | Delete personal data, profile, stored CV and summary after password confirmation. | AC-FR-09.1 |
| FR-09.10 | Must | After erasure, the former credentials cannot log in. | AC-FR-09.10 |
| FR-09.2 | Must | Reject deletion with an incorrect password. | AC-FR-09.2 |
| FR-09.3 | Must | Cancellation leaves the account and data unchanged. | AC-FR-09.3 |
| FR-09.4 | Must | Revoke all credentials on account erasure. | AC-FR-09.4 |
| FR-09.5 | Must | Retained posts contain no personal data. | AC-FR-09.5 |
| FR-09.6 | Must | Record deletion without personal data. | AC-FR-09.6 |
| FR-09.7 | Must | Confirm the deletion with the user before erasure and return to the start page. | AC-FR-09.7 |
| FR-09.8 | Must | Retry failed external-file cleanup and show deletion in progress. | AC-FR-09.8 |
| FR-10.1 | Must | Admin can search users and see role, verification and suspension state. | AC-FR-10.1 |
| FR-10.2 | Must | Admin can change a role after confirmation. | AC-FR-10.2 |
| FR-10.3 | Must | Admin can suspend an account after confirmation. | AC-FR-10.3 |
| FR-10.4 | Must | Admin can reactivate an account after confirmation. | AC-FR-10.4 |
| FR-10.5 | Must | No matching users yields an empty state. | AC-FR-10.5 |
| FR-10.6 | Must | Cancelling a user change leaves state unchanged. | AC-FR-10.6 |
| FR-10.7 | Must | Failed user update preserves previous state and reports failure. | AC-FR-10.7 |
| FR-11.1 | Must | Admin sees the queue of reports on posts and users, with reason, relevant post/context and author history. | AC-FR-11.1 |
| FR-11.2 | Must | Admin can hide or remove reported content and update report status. | AC-FR-11.2 |
| FR-11.3 | Must | Admin can warn or suspend a reported author and update report status. | AC-FR-11.3 |
| FR-11.4 | Must | Dismissal resolves the report without hiding the post. | AC-FR-11.4 |
| FR-11.5 | Must | Hiding a post or warning its author triggers the applicable notification under FR-61. | AC-FR-11.5 |
| FR-12 | Must | Every completed admin action is audited with administrator, action, target and time. | AC-FR-12 |
| FR-13.1 | Must | Admin can read recent audit entries and view an entry's details. | AC-FR-13.1 |
| FR-13.2 | Must | Admin can filter audit entries by action, administrator, target and date. | AC-FR-13.2 |
| FR-13.3 | Must | Audit entries cannot be edited through the audit screen. | AC-FR-13.3 |
| FR-13.4 | Must | No matching audit entry shows "No matching records". | AC-FR-13.4 |
| FR-13.5 | Must | Audit-read failure shows an error without modifying records. | AC-FR-13.5 |
| FR-14.1 | Must | Admin can view current monthly AI allowance and credit parameters. | AC-FR-14.1 |
| FR-14.2 | Must | Admin can switch each AI feature on or off. | AC-FR-14.2 |
| FR-14.3 | Must | Admin can view AI usage read-only. | AC-FR-14.3 |
| FR-14.4 | Must | Reject invalid settings, including negative and non-numeric numeric parameters; show an error. | AC-FR-14.4 |
| FR-14.5 | Must | Admin can change valid monthly AI allowance and credit parameters. | AC-FR-14.5 |
| FR-14.6 | Must | Every valid settings change persists, is audited under FR-12 and governs subsequent requests. | AC-FR-14.6 |
| FR-15 | Must | When an AI feature is switched off, show "this feature is currently unavailable" and make no LLM call or other AI call; discovery hiding follows FR-42.2. | AC-FR-15 |
| FR-16 | Must | Non-admin requests to administrative, moderation or audit functions are rejected without changes. | AC-FR-16 |

### Profile, CV and adaptation

| ID | Priority | Requirement | Check |
|---|---|---|---|
| FR-17.1 | Must | Verified Student can edit education, skills, projects, interests and preferences; saved data is used for eligibility. | AC-FR-17.1 |
| FR-17.2 | Must | Invalid or missing required profile fields are identified and unsaved input retained. | AC-FR-17.2 |
| FR-17.3 | Must | Profile-save failure retains input and shows an error. | AC-FR-17.3 |
| FR-17.4 | Must | Show existing profile values when the Student opens the editor. | AC-FR-17.4 |
| FR-18.1 | Must | Recalculate and display actual profile completeness after each successful save. | AC-FR-18.1 |
| FR-18.2 | Must | Award the configurable default 10-credit reward only once when at least four of five sections including education and skills are complete (80%). | AC-FR-18.2 |
| FR-18.3 | Must | A failed profile save awards no completion credit. | AC-FR-18.3 |
| FR-19.1 | Must | Before CV upload, request explicit consent naming every external recipient of the CV. | AC-FR-19.1 |
| FR-19.2 | Must | Without consent, no CV is uploaded or processed. | AC-FR-19.2 |
| FR-71.1 | Must | Store a consented, text-extractable PDF of at most 10 MB privately and extract its text. | AC-FR-71.1 |
| FR-71.2 | Must | Reject a non-PDF, a PDF exceeding 10 MB or a PDF without extractable text. | AC-FR-71.2 |
| FR-71.3 | Must | Replacing or deleting a CV removes the old private file and its summary. | AC-FR-71.3 |
| FR-20.1 | Could | If scheduled, suggest profile fields extracted from the uploaded CV. | AC-FR-20.1 |
| FR-20.2 | Could | Save autofill suggestions only after Student confirmation. | AC-FR-20.2 |
| FR-21.1 | Must | Summarize stored CV skills and interests using only necessary CV text; discard unsupported items and display the saved grounded summary. | AC-FR-21.1 |
| FR-21.2 | Must | Validate AI output under NFR-22; retry schema validation failure once, then mark summary pending and allow later retry. | AC-FR-21.2 |
| FR-21.3 | Must | On AI timeout keep the CV, mark its summary pending and retry under NFR-18. | AC-FR-21.3 |
| FR-22.1 | Must | Allow verified Student CV adaptation only with an uploaded CV containing extracted text, a chosen opportunity with structured requirements, enabled switch and available allowance (FR-60 covers paid extra run). | AC-FR-22.1 |
| FR-22.2 | Must | Mark each requirement met, partly met or missing. | AC-FR-22.2 |
| FR-22.3 | Must | Show grounded suggestions to reorder sections, highlight projects/skills, add supported keywords or reword. | AC-FR-22.3 |
| FR-22.4 | Must | Discard suggestions that fail output validation or the no-fabrication check. | AC-FR-22.4 |
| FR-23.1 | Must | Allow each suggestion to be accepted or rejected and retain the decision. | AC-FR-23.1 |
| FR-23.2 | Must | Export a CV containing only accepted edits; if all are rejected, export the original. | AC-FR-23.2 |
| FR-23.3 | Must | Never modify the stored original CV. | AC-FR-23.3 |
| FR-24.1 | Must | Consume one ordinary monthly run per successful CV Adaptor run. | AC-FR-24.1 |
| FR-24.2 | Must | A failed or disabled adaptation displays an error and consumes no ordinary run. | AC-FR-24.2 |

### Opportunities and applications

| ID | Priority | Requirement | Check |
|---|---|---|---|
| FR-25.1 | Must | Verified Owner can create an opportunity with title, description, institution, deadline and requirements, each with type, threshold, must-have/plus flag and weight. | AC-FR-25.1 |
| FR-25.2 | Must | Invalid opportunity fields or requirements show field-specific errors. | AC-FR-25.2 |
| FR-25.3 | Must | Owner may publish open or save a draft hidden from Students. | AC-FR-25.3 |
| FR-25.4 | Must | Failed opportunity save keeps form input and shows an error. | AC-FR-25.4 |
| FR-26.1 | Must | Owner can edit, close or archive their opportunity, subject to FR-73. | AC-FR-26.1 |
| FR-26.2 | Must | Closed or archived opportunities accept no new applications. | AC-FR-26.2 |
| FR-26.3 | Must | Closed and archived opportunities are excluded from eligible search but remain visible to discovery. | AC-FR-26.3 |
| FR-73.1 | Must | Owner can reopen a closed opportunity only with a future deadline. | AC-FR-73.1 |
| FR-73.2 | Must | Archived opportunities cannot be changed. | AC-FR-73.2 |
| FR-27 | Must | Publication creates the opportunity's own Questions & Discussions board. | AC-FR-27 |
| FR-28.1 | Should | If scheduled, verified users can follow/unfollow an opportunity. | AC-FR-28.1 |
| FR-28.2 | Should | If scheduled, only the verified Owner can publish a validated announcement on their opportunity page for followers; drafts or cancellations are not published. | AC-FR-28.2 |
| FR-28.3 | Should | Followers receive published announcement notices according to preferences. | AC-FR-28.3 |
| FR-28.4 | Should | If scheduled, every follower can see published announcements in the opportunity announcement feed; notification preferences do not hide the feed. | AC-FR-28.4 |
| FR-29.1 | Should | If scheduled, only the Owner can add/edit application, interview and result dates and events; validate dates and titles and reject invalid entries. | AC-FR-29.1 |
| FR-29.2 | Should | Show Students events in date order; empty calendars retain any known deadline. | AC-FR-29.2 |
| FR-29.3 | Should | Calendar failure shows an error and preserves existing events. | AC-FR-29.3 |
| FR-30.1 | Must | Verified eligible Student can apply once to an open opportunity; create submitted status. | AC-FR-30.1 |
| FR-30.5 | Must | Notify the Owner of a new application under FR-61. | AC-FR-30.5 |
| FR-30.2 | Must | Reject unverified, ineligible or closed-opportunity applications with a reason. | AC-FR-30.2 |
| FR-30.3 | Must | Repeated application shows the existing application. | AC-FR-30.3 |
| FR-30.4 | Must | AI never applies for a Student. | AC-FR-30.4 |
| FR-31.1 | Must | Owner may move submitted applications to under review, accepted or rejected; under review may become accepted or rejected. | AC-FR-31.1 |
| FR-31.2 | Must | Student may withdraw a submitted or under-review application before decision. | AC-FR-31.2 |
| FR-31.4 | Must | Accepted, rejected and withdrawn are terminal states. | AC-FR-31.4 |
| FR-31.3 | Must | Every status change is recorded in history and emits the applicable notification event under FR-61. | AC-FR-31.3 |
| FR-32 | Must | Student sees each own application's current status and history. | AC-FR-32 |
| FR-33.1 | Must | Verified Student or Owner may send an interest request to the other verified party with optional message; create pending status. | AC-FR-33.1 |
| FR-33.5 | Must | Notify the receiver of a new interest request under FR-61. | AC-FR-33.5 |
| FR-33.2 | Must | At most one pending request per opportunity and pair; repeats show existing request. | AC-FR-33.2 |
| FR-33.3 | Must | Receiver accepts or declines; save decision and notify sender. | AC-FR-33.3 |
| FR-33.4 | Must | Ignored request remains pending and sender can withdraw. | AC-FR-33.4 |
| FR-34.1 | Could | If scheduled, real-time chat accompanies an active application or interest workflow. | AC-FR-34.1 |
| FR-34.2 | Could | Only the two parties can read the chat. | AC-FR-34.2 |

### Eligibility, search and matching

| ID | Priority | Requirement | Check |
|---|---|---|---|
| FR-35.1 | Must | Search opportunities using full-text keywords and filters. | AC-FR-35.1 |
| FR-35.2 | Must | Empty search shows a hint to relax filters. | AC-FR-35.2 |
| FR-35.3 | Must | Search failure shows unified error, not empty success. | AC-FR-35.3 |
| FR-36.1 | Must | Evaluate all must-have requirements and show eligible, not eligible or cannot be checked, with one reason per unmet rule; unchecked must-haves do not establish eligibility (FR-36.2). | AC-FR-36.1 |
| FR-36.2 | Must | Missing profile data is marked cannot be checked with a prompt to complete the profile. | AC-FR-36.2 |
| FR-36.3 | Must | Provide an eligible-only view. | AC-FR-36.3 |
| FR-37 | Must | Provide the eligible opportunity pool to AI search. | AC-FR-37 |
| FR-38.1 | Must | Verified Student with CV summary may open Most fitting only with AI switch enabled and allowance available. | AC-FR-38.1 |
| FR-38.2 | Must | Shortlist at most 20 eligible opportunities by similarity to CV summary, all if fewer, and rank the shortlist by fit using validated AI output under NFR-22. | AC-FR-38.2 |
| FR-38.3 | Must | Each ranked result shows a reason, its source opportunity and any missing "plus" qualifications, and shows no must-have gap analysis. | AC-FR-38.3 |
| FR-38.4 | Must | Empty eligible pool shows a link to filtered search. | AC-FR-38.4 |
| FR-38.5 | Must | Exhausted monthly allowance shows remaining credit options. | AC-FR-38.5 |
| FR-39.1 | Must | On ranking failure or timeout, fall back to eligible similarity ranking. | AC-FR-39.1 |
| FR-39.2 | Must | On embedding failure, fall back to full-text search over eligible pool. | AC-FR-39.2 |
| FR-40 | Must | Student can search with CV summary and each result links to its source opportunity. | AC-FR-40 |
| FR-41.1 | Must | Match profile or CV-summary interests across opportunities regardless of eligibility or open/closed status; show status labels and source links. | AC-FR-41.1 |
| FR-41.2 | Must | No stored interests prompts adding interests or uploading a CV. | AC-FR-41.2 |
| FR-41.3 | Must | No discovery match shows an empty state. | AC-FR-41.3 |
| FR-41.4 | Must | Embedding timeout falls back to full-text discovery. | AC-FR-41.4 |
| FR-42.1 | Must | Display discovery separately from AI-ranked eligible results. | AC-FR-42.1 |
| FR-42.2 | Must | When discovery is disabled, hide its section and retain AI search. | AC-FR-42.2 |
| FR-43.1 | Must | Owner can rank applicants for own opportunity when switch enabled using only CV summaries and opportunity requirements. | AC-FR-43.1 |
| FR-43.2 | Must | Ranked candidates have validated reasons and evidence grounded in CV summaries/requirements; discard unsupported reasons. | AC-FR-43.2 |
| FR-43.3 | Must | Candidate lacking CV summary is not ranked and reason is shown. | AC-FR-43.3 |
| FR-43.4 | Must | Ranking failure returns unranked list and error. | AC-FR-43.4 |
| FR-43.5 | Must | AI changes no application status and offers no automatic accept/reject. | AC-FR-43.5 |
| FR-44 | Should | If scheduled, team-aware matching uses only consenting members' profiles. | AC-FR-44 |
| FR-45.1 | Could | If scheduled, users accepted to the same opportunity may rate each other once per pair, never themselves; reject a repeated rating. | AC-FR-45.1 |
| FR-45.2 | Could | Owners see teammate ratings as input and still make every decision. | AC-FR-45.2 |

### Boards and knowledge services

| ID | Priority | Requirement | Check |
|---|---|---|---|
| FR-46.1 | Must | Provide general, opportunity and institution boards with Questions and Discussions tabs. | AC-FR-46.1 |
| FR-46.2 | Must | Anyone can read visible content in general, opportunity and institution boards without an account. | AC-FR-46.2 |
| FR-47.1 | Must | Verified users may post questions, discussions and replies without an AI check. | AC-FR-47.1 |
| FR-47.2 | Must | Visitors and unverified users attempting to post receive login/verification guidance. | AC-FR-47.2 |
| FR-48.1 | Must | Verified users can upvote/downvote a post once; a second vote changes or withdraws the first. | AC-FR-48.1 |
| FR-48.2 | Must | Self-votes are rejected. | AC-FR-48.2 |
| FR-48.3 | Must | Answer upvotes award credits according to FR-56. | AC-FR-48.3 |
| FR-49.1 | Must | Only original asker may select another user's best answer; award credits and boost under FR-56/57. | AC-FR-49.1 |
| FR-49.2 | Must | Highlight opportunity Owner's answers. | AC-FR-49.2 |
| FR-50.1 | Must | Show author role on every post. | AC-FR-50.1 |
| FR-50.2 | Must | Show member label only for recorded current or former members of the relevant opportunity/institution. | AC-FR-50.2 |
| FR-51.1 | Must | Show a report control on every post; only verified authenticated users may submit a report with reason to the admin queue. | AC-FR-51.1 |
| FR-51.2 | Must | A repeated report by the same user for the same post while the earlier report is open shows a message without another report; a resolved report does not prevent a later report. | AC-FR-51.2 |
| FR-52.1 | Must | Index Questions & Discussions posts for semantic and full-text search; Visitor, Student and Owner can search past answers and receive relevant snippets linking to exact board posts. | AC-FR-52.1 |
| FR-52.2 | Must | No relevant snippet returns no answer found and an offer to post a question. | AC-FR-52.2 |
| FR-52.3 | Must | Embedding timeout falls back to full-text search. | AC-FR-52.3 |
| FR-53.1 | Must | Logged-in Student may use enabled chatbot with remaining AI allowance in Turkish or English; answer in same language. | AC-FR-53.1 |
| FR-53.2 | Must | Chatbot uses only platform tools to search/filter/compare opportunities and retrieve program, lab and position details; answers only from results with record links. | AC-FR-53.2 |
| FR-53.3 | Must | Retain conversation for follow-up questions. | AC-FR-53.3 |
| FR-54.1 | Must | Ask one clarifying question for a vague request. | AC-FR-54.1 |
| FR-54.2 | Must | When nothing relevant is found, reply not in our data rather than guessing. | AC-FR-54.2 |
| FR-54.3 | Must | For web or out-of-platform requests, explain platform-only scope. | AC-FR-54.3 |
| FR-54.4 | Must | On AI timeout show error and preserve conversation. | AC-FR-54.4 |
| FR-55 | Should | If scheduled, AI features should search and read open-web sources and cite every web-based answer; chatbot platform-only rule remains separate. | AC-FR-55 |

### Credits and allowance

| ID | Priority | Requirement | Check |
|---|---|---|---|
| FR-56.1 | Must | Award configurable defaults of 2 per answer upvote, 5 per accepted answer, 10 once for profile completion, 1 per verified-user post. | AC-FR-56.1 |
| FR-56.2 | Must | Credits cannot be bought. | AC-FR-56.2 |
| FR-57.1 | Must | Asker can boost own question without accepted answer, repeatedly, at configurable minimum default 5 credits per boost. | AC-FR-57.1 |
| FR-57.2 | Must | Insufficient balance rejects boost, shows reason and available balance, and makes no debit. | AC-FR-57.2 |
| FR-57.4 | Must | A successful boost reserves its amount and displays it. | AC-FR-57.4 |
| FR-57.3 | Must | Acceptance of another user's answer pays reserved boost plus acceptance reward and notifies answerer. | AC-FR-57.3 |
| FR-72.1 | Must | When closed without acceptance, boost goes to the eligible answer with most upvotes, excluding asker-written answers; ties use earliest creation then stable answer ID. | AC-FR-72.1 |
| FR-72.2 | Must | If no eligible answer has an upvote, the earliest eligible answer by creation timestamp then stable answer ID wins. Exclude asker answers. | AC-FR-72.2 |
| FR-72.3 | Must | If no eligible answer exists, refund the asker. | AC-FR-72.3 |
| FR-58.1 | Must | Record every credit movement with balanced transfers. | AC-FR-58.1 |
| FR-58.2 | Must | Never allow negative balances. | AC-FR-58.2 |
| FR-59.1 | Must | Count AI runs against configurable default 10 per Student per calendar month. | AC-FR-59.1 |
| FR-59.2 | Must | After ordinary allowance is exhausted, start no further ordinary run and offer CV Adaptor credit option; AI search shows remaining options. | AC-FR-59.2 |
| FR-59.3 | Must | [Proposed; O10 open] One chatbot conversation consumes one ordinary AI run, counted when its first answer is delivered; later questions in that conversation consume no further run. | AC-FR-59.3 |
| FR-59.4 | Must | [Proposed; O10 open] A chatbot question that fails before the first successful answer counts no run and releases its reservation; the next question in that conversation reserves again. | AC-FR-59.4 |
| FR-59.5 | Must | [Proposed; O10 open] With the ordinary allowance exhausted, no new chatbot conversation starts and the remaining options are shown. | AC-FR-59.5 |
| FR-60.1 | Must | After allowance is exhausted, show configurable extra CV Adaptor cost (default 10 credits) and check balance and switch. | AC-FR-60.1 |
| FR-60.2 | Must | Reserve credits and run only after Student confirms, balance is sufficient and feature is enabled. | AC-FR-60.2 |
| FR-60.3 | Must | Charge reserved credits only on successful paid run and show new balance. | AC-FR-60.3 |
| FR-60.4 | Must | A declined request spends nothing; insufficient funds shows cost and balance and starts no run. | AC-FR-60.4 |
| FR-60.6 | Must | Failure or disablement releases any reservation without charge. | AC-FR-60.6 |
| FR-60.5 | Must | Use available ordinary allowance without credit charge. | AC-FR-60.5 |

### Notifications

| ID | Priority | Requirement | Check |
|---|---|---|---|
| FR-61.1 | Must | Create exactly one in-app notification per enabled event: application status change, new answer to own question, interest request, approaching deadline, moderation outcome, question boost, deletion confirmation (FR-61.4) and announcement if scheduled. | AC-FR-61.1 |
| FR-61.2 | Must | An approaching deadline is within the next 48 hours; repeated deadline event does not duplicate a notice. | AC-FR-61.2 |
| FR-61.3 | Must | Failed notification creation retains the event and retries under NFR-18. | AC-FR-61.3 |
| FR-61.4 | Must | The deletion confirmation follows FR-09, respects applicable preferences and does not retain deleted data to deliver a notice. | AC-FR-61.4 |
| FR-61.5 | Must | Each newly created unread notification increments the intended recipient unread counter once. | AC-FR-61.5 |
| FR-62.1 | Must | Show recipient's inbox newest first with links to corresponding objects. | AC-FR-62.1 |
| FR-62.2 | Must | Opening or marking a notification read changes its read state. | AC-FR-62.2 |
| FR-63 | Must | Allow user to disable each notification type; disabled type produces no notification. | AC-FR-63 |
| FR-64.1 | Could | If scheduled, allow per-type e-mail delivery; for enabled types queue a message referencing the platform item alongside the in-app notification. | AC-FR-64.1 |
| FR-64.2 | Could | E-mail failure preserves in-app notification and retries the e-mail job. | AC-FR-64.2 |
| FR-64.3 | Could | If scheduled, queued e-mail notifications are delivered to the intended user. | AC-FR-64.3 |

### University catalogue

| ID | Priority | Requirement | Check |
|---|---|---|---|
| FR-65 | Must | Provide a standalone external dummy university service with seeded programs, labs and positions through a REST API. | AC-FR-65 |
| FR-66.1 | Must | Run data import every 24 hours and fetch dummy API and public university sources. | AC-FR-66.1 |
| FR-66.2 | Must | Extract records using the LLM and validate them against the agreed schema before acceptance (NFR-22). | AC-FR-66.2 |
| FR-66.3 | Must | Add new source records. | AC-FR-66.3 |
| FR-66.4 | Must | Keep a source link per record and write a run summary. | AC-FR-66.4 |
| FR-66.5 | Must | Skip invalid records, preserve last good data and record the reason. | AC-FR-66.5 |
| FR-66.6 | Must | Update changed source records and re-index them for search. | AC-FR-66.6 |
| FR-66.7 | Must | Archive records removed at source. | AC-FR-66.7 |
| FR-67 | Must | Repeated imports create no duplicates. | AC-FR-67 |
| FR-68.1 | Must | Retry unreachable/blocked sources at most three times with exponential backoff, doubling successive intervals from configured initial delay. | AC-FR-68.1 |
| FR-68.2 | Must | Preserve last good records, continue other sources and report failure to Admin. | AC-FR-68.2 |
| FR-69.1 | Must | Admin can view recent import runs with success and failure counts. | AC-FR-69.1 |
| FR-69.2 | Must | Admin can inspect failed run/source reason, last successful update and source link; failure status remains available for later checks. | AC-FR-69.2 |
| FR-69.3 | Must | Import status reads do not modify good records; read failure shows error and logs failure. | AC-FR-69.3 |

## 3. Non-functional requirements

Targets are those of the original specification. Verification details refer to Project Plan MC-01–15 and the Test Specification.

| ID | Requirement | Acceptance check |
|---|---|---|
| NFR-01 | Access tokens expire within 15 minutes; rotate refresh credentials and revoke credentials on logout or password change (FR-06/07). | MC-01: measure configured lifetime and exercise rotation, expiry, replay and revocation. |
| NFR-02 | Store passwords using Argon2id. | MC-02: inspect configured algorithm and stored hash, verify no plaintext. |
| NFR-03 | Enforce role and record authorization at every protected operation; detailed permission matrices and role hierarchies are out of scope. | Exercise allowed and denied access for every protected operation; confirm no disclosure or unauthorized changes. |
| NFR-04 | Serve the system over HTTPS only and keep secrets outside the repository. | Inspect transport and secret handling in the agreed environment; document any approved exception. |
| NFR-05 | At code freeze, zero open high-severity or higher findings in dependency audit and OWASP ZAP baseline scan. | Retain both successful scan results and finding dispositions; missing/failed scans leave gate pending. |
| NFR-06 | Obtain explicit CV-processing consent naming the external recipients; keep CV/profile private and erase personal data on deletion. | Test consent refusal, recipient list, private access and complete erasure; review actual data flows. |
| NFR-07 | Send only permitted fields to AI/embedding/tracing recipients, mask personal fields in traces, and log no personal data. | Inspect normal, failure, retry and fallback payloads and logs against security guideline. |
| NFR-08 | Key non-AI operations (login, profile retrieval, listing/filtering, application submission) p95 ≤ 800 ms with 10 concurrent users for 5 min. | MC-03: record exact routes, load and response times on approved demo computer. |
| NFR-09 | AI search end-to-end p95 ≤ 20 s. | MC-04: ≥30 representative requests, retain traces, model and machine configuration. |
| NFR-10 | Knowledge search end-to-end p95 ≤ 5 s. | MC-05: ≥30 representative requests, retain traces, model and machine configuration. |
| NFR-11 | Chatbot complete-answer p95 ≤ 20 s. | MC-06: ≥30 representative questions, retain traces, model and machine configuration. |
| NFR-12 | Main-page LCP ≤ 2.5 s (home, opportunity list, profile, boards, admin dashboard). | MC-07: median of three mobile measurements per page, retain reports. |
| NFR-13 | Every main page has no horizontal overflow at widths 375 and 1366 px. | MC-08: browser checks per page and viewport in both languages. |
| NFR-14 | Every main page scores ≥90/100 Lighthouse accessibility and passes contrast, keyboard-navigation and form-label checks. | MC-09: retain audits (including contrast) and manual keyboard and label results per page. |
| NFR-15 | Mean SUS ≥68 from at least five representative users after core workflows. | MC-10: retain anonymized questionnaire scores and mean on the agreed environment. |
| NFR-16 | 100% of UI text resources available in TR/EN with runtime switching. | MC-11: resource parity and live switching without lost form input. |
| NFR-17 | On LLM failure or timeout at 12 s, or embedding failure or timeout at 4 s, start the feature-specific fallback (FR-39/41/52/54). | MC-12: inject errors and delays and measure fallback timing; do not substitute development timeouts for targets. |
| NFR-18 | Retry a failed background job at most three times after initial failure. | MC-13: inject failures and inspect attempts and recovery state. |
| NFR-19 | API errors have unified safe user-facing format and are logged without personal data. | Exercise validation, denial, service failure; inspect responses and logs. |
| NFR-20 | Back up the database daily. | Inspect daily backup evidence and restore a matching backup in a disposable environment. |
| NFR-21 | Availability ≥99.5% of healthy checks every 5 min for seven consecutive days in the final demo/release period; record the exact window in advance. | MC-14: original window 14–20 Dec 2026 inclusive, continuing through demo week; record exact start/end before monitoring and retain the healthy HTTP check export. |
| NFR-22 | Validate every LLM output against its agreed JSON schema. | Inject malformed, incomplete and invalid model output and confirm rejection or defined recovery. |
| NFR-23 | CV summary/adaptation invent no skills, interests or experience; ranking reasons refer only to CV summary and opportunity requirements. | Compare 10 sample CV summaries and 10 CV/opportunity pairs to source evidence; inspect candidate reasons and discard unsupported output. |
| NFR-24 | Chatbot answers only from platform data with links to records used. | Ask supported and unsupported questions and verify evidence links and scope. |
| NFR-25 | Humans make all accept/reject decisions; AI never applies for a student; Admin can disable any AI feature. | Test no autonomous writes, and switches for every feature. |
| NFR-26 | AI search precision@5 exceeds both keyword-only and embedding-only baselines on the WBS-15.4 labelled set. | Run same labelled evaluation for all three methods and retain JSON, configuration and commit. |
| NFR-27 | Feature-based modular structure with automated tests for every module, lint/format checks in CI and no direct commits to main/dev are mandatory engineering quality controls. | Verify test coverage, CI and branch protection against Project Plan; technical mechanisms remain in Design/Test Specifications. |
| NFR-28 | If real-time chat is scheduled, message appears for the other party within 2 s. | MC-15: measure send-to-display in two sessions only if scheduled. |

## 4. Use cases

### 4.1 Baseline use cases

An actor is a user or a system outside the SynapseITU boundary. The data agent, discovery service and credit service are internal; their interactions belong in the Design Specification. Scheduled import is initiated by the system schedule, not by an internal actor masquerading as a user. External AI and tracing providers are actors only where an approved external deployment exists.

The following concise main flows refer to clause acceptance cases for alternatives and exceptions rather than duplicate every rule. Detailed UI models and behavioral diagrams remain in Requirements Analysis.

| UC | Goal | External actors | Requirement families | Flow | Conditions and outcome |
|---|---|---|---|---|---|
| UC-01 | Register and verify institutional e-mail | Visitor, External e-mail service, Administrator | FR-01–04, FR-70 | Submit registration; receive link; verify or follow the applicable failure path. | Visitor has institutional mailbox; verified account on valid link (FR-02), otherwise read-only. |
| UC-02 | Log in, log out and reset password | Student, Opportunity Owner, Administrator, External e-mail service | FR-05–08, NFR-01 | Authenticate; renew session as needed; log out or recover password. Invalid credentials and restricted accounts follow referenced rules. | Account exists; only valid, non-suspended account gains session; logout/reset follow FR-06/07. |
| UC-03 | Upload CV and generate summary | Student, Approved external LLM provider (if applicable) | FR-19, FR-21, FR-71 | Show consent; upload valid private PDF; display grounded summary or pending status. | Verified Student; consent precedes transfer, private file and grounded or pending summary. |
| UC-04 | Adapt CV | Student, Approved external LLM provider (if applicable) | FR-22–24, FR-60 | Request adaptation; assess requirements; choose edits; download. Exhausted allowance follows UC-24. | Verified Student, text-extractable CV, structured requirements and enabled feature; original CV unchanged. |
| UC-05 | Create and manage opportunity | Opportunity Owner | FR-25–27, FR-73 | Enter valid opportunity; save draft or publish with board; edit, close, archive or reopen only as permitted. | Verified Owner; own opportunity for changes; open record has board; FR-73 governs reopening. |
| UC-06 | Search eligible opportunities | Student | FR-35–37 | Search with filters; review verdicts and reasons; choose eligible-only view. | Logged-in Student; each result includes eligibility/reasons. |
| UC-07 | Find the most fitting opportunities | Student, Approved external LLM provider (if applicable), Approved external embedding provider (if applicable) | FR-37–39, FR-42, FR-59 | Open ranked eligible results; show sources and plus gaps; follow fallback or allowance rules; discovery is separate. | Verified Student, CV summary, allowance and enabled switch; only eligible ranked results. |
| UC-08 | Discover opportunities by interest | Student, Approved external embedding provider (if applicable) | FR-40–42 | Search with summary or interests; show matching opportunities with status and links; apply fallback. | Student with interests or CV summary; status-labelled matches or guidance. |
| UC-09 | Apply and track status | Student, Opportunity Owner | FR-30–32 | Student applies; Owner decides; Student may withdraw before decision; history and notices follow FR-31. | Verified eligible Student and open opportunity; one application and recorded history. |
| UC-10 | Send and answer interest requests | Student, Opportunity Owner | FR-33 | Send one pending request; receiver decides or sender withdraws; retain status and notices. | Both parties verified; one pending request per pair/opportunity; decision retained. |
| UC-11 | Rank candidates with AI | Opportunity Owner, Approved external LLM provider (if applicable) | FR-43, NFR-25 | Request ranking of own candidates; inspect evidence or failure; decide manually. | Owner of opportunity, feature enabled; manual decision, no AI status change. |
| UC-12 | Ask, answer and vote | Visitor, Student, Opportunity Owner | FR-46–50 | Read boards; verified users post or vote; asker selects best answer; show role/member labels. | Reading requires no account; posting/voting requires verification; only asker selects best answer. |
| UC-13 | Report and moderate | Student, Opportunity Owner, Administrator | FR-11–12, FR-51, FR-61 | Submit report; Admin inspects and chooses action; update, audit and notify as required. | Verified reporter, existing post or reported user; authorized Admin resolves and audits. |
| UC-14 | Search past answers | Visitor, Student, Opportunity Owner, Approved external embedding provider (if applicable) | FR-52 | Ask; receive linked snippets or no answer found; use fallback when needed. | No account required; snippets link to exact post or no-answer state. |
| UC-15 | Chat with university chatbot | Student, Approved external LLM provider (if applicable) | FR-53–54, FR-59 | Ask in TR/EN; obtain grounded linked answer or clarification/empty/failure response; retain conversation; allowance accounting per FR-59 (conversation unit proposed in FR-59.3–59.5). | Logged-in Student, enabled feature, allowance; linked platform-only answer or defined alternative. |
| UC-16 | Boost question and award credits | Student, Opportunity Owner | FR-48–49, FR-56–58, FR-72 | Boost with sufficient balance; settle on acceptance or unaccepted closure; maintain balanced ledger. | Own question without accepted answer, sufficient balance; balanced transfers to exactly one boost recipient. |
| UC-17 | Receive in-app notifications | Student, Opportunity Owner | FR-61–63 | Receive enabled event; open inbox; read linked object or mark read; manage preferences. | Enabled event occurs; recipient-only inbox and idempotent read-state change. |
| UC-18 | Update university data | External university sources, Approved external LLM provider (if applicable), Administrator | FR-65–68 | Scheduled system run fetches sources, validates, updates/archive records and reports results; retry isolated failures. | Configured sources, active 24-hour schedule; source failure isolation and no duplicates. |
| UC-19 | Configure AI limits and switches | Administrator | FR-12, FR-14–15, FR-59 | Read settings/usage; validate and save changes; audit; apply to subsequent requests. | Authorized Admin; valid changes persist, audited and applied. |
| UC-20 | Delete account | Student, Opportunity Owner | FR-09, FR-61 | Confirm password or cancel; confirm before erasure; erase, revoke and anonymize; recover failed cleanup. | Logged-in account and password confirmation; confirmation precedes erasure; failed cleanup is recovered. |
| UC-21 | Manage student profile and completeness | Student | FR-17–18 | Edit, validate, save and show completeness; one-time qualifying reward. | Verified Student; valid changes persisted, actual completeness and one-time reward. |
| UC-22 | Manage users and status | Administrator | FR-10, FR-12 | Filter accounts; confirm role/suspension/reactivation changes; audit success, preserve previous state on cancel/failure. | Authorized Admin; changes confirmed; previous state retained on cancellation/failure. |
| UC-23 | Review administrative audit log | Administrator | FR-13 | List, filter and view immutable audit entries; report empty or failure state. | Authorized Admin; read-only matching entries, error without change. |
| UC-24 | Redeem credits for extra CV adaptation | Student, Approved external LLM provider (if applicable) | FR-59–60 | Show cost after ordinary limit; confirm, reserve, run and charge only on success; release on failure. | Student has exhausted ordinary allowance; cost shown, confirmed and charged only on success. |
| UC-25 | Review import failures | Administrator | FR-69 | Read recent runs and failed-source details; report read failure without changing records. | Authorized Admin; import summary exists; reports remain read-only. |

### 4.2 Contingent scope (same treatment for all eight)

No contingent feature is a baseline use case. Keep its requirement, user-story reference and conditional acceptance cases. Historical UC-26–28 references are aliases for the listed contingent capabilities, not mandatory release scenarios. Add a full use case only if that capability is scheduled.

| Requirement | WBS | Story | Contingent capability / historical UC |
|---|---|---|---|
| FR-20 | 3.2 | US-18 | CV autofill |
| FR-28 | 5.2 | US-27 | Announcements (old UC-26) |
| FR-29 | 5.3 | US-28 | Calendar (old UC-27) |
| FR-34 | 6.2 | US-29 | Real-time chat (NFR-28) |
| FR-44 | 8.5 | US-31 | Team-aware matching |
| FR-45 | 8.8 | US-30 | Teammate ratings |
| FR-55 | 10.2 | US-50 | Open-web access |
| FR-64 | 12.2 | US-49 | E-mail notifications (old UC-28) |

### 4.3 Whole-system use case diagram

Each edge refers to one external actor and one use case, not an entire feature group. The Administrator participates in UC-18 as failure recipient, not scheduler. Provider actors apply only where an approved external deployment exists; no data agent, discovery service or credit service is an external actor. Verification and authorization remain governed by the clauses, not diagram edges.

```mermaid
flowchart LR
  V["Visitor"]
  S["Student"]
  O["Opportunity Owner"]
  A["Administrator"]
  E["External e-mail service"]
  L["Approved external LLM provider (if applicable)"]
  P["Approved external embedding provider (if applicable)"]
  U["External university sources"]
  subgraph SYS["SynapseITU system boundary"]
    subgraph G1["Access and administration"]
      UC01(["UC-01 Register and verify"])
      UC02(["UC-02 Log in, log out and reset password"])
      UC13(["UC-13 Report and moderate"])
      UC19(["UC-19 Configure AI and credits"])
      UC20(["UC-20 Delete account"])
      UC22(["UC-22 Manage users"])
      UC23(["UC-23 Review audit log"])
      UC25(["UC-25 Review import failures"])
    end
    subgraph G2["Profile and CV"]
      UC03(["UC-03 Upload CV and summarize"])
      UC04(["UC-04 Adapt CV"])
      UC21(["UC-21 Manage profile and completeness"])
      UC24(["UC-24 Extra CV adaptation"])
    end
    subgraph G3["Opportunities, applications and boards"]
      UC05(["UC-05 Manage opportunity"])
      UC09(["UC-09 Apply and track status"])
      UC10(["UC-10 Interest requests"])
      UC11(["UC-11 Rank candidates"])
      UC12(["UC-12 Ask, answer and vote"])
    end
    subgraph G4["Eligibility and search"]
      UC06(["UC-06 Search eligible opportunities"])
      UC07(["UC-07 Most fitting opportunities"])
      UC08(["UC-08 Discover opportunities"])
    end
    subgraph G5["Knowledge, chatbot and notifications"]
      UC14(["UC-14 Search past answers"])
      UC15(["UC-15 University chatbot"])
      UC17(["UC-17 In-app notifications"])
    end
    subgraph G6["University data and credits"]
      UC16(["UC-16 Boost question and award credits"])
      UC18(["UC-18 Scheduled university import"])
    end
  end
  V --- UC01
  E --- UC01
  A --- UC01
  S --- UC02
  O --- UC02
  A --- UC02
  E --- UC02
  S --- UC03
  L --- UC03
  S --- UC04
  L --- UC04
  O --- UC05
  S --- UC06
  S --- UC07
  L --- UC07
  P --- UC07
  S --- UC08
  P --- UC08
  S --- UC09
  O --- UC09
  S --- UC10
  O --- UC10
  O --- UC11
  L --- UC11
  V --- UC12
  S --- UC12
  O --- UC12
  S --- UC13
  O --- UC13
  A --- UC13
  V --- UC14
  S --- UC14
  O --- UC14
  P --- UC14
  S --- UC15
  L --- UC15
  S --- UC16
  O --- UC16
  S --- UC17
  O --- UC17
  U --- UC18
  L --- UC18
  A --- UC18
  A --- UC19
  S --- UC20
  O --- UC20
  S --- UC21
  A --- UC22
  A --- UC23
  S --- UC24
  L --- UC24
  A --- UC25
```

### 4.4 Functionality-specific diagrams

#### D-01 — Access and administration

```mermaid
flowchart LR
  V["Visitor"]
  S["Student"]
  O["Opportunity Owner"]
  A["Administrator"]
  E["External e-mail service"]
  subgraph SYS["SynapseITU system boundary"]
    UC01(["UC-01 Register and verify"])
    UC02(["UC-02 Log in, log out and reset password"])
    UC13(["UC-13 Report and moderate"])
    UC19(["UC-19 Configure AI and credits"])
    UC20(["UC-20 Delete account"])
    UC22(["UC-22 Manage users"])
    UC23(["UC-23 Review audit log"])
    UC25(["UC-25 Review import failures"])
  end
  V --- UC01
  E --- UC01
  A --- UC01
  S --- UC02
  O --- UC02
  A --- UC02
  E --- UC02
  S --- UC13
  O --- UC13
  A --- UC13
  A --- UC19
  S --- UC20
  O --- UC20
  A --- UC22
  A --- UC23
  A --- UC25
```

#### D-02 — Profile and CV

```mermaid
flowchart LR
  S["Student"]
  L["Approved external LLM provider (if applicable)"]
  subgraph SYS["SynapseITU system boundary"]
    UC03(["UC-03 Upload CV and summarize"])
    UC04(["UC-04 Adapt CV"])
    UC21(["UC-21 Manage profile and completeness"])
    UC24(["UC-24 Extra CV adaptation"])
  end
  S --- UC03
  L --- UC03
  S --- UC04
  L --- UC04
  S --- UC21
  S --- UC24
  L --- UC24
```

#### D-03 — Opportunities, applications and boards

```mermaid
flowchart LR
  V["Visitor"]
  S["Student"]
  O["Opportunity Owner"]
  A["Administrator"]
  L["Approved external LLM provider (if applicable)"]
  subgraph SYS["SynapseITU system boundary"]
    UC05(["UC-05 Manage opportunity"])
    UC09(["UC-09 Apply and track status"])
    UC10(["UC-10 Interest requests"])
    UC11(["UC-11 Rank candidates"])
    UC12(["UC-12 Ask, answer and vote"])
    UC13(["UC-13 Report and moderate"])
  end
  O --- UC05
  S --- UC09
  O --- UC09
  S --- UC10
  O --- UC10
  O --- UC11
  L --- UC11
  V --- UC12
  S --- UC12
  O --- UC12
  S --- UC13
  O --- UC13
  A --- UC13
```

#### D-04 — Eligibility and search

```mermaid
flowchart LR
  S["Student"]
  L["Approved external LLM provider (if applicable)"]
  P["Approved external embedding provider (if applicable)"]
  subgraph SYS["SynapseITU system boundary"]
    UC06(["UC-06 Search eligible opportunities"])
    UC07(["UC-07 Most fitting opportunities"])
    UC08(["UC-08 Discover opportunities"])
  end
  S --- UC06
  S --- UC07
  L --- UC07
  P --- UC07
  S --- UC08
  P --- UC08
```

#### D-05 — Knowledge, chatbot and notifications

```mermaid
flowchart LR
  V["Visitor"]
  S["Student"]
  O["Opportunity Owner"]
  L["Approved external LLM provider (if applicable)"]
  P["Approved external embedding provider (if applicable)"]
  subgraph SYS["SynapseITU system boundary"]
    UC14(["UC-14 Search past answers"])
    UC15(["UC-15 University chatbot"])
    UC17(["UC-17 In-app notifications"])
  end
  V --- UC14
  S --- UC14
  O --- UC14
  P --- UC14
  S --- UC15
  L --- UC15
  S --- UC17
  O --- UC17
```

#### D-06 — University data and credits

```mermaid
flowchart LR
  S["Student"]
  O["Opportunity Owner"]
  A["Administrator"]
  L["Approved external LLM provider (if applicable)"]
  U["External university sources"]
  subgraph SYS["SynapseITU system boundary"]
    UC16(["UC-16 Boost question and award credits"])
    UC18(["UC-18 Scheduled university import"])
    UC24(["UC-24 Extra CV adaptation"])
    UC25(["UC-25 Review import failures"])
  end
  S --- UC16
  O --- UC16
  U --- UC18
  L --- UC18
  A --- UC18
  S --- UC24
  L --- UC24
  A --- UC25
```

The diagrams are proposed Mermaid source diagrams for review; check rendered layout and course UML notation requirements before release. Existing Analysis diagrams remain in that release and must be reconciled if they differ. UC-24 extends UC-04 when the monthly allowance is exhausted; UC-07 uses the eligible pool from UC-06. These dependencies are also stated in the flows.

## 5. Traceability

The following table retains original task, deliverable and user-story identifiers for each parent. Clause references are resolved by parent as described at the start. Existing scenario IDs in the Specification and Analysis differ; §5.2 retains source-document-specific references without silently renumbering. Review the mapping with all module owners before replacing the released specification.

| Parent | Tasks | Deliverables | Original story / acceptance reference | Proposed clauses |
|---|---|---|---|---|
| FR-01 | T-01 | D-01 | US-01 | FR-01.1, FR-01.2, FR-01.3, FR-01.4, FR-01.5 |
| FR-02 | T-01 | D-01 | US-04 | FR-02.1, FR-02.2, FR-02.3 |
| FR-03 | T-01 | D-01 | US-05 | FR-03 |
| FR-04 | T-01, T-02 | D-01 | SC-FR-04 | FR-04.1, FR-04.2 |
| FR-05 | T-01 | D-01 | US-02, US-07 | FR-05.1, FR-05.2, FR-05.3 |
| FR-06 | T-01 | D-01 | US-02 | FR-06.1, FR-06.2, FR-06.3 |
| FR-07 | T-01 | D-01 | US-03 | FR-07.1, FR-07.2 |
| FR-08 | T-01 | D-01 | US-11 | FR-08 |
| FR-09 | T-01, T-03 | D-01, D-02 | US-06 | FR-09.1, FR-09.2, FR-09.3, FR-09.4, FR-09.5, FR-09.6, FR-09.7, FR-09.8, FR-09.10 |
| FR-10 | T-02 | D-01 | US-07 | FR-10.1, FR-10.2, FR-10.3, FR-10.4, FR-10.5, FR-10.6, FR-10.7 |
| FR-11 | T-02 | D-01 | US-08 | FR-11.1, FR-11.2, FR-11.3, FR-11.4, FR-11.5 |
| FR-12 | T-02 | D-01 | US-09 | FR-12 |
| FR-13 | T-02 | D-01 | SC-FR-13 | FR-13.1, FR-13.2, FR-13.3, FR-13.4, FR-13.5 |
| FR-14 | T-02 | D-01 | US-10 | FR-14.1, FR-14.2, FR-14.3, FR-14.4, FR-14.5, FR-14.6 |
| FR-15 | T-02 | D-01 | US-10 | FR-15 |
| FR-16 | T-02 | D-01 | US-11 | FR-16 |
| FR-17 | T-03 | D-02 | US-12 | FR-17.1, FR-17.2, FR-17.3, FR-17.4 |
| FR-18 | T-03, T-11 | D-02, D-06 | US-14 | FR-18.1, FR-18.2, FR-18.3 |
| FR-19 | T-03 | D-02 | US-13 | FR-19.1, FR-19.2 |
| FR-20 | T-03 | D-02 | US-18 | FR-20.1, FR-20.2 |
| FR-21 | T-04 | D-02 | US-15 | FR-21.1, FR-21.2, FR-21.3 |
| FR-22 | T-04 | D-02 | US-16 | FR-22.1, FR-22.2, FR-22.3, FR-22.4 |
| FR-23 | T-04 | D-02 | US-17 | FR-23.1, FR-23.2, FR-23.3 |
| FR-24 | T-04, T-11 | D-02, D-06 | SC-FR-24 | FR-24.1, FR-24.2 |
| FR-25 | T-05 | D-03 | US-19 | FR-25.1, FR-25.2, FR-25.3, FR-25.4 |
| FR-26 | T-05 | D-03 | US-20 | FR-26.1, FR-26.2, FR-26.3 |
| FR-27 | T-05, T-09 | D-03 | SC-FR-27 | FR-27 |
| FR-28 | T-05 | D-03 | US-27 | FR-28.1, FR-28.2, FR-28.3, FR-28.4 |
| FR-29 | T-05 | D-03 | US-28 | FR-29.1, FR-29.2, FR-29.3 |
| FR-30 | T-06 | D-03 | US-21 | FR-30.1, FR-30.2, FR-30.3, FR-30.4, FR-30.5 |
| FR-31 | T-06 | D-03 | US-23 | FR-31.1, FR-31.2, FR-31.3, FR-31.4 |
| FR-32 | T-06 | D-03 | US-22 | FR-32 |
| FR-33 | T-06 | D-03 | US-24, US-25 | FR-33.1, FR-33.2, FR-33.3, FR-33.4, FR-33.5 |
| FR-34 | T-06 | D-03 | US-29 | FR-34.1, FR-34.2 |
| FR-35 | T-07 | D-04 | US-32 | FR-35.1, FR-35.2, FR-35.3 |
| FR-36 | T-07 | D-04 | US-33 | FR-36.1, FR-36.2, FR-36.3 |
| FR-37 | T-07 | D-04 | SC-FR-37 | FR-37 |
| FR-38 | T-08 | D-04 | US-34 | FR-38.1, FR-38.2, FR-38.3, FR-38.4, FR-38.5 |
| FR-39 | T-08 | D-04 | US-37 | FR-39.1, FR-39.2 |
| FR-40 | T-08 | D-02, D-04 | US-35 | FR-40 |
| FR-41 | T-08 | D-02, D-04 | US-36 | FR-41.1, FR-41.2, FR-41.3, FR-41.4 |
| FR-42 | T-08 | D-02, D-04 | SC-FR-42 | FR-42.1, FR-42.2 |
| FR-43 | T-08 | D-03 | US-26 | FR-43.1, FR-43.2, FR-43.3, FR-43.4, FR-43.5 |
| FR-44 | T-08 | D-03 | US-31 | FR-44 |
| FR-45 | T-08 | D-03 | US-30 | FR-45.1, FR-45.2 |
| FR-46 | T-09 | D-03 | US-38 | FR-46.1, FR-46.2 |
| FR-47 | T-09 | D-03 | US-39 | FR-47.1, FR-47.2 |
| FR-48 | T-09, T-11 | D-03, D-06 | US-40 | FR-48.1, FR-48.2, FR-48.3 |
| FR-49 | T-09, T-11 | D-03, D-06 | US-41 | FR-49.1, FR-49.2 |
| FR-50 | T-09 | D-03 | US-43 | FR-50.1, FR-50.2 |
| FR-51 | T-09, T-02 | D-03, D-01 | US-42 | FR-51.1, FR-51.2 |
| FR-52 | T-10 | D-05 | US-44 | FR-52.1, FR-52.2, FR-52.3 |
| FR-53 | T-10 | D-05 | US-45 | FR-53.1, FR-53.2, FR-53.3 |
| FR-54 | T-10 | D-05 | US-46 | FR-54.1, FR-54.2, FR-54.3, FR-54.4 |
| FR-55 | T-10 | D-05 | US-50 | FR-55 |
| FR-56 | T-11 | D-06 | US-51 | FR-56.1, FR-56.2 |
| FR-57 | T-11 | D-06 | US-52 | FR-57.1, FR-57.2, FR-57.3, FR-57.4 |
| FR-58 | T-11 | D-06 | SC-FR-58 | FR-58.1, FR-58.2 |
| FR-59 | T-11, T-02 | D-06, D-01 | US-53 | FR-59.1, FR-59.2, FR-59.3, FR-59.4, FR-59.5 |
| FR-60 | T-11, T-04 | D-06, D-02 | US-53 | FR-60.1, FR-60.2, FR-60.3, FR-60.4, FR-60.5, FR-60.6 |
| FR-61 | T-12 | D-05 | US-47 | FR-61.1, FR-61.2, FR-61.3, FR-61.4, FR-61.5 |
| FR-62 | T-12 | D-05 | SC-FR-62 | FR-62.1, FR-62.2 |
| FR-63 | T-12 | D-05 | US-48 | FR-63 |
| FR-64 | T-12 | D-05 | US-49 | FR-64.1, FR-64.2, FR-64.3 |
| FR-65 | T-13 | D-06 | US-55 | FR-65 |
| FR-66 | T-13 | D-06 | US-54 | FR-66.1, FR-66.2, FR-66.3, FR-66.4, FR-66.5, FR-66.6, FR-66.7 |
| FR-67 | T-13 | D-06 | SC-FR-67 | FR-67 |
| FR-68 | T-13 | D-06 | US-56 | FR-68.1, FR-68.2 |
| FR-69 | T-13, T-02 | D-06, D-01 | SC-FR-69 | FR-69.1, FR-69.2, FR-69.3 |
| FR-70 | T-01 | D-01 | US-01 | FR-70.1, FR-70.2 |
| FR-71 | T-03 | D-02 | US-13 | FR-71.1, FR-71.2, FR-71.3 |
| FR-72 | T-11 | D-06 | US-52 | FR-72.1, FR-72.2, FR-72.3 |
| FR-73 | T-05 | D-03 | US-20 | FR-73.1, FR-73.2 |

### 5.1 Baseline task coverage (use cases)

| Task | Requirement families | UC |
|---|---|---|
| T-01 | FR-01–09, FR-16, FR-70 | 01, 02, 20 |
| T-02 | FR-04, FR-10–16, FR-51, FR-59, FR-69 | 01, 13, 19, 22, 23, 25 |
| T-03 | FR-09, FR-17–19, FR-71 | 03, 20, 21 |
| T-04 | FR-21–24, FR-60 | 03, 04, 24 |
| T-05 | FR-25–27, FR-73 | 05 |
| T-06 | FR-30–33 | 09, 10 |
| T-07 | FR-35–37 | 06, 07 |
| T-08 | FR-38–43 | 07, 08, 11 |
| T-09 | FR-27, FR-46–51 | 05, 12, 13 |
| T-10 | FR-52–54 | 14, 15 |
| T-11 | FR-18, FR-24, FR-48–49, FR-56–60, FR-72 | 04, 12, 16, 19, 21, 24 |
| T-12 | FR-61–63 | 17 |
| T-13 | FR-65–69 | 18, 25 |
| T-14–17 | Engineering, QA, documentation and management per Project Plan; NFRs and all applicable acceptance cases | Not external user use cases |

### 5.2 Legacy scenario and WBS traceability

The original Specification and released Analysis use different SC numbering. The first column retains the original WBS activities; the second records the original Specification coverage (with the two admin additions explicitly marked). The third is the released Analysis task-level scenario grouping or a related scenario, not a one-to-one renumbering. Contingent capabilities remain conditional. Existing US and SC-FR-* references are retained in §5 and the acceptance appendix.

| WBS | Original Specification SC | Released Analysis SC (related task grouping) |
|---|---|---|
| 1.1 | SC-01, SC-02, SC-20 | SC-01, SC-09 |
| 1.2 | SC-01 | SC-01 |
| 2.2 | SC-13, SC-19, SC-22, SC-23; add SC-01 and SC-25 for FR-04/69 | SC-08 |
| 3.1 | SC-03, SC-20, SC-21 | SC-02; SC-09 for deletion |
| 3.2 | SC-29 | Contingent |
| 4.2 | SC-03 | SC-02 |
| 4.1 | SC-04, SC-24 | SC-04 |
| 5.1 | SC-05 | SC-05 |
| 5.2 | SC-26 | Contingent |
| 5.3 | SC-27 | Contingent |
| 6.1 | SC-09, SC-10 | SC-04, SC-05 |
| 6.2 | SC-30 | Contingent |
| 7.1 | SC-06, SC-07 | SC-03 |
| 8.2 | SC-07 | SC-03 |
| 8.3 | SC-08 | SC-03 |
| 8.4 | SC-11 | SC-05 |
| 8.5 | SC-31 | Contingent |
| 8.8 | SC-32 | Contingent |
| 9.1 | SC-12, SC-13 | SC-06 |
| 10.1 | SC-14 | SC-06 |
| 10.2 | SC-33 | Contingent |
| 10.3 | SC-15 | SC-07 |
| 11.1 | SC-16, SC-24, SC-21 | SC-02, SC-04, SC-06 |
| 12.1 | SC-17 | SC-07 |
| 12.2 | SC-28 | Contingent |
| 13.1 | SC-18 | SC-08 |
| 13.2 | SC-18, SC-25 | SC-08 |

## 6. Acceptance and document control

Use the companion acceptance appendix for rule-level checks and the Test Specification for complete E01–E10 workflow execution, non-functional measurements and evidence. All test results remain pending unless recorded against the tested release candidate. Release v1.1 requires team review of the clause mapping, resolution of the companion decision log, verification of retained user-story/scenario references, and approval of the replacement documents. No implementation, test execution or release is claimed by this draft.
