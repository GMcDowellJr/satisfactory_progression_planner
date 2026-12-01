# Static packaging audit

The following checks were executed against preserved files. No optimization was rerun.

- `dune_assign.py`: Python syntax parses.
- `dune_corridor_revised.py`: Python syntax parses.
- `dune_corridor_solver.py`: Python syntax parses.
- `dune_flexible_optimize.py`: Python syntax parses.
- `dune_flow_optimize.py`: Python syntax parses.
- `dune_lane_study.py`: Python syntax parses.
- `dune_tower_solver.py`: Python syntax parses.

- Saved mixed layout: 20 production complexes; 271 machines; 87 modules; 430 production foundations; 472 including old storage.
- Corridor inventory records: 19900.
- Baseline revised metric: 1672 m, 234 corridor tiles, 0 failed connections.
- Lowest saved composite score (internal + 2×ingress + floor index + 300×corridor tiles): baseline.
- Production grid alignment: True.
- Pairwise one-foundation rectangular separation violations: 0 .
- Maximum saved production relief: 7.6 m.

These checks do not establish material balance, terrain collision validity, or detailed routing.
