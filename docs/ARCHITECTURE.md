# Architecture — current specification

- Status: **current.** This file is corrected in place when the architecture
  changes. Decision records stay immutable and are amended forward; this
  document says which of them govern.
- Adopted: site-planner reframe Amendments 15–18 (decided by Greg, 2026-11-17);
  A21, physical factory engineering (Greg, 2026-12-01); A22, the node-purity
  setting as a scenario key (Greg, 2026-12-03); A24, the planner page's look,
  defaults and storage bank (Greg, 2026-11-19; numbered at its rebase).
- Last revised: 2026-12-04 (reframe A24: the planner page's look, defaults and
  storage bank, rebased onto A21–A23).
- Scope: the whole repository. `planning_data/ARCHITECTURE.md` covers the data
  layout only.

Read this first. Then read the governing decision named in §6 for whatever you
are about to touch. Records listed as **archived** in `docs/decisions/README.md`
are historical evidence: cite them for why something is the way it is, never as
a current requirement.

---

## 1. What the tool is

A Satisfactory **world-analysis and progression planner**. It answers three
kinds of question, in three tracks over one shared core:

| Track | Question | Method | Status |
|---|---|---|---|
| **Site portfolio** | What can be made where, and how do the sites connect? | Supply-bounded LP over declared sites and claimed sockets | Built (`portfolio_run.py`, `site_planner_web/`) |
| **Run planner** | What is next, and what would reaching a declared target take? | Demand-driven: a declared target and horizon give the rates, then the LP gives the plan | Built (R9: `run_plan.py` → `run-plan/1`; `to_factory_inputs` hands a step to the factory planner; A20: `run-inputs/1`, `handoff`, `planner.html`) |
| **Factory planner** | What can this factory deliver from what it has? | Supply-driven, the default for the current factory: maximise a **declared** goal mix within available supply | Built (R7: `factory_run.py`, `factory-inputs/1` → `factory-plan/1`; R8: `progression.timeline`) |

How the tracks connect:
- The run planner's output (`run-plan/1`, ordered steps) can feed the factory
  planner.
- The factory planner also accepts a hand-declared input: what is available,
  plus goals.
- The factory result goes back as a report. It never edits the run plan.
- The site-portfolio track is independent and unchanged.

What the tool never does (unchanged from the reframe):
- choose for the player: no hidden ranking, no default that stands in for a
  decision;
- invent a target or a product mix that was not declared;
- duplicate the canonical game data or the solver.

**Physical factory engineering** (reframe A21) extends the factory planner.
It is not a fourth track. It turns an authoritative production plan and the
versioned world into complexes of construction modules placed on terrain,
with factory-scale logistics corridors, and refines placement and corridors
together. It consumes production and never recalculates it. It evaluates
alternatives and never picks a factory style. Its records can be reused by
the run and portfolio tracks. SFMD import is an optional future adapter onto
the same input record (A21.7). The Nov-10 factory-design specification stays
archived as a proposal.

---

## 2. Layers and import direction

```
CLIENTS        site_planner_web (Pyodide: runs this repo's Python; no maths in JS)
TRACKS         tools/*.py root joints, one versioned record each
PROGRESSION    tools/progression      unlocks, pool, schedule, lag, stock, power, district
                                      playthrough, availability (R5), infrastructure (R6), timeline (R8)
REALIZATION    tools/realization      buses, residual, realize: whole machines, clocks, belts
                                      (steady state per bus; may not become a solver)
CORE           tools/production_adapter
                 gamedata    the ONLY reader of planning_data/game/reference/*.csv
                 scenario    R / P / E transforms and rounding
                 lp_backend  solve (demand) / solve_district / solve_portfolio (supply), HiGHS
                 analysis    recipe-set comparison
ORACLE         tools/busmodel         independent re-derivation; imports no realization internals
PHYSICAL       tools/physical_factory_tool   grouping, modules, floors, placement,
               corridors, joint refinement (A21): imports build_surface_tool only;
               production arrives as data (physical-inputs/1)
WORLD          planning_data/world + spatial tools (route, build_surface, corridor,
               multisurface, world_viewer): no production imports
```

Layers import downward only. Each rule is an AST test; if one fails, the
design is wrong, not the test:

- realization → `production_adapter.contracts/.gamedata` only
  (`tools/realization/tests/test_import_boundary.py`).
- progression → `production_adapter.contracts/.gamedata/.scenario`. Only
  `stock` may import `realization.contracts`, and `progression/__init__` does
  not import `stock` eagerly (`tests/test_progression_import_boundary.py`).
- busmodel opens no files and reaches no realization internals
  (`tools/busmodel/tests/test_busmodel_import_boundary.py`).
- **One loader**: no module in `tools/` outside `gamedata.py` builds a path
  into `game/reference` (`tests/test_one_loader.py`, R1). Two exceptions,
  with reasons, are listed in §7.
- A joint above several packages goes at `tools/` root, never inside one.
- physical_factory_tool → stdlib, numpy, scipy, `build_surface_tool` only.
  Nothing below `tools/physical_factory_run.py` imports it
  (`tests/test_physical_factory_import_boundary.py`, A21).

**Reading vs meaning.** `gamedata` reads tables into typed rows and does not
interpret them. Progression meaning (what a tier grants, what the pool holds,
which extractor is open) lives in `progression`. That is how the one-loader
rule and solver-selection §6 ("the adapter never sees a progression concept")
both hold.

---

## 3. Calculation authority

Each concept has one owner. "Planned" means the owner is decided and the
module is not built yet.

| Concept | Owner | Governing source |
|---|---|---|
| Item, recipe, building identity | `gamedata` | resource_authority (carried, A15.4) |
| R / P / E transforms, rounding | `scenario.Scenario` | demand §3.2.4–3.2.5, A2, A5, A6; reframe A7 |
| Node-purity setting (advanced game setting: all pure, mostly pure, default, average, mostly impure, all impure) | `scenario.Scenario.node_purity` / `socket_purity`, applied to a site's extracted sockets by `site_card.under_scenario` in `factory_run`, `portfolio_run` and `neighborhoods` (A22.8); resource nodes only, shifts stop at the ends, wells and geysers unaffected (Greg, A22.7) | reframe **A21.10**, **A22**, **A22.6**, **A22.7** |
| Sub-1× floor | `scenario` | A15.2 (B4): solids fixed at 1 (`SOLID_INPUT_FLOOR`, R4); fluid floor declared (`fluid_input_floor`), open until the 0.25× Plastic read |
| Recipe set at a tier | `progression.unlocks.at_tier` | LP §18 rule (carried) |
| Availability from milestones owned | `progression.availability` (R5); grant joins shared with `at_tier` (`unlocks.recipe_grants`, `extractors_open`, `generators_open`) | A15.2 (Q2) |
| Recipe status (owned / in pool / MAM research / locked) | `progression.availability.RecipeStatus` (R5) | A15.2 (B5, Q3) |
| Hard-drive pool | `progression.pool` (automatic entry) | LP §19 (carried) |
| Playthrough state (milestones, research and alternates owned) | `progression.playthrough` (R5) | A15.2 |
| Resource supply and socket claims | `site_card.load_sockets` (reader), `portfolio_run` (no double claim) | reframe A9, A10 |
| Extractor and belt marks per socket and link | `progression.infrastructure` (R6): policy `highest_then_step_down` | A15.2 (B2, Q1) |
| Production solve | `lp_backend` | reframe A2, A3, A6, A13; LP record (carried as implementation) |
| Byproducts | used by the solve where useful; leftovers disposed of by `progression.byproducts`: solids with sink points → AWESOME Sink, solids without (nuclear waste) `unsinkable`, Fuel → generators or packaged for storage with overflow to the sink (declared `fuel_byproducts`, A18), HOR → Residual Fuel → that route, other fluids `needs_packaging`; generator fuel, water and waste folded in first | reframe A8.3, **A16**, **A17** |
| Whole machines, clocks, belts | `realization` | carried as implementation |
| Power, solve side | `lp_backend` power row + `progression.district` composers | reframe A3–A7, A11 |
| Power stack (run and factory tracks) | `progression.power_stack`: generators in the order obtained; each type alone (demonstrates the need); standing generators carry load, Biomass Burners backup once another class is owned, the rest by the declared generation mix or the class obtained last; hand-gathered biofuel chain; `supply_check` against the site's leftovers when the factory is declared a power site | reframe **A18**, **A19** |
| Power tables (generator, fuel, extractor figures) | `progression.power.load_power_tables` (the ledger it once served was retired) | reframe A19.1 item 4 |
| PA demand | `gamedata.load_project_assembly` → `district.compose_bill` / `stock` | demand A1 |
| PA pacing (bill ÷ T) | `progression.schedule` | carried as implementation, demand-side only |
| Storage-priority banks, PA duration | `progression.timeline` (R8): FILLING then FULL segments, smart or standard splitter, container options by unlock; on a planned step via `run_plan.storage_timeline` (A24) | A15.2 (B3, Q6) |
| Recipe expansion to quantities | `demand_expansion` (tier-blind, primary outputs): whole-run quantity totals | demand A1–A4; kept for whole-run totals, A19.1 |
| Plan → physical flows (which producer feeds which consumer) | `physical_factory_run.inputs_from_plan`, declared `flow_allocation` (`proportional`) | reframe **A21.3** |
| Building recipe owned (Blueprint Designer) | `progression.availability.building_recipe_owned` | A21.3 |
| Module-scale footprints on terrain | `build_surface_tool.module_footprints` | A21.3, A21.4 |
| Construction modules (capacity, footprint, status) | `planning/model/construction/construction_modules.csv` via `physical_factory_tool.modules` | A21.2, A21.4 |
| Grouping, floors, placement, corridor reservations, joint refinement | `physical_factory_tool` (weights in `analysis/policies/physical_factory_v1.json`) | A21.4, A21.5 |

---

## 4. Records and schemas on the wire

| Record | Producer | Status |
|---|---|---|
| `portfolio-inputs/3` | picker, `portfolio_run --inputs` | current (A22): /2 plus `scenario.node_purity`; `/1` and `/2` refused by name. Scenario keys pinned (`SCENARIO_KEYS_V3`); `input_amount_floor` null or 1 only (R4) |
| `portfolio-plan/1` | `portfolio_run --export`, worker | current; its echoed scenario gained `fluid_input_floor` (additive, R4) and `node_purity` (additive, A22) |
| `neighborhoods/2` | `neighborhoods.py` (`--node-purity` required), the picker's recompute | current (A22.8): /1 plus the declared `node_purity` and each socket's `configured_purity`; purity counts and the dedupe order follow the setting; `/1` refused by name by the pages |
| `district-plan/1` | `district_run.py` | deprecated with its CLI; no consumer in the repo |
| `factory-inputs/2` | hand-written, or the run planner (R9) | current (A22: /1 plus `scenario.node_purity`; /1 refused by name). R7: every key required, unknown keys refused; `power_statistic`, `fuel_byproducts`, `standing_generators`, `generation_mix` and `power_from_site` declared |
| `factory-plan/1` | `factory_run.py --export`, worker | current (R7): echoes its inputs (so `factory-inputs/2`'s scenario, A22); per-socket marks, lanes, power by the draw |
| `run-inputs/2` | `planner.html`, hand-written | current (A22: /1 plus `scenario.node_purity`; /1 refused by name). A20: every key required, unknown keys refused (`run_plan.run_inputs`); playthrough and scenario shaped as in `factory-inputs/2` |
| `run-plan/1` | `run_plan.py --export`, worker | current (R9): horizon, one-machine ceiling, parts, blocked parts with their unlocks, plan, power diagnostic |
| `planner-catalog/1` | `planner_catalog.catalog`, worker | current (A20): the planner page's choices and names; read only by the page |
| `physical-declarations/1` | hand-written | current (A21): grid, region, world extract, flow allocation, lanes per foundation, grouping, locks, policy, library |
| `physical-inputs/1` | `physical_factory_run.inputs_from_plan`, hand-written, future external adapters | current (A21): every key required, unknown keys refused; processes in whole machines, flows per declared state |
| `physical-plan/1` | `physical_factory_run.py --export` | current (A21): incumbent (one `candidate_id` on every row), metrics, alternatives, move log, checks, `unverified` list |

Breaking changes bump the major version. Older versions are refused by name or
migrated explicitly, never read as something else.

---

## 5. Workflows

| Entry | Track | Status |
|---|---|---|
| `portfolio_run.py`, `site_planner_web/`, `neighborhoods.py` | site portfolio | current |
| `factory_run.py` | factory planner (supply side) | current (R7) |
| `run_plan.py` | run planner (demand side) | current (R9) |
| `site_planner_web/planner.html`, `planner_catalog.py` | run and factory tracks in the browser (tabs: Playthrough, Run, Hand-off, Factory); storage-priority bank on the Run tab | current (A20, A24) |
| `physical_factory_run.py` | factory planner, physical engineering (A21) | current |
| `production_cli.py` | core inspection (tiers, solve, compare) | current |
| `demand_expansion_cli.py` (+ Netlify viewer, `netlify.toml`) | quantity datasets | current |
| `phase_run.py` | demand-side phase pacing (goal-paced T) | **deprecated** (A15.3). Ideas ported into the run planner. Library pieces `goal_run`, `schedule`, `stock` stay in use |
| `district_run.py` | hand-declared district solve | **deprecated** (A15.3). Kept as a numerical regression fixture |
| `site_card.py` (CLI) | one-site ceilings | **deprecated** (A15.3). Its socket readers stay in use by portfolio_run and the browser |
| `research/*` | scratch (step planner, link sheet, site links, multiplier studies) | background. Breaks repo rules on purpose; ideas are ported, never imported |

Deprecated means:
- a banner in the module docstring and a one-line notice on stderr;
- every test kept as a regression fixture;
- no new features.

---

## 6. Governing decisions

Current, in force:

- `site_planner_reframe.md`:
  - §1–§5;
  - A1–A11, A13, A14, each "holds until proven wrong";
  - **A15** (2026-11-17: this architecture, the two tracks, B1–B5, Q1–Q6);
  - **A16** (2026-11-17: tie-break fix, by-products to the sink, withdrawals ignored,
    viewers are tests; power ledger proposed);
  - **A17** (2026-11-17: fluid by-products converted or burned before the sink);
  - **A18** (2026-11-17: fuel routes, disposal never offsets the need, power stack);
  - **A19** (2026-11-17: power through later phases, each type alone, declared mix,
    the power-site check, ledger retired, `demand_expansion` kept for whole-run totals);
  - **A20** (2026-11-18: the planner page, tabs; `run-inputs/1`; milestones as a
    checklist with the tier as a button; the hand-off's site from the neighborhood export, as a start, A20.6);
  - **A21** (2026-12-01: physical factory engineering, extending the factory
    planner; A21.2 is Greg's, A21.3 is Claude's reading; A21.10 node purity is scenario);
  - **A22** (2026-12-03: the node-purity setting as a scenario key, its six values
    in A22.6; new record versions; A22.7 shifts stop at the ends, wells and geysers
    unaffected; A22.8 neighborhoods follow it, `neighborhoods/2`);
  - **A23** (2026-12-03: physical-engine corrections from the PR #17 review;
    gap crossings reserved, so the Dune figures move by one edge per gap
    connection);
  - **A24** (decided 2026-11-19, numbered 2026-12-04: the page takes the look of Greg's
    prototypes, starts pre-filled (the page only; no Python default), and shows the
    storage-priority bank; node purity pre-filled with the Scenario's own value, A24.5);
  - A12: only Greg's stated facts in A12.2; A12.3 is a proposal.
- `demand_expansion_scope_and_site_capacity.md`: A5 and A6 (in-game reads,
  post-reframe).
- Brought forward explicitly by A15.4, as **observed facts and implemented
  contracts**, not as product mandates:
  - resource_authority (P3);
  - demand §3.2.4–3.2.5 and A2 (rounding reads);
  - crossover A1 and A7 (in-game reads);
  - LP §18 (tier rule, measured) and §19 (pool);
  - production_building_power_model (producer facts);
  - extraction_wiring (provenance stamp).

Everything else under `docs/decisions/`, `docs/plans/` and `docs/product/` is
**archived**: see `docs/decisions/README.md`.

---

## 7. Approved exceptions

| Exception | Reason | Where recorded |
|---|---|---|
| `tools/check_game_docs_provenance.py` reads game/reference directly | audits the raw files themselves (hashes, build stamp) | `tests/test_one_loader.py` |
| `satisfactory_route_tool/poi.py` reads `crash_site_requirements.csv` via its planner package | standalone spatial engine; POI scoring, no production maths | `tests/test_one_loader.py` |
| `tests/` read reference tables raw | an independent oracle must not share the loader it checks | `tests/test_one_loader.py` docstring |
| `research/` breaks repo rules | self-declared scratch; nothing in `tools/` imports it | `research/*/README.md` |
| `demand_expansion` keeps its own recursive expansion beside the LP | different question (whole-run quantity totals, exact fractions, declared routes); kept for that, decided by Greg (A19.1). The run planner uses the LP, not it (R9) | A15.5, A16.1, A19.1 |

---

## 8. Open questions (Greg's to decide; nothing in code settles them)

- Power: settled by A19 (later phases, each type alone, declared mix, the power-site
  check; the ledger retired). Not modelled: fuels the state cannot make yet are still
  listed, and the pumped Water's extractors are not added to the need (A19.3).
- By-products: settled by A16–A18. Packaging containers left as reported (A19.1).
- The fluid floor unit at sub-1× R (demand A5.2): needs the 0.25× Plastic read
  (still waiting, A19.1).
- Milestone ordering inside a phase (A15.2 Q2): milestones need not be taken in
  order, or at all. Availability takes a declared set; the planner page
  declares it as a checklist with the tier as a button (A20.3, Claude's
  recommendation adopted by Greg).
- Scanned-but-unclaimed hard-drive offers and pool odds (A15.2 B5): deferred.
- Storage withdrawals: ignored (A16.1).
- Physical engineering (A21.9): the objective profile, in-game module
  geometry, the handoff PNGs, and which factory type comes next.
- Node purity: a scenario key since A22 (Greg, 2026-12-03, option A; six values,
  A22.6; resource nodes only, A22.7; neighborhoods follow it, A22.8).
- **Fixed 2026-11-17 (decided by Greg):** `solve_portfolio` with a declared
  `target_scale` (reframe A13) and bill units of 5 or more came back Infeasible from
  its fourth stage. HiGHS presolve was rejecting a pinned stage that is feasible by
  construction. `LpBackend._run` now re-solves such a stage once without presolve.
  Only a stage that already failed takes that path, so no prior result moves.
  Regression: `tests/test_factory_run.py`.

---

## 9. Refactor status (reconciliation of 2026-11-17)

| Step | What | State |
|---|---|---|
| R0 | manifest header repaired; well-formedness test | done |
| R1 | one loader + AST guard | done |
| R2 | shared `compose_bill`; stale power notes | done |
| R3 | this document, A15, archive index, deprecations | done |
| R4 | solid floor 1 at sub-1× R; fluid floor declared | done (behaviour change recorded in its commit) |
| R5 | playthrough + availability (milestone-level) | done |
| R6 | infrastructure marks + step-down policy | done |
| R7 | factory track (`factory_run`, `factory-inputs/1`, `factory-plan/1`) | done |
| R8 | timeline: storage-priority banks, PA duration | done |
| R9 | run track (`run_plan`, `run-plan/1`) | done |
