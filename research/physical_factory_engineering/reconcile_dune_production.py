#!/usr/bin/env python3
"""Reconcile the handoff's inherited Dune machine schedule with the live factory planner.

Research driver (reframe A21.6). The handoff's 271-machine schedule was never
solved by the repository's LP. Its stated basis (ENGINEERING_HANDOFF.md) was
R=0.25, Mk.2 miners, Mk.3 belts, every crater node Pure, eleven named alternates, and
targets of SP 100/min, VF 180-240, AW 20-30. This driver solves the crater
with the live planner under the parts of that basis the repository can
express, and compares machines per product:

- world: `default_502094`. The "every node Pure" assumption has no world
  configuration (only the default assignments exist), so the default
  purities are used and the difference is reported, not patched;
- playthrough: through tier 4 plus the eleven alternates the schedule names;
- the handoff's post-storage targets SP 100, VF 240, AW 30 per minute, the
  rates its 50 / 48 / 12 assemblers make: goal mix 10 : 24 : 3 with a
  declared `target_scale` of 10 (factory_run delivers a declared target
  exactly or refuses it).

    python research/physical_factory_engineering/reconcile_dune_production.py OUT.csv [--all-pure]

--all-pure EMULATES the game's advanced setting that makes every resource
node Pure (Greg, 2026-12-01: it is a game setting like the R/P/E
multipliers, i.e. scenario, not world data; reframe A21.10). The repository
has no such scenario key yet, so this research driver replaces the purity of
every `resource_node` socket the one socket reader returns. Wells, cores and
geysers are left as they are, because whether the setting touches them is
not established here. Research only: nothing in tools/ does this.
"""
from __future__ import annotations

import csv
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(HERE))
import factory_run as FR  # noqa: E402
import site_card  # noqa: E402
from generalization import AW, SOLIDS, SP, VF, declarations, factory_doc, region_around, run_case  # noqa: E402
from physical_factory_tool import grouping as grp, parse_inputs  # noqa: E402

ALTERNATES = ["Recipe_Alternate_Screw_2_C", "Recipe_Alternate_EncasedIndustrialBeam_C",
              "Recipe_Alternate_ReinforcedIronPlate_1_C", "Recipe_Alternate_IngotSteel_1_C",
              "Recipe_Alternate_IngotIron_C", "Recipe_Alternate_SteelPipe_Molded_C",
              "Recipe_Alternate_SteelCastedPlate_C", "Recipe_Alternate_SteelBeam_Molded_C",
              "Recipe_Alternate_CopperRotor_C", "Recipe_Alternate_CopperAlloyIngot_C",
              "Recipe_Alternate_BoltedFrame_C"]
#: The handoff's "Inherited final machine schedule (provisional)", by product.
INHERITED = {"Iron Ingot (Iron Alloy)": 3, "Copper Ingot (Copper Alloy)": 3, "Steel Ingot (Solid Steel)": 7,
             "Concrete": 17, "Steel Cast Plate": 6, "Steel Beam (Molded)": 9, "Steel Pipe (Molded)": 4,
             "Screw (Steel Screws)": 10, "Copper Sheet": 9, "Wire": 9, "Cable": 5, "Reinforced Iron Plate (Bolted)": 11,
             "Modular Frame (Bolted)": 25, "Rotor (Copper Rotor)": 12, "Stator": 15, "Motor": 6,
             "Encased Industrial Beam (Encased Industrial Pipe)": 9, "Smart Plating": 50,
             "Versatile Framework": 48, "Automated Wiring": 12, "Heavy Modular Frame": 1}
PRODUCT = {"Desc_IronIngot_C": "Iron Ingot (Iron Alloy)", "Desc_CopperIngot_C": "Copper Ingot (Copper Alloy)",
           "Desc_SteelIngot_C": "Steel Ingot (Solid Steel)", "Desc_Cement_C": "Concrete",
           "Desc_IronPlate_C": "Steel Cast Plate", "Desc_SteelPlate_C": "Steel Beam (Molded)",
           "Desc_SteelPipe_C": "Steel Pipe (Molded)", "Desc_IronScrew_C": "Screw (Steel Screws)",
           "Desc_CopperSheet_C": "Copper Sheet", "Desc_Wire_C": "Wire", "Desc_Cable_C": "Cable",
           "Desc_IronPlateReinforced_C": "Reinforced Iron Plate (Bolted)",
           "Desc_ModularFrame_C": "Modular Frame (Bolted)", "Desc_Rotor_C": "Rotor (Copper Rotor)",
           "Desc_Stator_C": "Stator", "Desc_Motor_C": "Motor",
           "Desc_SteelPlateReinforced_C": "Encased Industrial Beam (Encased Industrial Pipe)",
           SP: "Smart Plating", VF: "Versatile Framework", AW: "Automated Wiring",
           "Desc_ModularFrameHeavy_C": "Heavy Modular Frame"}


def _all_pure(load):
    import dataclasses

    def wrapped(*a, **k):
        return tuple(dataclasses.replace(s, purity="pure") if s.source_kind == "resource_node" else s
                     for s in load(*a, **k))
    return wrapped


def main(argv=None) -> int:
    args = list(argv or sys.argv[1:])
    all_pure = "--all-pure" in args
    out = pathlib.Path([a for a in args if not a.startswith("--")][0])
    if all_pure:
        site_card.load_sockets = _all_pure(site_card.load_sockets)
    sockets = site_card.load_sockets(REPO, "default_502094")
    by = {s.socket_id: s for s in sockets}
    ids = [i for i in site_card.sockets_within(sockets, 3800, 2550, 300)
           if by[i].item_id in SOLIDS and by[i].source_kind == "resource_node"]
    doc = factory_doc(ids, 4, 0.25, [(SP, 10), (VF, 24), (AW, 3)])
    doc["playthrough"]["alternates"] = ALTERNATES
    doc["target_scale"] = 10.0
    run = FR.run_inputs(doc, REPO)
    rec = json.loads(json.dumps(FR.record(run), default=str))
    from production_adapter import load
    data = load(REPO)
    live: dict[str, list] = {}
    for u in rec["recipes"]:
        r = data.recipes[u["recipe_id"]]
        name = PRODUCT.get(r.outputs[0][0], r.outputs[0][0])
        live.setdefault(name, []).append((u["recipe_id"], u["machine_equivalents"]))
    rows = []
    import math
    for name in sorted(set(INHERITED) | set(live)):
        uses = live.get(name, [])
        rows.append({"product": name, "inherited_machines": INHERITED.get(name, ""),
                     "live_recipes": " + ".join(r for r, _ in uses),
                     "live_machine_equivalents": round(sum(e for _, e in uses), 4) if uses else "",
                     "live_whole_machines": sum(math.ceil(e - 1e-6) for _, e in uses) if uses else ""})
    delivered = {d["item_id"]: d["rate_per_min"] for d in rec["delivered"]}
    with open(out, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print("sockets", [(i, by[i].item_id, by[i].purity) for i in ids])
    print("delivered /min", {PRODUCT.get(k, k): round(v, 3) for k, v in delivered.items()})
    print("binding", rec["binding"])
    for r in rows:
        print(r)
    # The physical engine on the reconciled plan: Screws centralised, then
    # localised beside their consumers (the handoff's preferred direction).
    pts = [(by[i].east_m, by[i].north_m) for i in ids]
    phys_rows = []
    tag = "_all_pure" if all_pure else ""
    scratch = out.parent / f"dune_reconciled_runs{tag}"
    scratch.mkdir(exist_ok=True)
    label = "Dune crater, live plan at the handoff targets (SP 100, VF 240, AW 30)" + (
        ", every node Pure (emulated setting)" if all_pure else "")
    decl = declarations(label, region_around(pts))
    inputs, _ = run_case(scratch, f"dune_reconciled{tag}_centralised", "per-process complexes", rec, decl, phys_rows)
    inp = parse_inputs(inputs)
    screw = "Recipe_Alternate_Screw_2_C"
    consumers = sorted({f.sink.id for f in inp.flows if f.source.kind == "process" and f.source.id == screw
                        and f.sink.kind == "process"})
    loc = grp.localize(inp, grp.per_process(inp), screw, consumers, "steady")
    run_case(scratch, f"dune_reconciled{tag}_screws_localised", "Steel Screws localised to " + ", ".join(consumers),
             rec, dict(decl, grouping=loc), phys_rows)
    cols = sorted({k for r in phys_rows for k in r}, key=lambda k: (k not in ("case", "concern", "status", "detail"), k))
    with open(out.parent / f"dune_reconciled{tag}_physical.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(phys_rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
