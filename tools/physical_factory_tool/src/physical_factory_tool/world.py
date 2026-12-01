"""Load an engine Context from the repository's versioned world extraction.

Terrain comes through `build_surface_tool.io.load_world_raster`, the one
raster reader, named by the world manifest the inputs declare
(`planning_data/world/manifests/<world_extract_id>.json`), never from an
archive at run time (A21.4). Resource sockets come from the manifest's
canonical socket table: socket GEOMETRY is the same for every resource
configuration, so exclusion zones never depend on which resource a save
assigned (planning_data/ARCHITECTURE.md §2).

Every socket inside the region, widened by the exclusion radius plus one
foundation, is kept clear, whatever its kind: the prototype's rule. A
declared resource configuration changes ingress (which socket yields what),
not where the ground is reserved.
"""
from __future__ import annotations

import csv
import json
import pathlib

from build_surface_tool import module_footprints as mf
from build_surface_tool.io import load_world_raster

from .contracts import PhysicalInputs
from .modules import load_library
from .plan import Context, PhysicalPlanError, parse_policy


def manifest_path(repo: pathlib.Path, world_extract_id: str) -> pathlib.Path:
    p = repo / "planning_data" / "world" / "manifests" / f"{world_extract_id}.json"
    if not p.exists():
        raise PhysicalPlanError(f"no world manifest for {world_extract_id!r} at {p}")
    return p


def load_context(repo: str | pathlib.Path, inputs: PhysicalInputs, raster=None) -> Context:
    """`raster` may be passed to reuse an already-decoded WorldRaster."""
    repo = pathlib.Path(repo)
    mpath = manifest_path(repo, inputs.world_extract_id)
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    if raster is None:
        _, raster = load_world_raster(repo, mpath)
    g = inputs.grid
    grid = mf.FoundationGrid(float(g["origin_east_m"]), float(g["origin_north_m"]),
                             float(g["foundation_m"]), float(g["orientation_deg"]))
    r = inputs.region
    region = mf.Region(float(r["east_min_m"]), float(r["east_max_m"]),
                       float(r["north_min_m"]), float(r["north_max_m"]))
    tiles = mf.region_tiles(raster, grid, region)
    pol_path = repo / inputs.policy
    policy = parse_policy(json.loads(pol_path.read_text(encoding="utf-8")))
    margin = float(policy.surface["socket_exclusion_radius_m"]) + grid.foundation_m
    sock_path = repo / "planning_data" / manifest["layers"]["resource_nodes"]["canonical_sockets"]
    with open(sock_path, encoding="utf-8", newline="") as fh:
        pts = tuple((float(s["east_m"]), float(s["north_m"])) for s in csv.DictReader(fh)
                    if region.east_min_m - margin <= float(s["east_m"]) <= region.east_max_m + margin
                    and region.north_min_m - margin <= float(s["north_m"]) <= region.north_max_m + margin)
    lib_path = repo / inputs.module_library
    return Context(tiles=tiles, exclusion_points=pts, library=load_library(lib_path), policy=policy,
                   library_path=inputs.module_library, policy_path=inputs.policy)
