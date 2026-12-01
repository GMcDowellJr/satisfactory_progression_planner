"""tools/physical_factory_run.py: factory-plan/1 -> physical-inputs/1 -> physical-plan/1 (reframe A21).

The live factory planner's Rocky Desert plan (the same declaration
test_factory_run uses) is turned into physical inputs without re-deriving
production: machine-equivalents, item rates and socket draws all come from
the plan and the reference data under the plan's own scenario, and every item
balances. Then the engine runs end to end on repository terrain.
"""
from __future__ import annotations

import importlib.util
import json
import math
import pathlib
import sys

import pytest

from physical_factory_tool import conservation, parse_inputs

REPO = pathlib.Path(__file__).resolve().parents[1]


def _module(name):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


FR = _module("factory_run")
PR = _module("physical_factory_run")
import test_factory_run as TF  # noqa: E402  (its _doc is the shared Rocky declaration)

DECL = {
    "schema": "physical-declarations/1", "label": "Rocky Desert district A (test)",
    "world_extract_id": "world_502094",
    "grid": {"origin_east_m": 0.0, "origin_north_m": 0.0, "foundation_m": 8.0, "orientation_deg": 0.0},
    "region": {"east_min_m": -2904, "east_max_m": -2456, "north_min_m": 104, "north_max_m": 648},
    "flow_allocation": "proportional", "lanes_per_foundation": 3, "grouping": None, "locked": [],
    "reserved_tiles": [], "seed": 7, "policy": "planning_data/analysis/policies/physical_factory_v1.json",
    "module_library": "planning_data/planning/model/construction/construction_modules.csv",
}


@pytest.fixture(scope="module")
def plan():
    return json.loads(json.dumps(FR.record(FR.run_inputs(TF._doc(milestones=[TF.ADVANCED_STEEL]))), default=str))


@pytest.fixture(scope="module")
def inputs(plan):
    return PR.inputs_from_plan(plan, DECL)


def test_processes_are_the_plans_recipes_in_whole_machines(plan, inputs):
    by = {p["process_id"]: p for p in inputs["processes"]}
    for use in plan["recipes"]:
        p = by[use["recipe_id"]]
        assert p["machine_equivalents"] == use["machine_equivalents"]
        assert p["machines"] == math.ceil(use["machine_equivalents"] - 1e-6)
        assert p["machines"] * p["clock"] == pytest.approx(use["machine_equivalents"])


def test_every_item_balances_and_nothing_is_lost(plan, inputs):
    inp = parse_inputs(inputs)
    assert conservation.check(inp).ok
    out = {d["item_id"]: d["rate_per_min"] for d in plan["delivered"]}
    exported = {}
    for f in inp.flows:
        if f.sink.kind == "export":
            exported[f.item_id] = exported.get(f.item_id, 0.0) + f.rate("steady")
    assert exported == pytest.approx(out)


def test_ingress_is_the_plans_drawn_sockets_by_canonical_identity(plan, inputs):
    drawn = {s["socket_id"]: s["draw_per_min"] for s in plan["sockets"] if s["draw_per_min"] > 1e-6}
    assert {g["socket_id"] for g in inputs["ingress"]} == set(drawn)
    per = {}
    for f in inputs["flows"]:
        if f["source"]["kind"] == "ingress":
            per[f["source"]["id"]] = per.get(f["source"]["id"], 0.0) + f["rate_per_min"]["steady"]
    assert per == pytest.approx(drawn)


def test_lanes_are_counted_at_the_highest_owned_belt(inputs):
    assert inputs["transport"]["carriers"]["belt"]["mark"] == "Mk.2"


@pytest.mark.parametrize("key, value, match", [
    ("flow_allocation", "nearest", "never defaulted"),
    ("schema", "physical-declarations/0", "not"),
])
def test_bad_declarations_are_refused(plan, key, value, match):
    d = dict(DECL, **{key: value})
    with pytest.raises(PR.PhysicalRunError, match=match):
        PR.inputs_from_plan(plan, d)


def test_unknown_declaration_keys_are_refused(plan):
    with pytest.raises(PR.PhysicalRunError, match="unknown"):
        PR.inputs_from_plan(plan, dict(DECL, colour="red"))


def test_end_to_end_on_repository_terrain(plan, inputs):
    _, rec = PR.run(inputs, plan=plan, refine_rounds=1)
    assert rec["schema"] == "physical-plan/1" and rec["feasible"]
    assert rec["source"]["kind"] == "factory-plan/1" and rec["source"]["digest"]
    assert rec["incumbent"]["metrics"]["unserved"] == 0
    machines = {}
    for c in rec["incumbent"]["complexes"]:
        for a in c["allocations"]:
            machines[a["process_id"]] = machines.get(a["process_id"], 0) + a["machines"]
    assert machines == {p["process_id"]: p["machines"] for p in inputs["processes"]}
    # tier 3 + Advanced Steel: the Mk.1 Blueprint Designer (tier 4, Schematic_4-5_C) is not owned
    req = {r["building_id"]: r["buildable"] for r in rec["construction_requirements"]}
    assert req["Build_AssemblerMk1_C"] == "not owned: Recipe_BlueprintDesigner_C"


def test_the_blueprint_designer_is_owned_at_tier_four():
    from progression import playthrough
    from progression.availability import building_recipe_owned
    assert building_recipe_owned(REPO, playthrough(REPO, through_tier=4), "Recipe_BlueprintDesigner_C")
    assert not building_recipe_owned(REPO, playthrough(REPO, through_tier=3), "Recipe_BlueprintDesigner_C")
    with pytest.raises(ValueError, match="no schematic grants"):
        building_recipe_owned(REPO, playthrough(REPO, through_tier=3), "Recipe_Nothing_C")


def test_the_cli_writes_inputs_record_and_svg(tmp_path, plan):
    p = tmp_path / "plan.json"
    p.write_text(json.dumps(plan), encoding="utf-8", newline="\n")
    d = tmp_path / "decl.json"
    d.write_text(json.dumps(DECL), encoding="utf-8", newline="\n")
    rc = PR.main(["--factory-plan", str(p), "--declarations", str(d), "--refine-rounds", "0",
                  "--write-inputs", str(tmp_path / "in.json"), "--export", str(tmp_path / "out.json"),
                  "--svg", str(tmp_path / "out.svg")])
    assert rc == 0
    rec = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert rec["incumbent"]["candidate_id"] == "start"
    assert (tmp_path / "out.svg").read_text(encoding="utf-8").startswith("<svg")
    assert json.loads((tmp_path / "in.json").read_text(encoding="utf-8"))["schema"] == "physical-inputs/1"
