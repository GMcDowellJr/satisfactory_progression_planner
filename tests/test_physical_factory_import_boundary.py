"""Import boundaries of the physical engine (site-planner reframe A21.2).

`physical_factory_tool` consumes production as DATA (physical-inputs/1), so a
native plan, a declared document and a future external graph (SFMD) are
treated alike, and it can never become a second solver. It may import the
standard library, numpy/scipy and `build_surface_tool` (the terrain engine it
extends), nothing else of the repository. In the other direction, no
production, progression or realization module may import it, and no other
spatial tool either: orchestration is `tools/physical_factory_run.py`.
"""
from __future__ import annotations

import ast
import pathlib

REPO = pathlib.Path(__file__).resolve().parents[1]
ENGINE = REPO / "tools" / "physical_factory_tool" / "src" / "physical_factory_tool"
ALLOWED_THIRD_PARTY = {"numpy", "scipy"}
ALLOWED_REPO = {"build_surface_tool", "physical_factory_tool"}
REPO_PACKAGES = {"production_adapter", "progression", "realization", "busmodel", "demand_expansion",
                 "corridor_tool", "satisfactory_route_tool", "multisurface_tool", "world_viewer",
                 "site_card", "factory_run", "run_plan", "portfolio_run", "goal_run"}


def _imports(path: pathlib.Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name.split(".")[0], node.lineno
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module.split(".")[0], node.lineno


def test_the_engine_imports_no_production_package():
    import sys
    std = set(sys.stdlib_module_names)
    bad = []
    for f in sorted(ENGINE.glob("*.py")):
        for mod, line in _imports(f):
            if mod in std or mod in ALLOWED_THIRD_PARTY or mod in ALLOWED_REPO or mod == "__future__":
                continue
            bad.append(f"{f.name}:{line} imports {mod}")
    assert not bad, bad


def test_build_surface_module_footprints_stays_production_free():
    f = REPO / "tools" / "build_surface_tool" / "src" / "build_surface_tool" / "module_footprints.py"
    assert not {m for m, _ in _imports(f)} & REPO_PACKAGES


def test_nothing_below_the_joint_imports_the_engine():
    offenders = []
    for sub in ("production_adapter", "progression", "realization", "busmodel", "demand_expansion",
                "build_surface_tool", "corridor_tool", "satisfactory_route_tool", "world_viewer",
                "multisurface_tool"):
        for f in sorted((REPO / "tools" / sub).rglob("*.py")):
            if any(m == "physical_factory_tool" for m, _ in _imports(f)):
                offenders.append(str(f.relative_to(REPO)))
    assert not offenders, offenders
