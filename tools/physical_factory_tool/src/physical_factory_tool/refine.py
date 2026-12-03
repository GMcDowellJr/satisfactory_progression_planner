"""Joint refinement of placement and logistics (site-planner reframe A21.5).

The prototype's main finding: an initial placement is needed to know the
logistics demand, and once corridors are routed the placement should be
reconsidered, but not torn up to fit an early corridor proposal (fixed
primary corridors made every relocation worse on its own objective). So:

1. start from an incumbent (a placement, a warm start, or a built layout);
2. route the corridors for it and measure it (`evaluate`);
3. for each movable complex, try the best few alternative poses and
   arrangements under the placement proxy, route the WHOLE network again for
   each (shared loads change), and measure;
4. accept a move only if the result is feasible and strictly better under the
   DECLARED objective; otherwise keep the incumbent and log the move as
   rejected, with its metrics;
5. repeat until a round accepts nothing or the round limit is reached.

The incumbent is never replaced by a worse candidate (A21.5), locked
complexes never move, and unbuilt ones stay movable. Every evaluated
candidate is kept, so the non-dominated set over the declared Pareto metrics
can be reported with its trade-offs. No claim of optimality: this is a local
search.

Hard constraints are separate from the objective: a candidate with an
unserved connection or an overlap is infeasible whatever its score.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .logistics import CorridorPolicy, Network, TerrainGrid, metrics as network_metrics, route
from .placement import PlacementPolicy, PlacementProblem, cost, separated


class ObjectiveError(ValueError):
    """An objective that names an unknown metric or no weights; refused by name."""


@dataclass(frozen=True)
class Objective:
    """sum(weight * metric). Declared in the policy with units; never defaulted."""
    objective_id: str
    terms: tuple[tuple[str, float, str], ...]   # (metric, weight, unit)

    def value(self, m: dict) -> float:
        out = 0.0
        for name, w, _ in self.terms:
            if name not in m:
                raise ObjectiveError(f"objective {self.objective_id}: unknown metric {name!r}")
            out += w * float(m[name])
        return out


@dataclass
class Candidate:
    candidate_id: str
    origin: str
    rows: np.ndarray
    network: Network
    metrics: dict
    feasible: bool
    infeasible_reasons: tuple[str, ...]
    objective: float


@dataclass
class RefineResult:
    incumbent: Candidate
    accepted: list = field(default_factory=list)    # (round, complex, candidate_id, objective)
    rejected: list = field(default_factory=list)    # (round, complex, candidate_id, objective, reason)
    evaluated: list = field(default_factory=list)   # every Candidate, incumbent first


def candidate_metrics(rows: np.ndarray, net: Network, prob: PlacementProblem,
                      cpol: CorridorPolicy, terrain: TerrainGrid, states: tuple[str, ...],
                      gap_F: int) -> tuple[dict, tuple[str, ...]]:
    nm = network_metrics(net, cpol, terrain.foundation_m, states)
    area = rows[:, 2] * rows[:, 3]
    arr = rows[:, 9].astype(int)
    floors = [prob.floors[i][a] for i, a in enumerate(arr)]
    findex = [prob.floor_index[i][a] for i, a in enumerate(arr)]
    reasons = []
    if nm.unserved:
        reasons.append(f"{nm.unserved} unserved connection(s)")
    for i in range(len(rows)):
        others = [rows[j] for j in range(len(rows)) if j != i]
        if others and not separated(rows[i:i + 1], others, gap_F)[0]:
            reasons.append(f"{prob.complex_ids[i]} overlaps or is closer than {gap_F} F")
            break
    for i, lk in enumerate(prob.locked):
        if lk is not None and not np.allclose(rows[i, :4], lk[:4]):
            reasons.append(f"locked {prob.complex_ids[i]} moved")
    # junction tiles: corridor tiles where three or more routed edges meet
    deg: dict = {}
    for a, b in net.loads:
        deg[a] = deg.get(a, 0) + 1
        deg[b] = deg.get(b, 0) + 1
    m = {
        "unserved": nm.unserved,
        "transport_item_m": nm.transport_item_m,
        "ingress_item_m": nm.ingress_item_m,
        "corridor_length_m": nm.corridor_length_m,
        "primary_length_m": nm.primary_length_m,
        "wide_length_m": nm.wide_length_m,
        "max_lanes": nm.max_lanes,
        "corridor_tiles": nm.corridor_tiles,
        "corridor_capacity_utilisation": nm.capacity_utilisation,
        "shared_edges": nm.shared_edges,
        "junction_tiles": sum(1 for v in deg.values() if v >= 3),
        "production_foundations": int(area.sum()),
        "logistics_foundations": nm.corridor_tiles,
        "floor_index": float(sum(findex)),
        "max_floors": int(max(floors)) if floors else 0,
        "complexes": len(rows),
        "mean_support_m": float(np.average(rows[:, 6], weights=area)) if area.sum() else 0.0,
        "max_relief_m": float(rows[:, 5].max()) if len(rows) else 0.0,
        "transport_by_state": dict(nm.transport_by_state),
        "ingress_by_state": dict(nm.ingress_by_state),
    }
    return m, tuple(reasons)


def evaluate(cid: str, origin: str, rows: np.ndarray, prob: PlacementProblem,
             terrain: TerrainGrid, connections, cpol: CorridorPolicy, objective: Objective,
             states: tuple[str, ...], gap_F: int, reserved=None) -> Candidate:
    rects = {prob.complex_ids[i]: tuple(int(v) for v in rows[i, :4]) for i in range(len(rows))}
    net = route(terrain, rects, connections, cpol, reserved)
    m, reasons = candidate_metrics(rows, net, prob, cpol, terrain, states, gap_F)
    return Candidate(cid, origin, rows.copy(), net, m, not reasons, reasons, objective.value(m))


def rank(c: Candidate) -> tuple:
    """Hard constraints before the objective (PR #17 review): any feasible
    candidate beats any infeasible one; among infeasible ones, fewer unserved
    connections first; then the declared objective. An infeasible start is
    therefore replaced by the first feasible repair found, whatever its score
    (an unserved connection adds no distance, so an infeasible layout can
    score deceptively low)."""
    return (0 if c.feasible else 1, int(c.metrics.get("unserved", 0)), c.objective)


def better(a: Candidate, b: Candidate) -> bool:
    """Strictly better than the incumbent: a different feasibility or unserved
    count decides; on equal footing the objective must improve."""
    ra, rb = rank(a), rank(b)
    if ra[:2] != rb[:2]:
        return ra[:2] < rb[:2]
    return ra[2] < rb[2] - 1e-9


def refine(start: Candidate, prob: PlacementProblem, ppol: PlacementPolicy, terrain: TerrainGrid,
           connections, cpol: CorridorPolicy, objective: Objective, states: tuple[str, ...], *,
           rounds: int, moves_per_complex: int, reserved=None) -> RefineResult:
    res = RefineResult(incumbent=start, evaluated=[start])
    n = len(prob.complex_ids)
    serial = 0
    for rnd in range(1, rounds + 1):
        any_accept = False
        for i in range(n):
            if prob.locked[i] is not None:
                continue
            inc = res.incumbent
            c = prob.candidates[i]
            others = [inc.rows[j] for j in range(n) if j != i]
            c = c[separated(c, others, ppol.gap_F)]
            same = np.all(np.isclose(c[:, [0, 1, 2, 3, 9]], inc.rows[i, [0, 1, 2, 3, 9]]), axis=1)
            c = c[~same]
            if not len(c):
                continue
            v = cost(prob, ppol, i, c, inc.rows)
            picks = np.argsort(v, kind="stable")[:moves_per_complex]
            tried = []
            for k in picks:
                rows = inc.rows.copy()
                rows[i] = c[k]
                serial += 1
                cand = evaluate(f"r{rnd}m{serial}", f"move {prob.complex_ids[i]}", rows, prob,
                                terrain, connections, cpol, objective, states, ppol.gap_F, reserved)
                res.evaluated.append(cand)
                tried.append(cand)
            best = min(tried, key=rank) if tried else None
            take = best is not None and better(best, inc)
            for t in tried:
                if take and t is best:
                    continue
                reason = ("; ".join(t.infeasible_reasons) if not t.feasible and not take else
                          "no better than the incumbent" if not take else
                          "not the best move for this complex")
                res.rejected.append((rnd, prob.complex_ids[i], t.candidate_id, t.objective, reason))
            if take:
                res.accepted.append((rnd, prob.complex_ids[i], best.candidate_id, best.objective))
                res.incumbent = best
                any_accept = True
        if not any_accept:
            break
    return res


def pareto(cands: list[Candidate], metrics: tuple[str, ...]) -> list[Candidate]:
    """Feasible candidates no other feasible candidate dominates (all metrics
    minimised). Duplicates by metric vector keep the first."""
    feas = [c for c in cands if c.feasible]
    out, seen = [], set()
    for c in feas:
        vc = tuple(float(c.metrics[m]) for m in metrics)
        if vc in seen:
            continue
        dominated = False
        for d in feas:
            vd = tuple(float(d.metrics[m]) for m in metrics)
            if all(a <= b for a, b in zip(vd, vc)) and any(a < b for a, b in zip(vd, vc)):
                dominated = True
                break
        if not dominated:
            out.append(c)
            seen.add(vc)
    return out
