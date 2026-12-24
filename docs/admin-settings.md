# Administrative settings contracts

WBS-2.2 owns the settings values and audit writes. WBS-11.1 owns allowance reservations, credit postings and settlement. AI modules check their own switch before starting work.

## Keys and validation

These app_settings keys and the switch prefix are proposed pending integration review. The numeric defaults are binding under N-09.

| Key | Default | Zero |
| --- | ---: | --- |
| monthly_limit | 10 | No ordinary allowance |
| answer_upvote_reward | 2 | No reward |
| accepted_answer_reward | 5 | No reward |
| profile_completion_reward | 10 | No reward |
| verified_user_post_reward | 1 | No reward |
| minimum_question_boost | 5 | Rejected so a boost always reserves credits |
| extra_cv_adaptor_run_cost | 10 | Zero-credit cost, subject to the feature switch and normal eligibility |

Numeric settings accept whole numbers. All seven numeric fields use the WBS-11.1 CreditSettings ceiling of 2,147,483,647 on reads and writes (#88). Invalid stored numbers make the policy unavailable. A wider database column does not widen the consumer contract. Agree on zero-credit behavior with Amr before wiring the ledger. Zero-value movements must respect the nonzero ledger-entry constraint.

Switch keys use the prefix ai_feature. followed by ai_search, cv_adaptor, cv_summary, discovery, candidate_ranking, chatbot or knowledge_search. PR #52 uses ai_search. Switch reads fail closed for unknown or invalid values. Missing feature switches remain disabled until reviewed seed values are configured. Confirm the initial enabled set and additional feature IDs with Furkan and Ahmed Said before seeding settings. Missing numeric rows use the N-09 defaults.

**Knowledge search (WBS-10.1).** The admin switch controls both query embeddings and the
scheduled indexer. A false, missing or unavailable setting leaves lexical search active
(`mode="full_text"`). Indexing leaves pending posts for the next enabled batch. Existing
vectors are ignored while the switch is off. Only a stored boolean true enables embeddings.

**AI Search (WBS-8.2).** With keep-warm configured, each tick reads the persisted AI Search
switch before sending an embedding request. Ranking checks the switch before dispatch and
before each LLM attempt, including retries. A switch-off outcome releases the outstanding
allowance. Provider failures retain the existing ranking fallbacks.

**Candidate Ranking (WBS-8.4).** Check the switch on entry and before each provider attempt.
The runtime still needs the authorized application, opportunity and ready-summary adapters.
Its composition should supply the same persisted settings reader.

An already dispatched provider request can finish. The switch gates new attempts.

## Integration

- Admin reads and writes use the shared CurrentUser. Settings and audit records commit together. The audit contains the Admin UUID, action, setting key and time. Previous and new setting values are proposed audit details for the future FR-13 audit viewer, pending review. Confirm audit retention and how to handle a retried save after a lost commit acknowledgement with Furkan.
- Give consumer code the read-only SettingsReader. Adapt its credit snapshot to Amr's AllowancePolicy. Keep the cost for a run in its reservation so a later settings change cannot alter settlement.
- Wire fresh switch reads ahead of new requests and background dispatch. Add consumer tests that prove no LLM call occurs when the switch is off. Agree how in-flight work and queued jobs behave when a switch changes.
- Coordinate read-only usage aggregation with Ahmed Said. The existing UsageSink reports token and attempt counts per gateway call, including failed calls. The AI run and credit contracts track quota and settlement separately.

## Runtime handoffs

- CV Adaptor stays with #189. The private CV Summary runtime stays with the owner-selected
  #190 or #205 candidate. Reconcile the two alternatives before enabling summary processing.
- Discovery runtime stays with #209. Chatbot runtime stays with #217. The chatbot core
  checks the switch before the first model call, each tool step's model call and every
  tool-gateway retry. Confirm retry admission for the CV Adaptor with #189.
- #221 edits the Most Fitting ranker explanation and adjacent UI. Keep its data-flow
  clarification when landing both changes.
- The university import agent can use an LLM for enabled public-page sources. That
  path uses per-source enablement. A WBS-2.2 switch for it needs an agreed policy and key
  with the import owner. The structured catalogue path remains non-AI.
