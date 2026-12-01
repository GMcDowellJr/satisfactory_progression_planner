# AGENTS.md

Instructions for coding agents working in this repository. Read this first,
then `docs/ARCHITECTURE.md` (the current specification: tracks, layers,
calculation authority, approved exceptions), then the governing decision it
names for whatever you are about to touch.

## What this repo is

A Satisfactory **world-analysis and progression planner**, not a machine-count
calculator. Production solving is a subordinate capability; the product lives
above it (scenario modifiers, Project Assembly pacing, unlock awareness, stock
and power accounting, site portfolios). Three tracks share one core: site
portfolio, run planner (demand side) and factory planner (supply side). See
`docs/ARCHITECTURE.md`; `planning_data/ARCHITECTURE.md` covers the data layout.

Build **502094 / Satisfactory 1.2.4.0** is the default-world *test fixture*,
not the architecture. Don't write anything that only works for that map.

## Layout

    planning_data/          canonical data; its own manifest.csv
      game/reference/       build-pinned game facts (items, recipes, buildings, unlocks)
      world/                versioned world extraction (sockets, terrain, POIs)
      planning/             planner model, plans, strategies, playthrough state
      analysis/             derived analyses; analysis/derived/ is gitignored
    tools/
      production_adapter/   the only seam to the solver; gamedata.py is the ONLY
                            code that knows CSV filenames/columns (AST-enforced)
      realization/          buses, residuals, realize(); may not become a solver
      progression/          unlocks, stock pass, power, schedule, lag, pool
      busmodel/             the oracle: reproduces published tables, checks realization
      demand_expansion/     quantity datasets (declared routes, exact fractions)
      phases/phase<N>.py    phase declarations (data, not logic)
      site_planner_web/     picker/index pages + Pyodide worker running this Python
      *.py at tools/ root   cross-package joints/CLIs: portfolio_run, factory_run, run_plan,
                            neighborhoods,
                            production_cli, goal_run, rate_sheet, chain_view,
                            storage_view, regenerate_manifests, ...; deprecated:
                            phase_run, district_run, site_card (CLI)
      build_surface_tool/, corridor_tool/, multisurface_tool/,
      satisfactory_route_tool/, world_viewer/   world-analysis tools (spatial)
      physical_factory_tool/  physical factory engineering (reframe A21): modules,
                            grouping, placement, corridors, joint refinement; imports
                            build_surface_tool only; joint: physical_factory_run.py
    scripts/                orchestration wrappers for the spatial tools
    tests/                  cross-package tests + conftest that wires sys.path
    docs/ARCHITECTURE.md    the current specification (corrected in place)
    docs/decisions/         decision records (immutable, amended forward);
                            README.md indexes current vs archived
    docs/plans/, docs/product/  archived proposals (historical evidence)
    research/               scratch that breaks repo rules on purpose; never imported
    Claude outputs/         agent-session artefacts (design notes, handoffs)

## Running things

Python 3.11+, managed with `uv`. The repo is **not installed**
(`[tool.uv] package = false`); `tests/conftest.py` and each package's own
conftest put the `src/` trees on `sys.path`.

    uv run pytest -q                                   # full suite (~10 s)
    uv run pytest tests/test_goal_run.py               # one file
    uv run python tools/phase_run.py --phase 2 --anchor-rate 3
    uv run python tools/goal_run.py ...
    python tools/regenerate_manifests.py               # --check (default)

Baseline on a clean clone, cloud container, 2026-11-17 (after reconciliation
R3): **1444 passed, 1 skipped**. Don't quote a suite count you didn't collect. `@parametrize`
cases count separately, and predictions have been wrong before.

`pytest` only collects the `testpaths` in `pyproject.toml`: `tests/`,
`tools/production_adapter/tests`, `tools/realization/tests`,
`tools/busmodel/tests`. The spatial tools' `tests/` dirs are **not** in the
default run.

## Hard rules

### Import boundaries are tests, not docstrings

Layers import downward only. Each boundary is asserted by an AST-scanning test.
If one fails, your design is wrong. Don't fix it by editing the test.

- `realization` may import `production_adapter.contracts` and `.gamedata`
  only. Never `.backend`, `.lp_backend`, `.analysis`, or scipy
  (`tools/realization/tests/test_import_boundary.py`).
- `progression` may import `production_adapter.contracts/.gamedata/.scenario`.
  Only `progression/stock.py` may import `realization.contracts`, and
  `__init__` must not eagerly import `stock`
  (`tests/test_progression_import_boundary.py`).
- `busmodel` opens no files and may not import `realization.buses`,
  `.residual`, or `.realize`. An oracle that can reach the code it checks is not
  an oracle (`tools/busmodel/tests/test_busmodel_import_boundary.py`).
- Nothing in `production_adapter` imports upward.
- A joint above several packages goes at `tools/` root (like `goal_run.py`),
  never inside one of them.

### One loader

`production_adapter/gamedata.py` is the only code that knows CSV filenames and
column names. Don't read `planning_data/game/reference/*.csv` anywhere else. Go
through `gamedata.load(repo_root)` or one of its typed row loaders.
`tests/test_one_loader.py` enforces it over `tools/`; its two exceptions carry
reasons (docs/ARCHITECTURE.md §7). `gamedata` reads; meaning (tiers, pool,
ledgers) stays in `progression`.

### Canonical data is not scenario data

Don't write challenge-run settings (input multipliers, power multipliers,
Project Assembly multipliers) into reference tables. Scenario modifiers are
applied at runtime by `production_adapter.scenario`.

### Layers report; they don't choose

Many modules are guarded against making decisions nobody made: no `min`, `max`,
`sorted` or ranking in the driver, no machine count derived inside the stock
pass, no default for `power_statistic`, no parsing English prose into a tier
mapping. When a value would need a choice, take it as a declared input or
refuse by name. Don't pick a plausible default. Guardrail tests in
`tests/test_goal_run.py`, `tests/test_progression_*` and the realization tests
enforce this.

### Refuse, don't guess

Ambiguous or unresolvable inputs (an unknown item, a display name matching zero
or several rows, a half-supplied optional pair) raise a named error or show up
in an `unresolved` list. Don't coerce them silently.

## Tests

- **Test file basenames must be unique across all `testpaths`.** There is no
  `__init__.py`, so a duplicate basename breaks the whole collection. Before
  adding a test file, check all four dirs.
- A conftest must not rely on another conftest having run. Check a new test
  both in the full suite and on its own
  (`uv run pytest tests/test_x.py`).
- Guardrail tests should be mutation-checked: break the property once, see
  the test fail, and restore it.
- Don't skip, xfail or delete a test to get green. A test that pins a known
  data gap and "deletes itself when the data closes it" is intentional.

## Manifests

Two integrity manifests: `REPO_MANIFEST.csv` (repo-relative) and
`planning_data/manifest.csv` (relative to `planning_data/`). Both are
`path,bytes,sha256`, sorted, with CRLF line endings. They hash **content as git
stores it** (2026-10-19): text is read with CRLF as LF, so a stale CRLF checkout
cannot drift them; `-text`/`binary` paths in `.gitattributes`, and files with a
NUL in their first 8000 bytes, are hashed byte for byte. The scope is declared in `tools/regenerate_manifests.py`. At the repo
root, only the files listed in `root_files` are covered.

- Convention: every content commit is followed by a separate
  `Regenerate manifests` commit (`python tools/regenerate_manifests.py --write`).
- `.gitattributes` makes a fresh checkout's bytes the same on every platform
  (a checkout older than the file can keep CRLF; the manifests no longer care). Text
  is LF in the index and in the working copy, and the two manifests are
  `-text` so their CRLF is stored as written. `--check` on a fresh clone is
  in sync anywhere, and `--write` is safe from a container.
- **Every Python writer pins LF**, and `tests/test_writers_emit_lf.py`
  checks this from the source of `scripts/`, `tools/` and `research/`:
  - `csv.writer` / `csv.DictWriter` and `to_csv`: `lineterminator="\n"`
  - `write_text`: `newline="\n"`
  - text-mode `open`: `newline="\n"`, or `newline=""` under a csv writer

  The defaults would write CRLF: csv on every OS, the rest on Windows. Git
  stores LF on commit, but leaves the CRLF file on disk and reports it as
  clean, so a manifest written at that point hashes bytes no clone will have.
  If something outside that test (an editor, another tool) leaves a file
  CRLF, commit it, then delete the file and `git checkout -- <file>` before
  running `--write`.
- Adding a directory or a root-level file to the integrity baseline means
  changing the scope in `regenerate_manifests.py`. Do that on purpose, never
  as a side effect.

## Decision records and docs

- `docs/ARCHITECTURE.md` is the one current specification. Records that
  `docs/decisions/README.md` lists as **archived** are historical evidence:
  cite them for why, not as current requirements (reframe A15.2, Greg
  2026-11-17).
- `docs/decisions/*.md` are **immutable decision records, amended forward**.
  Never rewrite a past section. Add an amendment
  (`## Amendment N — <date>. <title>`, with `AN.1` sub-sections) and supersede
  explicitly. New architecture and product amendments go in
  `site_planner_reframe.md` (A15 onward), and commit subjects cite them. The
  crossover record's A1–A36 are archived; older commits cite them by number.
- Design notes (for example in `Claude outputs/`) are current-state and may
  be corrected in place.
- Every figure should say where and when it was measured (machine, date,
  commit) and be **run**, not derived as "prior figure plus a delta". Separate
  measured values from predicted ones.
- Greg makes decisions. Record them as "decided by Greg, <date>". Propose
  options; don't settle open design questions on your own.

## Commits

- Subject: imperative, names the layer and cites the amendment when there is
  one, e.g. `Phase declaration module + phase_run CLI; ... (crossover A22)`.
- Body: what changed per file, then the measured test result and where it ran
  (`Container: 925 passed, 1 skipped.`).
- When a commit fixes an earlier one, fix forward and name the earlier commit.
  Don't rewrite pushed history.
- Commit message drafts (`COMMIT_MSG*.txt`) are gitignored scratch. Pass one
  with `git commit -F` and then delete it.
- Before you describe an edit as done, check the exit status of the script
  that made it. A heredoc can die halfway through and still leave a plausible
  file behind.

## Style

Match the surrounding code. Docstrings are dense and explain *why* a
constraint exists and which decision set it, citing the section or amendment
(for example `§8.1`, `A20`). Use frozen dataclasses and typed contracts, and
`from __future__ import annotations`. No new runtime dependencies at the root:
the `dev` group is `pytest`, `numpy`, `scipy`, and each addition there is
justified in a comment.
