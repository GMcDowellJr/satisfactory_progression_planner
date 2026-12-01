# Reproducibility and provenance

Original scripts and results are retained byte-for-byte. The scripts are exploratory, hardcode `/mnt/data`, use textual `exec` slices of earlier scripts, and assume upstream artifacts exist. They are not a clean installable package. Do not run them blindly over the only copy of the archived results. Use a disposable work directory, copy `prototype/*` and the exact repository ZIP from `reference_inputs` there, and replace the literal `/mnt/data` path in working copies of the scripts with that directory (or mount a disposable directory at `/mnt/data`). The archive filename including `(1)` is required by the original loader. Python dependencies observed: numpy, scipy, pandas, matplotlib, scikit-image; earlier flat routing also uses numba. Python/package versions for original runs are not pinned. Some searches may be expensive; exact reproducibility across versions is not established.

## Dependency and execution order

| Script | Inputs / upstream artifacts | Outputs |
|---|---|---|
| dune_corridor_solver.py | repository ZIP: build_502094 height/provenance/water raster and world_resource_nodes.json | morphology, corridor inventory, matrix, summary, example packing |
| dune_assign.py | corridor loader prefix; dune_terrain_banks.json (saved seed/edges) | platform assignment |
| dune_tower_solver.py | assign prefix, saved earlier data | tower placement/comparison |
| dune_flow_optimize.py | assign prefix, tower placement/production edges | flow placement, links, maps |
| dune_flexible_optimize.py | assign prefix, flow placement and links | product/localized/mixed variants |
| dune_lane_study.py | corridor loader prefix, mixed placements/links, raw ingress | lane segments/connections, floor assignments/comparison |
| dune_corridor_revised.py | assign prefix, mixed placements/links, flow ingress, floor comparison, previous lane segments | comparison of baseline and reserved/warm alternatives |

Original generator for initial `dune_terrain_banks.json` and initial topography/terrain placement is not present; preserved outputs are sufficient as seed inputs for downstream scripts. Earlier flat routing `compact.py` and `rerun_capacity.py` depend on absent `layout_opt.py`, `route_layout.py`, and `routed_alternatives.json`; retained as historical partial sources, not independently runnable. The original script for final trimmed foundation grid is not present. No claim of full reproduction from first principles.

## Critical output distinction

`dune_corridor_revised.py` selects baseline in its scoring step but intentionally exports the best *relocated* candidate in the `dune_revised_towers/lanes/connections.csv` files. Baseline production positions are in `dune_flexible_mixed.csv` (machines > 0); baseline corridor map is the left panel of `dune_revised_corridors.png`. To export the actual baseline network, adapt the final output block to unpack `results[0]` instead of `relocated` and use distinct output names. Baseline metrics are preserved in `dune_revised_metrics.csv`. The original files should remain untouched.

## Validation scope

Packaging checks syntax and saved artifact consistency, not a rerun of computational optimization or physical verification. See STATIC_AUDIT.md and manifest.csv. No GitHub write or live repo reconciliation performed. The exact original uploaded archive is included so terrain provenance and prior work are not lost. Historical charts/metrics use different objectives and inclusion rules; avoid direct comparisons except when evaluation methods match.
