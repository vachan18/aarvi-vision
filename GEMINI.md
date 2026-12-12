# Phase Verification and Quality Assurance Rules

These rules must be followed at all times. Do not begin the next phase until the current phase is verified.

## Strict Branching and Autonomous Pull Request Policy

- **Never push directly to `main`:** All changes, fixes, and features must strictly be committed and pushed to a dedicated feature branch (e.g., `feature/<task-name>`).
- **Pre-PR Comprehensive Testing & Bug Fix Gate:** Before raising ANY pull request, the agent must perform full end-to-end testing (unit tests, integration tests, and production builds) to confirm that the phase requirements are completely implemented, functional, and verified. If ANY bugs, discrepancies, or test failures are uncovered during testing, the agent must diagnose and resolve them completely until a 100% green pass report is achieved. Under no circumstances may a PR be raised with broken tests or unresolved defects.
- **Autonomous PR Creation with Standardized Green-Tick Description:** The agent must ALWAYS directly and automatically create the Pull Request via `gh pr create` or the GitHub API upon completing work and obtaining a 100% green test report. Never ask the user to manually create the PR. Every PR description must strictly follow this concise, structured green-tick format:
  - **Heading**: `# <Phase Number / Task Name> — Implementation & Verification Report`
  - **Task & Objectives**: Clear summary of what was requested.
  - **Solved & Implemented**: Specific components, architecture, and bug fixes delivered.
  - **Verification & Green-Tick Test Report (✅)**: Detailed breakdown of unit, integration, build, and API verification results with green ticks (`✅`).
  - **CI/CD Status**: Automated GitHub Actions status (`✅ Passed`).
- **Manual User Merge Only:** The agent must **NEVER** merge the Pull Request automatically (do not run `gh pr merge`, do not call GitHub merge APIs, and do not merge locally into `main`). Only the **USER** can manually press the Merge button on GitHub. The agent must raise the PR, verify that all CI/CD checks pass, provide the PR link to the user, and wait for the user's manual merge.
- **Pass all checks before merging:** The PR must pass all CI/CD pipelines, automated tests, and linters before merging into `main`.
- **Post-PR CI Verification & Mandatory Merge Conflict Resolution:** Immediately after raising any Pull Request, the agent MUST:
  1. Monitor and confirm that all remote CI/CD workflows, automated unit/integration tests, linters, and security checks succeed with a 100% green passing report.
  2. Actively verify PR mergeability (`gh pr view <PR> --json mergeable`). If ANY merge conflicts arise with the base branch (`main`) at any point, the agent MUST immediately fetch `origin/main`, merge cleanly on the feature branch, resolve all conflict markers correctly, re-run full testing suites to guarantee zero regressions, and push the resolution until GitHub confirms the PR is 100% mergeable and all checks pass.

---

## GitHub Project & Issue Hierarchy Rules (Project #2)

- **Never create tickets on your own:** Do not open issues, epics, sub-issues or follow-up tickets before, during or after a task. A human creates tickets manually, or explicitly asks an AI model to create one. The rules below apply only to tickets created that way.

- **Mandatory GitHub Project Board Synchronization:** Every newly created parent ticket (Epic), sub-issue ticket, and Pull Request must be properly updated and tracked in the official GitHub Project board: [Project #2 — AARVI Roadmap](https://github.com/users/vachan18/projects/2).
- **Strict Parent-Child Issue Nesting:** When a parent ticket (Epic) is created:
  - Only its direct sub-issue tickets must be listed under it (using GitHub markdown tasklists e.g. `- [ ] #<sub-issue-id> — Title`).
  - Each sub-issue ticket must explicitly reference its parent ticket at the top (`**Parent Issue**: #<parent-id>`).
- **Explicit Pull Request Linking:** Every Pull Request must explicitly link to its corresponding issue ticket(s) using standard keywords (e.g. `Closes #<issue-id>` or `Addresses #<issue-id>`) in the PR description so that the linked PR is immediately visible on the issue, under the parent Epic, and within the Project board.

---

## Pre-Flight CI/CD Verification & Packaging Rules

- **CI Workflow and Dependency Parity:** Always verify that dependency extras, flags, and command syntax in `.github/workflows/` match `pyproject.toml` or `package.json` exactly (e.g. quoted install targets `pip install -e ".[test]"`).
- **Directory Context Alignment:** In monorepos or multi-directory projects, always ensure CI commands explicitly `cd` into the targeted module directory (e.g., `cd backend && pytest -v`) before invoking framework tools.
- **Pre-Push Simulation:** Before pushing any changes, verify locally that the exact workflow commands that run in CI pass cleanly without error.

---

## Mandatory Phase Verification Workflow

Before proceeding to the next phase, perform a complete verification of the current phase:

1. **Inspect all modified files:** Review every added, modified, or deleted file to ensure code quality, cleanliness, and correctness.
2. **Run all relevant tests:** Execute unit tests, integration tests, and linters across the project (frontend, backend, etc.).
3. **Identify and fix errors:** Resolve any test failures, compile errors, type check errors, or linting issues before moving forward.
4. **Check the acceptance criteria:** Verify that all phase requirements and deliverables match the established acceptance criteria.
5. **Update the relevant GitHub issues:** Keep issues up to date with progress, linked commits, and closing keywords when complete.
6. **Update the GitHub Project board:** Move relevant cards and task items to their appropriate status columns (In Progress, In Review, Done).
7. **Update project documentation:** Ensure READMEs, architectural docs, API specs, and phase logs reflect the changes made.
8. **Summarize completed and incomplete work:** Provide a clear summary detailing what was accomplished and what remains pending.
9. **Automatically Raise PR & Verify CI:** The agent automatically creates the PR and verifies all automated CI checks pass.

---

> [!IMPORTANT]
> **Do not begin the next phase until the current phase is verified.**
> **Never ask the user to manually raise a PR — the agent must always create the PR directly.**
> **Never merge a PR automatically — only the USER can manually press Merge on GitHub.**
> **Never push directly to `main` — always create a feature branch, raise a PR, and verify checks first.**
> **After raising a PR, confirm all remote CI checks succeed and immediately resolve any merge conflicts on the feature branch until the PR is confirmed mergeable.**
