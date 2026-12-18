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

Switch keys use the prefix ai_feature. followed by ai_search, cv_adaptor, cv_summary, discovery, candidate_ranking or chatbot, from the logical ai_runs contract. PR #52 uses ai_search. Switch reads fail closed for unknown or invalid values. Missing feature switches remain disabled until reviewed seed values are configured. Confirm the initial enabled set and additional feature IDs with Furkan and Ahmed Said before seeding settings. Missing numeric rows use the N-09 defaults.

**Knowledge search (WBS-10.1).** Add a dedicated `knowledge_search` switch when wiring the feature with Yavuz. FR-14 covers AI features, and FR-52 uses embeddings for post indexing and question lookup. Design Spec Section 4.3 describes embedding and PostgreSQL full-text retrieval without an LLM. The reviewed #71 board service provides the post-in-thread destination; no WBS-10.1 search consumer or switch check was found on dev. Keep the key unseeded pending integration. Check it before indexing and query embedding, and agree how the disabled UI behaves under FR-15. FR-52's full-text fallback applies to an embedding timeout.

## Integration

- Admin reads and writes use the shared CurrentUser. Settings and audit records commit together. The audit contains the Admin UUID, action, setting key and time. Previous and new setting values are proposed audit details for the future FR-13 audit viewer, pending review. Confirm audit retention and how to handle a retried save after a lost commit acknowledgement with Furkan.
- Give consumer code the read-only SettingsReader. Adapt its credit snapshot to Amr's AllowancePolicy. Keep the cost for a run in its reservation so a later settings change cannot alter settlement.
- Wire fresh switch reads ahead of new requests and background dispatch. Add consumer tests that prove no LLM call occurs when the switch is off. Agree how in-flight work and queued jobs behave when a switch changes.
- Coordinate read-only usage aggregation with Ahmed Said. The existing UsageSink reports token and attempt counts per gateway call, including failed calls. The AI run and credit contracts track quota and settlement separately.
