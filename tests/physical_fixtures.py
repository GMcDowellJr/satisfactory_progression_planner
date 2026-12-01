"""Synthetic worlds and documents for the physical-engine tests (reframe A21).

Not a test module (no test_ prefix). A synthetic raster keeps the engine's
geometric properties checkable by hand: a flat plane has zero relief, a step
has known relief, a wet column blocks exactly its tiles. The repository
terrain is exercised separately (test_physical_factory_dune.py).
"""
from __future__ import annotations

import copy
import json
import pathlib

import numpy as np

from build_surface_tool import module_footprints as mf
from build_surface_tool.io import WorldRaster
from physical_factory_tool.modules import load_library
from physical_factory_tool.plan import Context, parse_policy

REPO = pathlib.Path(__file__).resolve().parents[1]
POLICY = "planning_data/analysis/policies/physical_factory_v1.json"
LIBRARY = "planning_data/planning/model/construction/construction_modules.csv"
SIZE_M = 256          # 32 x 32 foundations


def raster(height: np.ndarray | None = None, *, provenance=None, water=None) -> WorldRaster:
    """A (SIZE_M+1)^2 1 m raster, east 0..SIZE_M, north 0..SIZE_M; row 0 north."""
    n = SIZE_M + 1
    h = np.full((n, n), 30.0, dtype=np.float32) if height is None else height.astype(np.float32)
    prov = np.ones((n, n), np.uint8) if provenance is None else provenance
    wq = np.zeros((n, n), np.uint8) if water is None else water
    meta = {"units": "decimetres above sea level, int16", "grid": {"x0_cm": 0.0, "y0_cm": -SIZE_M * 100.0}}
    return WorldRaster(build=0, height_m=h, water_m=np.full((n, n), np.nan, np.float32), provenance=prov,
                       water_q=wq, east0_m=0.0, north0_m=float(SIZE_M), source_spacing_m=1.0, meta=meta)


def tiles(r: WorldRaster | None = None) -> mf.TileTerrain:
    return mf.region_tiles(r or raster(), mf.FoundationGrid(0.0, 0.0, 8.0, 0.0),
                           mf.Region(0.0, float(SIZE_M), 0.0, float(SIZE_M)))


def policy_doc(**overrides) -> dict:
    doc = json.loads((REPO / POLICY).read_text(encoding="utf-8"))
    doc = copy.deepcopy(doc)
    for path, value in overrides.items():
        d = doc
        keys = path.split("__")
        for k in keys[:-1]:
            d = d[k]
        d[keys[-1]] = value
    return doc


def context(t: mf.TileTerrain | None = None, points=(), **policy_overrides) -> Context:
    return Context(tiles=t or tiles(), exclusion_points=tuple(points),
                   library=load_library(REPO / LIBRARY), policy=parse_policy(policy_doc(**policy_overrides)),
                   library_path=LIBRARY, policy_path=POLICY)


def proc(pid, building, machines, ins, outs, clock=1.0):
    return {"process_id": pid, "recipe_id": f"R_{pid}", "building_id": building, "machines": machines,
            "clock": clock, "machine_equivalents": machines * clock,
            "inputs": [{"item_id": i, "rate_per_min": r} for i, r in ins],
            "outputs": [{"item_id": i, "rate_per_min": r} for i, r in outs]}


def flow(fid, item, src, sink, rates, carrier="belt"):
    return {"flow_id": fid, "item_id": item, "carrier": carrier, "source": {"kind": src[0], "id": src[1]},
            "sink": {"kind": sink[0], "id": sink[1]}, "rate_per_min": rates}


def chain_doc(states=("steady",), ore_rates=None, seed=3) -> dict:
    """Ore -> ingot (smelters) -> plate (constructors) -> export. One state by
    default; rates per state may differ (a state may back the line up)."""
    ore_rates = ore_rates or {s: 240.0 for s in states}
    flows = [
        flow("f1", "ore", ("ingress", "node"), ("process", "smelt"), dict(ore_rates)),
        flow("f2", "ingot", ("process", "smelt"), ("process", "plate"), dict(ore_rates)),
        flow("f3", "plate", ("process", "plate"), ("export", "out"), {s: r * 2 / 3 for s, r in ore_rates.items()}),
    ]
    return {
        "schema": "physical-inputs/1",
        "source": {"kind": "declared", "label": "synthetic chain", "digest": None},
        "world": {"world_extract_id": "synthetic", "world_config_id": "synthetic"},
        "grid": {"origin_east_m": 0.0, "origin_north_m": 0.0, "foundation_m": 8.0, "orientation_deg": 0.0},
        "region": {"east_min_m": 0.0, "east_max_m": float(SIZE_M), "north_min_m": 0.0, "north_max_m": float(SIZE_M)},
        "operating_states": [{"state_id": s, "description": s} for s in states],
        "processes": [proc("smelt", "Build_SmelterMk1_C", 8, [("ore", 240.0)], [("ingot", 240.0)]),
                      proc("plate", "Build_ConstructorMk1_C", 8, [("ingot", 240.0)], [("plate", 160.0)])],
        "ingress": [{"ingress_id": "node", "socket_id": None, "item_id": "ore", "east_m": 40.0, "north_m": 40.0}],
        "flows": flows,
        "transport": {"carriers": {"belt": {"capacity_per_min": 270.0, "mark": "Mk.3"}}, "lanes_per_foundation": 3},
        "construction": {"module_library": LIBRARY},
        "grouping": None,
        "policy": POLICY,
        "locked": [],
        "reserved_tiles": [],
        "seed": seed,
    }
