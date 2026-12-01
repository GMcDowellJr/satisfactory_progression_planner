"""build_surface_tool.module_footprints: module-scale footprints (reframe A21.4).

Synthetic rasters, checked by hand and against a brute-force reference: the
tile model, exclusions, rotations, exact extent, the platform rule, and the
refusals (misaligned region, rotated grid). The repository-terrain check that
reproduces the prototype's 16 candidate counts is in
test_physical_factory_dune.py.
"""
from __future__ import annotations

import numpy as np
import pytest

from build_surface_tool import module_footprints as mf
from physical_fixtures import SIZE_M, raster, tiles

RULE = mf.PlatformRule(0.5, 1.0)
NONE_BLOCKED = np.zeros((SIZE_M // 8, SIZE_M // 8), dtype=bool)


def test_a_flat_plane_admits_every_placement_with_zero_relief():
    t = tiles()
    c = mf.footprint_candidates(t, 4, 4, max_relief_m=0.0, blocked=NONE_BLOCKED, rule=RULE)
    assert len(c) == (32 - 4 + 1) ** 2
    assert np.all(c[:, 5] == 0.0)
    assert np.all(c[:, 4] == 31.0)              # ceil(30 + 0.5)
    assert np.all(np.isclose(c[:, 6], 1.0)) and np.all(np.isclose(c[:, 8], 1.0))


def test_rotation_doubles_a_rectangle_and_not_a_square():
    t = tiles()
    r = mf.footprint_candidates(t, 4, 8, max_relief_m=0.0, blocked=NONE_BLOCKED, rule=RULE)
    shapes = {(int(a), int(b)) for a, b in r[:, 2:4]}
    assert shapes == {(4, 8), (8, 4)}
    assert len(r) == 2 * (32 - 4 + 1) * (32 - 8 + 1)
    one = mf.footprint_candidates(t, 4, 8, max_relief_m=0.0, blocked=NONE_BLOCKED, rule=RULE,
                                  both_orientations=False)
    assert {(int(a), int(b)) for a, b in one[:, 2:4]} == {(4, 8)}


def test_a_step_is_seen_exactly_by_the_footprints_that_straddle_it():
    h = np.full((SIZE_M + 1, SIZE_M + 1), 30.0)
    h[:, 129:] = 35.0                            # east of x=128 m is 5 m higher (columns are east)
    t = tiles(raster(h))
    c = mf.footprint_candidates(t, 2, 2, max_relief_m=100.0, blocked=NONE_BLOCKED, rule=RULE)
    for x, y, w, h_, top, relief, *_ in c:
        east0, east1 = x * 8, (x + w) * 8
        expect = 5.0 if east0 < 129 <= east1 else 0.0   # the edge vertex at 128 is still low
        assert relief == pytest.approx(expect)
    strict = mf.footprint_candidates(t, 2, 2, max_relief_m=4.0, blocked=NONE_BLOCKED, rule=RULE)
    assert len(strict) < len(c)


def test_brute_force_agrees_on_a_random_raster():
    rng = np.random.default_rng(5)
    h = np.round(30 + rng.normal(0, 2, (SIZE_M + 1, SIZE_M + 1)).cumsum(0) * .05, 1)
    t = tiles(raster(h))
    blocked = rng.random((32, 32)) < .05
    c = mf.footprint_candidates(t, 3, 5, max_relief_m=3.0, blocked=blocked, rule=RULE)
    got = {tuple(int(v) for v in r[:4]) for r in c}
    want = set()
    for w, hh in ((3, 5), (5, 3)):
        for y in range(32 - hh + 1):
            for x in range(32 - w + 1):
                lo = t.tile_min_m[y:y + hh, x:x + w].min()
                hi = t.tile_max_m[y:y + hh, x:x + w].max()
                if hi - lo <= 3.0 + 1e-5 and not blocked[y:y + hh, x:x + w].any():
                    want.add((x, y, w, hh))
    assert got == want


def test_tile_statistics_use_the_shared_edge_vertices():
    h = np.full((SIZE_M + 1, SIZE_M + 1), 30.0)
    h[SIZE_M - 8, 8] = 31.0                     # north = 8 m, east = 8 m: a corner of four tiles
    t = tiles(raster(h))
    hit = np.argwhere(t.tile_max_m == 31.0)
    assert {tuple(p) for p in hit} == {(0, 0), (0, 1), (1, 0), (1, 1)}


def test_water_provenance_nodata_and_socket_buffers_block_tiles():
    n = SIZE_M + 1
    water = np.zeros((n, n), np.uint8); water[:, 20] = 1           # east 20 m: tile column 2
    prov = np.ones((n, n), np.uint8); prov[n - 1 - 100, 100] = 4   # cliff at (100, 100)
    h = np.full((n, n), 30.0); h[n - 1 - 200, 50] = np.nan          # no data at (50, 200)
    t = tiles(raster(h, provenance=prov, water=water))
    disks = mf.exclusion_disks(t, [(220.0, 220.0)], 16.0)
    b = mf.blocked_tiles(t, allowed_provenance=(1,), exclude_water=True, extra_vertex_mask=disks)
    assert b[:, 2].all() and not b[:, 4].any()
    assert b[12, 12] and b[25, 6]
    assert b[27, 27] and b[26, 26] and not b[25, 25] and not b[20, 20]   # (25,25) corner is 17 m away
    # logistics passability ignores water and provenance, keeps no-data and buffers
    p = mf.passable_tiles(t, disks)
    assert p[0, 2] and not p[25, 6] and not p[27, 27]
    s = mf.soft_fraction(t)
    assert s[0, 2] > 0 and s[0, 5] == 0


def test_min_terrain_and_relief_limits_filter():
    t = tiles()
    assert len(mf.footprint_candidates(t, 4, 4, max_relief_m=8, blocked=NONE_BLOCKED, rule=RULE,
                                       min_terrain_m=31.0)) == 0


def test_a_region_off_the_grid_is_refused():
    with pytest.raises(mf.ModuleFootprintError, match="not on the foundation grid"):
        mf.region_tiles(raster(), mf.FoundationGrid(4.0, 0.0, 8.0, 0.0), mf.Region(0, 64, 0, 64))


def test_a_declared_origin_shifts_the_grid():
    t = mf.region_tiles(raster(), mf.FoundationGrid(4.0, 4.0, 8.0, 0.0), mf.Region(4, 68, 4, 68))
    assert (t.nx, t.ny, t.east0_m, t.north0_m) == (8, 8, 4.0, 4.0)


def test_a_rotated_grid_is_refused_until_a_rotated_sampler_exists():
    with pytest.raises(mf.ModuleFootprintError, match="not a multiple of 90"):
        mf.FoundationGrid(0, 0, 8.0, 15.0)
    mf.FoundationGrid(0, 0, 8.0, 270.0)


def test_morphology_labels_a_flat_plane_flat():
    m = mf.morphology(tiles(), smooth_m=12, surround_m=48, flat_grade=.08, tpi_m=1.5, curvature=.002)
    assert (m["class"] == 2).all()
