# Physical factory engineering: handoff reconciliation (2026-12-01)

Design note, current-state: it may be corrected in place. The governing
record is site-planner reframe **A21**. This note records what the
2026-11-30 handoff contained, what became of each part, and what was measured.
Figures are from a cloud container on branch `claude/gallant-carson-84j51v`
(base `e1af286`), 2026-12-01.

## 1. Archives and integrity

| Archive | Status |
|---|---|
| `satisfactory_physical_engineering_handoff.zip` (17,965,312 B) | Received. Its `manifest.csv` lists 83 files; all 82 present verify by size and SHA-256 |
| `satisfactory_progression_planner_revised_foot_topology(1).zip` (50,499,479 B, listed in that manifest) | **Not received, not needed.** The prototype reads `heightmap_build_502094/{meta.json,height.i16.z,prov.u8.z,waterq.u8.z}` and `world_resource_nodes.json` from it. All are in this repository, and runs against them reproduce the archived outputs (§3). All 625 raw nodes equal the canonical sockets by id and coordinates |

The relationship: the second ZIP was the repository snapshot the prototype
ran on. The first holds the prototype's scripts and outputs, docs, an earlier
flat-layout study and six biome grouping bundles.

## 2. Disposition of every significant artifact

| Artifact | Class | Disposition |
|---|---|---|
| `docs/ENGINEERING_HANDOFF.md` | established requirements + proposed methods + unresolved assumptions | Requirements adopted by Greg in A21.2. Methods implemented (§4). Assumptions kept as declared policy or `unverified` flags. Preserved under `research/.../handoff/docs/` |
| `docs/INTEGRATION_CONTRACTS.md` | proposed methods | Reconciled to repo conventions: `physical-inputs/1`, `physical-declarations/1`, `physical-plan/1` (A21.3). Entities mapped in §4. Preserved |
| `docs/REPRODUCIBILITY.md`, `STATIC_AUDIT.md` | reproducibility record | Superseded by measurement (§3). Preserved |
| `docs/preferred_production_baseline.csv` | regression fixture | Equals `dune_flexible_mixed.csv` positive rows; used through the incumbent export |
| `prototype/dune_corridor_solver.py` | reusable algorithm (tile model, footprint candidates, morphology) | Generalised into `build_surface_tool.module_footprints`, which reproduces its 16 candidate counts. Preserved as `.py.txt` |
| `prototype/dune_assign.py`, `dune_tower_solver.py` | superseded experiments (fixed-width banks; 3-floor towers) | Negative findings kept: fixed widths ignored the terrain's shape, and the 3-floor cap was arbitrary. Preserved, not ported |
| `prototype/dune_flow_optimize.py`, `dune_flexible_optimize.py` | reusable algorithms (flow-weighted placement, product/localised/mixed grouping) | Generalised into `placement.py` and `grouping.py` (`per_process`, `localize`, `merge`). Preserved |
| `prototype/dune_lane_study.py` | reusable algorithm (floor enumeration) + superseded lane study | Floor index generalised into `floors.py`. The first lane network (2,032 m, one Depot failure) is superseded by the revised one. Preserved |
| `prototype/dune_corridor_revised.py` | reusable algorithm (shared corridor network) + **export defect** | Network generalised into `logistics.py`, exact on its inputs. Composite selection kept as a declared objective profile. Defect confirmed and closed (§3). Preserved |
| `prototype/*.csv, *.json` | prototype outputs / regression fixtures | Preserved byte for byte. The mixed placement, links, ingress and reserved tiles feed `tests/fixtures/physical/dune_prototype_*.json` |
| `prototype/dune_terrain_banks.{json,csv}` | seed with no generator (reproducibility gap) | Preserved and used as input. Its generator remains missing |
| `prototype/*.png` (12), `earlier_flat_layout/*.png` (10) | visualization outputs | Not committed (18 MB). Hashes kept in the archive manifest. The 12 prototype maps are regenerable by `reproduce.py`; the 10 flat-layout ones are not (their scripts cannot run). Open question A21.9-4 |
| `earlier_flat_layout/*` | superseded experiments; partial sources | Preserved. `compact.py` and `rerun_capacity.py` depend on absent `layout_opt.py`, `route_layout.py` and `routed_alternatives.json` and cannot be run (gap). `steel_overhead_belts.csv` is the prototype's flow table |
| `reference_inputs/*_functional_grouping_*.zip` (6) | reference data (site level) | Preserved. They are district and node groupings keyed by legacy `standard_node_*` ids, which appear nowhere else in the repo. This is site-portfolio material, not physical layout. Their district anchors seeded the generalization cases |

## 3. Reproduction

`research/physical_factory_engineering/reproduce.py` runs the seven scripts
in dependency order, in a disposable directory, against repository data
(numpy 2.4.6, scipy 1.17.1, pandas 3.1.2, matplotlib 3.11.2, scikit-image
0.26.0; about 80 s):

- the corridor summary and the 19,900-row inventory are **byte-identical**;
- every other CSV is within **2.4e-16** relative, and all placements are
  identical;
- **export defect confirmed.** `dune_corridor_revised.py` selects `baseline`,
  then overwrites it with the best relocation before exporting, so
  `dune_revised_{towers,lanes,connections}.csv` describe `warm_reserved`. The
  runner now also exports the selected candidate
  (`incumbent/dune_incumbent_*.csv`, `candidate_id=baseline`). Its rows give
  271 machines, 20 complexes, 430 F, 1,672 m (209 edges), 234 tiles,
  0 unserved and 181,427.185 item-m/min, every handoff figure recomputed
  from the exported rows themselves.

**The engine on the same inputs** (`tests/test_physical_factory_dune.py`)
reproduced this network exactly until the PR #17 review corrections of
2026-12-03 (A21.11). A route must now take at least one edge, so the
incumbent's six connections between complexes one foundation apart (537.48
items/min), which the prototype served at zero distance with no reserved
tile, each cross their gap on one reserved 8 m edge. Nothing else moves:
internal 181,427.185 + 8 x 537.48 = **185,727.025** item-m/min, ingress
28,894.548 unchanged, 1,696 m, 239 corridor tiles. The prototype's own
figures above remain its reproduction.

The five-variant table reproduces: baseline 181,427 / 234; reserved
292,646 / 340; reserved_alt 216,063 / 297; warm_reserved 261,266 / 254;
warm_reserved_alt 237,963 / 243 (internal transport / corridor tiles).

**Calculation definitions, verified in code.**

- Internal transport is the sum over inter-complex connections of
  rate x (routed tiles x 8 m). It is routed length, not Manhattan distance.
- Ingress is the same, from the 4 free tiles nearest the declared ore point.
- Corridor tiles are the union of the chosen lane strips.
- Rates are the prototype's consolidated peaks, not a simultaneous scenario.
- The composite is internal + 2 x ingress + floor index + 300 x tiles, where
  the floor index exists only for RIP, Frames and Rotors.

## 4. Capabilities: existing, reused, new

| Capability | Before | Now |
|---|---|---|
| Game facts, R/P/E, rounding, solve | `gamedata`, `scenario`, `lp_backend` | Reused unchanged. Physical engineering never solves |
| Whole machines, clocks | `realization` | Same rule (`ceil`, one MATCHED clock) applied per allocation |
| Belt and pipe marks | `progression.availability` / `infrastructure` | Lanes counted at the highest owned mark |
| Sockets and assignments | `site_card.load_sockets` | Reused. Ingress by canonical socket id |
| Terrain reading | `build_surface_tool.io` | Reused. No new loader |
| Industrial pads (v9) | `build_surface_tool.plane_fit` | Unchanged |
| Module-scale footprints | none (prototype only) | `build_surface_tool.module_footprints` |
| Regional corridors | `corridor_tool` | Unchanged; not used as factory corridors |
| Factory corridor reservations | none | `physical_factory_tool.logistics` |
| Modules, grouping, floors, placement, refinement | none | `physical_factory_tool` |
| Blueprint availability | none | `progression.availability.building_recipe_owned` |
| Presentation | world_viewer (VTK), site_planner_web | `physical_factory_tool.render` (SVG). Browser and world-viewer integration not done |

Handoff entities mapped:

| Handoff entity | Becomes |
|---|---|
| WorldProfile | `physical-inputs/1` `world`, `grid` and `region`, plus the world manifest |
| RunProfile / TechnologyProfile | the factory plan's scenario and playthrough |
| ProductionGraph | `processes` + `flows` (per state) |
| ConstructionModule | the library CSV |
| Complex | grouping + arrangement + pose |
| Corridor | `physical-plan/1` corridors (lanes by state, width, strip tiles) |
| FactoryState | `locked` + `reserved_tiles` (partial) |
| SolveResult | `physical-plan/1` (digest, seed, objective, metrics, alternatives, log) |

## 5. Production reconciliation (Dune)

`reconcile_dune_production.py`: the live factory planner at the handoff's
targets (SP 100, VF 240, AW 30/min), with the eleven named alternates owned,
R = 0.25, tier 4 and the default world's crater sockets. Result:
`generalization/dune_production_reconciliation.csv`.

- **Match:** Smart Plating 50, Versatile Framework 48, Automated Wiring 12,
  Bolted Iron Plate 11, Cable 5. Bolted Frame is 24 against 25.
- **Differ:**
  - Steel Beam: base 27 constructors vs Molded 9 foundries;
  - Iron Plate: base 14 vs Steel Cast Plate 6;
  - Stator 6 vs 15, Copper Rotor 9 vs 12, Steel Screws 8 vs 10;
  - Copper Sheet 7 vs 9, Wire 7 vs 9;
  - Iron Alloy 4 vs 3, Copper Alloy 2 vs 3, Solid Steel 7 vs 7.
- **Outside this goal:** Concrete 17, Encased Industrial Beam 9, Motor 6 and
  Heavy Modular Frame 1 (storage and later builds).
- **Sub-1x rounding:** solids are floored at 1 (A15.2 B4) by `scenario`. The
  fluid floor is declared as 1 m3, and none of these recipes takes a fluid.
- **Wire and belt capacity:** the inherited Wire draw (>270/min, flagged in
  the handoff) is now a whole number of Mk.3 lanes in the corridor sizing.
- **"Every crater node Pure"** is an advanced game setting, a scenario
  modifier like R/P/E (Greg, 2026-12-01; A21.10), not a world configuration.
  Since A22 the setting is the scenario key `node_purity` (six values; "all_pure" here). Declared in research
  (`--all-pure`, `dune_production_reconciliation_all_pure.csv`), the machine
  schedule is **identical** to the one under default purities, because no
  crater supply binds at these targets. Purity is therefore not what
  separates the live schedule from the inherited one.

On this plan the engine gives (`generalization/dune_reconciled_physical.csv`):

| Grouping | Machines | Complexes | Production F | Corridor m / F | Transport | Ingress | External items/min |
|---|---:|---:|---:|---:|---:|---:|---:|
| per process | 243 | 17 | 352 | 1,288 / 184 | 138,434 | 25,605 | 4,353 |
| Steel Screws localised | 244 (+1) | 16 | 352 | 1,360 / 184 | 110,325 | 20,321 | 2,387 |

With every node Pure (`scenario.node_purity: all_pure`, `dune_reconciled_all_pure_physical.csv`;
the same figures as the earlier research emulation, to the last digit), the
schedule and flows are the same and the ingress differs:

| Grouping | Machines | Production F | Corridor m | Transport | Ingress |
|---|---:|---:|---:|---:|---:|
| per process | 243 | 336 | 1,384 | 182,862 | 39,017 |
| Steel Screws localised | 244 (+1) | 320 | 1,128 | 101,650 | 18,945 |

The spread between the two purity cases is partly the seeded local search,
not purity alone: one seed per case, no restarts compared.

Neither grouping is chosen. Localising trades one whole machine (for the
production planner to approve) for about half the external flow.

**How the setting entered the scenario (decided by Greg, 2026-12-03; A22):**
option A, new record versions. `Scenario.node_purity` (all pure, mostly pure,
default, average, mostly impure, all impure; A22.6) is applied at run
time where a site's extracted sockets become rates (`site_card.under_scenario`).
`factory-inputs/2`, `run-inputs/2` and `portfolio-inputs/3` require it, and
the older versions are refused by name. Resource nodes follow the setting.
Only resource nodes follow it; wells and geysers keep their configured
purity, and the one-level shifts stop at the ends (Greg, 2026-12-03; A22.7).

## 6. Generalization (`generalization/summary.csv`)

| Case | Concern | Result |
|---|---|---|
| Grass Fields starter (tier 2, SP) | small factory | feasible, 74 machines, 7 complexes, 0 unserved |
| Northern Forest cliff starter (tier 2, SP) | fragmented terrain | feasible, 124 machines, 0 unserved |
| Dune live (tier 4, R 0.25, default recipes) | high-volume logistics | feasible, 115 machines; three localisation variants measured |
| Rocky Desert (RIP + Rotor, Advanced Steel) | local adjacency | feasible; Blueprint Designer not owned at tier 3 (reported) |
| Rocky locked expansion | locked infrastructure | feasible; locked complexes unmoved |
| Grass Fields oil (tier 5, Plastic) | fluids, by-products | **refused by name**: no refinery module in the library |
| Aluminium, power, recycling | | not run: no module types (proposed future cases) |

These factories are test declarations made for this note (district anchors
from the bundles, sockets within a radius, a tier, a goal mix), not plans
Greg has made.

## 7. Decisions made during implementation

All are Claude's reading, listed in A21.3: package placement and import rule,
the three records, the `proportional` flow allocation, whole-machine rule,
lane marks, the `local_first` split, prototype constants as policy, the
objective profile as declared rather than recommended, floor pitch and port
assumptions, the library's location, the terrain module's location,
`building_recipe_owned`, and not committing the PNGs.

## 8. Limitations and open questions

See A21.6 ("Not done") and A21.9.
