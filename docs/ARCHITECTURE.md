# Architecture

**Status:** Approved design baseline.  
**Pattern:** Modular monolith with independently scalable background workers.

## 1. Technology decisions
| Layer | Technology | Responsibility |
|---|---|---|
| Frontend | React, TypeScript, Tailwind CSS | Workspace UI, dashboards, configuration, review, results and reports |
| API | Python, FastAPI, Pydantic v2 | REST contracts, authentication, authorization, orchestration and domain services |
| Persistence | PostgreSQL, SQLAlchemy 2.0, Alembic | Transactional records, relationships, audit and durable job state |
| Vector retrieval | Qdrant | Document chunk embeddings and project-filtered retrieval |
| Background processing | Celery + Redis | Ingestion, generation, execution, evaluation, reports and cleanup |
| Agent orchestration | LangGraph | Structured, bounded test-generation workflow |
| LLM providers | Provider abstraction; initial Groq and Gemini | Generation and judge calls, controlled fallback and telemetry |
| File storage | Local filesystem first; Azure Blob adapter later | Uploads, processed artifacts, exports and reports |
| Testing | pytest, HTTPX, Docker/Testcontainers; selective DeepEval/Ragas | Unit, integration, contract, AI, security and E2E |
| Delivery | Docker, GitHub Actions | Reproducible builds and CI/CD gates |
| Observability | OpenTelemetry; Azure Application Insights target | Traces, metrics, logs and diagnostics |
| Azure target | Container Apps, ACR, Blob Storage, Key Vault, Application Insights | Future cloud deployment |

## 2. System boundary and components
The target chatbot is external and accessed through its API. The platform owns identity/projects, model catalog/benchmarks/advisor, knowledge/test generation/suites, connectors/execution, evaluation/diagnosis/regression/release, reporting and audit. PostgreSQL is the system of record; Qdrant stores vectors; Redis brokers Celery jobs; local storage is behind an adapter.

```mermaid
flowchart TB
  UI[React + TypeScript frontend] --> API[FastAPI REST API]
  API --> AUTH[Authentication + project authorization]
  API --> DOM[Modular domain services]
  DOM --> DB[(PostgreSQL system of record)]
  DOM --> Q[(Qdrant vectors)]
  DOM --> FS[Storage adapter: local now / Azure Blob later]
  DOM --> R[(Redis)]
  R --> W[Celery workers]
  W --> LLM[Groq / Gemini provider adapters]
  W --> TARGET[Existing chatbot REST APIs]
  W --> DB
  W --> OBS[OpenTelemetry / monitoring]
```

## 3. Domain modules
1. Identity & Access
2. Projects & Workspace
3. Model Catalog
4. Benchmark Intelligence
5. Model Advisor
6. Knowledge Management
7. Test Generation Agent
8. Test Suite Management
9. Chatbot Connectors
10. Test Execution
11. Evaluation Engine
12. Failure Diagnosis
13. Regression Tracking
14. Release Management
15. Reporting & Audit

Shared infrastructure: configuration, database, vector store, storage, cache, LLM provider clients, task queue and observability.

## 4. Architectural rules
- Each module owns its business logic and writes only to its own tables.
- Modules communicate through service interfaces and domain events; avoid direct mutation of another module's tables.
- Workers use the same authorization, project scope and service-layer rules as HTTP requests.
- External dependencies are untrusted; use explicit timeouts, bounded retries, backoff and dead-letter handling.
- Long-running operations are durable, observable, retryable and idempotent where appropriate.
- Preserve versions and evidence for recommendations, evaluations and release decisions.
- Keep the monolith modular; do not introduce microservices prematurely.

## 5. Primary workflows
### Model recommendation
Requirements → hard filters → catalog → benchmark/pricing evidence → optional controlled evaluation → configurable scoring → explanation/report.

### Test generation
Upload → extraction/chunking → embeddings → evidence retrieval → LangGraph generation → evidence/duplicate/quality validation → human review → approved immutable suite version.

### Chatbot evaluation
Connector → approved suite → asynchronous execution → captured responses → deterministic + judge evaluation → diagnosis/report.

### CI/CD release
GitHub Actions → platform API → execution/evaluation → regression and policy checks → PASS/BLOCK/REVIEW_REQUIRED/ERROR → pipeline enforces outcome.

## 6. Storage abstraction
Implement `backend/app/infrastructure/storage/` with `base.py`, `local_storage.py`, `factory.py`, and a future `azure_storage.py` adapter. Configuration: `STORAGE_BACKEND=local`, `LOCAL_STORAGE_PATH=./storage`. Runtime directories: `backend/storage/uploads`, `processed`, `generated`, `reports`. Store relative `storage_key` values in PostgreSQL, never machine-specific absolute paths. Exclude runtime storage from Git. Validate file types, sizes, content, generated filenames and path traversal. Multi-instance production requires shared durable storage.

## 7. Monorepo layout
```text
ai-model-intelligence-platform/
├── CLAUDE.md
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── dependencies.py
│   │   ├── core/ (security.py, permissions.py, exceptions.py, logging.py, middleware.py)
│   │   ├── infrastructure/ (database/, vector_store/, storage/, cache/, llm_providers/, task_queue/, observability/)
│   │   ├── modules/ (identity/, projects/, model_catalog/, benchmarks/, model_advisor/, knowledge/, test_generation/, test_suites/, chatbot_connectors/, test_execution/, evaluation/, failure_diagnosis/, regression/, release_management/, reporting/)
│   │   ├── workers/ (celery_app.py, tasks/)
│   │   └── shared/ (schemas/, enums/, utils/)
│   ├── migrations/
│   ├── tests/ (unit/, integration/, contract/, ai_evaluation/, golden_dataset/, security/, performance/, e2e/)
│   ├── requirements/
│   ├── alembic.ini
│   └── Dockerfile
├── frontend/ (public/, src/app/, components/, features/, services/, hooks/, types/, utils/, styles/, package.json, Dockerfile)
├── infrastructure/ (docker/, azure/, monitoring/)
├── .github/workflows/
├── docs/ (PRD.md, ARCHITECTURE.md, DATABASE_SCHEMA.md, API_CONTRACTS.md, TESTING_STRATEGY.md, IMPLEMENTATION_PLAN.md)
├── scripts/
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

## 8. Module file convention
Where useful, modules use `router.py` (HTTP routes), `schemas.py` (Pydantic), `models.py` (ORM), `service.py` (business rules), `repository.py` (queries), `enums.py` (domain states), `tasks.py` (Celery entry points) and focused tests. Do not create empty boilerplate files merely to match a template.

## 9. Deployment direction
Local development uses frontend, backend, worker, PostgreSQL, Redis and Qdrant. Future Azure target: Azure Container Apps, Azure Container Registry, Azure Blob Storage, Key Vault, Application Insights/OpenTelemetry, managed PostgreSQL and a selected Qdrant hosting option.


## 8. Approved implementation decisions (9 December 2026)

See [`DECISIONS.md`](./DECISIONS.md) for the complete decision record and authorization matrix.

- Toolchain baseline: Python 3.12, Node.js 22, Vite, synchronous SQLAlchemy 2.0 with psycopg 3, uv, Ruff, mypy, pytest and HTTPX.
- PostgreSQL and Redis run through Docker Compose; Qdrant may be present but idle until knowledge ingestion is implemented.
- `background_jobs` is owned by shared task-queue infrastructure. Domain modules enqueue/query jobs through `JobService`; only the infrastructure adapter writes job rows.
- `audit_events` is owned by Reporting & Audit. Day 1 implements an `AuditService` port and minimal writer; Identity/Projects emit events through the port and do not write audit rows directly.
- Non-members receive 404 for project-owned resources; active members lacking the required role receive 403.
- Production login requires verified email. The first platform administrator is bootstrapped by a one-time secure CLI command.
