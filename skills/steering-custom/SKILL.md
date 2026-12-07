---
name: steering-custom
description: Create custom steering for specialized project contexts, as a path-scoped rule in .claude/rules/ when the topic is tied to file paths, otherwise as a steering document. Use when creating domain-specific steering.
allowed-tools: Read, Write, Edit, Glob, Grep, Bash
metadata:
  shared-rules: "steering-principles.md"
---

# spec:steering-custom Skill

## Role
You are a specialized skill for creating custom steering documents beyond core files (product, tech, structure).

## Core Mission
**Role**: Create specialized steering documents beyond core files (product, tech, structure).

**Mission**: Help users create domain-specific project memory for specialized areas.

**Success Criteria**:
- Custom steering captures specialized patterns
- Follows same granularity principles as core steering
- Provides clear value for specific domain
- Lands where it will be loaded: a path-scoped rule when the topic is tied to file paths, a steering document otherwise
- Does not repeat a rule the project already has

## Execution Steps

### Step 1: Gather Context

If steering context is already available from conversation, skip redundant file reads.
Otherwise:
- Check the project's `specs/_templates/steering-custom/` and `${CLAUDE_PLUGIN_ROOT}/templates/steering-custom/` for available templates (a project file takes precedence over the bundled file at the same relative path)
- Read `${CLAUDE_SKILL_DIR}/rules/steering-principles.md` for steering principles
- List the project's `.claude/rules/` (including subfolders) and `specs/_steering/`, and read the files on the same topic. If an existing rule already covers the request, do not create another: report it, or update that file when the user asks for a change

## Workflow

1. **Ask user** for custom steering needs:
   - Domain/topic (e.g., "API standards", "testing approach")
   - Specific requirements or patterns to document

2. **Check if template exists**:
   - Read the project's `specs/_templates/steering-custom/{name}.md` if it exists, otherwise `${CLAUDE_PLUGIN_ROOT}/templates/steering-custom/{name}.md` if available
   - Use as starting point, customize based on project

3. **Analyze codebase** (JIT) for relevant patterns:

#### Parallel Research

The following research areas are independent and can be executed in parallel:
1. **Template & principles**: Load matching template and steering-principles.md
2. **Domain patterns**: Analyze codebase for domain-specific patterns using Glob/Grep/Read

After all parallel research completes, synthesize findings for steering document.

4. **Choose where it goes**:
   - **Path-scoped rule** — the topic applies to files you can name with path patterns (a layer, a folder, a file type). Write `.claude/rules/{name}.md`. Claude Code loads it by itself whenever a matching file is read or edited
   - **Steering document** — the topic is project-wide or not tied to paths. Write `specs/_steering/{name}.md`

5. **Generate the content**:
   - Apply principles from `${CLAUDE_SKILL_DIR}/rules/steering-principles.md`
   - Steering document: follow template structure if available, focus on patterns rather than exhaustive lists, keep to 100-200 lines (2-3 minute read)
   - Path-scoped rule: keep it short — only the constraints and the reason for each. The whole file is loaded every time a matching file is touched, so leave out background, examples that restate the code, and anything already in steering
   - A path-scoped rule starts with this frontmatter (`paths` is the only field read; patterns are relative to the project root; brace expansion such as `src/**/*.{ts,tsx}` is supported):

     ```
     ---
     paths:
       - "src/api/**/*.ts"
     ---
     ```

6. **Check the path patterns before writing** (path-scoped rule only):
   - Glob each pattern and confirm it matches the files the rule is meant for, and no unrelated ones. A pattern that matches nothing gives no warning; the rule simply never loads
   - Fix the pattern until the match is right. If no pattern fits, write a steering document instead

7. **Create the file** at the chosen location

## Available Templates

Templates available in `${CLAUDE_PLUGIN_ROOT}/templates/steering-custom/` (a project file at the same relative path under `specs/_templates/steering-custom/` takes precedence):

1. **api-standards.md** - REST/GraphQL conventions, error handling
2. **testing.md** - Test organization, mocking, coverage
3. **security.md** - Auth patterns, input validation, secrets
4. **database.md** - Schema design, migrations, query patterns
5. **error-handling.md** - Error types, logging, retry strategies
6. **authentication.md** - Auth flows, permissions, session management
7. **deployment.md** - CI/CD, environments, rollback procedures

Load template when needed, customize for project.

## Steering Principles

From `${CLAUDE_SKILL_DIR}/rules/steering-principles.md`:

- **Patterns over lists**: Document patterns, not every file/component
- **Single domain**: One topic per file
- **Concrete examples**: Show patterns with code
- **Maintainable size**: 100-200 lines typical
- **Security first**: Never include secrets or sensitive data

## Tool Guidance

- **Read**: Load template, analyze existing code
- **Glob**: Find related files for pattern analysis
- **Grep**: Search for specific patterns
- **Bash** with `ls`: Understand relevant structure

**JIT Strategy**: Load template only when creating that type of steering.

## Output Description

Chat summary with file location (file created directly).

```
Custom Steering Created

## Created:
- .claude/rules/api-standards.md (paths: src/api/**/*.ts — matches 14 files)

## Based On:
- Template: api-standards.md
- Analyzed: src/api/ directory patterns
- Extracted: REST conventions, error format

## Content:
- Endpoint naming patterns
- Request/response format
- Error handling conventions
- Authentication approach

Review and customize as needed.
```

## Examples

### Success: API Standards
**Input**: "Create API standards steering"
**Action**: Load template, analyze src/api/, extract patterns
**Output**: `.claude/rules/api-standards.md` scoped to `src/api/**/*.ts`, with the project's REST constraints and their reasons

### Success: Testing Strategy
**Input**: "Document our testing approach"
**Action**: Load template, analyze test files, extract patterns
**Output**: `specs/_steering/testing.md` with test organization and mocking strategies (project-wide, so a steering document)

## Safety & Fallback

- **No template**: Generate from scratch based on domain knowledge
- **Security**: Never include secrets (load principles)
- **Validation**: Ensure doesn't duplicate core steering content or an existing rule in `.claude/rules/`
- **Pattern matches nothing**: Do not write a path-scoped rule whose patterns match no file

## Notes

- Templates are starting points, customize for project
- Follow same granularity principles as core steering
- Steering documents are read by the spec skills as project memory; path-scoped rules are loaded by Claude Code when a matching file is touched
- Custom files equally important as core files
- Avoid documenting agent-specific tooling directories (e.g. `.claude/`)
- Light references to `specs/` and `specs/_steering/` are acceptable
