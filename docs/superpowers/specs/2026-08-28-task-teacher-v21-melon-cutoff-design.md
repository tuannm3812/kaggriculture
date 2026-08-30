# Task Teacher v21 — Melon Planting Cutoff — Design

Written 2026-08-28. Status: **REFUTED and abandoned 2026-08-29 — do not
implement.** The agent was never completed or evaluated; the hypothesis was
disproved by direct measurement first. See §8 for the refutation and what
it establishes. Everything before §8 is retained as the record of what was
believed and why, not as current guidance.

Inherits every project and teacher constraint from the authoritative
competition and teacher specs, and everything in `task_teacher_v20`
unchanged except the one variable below.

## 1. Goal

Stop growing melon that the market will never pay for. One variable: a
cutoff day after which melon is no longer planted.

## 2. Measured Motivation

> **Figures below are superseded by §9.** One of these 17 episodes was the
> submission's self-play validation game, wrongly counted as a real
> opponent. Corrected values: ours **$60.4**/unit, opponents **96.1**/ep at
> **$95.2**/unit. The error flattered us; no conclusion here depends on it.

From 17 ladder episodes of the live `task_teacher_v20` submission
(`55838476`), replays under `replays/ladder/v20_live/`:

| | melons/ep | $/ep | $/unit | median sale day |
| --- | ---: | ---: | ---: | ---: |
| **us** | 192.9 | $10,998 | **$57.0** | 26 |
| **opponents** | 102.0 | $8,642 | **$84.7** | 21 |

We sell 1.9x their volume for 1.3x their revenue, at 67% of their unit
price. Broken down by day (8-episode sample, 1,543 units):

| day | units | **$/unit** | market excess inventory at sale |
| ---: | ---: | ---: | --- |
| 13 | 800 | $81.1 | +86 .. +158 |
| 14 | 192 | $42.5 | +109 .. +157 |
| **26** | **398** | **$10.8** | +145 .. +157 |
| 27 | 63 | $4.0 | +157 |
| 28 | 60 | $4.0 | +157 |
| 29 | 30 | $3.4 | +157 .. +158 |

**36% of our melon volume (~69 units/episode) sells for ~$7/unit.** Those
melons consumed tiles, $80-per-tile seed money, daily watering actions,
harvest actions and shed space, and returned about $483/episode.

The market never recovers: excess inventory sits at +157 from day 14 to
day 29. Melon is the only product **no town shop demands** — its sole
drain is the town centre at roughly 1 unit/day — so unlike wheat or
strawberry, supply dumped into it is gone for the rest of the season.
Absorption is a whole-game *stock* of ~113 units at >=50% of base
(`above_func=sq`, `above_target=3.60`), shared with the opponent, not a
rate that refills.

## 3. Root Cause: a second planting cycle that cannot pay

Measured planting behaviour (same 8 episodes):

- **51 melon plantings per episode**, at a **peak of 25 concurrent tiles**
  (exactly one quadrant, in every sampled episode).
- That is two cycles. Melon's `max_yield_day` is 12, so:
  - **Cycle 1** — planted ~day 0-2, harvested ~day 12, sold day 13-14 at
    **$81 / $42.5**. This cycle works.
  - **Cycle 2** — planted ~day 13-14, harvested ~day 25, sold day 26-29 at
    **$4-11**. This cycle is the waste.

Cycle 1 alone produces ~150 units (25 tiles x 6), of which ~124 sold and
~26 were lost to shed overflow. That single cycle already saturates
melon's whole-game absorption. **Cycle 2 is planted into a market that our
own cycle-1 sale has already crashed.**

The existing season-horizon gate does not prevent this:
`economy.can_mature_in_time("MELON", day, 29)` permits planting through
day 17, because it only asks whether the crop can *mature*, never whether
it can be *sold for anything*.

## 4. The Change

One new keyword parameter on `generate_tasks`:

```python
    melon_last_plant_day: int | None = None,
```

When set, melon is excluded from the candidate crops for any planting
decision on a day after it.

**The change is a single call site.** Melon can only ever be chosen at
`src/kaggriculture_lib/tasking.py:330`, the sole `_best_feasible_crop`
call — the feed-wheat, strawberry and cash-crop-wheat branches name their
crop literally, and line 348 merely *counts* a melon already chosen. So
filtering that one call's candidate tuple is both necessary and
sufficient:

```python
                    melon_ok = (
                        melon_last_plant_day is None
                        or day <= melon_last_plant_day
                    )
                    ranking_crops = (
                        candidate_crops
                        if melon_ok
                        else tuple(c for c in candidate_crops if c != "MELON")
                    )
                    best = _best_feasible_crop(day, last_day, market_prices, ranking_crops)
```

Nothing else changes. `None` disables the rule entirely, leaving task
output byte-identical for every agent that does not pass it.

### 4.1 Backwards compatibility is mandatory

`melon_last_plant_day` defaults to `None`. Every frozen agent
(`task_teacher_v2` … `v20`) must produce byte-identical task output, and a
regression test asserts it.

This is not routine caution. On 2026-08-28, correcting
`economy.FARM_HAND_COST_MULT` silently changed frozen `task_teacher_v8`'s
evaluated behaviour, because that agent derived a constant from the shared
library. Agent versions are immutable as *files* but read shared code, so a
behavioural change here rewrites their recorded evaluations retroactively.

### 4.2 Cutoff value: day 10

`MELON_LAST_PLANT_DAY = 10` in `agents/task_teacher_v21/main.py`.

Cycle 1 is planted by day 2, so a day-10 cutoff leaves the profitable
cycle completely untouched while eliminating the cycle-2 plantings that
begin around day 13.

Day 10 also lines up with an existing rule rather than fighting it: the
strawberry allocation in `generate_tasks` already activates at
`day >= 10`. Tiles freed by the melon cutoff therefore become eligible for
strawberry in the same turn the cutoff starts biting — the reallocation
path already exists and needs no new code.

This is the design's one tunable knob.

### 4.3 Freed capacity is reallocated by existing logic, deliberately

Roughly 25 tiles per season stop growing melon. They are **not** assigned
to a hardcoded replacement. They fall through to the existing allocation
order — strawberry (already gated at `day >= 10`, capped at 12), then
`_best_feasible_crop`'s ROI ranking.

This is the explicit lesson of `task_teacher_v19`, which lost **0 of 20
paired games** by forcing freed tiles into wheat on the strength of a
revenue comparison that ignored the tile's opportunity cost. Here the
change is subtractive: stop doing something measured to be worthless, and
let the ranking that already exists decide what replaces it.

The measured headroom is real — opponents earn $6,999/ep from carrot
against our $661, and carrot absorbs ~230 units at >=50% of base — but
this design makes **no** commitment to capturing it, and asserts nothing
about which crop fills the gap. That is for the evaluation to reveal.

## 5. Out of Scope

- **Melon sale metering.** The day-13 dump of 100 units in a single turn
  is real, but the data shows melon does not recover between sales
  (~1 unit/day drain), so spreading that sale gains little. Production
  volume is the binding constraint, not sale scheduling.
- **Shed overflow.** ~26 melons/ep are discarded when the shed caps at 100.
  This design reduces it as a side effect; it does not address the cap.
- **Terminal liquidation.** Still correct for whatever remains — $4 beats
  $0 for stock already grown. The fix is to not grow it.
- **Wheat ($0/ep vs opponents' $6,766) and wool ($2,329 vs $6,419).**
  Separate variables, and wheat specifically failed as `task_teacher_v19`.

## 5.1 Correction (2026-08-29): `starter` cannot test this hypothesis

The first implementation's full-episode test compared v21 and v20 **each
playing `starter`**, and reported:

```
v21 planted=25 units=124 $/u=200.2 reward=42519.0
v20 planted=52 units=196 $/u=203.8 reward=56495.0
```

Plantings halved as designed, but `$/unit` did not improve and reward fell
25%. That looks like a decisive refutation. It is not, because
**`starter` sells 18 carrots and zero melon in an entire episode**
(measured directly). Against it, final melon market excess reaches only
+56 with the price at **$219** — versus **+157 at $4-11** on the real
ladder.

Melon's glut is created by *both* players. Against an opponent that never
sells melon, melon holds ~$200/unit and is trivially the best crop
available, so capping it must look harmful. The test was answering a
different question from the one this design asks.

**The consequence reaches past this version.** The 100-episode acceptance
gate every version runs uses `starter` as its opponent, so **every local
measurement of melon economics this project has made was taken in a market
no one else sells into.** That plausibly contributes to why melon-heavy
strategies — `task_teacher_v14`'s base-price ROI ranking especially — have
consistently looked strong locally while the ladder tells a different
story. Acceptance-gate melon figures should be read as an upper bound, not
an estimate.

**Consequently** the full-episode test is retargeted to run v21 **against
v20 head-to-head**, comparing each side's realised melon `$/unit` within
that one shared market. Both dump into the same inventory, so the
comparison is like-for-like and directly tests the hypothesis: does melon
discipline earn a better price than the dumper it is playing against? The
paired Hoeffding screen in §7 (also against v20) remains the deciding
evidence.

## 6. Acceptance Tests

New, alongside every existing test, which must keep passing unmodified:

- Melon is planted on a day at or before the cutoff.
- Melon is **not** planted on a day after the cutoff; a non-melon crop is
  chosen for that tile instead.
- **`melon_last_plant_day=None` (the default) produces task output
  identical to current behaviour** — the frozen-agent guard from §4.1.
- The cutoff does not affect any non-melon crop's eligibility.
- The cutoff does not interfere with harvesting, watering, or clearing
  existing melon tiles planted before it.
- Full-episode regression, **v21 against v20 head-to-head** (see §5.1 — a
  run against `starter` cannot test this, since `starter` sells no melon):
  v21 plants materially fewer melons, and realises a higher melon $/unit
  than v20 within that same shared market.

## 7. Evaluation

The protocol every version goes through, under the corrected `1.32.4`
simulator and ladder-match configuration:

1. 100-episode acceptance gate (both seats; validity; determinism;
   action-kind coverage; inference latency). **Record melon plantings,
   melon units sold, melon $/unit, and total reward per episode** — the
   first three are how we tell whether the cutoff did what it claims.
2. Paired Hoeffding-CI screen: 20 pairs vs. **`task_teacher_v20`**, the
   current champion.
3. If the screen is positive or straddles 0.50, escalate to the 50-pair
   promotion gate; promotion requires the CI wholly above 0.50.
4. Regression screens vs. `task_teacher_v17` and `starter`.

**Stop rule, stated explicitly because this project has a documented
history of promotion claims outrunning evidence:** if the 20-pair CI falls
wholly below 0.50, stop and record the screen as the outcome. Do not
escalate, do not re-run on a different seed, do not average across seeds.

**Anticipated failure mode.** If v21 loses, the most likely cause is that
the freed tiles are worth less than the melon they replaced — the mirror
of `task_teacher_v19`. The acceptance telemetry distinguishes the cases: if
melon $/unit rises sharply but total reward falls, the cutoff worked and
the reallocation did not, and the next step is the cutoff day rather than
abandoning the idea.

## 8. Refutation (2026-08-29): the cutoff loses, and the premise was wrong

**Outcome: abandoned before completion.** The shared-library parameter
(§4) was built and is retained; the `task_teacher_v21` agent was not
committed, and no acceptance gate or promotion screen was run. The
hypothesis failed a cheaper test first.

### 8.1 The measurement

Head-to-head, `task_teacher_v21` (player 0) versus `task_teacher_v20`
(player 1), one shared melon market, seed 150000:

```
v21 planted=25 units=124 $/u=7.0  reward=30358.0
v20 planted=51 units=190 $/u=27.8 reward=36678.0
```

The cutoff fired exactly as designed — plantings halved — and v21 came out
**worse on both realised melon price and total reward**.

### 8.2 Why

Both agents' cycle-1 melon matures simultaneously and each dumps ~124
units into the same market on days 13-14. That crashes the price to ~$7
**for both players**. The day-10 planting cutoff does nothing about this,
because cycle 1 is planted by day 2.

v20 then sells 66 cycle-2 units at **$65-76** on days 26 and 28 — into a
market **v21 vacated by not planting cycle 2**. Unilateral supply
restraint is a public good: v21 pays the cost and v20 collects the
benefit.

### 8.3 What this establishes, beyond this version

**§2's claim that melon "never recovers" was wrong.** It was inferred from
ladder replays where excess inventory sat at +157 from day 14 to day 29 —
but that plateau was sustained by *opponents continuing to dump*, not by
an inability to drain. When the other player stops selling, day-26 melon
fetches $65-76 rather than the $4-11 the ladder showed. An
opponent-dependent observation was mistaken for a property of the market.

**§5 scoped out the wrong thing.** Sale metering was dismissed there on
the grounds that melon does not recover between sales, so spreading a sale
gains little. The head-to-head data says the opposite: the **day-13
single-turn dump of 100+ units** is what destroys the price, for both
players, and it is precisely what a planting cutoff cannot touch. Because
melon's curve is `sq`-shaped, price is steep near the crash point, so even
modest supply changes there move realised revenue a lot.

**Cycle-2 melon is not inherently worthless.** Its ladder value of ~$7/unit
is a function of who else is selling. Cutting it forfeits real revenue in
every game where the opponent does not saturate the market, and gains
almost nothing in the games where they do.

### 8.4 Retained and discarded

- **Retained:** `generate_tasks`'s `melon_last_plant_day` parameter and its
  tests (commits `118070f`, `0a838b2`). It defaults to `None`, is inert for
  every agent, and is a correct, tested capability — future work may want a
  planting cutoff for a different reason. Nothing depends on it today.
- **Discarded:** `agents/task_teacher_v21/`, never committed.
- **Next:** melon sale metering — capping per-turn `SELL MELON` volume so
  the day-13 dump walks the price down gradually instead of all at once.
  That is the lever this refutation points at, and it needs its own design.

### 8.5 Process note

Two successive local tests gave opposite-signed errors on the same
question, and neither matched the ladder:

| test opponent | melon $/unit seen | why it misleads |
| --- | ---: | --- |
| `starter` | ~$200 | sells zero melon, so no glut ever forms |
| `task_teacher_v20` | $7 vs $27.8 | exploits the market v21 vacates |
| real ladder | $57 | many opponents, all dumping |

**No single local opponent reproduces the ladder's melon economics.** Any
future melon change should be judged against a *mix* of opponents, or
directly against ladder replays, and never on an acceptance gate that uses
`starter` alone.

## 9. Evidence correction (2026-08-29): §2's figures included a self-play episode

Prompted by Codex's `R-001` review, which asked for provenance,
deduplication and reproducibility checks on the 17-row live-episode CSV
before its summaries are treated as authoritative.

**Defect found.** The script that produced §2's table selected episodes by
team name alone. One of the 17 episodes was
`EPISODE_TYPE_VALIDATION` — the submission playing **itself**. In that
episode our team occupies both seats, so seat 1 was counted as "the
opponent". Episode ids are unique and there are no duplicates; the flaw was
mixing episode *types*, not double-counting.

**Corrected figures** (16 real public episodes, self-play excluded):

| | melons/ep | $/unit |
| --- | ---: | ---: |
| us — as published in §2 | 192.9 | $57.0 |
| **us — corrected** | 192.9 | **$60.4** |
| opponents — as published in §2 | 102.0 | $84.7 |
| **opponents — corrected** | **96.1** | **$95.2** |

**Direction of the error.** It flattered us. Opponents realise **58%** more
per melon than we do, not the 49% §2 reported. No conclusion in this
document depends on the difference, and §8's refutation is unaffected — it
rests on a head-to-head mechanism test, not on these figures.

**Reproducibility limit, stated plainly.** `replays/analysis/
ladder_v20_live_episode_summary.csv` carries no melon or sales columns, and
the raw replays under `replays/ladder/` are git-ignored (~1.2 GB). **The
$/unit figures above cannot be re-derived from committed artifacts.** They
came from `scripts/analyze_ladder_submission.py --submission-id 55838476
--label v20_live` followed by ad-hoc analysis of the downloaded replays.
Anyone re-checking them must re-download. Treat them as a recorded
measurement with a named collection method, not as an independently
verifiable artifact.

**Carried forward:** any future ladder analysis must exclude
`EPISODE_TYPE_VALIDATION` rows explicitly. A submission's self-play
validation episode looks like a normal two-seat game and will silently
enter any team-name-based filter.
