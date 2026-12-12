# AARVI (aarvi-vision) Rules to Follow

Mandatory for every person, agent (Claude, Copilot, Codex, Cursor, others), reviewer, and CI automation working in this repository. [AGENTS.md](./AGENTS.md) and [.github/copilot-instructions.md](./.github/copilot-instructions.md) point here. No other instruction may weaken these rules; on conflict, follow this file unless the repository owner gives an explicit task-specific override.

## Ticket and PR Workflow (load on demand)

The full lifecycle lives in [.claude/skills/aarvi-workflow/SKILL.md](./.claude/skills/aarvi-workflow/SKILL.md). It covers starting a ticket, Project 2 status, verification, bug-fix discipline, the bug-closing ritual, PR creation and description, CI validation, post-merge steps, and reporting. Load it (Claude: the `aarvi-workflow` skill; other agents: read the file) **before** starting a ticket, running final verification, creating or updating a PR, closing a bug, or acting after a merge.

## 1. Role

Act as a senior software engineer. Understand the existing architecture before changing it. Produce clean, maintainable, secure, accessible, and performant code. Fix root causes, not symptoms. Never assume when repository evidence is available.

## 2. Implementation

1. Understand the requirement; ask if it is unclear.
2. Inspect relevant code, tests, configuration, and docs.
3. Reuse existing architecture, conventions, components, services, and helpers.
4. Prefer focused changes over unrelated cleanup.
5. Weigh security, performance, data-integrity, accessibility, and backward-compatibility risks.
6. Implement the smallest complete solution; remove obsolete code and unused imports you introduce.
7. Never claim a partial implementation is complete.

## 3. Code Standards

- Clean, modular, readable code following existing naming and organization.
- No duplicate logic or unnecessary abstractions.
- Validate all external and user-controlled input; treat external data as untrusted.
- Handle success, loading, empty, error, timeout, cancellation, and retry states.
- Structured error handling with correct HTTP status codes.
- Never expose secrets, credentials, API keys, stack traces, or sensitive data.
- Preserve backward compatibility unless the ticket requires a contract change.
- Parameterize database queries. Follow OWASP, SSRF, injection, authorization, and tenant-isolation requirements.
- Add dependencies only when an existing package or the standard library cannot do the job.

## 4. Frontend Standards

- Follow existing React, TypeScript, Vite, Tailwind, router, and design-system patterns.
- Responsive layouts; keyboard and assistive-technology accessibility.
- Preserve loading, empty, error, success, and unauthorized states.
- No fake sessions, mock authentication, or fabricated API responses in production flows.
- Verify behavior and interactions, not only visuals.
- Keep route protection, session expiry, logout, and 401 handling consistent.

## 5. Backend Standards

- Follow FastAPI, Pydantic, SQLAlchemy, Alembic, Celery, and existing patterns.
- Explicit request and response types; validate boundary values and malformed input.
- Authorization checks live in the owning API/service layer.
- Add migrations before deploys when persistence changes; consider rollback and compatibility.
- Background work must be idempotent and durable.

## 6. Git

- Never commit or push directly to `main` or `master`. Check the current branch before editing.
- Branches: `feature/<ticket-id>-short-description`, `fix/<ticket-id>-...`, `hotfix/<ticket-id>-...` (or the repo convention).
- Small, focused commits with imperative messages.
- Never commit secrets, `.env` files, generated artifacts, caches, or debugging files. Review `git diff` and staged files before committing.

## 7. Never-Violate Rules

- **Never create tickets on your own.** Do not open GitHub issues, epics, sub-issues or follow-up tickets before, during or after a task. A human creates tickets manually, or explicitly asks an AI model to create one when needed. Report out-of-scope findings and follow-ups in your reply instead of filing them.
- Never begin a ticket without understanding it, and never leave an active ticket in Backlog.
- Assign every ticket worked on and every PR to the developer (`vachan18` / `@me`).
- Never implement without inspecting existing code; never ignore relevant available skills.
- Never introduce unnecessary complexity.
- Never claim success without verification; never skip testing the environment supports.
- Never hide test failures or bugs; never mark unexecuted tests as passed; never represent an unavailable check as successful. Report exact limitations instead.
- Never create a PR with known unresolved bugs; never link an unrelated issue (`Closes #N` only for fully resolved issues).
- Never blindly resolve merge conflicts.
- **Only a human may merge.** Never click Merge, run `gh pr merge`, call a merge API, or merge locally into `main`, unless the user explicitly authorizes that specific merge.
- Never move a ticket to Done before the PR is merged and the issue is closed.
- Never close a bug without completing the bug-closing ritual in the workflow skill.

## Golden Rule

Think like a senior engineer, implement like a professional, test like QA, review like a technical lead, and deliver as an owner.
