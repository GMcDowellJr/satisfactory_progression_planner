# Physical factory tool (site-planner reframe A21)

Turns an authoritative production plan plus the versioned world into a
physical factory design:

- functional groups of processes ("complexes");
- complexes built from construction modules (banks, towers, mixed);
- complexes placed on terrain-supported footprints;
- factory-scale logistics corridors routed between them, sized in lanes per
  operating state;
- placement and corridors refined together, keeping the best feasible
  incumbent;
- results reported as `physical-plan/1`, with every metric on its own and the
  non-dominated alternatives.

The engine imports no production package (`tests/test_physical_factory_import_boundary.py`).
Production arrives as `physical-inputs/1`, written by `tools/physical_factory_run.py`
from a `factory-plan/1`, or declared by hand, or by a future external adapter
(SFMD). Terrain comes through `build_surface_tool` (`io.load_world_raster` and
`module_footprints`).

| Module | Role |
|---|---|
| `contracts.py` | `physical-inputs/1` parsing and refusals; `physical-plan/1` name |
| `conservation.py` | per-state material balance (states are alternatives, never summed) |
| `grouping.py` | declared groupings, `per_process` / `localize` / `merge`, conserving flow splits |
| `modules.py` | module library, whole-machine allocations, arrangements within the policy bounds |
| `floors.py` | floor plan and intra-complex movement index (assumed floor pitch, ground ports) |
| `placement.py` | seeded flow-aware placement on footprint candidates; locked complexes fixed |
| `logistics.py` | corridor reservations: lanes, width-dependent terrain, unserved detection |
| `refine.py` | joint refinement, incumbent preservation, rejection log, Pareto set |
| `plan.py` | the pipeline and the `physical-plan/1` record |
| `world.py` | Context from the world manifest, canonical sockets, library and policy |
| `render.py` | plan-view SVG of a record (presentation only) |

Data: `planning_data/planning/model/construction/construction_modules.csv`
(module library) and `planning_data/analysis/policies/physical_factory_v1.json`
(every weight, bound and assumption, including the declared objective).

## Run

    uv run python tools/physical_factory_run.py --factory-plan plan.json \
        --declarations decl.json --export physical.json --svg physical.svg
    uv run python tools/physical_factory_run.py \
        --inputs tests/fixtures/physical/dune_prototype_inputs.json \
        --layout tests/fixtures/physical/dune_prototype_layout.json --export dune.json

Tests: `uv run pytest tests/test_physical_factory_*.py`. Specification:
`docs/ARCHITECTURE.md` and `docs/physical_factory_engineering/`.
