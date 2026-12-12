---
name: aarvi-workflow
description: Ticket and PR lifecycle for AARVI (vachan18/aarvi-vision). Load before starting a ticket, running final verification, creating or updating a PR, closing a bug, or acting after a merge. Covers Project 2 status, branch naming, verification, the bug-closing ritual, the PR description, CI validation, post-merge steps and reporting.
---

# AARVI workflow

[CLAUDE.md](../../../CLAUDE.md) holds the rules. This file explains how to apply them at each stage of a ticket. If the two ever disagree, CLAUDE.md wins, and the mismatch should be fixed in this file.

Repository: `vachan18/aarvi-vision` (renamed from `ai-person-recognition`; GitHub redirects the old URLs). Developer and assignee: `vachan18` (`@me`).

## Starting a ticket

Never create a ticket yourself, not even for follow-ups or out-of-scope findings. Work only on tickets a human has created, or create one only when the user explicitly asks you to. If a task has no ticket, do the work without filing one.

1. Read the issue and its parent epic: `gh issue view <N>`, then the epic linked under "Parent Epic". Read the acceptance criteria and the out-of-scope notes. If the requirement is unclear, ask before writing code.
2. Assign it: `gh issue edit <N> --add-assignee @me`.
3. Move it to **In Progress** on Project 2 (see the next section). An issue you are working on must never stay in Backlog or Todo.
4. Branch from the current `main`, not from another feature branch:
   ```sh
   git fetch origin
   git switch -c <type>/<N>-<short-slug> origin/main
   git branch --unset-upstream   # push later with -u to its own remote branch
   ```
   `<type>` is `feature`, `fix`, `hotfix`, `docs` or `ci`. Example: `fix/118-restore-workflow-skill`.
5. Run `git branch --show-current` before the first edit. Never edit on `main`.
6. Read the existing code, tests and docs before changing anything. Reuse existing helpers.

## Project 2 status

Board: [AARVI Roadmap](https://github.com/users/vachan18/projects/2).

| Status | When | Option ID |
|---|---|---|
| Backlog | Not planned yet | `5797d63f` |
| Todo | Planned, not started | `f75ad846` |
| In Progress | Work has started (branch created) | `47fc9ee4` |
| In Review | PR is open | `3176695f` |
| Done | The PR is merged **and** the issue is closed | `98236657` |

Project ID `PVT_kwHOClZnc84BpKIL`. Status field ID `PVTSSF_lAHOClZnc84BpKILzhnm_OM`.

```sh
# Find the issue's item ID on the board
ITEM=$(gh project item-list 2 --owner vachan18 --format json --limit 500 \
  --jq '.items[] | select(.content.number==<N>) | .id')
# If the issue is not on the board yet:
#   gh project item-add 2 --owner vachan18 --url https://github.com/vachan18/aarvi-vision/issues/<N>

# Set the status (example: In Progress)
gh project item-edit --project-id PVT_kwHOClZnc84BpKIL --id "$ITEM" \
  --field-id PVTSSF_lAHOClZnc84BpKILzhnm_OM --single-select-option-id 47fc9ee4

# Check it
gh issue view <N> --json projectItems --jq '.projectItems[].status.name'
```

If an ID stops working, the board has changed. Look up the current IDs with `gh project field-list 2 --owner vachan18 --format json` and update this table.

## Verification

Run every check that applies, record the exact results, and say plainly which checks did not run.

| Check | Command | Notes |
|---|---|---|
| Tests | `python -m pytest -q` | Record the exact pass count. All tests must pass. |
| Coverage | `python -m pytest -q --cov --cov-report=json:coverage.json` then `python scripts/coverage_gate.py report coverage.json` | Must meet both floors in `.coveragerc`. Raise a floor when your change raises coverage; never lower one. |
| Lint | `ruff check .` | Must be clean; CI enforces it. Use the version CI pins (`ruff==0.17.6` in `ci.yml`). |
| JS syntax | `node --check <file>` for each changed file in `app/static/js/` | CI runs this on all JS. |
| Agent-rule links | `python scripts/check_doc_references.py` | Run it when CLAUDE.md, AGENTS.md, GEMINI.md, this skill or `.github/` docs change. |
| Docker | `docker build -t aarvi-vision:local .` | Run it when the Dockerfile, requirements or startup change. |
| Real behaviour | Start the app (`python run.py`) and exercise the change with `curl` or a browser | Tests alone are not proof. |
| Accessibility | Keyboard-only pass, focus order, ARIA, contrast | Required for every UI change. |

- Add or update tests for every behaviour change.
- Update the README and `docs/` when behaviour, configuration or endpoints change.
- Review `git diff` and the staged file list before each commit: no secrets, `.env`, data, caches or debug files.

## Bug-fix discipline

1. Reproduce the bug first, following the issue's steps, and record the actual result.
2. Find the root cause. Fix the cause, not the symptom.
3. Write a regression test that fails before the fix and passes after it.
4. Fix the bug with the smallest complete change.
5. Check the surrounding code paths that share the cause, and fix or file each one you find.
6. Re-run the reproduction steps and record the new result.

## Bug-closing ritual

A bug is closed only after its PR is merged. Post this comment on the issue (fill in every line, or write "n/a" with a reason):

```markdown
### Closing summary
- **Merged:** #<PR> (<merge commit>)
- **Root cause:** <one or two sentences>
- **Acceptance criteria:** <each criterion: met / not met, with evidence>
- **Regression coverage:** <test file and test names; the test fails without the fix>
- **Environment testing:** <what ran where: local, Docker, browser; what was not possible>
- **Evidence:** <pytest count, command output, screenshots>
- **Release/changelog impact:** <user-visible change, config/migration needed, or none>
- **Follow-ups:** <out-of-scope findings listed for the human to decide on (not filed as issues), or none>
```

If `Closes #N` already closed the issue on merge, post the comment anyway.

## PR creation and description

1. Push: `git push -u origin <branch>`.
2. Title: `<type>(<scope>): <summary> (#N)`, for example `fix(security): disable CORS by default (#77)`.
3. Body: follow [.github/pull_request_template.md](../../../.github/pull_request_template.md). That file is the single source for the PR format. Write in plain language and state facts, including what was not tested.
4. Use `Closes #N` only when the PR fully resolves the issue. Otherwise write `Part of #N`. Never link an unrelated issue.
5. Never open a PR with known unresolved bugs or failing tests.
6. Create and assign the PR, then move the issue to **In Review**:
   ```sh
   gh pr create --base main --title "<title>" --body-file <file> --assignee @me
   ```
7. **Only a human merges.** Never run `gh pr merge`, call a merge API, or merge into `main` locally.

## CI validation

1. Watch the checks: `gh pr checks <PR> --watch`. CI runs `ci.yml` (lint, tests, Docker build) and `security.yml` (pip-audit, bandit).
2. Check mergeability: `gh pr view <PR> --json mergeable,mergeStateStatus`.
3. If a check fails, read the log with `gh run view <run-id> --log-failed`, fix the root cause, and push again. Never skip a check, weaken it, or mark a test as skipped to get a green result.
4. On a merge conflict, merge `origin/main` into the branch and resolve each conflict by understanding both sides. Then re-run the full verification.
5. If CI did not run (Actions disabled, billing, outage), say so in the PR and in the report, and attach the local results. Never call a check passed when it did not run.

## Post-merge steps

Only after a human has merged the PR:

1. Confirm the issue is closed: `gh issue view <N> --json state`. If it is not closed and the PR fully resolves it, close it with the closing summary.
2. For bugs, complete the bug-closing ritual.
3. Move the issue to **Done** on Project 2.
4. Tick the issue in the parent epic's sub-issue checklist. If every sub-issue is done, check the epic's definition of done.
5. Clean up locally:
   ```sh
   git switch main && git pull --ff-only
   git branch -d <branch>
   git push origin --delete <branch>   # the repo does not auto-delete merged branches
   ```

## Reporting

Close every stage with a short report to the user:

- **What changed:** files and behaviour, in a few lines.
- **Verification:** exact commands and results (pytest count, ruff, manual checks).
- **Not tested / limitations:** anything that could not be run, and why.
- **Links:** PR, issue and board status.
- **Follow-ups:** suggested follow-ups (not filed as issues), or decisions the user needs to make.

Do not call something done, passing or verified unless you saw it happen.
