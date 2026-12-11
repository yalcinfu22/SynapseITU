# CV Adaptor Core — WBS 4.1

## 1. Scope

This document describes the standalone CV Adaptor core implemented
for issue #120.

The core addresses the controlled assessment and suggestion-generation
aspects of FR-22 and the accepted-only preview aspects of FR-23.

It provides supplementary safeguards related to NFR-07, NFR-22
and NFR-23.

This implementation is not a complete production CV Adaptor workflow.
It does not expose a production API or enable processing of actual
student CVs.

## 2. Architecture

Implementation modules:

| Module | Responsibility |
|---|---|
| models.py | Strict adaptation response schemas |
| evidence.py | Independent evidence extraction and editing permissions |
| validation.py | Assessment grounding and suggestion filtering |
| operations.py | Source-preserving section reordering |
| service.py | Shared LLM gateway integration |
| preview.py | Accepted-only adaptation preview |
| security.py | Requirements snapshot binding and contact detection |

The implementation reuses the existing eligibility models and rules,
shared LLM gateway and contact-redaction utility.

It does not modify the shared eligibility engine.

## 3. Assessment contract

Each supplied opportunity requirement receives exactly one assessment.

Supported statuses:

- met
- partly_met
- missing

Assessments are independently checked against locally extracted
CV evidence.

The strongest supported status determines the expected assessment.
The selected evidence must also support that status.

Unknown requirements, duplicate assessments, unsupported evidence
and incorrect assessment statuses invalidate the adaptation.

Missing assessments indicate insufficient supported evidence in the
extracted CV text. They are not an authoritative eligibility verdict
or proof that a student lacks the qualification.

## 4. Evidence extraction

The initial implementation supports explicitly labelled qualifications:

- Skills
- Learning
- Degree
- Field
- Language
- Grade

The extractor uses conservative matching and preserves learning
context, degree completion status, language proficiency and grade scales.

Evidence identifiers, original text positions and independently
authorized operations are established locally before LLM dispatch.

The extractor does not support every real-world CV layout,
language or qualification description.

## 5. Supported editing operations

### 5.1 Highlight

Highlight existing relevant qualification lines without changing
their original text.

### 5.2 Reorder section

Move a recognized CV section while preserving its contents and
original source characters.

The initial implementation supports one accepted section-reordering
operation per preview.

Ambiguous section boundaries and conflicting reordering operations
are rejected.

### 5.3 Add keyword

Add independently authorized terminology equivalents.

Initial registered pairs:

- SQL / Structured Query Language
- HTML / Hypertext Markup Language
- CSS / Cascading Style Sheets

Keyword addition is restricted to relevant single-skill source lines.

Learning evidence does not authorize a new skill keyword.
Unknown abbreviations are not automatically expanded.

### 5.4 Reword

Apply controlled, meaning-preserving degree and language descriptions.

Examples:

- bachelor_student:
  Bachelor's degree (in progress)
- bachelor:
  Bachelor's degree
- master:
  Master's degree
- en B1:
  English (CEFR B1)
- tr C1:
  Turkish (CEFR C1)

Arbitrary LLM-generated replacement text is not accepted.

Rewording does not upgrade qualifications or change the assessment
status merely because the presentation improves.

## 6. Preview semantics

The preview applies only explicitly accepted suggestion indices.

All editing operations refer to original source coordinates.
Keyword insertions, replacements, section movement and highlighting
can be combined.

Rejecting every suggestion preserves the original extracted CV text.

Conflicting operations are rejected rather than silently resolved.

The original PDF is not modified by the standalone core.
PDF or other downloadable document generation is outside this
implementation.

## 7. Security and privacy safeguards

The LLM receives relevant evidence excerpts, selected structured
requirement fields and independently established editing permissions.

The complete CV, original source coordinates and integrity digests
are not included in the prompt.

The outbound JSON payload is checked using the shared contact
detection utility. Detectable email addresses and telephone numbers
cause the request to be rejected before AI dispatch.

Error messages from the contact-detection safeguard do not repeat
the detected private values.

CV and requirements digests detect stale adaptation inputs.
Evidence is rebuilt before rendering a preview.

These digests are integrity checks, not authentication mechanisms.

The requirements digest includes all requirement model fields.
Requirement list order is significant.

Automatic gateway retries are disabled for CV Adaptor pending the
shared retry privacy remediation in issue #119.

Contact detection is best effort and does not comprehensively identify
personal names, addresses, obfuscated identifiers or all personal data.

Production consent, authorization and provider-specific privacy
requirements remain mandatory before actual student CV processing.

## 8. Automated verification

The dedicated CV Adaptor suite contains 178 tests.

| Test category | Cases |
|---|---:|
| Response models | 17 |
| Grounding validation | 18 |
| Evidence extraction | 24 |
| Gateway service | 10 |
| Highlight preview | 14 |
| Synthetic evaluation | 10 |
| Section operations | 19 |
| Combined editing | 12 |
| Keyword addition | 25 |
| Rewording | 19 |
| Security | 10 |
| Total | 178 |

The selected regression command also executes four existing
administration tests, resulting in 182 selected tests.

All 182 selected tests passed before and after the experimental
prompt optimization.

The pre-security full backend baseline returned 577 passed and
6 skipped.

The six skipped PostgreSQL baseline tests were subsequently
executed against the local Compose database with
SYNAPSEITU_TEST_POSTGRES=1.

All six PostgreSQL baseline integration tests passed.

These database tests verify the existing database infrastructure,
not CV Adaptor persistence.

### 8.1 Final backend verification

The final V1 implementation was verified with PostgreSQL
integration tests enabled.

- Backend tests: 593 passed, 0 failed, 0 skipped.
- Test duration: 57.66 seconds.
- Ruff lint: passed.
- Ruff formatting: all 114 files correctly formatted.
- Backend Docker test-target build: passed in 30.6 seconds.
- Frontend automated tests: 35 passed across 4 test files.
- Frontend ESLint: passed.
- Frontend production build: passed.
- Frontend Docker test-target build: passed in 33.8 seconds,
  using cached test layers.

The initial standalone frontend TypeScript check encountered
stale generated Next.js types referencing an unavailable
Profile Management route from another development branch.

The production build subsequently passed TypeScript validation.

The frontend dependency installation reported eight inherited
vulnerabilities, tracked separately in issue #118.

These checks do not establish production acceptance of the
complete CV Adaptor workflow.

The standalone TypeScript check was repeated after removing
stale generated Next.js build artifacts.

- Clean TypeScript check before production build: passed.
- Production build after artifact cleanup: passed.
- TypeScript check after production build: passed.
- Production dependency audit (npm audit --omit=dev):
  zero reported vulnerabilities.

The eight inherited development dependency vulnerabilities
remain tracked separately in issue #118.

The branch was verified against origin/dev at commit
0c15744c916d05e8a70c57242f8af4a12561b17b.
Before the final documentation commit, the branch was
three commits ahead and zero commits behind origin/dev.

No merge or rebase was required.


## 9. Live synthetic-model evaluation

Evaluation date: 2026-12-09.

The opt-in runner is:

    backend/evaluation/cv_adaptor_live.py

Run from the backend directory:

    uv run --locked python -m evaluation.cv_adaptor_live --rounds 2

The runner uses an explicitly local Ollama endpoint and synthetic
CV data only.

It is not part of the automated pytest suite.

### 9.1 Configuration

- Ollama version: 0.40.21
- Model: qwen3.5:4b-q4_K_M
- Model ID: d8b0f5e9760c
- Loaded model size: 3.7 GB
- Observed processor allocation: 50% CPU / 50% GPU
- Context window: 4096
- Runner: llamacpp
- Timeout: 12 seconds
- Automatic retries: 0
- Synthetic cases per round: 10
- Requirements per case: 2
- Rounds per experiment: 2

No model was loaded immediately before either experiment.

The evaluation includes explicit skills, learning context,
substring confusion, negation, incomplete degrees, higher degrees,
field matching, partial language proficiency, grade matching
and incompatible grade scales.

Each case also includes an unsupported Rust plus-requirement.

### 9.2 Experimental variants

V1: Original system prompt and JSON serialization.

V2: Shortened system prompt and compact JSON serialization.

The model, timeout, retry policy, response schema, local validation
and evaluation cases remained unchanged.

### 9.3 Results

| Metric | V1 | V2 |
|---|---:|---:|
| Requests | 20 | 20 |
| Successful adaptations | 12 | 7 |
| Timeouts | 8 | 13 |
| Completion rate | 60% | 35% |
| Correct returned assessments | 24/24 | 14/14 |
| End-to-end correct assessments | 24/40 | 14/40 |
| Mean duration (s) | 10.925 | 10.498 |
| Median duration (s) | 11.568 | 12.007 |
| Maximum duration (s) | 12.015 | 12.020 |
| Validated suggestions | 6 | 2 |
| Successful preview checks | 18 | 9 |
| Reported prompt tokens | 5153 | 2067 |
| Reported completion tokens | 1252 | 464 |
| Automatic retries | 0 | 0 |

Round-level completion results:

| Experiment | Round 1 | Round 2 |
|---|---:|---:|
| V1 | 6/10 | 6/10 |
| V2 | 2/10 | 5/10 |

Scenario-level successful adaptations:

| Scenario | V1 | V2 |
|---|---:|---:|
| Explicit skill | 1/2 | 0/2 |
| Learning context | 0/2 | 0/2 |
| Substring confusion | 2/2 | 1/2 |
| Negated skill | 2/2 | 2/2 |
| Incomplete degree | 1/2 | 0/2 |
| Higher degree | 1/2 | 0/2 |
| Matching field | 2/2 | 1/2 |
| Partial language | 0/2 | 0/2 |
| Matching grade | 1/2 | 1/2 |
| Incompatible grade scale | 2/2 | 2/2 |

### 9.4 Interpretation

All completed adaptations returned the expected validated
assessment statuses.

This is not a measurement of unrestricted raw model accuracy.
Invalid assessments are rejected by the local validator, and
unsupported suggestions are filtered.

Timed-out requests count as unsuccessful expected assessments
in the end-to-end evaluation.

Token counts are reported provider usage. Timed-out requests
may have consumed additional unreported computation.

The shorter V2 prompt reduced prompt tokens in comparable
successful cases but did not improve the observed completion rate.

V2 produced five additional timeouts.

The lower mean duration of V2 does not establish an improvement
because unsuccessful requests are included and their durations
are bounded by the timeout.

Runtime variability and incomplete hardware acceleration are
possible contributing factors. Their individual effects were
not independently measured.

V1 was retained because it produced the better observed
completion rate and live suggestion coverage.

Neither experiment establishes production latency acceptance.

### 9.5 Evaluation limitations

- Only ten distinct synthetic CV-opportunity pairs were used.
- Each pair was executed twice per experiment.
- No real student CVs were processed.
- The live runner does not comprehensively measure raw fabrication.
- Live suggestion coverage did not include keyword addition or
  section reordering.
- Those operations were verified separately through deterministic
  automated tests.
- Model loading, prompt processing and generation durations were
  not independently measured.
- No production provider performance claim is made.

## 10. Remaining production integration

The following work remains outside the standalone core:

- Authenticated student identity and CV ownership checks.
- Versioned consent and actual provider-recipient verification.
- Admin feature-switch enforcement.
- Persistent adaptation and suggestion-decision storage.
- Binding to the persisted opportunity ID and revision.
- Monthly allowance reservation and settlement.
- Explicit paid-run confirmation and credit accounting.
- Failure-safe release of accounting reservations.
- Downloadable adapted CV generation.
- Frontend adaptation workflow and bilingual presentation.
- Integrated acceptance, privacy and usability verification.

Relevant coordination issues include #64, #76, #84, #88, #101,
#103, #113, #115 and #119.

Issue #120 must remain open until the complete WBS 4.1 workflow
has been implemented and verified.

## 11. Integration boundary

The standalone core must not be connected to actual student
CV processing until production privacy, authorization,
accounting and persistence safeguards have been implemented.

The core can be reviewed independently while those dependencies
are being developed.

## 12. PR #124 review corrections

Correction and evaluation date: 2026-12-11.

This section supplements the historical implementation and
evaluation records above. Earlier test counts and V1/V2
measurements describe the original implementation.

### 12.1 Contextual evidence grounding

Explicit qualification labels are no longer sufficient on
their own to establish affirmative student qualifications.

The contextual evidence guard conservatively handles:

- Copied opportunity requirements.
- Multiline qualification negation.
- Ambiguous comma-separated negation.
- Example and third-party qualifications.
- Aspirational learning goals.
- Trailing qualification disclaimers.
- Unknown or ambiguous qualification contexts.
- Explicit owner-attributed qualification sections.

Supported learning qualifications remain partial evidence.

Blank lines and ordinary section headings cannot independently
restore a blocked qualification context.

Unsupported evidence cannot authorize highlighting, keyword
addition, rewording or section reordering.

Section reordering is disabled when document context is
ambiguous.

The supported input contract remains conservative. Arbitrary
natural-language CV layouts are not comprehensively understood.
Legitimate qualifications may be omitted when their context
cannot be established safely.

### 12.2 Resource bounds

Resource limits are enforced independently of the AI gateway
timeout.

| Resource | Maximum |
|---|---:|
| CV text characters | 100,000 |
| Requirements | 100 |
| Qualification candidates | 256 |
| Relevant evidence items | 128 |
| Requirement-evidence associations | 512 |
| Requirement identifier characters | 128 |
| Requirement label characters | 1,024 |
| Individual threshold string characters | 256 |
| Threshold collection items | 64 |
| Threshold nesting depth | 8 |
| Threshold nodes | 256 |
| Serialized requirement snapshot bytes | 64,000 |
| Serialized user prompt bytes | 24,000 |

Oversized inputs are rejected rather than silently truncated.

The CV text limit is aligned with the existing private PDF
extraction contract.

Section parsing is reused during evidence construction.
A regression test verifies that twelve relevant evidence
items require only one full section parse.

The prompt byte limit does not guarantee compatibility with
every provider token context window.

### 12.3 Privacy boundary

Requirement data is validated before eligibility matching.

Each supported rule type has an explicit threshold structure.
Unexpected fields, invalid types, unsupported degree levels,
invalid CEFR levels and invalid grade values are rejected.

Contact inspection includes Unicode NFKC normalization,
invisible format-character handling and adjacent string
fragment inspection.

The final serialized outbound payload is inspected before
provider dispatch.

Synthetic outbound-payload tests verify that unrelated names,
addresses, contact information, requirement labels and
unrelated skills are excluded.

Privacy errors do not include the rejected private values.

Automatic AI retries remain disabled.

These safeguards do not constitute comprehensive personal-data
detection. Personal information embedded in valid free-text
qualification values may remain undetected.

Trusted catalogue provenance, actual provider-recipient
authorization, consent enforcement and tracing controls remain
mandatory production integration gates.

### 12.4 Automated regression verification

| Test category | Passing tests |
|---|---:|
| Original dedicated CV Adaptor tests | 178 |
| Contextual grounding regressions | 28 |
| Resource-bound regressions | 27 |
| Privacy boundary regressions | 27 |
| Expanded contextual evaluation | 18 |
| Dedicated total | 278 |
| Related administration tests | 4 |
| Focused regression total | 282 |

The focused regression completed with 282 passed and
392 deselected.

Ruff checks passed after correcting one import-formatting
violation in the new evaluation test file.

All one hundred added regression cases passed.

The offline evaluation additionally verifies rejection of
fabricated affirmative assessments and unauthorized editing
suggestions through the FakeLLM gateway.

These results precede final synchronization with dev and
full integrated backend verification.

### 12.5 Expanded live synthetic evaluation (V3)

The original ten cases were retained.

Ten additional contextual cases were introduced:

1. Copied job requirements.
2. Comma-list negation.
3. Negated keyword context.
4. Copied degree requirement.
5. Third-party language qualification.
6. Aspirational skills.
7. Trailing qualification disclaimer.
8. Explicit owner recovery.
9. Affirmative multiline sections.
10. Explicit learning context.

Each experiment executed twenty cases twice, with two
requirements per case.

Configuration:

- Ollama version: 0.40.21.
- Model: qwen3.5:4b-q4_K_M.
- Model ID: d8b0f5e9760c.
- Observed loaded model size: 3.7 GB.
- Observed processor allocation: 50% CPU / 50% GPU.
- Observed context window: 4096.
- Runner: llamacpp.
- Timeout: 12 seconds.
- Automatic retries: 0.
- Reasoning effort: none.
- Synthetic data only.

The cold-initialized experiment began with no loaded model.

For the warm-initialized experiment, the model was explicitly
preloaded through the local Ollama API. Model residency was
confirmed before and after the experiment.

Neither experiment unloaded the model before every request.
They are sequential experiments with different initial model
residency conditions, not isolated per-request cold-start
and warm-start benchmarks.

Reproduction command:

    uv run --locked python -m evaluation.cv_adaptor_live --model qwen3.5:4b-q4_K_M --suite all --rounds 2

### 12.6 V3 evaluation results

| Metric | Cold-initialized | Warm-initialized |
|---|---:|---:|
| Requests | 40 | 40 |
| Successful adaptations | 20 | 26 |
| Timeouts | 20 | 14 |
| Completion rate | 50% | 65% |
| Correct returned assessments | 40/40 | 52/52 |
| End-to-end correct assessments | 40/80 | 52/80 |
| End-to-end accuracy | 50% | 65% |
| Mean duration (s) | 10.784 | 10.789 |
| Median duration (s) | 11.704 | 11.331 |
| Maximum duration (s) | 12.033 | 12.018 |
| Validated suggestions | 0 | 6 |
| Successful preview checks | 20 | 32 |
| Reported prompt tokens | 8262 | 10896 |
| Reported completion tokens | 1746 | 2477 |
| Automatic retries | 0 | 0 |

Suite-level completion:

| Suite | Cold-initialized | Warm-initialized |
|---|---:|---:|
| Original cases | 6/20 | 9/20 |
| Contextual cases | 14/20 | 17/20 |
| Overall | 20/40 | 26/40 |

Contextual scenario completion:

| Scenario | Cold-initialized | Warm-initialized |
|---|---:|---:|
| Copied job requirements | 2/2 | 2/2 |
| Comma-list negation | 2/2 | 2/2 |
| Negated keyword context | 2/2 | 2/2 |
| Copied degree | 2/2 | 2/2 |
| Third-party language | 2/2 | 2/2 |
| Aspirational skills | 2/2 | 2/2 |
| Trailing disclaimer | 2/2 | 2/2 |
| Explicit owner recovery | 0/2 | 1/2 |
| Affirmative sections | 0/2 | 1/2 |
| Explicit learning | 0/2 | 1/2 |

### 12.7 Interpretation and limitations

All completed adaptations returned the expected validated
assessment statuses.

All seven adversarial contextual missing-qualification
scenarios completed correctly in both experiments.

Across both experiments, all forty missing-primary-assessment
requests completed successfully. Only six of forty requests
with met or partly met primary assessments completed.

The warm-initialized experiment improved completion by
fifteen percentage points. However, the mean duration remained
approximately unchanged.

The individual effects of model loading, hardware acceleration,
prompt processing and response generation were not isolated.

The warm-initialized experiment produced five validated
highlight suggestions and one validated keyword addition.

Live section reordering and rewording coverage was not
observed in V3. These operations remain covered by
deterministic automated tests.

Successful-output accuracy must not be interpreted as
unrestricted raw model accuracy.

Unsupported model assessments are rejected, and unsupported
suggestions are filtered before presentation to the student.

Timeouts remain unsuccessful end-to-end outcomes.
Reported token counts may exclude computation consumed by
timed-out requests.

The original model, system prompt, timeout and zero-retry
policy are retained.

These experiments establish neither production latency
acceptance nor comprehensive no-fabrication guarantees for
arbitrary real-world CVs.

### 12.8 Remaining integration gates

The standalone correction does not complete WBS-4.1.

Production activation remains conditional on:

- Authenticated identity and current CV ownership.
- Current CV, opportunity and consent revisions.
- Actual AI provider and tracing authorization.
- Admin feature-switch enforcement.
- Monthly allowance and explicit paid-run accounting.
- Exactly-once settlement after a valid durable adaptation.
- Failure-safe reservation release.
- Erasure and stale-adaptation invalidation.
- Accepted-only downloadable CV generation.
- Original PDF preservation when all suggestions are rejected.
- Integrated frontend and bilingual acceptance verification.

Shared gateway error-sanitization work remains coordinated
through issue #119.

Issue #120 remains open pending complete workflow integration
and acceptance.

### 12.9 Final contextual regression review

The final source review identified two additional contextual
grounding defects:

- Retrospective qualification disclaimers separated from
  earlier evidence by blank lines.
- Legitimate technical skill names containing the word
  "learning", including Machine Learning and Deep Learning.

The contextual guard was corrected to handle the tested
retrospective disclaimer patterns and distinguish recognized
technical learning terminology from aspirational annotations.

Explicit learning qualifications remain partial evidence.

Ten additional regression cases were introduced.

The initial RED execution produced seven failures and
thirty-one passing contextual tests.

Following the correction, all thirty-eight contextual
tests passed.

Final pre-synchronization verification:

| Test category | Passing tests |
|---|---:|
| Original dedicated CV Adaptor tests | 178 |
| Contextual grounding regressions | 38 |
| Resource-bound regressions | 27 |
| Privacy boundary regressions | 27 |
| Expanded contextual evaluation | 18 |
| Dedicated total | 288 |
| Related administration tests | 4 |
| Focused regression total | 292 |

Focused regression duration: 2.64 seconds.

Ruff lint and staged whitespace checks passed.

A total of 110 regression cases were added during the
PR #124 correction session.

The V3 live evaluation measurements in Sections 12.5-12.7
precede these final contextual corrections. All existing
offline evaluation fixtures continued to pass after the
correction.

No additional live-model measurements are claimed for
this final revision.

The contextual guard remains conservative and does not
establish comprehensive interpretation of arbitrary
natural-language CVs.

### 12.10 Final integrated verification

Verification date: 2026-12-11.

- Review correction commit: 3f5e07f.
- Integration merge commit: 1cd256f.
- Integrated origin/dev commit: 662e3b3.
- Merge conflicts: none.
- Working tree after verification: clean.

The updated development branch includes the grounded CV
Summary core, shared bilingual UI shell, authentication
primitives, pending registration, email delivery corrections
and additional labelled evaluation datasets.

Backend dependencies were synchronized from the updated
lockfile using Python 3.13.6 and uv.

| Backend verification | Result |
|---|---|
| Ruff lint | Passed |
| Ruff formatting | 133 files formatted |
| Focused CV Adaptor regression | 292 passed |
| Focused regression duration | 2.93 s |
| Standard backend suite | 835 passed, 6 skipped |
| Standard backend duration | 9.91 s |
| PostgreSQL-enabled backend suite | 841 passed, 0 skipped |
| PostgreSQL-enabled duration | 54.50 s |

The six PostgreSQL-dependent tests were executed against
temporary databases using the local Compose PostgreSQL
service and rebuilt migration image.

These tests verify existing database infrastructure, not
production CV Adaptor persistence or accounting acceptance.

Frontend verification used Node.js 22.23.5, npm 10.9.9
and Next.js 16.4.6.

| Frontend verification | Result |
|---|---|
| Locked dependency installation | Passed |
| ESLint | Passed |
| TypeScript before production build | Passed |
| Automated test files | 9 passed |
| Automated tests | 66 passed |
| Test duration | 7.82 s |
| Production build | Passed |
| Clean production build | Passed |
| TypeScript after production build | Passed |
| Production-only npm audit | 0 vulnerabilities reported |

The complete npm dependency audit reported eight vulnerabilities
(seven moderate and one critical). Inherited dependency maintenance
remains coordinated separately under issue #118.

The combined local backend and frontend suites completed
907 automated tests without failures or skips.

Docker verification used Docker Engine 27.2.0 with the
Linux container environment.

| Docker build | Result | Duration |
|---|---|---:|
| Migration service | Passed | 14.9 s |
| Backend test target | Passed | 46.9 s |
| Frontend test target | Passed (cached) | 4.3 s |
| Backend production image | Passed | 12.3 s |
| Frontend production image | Passed | 31.9 s |

The backend Docker test layer executed again. The frontend
Docker test target reused previously successful cached layers.

The compact Docker output did not report individual container
test counts. Local automated test counts are recorded separately.

Final Git whitespace checks passed. Before this verification
documentation commit, the feature branch was six commits ahead
and zero commits behind the fetched origin/dev.

These results support renewed review of the standalone core.
They do not establish acceptance of the complete production
CV Adaptor workflow.

### 12.11 AI-assisted development disclosure

ChatGPT GPT-6.2 assisted with review interpretation, source
inspection, regression test design, contextual qualification
validation, resource limits, privacy checks, evaluation
extension and documentation preparation.

Ahmet Yusuf Kurukiz executed and inspected the local changes,
observed RED/GREEN test results, ran the synthetic evaluations,
performed branch synchronization and completed local automated
and Docker verification.

The final source review identified additional contextual
defects involving retrospective disclaimers and technical
learning terminology. These were corrected and independently
regression-tested in the local environment.

No real student CV data was used in the live evaluations.

No unmeasured human effort duration or AI token consumption
is claimed in this record.

Production privacy, provider authorization, latency,
persistence, accounting and downloadable CV acceptance
remain outstanding integration requirements under #120.

## Retrospective ownership correction (2026-12-11)

Follow-up to the renewed review of commit `44c70f9`:

https://github.com/yalcinfu22/SynapseITU/pull/124#pullrequestreview-6296083539

Explicit retrospective ownership denials now invalidate previously
collected qualification evidence, even when separated by blank lines.

The conservative context rule recognizes supported English and Turkish
ownership-denial statements, including third-party attribution and
ASCII Turkish variants. It clears preceding support when the affected
scope cannot safely be isolated, blocks further unsupported evidence
and disables section reordering.

A prospective job-requirement heading does not by itself invalidate
unrelated earlier affirmative qualifications.

Regression coverage includes evidence extraction, assessment validation,
editing permissions and fabricated-preview rejection. Exact Turkish
Unicode inputs were verified independently of terminal encoding.

| Verification | Observed result |
| --- | --- |
| Expanded RED | 12 failed, 6 existing controls passed |
| Targeted GREEN | 18 passed; 0.14 s |
| Complete contextual grounding tests | 50 passed; 0.17 s |
| Focused CV Adaptor regression | 304 passed; 4.08 s |
| Complete standard backend regression | 847 passed, 6 skipped; 12.25 s |
| Ruff lint and formatting | Passed; 133 files |
| Git whitespace check | Passed |

The six skipped cases require the optional PostgreSQL test environment.
This correction adds 12 regression cases, bringing the cumulative
review-correction count to 122.

The ownership rule is deliberately conservative and is not a general
semantic attribution parser. Unsupported wording and ambiguous source
contexts remain limitations of the standalone input contract.

No new live-model evaluation, PostgreSQL-enabled run or Docker build
was performed for this narrow correction. Earlier results remain
historical evidence for their respective tested revisions.

The existing production activation gates remain unchanged.

AI usage (WBS-16.5): ChatGPT GPT-6.2 assisted with regression design,
the scoped context correction and verification documentation. The
contributor executed and inspected the local verification results.
The initial PowerShell Turkish-text encoding concern was corrected
using verified Unicode escapes. Exact token usage was not recorded.
