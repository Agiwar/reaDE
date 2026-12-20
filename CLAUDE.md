# CLAUDE.md

reaDE — Data Engineering SDK with built-in Data Quality. Small, sharp,
opinionated helpers that eliminate the boilerplate every data engineer
rewrites: config loading, DB connections, SQL templating, sanity checks,
data-quality dimensions. An SDK, not a platform.

## Before touching code

Read `ARCHITECTURE.md` (module layout, dependency chain) and the active task
file: run `echo "$CLD_TASK_FILE"` to get its path. A change is in scope only
if the ratified plan in that file covers it. If the variable is empty, the
file is missing, or the plan lacks something you need, stop and ask the
owner; do not guess. Keep no notes between tasks: what must outlive a task
goes into the task file. `DEVELOPMENT_PLAN.md` is history: open it only when
the task file points to a section.

## Commands

- Install: `uv sync` (with dev tools: `uv sync --extra dev`)
- Test: `uv run pytest`
- Lint + types: `uv run ruff check src tests && uv run mypy src tests`
- All gates: `make check-all` (lint, type-check, bandit, import contracts,
  tests with the coverage gate)
- Hooks: `uv run pre-commit install`

## Working loop

- One task at a time, in two steps, each in a fresh context: `/task-build`,
  then `/task-review`. The review never runs in the session that built the
  change.
- Completion contract: before declaring any task done, run `make check-all`
  yourself and include an output summary in your report. Any red gate means
  the task is not done — keep fixing. Never claim completion without a
  green run in this session.
- Default workflow per task is TDD: write the failing test first, show it
  red, then implement to green. Do not modify tests during implementation;
  if a test itself must change, say so explicitly and why.
- Hooks in `.claude/settings.json` contain read-only verification commands
  only. Destructive or repo-admin actions keep per-action confirmation and
  execution reports (existing rule).

## Architecture rules

- Dependency chain: `config → db → sql → data_io → validation → dq`.
  `core/` underpins everything and imports from no feature module; a feature
  module may depend only on `core/` and modules to its left.
- Pattern per feature: Interface (Protocol) → Base (ABC, only where shared
  behavior earns it) → Implementation → Factory. Factories are the only
  place that maps enums to implementations.
- Errors map into `core.errors` at the implementation layer; raw driver
  exceptions never cross a module boundary.
- The public API freezes after Phase 0: changing a public symbol requires a
  design-review note in the PR description.

## Code standards

- Python 3.12+; mypy strict; type hints required on all public functions.
- Google-style docstrings, docstring-first: behavior documented in a
  docstring is contract, including which exceptions a method raises.
- Ruff handles lint and formatting. No speculative abstraction; clarity
  over premature optimization.

## Git

- Conventional Commits (`type: description`); feature branches squash-merged
  to `main`; trunk-based, no develop branch.
- Branch prefixes: `feat/`, `fix/`, `chore/`, `docs/`, `refactor/`, `test/`,
  `ci/`.
- Commit messages: high-level what/why, no file listings, no generated-by
  footers.
- No attribution footers in PR bodies either (no "Generated with" badges, no
  Co-Authored-By trailers): the tracked CLAUDE.md is the disclosure.
