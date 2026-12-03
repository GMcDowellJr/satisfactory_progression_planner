# Physical factory engineering: usage

Governing record: site-planner reframe **A21** (`docs/decisions/site_planner_reframe.md`).
Reconciliation of the 2026-11-30 research: `reconciliation.md`.

## What it does

```
factory-plan/1 ──┐                                 ┌── physical-plan/1 (JSON)
                 ├─ physical_factory_run.py ──────►│
physical-declarations/1 ─┘      │                  └── plan-view SVG
                                ▼
                       physical-inputs/1 ─► physical_factory_tool
                                             balance per state → grouping → modules
                                             → floors → footprints on terrain → placement
                                             → corridors → joint refinement
```

A hand-written `physical-inputs/1`, or a future external adapter, enters at
the same point as the native path.

## Run it

From a factory plan:

    uv run python tools/factory_run.py --inputs factory.json --export plan.json
    uv run python tools/physical_factory_run.py --factory-plan plan.json \
        --declarations decl.json --write-inputs physical-inputs.json \
        --export physical.json --svg physical.svg

A `physical-declarations/1` document needs every key:

```json
{"schema": "physical-declarations/1", "label": "my factory",
 "world_extract_id": "world_502094",
 "grid": {"origin_east_m": 0.0, "origin_north_m": 0.0, "foundation_m": 8.0, "orientation_deg": 0.0},
 "region": {"east_min_m": -2904, "east_max_m": -2456, "north_min_m": 104, "north_max_m": 648},
 "flow_allocation": "proportional", "lanes_per_foundation": 3,
 "grouping": null, "locked": [], "reserved_tiles": [], "seed": 7,
 "policy": "planning_data/analysis/policies/physical_factory_v1.json",
 "module_library": "planning_data/planning/model/construction/construction_modules.csv"}
```

The region's edges must lie on the foundation grid. `grouping: null` means
one complex per process. A declared grouping looks like this:

```json
{"split_flow_rule": "local_first",
 "groups": [{"complex_id": "RIP + screws",
             "members": [{"process_id": "Recipe_Alternate_ReinforcedIronPlate_1_C", "machine_equivalents": 10.6667},
                         {"process_id": "Recipe_Alternate_Screw_2_C", "machine_equivalents": 3.2}]}]}
```

Every process's equivalents must be allocated exactly. Use
`physical_factory_tool.grouping.localize` and `merge` to build variants.

Built infrastructure is declared as `locked` entries,
`{"complex_id", "x", "y", "east_F", "north_F"}` in region tiles. Locked
complexes never move.

From declared inputs, with a start layout (the Dune regression):

    uv run python tools/physical_factory_run.py \
        --inputs tests/fixtures/physical/dune_prototype_inputs.json \
        --layout tests/fixtures/physical/dune_prototype_layout.json --export dune.json

`--refine-rounds 0` evaluates a layout without moving anything.

## Reading the result

- `incumbent.metrics`: every metric on its own. These are throughput-weighted
  transport and ingress (envelope and per state), corridor length, primary
  and wide length, tiles, max lanes, capacity use, shared edges, junction
  tiles, production foundations, floor index, max floors, support and relief.
- `incumbent.objective`: the policy's declared profile (`policy.objective`
  in the record names its terms and units).
- `alternatives`: non-dominated candidates over the policy's Pareto metrics.
- `log.rejected`: every move tried and why it was not taken.
- `grouping.production_change_required`: the grouping needs more whole
  machines than the plan. Take it back to the factory planner.
- `construction_requirements`: whether each module type can be built in the
  plan's playthrough.
- `unverified`: what the plan cannot vouch for (module geometry, grid
  origin, collision, corridor detail).

## Change the assumptions

Every weight, bound and assumption is in
`planning_data/analysis/policies/physical_factory_v1.json`. The module
library is `planning_data/planning/model/construction/construction_modules.csv`.
Copy the policy and point `policy` at the copy. Nothing in code holds a
default.

## Research and reproduction

`research/physical_factory_engineering/`:

- `reproduce.py`: reruns the prototype from repository data;
- `make_dune_fixture.py`: writes the regression fixture;
- `reconcile_dune_production.py`: compares the inherited schedule with the
  live planner;
- `generalization.py`: runs the biome cases.
