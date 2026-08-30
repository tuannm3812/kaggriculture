# Coding-Agent Collaboration Log — Design

Written 2026-08-31. Status: **approved in conversation; awaiting review of
this written specification**.

## 1. Purpose

Give Tuan, Claude, Codex, and future coding agents one durable place to review
each other's work across many rounds. The log preserves discussion, evidence,
corrections, review requests, decisions in progress, and explicit handoffs
without replacing authoritative project documents.

The design adapts two proven patterns from Tuan's other repositories:

- Active Fire's active log plus phase archives and root-agent entry point; and
- Project 15's strict append-only correction-forward convention and rule that
  external-agent review is evidence to verify, not an instruction to trust.

## 2. Files

### 2.1 Root `AGENTS.md`

Create a concise repository-wide instruction file. Every coding agent must:

1. read the current status block and latest rounds in
   `collaboration/agent-collaboration-log.md` before substantial work;
2. check the authoritative strategy, version log, and relevant specification
   rather than deriving current truth from discussion alone;
3. append a round entry for material implementation, evaluation, review,
   correction, decision request, or handoff;
4. verify another agent's claims before applying them;
5. correct historical statements forward in a new round, never rewrite them;
6. promote settled outcomes into their authoritative document; and
7. leave a next owner and evidence requirement when work remains open.

The file will link to, not duplicate, detailed competition rules and coding
standards.

### 2.2 Active collaboration log

Create `collaboration/agent-collaboration-log.md`. It has two regions:

- a small mutable **Current coordination state** at the top; and
- numbered, append-only **Rounds** below it.

No additional index or tracker is created initially. The existing strategy,
version log, next-steps document, replay analyses, specifications, plans, and
Git history already provide authoritative project state.

## 3. Authority Boundaries

The collaboration log is the authority for open discussion and handoffs only.
It is not the authority for settled technical truth.

| Information | Authoritative location |
|---|---|
| Current strategic doctrine | `docs/3_agent_strategy.md` |
| Agent lineage, evaluation, promotion, rejection | `docs/4_agent_version_log.md` |
| Near-term prioritized work | `docs/6_next_steps.md` |
| Environment mechanics | `docs/2_environment_notes.md` |
| Ladder/replay evidence | `docs/8_ladder_replay_analysis.md`, `docs/10_ladder_revenue_diagnosis.md`, and tracked replay summaries |
| Component design and implementation contract | Relevant file under `docs/superpowers/specs/` or `docs/superpowers/plans/` |
| Open discussion, cross-agent review, handoff | `collaboration/agent-collaboration-log.md` |

If the collaboration log conflicts with an authoritative document, an agent
must flag the conflict. A settled correction updates the authoritative file
and records a forward-pointing log entry; it does not silently rewrite the
older discussion.

## 4. Mutable Current-State Header

The top of the active log contains only coordination data that agents need on
entry:

- current date and active branch;
- current promoted champion;
- active workstream;
- active blockers;
- open review requests;
- next owners; and
- links to recently settled decisions.

Agents update this block when coordination state changes. Claims such as test
counts, ladder results, or kernel status must include an evidence pointer and
date. The header must not become a second strategy or task-tracker document.

## 5. Append-Only Rounds

Round IDs are sequential (`R-001`, `R-002`, ...). One round covers one coherent
review or work cycle. It can contain multiple agent turns over several commits
until it reaches a recorded outcome.

Each participating agent writes under its own heading and name. Agents that
did not participate are omitted; empty boilerplate is not retained.

```markdown
## Round R-NNN — YYYY-MM-DD — Short topic

### Claude

- Work done:
- Evidence:
- Interpretation:
- Questions or review request:

### Codex

- Review performed:
- Accepted:
- Challenged:
- Verification:

### Tuan

- Decision or direction:

### Round outcome

- Decisions:
- Unresolved:
- Next owner:
- Required evidence:
- Authoritative documents updated:
```

This is a schema, not mandatory prose. Entries should use only the fields that
carry information. Exact commands, commit hashes, paths, seeds, sample sizes,
and execution states are preferred over narrative confidence.

## 6. Discussion Rules

1. **Append only below the Rounds heading.** Never edit, reorder, or delete a
   historical round. Correct mistakes in a later entry that cites the earlier
   round.
2. **Named authorship.** Every contribution names the agent or Tuan. Do not
   attribute a conclusion to “the team” when participants disagreed.
3. **Evidence before agreement.** Review findings are claims to check. Record
   accepted, rejected, and unresolved items with the evidence used.
4. **Distinguish fact, inference, and proposal.** A local measurement is not a
   ladder result; one seed is not a population estimate; a next experiment is
   not an approved implementation.
5. **No silent decisions.** A material scope, strategy, evaluation, promotion,
   submission, or external-state decision requires Tuan's direction or an
   already recorded authorization.
6. **Promote settled truth.** When a round resolves, update the authoritative
   document and link it from the outcome. The log alone does not make a
   strategy current.
7. **Explicit handoff.** Open work identifies a next owner, a concrete task,
   and the evidence needed to close it.
8. **Preserve repository safety.** Never record credentials, private raw
   observations, large source blobs, or untracked machine-specific paths.

## 7. Archiving

Keep one active log until either:

- it exceeds approximately 2,500 lines; or
- a major project phase closes and a new phase begins.

Move completed rounds verbatim into
`collaboration/agent-collaboration-log-archive-<phase>.md`. Add an archive table
to the active log. Do not rewrite entries during the move. Round IDs remain
globally unique and sequential across archives.

## 8. Initial Round

`R-001` records the review of Claude's `task_teacher_v21` work on branch
`feat/task-teacher-v21` through commit `a911711` and its preceding commits.
It must record these findings without prematurely changing implementation:

- the day-10 melon planting cutoff hypothesis is refuted by the recorded
  head-to-head mechanism test and the agent was correctly abandoned;
- the inert default-disabled `melon_last_plant_day` parameter does not change
  existing agents, but it is unused surface that needs an explicit retain or
  remove decision;
- implementation comments and test docstrings still state that melon supply
  never clears and cycle-2 melon remains at `$4–11`, contradicting the same
  design's later refutation;
- a single seed can reject this mechanism cheaply but cannot establish sale
  metering as the correct next strategy;
- the 17-row live-episode CSV requires artifact provenance, collection-method,
  deduplication, and reproducibility checks before its summaries are treated as
  authoritative evidence; and
- Claude should answer the review in a later named entry rather than modifying
  the Codex entry or historical v21 record.

Before closing `R-001`, the reviewer must run proportionate tests and inspect
the CSV/schema and relevant commits. Any resulting correction belongs in code
or the authoritative version/strategy documents, with links from the round
outcome.

## 9. Acceptance Criteria

- A root `AGENTS.md` directs every coding agent to the active log and authority
  boundaries.
- The active log contains a concise current-state header and the complete
  `R-001` review with evidence.
- Historical round content is explicitly append-only while the current-state
  header remains maintainable.
- Every open review item has an owner and evidence requirement.
- No project fact becomes authoritative only because it appears in the log.
- Markdown links resolve from their containing files.
- The repository's relevant tests pass after any correction made alongside
  the initial review.

## 10. Out of Scope

- Replacing the strategy, version log, next-steps document, specs, or plans.
- Building a bot, database, issue tracker, or automatic log updater.
- Reconstructing all historical Claude/Codex conversations into the new log.
- Approving melon sale metering, a v22 agent, Kaggle submission, RL training,
  or any other strategy change.
