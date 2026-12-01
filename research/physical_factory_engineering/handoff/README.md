# Physical Factory Engineering — session handoff

30 November 2026 · Reference repository: https://github.com/GMcDowellJr/satisfactory_progression_planner

**Purpose:** preserve the experiments, decisions, negative results and implementation direction from the Dune Desert terrain-aware factory design session. This is a research snapshot, not a production-ready planner or an in-game construction blueprint.

## Start here

1. `docs/ENGINEERING_HANDOFF.md` — decision history, baseline and next experiment.
2. `docs/INTEGRATION_CONTRACTS.md` — proposed reusable subsystem interfaces and tests.
3. `docs/REPRODUCIBILITY.md` — script dependencies, output provenance and known gaps.
4. `prototype/dune_revised_corridors.png` — latest comparative map; left is preferred baseline.
5. `prototype/dune_flexible_mixed.csv` — preferred production coordinates, **filter machines > 0**. The storage rows are obsolete for placement purposes.
6. `prototype/dune_revised_metrics.csv` — latest comparison; `baseline` is preferred. The other `dune_revised_*` coordinate/lane/connection CSVs describe a relocated alternative, NOT the baseline.

## Contents

- `prototype/`: original Dune Desert scripts and saved CSV/JSON/PNG outputs, preserved unchanged.
- `earlier_flat_layout/`: earlier horizontal bank, foundation and elevated routing studies; historical reference, not current constraints.
- `reference_inputs/`: exact uploaded repository snapshot (including terrain raster) plus six biome grouping archives.
- `docs/`: durable engineering narrative, proposed contracts, reproducibility and static audit.
- `manifest.csv`: SHA-256 hashes and sizes for all packaged files except itself.

No GitHub modifications were made. Prefer integration with the existing repository rather than a second production solver. The scripts have not been fully rerun during packaging.
