# API Contracts

**Status:** Approved route and behavior baseline, amended by `docs/DECISIONS.md`.

**Canonical base path:** `/api/v1`  
**Protocol:** HTTPS in deployed environments; JSON REST APIs.  
**OpenAPI:** Generate OpenAPI 3.1 from the implemented FastAPI/Pydantic models. The complete OpenAPI JSON does not exist until generated from the running application.

## 1. Contract rules
- Authentication: short-lived Bearer access token plus rotating/revocable refresh-session token. The access token is returned in the response body and sent as `Authorization: Bearer <token>`. The refresh token travels only in an HttpOnly cookie (Section 7.7) and is never returned in a body. Every authenticated request re-checks that the token's session is active and the user is active, so logout and session revocation take effect immediately.
- Production registration: email verification is required before login; development may explicitly disable verification. `POST /auth/verify-email` consumes a single-use token.
- Authorization: project membership and role are enforced server-side for every project resource, including resources addressed by un-nested IDs.
- Resource lookup: return 404 for a non-member to conceal project resource existence; return 403 to an active member who lacks the required role.
- Project IDs in request payloads are identifiers, not authorization credentials.
- Request validation: Pydantic v2; reject unknown fields for sensitive/configuration requests where practical.
- Pagination: `page` and `page_size` or cursor pagination; enforce a maximum page size.
- Async jobs: return 202 Accepted with resource/run ID and job ID; poll job/resource status.
- Idempotency: support `Idempotency-Key` for retriable create/run/release operations.
- Concurrency: immutable versions; explicit version creation or optimistic concurrency for mutable resources.
- Errors: stable machine-readable codes; never leak stack traces, secrets or internal details.
- Observability: propagate `request_id` and trace context into workers and downstream calls.
- Request ID: every response, success or error, includes an `X-Request-ID` header equal to `meta.request_id`. A client-supplied `X-Request-ID` is preserved when it is a canonical hyphenated UUID (returned in lower case); a missing or malformed value is replaced with a server-generated UUID.

## 2. Success envelope

```json
{
  "success": true,
  "data": { "id": "resource-uuid", "status": "created" },
  "meta": { "request_id": "request-uuid" }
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
  "meta": { "request_id": "request-uuid" }
}
```

### 3.1 Error-code catalog

Clients must branch on `error.code`; `error.message` is human-readable text.

| Code | HTTP status | Returned when | Behavior |
|---|---|---|---|
| `INVALID_VERIFICATION_TOKEN` | 400 | An email-verification token is unknown, expired or already consumed | Message: "The verification token is invalid or has expired."; the three cases are not distinguished. |
| `UNAUTHENTICATED` | 401 | Missing, malformed, expired or revoked access token; invalid login credentials; missing or invalid refresh cookie | Bearer-protected routes add `WWW-Authenticate: Bearer`. Login uses one message for unknown email, wrong password and inactive account: "Invalid email or password." |
| `REFRESH_TOKEN_REUSED` | 401 | An already-rotated refresh token is presented | The whole session family is revoked and the refresh cookie is cleared; the user must log in again. |
| `FORBIDDEN` | 403 | The authenticated user lacks the required platform role, or a cookie-using auth request fails the Origin/Fetch-Metadata check | Message: "You do not have permission to perform this action." |
| `EMAIL_NOT_VERIFIED` | 403 | Correct credentials, but email verification is required and not complete | Returned only after the password is verified, so it does not reveal whether an email is registered. |
| `RESOURCE_NOT_FOUND` | 404 | No route matches the request path, or a resource is not found or is concealed from a non-member | Message: "The requested resource was not found."; `details` is empty. |
| `CONFLICT` | 409 | The request conflicts with current state (for example a platform role already assigned, or revoking the last `PLATFORM_ADMIN`) | `details` is empty. |
| `EMAIL_ALREADY_REGISTERED` | 409 | Registration with a normalized email that already has an account | |
| `RATE_LIMITED` | 429 | A rate limit for the endpoint was exceeded | `Retry-After` header gives the seconds until the window resets. |
| `METHOD_NOT_ALLOWED` | 405 | The path exists but does not support the HTTP method | Message: "The HTTP method is not allowed for this resource."; `details` is empty; the `Allow` response header lists the supported methods. |
| `VALIDATION_ERROR` | 422 | Path, query, header or body parameters fail Pydantic validation, including a malformed JSON body | Message: "The request failed validation."; `details` contains one item per failed field. The rejected input value is never echoed. |
| `DEPENDENCY_UNAVAILABLE` | 503 | A required dependency is unreachable (readiness probe, rate limiter) or not configured (email delivery) | Message: "A required dependency is unavailable."; `details` contains one item per unavailable dependency: `{"field": "<dependency>", "message": "Dependency is unavailable.", "type": "dependency_unavailable"}`. Connection strings, hosts and driver errors are never returned. |
| `INTERNAL_ERROR` | 500 | An unexpected, unhandled server error occurs | Message: "An unexpected internal error occurred."; `details` is empty. Exception type, message and stack trace are never returned, in any environment; they are logged server-side with the request ID. |

Each `VALIDATION_ERROR` detail item has this shape:

```json
{
  "field": "body.name",
  "message": "Field required",
  "type": "missing"
}
```

`field` is the dotted location of the failing value (for example `query.limit` or `body.quantity`), `message` describes the failure, and `type` is the machine-readable validation error type (for example `missing`, `int_parsing` or `json_invalid`).

## 4. HTTP status conventions

| Status | Meaning |
|---|---|
| 200 | Successful retrieval or operation |
| 201 | Resource created |
| 202 | Asynchronous operation accepted |
| 204 | Successful operation with no response body |
| 400 | Malformed or invalid request |
| 401 | Authentication required or invalid |
| 403 | Active member lacks required permission |
| 404 | Resource not found or intentionally concealed from non-member |
| 405 | HTTP method not allowed for the resource |
| 409 | Version conflict or invalid state transition |
| 422 | Schema/semantic validation failure |
| 429 | Rate limit exceeded |
| 500 | Unexpected internal error |
| 502 | External provider/target API error |
| 503 | Dependency unavailable |

## 5. Project role and permission semantics

| Role | Permissions |
|---|---|
| OWNER | All project permissions; ownership transfer and project closure |
| ADMIN | Manage members/settings, connectors, release policies and audit; cannot remove/demote last active OWNER |
| DEVELOPER | Create/edit drafts, recommendations, generation, connectors, runs, evaluations and regressions |
| REVIEWER | Review candidates, approve suite versions, update diagnosis workflow and review release decisions |
| VIEWER | Read-only access to project resources |

- `Developer+` = OWNER, ADMIN or DEVELOPER.
- `Reviewer+` = OWNER, ADMIN or REVIEWER.
- A user cannot approve a suite version they authored. OWNER/ADMIN may approve another user's submission.
- There is no AUDITOR project role in the initial role model; audit query is OWNER/ADMIN only.
- For un-nested resource routes (`/documents/{id}`, `/test-runs/{id}`, etc.), resolve the owning project before authorizing.
- A project non-member receives 404; a member with insufficient permission receives 403.
- `/jobs/{job_id}`: project jobs are visible to active project members; non-members receive 404. Global jobs are visible only to the initiating user or PLATFORM_ADMIN.

## 6. Complete REST endpoint catalog

This catalog preserves the route surface from the approved technical specification and resolves permission labels using the role matrix above. Request/response Pydantic schemas and operation IDs must be generated and validated in the final OpenAPI artifact.

| Method | Endpoint | Purpose | Permission | Success |
|---|---|---|---|---|
| `GET` | `/health/live` | Liveness probe | Public | `200` |
| `GET` | `/health/ready` | Readiness probe (PostgreSQL and Redis) | Public | `200` |
| `POST` | `/auth/register` | Register account | Public | `201` |
| `POST` | `/auth/verify-email` | Verify email address using a single-use token | Public | `200` |
| `POST` | `/auth/resend-verification` | Issue a new verification email; same response whether or not the email exists | Public | `200` |
| `POST` | `/auth/login` | Authenticate user | Public | `200` |
| `POST` | `/auth/refresh` | Rotate refresh token | Refresh token | `200` |
| `POST` | `/auth/logout` | Revoke refresh/session | Authenticated | `204` |
| `GET` | `/auth/me` | Current user profile | Authenticated | `200` |
| `GET` | `/platform/roles` | List platform roles | PLATFORM_ADMIN | `200` |
| `POST` | `/users/{user_id}/platform-roles` | Assign platform role | PLATFORM_ADMIN | `201` |
| `DELETE` | `/users/{user_id}/platform-roles/{role_id}` | Revoke platform role | PLATFORM_ADMIN | `204` |
| `POST` | `/projects` | Create project and owner membership | Authenticated | `201` |
| `GET` | `/projects` | List accessible projects | Authenticated | `200` |
| `GET` | `/projects/{project_id}` | Get project | Project member | `200` |
| `PATCH` | `/projects/{project_id}` | Update project | OWNER or ADMIN | `200` |
| `POST` | `/projects/{project_id}/archive` | Archive project | OWNER or ADMIN | `200` |
| `GET` | `/projects/{project_id}/members` | List memberships | Project member | `200` |
| `POST` | `/projects/{project_id}/members` | Invite/add member | OWNER or ADMIN | `201` |
| `PATCH` | `/projects/{project_id}/members/{user_id}` | Change role/status | OWNER or ADMIN | `200` |
| `DELETE` | `/projects/{project_id}/members/{user_id}` | Remove member | OWNER or ADMIN | `204` |
| `GET` | `/models/providers` | List model providers | Authenticated | `200` |
| `GET` | `/models` | Search/filter models | Authenticated | `200` |
| `GET` | `/models/{model_id}` | Model details | Authenticated | `200` |
| `GET` | `/models/{model_id}/versions` | Model versions | Authenticated | `200` |
| `GET` | `/models/{model_id}/benchmarks` | Benchmark observations | Authenticated | `200` |
| `GET` | `/benchmarks` | Benchmark definitions | Authenticated | `200` |
| `GET` | `/benchmarks/observations` | Query benchmark observations | Authenticated | `200` |
| `GET` | `/benchmarks/sources` | Evidence sources | Authenticated | `200` |
| `GET` | `/models/pricing` | Historical pricing observations | Authenticated | `200` |
| `POST` | `/admin/models/providers` | Create/update provider | PLATFORM_ADMIN | `201` |
| `POST` | `/admin/models` | Create model | PLATFORM_ADMIN | `201` |
| `POST` | `/admin/models/{model_id}/versions` | Add model version | PLATFORM_ADMIN | `201` |
| `POST` | `/admin/benchmarks/observations` | Ingest benchmark observation | PLATFORM_ADMIN | `201` |
| `POST` | `/admin/models/pricing-observations` | Ingest price observation | PLATFORM_ADMIN | `201` |
| `POST` | `/recommendations` | Create recommendation request | OWNER, ADMIN or DEVELOPER | `201` |
| `POST` | `/recommendations/{request_id}/runs` | Execute recommendation | OWNER, ADMIN or DEVELOPER | `202` |
| `GET` | `/recommendations/{request_id}` | Recommendation request/details | Project member | `200` |
| `GET` | `/recommendation-runs/{run_id}` | Recommendation run status/result | Project member | `200` |
| `GET` | `/recommendation-runs/{run_id}/candidates` | Ranked candidates/evidence | Project member | `200` |
| `POST` | `/projects/{project_id}/documents` | Upload document | OWNER, ADMIN or DEVELOPER | `202` |
| `GET` | `/projects/{project_id}/documents` | List documents | Project member | `200` |
| `GET` | `/documents/{document_id}` | Document details | Project member | `200` |
| `POST` | `/documents/{document_id}/versions` | Upload new document version | OWNER, ADMIN or DEVELOPER | `202` |
| `GET` | `/documents/{document_id}/versions` | Version history | Project member | `200` |
| `GET` | `/documents/{document_id}/processing-status` | Processing status | Project member | `200` |
| `POST` | `/documents/{document_id}/reprocess` | Reprocess version | OWNER, ADMIN or DEVELOPER | `202` |
| `DELETE` | `/documents/{document_id}` | Soft-delete and schedule cleanup | OWNER or ADMIN | `202` |
| `POST` | `/projects/{project_id}/generation-runs` | Start generation | OWNER, ADMIN or DEVELOPER | `202` |
| `GET` | `/generation-runs/{run_id}` | Generation status | Project member | `200` |
| `GET` | `/generation-runs/{run_id}/candidates` | List generated candidates | Project member | `200` |
| `GET` | `/generation-candidates/{candidate_id}` | Candidate/evidence detail | Project member | `200` |
| `POST` | `/generation-candidates/{candidate_id}/review` | Review candidate | OWNER, ADMIN or REVIEWER | `201` |
| `POST` | `/test-suites` | Create suite | OWNER, ADMIN or DEVELOPER | `201` |
| `GET` | `/test-suites` | List suites | Project member | `200` |
| `GET` | `/test-suites/{suite_id}` | Suite details | Project member | `200` |
| `POST` | `/test-suites/{suite_id}/versions` | Create draft version | OWNER, ADMIN or DEVELOPER | `201` |
| `GET` | `/test-suites/{suite_id}/versions` | List suite versions | Project member | `200` |
| `POST` | `/test-suite-versions/{version_id}/tests` | Add/update draft tests | OWNER, ADMIN or DEVELOPER | `201` |
| `POST` | `/test-suite-versions/{version_id}/submit-review` | Submit for approval | OWNER, ADMIN or DEVELOPER | `202` |
| `POST` | `/test-suite-versions/{version_id}/approve` | Approve suite version | OWNER, ADMIN or REVIEWER | `200` |
| `GET` | `/test-suite-versions/{version_id}/tests` | List cases | Project member | `200` |
| `POST` | `/test-suites/{suite_id}/export` | Export suite/adapters | Project member | `202` |
| `POST` | `/chatbots` | Register chatbot connection | OWNER, ADMIN or DEVELOPER | `201` |
| `GET` | `/chatbots` | List connections | Project member | `200` |
| `GET` | `/chatbots/{connection_id}` | Connection details | Project member | `200` |
| `PATCH` | `/chatbots/{connection_id}` | Update logical connection metadata | OWNER, ADMIN or DEVELOPER | `200` |
| `POST` | `/chatbots/{connection_id}/versions` | Create connector version | OWNER, ADMIN or DEVELOPER | `201` |
| `GET` | `/chatbots/{connection_id}/versions` | List connector versions | Project member | `200` |
| `POST` | `/chatbots/{connection_id}/test-connection` | Validate connector | OWNER, ADMIN or DEVELOPER | `202` |
| `POST` | `/chatbots/{connection_id}/activate` | Activate validated version | OWNER or ADMIN | `200` |
| `POST` | `/test-runs` | Start execution | OWNER, ADMIN or DEVELOPER | `202` |
| `GET` | `/test-runs` | List runs | Project member | `200` |
| `GET` | `/test-runs/{run_id}` | Run details and summary | Project member | `200` |
| `GET` | `/test-runs/{run_id}/cases` | Per-case execution results | Project member | `200` |
| `GET` | `/test-run-cases/{case_id}` | Case execution details | Project member | `200` |
| `GET` | `/test-run-cases/{case_id}/attempts` | Attempt/retry history | Project member | `200` |
| `GET` | `/test-run-cases/{case_id}/responses` | Captured responses | Project member | `200` |
| `POST` | `/test-runs/{run_id}/cancel` | Cancel run | OWNER, ADMIN or DEVELOPER | `202` |
| `GET` | `/jobs/{job_id}` | Background job status | initiator or active project member | `200` |
| `POST` | `/test-runs/{run_id}/evaluate` | Start evaluation | OWNER, ADMIN or DEVELOPER | `202` |
| `GET` | `/evaluation-runs/{evaluation_run_id}` | Evaluation summary | Project member | `200` |
| `GET` | `/evaluation-runs/{evaluation_run_id}/results` | Evaluation results | Project member | `200` |
| `GET` | `/failure-diagnoses` | List diagnoses | Project member | `200` |
| `GET` | `/failure-diagnoses/{diagnosis_id}` | Diagnosis and evidence | Project member | `200` |
| `PATCH` | `/failure-diagnoses/{diagnosis_id}` | Update workflow status/notes | OWNER, ADMIN or REVIEWER | `200` |
| `POST` | `/regressions/compare` | Compare baseline and candidate runs | OWNER, ADMIN or DEVELOPER | `202` |
| `GET` | `/regressions/{comparison_id}` | Regression summary | Project member | `200` |
| `GET` | `/regressions/{comparison_id}/items` | Regression details | Project member | `200` |
| `POST` | `/release-policies` | Create release policy | OWNER or ADMIN | `201` |
| `GET` | `/release-policies` | List policies | Project member | `200` |
| `PATCH` | `/release-policies/{policy_id}` | Update draft policy/create new version | OWNER or ADMIN | `200` |
| `POST` | `/release-policies/{policy_id}/versions` | Create immutable policy version | OWNER or ADMIN | `201` |
| `POST` | `/release-decisions/evaluate` | Evaluate release gate | scoped CI token or project developer role | `202` |
| `GET` | `/release-decisions/{decision_id}` | Decision and evidence | Project member | `200` |
| `POST` | `/release-decisions/{decision_id}/review` | Record human review | OWNER, ADMIN or REVIEWER | `200` |
| `GET` | `/reports` | List reports | Project member | `200` |
| `POST` | `/reports` | Generate report | Project member | `202` |
| `GET` | `/reports/{report_id}` | Report status/metadata | Project member | `200` |
| `GET` | `/reports/{report_id}/download` | Download report | Project member | `200` |
| `GET` | `/audit-events` | Query authorized audit events | Project admin (OWNER/ADMIN) | `200` |

## 7. Key request/response contracts

### 7.1 Create a test run

`POST /api/v1/test-runs`  
Header: `Idempotency-Key: <unique-client-generated-key>`

```json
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
```

`202 Accepted`

```json
{
  "success": true,
  "data": {
    "run_id": "uuid",
    "job_id": "uuid",
    "status": "queued"
  },
  "meta": { "request_id": "uuid" }
}
```

### 7.2 Start test generation

`POST /api/v1/projects/{project_id}/generation-runs`

```json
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
```

`202 Accepted`

```json
{
  "success": true,
  "data": {
    "generation_run_id": "uuid",
    "job_id": "uuid",
    "status": "queued"
  },
  "meta": { "request_id": "uuid" }
}
```

Requested candidate counts are targets, not guaranteed outputs. Report generated, rejected, duplicate and validation-failed counts.

### 7.3 Evaluate a release

`POST /api/v1/release-decisions/evaluate`

```json
{
  "project_id": "uuid",
  "test_run_id": "uuid",
  "evaluation_run_id": "uuid",
  "regression_comparison_id": "uuid",
  "release_policy_id": "uuid"
}
```

Example response data:

```json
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
  },
  "meta": { "request_id": "uuid" }
}
```

The backend computes the decision from persisted run/evaluation/regression data and an immutable policy version. It must not trust client-supplied metric values. Only `PASS` permits promotion; `BLOCK`, `ERROR` and unresolved `REVIEW_REQUIRED` fail closed.

### 7.4 Background job status

`GET /api/v1/jobs/{job_id}`

```json
{
  "success": true,
  "data": {
    "job_id": "uuid",
    "task_type": "test_execution",
    "status": "running",
    "progress": { "completed": 40, "total": 100 },
    "retry_count": 0,
    "created_at": "2026-12-09T10:00:00Z"
  },
  "meta": { "request_id": "uuid" }
}
```

Job status access follows the ownership rules in Section 5. Progress is persisted in `background_jobs.progress`; the initiating user is persisted in `background_jobs.initiated_by`.

### 7.5 Liveness probe

`GET /api/v1/health/live`

- Authentication: none (Public).
- Optional request header: `X-Request-ID: <uuid>`

Reports that the API process is running and able to serve HTTP requests. It does not check PostgreSQL, Redis or any other dependency; dependency checks belong to a separate readiness endpoint.

`200 OK`

Header: `X-Request-ID: <request-uuid>`

```json
{
  "success": true,
  "data": { "status": "ok" },
  "meta": { "request_id": "request-uuid" }
}
```

`meta.request_id` always equals the `X-Request-ID` response header. Request ID handling follows the Request ID rule in Section 1. Other methods on this path return `405 METHOD_NOT_ALLOWED`.

### 7.6 Readiness probe

`GET /api/v1/health/ready`

- Authentication: none (Public).
- Optional request header: `X-Request-ID: <uuid>`

Reports whether this instance can serve traffic: PostgreSQL must answer a trivial query and Redis must answer `PING`, each within its configured timeout. Use it to route traffic, not to restart containers; liveness (7.5) is the restart signal.

`200 OK`

```json
{
  "success": true,
  "data": { "status": "ready", "checks": { "database": "ok", "redis": "ok" } },
  "meta": { "request_id": "request-uuid" }
}
```

`503 Service Unavailable` (`DEPENDENCY_UNAVAILABLE`, see 3.1), listing only the unavailable dependencies:

```json
{
  "success": false,
  "error": {
    "code": "DEPENDENCY_UNAVAILABLE",
    "message": "A required dependency is unavailable.",
    "details": [
      { "field": "redis", "message": "Dependency is unavailable.", "type": "dependency_unavailable" }
    ]
  },
  "meta": { "request_id": "request-uuid" }
}
```

Both responses carry the `X-Request-ID` header. The failure reason is logged server-side with the request ID and exception type only.

### 7.7 Authentication

All paths are under `/api/v1/auth`. Request bodies reject unknown fields. Emails are normalized (trimmed, lower-cased) before use. Rate limits are listed in `DECISIONS.md` T3-D14; exceeding one returns `429 RATE_LIMITED` with `Retry-After`. If the rate limiter's store is unreachable the endpoint returns `503 DEPENDENCY_UNAVAILABLE`.

**Refresh cookie.** Name `refresh_token`; `HttpOnly`; `SameSite=Strict`; `Path=/api/v1/auth`; `Secure` outside development; `Max-Age` = seconds until the session family's hard expiry (seven days after login, never extended). Responses that carry tokens also send `Cache-Control: no-store`.

**Origin check.** Login, refresh and logout return `403 FORBIDDEN` when `Sec-Fetch-Site` is `cross-site`, or when an `Origin` header is present and not in the configured allow-list.

**User profile** (returned by register and `/auth/me`):

```json
{
  "id": "uuid",
  "email": "user@example.com",
  "full_name": "Ada Lovelace",
  "email_verified_at": null,
  "platform_roles": ["STANDARD_USER"],
  "created_at": "2026-12-09T10:00:00Z"
}
```

**Token response** (returned by login and refresh):

```json
{ "access_token": "<jwt>", "token_type": "bearer", "expires_in": 1800 }
```

| Endpoint | Request | Success | Errors |
|---|---|---|---|
| `POST /register` | `{"email", "password" (12–128 chars), "full_name" (1–150 chars)}` | `201`, user profile. A verification email is sent. | `409 EMAIL_ALREADY_REGISTERED`, `422`, `429`, `503` (no email provider configured) |
| `POST /verify-email` | `{"token"}` | `200`, `{"email_verified_at": "<timestamp>"}`. The token is consumed. | `400 INVALID_VERIFICATION_TOKEN`, `422`, `429` |
| `POST /resend-verification` | `{"email"}` | `200`, `{"message": "If an unverified account exists for this email, a verification email has been sent."}` — identical whether or not the account exists or is already verified | `422`, `429`, `503` (no email provider configured) |
| `POST /login` | `{"email", "password"}` | `200`, token response; sets the refresh cookie and starts a new session family | `401 UNAUTHENTICATED`, `403 EMAIL_NOT_VERIFIED`, `403 FORBIDDEN` (origin), `422`, `429` |
| `POST /refresh` | No body; refresh cookie | `200`, token response; replaces the refresh cookie. The presented token is rotated and cannot be used again. | `401 UNAUTHENTICATED` (missing, unknown, expired or revoked token, or inactive user), `401 REFRESH_TOKEN_REUSED` (family revoked, cookie cleared), `403 FORBIDDEN` (origin), `429` |
| `POST /logout` | No body; Bearer access token | `204`; revokes the token's session and clears the refresh cookie. The access token stops working immediately. | `401 UNAUTHENTICATED`, `403 FORBIDDEN` (origin) |
| `GET /me` | Bearer access token | `200`, user profile | `401 UNAUTHENTICATED` |

### 7.8 Platform roles

Requires a Bearer access token for a user holding `PLATFORM_ADMIN`; otherwise `401 UNAUTHENTICATED` or `403 FORBIDDEN`. Platform roles are read from the database on every request, so assignment and revocation take effect immediately.

| Endpoint | Request | Success | Errors |
|---|---|---|---|
| `GET /platform/roles` | — | `200`, `{"items": [{"id", "name", "description"}]}`. The seeded role set is small and fixed, so this list is not paginated. | `401`, `403` |
| `POST /users/{user_id}/platform-roles` | `{"role_id"}` | `201`, `{"user_id", "role": {"id", "name", "description"}, "assigned_at", "assigned_by"}` | `401`, `403`, `404 RESOURCE_NOT_FOUND` (user or role), `409 CONFLICT` (already assigned), `422` |
| `DELETE /users/{user_id}/platform-roles/{role_id}` | — | `204` | `401`, `403`, `404 RESOURCE_NOT_FOUND` (assignment does not exist), `409 CONFLICT` (would remove the last `PLATFORM_ADMIN`), `422` |

Assignments and revocations are recorded in `audit_events`.

## 8. OpenAPI 3.1 requirements
- FastAPI generates the canonical OpenAPI 3.1 document from Pydantic request/response models.
- Keep a reviewed snapshot at `docs/api/openapi.json`; fail CI if generated specification changes unexpectedly.
- Security schemes: HTTP Bearer JWT for user sessions; separate scoped CI credentials/service tokens for pipeline use.
- Reusable schemas: `SuccessEnvelope`, `ErrorEnvelope`, `PaginationMeta`, `User`, `Project`, `Membership`, `JobStatus`, `RunSummary`, `ReleaseDecision`.
- Reusable parameters: `ProjectId`, `RunId`, `Page`, `PageSize`, `IdempotencyKey`.
- Reusable responses: Unauthorized, Forbidden, NotFound, Conflict, ValidationError, RateLimited, DependencyUnavailable.
- Use tags per domain and stable operation IDs.
- Every operation declares requestBody, response schemas, status codes, security requirements and examples.
- Contract tests validate request/response shapes, status codes, authorization and backwards compatibility.

## 9. Decisions still required before later modules
- **Release-policy versioning (blocks Day 3 release-management implementation):** the source route catalog exposes immutable policy versions, but the baseline schema only has `release_policies.policy_version` and rules linked to the parent policy. Design an immutable `release_policy_versions` table and rule/version relationship before implementation; do not mutate historical policy rules.
- CI token lifecycle and storage must be finalized before production pipeline integration.
- Invitation endpoints and invitation-token persistence are deferred; Day 1 project membership may add existing registered users only.
- Error-code catalog can expand as concrete domain errors are implemented.

## 10. Source and implementation status

This file is the route and behavior contract baseline, not a generated OpenAPI document. The actual `openapi.json` is not complete until generated from the implemented FastAPI application and validated in CI.

**Generated snapshot status (T3).** `docs/api/openapi.json` is generated from the application with `python -m app.openapi_export` (run from `backend/`; `--check` fails if it is out of date). It contains only implemented operations: the health probes (7.5, 7.6), authentication (7.7) and platform roles (7.8). Section 6 routes that are not implemented yet are absent. Contract tests fail if the snapshot drifts from the application, if an operation is missing from the section 6 catalog, or if its success status differs from the catalog. Every operation documents the `X-Request-ID` response header and a `500 INTERNAL_ERROR` response through the shared components `#/components/headers/X-Request-ID` and `#/components/responses/InternalError`, and the bearer scheme declares `bearerFormat: JWT`. Section 8 items not yet reflected in the snapshot: shared components for the other error responses and for parameters (those responses are documented per operation), the `PaginationMeta`, `Project`, `Membership`, `JobStatus`, `RunSummary` and `ReleaseDecision` schemas, and CI credentials. The user schema is named `UserProfile`, not `User`.
