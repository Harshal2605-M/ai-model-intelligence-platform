# Implementation Plan

**Delivery target:** Three days. This is a prioritized execution plan, not a claim of guaranteed enterprise production readiness. Implement one bounded module/task at a time with Claude Code.

## 1. Execution principles
- Read `CLAUDE.md` and the relevant design documents before every task.
- Follow dependency order; do not implement all modules in one broad code-generation prompt.
- For each task: inspect current files → propose changes → implement → run targeted tests → run relevant suite → inspect diff → update docs/status.
- No invented schema, endpoint, enum, state transition or cross-module table mutation without explicit review.
- Keep a working end-to-end slice and record deferred hardening honestly.

## 2. Dependency order
1. Repository/configuration/shared infrastructure.
2. Database engine, migrations and common ORM conventions.
3. Identity, authentication, projects and authorization.
4. Storage abstraction and background-job foundation.
5. Model catalog and benchmark evidence.
6. Model Advisor.
7. Knowledge ingestion and vector retrieval.
8. Test generation and evidence validation.
9. Test suite review, approval and versioning.
10. Chatbot connector and connection test.
11. Test execution and response capture.
12. Evaluation engine.
13. Failure diagnosis and regression.
14. Release policy and CI gate.
15. Reports, audit, observability, security and E2E hardening.

## 3. Day 1 — Foundation
### Tasks
- Initialize monorepo, branch strategy, `.gitignore`, `.env.example`, README and Docker Compose.
- Scaffold FastAPI app, React/TypeScript frontend, configuration and health endpoints.
- Configure PostgreSQL, SQLAlchemy 2.0, Alembic and UUID/time/JSON conventions.
- Implement common error envelope, request ID, logging and configuration validation.
- Implement password hashing (Argon2id), access/refresh token design and identity/project membership authorization. Confirm refresh-session persistence before implementing rotation/revocation.
- Implement project creation with OWNER membership in one transaction and owner-retention rules.
- Implement local storage adapter and storage factory; keep Azure Blob as future adapter.
- Implement Celery + Redis worker skeleton and durable job status.
- Add model provider/model/version/capability and benchmark source/definition/observation foundation.
- Establish GitHub Actions lint/type/unit/migration checks.
### Exit criteria
- Backend and frontend boot.
- PostgreSQL migrations apply cleanly.
- Auth/project authorization and tenant-isolation tests pass.
- Local upload/storage safety tests pass.
- Basic catalog and benchmark APIs work.

## 4. Day 2 — Core workflows
### Tasks
- Implement recommendation request/run/candidate persistence, hard filters, configurable scoring and evidence snapshots.
- Implement document upload/versioning, extraction, chunking, embeddings and project-filtered Qdrant retrieval.
- Implement bounded LangGraph generation workflow; store prompt/graph/provider/model versions.
- Implement evidence validation, duplicate/quality checks and candidate review.
- Implement immutable test-suite versions and approval.
- Implement configurable REST chatbot connector, secret references, request/response mapping, SSRF defenses and connection test.
- Implement async test execution, attempts, responses, retry policy and cancellation.
- Implement initial deterministic evaluators plus calibrated LLM judge adapter.
### Exit criteria
- A knowledge document can produce evidence-backed test candidates.
- A reviewer can approve a versioned suite.
- An approved suite can execute against a connected chatbot.
- Responses and initial evaluation results persist and are inspectable.

## 5. Day 3 — Reliability and release
### Tasks
- Implement failure diagnosis with observed-fact vs hypothesis distinction.
- Implement compatible-run regression comparison and mismatch reporting.
- Implement versioned release policies, persisted decisions and server-side rule evaluation.
- Implement CI API/CLI integration; only PASS permits promotion.
- Implement reports, audit events and request/job/run trace linkage.
- Add golden datasets, adversarial/security tests, tenant-isolation tests and regression tests.
- Add performance smoke tests, provider timeout/rate-limit handling and operational dashboards/telemetry.
- Validate Docker builds, environment configuration and deployment smoke tests.
- Document known limitations, deferred controls and operational runbook.
### Exit criteria
- End-to-end path works: upload → generate → review → approve → connect → execute → evaluate → release decision.
- BLOCK, ERROR and unresolved REVIEW_REQUIRED fail closed.
- Core security, contract, database, golden and E2E tests pass.
- Build/deployment artifacts and monitoring are verified; limitations are documented.

## 6. Task acceptance checklist
- [ ] Scope and relevant schema/API clauses identified.
- [ ] Existing code inspected; planned file changes stated before editing.
- [ ] Authorization and project scope enforced.
- [ ] Validation, error handling and observability included.
- [ ] Unit and relevant integration/contract tests added.
- [ ] Migrations and rollback behavior reviewed.
- [ ] No secrets or unsafe file/network behavior introduced.
- [ ] Tests run and results reported.
- [ ] Diff reviewed; docs updated.
- [ ] No unrelated changes.

## 7. Risk and scope management
- The three-day timeline can deliver a demonstrable, testable end-to-end slice; it cannot guarantee exhaustive benchmark coverage, full production hardening, security certification or multi-region scale.
- Prioritize the complete core workflow over superficial implementation of every dashboard and integration. Keep interfaces and module boundaries ready for later completion.
- Treat provider APIs, benchmark licensing, email delivery, Azure hosting choices and policy/evaluator versioning as explicit decisions.
