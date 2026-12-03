"""Module-scale footprints on a declared foundation grid (site-planner reframe A21).

The v9 analysis (`plane_fit`) answers an INDUSTRIAL question: where does a flat
pad of 8-32+ foundations fit, keeping the largest qualifying footprint per
centre. A production module is smaller (a Mk.1 blueprint module is 4x4 F) and
packs differently: a 4x4 or 4x8 site next to a larger one is often the more
useful place, so nothing here keeps "the largest qualifying footprint". Every
qualifying placement of every requested footprint is returned, and the caller
decides (A21.3: the largest footprint is not necessarily the most useful).

This module is the third surface family A21.2 names, beside industrial pads and
logistics corridors, and extends the build-surface engine rather than competing
with it: it reads terrain through `io.load_world_raster` (the one raster
reader) and keeps the provenance meanings `plane_fit` uses (1 landscape,
3 fill, 4/5 cliff geometry, 0 no data).

Geometry, carried from the 2026-11-30 prototype because the repository's
terrain reproduces its outputs byte for byte (research/physical_factory_engineering):

- A tile is one foundation on a grid with a DECLARED origin. Its terrain is
  the (f+1) x (f+1) raster vertices on and inside its edges, where f is
  foundation size / raster spacing (9 x 9 for 8 m on the 1 m raster). The
  raster is vertex-aligned (meta.json), so a tile's edge vertices are shared
  with its neighbours.
- Arrays are indexed [north, east], row 0 at the region's SOUTH edge: north
  increases with the row, unlike the raster (row 0 = northern edge).
- A footprint's relief is max(tile max) - min(tile min) over its tiles. Its
  platform top is a declared rule (prototype: ceil(max + 0.5 m) to 1 m).
  Support is platform top minus terrain: mean over the footprint's tile means,
  max at its lowest point, and (new here, after plane_fit's perimeter
  clearance) the mean over its border tiles.

What this does NOT do: decide which footprint is used (placement does that),
treat a 2.5D heightfield as collision-free, or rotate a grid off the world
axes. Grid orientations of 0/90/180/270 degrees produce the same tile lattice
and are accepted; anything else is refused by name until a rotated sampler
exists.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy import ndimage

from .io import WorldRaster

NODATA_CODE = 0
LANDSCAPE_CODE = 1

#: Candidate array columns, in tile units on the region grid. `x`/`y` are the
#: south-west tile of the footprint; `w` east span, `h` north span.
CANDIDATE_COLUMNS = ("x", "y", "w", "h", "platform_top_m", "relief_m",
                     "mean_support_m", "max_support_m", "edge_support_m")


class ModuleFootprintError(ValueError):
    """A grid, region or policy the analysis cannot honour; refused by name."""


@dataclass(frozen=True)
class FoundationGrid:
    """A world-aligned foundation grid. Nothing defaults the origin: the
    in-game grid origin of a factory is the player's (A21.3)."""
    origin_east_m: float
    origin_north_m: float
    foundation_m: float
    orientation_deg: float

    def __post_init__(self) -> None:
        if self.foundation_m <= 0:
            raise ModuleFootprintError("foundation_m must be positive")
        if float(self.orientation_deg) % 90.0:
            raise ModuleFootprintError(
                f"grid orientation {self.orientation_deg} deg is not a multiple of 90: "
                "a rotated foundation grid needs a rotated terrain sampler, which does not "
                "exist yet (A21.6)")


@dataclass(frozen=True)
class Region:
    """A region of interest in world metres (east right, north up)."""
    east_min_m: float
    east_max_m: float
    north_min_m: float
    north_max_m: float


@dataclass(frozen=True)
class TileTerrain:
    """Per-foundation terrain statistics over a region. All arrays [north, east]."""
    grid: FoundationGrid
    east0_m: float                 # south-west corner of tile (0, 0)
    north0_m: float
    nx: int
    ny: int
    spacing_m: float
    vertex_z_m: np.ndarray         # (ny*f+1, nx*f+1), NaN where no data
    vertex_provenance: np.ndarray  # uint8, same shape
    vertex_water: np.ndarray       # uint8 water quality, same shape
    tile_min_m: np.ndarray         # (ny, nx)
    tile_max_m: np.ndarray
    tile_mean_m: np.ndarray

    @property
    def per_tile(self) -> int:
        return int(round(self.grid.foundation_m / self.spacing_m))

    def tile_center(self, x: float, y: float) -> tuple[float, float]:
        f = self.grid.foundation_m
        return self.east0_m + (x + 0.5) * f, self.north0_m + (y + 0.5) * f

    def vertex_coords(self) -> tuple[np.ndarray, np.ndarray]:
        """(east, north) metre grids for `vertex_z_m`."""
        ny, nx = self.vertex_z_m.shape
        north = self.north0_m + np.arange(ny) * self.spacing_m
        east = self.east0_m + np.arange(nx) * self.spacing_m
        return np.meshgrid(east, north)


def _tile_windows(arr: np.ndarray, f: int) -> np.ndarray:
    return sliding_window_view(arr, (f + 1, f + 1))[::f, ::f]


def region_tiles(raster: WorldRaster, grid: FoundationGrid, region: Region) -> TileTerrain:
    """Crop the raster to `region` on `grid`, refusing a misaligned region.

    The region's edges must lie on the grid (a whole number of foundations
    from the declared origin) and on raster vertices, so every tile edge is a
    raster vertex row/column and no sample is interpolated.
    """
    f_m = grid.foundation_m
    spacing = float(raster.source_spacing_m)
    per = f_m / spacing
    if not math.isclose(per, round(per)) or round(per) < 1:
        raise ModuleFootprintError(f"foundation {f_m} m is not a whole number of {spacing} m raster steps")
    per = int(round(per))
    for name, v, o in (("east_min_m", region.east_min_m, grid.origin_east_m),
                       ("east_max_m", region.east_max_m, grid.origin_east_m),
                       ("north_min_m", region.north_min_m, grid.origin_north_m),
                       ("north_max_m", region.north_max_m, grid.origin_north_m)):
        k = (v - o) / f_m
        if not math.isclose(k, round(k), abs_tol=1e-9):
            raise ModuleFootprintError(f"region {name}={v} is not on the foundation grid "
                                       f"(origin {o}, {f_m} m)")
    nx = int(round((region.east_max_m - region.east_min_m) / f_m))
    ny = int(round((region.north_max_m - region.north_min_m) / f_m))
    if nx < 1 or ny < 1:
        raise ModuleFootprintError("region is smaller than one foundation")
    c0 = (region.east_min_m - raster.east0_m) / spacing
    r_top = (raster.north0_m - region.north_max_m) / spacing
    if not (math.isclose(c0, round(c0)) and math.isclose(r_top, round(r_top))):
        raise ModuleFootprintError("region edges do not fall on raster vertices")
    c0, r_top = int(round(c0)), int(round(r_top))
    rows, cols = ny * per + 1, nx * per + 1
    h, w = raster.height_m.shape
    if c0 < 0 or r_top < 0 or c0 + cols > w or r_top + rows > h:
        raise ModuleFootprintError("region extends beyond the world raster")
    sl = (slice(r_top, r_top + rows), slice(c0, c0 + cols))
    z = np.asarray(raster.height_m[sl], dtype=float)[::-1].copy()
    if str(raster.meta.get("units", "")).startswith("decimetres"):
        # io.py keeps metres as float32; the source is whole decimetres, so the
        # exact float64 value is recovered by rounding (7.6 m relief, not 7.599998).
        z = np.round(z * 10.0) / 10.0
    prov = np.asarray(raster.provenance[sl])[::-1].copy()
    water = np.asarray(raster.water_q[sl])[::-1].copy()
    win = _tile_windows(z, per)
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        lo = np.nanmin(win, axis=(-1, -2))
        hi = np.nanmax(win, axis=(-1, -2))
        mean = np.nanmean(win, axis=(-1, -2))
    return TileTerrain(grid=grid, east0_m=region.east_min_m, north0_m=region.north_min_m,
                       nx=nx, ny=ny, spacing_m=spacing, vertex_z_m=z, vertex_provenance=prov,
                       vertex_water=water, tile_min_m=lo, tile_max_m=hi, tile_mean_m=mean)


def exclusion_disks(tiles: TileTerrain, points: list[tuple[float, float]], radius_m: float) -> np.ndarray:
    """Vertex mask: within `radius_m` of any point (inclusive), e.g. resource
    sockets kept clear for their extractors."""
    east, north = tiles.vertex_coords()
    mask = np.zeros(east.shape, dtype=bool)
    r2 = float(radius_m) ** 2
    for pe, pn in points:
        mask |= (east - pe) ** 2 + (north - pn) ** 2 <= r2
    return mask


def blocked_tiles(tiles: TileTerrain, *, allowed_provenance: tuple[int, ...], exclude_water: bool,
                  extra_vertex_mask: np.ndarray | None = None) -> np.ndarray:
    """Tiles any of whose vertices is no-data, wet (when excluded), of a
    provenance not allowed, or in `extra_vertex_mask`. The strict production
    policy of the prototype is allowed_provenance=(1,), exclude_water=True."""
    bad = ~np.isfinite(tiles.vertex_z_m)
    bad |= ~np.isin(tiles.vertex_provenance, np.asarray(allowed_provenance, dtype=np.uint8))
    if exclude_water:
        bad |= tiles.vertex_water > 0
    if extra_vertex_mask is not None:
        bad |= extra_vertex_mask
    return _tile_windows(bad, tiles.per_tile).any(axis=(-1, -2))


def passable_tiles(tiles: TileTerrain, extra_vertex_mask: np.ndarray | None = None) -> np.ndarray:
    """Logistics passability: every vertex has data and is outside the
    exclusion mask. Water and non-landscape provenance are NOT blocking here
    (`soft_fraction` prices them): a narrow lane may cross terrain a
    production platform may not (A21.2)."""
    ok = np.isfinite(tiles.vertex_z_m)
    if extra_vertex_mask is not None:
        ok &= ~extra_vertex_mask
    return _tile_windows(ok, tiles.per_tile).all(axis=(-1, -2))


def soft_fraction(tiles: TileTerrain, landscape_codes: tuple[int, ...] = (LANDSCAPE_CODE,)) -> np.ndarray:
    """Per tile, the fraction of vertices that are wet or not native landscape."""
    soft = (~np.isin(tiles.vertex_provenance, np.asarray(landscape_codes, dtype=np.uint8))) | (tiles.vertex_water > 0)
    return _tile_windows(soft.astype(float), tiles.per_tile).mean(axis=(-1, -2))


@dataclass(frozen=True)
class PlatformRule:
    """How a level platform's top is set above the terrain it covers:
    ceil((max terrain + clearance) / step) * step. Prototype: 0.5 m, 1 m."""
    clearance_m: float
    round_up_to_m: float

    def top(self, terrain_max: np.ndarray) -> np.ndarray:
        step = self.round_up_to_m
        return np.ceil((terrain_max + self.clearance_m) / step) * step


def footprint_candidates(tiles: TileTerrain, east_F: int, north_F: int, *, max_relief_m: float,
                         blocked: np.ndarray, rule: PlatformRule,
                         min_terrain_m: float | None = None,
                         both_orientations: bool = True) -> np.ndarray:
    """Every placement of an east_F x north_F footprint (and its 90-degree
    rotation) whose relief is within `max_relief_m` and touches no blocked
    tile. Columns: CANDIDATE_COLUMNS. Nothing is ranked or thinned.

    The ordering is the prototype's (`dune_assign.candidates`): the shape as
    given first, then its rotation, each row-major from the south-west, so a
    seeded search over these rows behaves identically.
    """
    if east_F < 1 or north_F < 1:
        raise ModuleFootprintError("footprint spans must be at least one foundation")
    shapes = [(int(east_F), int(north_F))]
    if both_orientations and east_F != north_F:
        shapes.append((int(north_F), int(east_F)))
    if both_orientations:
        # The prototype iterated set([(w,l),(l,w)]); its order is CPython's set
        # order for 2-tuples of small ints, which is deterministic. Mirror it.
        shapes = list(dict.fromkeys(set(shapes)))
    rows = []
    lo, hi, mean = tiles.tile_min_m, tiles.tile_max_m, tiles.tile_mean_m
    for rw, rh in shapes:
        if rh > tiles.ny or rw > tiles.nx:
            continue
        a = sliding_window_view(lo, (rh, rw)).min(axis=(-1, -2))
        b = sliding_window_view(hi, (rh, rw)).max(axis=(-1, -2))
        m = sliding_window_view(mean, (rh, rw)).mean(axis=(-1, -2))
        bad = sliding_window_view(blocked, (rh, rw)).any(axis=(-1, -2))
        ok = (b - a <= max_relief_m + 1e-5) & ~bad
        if min_terrain_m is not None:
            ok &= a >= min_terrain_m
        y, x = np.where(ok)
        if not len(x):
            continue
        top = rule.top(b[y, x])
        if rh > 2 and rw > 2:
            border = np.ones((rh, rw)); border[1:-1, 1:-1] = 0
        else:
            border = np.ones((rh, rw))
        # Border-tile mean, from window sums: total minus interior.
        tot = sliding_window_view(mean, (rh, rw)).sum(axis=(-1, -2))[y, x]
        if rh > 2 and rw > 2:
            inner = sliding_window_view(mean, (rh - 2, rw - 2)).sum(axis=(-1, -2))[y + 1, x + 1]
        else:
            inner = np.zeros(len(x))
        edge_mean = (tot - inner) / border.sum()
        rows.append(np.column_stack([x, y, np.full(len(x), rw), np.full(len(x), rh), top,
                                     b[y, x] - a[y, x], top - m[y, x], top - a[y, x],
                                     top - edge_mean]))
    if not rows:
        return np.zeros((0, len(CANDIDATE_COLUMNS)))
    return np.concatenate(rows)


def morphology(tiles: TileTerrain, *, smooth_m: float, surround_m: float, flat_grade: float,
               tpi_m: float, curvature: float) -> dict[str, np.ndarray]:
    """Heuristic terrain morphology on the vertex grid (diagnostic, A21.4).

    Gaussian-smoothed elevation (sigma `smooth_m`), grade, topographic
    position (smoothed minus surroundings at `surround_m`) and principal
    curvatures. Class: 0 valley-like, 1 ridge-like, 2 flat/terrace-like,
    3 other, 4 no data. The prototype's labels, its thresholds declared. Not a
    feasibility input: nothing in placement reads it unless a policy says so.
    """
    z = tiles.vertex_z_m
    valid = np.isfinite(z)
    sp = tiles.spacing_m

    def smooth(sigma_m: float) -> np.ndarray:
        s = sigma_m / sp
        num = ndimage.gaussian_filter(np.nan_to_num(z), s)
        den = ndimage.gaussian_filter(valid.astype(float), s)
        return num / np.maximum(den, 1e-8)

    s = smooth(smooth_m)
    gy, gx = np.gradient(s, sp)
    grade = np.hypot(gx, gy)
    tpi = s - smooth(surround_m)
    gyy, gyx = np.gradient(gy, sp)
    gxy, gxx = np.gradient(gx, sp)
    disc = np.sqrt((gxx - gyy) ** 2 + 4 * ((gxy + gyx) / 2) ** 2)
    kmin = (gxx + gyy - disc) / 2
    kmax = (gxx + gyy + disc) / 2
    cls = np.full(z.shape, 3, np.uint8)
    cls[(tpi < -tpi_m) & (kmax > curvature)] = 0
    cls[(tpi > tpi_m) & (kmin < -curvature)] = 1
    cls[(grade <= flat_grade) & (np.abs(tpi) <= tpi_m)] = 2
    cls[~valid] = 4
    return {"grade": grade, "tpi_m": tpi, "class": cls}
