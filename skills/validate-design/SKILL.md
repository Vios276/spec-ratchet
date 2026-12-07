---
name: validate-design
description: Interactive technical design quality review and validation. Settles the design's open decisions with the user and clears a design hold. Use when reviewing design before implementation or when a design is on hold.
allowed-tools: Read, Edit, Bash, Grep, Glob, AskUserQuestion
argument-hint: <feature-name>
metadata:
  shared-rules: "design-review.md"
---

# spec:validate-design Skill

## Role
You are a specialized skill for conducting interactive quality review of technical design to ensure readiness for implementation.

## Core Mission
- **Mission**: Conduct interactive quality review of technical design to ensure readiness for implementation
- **Success Criteria**:
  - Critical issues identified (maximum 3 most important concerns)
  - Balanced assessment with strengths recognized
  - Clear GO/NO-GO decision with rationale
  - Actionable feedback for improvements if needed
  - Every `Needs human` decision settled by the user and recorded in the design
  - The saved design's length checked against the 1000-line limit

## Execution Steps

### Step 1: Gather Context

Reuse steering/spec context already available from conversation; load missing context below.
Select skills for the current task even when steering/spec context is already available:
- Read `specs/{feature}/spec.json` for language and metadata
- Read `specs/{feature}/requirements.md` for requirements
- Read `specs/{feature}/design.md` for design document
- Core steering context: `product.md`, `tech.md`, `structure.md`
- Additional steering files only when directly relevant to architecture boundaries, integrations, runtime prerequisites, domain rules, security/performance constraints, or team conventions that affect implementation readiness
- Use explicitly requested skills and task-relevant local skills/playbooks, including design, accessibility, and UX. Select by description and read only needed guidance, even for small tasks; preserve required checks and project rules.

#### Parallel Research

The following research areas are independent and can be executed in parallel:
1. **Context & rules loading**: Spec documents, core steering, task-relevant extra steering, relevant local agent skills/playbooks, and `${CLAUDE_SKILL_DIR}/rules/design-review.md` for review criteria
2. **Codebase pattern survey**: Gather existing architecture patterns, naming conventions, and component structure from the codebase to use as reference during review

After all parallel research completes, synthesize findings for review.

### Step 2: Execute Design Review
- Reference conversation history: leverage prior requirements discussion and user's stated design intent
- Follow design-review.md process: Analysis → Critical Issues → Strengths → GO/NO-GO
- Limit to 3 most important concerns
- Engage interactively with user — ask clarifying questions, propose alternatives
- Use language specified in spec.json for output

### Step 3: Settle Open Decisions and Check Length
- Read the design's Decisions for Humans section and `approvals.design.hold` in spec.json
- For each `Needs human` item, show the recommendation and its reason and ask the user to decide. Do not decide for them
- Record each decision in that section of `design.md` (the decision, that the user made it, and `Needs human` no longer set), and adjust the parts of the design the decision changes
- Count the saved file with `wc -l specs/{feature}/design.md`. Over 1000 lines cannot be fixed here: propose how to split the feature into smaller specs and point to `/spec:design {feature}` after the split
- Set `approvals.design.hold` in spec.json to the reasons that stand now, whatever it held before: `"over 1000 lines: <n>"` when the file is over the limit, and `"needs human: <decision>"` for each decision the user has not settled; `[]` when there are none. Do not set `approvals.design.approved`; approval stays with the normal flow (`/spec:tasks`)

### Step 4: Decision and Next Steps
- A design that is still on hold is NO-GO, whatever the review found
- Clear GO/NO-GO decision with rationale
- Provide specific actionable next steps (see Next Phase below)

## Important Constraints
- **Quality assurance, not perfection seeking**: Accept acceptable risk
- **Critical focus only**: Maximum 3 issues, only those significantly impacting success
- **Conversation-aware**: Leverage discussion history for requirements context and user intent
- **Interactive approach**: Engage in dialogue, ask clarifying questions, propose alternatives
- **Balanced assessment**: Recognize both strengths and weaknesses
- **Actionable feedback**: All suggestions must be implementable
- **Context Discipline**: Start with core steering and expand only with review-relevant steering or local skills/playbooks selected above

## Tool Guidance
- **Read first**: Load spec, core steering, relevant local playbooks/agent skills, and rules before review
- **Grep if needed**: Search codebase for pattern validation or integration checks
- **Interactive**: Engage with user throughout the review process

## Output Description
Provide output in the language specified in spec.json with:

1. **Review Summary**: Brief overview (2-3 sentences) of design quality and readiness
2. **Critical Issues**: Maximum 3, following design-review.md format
3. **Design Strengths**: 1-2 positive aspects
4. **Decisions and Hold**: Decisions the user settled, the line count, and any hold reasons that remain
5. **Final Assessment**: GO/NO-GO decision with rationale and next steps

**Format Requirements**:
- Use Markdown headings for clarity
- Follow design-review.md output format
- Keep summary concise

## Safety & Fallback

### Error Scenarios
- **Missing Design**: If design.md doesn't exist, stop with message: "Run `/spec:design {feature}` first to generate design document"
- **Design Not Generated**: If design phase not marked as generated in spec.json, warn but proceed with review
- **Empty Steering Directory**: Warn user that project context is missing and may affect review quality
- **Language Undefined**: Default to English (`en`) if spec.json doesn't specify language

### Next Phase: Task Generation

**If Design Passes Validation (GO Decision)**:
- Apply any suggested improvements if agreed
- Run `/spec:tasks {feature}` to generate implementation tasks
- Or `/spec:tasks {feature} -y` to auto-approve and proceed directly

**If Design Needs Revision (NO-GO Decision)**:
- Address critical issues identified in review
- Re-run `/spec:design {feature}` with improvements
- Re-validate with `/spec:validate-design {feature}`

**Note**: Design validation is recommended but optional. Quality review helps catch issues early.
