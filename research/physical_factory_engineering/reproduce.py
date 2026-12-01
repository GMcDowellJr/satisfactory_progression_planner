#!/usr/bin/env python3
"""Re-run the 2026-11-30 Dune Desert physical-engineering prototype from repo data.

Research scratch (docs/ARCHITECTURE.md §7: research/ breaks repo rules on
purpose and nothing in tools/ imports it). It exists to answer two questions
the handoff left open, and to close one export defect:

1. Is the missing archive `satisfactory_progression_planner_revised_foot_topology(1).zip`
   needed? The prototype reads four things from it: the build-502094 height,
   provenance and water-quality rasters plus `world_resource_nodes.json`. The
   repository carries all four (`planning_data/world/spatial/heightmap_build_502094/`,
   `planning_data/world/source_snapshots/build_502094/`). This runner points
   the prototype's loader at them instead of at the ZIP.
2. Do the archived results reproduce? It runs the seven scripts in the
   handoff's dependency order in a disposable work directory and compares
   every archived CSV against the rerun, numerically.
3. The export defect (handoff REPRODUCIBILITY.md, "Critical output
   distinction"): `dune_corridor_revised.py` selects `baseline` and then
   exports the best RELOCATED candidate under the `dune_revised_*` names. This
   runner appends an export of the selected candidate itself
   (`dune_incumbent_{towers,lanes,connections,metrics}.csv`), every row
   carrying `candidate_id`, so layout, lanes, connections and metrics name the
   same configuration.

The original scripts are preserved byte for byte as `handoff/prototype/*.py.txt`
(renamed so the repository's LF-writer guard and importers never treat them as
repo Python; they hard-code /mnt/data and write CRLF CSVs). Only the working
copies are patched, and only in three places: the /mnt/data path, the ZIP
loader, and the appended incumbent export.

Needs numpy, scipy, pandas, matplotlib and scikit-image (the prototype's own
dependencies; not the repo's dev group). Measured 2026-12-01 in a cloud
container with numpy 2.4.6, scipy 1.17.1, pandas 3.1.2, matplotlib 3.11.2,
scikit-image 0.26.0: the whole chain runs in about 80 s and every archived CSV
reproduces to <= 2.4e-16 relative difference (last-digit float formatting).

    python research/physical_factory_engineering/reproduce.py WORKDIR
"""
from __future__ import annotations

import argparse
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
HANDOFF = HERE / "handoff"
CHAIN = ("dune_corridor_solver", "dune_assign", "dune_tower_solver", "dune_flow_optimize",
         "dune_flexible_optimize", "dune_lane_study", "dune_corridor_revised")

ZIP_LOADER = ("with zipfile.ZipFile(ZIP) as f:\n"
              " def read(s):return f.read(next(n for n in f.namelist() if n.endswith(s)))")
REPO_LOADER = ("if True:\n"
               " def read(s):\n"
               "  p={'world_resource_nodes.json':REPO/'planning_data/world/source_snapshots/"
               "build_502094/world_resource_nodes.json'}.get(s) or REPO/'planning_data/world/spatial'/s\n"
               "  return p.read_bytes()")

#: Appended to the working copy of dune_corridor_revised.py. `results[0]` is the
#: baseline (the unrelocated dune_flexible_mixed placement); `best` is the
#: candidate the script's own selection rule picked. Both are exported only if
#: they are the same candidate, which is the point: one candidate per export.
INCUMBENT_EXPORT = r'''
# --- appended by research/physical_factory_engineering/reproduce.py ---------
sel_label,sel_p,sel_net,sel_m=best
assert sel_label==results[0][0]=='baseline', ('selection changed', sel_label)
loads_,widths_,paths_,foot_=sel_net
with open(P/'dune_incumbent_metrics.csv','w',newline='') as fh:
    import csv as _csv;w_=_csv.writer(fh,lineterminator='\n');w_.writerow(['candidate_id',*sel_m]);w_.writerow([sel_label,*sel_m.values()])
rows_=[]
for i,r in enumerate(D.itertuples()):
    x,y,w,h,top,rel,sup,mx=sel_p[i];cols=int(w*h/16) if mods[i] else 0
    rows_.append(dict(candidate_id=sel_label,complex=r.complex,contents=r.contents,machines=r.machines,east_m=int(X0+x*8),north_m=int(Y0+y*8),east_F=int(w),north_F=int(h),columns=cols,max_floors=math.ceil(mods[i]/cols) if cols else 1,platform_top_m=top,relief_m=round(rel,2),mean_support_m=round(sup,2)))
pd.DataFrame(rows_).to_csv(P/'dune_incumbent_towers.csv',index=False,lineterminator='\n')
pd.DataFrame([dict(candidate_id=sel_label,east1=X0+a[0]*8+4,north1=Y0+a[1]*8+4,east2=X0+b[0]*8+4,north2=Y0+b[1]*8+4,slots=v,width_F=math.ceil(v/3),strip_tiles=json.dumps(sorted(widths_[a,b]),default=int)) for (a,b),v in loads_.items()]).to_csv(P/'dune_incumbent_lanes.csv',index=False,lineterminator='\n')
pd.DataFrame([dict(candidate_id=sel_label,source=s,destination=t,items_min=q,raw=raw,access=bool(path),corridor_m=(len(path)-1)*8 if path else None) for s,t,q,raw,path in paths_]).to_csv(P/'dune_incumbent_connections.csv',index=False,lineterminator='\n')
# the reserved primary-lane tiles the network() step costs prefer (an input to
# the baseline network; the engine regression needs the same reservation)
with open(P/'dune_incumbent_reserved_tiles.json','w',newline='\n') as fh:
    json.dump(sorted([int(x),int(y)] for y,x in zip(*np.where(reserve))),fh)
print('incumbent exported',sel_label,sel_m,flush=True)
'''


def prepare(work: pathlib.Path) -> None:
    if work.exists() and any(work.iterdir()):
        raise SystemExit(f"{work} is not empty; use a fresh directory (the chain overwrites)")
    work.mkdir(parents=True, exist_ok=True)
    # Seeds with no generator in the archive (REPRODUCIBILITY.md): the terrain
    # bank seed and the earlier flat study's flow table.
    shutil.copy2(HANDOFF / "prototype" / "dune_terrain_banks.json", work)
    shutil.copy2(HANDOFF / "earlier_flat_layout" / "steel_overhead_belts.csv", work)
    for name in CHAIN:
        src = (HANDOFF / "prototype" / f"{name}.py.txt").read_text(encoding="utf-8")
        src = src.replace("/mnt/data", work.as_posix())
        if name == "dune_corridor_solver":
            if ZIP_LOADER not in src:
                raise SystemExit("corridor solver loader not found; archive changed?")
            src = src.replace(ZIP_LOADER, f"REPO=Path({REPO.as_posix()!r})\n" + REPO_LOADER)
        if name == "dune_corridor_revised":
            src += INCUMBENT_EXPORT
        (work / f"{name}.py").write_text(src, encoding="utf-8", newline="\n")


def run(work: pathlib.Path, python: str) -> None:
    for name in CHAIN:
        print(f"== {name}", flush=True)
        log = work / f"{name}.log"
        with log.open("w", encoding="utf-8", newline="\n") as fh:
            done = subprocess.run([python, "-I", f"{name}.py"], cwd=work, stdout=fh,
                                  stderr=subprocess.STDOUT)
        if done.returncode:
            raise SystemExit(f"{name} failed ({done.returncode}); see {log}")


def compare(work: pathlib.Path) -> int:
    import numpy as np
    import pandas as pd
    worst_all = 0.0
    failures = 0
    for f in sorted((HANDOFF / "prototype").glob("*.csv")):
        rerun = work / f.name
        if not rerun.exists():
            print(f"{f.name:40s} not regenerated (seed input, no generator in archive)")
            continue
        a, b = pd.read_csv(f), pd.read_csv(rerun)
        if a.shape != b.shape or list(a.columns) != list(b.columns):
            print(f"{f.name:40s} SHAPE {a.shape} vs {b.shape}")
            failures += 1
            continue
        worst = 0.0
        for col in a.columns:
            if pd.api.types.is_numeric_dtype(a[col]) and pd.api.types.is_numeric_dtype(b[col]):
                x, y = a[col].to_numpy(float), b[col].to_numpy(float)
                if len(x):
                    worst = max(worst, float(np.nanmax(np.abs(x - y) / np.maximum(1, np.abs(x)))))
            elif not (a[col].astype(str) == b[col].astype(str)).all():
                print(f"{f.name:40s} text column {col} differs")
                failures += 1
        worst_all = max(worst_all, worst)
        print(f"{f.name:40s} max relative difference {worst:.2e}")
    print(f"worst {worst_all:.2e}; failures {failures}")
    return 1 if failures or worst_all > 1e-9 else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("workdir", type=pathlib.Path)
    ap.add_argument("--python", default=sys.executable,
                    help="interpreter with the prototype's dependencies")
    args = ap.parse_args(argv)
    prepare(args.workdir)
    run(args.workdir, args.python)
    return compare(args.workdir)


if __name__ == "__main__":
    sys.exit(main())
