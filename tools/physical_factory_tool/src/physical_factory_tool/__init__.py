"""Physical factory engineering (site-planner reframe A21).

Turns an authoritative production plan (as `physical-inputs/1`) and the
versioned world into complexes of construction modules placed on terrain,
with factory-scale logistics corridors, refined jointly, and reported as
`physical-plan/1`. Imports no production package: production arrives as data,
so native plans, declared inputs and external graphs are treated alike.
Cross-package orchestration is `tools/physical_factory_run.py`.
"""
from .contracts import INPUTS_SCHEMA, PLAN_SCHEMA, PhysicalInputError, parse_inputs  # noqa: F401  (re-exported)
