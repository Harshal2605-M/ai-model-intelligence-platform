# Architecture and Implementation Decisions

**Status:** Approved by project owner on 9 December 2026.  
**Purpose:** Record decisions made after Claude Code's documentation review. This file supplements, and does not silently replace, the approved technical specification.

## Approved decisions

| ID | Topic | Decision |
|---|---|---|
| D1 | Refresh sessions | Add `refresh_sessions`; store only token hashes; rotate, revoke and detect reuse by token family. |
| D2 | Resource authorization | Resolve the owning project for every resource; non-members receive 404; active members without permission receive 403. |
| D3 | Registration and first administrator | Registration may be open in development. Production requires verified email before login. Bootstrap first `PLATFORM_ADMIN` using a one-time secure CLI command; no default password or public admin bootstrap endpoint. |
| D4 | Audit timing and ownership | `audit_events` remains owned by Reporting & Audit. Implement the minimal `AuditService` interface/writer on Day 1 so identity/project changes are audited; other modules emit events through the interface and never write the table directly. |
| D5 | Background job ownership | `background_jobs` is shared task-queue infrastructure. Domain modules use `JobService`; they do not mutate the table directly. Add initiating user, progress, update and cancellation fields. |
| D6 | Toolchain | Python 3.12; Node.js 22; Vite + React + TypeScript + Tailwind; synchronous SQLAlchemy 2.0 with psycopg 3; uv for Python dependency management; Ruff, mypy, pytest and HTTPX. PostgreSQL and Redis run through Docker Compose. |

## Authorization matrix

| Role | Allowed actions |
|---|---|
| OWNER | All project actions; ownership transfer and project closure. |
| ADMIN | Manage members/settings, connectors, release policies and audit; cannot remove/demote the last active OWNER. |
| DEVELOPER | Create/edit drafts, generate tests, create recommendations, configure connectors, start runs/evaluations/regressions. |
| REVIEWER | Review candidates, approve suite versions, update diagnosis workflow and review release decisions. |
| VIEWER | Read-only access. |

- `Developer+` means OWNER, ADMIN or DEVELOPER.
- `Reviewer+` means OWNER, ADMIN or REVIEWER.
- A suite author cannot approve their own suite version. OWNER/ADMIN may approve another user's submission.
- No `AUDITOR` role is introduced. Audit query access is OWNER/ADMIN only.

## Supporting schema changes

1. Add `refresh_sessions` (new table).
2. Add `email_verification_tokens` (new table) to support production email verification.
3. Extend `background_jobs` with `initiated_by`, `progress`, `updated_at`, `cancellation_requested_at` and `cancelled_at`.
4. Keep original baseline inventory labelled as 51 tables; the launch schema is 53 tables after the two approved support-table additions.

## Day 1 sequencing and ownership

- Backend application foundation first; no DB/auth work until settings, error envelopes, request IDs and logging are tested.
- Database foundation follows; then identity, project membership, authorization and audit.
- `AuditService` is a module boundary. Identity/Projects call it; only Reporting & Audit owns audit persistence.
- `JobService` is shared infrastructure. Business modules request jobs through it; only task-queue infrastructure owns job persistence.
- Local storage adapter/factory follows; model catalog/benchmark foundation comes after identity/projects.
- Frontend scaffold and CI are added after API/backend foundations are stable.

## Open decisions — do not guess

### O1. Release-policy version schema (blocks Day 3 release management)

The approved API exposes `POST /release-policies/{policy_id}/versions`, while the original schema stores `policy_version` on `release_policies` and links `release_policy_rules` to the parent policy. Before implementing release management, approve an immutable `release_policy_versions` table and make each rule belong to one immutable version. Release decisions must reference the exact version they evaluated. Do not implement mutable rules against historical decisions.

### O2. Frontend routing and data-fetching libraries

Vite is approved. Select router and data-fetching libraries when the frontend foundation task begins, with a short rationale in the PR.

### O3. Invitation workflow

Not part of Day 1. Project admins may add an existing registered user. Add invitation token persistence, delivery and endpoints only when invitation workflow is scheduled.

### O4. CI credential lifecycle

Define scoped CI token storage, rotation and revocation before production GitHub Actions integration.

### O5. Provider/benchmark ingestion

Confirm provider APIs, source terms, licensing, attribution and refresh cadence before automated ingestion.

## Documentation consistency

- The original five domains total 51 baseline tables. Reporting & Audit's two tables are part of the fifth implementation phase, not an extra domain.
- `TESTING_STRATEGY.md` and `CLAUDE.md` use the same 11 CI quality gates.
- `DATABASE_SCHEMA.md`, `API_CONTRACTS.md`, this decision record and migrations must be updated together for any schema/contract change.
