# ai-person-recognition Agent Instructions

Follow [CLAUDE.md](./CLAUDE.md) exactly as the canonical repository-wide engineering, testing, Git, GitHub, PR, and ticket-lifecycle rules.

These rules apply to every person and agent working in ai-person-recognition, including maintainers, reviewers, Copilot, Claude, Codex, Cursor, and other coding tools.

Do not create a second, conflicting rule set. If instructions in another file differ from [CLAUDE.md](./CLAUDE.md), stop and follow the canonical file unless the user gives a task-specific override.

Only a human person may merge a pull request. Never click Merge, run `gh pr merge`, call a merge API, or merge locally into `main`; wait for the user's explicit authorization to do each specific merge.

Every issue worked on and every PR raised must be assigned to the developer/author (`vachan18` / `@me`). When beginning or solving a ticket and creating a pull request, always ensure both the PR and its parent/main ticket are assigned to that developer.

Before closing a bug, verify and document: merge/completion, root cause, acceptance criteria, surrounding regression coverage, applicable environment testing, evidence, release/changelog impact, and any separate follow-up tickets.
