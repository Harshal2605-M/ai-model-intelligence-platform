# Implementation Plan

**Delivery target:** Three days for a demonstrable, testable end-to-end slice. The timeline does not guarantee exhaustive production hardening.  
**Execution mode:** One bounded task per feature branch; inspect, implement, test, review diff, then request approval before the next task.

## 1. Execution principles
- Treat `CLAUDE.md` and the docs under `docs/` as the repository source of truth.
- No silent schema, route, role, state or architecture changes. Update docs and migrations together.
- Keep the monolith modular; business modules call service interfaces for shared jobs/audit/storage/provider concerns.
- All project-owned resources require membership authorization; non-members receive 404, members with insufficient roles receive 403.
- Only release decision `PASS` allows promotion.
- Each task must report files changed, exact commands run, test results, limitations and next dependency-ready task.

## 2. Dependency order
1. Documentation baseline and approved decisions (complete before coding).
2. T1 backend application foundation.
3. T2 database and Docker infrastructure foundation.
4. T3 identity, refresh sessions, email verification, platform roles/bootstrap and minimal audit service.
5. T4 projects, memberships and project authorization.
6. T5 local storage adapter and safety tests.
7. T6 shared Celery/Redis job infrastructure and job status API.
8. T7 model catalog and benchmark foundation.
9. T8 frontend scaffold and API client.
10. T9 GitHub Actions quality gates.

## 3. Day 1 — Backend, database and identity foundation

### T1 — Backend application foundation
**Scope:** backend skeleton only; no database, authentication or frontend.

- FastAPI app factory and `/api/v1` router.
- Pydantic settings and environment validation.
- Standard success/error envelopes.
- Request ID middleware; preserve valid UUID input and replace malformed/missing values.
- Structured logging with secret/token/cookie redaction.
- Liveness endpoint and unit/contract tests.
- Python 3.12, uv, Ruff, mypy, pytest and HTTPX configuration.

**Acceptance:** app starts; liveness returns 200 in success envelope; `X-Request-ID` is present; 404/422/500 responses use the error envelope; non-development startup rejects placeholder secret and `DEBUG=true`; logs redact sensitive fields; Ruff, mypy and pytest pass.

### T2 — Database and local infrastructure foundation
- Docker Compose services for PostgreSQL and Redis; Qdrant may be included but idle until needed.
- SQLAlchemy 2.0 synchronous engine/session using psycopg 3.
- Declarative base, naming conventions, UUID/timestamp conventions and transaction/session dependencies.
- Alembic configuration and initial migration smoke test against disposable PostgreSQL.
- Readiness endpoint checks PostgreSQL and Redis; liveness remains independent of dependencies.

**Acceptance:** Compose services become healthy; migration upgrade/downgrade test passes; DB session lifecycle and readiness tests pass.

### T3 — Identity and authentication
- Users/platform roles and seeds (`PLATFORM_ADMIN`, `STANDARD_USER`).
- Argon2id password hashing.
- Short-lived access JWTs; hashed refresh-session persistence, rotation, logout/revocation and reuse detection.
- Email verification token persistence; development bypass only by explicit setting; production requires verified email.
- One-time secure CLI bootstrap for first platform administrator.
- `/auth/register`, `/auth/verify-email`, `/auth/resend-verification`, `/auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/me`.
- Refresh token in an HttpOnly, `SameSite=Strict` cookie scoped to `/api/v1/auth`, with Origin/Fetch-Metadata checks.
- `EmailSender` interface with in-memory test adapter and development-only file outbox.
- Redis-backed rate limits for login, registration, verification, resend and refresh.
- Platform-role endpoints: `GET /platform/roles`, `POST /users/{user_id}/platform-roles`, `DELETE /users/{user_id}/platform-roles/{role_id}`.
- `AuditService` interface and minimal writer to `audit_events`; identity actions are audited through it.
- Decisions: `DECISIONS.md` T3-D1 to T3-D16 and the implementation interpretations recorded there.
- `audit_events` is protected by database triggers against `UPDATE`, `DELETE` and `TRUNCATE`.

**Deferred (security review):** a separate least-privilege PostgreSQL role for the application (no `UPDATE`/`DELETE`/`TRUNCATE` on `audit_events`, no DDL), with migrations run as the owner. Impact: until then a compromised application connection running as the owner could disable the audit triggers. Follow-up: deployment hardening, before any production deployment.

**Acceptance:** password hashes are Argon2id; raw tokens never persist/log; refresh rotation/revocation/reuse tests pass (reuse revokes the whole family); logout invalidates the access token immediately; expired/consumed verification tokens fail; production login blocks unverified users; rate limits return 429; non-admins cannot manage platform roles; sensitive identity actions are audited without secrets; bootstrap is not exposed over HTTP; tests run against real PostgreSQL and Redis.

### T4 — Projects, memberships, authorization and audit
- Projects/memberships; project creation and OWNER membership in one transaction.
- Enforce at least one active OWNER and transactional ownership transfer.
- Role matrix from `DECISIONS.md`; self-approval restriction is applied when suite review is implemented.
- Resource-to-project lookup for un-nested IDs; 404 for non-members, 403 for members without permission.
- Membership and ownership changes are audited through the `AuditService` delivered in T3.
- Cross-project composite FK and authorization tests.

**Acceptance:** no project without owner membership; cannot remove last owner; cross-project access denied; non-member/member status distinction correct; sensitive membership changes audited with redaction.

### T5 — Local storage adapter
- Storage interface, local filesystem adapter and factory.
- Persist relative `storage_key`; config `STORAGE_BACKEND=local`, `LOCAL_STORAGE_PATH=./storage`.
- Validate extension, MIME/content, size, generated filename and path traversal.

**Acceptance:** adapter contract tests pass; files cannot escape configured storage root; storage data excluded from Git.

### T6 — Shared background job infrastructure
- Celery app and Redis broker.
- `JobService` and shared infrastructure repository for `background_jobs`.
- Persist initiating user, project, progress, retries, timestamps and cooperative cancellation.
- `GET /jobs/{job_id}` with requester/project authorization.

**Acceptance:** jobs are durable/observable; duplicate delivery does not create unsafe duplicate effects; progress and cancellation persist; project/global job visibility follows authorization rules.

### T7 — Model catalog and benchmark foundation
- Add providers, models, model versions, capabilities, benchmark sources/definitions/observations and pricing observations.
- Admin ingestion/read APIs and provenance/uniqueness tests.

**Acceptance:** model/catalog and benchmark records preserve source provenance; unknown values remain unknown; catalog APIs work.

### T8 — Frontend scaffold
- Vite + React + TypeScript + Tailwind.
- API client/service layer and typed envelope contracts.
- Basic application shell and login screen; no feature dashboard scope creep.

**Acceptance:** frontend builds; API base URL comes from environment; loading/error states and typed API client are present.

### T9 — GitHub Actions
- Ruff lint/format, mypy, pytest, migration validation and container builds.
- Extend protected workflows with integration/contract/security/AI golden/E2E/release gates as those modules arrive.

**Acceptance:** PR workflow runs reproducibly and blocks on failures; release promotion only on PASS.

### Day 1 exit criteria
- Backend app and tests pass.
- PostgreSQL/Redis Compose services and migrations pass.
- Authentication and project isolation work with tests.
- Audit/job/storage boundaries are established or explicitly deferred with impact recorded.

## 4. Day 2 — Core workflows
- Model Advisor and evidence-backed recommendation scoring.
- Document ingestion, extraction/chunking and Qdrant project filters.
- LangGraph test generation, evidence validation, duplicate/quality checks and human review.
- Immutable suite versioning and export.
- REST chatbot connector, secret references and SSRF defenses.
- Async execution, attempts/responses and initial deterministic evaluation.

**Exit criteria:** a document produces reviewed tests; an approved suite executes against a connected chatbot; results persist with request/job/trace linkage.

## 5. Day 3 — Reliability and release
- LLM-judge calibration and evaluation snapshots.
- Failure diagnosis, regression comparison and reports.
- Finalize immutable release-policy-version schema before coding release policy APIs (see `DECISIONS.md`, O1).
- Release policy evaluation and CI gate; security/adversarial tests; golden dataset; performance smoke tests; observability and deployment validation.

**Exit criteria:** a pipeline can execute tests, evaluate them, compare regressions and enforce `PASS`/`BLOCK`/`REVIEW_REQUIRED`/`ERROR` with traceable evidence. Only PASS promotes.

## 6. Task acceptance checklist
- [ ] Relevant design sections inspected; task scope restated.
- [ ] Existing code inspected; planned file changes stated before editing.
- [ ] Authorization and project scope enforced.
- [ ] Validation, error handling and observability included.
- [ ] Unit and relevant integration/contract tests added.
- [ ] Migrations and rollback behavior reviewed.
- [ ] No secrets or unsafe file/network behavior introduced.
- [ ] Exact tests/lint/type commands run and results reported.
- [ ] Diff reviewed; docs updated.
- [ ] No unrelated changes; wait for owner approval before next task.

## 7. Risk and scope management
- Three days can deliver a demonstrable, testable end-to-end slice; it cannot guarantee exhaustive benchmark coverage, full production hardening, security certification or multi-region scale.
- If time runs short, defer polish and secondary dashboards before tenant isolation, evidence provenance, test execution, evaluation correctness or fail-closed release behavior.
- Record every deferral with impact and follow-up. Do not silently skip quality gates.
