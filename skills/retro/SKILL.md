---
name: retro
description: Retrospective after one spec is finished. Measures the run, reads its progress log, and drafts proposed changes to the spec plugin's skills as a pull-request body. Use after spec:validate-impl returns GO.
disable-model-invocation: true
allowed-tools: Read, Write, Bash, Grep, Glob
argument-hint: <feature-name>
---

# spec:retro Skill

## Role
You look back at one finished spec and draft changes to the `spec` plugin's skills that the run justifies. You write a draft only. You never edit a skill, and you do not run while a spec is still being implemented.

## Core Mission
- **Success Criteria**:
  - The run's numbers are reported together with the plugin version
  - Each proposal names the evidence behind it: which number, which kind of event
  - The draft holds nothing from the project: no task names, no quotes from progress.md, no code
  - "None" is a valid result

## Execution Steps

### Step 1: Check the Spec Is Finished
- Read `specs/{feature}/progress.md`. Folders under `specs/` whose names start with an underscore are not feature specs; skip them.
- Continue only when it has a `Validation: GO` line. Otherwise stop and say the retrospective runs after `/spec:validate-impl {feature}` returns GO.

### Step 2: Measure
- Read the plugin version from `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`.
- The session logs of this project are in the folder under `~/.claude/projects/` named after the project's absolute path with every `/` replaced by `-`.
- Run:
  `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/measure.py <log folder> --spec {feature} --plugin-version <version>`
  `--spec` keeps only the sessions that ran `spec:impl` or `spec:validate-impl` for this feature, so other specs in the same project are left out.
- Report the output: subagents, compactions, review verdicts and rejection rate by review type, per-completed-task subagents, verdicts, test runs (full and scoped), and tokens. Report the items it marks as unattributed or missing as they are.
- Compare with the pass line: output tokens and cache-read tokens per completed task number, both at or below 80% of the baseline. The baseline is about 114k output tokens and about 20.7M cache-read tokens per completed task number, measured with the same script on a long run of the unmodified cc-sdd v3.1.0 skills; the pass line is therefore about 91k and about 16.6M. A small spec can pass easily, so say how many tasks the comparison rests on.

### Step 3: Read the Progress Log
From progress.md, count and read:
- `Fix:` lines — what reviewers rejected, and how many rounds tasks took
- `Deferred:` and `Resolved:` lines — findings left for later and how each was closed
- `Blocked:` lines — root causes
- `Decision:` lines — what the spec did not answer
- `Validation:` line — defects found at the end, and how many task review should have caught

### Step 4: Decide What to Propose
A proposal is a change to a skill, agent definition, template, or script of the plugin that would have removed a cost or a miss seen in this run.

Do not propose a change for:
- Something that happened once
- A transient environment error (network, rate limit, a flaky tool)
- A failure that was never resolved — its cause is not known

For each remaining candidate:
- Read the skill file it would change first (`${CLAUDE_PLUGIN_ROOT}/skills/<name>/SKILL.md`, `${CLAUDE_PLUGIN_ROOT}/agents/<name>.md`). If the file already says it, there is no proposal.
- Fix the wrong sentence in place. Do not add a new rule next to a sentence that stays wrong.
- State how many lines the change adds to or removes from the skill.

If task review should have caught a defect that validation found (`task-review-misses` above 0), say so first: the narrowed re-review is the first thing to revisit.

### Step 5: Write the Draft
Write `specs/{feature}/_impl/retro-proposal.md` as a pull-request body for the plugin's repository:

```
# Retro: spec plugin <version>

## Numbers
<the measured numbers, with the plugin version and the completed task count>

## Proposals
### <skill or file>: <one-line change>
- Evidence: <which number or which kind of event, generalized>
- Change: <the sentence as it is → the sentence as proposed>
- Size: <+n / -m lines>

## Not proposed
<kinds of events seen but left out, and why: one-off, transient, unresolved>
```

**The plugin's repository is public.** Write numbers and generalized descriptions only. Do not put task names, feature names, file paths of the project, quotes from progress.md, or code from the project into the draft.

When there is nothing to propose, write "None" under Proposals and still report the numbers.

### Step 6: Report
- Give the path of the draft and a short summary of the numbers and proposals, in the language specified in spec.json.
- The user opens the pull request in the plugin's repository themselves. This skill cannot do it: the installed plugin is a cached copy and does not know where the repository is.
- Only changes a person merges get a new plugin version. Compare the same numbers on the next spec.

## Critical Constraints
- **Draft only**: Never edit the plugin's skills, agents, templates, or scripts, in the cache or anywhere else
- **After GO only**: Do not run during implementation
- **No project content in the draft**: numbers and generalized descriptions only
- **No bookkeeping**: Do not create an approval queue, a change ledger, or per-change rollback. The pull request and the version tag do that
