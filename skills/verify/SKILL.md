---
name: verify
description: Independent review and the completion gate for a feature built with spec:run. Returns GO only when the gate does.
argument-hint: <feature-name>
---

# spec:verify

Decide whether the feature is done. The gate script decides; this skill gathers what the gate needs (one independent review, any manual confirmations) and reports its answer.

The gate is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gate.py" <command> <feature>`, run from the project root.

## 1. Checks

Run `gate.py status <feature>`. It reuses the latest check run when the code and spec have not changed since; run `gate.py check <feature>` only if it reports checks as not run. If a check fails or the spec is not approved, stop and report: the work goes back to `/spec:run` (or `/spec:plan`).

## 2. Review

1. `gate.py state <feature>` and keep the printed value; it names exactly the code and spec the reviewer will examine.
2. Dispatch the `spec:reviewer` agent with: the feature name, the path `specs/<feature>/`, the start state from `specs/<feature>/_gate/start.json`, and that value. Pass only these. Do not add checks, rejection criteria, or your expectation of the verdict; the reviewer's criteria are in its definition, and your summary of the work is not evidence.
3. Record the verdict the reviewer returns, with the state value from step 1:
   `gate.py record <feature> --kind review --verdict pass|fail --state <value> --note "<one line>"`
4. Blocking findings: open each with `gate.py finding <feature> open <id> "<text>"`.
   - Fix it (by `/spec:run`'s rules), then `gate.py finding <feature> close <id> --by fixed`.
   - Or the user decides to leave it: `--by user-excluded`, with their decision in the note of the next review.
   - Then review again from step 2, telling the reviewer to examine the fixes and the open findings only. A finding is not done until a review after it passes.
5. Non-blocking findings do not hold the gate. List them for the user and change nothing for them unless the user asks; one the user wants fixed becomes a blocking finding.

If `record` refuses because the code or spec changed, the review examined something else: start the review again.

## 3. Manual confirmations

For each `manual` entry in the contract, ask the user to confirm it against the current build, then record their answer:
`gate.py record <feature> --kind manual --reqs <ID> --verdict pass|fail --state <value from gate.py state>`

## 4. Decide

Run `gate.py status <feature>` (or `check`, if it reports checks as not run because the code changed) and report its last line as the result: `GO`, or `HOLD` with the reasons it printed. Do not report done on anything but `GO`. After `GO`, tell the user `/spec:retro <feature>` measures the run.
