"""Plan-view SVG of a physical-plan/1 record (reframe A21, presentation only).

Consumes the record and, optionally, the region's tile elevations for
shading. It computes nothing the record does not already state: positions,
widths, lanes, served or not. A browser page or the world viewer can consume
the same record; this is the smallest renderer that needs no dependency.

Drawn: terrain (tile mean elevation), corridor reservations (tiles) and
their centre-lines (primary thicker), complexes with floors and machines,
resource ingress points, unserved connections (red dashed, from source to
sink), and a title naming the candidate and its headline metrics.
"""
from __future__ import annotations

import html
import math

import numpy as np

KIND_FILL = {"Build_SmelterMk1_C": "#f1b54b", "Build_FoundryMk1_C": "#f1b54b",
             "Build_ConstructorMk1_C": "#75c7b9", "Build_AssemblerMk1_C": "#87b1ef",
             "Build_ManufacturerMk1_C": "#cb92e1"}
MIXED_FILL = "#b6a1d9"


def _terrain_color(v: float, lo: float, hi: float) -> str:
    if not math.isfinite(v):
        return "#202020"
    t = 0.0 if hi <= lo else min(1.0, max(0.0, (v - lo) / (hi - lo)))
    stops = [(0.0, (70, 120, 90)), (0.5, (200, 190, 140)), (1.0, (150, 110, 80))]
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        if t <= b:
            u = (t - a) / (b - a)
            r, g, bl = (int(ca[k] + (cb[k] - ca[k]) * u) for k in range(3))
            return f"#{r:02x}{g:02x}{bl:02x}"
    return "#968c64"


def _short(name: str) -> str:
    """Display name: `Recipe_IronPlateReinforced_C` -> `IronPlateReinforced`."""
    for pre in ("Recipe_Alternate_", "Recipe_"):
        if name.startswith(pre):
            name = name[len(pre):]
    return name[:-2] if name.endswith("_C") else name


def render_svg(record: dict, tile_mean: np.ndarray | None = None, scale: float = 1.0) -> str:
    reg = record["region"]
    e0, e1 = float(reg["east_min_m"]), float(reg["east_max_m"])
    n0, n1 = float(reg["north_min_m"]), float(reg["north_max_m"])
    f = float(record["grid"]["foundation_m"])
    W, H = (e1 - e0) * scale, (n1 - n0) * scale
    head = 70

    def X(e):
        return (e - e0) * scale

    def Y(n):
        return head + (n1 - n) * scale

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H + head:.0f}" '
           f'viewBox="0 0 {W:.0f} {H + head:.0f}" font-family="sans-serif">',
           '<rect width="100%" height="100%" fill="#ffffff"/>']
    if tile_mean is not None:
        finite = tile_mean[np.isfinite(tile_mean)]
        lo, hi = (float(np.percentile(finite, 2)), float(np.percentile(finite, 98))) if finite.size else (0, 1)
        ny, nx = tile_mean.shape
        for y in range(ny):
            for x in range(nx):
                out.append(f'<rect x="{X(e0 + x * f):.1f}" y="{Y(n0 + (y + 1) * f):.1f}" width="{f * scale:.1f}" '
                           f'height="{f * scale:.1f}" fill="{_terrain_color(float(tile_mean[y, x]), lo, hi)}"/>')
    inc = record.get("incumbent")
    if inc:
        tiles = {tuple(t) for c in inc["corridors"] for t in c["strip_tiles"]}
        for x, y in sorted(tiles):
            out.append(f'<rect x="{X(e0 + x * f):.1f}" y="{Y(n0 + (y + 1) * f):.1f}" width="{f * scale:.1f}" '
                       f'height="{f * scale:.1f}" fill="#d39d61" fill-opacity="0.55"/>')
        for c in inc["corridors"]:
            col = "#a74b24" if c["class"] == "primary" else "#376b92"
            out.append(f'<line x1="{X(c["east1_m"]):.1f}" y1="{Y(c["north1_m"]):.1f}" x2="{X(c["east2_m"]):.1f}" '
                       f'y2="{Y(c["north2_m"]):.1f}" stroke="{col}" stroke-width="{(1 + c["width_F"]) * scale:.1f}" '
                       'stroke-linecap="round"/>')
        centres = {}
        for c in inc["complexes"]:
            x, y = c["east_m"], c["north_m"]
            w, h = c["tile"]["east_F"] * f, c["tile"]["north_F"] * f
            centres[c["complex_id"]] = (x + w / 2, y + h / 2)
            kinds = {a["building_id"] for a in c["allocations"]}
            fill = KIND_FILL.get(next(iter(kinds)), "#dddddd") if len(c["allocations"]) == 1 else MIXED_FILL
            stroke = "#a43b31" if c["relief_m"] > 6 else "#243345"
            out.append(f'<rect x="{X(x):.1f}" y="{Y(y + h):.1f}" width="{w * scale:.1f}" height="{h * scale:.1f}" '
                       f'fill="{fill}" stroke="{stroke}" stroke-width="1"/>')
            label = html.escape(_short(c["complex_id"]))
            sub = f'{c["machines"]} m · {c["arrangement"]["floors"]} fl · {c["platform_top_m"]:.0f} m'
            out.append(f'<text x="{X(x + w / 2):.1f}" y="{Y(y + h / 2):.1f}" font-size="{6 * scale:.1f}" '
                       f'text-anchor="middle">{label}<tspan x="{X(x + w / 2):.1f}" dy="{7 * scale:.1f}" '
                       f'font-size="{5 * scale:.1f}">{html.escape(sub)}</tspan></text>')
        for c in inc["connections"]:
            if c["ingress"]:
                e, n = c["source"]["east_m"], c["source"]["north_m"]
                out.append(f'<circle cx="{X(e):.1f}" cy="{Y(n):.1f}" r="{4 * scale:.1f}" fill="#196a4e" '
                           'stroke="#ffffff"/>')
            if not c["served"]:
                a = (c["source"]["east_m"], c["source"]["north_m"]) if c["ingress"] else centres.get(c["source"])
                b = centres.get(c["sink"])
                if a and b:
                    out.append(f'<line x1="{X(a[0]):.1f}" y1="{Y(a[1]):.1f}" x2="{X(b[0]):.1f}" y2="{Y(b[1]):.1f}" '
                               'stroke="#d0021b" stroke-width="2" stroke-dasharray="6 4"/>')
        m = inc["metrics"]
        title = (f'{html.escape(record["source"]["label"][:90])} | candidate {inc["candidate_id"]} '
                 f'({html.escape(inc["origin"][:40])})')
        stats = (f'transport {m["transport_item_m"]:,.0f} item·m/min · ingress {m["ingress_item_m"]:,.0f} · '
                 f'corridors {m["corridor_length_m"]:,.0f} m / {m["corridor_tiles"]} F · production '
                 f'{m["production_foundations"]} F · unserved {m["unserved"]} · objective '
                 f'{record["policy"]["objective"]["objective_id"]} = {inc["objective"]:,.0f}')
    else:
        title, stats = html.escape(record["source"]["label"]), "no feasible placement: " + html.escape(
            record.get("placement_note", ""))
    fs = max(6.0, min(14.0, W / 60))
    out.append(f'<text x="8" y="22" font-size="{fs:.1f}" font-weight="bold">{title}</text>')
    out.append(f'<text x="8" y="42" font-size="{fs * .8:.1f}">{stats}</text>')
    out.append(f'<text x="8" y="60" font-size="{fs * .7:.1f}" fill="#555">corridors are reservations, not conveyor '
               'routes · brown primary, blue secondary · red border relief &gt; 6 m · red dashed unserved</text>')
    out.append("</svg>")
    return "\n".join(out)
