# Proposed reusable integration contracts

These are design proposals, not audited repository APIs. Reconcile against existing build_surface_tool, satisfactory_route_tool, progression and neighborhood models before implementing. Do not duplicate authoritative recipe calculations. Use versioned JSON/CSV interchange with explicit units, stable IDs and provenance; schema validation before optimization.

| Component | Input contract | Output contract |
|---|---|---|
| World adapter | world build ID, coordinate transform, ROI, height/provenance/water layers, node overrides | normalized terrain samples, node IDs, masks, grid origin and resolution |
| Resource planner | world profile, extraction technology, node allocations | resource supply limits per node, site ingress points |
| Production adapter | authoritative recipe graph, global R/P/E, technology, phase, storage and PA scenarios | process IDs, recipes, machine counts/clocks, material edges by scenario, resource allocations, uncertainty flags |
| Construction library | module definitions, unlocked technology | dimensions, machine slots, port positions/orientations/capacities, stacking compatibility, geometry/access constraints |
| Terrain analyzer | normalized terrain, footprint classes | slope, curvature, local relief, morphological classification, exclusion layers |
| Buildability | footprint dimensions, rotations, relief/support rules, masks | candidate pose IDs, ground footprint, top elevation, support and relief, provenance flags |
| Functional grouping | process graph, modules, scenarios | candidate complexes with conserved machine allocation and flow assignments, internal/external edges |
| Module arrangement | complex, module library, floor pitch and ports | per-module 3D pose, recipe, active slots, transfer allocations, capacity flags |
| Placement | groups, buildable poses, existing/locked structures | complex poses, occupied volumes, future reserves |
| Corridor planner | poses, material demands, resource ports, width-dependent terrain profile | network nodes/edges, footprint tiles, assigned connections, per-scenario reserved capacity, unserved demands |
| Joint optimizer | incumbent layout, candidate moves, objective profile | feasible improved incumbent, alternatives, metric vector, rejected move log |
| Construction scheduler | progression, current state, selected plan | ordered build/retrofit tasks, unlocked prerequisites, temporary recipes, locked/reserved positions |
| Detailed router (later) | exact ports, corridor reservations, game geometry | belts/lifts/splitters/mergers/pipes and verified capacity/collision results |

## Suggested canonical entities

- `WorldProfile`: build_id, source digest, coordinate convention, grid origin_m, tile_size_m, terrain layers, node overrides (purity and randomization distinct from node location).
- `RunProfile`: recipe_cost, power, elevator multipliers; immutable for a run. `TechnologyProfile`: unlocked recipes, miner/belt/pipe/blueprint marks per progression milestone.
- `ProductionGraph`: process records with recipe_id, machine_type, active_count, clock, inputs/outputs in items/min or m³/min; flow records source/destination/material/scenario/rate. Separate peak envelopes from simultaneous scenarios; conservation check per scenario. Explicit inventory/overflow/byproduct edges. Graph may be imported from Satisfactory Modeler via a validated adapter.
- `ConstructionModule`: id, width/length/height_m, slot coordinates/types, port list with material/transport class and max rate, permitted rotations, stacking anchors, clearance volumes, unlock requirements. User-tested capacity is distinct from verified port geometry.
- `Complex`: id, module instances, process allocation, column/floor assignment, pose, base footprint, top elevation, lock state, expansion reservations.
- `Corridor`: id, segment endpoints in grid coordinates, width_F, allowed levels and transport modes, full footprint tiles, per-scenario lane slots, junction reserves, elevation/support statistics, locked status. Distinguish nominal capacity from verified hardware fit.
- `FactoryState`: built/planned/reserved status, locked positions, existing infrastructure, remaining demands, available recipes, revision ID.
- `SolveResult`: input digest, solver version, seed, objective weights/normalization, constraints, metric vector with units, feasibility checks, failure reasons, incumbent and alternatives.

## Objectives and solver strategy

Hard: conservation and capacity in each simultaneous scenario; resource availability; geometry/nonoverlap; grid and rotation; user-locked structures; unlocks; strict exclusions/relief where specified. Soft: resource ingress and inter-complex corridor flow×distance, internal 3D flow×distance, corridor footprint and congestion, support/terrain disruption, ground area, height, module fragmentation, expansion opportunity, rebuild effort. Normalize objective terms, publish individual metrics and compare Pareto alternatives. Avoid treating intra-complex motion as free. Separate distance proxies from true belt length. Localize throughput-expanding processes where transport savings outweigh extra modules/risers/power and reduce congestion; item expansion ratio is only a heuristic and cannot compare liquids with solids directly.

Recommended solve loop: production graph → provisional grouping/geometry → terrain candidate inventory → initial placement → shared corridor reservations → local joint refinement of groups/poses/floors/corridors → progressive construction schedule. Re-run around locked buildings; do not force entire factory to be repositioned. Allow horizontal, folded, vertical and mixed-recipe modules as alternatives. Use width-dependent terrain restrictions for logistics; reserve infrastructure before individual routing, but keep unbuilt corridors movable. Storage is a local accessory by default.

## Implementation roadmap and acceptance tests

1. Audit repository interfaces and freeze canonical units/coordinate transforms. Verify actual grid origin and heightfield decoder against known in-game points.
2. Extract terrain/buildability code from prototype globals into pure functions with configurable ROI. Tests: flat plane, slope, ridge, valley, missing/water/node masks, rotations, exact rectangle extent; compare brute-force reference on small raster. Distinguish connected footprint union from continuous route feasibility.
3. Module library: tested Mk1 capacities; verify actual dimensions/ports/stacking, later Mk2/Mk3. Check count conservation, partial modules, rotations and stacking. Keep floor pitch configurable.
4. Production adapter: no duplicate recipe solver; validate exact rounding, simultaneous flows, belt limits and scenario consistency. Fix Wire issue and resource node allocation before build-ready planning.
5. Reusable placement/grouping solver: compare centralized vs local and mixed architectures, use seeded search, preserve incumbent; record failures as heuristic failure not infeasibility proof.
6. Corridor model: test full-width occupancy, capacity by scenario, junction collisions, disconnected ports, width-dependent terrain, path sharing and fixed structures. Export both chosen and alternative networks.
7. Joint local optimizer: re-evaluate network for each accepted move; include internal floor costs. Regression: latest Dune baseline should not worsen on same objective unless explicit trade-off selected.
8. Progressive construction and retrofit: existing geometry stays fixed unless explicitly unlocked; preserve feasibility during transition; plan temporary-to-final recipes and expansion.
9. Detailed routing deferred until physical ports and production flows verified.

Regression matrix: Dune Desert steel current reference; Grass Fields Phase 1 small factory; Rocky Desert steel district; Northern Forest fragmented terrain; Gold Coast oil and fluids/byproducts; aluminum recycling; repetitive power plants; locked factory expansion. Use included biome bundles as candidate inputs, not verified outputs of this new physical planner. Keep Dune parameters out of general-purpose core. No code in main repo changed during this session.
