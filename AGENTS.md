# kaggriculture

Kaggle **Featured** competition ($50,000 prize pool) — a two-player farm-economy
simulation bot. Deadline **2026-09-30 23:59 UTC**.
https://www.kaggle.com/competitions/kaggriculture

This is an agent-iteration project, not a modelling one. There is no train/test
split and no OOF: a candidate agent is judged by **self-play against the current
champion**, and the whole discipline lives in how that comparison is run.

## Standards

Follow the master standard at `~/Documents/GitHub/coding-standards/`.
Project-specific rules and deliberate overrides: @docs/0_coding_standards.md

## Deltas from the master

**Promotion is statistical, not "it looked better."** A candidate replaces the
champion only on a paired evaluation with a confidence interval wholly above
0.50. The screen/promotion split (20 pairs, then 50) and the Hoeffding interval
are the gate — a percentile bootstrap was used once and degenerated to a false
`[1.000, 1.000]` on an all-win sample, which is why the current interval is the
one specified.

**Record non-promotions with their numbers.** `v3`, `v4` and `v6` were all built,
evaluated, and did not promote; `v6` was behaviourally identical to `v5` because
its raised reserve never bound. Those are results. Re-deriving them later is
pure waste, and `docs/4_agent_version_log.md` exists so nobody does.

**Review findings are claims to check.** Three rounds of Codex review each
caught a real bug here before a promotion was legitimate — a hiring-value fix
that never reached the running agent's call, an end-of-day hiring-timing defect,
and a seedless `PLANT` counted as completing. Verify a finding against the code
before acting on it, and log both the ones that held and the ones that did not.

## Evidence locations

- `docs/1_competition_instructions.md` — task, scoring, submission mechanism
- `docs/3_agent_strategy.md` — the approach and its reasoning
- `docs/4_agent_version_log.md` — **every agent version, its evaluation, and
  whether it promoted.** Any claim about agent strength traces to a row here
- `docs/6_next_steps.md` — what is open
- `docs/8_ladder_replay_analysis.md`, `docs/10_ladder_revenue_diagnosis.md` —
  ladder behaviour analysis
- `docs/superpowers/specs/` — design docs and the full Codex↔Claude review history
- `src/kaggriculture_lib/` — shared, tested economy and tasking library

## State

**Read `docs/4_agent_version_log.md` for the current champion — do not trust a
number quoted anywhere else, including here.**

As of 2026-09-05 the working branch is `feat/task-teacher-v21`, while
`README.md`'s Status section still names `task_teacher_v5` as champion and dates
itself 2026-08-06. That README is stale by roughly sixteen agent versions.
Fixing it is worth doing; until then, treat the version log as authoritative and
the README's status paragraph as historical.

## Open risks

- **The README status block is out of date** (see above). Anything read from it
  about current standing is suspect.
- This repo previously diverged badly from its remote — a local clone with no
  configured remote sat 62 commits apart from a GitHub side that was 39 ahead.
  It now has `origin` and a working branch. Check `git status -sb` before
  assuming local and remote agree.
- Packaging must be verified per agent (`scripts/package_agent.py`); a submitted
  bundle that was not regenerated from the current agent is a silent failure.
- Mutable facts — ladder standing, quotas, opponent behaviour — are re-checked
  live, never recalled.
