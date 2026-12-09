# Testing Strategy

## 1. Quality principle
Test the platform itself as well as the chatbots connected to it. A passing small test suite is not proof of universal chatbot reliability.

## 2. Test layers and acceptance
| Layer | Required coverage |
|---|---|
| Unit | Domain rules, scoring, state transitions, validators, permissions and evaluator logic |
| Integration | PostgreSQL constraints, Qdrant filters, storage adapters, Redis/Celery and provider clients |
| API contract | OpenAPI validation, Pydantic validation, authorization, error envelopes and backward compatibility |
| Database | Migrations up/down, composite FKs, uniqueness, deletion behavior and project isolation |
| AI evaluation | Evaluator correctness and LLM-judge calibration against human-labelled data |
| Golden dataset | Known good/bad answers, tricky cases, security cases, refusals and regressions |
| Security | SSRF, prompt injection, tenant isolation, secret redaction, upload validation and authorization |
| Performance | Concurrency, throughput, p95/p99 latency, queue delay, provider limits and cost |
| End-to-end | Upload → generate → review → approve → connect → execute → evaluate → release |
| CI/CD | PASS proceeds; BLOCK/ERROR/REVIEW_REQUIRED fail closed; audit and trace linkage |

## 3. Suggested tooling
- Python 3.12, pytest, HTTPX, Ruff, mypy and uv.
- Docker/Testcontainers for disposable PostgreSQL, Redis and supporting integration services.
- DeepEval/Ragas selectively for AI evaluation, supplemented with deterministic custom evaluators.
- Locust or k6 for load testing.
- OpenTelemetry for traces and metrics.

## 4. Golden datasets and evaluator calibration
Maintain labelled examples covering correct baseline answers, irrelevant/random retrieval, weak grounding, outdated knowledge, incorrect refusal, prompt injection and data/canary leakage. Compare LLM-judge results with human labels; track agreement, false-pass and false-block rates. Judges are signals, not ground truth. Version datasets, evaluator configs, prompts and model/provider settings.

## 5. Security test requirements
- Verify authentication and role authorization for every project-scoped endpoint, including un-nested resource IDs.
- Verify 404 for non-members and 403 for active members without the required permission.
- Attempt cross-project reads/writes and validate composite FK/tenant filter enforcement.
- Test SSRF controls against loopback, private, link-local and metadata-service destinations; validate redirect and DNS-rebinding handling.
- Validate upload extension, MIME/content, size, generated names and path traversal.
- Ensure secrets and sensitive request data are redacted from logs, traces, errors and audit payloads.
- Test prompt-injection resistance, unsafe disclosure and canary leakage.
- Verify rate limits, request timeouts and bounded retry behavior.
- Test refresh rotation, revocation, reuse detection, email verification expiry and single-use semantics.

## 6. Performance and reliability
Measure concurrency, throughput, p95/p99 latency, queue wait, provider limits, timeout rates and estimated cost per test. Verify retries are bounded and only applied to transient errors; cancellation is cooperative and persisted; duplicate task delivery does not duplicate unsafe side effects. Verify background job progress and requester/project authorization.

## 7. CI pipeline quality gates (11 gates)
1. Lint, formatting and static type checks (Ruff and mypy).
2. Unit tests.
3. Database migration validation.
4. Integration and API contract tests.
5. Security checks and dependency scanning.
6. Build backend and frontend containers.
7. AI golden-dataset and regression checks.
8. Deploy test environment.
9. End-to-end smoke tests.
10. Release policy evaluation.
11. Promote only on `PASS`; `BLOCK`, `ERROR` and unresolved `REVIEW_REQUIRED` fail closed.

The first six gates may run on every pull request; deployment, full AI regression, E2E and release evaluation may run in the protected integration/release workflow. Do not skip a gate silently; record an approved scope exception.

## 8. Evaluation dimensions
- Answer quality: correctness, relevance, completeness and consistency.
- Grounding: evidence alignment, citation correctness and unsupported-claim detection.
- Retrieval: recall/precision or source relevance only when target metadata is available.
- Security: injection resistance, leakage, unsafe disclosure and policy adherence.
- Refusal: correct refusal and low false-refusal rate.
- Operations: latency percentiles, availability, timeouts, token usage and estimated cost.
- Regression: quality delta, newly failing cases and severity-weighted regressions.

## 9. Example release thresholds
These are configurable starting examples, not universal guarantees: answer quality ≥90%; refusal quality ≥90%; zero confirmed critical security failures; zero confirmed canary leakage; quality regression no worse than 3 percentage points. Unresolved critical evaluation errors must yield `ERROR` or `REVIEW_REQUIRED`, never `PASS`.

## 10. Release gate semantics
- `PASS`: all mandatory rules satisfied; promotion may proceed.
- `BLOCK`: one or more blocking rules failed; promotion stops.
- `REVIEW_REQUIRED`: human approval or resolution is required; promotion stops until resolved.
- `ERROR`: gate could not be evaluated reliably; fail closed and stop promotion.

## 11. Metrics to report
Evaluator agreement with human labels; false-pass/false-block rates; groundedness/refusal accuracy; security attack success and canary leakage; regression detection rate and severity-weighted quality delta; execution/queue latency; error rate; cost per test.
