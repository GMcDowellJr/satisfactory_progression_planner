#!/usr/bin/env python3
"""Write the Dune Desert prototype as a physical-inputs/1 regression fixture.

Research scratch (nothing in tools/ imports it). Output:

    tests/fixtures/physical/dune_prototype_inputs.json   physical-inputs/1, source "declared"
    tests/fixtures/physical/dune_prototype_layout.json   the incumbent's complex positions

This is the "explicitly declared engineering input" path of reframe A21: the
prototype's inherited 271-machine schedule and its peak-envelope flows, as the
prototype used them. It is NOT a validated production plan. The schedule was
never solved by the repository's LP, its flow table (steel_overhead_belts.csv
from the earlier flat study) carries no item identities, so items are named
`proto:<product>`, and its one state is the prototype's peak envelope, not a
simultaneous scenario. The fixture exists to show that the engine's corridor
router reproduces the prototype's numbers on the prototype's inputs
(tests/test_physical_factory_dune.py). Production reconciliation is separate
(docs/physical_factory_engineering/reconciliation.md).

Sources, all under research/physical_factory_engineering/:
    handoff/prototype/dune_flexible_mixed.csv         complexes and their contents
    handoff/prototype/dune_flexible_mixed_links.csv   process-to-process peak flows
    handoff/prototype/dune_flow_links.csv             ingress rows
    incumbent/dune_incumbent_towers.csv               incumbent positions
    incumbent/dune_incumbent_reserved_tiles.json      the prototype's reserved primary-lane tiles

Flow ids are numbered in the prototype's own order (links file order, then
ingress), because the router breaks ties between equal rates by input order,
as the prototype did.
"""
from __future__ import annotations

import csv
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
PROTO = HERE / "handoff" / "prototype"
OUT = REPO / "tests" / "fixtures" / "physical"
X0, X1, Y0, Y1 = 3504, 4248, 2000, 2800

TYPE = {"Iron": "F", "Copper": "F", "Steel": "F", "Concrete": "C", "Plates": "F", "Beams": "F",
        "Pipes": "F", "Screws": "C", "Sheets": "C", "Wire": "C", "Cable": "C", "RIP": "A",
        "Frames": "A", "Rotors": "A", "Stators": "A", "Motors": "A", "EIB": "A", "SP": "A",
        "VF": "A", "AW": "A", "HMF": "M"}
BUILDING = {"F": "Build_FoundryMk1_C", "C": "Build_ConstructorMk1_C", "A": "Build_AssemblerMk1_C",
            "M": "Build_ManufacturerMk1_C"}
ORE = {"OreIron": "Desc_OreIron_C", "OreCopper": "Desc_OreCopper_C", "Coal": "Desc_Coal_C",
       "Stone": "Desc_Stone_C"}


def rows(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def product(process: str) -> str:
    return process.split()[0]


def main() -> None:
    mixed = [r for r in rows(PROTO / "dune_flexible_mixed.csv") if int(r["machines"]) > 0]
    groups, procs = [], {}
    for r in mixed:
        members = []
        for name, n, _m in re.findall(r"([^;]+?): (\d+) machines / (\d+) modules", r["contents"]):
            name = name.strip()
            procs[name] = int(n)
            members.append({"process_id": name, "machine_equivalents": float(n)})
        groups.append({"complex_id": r["complex"], "members": members})

    sockets = rows(REPO / "planning_data" / "world" / "canonical" / "world_resource_sockets.csv")
    links = rows(PROTO / "dune_flexible_mixed_links.csv")
    ingress_rows = [r for r in rows(PROTO / "dune_flow_links.csv") if r["kind"] == "ingress"]
    flows, ingress = [], {}
    n = 0
    for r in links:
        n += 1
        dest = r["destination"]
        sink = ({"kind": "storage", "id": dest} if dest.endswith("depot")
                else {"kind": "process", "id": dest})
        flows.append({"flow_id": f"f{n:04d}", "item_id": f"proto:{product(r['source'])}", "carrier": "belt",
                      "source": {"kind": "process", "id": r["source"]}, "sink": sink,
                      "rate_per_min": {"peak_envelope": float(r["peak_items_min"])}})
    for r in ingress_rows:
        n += 1
        ore, e, nn = re.match(r"(\w+) \((\d+), (\d+)\)", r["source"]).groups()
        e, nn = float(e), float(nn)
        gid = f"{ore}@{int(e)},{int(nn)}"
        if gid not in ingress:
            near = min((s for s in sockets), key=lambda s: (float(s["east_m"]) - e) ** 2 + (float(s["north_m"]) - nn) ** 2)
            ingress[gid] = {"ingress_id": gid, "socket_id": near["socket_id"], "item_id": ORE[ore],
                            "east_m": e, "north_m": nn}
        flows.append({"flow_id": f"f{n:04d}", "item_id": ORE[ore], "carrier": "belt",
                      "source": {"kind": "ingress", "id": gid}, "sink": {"kind": "process", "id": r["destination"]},
                      "rate_per_min": {"peak_envelope": float(r["peak_items_min"])}})

    # Declared recipe rates = the flows themselves (the schedule has no recipe identities).
    ins, outs = {p: {} for p in procs}, {p: {} for p in procs}
    for f in flows:
        r = f["rate_per_min"]["peak_envelope"]
        if f["source"]["kind"] == "process":
            outs[f["source"]["id"]][f["item_id"]] = outs[f["source"]["id"]].get(f["item_id"], 0.0) + r
        if f["sink"]["kind"] == "process":
            ins[f["sink"]["id"]][f["item_id"]] = ins[f["sink"]["id"]].get(f["item_id"], 0.0) + r
    processes = [{"process_id": p, "recipe_id": f"proto:{product(p)}", "building_id": BUILDING[TYPE[product(p)]],
                  "machines": m, "clock": 1.0, "machine_equivalents": float(m),
                  "inputs": [{"item_id": i, "rate_per_min": v} for i, v in sorted(ins[p].items())],
                  "outputs": [{"item_id": i, "rate_per_min": v} for i, v in sorted(outs[p].items())]}
                 for p, m in procs.items()]
    reserved = json.loads((HERE / "incumbent" / "dune_incumbent_reserved_tiles.json").read_text(encoding="utf-8"))
    doc = {
        "schema": "physical-inputs/1",
        "source": {"kind": "declared", "label": "Dune Desert prototype 2026-11-30, inherited schedule and peak-envelope flows (not an LP plan)",
                   "digest": None},
        "world": {"world_extract_id": "world_502094", "world_config_id": "default_502094"},
        "grid": {"origin_east_m": 0.0, "origin_north_m": 0.0, "foundation_m": 8.0, "orientation_deg": 0.0},
        "region": {"east_min_m": X0, "east_max_m": X1, "north_min_m": Y0, "north_max_m": Y1},
        "operating_states": [{"state_id": "peak_envelope",
                              "description": "the prototype's consolidated peak per link; NOT a simultaneous scenario"}],
        "processes": processes,
        "ingress": list(ingress.values()),
        "flows": flows,
        "transport": {"carriers": {"belt": {"capacity_per_min": 270.0, "mark": "Mk.3"}}, "lanes_per_foundation": 3},
        "construction": {"module_library": "planning_data/planning/model/construction/construction_modules.csv"},
        "grouping": {"split_flow_rule": "proportional", "groups": groups},
        "policy": "planning_data/analysis/policies/physical_factory_v1.json",
        "locked": [],
        "reserved_tiles": reserved,
        "seed": 20261201,
    }
    towers = rows(HERE / "incumbent" / "dune_incumbent_towers.csv")
    layout = {t["complex"]: [(int(t["east_m"]) - X0) // 8, (int(t["north_m"]) - Y0) // 8,
                             int(t["east_F"]), int(t["north_F"])] for t in towers}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "dune_prototype_inputs.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    (OUT / "dune_prototype_layout.json").write_text(json.dumps(layout, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(len(processes), "processes", len(flows), "flows", len(ingress), "ingress points", len(groups), "complexes")


if __name__ == "__main__":
    main()
