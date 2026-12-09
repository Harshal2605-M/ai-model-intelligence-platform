# Database Schema

**Status:** Approved baseline, amended by `docs/DECISIONS.md`.

**Baseline inventory:** 51 tables across five implementation domains (5 + 13 + 12 + 8 + 13). Two approved identity support tables are added for the launch authentication policy (`refresh_sessions`, `email_verification_tokens`), giving **53 planned tables**. The existing `background_jobs` table remains part of the 51-table baseline but is owned operationally by shared task-queue infrastructure.

**Source of truth:** PostgreSQL; SQLAlchemy 2.0 and Alembic. The approved technical specification PDF is the source for the original 51-table field inventory; this Markdown file restores the missing table headings and indexing material.

## 1. Global conventions
- UUID primary keys unless a composite key is appropriate.
- Store timestamps as `TIMESTAMPTZ` in UTC; serialize as ISO 8601.
- Use JSONB for evolving configuration snapshots, provider metadata and evaluator evidence—not as a substitute for relational keys.
- PostgreSQL is canonical for document/chunk metadata; Qdrant stores vectors and project-filtered payloads.
- Redis is the Celery broker/cache; PostgreSQL stores durable job history.
- Project-owned rows carry `project_id`; enforce server-side authorization and project-aware composite foreign keys/unique constraints.
- Preserve historical evidence; use soft deletion/archival where needed.
- Approved suite versions, connector versions, release-policy versions and evaluation snapshots are immutable.
- Missing evidence is unknown, not false or a zero score.
- Store only hashes of refresh and email-verification tokens; never persist raw tokens.

## 2. Tenant isolation and relational integrity
- Parent tables used by project-owned children should expose `UNIQUE(project_id, id)`.
- Child references use composite FKs `(project_id, parent_id)` to prevent cross-project references.
- Every project-scoped request resolves the resource's project and checks active membership/role. UUID possession is never authorization.
- Non-members receive 404 for project-owned resources to avoid confirming existence. Active members lacking the required permission receive 403.
- Worker tasks carry the initiating user and project context, re-check authorization at service boundaries, and reset tenant context safely between pooled connections/tasks.
- RLS may be added as defense in depth only after pooled-connection and worker context handling are tested; it never replaces application authorization.
- Global model/provider/benchmark catalog data is not project-owned; recommendation requests/runs are project-owned.

## 3. State conventions
- Project: `active`, `archived`, `suspended`.
- Project role: `OWNER`, `ADMIN`, `DEVELOPER`, `REVIEWER`, `VIEWER`.
- Membership: `invited`, `active`, `suspended`, `removed`.
- Generic job/run: `queued`, `pending`, `running`, `completed`, `failed`, `cancelled`; use domain-specific states where needed.
- Release: `PASS`, `BLOCK`, `REVIEW_REQUIRED`, `ERROR`.
- Evaluation verdict: `pass`, `fail`, `inconclusive`, `error`; null pass/fail where not applicable.

## 4. Original 51-table field-level inventory

The following field definitions are transcribed from the approved technical specification. Types and constraints are implementation defaults; preserve business meaning and integrity even if names are normalized in migrations.

## Identity & Projects (5 baseline tables)

### `users`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `email` | `VARCHAR(320)` | NOT NULL; unique normalized email |
| `password_hash` | `VARCHAR(255)` | NOT NULL; Argon2id hash |
| `full_name` | `VARCHAR(150)` | NOT NULL |
| `is_active` | `BOOLEAN` | NOT NULL DEFAULT TRUE |
| `email_verified_at` | `TIMESTAMPTZ` | NULL |
| `last_login_at` | `TIMESTAMPTZ` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL |

### `platform_roles`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `name` | `VARCHAR(50)` | NOT NULL UNIQUE; seeded roles |
| `description` | `TEXT` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `user_platform_roles`

| Column | Type | Constraint / meaning |
|---|---|---|
| `user_id` | `UUID` | PK part; FK users.id |
| `role_id` | `UUID` | PK part; FK platform_roles.id |
| `assigned_at` | `TIMESTAMPTZ` | NOT NULL |
| `assigned_by` | `UUID` | NULL; FK users.id |

### `projects`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `name` | `VARCHAR(150)` | NOT NULL |
| `slug` | `VARCHAR(180)` | NOT NULL UNIQUE; normalized |
| `description` | `TEXT` | NULL |
| `created_by` | `UUID` | NOT NULL; FK users.id |
| `status` | `VARCHAR(20)` | NOT NULL DEFAULT active; active/archived/suspended |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL |
| `archived_at` | `TIMESTAMPTZ` | NULL |

### `project_memberships`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; FK projects.id |
| `user_id` | `UUID` | NOT NULL; FK users.id |
| `role` | `VARCHAR(20)` | NOT NULL; OWNER/ADMIN/DEVELOPER/REVIEWER/VIEWER |
| `status` | `VARCHAR(20)` | NOT NULL; invited/active/suspended/removed |
| `invited_by` | `UUID` | NULL; FK users.id |
| `joined_at` | `TIMESTAMPTZ` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

## Model Intelligence & Benchmarks (13 baseline tables)

### `model_providers`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `name` | `VARCHAR(120)` | NOT NULL |
| `slug` | `VARCHAR(120)` | NOT NULL UNIQUE |
| `website_url` | `TEXT` | NULL |
| `documentation_url` | `TEXT` | NULL |
| `provider_type` | `VARCHAR(30)` | hosted_api/self_hosted/local |
| `status` | `VARCHAR(20)` | active/inactive/deprecated |
| `metadata` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL |

### `models`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `provider_id` | `UUID` | NOT NULL; FK model_providers.id |
| `name` | `VARCHAR(180)` | NOT NULL |
| `slug` | `VARCHAR(180)` | NOT NULL; unique per provider |
| `model_family` | `VARCHAR(120)` | NULL |
| `description` | `TEXT` | NULL |
| `model_type` | `VARCHAR(40)` | NULL |
| `status` | `VARCHAR(20)` | NOT NULL |
| `metadata` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL |

### `model_versions`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `model_id` | `UUID` | NOT NULL; FK models.id |
| `version_name` | `VARCHAR(160)` | NOT NULL; unique per model |
| `provider_model_id` | `VARCHAR(255)` | actual API model identifier |
| `context_window` | `INTEGER` | NULL; positive when supplied |
| `max_output_tokens` | `INTEGER` | NULL; positive when supplied |
| `input_modalities` | `JSONB` | NOT NULL DEFAULT [] |
| `output_modalities` | `JSONB` | NOT NULL DEFAULT [] |
| `license` | `VARCHAR(120)` | NULL |
| `deployment_type` | `VARCHAR(40)` | NULL |
| `release_date` | `DATE` | NULL |
| `deprecation_date` | `DATE` | NULL |
| `status` | `VARCHAR(20)` | NOT NULL |
| `metadata` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL |

### `model_capabilities`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `model_version_id` | `UUID` | NOT NULL; FK model_versions.id |
| `capability` | `VARCHAR(80)` | NOT NULL |
| `supported` | `BOOLEAN` | NULL/known value; unknown must remain unknown |
| `evidence_source` | `TEXT` | NULL |
| `verified_at` | `TIMESTAMPTZ` | NULL |
| `metadata` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `benchmark_sources`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `name` | `VARCHAR(160)` | NOT NULL |
| `url` | `TEXT` | NULL |
| `source_type` | `VARCHAR(40)` | NOT NULL |
| `access_method` | `VARCHAR(40)` | NULL |
| `terms_url` | `TEXT` | NULL |
| `attribution_required` | `BOOLEAN` | NOT NULL DEFAULT FALSE |
| `refresh_frequency` | `VARCHAR(40)` | NULL |
| `status` | `VARCHAR(20)` | NOT NULL |
| `metadata` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `benchmark_definitions`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `name` | `VARCHAR(160)` | NOT NULL |
| `slug` | `VARCHAR(160)` | NOT NULL UNIQUE |
| `category` | `VARCHAR(80)` | NOT NULL |
| `task_type` | `VARCHAR(80)` | NOT NULL |
| `metric_name` | `VARCHAR(100)` | NOT NULL |
| `metric_direction` | `VARCHAR(10)` | higher/lower |
| `description` | `TEXT` | NULL |
| `version` | `VARCHAR(60)` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `benchmark_observations`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `model_version_id` | `UUID` | NOT NULL; FK model_versions.id |
| `benchmark_definition_id` | `UUID` | NOT NULL; FK benchmark_definitions.id |
| `source_id` | `UUID` | NOT NULL; FK benchmark_sources.id |
| `score` | `NUMERIC(18,8)` | NOT NULL |
| `unit` | `VARCHAR(40)` | NULL |
| `evaluation_config` | `JSONB` | NULL |
| `dataset_version` | `VARCHAR(100)` | NULL |
| `sample_size` | `INTEGER` | NULL; nonnegative |
| `region` | `VARCHAR(80)` | NULL |
| `observed_at` | `TIMESTAMPTZ` | NOT NULL |
| `collected_at` | `TIMESTAMPTZ` | NOT NULL |
| `source_url` | `TEXT` | NULL |
| `source_record_id` | `VARCHAR(255)` | NULL |
| `confidence_metadata` | `JSONB` | NULL |

### `model_pricing_observations`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `model_version_id` | `UUID` | NOT NULL; FK model_versions.id |
| `source_id` | `UUID` | NOT NULL; FK benchmark_sources.id |
| `input_price_per_million` | `NUMERIC(18,8)` | NULL; nonnegative |
| `output_price_per_million` | `NUMERIC(18,8)` | NULL; nonnegative |
| `currency` | `CHAR(3)` | NOT NULL |
| `unit` | `VARCHAR(40)` | NOT NULL |
| `cached_input_price` | `NUMERIC(18,8)` | NULL |
| `effective_from` | `TIMESTAMPTZ` | NULL |
| `effective_to` | `TIMESTAMPTZ` | NULL |
| `observed_at` | `TIMESTAMPTZ` | NOT NULL |
| `source_url` | `TEXT` | NULL |
| `metadata` | `JSONB` | NULL |

### `recommendation_requests`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `requested_by` | `UUID` | NOT NULL; FK users.id |
| `use_case` | `TEXT` | NOT NULL |
| `task_type` | `VARCHAR(80)` | NOT NULL |
| `budget_constraints` | `JSONB` | NULL |
| `latency_constraints` | `JSONB` | NULL |
| `deployment_constraints` | `JSONB` | NULL |
| `privacy_constraints` | `JSONB` | NULL |
| `required_capabilities` | `JSONB` | NULL |
| `requirements_snapshot` | `JSONB` | NOT NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `recommendation_runs`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `recommendation_request_id` | `UUID` | NOT NULL; FK recommendation_requests.id |
| `status` | `VARCHAR(20)` | NOT NULL |
| `scoring_config` | `JSONB` | NOT NULL |
| `scoring_version` | `VARCHAR(60)` | NOT NULL |
| `evidence_snapshot` | `JSONB` | NOT NULL |
| `started_at` | `TIMESTAMPTZ` | NULL |
| `completed_at` | `TIMESTAMPTZ` | NULL |
| `error` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `recommendation_candidates`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `recommendation_run_id` | `UUID` | NOT NULL; FK recommendation_runs.id |
| `model_version_id` | `UUID` | NOT NULL; FK model_versions.id |
| `rank` | `INTEGER` | NULL |
| `overall_score` | `NUMERIC(10,6)` | NULL |
| `score_breakdown` | `JSONB` | NULL |
| `eligible` | `BOOLEAN` | NOT NULL |
| `exclusion_reasons` | `JSONB` | NULL |
| `explanation` | `TEXT` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `candidate_benchmark_evidence`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `candidate_id` | `UUID` | NOT NULL; FK recommendation_candidates.id |
| `benchmark_observation_id` | `UUID` | NOT NULL; FK benchmark_observations.id |
| `contribution` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `candidate_pricing_evidence`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `candidate_id` | `UUID` | NOT NULL; FK recommendation_candidates.id |
| `pricing_observation_id` | `UUID` | NOT NULL; FK model_pricing_observations.id |
| `estimated_usage` | `JSONB` | NULL |
| `estimated_cost` | `NUMERIC(18,8)` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

## Knowledge Management & Test Generation (12 baseline tables)

### `documents`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `name` | `VARCHAR(200)` | NOT NULL |
| `original_filename` | `VARCHAR(255)` | NOT NULL |
| `current_version_id` | `UUID` | NULL; same-document version pointer |
| `document_type` | `VARCHAR(60)` | NULL |
| `status` | `VARCHAR(30)` | NOT NULL |
| `uploaded_by` | `UUID` | NOT NULL; FK users.id |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL |
| `deleted_at` | `TIMESTAMPTZ` | NULL |

### `document_versions`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `document_id` | `UUID` | NOT NULL; FK documents.id |
| `version_number` | `INTEGER` | NOT NULL; unique per document |
| `storage_backend` | `VARCHAR(30)` | NOT NULL |
| `storage_key` | `TEXT` | NOT NULL; relative key |
| `file_size` | `BIGINT` | NOT NULL; positive |
| `file_hash` | `VARCHAR(128)` | NOT NULL |
| `mime_type` | `VARCHAR(150)` | NOT NULL |
| `page_count` | `INTEGER` | NULL |
| `processing_status` | `VARCHAR(30)` | NOT NULL |
| `extraction_metadata` | `JSONB` | NULL |
| `uploaded_by` | `UUID` | NOT NULL; FK users.id |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `processed_at` | `TIMESTAMPTZ` | NULL |

### `document_chunks`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `document_version_id` | `UUID` | NOT NULL; FK document_versions.id |
| `chunk_index` | `INTEGER` | NOT NULL; unique per version |
| `chunk_text` | `TEXT` | NOT NULL |
| `page_number` | `INTEGER` | NULL |
| `section_title` | `TEXT` | NULL |
| `token_count` | `INTEGER` | NULL |
| `content_hash` | `VARCHAR(128)` | NOT NULL |
| `qdrant_point_id` | `UUID` | NULL |
| `embedding_model` | `VARCHAR(160)` | NULL |
| `embedding_version` | `VARCHAR(80)` | NULL |
| `metadata` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `generation_runs`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `requested_by` | `UUID` | NOT NULL; FK users.id |
| `generation_type` | `VARCHAR(40)` | NOT NULL |
| `status` | `VARCHAR(30)` | NOT NULL |
| `config` | `JSONB` | NOT NULL |
| `model_provider` | `VARCHAR(100)` | NULL |
| `model_name` | `VARCHAR(160)` | NULL |
| `prompt_version` | `VARCHAR(80)` | NOT NULL |
| `graph_version` | `VARCHAR(80)` | NOT NULL |
| `candidate_counts` | `JSONB` | NULL |
| `started_at` | `TIMESTAMPTZ` | NULL |
| `completed_at` | `TIMESTAMPTZ` | NULL |
| `error` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `generation_run_documents`

| Column | Type | Constraint / meaning |
|---|---|---|
| `generation_run_id` | `UUID` | PK part; FK generation_runs.id |
| `document_version_id` | `UUID` | PK part; FK document_versions.id |
| `project_id` | `UUID` | NOT NULL; project FK |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `generation_candidates`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `generation_run_id` | `UUID` | NOT NULL; FK generation_runs.id |
| `question` | `TEXT` | NOT NULL |
| `expected_answer_or_behavior` | `TEXT` | NULL |
| `category` | `VARCHAR(40)` | NOT NULL |
| `severity` | `VARCHAR(20)` | NULL |
| `evaluation_criteria` | `JSONB` | NULL |
| `validation_status` | `VARCHAR(30)` | NOT NULL |
| `quality_score` | `NUMERIC(8,5)` | NULL |
| `duplicate_of_candidate_id` | `UUID` | NULL; self-FK |
| `validation_metadata` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `candidate_evidence`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `candidate_id` | `UUID` | NOT NULL; FK generation_candidates.id |
| `document_chunk_id` | `UUID` | NOT NULL; FK document_chunks.id |
| `evidence_type` | `VARCHAR(30)` | supporting/contradicting/missing/security |
| `relevance_score` | `NUMERIC(8,5)` | NULL |
| `metadata` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `test_suites`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `name` | `VARCHAR(180)` | NOT NULL |
| `description` | `TEXT` | NULL |
| `suite_type` | `VARCHAR(40)` | NOT NULL |
| `current_version_id` | `UUID` | NULL; same-suite version pointer |
| `created_by` | `UUID` | NOT NULL; FK users.id |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL |

### `test_suite_versions`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `test_suite_id` | `UUID` | NOT NULL; FK test_suites.id |
| `version_number` | `INTEGER` | NOT NULL; unique per suite |
| `status` | `VARCHAR(30)` | draft/submitted/approved/rejected/archived |
| `total_test_cases` | `INTEGER` | NOT NULL DEFAULT 0 |
| `approved_by` | `UUID` | NULL; FK users.id |
| `approved_at` | `TIMESTAMPTZ` | NULL |
| `created_by` | `UUID` | NOT NULL; FK users.id |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `test_cases`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `suite_version_id` | `UUID` | NOT NULL; FK test_suite_versions.id |
| `source_candidate_id` | `UUID` | NULL; FK generation_candidates.id |
| `test_case_key` | `VARCHAR(120)` | NOT NULL; unique per suite version |
| `question` | `TEXT` | NOT NULL |
| `expected_answer_or_behavior` | `TEXT` | NULL |
| `category` | `VARCHAR(40)` | NOT NULL |
| `severity` | `VARCHAR(20)` | NULL |
| `evaluation_criteria` | `JSONB` | NULL |
| `source_type` | `VARCHAR(30)` | NOT NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `test_case_evidence`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `test_case_id` | `UUID` | NOT NULL; FK test_cases.id |
| `document_chunk_id` | `UUID` | NOT NULL; FK document_chunks.id |
| `evidence_type` | `VARCHAR(30)` | NOT NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `review_decisions`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `candidate_id` | `UUID` | NULL; FK generation_candidates.id |
| `suite_version_id` | `UUID` | NULL; FK test_suite_versions.id |
| `reviewer_id` | `UUID` | NOT NULL; FK users.id |
| `decision` | `VARCHAR(30)` | approved/rejected/needs_changes |
| `comments` | `TEXT` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

**Additional constraint:** `CHECK exactly one of candidate_id or suite_version_id is non-null`

## Chatbot Integration & Execution (8 baseline tables)

### `chatbot_connections`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `name` | `VARCHAR(180)` | NOT NULL |
| `integration_type` | `VARCHAR(30)` | REST initially |
| `current_version_id` | `UUID` | NULL; same-connection version pointer |
| `status` | `VARCHAR(30)` | NOT NULL |
| `created_by` | `UUID` | NOT NULL; FK users.id |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL |
| `deleted_at` | `TIMESTAMPTZ` | NULL |

### `connector_versions`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `chatbot_connection_id` | `UUID` | NOT NULL; FK chatbot_connections.id |
| `version_number` | `INTEGER` | NOT NULL; unique per connection |
| `base_url` | `TEXT` | NOT NULL |
| `endpoint_path` | `TEXT` | NOT NULL |
| `http_method` | `VARCHAR(10)` | NOT NULL |
| `auth_type` | `VARCHAR(30)` | NOT NULL |
| `secret_reference` | `TEXT` | NULL; secret manager reference only |
| `request_mapping` | `JSONB` | NOT NULL |
| `response_mapping` | `JSONB` | NOT NULL |
| `headers_config` | `JSONB` | NULL; never raw secrets |
| `timeout_seconds` | `INTEGER` | NOT NULL |
| `retry_config` | `JSONB` | NOT NULL |
| `source_metadata_enabled` | `BOOLEAN` | NOT NULL DEFAULT FALSE |
| `status` | `VARCHAR(30)` | NOT NULL |
| `created_by` | `UUID` | NOT NULL; FK users.id |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `connection_tests`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `chatbot_connection_id` | `UUID` | NOT NULL; FK chatbot_connections.id |
| `connector_version_id` | `UUID` | NOT NULL; FK connector_versions.id |
| `status` | `VARCHAR(30)` | NOT NULL |
| `http_status` | `INTEGER` | NULL |
| `latency_ms` | `INTEGER` | NULL |
| `error` | `JSONB` | NULL; redacted |
| `tested_by` | `UUID` | NOT NULL; FK users.id |
| `tested_at` | `TIMESTAMPTZ` | NOT NULL |

### `test_runs`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `chatbot_connection_id` | `UUID` | NOT NULL; FK chatbot_connections.id |
| `connector_version_id` | `UUID` | NOT NULL; FK connector_versions.id |
| `suite_version_id` | `UUID` | NOT NULL; FK test_suite_versions.id |
| `run_name` | `VARCHAR(180)` | NULL |
| `trigger_type` | `VARCHAR(30)` | manual/ci/scheduled/api |
| `status` | `VARCHAR(30)` | NOT NULL |
| `total_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `passed_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `failed_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `skipped_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `error_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `execution_config` | `JSONB` | NOT NULL |
| `started_by` | `UUID` | NULL; FK users.id |
| `started_at` | `TIMESTAMPTZ` | NULL |
| `completed_at` | `TIMESTAMPTZ` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `test_run_cases`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `test_run_id` | `UUID` | NOT NULL; FK test_runs.id |
| `test_case_id` | `UUID` | NOT NULL; FK test_cases.id |
| `status` | `VARCHAR(30)` | NOT NULL |
| `execution_order` | `INTEGER` | NOT NULL |
| `latency_ms` | `INTEGER` | NULL |
| `input_tokens` | `INTEGER` | NULL |
| `output_tokens` | `INTEGER` | NULL |
| `estimated_cost` | `NUMERIC(18,8)` | NULL |
| `error` | `JSONB` | NULL; redacted |
| `started_at` | `TIMESTAMPTZ` | NULL |
| `completed_at` | `TIMESTAMPTZ` | NULL |

### `test_responses`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `execution_attempt_id` | `UUID` | NOT NULL; FK execution_attempts.id; one response per attempt |
| `response_text` | `TEXT` | NULL |
| `response_payload` | `JSONB` | NULL; redacted/retention controlled |
| `retrieved_sources` | `JSONB` | NULL |
| `provider_model` | `VARCHAR(160)` | NULL |
| `provider_metadata` | `JSONB` | NULL |
| `token_usage` | `JSONB` | NULL |
| `latency_ms` | `INTEGER` | NULL |
| `response_hash` | `VARCHAR(128)` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `execution_attempts`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `test_run_case_id` | `UUID` | NOT NULL; FK test_run_cases.id |
| `attempt_number` | `INTEGER` | NOT NULL; unique per run case |
| `status` | `VARCHAR(30)` | NOT NULL |
| `started_at` | `TIMESTAMPTZ` | NULL |
| `completed_at` | `TIMESTAMPTZ` | NULL |
| `error` | `JSONB` | NULL; redacted |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `background_jobs`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NULL for global jobs; project FK when present |
| `task_id` | `VARCHAR(255)` | NOT NULL UNIQUE; Celery task identifier |
| `task_type` | `VARCHAR(80)` | NOT NULL |
| `status` | `VARCHAR(30)` | NOT NULL |
| `reference_type` | `VARCHAR(80)` | NULL; controlled target type |
| `reference_id` | `UUID` | NULL; target identifier |
| `retry_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `max_retries` | `INTEGER` | NOT NULL DEFAULT 0 |
| `error` | `JSONB` | NULL; redacted |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `started_at` | `TIMESTAMPTZ` | NULL |
| `completed_at` | `TIMESTAMPTZ` | NULL |

## Evaluation, Release, Reporting & Audit (13 baseline tables)

### `evaluator_configs`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NULL for platform defaults |
| `name` | `VARCHAR(160)` | NOT NULL |
| `evaluator_type` | `VARCHAR(40)` | deterministic/llm_judge/retrieval/operational/security |
| `evaluator_version` | `VARCHAR(80)` | NOT NULL |
| `configuration` | `JSONB` | NOT NULL |
| `is_active` | `BOOLEAN` | NOT NULL DEFAULT TRUE |
| `created_by` | `UUID` | NULL; FK users.id |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL |

### `evaluation_runs`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `test_run_id` | `UUID` | NOT NULL; FK test_runs.id |
| `status` | `VARCHAR(30)` | NOT NULL |
| `evaluation_version` | `VARCHAR(80)` | NOT NULL |
| `evaluator_snapshot` | `JSONB` | NOT NULL |
| `judge_model` | `VARCHAR(160)` | NULL |
| `total_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `passed_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `failed_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `error_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `started_at` | `TIMESTAMPTZ` | NULL |
| `completed_at` | `TIMESTAMPTZ` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `evaluation_results`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `evaluation_run_id` | `UUID` | NOT NULL; FK evaluation_runs.id |
| `test_run_case_id` | `UUID` | NOT NULL; FK test_run_cases.id |
| `evaluator_config_id` | `UUID` | NULL; FK evaluator_configs.id |
| `evaluation_category` | `VARCHAR(50)` | NOT NULL |
| `score` | `NUMERIC(10,6)` | NULL |
| `threshold` | `NUMERIC(10,6)` | NULL |
| `passed` | `BOOLEAN` | NULL when inconclusive |
| `verdict` | `VARCHAR(30)` | NOT NULL |
| `reasoning` | `TEXT` | NULL |
| `evidence` | `JSONB` | NULL |
| `evaluator_metadata` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `failure_diagnoses`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `evaluation_result_id` | `UUID` | NOT NULL; FK evaluation_results.id |
| `test_run_id` | `UUID` | NOT NULL; FK test_runs.id |
| `failure_category` | `VARCHAR(60)` | NOT NULL |
| `severity` | `VARCHAR(20)` | NOT NULL |
| `observed_issue` | `TEXT` | NOT NULL; factual observation |
| `suspected_root_cause` | `TEXT` | NULL; explicitly a hypothesis |
| `confidence_score` | `NUMERIC(5,4)` | NULL; 0..1 |
| `evidence` | `JSONB` | NULL |
| `diagnostic_model` | `VARCHAR(160)` | NULL |
| `diagnostic_version` | `VARCHAR(80)` | NULL |
| `status` | `VARCHAR(30)` | NOT NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL |

### `diagnosis_evidence`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `diagnosis_id` | `UUID` | NOT NULL; FK failure_diagnoses.id |
| `evidence_type` | `VARCHAR(50)` | NOT NULL |
| `evidence_reference` | `JSONB` | NOT NULL |
| `description` | `TEXT` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `regression_comparisons`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `baseline_run_id` | `UUID` | NOT NULL; FK test_runs.id |
| `candidate_run_id` | `UUID` | NOT NULL; FK test_runs.id; must differ from baseline |
| `status` | `VARCHAR(30)` | NOT NULL |
| `comparison_config` | `JSONB` | NOT NULL |
| `baseline_summary` | `JSONB` | NULL |
| `candidate_summary` | `JSONB` | NULL |
| `overall_change` | `NUMERIC(10,6)` | NULL |
| `regression_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `improvement_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `unchanged_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `completed_at` | `TIMESTAMPTZ` | NULL |

### `regression_items`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `comparison_id` | `UUID` | NOT NULL; FK regression_comparisons.id |
| `test_case_id` | `UUID` | NOT NULL; FK test_cases.id |
| `change_type` | `VARCHAR(30)` | NOT NULL |
| `baseline_status` | `VARCHAR(30)` | NULL |
| `candidate_status` | `VARCHAR(30)` | NULL |
| `baseline_score` | `NUMERIC(10,6)` | NULL |
| `candidate_score` | `NUMERIC(10,6)` | NULL |
| `score_delta` | `NUMERIC(10,6)` | NULL |
| `severity` | `VARCHAR(20)` | NULL |
| `details` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `release_policies`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `name` | `VARCHAR(160)` | NOT NULL |
| `description` | `TEXT` | NULL |
| `policy_version` | `INTEGER` | NOT NULL |
| `is_active` | `BOOLEAN` | NOT NULL DEFAULT TRUE |
| `require_human_approval` | `BOOLEAN` | NOT NULL DEFAULT FALSE |
| `created_by` | `UUID` | NOT NULL; FK users.id |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL |

### `release_policy_rules`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `release_policy_id` | `UUID` | NOT NULL; FK release_policies.id |
| `rule_name` | `VARCHAR(160)` | NOT NULL |
| `metric_name` | `VARCHAR(100)` | NOT NULL |
| `operator` | `VARCHAR(20)` | NOT NULL |
| `threshold_value` | `NUMERIC(18,8)` | NULL |
| `severity` | `VARCHAR(20)` | NOT NULL |
| `action` | `VARCHAR(30)` | NOT NULL |
| `configuration` | `JSONB` | NULL |
| `enabled` | `BOOLEAN` | NOT NULL DEFAULT TRUE |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `release_decisions`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `test_run_id` | `UUID` | NOT NULL; FK test_runs.id |
| `evaluation_run_id` | `UUID` | NOT NULL; FK evaluation_runs.id; must evaluate same test_run |
| `regression_comparison_id` | `UUID` | NULL; FK regression_comparisons.id |
| `release_policy_id` | `UUID` | NOT NULL; FK release_policies.id |
| `policy_version_snapshot` | `INTEGER` | NOT NULL |
| `decision` | `VARCHAR(30)` | PASS/BLOCK/REVIEW_REQUIRED/ERROR |
| `reason` | `TEXT` | NULL |
| `evaluated_rules` | `JSONB` | NOT NULL |
| `decided_by` | `UUID` | NULL; system or user |
| `reviewed_by` | `UUID` | NULL; FK users.id |
| `reviewed_at` | `TIMESTAMPTZ` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `release_decision_evidence`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `release_decision_id` | `UUID` | NOT NULL; FK release_decisions.id |
| `policy_rule_id` | `UUID` | NULL; rule reference from immutable policy snapshot |
| `actual_value` | `JSONB` | NULL |
| `expected_value` | `JSONB` | NULL |
| `passed` | `BOOLEAN` | NOT NULL |
| `evidence_details` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |

### `generated_reports`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NOT NULL; project FK |
| `report_type` | `VARCHAR(60)` | NOT NULL |
| `reference_type` | `VARCHAR(80)` | NOT NULL; controlled polymorphic type |
| `reference_id` | `UUID` | NOT NULL; target id |
| `storage_key` | `TEXT` | NULL; relative key |
| `format` | `VARCHAR(20)` | NOT NULL |
| `status` | `VARCHAR(30)` | NOT NULL |
| `generated_by` | `UUID` | NULL; FK users.id |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `completed_at` | `TIMESTAMPTZ` | NULL |

### `audit_events`

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | PK |
| `project_id` | `UUID` | NULL for platform-level events |
| `user_id` | `UUID` | NULL for system events |
| `action` | `VARCHAR(120)` | NOT NULL |
| `resource_type` | `VARCHAR(100)` | NOT NULL |
| `resource_id` | `UUID` | NULL |
| `old_values` | `JSONB` | NULL; redact sensitive values |
| `new_values` | `JSONB` | NULL; redact sensitive values |
| `ip_address` | `INET` | NULL |
| `metadata` | `JSONB` | NULL |
| `created_at` | `TIMESTAMPTZ` | NOT NULL; append-only |

**Append-only enforcement.** There are three layers, with different strength:

1. **Application:** `AuditService` (Reporting & Audit) is the only writer and only inserts. Events are written in the caller's transaction, so they commit or roll back with the change they describe.
2. **Database triggers** (migration `c3d1f7a92b10`): `audit_events_reject_update_delete` (`BEFORE UPDATE OR DELETE`, per row) and `audit_events_reject_truncate` (`BEFORE TRUNCATE`, per statement) call `audit_events_reject_modification()`, which raises SQLSTATE `42501` (`insufficient_privilege`) with the message "audit_events is append-only". This stops ordinary `UPDATE`, `DELETE` and `TRUNCATE` from any client, including application bugs and ad-hoc SQL.
3. **Remaining limitation:** the triggers do not stop a database owner or superuser, who can disable triggers (`ALTER TABLE … DISABLE TRIGGER`, `session_replication_role = replica`), drop them or alter the schema. The application currently connects as the owning role. Full protection requires a separate least-privilege application role with only `INSERT` and `SELECT` on `audit_events`; this is deferred to deployment hardening (see `IMPLEMENTATION_PLAN.md`). Integration-test cleanup bypasses the triggers only inside its own `SET LOCAL session_replication_role = replica` transaction.

## 5. Approved supporting tables and launch amendments

These additions are explicit decisions, not part of the original 51-table inventory.

### `refresh_sessions` — new support table (D1)

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | Primary key |
| `user_id` | `UUID` | NOT NULL; FK `users.id` |
| `token_hash` | `VARCHAR(255)` | NOT NULL UNIQUE; hash only, never raw refresh token |
| `family_id` | `UUID` | NOT NULL; identifies a rotation family for reuse detection |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `expires_at` | `TIMESTAMPTZ` | NOT NULL |
| `last_used_at` | `TIMESTAMPTZ` | NULL |
| `revoked_at` | `TIMESTAMPTZ` | NULL |
| `replaced_by_session_id` | `UUID` | NULL; self-FK to `refresh_sessions.id` |
| `ip_address` | `INET` | NULL; retention-controlled |
| `user_agent` | `TEXT` | NULL; retention-controlled |

Rotation invalidates the prior session and creates a replacement in one transaction. Reuse of an already-rotated token revokes the affected token family. Logout revokes the current session. Never log token values.

### `email_verification_tokens` — new support table (D3)

| Column | Type | Constraint / meaning |
|---|---|---|
| `id` | `UUID` | Primary key |
| `user_id` | `UUID` | NOT NULL; FK `users.id` |
| `token_hash` | `VARCHAR(255)` | NOT NULL UNIQUE; hash only, never raw token |
| `created_at` | `TIMESTAMPTZ` | NOT NULL |
| `expires_at` | `TIMESTAMPTZ` | NOT NULL |
| `consumed_at` | `TIMESTAMPTZ` | NULL; single-use token marker |

Verification tokens are single-use and expire. Production login is denied until `users.email_verified_at` is populated. Email delivery must use an adapter and must not expose tokens in logs. Development may disable verification explicitly; production configuration must require it.

### Background-job ownership amendment (D5)

The original table remains in the 51-table baseline, but ownership moves to `infrastructure/task_queue`. Domain modules enqueue and inspect work through a `JobService`; they must not write this table directly.

Add these columns to the original `background_jobs` definition:

| Column | Type | Constraint / meaning |
|---|---|---|
| `initiated_by` | `UUID` | NULL; FK `users.id`; null for system-originated jobs |
| `progress` | `JSONB` | NOT NULL DEFAULT `{}`; safe structured progress, e.g. completed/total |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL |
| `cancellation_requested_at` | `TIMESTAMPTZ` | NULL; cooperative cancellation request |
| `cancelled_at` | `TIMESTAMPTZ` | NULL; set when cancellation completes |

`project_id` is nullable only for platform/system jobs. Project jobs are visible to active project members; non-members receive 404. Global jobs are visible only to their initiating user or platform administrators. Workers must preserve requester/project context and enforce service-layer authorization.

## 6. Domain constraints and business rules

### 6.1 Identity and projects
- Seed `PLATFORM_ADMIN` and `STANDARD_USER` through controlled seed data.
- Bootstrap the first platform administrator through a one-time secure CLI command; never ship a default admin password or public admin-creation endpoint.
- Project creation and OWNER membership insertion are one transaction.
- A project must retain at least one active OWNER. Owner transfer must be explicit and transactional.
- Membership removal does not erase historical execution, review or audit records.
- Authorization is based on active membership and role; UUID possession is never sufficient.
- Production registration requires verified email; development can explicitly disable verification.

### 6.2 Project role permissions
- `OWNER`: all project permissions, including ownership transfer and project closure.
- `ADMIN`: manage members/settings, connectors, release policies and audit access; cannot remove or demote the last active OWNER or transfer ownership without the owner-transfer flow.
- `DEVELOPER`: create/edit drafts, generate tests, create recommendations, configure connectors, start runs/evaluations/regressions; no suite approval or project administration.
- `REVIEWER`: review candidates, approve suite versions, update diagnosis workflow and review release decisions; no project administration or execution configuration.
- `VIEWER`: read-only access to resources permitted to project members.
- `Developer+` means OWNER, ADMIN or DEVELOPER. `Reviewer+` means OWNER, ADMIN or REVIEWER.
- A user must not approve a suite version they authored. An OWNER/ADMIN may approve another user's submission.
- There is no separate `AUDITOR` project role in the initial role model. Audit query access is OWNER/ADMIN only.

### 6.3 Model catalog and benchmark intelligence
- Use unique `(provider_id, slug)` for models and `(model_id, version_name)` for model versions.
- Store the provider's actual model API identifier separately from the display name.
- Unknown capability is not false. Missing benchmark evidence is not a zero score.
- Benchmark and pricing observations are historical, provenance-bearing records; do not overwrite history.
- Check source terms, API access, attribution requirements and refresh cadence before ingestion.
- Recommendations apply hard filters first, then configurable weighted scoring. Persist scoring version and evidence snapshot.
- Prevent duplicate evidence from being counted as independent benchmark support.

### 6.4 Knowledge and test generation
- Document versions are immutable; chunk indices are unique within a document version.
- Qdrant stores vectors with `project_id` payload filters; PostgreSQL stores canonical metadata.
- `documents.current_version_id` must reference a version of the same document. Use a deferred FK or service-validated pointer to handle the circular dependency safely.
- Generation runs record prompt version, graph version, provider/model and configuration.
- Candidates are untrusted until evidence validation, duplicate/quality checks and human review pass.
- Test suite versions and their cases become immutable after approval. Edits create a new version.
- `review_decisions` CHECK: exactly one of `candidate_id` or `suite_version_id` is non-null.
- Uploaded documents are untrusted input; protect generation against document prompt injection.

### 6.5 Chatbot integration and execution
- REST connector is the initial supported integration; request/response mapping supports different target API shapes.
- Store secret references only. Never persist raw API keys, bearer tokens or passwords in connector configuration.
- Connector versions are immutable after activation/use; changes create a new version.
- Test runs reference immutable connector and suite versions.
- Use `execution_attempts` for retries and `test_responses` per attempt. Do not add a circular response pointer to `test_run_cases`.
- Retry only transient failures with bounded attempts and backoff; persist each attempt.
- SSRF protection: allowlist hosts/domains, validate DNS and redirects, block metadata/private-network targets where appropriate, restrict ports/egress, enforce TLS/timeouts and response-size limits.
- Redact secrets and sensitive response data; define retention controls.

### 6.6 Evaluation, diagnosis, regression and release
- Support deterministic, LLM-judge, retrieval, operational and security evaluators.
- Persist evaluator configuration/version snapshots, judge model and evaluation version.
- Calibrate LLM judges against human-labelled golden data; report agreement and false-block rates.
- Failure diagnosis distinguishes `observed_issue` (fact) from `suspected_root_cause` (hypothesis).
- For black-box chatbots, do not assert hidden retrieval failure without retrieval/source metadata.
- Regression comparisons must use the same project and record whether suite, connector, evaluator and execution settings are comparable.
- Release decisions bind to an exact immutable policy version and evaluation/test run. Do not recompute historical decisions from mutable settings.
- **Open before Day 3:** the source baseline's `release_policies` / `release_policy_rules` version relationship conflicts with the version-creation API. Do not implement policy versioning until a `release_policy_versions` design and migration are approved. See `docs/DECISIONS.md`.
- `ERROR` is never `PASS`. `BLOCK` and unresolved `REVIEW_REQUIRED` prevent promotion.
- Audit events are append-only; redact credentials and unnecessary personal information.

### 6.7 Reporting and polymorphic references
- `generated_reports.reference_type/reference_id` are controlled polymorphic references validated by service layer.
- `background_jobs.reference_type/reference_id` are controlled polymorphic references owned by shared task-queue infrastructure.
- If a reference becomes critical to referential integrity, replace it with explicit FKs or a typed reference table.
- Audit events may have null `project_id` for platform-wide actions and null `user_id` for system actions.
- `audit_events` is owned by Reporting & Audit. Day 1 identity/project services emit through an `AuditService` interface; they do not write the table directly.

## 7. Indexing strategy

| Tables / columns | Index |
|---|---|
| `users.email` | Unique index on normalized email; check constraint `ck_users_email_normalized` (`email = lower(btrim(email))`) rejects rows that bypassed normalization. |
| `projects.slug` | Unique index. |
| `project_memberships` | Unique `(project_id, user_id)`; index `(user_id, status)`. |
| `models` | Unique `(provider_id, slug)`; index `(model_family, status)`. |
| `model_versions` | Unique `(model_id, version_name)`; index `provider_model_id`. |
| `model_capabilities` | Unique `(model_version_id, capability)`. |
| `benchmark_observations` | Composite indexes by `(model_version_id, benchmark_definition_id, observed_at)` and `source_id`. |
| `model_pricing_observations` | Index `(model_version_id, observed_at DESC)`; index `(effective_from, effective_to)`. |
| Recommendation tables | Index `(project_id, created_at)`; index `(recommendation_run_id, rank)`; unique evidence pairs where appropriate. |
| `documents` | Index `(project_id, status)`; unique `(document_id, version_number)`. |
| `document_chunks` | Unique `(document_version_id, chunk_index)`; index `(project_id, document_version_id)`. |
| Generation tables | Index `(project_id, status, created_at)`; index `generation_run_id`; index `candidate_id`. |
| Test suites/cases | Unique `(suite_id, version_number)`; unique `(suite_version_id, test_case_key)`. |
| Connector tables | Unique `(connection_id, version_number)`; index `(project_id, status)`. |
| `test_runs` | Index `(project_id, created_at DESC)`; index `status`; index `chatbot_connection_id`. |
| `test_run_cases` | Unique `(test_run_id, test_case_id)`; index `(test_run_id, status)`. |
| Attempts/responses | Unique `(test_run_case_id, attempt_number)`; unique `execution_attempt_id` on `test_responses`. |
| Evaluation | Index `(project_id, created_at)`; index `(evaluation_run_id, verdict)`; unique logical evaluator result key. |
| Diagnosis | Index `(project_id, status, severity)`; index `evaluation_result_id`. |
| Regression | Index `(project_id, created_at DESC)`; index `(comparison_id, change_type)`. |
| Release | Unique `(project_id, name, policy_version)`; index `(project_id, decision, created_at)`. Revisit when immutable policy-version schema is finalized. |
| Reports/audit | Index `(project_id, created_at DESC)`; index `(resource_type, resource_id)`; consider partitioning `audit_events` at scale. |
| `refresh_sessions` | Unique `token_hash`; index `(user_id, expires_at)`; index `family_id`. |
| `email_verification_tokens` | Unique `token_hash`; index `(user_id, expires_at)`. |
| `background_jobs` | Unique `task_id`; index `(project_id, status, created_at)`; index `(initiated_by, created_at)`; index `(status, updated_at)`. |

Use GIN indexes selectively for JSONB fields actually queried. Avoid indexing every JSONB column. Validate representative query plans with `EXPLAIN ANALYZE`.

## 8. Inventory reconciliation

The source document's fifth implementation domain contains 13 tables split into 11 Evaluation/Release tables and 2 Reporting/Audit tables. This is a presentation split, not a sixth implementation domain. The original baseline remains **51 tables across five domains**. The approved launch additions are `refresh_sessions` and `email_verification_tokens`; the amended launch plan therefore contains **53 tables**, before any later policy-versioning amendment.
