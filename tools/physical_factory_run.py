#!/usr/bin/env python3
"""Physical factory engineering: factory-plan/1 -> physical-inputs/1 -> physical-plan/1.

Site-planner reframe A21. A joint at tools/ root (like factory_run): it
composes the authorities and adds no calculation of its own.

    production   the factory planner's `factory-plan/1` (factory_run), never
                 re-solved: recipe use, deliveries, socket draws, by-products
    recipes      `gamedata` under the plan's own `scenario.Scenario` (R/P/E and
                 rounding have one owner), for per-recipe item rates
    sockets      `site_card.load_sockets` (the one socket reader), for where each
                 extracted socket is and what it yields in the plan's world config
    marks        `progression.availability`: lanes are counted at the highest
                 belt and pipe mark the playthrough owns (reframe A15.2 B2, the
                 lane-count rule of `progression.infrastructure.belt_for`)
    modules      `progression.availability.building_recipe_owned`: can the
                 module (a blueprint designer) be built in this playthrough
    physical     `physical_factory_tool`: grouping, modules, terrain, placement,
                 corridors, joint refinement (imports no production package)

Turning a plan into flows needs one reading that the plan does not state:
which producer of an item feeds which consumer. Declared, never defaulted
(`flow_allocation`). The only rule so far is `proportional`: every source of an
item supplies every sink of it in proportion, the choice-free reading of an
item balance, as reframe A6 shares draws where the solve is indifferent. Raw
items come from the plan's extracted sockets (ingress at the socket), from a
declared site supply or pumped water (imports, not located). Deliveries are
exports, and whatever is left over is a by-product sent to the sink: local
accessories, not routed.

The physical declarations are their own small document,
`physical-declarations/1`, every key required:

    schema              "physical-declarations/1"
    label               free text
    world_extract_id    the world extraction whose terrain the region is on (a manifest
                        under planning_data/world/manifests/); the plan's world config
                        says which resource sits on each socket, not which terrain
    grid, region        as physical-inputs/1
    flow_allocation     "proportional"
    lanes_per_foundation  belts per foundation of corridor width (an assumption: 3)
    grouping            null or a declared grouping (physical_factory_tool.grouping)
    locked, reserved_tiles, seed
    policy, module_library   repo-relative paths

CLI:

    uv run python tools/physical_factory_run.py --factory-plan plan.json \\
        --declarations decl.json [--write-inputs inputs.json] [--export out.json] [--svg out.svg]
    uv run python tools/physical_factory_run.py --inputs physical-inputs.json [--layout layout.json] ...
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
for sub in ("production_adapter", "progression", "realization", "build_surface_tool",
            "physical_factory_tool"):
    p = str(REPO / "tools" / sub / "src")
    if p not in sys.path:
        sys.path.insert(0, p)
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))

from production_adapter import Scenario, load  # noqa: E402
from progression import availability, playthrough  # noqa: E402
from progression.availability import building_recipe_owned  # noqa: E402

import site_card  # noqa: E402
from physical_factory_tool import parse_inputs  # noqa: E402
from physical_factory_tool import plan as engine  # noqa: E402
from physical_factory_tool.modules import load_library  # noqa: E402
from physical_factory_tool.render import render_svg  # noqa: E402
from physical_factory_tool.world import load_context  # noqa: E402

DECL_SCHEMA = "physical-declarations/1"
DECL_KEYS = ("schema", "label", "world_extract_id", "grid", "region", "flow_allocation", "lanes_per_foundation",
             "grouping", "locked", "reserved_tiles", "seed", "policy", "module_library")
FLOW_ALLOCATIONS = ("proportional",)
STATE = "steady"
TOL = 1e-6


class PhysicalRunError(ValueError):
    """The plan or declarations cannot be turned into physical inputs as declared."""


def _keys(where, obj, keys):
    missing = [k for k in keys if k not in obj]
    unknown = sorted(set(obj) - set(keys))
    if missing or unknown:
        raise PhysicalRunError(f"{where}: missing {missing}, unknown {unknown}")


def _state(inputs: dict):
    pt = inputs["playthrough"]
    return playthrough(REPO, through_tier=pt["through_tier"], milestones=pt["milestones"],
                       research=pt["research"], alternates=pt["alternates"])


def inputs_from_plan(plan: dict, decl: dict, repo: pathlib.Path = REPO) -> dict:
    """A physical-inputs/1 document from a factory-plan/1 and the declarations."""
    if plan.get("schema") != "factory-plan/1":
        raise PhysicalRunError(f"expected a factory-plan/1, got {plan.get('schema')!r}")
    _keys("declarations", decl, DECL_KEYS)
    if decl["schema"] != DECL_SCHEMA:
        raise PhysicalRunError(f"declarations schema {decl['schema']!r} is not {DECL_SCHEMA!r}")
    if decl["flow_allocation"] not in FLOW_ALLOCATIONS:
        raise PhysicalRunError(f"flow_allocation {decl['flow_allocation']!r} not in {FLOW_ALLOCATIONS}; "
                               "it is declared, never defaulted")
    pin = plan["inputs"]
    scenario = Scenario(**pin["scenario"])
    data = load(repo).with_scenario(scenario)
    avail = availability(repo, _state(pin))

    processes, supply, demand = [], {}, {}
    for use in plan["recipes"]:
        rid, eq = use["recipe_id"], float(use["machine_equivalents"])
        if eq <= TOL:
            continue
        rec = data.recipes[rid]
        if abs(use["cycles_per_min"] - eq * rec.cycles_per_min) > 1e-6 * max(1.0, use["cycles_per_min"]):
            raise PhysicalRunError(f"{rid}: plan cycles {use['cycles_per_min']} != machine-equivalents "
                                   f"x recipe cycles; the plan and the reference data disagree")
        machines = max(1, math.ceil(eq - TOL))
        ins = [(i, r * eq) for i, r in rec.inputs]
        outs = [(i, r * eq) for i, r in rec.outputs]
        processes.append({"process_id": rid, "recipe_id": rid, "building_id": rec.producer_class,
                          "machines": machines, "clock": eq / machines, "machine_equivalents": eq,
                          "inputs": [{"item_id": i, "rate_per_min": r} for i, r in ins],
                          "outputs": [{"item_id": i, "rate_per_min": r} for i, r in outs]})
        for i, r in outs:
            supply.setdefault(i, []).append((("process", rid), r))
        for i, r in ins:
            demand.setdefault(i, []).append((("process", rid), r))

    sockets = {s.socket_id: s for s in site_card.load_sockets(repo, pin["world_config_id"])}
    ingress, drawn = [], {}
    for sp in plan["sockets"]:
        if sp["draw_per_min"] <= TOL:
            continue
        s = sockets[sp["socket_id"]]
        if s.item_id is None:
            raise PhysicalRunError(f"socket {s.socket_id} is drawn but yields no item")
        ingress.append({"ingress_id": s.socket_id, "socket_id": s.socket_id, "item_id": s.item_id,
                        "east_m": s.east_m, "north_m": s.north_m})
        supply.setdefault(s.item_id, []).append((("ingress", s.socket_id), float(sp["draw_per_min"])))
        drawn[s.item_id] = drawn.get(s.item_id, 0.0) + float(sp["draw_per_min"])
    for raw in plan["raw_draw"]:
        rest = float(raw["rate_per_min"]) - drawn.get(raw["item_id"], 0.0)
        if rest > TOL * max(1.0, raw["rate_per_min"]):
            # declared site supply or pumped water: an import with no location
            supply.setdefault(raw["item_id"], []).append((("import", f"import:{raw['item_id']}"), rest))
    for d in plan["delivered"]:
        demand.setdefault(d["item_id"], []).append((("export", f"export:{d['item_id']}"), float(d["rate_per_min"])))

    flows, n = [], 0
    for item in sorted(set(supply) | set(demand)):
        src = supply.get(item, [])
        dst = list(demand.get(item, []))
        s_tot, d_tot = sum(r for _, r in src), sum(r for _, r in dst)
        if d_tot > s_tot + TOL * max(1.0, d_tot):
            raise PhysicalRunError(f"{item}: the plan consumes {d_tot:.9g}/min but supplies "
                                   f"{s_tot:.9g}/min; not a balanced plan")
        if s_tot - d_tot > TOL * max(1.0, s_tot):
            dst.append((("sink", f"sink:{item}"), s_tot - d_tot))   # by-product leftover (A16)
        form = data.items[item].form if item in data.items else "solid"
        carrier = "belt" if form == "solid" else "pipe"
        for (sk, sid), sr in src:
            for (dk, did), dr in dst:
                r = sr * dr / s_tot
                if r <= 1e-9:
                    continue
                n += 1
                flows.append({"flow_id": f"f{n:05d}", "item_id": item, "carrier": carrier,
                              "source": {"kind": sk, "id": sid}, "sink": {"kind": dk, "id": did},
                              "rate_per_min": {STATE: r}})

    carriers = {}
    for carrier, kind in (("belt", "belt"), ("pipe", "pipeline")):
        marks = avail.capabilities(kind)
        if any(f["carrier"] == carrier for f in flows):
            if not marks:
                raise PhysicalRunError(f"the plan moves {carrier} items but no {kind} is unlocked")
            carriers[carrier] = {"capacity_per_min": marks[-1].capacity_per_min, "mark": marks[-1].mark}
    digest = hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(",", ":"), default=str)
                            .encode("utf-8")).hexdigest()
    return {
        "schema": "physical-inputs/1",
        "source": {"kind": "factory-plan/1", "label": decl["label"], "digest": digest},
        "world": {"world_extract_id": decl["world_extract_id"],
                  "world_config_id": pin["world_config_id"]},
        "grid": decl["grid"], "region": decl["region"],
        "operating_states": [{"state_id": STATE, "description":
                              "the factory plan's one steady state (factory-plan/1)"}],
        "processes": processes, "ingress": ingress, "flows": flows,
        "transport": {"carriers": carriers, "lanes_per_foundation": decl["lanes_per_foundation"]},
        "construction": {"module_library": decl["module_library"]},
        "grouping": decl["grouping"], "policy": decl["policy"], "locked": decl["locked"],
        "reserved_tiles": decl["reserved_tiles"], "seed": decl["seed"],
    }


def construction_requirements(inputs_doc: dict, plan: dict | None, repo: pathlib.Path = REPO) -> list[dict]:
    """Can each module type the inputs need be built in the plan's playthrough?
    (A21.8: progressive construction reads availability from progression.)"""
    lib = load_library(repo / inputs_doc["construction"]["module_library"])
    state = _state(plan["inputs"]) if plan else None
    out = []
    for b in sorted({p["building_id"] for p in inputs_doc["processes"]}):
        mt = lib.get(b)
        row = {"building_id": b, "module_type_id": mt.module_type_id if mt else None,
               "unlock_recipe_id": mt.unlock_recipe_id if mt else None,
               "capacity_status": mt.capacity_status if mt else None,
               "geometry_status": mt.geometry_status if mt else None}
        if mt is None:
            row["buildable"] = "no module type in the library"
        elif mt.unlock_recipe_id is None:
            row["buildable"] = "no unlock beyond the producer"
        elif state is None:
            row["buildable"] = "unknown: no playthrough (declared inputs)"
        else:
            row["buildable"] = ("owned" if building_recipe_owned(repo, state, mt.unlock_recipe_id)
                                else f"not owned: {mt.unlock_recipe_id}")
        out.append(row)
    return out


def run(inputs_doc: dict, *, layout: dict | None = None, plan: dict | None = None,
        repo: pathlib.Path = REPO, refine_rounds: int | None = None):
    inp = parse_inputs(inputs_doc)
    ctx = load_context(repo, inp)
    result = engine.run(inp, ctx, layout=layout, refine_rounds=refine_rounds)
    rec = engine.record(result)
    rec["construction_requirements"] = construction_requirements(inputs_doc, plan, repo)
    return result, rec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--inputs", type=pathlib.Path, help="a physical-inputs/1 document")
    g.add_argument("--factory-plan", type=pathlib.Path, help="a factory-plan/1 record")
    ap.add_argument("--declarations", type=pathlib.Path, help="physical-declarations/1 (with --factory-plan)")
    ap.add_argument("--layout", type=pathlib.Path, help="start layout: complex -> [x, y, east_F, north_F]")
    ap.add_argument("--refine-rounds", type=int, help="override the policy's refinement rounds")
    ap.add_argument("--write-inputs", type=pathlib.Path)
    ap.add_argument("--export", type=pathlib.Path)
    ap.add_argument("--svg", type=pathlib.Path)
    a = ap.parse_args(argv)
    plan = None
    if a.factory_plan:
        if not a.declarations:
            ap.error("--factory-plan needs --declarations")
        plan = json.loads(a.factory_plan.read_text(encoding="utf-8"))
        doc = inputs_from_plan(plan, json.loads(a.declarations.read_text(encoding="utf-8")))
    else:
        doc = json.loads(a.inputs.read_text(encoding="utf-8"))
    if a.write_inputs:
        a.write_inputs.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    layout = None
    if a.layout:
        layout = {k: tuple(v) for k, v in json.loads(a.layout.read_text(encoding="utf-8")).items()}
    result, rec = run(doc, layout=layout, plan=plan, refine_rounds=a.refine_rounds)
    inc = rec["incumbent"]
    if inc is None:
        print(f"no feasible plan: {rec['placement_note']}")
    else:
        m = inc["metrics"]
        print(f"candidate {inc['candidate_id']} ({inc['origin']}): feasible {rec['feasible']}; "
              f"{m['complexes']} complexes, {m['production_foundations']} F production, "
              f"{m['corridor_length_m']:.0f} m / {m['corridor_tiles']} F corridors, "
              f"transport {m['transport_item_m']:.6g}, ingress {m['ingress_item_m']:.6g} item-m/min, "
              f"unserved {m['unserved']}; objective {inc['objective']:.6g}; "
              f"{len(rec['alternatives'])} non-dominated alternatives; "
              f"{rec['log']['evaluated']} candidates evaluated")
        if rec["grouping"]["production_change_required"]:
            print(f"  grouping adds whole machines {rec['grouping']['machine_delta']}: submit to the "
                  "factory planner before building")
    for r in rec["construction_requirements"]:
        print(f"  {r['building_id']}: {r['module_type_id']} ({r['buildable']})")
    if a.export:
        a.export.write_text(json.dumps(rec, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    if a.svg:
        t = result.context.tiles
        a.svg.write_text(render_svg(rec, t.tile_mean_m), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
