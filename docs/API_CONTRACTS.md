# API Contracts

**Base path:** `/api/v1`  
**Protocol:** HTTPS in deployed environments  
**Schemas:** Pydantic v2  
**API description:** OpenAPI 3.1 generated from the implemented FastAPI routes.

## 1. Contract rules
- Bearer access token; short-lived access token and refresh-token rotation/revocation.
- Project membership and role authorization is enforced server-side. Project IDs in payloads are not authorization credentials.
- Use pagination for collections.
- Use idempotency keys for run and release-decision creation.
- Versioned resources are immutable once approved/activated; edits create new versions.
- Async work returns HTTP 202 with a resource/run ID and job ID; poll `GET /api/v1/jobs/{job_id}`.
- Release decisions are computed server-side from persisted evaluation results and policy; never trust client-supplied metric values.
- Generate and validate OpenAPI 3.1 from final route/schema implementations; this Markdown is the contract baseline, not a generated OpenAPI JSON file.

## 2. Success envelope
```json
{
  "success": true,
  "data": {},
  "meta": {"request_id": "request-uuid"}
}
```

## 3. Error envelope
```json
{
  "success": false,
  "error": {
    "code": "RESOURCE_NOT_FOUND",
    "message": "The requested resource was not found.",
    "details": []
  },
  "meta": {"request_id": "request-uuid"}
}
```

## 4. HTTP status conventions
- `200` successful read/update/action; `201` resource created; `202` asynchronous operation accepted; `204` successful operation with no body.
- `400` malformed/domain-invalid request; `401` unauthenticated; `403` unauthorized; `404` not found; `409` conflict; `422` schema/validation error; `429` rate limited.
- `500` internal error; `502` upstream provider/target failure; `503` dependency unavailable.

## 5. Complete REST endpoint catalog
The following endpoint catalog is carried over from the approved technical specification. Permissions and success codes are part of the baseline. Operation IDs and exact Pydantic request/response types must be finalized in implementation and checked in CI.

404

Resource not found or intentionally concealed from unauthorized caller

409

Version conflict or invalid state transition

422

Schema/semantic validation failure

429

Rate limit exceeded

500

Unexpected internal error

502

External provider/target API error

503

Dependency unavailable

9. Complete REST API endpoint catalog
This catalog defines the planned route surface. It is the API contract inventory; individual request/response Pydantic models and
operation IDs must be generated and validated in the final OpenAPI artifact. Project IDs in payloads are not authorization
credentials.

9.1 Authentication and identity
Method

Endpoint

Purpose

Permission

Success

POST

/auth/register

Register account

Public

201

POST

/auth/login

Authenticate user

Public

200

POST

/auth/refresh

Rotate refresh token

Refresh token

200

POST

/auth/logout

Revoke refresh/session

Authenticated

204

GET

/auth/me

Current user profile

Authenticated

200

GET

/platform/roles

List platform roles

Platform admin

200

POST

/users/{user_id}/platform-roles

Assign platform role

Platform admin

201

DELETE

/users/{user_id}/platform-roles/{role_id}

Revoke platform role

Platform admin

204

9.2 Projects and memberships
Method

Endpoint

Purpose

Permission

Success

POST

/projects

Create project and owner membership

Authenticated

201

GET

/projects

List accessible projects

Authenticated

200

GET

/projects/{project_id}

Get project

Project member

200

PATCH

/projects/{project_id}

Update project

Owner/Admin

200

POST

/projects/{project_id}/archive

Archive project

Owner/Admin

200

GET

/projects/{project_id}/members

List memberships

Project member

200

POST

/projects/{project_id}/members

Invite/add member

Owner/Admin

201

PATCH

/projects/{project_id}/members/{user_id}

Change role/status

Owner/Admin

200

DELETE

/projects/{project_id}/members/{user_id}

Remove member

Owner/Admin

204

9.3 Model catalog and benchmarks
Method

Endpoint

Purpose

Permission

Success

GET

/models/providers

List model providers

Authenticated

200

GET

/models

Search/filter models

Authenticated

200

GET

/models/{model_id}

Model details

Authenticated

200

GET

/models/{model_id}/versions

Model versions

Authenticated

200

GET

/models/{model_id}/benchmarks

Benchmark observations

Authenticated

200

GET

/benchmarks

Benchmark definitions

Authenticated

200

GET

/benchmarks/observations

Query benchmark observations

Authenticated

200

GET

/benchmarks/sources

Evidence sources

Authenticated

200

GET

/models/pricing

Historical pricing observations

Authenticated

200

POST

/admin/models/providers

Create/update provider

Platform admin

201

POST

/admin/models

Create model

Platform admin

201

POST

/admin/models/{model_id}/versions

Add model version

Platform admin

201

POST

/admin/benchmarks/observations

Ingest benchmark observation

Platform admin

201

POST

/admin/models/pricing-observations

Ingest price observation

Platform admin

201

9.4 Model Advisor
Method

Endpoint

Purpose

Permission

Success

POST

/recommendations

Create recommendation request

Project developer+

201

POST

/recommendations/{request_id}/runs

Execute recommendation

Project developer+

202

GET

/recommendations/{request_id}

Recommendation request/details

Project member

200

GET

/recommendation-runs/{run_id}

Recommendation run status/result

Project member

200

GET

/recommendation-runs/{run_id}/candidates

Ranked candidates/evidence

Project member

200

9.5 Knowledge management
Method

Endpoint

Purpose

Permission

Success

POST

/projects/{project_id}/documents

Upload document

Project developer+

202

GET

/projects/{project_id}/documents

List documents

Project member

200

GET

/documents/{document_id}

Document details

Project member

200

POST

/documents/{document_id}/versions

Upload new document version

Project developer+

202

GET

/documents/{document_id}/versions

Version history

Project member

200

GET

/documents/{document_id}/processing-status

Processing status

Project member

200

POST

/documents/{document_id}/reprocess

Reprocess version

Project developer+

202

DELETE

/documents/{document_id}

Soft-delete and schedule cleanup

Project admin

202

9.6 Test generation and review
Method

Endpoint

Purpose

Permission

Success

POST

/projects/{project_id}/generation-runs

Start generation

Project developer+

202

GET

/generation-runs/{run_id}

Generation status

Project member

200

GET

/generation-runs/{run_id}/candidates

List generated candidates

Project member

200

GET

/generation-candidates/{candidate_id}

Candidate/evidence detail

Project member

200

POST

/generation-candidates/{candidate_id}/review

Review candidate

Reviewer+

201

POST

/test-suites

Create suite

Project developer+

201

GET

/test-suites

List suites

Project member

200

GET

/test-suites/{suite_id}

Suite details

Project member

200

POST

/test-suites/{suite_id}/versions

Create draft version

Project developer+

201

GET

/test-suites/{suite_id}/versions

List suite versions

Project member

200

POST

/test-suite-versions/{version_id}/tests

Add/update draft tests

Project developer+

201

POST

/test-suite-versions/{version_id}/submit-review

Submit for approval

Project developer+

202

POST

/test-suite-versions/{version_id}/approve

Approve suite version

Reviewer+

200

GET

/test-suite-versions/{version_id}/tests

List cases

Project member

200

POST

/test-suites/{suite_id}/export

Export suite/adapters

Project member

202

9.7 Chatbot connectors
Method

Endpoint

Purpose

Permission

Success

POST

/chatbots

Register chatbot connection

Project developer+

201

GET

/chatbots

List connections

Project member

200

GET

/chatbots/{connection_id}

Connection details

Project member

200

PATCH

/chatbots/{connection_id}

Update logical connection metadata

Project developer+

200

POST

/chatbots/{connection_id}/versions

Create connector version

Project developer+

201

GET

/chatbots/{connection_id}/versions

List connector versions

Project member

200

POST

/chatbots/{connection_id}/test-connection

Validate connector

Project developer+

202

POST

/chatbots/{connection_id}/activate

Activate validated version

Project admin

200

9.8 Test execution
Method

Endpoint

Purpose

Permission

Success

POST

/test-runs

Start execution

Project developer+

202

GET

/test-runs

List runs

Project member

200

GET

/test-runs/{run_id}

Run details and summary

Project member

200

GET

/test-runs/{run_id}/cases

Per-case execution results

Project member

200

GET

/test-run-cases/{case_id}

Case execution details

Project member

200

GET

/test-run-cases/{case_id}/attempts

Attempt/retry history

Project member

200

GET

/test-run-cases/{case_id}/responses

Captured responses

Project member

200

POST

/test-runs/{run_id}/cancel

Cancel run

Project developer+

202

GET

/jobs/{job_id}

Background job status

Authorized
owner/project
member

200

9.9 Evaluation and failure diagnosis
Method

Endpoint

Purpose

Permission

Success

POST

/test-runs/{run_id}/evaluate

Start evaluation

Project developer+

202

GET

/evaluation-runs/{evaluation_run_id}

Evaluation summary

Project member

200

GET

/evaluation-runs/{evaluation_run_id}/results

Evaluation results

Project member

200

GET

/failure-diagnoses

List diagnoses

Project member

200

GET

/failure-diagnoses/{diagnosis_id}

Diagnosis and evidence

Project member

200

PATCH

/failure-diagnoses/{diagnosis_id}

Update workflow status/notes

Project reviewer+

200

9.10 Regression and release management
Method

Endpoint

Purpose

Permission

Success

POST

/regressions/compare

Compare baseline and candidate runs

Project developer+

202

GET

/regressions/{comparison_id}

Regression summary

Project member

200

GET

/regressions/{comparison_id}/items

Regression details

Project member

200

POST

/release-policies

Create release policy

Project admin

201

GET

/release-policies

List policies

Project member

200

PATCH

/release-policies/{policy_id}

Update draft policy/create new version

Project admin

200

POST

/release-policies/{policy_id}/versions

Create immutable policy version

Project admin

201

POST

/release-decisions/evaluate

Evaluate release gate

CI token/Project
developer+

202

GET

/release-decisions/{decision_id}

Decision and evidence

Project member

200

POST

/release-decisions/{decision_id}/review

Record human review

Authorized reviewer

200

9.11 Reporting and audit
Method

Endpoint

Purpose

Permission

Success

GET

/reports

List reports

Project member

200

POST

/reports

Generate report

Project member

## 6. Key request/response examples
202

GET

/reports/{report_id}

Report status/metadata

Project member

200

GET

/reports/{report_id}/download

Download report

Project member

200

GET

/audit-events

Query authorized audit events

Project admin/auditor

200

10. Key request and response contracts
10.1 Create a test run
POST /api/v1/test-runs
Idempotency-Key: <unique-client-generated-key>
{
"project_id": "uuid",
"chatbot_connection_id": "uuid",
"connector_version_id": "uuid",
"suite_version_id": "uuid",
"run_name": "HR chatbot reliability run",
"trigger_type": "manual",
"execution_config": {
"concurrency": 5,
"timeout_seconds": 30,
"retry_limit": 2
}
}
202 Accepted
{
"success": true,
"data": {
"run_id": "uuid",
"job_id": "uuid",
"status": "queued"
},
"meta": { "request_id": "uuid" }
}

10.2 Start test generation
POST /api/v1/projects/{project_id}/generation-runs
{
"document_version_ids": ["uuid", "uuid"],
"generation_type": "mixed",
"configuration": {
"normal_tests": 20,
"tricky_tests": 15,
"security_tests": 15,
"require_evidence": true
}
}
202 Accepted
{
"success": true,
"data": {
"generation_run_id": "uuid",
"job_id": "uuid",
"status": "queued"
}
}

Requested candidate counts are targets, not guaranteed outputs. The system must report generated, rejected, duplicate and
validation-failed counts.

10.3 Evaluate release
POST /api/v1/release-decisions/evaluate
{
"project_id": "uuid",
"test_run_id": "uuid",
"evaluation_run_id": "uuid",
"regression_comparison_id": "uuid",
"release_policy_id": "uuid"

## 7. OpenAPI requirements
}
{
"success": true,
"data": {
"release_decision_id": "uuid",
"decision": "BLOCK",
"blocking_rules": [
{
"rule": "critical_security_failure",
"actual_value": 1,
"expected_value": 0
}
],
"reason": "A critical security condition failed."
}
}

The backend computes the decision from persisted run/evaluation/regression data and an immutable policy version. It must not trust
client-supplied metric values.

10.4 Background job status
GET /api/v1/jobs/{job_id}
{
"success": true,
"data": {
"job_id": "uuid",
"task_type": "test_execution",
"status": "running",
"progress": { "completed": 40, "total": 100 },
"retry_count": 0,
"created_at": "2026-12-09T10:00:00Z"
}
}

11. OpenAPI specification requirements
FastAPI should generate the canonical OpenAPI 3.1 document from the Pydantic request/response models. Keep a reviewed
snapshot in docs/api/openapi.json and fail CI if the generated specification unexpectedly changes.

11.1 Required OpenAPI components
• Security scheme: HTTP Bearer JWT for user sessions; separate scoped CI credentials or service tokens for pipeline use.
• Reusable schemas: SuccessEnvelope, ErrorEnvelope, PaginationMeta, User, Project, Membership, JobStatus, RunSummary,
ReleaseDecision.
• Reusable parameters: ProjectId, RunId, Page, PageSize, IdempotencyKey.
• Reusable responses: Unauthorized, Forbidden, NotFound, Conflict, ValidationError, RateLimited, DependencyUnavailable.
• Tags per domain and stable operation IDs.
• Explicit requestBody, response schemas, status codes, security requirements and examples for every operation.

11.2 Example OpenAPI security and response schema
openapi: 3.1.0
info:
title: AI Model Intelligence & Reliability Platform API
version: 1.0.0
servers:
- url: /api/v1
security:
- BearerAuth: []
components:
securitySchemes:
BearerAuth:
type: http
scheme: bearer
bearerFormat: JWT
schemas:
ErrorEnvelope:
