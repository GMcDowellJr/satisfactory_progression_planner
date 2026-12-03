"""physical-inputs/1, per-state material balance and functional grouping (reframe A21).

Refuse, don't guess: unknown keys, other schema versions, fractional
machines, inconsistent clocks, undeclared carriers, and a grouping that loses
or invents production are refused by name. Conservation is per operating
state; states are alternatives and are never summed.
"""
from __future__ import annotations

import copy

import pytest

from physical_factory_tool import conservation, grouping as grp
from physical_factory_tool.contracts import PhysicalInputError, parse_inputs
from physical_factory_tool.modules import load_library
from physical_fixtures import LIBRARY, REPO, chain_doc, flow, proc


def _broken(path, value):
    d = chain_doc()
    o = d
    for k in path[:-1]:
        o = o[k]
    o[path[-1]] = value
    return d


@pytest.mark.parametrize("doc, match", [
    (dict(chain_doc(), extra=1), "unknown key"),
    ({k: v for k, v in chain_doc().items() if k != "seed"}, "missing key"),
    (dict(chain_doc(), schema="physical-inputs/0"), "refused"),
    (_broken(("processes", 0, "machines"), 7.5), "whole number"),
    (_broken(("processes", 0, "clock"), 0.5), "machine_equivalents"),
    (_broken(("flows", 0, "carrier"), "rail"), "carrier"),
    (_broken(("flows", 1, "sink", "id"), "nowhere"), "unknown process"),
    (_broken(("flows", 0, "rate_per_min"), {"other_state": 1.0}), "declared state"),
    (_broken(("transport", "carriers"), {}), "no declared capacity"),
    (_broken(("operating_states",), []), "at least one state"),
    (_broken(("seed",), "x"), "seed"),
])
def test_a_bad_document_is_refused_by_name(doc, match):
    with pytest.raises(PhysicalInputError, match=match):
        parse_inputs(doc)


def test_the_digest_names_the_document():
    a, b = parse_inputs(chain_doc()), parse_inputs(chain_doc(seed=4))
    assert a.digest != b.digest and len(a.digest) == 64


def test_a_balanced_chain_passes_at_full_utilisation():
    rep = conservation.check(parse_inputs(chain_doc()))
    assert rep.ok
    assert {u for _, _, u in rep.utilisation} == {1.0}


def test_states_balance_separately_and_a_backed_up_state_is_partial():
    doc = chain_doc(states=("filling", "full"), ore_rates={"filling": 240.0, "full": 120.0})
    rep = conservation.check(parse_inputs(doc))
    assert rep.ok
    assert dict(((s, p), u) for s, p, u in rep.utilisation)[("full", "smelt")] == pytest.approx(.5)


def test_a_flow_that_runs_a_recipe_at_two_rates_fails():
    doc = chain_doc()
    doc["flows"][2]["rate_per_min"]["steady"] = 100.0          # plate out != 2/3 of ingot in
    rep = conservation.check(parse_inputs(doc))
    assert not rep.ok and "one utilisation" in rep.violations[0].message


def test_an_output_nobody_takes_is_a_violation_not_a_surplus():
    doc = chain_doc()
    del doc["flows"][2]
    assert not conservation.check(parse_inputs(doc)).ok


def test_more_than_the_machines_can_do_fails():
    doc = chain_doc(ore_rates={"steady": 300.0})
    rep = conservation.check(parse_inputs(doc))
    assert any("1.25x" in v.message for v in rep.violations)


def test_an_item_the_recipe_does_not_make_fails():
    doc = chain_doc()
    doc["flows"][1]["item_id"] = "screw"
    assert not conservation.check(parse_inputs(doc)).ok


# --- grouping -------------------------------------------------------------------

def _screws_doc():
    """Screws feeding two consumers, one of which takes 3/4 of them."""
    d = chain_doc()
    d["processes"] = [
        proc("screw", "Build_ConstructorMk1_C", 10, [("rod", 100.0)], [("screw", 400.0)]),
        proc("rip", "Build_AssemblerMk1_C", 6, [("screw", 300.0)], [("rip", 30.0)]),
        proc("rotor", "Build_AssemblerMk1_C", 4, [("screw", 100.0)], [("rotor", 10.0)]),
    ]
    d["ingress"] = [{"ingress_id": "rods", "socket_id": None, "item_id": "rod", "east_m": 8.0, "north_m": 8.0}]
    d["flows"] = [
        flow("a", "rod", ("ingress", "rods"), ("process", "screw"), {"steady": 100.0}),
        flow("b", "screw", ("process", "screw"), ("process", "rip"), {"steady": 300.0}),
        flow("c", "screw", ("process", "screw"), ("process", "rotor"), {"steady": 100.0}),
        flow("d", "rip", ("process", "rip"), ("export", "x"), {"steady": 30.0}),
        flow("e", "rotor", ("process", "rotor"), ("export", "x"), {"steady": 10.0}),
    ]
    return d


def test_one_complex_per_process_by_default():
    g = grp.resolve(parse_inputs(_screws_doc()), None)
    assert [c.complex_id for c in g.complexes] == ["screw", "rip", "rotor"]
    assert not g.production_change_required


def test_localising_moves_machines_to_their_consumers_and_conserves_flow():
    inp = parse_inputs(_screws_doc())
    decl = grp.localize(inp, grp.per_process(inp), "screw", ["rip", "rotor"], "steady")
    g = grp.resolve(inp, decl)
    shares = {c.complex_id: [a for a in c.allocations if a.process_id == "screw"] for c in g.complexes}
    assert "screw" not in {c.complex_id for c in g.complexes}       # fully localised
    assert shares["rip"][0].machine_equivalents == pytest.approx(7.5)
    assert shares["rotor"][0].machine_equivalents == pytest.approx(2.5)
    # 7.5 -> 8 and 2.5 -> 3 whole machines: one more than the process had
    assert dict(g.machine_delta)["screw"] == 1 and g.production_change_required
    # local_first keeps every screw inside its consumer's complex
    m = grp.metrics(g, load_library(REPO / LIBRARY))
    assert m.external_flow == pytest.approx(0.0) and m.internal_flow == pytest.approx(400.0)


def test_proportional_splitting_ships_screws_between_complexes():
    inp = parse_inputs(_screws_doc())
    decl = grp.localize(inp, grp.per_process(inp), "screw", ["rip", "rotor"], "steady")
    decl["split_flow_rule"] = "proportional"
    m = grp.metrics(grp.resolve(inp, decl), load_library(REPO / LIBRARY))
    assert m.external_flow > 0                                      # 0.75*100 + 0.25*300
    assert m.internal_flow + m.external_flow == pytest.approx(400.0)


def test_merging_makes_a_mixed_complex():
    inp = parse_inputs(_screws_doc())
    g = grp.resolve(inp, grp.merge(grp.per_process(inp), ["screw", "rip"], "rip+screw"))
    c = g.complex("rip+screw")
    assert {a.process_id for a in c.allocations} == {"screw", "rip"}


@pytest.mark.parametrize("mutate, match", [
    (lambda d: d["groups"][0]["members"][0].update(machine_equivalents=9.0), "lose or invent"),
    (lambda d: d["groups"].append(copy.deepcopy(d["groups"][0])), "duplicate complex_id"),
    (lambda d: d.update(split_flow_rule="nearest"), "split_flow_rule"),
    (lambda d: d["groups"][1]["members"].append({"process_id": "ghost", "machine_equivalents": 1}), "unknown process"),
])
def test_a_grouping_that_loses_or_invents_production_is_refused(mutate, match):
    inp = parse_inputs(_screws_doc())
    decl = grp.per_process(inp)
    mutate(decl)
    with pytest.raises(grp.GroupingError, match=match):
        grp.resolve(inp, decl)


def test_every_split_conserves_every_flow_per_state():
    doc = _screws_doc()
    doc["operating_states"] = [{"state_id": "steady", "description": ""}, {"state_id": "half", "description": ""}]
    for f in doc["flows"]:
        f["rate_per_min"]["half"] = f["rate_per_min"]["steady"] / 2
    inp = parse_inputs(doc)
    decl = grp.localize(inp, grp.per_process(inp), "screw", ["rip"], "steady")
    for rule in grp.SPLIT_RULES:
        decl["split_flow_rule"] = rule
        g = grp.resolve(inp, decl)                       # _check_split raises on any loss
        tot = {}
        for p in g.flows:
            for s, r in p.rate_per_min:
                tot[s] = tot.get(s, 0.0) + r
        assert tot["half"] == pytest.approx(tot["steady"] / 2)


def test_localising_works_after_a_merge():
    """PR #17 review: the supplier's share is taken from the complex that holds
    it, not from one named after the process."""
    inp = parse_inputs(_screws_doc())
    merged = grp.merge(grp.per_process(inp), ["screw", "rip"], "mixed")
    decl = grp.localize(inp, merged, "screw", ["rotor"], "steady")
    g = grp.resolve(inp, decl)                       # refused if production were invented
    share = {c.complex_id: sum(a.machine_equivalents for a in c.allocations if a.process_id == "screw")
             for c in g.complexes}
    assert share["mixed"] == pytest.approx(7.5) and share["rotor"] == pytest.approx(2.5)


def test_localising_a_supplier_split_over_complexes_is_refused():
    inp = parse_inputs(_screws_doc())
    once = grp.localize(inp, grp.per_process(inp), "screw", ["rip"], "steady")
    with pytest.raises(grp.GroupingError, match="allocated in 2 complexes"):
        grp.localize(inp, once, "screw", ["rotor"], "steady")

