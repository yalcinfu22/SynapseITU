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
