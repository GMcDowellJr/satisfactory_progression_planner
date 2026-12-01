"""Material balance of a physical-inputs document, per operating state (A21.2).

A process is a recipe run by whole machines at one clock. In any one state it
runs at one utilisation u in [0, 1] of its declared rates (a storage-full
state backs a line up; it does not change the recipe). So, per state and per
process:

    inflow(item)  = u * declared input rate,   for every input item
    outflow(item) = u * declared output rate,  for every output item

with the same u everywhere. Every flow's item must be one the source makes
and the sink takes. Byproducts and deliveries are flows like any other (to
`sink`, `export` or `storage`), so an output nobody takes is a violation, not
a silent surplus: the engine must not lose material when it regroups
processes.

Nothing here adds states together. A state is one simultaneous scenario.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from .contracts import PhysicalInputs

TOL = 1e-6


@dataclass(frozen=True)
class Violation:
    state_id: str
    where: str
    message: str


@dataclass(frozen=True)
class BalanceReport:
    utilisation: tuple[tuple[str, str, float], ...]   # (state, process, u)
    violations: tuple[Violation, ...]

    @property
    def ok(self) -> bool:
        return not self.violations


def check(inputs: PhysicalInputs) -> BalanceReport:
    """Per-state balance of every process; flows' items checked against recipes."""
    viol: list[Violation] = []
    util: list[tuple[str, str, float]] = []
    procs = {p.process_id: p for p in inputs.processes}
    for f in inputs.flows:
        if f.source.kind == "process" and f.item_id not in dict(procs[f.source.id].outputs):
            viol.append(Violation("*", f.flow_id, f"{f.source.id} does not output {f.item_id}"))
        if f.sink.kind == "process" and f.item_id not in dict(procs[f.sink.id].inputs):
            viol.append(Violation("*", f.flow_id, f"{f.sink.id} does not take {f.item_id}"))
    ingress_item = {g.ingress_id: g.item_id for g in inputs.ingress}
    for f in inputs.flows:
        if f.source.kind == "ingress" and ingress_item[f.source.id] != f.item_id:
            viol.append(Violation("*", f.flow_id, f"ingress {f.source.id} supplies "
                                  f"{ingress_item[f.source.id]}, not {f.item_id}"))
    for state in inputs.state_ids:
        inflow: dict[tuple[str, str], float] = defaultdict(float)
        outflow: dict[tuple[str, str], float] = defaultdict(float)
        for f in inputs.flows:
            r = f.rate(state)
            if f.sink.kind == "process":
                inflow[f.sink.id, f.item_id] += r
            if f.source.kind == "process":
                outflow[f.source.id, f.item_id] += r
        for p in inputs.processes:
            ratios = []
            for item, rate in p.inputs:
                ratios.append((f"input {item}", inflow[p.process_id, item] / rate if rate else 0.0, rate))
            for item, rate in p.outputs:
                ratios.append((f"output {item}", outflow[p.process_id, item] / rate if rate else 0.0, rate))
            if not ratios:
                continue
            u = ratios[0][1]
            bad = [(n, r) for n, r, _ in ratios if abs(r - u) > TOL * max(1.0, abs(u)) * 10]
            if bad:
                viol.append(Violation(state, p.process_id,
                                      "flows do not run the recipe at one utilisation: "
                                      + ", ".join(f"{n} at {r:.6g}" for n, r, _ in ratios)))
                continue
            if u > 1 + 1e-5:
                viol.append(Violation(state, p.process_id,
                                      f"flows need {u:.6g}x the declared machines x clock"))
            util.append((state, p.process_id, u))
    return BalanceReport(tuple(util), tuple(viol))
