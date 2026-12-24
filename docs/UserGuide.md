# SynapseITU — User Guide

**The Goats · BLG411E Software Engineering · Fall 2026**  
**WBS-16.6 · Pre-freeze review candidate · 24 December 2026**

Prepared by Ahmet Yusuf Kurukız, UI Manager.

This guide describes how Students, Opportunity Owners and Administrators use SynapseITU, an academic and research opportunity platform. It is based on the interface and configuration in `dev` at [939de88](https://github.com/yalcinfu22/SynapseITU/commit/939de88006d69b26cd6d0a3ec928f1daab1b9081). This is a source-checked pre-freeze review candidate, not a release certification. Before publication, recheck it against the actual `v1.0.0` target and verify the navigation and configuration of all three roles. Conditional controls depend on the installation.

## 1. Getting started

### Open the application and choose a language

Open the address supplied by your deployment administrator. For local development the default frontend address is `http://localhost:3000`. With the opt-in [Compose sign-in demo](auth-demo.md), open `http://localhost` without a port. See the [README setup instructions](../README.md) and [local AI Compose settings](compose-ai-demo.md). On a fresh local demo, the auth setup can also start the notification worker and enable moderation and notification delivery; these are not enabled by default in base Compose. Follow the configuration appropriate to your deployment, not the historical demo run guide's older snapshot. The guide uses English button labels; the shared language selector switches the interface between English (EN) and Turkish (TR). Use the menu on narrow screens and the keyboard-accessible **Skip to main content** link to reach the page content.

| English navigation | Turkish navigation | Page |
| --- | --- | --- |
| Home | Ana sayfa | `/` |
| My profile | Profilim | `/profile` |
| Search opportunities | Fırsat ara | `/search` |
| Most fitting for me | Bana en uygunlar | `/most-fitting` |
| My applications | Başvurularım | `/applications` |
| My opportunities | Fırsatlarım | `/owner/opportunities` |
| Interest requests | İlgi istekleri | `/interest-requests` |
| Discussions | Tartışmalar | `/boards` |
| Notifications | Bildirimler | `/inbox` |
| Administration | Yönetim | `/administration` |
| Assistant (verified student) | Asistan | `/chat` |
| Account | Hesabım | `/account` |

The navigation depends on your role and verification state. Public opportunity details and discussions can be read without a verified account; protected actions require the appropriate active account. An administrator account is provisioned through the approved administrative process, not public registration.

### Register, verify and sign in

1. Select **Register**, enter your name and institutional email, choose **Student** or **Opportunity owner**, and set a password of at least ten characters.
2. Check your institutional mailbox for the verification link. For an approved local synthetic demo, the [README](../README.md) explains Mailpit, the development mailbox.
3. Follow the link and sign in. Open **Account** to check your role and verification status.
4. If delivery fails or the link expires, use **Request a new verification email** from your account. If verification remains unavailable, contact an administrator; do not bypass the verification checks.

An unverified account cannot perform protected actions such as applying, publishing and posting. If you forget your password, choose **Forgot password?** on the login page, request recovery by email and follow the single-use recovery link. The current recovery link expires after 30 minutes; the reset revokes previous sessions. Keep verification and recovery links private. Use **Log out** in Account when using a shared device.

## 2. Student guide

### 2.1 Complete your profile

1. Sign in with a verified Student account. The home dashboard summarizes profile progress, available allowance, recent applications and notifications when their services are available.
2. Open **My profile** (`/profile`).
3. Complete and save each section separately: Education, Skills, Languages, Projects, Interests and Preferences. Enter education details accurately; give both grade and grade scale or leave both empty. Use one input box per skill, interest, preferred location or opportunity type. Choose **Add skill**, **Add interest**, **Add location** or **Add opportunity type** to enter another value; use **Remove** to discard an item, then save the section. Blank boxes are not saved. Known skills, interests and fields of study may be suggested as you type; select a suggestion or enter your own accurate value. Suggestions are optional and the fields still work if no suggestions are available.
4. In **Languages**, select **Add language**, choose a language by name and select your actual CEFR level (A1 beginner to C2 mastery). List each language only once and save the section. Saved languages and CEFR levels are used by the eligibility checks for search and applications. For example, English C1 meets a minimum of English B2; a lower level or a different language does not. An empty language list can produce a **Cannot check** result, with a link to complete your profile. Languages do not contribute to profile completeness.
5. In Preferences, optionally select **Preferred working time**; matching search results are marked rather than filtered out.
6. Review **Profile completeness**. An account qualifies for the initial reward when at least four of the five counted sections are complete, including education and skills. The initial reward is ten credits once, subject to administrator settings; repeat saves are not another reward.
7. Correct any highlighted fields and save again. Saving one section preserves the other sections' saved information and unsaved edits.

### 2.2 Upload and manage a private CV (conditional)

The private profile/CV runtime and CV Summary generation are opt-in. Use synthetic files until your team has approved the actual processing recipients and consent policy.

1. In **My profile**, find **Private CV** and read **CV processing consent**, including the policy version and external recipients, if any.
2. If you accept the policy, select a readable, non-empty PDF with extractable text (not password-protected), no larger than 10 MB and within the 20-page limit. Select **Upload CV**. Do not upload a file if you decline consent.
3. Read the summary status. Use **Refresh CV information** to update it; generation may occur in the background.
4. When the summary is ready, review the extracted skills and interests. When the local model can produce them, **Summary of your CV** and **Interests that your CV shows** may also appear, marked **AI-generated**. The paragraph and up to four inferred interests are suggestions, not verified qualifications; check them against your original CV. Either of these additional fields may be absent, and a ready summary may legitimately contain empty lists. If the interface reports unsupported evidence, use a truthful CV with clearly attributed skills and interests; if retries are exhausted, replace the CV later or contact support. Do not repeatedly upload the same file to force an AI result.
5. Use **Replace CV** to update it or **Delete CV** and confirm to make it unavailable. A successful replacement retires the previous document and summary; a failed replacement preserves the current one. Private-file cleanup can complete asynchronously. Deleting a CV is not the same as deleting an account.
6. If the installation changes the processing consent revision (the local AI demo now uses `local-demo-v2`), your old CV summary is unavailable for the new processing until you read and accept the updated policy and upload the CV again. The previous PDF remains private until replaced or deleted; do not assume that seeing it means the summary is available. The enhanced summary is intended for the approved local model, not a hosted or unknown AI recipient.

### 2.3 Find opportunities

**Filtered search:** Open **Search opportunities** and enter keywords, institution or eligibility filters. Under **More filters**, choose a working time (a flexible opportunity also matches full-time and part-time), where the work happens, the institution type, a city or a topic; an opportunity whose owner did not give that detail is not shown for that filter. Each result shows its details and topics. If you set **Preferred working time** in your profile preferences, results that fit it are marked; the preference filters nothing. Read the requirement and eligibility explanations: Eligible, Not eligible or Cannot check. Where data is missing, select **Complete your profile** when shown, save the missing information and run the search again; the result is not a guarantee of selection. Open a result for its description, deadline and requirements. Use **Not interested** to hide a result, **Show hidden** to find hidden items and **Show again** to restore one.

**Most fitting for me:** A verified student with a ready CV summary can open this page to rank eligible, open opportunities, subject to the AI feature and monthly allowance. Opening the page can start a run; a reload or return may reuse the existing result. Use **Run again** only when you intend another ranking request. Read the reasons and missing plus qualifications. With an approved local recipient, ranking may also use the AI-generated paragraph and inferred interests; other recipients and candidate ranking receive only the validated skills and interests. The additional fields can be incomplete or inaccurate. If the AI fails, a simpler similarity or full-text ranking may be displayed. A fallback or failed run does not consume a successful-ranking allowance; review the displayed mode and remaining runs. Ranking is advisory, not an application or acceptance decision.

**Discovery (conditional):** If **Also interesting** is visible on the Most Fitting page, choose **Search with CV summary** or **Discover by interests**. Read the match mode: semantic matching compares meaning; keyword matching is the fallback when embeddings are unavailable or the four-second shared embedding budget expires. A first search after the local model has been unloaded can fall back even when later searches use semantic matching. Review the publication status and source links. A fallback result does not establish that semantic search completed. The results may include closed or ineligible opportunities; they are not eligibility verdicts. When off, the section is hidden; when temporarily unavailable, the main search remains usable. An enabled Discovery service needs its own approved runtime and routing.

### 2.4 Adapt your CV to an opportunity (conditional)

Use the **Adapt my CV** panel on a published opportunity's detail page, if the runtime is available and your current private CV and consent are valid.

1. Choose **Check availability**. The preflight tells you whether a monthly run is available or an extra run needs credits.
2. Choose **Generate adaptation** for an included run. If you have exhausted your allowance, review both the quoted cost and available balance, then confirm the exact cost only if you want a paid run. If the balance is insufficient, no paid confirmation is offered.
3. Read every requirement assessment (Met, Partly met or Missing) and its explanation. Review each proposed change against your own truthful experience.
4. **Accept** or **Reject** individual suggestions. Review the saved decisions before selecting **Download CV**. The current implementation exports accepted changes as `adapted-cv.html`; where all changes are rejected, it offers the unchanged `original-cv.pdf`. The final export-format agreement is still pending. The original CV is never edited in place.
5. If a run has an uncertain outcome, use **Retry the same request** instead of starting a second purchase. If a decision was not confirmed, reload the adaptation first. Failed runs are not intended to charge credits; check the refreshed balance, and report any unexpected charge.

CV Adaptor generation remains disabled by default and requires the approved recipient, consent, credit, erasure and acceptance gates before real CV processing.

### 2.5 Apply and track your applications

1. Open an eligible, open opportunity before its deadline and read the must-have requirements.
2. Select **Apply**. The system checks your saved profile and prevents duplicate applications to the same opportunity. Correct missing profile data or incompatible requirements if the application is refused.
3. Open **My applications** to check the saved status and history (Submitted, Under review, Accepted, Rejected or Withdrawn).
4. Before a final decision, select **Withdraw** only if you really want to cancel. Withdrawal is final for that application; you cannot send it again for the same opportunity.

Use **Send an interest request** on an available opportunity to contact its owner, with an optional message. In **Interest requests**, you can see sent and received requests, accept or decline an incoming pending request, or withdraw your own pending request. Each request shows the other person's name when available. Once a request is accepted, both of you see each other's e-mail address on the request, so you can continue the conversation directly. An interest request does not substitute for an application.

## 3. Opportunity Owner guide

Sign in as a verified Opportunity Owner. Use **My opportunities** (`/owner/opportunities`) to create and manage your own opportunities.

### 3.1 Create, publish and maintain an opportunity

1. Select **New opportunity**, enter a title, description, available institution and future application deadline.
   Under **Details**, you can also give the work time (full-time, part-time or flexible), where the work happens (on site, remote or hybrid) and its city, the project status, up to ten topics separated by commas, and a contact name, e-mail, phone or web page. All details are optional and are shown to students on the opportunity's public page. A remote opportunity has no city.
2. Add structured requirements using the required skill, language, degree, field of study or grade fields. Give each requirement an importance: **Required** means students who do not meet it cannot apply; **Preferred** and **Optional** are pluses that do not block applying, and Preferred is shown to students as preferred. Choose a language requirement by its name and set the minimum CEFR level (for example English, B2). Known skills and fields of study may be suggested as you type; other accurate entries are allowed. Use clear, accurate data and review the deadline.
3. Select **Save as draft** to keep it private or **Publish** to make it visible. Publishing also creates the associated Questions & Discussions board.
4. Open **Manage** from your opportunity list. Review saved requirements, edit allowed fields, and use **View public page** to inspect the student-facing page after publication.
5. Use **Close** to stop accepting applications; **Reopen** is available only with a future deadline. Confirm **Archive** only for an opportunity you no longer intend to modify or reopen.
6. Under **Your institution** on **My opportunities**, describe the institution that verified your institutional e-mail: its type (university, hospital, private company, state institution, research center, non-profit organisation or other), city, website and a short description. Students read it under **About …** on every opportunity of that institution. Only verified owners of that institution and administrators can change it; its name comes from the verification allow-list. An administrator edits any institution under **Administration → Institutions**.

### 3.2 Review applicants

1. Open **Manage** for one of your published opportunities and find **Applicants**.
2. Review the application history. A pending application may be moved to **Under review**, **Accept** or **Reject** as allowed by its status.
3. Confirm a final acceptance or rejection only after reviewing the applicant. Do not treat AI matching as an automatic hiring or academic decision. Each applicant is shown by name. Accepted students become members: the **Members** section of the manage page and of the public page lists them by name for you and for the members, while other visitors see only how many students work in the opportunity. If the applicant's name is unavailable, the applicant list can fall back to a short reference. Member names are not contact details.
4. Use the applicant's interest-request action, when available, to contact them; review responses separately on **Interest requests**.

**AI ranking of the candidates (conditional):** On the manage page for a non-draft opportunity, find this panel below **Applicants** and choose **Rank the candidates**. The service ranks up to 20 open applications (Submitted or Under review) with an available current CV summary. It uses the validated skills and interests only, not the AI-generated paragraph, inferred interests or original PDF. Read each **Fit score** out of 100, **Evidence in the CV summary** and any requirements without evidence. Missing CV evidence does not establish that a candidate lacks the skill. Applications without an available summary, beyond the limit, or affected by AI failure are shown without a rank. When there is no ranking, open applications may be shown in arrival order. Use **Rank again** if needed; the local model can take time. If the administrator feature switch is off or the local model is not configured, continue with the manual applicant list. The ranking is advisory and never changes application status. Only the verified opportunity owner can request it.

## 4. Administrator guide

Use an approved, active Administrator account and select **Administration** (`/administration`). Only authorized administrators can access the following pages. Review the selected record before confirming any write. Changes can affect other users, available AI functions and credit balances.

| Page | Task |
| --- | --- |
| Users (`/administration/users`) | Search by name/email or filter role, verification and suspension. Review a selected user's role, and confirm permitted changes, suspension or reactivation. Suspension revokes existing sessions; reactivation does not restore them. Administrator grants require approved provisioning, not self-promotion. |
| Manual verification (`/administration/verification`) | When an exhausted email-delivery request appears, independently confirm institutional identity before approving. Deny without granting verification when evidence is insufficient. Both decisions are audited. Follow the approved proof and retention procedures. |
| Moderation (`/administration/moderation`, conditional) | Filter reports by status and target, review the reason, post and previous outcomes. Confirm one applicable action: hide/remove a post, warn/suspend an account or dismiss the report. Closed reports are read-only. |
| AI and credit settings (`/administration/settings`) | Review current limits, reward amounts, extra CV Adaptor cost and feature switches. Enter whole numbers within displayed ranges or select enabled/disabled; save allowed changes for new requests. A switch alone does not authorize or configure an AI runtime. |
| Institutions (`/administration/institutions`) | Select an institution and review its type, city, website and description. Save permitted changes; its name remains managed by the verification allow-list. |
| AI usage (`/administration/ai-usage`) | Select **Refresh usage** to review recorded calls, failures and tokens by feature. The report covers the backend's recorded AI usage and does not establish the usage of independent processes such as Discovery. |
| Audit history (`/administration/audit`) | Inspect time, action and target references using the available filters and detail view. Audit records are read-only. |
| University data imports (`/administration/university-import`) | Review recent import runs, last successful updates, source outcomes and failure reasons. The page monitors imports; schedule/configure recovery using the approved operator procedure, not by modifying data here. |

If an administrative update is uncertain, reload the current record and verify its state before submitting again. Do not enable privacy-sensitive processing or opt-in integrations before the agreed deployment and owner approvals.

## 5. Common features

- **Discussions:** Open the general, institution or published opportunity board, switch between Questions and Discussions, and read a thread. Verified users can ask questions, start discussions and reply. Vote on another user's post, report inappropriate content with a reason, or select a best answer if you asked the question. The best-answer choice is final.
- **Search past answers:** Enter a question in the board's search box. Follow the returned post links; when there is no result, consider asking it on the board. When semantic knowledge search is disabled or embeddings are unavailable, linked word-matching results may still be available.
- **Question boost (when available):** The asker can review the balance/held credits and minimum boost, enter a whole-credit amount and confirm the reservation. Review the confirmation before closing a boosted question; the eligible answer with the most upvotes is paid, or the amount refunded if no eligible answer exists.
- **Notifications:** Open the notification indicator or inbox, read items and select **Mark as read**. Use **Notification preferences** to choose, for each category, whether it appears in the inbox and whether a copy is also sent to your e-mail address (when e-mail delivery is configured). Students are notified when their application is sent and when its status changes; owners when someone applies or withdraws; authors when someone replies to their question or discussion. Deadline reminders and boost payouts depend on their separately configured activation; do not rely on notifications alone to meet a deadline.
- **Assistant (conditional):** Verified students can open **Assistant** from the menu. When the runtime and administrator feature switch are enabled, enter a question about platform records, choose **Send**, read linked **Sources** and use **New conversation** to start over. If the answer fails, lacks sources or cannot find a detail, check the original opportunity or university record through filtered search. Do not treat an ungrounded answer as confirmation. The assistant is not an external web search or decision maker. Local-model availability and grounding remain limitations; the last recorded integrated rehearsal had unsuccessful chat requests. Use normal opportunity and university search when the Assistant is unavailable.
- **Account data export:** In **Account**, under **Export my data**, enter your current password and select **Start the export**. The archive is prepared in the background. Return to Account or wait for its status to refresh; a ready notification is sent when delivery is configured. When the page says the file is ready, select **Download the zip file** before the displayed expiry (24 hours after preparation finishes). One new export can be started in 24 hours, even if the previous job failed. Keep the archive private and read its bilingual `README.txt` to see which areas are included. It contains saved profile languages and CEFR levels; a verified student's current private CV is included as `cv.pdf` and the ready summary under the current consent revision as `cv_summary.json`. If present, the enhanced summary fields (`highlights` and `inferred_interests`) are identified as AI-generated in the archive README. Export does not generate a new summary or renew consent; an older-consent PDF can still be exported but its old summary is excluded. A student's hidden opportunities, if any, appear as `hidden_opportunities.json` and `.csv` with title, institution and hide time; a closed opportunity remains, a deleted one does not. If an included CV cannot be read, the worker may retry and fail the entire job rather than supply a partial archive. Credits/AI allowance, notifications/preferences, AI runs and chatbot conversations remain listed as not exported yet. See [data export documentation](data-export.md).
- **Account:** Check your identity, follow verification guidance, switch account or sign out. Account deletion is not exposed in the current account view; full account erasure remains a team acceptance gate. Ask the authorized administrator about the agreed account-removal procedure; do not assume logout or CV deletion erases the account.

## 6. Troubleshooting and availability

| What you see | What to do |
| --- | --- |
| Sign-in or verification required | Sign in with the intended role, check Account and request a new verification link if needed. |
| Not eligible / cannot check | Read unmet must-have requirements and update accurate missing profile fields. Do not enter false qualifications. |
| CV pending / unavailable / outdated consent | Refresh CV information; read the reported status. Check whether the deployment enables the summary service. If consent is outdated, review the new policy and replace the CV only if you accept it. |
| Candidate ranking unavailable / unranked applications | Check the feature configuration and use the manual applicant list. Do not infer rejection from an absent score or missing evidence. |
| No results | Broaden permitted filters, check the hidden list or update your actual interests. Use normal filtered search if AI is unavailable. |
| Limit reached / insufficient credits | Check the allowance and quoted cost. Do not submit repeated paid requests. |
| Service unavailable / hidden feature | Respect disabled controls; contact the deployment administrator. Do not attempt to bypass runtime or authorization checks. |
| Account data export preparing / expired | Check the state on Account. Download a ready archive before its displayed expiry; if the job failed or expired, wait until the displayed next-export time before starting another. |
| Account changed / uncertain save | Reopen the page with the intended account and reload the authoritative result before retrying. |

**Release boundaries:** Private profiles, CV Summary, CV Adaptor and Discovery have opt-in runtime configuration. Discovery also requires its independent service boundary, the frontend Discovery flag, the approved local recipient and the administrator feature switch. The chatbot requires its runtime (`SYNAPSEITU_CHATBOT_ENABLED=1`) and AI feature switch; candidate ranking requires its own administrator switch and the approved local model. The opt-in [AI Compose overlay](compose-ai-demo.md) configures local AI features including chatbot and candidate ranking; the administrator must still enable the intended feature switches because unset switches are off. Use the documented trusted local Ollama addresses, without hosted overrides, API keys or proxying model traffic, and keep the private CV volume and database together. The demo CV consent revision is `local-demo-v2`; each deployment must use an updated revision for the expanded processing terms. Use only synthetic accounts and CVs for the demo. Do not reuse demo credentials or activation choices in production. Background export (#284), suggestions (#263), applicant/member visibility (#272), stored-language eligibility (#287), hidden-opportunity export (#264), candidate ranking (#235), extended CV summaries (#247) and the local AI configuration update (#288) are integrated at the source reference above. Self-service account erasure (#179) is not available at this reference; recheck if its scope changes. This guide does not establish final live/synthetic acceptance or actual AI recipient, retention and erasure approvals. Do not enter another person's data in a CV, chat, post or interest request.

For setup and operator-specific configuration, see the [README](../README.md), [profile management](profile-management.md), [CV Adaptor core](cv-adaptor-core.md), [Discovery frontend](discovery-frontend.md), [AI allowance](ai-allowance.md) and [university data imports](university-program-import.md). The system's implementers and deployment owners maintain those technical contracts.
