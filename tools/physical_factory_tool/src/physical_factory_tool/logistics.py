"""Factory-scale logistics corridors (site-planner reframe A21.5).

A corridor here is a RESERVATION: tiles on the foundation grid set aside for
belts, lifts or pipes between complexes, sized in lanes. It is not a conveyor
design (no splitters, ports, lift heights, collision), and the regional
skeleton of `corridor_tool` is not evidence of one. Three scales stay
distinct (A21.2): regional connectivity (`corridor_tool`, mode-neutral,
unchanged), these factory reservations, and detailed routing (future).

Method (generalised from the 2026-11-30 prototype `dune_corridor_revised.py`,
whose numbers this reproduced exactly on its inputs until three corrections
from the PR #17 review, 2026-12-03: a route takes at least one edge, so two
complexes one foundation apart are joined across their gap with a
capacity-checked, reserved strip instead of a free zero-length route; an
edge's width is the largest single-state load over every state it carries;
the footprint is the union of the current strips. On the prototype's
incumbent only the first moves a figure, and by exactly one 8 m edge per gap
connection; tests/test_physical_factory_dune.py):

- connections are routed one at a time, largest first (ties keep input
  order), by Dijkstra over 4-connected passable tiles not covered by a
  complex, from the source complex's edge tiles (or the tiles nearest an
  ingress point) to the sink complex's edge tiles;
- a connection needs ceil(rate / carrier capacity) lanes in each operating
  state. An edge's load is the per-state sum, and its width is
  ceil(max over states of load / lanes per foundation): states are
  alternatives, so their peaks are never added (A21.2);
- an edge wider than `max_width_F` is not taken, so a connection that cannot
  find room is UNSERVED and reported, never forced;
- width-dependent terrain (A21.2: a narrow lane may cross ground a wide one
  or a platform may not): each width w has a relief allowance; relief beyond
  it, and wet or non-landscape ground, are priced, not forbidden;
- reuse is cheaper than new ground (shared corridors), declared reserved tiles
  are cheaper than unreserved ones, and elevation change between tiles costs.

Every weight is a policy input (`CorridorPolicy`); the defaults live in the
policy file, not here. Metrics are reported separately (A21.5): nothing is
folded into a composite unless the caller declares the weights.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class CorridorPolicy:
    lanes_per_foundation: int
    max_width_F: int
    width_relief_allowance_m: tuple[float | None, ...]   # index w-1; None = no limit
    relief_weight: float
    soft_weight: float
    new_tile_weight: float
    base_step: float
    shared_step: float
    reserved_step: float
    elevation_weight: float
    port_candidates: int


@dataclass(frozen=True)
class Connection:
    connection_id: str
    item_id: str
    carrier: str
    source: tuple                 # ("complex", cid) or ("point", east_m, north_m)
    sink: str                     # complex id
    lanes: tuple[tuple[str, int], ...]   # (state, lanes needed)
    rates: tuple[tuple[str, float], ...]

    @property
    def envelope_rate(self) -> float:
        return max((r for _, r in self.rates), default=0.0)

    @property
    def is_ingress(self) -> bool:
        return self.source[0] == "point"


@dataclass(frozen=True)
class TerrainGrid:
    """What routing needs from the terrain, per tile [north, east]."""
    nx: int
    ny: int
    east0_m: float
    north0_m: float
    foundation_m: float
    tile_min_m: np.ndarray
    tile_max_m: np.ndarray
    tile_mean_m: np.ndarray
    passable: np.ndarray
    soft: np.ndarray


@dataclass
class Network:
    loads: dict = field(default_factory=dict)     # edge -> {state: lanes}
    strips: dict = field(default_factory=dict)    # edge -> frozenset of tiles
    paths: list = field(default_factory=list)     # (connection, [tiles] or [])
    footprint: set = field(default_factory=set)

    def width(self, edge) -> int:
        return max(self.loads[edge].values())


def _edge(a, b):
    return (a, b) if a <= b else (b, a)


def _strip(a, b, k, o):
    dx, dy = b[0] - a[0], b[1] - a[1]
    return frozenset((p[0] - dy * j, p[1] + dx * j) for p in (a, b) for j in range(o, o + k))


def route(terrain: TerrainGrid, rects: dict[str, tuple[int, int, int, int]],
          connections: list[Connection], policy: CorridorPolicy,
          reserved: np.ndarray | None = None) -> Network:
    """Route every connection over the shared network. `rects` maps complex id
    to (x, y, east_F, north_F) on the tile grid. Deterministic."""
    nx, ny = terrain.nx, terrain.ny
    occ = np.zeros((ny, nx), dtype=bool)
    for x, y, w, h in rects.values():
        occ[y:y + h, x:x + w] = True
    free = terrain.passable & ~occ
    if reserved is None:
        reserved = np.zeros_like(free)
    lo, hi, mean, soft = terrain.tile_min_m, terrain.tile_max_m, terrain.tile_mean_m, terrain.soft
    lanes_per = policy.lanes_per_foundation
    allowance = policy.width_relief_allowance_m
    net = Network()
    cache: dict = {}

    def boundary(cid):
        x, y, w, h = rects[cid]
        cand = ([(x - 1, j) for j in range(y, y + h)] + [(x + w, j) for j in range(y, y + h)]
                + [(j, y - 1) for j in range(x, x + w)] + [(j, y + h) for j in range(x, x + w)])
        return [(a, b) for a, b in cand if 0 <= a < nx and 0 <= b < ny and free[b, a]]

    def point_ports(e, n):
        yy, xx = np.where(free)
        dd = (terrain.east0_m + xx * terrain.foundation_m + terrain.foundation_m / 2 - e) ** 2 + \
             (terrain.north0_m + yy * terrain.foundation_m + terrain.foundation_m / 2 - n) ** 2
        return [(int(xx[i]), int(yy[i])) for i in np.argsort(dd)[:policy.port_candidates]]

    def options(a, b, k):
        out = []
        for o in range(1 - k, 1):
            s = _strip(a, b, k, o)
            if all(0 <= x < nx and 0 <= y < ny and free[y, x] for x, y in s):
                out.append(s)
        return out

    def score(s, k):
        lim = allowance[k - 1]
        relief = max(hi[y, x] for x, y in s) - min(lo[y, x] for x, y in s)
        over = 0.0 if lim is None else max(0.0, relief - lim)
        return policy.relief_weight * over + policy.soft_weight * sum(soft[y, x] for x, y in s)

    order = sorted(range(len(connections)), key=lambda i: -connections[i].envelope_rate)
    for i in order:
        c = connections[i]
        need = dict(c.lanes)
        starts = point_ports(*c.source[1:]) if c.is_ingress else boundary(c.source[1])
        ends = set(boundary(c.sink))
        # Search states are (tile, moved). A route must take at least one
        # edge, so a start tile that is also an end tile (two complexes one
        # foundation apart share their gap) is not a route by itself: the
        # connection crosses the gap along an edge, which is capacity-checked
        # and reserves its strip like any other (PR #17 review).
        d = {(a, 0): 0 for a in starts}
        prev: dict = {}
        heap = [(0, (a, 0)) for a in starts]
        heapq.heapify(heap)
        found = None
        choice: dict = {}
        while heap:
            v, st = heapq.heappop(heap)
            if v != d[st]:
                continue
            a, moved = st
            if moved and a in ends:
                found = st
                break
            x, y = a
            for b in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if not (0 <= b[0] < nx and 0 <= b[1] < ny and free[b[1], b[0]]):
                    continue
                key = _edge(a, b)
                cur = net.loads.get(key, {})
                # the largest single-state load over EVERY state the edge
                # carries, not only the incoming connection's states
                peak = max((cur.get(s, 0) + need.get(s, 0) for s in set(cur) | set(need)), default=0)
                k = math.ceil(peak / lanes_per)
                if k > policy.max_width_F:
                    continue
                if (key, k) not in cache:
                    cache[key, k] = [(s, score(s, k)) for s in options(*key, k)]
                if not cache[key, k]:
                    continue
                s, pen = min(cache[key, k], key=lambda t: t[1] + policy.new_tile_weight * len(t[0] - net.footprint))
                choice[key] = s
                base = (policy.shared_step if any(cur.values()) else
                        policy.reserved_step if reserved[y, x] else policy.base_step)
                step = (base + policy.elevation_weight * abs(mean[y, x] - mean[b[1], b[0]])
                        + pen + policy.new_tile_weight * len(s - net.footprint))
                nv = v + step
                nb = (b, 1)
                if nv < d.get(nb, 1e99):
                    d[nb] = nv
                    prev[nb] = st
                    heapq.heappush(heap, (nv, nb))
        path = []
        if found is not None:
            states = [found]
            while states[-1] in prev:
                states.append(prev[states[-1]])
            path = [t for t, _ in reversed(states)]
            for a, b in zip(path, path[1:]):
                key = _edge(a, b)
                loads = net.loads.setdefault(key, {})
                for s, n in need.items():
                    loads[s] = loads.get(s, 0) + n
                net.strips[key] = choice[key]
            # The footprint is the union of the CURRENT strips: a widened edge
            # may shift its strip, and the tiles it left are no longer
            # reserved (PR #17 review).
            net.footprint = set().union(*net.strips.values()) if net.strips else set()
        net.paths.append((c, path))
    # restore input order for reporting
    pos = {id(c): i for i, c in enumerate(connections)}
    net.paths.sort(key=lambda t: pos[id(t[0])])
    return net


@dataclass(frozen=True)
class NetworkMetrics:
    unserved: int
    transport_item_m: float          # envelope rate x routed length, complex to complex
    ingress_item_m: float            # envelope rate x routed length, ingress to complex
    transport_by_state: tuple[tuple[str, float], ...]
    ingress_by_state: tuple[tuple[str, float], ...]
    corridor_length_m: float
    primary_length_m: float          # edges at >= lanes_per_foundation lanes
    wide_length_m: float             # edges wider than one foundation
    max_lanes: int
    corridor_tiles: int
    capacity_utilisation: float      # sum lanes / sum (width x lanes per F) over edges
    shared_edges: int                # edges carrying more than one connection


def metrics(net: Network, policy: CorridorPolicy, foundation_m: float, states: tuple[str, ...]) -> NetworkMetrics:
    f = foundation_m
    tr = sum(c.envelope_rate * (len(p) - 1) * f for c, p in net.paths if p and not c.is_ingress)
    ing = sum(c.envelope_rate * (len(p) - 1) * f for c, p in net.paths if p and c.is_ingress)
    by_t, by_i = [], []
    for s in states:
        by_t.append((s, sum(dict(c.rates).get(s, 0.0) * (len(p) - 1) * f for c, p in net.paths
                            if p and not c.is_ingress)))
        by_i.append((s, sum(dict(c.rates).get(s, 0.0) * (len(p) - 1) * f for c, p in net.paths
                            if p and c.is_ingress)))
    widths = {e: net.width(e) for e in net.loads}
    used = sum(widths.values())
    cap = sum(math.ceil(w / policy.lanes_per_foundation) * policy.lanes_per_foundation
              for w in widths.values())
    users: dict = {}
    for c, p in net.paths:
        for a, b in zip(p, p[1:]):
            users[_edge(a, b)] = users.get(_edge(a, b), 0) + 1
    return NetworkMetrics(
        unserved=sum(1 for _, p in net.paths if not p),
        transport_item_m=tr, ingress_item_m=ing,
        transport_by_state=tuple(by_t), ingress_by_state=tuple(by_i),
        corridor_length_m=f * len(net.loads),
        primary_length_m=f * sum(1 for w in widths.values() if w >= policy.lanes_per_foundation),
        wide_length_m=f * sum(1 for w in widths.values() if w > policy.lanes_per_foundation),
        max_lanes=max(widths.values(), default=0),
        corridor_tiles=len(net.footprint),
        capacity_utilisation=used / cap if cap else 0.0,
        shared_edges=sum(1 for n in users.values() if n > 1),
    )
