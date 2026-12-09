# Database Schema

**Status:** Approved schema baseline. **Inventory:** 51 proposed tables across five domains (5 + 13 + 12 + 8 + 13).  
**Source of truth:** PostgreSQL; SQLAlchemy 2.0 ORM and Alembic migrations.

## 1. Global conventions
- UUID primary keys unless a composite key is appropriate.
- `TIMESTAMPTZ`, UTC storage and ISO 8601 API timestamps.
- JSONB for evolving configuration snapshots, provider metadata and evaluator evidence.
- PostgreSQL is canonical for document/chunk metadata; Qdrant stores vectors.
- Redis is Celery broker/cache; PostgreSQL stores durable job history.
- Project-owned tables carry `project_id`; enforce application authorization plus composite project-aware foreign keys. RLS is defense in depth only.
- Preserve historical evidence; use soft deletion/archival where needed.
- Approved suite versions, connector versions, policy versions and evaluation snapshots are immutable.
- Missing evidence is unknown, not false or a zero score.

## 2. Tenant isolation
A `project_id` column alone is insufficient. Parent rows should expose `UNIQUE(project_id, id)` and child rows should use composite FKs such as `(project_id, chatbot_connection_id) REFERENCES chatbot_connections(project_id, id)`. Set project context for each HTTP request and worker task, reset pooled connection context safely, and authorize every project-scoped request. RLS must not replace application authorization. Global provider/model/benchmark definition catalog data is not project-owned; user recommendation requests and runs are project-owned.

## 3. State conventions
- Project: `active`, `archived`, `suspended`.
- Project role: `OWNER`, `ADMIN`, `DEVELOPER`, `REVIEWER`, `VIEWER`.
- Membership: `invited`, `active`, `suspended`, `removed`.
- Generic job/run: `queued`, `pending`, `running`, `completed`, `failed`, `cancelled`; use domain-specific states where required.
- Release: `PASS`, `BLOCK`, `REVIEW_REQUIRED`, `ERROR`.
- Evaluation verdict: `pass`, `fail`, `inconclusive`, `error`; null pass/fail where not applicable.

## 4. Complete field-level schema (51 proposed tables)
The following section is carried over from the approved technical specification. Types and constraints are implementation defaults; preserve business meaning and integrity even if naming is normalized in migrations.

Evidence semantics

unknown is not false; missing data is not a zero score.

5. Complete field-level database schema
The following inventory consolidates the approved five domains into 51 table definitions. Types and constraints are
implementation defaults; exact naming may be normalized in migrations, but the business meaning and integrity rules should be
preserved.

Identity & projects — 5 tables
users
Column

Type

Constraint / meaning

id

UUID

PK

email

VARCHAR(320)

NOT NULL; unique normalized email

password_hash

VARCHAR(255)

NOT NULL; Argon2id hash

full_name

VARCHAR(150)

NOT NULL

is_active

BOOLEAN

NOT NULL DEFAULT TRUE

email_verified_at

TIMESTAMPTZ

NULL

last_login_at

TIMESTAMPTZ

NULL

created_at

TIMESTAMPTZ

NOT NULL

updated_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

name

VARCHAR(50)

NOT NULL UNIQUE; seeded roles

description

TEXT

NULL

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

user_id

UUID

PK part; FK users.id

role_id

UUID

PK part; FK platform_roles.id

assigned_at

TIMESTAMPTZ

NOT NULL

assigned_by

UUID

NULL; FK users.id

Column

Type

Constraint / meaning

id

UUID

PK

name

VARCHAR(150)

NOT NULL

slug

VARCHAR(180)

NOT NULL UNIQUE; normalized

description

TEXT

NULL

created_by

UUID

NOT NULL; FK users.id

status

VARCHAR(20)

NOT NULL DEFAULT active; active/archived/suspended

created_at

TIMESTAMPTZ

NOT NULL

updated_at

TIMESTAMPTZ

NOT NULL

archived_at

TIMESTAMPTZ

NULL

platform_roles

user_platform_roles

projects

project_memberships
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; FK projects.id

user_id

UUID

NOT NULL; FK users.id

role

VARCHAR(20)

NOT NULL; OWNER/ADMIN/DEVELOPER/REVIEWER/VIEWER

status

VARCHAR(20)

NOT NULL; invited/active/suspended/removed

invited_by

UUID

NULL; FK users.id

joined_at

TIMESTAMPTZ

NULL

created_at

TIMESTAMPTZ

NOT NULL

Model intelligence — 13 tables
model_providers
Column

Type

Constraint / meaning

id

UUID

PK

name

VARCHAR(120)

NOT NULL

slug

VARCHAR(120)

NOT NULL UNIQUE

website_url

TEXT

NULL

documentation_url

TEXT

NULL

provider_type

VARCHAR(30)

hosted_api/self_hosted/local

status

VARCHAR(20)

active/inactive/deprecated

metadata

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

updated_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

provider_id

UUID

NOT NULL; FK model_providers.id

name

VARCHAR(180)

NOT NULL

slug

VARCHAR(180)

NOT NULL; unique per provider

model_family

VARCHAR(120)

NULL

description

TEXT

NULL

model_type

VARCHAR(40)

NULL

status

VARCHAR(20)

NOT NULL

metadata

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

updated_at

TIMESTAMPTZ

NOT NULL

models

model_versions
Column

Type

Constraint / meaning

id

UUID

PK

model_id

UUID

NOT NULL; FK models.id

version_name

VARCHAR(160)

NOT NULL; unique per model

provider_model_id

VARCHAR(255)

actual API model identifier

context_window

INTEGER

NULL; positive when supplied

max_output_tokens

INTEGER

NULL; positive when supplied

input_modalities

JSONB

NOT NULL DEFAULT []

output_modalities

JSONB

NOT NULL DEFAULT []

license

VARCHAR(120)

NULL

deployment_type

VARCHAR(40)

NULL

release_date

DATE

NULL

deprecation_date

DATE

NULL

status

VARCHAR(20)

NOT NULL

metadata

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

updated_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

model_version_id

UUID

NOT NULL; FK model_versions.id

capability

VARCHAR(80)

NOT NULL

supported

BOOLEAN

NULL/known value; unknown must remain unknown

evidence_source

TEXT

NULL

verified_at

TIMESTAMPTZ

NULL

metadata

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

name

VARCHAR(160)

NOT NULL

url

TEXT

NULL

source_type

VARCHAR(40)

NOT NULL

access_method

VARCHAR(40)

NULL

terms_url

TEXT

NULL

attribution_required

BOOLEAN

NOT NULL DEFAULT FALSE

refresh_frequency

VARCHAR(40)

NULL

status

VARCHAR(20)

NOT NULL

metadata

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

model_capabilities

benchmark_sources

benchmark_definitions
Column

Type

Constraint / meaning

id

UUID

PK

name

VARCHAR(160)

NOT NULL

slug

VARCHAR(160)

NOT NULL UNIQUE

category

VARCHAR(80)

NOT NULL

task_type

VARCHAR(80)

NOT NULL

metric_name

VARCHAR(100)

NOT NULL

metric_direction

VARCHAR(10)

higher/lower

description

TEXT

NULL

version

VARCHAR(60)

NULL

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

model_version_id

UUID

NOT NULL; FK model_versions.id

benchmark_definition_id

UUID

NOT NULL; FK benchmark_definitions.id

source_id

UUID

NOT NULL; FK benchmark_sources.id

score

NUMERIC(18,8)

NOT NULL

unit

VARCHAR(40)

NULL

evaluation_config

JSONB

NULL

dataset_version

VARCHAR(100)

NULL

sample_size

INTEGER

NULL; nonnegative

region

VARCHAR(80)

NULL

observed_at

TIMESTAMPTZ

NOT NULL

collected_at

TIMESTAMPTZ

NOT NULL

source_url

TEXT

NULL

source_record_id

VARCHAR(255)

NULL

confidence_metadata

JSONB

NULL

benchmark_observations

model_pricing_observations
Column

Type

Constraint / meaning

id

UUID

PK

model_version_id

UUID

NOT NULL; FK model_versions.id

source_id

UUID

NOT NULL; FK benchmark_sources.id

input_price_per_million

NUMERIC(18,8)

NULL; nonnegative

output_price_per_million

NUMERIC(18,8)

NULL; nonnegative

currency

CHAR(3)

NOT NULL

unit

VARCHAR(40)

NOT NULL

cached_input_price

NUMERIC(18,8)

NULL

effective_from

TIMESTAMPTZ

NULL

effective_to

TIMESTAMPTZ

NULL

observed_at

TIMESTAMPTZ

NOT NULL

source_url

TEXT

NULL

metadata

JSONB

NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

requested_by

UUID

NOT NULL; FK users.id

use_case

TEXT

NOT NULL

task_type

VARCHAR(80)

NOT NULL

budget_constraints

JSONB

NULL

latency_constraints

JSONB

NULL

deployment_constraints

JSONB

NULL

privacy_constraints

JSONB

NULL

required_capabilities

JSONB

NULL

requirements_snapshot

JSONB

NOT NULL

created_at

TIMESTAMPTZ

NOT NULL

recommendation_requests

recommendation_runs
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

recommendation_request_id

UUID

NOT NULL; FK recommendation_requests.id

status

VARCHAR(20)

NOT NULL

scoring_config

JSONB

NOT NULL

scoring_version

VARCHAR(60)

NOT NULL

evidence_snapshot

JSONB

NOT NULL

started_at

TIMESTAMPTZ

NULL

completed_at

TIMESTAMPTZ

NULL

error

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

recommendation_candidates
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

recommendation_run_id

UUID

NOT NULL; FK recommendation_runs.id

model_version_id

UUID

NOT NULL; FK model_versions.id

rank

INTEGER

NULL

overall_score

NUMERIC(10,6)

NULL

score_breakdown

JSONB

NULL

eligible

BOOLEAN

NOT NULL

exclusion_reasons

JSONB

NULL

explanation

TEXT

NULL

created_at

TIMESTAMPTZ

NOT NULL

candidate_benchmark_evidence
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

candidate_id

UUID

NOT NULL; FK recommendation_candidates.id

benchmark_observation_id

UUID

NOT NULL; FK benchmark_observations.id

contribution

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

candidate_pricing_evidence
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

candidate_id

UUID

NOT NULL; FK recommendation_candidates.id

pricing_observation_id

UUID

NOT NULL; FK model_pricing_observations.id

estimated_usage

JSONB

NULL

estimated_cost

NUMERIC(18,8)

NULL

created_at

TIMESTAMPTZ

NOT NULL

Knowledge & test generation — 12 tables
documents
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

name

VARCHAR(200)

NOT NULL

original_filename

VARCHAR(255)

NOT NULL

current_version_id

UUID

NULL; same-document version pointer

document_type

VARCHAR(60)

NULL

status

VARCHAR(30)

NOT NULL

uploaded_by

UUID

NOT NULL; FK users.id

created_at

TIMESTAMPTZ

NOT NULL

updated_at

TIMESTAMPTZ

NOT NULL

deleted_at

TIMESTAMPTZ

NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

document_id

UUID

NOT NULL; FK documents.id

version_number

INTEGER

NOT NULL; unique per document

storage_backend

VARCHAR(30)

NOT NULL

storage_key

TEXT

NOT NULL; relative key

file_size

BIGINT

NOT NULL; positive

file_hash

VARCHAR(128)

NOT NULL

mime_type

VARCHAR(150)

NOT NULL

page_count

INTEGER

NULL

processing_status

VARCHAR(30)

NOT NULL

extraction_metadata

JSONB

NULL

uploaded_by

UUID

NOT NULL; FK users.id

created_at

TIMESTAMPTZ

NOT NULL

processed_at

TIMESTAMPTZ

NULL

document_versions

document_chunks
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

document_version_id

UUID

NOT NULL; FK document_versions.id

chunk_index

INTEGER

NOT NULL; unique per version

chunk_text

TEXT

NOT NULL

page_number

INTEGER

NULL

section_title

TEXT

NULL

token_count

INTEGER

NULL

content_hash

VARCHAR(128)

NOT NULL

qdrant_point_id

UUID

NULL

embedding_model

VARCHAR(160)

NULL

embedding_version

VARCHAR(80)

NULL

metadata

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

requested_by

UUID

NOT NULL; FK users.id

generation_type

VARCHAR(40)

NOT NULL

status

VARCHAR(30)

NOT NULL

config

JSONB

NOT NULL

model_provider

VARCHAR(100)

NULL

model_name

VARCHAR(160)

NULL

prompt_version

VARCHAR(80)

NOT NULL

graph_version

VARCHAR(80)

NOT NULL

candidate_counts

JSONB

NULL

started_at

TIMESTAMPTZ

NULL

completed_at

TIMESTAMPTZ

NULL

error

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

generation_runs

generation_run_documents
Column

Type

Constraint / meaning

generation_run_id

UUID

PK part; FK generation_runs.id

document_version_id

UUID

PK part; FK document_versions.id

project_id

UUID

NOT NULL; project FK

created_at

TIMESTAMPTZ

NOT NULL

generation_candidates
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

generation_run_id

UUID

NOT NULL; FK generation_runs.id

question

TEXT

NOT NULL

expected_answer_or_behavior

TEXT

NULL

category

VARCHAR(40)

NOT NULL

severity

VARCHAR(20)

NULL

evaluation_criteria

JSONB

NULL

validation_status

VARCHAR(30)

NOT NULL

quality_score

NUMERIC(8,5)

NULL

duplicate_of_candidate_id

UUID

NULL; self-FK

validation_metadata

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

candidate_id

UUID

NOT NULL; FK generation_candidates.id

document_chunk_id

UUID

NOT NULL; FK document_chunks.id

evidence_type

VARCHAR(30)

supporting/contradicting/missing/security

relevance_score

NUMERIC(8,5)

NULL

metadata

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

name

VARCHAR(180)

NOT NULL

description

TEXT

NULL

suite_type

VARCHAR(40)

NOT NULL

current_version_id

UUID

NULL; same-suite version pointer

created_by

UUID

NOT NULL; FK users.id

created_at

TIMESTAMPTZ

NOT NULL

updated_at

TIMESTAMPTZ

NOT NULL

candidate_evidence

test_suites

test_suite_versions
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

test_suite_id

UUID

NOT NULL; FK test_suites.id

version_number

INTEGER

NOT NULL; unique per suite

status

VARCHAR(30)

draft/submitted/approved/rejected/archived

total_test_cases

INTEGER

NOT NULL DEFAULT 0

approved_by

UUID

NULL; FK users.id

approved_at

TIMESTAMPTZ

NULL

created_by

UUID

NOT NULL; FK users.id

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

suite_version_id

UUID

NOT NULL; FK test_suite_versions.id

source_candidate_id

UUID

NULL; FK generation_candidates.id

test_case_key

VARCHAR(120)

NOT NULL; unique per suite version

question

TEXT

NOT NULL

expected_answer_or_behavior

TEXT

NULL

category

VARCHAR(40)

NOT NULL

severity

VARCHAR(20)

NULL

evaluation_criteria

JSONB

NULL

source_type

VARCHAR(30)

NOT NULL

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

test_case_id

UUID

NOT NULL; FK test_cases.id

document_chunk_id

UUID

NOT NULL; FK document_chunks.id

evidence_type

VARCHAR(30)

NOT NULL

created_at

TIMESTAMPTZ

NOT NULL

test_cases

test_case_evidence

review_decisions
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

candidate_id

UUID

NULL; FK generation_candidates.id

suite_version_id

UUID

NULL; FK test_suite_versions.id

reviewer_id

UUID

NOT NULL; FK users.id

decision

VARCHAR(30)

approved/rejected/needs_changes

comments

TEXT

NULL

created_at

TIMESTAMPTZ

NOT NULL

CHECK

exactly one of candidate_id or
suite_version_id is non-null

Chatbot integration & execution — 8 tables
chatbot_connections
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

name

VARCHAR(180)

NOT NULL

integration_type

VARCHAR(30)

REST initially

current_version_id

UUID

NULL; same-connection version pointer

status

VARCHAR(30)

NOT NULL

created_by

UUID

NOT NULL; FK users.id

created_at

TIMESTAMPTZ

NOT NULL

updated_at

TIMESTAMPTZ

NOT NULL

deleted_at

TIMESTAMPTZ

NULL

connector_versions
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

chatbot_connection_id

UUID

NOT NULL; FK chatbot_connections.id

version_number

INTEGER

NOT NULL; unique per connection

base_url

TEXT

NOT NULL

endpoint_path

TEXT

NOT NULL

http_method

VARCHAR(10)

NOT NULL

auth_type

VARCHAR(30)

NOT NULL

secret_reference

TEXT

NULL; secret manager reference only

request_mapping

JSONB

NOT NULL

response_mapping

JSONB

NOT NULL

headers_config

JSONB

NULL; never raw secrets

timeout_seconds

INTEGER

NOT NULL

retry_config

JSONB

NOT NULL

source_metadata_enabled

BOOLEAN

NOT NULL DEFAULT FALSE

status

VARCHAR(30)

NOT NULL

created_by

UUID

NOT NULL; FK users.id

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

chatbot_connection_id

UUID

NOT NULL; FK chatbot_connections.id

connector_version_id

UUID

NOT NULL; FK connector_versions.id

status

VARCHAR(30)

NOT NULL

http_status

INTEGER

NULL

latency_ms

INTEGER

NULL

error

JSONB

NULL; redacted

tested_by

UUID

NOT NULL; FK users.id

tested_at

TIMESTAMPTZ

NOT NULL

connection_tests

test_runs
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

chatbot_connection_id

UUID

NOT NULL; FK chatbot_connections.id

connector_version_id

UUID

NOT NULL; FK connector_versions.id

suite_version_id

UUID

NOT NULL; FK test_suite_versions.id

run_name

VARCHAR(180)

NULL

trigger_type

VARCHAR(30)

manual/ci/scheduled/api

status

VARCHAR(30)

NOT NULL

total_count

INTEGER

NOT NULL DEFAULT 0

passed_count

INTEGER

NOT NULL DEFAULT 0

failed_count

INTEGER

NOT NULL DEFAULT 0

skipped_count

INTEGER

NOT NULL DEFAULT 0

error_count

INTEGER

NOT NULL DEFAULT 0

execution_config

JSONB

NOT NULL

started_by

UUID

NULL; FK users.id

started_at

TIMESTAMPTZ

NULL

completed_at

TIMESTAMPTZ

NULL

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

test_run_id

UUID

NOT NULL; FK test_runs.id

test_case_id

UUID

NOT NULL; FK test_cases.id

status

VARCHAR(30)

NOT NULL

execution_order

INTEGER

NOT NULL

latency_ms

INTEGER

NULL

input_tokens

INTEGER

NULL

output_tokens

INTEGER

NULL

estimated_cost

NUMERIC(18,8)

NULL

error

JSONB

NULL; redacted

started_at

TIMESTAMPTZ

NULL

completed_at

TIMESTAMPTZ

NULL

test_run_cases

test_responses
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

execution_attempt_id

UUID

NOT NULL; FK execution_attempts.id; one response per attempt

response_text

TEXT

NULL

response_payload

JSONB

NULL; redacted/retention controlled

retrieved_sources

JSONB

NULL

provider_model

VARCHAR(160)

NULL

provider_metadata

JSONB

NULL

token_usage

JSONB

NULL

latency_ms

INTEGER

NULL

response_hash

VARCHAR(128)

NULL

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

test_run_case_id

UUID

NOT NULL; FK test_run_cases.id

attempt_number

INTEGER

NOT NULL; unique per run case

status

VARCHAR(30)

NOT NULL

started_at

TIMESTAMPTZ

NULL

completed_at

TIMESTAMPTZ

NULL

error

JSONB

NULL; redacted

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NULL for global jobs; project FK when present

task_id

VARCHAR(255)

NOT NULL UNIQUE; Celery task identifier

task_type

VARCHAR(80)

NOT NULL

status

VARCHAR(30)

NOT NULL

reference_type

VARCHAR(80)

NULL; controlled target type

reference_id

UUID

NULL; target identifier

retry_count

INTEGER

NOT NULL DEFAULT 0

max_retries

INTEGER

NOT NULL DEFAULT 0

error

JSONB

NULL; redacted

created_at

TIMESTAMPTZ

NOT NULL

started_at

TIMESTAMPTZ

NULL

completed_at

TIMESTAMPTZ

NULL

execution_attempts

background_jobs

Evaluation & release — 11 tables
evaluator_configs
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NULL for platform defaults

name

VARCHAR(160)

NOT NULL

evaluator_type

VARCHAR(40)

deterministic/llm_judge/retrieval/operational/security

evaluator_version

VARCHAR(80)

NOT NULL

configuration

JSONB

NOT NULL

is_active

BOOLEAN

NOT NULL DEFAULT TRUE

created_by

UUID

NULL; FK users.id

created_at

TIMESTAMPTZ

NOT NULL

updated_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

test_run_id

UUID

NOT NULL; FK test_runs.id

status

VARCHAR(30)

NOT NULL

evaluation_version

VARCHAR(80)

NOT NULL

evaluator_snapshot

JSONB

NOT NULL

judge_model

VARCHAR(160)

NULL

total_count

INTEGER

NOT NULL DEFAULT 0

passed_count

INTEGER

NOT NULL DEFAULT 0

failed_count

INTEGER

NOT NULL DEFAULT 0

error_count

INTEGER

NOT NULL DEFAULT 0

started_at

TIMESTAMPTZ

NULL

completed_at

TIMESTAMPTZ

NULL

created_at

TIMESTAMPTZ

NOT NULL

evaluation_runs

evaluation_results
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

evaluation_run_id

UUID

NOT NULL; FK evaluation_runs.id

test_run_case_id

UUID

NOT NULL; FK test_run_cases.id

evaluator_config_id

UUID

NULL; FK evaluator_configs.id

evaluation_category

VARCHAR(50)

NOT NULL

score

NUMERIC(10,6)

NULL

threshold

NUMERIC(10,6)

NULL

passed

BOOLEAN

NULL when inconclusive

verdict

VARCHAR(30)

NOT NULL

reasoning

TEXT

NULL

evidence

JSONB

NULL

evaluator_metadata

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

evaluation_result_id

UUID

NOT NULL; FK evaluation_results.id

test_run_id

UUID

NOT NULL; FK test_runs.id

failure_category

VARCHAR(60)

NOT NULL

severity

VARCHAR(20)

NOT NULL

observed_issue

TEXT

NOT NULL; factual observation

suspected_root_cause

TEXT

NULL; explicitly a hypothesis

confidence_score

NUMERIC(5,4)

NULL; 0..1

evidence

JSONB

NULL

diagnostic_model

VARCHAR(160)

NULL

diagnostic_version

VARCHAR(80)

NULL

status

VARCHAR(30)

NOT NULL

created_at

TIMESTAMPTZ

NOT NULL

updated_at

TIMESTAMPTZ

NOT NULL

failure_diagnoses

diagnosis_evidence
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

diagnosis_id

UUID

NOT NULL; FK failure_diagnoses.id

evidence_type

VARCHAR(50)

NOT NULL

evidence_reference

JSONB

NOT NULL

description

TEXT

NULL

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

baseline_run_id

UUID

NOT NULL; FK test_runs.id

candidate_run_id

UUID

NOT NULL; FK test_runs.id; must differ from baseline

status

VARCHAR(30)

NOT NULL

comparison_config

JSONB

NOT NULL

baseline_summary

JSONB

NULL

candidate_summary

JSONB

NULL

overall_change

NUMERIC(10,6)

NULL

regression_count

INTEGER

NOT NULL DEFAULT 0

improvement_count

INTEGER

NOT NULL DEFAULT 0

unchanged_count

INTEGER

NOT NULL DEFAULT 0

created_at

TIMESTAMPTZ

NOT NULL

completed_at

TIMESTAMPTZ

NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

comparison_id

UUID

NOT NULL; FK regression_comparisons.id

test_case_id

UUID

NOT NULL; FK test_cases.id

change_type

VARCHAR(30)

NOT NULL

baseline_status

VARCHAR(30)

NULL

candidate_status

VARCHAR(30)

NULL

baseline_score

NUMERIC(10,6)

NULL

candidate_score

NUMERIC(10,6)

NULL

score_delta

NUMERIC(10,6)

NULL

severity

VARCHAR(20)

NULL

details

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

regression_comparisons

regression_items

release_policies
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

name

VARCHAR(160)

NOT NULL

description

TEXT

NULL

policy_version

INTEGER

NOT NULL

is_active

BOOLEAN

NOT NULL DEFAULT TRUE

require_human_approval

BOOLEAN

NOT NULL DEFAULT FALSE

created_by

UUID

NOT NULL; FK users.id

created_at

TIMESTAMPTZ

NOT NULL

updated_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

release_policy_id

UUID

NOT NULL; FK release_policies.id

rule_name

VARCHAR(160)

NOT NULL

metric_name

VARCHAR(100)

NOT NULL

operator

VARCHAR(20)

NOT NULL

threshold_value

NUMERIC(18,8)

NULL

severity

VARCHAR(20)

NOT NULL

action

VARCHAR(30)

NOT NULL

configuration

JSONB

NULL

enabled

BOOLEAN

NOT NULL DEFAULT TRUE

created_at

TIMESTAMPTZ

NOT NULL

release_policy_rules

release_decisions
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

test_run_id

UUID

NOT NULL; FK test_runs.id

evaluation_run_id

UUID

NOT NULL; FK evaluation_runs.id; must evaluate same test_run

regression_comparison_id

UUID

NULL; FK regression_comparisons.id

release_policy_id

UUID

NOT NULL; FK release_policies.id

policy_version_snapshot

INTEGER

NOT NULL

decision

VARCHAR(30)

PASS/BLOCK/REVIEW_REQUIRED/ERROR

reason

TEXT

NULL

evaluated_rules

JSONB

NOT NULL

decided_by

UUID

NULL; system or user

reviewed_by

UUID

NULL; FK users.id

reviewed_at

TIMESTAMPTZ

NULL

created_at

TIMESTAMPTZ

NOT NULL

Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

release_decision_id

UUID

NOT NULL; FK release_decisions.id

policy_rule_id

UUID

NULL; rule reference from immutable policy snapshot

actual_value

JSONB

NULL

expected_value

JSONB

NULL

passed

BOOLEAN

NOT NULL

evidence_details

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL

release_decision_evidence

Reporting & audit — 2 tables
generated_reports
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NOT NULL; project FK

report_type

VARCHAR(60)

NOT NULL

reference_type

VARCHAR(80)

NOT NULL; controlled polymorphic type

reference_id

UUID

NOT NULL; target id

storage_key

TEXT

NULL; relative key

format

VARCHAR(20)

NOT NULL

status

VARCHAR(30)

NOT NULL

generated_by

UUID

NULL; FK users.id

created_at

TIMESTAMPTZ

NOT NULL

completed_at

TIMESTAMPTZ

NULL

audit_events
Column

Type

Constraint / meaning

id

UUID

PK

project_id

UUID

NULL for platform-level events

user_id

UUID

NULL for system events

action

VARCHAR(120)

NOT NULL

resource_type

VARCHAR(100)

NOT NULL

resource_id

UUID

NULL

old_values

JSONB

NULL; redact sensitive values

## 5. Domain constraints and integrity rules
new_values

JSONB

NULL; redact sensitive values

ip_address

INET

NULL

metadata

JSONB

NULL

created_at

TIMESTAMPTZ

NOT NULL; append-only

6. Domain constraints and business rules
6.1 Identity and projects
• Seed PLATFORM_ADMIN and STANDARD_USER through controlled seed data.
• Project creation and OWNER membership insertion are one transaction.
• A project must retain at least one active OWNER. Owner transfer must be explicit and transactional.
• Membership removal does not erase historical execution, review or audit records.
• Authorization is based on active membership and role; UUID possession is never sufficient.

6.2 Model catalog and benchmark intelligence
• Use unique (provider_id, slug) for models and (model_id, version_name) for model versions.
• Store the provider's actual model API identifier separately from the display name.
• Unknown capability is not false. Missing benchmark evidence is not a zero score.
• Benchmark and pricing observations are historical, provenance-bearing records; do not overwrite history.
• Check source terms, API access, attribution requirements and refresh cadence before ingestion.
• Recommendations apply hard filters first, then configurable weighted scoring. Persist scoring version and evidence snapshot.
• Prevent duplicate evidence from being counted as independent benchmark support.

6.3 Knowledge and test generation
• Document versions are immutable; chunk indices are unique within a document version.
• Qdrant stores vectors with project_id payload filters; PostgreSQL stores canonical metadata.
• Document.current_version_id must reference a version of the same document. Use a deferred FK or service-validated pointer
to handle the circular dependency safely.
• Generation runs record prompt_version, graph_version, provider/model and configuration.
• Candidates are untrusted until evidence validation, duplicate/quality checks and human review pass.
• Test suite versions and their cases become immutable after approval. Edits create a new version.
• Review decision CHECK constraint: exactly one of candidate_id or suite_version_id is non-null.

• Uploaded documents are untrusted input; protect generation against document prompt injection.

6.4 Chatbot integration and execution
• REST connector is the initial supported integration; request/response mapping supports different target API shapes.
• Store secret references only. Never persist raw API keys, bearer tokens or passwords in connector configuration.
• Connector versions are immutable after activation/use; changes create a new version.
• Test runs reference immutable connector and suite versions.
• Use execution_attempts for retries and test_responses per attempt. Do not keep a circular actual_response_id on
test_run_cases.
• Retry only transient failures with bounded attempts and backoff; persist each attempt.
• SSRF protection: allowlist hosts/domains, validate DNS and redirects, block metadata/private-network targets where
appropriate, restrict ports/egress, enforce TLS/timeouts and response-size limits.
• Redact secrets and sensitive response data; define retention controls.

6.5 Evaluation, diagnosis, regression and release
• Support deterministic, LLM-judge, retrieval, operational and security evaluators.
• Persist evaluator configuration/version snapshots, judge model and evaluation version.
• Calibrate LLM judges against human-labelled golden data; report agreement and false-block rates.
• Failure diagnosis distinguishes observed_issue (fact) from suspected_root_cause (hypothesis).
• For black-box chatbots, do not assert hidden retrieval failure without retrieval/source metadata.
• Regression comparisons must use the same project and record whether suite, connector, evaluator and execution settings are
comparable.
• Release decisions bind to exact policy version and evaluation/test run. A decision cannot be recomputed later from mutable
policy settings.
• ERROR is never PASS. BLOCK and unresolved REVIEW_REQUIRED prevent promotion.
• Audit events are append-only; redact credentials and unnecessary personal information.

6.6 Reporting and polymorphic references
• generated_reports.reference_type/reference_id and background_jobs.reference_type/reference_id are controlled polymorphic
references; validate target existence and project ownership in the service layer.
• If a specific reference becomes critical to referential integrity, replace the polymorphic link with explicit nullable FKs or a typed
reference table.
• Audit events may have null project_id for platform-wide actions and null user_id for system actions.

7. Consolidated ERD relationship map
These diagrams show the main relationships. The SQLAlchemy schema must add project-aware composite foreign keys and
unique constraints where specified. Some operational references are intentionally polymorphic and validated by services.

7.1 Identity, projects and model intelligence
erDiagram
USERS ||--o{ USER_PLATFORM_ROLES : assigned
PLATFORM_ROLES ||--o{ USER_PLATFORM_ROLES : grants
USERS ||--o{ PROJECTS : creates
PROJECTS ||--o{ PROJECT_MEMBERSHIPS : has
USERS ||--o{ PROJECT_MEMBERSHIPS : joins
MODEL_PROVIDERS ||--o{ MODELS : provides
MODELS ||--o{ MODEL_VERSIONS : versions
MODEL_VERSIONS ||--o{ MODEL_CAPABILITIES : has
BENCHMARK_SOURCES ||--o{ BENCHMARK_OBSERVATIONS : publishes
BENCHMARK_DEFINITIONS ||--o{ BENCHMARK_OBSERVATIONS : defines
MODEL_VERSIONS ||--o{ BENCHMARK_OBSERVATIONS : measured
MODEL_VERSIONS ||--o{ MODEL_PRICING_OBSERVATIONS : priced
PROJECTS ||--o{ RECOMMENDATION_REQUESTS : owns
RECOMMENDATION_REQUESTS ||--o{ RECOMMENDATION_RUNS : creates
RECOMMENDATION_RUNS ||--o{ RECOMMENDATION_CANDIDATES : evaluates
MODEL_VERSIONS ||--o{ RECOMMENDATION_CANDIDATES : candidate
RECOMMENDATION_CANDIDATES ||--o{ CANDIDATE_BENCHMARK_EVIDENCE : uses
RECOMMENDATION_CANDIDATES ||--o{ CANDIDATE_PRICING_EVIDENCE : uses

7.2 Knowledge and test generation
erDiagram
PROJECTS ||--o{ DOCUMENTS : owns
DOCUMENTS ||--o{ DOCUMENT_VERSIONS : versions
DOCUMENT_VERSIONS ||--o{ DOCUMENT_CHUNKS : contains
GENERATION_RUNS ||--o{ GENERATION_RUN_DOCUMENTS : uses
DOCUMENT_VERSIONS ||--o{ GENERATION_RUN_DOCUMENTS : selected
GENERATION_RUNS ||--o{ GENERATION_CANDIDATES : generates
GENERATION_CANDIDATES ||--o{ CANDIDATE_EVIDENCE : supported
DOCUMENT_CHUNKS ||--o{ CANDIDATE_EVIDENCE : source
PROJECTS ||--o{ TEST_SUITES : owns
TEST_SUITES ||--o{ TEST_SUITE_VERSIONS : versions
TEST_SUITE_VERSIONS ||--o{ TEST_CASES : contains
TEST_CASES ||--o{ TEST_CASE_EVIDENCE : supported
DOCUMENT_CHUNKS ||--o{ TEST_CASE_EVIDENCE : source
USERS ||--o{ REVIEW_DECISIONS : decides

7.3 Connectors and execution
erDiagram
PROJECTS ||--o{ CHATBOT_CONNECTIONS : owns
CHATBOT_CONNECTIONS ||--o{ CONNECTOR_VERSIONS : versions
CHATBOT_CONNECTIONS ||--o{ CONNECTION_TESTS : tested
CHATBOT_CONNECTIONS ||--o{ TEST_RUNS : target
CONNECTOR_VERSIONS ||--o{ TEST_RUNS : config
TEST_SUITE_VERSIONS ||--o{ TEST_RUNS : suite
TEST_RUNS ||--o{ TEST_RUN_CASES : contains

## 6. Indexing strategy
type: object
required: [success, error]
properties:
success:
type: boolean
const: false
error:
type: object
required: [code, message]
properties:
code: { type: string }
message: { type: string }
details:
type: array
items: { type: object }
meta:
type: object
properties:
request_id: { type: string }

11.3 API contract validation
• Generate OpenAPI from the running FastAPI application.
• Validate the OpenAPI document against the OpenAPI 3.1 schema.
• Add contract tests for request validation, status codes, response shapes and authorization.
• Check for accidental breaking changes in CI.
• Do not manually maintain a second divergent API definition.

12. Indexing strategy
Tables / columns

Index

users.email

Unique index on normalized email.

projects.slug

Unique index.

project_memberships

Unique(project_id, user_id); index(user_id, status).

models

Unique(provider_id, slug); index(model_family, status).

model_versions

Unique(model_id, version_name); index(provider_model_id).

model_capabilities

Unique(model_version_id, capability).

benchmark_observations

Composite indexes by model_version_id/benchmark_definition_id/observed_at and source_id.

model_pricing_observations

Index(model_version_id, observed_at DESC); index(effective_from, effective_to).

recommendation tables

Index(project_id, created_at); index(recommendation_run_id, rank); unique evidence pairs where
appropriate.

documents

Index(project_id, status); unique(document_id, version_number).

document_chunks

Unique(document_version_id, chunk_index); index(project_id, document_version_id).

generation tables

Index(project_id, status/created_at); index(generation_run_id); index(candidate_id).

test suites/cases

Unique(suite_id, version_number); unique(suite_version_id, test_case_key).

connector tables

Unique(connection_id, version_number); index(project_id, status).

test_runs

## 7. Decisions to confirm during implementation
Day 1 — Foundation

Monorepo setup; configuration; PostgreSQL; Alembic; identity/projects;
storage abstraction; model catalog and benchmark foundation; API/CI
skeleton.

Application boots; migrations apply; auth/project
tests pass; basic catalog APIs work.

Day 2 — Core workflows

Model Advisor; document ingestion; LangGraph test generation; evidence
validation; human review; suite versioning; chatbot connector; async
execution and initial evaluators.

A document can produce reviewed tests;
approved suite can execute against a connected
chatbot; results persist.

Day 3 — Reliability and
release

Failure diagnosis; regression; release policy; report; CI gate; security
checks; golden tests; observability; deployment and end-to-end validation.

A pipeline can execute tests, evaluate them and
enforce
PASS/BLOCK/REVIEW_REQUIRED/ERROR
with traceable evidence.

17.1 Coding workflow
• Claude Code is the primary coding agent.
• Give it one bounded module/task at a time, with exact schema/API references and acceptance tests.
• Require it to inspect existing files before editing and summarize planned changes.
• Run tests and inspect diffs before approving the next module.
• Do not let it invent schemas, route names or state transitions outside this specification without review.

18. Decisions to confirm during implementation
The architecture and domain designs are approved. The following details are implementation choices that should be made
explicitly and documented, rather than silently guessed.
Topic

Default recommendation

Refresh token persistence

Add a refresh_sessions table if token rotation, device sessions and revocation are required; do not store
long-lived refresh tokens only in client storage.

Invitation delivery

Add invitation token/expiry records and email delivery integration when invitation workflow is implemented.

User email verification

Add verification-token persistence and email delivery workflow if verification is required at launch.

Recommendation scoring

Version scoring formula and hard-filter config; store a complete evidence snapshot.

Evaluator config versioning

Prefer immutable evaluator config versions or store complete immutable snapshots in evaluation_runs.

Policy versioning

Prefer immutable policy version records; do not mutate rules already used by historical decisions.

Polymorphic references

Keep only for low-risk references; use typed references/explicit FKs for critical relationships.

Audit retention

Set retention and access policy before collecting production data.

RLS

Enable only with tested connection-pool context management and migration/worker support.
