---
description: Review the active task from evidence. Changes nothing in the repository.
disable-model-invocation: true
---

# Task review

You did not write this change. Judge it from evidence only.

Run `echo "$CLD_TASK_FILE"`. If the variable is empty or the file is
missing, stop. Run `git status --short`. If it prints anything, stop: the
review needs a commit to judge, so the owner commits or discards first.

Read the "Contract" section of the task file first. Do not read "Execution
record" until you have your own verdict for every acceptance criterion.
Read `git diff main...HEAD`. Run `make check-all`.

Then write the `## Review` section of the task file (replace it if it
exists), and change no other file:

1. Verdict: PASS or FAIL.
2. Commit and branch. Paste the output of:
   `git rev-parse --short HEAD` and `git branch --show-current`
3. Criteria table: criterion, the test or command that proves it, result.
4. Guard files changed. Paste the output of:
   `git diff --name-status main...HEAD -- tests .github Makefile pyproject.toml .pre-commit-config.yaml .claude | grep -E '^(M|D|R)'`
5. Suppressions added. Paste the output of:
   `git diff main...HEAD -- src tests | grep -E '^\+.*(type: ignore|noqa|pragma: no cover|pytest\.mark\.(skip|xfail))'`
6. Public API. Paste the output of:
   `git diff --stat main...HEAD -- tests/snapshots/public_api.json`
   and list the symbols that changed.
7. Out of contract: files or behavior the contract did not ask for. Start
   from `git diff --name-status main...HEAD`.
8. Findings, each marked blocker or note.
9. Paste `git status --short` after your review. It must print nothing.
