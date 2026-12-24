# SynapseITU — v1.1 proposed acceptance appendix

Companion to the R4 review candidate; each AC identifier maps directly to a proposed clause. These are Gherkin-style scenario outlines in table form. Parameter variants (e.g. roles, boundary values, error paths) must be expanded in executable tests; no run results are asserted. Existing US and SC-FR references are retained as source traceability. For every contingent parent (FR-20, 28, 29, 34, 44, 45, 55, 64), all its cases are conditional on explicit scheduling; otherwise mark Not applicable, never pass. Open decisions (reconciliation log) and NFR measurements are tracked separately; cases for clauses marked "[Proposed; O10 open]" are proposals and not approved acceptance. No scenario has been executed.

## Access, roles and administration

| Case | Source story | Given / When / Then |
|---|---|---|
| AC-FR-01.1 | US-01 | Given valid registration data for each public role, when submitted, then one account exists and its name, e-mail and role match the submission. |
| AC-FR-01.5 | US-01 | Given a successful registration, when the new account and session are inspected, then the account is unverified and the session is read-only. |
| AC-FR-01.2 | US-01 | Given a visitor, when Admin registration is attempted, then no Admin account is created. |
| AC-FR-01.3 | US-01 | Given a valid registration, when the account is created, then verification delivery is initiated (FR-04 on failure). |
| AC-FR-01.4 | US-01 | Given a registered account, when credential storage is inspected, then no plaintext password is stored and NFR-02 holds. |
| AC-FR-70.1 | US-01 | Given an existing e-mail, when registration repeats it, then registration is rejected and no extra account exists. |
| AC-FR-70.2 | US-01 | Given a new e-mail, when a 9-character password is submitted, then reject it; when a valid 10-character password is submitted, then length alone does not prevent registration. |
| AC-FR-02.1 | US-04 | Given an unverified account with an allowed domain, when a valid link is opened before expiry, then the account is verified, restrictions are lifted and confirmation is shown; an invalid link does not verify it. |
| AC-FR-02.2 | US-04 | Given a link at or beyond expiry, when opened, then verification does not occur and a new link is offered. |
| AC-FR-02.3 | US-04 | Given a disallowed domain, when verification is attempted, then it is refused with a reason and access remains read-only. |
| AC-FR-03 | US-05 | Given an unverified user, when each of the three actions is attempted, then it is refused with guidance and no corresponding record is created. |
| AC-FR-04.1 | SC-FR-04 | Given failed mail delivery, when registration completes and recovery runs, then access remains read-only and bounded retries occur. |
| AC-FR-04.2 | SC-FR-04 | Given delivery failure and a pending request, when an authorized Admin approves or denies it, then approval verifies the account, denial leaves it unverified, and FR-12 applies. |
| AC-FR-05.1 | US-02 | Given an active account of each role, when valid credentials are submitted, then a valid session opens the corresponding home page. |
| AC-FR-05.2 | US-02 | Given an unknown e-mail or wrong password, when login is attempted, then the public error does not reveal which field is wrong. |
| AC-FR-05.3 | US-07 | Given a suspended account with correct credentials, when login is attempted, then access is denied with a suspension message. |
| AC-FR-06.1 | US-02 | Given expired access and valid refresh, when renewal occurs, then a new pair is issued and the previous refresh cannot be used again. |
| AC-FR-06.2 | US-02 | Given an expired or previously used refresh, when presented, then the affected session is revoked and login is required. |
| AC-FR-06.3 | US-02 | Given at least two active sessions for one account, when the user logs out, then login is shown and both old access and refresh credentials are rejected; no narrower logout scope is accepted. |
| AC-FR-07.1 | US-03 | Given a reset request at time t, when the e-mailed link is used before t+30 min, then it can reset the password once; fresh unused links tested at t+30 min and later, and reused links, are rejected. |
| AC-FR-07.2 | US-03 | Given multiple sessions, when password reset succeeds, then the new password works, the old password does not and all old sessions fail. |
| AC-FR-08 | US-11 | Given authorized and unauthorized role/record combinations, when each protected operation is attempted, then authorized access works and unauthorized access receives the agreed denial (403 for forbidden calls), with no disclosure or unauthorized state change. |
| AC-FR-09.1 | US-06 | Given an account with profile, private CV and summary, when deletion is confirmed with the correct password and cleanup completes, then the personal records and files are removed. |
| AC-FR-09.10 | US-06 | Given an erased account, when its former credentials are submitted, then login fails. |
| AC-FR-09.2 | US-06 | Given an account, when deletion uses an incorrect password, then no erasure occurs. |
| AC-FR-09.3 | US-06 | Given a deletion confirmation prompt, when cancelled, then all data and sessions remain unchanged. |
| AC-FR-09.4 | US-06 | Given multiple sessions, when deletion commits, then none can access protected resources. |
| AC-FR-09.5 | US-06 | Given authored posts, when erasure completes, then retained posts are anonymous and identifying content is addressed under the agreed retention policy. |
| AC-FR-09.6 | US-06 | Given a completed deletion, when audit and operational evidence is inspected, then deletion is recorded without personal data. |
| AC-FR-09.7 | US-06 | Given successful deletion, when the deletion sequence is exercised, then confirmation precedes erasure, no deleted personal data is retained for delivery and the start page is shown. |
| AC-FR-09.8 | US-06 | Given a file deletion failure or admitted summary/adaptation work still outstanding, when erasure starts, then pending cleanup is observable and retry follows NFR-18; a stale completion cannot recreate private data, and physical erasure is not declared complete while an obligation remains. |
| AC-FR-10.1 | US-07 | Given matching and nonmatching users, when Admin searches, then matching accounts and their states are shown. |
| AC-FR-10.2 | US-07 | Given an account and valid new role, when Admin confirms, then the new role is applied. |
| AC-FR-10.3 | US-07 | Given an active account, when Admin confirms suspension, then its state is suspended and restricted access is denied. |
| AC-FR-10.4 | US-07 | Given a suspended account, when Admin confirms reactivation, then its state is active. |
| AC-FR-10.5 | US-07 | Given filters matching none, when searched, then an empty result is shown. |
| AC-FR-10.6 | US-07 | Given a pending role or status change, when cancelled, then previous state persists. |
| AC-FR-10.7 | US-07 | Given an injected update failure, when a change is confirmed, then prior state persists and an error is shown. |
| AC-FR-11.1 | US-08 | Given seeded post and user reports, when Admin opens the queue, then both kinds appear with reason, relevant context and author history; ordinary users cannot read the queue. |
| AC-FR-11.2 | US-08 | Given a visible reported post, when Admin hides it or removes it in separate fixtures, then the selected outcome is applied, the report status is updated and ordinary users can no longer see the post. |
| AC-FR-11.3 | US-08 | Given a reported author, when Admin warns or suspends in separate fixtures, then the warning or suspension is recorded and the report status updates; a suspended author loses access under FR-05/08. |
| AC-FR-11.4 | US-08 | Given a visible reported post, when Admin dismisses, then the report is resolved and the post stays visible. |
| AC-FR-11.5 | US-08 | Given enabled moderation notifications, when a post is hidden or author warned, then the intended author receives the applicable notice. |
| AC-FR-12 | US-09 | Given each completed action (role/status change, dismissal, moderation, settings and manual verification), when audit is read, then the matching entry contains the correct administrator, action, target and timestamp. |
| AC-FR-13.1 | SC-FR-13 | Given seeded entries, when Admin opens the log and selects one, then correct recent entries and details appear. |
| AC-FR-13.2 | SC-FR-13 | Given entries differing by each filter, when each filter is applied, then matching entries only appear. |
| AC-FR-13.3 | SC-FR-13 | Given an existing entry, when modification is attempted, then it remains unchanged. |
| AC-FR-13.4 | SC-FR-13 | Given filters matching no entries, when searched, then "No matching records" is shown, not a failure state. |
| AC-FR-13.5 | SC-FR-13 | Given a failing audit read, when opened, then an error appears and records are unchanged. |
| AC-FR-14.1 | US-10 | Given known configured limits and reward/cost values, when Admin opens settings, then each current value is displayed. |
| AC-FR-14.2 | US-10 | Given each AI feature in turn, when Admin disables or enables it, then its saved switch governs subsequent requests after reload, subject to FR-14.6 and FR-15. |
| AC-FR-14.3 | US-10 | Given recorded usage, when Admin opens usage, then records are visible and cannot be modified there. |
| AC-FR-14.4 | US-10 | Given valid existing settings, when a negative value, nonnumeric value or other invalid value is submitted, then an error is shown, the prior state is retained after reload and no successful-change audit entry is created. |
| AC-FR-14.5 | US-10 | Given known current values, when Admin submits each valid changed parameter, then the new value is displayed and retained. |
| AC-FR-14.6 | US-10 | Given a valid parameter or switch change, when saved then reloaded and used by a subsequent request, then the saved value governs that request and the correct audit entry exists. |
| AC-FR-15 | US-10 | Given each disabled AI feature or disablement between calls, when requested or resumed, then no new LLM or embedding dispatch (including retry) occurs and the unavailable state appears (discovery hides under FR-42.2); proposed non-AI fallback exceptions remain subject to the reconciliation log. |
| AC-FR-16 | US-11 | Given anonymous, Student or Owner access, when each admin operation is attempted, then access is denied with no protected data or changes. |

## Profile, CV and adaptation

| Case | Source story | Given / When / Then |
|---|---|---|
| AC-FR-17.1 | US-12 | Given a verified Student, when the profile opens and each section is validly edited and saved, then the saved values persist and later eligibility uses them. |
| AC-FR-17.2 | US-12 | Given invalid profile input, when saved, then offending fields are indicated and input remains available. |
| AC-FR-17.3 | US-12 | Given a failed save, when submitted, then input remains and failure is shown. |
| AC-FR-17.4 | US-12 | Given a saved profile, when the verified Student opens the editor, then the existing values of each saved section appear. |
| AC-FR-18.1 | US-14 | Given changes in the five sections, when saved, then the displayed percentage reflects actual completion. |
| AC-FR-18.2 | US-14 | Given 3/5, 4/5 lacking education or skills, qualifying 4/5 and 5/5 profiles, when saved, then only the first qualifying save awards the current configured amount (default 10), atomically with the save; repeated or concurrent qualifying saves award no extra credit. |
| AC-FR-18.3 | US-14 | Given a threshold-crossing save or its reward write fails, when attempted, then neither the profile change nor the completion credit commits. |
| AC-FR-19.1 | US-13 | Given a CV upload attempt or changed recipient policy, when consent opens, then every approved actual recipient (including fallback and tracing destinations) is named and fresh consent is required before transfer or processing; compare with the approved inventory. |
| AC-FR-19.2 | US-13 | Given withheld or stale consent, when upload or processing is attempted, then neither occurs under that consent. |
| AC-FR-71.1 | US-13 | Given consent and a valid PDF at or below the limit, when uploaded, then its text is extracted and only the authorized owner can access the private file; another account and anonymous access are denied. |
| AC-FR-71.2 | US-13 | Given each invalid file variant, when uploaded, then it is rejected. |
| AC-FR-71.3 | US-13 | Given an existing file and summary with admitted summary/adaptation work, when replacement or deletion succeeds and cleanup finishes, then old private data is removed and stale completion cannot recreate it; a failed replacement preserves the current CV and summary, and pending cleanup is not reported complete. |
| AC-FR-20.1 | US-18 | Given CV autofill is in scope and a CV exists, when autofill is requested, then proposed profile fields are shown. |
| AC-FR-20.2 | US-18 | Given suggestions, when not confirmed, then no change persists; when confirmed, then confirmed values persist. |
| AC-FR-21.1 | US-15 | Given consented CVs with bilingual ownership denials, third-party or ambiguous qualifications and unsupported model output, when summarized, then only affirmatively attributed supported items are dispatched, displayed and stored. |
| AC-FR-21.2 | US-15 | Given invalid output twice, when summarization runs, then exactly one immediate retry occurs, no invalid summary is stored, pending status is shown and a later retry can succeed with valid output. |
| AC-FR-21.3 | US-15 | Given an injected timeout, when summarizing, then the CV stays stored, the summary is pending and retry occurs. |
| AC-FR-22.1 | US-16 | Given a valid uploaded text-extractable CV, structured opportunity requirements, verified Student, enabled switch and available allowance, when adaptation is requested, then it runs; repeat with each prerequisite absent and verify no unauthorized run starts. |
| AC-FR-22.2 | US-16 | Given an opportunity containing each assessment type and CV evidence including third-party or denied qualifications, when adapted, then each assessment is grounded in the student's own evidence and unsupported qualifications are not marked met. |
| AC-FR-22.3 | US-16 | Given a CV and requirements, when suggestions are generated, then each suggestion fits a permitted category, is grounded in authorized evidence and cannot highlight or add a fabricated qualification. |
| AC-FR-22.4 | US-16 | Given an invalid suggestion or fabricated preview, when reviewed, then unsupported output is rejected and cannot enter the exported CV. |
| AC-FR-23.1 | US-17 | Given multiple suggestions, when the owner makes individual choices, then each choice is retained and another account cannot read or decide them. |
| AC-FR-23.2 | US-17 | Given mixed or all-rejected choices, when the owner downloads, then only accepted edits appear, or the original is returned when all are rejected; another account cannot read or export the adaptation. |
| AC-FR-23.3 | US-17 | Given any export, when it completes, then the stored original CV is unchanged. |
| AC-FR-24.1 | SC-FR-24 | Given available ordinary allowance, when a successful adaptation is finalized or its completion is retried, then exactly one run is consumed and no credits charged. |
| AC-FR-24.2 | SC-FR-24 | Given timeout/failure or disabled feature, when adaptation is requested, then no run is consumed and the appropriate message appears. |

## Opportunities and applications

| Case | Source story | Given / When / Then |
|---|---|---|
| AC-FR-25.1 | US-19 | Given a verified Owner and valid opportunity data including multiple requirement types, thresholds, flags and weights, when created, then all fields persist and are available to later eligibility checks. |
| AC-FR-25.2 | US-19 | Given missing required fields and invalid requirement type or threshold, when saved, then each offending field is identified and no invalid opportunity is published. |
| AC-FR-25.3 | US-19 | Given a valid opportunity, when saved as draft then published, then it is hidden as draft and open after publish. |
| AC-FR-25.4 | US-19 | Given a failed save, when attempted, then the input is retained and failure shown. |
| AC-FR-26.1 | US-20 | Given an owned editable opportunity, when each permitted action occurs, then its data or status changes accordingly. |
| AC-FR-26.2 | US-20 | Given a closed or archived opportunity, when a Student applies, then no application is created. |
| AC-FR-26.3 | US-20 | Given matching closed and archived opportunities, when eligible search and discovery run, then the former excludes them and the latter includes matches. |
| AC-FR-73.1 | US-20 | Given owned closed opportunities with future and past deadlines, when reopened, then only the future-deadline opportunity is reopened. |
| AC-FR-73.2 | US-20 | Given an archived opportunity, when any modification is attempted, then it is refused. |
| AC-FR-27 | SC-FR-27 | Given a draft, when published, then one associated board exists. |
| AC-FR-28.1 | US-27 | Given a verified user and an opportunity, when following then unfollowing, then follower status persists and future notices stop after unfollow; other users cannot change that user’s subscription. |
| AC-FR-28.2 | US-27 | Given owned and other opportunities and valid/invalid content, when publish, draft or cancel is attempted, then only authorized valid publication appears on the opportunity page; publication also works with zero followers, while drafts and cancelled items stay unpublished. |
| AC-FR-28.3 | US-27 | Given enabled and disabled followers, when an announcement is published, then notices follow preferences. |
| AC-FR-28.4 | US-27 | Given followers with different notification preferences, when a valid announcement is published, then every follower sees it in the feed; notification delivery follows FR-28.3. |
| AC-FR-29.1 | US-28 | Given valid and invalid dates/titles and different roles, when editing, then only valid authorized entries persist; invalid inputs prompt correction. |
| AC-FR-29.2 | US-28 | Given ordered and empty datasets, when calendar opens, then dates are ordered or an empty calendar with known deadline appears. |
| AC-FR-29.3 | US-28 | Given a service failure, when calendar is accessed, then error is shown and existing events remain. |
| AC-FR-30.1 | US-21 | Given eligible verified Student and open opportunity, when applying, then exactly one submitted application exists. |
| AC-FR-30.5 | US-21 | Given a newly submitted application, when it is stored, then the Owner receives the applicable notification event. |
| AC-FR-30.2 | US-21 | Given each invalid condition, when applying, then no application is created and reason appears. |
| AC-FR-30.3 | US-21 | Given a prior application, when repeated, then the existing record is returned without duplication. |
| AC-FR-30.4 | US-21 | Given AI results, when ranking or adaptation completes, then no application is created without Student action. |
| AC-FR-31.1 | US-23 | Given each permitted transition by Owner, when requested, then the status changes; unauthorized or terminal transitions are refused. |
| AC-FR-31.2 | US-23 | Given each relevant state, when the Student withdraws, then only submitted and under-review applications become withdrawn. |
| AC-FR-31.4 | US-23 | Given an application in each terminal state, when any further transition is attempted, then it is refused and the state is unchanged. |
| AC-FR-31.3 | US-23 | Given each permitted status change, when committed, then the history records the change and the Student receives the applicable enabled notice under FR-61, with duplicate suppression. |
| AC-FR-32 | US-22 | Given multiple applications with changes, when My applications opens, then own statuses and histories are shown. |
| AC-FR-33.1 | US-24 | Given two verified parties and optional message variants, when either sends a request, then it is pending and the message is preserved; with either party unverified, reject. |
| AC-FR-33.5 | US-24 | Given a new pending request, when it is stored, then the receiver receives the applicable notification event. |
| AC-FR-33.2 | US-24 | Given an existing pending request for the pair and opportunity, when repeated, then the same request and status are returned and no second pending request exists. |
| AC-FR-33.3 | US-25 | Given a pending request, when receiver decides, then status changes and applicable sender notice is emitted. |
| AC-FR-33.4 | US-25 | Given an unanswered request, when left alone then withdrawn by sender, then it remains pending until withdrawal. |
| AC-FR-34.1 | US-29 | Given an active workflow and enabled feature, when parties chat, then chat is available alongside the workflow. |
| AC-FR-34.2 | US-29 | Given a conversation, when a third party attempts access, then it is refused. |

## Eligibility, search and matching

| Case | Source story | Given / When / Then |
|---|---|---|
| AC-FR-35.1 | US-32 | Given matching and nonmatching opportunities, when keywords and filters are submitted, then matching results appear. |
| AC-FR-35.2 | US-32 | Given no match, when search runs, then an empty result and hint appear. |
| AC-FR-35.3 | US-32 | Given failing search backend, when searched, then NFR-19 error appears. |
| AC-FR-36.1 | US-33 | Given fixtures for every requirement type and mixed met/unmet/unchecked rules, when searched, then correct eligibility and one reason per unmet or unchecked rule appear; unchecked must-haves never imply eligibility. |
| AC-FR-36.2 | US-33 | Given missing rule data, when evaluated, then the rule is unchecked and completion guidance appears. |
| AC-FR-36.3 | US-33 | Given mixed verdicts, when enabled, then only eligible items appear. |
| AC-FR-37 | SC-FR-37 | Given mixed eligibility results, when AI search requests the pool, then only eligible opportunities are supplied. |
| AC-FR-38.1 | US-34 | Given valid prerequisites and each missing prerequisite, when opened, then only permitted requests run and others receive appropriate guidance. |
| AC-FR-38.2 | US-34 | Given known similarity scores and pools of 0, 1, 19, 20 and 21+ eligible items plus ineligible items, when ranked, then the shortlist is exactly the highest-similarity eligible items up to 20, all if fewer; ranking output is validated and cannot introduce outside IDs. |
| AC-FR-38.3 | US-34 | Given ranked eligible items, when displayed, then reasons, source and plus gaps appear and must-have gap analysis does not. |
| AC-FR-38.4 | US-34 | Given no eligible opportunity, when opened, then message and filtered-search link appear. |
| AC-FR-38.5 | US-34 | Given exhausted allowance, when opened, then options are shown and no ordinary run starts. |
| AC-FR-39.1 | US-37 | Given ranking failure with embeddings available, when run, then eligible results appear in similarity order. |
| AC-FR-39.2 | US-37 | Given embedding failure, when run, then only eligible full-text matches appear. |
| AC-FR-40 | US-35 | Given a CV summary, when searched, then results link to their source opportunities. |
| AC-FR-41.1 | US-36 | Given matching published open/closed or archived and eligible/ineligible opportunities plus a matching unpublished draft, when discovery runs, then published matches appear with statuses and links while the draft remains hidden. |
| AC-FR-41.2 | US-36 | Given missing interests, when discovery opens, then guidance appears. |
| AC-FR-41.3 | US-36 | Given a safely searchable catalogue with no match, when discovery runs, then an empty state appears; unavailable or degraded catalogue coverage is distinguishable from genuine no-match. |
| AC-FR-41.4 | US-36 | Given injected embedding timeout, when discovery runs, then authorized privacy-safe full-text matching is used; no rejected private text is forwarded. |
| AC-FR-42.1 | SC-FR-42 | Given both result sets, when Most fitting is opened, then separate sections appear. |
| AC-FR-42.2 | SC-FR-42 | Given disabled discovery, including disablement between embedding dispatches, when Most fitting runs, then no new discovery AI call occurs, its section hides and independent main ranking remains available. |
| AC-FR-43.1 | US-26 | Given authorized and unauthorized opportunities, when ranking is requested, then only authorized enabled ranking runs with allowed information. |
| AC-FR-43.2 | US-26 | Given supported and unsupported model reasons, when ranking displays, then only validated grounded reasons appear. |
| AC-FR-43.3 | US-26 | Given an applicant without summary, when ranking runs, then not-ranked status and reason appear. |
| AC-FR-43.4 | US-26 | Given injected ranking failure, when run, then unranked list and error appear. |
| AC-FR-43.5 | US-26 | Given a completed ranking, when results are inspected, then statuses are unchanged and decisions remain manual. |
| AC-FR-44 | US-31 | Given consenting and nonconsenting members, when matching runs, then nonconsenting profiles are excluded. |
| AC-FR-45.1 | US-30 | Given accepted teammates, nonteammates and self, when rating attempts are made, then one permitted rating is stored; self, nonteammate and repeated ratings are rejected without changing the original. |
| AC-FR-45.2 | US-30 | Given ratings, when Owner views candidates, then ratings are visible and no automated decision occurs. |

## Boards and knowledge services

| Case | Source story | Given / When / Then |
|---|---|---|
| AC-FR-46.1 | US-38 | Given each board type, when opened, then both tabs are available. |
| AC-FR-46.2 | US-38 | Given an anonymous visitor, when each of the three board types opens, then visible Questions and Discussions content is readable without an account. |
| AC-FR-47.1 | US-39 | Given a verified account, when each post type is submitted, then it is published without AI review. |
| AC-FR-47.2 | US-39 | Given each restricted account state, when posting, then no post exists and guidance appears. |
| AC-FR-48.1 | US-40 | Given a verified voter, when votes are cast/changed/withdrawn, then at most one vote remains per post. |
| AC-FR-48.2 | US-40 | Given a user's own post, when voting, then no vote is recorded. |
| AC-FR-48.3 | US-40 | Given a qualifying answer upvote, when committed, then the author receives the applicable reward. |
| AC-FR-49.1 | US-41 | Given answers and asker/other roles, when best answer selected, then only authorized non-self selection succeeds and rewards apply. |
| AC-FR-49.2 | US-41 | Given Owner and other answers, when displayed, then Owner answers are highlighted. |
| AC-FR-50.1 | US-43 | Given posts by different roles, when displayed, then their roles appear subject to FR-09 anonymization. |
| AC-FR-50.2 | US-43 | Given members and nonmembers, when posts appear, then only qualifying members receive the label. |
| AC-FR-51.1 | US-42 | Given posts on each board and verified, unverified and anonymous users, when report controls are inspected and reporting attempted, then every visible post offers the control and only authorized reports with reason enter the queue. |
| AC-FR-51.2 | US-42 | Given an earlier open report by the same user for the same post, when repeated, then no duplicate is created and a message appears; after resolution, a new report may be created. |
| AC-FR-52.1 | US-44 | Given indexed relevant and irrelevant posts, when an anonymous Visitor, Student or Owner searches, then each can retrieve relevant answer snippets linking to the correct thread and post; verify semantic and keyword paths. |
| AC-FR-52.2 | US-44 | Given no relevant data, when searched, then no answer found and posting option appear. |
| AC-FR-52.3 | US-44 | Given embedding timeout, when searched, then full-text results appear with valid links. |
| AC-FR-53.1 | US-45 | Given permitted Student and a question in each language, when asked, then response is in that language; for anonymous, wrong role, exhausted allowance or disabled feature, verify no prohibited AI run starts. |
| AC-FR-53.2 | US-45 | Given supported queries and known catalogue, when asked, then answers use only allowed records and links. |
| AC-FR-53.3 | US-45 | Given prior turn, when follow-up is asked, then context is retained. |
| AC-FR-54.1 | US-46 | Given vague input, when asked, then one clarification is requested. |
| AC-FR-54.2 | US-46 | Given no relevant tool result, when asked, then not in our data is returned without invented facts. |
| AC-FR-54.3 | US-46 | Given external-fact request, when asked, then chatbot explains its scope. |
| AC-FR-54.4 | US-46 | Given a conversation and injected timeout, when next answer fails, then error appears and prior conversation stays. |
| AC-FR-55 | US-50 | Given a scheduled web-enabled feature and relevant external source, when asked, then it searches/reads the source and every web-based answer cites its URL; baseline chatbot stays platform-only. |

## Credits and allowance

| Case | Source story | Given / When / Then |
|---|---|---|
| AC-FR-56.1 | US-51 | Given each qualifying event with default settings (2, 5, 10 once, 1 respectively) and separately changed settings, when committed, then the correct amount is recorded under FR-58; profile completion is never rewarded twice. |
| AC-FR-56.2 | US-51 | Given a user, when attempting to purchase credits, then no purchase is supported. |
| AC-FR-57.1 | US-52 | Given an eligible question and sufficient balance, when qualifying boosts are repeated, then each confirmed boost increases reserved amount; below-minimum or nonowner requests are refused. |
| AC-FR-57.2 | US-52 | Given an insufficient balance, when a boost is attempted, then it reports insufficiency and the available balance and makes no debit. |
| AC-FR-57.4 | US-52 | Given a sufficient balance, when a boost succeeds, then the amount is reserved and displayed correctly. |
| AC-FR-57.3 | US-52 | Given a boosted question, when asker accepts another user's answer, then applicable amounts and notice go to that answerer; self-acceptance is refused. |
| AC-FR-72.1 | US-52 | Given differing and tied positive votes including an asker-written answer, when closed unaccepted, then the eligible highest-vote author receives the boost exactly once, breaking ties by creation timestamp then stable ID. |
| AC-FR-72.2 | US-52 | Given zero-upvote answers with distinct and tied timestamps, when closed unaccepted, then the earliest eligible answer by timestamp then ID receives the full boost once. |
| AC-FR-72.3 | US-52 | Given no eligible answer (including asker-only answers), when closed unaccepted, then the asker is refunded the full boost once. |
| AC-FR-58.1 | SC-FR-58 | Given rewards, boosts, payouts and reversals, when ledger is inspected, then every movement is recorded and transfers balance. |
| AC-FR-58.2 | SC-FR-58 | Given insufficient funds including concurrent spending attempts, when debited, then no balance becomes negative. |
| AC-FR-59.1 | US-53 | Given default 10 runs and a changed configured limit, when counted runs reach each limit, then the correct shared allowance is consumed per Student and calendar month; a new calendar month resets the ordinary allowance. |
| AC-FR-59.2 | US-53 | Given exhausted allowance, when ordinary AI is requested, then no ordinary run starts and relevant options appear. |
| AC-FR-59.3 | US-53 | Given a chatbot conversation with several successful questions, when the monthly allowance count is read before and after, then it increased by exactly one for the conversation and not per question. Whether a conversation is limited to 20 questions is not asserted until O10 is decided. |
| AC-FR-59.4 | US-53 | Given a new chatbot conversation, when its first question fails (timeout or invalid output), then the count is unchanged and the reservation is released; when the next question succeeds, then the count increased by exactly one, and a further successful question in the same conversation adds none. |
| AC-FR-59.5 | US-53 | Given an exhausted ordinary allowance, when a new chatbot conversation is started, then no AI run starts, no count changes and the remaining options are shown; an already counted conversation is not asserted until O10 is decided. |
| AC-FR-60.1 | US-53 | Given exhausted allowance, when extra adaptation is offered, then current cost appears and eligibility is checked. |
| AC-FR-60.2 | US-53 | Given each confirmation/balance/switch combination, when requested, then only permitted confirmed run starts and reserves cost. |
| AC-FR-60.3 | US-53 | Given a successful confirmed paid run, when completed or its completion is replayed, then the reserved cost is charged exactly once and the new balance is shown. |
| AC-FR-60.4 | US-53 | Given declined and insufficient-funds variants, when attempted, then nothing is spent, insufficient funds shows cost and balance and no run starts. |
| AC-FR-60.6 | US-53 | Given a failed or disabled run after a reservation, when the outcome is reconciled, then the reservation is released and no charge is recorded, including repeated failure handling. |
| AC-FR-60.5 | US-53 | Given ordinary allowance available, when adaptation succeeds, then ordinary allowance is used and credits unchanged. |

## Notifications

| Case | Source story | Given / When / Then |
|---|---|---|
| AC-FR-61.1 | US-47 | Given each listed enabled event and its intended recipient (announcements only if scheduled; deletion follows AC-FR-61.4), when emitted and replayed, then exactly one applicable notice exists per event/recipient; no duplicate appears. |
| AC-FR-61.2 | US-47 | Given deadlines inside, at and outside the window, when scheduling repeats, then only qualifying deadline notices are created once. |
| AC-FR-61.3 | US-47 | Given a delivery failure, when recovery runs, then event is retained and bounded retries occur without duplicate delivery. |
| AC-FR-61.4 | US-47 | Given confirmed deletion, when the deletion sequence is exercised, then the applicable confirmation occurs before erasure and no deleted personal data is retained for delivery. |
| AC-FR-61.5 | US-47 | Given a known unread count, when a new enabled event creates a notice then is replayed, then the count rises by one only for the intended recipient. |
| AC-FR-62.1 | SC-FR-62 | Given multiple notifications, when inbox opens, then own notifications are ordered newest first and object links are provided. |
| AC-FR-62.2 | SC-FR-62 | Given an unread item and known recipient count, when opened or marked read in separate fixtures, then read state and count persist after reload; a repeated mark does not decrement again. |
| AC-FR-63 | US-48 | Given a disabled type and enabled other type, when corresponding events occur, then only enabled type is delivered. |
| AC-FR-64.1 | US-49 | Given scheduled e-mail notifications, saved enabled and disabled preferences and a test mail recipient, when events occur, then only enabled e-mail copies are queued, contain correct item references and keep in-app notices. |
| AC-FR-64.2 | US-49 | Given enabled in-app and e-mail delivery and a failing mail service, when the delivery job runs, then the in-app notice stays, bounded retry occurs and recovery delivers the queued message. |
| AC-FR-64.3 | US-49 | Given enabled delivery, a queued item and a working mail service, when delivery runs, then the intended mailbox receives the correct item-referencing e-mail; disabled types produce no e-mail. |

## University catalogue

| Case | Source story | Given / When / Then |
|---|---|---|
| AC-FR-65 | US-55 | Given the independently running seeded dummy university service, when its documented API contract is exercised, then the three record types and expected schema/relationships are available. |
| AC-FR-66.1 | US-54 | Given configured sources and a controlled clock, when the scheduled importer runs and the clock advances, then another scheduled run is due at the configured default 24-hour interval, not hourly; both source kinds are fetched. Exact start-to-start versus completion-to-start scheduling remains a Design detail. |
| AC-FR-66.2 | US-54 | Given valid and invalid extracted records from supported sources, when processed, then the agreed LLM extraction and structured-source paths are exercised, all LLM output is validated, and only schema-valid records are accepted. |
| AC-FR-66.3 | US-54 | Given a valid new record at the source, when imported, then exactly one linked catalogue record is added. |
| AC-FR-66.4 | US-54 | Given imported data, when inspected, then source links and run summary exist. |
| AC-FR-66.5 | US-54 | Given an invalid record replacing a valid one, when imported, then last good data stays and failure reason is recorded. |
| AC-FR-66.6 | US-54 | Given an existing record with changed source content, when imported, then the same record reflects the changes and search returns the updated content. |
| AC-FR-66.7 | US-54 | Given a previously imported record absent from an authoritative complete source snapshot, when imported, then it is archived rather than deleted and no longer appears as active in search. |
| AC-FR-67 | SC-FR-67 | Given identical source data, when imported twice, then record identity/count does not duplicate. |
| AC-FR-68.1 | US-56 | Given a failing source, when imported, then initial attempt plus at most three retries follow configured exponential delays. |
| AC-FR-68.2 | US-56 | Given one failing and one healthy source, when run, then failed source's good records stay, healthy source succeeds and failure is reported. |
| AC-FR-69.1 | SC-FR-69 | Given seeded runs, when Admin opens import status, then accurate counts are shown. |
| AC-FR-69.2 | SC-FR-69 | Given a failed source with known failure reason, last successful update and URL, when selected and later reopened, then all three correct values and failure status are displayed. |
| AC-FR-69.3 | SC-FR-69 | Given healthy stored catalogue records and an injected report-read failure, when Admin opens the status page, then the agreed safe error and log appear; good records and active search results remain unchanged. |
