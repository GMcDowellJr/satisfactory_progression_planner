# Engineering handoff

## Reference scenario and intent

Northeastern Dune Desert crater around E3800/N2600 m; iron, copper, limestone and nearby coal. All nodes Pure in this run, regardless of original map purity. Phase 2 steel/structural/mechanical/PA district. R=0.25, P=0.25, E=50 fixed for entire run; Mk2 miners, Mk3 belts (270/min); Mk1 blueprint designer 32 m cube. Earlier extraction planning assumed 3 pure coal, 2 pure iron, 1 pure copper and 1 pure limestone; allocation to actual nodes must be reconciled with the production graph. Starter already produces SP (reported 60–100/min); local target SP100/min, VF180/240 and AW20/30 during/after storage. Future HMF bootstrap only. Storage-first and alternate-recipe progression matter; no new authoritative material balance was solved here.

User's preferred style is progressive construction fitted to terrain, not a large slab or fixed rectangular master plan. Use world-grid aligned independent platforms, allow relative elevation steps and rotation. Minimize high-volume material movement; prioritize nearby upstream/downstream processes as well as extraction. Keep individual belt routing deferred in current design. Local storage and Dimensional Depots are accessories (1×2 foundations), not layout anchors.

## Design evolution and outcomes

| Stage | Saved artifacts (under prototype unless noted) | Outcome |
|---|---|---|
| Flat horizontal banks | earlier_flat_layout/steel_* | Historical 20×300 F estimate, later trimmed 3160 F including routes/access; not directly comparable to production-only footprints. |
| Independent level platforms | dune_terrain_* | Variable length, fixed width double-loaded banks; 38 platforms, 1509 F incl. storage; shape not sufficiently respected. |
| Buildability analysis | dune_corridor_* | 744×800 m region, 9300 tiles; 3–6 F widths, 4–24 F lengths, 2/4/6/8 m relief. Longest-at-origin inventory 19900 records; overlapping candidates not additive capacity. |
| Corridor-based horizontal assignment | dune_platform_assignment.* | 1519 F including storage; strict 8 m search did not find full packing, relaxed max relief reached 10.7 m. |
| Blueprint towers | dune_tower_* | 4×4 modules, 4×4/4×8/4×12 bases, up to 3 floors. 648 F including 42 F storage; successful geometric packing at 6 m; selected map uses relaxed 8 m run. |
| Material adjacency | dune_flow_* | Resource ingress and inter-complex throughput-weighted Manhattan distances; central Screws still problematic. |
| Flexible geometry and grouping | dune_flexible_* | Up to 8 floors evaluated; product-only 520 F, localized 552 F, functional 472 F including 42 F storage. Mixed internal transport proxy excludes intra-building motion. |
| Internal floors and lanes | dune_floor_*, dune_lane_*, dune_logistics_corridors.png | 12 m pitch assumption, per-module transfers; shared corridor reservations not belt routes. Initial network 2032 m including storage; one Depot connection failed. |
| Relaxed corridor + placement | dune_revised_* | Baseline towers win against four relocation trials; 1672 m network, 234 F reservations, 430 F production, 14 F optional storage. |

## Established design decisions

- Foundation grid 8 m, rotations multiples of 90 degrees; exact origin assumed, not calibrated in-game. Independent platforms level, adjacent production complexes normally separated by one foundation. Horizontal fishbone templates: central input spine, outward-facing machines, outside collectors; nominal fixed widths smelters 4 F, constructors/foundries 5 F, assemblers 6 F. Variable bank length, optionally split to fit terrain. These dimensions are preliminary.
- User-tested Mk1 module machine counts per single floor: 12 smelters, 8 constructors, 3 foundries or 3 assemblers. Module footprint 4×4 F. Adjacent columns may form 4×8 and 4×12 bases, unequal column heights allowed. Three floors is NOT a hard cap; eight was a search bound. Actual floor pitch/ports/clearances not established. Manufacturer direct placement separate.
- Mixed-recipe complexes valid candidates. Move low-volume ingredients rather than high-volume outputs where feasible; evaluate extra machines, module utilization, power and riser cost. At 0.25R this favors localizing Screws, Plates, Sheets. Screw production 3/4/3 constructors for RIP/Frames/Rotors; inherited peak demand 697.396/853.125/563.333 items/min, beams ~40.65/min. Ten independent output feeds assumed, verify exact per-machine clocks and capacity. No independent material balance validation.
- Terrain uses native 1 m height raster from build 502094; height increments 0.1 m. Region bounds E3504–4248, N2000–2800. Heightfield is 2.5D and cannot guarantee collision-free placement. Production excludes water, non-native landscape provenance, missing data and 16 m node buffers. Prefer ≤6 m relief, maximum 8 m in latest runs. Platform top = ceil(max terrain + 0.5 m). Morphology labels heuristic; width-constrained rectangle union connectivity is NOT proof of continuous corridor traversability.
- Logistics is a reservation of capacity, not an individual conveyor. Regional/primary/secondary/internal hierarchy. Nominal 3 belts per foundation width, hardware may reduce capacity. 1 F relaxed relief, 2 F soft penalty above 12 m, 3 F above 8 m per local section; relaxed water/non-landscape with penalty; node exclusions remain. Wide sections require stronger terrain and full-width occupancy checks. Fixed primary corridors can worsen placement; keep them movable until built. Storage not part of core objective.
- User wants progressive construction and reuse across sites/runs. Locked completed modules, candidate future expansions, minimize relocation. No need to build all PA machines upfront; actual remaining demand should control staging.

## Inherited final machine schedule (provisional)

| Product | Machine | Count |
|---|---|---:|
| Iron Alloy | Foundry | 3 |
| Copper Alloy | Foundry | 3 |
| Solid Steel | Foundry | 7 |
| Concrete | Constructor | 17 |
| Steel Cast Plates | Foundry | 6 |
| Molded Beams | Foundry | 9 |
| Molded Pipes | Foundry | 4 |
| Steel Screws | Constructor | 10 |
| Copper Sheets | Constructor | 9 |
| Wire | Constructor | 9 |
| Cable | Constructor | 5 |
| Bolted RIP | Assembler | 11 |
| Bolted Frames | Assembler | 25 |
| Copper Rotors | Assembler | 12 |
| Stators | Assembler | 15 |
| Motors | Assembler | 6 |
| EIB (Encased Pipe) | Assembler | 9 |
| SP | Assembler | 50 |
| VF | Assembler | 48 |
| AW | Assembler | 12 |
| HMF | Manufacturer | 1 |

Total 271 (32 F, 50 C, 188 A, 1 M). Temporary standard/early alternate recipe factory previously estimated ~100 machines; not reoptimized. Mixed-state Wire capacity previously flagged (>270/min). Peak flows may not be simultaneous; do not sum peak scenarios as a feasible steady state. Exact recipe-cost rounding, clocks, resource capacity, and storage/PA scenarios must be reconciled upstream before construction-ready exports.

## Preferred baseline and measured comparison

Use `dune_flexible_mixed.csv` positive-machine rows (20 complexes, 87 blueprint modules, 430 production F); do not use old Depot coordinates. SP1 27 and SP2 23 assemblers both 4×8 bases (5 and 4 floors). RIP+Plates+Screws 20 machines 4×4/7 floors; Frames+Screws 29 machines 4×8/5 floors; Rotors+Sheets+Screws 24 machines 4×8/4 floors. Existing tower layout with relaxed logistics is baseline winner; latest `dune_revised_towers.csv` is NOT the winner.

| Metric | Preferred baseline | warm_reserved alternative (exported) |
|---|---:|---:|
| Internal corridor item-metres/min | 181427.185 | 261266.317 |
| Resource ingress item-metres/min | 28894.548 | 28423.542 |
| Unique corridor length m | 1672 | 1816 |
| Primary length m (≥3 belt reservations) | 688 | 656 |
| Corridor footprint F | 234 | 254 |
| Max belt slots | 5 | 9 |
| Unserved external connections | 0 | 0 |
| Mean support m (area-weighted) | 2.877 | 3.302 |
| Max platform relief m | 7.6 | 7.1 |
| Floor+external ground-port index | 79348 | 79348 |

Preferred network 1456 m 1 F wide and 216 m 2 F wide. 430+234+14=678 F estimated ground reservation incl. storage; corridor reservations need not all be paved. Do not compare directly with earlier slab including access/conveyors. Baseline corridor segment CSV was not exported by original script; map left and metric row exist, regenerate from network(orig) in revised script. The exported alternative is chosen by a composite metric, not the lowest internal-only transport (reserved_alt has 216063). All four relocations are worse on the composite score. This is negative evidence against hard-fixing corridors, not proof of global optimum.

Floor-level model assumes 12 m pitch and ground external ports, proportional/greedy transfer allocation; current indices RIP 29578, Frames 32393, Rotors 17377 (total 79348). RIP 2-column/4-floor alternative index 26599 but did not fit at existing anchor. Internal-only total 59913. Keep Frame/Rotor geometry as baseline; treat floor order as candidate not construction detail.

## Next computational experiment

Local joint optimization, starting from the preferred baseline (not exported relocated candidate): regenerate baseline reservations; choose a connected neighborhood, e.g. RIP/Frames/SP or Pipes/Stators; enumerate candidate poses, base shapes, floor arrangements and nearby corridor modifications. Recompute corridor network including effects on shared loads. Accept only feasible moves improving a common normalized objective; report all metrics separately, retain previous incumbent, log rejected candidates. Test RIP 4×8 relocation explicitly, Copper Alloy ingress and Pipes/Stators proximity, then SP supplier proximity. No detailed belt routes yet. Include raw ingress, external corridor length × flow, internal 3D module flow, width/area, support, height, fragmentation and relocation penalties. Compare like-for-like flow scenarios and export selected baseline and alternatives separately. Preserve ability to lock completed buildings and corridors. Do not mistake assumed ports or corridor capacity for game collision validation.
