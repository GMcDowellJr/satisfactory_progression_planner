"""Versioned contracts of the physical factory engine (site-planner reframe A21).

`physical-inputs/1` is what the engine consumes. It is source-independent:
`tools/physical_factory_run.py` writes one from a `factory-plan/1` (the native
path), and a hand-declared document or a future external adapter (SFMD, A21.7)
writes the same shape. The engine never re-derives a production figure: every
rate, machine count and clock arrives here already decided by the production
authority (A21.2: physical engineering consumes production, it does not
recalculate it).

Shape, every key required and unknown keys refused (as factory-inputs/1):

    schema           "physical-inputs/1"
    source           {kind, label, digest}: kind is factory-plan/1 | declared | external
    world            {world_extract_id, world_config_id}
    grid             {origin_east_m, origin_north_m, foundation_m, orientation_deg}
    region           {east_min_m, east_max_m, north_min_m, north_max_m}
    operating_states [{state_id, description}]
    processes        [{process_id, recipe_id, building_id, machines, clock,
                       machine_equivalents, inputs, outputs}]   rates at machines x clock
    ingress          [{ingress_id, socket_id, item_id, east_m, north_m}]
    flows            [{flow_id, item_id, carrier, source, sink, rate_per_min}]
                       source/sink: {kind, id}; rate_per_min: {state_id: rate}
    transport        {carriers: {belt|pipe: {capacity_per_min, mark}}, lanes_per_foundation}
    construction     {module_library}          a repo-relative path
    grouping         null (one complex per process) or {groups: [...]} (grouping.py)
    policy           a repo-relative path to the engine policy (all weights live there)
    locked           [{complex_id, x, y, east_F, north_F}]      built; never moved
    reserved_tiles   [[x, y], ...]  corridor tiles preferred (e.g. an earlier lane plan)
    seed             int: the only source of randomness

Operating states are MUTUALLY EXCLUSIVE alternatives (A21.2): storage filling,
storage full, Project Assembly, later phases. Each state's flows must balance
on their own; nothing sums peaks across states. A corridor edge is sized by
the largest load it carries in any one state.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

INPUTS_SCHEMA = "physical-inputs/1"
PLAN_SCHEMA = "physical-plan/1"

INPUT_KEYS = ("schema", "source", "world", "grid", "region", "operating_states", "processes",
              "ingress", "flows", "transport", "construction", "grouping", "policy", "locked",
              "reserved_tiles", "seed")
SOURCE_KINDS = ("factory-plan/1", "declared", "external")
NODE_SOURCE_KINDS = ("process", "ingress", "import")
NODE_SINK_KINDS = ("process", "export", "sink", "storage")
CARRIERS = ("belt", "pipe")
EPS = 1e-6


class PhysicalInputError(ValueError):
    """A physical-inputs document that cannot be read as declared; refused by name."""


@dataclass(frozen=True)
class Process:
    process_id: str
    recipe_id: str
    building_id: str
    machines: int                 # whole machines, as the production authority sized them
    clock: float                  # fraction of nameplate, one clock for the process
    machine_equivalents: float    # machines x clock, carried for the conservation check
    inputs: tuple[tuple[str, float], ...]    # item, per minute at machines x clock
    outputs: tuple[tuple[str, float], ...]


@dataclass(frozen=True)
class Ingress:
    ingress_id: str
    socket_id: str | None         # canonical world socket, or None for a declared point
    item_id: str
    east_m: float
    north_m: float


@dataclass(frozen=True)
class Endpoint:
    kind: str
    id: str


@dataclass(frozen=True)
class Flow:
    flow_id: str
    item_id: str
    carrier: str
    source: Endpoint
    sink: Endpoint
    rate_per_min: tuple[tuple[str, float], ...]   # (state_id, rate)

    def rate(self, state_id: str) -> float:
        return dict(self.rate_per_min).get(state_id, 0.0)

    @property
    def envelope(self) -> float:
        """Largest rate in any ONE state: what a reservation must carry."""
        return max((r for _, r in self.rate_per_min), default=0.0)


@dataclass(frozen=True)
class LockedComplex:
    complex_id: str
    x: int
    y: int
    east_F: int
    north_F: int


@dataclass(frozen=True)
class PhysicalInputs:
    source_kind: str
    source_label: str
    source_digest: str | None
    world_extract_id: str
    world_config_id: str
    grid: dict
    region: dict
    states: tuple[tuple[str, str], ...]
    processes: tuple[Process, ...]
    ingress: tuple[Ingress, ...]
    flows: tuple[Flow, ...]
    carriers: tuple[tuple[str, float, str | None], ...]   # carrier, capacity/min, mark
    lanes_per_foundation: int
    module_library: str
    grouping: dict | None
    policy: str
    locked: tuple[LockedComplex, ...]
    reserved_tiles: tuple[tuple[int, int], ...]
    seed: int
    digest: str = field(default="")

    def process(self, process_id: str) -> Process:
        for p in self.processes:
            if p.process_id == process_id:
                return p
        raise PhysicalInputError(f"unknown process {process_id!r}")

    def capacity(self, carrier: str) -> float:
        for c, cap, _ in self.carriers:
            if c == carrier:
                return cap
        raise PhysicalInputError(f"no {carrier} capacity declared in transport.carriers")

    @property
    def state_ids(self) -> tuple[str, ...]:
        return tuple(s for s, _ in self.states)


def digest(doc: dict) -> str:
    """SHA-256 of the canonical JSON of a document (sorted keys, no spaces)."""
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":"))
                          .encode("utf-8")).hexdigest()


def _keys(obj, keys, where):
    if not isinstance(obj, dict):
        raise PhysicalInputError(f"{where}: expected an object")
    missing = [k for k in keys if k not in obj]
    unknown = sorted(set(obj) - set(keys))
    if missing:
        raise PhysicalInputError(f"{where}: missing key(s) {missing}")
    if unknown:
        raise PhysicalInputError(f"{where}: unknown key(s) {unknown}")


def _rates(items, where) -> tuple[tuple[str, float], ...]:
    out = []
    for e in items:
        _keys(e, ("item_id", "rate_per_min"), where)
        if e["rate_per_min"] < 0:
            raise PhysicalInputError(f"{where}: negative rate for {e['item_id']}")
        out.append((e["item_id"], float(e["rate_per_min"])))
    return tuple(out)


def parse_inputs(doc: dict) -> PhysicalInputs:
    """Read a physical-inputs/1 document, refusing anything ambiguous by name.

    Structural checks only (keys, kinds, references, positivity, whole
    machines). Material balance per state is `conservation.check`, which the
    engine runs before anything is placed.
    """
    _keys(doc, INPUT_KEYS, "physical-inputs")
    if doc["schema"] != INPUTS_SCHEMA:
        raise PhysicalInputError(f"schema {doc['schema']!r} is not {INPUTS_SCHEMA!r}; "
                                 "other versions are refused, never read as this one")
    src = doc["source"]
    _keys(src, ("kind", "label", "digest"), "source")
    if src["kind"] not in SOURCE_KINDS:
        raise PhysicalInputError(f"source.kind {src['kind']!r} not in {SOURCE_KINDS}")
    _keys(doc["world"], ("world_extract_id", "world_config_id"), "world")
    _keys(doc["grid"], ("origin_east_m", "origin_north_m", "foundation_m", "orientation_deg"), "grid")
    _keys(doc["region"], ("east_min_m", "east_max_m", "north_min_m", "north_max_m"), "region")

    states = []
    for s in doc["operating_states"]:
        _keys(s, ("state_id", "description"), "operating_states[]")
        states.append((s["state_id"], s["description"]))
    if not states:
        raise PhysicalInputError("operating_states is empty: at least one state is declared")
    if len({s for s, _ in states}) != len(states):
        raise PhysicalInputError("operating_states: duplicate state_id")
    state_ids = {s for s, _ in states}

    procs = []
    for p in doc["processes"]:
        _keys(p, ("process_id", "recipe_id", "building_id", "machines", "clock",
                  "machine_equivalents", "inputs", "outputs"), "processes[]")
        if not isinstance(p["machines"], int) or p["machines"] < 1:
            raise PhysicalInputError(f"process {p['process_id']}: machines must be a whole "
                                     "number >= 1 (fractional machines are the solve's, not "
                                     "a building's)")
        if not 0 < p["clock"] <= 2.5 + EPS:
            raise PhysicalInputError(f"process {p['process_id']}: clock {p['clock']} outside (0, 2.5]")
        if abs(p["machines"] * p["clock"] - p["machine_equivalents"]) > 1e-6 * max(1, p["machine_equivalents"]):
            raise PhysicalInputError(f"process {p['process_id']}: machines x clock "
                                     f"{p['machines'] * p['clock']} != machine_equivalents "
                                     f"{p['machine_equivalents']}")
        procs.append(Process(p["process_id"], p["recipe_id"], p["building_id"], p["machines"],
                             float(p["clock"]), float(p["machine_equivalents"]),
                             _rates(p["inputs"], f"process {p['process_id']} inputs"),
                             _rates(p["outputs"], f"process {p['process_id']} outputs")))
    pids = [p.process_id for p in procs]
    if len(set(pids)) != len(pids):
        raise PhysicalInputError("processes: duplicate process_id")

    ingress = []
    for g in doc["ingress"]:
        _keys(g, ("ingress_id", "socket_id", "item_id", "east_m", "north_m"), "ingress[]")
        ingress.append(Ingress(g["ingress_id"], g["socket_id"], g["item_id"],
                               float(g["east_m"]), float(g["north_m"])))
    gids = {g.ingress_id for g in ingress}
    if len(gids) != len(ingress):
        raise PhysicalInputError("ingress: duplicate ingress_id")

    flows = []
    for f in doc["flows"]:
        _keys(f, ("flow_id", "item_id", "carrier", "source", "sink", "rate_per_min"), "flows[]")
        if f["carrier"] not in CARRIERS:
            raise PhysicalInputError(f"flow {f['flow_id']}: carrier {f['carrier']!r} not in {CARRIERS}")
        _keys(f["source"], ("kind", "id"), f"flow {f['flow_id']} source")
        _keys(f["sink"], ("kind", "id"), f"flow {f['flow_id']} sink")
        if f["source"]["kind"] not in NODE_SOURCE_KINDS:
            raise PhysicalInputError(f"flow {f['flow_id']}: source kind {f['source']['kind']!r}")
        if f["sink"]["kind"] not in NODE_SINK_KINDS:
            raise PhysicalInputError(f"flow {f['flow_id']}: sink kind {f['sink']['kind']!r}")
        for end in (f["source"], f["sink"]):
            if end["kind"] == "process" and end["id"] not in pids:
                raise PhysicalInputError(f"flow {f['flow_id']}: unknown process {end['id']!r}")
            if end["kind"] == "ingress" and end["id"] not in gids:
                raise PhysicalInputError(f"flow {f['flow_id']}: unknown ingress {end['id']!r}")
        rates = f["rate_per_min"]
        if not isinstance(rates, dict) or set(rates) - state_ids:
            raise PhysicalInputError(f"flow {f['flow_id']}: rate_per_min must map declared "
                                     f"state ids to rates; got {rates!r}")
        if any(v < 0 for v in rates.values()):
            raise PhysicalInputError(f"flow {f['flow_id']}: negative rate")
        flows.append(Flow(f["flow_id"], f["item_id"], f["carrier"],
                          Endpoint(f["source"]["kind"], f["source"]["id"]),
                          Endpoint(f["sink"]["kind"], f["sink"]["id"]),
                          tuple(sorted((k, float(v)) for k, v in rates.items()))))
    if len({f.flow_id for f in flows}) != len(flows):
        raise PhysicalInputError("flows: duplicate flow_id")

    tr = doc["transport"]
    _keys(tr, ("carriers", "lanes_per_foundation"), "transport")
    carriers = []
    for c, spec in tr["carriers"].items():
        if c not in CARRIERS:
            raise PhysicalInputError(f"transport.carriers: unknown carrier {c!r}")
        _keys(spec, ("capacity_per_min", "mark"), f"transport.carriers.{c}")
        if spec["capacity_per_min"] <= 0:
            raise PhysicalInputError(f"transport.carriers.{c}: capacity must be positive")
        carriers.append((c, float(spec["capacity_per_min"]), spec["mark"]))
    used = {f.carrier for f in flows}
    missing = used - {c for c, _, _ in carriers}
    if missing:
        raise PhysicalInputError(f"flows use carrier(s) {sorted(missing)} with no declared capacity")
    if not isinstance(tr["lanes_per_foundation"], int) or tr["lanes_per_foundation"] < 1:
        raise PhysicalInputError("transport.lanes_per_foundation must be a whole number >= 1")
    _keys(doc["construction"], ("module_library",), "construction")

    locked = []
    for lk in doc["locked"]:
        _keys(lk, ("complex_id", "x", "y", "east_F", "north_F"), "locked[]")
        locked.append(LockedComplex(lk["complex_id"], int(lk["x"]), int(lk["y"]),
                                    int(lk["east_F"]), int(lk["north_F"])))
    if not isinstance(doc["seed"], int):
        raise PhysicalInputError("seed must be an integer (the engine's only randomness)")

    return PhysicalInputs(
        source_kind=src["kind"], source_label=src["label"], source_digest=src["digest"],
        world_extract_id=doc["world"]["world_extract_id"],
        world_config_id=doc["world"]["world_config_id"],
        grid=dict(doc["grid"]), region=dict(doc["region"]), states=tuple(states),
        processes=tuple(procs), ingress=tuple(ingress), flows=tuple(flows),
        carriers=tuple(carriers), lanes_per_foundation=tr["lanes_per_foundation"],
        module_library=doc["construction"]["module_library"], grouping=doc["grouping"],
        policy=doc["policy"], locked=tuple(locked),
        reserved_tiles=tuple((int(a), int(b)) for a, b in doc["reserved_tiles"]),
        seed=doc["seed"], digest=digest(doc),
    )
