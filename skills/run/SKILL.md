---
name: run
description: Implement an approved spec until the gate passes its checks. Use after spec:plan has been approved.
argument-hint: <feature-name>
---

# spec:run

Build what `specs/<feature>/spec.md` requires, until every check in `contract.json` passes. How to build it is your call: order, breakdown, test approach, and whether to hand a large independent piece to a subagent.

The gate is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gate.py" <command> <feature>`, run from the project root.

## Start

1. `gate.py status <feature>`. If it reports `not approved` or `approved spec changed`, stop: the spec needs `/spec:plan` and the user's approval first.
2. `git status`. Note changes that are already in the working tree; they are the user's.
3. `gate.py start <feature>` records the code state you start from; the review later looks at everything changed since then. If it says the work has already started, keep that start: you are continuing the same work (fixes after a review included).

## While building

- **The user's changes stay.** `gate.py changes <feature>` lists every path changed since the start. A change that neither you nor a subagent you dispatched made is the user's or another session's: keep it and ask before touching it. Do not use `git reset --hard`, `git checkout -- <path>`, `git clean`, or `git stash` on work you did not make.
- **Decisions go into the spec.** When the user decides how something should behave, or asks for something new, while you work, add it to `spec.md` (and its evidence to `contract.json`) and get it approved again with `gate.py approve <feature>` after the user agrees. A decision that stays in the conversation is lost to the gate and to the review.
- **When the spec does not fit reality**, say so instead of working around it: what does not fit, and the change you recommend to the spec.
- **Irreversible actions** (deleting data, payments, sending to outside parties, and whatever the project's `CLAUDE.md` lists) need the user's explicit go-ahead each time.
- **Commits**, if the project wants them: stage the paths you changed by name, and check that changes the user had staged are not swept in.

## Finish

Run `gate.py check <feature>`. It runs every check itself and prints one line per requirement, so there is no need to run the same tests yourself just before it.

- Checks failing: fix and run it again.
- `code changed during checks`: a check writes into the repository. Point its output to an ignored path, or tell the user the contract needs that change.
- Only the review (and any manual confirmations) holding: implementation is done. Tell the user the next step is `/spec:verify <feature>`, and report what you built and anything left undone, with the reason.
