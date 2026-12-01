"""Construction modules and complex arrangements (site-planner reframe A21.4).

A module is one floor of a construction unit (a Mk.1 blueprint, 4x4 F) holding
up to `machines_per_module` machines of one building. A complex is modules
arranged as columns on a base (a horizontal bank is one floor of several
columns; a tower is one column of several floors; anything between is
allowed, with unequal column heights). The library is data
(`planning_data/planning/model/construction/construction_modules.csv`);
nothing here assumes the Mk.1 counts.

Deliberately not decided here:
- which arrangement a complex uses: every arrangement within the declared
  policy bounds is enumerated, and placement evaluates them against terrain
  and logistics together (A21.3: height, footprint, access and material
  movement are judged together; a tower is not presumed better);
- a height limit: `max_floors` is a policy input. Three is not a cap, and the
  research's eight was a search bound, not a physical maximum;
- verified geometry: a module carries its capacity status and its geometry
  and port status separately, and an unverified one stays unverified.
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass


class ModuleError(ValueError):
    """A module library or arrangement the engine cannot honour; refused by name."""


@dataclass(frozen=True)
class ModuleType:
    module_type_id: str
    building_id: str
    machines_per_module: int
    footprint_east_F: int
    footprint_north_F: int
    stackable: bool
    floor_pitch_m: float | None
    unlock_recipe_id: str | None
    capacity_status: str
    geometry_status: str
    ports_status: str
    source: str


LIBRARY_COLUMNS = ("module_type_id", "building_id", "machines_per_module", "footprint_east_F",
                   "footprint_north_F", "stackable", "floor_pitch_m", "unlock_recipe_id",
                   "capacity_status", "geometry_status", "ports_status", "source", "note")


def load_library(path) -> dict[str, ModuleType]:
    """Module types keyed by building_id. One module type per building: a
    second would be a choice the library cannot make, so it is refused."""
    with open(path, encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if tuple(reader.fieldnames or ()) != LIBRARY_COLUMNS:
            raise ModuleError(f"{path}: columns {reader.fieldnames} are not {LIBRARY_COLUMNS}")
        out: dict[str, ModuleType] = {}
        for row in reader:
            mt = ModuleType(
                module_type_id=row["module_type_id"], building_id=row["building_id"],
                machines_per_module=int(row["machines_per_module"]),
                footprint_east_F=int(row["footprint_east_F"]),
                footprint_north_F=int(row["footprint_north_F"]),
                stackable=row["stackable"].strip().lower() == "true",
                floor_pitch_m=float(row["floor_pitch_m"]) if row["floor_pitch_m"].strip() else None,
                unlock_recipe_id=row["unlock_recipe_id"].strip() or None,
                capacity_status=row["capacity_status"], geometry_status=row["geometry_status"],
                ports_status=row["ports_status"], source=row["source"])
            if mt.machines_per_module < 1:
                raise ModuleError(f"{mt.module_type_id}: machines_per_module must be >= 1")
            if mt.building_id in out:
                raise ModuleError(f"{path}: two module types for {mt.building_id}")
            out[mt.building_id] = mt
    return out


def module_type_for(library: dict[str, ModuleType], building_id: str) -> ModuleType:
    try:
        return library[building_id]
    except KeyError:
        raise ModuleError(f"no construction module for {building_id}: the library "
                          "(construction_modules.csv) must declare one; nothing invents a "
                          "footprint") from None


@dataclass(frozen=True)
class Allocation:
    """A share of one process placed in one complex. Whole machines at one clock."""
    process_id: str
    building_id: str
    machine_equivalents: float
    machines: int
    clock: float


def allocation(process_id: str, building_id: str, equivalents: float) -> Allocation:
    """Whole machines for a share of a process: ceil(equivalents) at one clock,
    the realization layer's rule (`realization.buses._machines`, MATCHED)."""
    if equivalents <= 1e-9:
        raise ModuleError(f"{process_id}: an allocation needs a positive share")
    machines = max(1, math.ceil(equivalents - 1e-6))
    return Allocation(process_id, building_id, equivalents, machines, equivalents / machines)


@dataclass(frozen=True)
class ModuleStack:
    """The modules one allocation fills: `modules` floors of `module_type`,
    the last one possibly partial."""
    process_id: str
    module_type_id: str
    modules: int
    machines: int
    capacity: int

    @property
    def utilisation(self) -> float:
        return self.machines / (self.modules * self.capacity)


def stacks(allocs: tuple[Allocation, ...], library: dict[str, ModuleType]) -> tuple[ModuleStack, ...]:
    """Modules per allocation. Recipes are not mixed inside a module: a
    mixed-recipe COMPLEX is several stacks sharing a base (A21.4)."""
    out = []
    for a in allocs:
        mt = module_type_for(library, a.building_id)
        out.append(ModuleStack(a.process_id, mt.module_type_id,
                               math.ceil(a.machines / mt.machines_per_module), a.machines,
                               mt.machines_per_module))
    return tuple(out)


@dataclass(frozen=True)
class Arrangement:
    """One way to stand a complex's modules on the ground.

    `columns_east` x `columns_north` module columns; `heights` floors per
    column (unequal allowed, tallest first); footprint in foundations before
    rotation. A direct (non-stackable) complex has one floor."""
    columns_east: int
    columns_north: int
    heights: tuple[int, ...]
    footprint_east_F: int
    footprint_north_F: int
    direct: bool

    @property
    def floors(self) -> int:
        return max(self.heights)

    @property
    def modules(self) -> int:
        return sum(self.heights)

    @property
    def foundations(self) -> int:
        return self.footprint_east_F * self.footprint_north_F

    @property
    def label(self) -> str:
        kind = "direct" if self.direct else f"{self.columns_east}x{self.columns_north} cols"
        return f"{self.footprint_east_F}x{self.footprint_north_F}F {kind} {self.floors} floors"


def arrangements(stk: tuple[ModuleStack, ...], library: dict[str, ModuleType], *,
                 base_shapes: tuple[tuple[int, int], ...], max_floors: int) -> tuple[Arrangement, ...]:
    """Every arrangement of a complex's modules within the declared bounds.

    `base_shapes` lists (columns_east, columns_north) bases the policy allows,
    e.g. ((1,1),(1,2),(1,3),(2,2)). A base with more columns than modules is
    skipped (an empty column is not a column). Direct placements (manufacturer
    beside the modules) are laid in one row and cannot share a complex with
    stacked modules: that mix has no defined footprint yet, so it is refused.
    """
    types = {library_type(library, s.module_type_id) for s in stk}
    if not types:
        raise ModuleError("a complex with no modules")
    stackable = {t.stackable for t in types}
    if len(stackable) > 1:
        raise ModuleError("a complex mixes stacked modules and direct placements; place the "
                          "direct building as its own complex")
    if stackable == {False}:
        if len(types) > 1:
            raise ModuleError("a direct complex holds one building type")
        t = next(iter(types))
        n = sum(s.modules for s in stk)
        return (Arrangement(n, 1, (1,) * n, t.footprint_east_F * n, t.footprint_north_F, True),)
    feet = {(t.footprint_east_F, t.footprint_north_F) for t in types}
    if len(feet) > 1:
        raise ModuleError(f"stacked module types with different footprints {sorted(feet)} "
                          "cannot share a column grid")
    fe, fn = next(iter(feet))
    total = sum(s.modules for s in stk)
    out = []
    for ce, cn in base_shapes:
        k = ce * cn
        if k < 1 or k > total:
            continue
        floors = math.ceil(total / k)
        if floors > max_floors:
            continue
        heights = tuple(sorted((total // k + (i < total % k) for i in range(k)), reverse=True))
        out.append(Arrangement(ce, cn, heights, ce * fe, cn * fn, False))
    return tuple(out)


def library_type(library: dict[str, ModuleType], module_type_id: str) -> ModuleType:
    for t in library.values():
        if t.module_type_id == module_type_id:
            return t
    raise ModuleError(f"unknown module type {module_type_id!r}")
