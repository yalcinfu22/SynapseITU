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
| **Submission date** | 2026-12-20 |
| **Document version** | 1.1 |
| **Repository** | https://github.com/yalcinfu22/SynapseITU |

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 1.0 | 2026-12-09 | The Goats | All | Added | First release (`design-spec-v1.0`). |
| 1.1 | 2026-12-20 | Furkan Yalçın | 2.2, 3.2, 3.3 | Added | Component IDs, the use case coverage matrix with 12 new sequence diagrams, and the DFDs of the Requirements Analysis with their changes. |
| 1.1 | 2026-12-20 | Furkan Yalçın | All | Updated | This short edition in the section order of the course template; eligibility and AI search agree with the code in `dev`. |
| 1.1 | 2026-12-20 | Yavuz Selim Yağlıca | Long version: 4.3, 6.2 | Updated | The status and the endpoints of opportunities, applications, boards and knowledge search are the state of `dev`. |
| 1.1 | 2026-12-20 | Amr Naweel Zuhdi Taweel (AI-assisted) | 2.2, 3.1, 3.2 | Updated, added | Database, credits and university import agree with `dev`; the sequence diagram of UC-24 is new. |
| 1.1 | 2026-12-20 | Ahmed Said Gülşen (AI-assisted) | 3.1 | Added | Class diagram of CMP-15 (AI foundation), from `app/ai` in `dev`. |
| 1.1 | 2026-12-20 | Ahmet Yusuf Kurukız (AI-assisted) | 3.2.9, 3.2.22 | Updated | Discovery visibility and profile reward conditions. |

## 1. Introduction

This document tells how SynapseITU is built: the parts of the system, what each part does, and the rules between the parts. It is for the team and the TA. The requirements are in the Requirements Specification and the Requirements Analysis; this document refers to their IDs (FR, NFR, UC) and does not repeat them. A part is built only when its code is in `dev`.

This document is the short edition of the design, in the section order of the course template. The long version (v1.1, with all sections) is kept in [commit bc52bac of PR #53](https://github.com/yalcinfu22/SynapseITU/blob/bc52bacc0699e728e20764ff86f05ce25b377f8e/docs/DesignSpec.md).

## 2. System Architecture

### 2.1 System Architecture Diagram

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

- **Internal components:** one FastAPI backend with one package for each module, one Next.js frontend, and one PostgreSQL database with pgvector and full-text search. The discovery service has its own API. The data agent is a scheduled background job.
- **External components:** the LLM provider, the Embedding provider, the E-mail service and the University sources (the dummy university API and public pages). The tracing service is planned; a dashed line is a planned part.

**System architecture notes:** Students and Opportunity Owners are read-only until their institutional e-mail is verified. The AI search keeps working when the discovery service is off (FR-42).

**Architectural decisions and constraints:** Each service holds the rules of its part and reads and writes only through its repository; services do not import FastAPI (ADR-0003). The LLM and embedding models are those of ADR-0001 and ADR-0002. E-mail addresses and phone numbers are removed from each text before it goes to a provider (NFR-07).

### 2.2 Component (Package) Diagram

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

**Module dependencies.**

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

**Component and service responsibilities.** Each sub-system is one component.

| Component ID | Component | Responsibility | Code |
|---|---|---|---|
| CMP-01 | Access and verification | Accounts, log-in, roles, institutional e-mail | `app/auth`, `app/mailer.py` |
| CMP-02 | Administration | Users, reports, AI switches and limits, audit log | `app/admin` |
| CMP-03 | Profiles and CV | Profile, CV summary, CV Adaptor | `app/cv_summary` |
| CMP-04 | Opportunities | Opportunities and their requirements | `app/opportunities` |
| CMP-05 | Applications | Applications and interest requests | `app/applications` |
| CMP-06 | Eligibility search | Rules, verdicts, filtered search, eligible pool | `app/eligibility` |
| CMP-07 | AI search | "Most fitting for me" | `app/ai_search` |
| CMP-08 | Discovery service | CV-summary search and interest-based discovery | separate service |
| CMP-09 | Candidate ranking | Ranking of applicants for owners | `app/candidate_ranking` |
| CMP-10 | Boards and knowledge search | Questions & Discussions, AI search over answers | `app/boards`, `app/knowledge_search` |
| CMP-11 | Chatbot | Conversation flow, chat API and page; tools over platform data | `app/chatbot_tools`, `app/chatbot` |
| CMP-12 | Credits | Credit ledger and monthly AI limit | `app/credits` |
| CMP-13 | Notifications | In-app notifications | `app/notifications` |
| CMP-14 | University data | Dummy university service and data agent | `app/dummy_university`, `app/university_import` |
| CMP-15 | AI foundation | LLM gateway, embedding client, usage records | `app/ai` |
| CMP-16 | Database | Schema design and migrations | `docs/database-design/`, `backend/migrations/` |
| CMP-17 | UI shell | Layout, design system, TR and EN texts | `frontend/` |
| CMP-18 | CI/CD | Lint and tests in CI, branch protection, deployment workflow | `.github/workflows/` |
| CMP-19 | Deployment | Staging, production, backups | Docker, Compose |
| CMP-20 | Evaluation harness | Matching baselines and metrics | `backend/evaluation/` |

## 3. Low Level Design

### 3.1 Class Diagrams

**CMP-01 and CMP-02: access and administration.** Authentication, institutional verification and administration. `CurrentUser` is the request principal.

```mermaid
classDiagram
    class CurrentUser {
        UUID id
        Role role
        bool verified
        bool suspended
    }
    class User {
        UUID id
        string email
        string password_hash
        Role role
        datetime verified_at
        datetime suspended_at
    }
    class AuthSession {
        UUID id
        UUID user_id
        UUID access_jti
        datetime expires_at
        datetime revoked_at
    }
    class AuthToken {
        string digest
        UUID user_id
        string purpose
        datetime expires_at
        datetime consumed_at
        datetime revoked_at
        UUID refresh_family_id
    }
    class Report {
        <<proposed>>
        UUID id
        string reason
        string status
        datetime created_at
        datetime resolved_at
    }
    class AdminAuditEvent {
        UUID id
        string action
        datetime occurred_at
    }
    class AppSetting {
        string key
        json value
        datetime updated_at
    }
    class AuthService
    class AdminService
    class VerificationService
    User "1" --> "0..*" AuthSession : sessions
    User "1" --> "0..*" AuthToken : credentials
    AuthSession "0..1" --> "0..*" AuthToken : refresh family
    AuthService --> User
    AuthService --> CurrentUser : resolves
    AdminService --> User : authorized changes
    AdminService --> VerificationService : manual decision
    AdminService --> Report : reviews and resolves
    AdminService --> AdminAuditEvent : records completed actions
    AdminService --> AppSetting : validates and updates
```

**CMP-03 and CMP-08: profiles, CV and discovery.** These modules manage student profiles and private CV documents, generate validated skills and interests from a CV, suggest grounded CV improvements for a selected opportunity, and discover opportunities using CV summaries and interests.

```mermaid
classDiagram
    class ProfileService {
        +get_profile(student_id)
        +update_profile(student_id, changes)
        +completeness(profile)
    }

    class ProfileRepository {
        <<interface>>
        +get(student_id)
        +save(profile)
    }

    class CvDocumentService {
        +upload(student_id, file, consent)
        +replace(student_id, file, consent)
        +delete(student_id)
    }

    class PrivateCvStorage {
        <<interface>>
        +store(file)
        +read(storage_key)
        +delete(storage_key)
    }

    class PdfTextExtractor {
        +extract(file) str
    }

    class CvSummaryService {
        +generate(cv_text) CvSummaryResult
    }

    class CvSummary {
        +list~str~ skills
        +list~str~ interests
    }

    class CvSummaryResult {
        +str status
        +CvSummary summary
    }

    class CvSummaryRepository {
        <<interface>>
        +get_current(student_id)
        +save_if_current(document_id, result)
    }

    class CvSummaryJob {
        +run(document_id)
    }

    class CvSummaries {
        <<interface>>
        +text(student_id)
    }

    class CvAdaptorService {
        +adapt(student_id, opportunity_id, key)
        +decide(suggestion_id, decision)
        +export(adaptation_id)
    }

    class DiscoveryService {
        +search_summary(student_id)
        +discover_interests(student_id)
    }

    class LLMGateway
    class EmbeddingClient
    class FeatureSwitch
    class Allowance
    class CreditService

    ProfileService --> ProfileRepository
    ProfileService --> CreditService
    CvDocumentService --> PrivateCvStorage
    CvDocumentService --> PdfTextExtractor
    CvDocumentService --> CvSummaryJob
    CvSummaryJob --> CvSummaryService
    CvSummaryJob --> CvSummaryRepository
    CvSummaryJob --> FeatureSwitch
    CvSummaryService --> LLMGateway
    CvSummaryService --> CvSummaryResult
    CvSummaryResult o-- CvSummary
    CvSummaries --> CvSummaryRepository
    CvAdaptorService --> LLMGateway
    CvAdaptorService --> Allowance
    CvAdaptorService --> FeatureSwitch
    DiscoveryService --> EmbeddingClient
    DiscoveryService --> CvSummaries
    DiscoveryService --> FeatureSwitch
```

**CMP-04, CMP-05 and CMP-10: opportunities, applications and boards.** Owners publish opportunities with structured requirements. Students apply, and verified users post, vote, accept answers and report posts.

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

**CMP-06, CMP-07 and the tools of CMP-11: eligibility and AI search.** The eligibility part compares a student's profile with the structured requirements of each open opportunity and gives one verdict. The AI search ranks the eligible pool by the fit with the student's CV summary.

```mermaid
classDiagram
    direction LR
    class EligibilityService {
        search(student_id, query, filters, eligible_only, include_hidden) SearchResult
        eligible_pool(student_id) Evaluation[]
        hidden_eligible_count(student_id) int
        hide(student_id, opportunity_id)
        show(student_id, opportunity_id)
        hidden_list(student_id) HiddenItem[]
    }
    class Store {
        <<port>>
        open_opportunities()
        opportunity(opportunity_id)
        profile(student_id)
    }
    class HiddenOpportunities {
        <<port>>
        marks(student_id)
        hide(student_id, opportunity_id)
        show(student_id, opportunity_id)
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
        run(student_id, key, language) Result
    }
    class Ranker {
        rank(summary, pool, language) Ranking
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
    EligibilityService --> HiddenOpportunities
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

**CMP-09 and CMP-11: candidate ranking and chatbot.** The chatbot answers a student's question, and the LLM reads platform data only through the tools. Candidate ranking orders the applicants of one opportunity for its owner.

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

**CMP-14: university data agent.** The agent keeps programmes, labs and positions current and preserves provenance.

```mermaid
classDiagram
    class Catalogue
    class UniversityRecord
    class CatalogueResult
    class ImportStatusReader
    Catalogue o-- UniversityRecord : validated snapshot
    Catalogue ..> CatalogueResult : sync_catalogue result
    ImportStatusReader ..> ImportRunSummary : reads report
    ImportRunDetail --|> ImportRunSummary
    ImportRunDetail o-- ImportSourceResult
```

**CMP-12: credits and AI allowance.** AI features share a monthly allowance (FR-59). The credit ledger records rewards, boosts and confirmed paid CV Adaptor runs.

```mermaid
classDiagram
    class Allowance {
        reserve(student_id, feature, key)
        settle(reservation)
        release(reservation)
        options(student_id)
    }
    InMemoryAllowance ..|> Allowance
    PostgresAllowance ..|> Allowance
    AISearchService ..> Allowance
    ChatService ..> Allowance : proposed runtime #217
    CVRunCredits --> PostgresCredits : reserve and finish
    QuestionBoosts --> PostgresCredits : boost and settle
    BoardCreditEvents --> PostgresCredits : source transaction
    ProfileCreditReward --> PostgresCredits : completion reward
    PostgresRunStore --> CVRunCredits : transaction
    PostgresCredits ..> CreditSettings : configured policy
```

**CMP-13: notifications.** The notification service delivers in-app events, manages recipient preferences and provides authenticated inbox access. The repository handles persistent storage and duplicate prevention.

```mermaid
classDiagram
    class NotificationService {
        +deliver(event)
        +list_inbox(actor, limit, after)
        +unread_count(actor)
        +mark_read(actor, notification_id)
        +open_notification(actor, notification_id)
        +get_preferences(actor)
        +set_preference(actor, category, enabled)
    }

    class NotificationRepository {
        +deliver_once(delivery, default_enabled)
        +list_inbox(recipient, limit, after)
        +count_unread(recipient)
        +mark_read(recipient, notification_id, at)
        +read_preferences(recipient)
        +save_preference(recipient, category, enabled)
    }

    NotificationService --> NotificationRepository
    NotificationRepository <|.. PostgresNotifications
    NotificationService ..> NotificationEvent
    NotificationService ..> CurrentUser
    NotificationRepository ..> Notification
    NotificationRepository ..> NotificationPreference
```

**CMP-15: AI foundation.** Every LLM and embedding call of the features goes through this component; no feature calls a model provider directly. The gateway validates each answer against a JSON schema, retries with the validation error, enforces a timeout and records the tokens of each call. The model and the provider change through configuration only, and unit tests use the fake backends.

```mermaid
classDiagram
    direction LR
    class LLMGateway {
        timeout_s
        max_retries
        call(prompt, schema, feature) LLMResult
        call_with_tools(messages, tools, schema, feature) ToolStep
    }
    class EmbeddingClient {
        dimensions
        timeout_s
        embed(texts, kind, feature) vectors
    }
    class ChatBackend {
        <<port>>
        complete(messages, schema) ChatReply
        complete_with_tools(messages, tools, schema) ChatReply
    }
    class EmbeddingBackend {
        <<port>>
        embed(texts) EmbeddingBatch
    }
    class AISettings {
        llm_base_url, llm_model
        embedding_base_url, embedding_model
        timeouts, retries
        from_env()
    }
    class Usage {
        feature, kind, model
        prompt_tokens, completion_tokens
        attempts, seconds, ok
    }
    class ToolSpec {
        <<port>>
        name, description, input_schema
    }

    LLMGateway --> ChatBackend
    EmbeddingClient --> EmbeddingBackend
    ChatBackend <|.. OpenAICompatibleChatBackend
    ChatBackend <|.. FakeLLM
    EmbeddingBackend <|.. OpenAICompatibleEmbeddingBackend
    EmbeddingBackend <|.. FakeEmbedder
    OpenAICompatibleChatBackend ..> AISettings
    OpenAICompatibleEmbeddingBackend ..> AISettings
    LLMGateway ..> Usage : one record per call
    EmbeddingClient ..> Usage : one record per call
    LLMGateway ..> ToolSpec : tool definitions
```

CMP-20 has no class diagram yet. CMP-16 to CMP-19 are not components of classes.

### 3.2 Sequence or Collaboration Diagrams

#### 3.2.1 Use Case Design Coverage Matrix

| Use case ID | Use case name | Related functional requirement ID(s) | Participating component ID(s) | Diagram reference |
|---|---|---|---|---|
| UC-01 | Register and Verify E-mail | FR-01 to FR-04, FR-70 | CMP-01 | 3.2.2 |
| UC-02 | Log In, Log Out and Reset Password | FR-05 to FR-07 | CMP-01 | 3.2.3 |
| UC-03 | Upload CV and Generate CV Summary | FR-19, FR-21, FR-71 | CMP-03, CMP-15 | 3.2.4 |
| UC-04 | Adapt CV to an Opportunity | FR-22 to FR-24 | CMP-03, CMP-04, CMP-12, CMP-15 | 3.2.5 |
| UC-05 | Create and Publish an Opportunity | FR-25 to FR-27 | CMP-04, CMP-10 | 3.2.6 |
| UC-06 | Search Eligible Opportunities | FR-35 to FR-37 | CMP-06 | 3.2.7 |
| UC-07 | Find the Most Fitting Opportunities | FR-37 to FR-39, FR-42 | CMP-07, CMP-06, CMP-03, CMP-12, CMP-15 | 3.2.8 |
| UC-08 | Discover Opportunities by Interest | FR-40 to FR-42 | CMP-08, CMP-15 | 3.2.9 |
| UC-09 | Apply to an Opportunity and Track Status | FR-30 to FR-32 | CMP-05, CMP-04, CMP-06 | 3.2.10 |
| UC-10 | Send and Answer Interest Requests | FR-33 | CMP-05 | 3.2.11 |
| UC-11 | Rank Candidates with AI | FR-43 | CMP-09, CMP-05, CMP-03, CMP-15 | 3.2.12 |
| UC-12 | Ask, Answer and Vote on a Board | FR-46 to FR-50 | CMP-10 | 3.2.13 |
| UC-13 | Report and Moderate a Post | FR-11, FR-12, FR-51 | CMP-10, CMP-02 | 3.2.14 |
| UC-14 | Search Past Answers | FR-52 | CMP-10, CMP-15 | 3.2.15 |
| UC-15 | Chat with the University Chatbot | FR-53, FR-54 | CMP-11, CMP-12, CMP-15 | 3.2.16 |
| UC-16 | Boost a Question and Award Credits | FR-56 to FR-58, FR-72 | CMP-12, CMP-10 | 3.2.17 |
| UC-17 | Receive In-App Notifications | FR-61 to FR-63 | CMP-13 | 3.2.18 |
| UC-18 | Update University Data | FR-65 to FR-68 | CMP-14, CMP-15 | 3.2.19 |
| UC-19 | Configure AI Limit and Feature Switches | FR-12, FR-14, FR-15 | CMP-02 | 3.2.20 |
| UC-20 | Delete Account | FR-09, FR-61 | CMP-01, CMP-03 | 3.2.21 (Proposed) |
| UC-21 | Manage Student Profile and Completeness | FR-17, FR-18 | CMP-03, CMP-12 | 3.2.22 |
| UC-22 | Manage Users and Account Status | FR-10, FR-12 | CMP-02, CMP-01 | 3.2.23 |
| UC-23 | Review Administrative Audit Log | FR-13 | CMP-02 | 3.2.24 |
| UC-24 | Redeem Credits for an Extra CV Adaptor Run | FR-24, FR-59, FR-60 | CMP-12, CMP-03, CMP-15 | 3.2.25 |
| UC-25 | Review University Data Synchronization Failures | FR-69 | CMP-02, CMP-14 | 3.2.26 |

All 25 use cases have a sequence diagram, including the proposed account deletion design.

#### 3.2.2 UC-01 — Register and Verify E-mail

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor V as Visitor
    participant PG as Pages
    participant API as Auth API
    participant RS as RegistrationService
    participant VS as VerificationService
    participant M as E-mail service
    V->>PG: name, e-mail, password, role
    PG->>API: POST /auth/registrations
    API->>RS: register(name, email, password, role)
    alt e-mail is taken
        RS-->>API: 409 registration_conflict
    else new account
        RS->>RS: create_pending_<br/>registration(account, delivery)
        API-->>PG: 201
    end
    VS->>VS: deliver_due() takes the waiting jobs
    VS->>M: send(email, link)
    V->>PG: opens the link
    PG->>VS: POST /auth/verify with the token
    VS-->>PG: verified, or 400 token_expired, or 403 domain_not_allowed
```

`RegistrationService.register` writes the account and one delivery job in one transaction. A background job sends the link, and the verify route needs no log-in. An e-mail that is taken gives 409; an expired link gives 400; a domain that is not on the allow-list gives 403, and the account stays read-only.

#### 3.2.3 UC-02 — Log In, Log Out and Reset Password

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor U as User
    participant PG as Pages
    participant API as Auth API
    participant AS as AuthService
    participant PR as PasswordRecovery
    U->>PG: e-mail and password
    PG->>API: POST /auth/sessions
    API->>AS: login(email, password)
    alt wrong e-mail or password
        AS-->>API: 401 invalid_credentials
    else account is suspended
        AS-->>API: 403 account_suspended
    else valid
        API-->>PG: access token and refresh credential
    end
    PG->>API: DELETE /auth/sessions/current
    API->>AS: logout(refresh credential)
    PG->>API: POST /auth/password-resets
    API->>PR: request(email)
    PG->>API: POST /auth/password-resets/<br/>complete
    API->>PR: complete(token, password)
```

`AuthService.login` checks the password hash and opens a session; log-out ends it. The answer to a reset request is 202 for each e-mail. A reset token that is wrong, used or expired gives 422 `invalid_reset`.

#### 3.2.4 UC-03 — Upload CV and Generate CV Summary

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor Student
    participant UI as Profile page
    participant CV as CvDocumentService
    participant PDF as PdfTextExtractor
    participant Store as Private storage
    participant DB as Repository
    participant Job as Summary job

    Student->>UI: Open CV upload
    UI-->>Student: Show consent text

    alt Consent declined
        UI-->>Student: No upload
    else Consent accepted
        Student->>UI: Select PDF
        UI->>CV: Upload PDF and consent
        CV->>PDF: Validate and extract text
        alt Invalid file
            CV-->>UI: File validation error
        else Valid file
            CV->>Store: Store privately
            CV->>DB: Save document and pending summary
            CV->>Job: Schedule generation
            CV-->>UI: Document stored, summary pending
        end
    end
```

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 14, "messageMargin": 30}}}%%
sequenceDiagram
    participant Job as Summary job
    participant Switch as FeatureSwitch
    participant CV as CvSummaryService
    participant AI as LLMGateway
    participant DB as Summary repository

    Job->>Switch: is_on(cv_summary)

    alt Feature disabled
        Job->>DB: Keep current summary pending
    else Feature enabled
        Job->>CV: generate(consented CV text)
        CV->>CV: Minimize personal data
        CV->>AI: Extract with CvSummary schema

        opt Retryable failure
            AI->>AI: One immediate retry
        end

        alt Valid output
            AI-->>CV: Validated schema
            CV->>CV: Ground skills and interests
            CV-->>Job: Ready summary
            Job->>DB: Save only if document is current
        else AI failure
            CV-->>Job: Pending
            Job->>DB: Keep pending if document is current
            Job->>Job: Schedule later retry
        end
    end
```

The original PDF is stored privately, and a replacement creates a new CV document identity. An AI failure gives a `pending` result; a valid result gives `ready`.

#### 3.2.5 UC-04 — Adapt CV to an Opportunity

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 22, "messageMargin": 30}}}%%
sequenceDiagram
    actor Student
    participant UI as Opportunity page
    participant A as CvAdaptorService
    participant C as Allowance and credits
    participant O as Opportunities
    participant AI as LLMGateway

    Student->>UI: Adapt my CV
    UI->>A: Start adaptation
    A->>A: Check CV, consent and feature switch
    A->>O: Read opportunity requirements
    A->>C: Reserve monthly run

    alt Monthly reservation available
        C-->>A: Reservation ID
    else Monthly limit reached
        A-->>UI: Extra run cost
        UI-->>Student: Request confirmation

        opt Student confirms paid run
            Student->>UI: Confirm
            UI->>A: Confirm extra run
            A->>C: Reserve credits
            C-->>A: Reservation or insufficient balance
        end
    end

    break No valid reservation
        A-->>UI: No adaptation started
    end

    A->>AI: Assess requirements and suggest changes

    alt Valid grounded output
        AI-->>A: Assessment and suggestions
        A->>A: Persist validated adaptation
        A->>C: Settle reservation once
        A-->>UI: Show assessment and suggestions
        Student->>UI: Accept or reject suggestions
        UI->>A: Save decisions and export
        A-->>Student: Download adapted CV
    else AI or validation failure
        A->>C: Release reservation
        A-->>UI: Error, no run charged
    end
```

The student accepts or rejects each suggestion. Export uses only accepted changes. When all suggestions are rejected, the original CV is offered.

#### 3.2.6 UC-05 — Create and Publish an Opportunity

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor Owner
    participant API as opportunities/api.py
    participant OS as OpportunityService
    participant Repo as OpportunityRepository
    participant BS as BoardService
    Owner->>API: POST /opportunities/{id}/<br/>publish
    API->>OS: publish(user, id)
    OS->>Repo: get(id, for_update) locks the opportunity
    OS->>OS: owner? draft? deadline in the future?
    OS->>Repo: update(status = open, published_at)
    OS->>BS: opportunity_published(<br/>opportunity)
    BS->>BS: create the opportunity board (scope = opportunity)
    Note over OS,BS: one database transaction (repository.transaction()), a failure undoes both
    API-->>Owner: 200 OpportunityOut
```

The opportunity and its board are written in one transaction, so an open opportunity always has a board.

#### 3.2.7 UC-06 — Search Eligible Opportunities

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor U as Student
    participant PG as Search page
    participant API as Eligibility API
    participant ES as EligibilityService
    participant ST as Store and HiddenOpportunities
    participant R as Eligibility rules
    U->>PG: keywords, institution, options
    PG->>API: GET /eligibility/opportunities
    API->>ES: search(student, query, filters, eligible_only, include_hidden)
    ES->>ST: profile(student)
    alt no profile
        ES-->>API: ProfileNotFound
        API-->>PG: 404 profile_not_found
    else profile exists
        ES->>ST: open_opportunities() and marks(student)
        loop each opportunity that stays
            ES->>R: evaluate(opportunity, profile)
            R-->>ES: Evaluation with verdict, reasons, missing plus
        end
        ES-->>API: SearchResult with items and hint
        API-->>PG: 200 items with verdict and reasons
        PG-->>U: list with a verdict on each opportunity
    end
```

The service reads the profile, the open opportunities and the hidden marks once, and gives each opportunity that stays its verdict. No profile gives 404; no match gives the hint `relax_filters`; a must-have with no profile data gives "cannot be checked".

#### 3.2.8 UC-07 — Find the Most Fitting Opportunities

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 14, "messageMargin": 30}}}%%
sequenceDiagram
    actor Student
    participant API as ai_search/api.py
    participant S as AISearchService
    participant AL as Allowance (4.6)
    participant ES as EligibilityService
    participant R as Ranker
    participant AI as app/ai (5)
    Student->>API: POST /ai-search/runs with a key and the language
    API->>S: run(student_id, key, language)
    S->>S: switch on? CV summary ready?
    S->>AL: reserve(student_id, "ai_search", key)
    alt limit reached
        S-->>Student: outcome limit_reached
    else reserved
        S->>ES: eligible_pool(student_id)
        alt empty pool
            S->>AL: release
            S-->>Student: outcome empty_pool, with the number of hidden eligible opportunities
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

The page sends a new key for each run, and its language. The service reserves one run before the work, settles it only after an LLM ranking, and releases it in every other case, so a fallback does not use a run (FR-59).

#### 3.2.9 UC-08 — Discover Opportunities by Interest

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 14, "messageMargin": 30}}}%%
sequenceDiagram
    actor Student
    participant UI as Most fitting page
    participant AIS as AI search
    participant D as Discovery service
    participant O as Opportunity interface
    participant E as EmbeddingClient

    par Main AI search
        UI->>AIS: Run eligible opportunity search
        AIS-->>UI: Ranked results
        UI-->>Student: Display main results
    and Independent discovery
        UI->>D: Request discovery

        alt Discovery disabled
            D-->>UI: Switch off
            UI->>UI: Hide discovery section
        else Discovery unavailable
            D-->>UI: Unavailable outcome
            UI-->>Student: Discovery unavailable notice
        else Discovery available
            D->>D: Read allowed summary or interests
            D->>O: Read visible opportunities
            D->>E: Compute similarity

            alt Embeddings available
                E-->>D: Similarity results
            else Embedding failure
                D->>D: Full-text fallback
            end

            D-->>UI: Results, links, status and mode
            UI-->>Student: Display separate discovery section
        end
    end
```

Discovery uses embedding similarity with full-text fallback on failure. Main search stays independent.

#### 3.2.10 UC-09 — Apply to an Opportunity and Track Status

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor Student
    participant AS as ApplicationService
    participant OS as OpportunityService
    participant ES as EligibilityService (4.4)
    participant DB as Repository and outbox
    Student->>AS: apply(opportunity_id)
    AS->>AS: verified? (else 403 not_verified)
    AS->>OS: get(opportunity_id)
    AS->>AS: accepts_applications(now)?<br/>(else 409 opportunity_not_open)
    AS->>DB: existing application for this student?
    alt already applied
        AS-->>Student: 200 the existing application
    else new
        AS->>ES: rules.evaluate(<br/>opportunity, profile, today)
        alt not eligible or cannot be checked
            AS-->>Student: 409 not_eligible, one field error per unmet requirement
        else eligible
            AS->>DB: insert application (submitted) + history row + outbox event
            AS-->>Student: 201 the new application
        end
    end
```

The AI never applies for a student; only the student's own request creates an application.

#### 3.2.11 UC-10 — Send and Answer Interest Requests

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor A as Sender
    actor B as Receiver
    participant API as Applications API
    participant IS as InterestRequestService
    participant REPO as InterestRequestRepository
    participant EV as InterestRequestEvents
    A->>API: POST /opportunities/<br/>{opportunity_id}/<br/>interest-requests
    API->>IS: send(user, opportunity_id, data)
    IS->>REPO: add_if_no_pending(request)
    alt a pending request exists
        REPO-->>IS: the stored request
    else new request
        IS->>EV: interest_request_sent(<br/>request)
    end
    API-->>A: the request with status pending
    B->>API: POST /interest-requests/<br/>{request_id}/decision
    API->>IS: decide(user, request_id, decision)
    IS->>REPO: get(request_id, for_update), then update(request)
    IS->>EV: interest_request_decided(<br/>request, previous)
    API-->>B: the request with its new status
```

The repository adds a request only when the pair has no pending one. Only the sender withdraws (403 `not_sender`) and only the receiver answers (403 `not_receiver`).

#### 3.2.12 UC-11 — Rank Candidates with AI

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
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

The owner opens the applicants of one opportunity and selects "Rank with AI".

#### 3.2.13 UC-12 — Ask, Answer and Vote on a Board

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor U as Verified user
    participant API as Boards API
    participant BS as BoardService
    participant REPO as Repository
    participant EV as BoardEvents
    U->>API: POST /boards/{board_id}/threads
    API->>BS: create_thread(user, board_id, data)
    BS->>REPO: add_post(post)
    BS->>EV: post_created(post)
    U->>API: POST /posts/{post_id}/votes
    API->>BS: vote(user, post_id, data)
    alt own post
        BS-->>API: 403 self_vote
    else post of another user
        BS->>REPO: get_vote, then set_vote or delete_vote
        BS->>EV: vote_changed(post, voter, previous, current)
    end
    U->>API: POST /posts/{post_id}/<br/>accepted-answer
    API->>BS: accept_answer(user, post_id, data)
    BS->>EV: answer_accepted(question, answer)
```

Each write runs in one repository transaction. A second vote of the same user replaces the first one. A vote on an own post gives 403 `self_vote`.

#### 3.2.14 UC-13 — Report and Moderate a Post

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor U as Verified user
    participant API as Boards API
    participant BS as BoardService
    participant REPO as Repository
    participant EV as BoardEvents
    U->>API: POST /posts/{post_id}/reports with a reason
    API->>BS: report(user, post_id, data)
    BS->>REPO: add_report(report)
    alt the user reported this post before
        BS-->>API: 409 already_reported
    else first report
        BS->>EV: report_created(report)
        API-->>U: the report
    end
```

The report is stored with its reason and waits for an Admin; a second report of the same user gives 409. Not drawn: the action of the Admin has no route in `dev`.

#### 3.2.15 UC-14 — Search Past Answers

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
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

The question is embedded with a 4 s timeout. The service takes the closest visible posts by vector similarity and the best full-text matches, and merges the two lists.

#### 3.2.16 UC-15 — Chat with the University Chatbot

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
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
    opt no counted run in the conversation
        C->>AL: reserve(student_id, "chatbot", key)
    end
    C->>G: system prompt, last 6 messages, question, tool definitions
    loop at most 2 tool rounds
        G-->>C: tool calls
        C->>T: call(name, arguments)
        T-->>C: found, results, sources
        C->>G: tool results as data
    end
    G-->>C: ChatAnswer (schema checked)
    C->>C: check the sources, save both messages
    opt a run was reserved
        C->>AL: settle
    end
    C-->>Student: answer with its source links
```

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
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

A conversation uses one AI run for up to 20 questions; the run counts when an answer comes. The conversation flow calls `ChatbotTools.call(name, arguments)` for each tool call of the LLM (second diagram).

#### 3.2.17 UC-16 — Boost a Question and Award Credits

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor U as Asker
    participant API as Credits API
    participant QB as QuestionBoosts
    participant CR as PostgresCredits
    participant BE as BoardCreditEvents
    U->>API: POST /credits/questions/<br/>{question_id}/boost with request_id and amount
    API->>QB: boost(user, question_id, request_id, amount)
    QB->>CR: boost_question
    alt balance is too low
        QB-->>API: 409 insufficient_credits
    else credits reserved
        QB-->>API: BoostStatus
    end
    Note over BE: later the asker accepts an answer (UC-12)
    BE->>CR: settle_question
    U->>API: POST /credits/questions/<br/>{question_id}/close
    API->>QB: close(user, question_id)
    QB-->>API: BoostStatus
```

Only the asker of an open question boosts it, and `request_id` makes the boost idempotent. When the asker accepts an answer, the boost goes to its author. A balance that is too low gives 409 `insufficient_credits`.

#### 3.2.18 UC-17 — Receive In-App Notifications

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor U as Student or Owner
    participant PG as Inbox page
    participant API as Notifications API
    participant NS as NotificationService
    participant REPO as PostgresNotifications
    U->>PG: opens the inbox
    PG->>API: GET /notifications
    API->>NS: list_inbox(actor, limit, after)
    NS->>REPO: the notifications of the actor
    API-->>PG: InboxPage
    PG->>API: GET /notifications/<br/>unread-count
    U->>PG: opens one notification
    PG->>API: PUT /notifications/<br/>{notification_id}/read
    API->>NS: mark_read(actor, notification_id)
    API-->>PG: the notification, now read
```

The diagram shows the inbox. Integrated events trigger background notification delivery with preference checks and duplicate prevention.

#### 3.2.19 UC-18 — Update University Data

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    participant Agent
    participant Source
    participant DB as PostgreSQL
    Agent->>DB: Acquire advisory lock, recover interrupted runs
    alt Lock unavailable
        DB-->>Agent: Skip overlapping run
    else Lock acquired
        Agent->>DB: Start run and read enabled sources
        loop Each source
            Agent->>Source: Fetch and validate snapshot
            alt Valid complete snapshot
                Agent->>DB: Transactional upsert/archive, record success
            else Failure
                Agent->>Agent: Retry with exponential backoff
                Agent->>DB: On exhaustion record failure, preserve data
            end
        end
        Agent->>DB: Finalize succeeded, partial or failed, unlock
        Note over Agent,DB: PR 224 proposes a transactional admin failure notice
    end
```

A PostgreSQL advisory lock prevents overlapping runs. Complete authoritative snapshots permit archival; partial or invalid snapshots cannot overwrite or archive good data.

#### 3.2.20 UC-19 — Configure AI Limit and Feature Switches

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor A as Admin
    participant PG as Settings page
    participant API as Admin API
    participant SS as AdminSettingsService
    participant ST as AdminStore
    A->>PG: opens the settings
    PG->>API: GET /admin/settings
    API->>SS: get_settings(actor)
    A->>PG: changes a switch or a number
    PG->>API: PATCH /admin/settings/{key}
    API->>SS: set_setting(actor, key, value)
    alt unknown key or invalid value
        SS-->>API: 422 validation_failed
    else valid
        SS->>ST: set_with_audit(value, audit)
        Note over ST: app_settings row and admin_audit_events row, one transaction
        API-->>PG: 200 Setting
    end
```

A change writes the setting and one audit event in one transaction, and the next request follows the new value. An unknown key or an invalid value gives 422.

#### 3.2.21 UC-20 — Delete Account

Proposed design. The deletion route remains unmounted pending integration and owner-approved erasure policies.

```mermaid
sequenceDiagram
    actor User
    participant UI as Account Settings
    participant API as Deletion API
    participant S as Deletion Service
    participant DB as PostgreSQL

    User->>UI: Request account deletion
    UI->>User: Request confirmation and password
    User->>UI: Confirm deletion
    UI->>API: Submit confirmation and password
    API->>S: Validate authenticated account
    S->>DB: Lock account and recheck credentials
    S->>DB: Check erasure constraints

    alt Invalid credentials or deletion blocked
        DB-->>S: Reject and roll back
        S-->>API: Deletion rejected
        API-->>UI: Display error
    else Deletion permitted
        S->>DB: Erase or anonymize personal data
        S->>DB: Revoke sessions and credentials
        S->>DB: Record anonymous receipt and cleanup intents
        S->>DB: Commit transaction
        S-->>API: Deletion outcome
        API-->>UI: Show receipt and clear session
    end
```

Physical file cleanup and unresolved external dispatch obligations remain subject to asynchronous reconciliation and approved retention policies.

#### 3.2.22 UC-21 — Manage Student Profile and Completeness

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor Student
    participant UI as Profile page
    participant P as ProfileService
    participant R as ProfileRepository
    participant C as Credits

    Student->>UI: Edit profile
    UI->>P: Submit changed sections
    P->>P: Validate fields

    alt Invalid input
        P-->>UI: Field errors
        UI-->>Student: Keep input and show errors
    else Valid input
        P->>R: Save profile
        R-->>P: Saved profile
        P->>P: Calculate completeness
        opt First qualifying completion
            P->>C: Request idempotent reward
        end
        P-->>UI: Profile and completeness
    end
```

Verified students edit education, skills, projects, interests and preferences. Validate before saving; award 10 credits once for at least four complete sections, including education and skills.

#### 3.2.23 UC-22 — Manage Users and Account Status

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor A as Admin
    participant PG as Users page
    participant API as Admin API
    participant US as UserManagementService
    participant ST as AdminStore
    A->>PG: search text and filters
    PG->>API: GET /admin/users
    API->>US: list_users(actor, query)
    API-->>PG: UsersPage
    A->>PG: suspend, with confirmation
    PG->>API: PATCH /admin/users/{user_id}/<br/>suspension
    API->>US: suspend(actor, user_id, confirmed)
    alt the user is suspended already
        US-->>API: 409 suspension_unchanged
    else change
        US->>ST: update_with_audit(<br/>previous, updated, event)
        API-->>PG: ManagedUser
    end
```

A change needs `confirmed: true`, and the store writes the user and one audit event together. The same state again gives 409.

#### 3.2.24 UC-23 — Review Administrative Audit Log

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor A as Admin
    participant PG as Audit page
    participant API as Admin API
    participant ST as AdminStore
    A->>PG: filters
    PG->>API: GET /admin/audit-events
    API->>ST: audit_events(action, admin_id, target_ref, since, until, before, limit)
    ST-->>API: rows of admin_audit_events, newest first
    API-->>PG: AuditPage
    A->>PG: opens one entry
    PG->>API: GET /admin/audit-events/<br/>{event_id}
    API->>ST: audit_event(event_id)
    API-->>PG: AuditRecord
```

The Admin filters by action, Admin, target and time. The log is read-only.

#### 3.2.25 UC-24 — Redeem Credits for an Extra CV Adaptor Run

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 22, "messageMargin": 30}}}%%
sequenceDiagram
    actor Student
    participant UI as Opportunity page
    participant API as CvAdaptor API
    participant Run as PostgresRunStore
    participant C as CVRunCredits
    participant AI as LLMGateway
    Student->>UI: Request adaptation
    UI->>API: POST /cv-adaptations/preflight
    API-->>UI: Allowance, balance, current cost
    alt Ordinary allowance available
        Note over UI,API: Use normal UC-04, no paid credit charge
    else Allowance exhausted
        alt Insufficient balance or student declines
            UI-->>Student: Explain cost, no AI call or charge
        else Student confirms current cost
            UI->>API: POST /cv-adaptations (key, confirmed_cost)
            API->>Run: Recheck current context, switch, price and claim
            Run->>C: Reserve quota first, otherwise hold confirmed credits
            alt Admission rejected
                Run-->>API: No reservation or dispatch
                API-->>UI: Explain rejection
            else Admitted
                Run-->>API: Durable claim
                API->>Run: Authorize dispatch again
                alt Dispatch authorized
                    API->>AI: Request grounded adaptation
                else Dispatch denied
                    Note over API,Run: No provider call
                end
                alt Valid result and current claim
                    API->>Run: Persist result and settle atomically
                    Run->>C: Finish success once
                    API-->>UI: Adaptation, reload credit balance
                else Failure or stale context
                    API->>Run: Abort / reconcile claim
                    Run->>C: Release quota or refund escrow
                    API-->>UI: Error, no final charge
                end
            end
        end
    end
```

If the monthly allowance becomes available after preflight, the authoritative admission uses it instead of charging credits. Replays cannot cause a second charge.

#### 3.2.26 UC-25 — Review University Data Synchronization Failures

```mermaid
%%{init: {"sequence": {"wrap": true, "mirrorActors": false, "width": 175, "actorMargin": 12, "messageMargin": 30}}}%%
sequenceDiagram
    actor A as Admin
    participant PG as University import page
    participant API as Import report API
    participant DB as PostgreSQL
    A->>PG: opens the page
    PG->>API: GET /admin/university-import/<br/>runs
    API->>DB: import_runs with the counts of import_source_runs
    API-->>PG: the recent runs
    A->>PG: opens one run
    PG->>API: GET /admin/university-import/<br/>runs/{run_id}
    API->>DB: the run and its rows of import_source_runs
    alt no such run
        API-->>PG: 404 not_found
    else found
        API-->>PG: the summary and the result of each source
    end
```

The routes need an Admin and only read. A run that does not exist gives 404.

### 3.3 Data Flow Diagram

The DFDs are those of the Requirements Analysis v1.1, Section 5.3, changed where the detailed design is different; the last table lists each change. A rectangle is an external entity, a rounded box is a process, a cylinder is a data store, an arrow is a data flow, and a dashed arrow is a planned flow. Two nodes have at most one arrow, with a short label; the tables give the data.

#### 3.3.1 Level 0 — Context Diagram

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 14, "rankSpacing": 28}}}%%
flowchart LR
    V["Visitor"]
    S["Student"]
    O["Opportunity<br/>Owner"]
    A["Admin"]
    P0(("0<br/>SynapseITU"))
    L["LLM provider"]
    E["Embedding provider"]
    M["E-mail service"]
    U["University sources"]
    T["Tracing service<br/>planned"]
    V <-->|"reads, queries"| P0
    S <-->|"requests, results"| P0
    O <-->|"requests, results"| P0
    A <-->|"admin requests, reports"| P0
    P0 <-->|"prompts, answers"| L
    P0 <-->|"texts, vectors"| E
    P0 -->|"e-mails"| M
    P0 <-->|"requests, records"| U
    P0 -.->|"masked traces"| T
```

| External entity | Data to the system | Data from the system |
|---|---|---|
| Visitor (UT-01) | Registration, board reads, knowledge queries | Account feedback, posts, snippets |
| Student (UT-02) | Account, profile and CV, searches, hide and show marks, applications, board posts, chat messages, credits and preferences | Feedback, search, discovery and application results, posts, snippets, chat answers, balances, notifications |
| Opportunity Owner (UT-03) | Account, opportunities and decisions, candidate ranking requests, board posts, credits and preferences | Feedback, applicants, AI ranking, posts, snippets, notifications, balances |
| Admin (UT-04) | Account, settings, moderation, audit and import queries | Feedback, reports, audit log, import status |
| LLM provider (UT-05) | Structured answers | Prompts |
| Embedding provider (UT-06) | Vectors | Texts |
| Tracing service (UT-07), planned | — | Masked traces |
| E-mail service (UT-08) | — | Verification and reset e-mails |
| University sources (UT-09) | Records | Source requests |

**Diagram notes:** The whole system is one process. E-mail addresses and phone numbers are removed from each text before it leaves (NFR-07). One change from the Requirements Analysis: the flow to the tracing service is dashed, because the service is planned.

#### 3.3.2 Level 1 — Main System Processes

**Part 1a: external entities and processes.** The four people of Level 0 are one node, "Users", and the two AI providers are one node.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 14, "rankSpacing": 28}}}%%
flowchart LR
    US["Users<br/>UT-01 to UT-04"]
    U["University<br/>sources"]
    P1(["P1 Manage<br/>accounts"])
    P2(["P2 Manage profiles<br/>and CVs"])
    P3(["P3 Manage opportunities<br/>and applications"])
    P4(["P4 Search<br/>and match"])
    P5(["P5 Run boards and<br/>knowledge search"])
    P6(["P6 Answer chat<br/>questions"])
    P7(["P7 Manage credits<br/>and notifications"])
    P9(["P9 Administer<br/>platform"])
    P8(["P8 Import<br/>university data"])
    M["E-mail<br/>service"]
    AI["AI providers<br/>LLM, embedding"]
    US <-->|"account"| P1
    US <-->|"profile, CV"| P2
    US <-->|"opportunities"| P3
    US <-->|"search"| P4
    US <-->|"boards"| P5
    US <-->|"chat"| P6
    US <-->|"credits"| P7
    US <-->|"admin"| P9
    U <-->|"records"| P8
    P1 -->|"e-mails"| M
    P2 <-->|"prompts"| AI
    P4 <-->|"prompts, texts"| AI
    P5 <-->|"texts"| AI
    P6 <-->|"prompts"| AI
    P8 <-->|"page text"| AI
```

| Person | Processes that the person uses |
|---|---|
| Visitor | P1 (registration), P5 (board reads, knowledge queries) |
| Student | P1, P2, P3 (applications), P4 (searches, marks), P5, P6, P7 |
| Opportunity Owner | P1, P3 (opportunities, decisions), P4 (candidate ranking), P5, P7 |
| Admin | P1, P9 |

| Flow that part 1a does not draw | Data |
|---|---|
| P3 and P4 | The student and the opportunity of an application to P4; the eligibility verdict to P3 |
| P2, P3 and P5 to P7 | Reward and notification events |
| P2, P4, P6 and P8 with the LLM provider | Prompts; structured answers |
| P4 and P5 with the Embedding provider | Texts; vectors |
| P2, P4, P5, P6 and P8 to the Tracing service (planned) | Masked traces |

**Part 1b: processes and their main data stores.** The drawing has one arrow from each process to the store that it owns; the table lists every read and write.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 14, "rankSpacing": 28}}}%%
flowchart LR
    P1(["P1 Manage<br/>accounts"])
    P9(["P9 Administer<br/>platform"])
    P2(["P2 Manage profiles<br/>and CVs"])
    P3(["P3 Manage opportunities<br/>and applications"])
    P4(["P4 Search<br/>and match"])
    P5(["P5 Run boards and<br/>knowledge search"])
    P7(["P7 Manage credits<br/>and notifications"])
    P8(["P8 Import<br/>university data"])
    P6(["P6 Answer chat<br/>questions"])
    D1[("D1 Users and<br/>audit log")]
    D2[("D2 Profiles<br/>and CVs")]
    D3[("D3 Opportunities<br/>and applications")]
    D4[("D4 Posts")]
    D8[("D8 Vector<br/>index")]
    D5[("D5 Credits, AI<br/>usage, settings")]
    D6[("D6 Notifications")]
    D7[("D7 University<br/>records")]
    D9[("D9 Chat<br/>conversations")]
    P1 <--> D1
    P9 <--> D1
    P2 <--> D2
    P3 <--> D3
    P4 <--> D3
    P5 <--> D4
    P5 <--> D8
    P7 <--> D5
    P7 <--> D6
    P8 <--> D7
    P6 <--> D9
```

| Process | Reads from | Writes to |
|---|---|---|
| P1 | D1: accounts, sessions, tokens | D1: accounts, sessions, tokens |
| P2 | D2: profile, CV, summary. D3: opportunity requirements. D5: allowance, credits | D2: profile, CV, summary. D5: run reservation, credits |
| P3 | D3: opportunities, applications, interest requests | D3: opportunities, applications, interest requests |
| P4 | D2: profiles, summaries. D3: opportunities, applicants, hidden marks. D5: AI settings, allowance | D3: hidden marks. D5: run reservation, settle or release |
| P5 | D4: posts, votes. D8: post vectors | D4: posts, votes, reports. D8: post vectors |
| P6 | D3: opportunities. D5: chatbot switch, allowance. D7: university records. D9: conversations | D5: run reservation. D9: conversations |
| P7 | D5: credit accounts, settings. D6: notifications, preferences | D5: credit accounts. D6: notifications, preferences |
| P8 | D7: stored records | D7: records, import runs |
| P9 | D1: users, audit log. D4: reports. D5: settings. D7: import outcomes | D1: user status, audit log. D4: report results. D5: settings |

| Process ID | Process name | Related FR / UC ID(s) |
|---|---|---|
| P1 | Manage accounts | FR-01 to FR-09, FR-16, FR-70; UC-01, UC-02, UC-20 |
| P2 | Manage profiles and CVs | FR-17 to FR-24, FR-60, FR-71; UC-03, UC-04, UC-21, UC-24 |
| P3 | Manage opportunities and applications | FR-25 to FR-27, FR-30 to FR-33, FR-73; UC-05, UC-09, UC-10 |
| P4 | Search and match | FR-35 to FR-43, FR-59; UC-06, UC-07, UC-08, UC-11 |
| P5 | Run boards and knowledge search | FR-46 to FR-52; UC-12, UC-13, UC-14 |
| P6 | Answer chat questions | FR-53, FR-54, FR-59; UC-15 |
| P7 | Manage credits and notifications | FR-56 to FR-63, FR-72; UC-16, UC-17, UC-24 |
| P8 | Import university data | FR-65 to FR-68; UC-18 |
| P9 | Administer platform | FR-10 to FR-15, FR-51, FR-69; UC-13, UC-19, UC-22, UC-23, UC-25 |

**Diagram notes:** All stores are tables of the one PostgreSQL database. P4 and P6 reserve one AI run in D5 before the work and settle it only after a good answer (FR-59). The flow of a person in Level 0 is the sum of the flows of "Users" to the processes of that person; no store has a flow to an external entity.

#### 3.3.3 Level 2 — P4 Search and match

| Field | Description |
|---|---|
| **Parent process ID and name** | P4 Search and match |
| **Related Project Plan subtask** | T-07 (WBS-7.1), T-08 (WBS-8.2, 8.3, 8.4) |
| **Related use case(s)** | UC-06, UC-07, UC-08, UC-11 |
| **Related functional requirement(s)** | FR-35 to FR-43, FR-59 |
| **Reason for decomposition** | P4 has the most steps between an input and its output: a fixed rule, a limit on AI runs, two model providers and two fallbacks. |

**Part 2a: the search and the hidden marks (UC-06).**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 14, "rankSpacing": 28}}}%%
flowchart LR
    S["Student"]
    P3(["P3 Manage opportunities<br/>and applications"])
    D2[("D2 Profiles<br/>and CVs")]
    D3[("D3 Opportunities<br/>and applications")]
    P40(["P4.0 Search by keywords<br/>and filters"])
    P48(["P4.8 Keep<br/>hidden marks"])
    P41(["P4.1 Check<br/>eligibility"])
    RUN(["P4.2 to P4.5<br/>part 2b"])
    S -->|"keywords, filters"| P40
    D3 -->|"opportunities, marks"| P40
    P40 -->|"matches"| P41
    D2 -->|"profile"| P41
    D3 -->|"requirements, marks"| P41
    P41 -->|"verdicts, reasons"| S
    P3 <-->|"verdict"| P41
    P41 <-->|"eligible pool"| RUN
    S <-->|"mark, hidden list"| P48
    D3 <-->|"hidden marks"| P48
```

**Part 2b: one AI search run (UC-07).** The Student and the store D5 are drawn twice.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 14, "rankSpacing": 28}}}%%
flowchart TB
    S1["Student"]
    D2[("D2 Profiles<br/>and CVs")]
    D5a[("D5 Credits, AI<br/>usage, settings")]
    P42(["P4.2 Admit an AI<br/>search run"])
    P41(["P4.1 Check eligibility<br/>part 2a"])
    P43(["P4.3 Shortlist<br/>by similarity"])
    P44(["P4.4 Rank<br/>with LLM"])
    P45(["P4.5 Validate<br/>and fall back"])
    E["Embedding<br/>provider"]
    L["LLM<br/>provider"]
    T["Tracing service<br/>planned"]
    S2["Student"]
    D5b[("D5 Credits, AI<br/>usage, settings")]
    S1 <-->|"request, refusal"| P42
    D2 -->|"CV summary"| P42
    D5a <-->|"run reservation"| P42
    P42 -->|"admitted run"| P41
    P42 -->|"CV summary"| P43
    P41 -->|"eligible pool"| P43
    P41 -->|"pool"| P45
    P43 <-->|"texts, vectors"| E
    P43 -->|"shortlist"| P44
    P43 -->|"similarity order"| P45
    P44 <-->|"prompts, scores"| L
    P44 -->|"scores, reasons"| P45
    P45 -->|"results"| S2
    P45 -->|"settle or release"| D5b
    P43 & P44 -.-> T
```

**Part 2c: discovery and candidate ranking (UC-08, UC-11).**

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 14, "rankSpacing": 28}}}%%
flowchart LR
    S["Student"]
    O["Opportunity<br/>Owner"]
    D2[("D2 Profiles<br/>and CVs")]
    D3[("D3 Opportunities<br/>and applications")]
    D5[("D5 Credits, AI<br/>usage, settings")]
    P46(["P4.6 Independent<br/>discovery"])
    P47(["P4.7 Rank<br/>candidates"])
    E["Embedding<br/>provider"]
    L["LLM<br/>provider"]
    T["Tracing service<br/>planned"]
    S <-->|"request, results"| P46
    O <-->|"request, ranking"| P47
    D2 -->|"summary, interests"| P46
    D3 -->|"published opportunities"| P46
    D5 -->|"switch"| P46
    D2 -->|"CV summaries"| P47
    D3 -->|"applicants, requirements"| P47
    D5 -->|"switch"| P47
    P46 <-->|"texts, vectors"| E
    P47 <-->|"prompt, ranking"| L
    P46 & P47 -.-> T
```

| Subprocess ID | Subprocess name | Purpose |
|---|---|---|
| P4.0 | Search by keywords and filters | Keeps the open opportunities that share a term with the keywords and applies the institution filter (FR-35). |
| P4.1 | Check eligibility | Gives each opportunity one verdict with a reason for each must-have that is not met, by fixed rules with no model (FR-36). The eligible pool has only eligible opportunities that are not marked (FR-37). |
| P4.2 | Admit an AI search run | Checks the switch, the CV summary and the monthly allowance, and reserves one run for the key. A key that is in work or settled is refused with 409 (FR-59). |
| P4.3 | Shortlist by similarity | Orders the pool by the similarity of each opportunity text to the CV summary and keeps the first 20 (FR-38). |
| P4.4 | Rank with LLM | Asks the LLM for a score and a reason for each opportunity, 5 opportunities in one prompt (FR-38). |
| P4.5 | Validate and fall back | When the LLM fails, gives the similarity order; when the embedding fails, the order by shared terms. Only an LLM ranking settles the run (FR-39, FR-59). |
| P4.6 | Independent discovery | Matches the CV summary or the interests against published opportunities, with no eligibility check (FR-40, FR-41). |
| P4.7 | Rank candidates | Ranks the applicants of one opportunity of the owner from CV summaries and requirements. It changes no application status (FR-43). |
| P4.8 | Keep hidden marks | Writes or removes the mark "not interested" of a verified student, and lists the marked opportunities. |

**Diagram notes:** P4.2 comes first, so a request that is refused reads no opportunity and calls no model. P4.3 gets the vectors from the embedding provider in the request and never stores the vector of a CV summary (NFR-06). The flows that leave the three parts are the flows of P4 in Level 1.

#### DFD Updates from Requirements Analysis

| Diagram / process affected | Change from Requirements Analysis | Reason for change | Related requirement or design component |
|---|---|---|---|
| Level 0, 1, 2: Tracing service | Modified: the flow is dashed | No tracing service is connected | NFR-07; CMP-15 |
| Level 1: P3 and P4 | Added: flow "eligibility verdict" | An application uses the rule of the search | FR-30, FR-36; CMP-05, CMP-06 |
| Level 1, 2: P4 and D3 | Added: hidden marks | A student can mark an opportunity as "not interested" | FR-35, FR-37; CMP-06 |
| Level 1, 2: D8 and P4 | Removed: flow "vectors" | The vectors are made in the request | FR-38, NFR-06; CMP-07, CMP-08 |
| Level 1, 2: P4 and D5 | Modified: "usage" is now "run reservation, settle or release" | A run counts only when the LLM ranking is given | FR-39, FR-59; CMP-07, CMP-12 |
| Level 1: P6 | Removed: flow from D2. Added: D5 flow and store D9 | The chat tools read no profile; conversations are stored | FR-53, FR-54, FR-59; CMP-11 |
| Level 2: P4.2 | Modified: reads the CV summary; one more refusal, "key in use" | The run is reserved before the pool is read | FR-59; CMP-07 |
| Level 2: P4.5 | Removed: second read of D3 | The fallback orders the pool that P4.1 gave | FR-39; CMP-07 |
| Level 2: P4.6 | Removed: flow from D8 | The vectors are made in the request | FR-40, FR-41; CMP-08 |
| Level 2: P4.7 | Removed: flow "usage record" to D5 | The candidate ranking reserves no run | FR-43; CMP-09 |
| Level 2: P4.8 | Added: subprocess "Keep hidden marks" | Hidden marks | FR-35; CMP-06 |
| Level 1: P8 | Removed: flows to the Embedding provider and to D8 | No part makes vectors of university records | FR-65 to FR-68; CMP-14 |
| Level 1, 2: form | Modified: drawn in parts, with short labels | Each part is readable on one page | — |

## Sections of the full document

The [long version (commit bc52bac)](https://github.com/yalcinfu22/SynapseITU/blob/bc52bacc0699e728e20764ff86f05ce25b377f8e/docs/DesignSpec.md) has these sections:

- Section 3: data design.
- Sections 4.1 to 4.6: detailed design, interfaces and errors of each module.
- Section 5: AI pipeline design.
- Section 6: API specification.
- Section 7: user interface design.
- Section 8: deployment design.
- Sections 9 and 10: traceability, decisions and open points.
