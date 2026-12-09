
# AI Model Intelligence & Reliability Platform

An AI-powered platform to recommend suitable LLMs, generate and manage chatbot test suites, evaluate chatbot reliability, identify failures, detect regressions, and enforce CI/CD release gates.

## Product Vision

**Select the right model. Test the chatbot. Integrate the tests. Prove reliability. Release with confidence.**

## Core Capabilities

- LLM model discovery and recommendation.
- Model benchmark and pricing intelligence.
- Knowledge-grounded chatbot test generation.
- Versioned test suite management and human approval.
- Integration with existing chatbots through REST APIs.
- Automated chatbot evaluation and failure diagnosis.
- Regression tracking and comparison.
- CI/CD release decisions: PASS, BLOCK, REVIEW_REQUIRED, ERROR.
- Reporting, audit history, and observability.

## Architecture

The platform follows a modular monolith architecture with independently scalable background workers.

### Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI |
| ORM | SQLAlchemy 2.0 |
| Migrations | Alembic |
| Database | PostgreSQL |
| Vector Database | Qdrant |
| Background Jobs | Celery, Redis |
| Agent Orchestration | LangGraph |
| LLM Providers | Groq, Gemini |
| Testing | pytest, HTTPX |
| Containers | Docker |
| CI/CD | GitHub Actions |
| Future Cloud | Microsoft Azure |

## Repository Structure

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

## Documentation

| Document | Purpose |
|---|---|
| [CLAUDE.md](./CLAUDE.md) | Coding rules and Claude Code instructions |
| [PRD.md](./docs/PRD.md) | Product requirements |
| [ARCHITECTURE.md](./docs/ARCHITECTURE.md) | System architecture |
| [DATABASE_SCHEMA.md](./docs/DATABASE_SCHEMA.md) | Database schema |
| [API_CONTRACTS.md](./docs/API_CONTRACTS.md) | API contracts |
| [TESTING_STRATEGY.md](./docs/TESTING_STRATEGY.md) | Testing standards |
| [IMPLEMENTATION_PLAN.md](./docs/IMPLEMENTATION_PLAN.md) | Implementation roadmap |

## Development Principles

- Follow modular architecture and clear module boundaries.
- Keep business logic out of API routers.
- Validate all external inputs.
- Enforce project-level authorization.
- Never store raw secrets in the database or Git.
- Use versioned and reproducible AI evaluations.
- Make background jobs retryable and idempotent.
- Require automated tests for meaningful changes.
- Fail closed for CI/CD release decisions.

## Project Status

**Phase:** Documentation and repository foundation.

Implementation has not started.

## License

To be decided.
