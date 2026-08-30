"""Tests for src/kaggriculture_lib/tasking.py's core data model.

Per the approved design in docs/superpowers/specs/2026-08-01-kaggriculture-
competition-plan-design.md ("task_teacher_v1: final design"). TDD: this
file is written before tasking.py exists.
"""

import pytest

from kaggriculture_lib import economy
from kaggriculture_lib.tasking import (
    AVERAGE_VALUE_PER_RECOVERED_ACTION,
    END_OF_DAY_RESERVE,
    TRAVEL_ALLOWANCE,
    MarketIntent,
    PriorityTier,
    ReservationLedger,
    ResourceNeed,
    Task,
    TaskId,
    TaskKind,
    TeacherState,
    estimate_hire_value,
    generate_tasks,
    joint_assign,
    project_daily_load,
    rank_tasks,
    reset_hand_assignments_on_day_change,
    route_toward,
    should_buy_land,
    should_hire,
)

BOARD_SIZE = 10
CANDIDATE_CROPS = ("WHEAT", "CARROT", "MELON")
BASE_PRICES = {"WHEAT": 25, "CARROT": 35, "MELON": 250, "FERTILIZER": 100}


def make_tiles(overrides: dict[tuple[int, int], object] | None = None) -> list[list]:
    tiles = [[None] * BOARD_SIZE for _ in range(BOARD_SIZE)]
    for (x, y), value in (overrides or {}).items():
        tiles[y][x] = value
    return tiles


def make_plant_tile(crop: str, planted_day: int, watered_today: bool) -> dict:
    return {
        "kind": "PLANT",
        "crop": crop,
        "planted_day": planted_day,
        "watered_today": watered_today,
        "consecutive_unwatered": 0,
        "yield_units": 1,
        "max_lifespan_step": -1,
        "fertilized_until_day": -1,
    }


def make_ongoing_plant_tile(crop: str, planted_day: int, watered_today: bool, yield_units: int) -> dict:
    return {
        "kind": "PLANT",
        "crop": crop,
        "planted_day": planted_day,
        "watered_today": watered_today,
        "consecutive_unwatered": 0,
        "yield_units": yield_units,
        "max_lifespan_step": -1,
        "fertilized_until_day": -1,
    }


def make_goose_tile(placed_day, fed_today, cared_today, yield_units, consecutive_unfed=0):
    return {
        "kind": "COOP",
        "animal": "GOOSE",
        "placed_day": placed_day,
        "yield_units": yield_units,
        "consecutive_unfed": consecutive_unfed,
        "fed_today": fed_today,
        "cared_today": cared_today,
        "fertilizer_available": False,
        "pending_care_bonus": 0,
    }


def test_priority_tier_orders_emergency_before_economic():
    assert PriorityTier.EMERGENCY < PriorityTier.ECONOMIC
    assert PriorityTier.DECAYING_YIELD < PriorityTier.DAILY_CARE
    assert PriorityTier.OPTIONAL > PriorityTier.ECONOMIC


def test_task_kind_includes_v4_animal_and_pickup_kinds():
    for name in ("BUILD_COOP", "PLACE", "FEED", "CARE", "PICKUP"):
        assert hasattr(TaskKind, name)
        assert TaskKind[name].value == name


def test_task_kind_includes_build_pasture():
    assert TaskKind.BUILD_PASTURE.value == "BUILD_PASTURE"


def test_task_id_is_hashable_and_orderable():
    a = TaskId(kind=TaskKind.PLANT, x=1, y=2, item="WHEAT")
    b = TaskId(kind=TaskKind.PLANT, x=1, y=2, item="WHEAT")
    c = TaskId(kind=TaskKind.WATER, x=1, y=2, item=None)
    assert a == b
    assert hash(a) == hash(b)
    assert {a, c} == {a, c}  # usable in a set
    assert sorted([c, a]) == [a, c]  # PLANT < WATER alphabetically by enum value


def test_task_id_default_item_is_none():
    tid = TaskId(kind=TaskKind.WATER, x=0, y=0)
    assert tid.item is None


def test_resource_need_fields():
    need = ResourceNeed(item="WHEAT", quantity=1, source="SEED")
    assert need.item == "WHEAT"
    assert need.quantity == 1
    assert need.source == "SEED"


def test_task_construction_with_defaults():
    task = Task(
        task_id=TaskId(kind=TaskKind.PLANT, x=2, y=3, item="CARROT"),
        target=(2, 3),
        priority_tier=PriorityTier.ECONOMIC,
        deadline_step=480,
        expected_value=42.0,
        action_cost=1,
    )
    assert task.resource_needs == ()
    assert task.target == (2, 3)
    assert task.deadline_step == 480


def test_task_can_carry_resource_needs():
    need = ResourceNeed(item="CARROT", quantity=1, source="SEED")
    task = Task(
        task_id=TaskId(kind=TaskKind.PLANT, x=2, y=3, item="CARROT"),
        target=(2, 3),
        priority_tier=PriorityTier.ECONOMIC,
        deadline_step=480,
        expected_value=42.0,
        action_cost=1,
        resource_needs=(need,),
    )
    assert task.resource_needs == (need,)


def test_reservation_ledger_starts_empty():
    ledger = ReservationLedger(task_by_tile={}, resources={}, budget=0.0)
    assert ledger.task_by_tile == {}
    assert ledger.resources == {}


def test_teacher_state_starts_with_no_assignments():
    state = TeacherState()
    assert state.assignments == {}
    assert state.previous_step == -1


def test_teacher_state_reset_clears_assignments():
    state = TeacherState()
    state.assignments[0] = TaskId(kind=TaskKind.HARVEST, x=1, y=1)
    state.previous_step = 50
    state.reset()
    assert state.assignments == {}
    assert state.previous_step == -1


# --- ongoing-crop scoring (task_teacher_v3) -------------------------------


def test_score_ongoing_crop_counts_only_reachable_ticks():
    # TOMATO ticks at day-offsets [8, 9, 10, 11] since planting. Planted at
    # current_day=0 with last_day=29: all 4 offsets fit (max is 11).
    # Planted at current_day=19: 19+8=27, 19+9=28, 19+10=29 all fit, but
    # 19+11=30 doesn't -- only 3 of 4 ticks reachable, so the same seed
    # cost is spread over less revenue and a shorter committed lifespan.
    from kaggriculture_lib.tasking import _score_ongoing_crop

    price = 60.0
    score_full = _score_ongoing_crop("TOMATO", price, current_day=0, last_day=29)
    score_partial = _score_ongoing_crop("TOMATO", price, current_day=19, last_day=29)
    assert score_full > 0
    assert score_partial > 0
    full_reachable = sum(1 for o in economy.ongoing_crop_production_days("TOMATO") if o <= 29)
    partial_reachable = sum(1 for o in economy.ongoing_crop_production_days("TOMATO") if 19 + o <= 29)
    assert full_reachable == 4
    assert partial_reachable == 3


def test_score_ongoing_crop_matches_manual_calculation():
    from kaggriculture_lib.tasking import _score_ongoing_crop

    # TOMATO planted day=0, last_day=29: all offsets [8,9,10,11] reachable.
    # Lifespan is days from planting through the last reachable tick
    # (reachable[-1] + 1), mirroring one-time crops' max_yield_day + 1 —
    # see design doc §8.
    price = 60.0
    score = _score_ongoing_crop("TOMATO", price, current_day=0, last_day=29)
    reachable_offsets = economy.ongoing_crop_production_days("TOMATO")  # [8, 9, 10, 11]
    revenue = len(reachable_offsets) * price
    cost = economy.CROPS["TOMATO"]["seed"]
    lifespan_days = reachable_offsets[-1] + 1  # 11 + 1 = 12
    expected = (revenue - cost) / lifespan_days
    assert score == pytest.approx(expected)
    assert score == pytest.approx(15.833333333333334)


def test_best_feasible_crop_picks_ongoing_crop_when_it_scores_higher():
    from kaggriculture_lib.tasking import _best_feasible_crop

    # At base prices with a full season ahead, STRAWBERRY's corrected
    # day-aware score (~22.35) beats WHEAT (18.0) and CARROT (21.25).
    # TOMATO's corrected score (~15.83) does not — so STRAWBERRY is the
    # ongoing crop that still wins this comparison after the §8 fix.
    prices = {"WHEAT": 25, "CARROT": 35, "STRAWBERRY": 120}
    crop = _best_feasible_crop(
        day=0, last_day=29, market_prices=prices, candidate_crops=("WHEAT", "CARROT", "STRAWBERRY")
    )
    assert crop == "STRAWBERRY"


def test_best_feasible_crop_picks_melon_over_strawberry_at_base_prices():
    """Regression for design doc §8: Melon must beat Strawberry at day=0
    under base prices. The buggy lifespan denominator inflated Strawberry
    enough to steal plantings from Melon in real episodes; the corrected
    formula keeps Melon (~109.23) above Strawberry (~22.35)."""
    from kaggriculture_lib.tasking import _best_feasible_crop

    prices = {"WHEAT": 25, "CARROT": 35, "MELON": 250, "TOMATO": 60, "STRAWBERRY": 120}
    crop = _best_feasible_crop(
        day=0,
        last_day=29,
        market_prices=prices,
        candidate_crops=("WHEAT", "CARROT", "MELON", "TOMATO", "STRAWBERRY"),
    )
    assert crop == "MELON"


def test_best_feasible_crop_picks_one_time_crop_when_ongoing_is_infeasible():
    from kaggriculture_lib.tasking import _best_feasible_crop

    # At day=24 with last_day=29: WHEAT (max_yield_day=4) still fits
    # (24+4=28<=29), but TOMATO (first_yield_day=8) does not reach even its
    # first tick (24+8=32>29) -- verified directly via
    # economy.can_mature_in_time("WHEAT", 24, 29) is True and
    # economy.can_ongoing_crop_reach_any_tick("TOMATO", 24, 29) is False.
    prices = {"WHEAT": 25, "TOMATO": 60}
    crop = _best_feasible_crop(day=24, last_day=29, market_prices=prices, candidate_crops=("WHEAT", "TOMATO"))
    assert crop == "WHEAT"


def test_best_feasible_crop_returns_none_when_nothing_is_feasible():
    from kaggriculture_lib.tasking import _best_feasible_crop

    # Day 29 (the last day): no one-time crop can mature, no ongoing crop
    # can reach even its first tick.
    prices = {"WHEAT": 25, "TOMATO": 60}
    crop = _best_feasible_crop(day=29, last_day=29, market_prices=prices, candidate_crops=("WHEAT", "TOMATO"))
    assert crop is None


# --- generate_tasks -------------------------------------------------------


def test_generate_tasks_empty_unlocked_tile_produces_plant_task():
    tiles = make_tiles()  # all empty
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=0,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    plant_tasks = [t for t in tasks if t.task_id.kind == TaskKind.PLANT]
    # NW quadrant is a 5x5 block: x in [0,5), y in [0,5) for board_size=10.
    assert len(plant_tasks) == 25
    assert all(t.priority_tier == PriorityTier.ECONOMIC for t in plant_tasks)


def test_generate_tasks_emits_plant_on_ne_when_ne_unlocked():
    """Design §7.4: once NE is owned, task generation must cover NE tiles."""
    from kaggriculture_lib.tasking import _quadrant_of

    tiles = make_tiles()
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW", "NE"],
        day=0,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    plant_targets = {t.target for t in tasks if t.task_id.kind == TaskKind.PLANT}
    by_quad = {
        q: {(x, y) for (x, y) in plant_targets if _quadrant_of(x, y, BOARD_SIZE) == q}
        for q in ("NW", "NE", "SW", "SE")
    }
    assert len(by_quad["NW"]) == 25
    assert len(by_quad["NE"]) == 25
    assert not by_quad["SW"] and not by_quad["SE"]


def test_generate_tasks_waters_unwatered_plant_on_ne():
    from kaggriculture_lib.tasking import _quadrant_of

    # (6, 2) is NE for board_size=10.
    assert _quadrant_of(6, 2, BOARD_SIZE) == "NE"
    tiles = make_tiles({(6, 2): make_plant_tile("WHEAT", planted_day=0, watered_today=False)})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW", "NE"],
        day=1,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    water = [t for t in tasks if t.target == (6, 2) and t.task_id.kind == TaskKind.WATER]
    assert len(water) == 1


def test_generate_tasks_locked_tile_produces_no_task():
    tiles = make_tiles({(6, 6): "LOCKED"})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=0,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    assert not any(t.target == (6, 6) for t in tasks)


def test_generate_tasks_unwatered_plant_produces_water_task():
    tiles = make_tiles({(2, 2): make_plant_tile("WHEAT", planted_day=0, watered_today=False)})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=1,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    water_tasks = [t for t in tasks if t.task_id.kind == TaskKind.WATER and t.target == (2, 2)]
    assert len(water_tasks) == 1
    assert water_tasks[0].priority_tier == PriorityTier.DAILY_CARE


def test_generate_tasks_already_missed_one_watering_is_emergency():
    tile = make_plant_tile("WHEAT", planted_day=0, watered_today=False)
    tile["consecutive_unwatered"] = 1
    tiles = make_tiles({(2, 2): tile})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=2,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    water_tasks = [t for t in tasks if t.task_id.kind == TaskKind.WATER and t.target == (2, 2)]
    assert water_tasks[0].priority_tier == PriorityTier.EMERGENCY


def test_generate_tasks_mature_watered_plant_produces_harvest_task():
    tile = make_plant_tile("WHEAT", planted_day=0, watered_today=True)
    tiles = make_tiles({(2, 2): tile})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=4,  # WHEAT max_yield_day == 4
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    harvest_tasks = [t for t in tasks if t.task_id.kind == TaskKind.HARVEST and t.target == (2, 2)]
    assert len(harvest_tasks) == 1
    assert harvest_tasks[0].priority_tier == PriorityTier.DECAYING_YIELD


def test_generate_tasks_watered_immature_plant_produces_no_task_for_that_tile():
    tile = make_plant_tile("WHEAT", planted_day=0, watered_today=True)
    tiles = make_tiles({(2, 2): tile})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=1,  # not yet at max_yield_day == 4
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    assert not any(t.target == (2, 2) for t in tasks)


def test_generate_tasks_ongoing_crop_with_no_yield_produces_no_harvest_task():
    tile = make_ongoing_plant_tile("TOMATO", planted_day=0, watered_today=True, yield_units=0)
    tiles = make_tiles({(2, 2): tile})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=8,  # TOMATO's first tick offset -- watered, but hasn't ticked yet this call
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=("WHEAT", "CARROT", "MELON", "TOMATO"),
        board_size=BOARD_SIZE,
    )
    assert not any(t.target == (2, 2) and t.task_id.kind == TaskKind.HARVEST for t in tasks)


def test_generate_tasks_ongoing_crop_with_yield_produces_harvest_task():
    tile = make_ongoing_plant_tile("TOMATO", planted_day=0, watered_today=True, yield_units=1)
    tiles = make_tiles({(2, 2): tile})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=8,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=("WHEAT", "CARROT", "MELON", "TOMATO"),
        board_size=BOARD_SIZE,
    )
    harvest_tasks = [t for t in tasks if t.target == (2, 2) and t.task_id.kind == TaskKind.HARVEST]
    assert len(harvest_tasks) == 1
    assert harvest_tasks[0].priority_tier == PriorityTier.DECAYING_YIELD


def test_generate_tasks_ongoing_crop_not_watered_produces_water_task_not_harvest():
    # Even with yield_units > 0, an unwatered ongoing-crop tile must still
    # get a WATER task first (universal weed-prevention rule) -- watering
    # and harvesting are independent for ongoing crops, but WATER still
    # takes priority when both would otherwise apply, matching one-time
    # crops' existing "water before harvest" rule.
    tile = make_ongoing_plant_tile("TOMATO", planted_day=0, watered_today=False, yield_units=1)
    tiles = make_tiles({(2, 2): tile})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=8,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=("WHEAT", "CARROT", "MELON", "TOMATO"),
        board_size=BOARD_SIZE,
    )
    tile_tasks = [t for t in tasks if t.target == (2, 2)]
    assert len(tile_tasks) == 1
    assert tile_tasks[0].task_id.kind == TaskKind.WATER


def test_generate_tasks_weed_produces_dig_task():
    tiles = make_tiles({(2, 2): {"kind": "WEED"}})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=0,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    dig_tasks = [t for t in tasks if t.task_id.kind == TaskKind.DIG and t.target == (2, 2)]
    assert len(dig_tasks) == 1


def test_generate_tasks_unfed_goose_produces_feed_not_care():
    tiles = make_tiles({(2, 2): make_goose_tile(0, fed_today=False, cared_today=False, yield_units=0, consecutive_unfed=1)})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=5,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    tile_tasks = [t for t in tasks if t.target == (2, 2)]
    assert len(tile_tasks) == 1
    assert tile_tasks[0].task_id.kind == TaskKind.FEED
    assert tile_tasks[0].priority_tier == PriorityTier.EMERGENCY


def test_generate_tasks_fed_uncared_goose_produces_care():
    tiles = make_tiles({(2, 2): make_goose_tile(0, fed_today=True, cared_today=False, yield_units=0)})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=5,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    tile_tasks = [t for t in tasks if t.target == (2, 2)]
    assert len(tile_tasks) == 1
    assert tile_tasks[0].task_id.kind == TaskKind.CARE
    assert tile_tasks[0].priority_tier == PriorityTier.DAILY_CARE


def test_generate_tasks_goose_with_yield_produces_harvest():
    tiles = make_tiles({(2, 2): make_goose_tile(0, fed_today=True, cared_today=True, yield_units=2)})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=5,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    harvest = [t for t in tasks if t.target == (2, 2) and t.task_id.kind == TaskKind.HARVEST]
    assert len(harvest) == 1
    assert harvest[0].priority_tier == PriorityTier.DECAYING_YIELD


def test_generate_tasks_filters_infeasible_plant_near_season_end():
    tiles = make_tiles()
    # Only CARROT (max_yield_day=3) can still mature at day=26 with last_day=29.
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=26,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    plant_tasks = [t for t in tasks if t.task_id.kind == TaskKind.PLANT]
    assert all(t.task_id.item == "CARROT" for t in plant_tasks)


def test_generate_tasks_plant_task_for_ongoing_crop_uses_day_aware_value():
    tiles = make_tiles()
    # MELON is deliberately excluded: at base prices its one-time score
    # (~109.2) beats every ongoing crop. STRAWBERRY's corrected day-aware
    # score (~22.35) beats WHEAT (18.0) and CARROT (21.25); TOMATO's
    # corrected score (~15.83) does not, so STRAWBERRY is the unambiguous
    # ongoing winner in this candidate set (design doc §8).
    prices = {"WHEAT": 25, "CARROT": 35, "STRAWBERRY": 120}
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=0,
        last_day=29,
        market_prices=prices,
        candidate_crops=("WHEAT", "CARROT", "STRAWBERRY"),
        board_size=BOARD_SIZE,
    )
    plant_tasks = [t for t in tasks if t.task_id.kind == TaskKind.PLANT]
    assert plant_tasks, "expected at least one PLANT task on an all-empty board"
    # Every PLANT task should agree on the same best crop (STRAWBERRY) and
    # its expected_value should match _score_ongoing_crop exactly, not
    # _score_crop (which would raise ValueError for an ongoing crop if
    # called, or silently mis-score it).
    from kaggriculture_lib.tasking import _score_ongoing_crop

    assert all(t.task_id.item == "STRAWBERRY" for t in plant_tasks)
    expected_value = _score_ongoing_crop("STRAWBERRY", prices["STRAWBERRY"], current_day=0, last_day=29)
    assert all(t.expected_value == pytest.approx(expected_value) for t in plant_tasks)


def test_generate_tasks_no_feasible_crop_produces_no_plant_task():
    tiles = make_tiles()
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=28,  # too late for WHEAT/CARROT/MELON to mature before last_day=29
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
    )
    assert not any(t.task_id.kind == TaskKind.PLANT for t in tasks)


def test_generate_tasks_want_coop_emits_build_coop_on_empty_tile():
    tiles = make_tiles()
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=3,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
        want_coop=True,
    )
    builds = [t for t in tasks if t.task_id.kind == TaskKind.BUILD_COOP]
    assert len(builds) == 1
    bx, by = builds[0].target
    assert tiles[by][bx] is None


def test_generate_tasks_pickup_goose_when_shed_has_goose_and_empty_coop():
    tiles = make_tiles({(3, 3): {"kind": "COOP"}})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=3,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
        shed={"GOOSE": 1},
        goose_in_any_inventory=False,
    )
    pickups = [t for t in tasks if t.task_id.kind == TaskKind.PICKUP and t.task_id.item == "GOOSE"]
    assert len(pickups) == 1
    assert pickups[0].target in economy.shed_access_tiles(BOARD_SIZE)


def test_generate_tasks_place_goose_when_inventory_has_goose_and_empty_coop():
    tiles = make_tiles({(3, 3): {"kind": "COOP"}})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=3,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
        goose_in_any_inventory=True,
    )
    places = [t for t in tasks if t.task_id.kind == TaskKind.PLACE and t.target == (3, 3)]
    assert len(places) == 1
    assert places[0].task_id.item == "GOOSE"


def make_cow_tile(placed_day, fed_today, cared_today, yield_units, consecutive_unfed=0):
    return {
        "kind": "PASTURE",
        "animal": "COW",
        "placed_day": placed_day,
        "yield_units": yield_units,
        "consecutive_unfed": consecutive_unfed,
        "fed_today": fed_today,
        "cared_today": cared_today,
        "fertilizer_available": False,
        "pending_care_bonus": 0,
    }


def test_generate_tasks_want_pasture_emits_build_pasture_on_empty_tile():
    tiles = make_tiles()
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=3,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
        want_pasture=True,
    )
    builds = [t for t in tasks if t.task_id.kind == TaskKind.BUILD_PASTURE]
    assert len(builds) == 1
    bx, by = builds[0].target
    assert tiles[by][bx] is None


def test_generate_tasks_pickup_cow_when_shed_has_cow_and_empty_pasture():
    tiles = make_tiles({(3, 3): {"kind": "PASTURE"}})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=3,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
        shed={"COW": 1},
        cow_in_any_inventory=False,
    )
    pickups = [t for t in tasks if t.task_id.kind == TaskKind.PICKUP and t.task_id.item == "COW"]
    assert len(pickups) == 1
    assert pickups[0].target in economy.shed_access_tiles(BOARD_SIZE)


def test_generate_tasks_place_cow_when_inventory_has_cow_and_empty_pasture():
    tiles = make_tiles({(3, 3): {"kind": "PASTURE"}})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=3,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
        cow_in_any_inventory=True,
    )
    places = [t for t in tasks if t.task_id.kind == TaskKind.PLACE and t.target == (3, 3)]
    assert len(places) == 1
    assert places[0].task_id.item == "COW"


def test_generate_tasks_max_feed_tasks_keeps_emergency_feed_first():
    tiles = make_tiles(
        {
            (1, 1): make_cow_tile(0, fed_today=False, cared_today=False, yield_units=0, consecutive_unfed=1),
            (2, 2): make_cow_tile(0, fed_today=False, cared_today=False, yield_units=0, consecutive_unfed=0),
        }
    )
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=3,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
        max_feed_tasks=1,
        non_emergency_feed_tier=PriorityTier.OPTIONAL,
    )
    feeds = [t for t in tasks if t.task_id.kind == TaskKind.FEED]
    assert len(feeds) == 1
    assert feeds[0].target == (1, 1)
    assert feeds[0].priority_tier == PriorityTier.EMERGENCY


def test_generate_tasks_non_emergency_feed_tier_optional_for_v7():
    tiles = make_tiles(
        {(2, 2): make_cow_tile(0, fed_today=False, cared_today=False, yield_units=0, consecutive_unfed=0)}
    )
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=3,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        board_size=BOARD_SIZE,
        non_emergency_feed_tier=PriorityTier.OPTIONAL,
        care_tier=PriorityTier.OPTIONAL,
    )
    feeds = [t for t in tasks if t.task_id.kind == TaskKind.FEED]
    assert len(feeds) == 1
    assert feeds[0].priority_tier == PriorityTier.OPTIONAL


# --- rank_tasks ------------------------------------------------------------


def make_task(kind, x, y, tier, value=0.0, item=None):
    return Task(
        task_id=TaskId(kind=kind, x=x, y=y, item=item),
        target=(x, y),
        priority_tier=tier,
        deadline_step=None,
        expected_value=value,
        action_cost=1,
    )


def test_rank_tasks_orders_by_priority_tier_first():
    emergency = make_task(TaskKind.WATER, 0, 0, PriorityTier.EMERGENCY)
    optional = make_task(TaskKind.DIG, 9, 9, PriorityTier.OPTIONAL)
    ranked = rank_tasks([optional, emergency], current_position=(5, 5))
    assert ranked[0] is emergency


def test_rank_tasks_prefers_closer_task_within_same_tier():
    near = make_task(TaskKind.WATER, 1, 0, PriorityTier.DAILY_CARE)
    far = make_task(TaskKind.WATER, 9, 9, PriorityTier.DAILY_CARE)
    ranked = rank_tasks([far, near], current_position=(0, 0))
    assert ranked[0] is near


def test_rank_tasks_prefers_higher_value_within_tier_and_distance():
    low_value = make_task(TaskKind.PLANT, 1, 0, PriorityTier.ECONOMIC, value=10.0)
    high_value = make_task(TaskKind.PLANT, 0, 1, PriorityTier.ECONOMIC, value=50.0)
    ranked = rank_tasks([low_value, high_value], current_position=(0, 0))
    assert ranked[0] is high_value


def test_rank_tasks_hysteresis_prefers_current_assignment_on_a_near_tie():
    # Same tile, two different crop choices -- distinct task_ids despite
    # being equidistant, isolating the test to the value/hysteresis tradeoff.
    current = make_task(TaskKind.PLANT, 1, 0, PriorityTier.ECONOMIC, value=10.0, item="WHEAT")
    slightly_better = make_task(TaskKind.PLANT, 1, 0, PriorityTier.ECONOMIC, value=10.01, item="CARROT")
    ranked = rank_tasks(
        [slightly_better, current], current_position=(0, 0), current_assignment=current.task_id
    )
    assert ranked[0] is current


def test_rank_tasks_deterministic_tiebreak_by_task_id():
    a = make_task(TaskKind.PLANT, 0, 0, PriorityTier.ECONOMIC, value=10.0, item="CARROT")
    b = make_task(TaskKind.WATER, 0, 0, PriorityTier.ECONOMIC, value=10.0)
    ranked_once = rank_tasks([b, a], current_position=(0, 0))
    ranked_again = rank_tasks([a, b], current_position=(0, 0))
    assert [t.task_id for t in ranked_once] == [t.task_id for t in ranked_again]


# --- route_toward -----------------------------------------------------------


def test_route_toward_returns_pass_when_already_at_target():
    tiles = make_tiles()
    assert route_toward((3, 3), (3, 3), tiles, BOARD_SIZE) == "PASS"


def test_route_toward_prefers_horizontal_when_both_axes_differ():
    tiles = make_tiles()
    assert route_toward((0, 0), (3, 3), tiles, BOARD_SIZE) == "EAST"


def test_route_toward_moves_west_when_target_is_west():
    tiles = make_tiles()
    assert route_toward((5, 5), (2, 5), tiles, BOARD_SIZE) == "WEST"


def test_route_toward_moves_vertically_when_same_column():
    tiles = make_tiles()
    assert route_toward((3, 0), (3, 5), tiles, BOARD_SIZE) == "SOUTH"
    assert route_toward((3, 5), (3, 0), tiles, BOARD_SIZE) == "NORTH"


def test_route_toward_falls_back_to_vertical_when_horizontal_step_is_locked():
    tiles = make_tiles({(1, 0): "LOCKED"})
    # From (0,0) toward (3,3): horizontal step would be EAST to (1,0), which
    # is locked -- must fall back to the vertical step instead.
    assert route_toward((0, 0), (3, 3), tiles, BOARD_SIZE) == "SOUTH"


def test_route_toward_every_step_reduces_manhattan_distance():
    tiles = make_tiles()
    current = (0, 0)
    target = (4, 7)
    steps = 0
    moves = {"NORTH": (0, -1), "SOUTH": (0, 1), "EAST": (1, 0), "WEST": (-1, 0)}
    while current != target and steps < 20:
        op = route_toward(current, target, tiles, BOARD_SIZE)
        assert op != "PASS"
        dx, dy = moves[op]
        new_pos = (current[0] + dx, current[1] + dy)
        old_dist = abs(current[0] - target[0]) + abs(current[1] - target[1])
        new_dist = abs(new_pos[0] - target[0]) + abs(new_pos[1] - target[1])
        assert new_dist == old_dist - 1
        current = new_pos
        steps += 1
    assert current == target


# --- MarketIntent ------------------------------------------------------------


def test_market_intent_fields():
    intent = MarketIntent(item="WHEAT", quantity=1, reason="PLANT")
    assert intent.item == "WHEAT"
    assert intent.quantity == 1
    assert intent.reason == "PLANT"


# --- project_daily_load (service-capacity feasibility) ------------------


def test_project_daily_load_sums_watering_plus_reserve():
    load = project_daily_load(
        pending_water_tiles=3,
        scheduled_plant_actions=0,
        scheduled_harvest_actions=0,
    )
    assert load == 3 + TRAVEL_ALLOWANCE + END_OF_DAY_RESERVE


def test_project_daily_load_includes_plant_and_harvest_actions():
    baseline = project_daily_load(pending_water_tiles=0, scheduled_plant_actions=0, scheduled_harvest_actions=0)
    with_more = project_daily_load(pending_water_tiles=0, scheduled_plant_actions=2, scheduled_harvest_actions=1)
    assert with_more == baseline + 3


def test_project_daily_load_rejects_new_plant_when_over_budget():
    turns_per_day = 24
    # Deliberately push pending water obligations high enough that adding
    # one more planned plant would exceed the per-day action budget.
    load = project_daily_load(
        pending_water_tiles=turns_per_day, scheduled_plant_actions=0, scheduled_harvest_actions=0
    )
    assert load > turns_per_day


# --- joint_assign (task_teacher_v2) ---------------------------------------


def test_joint_assign_single_unit_matches_rank_tasks_top_choice():
    water_task = make_task(TaskKind.WATER, 1, 0, PriorityTier.DAILY_CARE)
    dig_task = make_task(TaskKind.DIG, 5, 5, PriorityTier.DAILY_CARE)
    assignment = joint_assign(
        unit_positions=[(0, 0)], tasks=[dig_task, water_task], current_assignments={}
    )
    assert assignment[0] == water_task.task_id  # closer, same tier


def test_joint_assign_two_units_no_duplicate_task_claims():
    only_task = make_task(TaskKind.DIG, 3, 3, PriorityTier.DAILY_CARE)
    assignment = joint_assign(
        unit_positions=[(0, 0), (5, 5)], tasks=[only_task], current_assignments={}
    )
    claimed = [v for v in assignment.values() if v is not None]
    assert len(claimed) == len(set(claimed))  # no task claimed twice
    assert only_task.task_id in claimed


def test_joint_assign_beats_naive_farmer_first_greedy():
    """The concrete acceptance test from the v2 design: a naive sequential
    farmer-first allocation (farmer picks its own top-ranked task first, by
    that unit's own ranking, which sorts by priority tier before distance)
    would have the farmer travel to a distant EMERGENCY task while the hand
    -- already standing right on it -- gets stuck with a distant ECONOMIC
    task the farmer was actually standing on. Joint assignment must find
    the zero-travel swap instead.
    """
    emergency_task = Task(
        task_id=TaskId(kind=TaskKind.WATER, x=0, y=0),
        target=(0, 0),
        priority_tier=PriorityTier.EMERGENCY,
        deadline_step=None,
        expected_value=0.0,
        action_cost=1,
    )
    economic_task = Task(
        task_id=TaskId(kind=TaskKind.PLANT, x=1, y=0, item="CARROT"),
        target=(1, 0),
        priority_tier=PriorityTier.ECONOMIC,
        deadline_step=None,
        expected_value=50.0,
        action_cost=1,
    )
    farmer_pos = (1, 0)  # standing on the economic task's tile
    hand_pos = (0, 0)  # standing on the emergency task's tile

    assignment = joint_assign(
        unit_positions=[farmer_pos, hand_pos],
        tasks=[emergency_task, economic_task],
        current_assignments={},
    )

    # A naive farmer-first-by-own-ranking pass would have the farmer claim
    # the EMERGENCY task purely because its tier outranks distance in the
    # farmer's own view -- even though the hand is already standing on it
    # and the farmer is already standing on the economic task. The joint
    # assignment must find the zero-travel swap instead.
    assert assignment[0] == economic_task.task_id
    assert assignment[1] == emergency_task.task_id


# --- reset_hand_assignments_on_day_change (task_teacher_v2) --------------


def test_reset_hand_assignments_clears_non_farmer_entries_on_new_day():
    state = TeacherState()
    state.assignments[0] = TaskId(kind=TaskKind.WATER, x=1, y=1)  # farmer
    state.assignments[1] = TaskId(kind=TaskKind.DIG, x=2, y=2)  # yesterday's hand
    state.previous_day = 4

    reset_hand_assignments_on_day_change(state, day=5)

    assert 0 in state.assignments  # farmer's assignment survives
    assert 1 not in state.assignments  # stale hand assignment cleared
    assert state.previous_day == 5


def test_reset_hand_assignments_keeps_hand_entries_within_same_day():
    state = TeacherState()
    state.assignments[0] = TaskId(kind=TaskKind.WATER, x=1, y=1)
    state.assignments[1] = TaskId(kind=TaskKind.DIG, x=2, y=2)
    state.previous_day = 5

    reset_hand_assignments_on_day_change(state, day=5)  # same day, no change

    assert state.assignments == {
        0: TaskId(kind=TaskKind.WATER, x=1, y=1),
        1: TaskId(kind=TaskKind.DIG, x=2, y=2),
    }


# --- hiring policy (task_teacher_v2) --------------------------------------


# --- calibration (2026-08-02, per docs/6_next_steps.md item 14) ----------
# TRAVEL_ALLOWANCE=4 and AVERAGE_VALUE_PER_RECOVERED_ACTION=15.0 were initial
# estimates, never measured against real games. Measured directly (20
# episodes, task_teacher_v2 vs. starter, seeds 21000-21019): TRAVEL_ALLOWANCE
# actual mean 7.51 turns/unit/day (max 19); $/field-action actual mean
# $65.26 (range [$57.86, $72.17]). Both were substantially underestimated
# (~1.9x and ~4.3x respectively) by that single-shot measurement -- but a
# full evaluation gate re-run with the recalibrated values (8 and 65.0)
# showed the win rate vs. task_teacher_v1 measurably *dropping* (0.970 ->
# 0.750 over 50 pairs, CI [0.730, 1.000] -> a barely-above-0.50
# [0.510, 0.990]), because the higher $/action drove much more aggressive
# hiring (flat 7 hands vs. the ~5 hands the $65.26 figure was itself
# measured under) whose real costs (fibonacci-scaled hire cost escalation,
# more greedy-fallback travel inefficiency at higher unit counts) the
# naive point measurement didn't capture. Reverted -- see
# docs/4_agent_version_log.md and
# docs/superpowers/specs/2026-08-01-task-teacher-v2-design.md §23 for the
# full account. These tests guard against silently re-applying that
# specific naive recalibration without redoing the full evaluation gate.


def test_travel_allowance_kept_at_original_value_after_failed_recalibration():
    assert TRAVEL_ALLOWANCE == 4


def test_average_value_per_recovered_action_kept_at_original_value_after_failed_recalibration():
    assert AVERAGE_VALUE_PER_RECOVERED_ACTION == 15.0


def test_estimate_hire_value_zero_when_no_overload():
    assert estimate_hire_value(projected_load=10, remaining_turns_today=20) == 0.0


def test_estimate_hire_value_positive_when_overloaded():
    value = estimate_hire_value(projected_load=30, remaining_turns_today=20)
    assert value > 0.0


def test_estimate_hire_value_caps_at_remaining_turns():
    # Overload of 100 turns can't be recovered by more turns today than
    # actually remain -- the recovered-turns proxy is capped.
    value_huge_overload = estimate_hire_value(projected_load=1000, remaining_turns_today=20)
    value_capped_overload = estimate_hire_value(projected_load=20 + 20, remaining_turns_today=20)
    assert value_huge_overload == value_capped_overload


def test_should_hire_false_when_no_overload():
    assert not should_hire(
        projected_load=10, remaining_turns_today=20, hires_today=0, money=3000
    )


def test_should_hire_false_when_insufficient_money():
    # `hire_cost_mult` pinned explicitly: it defaults to
    # `economy.FARM_HAND_COST_MULT`, which changed 10 -> 1 on 2026-08-28 when
    # the library was corrected to the ladder's real 1.32.4 constants. At
    # mult=1 the first hire costs $1, so $5 is no longer "insufficient" and
    # the case this test exists to cover would silently stop being tested.
    assert not should_hire(
        projected_load=100,
        remaining_turns_today=20,
        hires_today=0,
        money=5,
        hire_cost_mult=10,
    )


def test_should_hire_true_when_value_clearly_exceeds_cost():
    # Large overload, first hire of the day (cheapest fibonacci tier),
    # plenty of money.
    assert should_hire(
        projected_load=100, remaining_turns_today=20, hires_today=0, money=3000
    )


def test_should_hire_false_when_cost_exceeds_marginal_value():
    # Tiny overload late in the day (little value to recover) with a high
    # hires_today count (fibonacci cost has escalated a lot already).
    # `hire_cost_mult` pinned explicitly for the same reason as the test
    # above: at the corrected mult=1 the escalated cost is only $13, which no
    # longer exceeds the marginal value this case is meant to fall short of.
    assert not should_hire(
        projected_load=21,
        remaining_turns_today=20,
        hires_today=6,
        money=3000,
        hire_cost_mult=10,
    )


def test_should_hire_respects_safety_margin():
    # A case that would pass with no margin should fail once a large
    # enough safety margin is required.
    assert should_hire(
        projected_load=100, remaining_turns_today=20, hires_today=0, money=3000, safety_margin=0
    )
    assert not should_hire(
        projected_load=100, remaining_turns_today=20, hires_today=0, money=3000, safety_margin=10_000
    )


def test_should_hire_accounts_for_capacity_already_provided_by_existing_hands():
    """Real bug found via a full simulator run: with a static load estimate
    that never decreases as hands are hired, should_hire kept approving
    hire after hire in the same day (9 in a row with unlimited money),
    which then made joint_assign's combinatorial search over that many
    units explode. Each existing hand already provides `remaining_turns_today`
    worth of capacity -- that must reduce the marginal value of hiring yet
    another one, the same way each hire's own turns count toward the load
    once hired.
    """
    # With zero existing hands, a moderate constant load justifies hiring.
    assert should_hire(
        projected_load=80, remaining_turns_today=24, hires_today=0, money=1_000_000, existing_hands=0
    )
    # The *same* load, once 3 hands' worth of capacity (24 turns each) is
    # already enough to cover it, must no longer be worth another hire.
    assert not should_hire(
        projected_load=80, remaining_turns_today=24, hires_today=3, money=1_000_000, existing_hands=3
    )


def test_should_buy_land_true_when_nw_saturated_and_affordable():
    assert should_buy_land(
        unlocked_quadrants=["NW"],
        money=2000.0,
        projected_load=10,
        remaining_turns_today=20,
        existing_hands=3,
        day=5,
        last_day=29,
        reserved_for_hire=0.0,
        plant_tile_count=20,
    )


def test_should_buy_land_true_at_retuned_saturation_floor():
    """Post-Task-9 measurement: Melon play rarely holds 18 concurrent plants
    while days_left still clears LAND_MIN_DAYS_REMAINING. Floor lowered to
    12 (NW ~half-busy); hire_v==0 and other gates unchanged."""
    from kaggriculture_lib.tasking import NW_SATURATION_PLANTS

    assert NW_SATURATION_PLANTS == 12
    assert should_buy_land(
        unlocked_quadrants=["NW"],
        money=2000.0,
        projected_load=10,
        remaining_turns_today=20,
        existing_hands=3,
        day=5,
        last_day=29,
        reserved_for_hire=0.0,
        plant_tile_count=12,
    )


def test_should_buy_land_false_just_below_saturation_floor():
    assert not should_buy_land(
        unlocked_quadrants=["NW"],
        money=5000.0,
        projected_load=10,
        remaining_turns_today=20,
        existing_hands=5,
        day=5,
        last_day=29,
        reserved_for_hire=0.0,
        plant_tile_count=11,
    )


def test_should_buy_land_false_when_ne_already_owned():
    assert not should_buy_land(
        unlocked_quadrants=["NW", "NE"],
        money=5000.0,
        projected_load=10,
        remaining_turns_today=20,
        existing_hands=5,
        day=5,
        last_day=29,
        reserved_for_hire=0.0,
        plant_tile_count=25,
    )


def test_should_buy_land_false_when_hire_still_valuable():
    # Huge load + few hands → estimate_hire_value > 0 → land deferred.
    assert not should_buy_land(
        unlocked_quadrants=["NW"],
        money=5000.0,
        projected_load=200,
        remaining_turns_today=20,
        existing_hands=3,
        day=5,
        last_day=29,
        reserved_for_hire=0.0,
        plant_tile_count=20,
    )


def test_should_buy_land_false_when_too_late_in_season():
    assert not should_buy_land(
        unlocked_quadrants=["NW"],
        money=5000.0,
        projected_load=10,
        remaining_turns_today=20,
        existing_hands=3,
        day=20,
        last_day=29,  # only 9 days left < 12
        reserved_for_hire=0.0,
        plant_tile_count=20,
    )


def test_should_buy_land_false_when_cash_after_hire_reserve_too_low():
    # land 1000 + reserve 400 = 1400 needed; money-reserved = 1300.
    assert not should_buy_land(
        unlocked_quadrants=["NW"],
        money=1500.0,
        projected_load=10,
        remaining_turns_today=20,
        existing_hands=3,
        day=5,
        last_day=29,
        reserved_for_hire=200.0,
        plant_tile_count=20,
    )


def test_should_buy_land_accepts_explicit_budget_reserve_kwarg():
    # Same fixture as the default-true case (money=2000, reserve hire=0):
    # default 400 passes (need 1400); explicit 2000 fails (need 3000).
    kwargs = dict(
        unlocked_quadrants=["NW"],
        money=2000.0,
        projected_load=10,
        remaining_turns_today=20,
        existing_hands=3,
        day=5,
        last_day=29,
        reserved_for_hire=0.0,
        plant_tile_count=20,
    )
    assert should_buy_land(**kwargs)  # default 400
    assert not should_buy_land(**kwargs, budget_reserve=2000)


def test_should_buy_land_true_when_cash_clears_high_budget_reserve():
    assert should_buy_land(
        unlocked_quadrants=["NW"],
        money=3500.0,
        projected_load=10,
        remaining_turns_today=20,
        existing_hands=3,
        day=5,
        last_day=29,
        reserved_for_hire=0.0,
        plant_tile_count=20,
        budget_reserve=2000,
    )


def test_should_buy_land_sw_true_when_max_extra_two_and_cash_clears():
    # SW costs 2000 + default sw_budget_reserve 3000 = 5000.
    assert should_buy_land(
        unlocked_quadrants=["NW", "NE"],
        money=5000.0,
        projected_load=10,
        remaining_turns_today=20,
        existing_hands=3,
        day=10,
        last_day=29,
        reserved_for_hire=0.0,
        plant_tile_count=20,
        max_extra_quadrants=2,
    )


def test_should_buy_land_sw_false_when_cash_only_clears_ne_bar():
    assert not should_buy_land(
        unlocked_quadrants=["NW", "NE"],
        money=3500.0,
        projected_load=10,
        remaining_turns_today=20,
        existing_hands=3,
        day=10,
        last_day=29,
        reserved_for_hire=0.0,
        plant_tile_count=20,
        max_extra_quadrants=2,
    )


def test_should_buy_land_sw_false_under_default_max_extra_one():
    assert not should_buy_land(
        unlocked_quadrants=["NW", "NE"],
        money=10_000.0,
        projected_load=10,
        remaining_turns_today=20,
        existing_hands=5,
        day=10,
        last_day=29,
        reserved_for_hire=0.0,
        plant_tile_count=40,
    )


def test_should_hire_respects_explicit_hire_cost_mult():
    # 6th hire today: fib=13 → cost 130 at mult=10 (unaffordable at $100),
    # cost 13 at mult=1 (affordable and value-positive under this load).
    kwargs = dict(
        projected_load=100,
        remaining_turns_today=20,
        hires_today=6,
        money=100.0,
        existing_hands=0,
    )
    assert not should_hire(**kwargs, hire_cost_mult=10)
    assert should_hire(**kwargs, hire_cost_mult=1)


def test_hiring_runaway_terminates_within_a_bounded_number_of_hires():
    """Regression test for the exact bug: with a large constant load and
    unlimited money, repeatedly asking "should I hire one more?" (correctly
    passing the growing existing_hands count each time, as the real agent
    does) must eventually return False on its own -- not loop until an
    external safety cap kicks in. Whatever unit count this naturally
    settles on, `joint_assign`'s own bounded-unit fallback (tested
    separately) is what protects against combinatorial explosion if it's
    still too large for exhaustive search.
    """
    load = 200
    remaining = 24
    hires_today = 0
    count = 0
    safety_limit = 20  # loop guard only, not the behavior under test
    while count < safety_limit and should_hire(
        load, remaining, hires_today, money=1_000_000, existing_hands=count
    ):
        count += 1
        hires_today += 1
    assert count < safety_limit  # terminated on its own economic logic


def test_joint_assign_falls_back_to_greedy_for_too_many_units():
    """Regression test for the exact bug found via a full simulator run:
    joint_assign's exhaustive search over (max_candidates_per_unit + 1)^N
    combinations must not be attempted once N grows too large -- it must
    switch to a fast deterministic greedy fallback instead, per the v2
    design's explicit "if supported unit bounds are exceeded, use a
    deterministic greedy fallback ... do not fail silently" instruction.
    """
    n_units = 12  # comfortably past any practical exhaustive-search bound
    unit_positions = [(i, 0) for i in range(n_units)]
    tasks = [
        Task(
            task_id=TaskId(kind=TaskKind.DIG, x=i, y=1),
            target=(i, 1),
            priority_tier=PriorityTier.DAILY_CARE,
            deadline_step=None,
            expected_value=0.0,
            action_cost=1,
        )
        for i in range(n_units)
    ]

    import time

    start = time.monotonic()
    assignment = joint_assign(unit_positions=unit_positions, tasks=tasks, current_assignments={})
    elapsed = time.monotonic() - start

    assert elapsed < 2.0  # must not attempt (8+1)^12 exhaustive search
    claimed = [v for v in assignment.values() if v is not None]
    assert len(claimed) == len(set(claimed))  # still no duplicate claims


def test_joint_assign_is_inventory_aware():
    # 2 units: Farmer (unit 0) at (0, 0), Hand 1 (unit 1) at (1, 1).
    # Farmer holds COW, Hand 1 is empty.
    # Tasks:
    # 1. PLACE COW at (2, 2)
    # 2. WATER at (0, 0)
    unit_positions = [(0, 0), (1, 1)]
    place_task = Task(
        task_id=TaskId(kind=TaskKind.PLACE, x=2, y=2, item="COW"),
        target=(2, 2),
        priority_tier=PriorityTier.DAILY_CARE,
        deadline_step=None,
        expected_value=0.0,
        action_cost=1,
    )
    water_task = Task(
        task_id=TaskId(kind=TaskKind.WATER, x=0, y=0),
        target=(0, 0),
        priority_tier=PriorityTier.DAILY_CARE,
        deadline_step=None,
        expected_value=0.0,
        action_cost=1,
    )
    tasks = [place_task, water_task]

    # CASE 1: Pass unit_inventories where Farmer has COW, Hand 1 has nothing.
    inventories = [{"COW": 1}, {}]
    assignment = joint_assign(
        unit_positions=unit_positions,
        tasks=tasks,
        current_assignments={},
        unit_inventories=inventories,
    )
    # Farmer must get PLACE COW, Hand 1 must get water_task.
    assert assignment[0] == place_task.task_id
    assert assignment[1] == water_task.task_id

    # CASE 2: Greedy fallback with too many units
    large_positions = [(0, 0)] * 5  # > MAX_EXHAUSTIVE_UNITS
    large_inventories = [{"COW": 1}] + [{}] * 4
    
    # If we only have place_task, only Unit 0 (which has COW) can claim it
    only_place_tasks = [place_task]
    assignment_greedy = joint_assign(
        unit_positions=large_positions,
        tasks=only_place_tasks,
        current_assignments={},
        unit_inventories=large_inventories,
    )
    assert assignment_greedy[0] == place_task.task_id
    for u in range(1, 5):
        assert assignment_greedy[u] is None


def test_generate_tasks_sheep_support_and_nw_exclusion():
    # 10x10 board, half is 5.
    # NW: x in [0, 4], y in [0, 4]
    # NE: x in [5, 9], y in [0, 4]
    tiles = [[None for _ in range(10)] for _ in range(10)]
    
    # NE empty access tile: x=5, y=0.
    # If we set unlocked = ["NW", "NE"] and want_pasture = True,
    # it must choose x=5, y=0 (NE) over any NW tile because NW is excluded.
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW", "NE"],
        day=15,
        last_day=29,
        market_prices={"WHEAT": 25.0},
        candidate_crops=("MELON",),
        board_size=10,
        want_pasture=True,
    )
    pasture_tasks = [t for t in tasks if t.task_id.kind == TaskKind.BUILD_PASTURE]
    assert len(pasture_tasks) == 1
    # Must NOT build in NW
    assert pasture_tasks[0].task_id.x >= 5

    # Test SHEEP pickup and place
    shed = {"SHEEP": 1}
    tasks_with_sheep = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW", "NE"],
        day=15,
        last_day=29,
        market_prices={"WHEAT": 25.0},
        candidate_crops=("MELON",),
        board_size=10,
        shed=shed,
        want_pasture=True,
        sheep_in_any_inventory=False,
    )
    pickup_sheep = [t for t in tasks_with_sheep if t.task_id.kind == TaskKind.PICKUP and t.task_id.item == "SHEEP"]
    assert len(pickup_sheep) == 1

    # Put a pasture on the board and test PLACE SHEEP
    tiles[0][5] = {"kind": "PASTURE"}
    tasks_place = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW", "NE"],
        day=15,
        last_day=29,
        market_prices={"WHEAT": 25.0},
        candidate_crops=("MELON",),
        board_size=10,
        sheep_in_any_inventory=True,
    )
    place_sheep = [t for t in tasks_place if t.task_id.kind == TaskKind.PLACE and t.task_id.item == "SHEEP"]
    assert len(place_sheep) == 1


def test_generate_tasks_plants_wheat_up_to_the_cash_crop_target():
    """Wheat is planted on empty tiles as a cash crop, not only for feed.

    Measured motivation: WHEAT is the opponents' single largest ladder
    revenue line ($1,090,522 across 78 episodes) and this agent family
    earns $0 from it, because wheat was only ever planted for animal feed
    (capped at 4 tiles). See docs/10_ladder_revenue_diagnosis.md.
    """
    tiles = make_tiles()
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=0,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        wheat_target_tiles=3,
    )
    wheat_plants = [
        t for t in tasks
        if t.task_id.kind == TaskKind.PLANT and t.task_id.item == "WHEAT"
    ]
    assert len(wheat_plants) == 3


def test_generate_tasks_stops_planting_wheat_once_target_is_met():
    """Existing wheat tiles count toward the target, so a board already at
    target gets no new wheat -- the remaining tiles go to the ROI pick."""
    tiles = make_tiles({(x, 0): make_plant_tile("WHEAT", planted_day=0, watered_today=True) for x in range(3)})
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=0,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        wheat_target_tiles=3,
    )
    wheat_plants = [
        t for t in tasks
        if t.task_id.kind == TaskKind.PLANT and t.task_id.item == "WHEAT"
    ]
    assert wheat_plants == []


def test_generate_tasks_does_not_plant_wheat_that_cannot_mature_in_time():
    """The cash-crop rule respects the same season-horizon gate as every
    other planting decision -- a seed that can't mature is money burned."""
    tiles = make_tiles()
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=28,  # WHEAT max_yield_day is 4; 28 + 4 > 29
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        wheat_target_tiles=10,
    )
    wheat_plants = [
        t for t in tasks
        if t.task_id.kind == TaskKind.PLANT and t.task_id.item == "WHEAT"
    ]
    assert wheat_plants == []


def test_cash_crop_rule_does_not_break_the_feed_planting_path():
    """The feed rule runs first and must keep working with the cash-crop
    rule disabled -- animals starve if feed planting regresses."""
    tiles = make_tiles()
    tasks = generate_tasks(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=0,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        wheat_needed_for_feed=True,
        wheat_target_tiles=0,
    )
    wheat_plants = [
        t for t in tasks
        if t.task_id.kind == TaskKind.PLANT and t.task_id.item == "WHEAT"
    ]
    assert len(wheat_plants) == 4  # the existing feed cap


def test_wheat_target_defaults_to_zero_leaving_existing_agents_unchanged():
    """The cash-crop rule must be inert unless explicitly requested.

    Agent versions are immutable as files but read this shared module, so a
    behavioural change here rewrites every frozen agent's evaluated
    behaviour retroactively. That is not hypothetical: on 2026-08-28,
    correcting economy.FARM_HAND_COST_MULT silently changed frozen
    task_teacher_v8 (docs/2_environment_notes.md). This asserts the default
    path is byte-identical, so v2..v18 keep the behaviour they were
    evaluated with.
    """
    tiles = make_tiles()
    kwargs = dict(
        tiles=tiles,
        unlocked_quadrants=["NW"],
        day=0,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
    )
    without_param = generate_tasks(**kwargs)
    explicit_zero = generate_tasks(**kwargs, wheat_target_tiles=0)

    assert [t.task_id for t in without_param] == [t.task_id for t in explicit_zero]
    # And the default plants no cash-crop wheat at all.
    assert not [
        t for t in without_param
        if t.task_id.kind == TaskKind.PLANT and t.task_id.item == "WHEAT"
    ]


def make_animal_tile(
    animal="COW",
    *,
    fed_today=True,
    cared_today=True,
    yield_units=0,
    fertilizer_available=True,
    consecutive_unfed=0,
):
    """An occupied animal structure. Defaults are a fully-tended animal with
    nothing to harvest, so only the fertilizer rule can fire."""
    return {
        "kind": "PASTURE",
        "animal": animal,
        "placed_day": 0,
        "yield_units": yield_units,
        "fed_today": fed_today,
        "consecutive_unfed": consecutive_unfed,
        "cared_today": cared_today,
        "fertilizer_available": fertilizer_available,
        "pending_care_bonus": 0,
    }


def _collect_tasks(tasks):
    return [t for t in tasks if t.task_id.kind == TaskKind.COLLECT_FERTILIZER]


def _generate_with_animal(tile, **kwargs):
    return generate_tasks(
        tiles=make_tiles({(1, 1): tile}),
        unlocked_quadrants=["NW"],
        day=5,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
        **kwargs,
    )


def test_generate_tasks_collects_available_fertilizer():
    """Every surviving animal makes 1 fertilizer available each end-of-day,
    fed or not. Opponents earned $421,761 across 78 ladder episodes selling
    it; this agent family earns $0 because COLLECT_FERTILIZER was never
    implemented. See docs/10_ladder_revenue_diagnosis.md.
    """
    tasks = _generate_with_animal(make_animal_tile(), collect_fertilizer=True)
    collect = _collect_tasks(tasks)
    assert len(collect) == 1
    assert collect[0].target == (1, 1)


def test_collect_fertilizer_task_is_priced_at_economic_tier():
    """Per design §5.3: OPTIONAL was unreachable by construction, not merely
    low priority. `rank_tasks` sorts by tier first, and both assignment
    paths (`_greedy_assign`'s top-ranked-per-unit pass and
    `_exhaustive_assign`'s tier-coverage scorer) starve any OPTIONAL task
    while a higher-tier task remains unclaimed -- confirmed by a real
    episode collecting only 7 fertilizer in 720 steps. Fertilizer is
    ~10x more valuable per unit-action than the marginal crop task
    (~$95 vs. ~$9), so it is emitted at ECONOMIC with a truthful
    `expected_value` and left to compete on that value instead.
    """
    tasks = _generate_with_animal(make_animal_tile(), collect_fertilizer=True)
    collected = _collect_tasks(tasks)[0]
    assert collected.priority_tier == PriorityTier.ECONOMIC
    assert collected.expected_value == BASE_PRICES["FERTILIZER"]


def test_no_collect_task_when_fertilizer_not_available():
    """fertilizer_available is a boolean, not a counter -- once collected it
    stays false until the next end-of-day refresh."""
    tasks = _generate_with_animal(
        make_animal_tile(fertilizer_available=False), collect_fertilizer=True
    )
    assert _collect_tasks(tasks) == []


def test_collect_task_generated_even_when_animal_also_needs_feeding():
    """The fertilizer rule is a separate `if`, not another `elif` in the
    FEED/HARVEST/CARE chain. If it were chained it would only fire on a
    fed, fully-cared, nothing-to-harvest animal -- suppressing it on most
    turns. Generation is unconditional; priority tier (ECONOMIC) and value
    (live fertilizer market price per design §5.3) decide assignment.
    """
    tasks = _generate_with_animal(
        make_animal_tile(fed_today=False), collect_fertilizer=True
    )
    kinds = {t.task_id.kind for t in tasks}
    assert TaskKind.FEED in kinds
    assert TaskKind.COLLECT_FERTILIZER in kinds


def test_no_collect_task_for_empty_structure():
    """BUILD_COOP/BUILD_PASTURE create {"kind": ...} with no "animal" key,
    and an escaped animal's tile is reset the same way, so an unoccupied
    structure must never generate a collection task."""
    tasks = _generate_with_animal({"kind": "PASTURE"}, collect_fertilizer=True)
    assert _collect_tasks(tasks) == []


def test_no_collect_task_for_a_plant_tile():
    """Crops never produce fertilizer. This is currently guaranteed by the
    branch ordering (a PLANT tile is handled earlier in the if/elif chain
    and never reaches the animal branch), so the test guards against a
    future restructure quietly breaking that.
    """
    plant = make_plant_tile("MELON", planted_day=0, watered_today=True)
    plant["fertilizer_available"] = True  # nonsense state, must still be ignored
    tasks = _generate_with_animal(plant, collect_fertilizer=True)
    assert _collect_tasks(tasks) == []


def test_collect_fertilizer_defaults_to_off_leaving_existing_agents_unchanged():
    """The fertilizer rule must be inert unless explicitly requested.

    Agent versions are immutable as files but read this shared module, so a
    behavioural change here rewrites every frozen agent's evaluated
    behaviour retroactively. On 2026-08-28 correcting
    economy.FARM_HAND_COST_MULT silently changed frozen task_teacher_v8
    (docs/2_environment_notes.md). This asserts the default path is
    unchanged, so v2..v19 keep the behaviour they were evaluated with.
    """
    tile = make_animal_tile(fertilizer_available=True)
    kwargs = dict(
        tiles=make_tiles({(1, 1): tile}),
        unlocked_quadrants=["NW"],
        day=5,
        last_day=29,
        market_prices=BASE_PRICES,
        candidate_crops=CANDIDATE_CROPS,
    )
    without_param = generate_tasks(**kwargs)
    explicit_false = generate_tasks(**kwargs, collect_fertilizer=False)

    assert [t.task_id for t in without_param] == [t.task_id for t in explicit_false]
    assert _collect_tasks(without_param) == []


# --- melon_last_plant_day (task_teacher_v21) --------------------------------


MELON_CROPS = ("WHEAT", "CARROT", "MELON", "STRAWBERRY")
MELON_PRICES = {"WHEAT": 25, "CARROT": 35, "MELON": 250, "STRAWBERRY": 120}


def _planted_crops(tasks):
    return [t.task_id.item for t in tasks if t.task_id.kind == TaskKind.PLANT]


def _generate_on_empty_board(*, day, **kwargs):
    return generate_tasks(
        tiles=make_tiles(),
        unlocked_quadrants=["NW"],
        day=day,
        last_day=29,
        market_prices=MELON_PRICES,
        candidate_crops=MELON_CROPS,
        **kwargs,
    )


def test_melon_planted_on_the_cutoff_day():
    """The cutoff is inclusive: day == cutoff still plants melon. Cycle 1 is
    planted by day 2 and sells at $81/unit -- it must not be disturbed.
    """
    crops = _planted_crops(_generate_on_empty_board(day=10, melon_last_plant_day=10))
    assert "MELON" in crops


def test_melon_not_planted_after_the_cutoff_day():
    """Past the cutoff, MELON is excluded from the planting ranking.

    This asserts the parameter's mechanism only. The strategy it was built
    for -- cutting melon's second planting cycle -- was REFUTED (v21 design
    doc Sec 8): head-to-head, the agent that cut realised $7.0/unit against
    $27.8 for the agent that did not, having vacated the late market for the
    opponent. An earlier version of this docstring claimed melon supply
    "never recovers" and that cycle 2 is worth $4-11/unit; both were
    opponent-dependent observations mistaken for market properties.
    """
    crops = _planted_crops(_generate_on_empty_board(day=11, melon_last_plant_day=10))
    assert "MELON" not in crops


def test_a_non_melon_crop_is_still_planted_after_the_cutoff():
    """The cutoff must free the tile for something else, not idle it."""
    crops = _planted_crops(_generate_on_empty_board(day=11, melon_last_plant_day=10))
    assert crops, "no crop planted at all after the melon cutoff"
    assert all(c != "MELON" for c in crops)


def test_cutoff_does_not_restrict_other_crops():
    """Only MELON is filtered. Every other candidate stays eligible; the
    cutoff must not become a general planting freeze.
    """
    crops = set(_planted_crops(_generate_on_empty_board(day=11, melon_last_plant_day=10)))
    assert crops - {"MELON"}, f"expected some non-melon crop, got {crops}"


def test_cutoff_does_not_affect_existing_melon_tiles():
    """Melon already in the ground before the cutoff must still be watered
    and harvested -- the cutoff governs planting only.
    """
    tile = make_plant_tile("MELON", planted_day=0, watered_today=False)
    tasks = generate_tasks(
        tiles=make_tiles({(1, 1): tile}),
        unlocked_quadrants=["NW"],
        day=11,
        last_day=29,
        market_prices=MELON_PRICES,
        candidate_crops=MELON_CROPS,
        melon_last_plant_day=10,
    )
    tile_tasks = {t.task_id.kind for t in tasks if t.target == (1, 1)}
    assert TaskKind.WATER in tile_tasks


def test_melon_cutoff_defaults_to_none_leaving_existing_agents_unchanged():
    """The cutoff must be inert unless explicitly requested.

    Agent versions are immutable as files but read this shared module, so a
    behavioural change here rewrites every frozen agent's evaluated
    behaviour retroactively. That is not hypothetical: on 2026-08-28,
    correcting economy.FARM_HAND_COST_MULT silently changed frozen
    task_teacher_v8 (docs/2_environment_notes.md). This asserts the default
    path is unchanged, so v2..v20 keep the behaviour they were evaluated
    with.

    Day 11 is used because it is past the cutoff v21 will ship (10), so a
    leaked default would show up as MELON disappearing here.
    """
    kwargs = dict(
        tiles=make_tiles(),
        unlocked_quadrants=["NW"],
        day=11,
        last_day=29,
        market_prices=MELON_PRICES,
        candidate_crops=MELON_CROPS,
    )
    without_param = generate_tasks(**kwargs)
    explicit_none = generate_tasks(**kwargs, melon_last_plant_day=None)

    assert [t.task_id for t in without_param] == [t.task_id for t in explicit_none]
    # And the default still plants melon on a day a cutoff would have blocked.
    assert "MELON" in _planted_crops(without_param)

