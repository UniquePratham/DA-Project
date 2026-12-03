"""Build the world map geometry for the World view.

Source: Natural Earth 110m country boundaries, distributed as TopoJSON by the
`world-atlas` package (public domain). The topology is decoded to plain SVG
paths here so the dashboard needs no mapping library and no network call.

Each country is keyed by its ISO-3166 numeric id, which the TopoJSON carries in
the ``id`` field. The dashboard joins that to the ISO alpha-2 codes from
pycountry, so a country's colour is driven by its real probe status rather than
by a hand-maintained list.
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import pycountry

TOPO = REPO / "data" / "fixtures" / "world-110m.json"
OUT = REPO / "dashboard" / "static" / "world_map.js"

WIDTH = 1000
HEIGHT = 500


def decode_arcs(topology: dict) -> list[list[tuple[float, float]]]:
    """Undo TopoJSON's delta encoding."""
    transform = topology.get("transform")
    sx, sy = transform["scale"]
    tx, ty = transform["translate"]

    arcs = []
    for arc in topology["arcs"]:
        x = y = 0
        points = []
        for dx, dy in arc:
            x += dx
            y += dy
            points.append((x * sx + tx, y * sy + ty))
        arcs.append(points)
    return arcs


def ring_points(arc_indices: list[int], arcs: list[list[tuple[float, float]]]):
    """Stitch an arc index list into a coordinate ring."""
    points: list[tuple[float, float]] = []
    for idx in arc_indices:
        if idx >= 0:
            seg = arcs[idx]
        else:
            seg = list(reversed(arcs[~idx]))
        if points and seg:
            points.extend(seg[1:])
        else:
            points.extend(seg)
    return points


def project(lon: float, lat: float) -> tuple[float, float]:
    """Equirectangular projection into the SVG viewBox."""
    x = (lon + 180.0) / 360.0 * WIDTH
    y = (90.0 - lat) / 180.0 * HEIGHT
    return x, y


def unwrap_ring(points: list[tuple[float, float]]) -> list[list[tuple[float, float]]]:
    """Split a ring at the antimeridian, returning pieces inside [-180, 180].

    A polygon that crosses 180 degrees (Russia, Fiji, Antarctica) has a jump of
    roughly 360 degrees between consecutive vertices. Drawn naively, that jump
    becomes a horizontal band straight across the map.

    The fix has three steps:

    1. **Unwrap** the longitudes into a continuous space, so consecutive points
       never differ by more than 180 degrees. Fiji becomes 175..185 rather than
       175..-175.
    2. **Split** the ring wherever it crosses an odd multiple of 180.
    3. **Shift** each piece back into [-180, 180] by a whole number of turns, so
       the piece east of the antimeridian is drawn at the left edge of the map.

    The previous version closed the final piece back to the *original* first
    point, which could be on the far side of the map and produced exactly the
    band it was meant to prevent.
    """
    if len(points) < 3:
        return [points]

    # 1. Unwrap.
    lons = [points[0][0]]
    for lon, _ in points[1:]:
        prev = lons[-1]
        while lon - prev > 180.0:
            lon -= 360.0
        while lon - prev < -180.0:
            lon += 360.0
        lons.append(lon)
    lats = [p[1] for p in points]

    # 2. Split at every crossing of an odd multiple of 180.
    pieces: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = [(lons[0], lats[0])]

    for i in range(1, len(points)):
        a, b = lons[i - 1], lons[i]
        lo, hi = (a, b) if a <= b else (b, a)
        # The first boundary strictly inside (lo, hi), if any.
        k = math.floor((lo + 180.0) / 360.0)
        boundary = -180.0 + 360.0 * (k + 1)
        if lo < boundary < hi and b != a:
            t = (boundary - a) / (b - a)
            lat_at = lats[i - 1] + t * (lats[i] - lats[i - 1])
            current.append((boundary, lat_at))
            pieces.append(current)
            current = [(boundary, lat_at)]
        current.append((b, lats[i]))

    # Close the final piece on its own first point, not the ring's original one.
    current.append(current[0])
    pieces.append(current)

    # 3. Shift each piece into [-180, 180].
    out: list[list[tuple[float, float]]] = []
    for piece in pieces:
        if len(piece) < 3:
            continue
        mean = sum(p[0] for p in piece) / len(piece)
        shift = 0.0
        while mean + shift >= 180.0:
            shift -= 360.0
        while mean + shift < -180.0:
            shift += 360.0
        out.append([(min(180.0, max(-180.0, lon + shift)), lat) for lon, lat in piece])
    return out


def ring_to_path(points: list[tuple[float, float]]) -> str:
    """Project a ring, splitting it at the antimeridian."""
    if len(points) < 3:
        return ""
    parts = []
    for piece in unwrap_ring(points):
        for i, (lon, lat) in enumerate(piece):
            x, y = project(lon, lat)
            parts.append(f"{'M' if i == 0 else 'L'}{x:.1f} {y:.1f}")
        parts.append("Z")
    return "".join(parts)


def numeric_to_alpha2() -> dict[str, str]:
    """Map ISO-3166 numeric codes to alpha-2, via pycountry."""
    out = {}
    for c in pycountry.countries:
        num = getattr(c, "numeric", None)
        if num:
            out[str(int(num))] = c.alpha_2
    return out


def markers_for_missing(codes: set[str]) -> list[dict]:
    """Point markers for countries the 110m topology does not draw.

    Natural Earth 110m omits small states and city-states entirely: Singapore,
    Hong Kong, Macau, Bahrain and Mauritius have no polygon at this scale. They
    are still in the country inventory, so dropping them from the map would hide
    coverage. Each gets a small circle at its centroid instead.
    """
    from services.infrastructure.vantage import CENTROIDS

    out = []
    for code in sorted(codes):
        centroid = CENTROIDS.get(code)
        if not centroid:
            continue
        lat, lon = centroid
        x, y = project(lon, lat)
        out.append({"code": code, "x": round(x, 1), "y": round(y, 1)})
    return out


#: Tiny projected polygons can be visible but have no reliably clickable CSS
#: pixel interior. Give them a marker as well as their true boundary.
#:
#: Use rendered CSS area rather than viewBox area so small island geometries
#: retain a supplementary target on phones. Visibility uses the actual browser
#: scale; this floor determines which supplementary targets to generate.
MIN_CLICKABLE_AREA_CSS_PX2 = 24.0
#: Measured map width at the supported 320px viewport, after shell and card padding.
MIN_RENDERED_MAP_WIDTH_PX = 262.0


def min_clickable_area_viewbox() -> float:
    """The clickable-area floor converted into viewBox units."""
    scale = MIN_RENDERED_MAP_WIDTH_PX / WIDTH
    return MIN_CLICKABLE_AREA_CSS_PX2 / (scale * scale)


def polygon_area(d: str) -> float:
    """Approximate the area of an SVG path in square user units.

    Uses the shoelace formula over each subpath's vertices. Good enough to
    classify a country as "too small to click"; it is not a cartographic area.
    """
    total = 0.0
    for sub in d.split("M"):
        if not sub.strip():
            continue
        nums = [float(n) for n in re.findall(r"-?\d+\.?\d*", sub)]
        xs, ys = nums[0::2], nums[1::2]
        if len(xs) < 3:
            continue
        s = 0.0
        for i in range(len(xs)):
            j = (i + 1) % len(xs)
            s += xs[i] * ys[j] - xs[j] * ys[i]
        total += abs(s) / 2.0
    return total


def markers_for_small(countries: list[dict]) -> list[dict]:
    """Markers for countries whose polygon is too small to click reliably."""
    from services.infrastructure.vantage import CENTROIDS

    floor = min_clickable_area_viewbox()
    out = []
    for c in countries:
        if polygon_area(c["d"]) >= floor:
            continue
        centroid = CENTROIDS.get(c["code"])
        if not centroid:
            continue
        lat, lon = centroid
        x, y = project(lon, lat)
        out.append({"code": c["code"], "x": round(x, 1), "y": round(y, 1)})
    return out


def separate_overlapping_markers(markers: list[dict], min_distance: float = 9.0) -> list[dict]:
    """Fan out tightly clustered small-country markers with geographic leaders.

    The leader retains the true centroid; only the click target moves. Without
    this, several Caribbean and European territories share the same few screen
    pixels and the topmost marker makes the others impossible to select.
    """
    remaining = set(range(len(markers)))
    while remaining:
        seed = remaining.pop()
        group = {seed}
        frontier = [seed]
        while frontier:
            current = frontier.pop()
            x, y = markers[current]["x"], markers[current]["y"]
            neighbours = {
                idx
                for idx in remaining
                if math.hypot(markers[idx]["x"] - x, markers[idx]["y"] - y) < min_distance
            }
            remaining.difference_update(neighbours)
            group.update(neighbours)
            frontier.extend(neighbours)
        if len(group) < 2:
            continue

        ordered = sorted(group, key=lambda idx: markers[idx]["code"])
        center_x = sum(markers[idx]["x"] for idx in ordered) / len(ordered)
        center_y = sum(markers[idx]["y"] for idx in ordered) / len(ordered)
        radius = min_distance / (2 * math.sin(math.pi / len(ordered)))
        for pos, idx in enumerate(ordered):
            marker = markers[idx]
            marker["anchor_x"], marker["anchor_y"] = marker["x"], marker["y"]
            angle = -math.pi / 2 + (2 * math.pi * pos) / len(ordered)
            marker["x"] = round(center_x + radius * math.cos(angle), 1)
            marker["y"] = round(center_y + radius * math.sin(angle), 1)

    # A fan can collide with a neighbouring fan that was separate at the
    # original centroids. Resolve those collisions against all placed targets.
    placed: list[dict] = []
    for marker in sorted(markers, key=lambda m: m["code"]):
        x, y = marker["x"], marker["y"]
        for ring in range(len(markers) + 1):
            radius = ring * min_distance / 2
            candidates = [
                (round(x + radius * math.cos(2 * math.pi * i / 32), 1),
                 round(y + radius * math.sin(2 * math.pi * i / 32), 1))
                for i in range(32 if ring else 1)
            ]
            point = next((
                (px, py) for px, py in candidates
                if 0 <= px <= WIDTH and 0 <= py <= HEIGHT
                and all(math.hypot(px - p["x"], py - p["y"]) >= min_distance for p in placed)
            ), None)
            if point is not None:
                if point != (x, y):
                    marker.setdefault("anchor_x", x)
                    marker.setdefault("anchor_y", y)
                    marker["x"], marker["y"] = point
                placed.append(marker)
                break
        else:
            raise ValueError(f"No non-overlapping map target for {marker['code']}")
    return markers


def main() -> int:
    topology = json.loads(TOPO.read_text(encoding="utf-8"))
    arcs = decode_arcs(topology)
    num2a2 = numeric_to_alpha2()
    from services.infrastructure.vantage import CENTROIDS, REGION_COORDS

    countries = []
    for geom in topology["objects"]["countries"]["geometries"]:
        raw_id = geom.get("id")
        if raw_id is None:
            continue
        code = num2a2.get(str(int(raw_id)))
        if not code:
            continue

        gtype = geom["type"]
        if gtype == "Polygon":
            polygons = [geom["arcs"]]
        elif gtype == "MultiPolygon":
            polygons = geom["arcs"]
        else:
            continue

        d_parts = []
        for poly in polygons:
            for ring in poly:
                pts = ring_points(ring, arcs)
                d = ring_to_path(pts)
                if d:
                    d_parts.append(d)

        if not d_parts:
            continue

        countries.append(
            {
                "code": code,
                "name": geom.get("properties", {}).get("name", code),
                "d": "".join(d_parts),
            }
        )

    # Draw order decides the hit test: the last element painted wins. Sort by
    # area descending so the smallest countries paint last and are selectable
    # even when they sit inside a larger neighbour. Israel and Palestine overlap
    # at 110m; painting Palestine last makes it clickable while Israel keeps the
    # rest of its own area.
    for c in countries:
        c["area"] = polygon_area(c["d"])
    countries.sort(key=lambda c: (-c["area"], c["code"]))

    drawn = {c["code"] for c in countries}
    wanted = {c.alpha_2 for c in pycountry.countries}
    markers = markers_for_missing(wanted - drawn)
    # A country with a polygon but no clickable area also gets a marker, so it
    # can always be selected. Deduplicate by code.
    seen = {m["code"] for m in markers}
    for m in markers_for_small(countries):
        if m["code"] not in seen:
            markers.append(m)
            seen.add(m["code"])
    markers.sort(key=lambda m: m["code"])
    markers = separate_overlapping_markers(markers)

    payload = {
        "width": WIDTH,
        "height": HEIGHT,
        "projection": "equirectangular",
        "source": "Natural Earth 110m via world-atlas (public domain)",
        "min_clickable_area_css_px2": MIN_CLICKABLE_AREA_CSS_PX2,
        "countries": countries,
        "markers": markers,
        "country_points": {
            code: {"x": round(project(lon, lat)[0], 1), "y": round(project(lon, lat)[1], 1)}
            for code, (lat, lon) in CENTROIDS.items()
        },
        "probe_points": {
            region: {"x": round(project(lon, lat)[0], 1), "y": round(project(lon, lat)[1], 1)}
            for region, (lat, lon) in REGION_COORDS.items()
        },
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        "window.WORLD_MAP=" + json.dumps(payload, separators=(",", ":")) + ";",
        encoding="utf-8",
    )

    print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KB)")
    print(f"  countries with geometry: {len(countries)}")
    print(f"  centroid markers: {len(markers)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
