# Proposed extension: module-level three-dimensional architecture

Status: design proposal, not an adopted schema. A21 physical-inputs/1, physical-declarations/1 and physical-plan/1 remain authoritative; A23 corrections apply. Do not modify contracts without a versioned decision and migration plan.

## Entity relationships and ownership

- World context: versioned world extract, canonical socket IDs, coordinate frame, terrain/water/provenance through build_surface_tool. East/North metres, height metres, explicit foundation origin/orientation.
- Production plan: authoritative process/recipe IDs, whole machines, clock, operating states and rate vectors, resource commitments; owned by factory planner. Existing physical-inputs/1 is the boundary.
- Functional complex: logical grouping of process allocations. Conservation and local-first/proportional split rules retained; no assumed contiguous building.
- Production module: stable ID, parent complex, bank allocations, construction-library ID, required unlocks, geometry/clearance envelope and allowed poses. Separate logical grouping from physical arrangement. A module may occupy one slot in a tower or its own terrace.
- Platform/pose: module ID, position x/y/z, orientation, footprint/support, occupied volume, locked state, stage/reservation. Multiple modules may share platform if geometry permits.
- Port: stable ID, owner module/socket/station, local position/orientation, direction, material/carrier and capacity. Transform to world coordinates; unknown port geometry flagged.
- Material demand edge: source/sink port or unresolved endpoint, item ID, per-state rates, production-plan provenance. May split into parallel channels; sum conserved.
- Corridor: reserved 3D spatial envelope, permitted carrier lanes, construction stage; may contain multiple material channels. Sharing is not crossing.
- Transport segment: endpoint IDs and geometry, horizontal/inclined/lift/pipe type, length, mark/capacity, lane ID, direction, per-state rate, terrain clearance and collision status. For lift sections, enforce owned height limit with actual ports, not nominal deck differences alone.
- Transfer station/deck: independent pose and volume; ports, incoming/outgoing segment links, pass-through/branch/merge semantics and accessible lane capacity. Decks need not share x/y; material channels may enter/exit at any deck. Distinguish deck elevations, physical instances and per-belt transfers.
- Architecture candidate: immutable candidate ID, production digest, module poses, station/segment/channel network, stage transitions, metrics and checks. Every export row identifies candidate; never substitute last evaluated candidate for incumbent.
- Design exploration result: all feasible nondominated options, baseline, infeasible/rejected alternatives with reasons, policy profile, seed, units, evidence and unverified checks.

## State and feasibility invariants
All edges conserve each material per state; mutually exclusive states never summed. Flow on each channel cannot exceed capacity; use explicit parallel lanes and declared allocation. No silent extra machines, recipes or resource assignments. Validate reachability and direction; station ingress/egress balanced except declared storage/production; check overlap in 3D, clearance and port compatibility, terrain/provenance, construction prerequisites, locks and stage availability. Distinguish modeled connectivity from actual in-game routing. Count lifts individually; shared decks once per physical instance. Preserve upstream production authority and import boundaries.

## Metrics and search
Report horizontal/vertical belt metres, throughput-weighted distance separately, lift count, individual transfer events, unique deck count, max/mean clearance and support (different quantities), corridor union footprint, crossings vs shared lanes, production area, machines/power/resources from authority, rework and expansion, occupied production terraces. Explicit units and stage scope. Pareto metrics and objective profiles declared; architectural preference user-defined. Compare same production and states; changes require new authoritative plan. Search joint module placement, socket assignment (when authority permits), station locations/elevations, channel endpoints and corridor routing; keep seeded incumbents, log rejected moves. Explore port assignment and collision-aware packing after corridor-level feasibility.

## Integration path
Extend existing modules/floors/placement/logistics/refine rather than add parallel engine. First reproduce Rocky outputs from raw inputs; reconcile production through factory_run. Next prototype module poses, 3D stations and channel flow on small synthetic fixtures (capacity, lift height, split/merge, intermediate exit, collision, stage locks). Then compare Dune unchanged baseline and Rocky alternatives. Add native versioned contract only with approved decision; test old schema refusal/migration and preserve existing regression tests.
