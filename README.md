# AI Model Intelligence & Reliability Platform

An AI-powered platform to recommend suitable LLMs, generate and manage chatbot test suites, evaluate chatbot reliability, identify failures, detect regressions, and enforce CI/CD release gates.

**Select the right model. Test the chatbot. Integrate the tests. Prove reliability. Release with confidence.**

## Product boundary
The platform evaluates an existing external chatbot through its API. It does not require the target chatbot's source code and is not another general-purpose RAG chatbot. RAG is used internally to ground generated tests in uploaded knowledge documents.

## Core capabilities
- Model catalog, benchmark/pricing intelligence and evidence-backed recommendations.
- Knowledge-grounded test generation with human review and immutable suite versions.
- REST connectors for existing chatbots and asynchronous test execution.
- Deterministic and LLM-judge evaluation, failure diagnosis and regression tracking.
- Fail-closed CI/CD release decisions: PASS, BLOCK, REVIEW_REQUIRED or ERROR.
- Reporting, audit and observability.

## Approved technology baseline
React, TypeScript, Tailwind CSS, Vite, Python 3.12, FastAPI, Pydantic v2, PostgreSQL, SQLAlchemy 2.0, Alembic, Qdrant, Redis, Celery, LangGraph, Groq, Gemini, Docker, GitHub Actions and OpenTelemetry. See `docs/ARCHITECTURE.md` and `docs/DECISIONS.md`.

## Documentation
| Document | Purpose |
|---|---|
| [`CLAUDE.md`](./CLAUDE.md) | Claude Code project instructions |
| [`PRD.md`](./docs/PRD.md) | Product requirements |
| [`ARCHITECTURE.md`](./docs/ARCHITECTURE.md) | System architecture |
| [`DATABASE_SCHEMA.md`](./docs/DATABASE_SCHEMA.md) | Restored 51-table baseline plus approved launch amendments |
| [`API_CONTRACTS.md`](./docs/API_CONTRACTS.md) | REST route and behavior contracts |
| [`TESTING_STRATEGY.md`](./docs/TESTING_STRATEGY.md) | Test layers and 11 CI quality gates |
| [`IMPLEMENTATION_PLAN.md`](./docs/IMPLEMENTATION_PLAN.md) | Bounded task sequence and acceptance criteria |
| [`DECISIONS.md`](./docs/DECISIONS.md) | Approved decisions and open issues |

## Repository structure
```text
ai-model-intelligence-platform/
├── backend/
├── frontend/
├── infrastructure/
├── docs/
├── scripts/
├── .github/
├── CLAUDE.md
├── .env.example
├── .gitignore
├── docker-compose.yml
└── README.md
```

## Project status
Documentation and repository foundation are complete. Backend/frontend implementation has not started. The next bounded task is T1: backend application foundation.
