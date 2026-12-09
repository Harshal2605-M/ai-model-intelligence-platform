# Product Requirements Document (PRD)

**Product:** AI Model Intelligence & Reliability Platform  
**Product promise:** Select the right model. Test the chatbot. Integrate the tests. Prove reliability. Release with confidence.  
**Status:** Approved design baseline; implementation not yet started.  
**Baseline date:** 9 December 2026

## 1. Product vision
Build a platform that helps teams select suitable language models using evidence, validate existing chatbots with repeatable tests, diagnose quality and safety failures, detect regressions, and enforce release decisions through CI/CD.

## 2. Problem statement
Teams need to compare models against workload, cost, latency, deployment and privacy requirements. They also need to validate chatbot behavior continuously, but manually authoring tests, running evaluations, interpreting regressions and gating releases is fragmented and difficult to reproduce.

## 3. Product boundary
- **Target chatbot:** an existing user-owned chatbot connected through a configurable API. The platform does not require target source-code access; default operation is black-box REST API testing.
- **Our platform:** model catalog and advisor, benchmark evidence, knowledge ingestion for test grounding, test generation and review, suite management, chatbot connectors, execution, evaluation, diagnosis, regression, reports and release gates.
- This is **not** another generic RAG chatbot. Retrieval is an internal capability used to ground generated tests in supplied knowledge documents.

## 4. Goals
1. Recommend suitable models using hard constraints and explainable, versioned evidence.
2. Maintain provenance for model metadata, benchmark observations and pricing observations.
3. Generate candidate chatbot tests from uploaded knowledge documents, including normal, tricky/edge and security/adversarial cases.
4. Let users review and approve generated candidates into immutable, versioned test suites.
5. Integrate approved tests with an existing chatbot through a configurable API connector.
6. Execute suites asynchronously and persist prompts, responses, attempts, metrics and outcomes.
7. Evaluate answer quality, grounding, retrieval where observable, refusal, security, latency and cost.
8. Diagnose failures while separating observed facts from suspected causes.
9. Compare compatible runs to identify regressions.
10. Enforce versioned release policies with fail-closed CI/CD outcomes.
11. Provide traceable reports, audit events and operational observability.

## 5. Non-goals and constraints
- No requirement to access or modify the target chatbot's source code.
- No universal, hard-coded model ranking.
- No treating LLM-judge output as ground truth.
- No generated test becomes part of an approved suite without human review.
- No promotion when a release gate returns BLOCK, ERROR or unresolved REVIEW_REQUIRED.
- Three-day delivery is a constraint, not a guarantee of exhaustive enterprise production readiness or security certification.

## 6. Users and roles
- Platform Administrator: platform-level administration.
- Standard User: uses the platform within projects.
- Project roles: OWNER, ADMIN, DEVELOPER, REVIEWER, VIEWER. Authorization is based on active project membership and role, never possession of a UUID.

## 7. Functional requirements
### 7.1 Identity and projects
- Register, authenticate, refresh and revoke sessions; expose current-user profile.
- Create and manage projects and memberships.
- Create project and OWNER membership atomically. Retain at least one active OWNER. Audit sensitive membership and permission changes.

### 7.2 Model catalog and benchmark intelligence
- Store providers, models, model versions and capability metadata.
- Store benchmark definitions, sources, observations and historical pricing observations with provenance.
- Preserve unknown capability/evidence as unknown, not false or zero.
- Support filters for use case, task, budget, latency, deployment and privacy constraints.
- Apply hard filters before configurable weighted scoring; persist scoring version, candidate explanations and evidence snapshots.

### 7.3 Model Advisor
- Accept model requirements and constraints.
- Return ranked candidates, exclusions and reasons, benchmark/pricing evidence and explanation.
- Do not double-count duplicate or non-independent evidence.
- Preserve enough inputs and snapshots to reproduce a recommendation.

### 7.4 Knowledge management and test generation
- Upload and version knowledge documents.
- Extract text, chunk, embed and index with project-scoped Qdrant payload filters. PostgreSQL remains the canonical metadata store.
- Use a bounded LangGraph workflow to generate test candidates grounded in retrieved evidence.
- Validate evidence, duplicates and quality; record prompt, graph, provider, model and configuration versions.
- Support candidate review and approval/rejection.

### 7.5 Test suite management
- Organize test cases into suites and immutable suite versions.
- Approved versions are immutable; changes create a new version.
- Support export/integration adapters so users can incorporate approved tests into existing test suites.

### 7.6 Chatbot connectors and execution
- Connect to existing chatbots using configurable REST APIs, request/response mappings and secret references.
- Test and version connector configurations; never store raw credentials in ordinary records or logs.
- Execute approved suite versions asynchronously; persist runs, cases, attempts, responses and background-job status.
- Retry transient failures only, with bounded retries/backoff and idempotent side effects.

### 7.7 Evaluation and diagnosis
- Combine deterministic Python evaluators with calibrated LLM judges; selectively use DeepEval/Ragas.
- Evaluate correctness, relevance, completeness, groundedness, citation alignment, retrieval when metadata is available, prompt-injection resistance, leakage, refusal quality, latency, token usage and estimated cost.
- A judge is not ground truth; calibrate against human-labelled data.
- Diagnose using evidence and distinguish observed facts from hypotheses. Do not claim a retrieval failure if the black-box target exposes no retrieval metadata.

### 7.8 Regression and release management
- Compare compatible baseline and candidate runs; record compatibility mismatches.
- Evaluate project-specific, versioned release policies on persisted results, not client-supplied metric values.
- Return PASS, BLOCK, REVIEW_REQUIRED or ERROR. Only PASS allows promotion.

### 7.9 Reporting, audit and observability
- Generate reports for recommendations, test generation, execution, evaluation, regressions and release decisions.
- Maintain append-only audit history with appropriate access controls and no secrets.
- Correlate requests, jobs, runs, evaluations and decisions using request IDs and traces.

## 8. Quality attributes
- Tenant isolation through server-side authorization and project-aware relational constraints.
- Durable, observable, retryable and idempotent asynchronous workflows where appropriate.
- Reproducibility through immutable versions and evidence/configuration snapshots.
- Secure uploads, secret handling, SSRF defenses, bounded network calls and redacted logs.
- API versioning, pagination, stable error envelopes and generated OpenAPI 3.1.
- Testability across unit, integration, contract, database, AI, security, performance, regression and E2E layers.

## 9. Acceptance criteria for the end-to-end product slice
1. A user can create a project and is granted OWNER membership atomically.
2. Model catalog data can be queried and a recommendation is produced with hard-filter explanations and traceable evidence.
3. A document can be uploaded and processed; generated test candidates include source evidence and can be reviewed.
4. An approved immutable suite version can be connected to an existing chatbot and executed asynchronously.
5. Results persist and are evaluated with deterministic and judge-based signals.
6. A regression comparison can be created for compatible runs.
7. A release policy produces a persisted decision and CI fails closed for BLOCK, ERROR and unresolved REVIEW_REQUIRED.
8. Core flows have automated tests and traceable logs/reports.

## 10. Delivery phases
- Day 1: repository and service foundation, database/migrations, identity/projects, storage abstraction, catalog/benchmark foundation, API and CI skeleton.
- Day 2: advisor, document ingestion, test generation/review, suite versioning, connector, async execution and initial evaluation.
- Day 3: diagnosis, regression, release policy, reports, CI gate, security/golden tests, observability and end-to-end validation.

## 11. Success measures
Track recommendation evidence coverage and reproducibility; generation candidate acceptance and evidence quality; evaluator agreement with human labels; false-pass/false-block rates; groundedness/refusal accuracy; security attack success and canary leakage; regression detection; execution/queue latency; error rate and cost per test.

## 12. Open decisions to make explicit
Refresh-session persistence, invitation and email-verification flows, immutable evaluator/policy version representation, scoring formula/version, polymorphic references, audit retention, RLS rollout and provider/benchmark licensing/refresh cadence must be explicitly decided before their workflows ship.


## Authentication launch policy amendment

- Registration may be open in development. In production, a user must verify their email before login/project access is granted.
- Verification tokens are single-use, expiring and stored only as hashes.
- The first `PLATFORM_ADMIN` is created through a one-time secure CLI bootstrap; there is no default admin password or public bootstrap endpoint.
- Refresh sessions support rotation, revocation and token-family reuse detection.
- See [`DECISIONS.md`](./DECISIONS.md) and [`DATABASE_SCHEMA.md`](./DATABASE_SCHEMA.md) for supporting records and implementation constraints.
