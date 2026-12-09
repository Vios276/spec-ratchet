---
name: retro
description: Retrospective after a feature reached GO. Measures the run and drafts proposed changes to the spec plugin as a pull-request body.
disable-model-invocation: true
argument-hint: <feature-name>
---

# spec:retro

Look back at one finished feature and draft the changes to this plugin that the run justifies. You write a draft only; a person decides what to merge.

## 1. Only after GO

Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gate.py" status <feature>`. Continue only if it prints `GO`; otherwise the retrospective waits until `/spec:verify` returns GO.

## 2. Numbers

- Plugin version: `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json`.
- Session metrics: the project's session logs are in the folder under `~/.claude/projects/` named after the project's absolute path with every `/` replaced by `-`. Run
  `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/measure.py" <log folder> --spec <feature> --plugin-version <version>`
  and report what it prints, including what it marks as unattributed or missing.
- Gate records in `specs/<feature>/_gate/`: how many `check` runs and how many ended in HOLD (`runs.jsonl`), review rounds and their verdicts (`verdicts.jsonl`), findings opened and how each was closed (`findings.jsonl`).
- If the user has the numbers of an earlier run, compare with them, and say how large each run was (requirements, changed files), since a small feature passes any comparison easily.

## 3. Proposals

A proposal changes a skill, the reviewer definition, a hook or a script of this plugin to remove a cost or a miss seen in this run. Leave out what happened once, transient errors (network, rate limits, a flaky tool), and failures whose cause was never found.

For each candidate, read the file it would change first; if the file already says it, there is no proposal. Fix the sentence that is wrong rather than adding a rule beside it, and give the size of the change in lines.

## 4. Draft

Write `specs/<feature>/_gate/retro-proposal.md` as a pull-request body:

```
# Retro: spec plugin <version>

## Numbers
<the numbers, with the plugin version and the size of the run>

## Proposals
### <file>: <one-line change>
- Evidence: <which number or which kind of event, described generally>
- Change: <the sentence as it is → as proposed>
- Size: <+n / -m lines>

## Not proposed
<kinds of events left out, and why>
```

The plugin's repository is public. The draft holds numbers and general descriptions only: no feature names, requirement text, project paths, quotes from the project, or code. "None" under Proposals is a valid result.

Do not edit the plugin's files, here or in the plugin cache. Give the user the draft's path and a short summary; they open the pull request themselves.
