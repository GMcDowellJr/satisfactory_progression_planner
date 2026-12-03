"""Functional production grouping (site-planner reframe A21.4).

A grouping assigns every process's machine-equivalents to complexes. One
process may be split over several complexes (localised Screws beside each
consumer), and one complex may hold several processes (a mixed-recipe
complex). A grouping is DECLARED, in physical-inputs/1's `grouping`, or built
by the constructors below (`per_process`, `localize`, `merge`), which return
the same declared form. So any alternative can be written down, compared and
chosen by the user. Nothing here picks one: `compare` reports each candidate's
metrics side by side.

Conservation (A21.2: regrouping must not change production):
- every process's equivalents are allocated exactly, none twice;
- whole machines per allocation are ceil(share) at one clock (the
  realization layer's rule). Splitting can therefore need MORE whole machines
  than the process had (10 Screw constructors as 3/4/3 is still 10; as
  3.3/3.3/3.3 equivalents it would be 4/4/4). That is reported as
  `machine_delta` and `production_change_required`, because a change in
  machine count is the production authority's to approve, never this layer's;
- every flow's rate per state is split over allocations without loss: the
  per-state sums of the complex flows equal the declared flows exactly.

Flow splitting rule, declared (`split_flow_rule`):
- `proportional`: a share of each flow in proportion to the allocations'
  equivalents, at both ends;
- `local_first`: for each (source process, item) and state, supply and demand
  in the SAME complex are matched first (the most that can stay local is
  sum over complexes of min(supply, demand), which this achieves), and the
  remainder is shared proportionally. This is what localising a process is for.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from .contracts import Flow, PhysicalInputs
from .modules import Allocation, allocation, stacks

SPLIT_RULES = ("proportional", "local_first")
TOL = 1e-6


class GroupingError(ValueError):
    """A grouping that loses, duplicates or invents production; refused by name."""


@dataclass(frozen=True)
class Complex:
    complex_id: str
    allocations: tuple[Allocation, ...]

    @property
    def machines(self) -> int:
        return sum(a.machines for a in self.allocations)


@dataclass(frozen=True)
class ComplexFlow:
    """A flow between physical places. Source: a complex or an ingress
    (`from_ingress`); sink: a complex, or None for an export/sink/storage
    endpoint that is a local accessory (not routed, A21.4)."""
    flow_id: str
    item_id: str
    carrier: str
    source: str
    from_ingress: bool
    sink: str | None
    sink_kind: str
    rate_per_min: tuple[tuple[str, float], ...]

    @property
    def envelope(self) -> float:
        return max((r for _, r in self.rate_per_min), default=0.0)

    @property
    def internal(self) -> bool:
        return (not self.from_ingress) and self.sink is not None and self.sink == self.source


@dataclass(frozen=True)
class Grouping:
    complexes: tuple[Complex, ...]
    flows: tuple[ComplexFlow, ...]
    split_flow_rule: str
    machine_delta: tuple[tuple[str, int], ...]   # process -> whole machines added by the split

    @property
    def production_change_required(self) -> bool:
        return any(d for _, d in self.machine_delta)

    def complex(self, complex_id: str) -> Complex:
        for c in self.complexes:
            if c.complex_id == complex_id:
                return c
        raise GroupingError(f"unknown complex {complex_id!r}")


# --- declared form ------------------------------------------------------------

def per_process(inputs: PhysicalInputs, split_flow_rule: str = "local_first") -> dict:
    """One complex per process, named after it."""
    return {"split_flow_rule": split_flow_rule,
            "groups": [{"complex_id": p.process_id,
                        "members": [{"process_id": p.process_id,
                                     "machine_equivalents": p.machine_equivalents}]}
                       for p in inputs.processes]}


def localize(inputs: PhysicalInputs, declared: dict, process_id: str, consumers: list[str],
             state_id: str) -> dict:
    """Split `process_id` so each named consumer process's complex gets the
    share that consumer draws in `state_id`; the rest stays where it was.

    The share is the consumer's fraction of the process's output in that
    state, times the process's equivalents: a statement about where machines
    stand, not a new rate."""
    proc = inputs.process(process_id)
    out_total = sum(f.rate(state_id) for f in inputs.flows
                    if f.source.kind == "process" and f.source.id == process_id)
    if out_total <= 0:
        raise GroupingError(f"{process_id} has no output in state {state_id!r} to localise")
    groups = [dict(g, members=[dict(m) for m in g["members"]]) for g in declared["groups"]]

    def home_of(pid: str) -> dict:
        homes = [g for g in groups if any(m["process_id"] == pid for m in g["members"])]
        if len(homes) != 1:
            raise GroupingError(f"{pid} is in {len(homes)} complexes; localise into one")
        return homes[0]

    # The supplier's own allocation, wherever it stands (a per-process complex,
    # a merged or renamed one): PR #17 review, localize after merge.
    homes = [(g, m) for g in groups for m in g["members"] if m["process_id"] == process_id]
    if len(homes) != 1:
        raise GroupingError(f"{process_id} is allocated in {len(homes)} complexes; localise from one")
    src_group, src_member = homes[0]
    moved = 0.0
    for c in consumers:
        draw = sum(f.rate(state_id) for f in inputs.flows
                   if f.source.kind == "process" and f.source.id == process_id
                   and f.sink.kind == "process" and f.sink.id == c)
        if draw <= 0:
            raise GroupingError(f"{c} draws nothing from {process_id} in {state_id!r}")
        share = proc.machine_equivalents * draw / out_total
        home_of(c)["members"].append({"process_id": process_id, "machine_equivalents": share})
        moved += share
    left = src_member["machine_equivalents"] - moved
    if left < -TOL * max(1.0, proc.machine_equivalents):
        raise GroupingError(f"{process_id}: localising {moved:.9g} machine-equivalents, but its "
                            f"complex {src_group['complex_id']!r} holds {src_member['machine_equivalents']:.9g}")
    if left <= TOL * max(1.0, proc.machine_equivalents):
        src_group["members"].remove(src_member)
    else:
        src_member["machine_equivalents"] = left
    groups = [g for g in groups if g["members"]]
    return {"split_flow_rule": declared["split_flow_rule"], "groups": groups}


def merge(declared: dict, complex_ids: list[str], new_id: str) -> dict:
    """Merge complexes into one (a mixed-recipe complex)."""
    keep, members = [], []
    for g in declared["groups"]:
        if g["complex_id"] in complex_ids:
            members.extend(dict(m) for m in g["members"])
        else:
            keep.append(g)
    if len(members) == 0 or len({g["complex_id"] for g in declared["groups"]} & set(complex_ids)) != len(complex_ids):
        raise GroupingError(f"merge: not every complex in {complex_ids} exists")
    return {"split_flow_rule": declared["split_flow_rule"],
            "groups": keep + [{"complex_id": new_id, "members": members}]}


# --- resolution ---------------------------------------------------------------

def resolve(inputs: PhysicalInputs, declared: dict | None) -> Grouping:
    """Check a declared grouping and split the flows over its complexes."""
    if declared is None:
        declared = per_process(inputs)
    if set(declared) != {"split_flow_rule", "groups"}:
        raise GroupingError(f"grouping keys must be split_flow_rule and groups; got {sorted(declared)}")
    rule = declared["split_flow_rule"]
    if rule not in SPLIT_RULES:
        raise GroupingError(f"split_flow_rule {rule!r} not in {SPLIT_RULES}")
    procs = {p.process_id: p for p in inputs.processes}
    seen_ids = set()
    shares: dict[str, list[tuple[str, float]]] = defaultdict(list)   # process -> (complex, eq)
    complexes = []
    for g in declared["groups"]:
        cid = g["complex_id"]
        if cid in seen_ids:
            raise GroupingError(f"duplicate complex_id {cid!r}")
        seen_ids.add(cid)
        merged: dict[str, float] = defaultdict(float)
        for m in g["members"]:
            if m["process_id"] not in procs:
                raise GroupingError(f"{cid}: unknown process {m['process_id']!r}")
            if m["machine_equivalents"] <= 0:
                raise GroupingError(f"{cid}: non-positive share of {m['process_id']}")
            merged[m["process_id"]] += float(m["machine_equivalents"])
        allocs = tuple(allocation(pid, procs[pid].building_id, eq) for pid, eq in merged.items())
        for a in allocs:
            shares[a.process_id].append((cid, a.machine_equivalents))
        complexes.append(Complex(cid, allocs))
    delta = []
    for pid, p in procs.items():
        got = sum(eq for _, eq in shares.get(pid, ()))
        if abs(got - p.machine_equivalents) > TOL * max(1.0, p.machine_equivalents):
            raise GroupingError(f"{pid}: {got:.9g} machine-equivalents allocated, process has "
                                f"{p.machine_equivalents:.9g}; a grouping may not lose or invent "
                                "production")
        whole = sum(a.machines for c in complexes for a in c.allocations if a.process_id == pid)
        delta.append((pid, whole - p.machines))
    flows = _split_flows(inputs, shares, rule)
    return Grouping(tuple(complexes), flows, rule, tuple(delta))


def _split_flows(inputs: PhysicalInputs, shares: dict, rule: str) -> tuple[ComplexFlow, ...]:
    def frac(pid: str) -> list[tuple[str, float]]:
        tot = sum(eq for _, eq in shares[pid])
        return [(c, eq / tot) for c, eq in shares[pid]]

    pieces: dict[tuple, dict[str, float]] = defaultdict(lambda: defaultdict(float))

    def add(f: Flow, src: str, from_ing: bool, sink: str | None, state: str, r: float):
        if r > 0:
            pieces[(f.flow_id, f.item_id, f.carrier, src, from_ing, sink, f.sink.kind)][state] += r

    if rule == "proportional":
        for f in inputs.flows:
            src = frac(f.source.id) if f.source.kind == "process" else [(f.source.id, 1.0)]
            dst = frac(f.sink.id) if f.sink.kind == "process" else [(None, 1.0)]
            for state, r in f.rate_per_min:
                for s, fs in src:
                    for d, fd in dst:
                        add(f, s, f.source.kind != "process", d, state, r * fs * fd)
    else:
        # local_first, per (source process, item) and state.
        by_source: dict[tuple, list[Flow]] = defaultdict(list)
        for f in inputs.flows:
            if f.source.kind == "process":
                by_source[f.source.id, f.item_id].append(f)
            else:
                dst = frac(f.sink.id) if f.sink.kind == "process" else [(None, 1.0)]
                for state, r in f.rate_per_min:
                    for d, fd in dst:
                        add(f, f.source.id, True, d, state, r * fd)
        for (pid, _item), fl in by_source.items():
            src = frac(pid)
            for state in inputs.state_ids:
                total = sum(f.rate(state) for f in fl)
                if total <= 0:
                    continue
                supply = {c: total * fs for c, fs in src}
                demand = []   # (flow, complex|None, amount)
                for f in fl:
                    dst = frac(f.sink.id) if f.sink.kind == "process" else [(None, 1.0)]
                    demand += [(f, d, f.rate(state) * fd) for d, fd in dst]
                # local matches first: per complex, min(supply, demand there)
                rem_s = dict(supply)
                rem_d = []
                for f, d, amt in demand:
                    if d is not None and rem_s.get(d, 0.0) > 0:
                        local_total = sum(a for ff, dd, a in demand if dd == d)
                        take = amt * min(1.0, supply[d] / local_total)
                        add(f, d, False, d, state, take)
                        amt -= take
                    rem_d.append((f, d, amt))
                for c in rem_s:
                    local_total = sum(a for ff, dd, a in demand if dd == c)
                    rem_s[c] = supply[c] - min(supply[c], local_total)
                R = sum(rem_s.values())
                if R <= TOL * total:
                    continue
                for f, d, amt in rem_d:
                    if amt <= 0:
                        continue
                    for c, s in rem_s.items():
                        add(f, c, False, d, state, amt * s / R)
    out = []
    for (fid, item, carrier, src, from_ing, sink, kind), rates in sorted(
            pieces.items(), key=lambda kv: (kv[0][0], kv[0][3], str(kv[0][5]))):
        out.append(ComplexFlow(fid, item, carrier, src, from_ing, sink, kind,
                               tuple(sorted(rates.items()))))
    _check_split(inputs, out)
    return tuple(out)


def _check_split(inputs: PhysicalInputs, pieces: list[ComplexFlow]) -> None:
    got: dict[tuple[str, str], float] = defaultdict(float)
    for p in pieces:
        for s, r in p.rate_per_min:
            got[p.flow_id, s] += r
    for f in inputs.flows:
        for s, r in f.rate_per_min:
            if abs(got[f.flow_id, s] - r) > 1e-6 * max(1.0, r):
                raise GroupingError(f"flow {f.flow_id} in {s}: split carries {got[f.flow_id, s]}, "
                                    f"declared {r} (internal error: material lost)")


@dataclass(frozen=True)
class GroupingMetrics:
    complexes: int
    modules: int
    machines: int
    machine_delta: int
    module_utilisation: float          # machines / (modules x capacity)
    internal_flow: float               # envelope items/min staying inside a complex
    external_flow: float               # between complexes (not counting ingress)
    ingress_flow: float


def metrics(g: Grouping, library) -> GroupingMetrics:
    mods = cap = mach = 0
    for c in g.complexes:
        for s in stacks(c.allocations, library):
            mods += s.modules
            cap += s.modules * s.capacity
            mach += s.machines
    internal = sum(f.envelope for f in g.flows if f.internal)
    external = sum(f.envelope for f in g.flows if not f.from_ingress and f.sink is not None
                   and not f.internal)
    ingress = sum(f.envelope for f in g.flows if f.from_ingress and f.sink is not None)
    return GroupingMetrics(len(g.complexes), mods, mach, sum(d for _, d in g.machine_delta),
                           mach / cap if cap else 0.0, internal, external, ingress)
