# Construction modules (site-planner reframe A21)

`construction_modules.csv` is the physical engine's module library: what one
construction module holds and how much ground it takes. It is planning
vocabulary, not game reference data, so it lives here and not under
`game/reference/`.

| Column | Meaning |
|---|---|
| `module_type_id` | stable id |
| `building_id` | the producer building (`gamedata` producer class) the module holds |
| `machines_per_module` | machines on ONE floor of the module |
| `footprint_east_F`, `footprint_north_F` | ground footprint in 8 m foundations, unrotated |
| `stackable` | whether modules stack into floors (a direct placement does not) |
| `floor_pitch_m` | vertical pitch between floors; blank = not verified (the engine then takes it from the policy as a declared assumption) |
| `unlock_recipe_id` | the building recipe that must be owned to build this module (blank: none beyond the producer) |
| `capacity_status` | `user_tested`, `prototype_assumption` or `verified` |
| `geometry_status`, `ports_status` | `unverified` until machine positions, ports and clearances are measured in game |

The first four rows are Greg's in-game Mk.1 blueprint counts (12 smelters,
8 constructors, 3 foundries, 3 assemblers per 4x4 F floor), recorded in the
2026-11-30 handoff. They are capacities, not verified geometry: port positions,
floor pitch and stacking clearances are unknown, and the engine reports them as
unverified, never as passed. Three floors is not a limit, and neither is the
eight that the research searched. Height is a policy input.

A producer building with no row here (refinery, blender, packager, ...) is
refused by name when the engine meets it. Nothing invents a footprint.
