---
name: plan
description: Write a short spec and its verification contract for one feature, and get the user's approval. Use before implementing a feature with spec:run, or to change an approved spec.
argument-hint: <feature-name> [what to build]
---

# spec:plan

Turn the user's request into two files under `specs/<feature>/` and get them approved:

- `spec.md`: what must be true when the feature is done, for a person to read and approve.
- `contract.json`: which evidence proves each requirement, for the gate script to check.

The approved pair is the reference for everything after it: `spec:run` builds against it and `spec:verify` checks against it. Implementation method, order and task breakdown are not part of the spec.

The gate is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gate.py" <command> <feature>`, run from the project root (the folder that holds `specs/`).

## Before writing

Read what the feature touches: the relevant code, the project's `CLAUDE.md`, and any existing project docs it points to (for example `specs/_steering/`). If `specs/<feature>/` already exists, read its spec and contract first; you are changing an approved spec, and the change needs approval again.

Ask the user before approval only about questions whose answer changes an acceptance criterion, the scope, or a permission boundary. For a reversible implementation choice, write your recommendation into the spec and let the approval review it.

## spec.md

Keep it as short as the feature allows:

```markdown
# <Feature>

<One paragraph: purpose and background.>

## Scope
In: <what this feature covers>
Out: <what it deliberately leaves alone>

## Requirements
- R1: <an observable behavior or property, stated so a test or a person can decide it>
- R2: ...

## Decisions for the user
<Choices the request did not settle, each with your recommendation. "None" if there are none.>
```

Only lines starting with `- R<n>:` define requirement IDs. Each ID is defined once. Constraints and invariants that must hold are requirements too.

## contract.json

```json
{
  "version": 1,
  "checks": {
    "unit": {"command": ["npm", "test"]},
    "smoke": {"command": ["./scripts/smoke.sh"]}
  },
  "requirements": {
    "R1": [{"check": "unit"}],
    "R2": [{"check": "unit"}, {"manual": "Log in on a phone and see the dashboard"}]
  }
}
```

- Every requirement needs at least one entry. `check` names a command the gate runs itself; exit code 0 passes. `manual` is something a person confirms. At most one `manual` entry per requirement; split the requirement if it needs two.
- Prefer checks that exercise the requirement specifically (its own test file) over the whole suite, so a failure points at the requirement. Avoid test-name filters: many runners exit 0 when a filter matches nothing, and the check would pass without testing anything.
- If the product runs (a server, an app, a CLI), include a check that starts it, not only unit tests.
- A check must not change tracked or untracked-but-not-ignored files: build output, coverage and logs go to ignored paths or outside the repository. Otherwise the gate sees the code change under it and holds.
- A check that writes to a shared service (a local database, a queue) runs against an isolated target, and the spec says which.

## Approval

1. Run `gate.py check <feature>` once. It validates both files and reports `not approved`; a validation error (exit 2) means a file needs fixing.
2. Show the user the spec and the contract (requirements, their evidence, and the exact check commands) and the decisions that need them.
3. When the user approves, run `gate.py approve <feature>`. Approval is the user's act: do not approve on their behalf, and approve again after any later edit to either file.

Tell the user the next step is `/spec:run <feature>`.
