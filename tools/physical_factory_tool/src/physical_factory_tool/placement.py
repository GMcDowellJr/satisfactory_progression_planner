"""Material-flow-aware complex placement on terrain (site-planner reframe A21.4).

Candidates: for every complex, every arrangement it may take (modules.py) and
every qualifying placement of that arrangement's footprint, both rotations
(build_surface_tool.module_footprints). Placement picks one candidate per
complex with no two closer than `gap_F` foundations and no candidate over a
locked complex.

The placement cost is a proxy: Manhattan distance between footprint centres,
weighted by the material that moves, and distance from each complex to its
resource ingress points. Corridors are not routed here; `refine.py` routes
them and judges candidates on routed metrics, so a placement is never
committed on proxy distances alone (A21.4: placement and logistics are
revisited together).

Terms, all declared in the policy (`PlacementPolicy`), in "tile" units
(one foundation) unless named:

    terrain     support_weight * mean support (m)
                + relief_soft_weight * max(relief - relief_soft_m, 0)
                + relief_hard_weight * max(relief - relief_hard_m, 0)
    footprint   area_weight * foundations
    height      height_weight * max(floors - free_floors, 0)^2
    floors      floor_index_weight * the complex's floor index (floors.py)
    flow        sum over partners of d * (W / capacity + link_weight)
                + max(d - long_tiles, 0)^2 / long_scale * (W / (4 * capacity) + long_link_weight)
    ingress     sum over ingress points of d * (rate / capacity + 0.25) * ingress_weight

where d is the tile-centre Manhattan distance and W the envelope items/min
exchanged. These are the prototype's terms (`dune_corridor_revised.solve`)
with its constants moved into data.

Search: seeded construction (largest complexes first, with order noise) plus
sweeps that re-place one complex at a time, `restarts` times; the lowest
total placement cost wins. Seeded and deterministic for a seed. No claim of
optimality: a complex that finds no room is a failure of this search, not
proof that none exists, and is reported as such.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

COLS = ("x", "y", "w", "h", "platform_top_m", "relief_m", "mean_support_m", "max_support_m",
        "edge_support_m", "arrangement")


@dataclass(frozen=True)
class PlacementPolicy:
    gap_F: int
    support_weight: float
    relief_soft_m: float
    relief_soft_weight: float
    relief_hard_m: float
    relief_hard_weight: float
    area_weight: float
    free_floors: int
    height_weight: float
    floor_index_weight: float
    link_weight: float
    long_tiles: float
    long_scale: float
    long_link_weight: float
    ingress_weight: float
    warm_weight: float
    restarts: int
    sweeps: int
    noise_early: float
    noise_late: float


@dataclass(frozen=True)
class PlacementProblem:
    complex_ids: tuple[str, ...]
    candidates: tuple[np.ndarray, ...]      # per complex, rows of COLS
    floors: tuple[tuple[int, ...], ...]     # per complex, floors per arrangement index
    floor_index: tuple[tuple[float, ...], ...]
    weight: np.ndarray                      # (N, N) envelope items/min between complexes
    ingress: tuple[tuple[tuple[float, float, float], ...], ...]  # per complex (x_tile, y_tile, rate)
    capacity: float                         # belt items/min used to normalise W
    locked: tuple[np.ndarray | None, ...]   # fixed row per complex, or None


def _centre(rows: np.ndarray) -> np.ndarray:
    return rows[:, :2] + rows[:, 2:4] / 2


def separated(c: np.ndarray, others: list[np.ndarray], gap: int) -> np.ndarray:
    ok = np.ones(len(c), dtype=bool)
    for p in others:
        ok &= ((c[:, 0] + c[:, 2] + gap <= p[0]) | (p[0] + p[2] + gap <= c[:, 0])
               | (c[:, 1] + c[:, 3] + gap <= p[1]) | (p[1] + p[3] + gap <= c[:, 1]))
    return ok


def local_cost(prob: PlacementProblem, pol: PlacementPolicy, i: int, c: np.ndarray) -> np.ndarray:
    arr = c[:, 9].astype(int)
    floors = np.asarray(prob.floors[i], dtype=float)[arr]
    findex = np.asarray(prob.floor_index[i], dtype=float)[arr]
    return (pol.support_weight * c[:, 6]
            + pol.relief_soft_weight * np.maximum(c[:, 5] - pol.relief_soft_m, 0)
            + pol.relief_hard_weight * np.maximum(c[:, 5] - pol.relief_hard_m, 0)
            + pol.area_weight * c[:, 2] * c[:, 3]
            + pol.height_weight * np.maximum(floors - pol.free_floors, 0) ** 2
            + pol.floor_index_weight * findex)


def cost(prob: PlacementProblem, pol: PlacementPolicy, i: int, c: np.ndarray, p: np.ndarray,
         warm: np.ndarray | None = None) -> np.ndarray:
    xy = _centre(c)
    v = local_cost(prob, pol, i, c)
    if warm is not None:
        v = v + pol.warm_weight * np.abs(xy - _centre(warm[i:i + 1])[0]).sum(1)
    W = prob.weight
    js = np.where((W[i] > 0) & np.isfinite(p[:, 0]))[0]
    js = js[js != i]
    if len(js):
        pc = _centre(p[js])
        d = np.abs(xy[:, None, :] - pc[None, :, :]).sum(2)
        cap = prob.capacity
        v = v + d @ (W[i, js] / cap + pol.link_weight) \
            + (np.maximum(d - pol.long_tiles, 0) ** 2 / pol.long_scale) @ (W[i, js] / (4 * cap) + pol.long_link_weight)
    for ax, ay, q in prob.ingress[i]:
        v = v + np.abs(xy - np.array([ax, ay])).sum(1) * (q / prob.capacity + .25) * pol.ingress_weight
    return v


def total(prob: PlacementProblem, pol: PlacementPolicy, p: np.ndarray) -> float:
    """Placement cost of a full placement: local terms, each pair once, ingress."""
    n = len(p)
    xy = _centre(p)
    s = sum(float(local_cost(prob, pol, i, p[i:i + 1])[0]) for i in range(n))
    W = prob.weight
    for i in range(n):
        for j in range(i + 1, n):
            if W[i, j] > 0:
                d = float(np.abs(xy[i] - xy[j]).sum())
                s += d * (W[i, j] / prob.capacity + pol.link_weight) \
                    + max(d - pol.long_tiles, 0) ** 2 / pol.long_scale * (W[i, j] / (4 * prob.capacity) + pol.long_link_weight)
        for ax, ay, q in prob.ingress[i]:
            s += float(np.abs(xy[i] - np.array([ax, ay])).sum()) * (q / prob.capacity + .25) * pol.ingress_weight
    return s


@dataclass(frozen=True)
class PlacementResult:
    rows: np.ndarray | None          # (N, len(COLS)) or None when no complete placement
    cost: float
    complete_trials: int
    trials: int
    failed_complexes: tuple[str, ...]   # complexes that found no room in the last failed trial


def place(prob: PlacementProblem, pol: PlacementPolicy, seed: int,
          warm: np.ndarray | None = None) -> PlacementResult:
    rng = np.random.default_rng(seed)
    n = len(prob.complex_ids)
    best, best_cost, complete, failed = None, math.inf, 0, ()
    # Larger complexes are placed first in construction: they have the fewest places to go.
    sizes = np.array([float(np.mean(c[:, 2] * c[:, 3])) if len(c) else 0.0 for c in prob.candidates])
    for trial in range(pol.restarts):
        p = np.full((n, len(COLS)), np.nan)
        for i in range(n):
            if prob.locked[i] is not None:
                p[i] = prob.locked[i]
        if warm is not None:
            for i in range(n):
                if prob.locked[i] is None and np.isfinite(warm[i, 0]):
                    p[i] = warm[i]
        ok_trial = True
        for sweep in range(pol.sweeps):
            order = (sorted(range(n), key=lambda i: -sizes[i] * (1 + rng.uniform(-.5, .5)))
                     if sweep == 0 else list(rng.permutation(n)))
            for i in order:
                if prob.locked[i] is not None:
                    continue
                if sweep == 0 and np.isfinite(p[i, 0]):
                    continue
                c = prob.candidates[i]
                others = [p[j] for j in range(n) if j != i and np.isfinite(p[j, 0])]
                c = c[separated(c, others, pol.gap_F)] if others else c
                if not len(c):
                    if not np.isfinite(p[i, 0]):
                        ok_trial = False
                        failed = (prob.complex_ids[i],)
                    continue
                v = cost(prob, pol, i, c, p, warm)
                noise = pol.noise_early if sweep < 3 else pol.noise_late
                p[i] = c[int(np.argmin(v + rng.exponential(noise, len(c))))] if noise > 0 else c[int(np.argmin(v))]
            if not ok_trial:
                break
        if not ok_trial or not np.isfinite(p[:, 0]).all():
            continue
        complete += 1
        t = total(prob, pol, p)
        if t < best_cost:
            best, best_cost = p.copy(), t
    return PlacementResult(best, best_cost, complete, pol.restarts, () if best is not None else failed)
