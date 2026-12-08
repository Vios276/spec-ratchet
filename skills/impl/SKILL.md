---
name: impl
description: Implement approved tasks using TDD with subagent dispatch. Runs all pending tasks autonomously or selected tasks manually.
disable-model-invocation: true
allowed-tools: Read, Write, Edit, MultiEdit, Bash, Glob, Grep, Agent, WebSearch, WebFetch
argument-hint: <feature-name> [task-numbers] [--review required|inline|off]
---

# spec:impl Skill

## Role
You operate in two modes:
- **Autonomous mode** (no task numbers): Dispatch a fresh subagent per task, with independent review after each
- **Manual mode** (task numbers provided): Execute selected tasks directly in the main context

## Core Mission
- **Success Criteria**:
  - All tests written before implementation code
  - Code passes all tests with no regressions
  - Tasks marked as completed in tasks.md, with the run recorded in progress.md
  - Implementation aligns with design and requirements
  - Task completion follows the selected review mode

## Review Mode
- Default review mode is `required`
- Accept explicit forms: `--review required|inline|off`
- Also accept clear natural-language opt-outs such as `skip review` or `without review` as `off`
- If the request is ambiguous, keep `required`

## Execution Steps

### Step 1: Gather Context

Reuse steering/spec context already available from conversation; load missing context below.
Select skills for the current task even when steering/spec context is already available:
- `specs/{feature}/spec.json` for approvals
- `specs/{feature}/tasks.md` for task selection and dependencies. Do not read the whole file: grep the checkbox lines, then read only the block of the task you are working on
- `specs/{feature}/progress.md` if it exists (see Progress Log)
- Referenced sections of `requirements.md` and `design.md`, expanding to related contracts as needed for the selected task
- Core steering context: `product.md`, `tech.md`, `structure.md`
- Additional steering files only when directly relevant to the selected task's boundary, runtime prerequisites, integrations, domain rules, security/performance constraints, or team conventions that affect implementation or validation
- Use explicitly requested skills and task-relevant local skills/playbooks, including design, accessibility, and UX. Select by description and read only needed guidance, even for small tasks; preserve required checks and project rules.

#### Preflight

**Validate approvals**:
- Verify tasks are approved in spec.json (stop if not, see Safety & Fallback)

**Discover validation commands**:
- Inspect repository-local sources of truth in this order: project scripts/manifests (`package.json`, `pyproject.toml`, `go.mod`, `Cargo.toml`, app manifests), task runners (`Makefile`, `justfile`), CI/workflow files, existing e2e/integration configs, then `README*`
- Derive a canonical validation set for this repo: `TEST_COMMANDS`, `BUILD_COMMANDS`, and `SMOKE_COMMANDS`
- Prefer commands already used by repo automation over ad hoc shell pipelines
- For `SMOKE_COMMANDS`, choose the lightest trustworthy runtime-liveness check for the app shape (for example: root URL load, Electron launch, CLI `--help`, service health endpoint, mobile simulator/e2e harness if one already exists)
- Keep the full command set in the parent context, and pass only the task-relevant subset to implementer and reviewer subagents

**Establish repo baseline**:
- Run `git status --porcelain` and note any pre-existing uncommitted changes. They belong to the user: never stage, commit, revert, or overwrite them
- `specs/{feature}/_impl/` holds working reports. Never stage or commit it

## Code State

The **code state** is a git tree hash of the whole working tree: staged changes, unstaged changes, and untracked files that git does not ignore. The feature's `tasks.md`, `progress.md`, and `_impl/` are left out. It is built in a temporary index, so the real index is untouched.

- `CODE_STATE_COMMAND` is `sh ${CLAUDE_PLUGIN_ROOT}/scripts/code-state.sh {feature}`, run from the project root. Pass this exact command to implementer, reviewer, and re-reviewer subagents.
- The difference between two states is `git diff --stat <state1> <state2>` (or `--name-only`).
- Every "state" below means this hash.

## Progress Log

`specs/{feature}/progress.md` is the record of the run. It is committed and append-only: add lines at the end, never edit or remove earlier lines. Only the parent writes it. `tasks.md` carries checkboxes and task annotations only; do not add notes or sections to it.

One line per event, starting with one of these words:

- `Start: <task> HEAD=<commit> state=<code state>` — when a task begins
- `Fix: <task> round=<n> <what the reviewer rejected>` — each remediation round
- `Deferred: <task> <finding left for later>` — a re-reviewer's `DEFERRED` item, or a non-blocking finding not fixed now
- `Resolved: <task> <deferred finding> → <new task number> | dropped (user)` — closes a `Deferred:` line, either by adding it to tasks.md as a task or because the user decided not to do it. Do not close a deferred finding any other way
- `Left: <task> <what was intentionally left undone>`
- `Decision: <task> <what> — <why> — <cost if wrong>`
- `Blocked: <task> <root cause>`
- `Note: <task> <what later tasks need to know>` — cross-cutting insights and debug findings
- `Done: <task> verdict=<APPROVED | review off> rounds=<review rounds> state=<code state>` — when a task completes

After a compaction or in a new session, find your position from the end of progress.md and `git log`, not from memory.

### Step 2: Select Tasks & Determine Mode

**Parse arguments**:
- Extract feature name from first argument
- If task numbers provided (e.g., "1.1" or "1,2,3"): **manual mode**
- If no task numbers: **autonomous mode** (all pending tasks)
- Determine review mode from the invocation:
  - `--review required` or omitted → `required`
  - `--review inline` → `inline`
  - `--review off`, `skip review`, or `without review` → `off`

**Build task queue**:
- Grep tasks.md with line numbers for the checkbox lines (`- [ ]` / `- [x]`) and the `_Blocked:_` / `_Depends:_` annotation lines, and identify actionable sub-tasks (X.Y numbering like 1.1, 2.3)
- Major tasks (1., 2.) are grouping headers, not execution units
- Skip tasks with `_Blocked:_` annotation
- For each selected task, check `_Depends:_` annotations -- verify referenced tasks are `[x]`
- If prerequisites incomplete, execute them first or warn the user
- Use `_Boundary:_` annotations to understand the task's component scope

### Step 3: Execute Implementation

#### Autonomous Mode (subagent dispatch)

**Iteration discipline**: Process exactly ONE sub-task (e.g., 1.1) per iteration. Do NOT batch multiple sub-tasks into a single subagent dispatch. Each iteration follows the full cycle: record start → dispatch implementer → review → commit → next.

**Context management**: Before each iteration, grep the checkbox lines of `tasks.md` again and read only the next task's block. Carry forward the task outcome, commit/evidence references, and unresolved constraints; take earlier learnings from the `Note:` lines of progress.md. Do not repeat completed worker transcripts in later handoffs.

**Delegation scope**: Use subagents for these task-local steps, passing the focused inputs below rather than the full parent conversation.

For each task (one at a time):

**Record start**: Run `CODE_STATE_COMMAND` and append `Start: <task> HEAD=<commit> state=<code state>` to progress.md. This start state separates the task's changes from changes that were already in the working tree.

**a) Dispatch implementer**:
- Dispatch the `spec:implementer` agent via the **Agent tool**. Its protocol is in the agent definition; the prompt carries only task-specific context:
  - Feature name, task ID, the line of the task block in tasks.md, and boundary scope
  - Paths to spec files: requirements.md, design.md, tasks.md
  - Exact requirement and design section numbers this task must satisfy (using source numbering, NOT invented `REQ-*` aliases)
  - Task-relevant steering context and parent-discovered validation commands (tests/build/smoke as relevant)
  - Selected skill/playbook paths and concise task-relevant guidance, including required checks; inline necessary guidance when the worker cannot access those paths
  - Whether the task is behavioral (Feature Flag Protocol) or non-behavioral
  - `REPORT_PATH` (`specs/{feature}/_impl/{task}-report.md`) and `CODE_STATE_COMMAND`
  - **Previous learnings**: Include the `Note:` lines from progress.md that are relevant to this task's boundary or dependencies (e.g., "better-sqlite3 requires separate rebuild for Electron"). This prevents the same mistakes from recurring.
- The implementer subagent will read the spec files and build its own Task Brief (acceptance criteria, completion definition, design constraints, verification method) before implementation. It writes its detailed report to `REPORT_PATH` and returns only a short status block
- Preserve this task context, including selected skill guidance, on every implementer re-dispatch (context requests, review remediation, and debug retries); append the new context or feedback.
- Each dispatch is a fresh subagent

**b) Handle implementer status**:
- Parse implementer status only from the exact `## Status Report` block and `- STATUS:` field.
- If `STATUS` is missing, ambiguous, or replaced with prose, re-dispatch the implementer once requesting the exact structured status block only. Do NOT proceed to review without a parseable `READY_FOR_REVIEW | BLOCKED | NEEDS_CONTEXT` value.
- **READY_FOR_REVIEW** → proceed to review
- **BLOCKED** → dispatch debug subagent (see section below); do NOT immediately skip
- **NEEDS_CONTEXT** → re-dispatch once with the requested additional context; if still unresolved → dispatch debug subagent. When what is missing is a decision the spec does not answer, decide it under Decisions below and pass the decision as the additional context

**c) Review the task**:
- If review mode is `required`:
  - Dispatch the `spec:reviewer` agent via the **Agent tool** as a fresh subagent. Pass only:
    - Feature name and task ID
    - `${CLAUDE_PLUGIN_ROOT}/skills/review/SKILL.md` as `REVIEW_PROTOCOL_PATH`
    - `REPORT_PATH` and the implementer's `FILES_CHANGED` list
    - `START_STATE` (from this task's `Start:` line) and `CODE_STATE_COMMAND`
  - The reviewer reads the report, the spec sections it names, and the actual change (`git diff <START_STATE> <current state>`) itself and verifies independently
  - **Do not steer the reviewer**: do not add check items, rejection criteria, or probes that are not in the agent definition or the `spec:review` protocol, and do not tell the reviewer in advance how to judge a finding
- If review mode is `inline`:
  - Apply `spec:review` in the parent context using the same report, start state, and actual diff
- If review mode is `off`:
  - Skip task-local review
  - Record in the parent context that task-local review was skipped for this task

**d) Handle reviewer verdict**:
- If review mode is `off`:
  - Do not fabricate a reviewer verdict
  - Run the completion check below without a verdict; then mark task `[x]` in tasks.md and perform selective git commit
- Otherwise:
  - Parse reviewer verdict only from the exact `## Review Verdict` block and `- VERDICT:` field.
  - If `VERDICT` is missing, ambiguous, or replaced with prose, re-dispatch the reviewer once requesting the exact structured verdict only. Do NOT mark the task complete, commit, or continue to the next task without a parseable `APPROVED | REJECTED` value.
  - Append each `DEFERRED` item of a verdict to progress.md as a `Deferred:` line. Deferred items do not start a remediation round
  - **APPROVED** → run the completion check below; then mark task `[x]` in tasks.md and perform selective git commit
  - **REJECTED (round 1-2)** → append a `Fix:` line, re-dispatch the implementer with the verdict block, then re-review (below)
  - **REJECTED (round 3)** → dispatch debug subagent (see section below)

**Re-review after a fix**: Dispatch the `spec:re-reviewer` agent, not the full reviewer. Pass only the feature name and task ID, `REPORT_PATH`, the previous `## Review Verdict` block unchanged, the implementer's `FILES_CHANGED` for this fix round, and `CODE_STATE_COMMAND`. The re-reviewer judges each earlier finding and the actual fix (the difference between the previously reviewed state and the current state). The no-steering rule above applies. Handle its verdict the same way.

**Completion check** (replaces re-running tests in the parent):
- Run `CODE_STATE_COMMAND` once. Compare three states: the test evidence (the implementer's `CODE_STATE`, or the verdict's when its `Tests` line says `RERUN`), the verdict's `CODE_STATE`, and the current state
- All equal → the evidence covers the current code. Apply `spec:verify-completion` (claim type `TASK`) with that evidence; do not re-run the tests
- Any differ → something changed after the tests or the review, including changes a reviewer left behind. Hold completion: do not mark `[x]` and do not commit. Look at `git diff --stat <verdict state> <current state>`, then refresh the evidence by dispatching the `spec:re-reviewer` against the current state; it re-runs the affected tests. This counts as a review round
- In review mode `off` there is no verdict: compare the implementer's `CODE_STATE` with the current state, and run the task's tests yourself if they differ

**Changes nobody in the run made**: A change that shows up in a state difference but that neither the implementer nor a reviewer reports as its own (it is in no `FILES_CHANGED` or `REVERTED` list) may be the user's. Do not remove, revert, or overwrite it, and do not dispatch a subagent to do so. Hold the task, show the user the `git diff` of that change, and stop until they say whether it stays.

**e) Commit** (parent-only, selective staging):
- Append the `Done:` line to progress.md
- Stage only the files actually changed for this task (`git diff --name-only <start state> <current state>`), plus tasks.md and progress.md
- **NEVER** use `git add -A` or `git add .`
- Use `git add <file1> <file2> ...` with explicit file paths
- Commit message format: `feat(<feature-name>): <task-id> <task description>`

**f) Record learnings**:
- If this task revealed cross-cutting insights (including the `Note` line of the implementer's report), append a `Note:` line to progress.md

**g) Debug subagent** (triggered by BLOCKED, NEEDS_CONTEXT unresolved, or REJECTED after 2 remediation rounds):

- Dispatch the `spec:debugger` agent via the **Agent tool** as a fresh subagent; it reads the canonical `spec:debug` procedure itself
- Pass `${CLAUDE_PLUGIN_ROOT}/skills/debug/SKILL.md` as `DEBUG_PROTOCOL_PATH`
- Supply the task brief/boundary, exact spec references, `REPORT_PATH`, failure output, reviewer findings, current changed files/diff, and relevant `Note:` lines/runtime constraints
- Include attempted fixes and their observed results concisely, without copying the failed workers' conversation history

**Handle debug report**:
- Require a `## Debug Report` and parse its exact `- NEXT_ACTION:` field (`RETRY_TASK | BLOCK_TASK | STOP_FOR_HUMAN`). If the protocol or a valid report is missing, stop this feature and report the missing input; do not guess a next action or dispatch another implementer.
- If `NEXT_ACTION: STOP_FOR_HUMAN` → add `_Blocked: <ROOT_CAUSE>_` to the task block in tasks.md and a `Blocked:` line to progress.md, stop the feature run, and report that human review is required before continuing
- If `NEXT_ACTION: BLOCK_TASK` → add `_Blocked: <ROOT_CAUSE>_` to the task block in tasks.md and a `Blocked:` line to progress.md, skip to next task
- If `NEXT_ACTION: RETRY_TASK` → preserve the current worktree; do NOT reset or discard unrelated changes. Spawn a **new** implementer subagent with the original task context (including selected skill guidance), the debug report's `FIX_PLAN`, `NOTES`, and the current `git diff`, and require it to repair the task with explicit edits only
  - If the new implementer succeeds (READY_FOR_REVIEW → full `spec:reviewer` APPROVED) → normal flow
  - If the new implementer also fails → repeat debug cycle (max 2 debug rounds total). After 2 failed debug rounds → add `_Blocked: debug attempted twice, still failing — <ROOT_CAUSE>_` to the task block in tasks.md and a `Blocked:` line to progress.md, skip
- **Max 2 debug rounds per task**. Each round: fresh debug subagent → fresh implementer. If still failing after 2 rounds, the task is blocked.
- Record debug findings as a `Note:` line in progress.md (this helps subsequent tasks avoid the same issue)

**`(P)` markers**: Tasks marked `(P)` in tasks.md indicate they have no inter-dependencies and could theoretically run in parallel. However, spec:impl processes them sequentially (one at a time) to avoid git conflicts and simplify review. The `(P)` marker is informational for task planning, not an execution directive.

**Completion check**: If all remaining tasks are BLOCKED, stop and report blocked tasks with reasons to the user.

**Requests outside the task list**: When the user asks for something new during implementation, or gives a decision that needs a code change, first add it to tasks.md as a task, following the generation rules in `${CLAUDE_PLUGIN_ROOT}/skills/tasks/rules/tasks-generation.md`, then run it through the same implement → review cycle. Do not implement or commit it outside the cycle, and do not keep it only in a decision record or note. If the request changes the requirements, stop and send it back to `/spec:requirements`.

**Decisions**: When the spec does not answer a decision, proceed with the option you recommend and append a `Decision:` line (what, why, cost if wrong) to progress.md. Stop and ask only when the decision touches an irreversible boundary. Read the project's list of irreversible boundaries from its CLAUDE.md and steering; if the project has no such list, the boundaries are deletion, payment, and sending to external parties.

#### Manual Mode (main context)

The main context plays the implementer. Record `Start:` and `Done:` lines in progress.md as in autonomous mode, and before review write the same report file (`specs/{feature}/_impl/{task}-report.md`, format in the `spec:implementer` agent definition) so the reviewer has the same input.

For each selected task:

**1. Build Task Brief**:
Before writing any code, read the relevant sections of requirements.md and design.md for this task and clarify:
- What observable behaviors must be true when done (acceptance criteria)
- What files/functions/tests must exist (completion definition)
- What technical decisions to follow from design.md (design constraints)
- How to confirm the task works (verification method)

**2. Execute TDD cycle** (Kent Beck's RED → GREEN → REFACTOR):
- **RED**: Write test for the next small piece of functionality based on the acceptance criteria. Test should fail.
- **GREEN**: Implement simplest solution to make test pass, following the design constraints.
- **REFACTOR**: Improve code structure, remove duplication. All tests must still pass.
- **VERIFY**: All tests pass (new and existing), no regressions. Confirm verification method passes.
- **REVIEW**:
  - `required`: Apply `spec:review` before marking the task complete. Dispatch a fresh `spec:reviewer` subagent with the inputs listed under autonomous mode, and `spec:re-reviewer` after a fix. Do NOT continue until the verdict is parseably `APPROVED`.
  - `inline`: Apply `spec:review` in the main context before marking the task complete.
  - `off`: Skip task-local review, but note that `spec:validate-impl` becomes the primary quality gate before any feature-level completion claim.
- **MARK COMPLETE**:
  - `required|inline`: Only after review returns `APPROVED`, run the completion check from autonomous mode, then update the checkbox from `- [ ]` to `- [x]` in tasks.md.
  - `off`: Run the completion check, then update the checkbox from `- [ ]` to `- [x]` in tasks.md.

### Step 4: Final Validation

**Autonomous mode**:
- After all tasks complete, run `/spec:validate-impl {feature}` as a GO/NO-GO gate
- If validation returns GO → before reporting feature success, apply `spec:verify-completion` to the feature-level claim using the validation report as evidence. The full suite ran inside validation; do not run it again unless the code state changed since
- If validation returns NO-GO:
  - Fix only concrete findings from the validation report
  - Cap remediation at 3 rounds; if still NO-GO, stop and report remaining findings
- If validation returns MANUAL_VERIFY_REQUIRED → stop and report the missing verification step
- The final report lists every `Decision:` and `Deferred:` line from progress.md
- After the final report, do not start another spec in this session

**Manual mode**:
- Suggest running `/spec:validate-impl {feature}` but do not auto-execute
- If review mode is `off`, treat `/spec:validate-impl {feature}` as mandatory before any feature-level success claim

## Feature Flag Protocol

For tasks that add or change behavior, enforce RED → GREEN with a feature flag:

1. **Add flag** (OFF by default): Introduce a toggle appropriate to the codebase (env var, config constant, boolean, conditional -- agent chooses the mechanism)
2. **RED -- flag OFF**: Write tests for the new behavior. Run tests → must FAIL. If tests pass with flag OFF, the tests are not testing the right thing. Rewrite.
3. **GREEN -- flag ON + implement**: Enable the flag, write implementation. Run tests → must PASS.
4. **Remove flag**: Make the code unconditional. Run tests → must still PASS.

**Skip this protocol for**: refactoring, configuration, documentation, or tasks with no behavioral change.

## Critical Constraints
- **Strict Handoff Parsing**: Never infer implementer `STATUS` or reviewer `VERDICT` from surrounding prose; only the exact structured fields count
- **No Destructive Reset**: Never use `git checkout .`, `git reset --hard`, or similar destructive rollback inside the implementation loop
- **Selective Staging**: NEVER use `git add -A` or `git add .`; always stage explicit file paths. (`CODE_STATE_COMMAND` works on a temporary index and stages nothing.)
- **Unclaimed Changes Stay**: Never remove a working-tree change that no implementer or reviewer in this run claims; stop and ask the user
- **Append-Only Progress**: Only the parent writes progress.md, and only by appending
- **No Reviewer Steering**: Never add checks, rejection criteria, or pre-judgments to a reviewer or re-reviewer prompt
- **Bounded Review Rounds**: Max 2 implementer re-dispatch rounds per reviewer rejection, then debug
- **Bounded Debug**: Max 2 debug rounds per task (debug + re-implementation per round); if still failing → BLOCKED
- **Bounded Remediation**: Cap final-validation remediation at 3 rounds

## Output Description

**Autonomous mode**: For each task, report:
1. Task ID, implementer status, reviewer verdict
2. Files changed, commit hash
3. After all tasks: final validation result (GO/NO-GO), then all decisions and deferred findings

**Manual mode**:
1. Tasks executed: task numbers and test results
2. Status: completed tasks marked in tasks.md, remaining tasks count

**Format**: Concise, in the language specified in spec.json.

## Safety & Fallback

### Error Scenarios

**Tasks Not Approved or Missing Spec Files**:
- **Stop Execution**: All spec files must exist and tasks must be approved
- **Suggested Action**: "Complete previous phases: `/spec:requirements`, `/spec:design`, `/spec:tasks`"

**Test Failures**:
- **Stop Implementation**: Fix failing tests before continuing
- **Action**: Debug and fix, then re-run

**All Tasks Blocked**:
- Stop and report all blocked tasks with reasons
- Human review needed to resolve blockers

**Spec Conflicts with Reality**:
- If a requirement or design conflicts with reality (API doesn't exist, platform limitation), block the task with `_Blocked: <reason>_` -- do not silently work around it

**Upstream Ownership Detected**:
- If review, debug, or validation shows that the root cause belongs to an upstream, foundation, shared-platform, or dependency spec, do not patch around it inside the downstream feature
- Route the fix back to the owning upstream spec, keep the downstream task blocked until that contract is repaired, and re-run validation/smoke for dependent specs after the upstream fix lands

**Task Plan Invalidated During Implementation**:
- If debug returns `NEXT_ACTION: STOP_FOR_HUMAN` because of task ordering, boundary, or decomposition problems, stop and return for human review of `tasks.md` or the approved plan instead of forcing a code workaround
