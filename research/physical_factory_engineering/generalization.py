#!/usr/bin/env python3
"""Generalization runs of the physical engine over the available fixtures (reframe A21.6).

Research driver: it composes tools/ (factory_run, physical_factory_run) and
nothing in tools/ imports it. Every factory below is a TEST DECLARATION made
here (a district anchor from the handoff's biome bundles, sockets within a
radius, a tier, a goal mix), not a plan Greg has made. The production side is
the live factory planner: no schedule is invented, and where the engine cannot
handle a case it says why.

    python research/physical_factory_engineering/generalization.py OUTDIR

Writes OUTDIR/<case>.json (physical-plan/1), OUTDIR/<case>.svg, and
OUTDIR/summary.csv; with --record, also
research/physical_factory_engineering/generalization/summary.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import pathlib
import sys
import time
import traceback

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "tools"))
import physical_factory_run as PR  # noqa: E402  (sets the tool paths)
import factory_run as FR  # noqa: E402
import site_card  # noqa: E402
from physical_factory_tool import grouping as grp, parse_inputs  # noqa: E402
from physical_factory_tool.render import render_svg  # noqa: E402

SP, VF, AW = "Desc_SpaceElevatorPart_1_C", "Desc_SpaceElevatorPart_2_C", "Desc_SpaceElevatorPart_3_C"
SOLIDS = {"Desc_OreIron_C", "Desc_OreCopper_C", "Desc_Stone_C", "Desc_Coal_C"}

CASES = [
    # name, concern, anchor (e, n), radius, items, tier, R, goal mix
    ("grass_fields_starter", "small factory, horizontal expansion", (-100, -2900), 450, SOLIDS, 2, 1.0,
     [(SP, 1)]),
    ("northern_forest_starter", "fragmented cliff terrain, vertical construction", (680, 850), 350, SOLIDS, 2,
     1.0, [(SP, 1)]),
    ("dune_desert_live", "high-volume logistics and mixed complexes (live solver, default purities)",
     (3800, 2550), 300, SOLIDS, 4, 0.25, [(SP, 5), (VF, 9), (AW, 1)]),
    ("rocky_desert_steel", "local resource adjacency (RIP + Rotor, Advanced Steel owned)", None, None, None, 3,
     1.0, None),
    ("grass_fields_oil", "fluid logistics and by-products", (-2450, -780), 350, {"Desc_LiquidOil_C"}, 5, 1.0,
     [("Desc_Plastic_C", 1)]),
]


def factory_doc(socket_ids, tier, r, mix, milestones=()):
    return {
        "schema": "factory-inputs/2", "world_config_id": "default_502094",
        "playthrough": {"through_tier": tier, "milestones": list(milestones), "research": [], "alternates": []},
        "scenario": {"recipe_input_multiplier": r, "machine_power_multiplier": 1.0,
                     "project_assembly_requirement_multiplier": 1.0,
                     # no fluid input in these chains below 1x; declared as the legacy floor of 1 m3
                     "fluid_input_floor": None if r >= 1 else 1.0, "fluid_rounding_unit": "mL", "node_purity": "default"},
        "site": {"label": "generalization", "socket_ids": list(socket_ids), "supply": [], "pumps_water": False},
        "goal_mix": [{"item_id": i, "units": u} for i, u in mix],
        "goal": "balanced", "power_mode": "report_need", "power_statistic": "mean",
        "grid_mw": 0.0, "spare_mw": 0.0, "target_scale": None,
        "infrastructure_policy": "highest_then_step_down", "fuel_byproducts": "power",
        "standing_generators": {}, "generation_mix": None, "power_from_site": False,
    }


def region_around(points, margin=160.0):
    e = [p[0] for p in points]
    n = [p[1] for p in points]
    snap = lambda v, up: (math.ceil(v / 8) if up else math.floor(v / 8)) * 8.0  # noqa: E731
    return {"east_min_m": snap(min(e) - margin, False), "east_max_m": snap(max(e) + margin, True),
            "north_min_m": snap(min(n) - margin, False), "north_max_m": snap(max(n) + margin, True)}


def declarations(label, region, seed=11, grouping=None, locked=()):
    return {"schema": "physical-declarations/1", "label": label, "world_extract_id": "world_502094",
            "grid": {"origin_east_m": 0.0, "origin_north_m": 0.0, "foundation_m": 8.0, "orientation_deg": 0.0},
            "region": region, "flow_allocation": "proportional", "lanes_per_foundation": 3,
            "grouping": grouping, "locked": list(locked), "reserved_tiles": [], "seed": seed,
            "policy": "planning_data/analysis/policies/physical_factory_v1.json",
            "module_library": "planning_data/planning/model/construction/construction_modules.csv"}


def row(case, concern, rec=None, error=None, extra=""):
    out = {"case": case, "concern": concern, "status": "error" if error else
           ("feasible" if rec and rec["feasible"] else "infeasible"), "detail": error or extra}
    if rec and rec.get("incumbent"):
        m = rec["incumbent"]["metrics"]
        g = rec["grouping"]["metrics"]
        out.update({k: m[k] for k in ("complexes", "production_foundations", "corridor_length_m", "corridor_tiles",
                                      "transport_item_m", "ingress_item_m", "unserved", "max_floors", "max_relief_m",
                                      "mean_support_m", "floor_index")})
        out.update({"machines": g["machines"], "modules": g["modules"],
                    "module_utilisation": round(g["module_utilisation"], 4),
                    "external_flow": round(g["external_flow"], 3), "internal_flow": round(g["internal_flow"], 3),
                    "machine_delta": g["machine_delta"], "objective": round(rec["incumbent"]["objective"], 3),
                    "buildable": "; ".join(f"{r['building_id'].replace('Build_', '').replace('_C', '')}: {r['buildable']}"
                                           for r in rec["construction_requirements"])})
    return out


def run_case(out: pathlib.Path, name, concern, plan, decl, rows, layout=None, svg=True, extra=""):
    t0 = time.time()
    inputs = PR.inputs_from_plan(plan, decl)
    result, rec = PR.run(inputs, plan=plan, layout=layout)
    (out / f"{name}.json").write_text(json.dumps(rec, default=str) + "\n", encoding="utf-8", newline="\n")
    if svg:
        (out / f"{name}.svg").write_text(render_svg(rec, result.context.tiles.tile_mean_m), encoding="utf-8",
                                         newline="\n")
    rows.append(row(name, concern, rec, extra=f"{extra} ({time.time() - t0:.0f} s)".strip()))
    print(name, rows[-1]["status"], rows[-1].get("transport_item_m"), flush=True)
    return inputs, rec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir", type=pathlib.Path)
    ap.add_argument("--record", action="store_true", help="also write the summary under research/")
    a = ap.parse_args(argv)
    out = a.outdir
    out.mkdir(parents=True, exist_ok=True)
    sockets = site_card.load_sockets(REPO, "default_502094")
    by = {s.socket_id: s for s in sockets}
    rows = []
    rocky = None
    for name, concern, anchor, radius, items, tier, r, mix in CASES:
        try:
            if name == "rocky_desert_steel":
                sys.path.insert(0, str(REPO / "tests"))
                import test_factory_run as TF
                doc = TF._doc(milestones=[TF.ADVANCED_STEEL])
                ids = list(doc["site"]["socket_ids"])
            else:
                ids = [i for i in site_card.sockets_within(sockets, *anchor, radius)
                       if by[i].item_id in items and by[i].source_kind == "resource_node"]
                doc = factory_doc(ids, tier, r, mix)
            plan = json.loads(json.dumps(FR.record(FR.run_inputs(doc, REPO)), default=str))
            pts = [(by[i].east_m, by[i].north_m) for i in ids]
            decl = declarations(f"{name}: {concern}", region_around(pts))
            inputs, rec = run_case(out, name, concern, plan, decl, rows)
            if name == "rocky_desert_steel":
                rocky = (plan, decl, rec)
            if name == "dune_desert_live":
                grouping_variants(out, plan, decl, inputs, rows)
        except Exception as e:  # report, never hide
            rows.append(row(name, concern, error=f"{type(e).__name__}: {e}"))
            print(name, "ERROR", e, flush=True)
            traceback.print_exc()
    if rocky is not None:
        plan, decl, rec = rocky
        cx = rec["incumbent"]["complexes"][:2]
        locked = [{"complex_id": c["complex_id"], **c["tile"]} for c in cx]
        d2 = declarations("rocky expansion: two complexes built and locked, re-planned with another seed",
                          decl["region"], seed=99, locked=locked)
        try:
            _, rec2 = run_case(out, "rocky_desert_locked_expansion", "existing factory: locked infrastructure",
                               plan, d2, rows, extra="locked " + ", ".join(c["complex_id"] for c in cx))
            moved = [c["complex_id"] for c in rec2["incumbent"]["complexes"]
                     if c["locked"] and c["tile"] != next(x["tile"] for x in cx if x["complex_id"] == c["complex_id"])]
            rows[-1]["detail"] += f"; locked moved: {moved or 'none'}"
        except Exception as e:
            rows.append(row("rocky_desert_locked_expansion", "existing factory", error=str(e)))
    cols = sorted({k for r in rows for k in r}, key=lambda k: (k not in ("case", "concern", "status", "detail"), k))
    targets = [out / "summary.csv"] + ([HERE / "generalization" / "summary.csv"] if a.record else [])
    for t in targets:
        t.parent.mkdir(parents=True, exist_ok=True)
        with open(t, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    return 0


def grouping_variants(out, plan, decl, inputs, rows):
    """Centralised vs localised processes with several consumers that EXPAND
    material (more items out than in): candidates generated and measured, not chosen."""
    inp = parse_inputs(inputs)
    base = grp.per_process(inp)
    candidates = []
    for p in inp.processes:
        consumers = sorted({f.sink.id for f in inp.flows if f.source.kind == "process"
                            and f.source.id == p.process_id and f.sink.kind == "process"})
        expand = sum(r for _, r in p.outputs) / max(1e-9, sum(r for _, r in p.inputs))
        if len(consumers) >= 2 and expand > 1.0:
            candidates.append((p.process_id, consumers, expand))
    for pid, consumers, expand in candidates:
        loc = grp.localize(inp, base, pid, consumers, "steady")
        merged = loc
        d = dict(decl, grouping=loc, label=f"dune_desert_live, {pid} localised to {len(consumers)} consumers")
        run_case(out, f"dune_desert_live_localised_{pid.replace('Recipe_', '')}", "centralised vs localised",
                 plan, d, rows, svg=False, extra=f"expansion ratio {expand:.3g}")
        del merged
    if not candidates:
        rows.append(row("dune_desert_live_localised", "centralised vs localised", extra="no expanding multi-consumer process"))


if __name__ == "__main__":
    sys.exit(main())
