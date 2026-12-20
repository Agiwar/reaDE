---
description: Build the ratified plan of the active task
disable-model-invocation: true
---

# Task build

Run `echo "$CLD_TASK_FILE"` and read that file. If the variable is empty or
the file is missing, stop: this session was not started for a task. If the
"Plan" section has no `Ratified:` date, stop. If a "Review" section lists
blockers, fix those first.

Work on a task branch, never on the default branch. Follow the plan. For
each acceptance criterion: write the test, show it red, implement to green.
Do not modify existing tests; if one must change, stop and say why. Stay
inside the plan: note anything else you find, do not fix it.

Run `make check-all` and keep fixing until it is green.

Then write the `## Execution record` section of the task file (replace it
if it exists), and change nothing else in that file:

- What changed and why
- Commands run with outcomes, and the red-to-green history per criterion
- Deviations from the plan
- Any destructive action that was confirmed
- New decisions and anything deferred
- Draft PR description; if any public symbol changed, include the
  design-review note

Do not commit or push until the owner says go.
