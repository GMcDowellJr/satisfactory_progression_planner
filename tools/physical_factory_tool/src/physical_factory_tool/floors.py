"""Floor arrangement inside a complex: intra-complex material movement (A21.4).

Given a complex's modules (each labelled with the process it holds and its
machine count) and an arrangement (columns and their heights), assign modules
to (column, floor) slots and measure the movement that assignment implies:

    horizontal   item-metres/min between columns   (column pitch)
    vertical     item-metres/min between floors    (floor pitch)
    external     item-metres/min lifting external traffic to ground ports

The index is the prototype's (`dune_lane_study.py`): internal flows are
allocated module-to-module greedily by distance, each module supplying and
drawing in proportion to its machines; external flows are charged their rate
times the machine-weighted mean floor height of the process's modules,
because every external connection is assumed at a ground-level port.

Assumptions carried, NOT verified (A21.6): the floor pitch (the prototype used
12 m), ground-level external ports, and proportional/greedy transfer
allocation. They are policy inputs and every result says so. This is a proxy
for lift and belt effort, not a routed design.

Search: every distinct assignment is evaluated when there are at most
`exact_limit` of them; above that a deterministic best-improvement swap
search runs from a stacked start and the result is marked `heuristic`.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass

from .modules import Arrangement, ModuleStack


@dataclass(frozen=True)
class FloorPlan:
    slots: tuple[tuple[int, int, str, int], ...]   # (column, floor, process_id, machines)
    horizontal: float
    vertical: float
    external: float
    exact: bool

    @property
    def index(self) -> float:
        return self.horizontal + self.vertical + self.external


def _multiset_permutations(counts: Counter):
    keys = sorted(counts)
    n = sum(counts.values())
    seq: list[str] = []

    def rec():
        if len(seq) == n:
            yield tuple(seq)
            return
        for k in keys:
            if counts[k]:
                counts[k] -= 1
                seq.append(k)
                yield from rec()
                seq.pop()
                counts[k] += 1
    yield from rec()


def _distinct_count(counts: Counter) -> int:
    n = sum(counts.values())
    out = math.factorial(n)
    for c in counts.values():
        out //= math.factorial(c)
    return out


def arrange(stacks: tuple[ModuleStack, ...], arr: Arrangement, *,
            internal: list[tuple[str, str, float]], external: list[tuple[str, float]],
            column_pitch_m: float, floor_pitch_m: float, exact_limit: int) -> FloorPlan:
    """Best floor assignment under the index above.

    internal: (source process, sink process, items/min) inside this complex.
    external: (process, items/min) for every flow crossing the complex edge.
    """
    # A module's identity is (process, machines in it): a partial module is a
    # different module from a full one of the same process, and may stand on
    # any floor (PR #17 review: with identities by process alone, the partial
    # module was always assigned the last slot of its process).
    caps: dict[str, list[int]] = {}
    for s in stacks:
        per = [s.capacity] * (s.modules - 1) + [s.machines - s.capacity * (s.modules - 1)]
        caps[s.process_id] = caps.get(s.process_id, []) + per
    total = {pid: sum(v) for pid, v in caps.items()}
    counts = Counter((pid, m) for pid, v in caps.items() for m in v)
    slots = []
    for col, h in enumerate(arr.heights):
        for fl in range(h):
            slots.append((col, fl))
    ce = max(1, arr.columns_east)
    colxy = [(c % ce, c // ce) for c in range(len(arr.heights))]

    def dist(a, b):
        (ca, fa), (cb, fb) = slots[a], slots[b]
        (xa, ya), (xb, yb) = colxy[ca], colxy[cb]
        return column_pitch_m * (abs(xa - xb) + abs(ya - yb)), floor_pitch_m * abs(fa - fb)

    def evaluate(seq):
        idx: dict[str, list[int]] = {}
        mach: dict[str, list[int]] = {}
        for i, (pid, m) in enumerate(seq):
            idx.setdefault(pid, []).append(i)
            mach.setdefault(pid, []).append(m)
        hz = vt = 0.0
        for src, dst, q in internal:
            aa, bb = idx[src], idx[dst]
            sup = [c * q / total[src] for c in mach[src]]
            dem = [c * q / total[dst] for c in mach[dst]]
            order = sorted((sum(dist(a, b)), i, j) for i, a in enumerate(aa) for j, b in enumerate(bb))
            for _, i, j in order:
                v = min(sup[i], dem[j])
                if v <= 0:
                    continue
                sup[i] -= v
                dem[j] -= v
                h, z = dist(aa[i], bb[j])
                hz += v * h
                vt += v * z
        ex = 0.0
        for pid, q in external:
            ex += q * sum(slots[i][1] * floor_pitch_m * c for i, c in zip(idx[pid], mach[pid])) / total[pid]
        return hz, vt, ex

    def better(cand, best):
        return best is None or sum(cand[1:4]) < sum(best[1:4]) - 1e-9

    best = None
    exact = _distinct_count(counts) <= exact_limit
    if exact:
        for seq in _multiset_permutations(Counter(counts)):
            hz, vt, ex = evaluate(seq)
            if better((seq, hz, vt, ex), best):
                best = (seq, hz, vt, ex)
    else:
        seq = []
        for lab in sorted(counts, key=lambda lab: (-counts[lab], lab)):
            seq += [lab] * counts[lab]
        cur = (tuple(seq), *evaluate(seq))
        improved = True
        while improved:
            improved = False
            top = cur
            for i in range(len(seq)):
                for j in range(i + 1, len(seq)):
                    if top[0][i] == top[0][j]:
                        continue
                    s2 = list(cur[0]); s2[i], s2[j] = s2[j], s2[i]
                    cand = (tuple(s2), *evaluate(s2))
                    if better(cand, top):
                        top = cand
            if top is not cur:
                cur, improved = top, True
        best = cur
    seq, hz, vt, ex = best
    out = tuple((col, fl, pid, m) for (col, fl), (pid, m) in zip(slots, seq))
    return FloorPlan(out, hz, vt, ex, exact)
