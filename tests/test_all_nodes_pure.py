"""The game's all-Pure node setting as a scenario key (site-planner reframe A22).

Greg, 2026-12-01: "The all pure nodes is part of the advanced settings like the
RPE multipliers." Greg, 2026-12-03: option A, a scenario key with new record
versions (factory-inputs/2, run-inputs/2, portfolio-inputs/3); whether it
covers wells and geysers is not known yet.

So:
- Scenario owns the rule (`node_purity`); world data is never edited;
- a resource node reads Pure under the setting, wherever it is extracted;
- a resource-well satellite a site would extract is REFUSED under the
  setting (undecided, not guessed); cores and geysers are never extracted
  by the planner, so a site holding one is unaffected;
- the older record versions are refused by name, never read as "off".
"""
from __future__ import annotations

import copy
import dataclasses
import importlib.util
import pathlib
import sys

import pytest

from production_adapter.scenario import NodePurityUndecided, Scenario

REPO = pathlib.Path(__file__).resolve().parents[1]


def _module(name):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


F = _module("factory_run")
P = _module("portfolio_run")
R = _module("run_plan")
SC = _module("site_card")
import test_factory_run as TF  # noqa: E402  (the shared Rocky district A declaration)
import test_portfolio_inputs as TP  # noqa: E402


# --- the rule, in Scenario ---------------------------------------------------------

def test_off_leaves_every_purity_as_assigned():
    s = Scenario()
    assert s.node_purity("n", "resource_node", "impure") == "impure"
    assert s.node_purity("w", "fracking_satellite", "normal") == "normal"


def test_on_makes_a_resource_node_pure():
    assert Scenario(all_nodes_pure=True).node_purity("n", "resource_node", "impure") == "pure"


def test_on_refuses_a_well_satellite_rather_than_guess():
    with pytest.raises(NodePurityUndecided, match="w1: a fracking_satellite under all_nodes_pure"):
        Scenario(all_nodes_pure=True).node_purity("w1", "fracking_satellite", "normal")


def test_the_setting_is_true_or_false_not_truthy():
    with pytest.raises(TypeError, match="true or false"):
        Scenario(all_nodes_pure=1)


def test_the_setting_touches_no_recipe():
    s = Scenario(all_nodes_pure=True)
    assert s.is_canonical                         # recipes, power, PA untouched
    assert s.canonical().all_nodes_pure is False  # canonical_mw is about machines at 1x


# --- applied where purity becomes a rate (site_card.under_scenario) ----------------

def _sockets():
    return SC.load_sockets(REPO, "default_502094")


def test_only_the_sites_extracted_sockets_change():
    socks = _sockets()
    site = TF.ROCKY_A[:2]
    out = SC.under_scenario(socks, Scenario(all_nodes_pure=True), site)
    by = {s.socket_id: s for s in out}
    assert {by[i].purity for i in site} == {"pure"}
    untouched = [s for s in socks if s.socket_id not in site]
    assert all(by[s.socket_id] == s for s in untouched)       # world rows never edited
    assert SC.under_scenario(socks, Scenario(), site) is socks


def test_a_core_or_geyser_in_a_site_is_unaffected():
    socks = _sockets()
    extra = [s.socket_id for s in socks if s.source_kind in ("fracking_core", "geothermal_geyser")][:2]
    out = SC.under_scenario(socks, Scenario(all_nodes_pure=True), list(TF.ROCKY_A[:1]) + extra)
    by = {s.socket_id: s for s in out}
    orig = {s.socket_id: s for s in socks}
    assert all(by[i] == orig[i] for i in extra)


# --- factory-inputs/2 --------------------------------------------------------------

def _factory(pure: bool, **kw):
    doc = TF._doc(**kw)
    doc["scenario"]["all_nodes_pure"] = pure
    return doc


def test_all_pure_raises_a_normal_sites_supply():
    base = F.run_inputs(_factory(False))
    pure = F.run_inputs(_factory(True))
    assert pure.scale > base.scale
    drawn = {p.socket_id: p.mark.draw_per_min for p in pure.sockets}
    assert max(drawn.values()) > max(p.mark.draw_per_min for p in base.sockets)


def test_the_record_echoes_the_setting():
    rec = F.record(F.run_inputs(_factory(True)))
    assert rec["inputs"]["scenario"]["all_nodes_pure"] is True


def test_a_well_satellite_is_refused_under_the_setting():
    doc = _factory(True, tier=9, sockets=("BP_FrackingSatellite45",), mix=("Desc_Plastic_C",))
    with pytest.raises(NodePurityUndecided, match="BP_FrackingSatellite45"):
        F.run_inputs(doc)
    F.run_inputs(_factory(False, tier=9, sockets=("BP_FrackingSatellite45",), mix=("Desc_Plastic_C",)))


def test_a_factory_inputs_1_document_is_refused_by_name():
    doc = _factory(False)
    doc["schema"] = "factory-inputs/1"
    del doc["scenario"]["all_nodes_pure"]
    with pytest.raises(F.FactoryRunError, match="no scenario.all_nodes_pure \\(reframe A22\\)"):
        F.run_inputs(doc)


def test_the_key_is_required():
    doc = _factory(False)
    del doc["scenario"]["all_nodes_pure"]
    with pytest.raises(F.FactoryRunError, match="missing \\['all_nodes_pure'\\]"):
        F.run_inputs(doc)


# --- portfolio-inputs/3 -------------------------------------------------------------

def test_the_portfolio_applies_the_setting_to_its_sites():
    doc = TP._rocky(60.0)
    base, _ = P.run_inputs(doc)
    pure_doc = copy.deepcopy(doc)
    pure_doc["scenario"]["all_nodes_pure"] = True
    pure, scenario = P.run_inputs(pure_doc)
    from production_adapter import load
    rb = P.record(base, load(REPO, Scenario()))
    rp = P.record(pure, load(REPO, scenario))
    assert rp["scenario"]["all_nodes_pure"] is True and rb["scenario"]["all_nodes_pure"] is False
    cap = lambda rec: {c["item_id"]: c["cap_per_min"] for c in rec["sites"][0]["caps"]}
    # six Normal iron nodes on Mk.1 miners: 6 x 60 by the world, 6 x 120 Pure
    assert cap(rb)["Desc_OreIron_C"] == pytest.approx(360.0)
    assert cap(rp)["Desc_OreIron_C"] == pytest.approx(720.0)


# --- run-inputs/2 and the hand-off ---------------------------------------------------

import test_run_inputs as TR  # noqa: E402


def test_a_run_inputs_1_document_is_refused_by_name():
    doc = TR._run()
    doc["schema"] = "run-inputs/1"
    del doc["scenario"]["all_nodes_pure"]
    with pytest.raises(R.RunPlanError, match="no scenario.all_nodes_pure \\(reframe A22\\)"):
        R.run_inputs(doc)


def test_the_hand_off_carries_the_setting_to_the_factory():
    run = TR._run()
    run["scenario"]["all_nodes_pure"] = True
    doc = R.handoff(run, TR._decl())
    assert doc["schema"] == F.INPUTS_SCHEMA == R.FACTORY_INPUTS_SCHEMA
    assert doc["scenario"]["all_nodes_pure"] is True
    assert dataclasses.asdict(R.run_inputs(run).scenario)["all_nodes_pure"] is True
