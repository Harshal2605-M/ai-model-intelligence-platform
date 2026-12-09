# CLAUDE.md — Project Instructions

## Project identity
You are working on the **AI Model Intelligence & Reliability Platform**. Product promise: **Select the right model. Test the chatbot. Integrate the tests. Prove reliability. Release with confidence.**

This repository is a monorepo. The approved design is the source of truth. Before coding, read the relevant documents: `docs/PRD.md`, `docs/ARCHITECTURE.md`, `docs/DATABASE_SCHEMA.md`, `docs/API_CONTRACTS.md`, `docs/TESTING_STRATEGY.md` and `docs/IMPLEMENTATION_PLAN.md`. Do not rely on chat history or assumptions when a repository document defines the decision.

## Product boundary
- The target chatbot is an existing external system connected through a configurable API. Default testing is black-box; do not require target source-code access.
- This platform is not another general-purpose RAG chatbot. RAG is an internal grounding mechanism for test generation.
- Generated tests are candidates until human-approved. Approved suite versions are immutable.

## Approved technology baseline
- Frontend: React + TypeScript + Tailwind CSS.
- Backend: Python + FastAPI + Pydantic v2.
- Persistence: PostgreSQL + SQLAlchemy 2.0 + Alembic.
- Vector store: Qdrant.
- Queue/cache: Redis + Celery.
- Agent workflow: LangGraph.
- Initial LLM providers: Groq and Gemini behind provider interfaces.
- File storage: local filesystem first, behind an adapter; Azure Blob is a future adapter.
- Tests: pytest, HTTPX, Docker/Testcontainers; selective DeepEval/Ragas.
- Packaging/CI: Docker + GitHub Actions. Observability: OpenTelemetry, with Azure Application Insights as target.

## Non-negotiable architecture rules
1. Keep a modular monolith with independently scalable workers. Do not introduce microservices without approval.
2. Each module owns its business logic and writes only to its own tables. Cross-module interactions use service interfaces/domain events; do not directly mutate another module's tables.
3. Workers must enforce the same authentication context, project scope and service-layer authorization as HTTP requests.
4. Project-scoped data must be authorized server-side. UUID possession is never authorization. Use project-aware composite FKs/unique constraints where specified.
5. PostgreSQL is the source of truth for relational and document metadata. Qdrant is for vectors and must use project filters.
6. Persist relative storage keys, never absolute machine-specific paths. Exclude runtime storage data from Git.
7. External LLM providers and chatbot endpoints are untrusted. Use timeouts, bounded retries, backoff, rate limits, SSRF defenses and secret redaction.
8. Long-running tasks must be durable, observable, retryable and idempotent where appropriate. Cancellation must be persisted/cooperative.
9. Preserve evidence and version snapshots for recommendations, generated tests, evaluations, regressions and release decisions.
10. Fail closed: only release decision `PASS` permits promotion. `BLOCK`, `ERROR` and unresolved `REVIEW_REQUIRED` stop promotion.

## Coding standards
- Prefer clear, typed, small functions and explicit domain names. Add type hints to Python public functions and use Pydantic models at API boundaries.
- Separate routers, schemas, ORM models, services and repositories where it improves ownership and testability. Do not create empty boilerplate files.
- Keep business logic out of FastAPI route handlers and Celery task wrappers. Task wrappers call application services.
- Use SQLAlchemy 2.0 style and Alembic migrations. Do not modify schema by hand in production or silently diverge from `DATABASE_SCHEMA.md`.
- Use UTC-aware timestamps and UUID identifiers. Use JSONB only for genuinely evolving structured snapshots/metadata.
- Validate all external input, uploaded content, connector configuration and provider responses. Return the standard API envelope.
- Never log passwords, tokens, API keys, connector secrets or unnecessary private content.
- Avoid broad exception swallowing. Map expected failures to explicit domain/API errors; preserve diagnostic context safely.
- Do not add dependencies without explaining why and updating the appropriate dependency file. Pin or constrain versions consistently.
- Keep frontend API calls in service modules, share typed contracts, and handle loading/error/empty states.

## Database rules
- The approved inventory is 51 proposed tables across five domains. See `docs/DATABASE_SCHEMA.md` for fields, constraints, relationships and indexing.
- A project-owned child must not reference a parent from another project. Use composite project-aware FK patterns, not just a `project_id` column.
- Preserve history for benchmark/pricing observations, runs, attempts, evaluations, release decisions and audit.
- Approved suite versions, connector versions and policy/evaluation snapshots are immutable; edits create a new version/snapshot.
- Do not interpret missing evidence as zero or false.
- Do not add or remove schema objects without updating schema documentation and migration tests. Supporting tables for refresh sessions, invitations, verification tokens or evaluator/policy versions require an explicit documented decision.

## API rules
- Base path `/api/v1`; Pydantic v2; OpenAPI 3.1 generated from FastAPI.
- Follow `docs/API_CONTRACTS.md` for route inventory, permissions, envelopes, status codes and async patterns.
- Project IDs are identifiers, not credentials. Verify membership/role on every request.
- Use pagination for collection endpoints and idempotency keys for run/release creation.
- Async operations return 202 and expose a job/run resource for status.
- Never accept client-provided evaluation metrics as authoritative inputs to release decisions.
- Update contract tests and generated OpenAPI whenever routes or schemas change.

## AI/evaluation rules
- LLM judge outputs are not ground truth. Calibrate against human-labelled examples and track agreement/false-pass/false-block rates.
- Combine deterministic evaluators with judge-based signals. Version evaluator, prompt, model and dataset configurations.
- Failure diagnosis must distinguish observed facts from hypotheses. Do not claim internal retrieval failure if the black-box target does not expose retrieval metadata.
- Benchmark evidence must preserve provenance and licensing/attribution constraints. Do not fabricate model prices, benchmark scores or model capabilities.

## Security rules
- Password hashes use Argon2id. Access/refresh token lifecycle and revocation must be explicit.
- Store connector credentials via secret references or an approved secret store; never plain-text secrets in normal DB fields, logs or reports.
- Defend against SSRF, including private/loopback/link-local/metadata destinations, redirects and DNS changes.
- Validate upload size, extension, MIME/content, filenames and path traversal.
- Enforce project isolation in API, worker, SQL and Qdrant layers.
- Audit sensitive membership, permission, review and release actions without recording secrets.

## Testing requirements
Read `docs/TESTING_STRATEGY.md`. Add appropriate unit, integration, contract, database, AI/golden, security, performance and E2E tests. Do not claim a feature is complete because it imports or the server starts. Run targeted tests after each task and the relevant full suite before closing a milestone.

Minimum CI gates: lint/format/type checks → unit tests → migration validation → integration/contract tests → security/dependency checks → container builds → AI golden/regression checks → E2E smoke tests → release policy evaluation. Only PASS promotes.

## Claude Code execution protocol
For every task:
1. Read this file and the relevant design sections.
2. Inspect the repository and existing implementation before editing. Do not assume a file or feature exists.
3. Restate the bounded task, dependencies, files likely to change and acceptance criteria. If the task conflicts with the approved design, stop and explain the conflict instead of silently choosing.
4. Implement only the requested scope. Do not refactor unrelated code.
5. Add/update tests and migrations as needed.
6. Run tests, lint/type checks applicable to the change; report exact commands and outcomes. Never claim tests passed if they were not run.
7. Review the diff for security, tenant isolation, contract/schema drift and accidental changes.
8. Summarize files changed, behavior delivered, test results, known limitations and the next dependency-ready task.
9. Wait for user approval before moving to the next bounded module/task.

## Delivery discipline
The three-day target is not permission to omit required controls silently or claim enterprise readiness. If a feature must be deferred, record it in `docs/IMPLEMENTATION_PLAN.md` with impact and follow-up. The approved technical specification is a design baseline; OpenAPI JSON, deployed infrastructure and working implementation are not considered complete until generated, tested and verified.
