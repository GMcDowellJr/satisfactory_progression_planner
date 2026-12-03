# Physical factory engineering: 2026-11-30 handoff (research)

Background research, preserved. Nothing in `tools/` imports it
(docs/ARCHITECTURE.md §7). The capability it led to is
`tools/physical_factory_tool/` and `tools/physical_factory_run.py`
(site-planner reframe A21). The disposition of each artifact is recorded in
`docs/physical_factory_engineering/reconciliation.md`.

## What is here

| Path | What |
|---|---|
| `handoff/` | The handoff archive `satisfactory_physical_engineering_handoff.zip`, byte for byte, **minus** its 22 PNG renderings (18 MB) and the 50 MB repository snapshot ZIP. `handoff/manifest.csv` is the archive's own manifest and still lists them with their SHA-256. The seven prototype scripts are stored as `*.py.txt`: same bytes, renamed so nothing treats them as repo Python (they hard-code `/mnt/data`, `exec` slices of each other, and write CRLF CSVs) |
| `handoff/reference_inputs/*.zip` | Six biome functional-grouping bundles (Dune Desert, Grass Fields, Northern Forest; each with and without wiki/biome-grid columns). Site-level district and node groupings keyed by legacy `standard_node_*` IDs, not physical layouts |
| `reproduce.py` | Re-runs the prototype chain from repository data in a disposable directory and exports the selected incumbent |
| `incumbent/` | That export: `dune_incumbent_{towers,lanes,connections,metrics}.csv`, every row tagged `candidate_id=baseline` |
| `incumbent/dune_incumbent_reserved_tiles.json` | The 132 reserved primary-lane tiles the prototype's network step prefers (an input to its baseline network) |
| `make_dune_fixture.py` | Writes `tests/fixtures/physical/dune_prototype_{inputs,layout}.json`: the prototype as a declared `physical-inputs/1` |
| `reconcile_dune_production.py` | The inherited schedule against the live factory planner at the handoff's targets; then the engine on that plan, with Screws centralised and localised |
| `generalization.py` | The engine over the biome cases (live plans from `factory_run`) |
| `generalization/` | Their summaries: `summary.csv`, `dune_production_reconciliation.csv`, `dune_reconciled_physical.csv`, and the `_all_pure` variants (the game's node-purity setting "all_pure", `scenario.node_purity` since A22; emulated before it, A21.10, with identical results) |

`.gitattributes` marks `handoff/**` `-text`, so the CRLF CSVs are stored as
delivered and the archive manifest still verifies: 60 of 60 present files
match (checked 2026-12-01).

## The missing repository snapshot is not needed

The prototype reads four things from
`satisfactory_progression_planner_revised_foot_topology(1).zip`: `height.i16.z`,
`prov.u8.z`, `waterq.u8.z` (with `meta.json`) for build 502094, and
`world_resource_nodes.json`. The repository carries all four
(`planning_data/world/spatial/heightmap_build_502094/`,
`planning_data/world/source_snapshots/build_502094/`). With the loader pointed
at them, the whole chain reproduces.

Measured 2026-12-01, cloud container, branch `claude/gallant-carson-84j51v` at
`e1af286`. Numpy 2.4.6, scipy 1.17.1, pandas 3.1.2, matplotlib 3.11.2,
scikit-image 0.26.0 in a separate venv. Run time about 80 s:

- `dune_corridor_summary.csv` and the 19,900-row `dune_corridor_inventory.csv`
  are byte-identical.
- Every other archived CSV matches to at most 2.4e-16 relative difference,
  which is last-digit float formatting. All placements are identical.
- `dune_terrain_banks.{json,csv}` is a seed with no generator in the archive,
  as the handoff said. It is used as input, not regenerated.

## The export defect, confirmed and closed

`dune_corridor_revised.py` selects `baseline` by its own composite rule
(`failed`, then `internal + 2*ingress + floor_index + 300*corridor_tiles`),
then reassigns `label, p, net, m = relocated` before exporting. So
`dune_revised_{towers,lanes,connections}.csv` describe `warm_reserved`, while
the metrics file lists all five. `reproduce.py` appends an export of the
selected candidate (`incumbent/`) and asserts that the selection is still
`baseline`. Its figures, recomputed from the exported rows:

| Metric | Incumbent (`baseline`) |
|---|---:|
| production machines / complexes / foundations | 271 / 20 / 430 F |
| corridor length / unique corridor tiles | 1,672 m / 234 |
| throughput-weighted internal transport | 181,427.185 item·m/min |
| throughput-weighted resource ingress | 28,894.548 item·m/min |
| unserved connections | 0 |

The original `dune_revised_*` files are untouched.

## Run

    python research/physical_factory_engineering/reproduce.py /path/to/empty/dir \
        --python /path/to/venv-with-numpy-scipy-pandas-matplotlib-skimage/bin/python

The exit status is non-zero if any archived CSV fails to reproduce (worse than
1e-9 relative) or if the selection is no longer `baseline`.
