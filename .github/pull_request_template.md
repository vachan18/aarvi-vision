<!--
Title: <type>(<scope>): <summary> (#N)
Full workflow: .claude/skills/ai-person-recognition-workflow/SKILL.md
Write plain facts. State what was not tested. Delete sections that do not apply.
-->

Closes #<!-- issue number; use "Part of #N" if this PR does not fully resolve it -->

## Problem
<!-- What was wrong or missing, and why it matters. For bugs: the root cause. -->

## Changes
<!-- What changed, grouped by area (server, client, docs). Name the files. -->

## Testing
<!-- Exact commands and results. -->
- `python -m pytest -q`: [count] passed
- `ruff check .`: [result]
- Manual: [what you ran and what you saw]

## Not yet tested
<!-- Anything you could not run, and why. Write "None" only if everything was tested. -->
- [ ] [item]

## Notes
<!-- Out of scope, follow-up issues, deploy or config steps, conflicts with other open PRs. -->

## Checklist
- [ ] Branch is `feature|fix|hotfix|docs|ci/<issue>-<slug>`, created from `main`
- [ ] PR and issue are assigned to `@me`; the issue is **In Review** on Project 2
- [ ] Tests added or updated for every behaviour change
- [ ] README / `docs/` updated where behaviour or configuration changed
- [ ] No secrets, `.env` files, data, caches or debug files in the diff
- [ ] No known unresolved bugs
- [ ] Merge is done by a human only
