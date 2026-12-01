"""Dune Desert regression on the repository's build-502094 terrain (reframe A21.6).

The 2026-11-30 prototype, re-run from repository data, is reproduced to
machine precision (research/physical_factory_engineering/README.md). These
tests pin the engine to the same numbers on the prototype's own inputs
(tests/fixtures/physical/dune_prototype_*.json, written by
research/physical_factory_engineering/make_dune_fixture.py):

- module_footprints gives the prototype's 16 rectangle-candidate counts;
- the corridor router, given the prototype incumbent's layout and reserved
  tiles, gives its network: 181,427.185 item-m/min internal, 28,894.548
  ingress, 1,672 m, 688 m primary, 216 m wide, 5 lanes, 234 tiles, 0 unserved;
- joint refinement from that incumbent never ends worse than it started.

The fixture is a DECLARED engineering input: the inherited schedule and
peak-envelope flows, not an LP plan. These are engine regressions, not
production claims.
"""
from __future__ import annotations

import csv
import dataclasses
import json

import pytest

from build_surface_tool import module_footprints as mf
from physical_factory_tool import parse_inputs
from physical_factory_tool import plan as engine
from physical_factory_tool.world import load_context
from physical_fixtures import REPO

FIX = REPO / "tests" / "fixtures" / "physical"
SUMMARY = REPO / "research" / "physical_factory_engineering" / "handoff" / "prototype" / "dune_corridor_summary.csv"


@pytest.fixture(scope="module")
def dune():
    inp = parse_inputs(json.loads((FIX / "dune_prototype_inputs.json").read_text(encoding="utf-8")))
    ctx = load_context(REPO, inp)
    layout = {k: tuple(v) for k, v in json.loads((FIX / "dune_prototype_layout.json").read_text(encoding="utf-8")).items()}
    return inp, ctx, layout


def test_the_prototype_candidate_counts_reproduce(dune):
    _, ctx, _ = dune
    t = ctx.tiles
    disks = mf.exclusion_disks(t, list(ctx.exclusion_points), 16.0)
    bad = mf.blocked_tiles(t, allowed_provenance=(1,), exclude_water=True, extra_vertex_mask=disks)
    rule = mf.PlatformRule(.5, 1.0)
    with open(SUMMARY, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 16
    for r in rows:
        w, tol = int(r["width_foundations"]), int(r["relief_m"])
        n = sum(len(mf.footprint_candidates(t, w, length, max_relief_m=tol, blocked=bad, rule=rule)) * (2 if w == length else 1)
                for length in range(4, 25))
        assert n == int(r["rectangle_candidates"]), (w, tol)


@pytest.fixture(scope="module")
def incumbent(dune):
    inp, ctx, layout = dune
    return engine.run(inp, ctx, layout=layout, refine_rounds=0)


def test_the_prototype_incumbent_network_reproduces_exactly(incumbent):
    m = incumbent.result.incumbent.metrics
    assert m["unserved"] == 0
    assert m["transport_item_m"] == pytest.approx(181427.18500280907, rel=1e-12)
    assert m["ingress_item_m"] == pytest.approx(28894.548, rel=1e-12)
    assert (m["corridor_length_m"], m["primary_length_m"], m["wide_length_m"]) == (1672, 688, 216)
    assert (m["max_lanes"], m["corridor_tiles"], m["production_foundations"]) == (5, 234, 430)
    assert m["max_relief_m"] == pytest.approx(7.6)
    assert m["complexes"] == 20


def test_the_export_is_the_selected_candidate(incumbent):
    rec = engine.record(incumbent)
    inc = rec["incumbent"]
    assert {r["candidate_id"] for r in inc["complexes"] + inc["corridors"] + inc["connections"]} == {"start"}
    assert sum(c["machines"] for c in inc["complexes"]) == 271
    assert 8 * len(inc["corridors"]) == inc["metrics"]["corridor_length_m"] == 1672


def test_refinement_from_the_incumbent_never_ends_worse(dune, incumbent):
    inp, ctx, layout = dune
    quick = dataclasses.replace(ctx, policy=dataclasses.replace(ctx.policy, moves_per_complex=1))
    p = engine.run(inp, quick, layout=layout, refine_rounds=1)
    assert p.result.incumbent.feasible
    assert p.result.incumbent.objective <= incumbent.result.incumbent.objective
