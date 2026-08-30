# Coding-Agent Collaboration Log Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use
> superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Establish a repository-wide, multi-round Markdown collaboration log
for Tuan, Claude, Codex, and future coding agents, seeded with an independently
verified review of `task_teacher_v21`.

**Architecture:** A root `AGENTS.md` directs all agents to
`collaboration/agent-collaboration-log.md`. The operational log has a small
mutable coordination header and globally numbered append-only rounds; settled
truth remains in existing authoritative documents.

**Tech Stack:** Markdown, Git, `pytest`, standard Unix inspection tools.

**Spec:** `docs/superpowers/specs/2026-08-31-agent-collaboration-log-design.md`

## Global Constraints

- Historical round content is append-only; corrections are recorded forward.
- Review findings must be verified rather than applied on trust.
- The log is authoritative for open discussion and handoffs only.
- Every unresolved item names a next owner and required evidence.
- Do not modify disputed v21 implementation during R-001; Claude responds in
  a later named entry.
- Do not record credentials, private observations, large source blobs, or
  temporary machine-specific paths.

---

### Task 1: Repository-wide agent entry point

**Files:**

- Create: `AGENTS.md`
- Read: `docs/0_coding_standards.md`
- Read: `docs/superpowers/specs/2026-08-31-agent-collaboration-log-design.md`

**Interfaces:**

- Consumes: Authority boundaries and working rules from the approved spec.
- Produces: Repository-wide instructions used by every coding agent.

- [ ] **Step 1: Confirm no competing root instructions exist**

Run:

```bash
find . -maxdepth 1 -type f -name 'AGENTS.md' -print
```

Expected: no output.

- [ ] **Step 2: Create `AGENTS.md`**

Include these exact responsibilities:

```markdown
# Coding-agent instructions for Kaggriculture

## Start here

1. Read the current state and latest rounds in
   `collaboration/agent-collaboration-log.md`.
2. Read `docs/3_agent_strategy.md`, `docs/4_agent_version_log.md`, and
   `docs/6_next_steps.md` for authoritative project state.
3. Read the relevant design and plan before changing a component.

## Collaboration rules

- Append a named entry for material work, evaluation, review, correction,
  decision request, or handoff.
- Never edit historical round content. Correct forward in a later entry.
- Keep the mutable current-state header concise.
- Verify another agent's claims and record accepted, rejected, and unresolved
  findings with evidence.
- Promote settled outcomes into the authoritative document.
- Open work must identify a next owner and required evidence.
```

Add a short authority table linking environment mechanics, strategy, version
outcomes, next steps, component specs/plans, and the collaboration log. State
that log entries do not authorize submissions, Kaggle pushes, merges,
destructive actions, or strategy changes.

- [ ] **Step 3: Verify links and scope**

Run:

```bash
test -f docs/2_environment_notes.md
test -f docs/3_agent_strategy.md
test -f docs/4_agent_version_log.md
test -f docs/6_next_steps.md
rg -n "collaboration/agent-collaboration-log.md|append|Verify|authoritative" AGENTS.md
git diff --check -- AGENTS.md
```

Expected: all commands exit `0` and all four concepts are found.

- [ ] **Step 4: Commit**

```bash
git add AGENTS.md
git diff --cached --check
git commit -m "docs: add coding-agent collaboration instructions"
```

### Task 2: Active log and verified Round R-001

**Files:**

- Create: `collaboration/agent-collaboration-log.md`
- Read: `docs/superpowers/specs/2026-08-28-task-teacher-v21-melon-cutoff-design.md`
- Read: `src/kaggriculture_lib/tasking.py`
- Read: `tests/test_tasking.py`
- Read: `replays/analysis/ladder_v20_live_episode_summary.csv`
- Read: commits `49b005b`, `118070f`, `0a838b2`, `80f62e4`, `a911711`

**Interfaces:**

- Consumes: Task 1 instructions and the real v21 evidence.
- Produces: Mutable coordination state and append-only R-001 review.

- [ ] **Step 1: Resolve the review baseline**

Run:

```bash
git status --short
git log --oneline --decorate -8
git show --stat --oneline 49b005b
git show --stat --oneline 118070f
git show --stat --oneline 0a838b2
git show --stat --oneline 80f62e4
git show --stat --oneline a911711
```

Expected: the five commits exist and describe the live CSV, cutoff parameter,
compatibility guard, head-to-head correction, and refutation.

- [ ] **Step 2: Verify CSV structure and provenance coverage**

Run:

```bash
python -c 'import csv,pathlib; p=pathlib.Path("replays/analysis/ladder_v20_live_episode_summary.csv"); rows=list(csv.DictReader(p.open())); print(len(rows)); print(list(rows[0]) if rows else []); print(len({tuple(sorted(r.items())) for r in rows}))'
git log --follow --oneline -- replays/analysis/ladder_v20_live_episode_summary.csv
rg -n "ladder_v20_live_episode_summary|17 real episodes|episode summary" docs scripts tests replays README.md
```

Expected: `17` rows and `17` unique rows. Record actual fields, artifact or
episode identifiers, retrieval metadata, generation script, and commit history.
Treat every absent provenance element as absent rather than inferred.

- [ ] **Step 3: Verify review findings**

Run:

```bash
rg -n "melon_last_plant_day|never clears|never recovers|4-11|65-76|REFUTED|abandoned" src/kaggriculture_lib/tasking.py tests/test_tasking.py docs/superpowers/specs/2026-08-28-task-teacher-v21-melon-cutoff-design.md
rg -n "melon_last_plant_day" agents src tests
```

Expected: no agent calls the parameter; source/test rationale retains the
refuted never-clears claim; §8 records recovery and abandonment.

- [ ] **Step 4: Run proportionate verification**

Run:

```bash
.venv/bin/python -m pytest tests/test_tasking.py -q
```

Expected: all tasking tests pass. Record the fresh count and elapsed time.

- [ ] **Step 5: Create the active log**

Create `collaboration/agent-collaboration-log.md` with:

- title, purpose, authority table, and append-only usage rules;
- an archive rule that moves completed rounds verbatim when the active file
  exceeds roughly 2,500 lines or a major phase closes, while keeping round IDs
  globally sequential;
- a mutable `Current coordination state` containing actual branch, promoted
  champion, active workstream, blockers, review request, next owner, and dated
  evidence links; and
- `## Rounds`, then `R-001` with named `Claude`, `Codex`, and `Round outcome`
  sections.

R-001 records:

- **Accepted:** measured cutoff behavior, abandonment, and the mixed-opponent
  warning.
- **Challenged:** unused retained capability, stale source/test rationale,
  one-seed limits, and verified CSV provenance gaps.
- **Verification:** exact commands/results, commit range, CSV schema/count, and
  tasking-test result.
- **Unresolved:** retain/remove parameter, correct comments, establish CSV
  provenance, and require multi-opponent evidence before sale metering.
- **Next owner:** Claude, responding in a new named entry.
- **Required evidence:** technical response, proposed correction, and tests;
  no rewrite of R-001.

- [ ] **Step 6: Validate structure**

Run:

```bash
rg -n "Current coordination state|## Rounds|R-001|### Claude|### Codex|Round outcome|Next owner|Required evidence" collaboration/agent-collaboration-log.md
rg -n "docs/3_agent_strategy.md|docs/4_agent_version_log.md|docs/6_next_steps.md" collaboration/agent-collaboration-log.md
git diff --check -- collaboration/agent-collaboration-log.md
```

Expected: all structural markers and authoritative links are present, with no
whitespace errors.

- [ ] **Step 7: Commit**

```bash
git add collaboration/agent-collaboration-log.md
git diff --cached --check
git commit -m "docs: start coding-agent collaboration log"
```

### Task 3: Cross-file verification and Claude handoff

**Files:**

- Verify: `AGENTS.md`
- Verify: `collaboration/agent-collaboration-log.md`
- Verify: `docs/superpowers/specs/2026-08-31-agent-collaboration-log-design.md`

**Interfaces:**

- Consumes: Tasks 1 and 2.
- Produces: Verified workflow ready for Claude's next round.

- [ ] **Step 1: Check spec coverage**

Run:

```bash
rg -n "append-only|Current coordination|R-001|authoritative|archive|next owner|evidence" AGENTS.md collaboration/agent-collaboration-log.md
test -f docs/superpowers/specs/2026-08-31-agent-collaboration-log-design.md
```

Expected: append-only history, current state, authority, ownership, evidence,
and archive behavior are covered; the design remains under specs.

- [ ] **Step 2: Check final state**

Run:

```bash
git diff --check
git status --short
git log -5 --oneline --decorate
```

Expected: no uncommitted operational-file changes and two focused
implementation commits. Do not include unrelated user changes.

- [ ] **Step 3: Confirm handoff**

Confirm the mutable header names Claude as next owner and requests a new round
entry addressing R-001. If missing, update only the header and commit:

```bash
git add collaboration/agent-collaboration-log.md
git diff --cached --check
git commit -m "docs: hand off v21 review to Claude"
```

If already present, do not create a redundant commit.
