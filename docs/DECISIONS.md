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

## T3 identity and authentication decisions (approved 9 December 2026)

| ID | Topic | Decision |
|---|---|---|
| T3-D1 | Scope | T3: registration, email verification, resend verification, login, logout, `/auth/me`, access tokens, refresh rotation and reuse detection, platform roles and role endpoints, admin bootstrap CLI, minimal `AuditService` and `audit_events`. Projects, memberships, ownership rules and project-level authorization remain in T4. |
| T3-D2 | Refresh-token transport | HttpOnly cookie, `SameSite=Strict`, `Path=/api/v1/auth`, `Secure` outside development. The refresh token is never returned in a response body or readable by frontend JavaScript. Origin/CSRF protections apply to cookie-using endpoints. |
| T3-D3 | Email delivery | `EmailSender` interface, in-memory test adapter and development-only file outbox. Outside development the development adapter is refused until a real provider is configured. |
| T3-D4 | Access-token validity | Every authenticated request checks that the token's refresh session is not revoked or expired and that the user is active. Logout therefore invalidates the access token immediately. |
| T3-D5 | Session lifetime | A refresh-session family has a hard expiry of seven days from login; rotation never extends it. |
| T3-D6 | Reuse detection | Strict: presenting an already-rotated refresh token revokes the complete session family. No grace period. |
| T3-D7 | Email normalization | Trim surrounding whitespace and lower-case the whole address; uniqueness applies to the normalized value. |
| T3-D8 | Password policy | 12 to 128 characters, no composition rules, Argon2id hashing. |
| T3-D9 | Duplicate registration | `409 EMAIL_ALREADY_REGISTERED`. |
| T3-D10 | Login errors | One message for unknown email and incorrect password. |
| T3-D11 | Default platform role | `STANDARD_USER` is explicitly assigned at registration. |
| T3-D12 | Admin bootstrap | One-time CLI. Password from an interactive prompt or stdin, never a command-line argument. Refuses when any `PLATFORM_ADMIN` exists. The bootstrapped admin's email is marked verified. The action is audited. |
| T3-D13 | IP address and user agent | Stored as NULL in `refresh_sessions` and `audit_events` until a retention and trusted-proxy policy is approved. |
| T3-D14 | Rate limits (Redis counters, `429 RATE_LIMITED`) | Login: 10 per 15 minutes per normalized email + IP. Registration: 5 per hour per IP. Email verification: 10 per hour per IP. Resend verification: 3 per hour per normalized email + IP. Refresh: 30 per 15 minutes per session. |
| T3-D15 | Resend verification | `POST /auth/resend-verification` returns the same response whether or not the email exists, and is rate limited. |
| T3-D16 | Contracts and error codes | As documented in `API_CONTRACTS.md` sections 3.1 and 7.7–7.8. |

### Implementation interpretations (recorded for review)

These follow from the decisions above; they are written down so they are not silent choices.

1. **Refresh rate-limit key.** Rotation replaces the session row on every refresh, so "per session" is keyed by the refresh-session **family** (one login).
2. **Rate limiter unavailable.** If Redis cannot be reached, rate-limited endpoints fail closed with `503 DEPENDENCY_UNAVAILABLE`.
3. **Rate-limit keys** contain a SHA-256 digest of the email/IP, never the raw values.
4. **Email provider absent.** `EMAIL_BACKEND` is unset by default. When unset, registration and resend return `503 DEPENDENCY_UNAVAILABLE` before writing anything; `EMAIL_BACKEND=development_outbox` is rejected at startup outside development.
5. **Origin/CSRF protection** for login, refresh and logout (the endpoints that set, use or clear the cookie): reject when `Sec-Fetch-Site: cross-site`, or when an `Origin` header is present and not in `AUTH_ALLOWED_ORIGINS`. Requests without `Origin` (non-browser clients) rely on `SameSite=Strict`.
6. **Outside development**, `AUTH_REQUIRE_EMAIL_VERIFICATION` must be `true`.
7. **Audited identity actions:** user registered, email verified, login succeeded, logout, refresh-token reuse detected (family revoked), platform role assigned, platform role revoked, platform admin bootstrapped. Failed logins are not written to `audit_events` (the attempted email may be mistyped personal data); they are counted by the rate limiter.
8. **Audit records are written in the same transaction** as the change they describe, through `AuditService`; `audit_events` has no foreign keys so history survives later deletions, as the schema specifies.
9. **Last platform administrator.** Revoking `PLATFORM_ADMIN` from the only remaining holder returns `409 CONFLICT`, mirroring the "last active OWNER" rule for projects, so the platform cannot be left without an administrator through the API.
   - **Locking (security review fix).** Every platform-role assignment and revocation first locks the `PLATFORM_ADMIN` assignment rows in `user_id` order: `FOR UPDATE` when revoking `PLATFORM_ADMIN`, `FOR SHARE` otherwise. While holding that lock it re-checks that the actor is still an administrator (`403 FORBIDDEN` if not) and, for admin revocation, recounts the holders. An administrator demoted by a concurrent request therefore cannot complete an in-flight role change, and concurrent revocations cannot remove the last administrator.
10. **`GET /platform/roles` is not paginated**: it returns the small, seeded role set as `{"items": [...]}`.
11. **Bootstrap CLI refuses an email that already has an account**; it only creates a new administrator account.
12. **Access tokens are bound to one refresh-session row** (`sid` claim). Because of T3-D4, an access token stops working as soon as its refresh token is rotated, so clients must switch to the access token returned by `/auth/refresh`.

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
