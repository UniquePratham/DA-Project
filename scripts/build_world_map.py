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


def coastline_arc_ids(geometries: list[dict]) -> set[int]:
    """Return arcs used by one country only, excluding shared land borders."""
    owners: dict[int, set[int]] = {}
    for owner, geometry in enumerate(geometries):
        polygons = [geometry["arcs"]] if geometry["type"] == "Polygon" else geometry["arcs"]
        for polygon in polygons:
            for ring in polygon:
                for reference in ring:
                    arc_id = reference if reference >= 0 else ~reference
                    owners.setdefault(arc_id, set()).add(owner)
    return {arc_id for arc_id, arc_owners in owners.items() if len(arc_owners) == 1}


def line_to_path(points: list[tuple[float, float]]) -> str:
    """Project an open line, splitting it at the antimeridian without closing it."""
    if len(points) < 2:
        return ""
    parts = []
    previous = None
    for lon, lat in points:
        if previous == (lon, lat):
            continue
        if previous and abs(lon - previous[0]) > 180:
            prev_lon, prev_lat = previous
            adjusted = lon + (360 if lon < prev_lon else -360)
            edge = 180.0 if prev_lon > 0 else -180.0
            edge_lat = lat if adjusted == prev_lon else (
                prev_lat + (lat - prev_lat) * (edge - prev_lon) / (adjusted - prev_lon)
            )
            x, y = project(edge, edge_lat)
            parts.append(f"L{x:.1f} {y:.1f}")
            x, y = project(-edge, edge_lat)
            parts.append(f"M{x:.1f} {y:.1f}")
        x, y = project(lon, lat)
        command = "M" if previous is None else "L"
        parts.append(f"{command}{x:.1f} {y:.1f}")
        previous = (lon, lat)
    return "".join(parts)


def project(lon: float, lat: float) -> tuple[float, float]:
    """Equirectangular projection into the SVG viewBox."""
    x = (lon + 180.0) / 360.0 * WIDTH
    y = (90.0 - lat) / 180.0 * HEIGHT
    return x, y


def geographic_connection(start: tuple[float, float], end: tuple[float, float]) -> str:
    """Sample a shortest great-circle arc and split its open path at 180 degrees.

    Inputs are latitude/longitude pairs from the shared infrastructure model.
    These geographic links describe provenance or assignment, never routing.
    """
    def vector(lat: float, lon: float) -> tuple[float, float, float]:
        lat, lon = math.radians(lat), math.radians(lon)
        return math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)

    a, b = vector(*start), vector(*end)
    angle = math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b)))))
    steps = max(1, math.ceil(math.degrees(angle) / 2))
    if math.pi - angle < 1e-8:
        raise ValueError("Antipodal endpoints have no unique shortest geographic arc")
    points = []
    for i in range(steps + 1):
        if angle < 1e-8:
            lat, lon = start
        else:
            t = i / steps
            v = [
                (math.sin((1 - t) * angle) * x + math.sin(t * angle) * y) / math.sin(angle)
                for x, y in zip(a, b)
            ]
            lat = math.degrees(math.atan2(v[2], math.hypot(v[0], v[1])))
            lon = math.degrees(math.atan2(v[1], v[0]))
        points.append((lon, lat))

    return line_to_path(points)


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
    """Retain true anchors; the browser tests shape and size at its actual scale.

    Area alone cannot detect thin or fragmented countries. All polygons with
    a known centroid are eligible for a supplementary screen-space target.
    """
    return markers_for_missing({c["code"] for c in countries})


def main() -> int:
    topology = json.loads(TOPO.read_text(encoding="utf-8"))
    arcs = decode_arcs(topology)
    num2a2 = numeric_to_alpha2()
    from services.infrastructure.vantage import CENTROIDS, REGION_COORDS

    coastline_ids = coastline_arc_ids(topology["objects"]["countries"]["geometries"])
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
        coastline_parts = []
        for poly in polygons:
            for ring in poly:
                pts = ring_points(ring, arcs)
                d = ring_to_path(pts)
                if d:
                    d_parts.append(d)
                for reference in ring:
                    arc_id = reference if reference >= 0 else ~reference
                    if arc_id in coastline_ids:
                        coastline_parts.append(line_to_path(arcs[arc_id]))

        if not d_parts:
            continue

        countries.append(
            {
                "code": code,
                "name": geom.get("properties", {}).get("name", code),
                "d": "".join(d_parts),
                "coastline": "".join(coastline_parts),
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

    coverage = json.loads((OUT.parent / "world.json").read_text(encoding="utf-8"))
    connections = {}
    for country in coverage["countries"]:
        code = country["code"]
        if code not in CENTROIDS:
            continue
        region_ids = {p["region"] for p in country["observed_probes"]}
        if country["vantage_class"] != "unmeasurable" and country["probe_region"]:
            region_ids.add(country["probe_region"])
        connections[code] = {
            region: geographic_connection(CENTROIDS[code], REGION_COORDS[region])
            for region in sorted(region_ids)
        }

    payload = {
        "width": WIDTH,
        "height": HEIGHT,
        "projection": "equirectangular",
        "source": "Natural Earth 110m via world-atlas (public domain)",
        "connections": connections,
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
