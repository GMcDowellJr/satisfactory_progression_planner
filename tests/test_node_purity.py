"""The game's node-purity setting as a scenario key (site-planner reframe A22).

Greg, 2026-12-01: node purity is one of the advanced settings, like the R/P/E
multipliers. Greg, 2026-12-03: option A, a scenario key with new record
versions (factory-inputs/2, run-inputs/2, portfolio-inputs/3); its values are
"all pure, mostly pure (all nodes increase by one level), default, average
(all normal), mostly impure (all decrease by one level), and all impure";
whether it covers wells and geysers is not known yet.

So:
- Scenario owns the rule (`socket_purity`); world data is never edited;
- a resource node's purity follows the setting wherever it is extracted;
- a resource-well satellite a site would extract is REFUSED under any setting
  but "default" (undecided, not guessed); cores and geysers are never
  extracted by the planner, so a site holding one is unaffected;
- the older record versions are refused by name, never read as "default".
"""
from __future__ import annotations

import copy
import dataclasses
import importlib.util
import pathlib
import sys

import pytest

from production_adapter.scenario import NODE_PURITY_SETTINGS, NodePurityUndecided, Scenario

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
import test_run_inputs as TR  # noqa: E402


# --- the rule, in Scenario ---------------------------------------------------------

#: Greg's wording, 2026-12-03, as configured purity -> yielded purity.
EXPECTED = {
    "all_pure":      {"impure": "pure",   "normal": "pure",   "pure": "pure"},
    "mostly_pure":   {"impure": "normal", "normal": "pure",   "pure": "pure"},
    "default":       {"impure": "impure", "normal": "normal", "pure": "pure"},
    "average":       {"impure": "normal", "normal": "normal", "pure": "normal"},
    "mostly_impure": {"impure": "impure", "normal": "impure", "pure": "normal"},
    "all_impure":    {"impure": "impure", "normal": "impure", "pure": "impure"},
}


def test_the_six_settings_are_greg_s_in_his_order():
    assert NODE_PURITY_SETTINGS == tuple(EXPECTED)


@pytest.mark.parametrize("setting", NODE_PURITY_SETTINGS)
def test_each_setting_maps_every_level(setting):
    s = Scenario(node_purity=setting)
    assert {p: s.socket_purity("n", "resource_node", p) for p in ("impure", "normal", "pure")} == EXPECTED[setting]


@pytest.mark.parametrize("setting", [x for x in NODE_PURITY_SETTINGS if x != "default"])
def test_a_well_satellite_is_refused_under_any_setting_but_default(setting):
    with pytest.raises(NodePurityUndecided, match=f"w1: a fracking_satellite under node_purity '{setting}'"):
        Scenario(node_purity=setting).socket_purity("w1", "fracking_satellite", "normal")


def test_default_leaves_a_well_satellite_alone():
    assert Scenario().socket_purity("w", "fracking_satellite", "impure") == "impure"


def test_an_unknown_setting_is_refused():
    with pytest.raises(ValueError, match="node_purity must be one of"):
        Scenario(node_purity="pure")
    with pytest.raises(ValueError, match="node_purity must be one of"):
        Scenario(node_purity=True)


def test_the_setting_touches_no_recipe():
    s = Scenario(node_purity="all_impure")
    assert s.is_canonical                               # recipes, power, PA untouched
    assert s.canonical().node_purity == "default"       # canonical_mw is about machines at 1x


# --- applied where purity becomes a rate (site_card.under_scenario) ----------------

def _sockets():
    return SC.load_sockets(REPO, "default_502094")


def test_only_the_sites_extracted_sockets_change():
    socks = _sockets()
    site = TF.ROCKY_A[:2]
    out = SC.under_scenario(socks, Scenario(node_purity="all_pure"), site)
    by = {s.socket_id: s for s in out}
    assert {by[i].purity for i in site} == {"pure"}
    untouched = [s for s in socks if s.socket_id not in site]
    assert all(by[s.socket_id] == s for s in untouched)       # world rows never edited
    assert SC.under_scenario(socks, Scenario(), site) is socks


def test_a_core_or_geyser_in_a_site_is_unaffected():
    socks = _sockets()
    extra = [s.socket_id for s in socks if s.source_kind in ("fracking_core", "geothermal_geyser")][:2]
    out = SC.under_scenario(socks, Scenario(node_purity="all_impure"), list(TF.ROCKY_A[:1]) + extra)
    by = {s.socket_id: s for s in out}
    orig = {s.socket_id: s for s in socks}
    assert all(by[i] == orig[i] for i in extra)


# --- factory-inputs/2 --------------------------------------------------------------

def _factory(setting: str, **kw):
    doc = TF._doc(**kw)
    doc["scenario"]["node_purity"] = setting
    return doc


@pytest.fixture(scope="module")
def scales():
    """Rocky district A: every socket Normal by the default world."""
    return {s: F.run_inputs(_factory(s)).scale for s in NODE_PURITY_SETTINGS}


def test_supply_follows_the_setting_on_an_all_normal_site(scales):
    # all Normal: default and average are the same world; mostly/all pure the
    # same (one level up = Pure); mostly/all impure the same (one down = Impure)
    assert scales["average"] == pytest.approx(scales["default"])
    assert scales["mostly_pure"] == pytest.approx(scales["all_pure"])
    assert scales["mostly_impure"] == pytest.approx(scales["all_impure"])
    assert scales["all_impure"] < scales["default"] < scales["all_pure"]


def test_the_record_echoes_the_setting():
    rec = F.record(F.run_inputs(_factory("mostly_pure")))
    assert rec["inputs"]["scenario"]["node_purity"] == "mostly_pure"


def test_a_well_satellite_is_refused_under_a_setting():
    doc = _factory("all_pure", tier=9, sockets=("BP_FrackingSatellite45",), mix=("Desc_Plastic_C",))
    with pytest.raises(NodePurityUndecided, match="BP_FrackingSatellite45"):
        F.run_inputs(doc)
    F.run_inputs(_factory("default", tier=9, sockets=("BP_FrackingSatellite45",), mix=("Desc_Plastic_C",)))


def test_a_factory_inputs_1_document_is_refused_by_name():
    doc = _factory("default")
    doc["schema"] = "factory-inputs/1"
    del doc["scenario"]["node_purity"]
    with pytest.raises(F.FactoryRunError, match="no scenario.node_purity \\(reframe A22\\)"):
        F.run_inputs(doc)


def test_the_key_is_required():
    doc = _factory("default")
    del doc["scenario"]["node_purity"]
    with pytest.raises(F.FactoryRunError, match="missing \\['node_purity'\\]"):
        F.run_inputs(doc)


# --- portfolio-inputs/3 -------------------------------------------------------------

@pytest.mark.parametrize("setting, iron_cap", [
    # six Normal iron nodes on Mk.1 miners: 60 / 30 / 120 each by purity
    ("default", 360.0), ("average", 360.0), ("mostly_pure", 720.0), ("all_pure", 720.0),
    ("mostly_impure", 180.0), ("all_impure", 180.0),
])
def test_the_portfolio_applies_the_setting_to_its_sites(setting, iron_cap):
    from production_adapter import load
    doc = copy.deepcopy(TP._rocky(60.0))
    doc["scenario"]["node_purity"] = setting
    pr, scenario = P.run_inputs(doc)
    rec = P.record(pr, load(REPO, scenario))
    assert rec["scenario"]["node_purity"] == setting
    cap = {c["item_id"]: c["cap_per_min"] for c in rec["sites"][0]["caps"]}
    assert cap["Desc_OreIron_C"] == pytest.approx(iron_cap)


# --- run-inputs/2 and the hand-off ---------------------------------------------------

def test_a_run_inputs_1_document_is_refused_by_name():
    doc = TR._run()
    doc["schema"] = "run-inputs/1"
    del doc["scenario"]["node_purity"]
    with pytest.raises(R.RunPlanError, match="no scenario.node_purity \\(reframe A22\\)"):
        R.run_inputs(doc)


def test_the_hand_off_carries_the_setting_to_the_factory():
    run = TR._run()
    run["scenario"]["node_purity"] = "mostly_impure"
    doc = R.handoff(run, TR._decl())
    assert doc["schema"] == F.INPUTS_SCHEMA == R.FACTORY_INPUTS_SCHEMA
    assert doc["scenario"]["node_purity"] == "mostly_impure"
    assert dataclasses.asdict(R.run_inputs(run).scenario)["node_purity"] == "mostly_impure"
