"""The physical engine's pipeline and its `physical-plan/1` record (reframe A21).

    physical-inputs/1 --parse--> balance check (per state) --> grouping (declared)
      --> module stacks --> arrangements (policy bounds) --> floor plans
      --> footprint candidates on terrain (build_surface_tool.module_footprints)
      --> placement (seeded) or a declared start --> corridors --> joint refinement
      --> physical-plan/1

Inputs arrive already decided by their authorities: production by the
factory planner (via physical-inputs/1), terrain by the world extraction, the
module library and policy as data. The engine reports; it does not choose a
grouping, a factory style or an objective. The objective is the policy's
declared profile, every metric is reported on its own, and the non-dominated
alternatives are returned beside the incumbent (A21.5).

Every complex row, corridor edge and connection in the record carries the
same `candidate_id`, the one the metrics describe. That closes the
prototype's export defect, where the exported layout and lanes described a
different candidate from the one selected (A21.6).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from build_surface_tool import module_footprints as mf

from . import conservation, grouping as grp
from .contracts import PLAN_SCHEMA, PhysicalInputError, PhysicalInputs
from .floors import FloorPlan, arrange
from .logistics import Connection, CorridorPolicy, TerrainGrid
from .modules import Arrangement, arrangements, stacks
from .placement import COLS, PlacementPolicy, PlacementProblem, place
from .refine import Candidate, Objective, RefineResult, evaluate, pareto, refine

ENGINE_VERSION = "physical_factory_tool 0.1 (reframe A21)"


class PhysicalPlanError(ValueError):
    """The engine cannot proceed as declared; refused by name."""


def _need(d: dict, keys: tuple[str, ...], where: str) -> None:
    missing = [k for k in keys if k not in d]
    if missing:
        raise PhysicalPlanError(f"policy {where}: missing {missing}")


@dataclass(frozen=True)
class Policy:
    policy_id: str
    surface: dict
    base_shapes: tuple[tuple[int, int], ...]
    max_floors: int
    floors: dict
    placement: PlacementPolicy
    corridor: dict
    objective: Objective
    rounds: int
    moves_per_complex: int
    pareto_metrics: tuple[str, ...]
    raw: dict


def parse_policy(doc: dict) -> Policy:
    _need(doc, ("policy_id", "production_surface", "arrangement", "floors", "placement", "corridor",
                "objective", "refine", "pareto_metrics"), "")
    _need(doc["production_surface"], ("allowed_provenance", "exclude_water", "socket_exclusion_radius_m",
                                      "max_relief_m", "min_terrain_m", "platform_clearance_m",
                                      "platform_round_up_to_m"), "production_surface")
    _need(doc["arrangement"], ("base_shapes", "max_floors"), "arrangement")
    _need(doc["floors"], ("column_pitch_m", "floor_pitch_m", "exact_limit"), "floors")
    pfields = PlacementPolicy.__dataclass_fields__
    _need(doc["placement"], tuple(pfields), "placement")
    _need(doc["corridor"], ("max_width_F", "width_relief_allowance_m", "relief_weight", "soft_weight",
                            "new_tile_weight", "base_step", "shared_step", "reserved_step",
                            "elevation_weight", "port_candidates"), "corridor")
    obj = doc["objective"]
    _need(obj, ("objective_id", "terms"), "objective")
    if not obj["terms"]:
        raise PhysicalPlanError("policy objective has no terms: an objective is declared, never defaulted")
    if len(doc["corridor"]["width_relief_allowance_m"]) != doc["corridor"]["max_width_F"]:
        raise PhysicalPlanError("corridor.width_relief_allowance_m needs one entry per width up to max_width_F")
    return Policy(
        policy_id=doc["policy_id"], surface=doc["production_surface"],
        base_shapes=tuple(tuple(s) for s in doc["arrangement"]["base_shapes"]),
        max_floors=int(doc["arrangement"]["max_floors"]), floors=doc["floors"],
        placement=PlacementPolicy(**{k: doc["placement"][k] for k in pfields}),
        corridor=doc["corridor"],
        objective=Objective(obj["objective_id"], tuple((t["metric"], float(t["weight"]), t["unit"])
                                                         for t in obj["terms"])),
        rounds=int(doc["refine"]["rounds"]), moves_per_complex=int(doc["refine"]["moves_per_complex"]),
        pareto_metrics=tuple(doc["pareto_metrics"]), raw=doc)


@dataclass(frozen=True)
class Context:
    """What the joint supplies beside the inputs: terrain tiles for the
    region, the exclusion points (resource sockets) and the parsed library."""
    tiles: mf.TileTerrain
    exclusion_points: tuple[tuple[float, float], ...]
    library: dict
    policy: Policy
    library_path: str
    policy_path: str


@dataclass
class Prepared:
    inputs: PhysicalInputs
    balance: conservation.BalanceReport
    grouping: grp.Grouping
    stacks: dict            # complex -> tuple[ModuleStack]
    arrangements: dict      # complex -> tuple[Arrangement]
    floorplans: dict        # complex -> tuple[FloorPlan | None]
    problem: PlacementProblem
    terrain: TerrainGrid
    connections: list
    not_routed: list        # (flow piece, reason)
    corridor_policy: CorridorPolicy
    reserved: np.ndarray


def _rect_row(tiles: mf.TileTerrain, rule: mf.PlatformRule, x, y, w, h, arr) -> np.ndarray:
    lo = tiles.tile_min_m[y:y + h, x:x + w]
    hi = tiles.tile_max_m[y:y + h, x:x + w]
    mean = tiles.tile_mean_m[y:y + h, x:x + w]
    top = float(rule.top(np.array([np.nanmax(hi)]))[0])
    border = np.ones((h, w), bool)
    if h > 2 and w > 2:
        border[1:-1, 1:-1] = False
    return np.array([x, y, w, h, top, np.nanmax(hi) - np.nanmin(lo), top - np.nanmean(mean),
                     top - np.nanmin(lo), top - np.nanmean(mean[border]), arr], dtype=float)


def prepare(inputs: PhysicalInputs, ctx: Context) -> Prepared:
    pol = ctx.policy
    bal = conservation.check(inputs)
    if not bal.ok:
        raise PhysicalPlanError("material balance fails: " + "; ".join(
            f"[{v.state_id}] {v.where}: {v.message}" for v in bal.violations[:8]))
    g = grp.resolve(inputs, inputs.grouping)
    ids = tuple(c.complex_id for c in g.complexes)
    ix = {c: i for i, c in enumerate(ids)}
    flow_ends = {f.flow_id: f for f in inputs.flows}

    stk, arrs, fps = {}, {}, {}
    for c in g.complexes:
        s = stacks(c.allocations, ctx.library)
        a = arrangements(s, ctx.library, base_shapes=pol.base_shapes, max_floors=pol.max_floors)
        if not a:
            raise PhysicalPlanError(f"{c.complex_id}: no arrangement within the policy bounds "
                                    f"({pol.base_shapes}, max {pol.max_floors} floors)")
        stk[c.complex_id], arrs[c.complex_id] = s, a
        internal, external = [], {}
        for p in g.flows:
            src_in = (not p.from_ingress) and p.source == c.complex_id
            dst_in = p.sink == c.complex_id
            f = flow_ends[p.flow_id]
            if src_in and dst_in:
                internal.append((f.source.id, f.sink.id, p.envelope))
            elif src_in:
                external[f.source.id] = external.get(f.source.id, 0.0) + p.envelope
            elif dst_in:
                external[f.sink.id] = external.get(f.sink.id, 0.0) + p.envelope
        plans = []
        for arr in a:
            if arr.direct:
                plans.append(None)
                continue
            plans.append(arrange(s, arr, internal=internal, external=sorted(external.items()),
                                 column_pitch_m=float(pol.floors["column_pitch_m"]),
                                 floor_pitch_m=float(pol.floors["floor_pitch_m"]),
                                 exact_limit=int(pol.floors["exact_limit"])))
        fps[c.complex_id] = tuple(plans)

    tiles = ctx.tiles
    sp = pol.surface
    disks = mf.exclusion_disks(tiles, list(ctx.exclusion_points), float(sp["socket_exclusion_radius_m"]))
    blocked = mf.blocked_tiles(tiles, allowed_provenance=tuple(sp["allowed_provenance"]),
                               exclude_water=bool(sp["exclude_water"]), extra_vertex_mask=disks)
    rule = mf.PlatformRule(float(sp["platform_clearance_m"]), float(sp["platform_round_up_to_m"]))
    cache: dict = {}
    cands = []
    for cid in ids:
        rows = []
        for k, arr in enumerate(arrs[cid]):
            key = (arr.footprint_east_F, arr.footprint_north_F)
            if key not in cache:
                cache[key] = mf.footprint_candidates(
                    tiles, *key, max_relief_m=float(sp["max_relief_m"]), blocked=blocked, rule=rule,
                    min_terrain_m=sp["min_terrain_m"])
            base = cache[key]
            rows.append(np.column_stack([base, np.full(len(base), k)]))
        cands.append(np.concatenate(rows) if rows else np.zeros((0, len(COLS))))

    locked = [None] * len(ids)
    for lk in inputs.locked:
        if lk.complex_id not in ix:
            raise PhysicalPlanError(f"locked complex {lk.complex_id!r} is not in the grouping")
        i = ix[lk.complex_id]
        match = [k for k, a in enumerate(arrs[lk.complex_id])
                 if {(a.footprint_east_F, a.footprint_north_F), (a.footprint_north_F, a.footprint_east_F)}
                 & {(lk.east_F, lk.north_F)}]
        if not match:
            raise PhysicalPlanError(f"locked {lk.complex_id}: footprint {lk.east_F}x{lk.north_F} F is not "
                                    "an arrangement its modules can take under the policy")
        locked[i] = _rect_row(tiles, rule, lk.x, lk.y, lk.east_F, lk.north_F, match[0])

    f = tiles.grid.foundation_m
    W = np.zeros((len(ids), len(ids)))
    ingress_pts = {gi.ingress_id: gi for gi in inputs.ingress}
    ing = [[] for _ in ids]
    connections, not_routed = [], []
    for p in g.flows:
        if p.sink is None:
            not_routed.append((p, f"local accessory ({p.sink_kind}); not routed"))
            continue
        if p.internal:
            continue
        cap = inputs.capacity(p.carrier)
        lanes = tuple((s, math.ceil(r / cap - 1e-9)) for s, r in p.rate_per_min if r > 0)
        if p.from_ingress:
            gi = ingress_pts.get(p.source)
            if gi is None:
                not_routed.append((p, "import with no location; not routed"))
                continue
            src = ("point", gi.east_m, gi.north_m)
            ing[ix[p.sink]].append(((gi.east_m - tiles.east0_m) / f, (gi.north_m - tiles.north0_m) / f,
                                    p.envelope))
        else:
            src = ("complex", p.source)
            W[ix[p.source], ix[p.sink]] += p.envelope
            W[ix[p.sink], ix[p.source]] += p.envelope
        connections.append(Connection(f"{p.flow_id}:{p.source}->{p.sink}", p.item_id, p.carrier, src,
                                      p.sink, lanes, p.rate_per_min))
    belt_cap = inputs.capacity("belt") if any(c == "belt" for c, _, _ in inputs.carriers) else 1.0
    prob = PlacementProblem(
        complex_ids=ids, candidates=tuple(cands),
        floors=tuple(tuple(a.floors for a in arrs[c]) for c in ids),
        floor_index=tuple(tuple(0.0 if fp is None else fp.index for fp in fps[c]) for c in ids),
        weight=W, ingress=tuple(tuple(x) for x in ing), capacity=belt_cap, locked=tuple(locked))
    cp = pol.corridor
    cpol = CorridorPolicy(
        lanes_per_foundation=inputs.lanes_per_foundation, max_width_F=int(cp["max_width_F"]),
        width_relief_allowance_m=tuple(cp["width_relief_allowance_m"]),
        relief_weight=float(cp["relief_weight"]), soft_weight=float(cp["soft_weight"]),
        new_tile_weight=float(cp["new_tile_weight"]), base_step=float(cp["base_step"]),
        shared_step=float(cp["shared_step"]), reserved_step=float(cp["reserved_step"]),
        elevation_weight=float(cp["elevation_weight"]), port_candidates=int(cp["port_candidates"]))
    terrain = TerrainGrid(tiles.nx, tiles.ny, tiles.east0_m, tiles.north0_m, f, tiles.tile_min_m,
                          tiles.tile_max_m, tiles.tile_mean_m, mf.passable_tiles(tiles, disks),
                          mf.soft_fraction(tiles))
    reserved = np.zeros((tiles.ny, tiles.nx), dtype=bool)
    for x, y in inputs.reserved_tiles:
        if not (0 <= x < tiles.nx and 0 <= y < tiles.ny):
            raise PhysicalInputError(f"reserved tile {(x, y)} outside the region")
        reserved[y, x] = True
    return Prepared(inputs, bal, g, stk, arrs, fps, prob, terrain, connections, not_routed, cpol, reserved)


def start_rows(prep: Prepared, layout: dict[str, tuple[int, int, int, int]]) -> np.ndarray:
    """A declared starting layout (complex -> x, y, east_F, north_F), e.g. a
    previous plan or the research incumbent. Its terrain statistics are
    recomputed here; it must match an allowed arrangement."""
    rows = []
    for i, cid in enumerate(prep.problem.complex_ids):
        if cid not in layout:
            raise PhysicalPlanError(f"start layout has no position for {cid}")
        x, y, w, h = layout[cid]
        c = prep.problem.candidates[i]
        hit = np.where((c[:, 0] == x) & (c[:, 1] == y) & (c[:, 2] == w) & (c[:, 3] == h))[0]
        if not len(hit):
            raise PhysicalPlanError(f"start layout puts {cid} at {(x, y, w, h)}, which is not a "
                                    "qualifying candidate under the policy")
        rows.append(c[hit[0]])
    return np.array(rows)


@dataclass
class PhysicalPlan:
    prep: Prepared
    result: RefineResult | None
    placement_note: str
    alternatives: list
    context: Context


def run(inputs: PhysicalInputs, ctx: Context, *, layout: dict | None = None,
        refine_rounds: int | None = None) -> PhysicalPlan:
    prep = prepare(inputs, ctx)
    pol = ctx.policy
    if layout is not None:
        rows = start_rows(prep, layout)
        note = "declared start layout"
    else:
        pr = place(prep.problem, pol.placement, inputs.seed)
        if pr.rows is None:
            return PhysicalPlan(prep, None, f"no complete placement in {pr.trials} seeded trials; "
                                f"last failure: {', '.join(pr.failed_complexes)} found no room "
                                "(a search failure, not proof that none exists)", [], ctx)
        rows = pr.rows
        note = f"seeded placement: {pr.complete_trials}/{pr.trials} trials complete, best proxy cost {pr.cost:.6g}"
    states = inputs.state_ids
    start = evaluate("start", note, rows, prep.problem, prep.terrain, prep.connections,
                     prep.corridor_policy, pol.objective, states, pol.placement.gap_F, prep.reserved)
    rounds = pol.rounds if refine_rounds is None else refine_rounds
    res = refine(start, prep.problem, pol.placement, prep.terrain, prep.connections,
                 prep.corridor_policy, pol.objective, states, rounds=rounds,
                 moves_per_complex=pol.moves_per_complex, reserved=prep.reserved)
    alts = pareto(res.evaluated, pol.pareto_metrics)
    return PhysicalPlan(prep, res, note, alts, ctx)


# --- the record ----------------------------------------------------------------

def _complex_rows(plan: PhysicalPlan, cand: Candidate) -> list[dict]:
    prep, tiles = plan.prep, plan.context.tiles
    f = tiles.grid.foundation_m
    out = []
    for i, cid in enumerate(prep.problem.complex_ids):
        r = cand.rows[i]
        arr: Arrangement = prep.arrangements[cid][int(r[9])]
        fp: FloorPlan | None = prep.floorplans[cid][int(r[9])]
        cx = prep.grouping.complex(cid)
        out.append({
            "candidate_id": cand.candidate_id, "complex_id": cid,
            "allocations": [{"process_id": a.process_id, "building_id": a.building_id,
                             "machine_equivalents": a.machine_equivalents, "machines": a.machines,
                             "clock": a.clock} for a in cx.allocations],
            "machines": cx.machines,
            "stacks": [{"process_id": s.process_id, "module_type_id": s.module_type_id,
                        "modules": s.modules, "machines": s.machines,
                        "utilisation": s.utilisation} for s in prep.stacks[cid]],
            "arrangement": {"label": arr.label, "columns_east": arr.columns_east,
                            "columns_north": arr.columns_north, "heights": list(arr.heights),
                            "floors": arr.floors, "modules": arr.modules, "direct": arr.direct},
            "tile": {"x": int(r[0]), "y": int(r[1]), "east_F": int(r[2]), "north_F": int(r[3])},
            "east_m": tiles.east0_m + r[0] * f, "north_m": tiles.north0_m + r[1] * f,
            "foundations": int(r[2] * r[3]),
            "platform_top_m": float(r[4]), "relief_m": float(r[5]),
            "mean_support_m": float(r[6]), "max_support_m": float(r[7]), "edge_support_m": float(r[8]),
            "locked": prep.problem.locked[i] is not None,
            "floor_plan": None if fp is None else {
                "exact": fp.exact, "index": fp.index, "horizontal": fp.horizontal,
                "vertical": fp.vertical, "external": fp.external,
                "slots": [{"column": c, "floor": fl, "process_id": p, "machines": m}
                          for c, fl, p, m in fp.slots]},
        })
    return out


def _corridor_rows(plan: PhysicalPlan, cand: Candidate) -> list[dict]:
    t = plan.context.tiles
    f = t.grid.foundation_m
    lanes = plan.prep.corridor_policy.lanes_per_foundation
    out = []
    for (a, b), loads in sorted(cand.network.loads.items()):
        w = max(loads.values())
        out.append({"candidate_id": cand.candidate_id,
                    "a": list(a), "b": list(b),
                    "east1_m": t.east0_m + (a[0] + .5) * f, "north1_m": t.north0_m + (a[1] + .5) * f,
                    "east2_m": t.east0_m + (b[0] + .5) * f, "north2_m": t.north0_m + (b[1] + .5) * f,
                    "lanes_by_state": dict(sorted(loads.items())), "lanes": w,
                    "width_F": math.ceil(w / lanes), "class": "primary" if w >= lanes else "secondary",
                    "strip_tiles": sorted(list(x) for x in cand.network.strips[(a, b)])})
    return out


def _connection_rows(cand: Candidate, foundation_m: float) -> list[dict]:
    return [{"candidate_id": cand.candidate_id, "connection_id": c.connection_id,
             "item_id": c.item_id, "carrier": c.carrier,
             "source": c.source[1] if c.source[0] == "complex" else
             {"east_m": c.source[1], "north_m": c.source[2]},
             "ingress": c.is_ingress, "sink": c.sink,
             "rate_per_min": dict(c.rates), "lanes": dict(c.lanes),
             "served": bool(p), "routed_m": (len(p) - 1) * foundation_m if p else None}
            for c, p in cand.network.paths]


def _jsonable(m: dict) -> dict:
    return {k: (float(v) if isinstance(v, (np.floating, float)) else v) for k, v in m.items()}


def record(plan: PhysicalPlan) -> dict:
    """physical-plan/1. One incumbent, its alternatives, the log, the checks."""
    prep, ctx, inp = plan.prep, plan.context, plan.prep.inputs
    f = ctx.tiles.grid.foundation_m
    from .grouping import metrics as gmetrics
    gm = gmetrics(prep.grouping, ctx.library)
    base = {
        "schema": PLAN_SCHEMA,
        "engine": ENGINE_VERSION,
        "inputs_digest": inp.digest,
        "source": {"kind": inp.source_kind, "label": inp.source_label, "digest": inp.source_digest},
        "world": {"world_extract_id": inp.world_extract_id, "world_config_id": inp.world_config_id},
        "grid": inp.grid, "region": inp.region,
        "policy": {"path": ctx.policy_path, "policy_id": ctx.policy.policy_id,
                   "objective": {"objective_id": ctx.policy.objective.objective_id,
                                 "terms": [{"metric": m, "weight": w, "unit": u}
                                           for m, w, u in ctx.policy.objective.terms]}},
        "module_library": ctx.library_path,
        "seed": inp.seed,
        "operating_states": [{"state_id": s, "description": d} for s, d in inp.states],
        "balance": {"ok": prep.balance.ok,
                    "utilisation": [{"state_id": s, "process_id": p, "utilisation": u}
                                    for s, p, u in prep.balance.utilisation]},
        "grouping": {"split_flow_rule": prep.grouping.split_flow_rule,
                     "machine_delta": dict(prep.grouping.machine_delta),
                     "production_change_required": prep.grouping.production_change_required,
                     "metrics": gm.__dict__},
        "not_routed": [{"flow_id": p.flow_id, "item_id": p.item_id, "source": p.source,
                        "sink_kind": p.sink_kind, "reason": r} for p, r in plan.prep.not_routed],
        "unverified": [
            "module geometry, ports and floor pitch (construction_modules.csv status columns)",
            "foundation-grid origin (declared, not calibrated in game)",
            "2.5D heightfield: no collision or overhang validation",
            "corridors are reservations, not conveyor designs",
        ],
        "placement_note": plan.placement_note,
    }
    if plan.result is None:
        base.update({"feasible": False, "incumbent": None, "alternatives": [], "log": {}})
        return base
    inc = plan.result.incumbent
    base.update({
        "feasible": inc.feasible,
        "infeasible_reasons": list(inc.infeasible_reasons),
        "incumbent": {
            "candidate_id": inc.candidate_id, "origin": inc.origin,
            "objective": inc.objective, "metrics": _jsonable(inc.metrics),
            "complexes": _complex_rows(plan, inc),
            "corridors": _corridor_rows(plan, inc),
            "connections": _connection_rows(inc, f),
        },
        "alternatives": [{"candidate_id": c.candidate_id, "origin": c.origin, "objective": c.objective,
                          "metrics": _jsonable(c.metrics),
                          "complexes": [{"complex_id": cid, "x": int(c.rows[i, 0]), "y": int(c.rows[i, 1]),
                                         "east_F": int(c.rows[i, 2]), "north_F": int(c.rows[i, 3])}
                                        for i, cid in enumerate(prep.problem.complex_ids)]}
                         for c in plan.alternatives],
        "log": {"accepted": [{"round": r, "complex_id": c, "candidate_id": k, "objective": o}
                             for r, c, k, o in plan.result.accepted],
                "rejected": [{"round": r, "complex_id": c, "candidate_id": k, "objective": o, "reason": why}
                             for r, c, k, o, why in plan.result.rejected],
                "evaluated": len(plan.result.evaluated)},
    })
    return base
