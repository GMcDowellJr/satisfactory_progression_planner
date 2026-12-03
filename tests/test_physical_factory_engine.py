"""The physical engine on synthetic terrain (site-planner reframe A21).

Modules and arrangements, floor plans, corridor reservations (connectivity,
capacity, states never summed, unserved detection, width-dependent terrain),
placement (non-overlap, grid, locked complexes), joint refinement (the
incumbent is never replaced by a worse candidate), determinism, and export
consistency (every exported row names the candidate its metrics describe).
"""
from __future__ import annotations

import json
import math

import numpy as np
import pytest

from build_surface_tool import module_footprints as mf
from physical_factory_tool import plan as engine
from physical_factory_tool.contracts import parse_inputs
from physical_factory_tool.floors import arrange
from physical_factory_tool.logistics import Connection, CorridorPolicy, TerrainGrid, metrics, route
from physical_factory_tool.modules import (
    Arrangement, ModuleError, allocation, arrangements, load_library, stacks,
)
from physical_factory_tool.refine import Candidate, better, pareto, rank
from physical_fixtures import LIBRARY, REPO, SIZE_M, chain_doc, context, raster, tiles

LIB = load_library(REPO / LIBRARY)
SHAPES = ((1, 1), (1, 2), (1, 3))


# --- modules -----------------------------------------------------------------------

def test_the_library_carries_the_tested_mk1_counts_as_unverified_geometry():
    counts = {b: t.machines_per_module for b, t in LIB.items()}
    assert counts["Build_SmelterMk1_C"] == 12 and counts["Build_ConstructorMk1_C"] == 8
    assert counts["Build_FoundryMk1_C"] == 3 and counts["Build_AssemblerMk1_C"] == 3
    assert all(t.geometry_status == "unverified" for t in LIB.values())


def test_whole_machines_follow_the_realization_rule():
    a = allocation("p", "Build_AssemblerMk1_C", 6.193548)
    assert a.machines == 7 and a.clock == pytest.approx(6.193548 / 7)
    assert allocation("p", "Build_AssemblerMk1_C", 23.999999976).machines == 24


def test_arrangements_span_banks_and_towers_within_the_declared_height():
    s = stacks((allocation("a", "Build_AssemblerMk1_C", 20.0),), LIB)   # 7 modules
    arr = arrangements(s, LIB, base_shapes=SHAPES, max_floors=8)
    assert [(a.footprint_east_F, a.footprint_north_F, a.heights) for a in arr] == [
        (4, 4, (7,)), (4, 8, (4, 3)), (4, 12, (3, 2, 2))]
    assert [a.floors for a in arrangements(s, LIB, base_shapes=SHAPES, max_floors=3)] == [3]
    assert arrangements(s, LIB, base_shapes=SHAPES, max_floors=2) == ()


def test_a_building_with_no_module_is_refused_not_invented():
    with pytest.raises(ModuleError, match="nothing invents a footprint"):
        stacks((allocation("r", "Build_OilRefinery_C", 2.0),), LIB)


def test_direct_and_stacked_do_not_share_a_complex():
    s = stacks((allocation("m", "Build_ManufacturerMk1_C", 1.0), allocation("a", "Build_AssemblerMk1_C", 3.0)), LIB)
    with pytest.raises(ModuleError, match="direct"):
        arrangements(s, LIB, base_shapes=SHAPES, max_floors=8)


# --- floors ---------------------------------------------------------------------------

def test_the_exact_floor_plan_puts_a_supplier_next_to_its_consumer():
    s = stacks((allocation("screw", "Build_ConstructorMk1_C", 8.0), allocation("rip", "Build_AssemblerMk1_C", 6.0)), LIB)
    arr = arrangements(s, LIB, base_shapes=((1, 1),), max_floors=8)[0]      # one column, 3 floors
    fp = arrange(s, arr, internal=[("screw", "rip", 300.0)], external=[("rip", 30.0), ("screw", 75.0)],
                 column_pitch_m=32, floor_pitch_m=12, exact_limit=1000)
    assert fp.exact
    floor_of = {(p, m): fl for _, fl, p, m in fp.slots}
    screw_floor = [fl for _, fl, p, _ in fp.slots if p == "screw"][0]
    rip_floors = sorted(fl for _, fl, p, _ in fp.slots if p == "rip")
    assert min(abs(screw_floor - f) for f in rip_floors) == 1
    assert sum(m for _, _, _, m in fp.slots) == 14 and floor_of
    heur = arrange(s, arr, internal=[("screw", "rip", 300.0)], external=[], column_pitch_m=32,
                   floor_pitch_m=12, exact_limit=1)
    assert not heur.exact


# --- corridors ------------------------------------------------------------------------

def _grid(passable=None, soft=None, z=None, n=32):
    z = np.zeros((n, n)) if z is None else z
    return TerrainGrid(n, n, 0.0, 0.0, 8.0, z, z, z,
                       np.ones((n, n), bool) if passable is None else passable,
                       np.zeros((n, n)) if soft is None else soft)


def _cpol(max_width=3):
    return CorridorPolicy(3, max_width, (100.0, 12.0, 8.0)[:max_width] if max_width <= 3 else (100.0,) * max_width,
                          .4, .6, .12, 1.0, .48, .8, .08, 4)


def _conn(cid, src, sink, lanes, rates):
    return Connection(cid, "x", "belt", ("complex", src), sink, tuple(lanes.items()), tuple(rates.items()))


RECTS = {"A": (2, 10, 4, 4), "B": (20, 10, 4, 4)}


def test_a_connection_is_routed_edge_to_edge():
    net = route(_grid(), RECTS, [_conn("c", "A", "B", {"s": 1}, {"s": 100.0})], _cpol())
    (c, path), = net.paths
    assert path and len(path) - 1 == 13                             # x=6 (east of A) to x=19 (west of B)
    assert path[0][0] == 6 and path[-1][0] == 19                    # just outside each footprint
    m = metrics(net, _cpol(), 8.0, ("s",))
    assert m.unserved == 0 and m.transport_item_m == pytest.approx(100.0 * (len(path) - 1) * 8)


def test_states_are_alternatives_so_their_lanes_are_not_added():
    conns = [_conn("p", "A", "B", {"fill": 2, "full": 0}, {"fill": 500.0, "full": 0.0}),
             _conn("q", "A", "B", {"fill": 0, "full": 2}, {"fill": 0.0, "full": 500.0})]
    net = route(_grid(), RECTS, conns, _cpol(max_width=1))
    assert all(p for _, p in net.paths)
    assert max(net.width(e) for e in net.loads) == 2                # 2 lanes, not 4
    both = [e for e, ld in net.loads.items() if ld.get("fill") and ld.get("full")]
    assert both, "alternative states must be able to share a 1 F corridor"
    summed = [_conn("p", "A", "B", {"s": 2}, {"s": 500.0}), _conn("q", "A", "B", {"s": 2}, {"s": 500.0})]
    net2 = route(_grid(), RECTS, summed, _cpol(max_width=1))
    shared = [e for e in net2.loads if net2.width(e) > 3]
    assert not shared                                                # 1 F holds 3 lanes: they split


def test_a_connection_that_cannot_find_room_is_unserved_not_forced():
    wall = np.ones((32, 32), bool)
    wall[:, 12] = False                                              # no data across the map
    net = route(_grid(passable=wall), RECTS, [_conn("c", "A", "B", {"s": 1}, {"s": 10.0})], _cpol())
    assert metrics(net, _cpol(), 8.0, ("s",)).unserved == 1
    too_big = route(_grid(), RECTS, [_conn("c", "A", "B", {"s": 10}, {"s": 2700.0})], _cpol())
    assert not too_big.paths[0][1]                                   # 10 lanes > 3 F x 3


def test_reuse_is_preferred_over_new_ground():
    conns = [_conn("a", "A", "B", {"s": 1}, {"s": 200.0}), _conn("b", "A", "B", {"s": 1}, {"s": 100.0})]
    net = route(_grid(), RECTS, conns, _cpol())
    assert metrics(net, _cpol(), 8.0, ("s",)).shared_edges > 0


def test_a_narrow_lane_crosses_wet_ground_that_blocks_a_platform():
    n = SIZE_M + 1
    water = np.zeros((n, n), np.uint8)
    water[:, 100:140] = 1
    t = tiles(raster(water=water))
    blocked = mf.blocked_tiles(t, allowed_provenance=(1,), exclude_water=True)
    assert blocked[:, 13:17].all()
    g = TerrainGrid(t.nx, t.ny, 0, 0, 8, t.tile_min_m, t.tile_max_m, t.tile_mean_m,
                    mf.passable_tiles(t), mf.soft_fraction(t))
    net = route(g, RECTS, [_conn("c", "A", "B", {"s": 1}, {"s": 10.0})], _cpol())
    assert net.paths[0][1]


# --- the pipeline -----------------------------------------------------------------------

def _run(doc=None, ctx=None, **kw):
    doc = doc or chain_doc()
    inp = parse_inputs(doc)
    return engine.run(inp, ctx or context(points=[(40.0, 40.0)], placement__restarts=2), **kw)


@pytest.fixture(scope="module")
def chain():
    p = _run()
    return p, engine.record(p)


def test_a_chain_is_placed_feasibly_on_the_grid(chain):
    p, rec = chain
    assert rec["feasible"] and rec["incumbent"]["metrics"]["unserved"] == 0
    rows = p.result.incumbent.rows
    assert np.all(rows[:, :4] == np.round(rows[:, :4]))
    assert np.all(rows[:, 0] >= 0) and np.all(rows[:, 0] + rows[:, 2] <= 32)
    a, b = rows
    gap = 1
    assert (a[0] + a[2] + gap <= b[0] or b[0] + b[2] + gap <= a[0]
            or a[1] + a[3] + gap <= b[1] or b[1] + b[3] + gap <= a[1])


def test_the_export_and_accessories_are_reported_not_routed(chain):
    _, rec = chain
    assert [r["sink_kind"] for r in rec["not_routed"]] == ["export"]


def test_every_exported_row_names_the_candidate_its_metrics_describe(chain):
    _, rec = chain
    inc = rec["incumbent"]
    cid = inc["candidate_id"]
    rows = inc["complexes"] + inc["corridors"] + inc["connections"]
    assert rows and {r["candidate_id"] for r in rows} == {cid}
    m = inc["metrics"]
    assert m["corridor_length_m"] == 8 * len(inc["corridors"])
    assert m["corridor_tiles"] == len({tuple(t) for c in inc["corridors"] for t in c["strip_tiles"]})
    assert m["production_foundations"] == sum(c["foundations"] for c in inc["complexes"])
    assert m["transport_item_m"] == pytest.approx(sum(
        max(c["rate_per_min"].values()) * c["routed_m"] for c in inc["connections"] if not c["ingress"]))
    json.dumps(rec)                                      # serialisable as is


def test_machines_are_allocated_exactly(chain):
    _, rec = chain
    got = {}
    for c in rec["incumbent"]["complexes"]:
        for a in c["allocations"]:
            got[a["process_id"]] = got.get(a["process_id"], 0) + a["machines"]
    assert got == {"smelt": 8, "plate": 8}


def test_the_incumbent_is_never_replaced_by_a_worse_candidate(chain):
    p, _ = chain
    r = p.result
    start = r.evaluated[0]
    assert rank(r.incumbent) <= rank(start)
    by_id = {c.candidate_id: c for c in r.evaluated}
    accepted = [by_id[k] for _, _, k, _ in r.accepted]
    assert all(better(b, a) for a, b in zip([start] + accepted, accepted))
    # nothing rejected outranks the final incumbent
    assert all(not better(by_id[k], r.incumbent) for _, _, k, _, _ in r.rejected)


def test_the_same_seed_gives_the_same_record(chain):
    _, rec = chain
    again = engine.record(_run())
    assert json.dumps(rec, sort_keys=True, default=str) == json.dumps(again, sort_keys=True, default=str)


def test_a_locked_complex_never_moves():
    doc = chain_doc()
    doc["locked"] = [{"complex_id": "smelt", "x": 20, "y": 20, "east_F": 4, "north_F": 4}]
    p = _run(doc)
    row = p.result.incumbent.rows[0]
    assert tuple(row[:4]) == (20, 20, 4, 4)
    assert all(tuple(c.rows[0, :4]) == (20, 20, 4, 4) for c in p.result.evaluated)


def test_alternatives_are_non_dominated(chain):
    p, _ = chain
    keys = ("transport_item_m", "ingress_item_m", "corridor_tiles", "production_foundations")
    alts = pareto(p.result.evaluated, keys)
    for a in alts:
        va = [a.metrics[k] for k in keys]
        for b in p.result.evaluated:
            if b.feasible:
                vb = [b.metrics[k] for k in keys]
                assert not (all(x <= y for x, y in zip(vb, va)) and any(x < y for x, y in zip(vb, va)))


def test_no_room_is_reported_as_a_search_failure():
    n = SIZE_M + 1
    water = np.ones((n, n), np.uint8)
    p = _run(ctx=context(tiles(raster(water=water)), placement__restarts=1))
    rec = engine.record(p)
    assert not rec["feasible"] and "not proof" in rec["placement_note"]


def test_an_objective_is_declared_never_defaulted():
    with pytest.raises(engine.PhysicalPlanError, match="never defaulted"):
        context(objective__terms=[])


def test_an_unbalanced_document_is_refused_before_placement():
    doc = chain_doc()
    doc["flows"][2]["rate_per_min"]["steady"] = 1.0
    with pytest.raises(engine.PhysicalPlanError, match="material balance"):
        _run(doc)


# --- PR #17 review fixes (2026-12-03) --------------------------------------------------

def test_an_edge_keeps_the_peak_of_states_a_later_connection_does_not_carry():
    """A connection in `full` only must not shrink an edge sized for `filling`."""
    conns = [_conn("fill", "A", "B", {"filling": 6}, {"filling": 1620.0}),
             _conn("full", "A", "B", {"full": 1}, {"full": 100.0})]
    net = route(_grid(), RECTS, conns, _cpol())
    for e, ld in net.loads.items():
        k = math.ceil(max(ld.values()) / 3)
        assert all(len(net.strips[e]) == 2 * k for _ in [0]), (e, ld)
    shared = [e for e, ld in net.loads.items() if ld.get("filling") and ld.get("full")]
    assert shared and all(len(net.strips[e]) == 4 for e in shared)   # 2 F wide, 2 tiles long


def test_complexes_one_foundation_apart_are_joined_across_their_gap():
    rects = {"A": (2, 2, 4, 4), "B": (7, 2, 4, 4)}
    one = route(_grid(), rects, [_conn("c", "A", "B", {"s": 1}, {"s": 100.0})], _cpol())
    (c, path), = one.paths
    assert len(path) == 2 and all(t[0] == 6 for t in path)            # one edge along the gap
    m = metrics(one, _cpol(), 8.0, ("s",))
    assert m.transport_item_m == pytest.approx(800.0) and m.corridor_tiles == 2
    # a 1 F gap holds 3 lanes; 10 lanes cannot cross it and nothing wider fits around
    ten = route(_grid(), rects, [_conn("c", "A", "B", {"s": 10}, {"s": 2700.0})], _cpol())
    assert not ten.paths[0][1]


def test_the_footprint_is_the_union_of_the_current_strips():
    """A widened edge may shift its strip, and the tiles it leaves are no longer
    reserved. Seeded terrain found by search (2026-12-03) on which the strip
    holding tile (6, 5) shifts away when a later connection widens its edge; a
    footprint that only grows would still count (6, 5)."""
    n = 14
    rng = np.random.default_rng(0)
    lo = -np.round(rng.uniform(0, 14, (n, n)) * (rng.random((n, n)) < .25))
    z = np.zeros((n, n))
    soft = (rng.random((n, n)) < .2).astype(float)
    grid = TerrainGrid(n, n, 0.0, 0.0, 8.0, lo, z, z, np.ones((n, n), bool), soft)
    conns = [_conn(c, "A", "B", {"s": k}, {"s": 270.0 * k}) for c, k in (("a", 4), ("b", 3), ("c", 2))]
    net = route(grid, {"A": (1, 5, 3, 3), "B": (10, 5, 3, 3)}, conns, _cpol())
    assert all(p for _, p in net.paths)
    assert net.footprint == set().union(*net.strips.values())
    assert (6, 5) not in net.footprint


def _cand(cid, feasible, unserved, objective):
    return Candidate(cid, "t", np.zeros((1, 10)), None, {"unserved": unserved}, feasible, (), objective)


def test_a_feasible_repair_replaces_an_infeasible_incumbent_whatever_its_score():
    bad = _cand("start", False, 1, 100.0)
    fixed = _cand("m1", True, 0, 500.0)
    assert better(fixed, bad) and not better(bad, fixed)
    assert better(_cand("m2", False, 0, 900.0), bad)                 # fewer unserved first
    assert not better(_cand("m3", True, 0, 500.0), fixed)            # equal footing: strict objective
    assert better(_cand("m4", True, 0, 499.0), fixed)


def test_a_partial_module_may_take_any_floor():
    """17 constructors = modules of 8, 8, 1 on columns of heights (2, 1): with
    170/min external traffic at 12 m, the 1-machine module goes upstairs
    (index 120), not the full one (960)."""
    s = stacks((allocation("c", "Build_ConstructorMk1_C", 17.0),), LIB)
    arr = Arrangement(2, 1, (2, 1), 8, 4, False)
    fp = arrange(s, arr, internal=[], external=[("c", 170.0)], column_pitch_m=32, floor_pitch_m=12,
                 exact_limit=1000)
    assert fp.external == pytest.approx(120.0)
    assert {m for col, fl, _, m in fp.slots if fl == 1} == {1}

