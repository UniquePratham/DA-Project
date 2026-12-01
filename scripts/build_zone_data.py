"""Build the zone bundle: every country's zone, default probe and distance.

This is the base case the research paper states. Instead of 180 per-country
probe choices, there are eight zones, each with one default probe. A reader can
check the assumption in one table.

Output: ``dashboard/static/zones.json`` and ``zones.js``.

Usage:
    python scripts/build_zone_data.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

import pycountry  # noqa: E402

from global_dataset import read_global, reachable  # noqa: E402
from services.infrastructure.catalog import load_catalog, regions_from_catalog  # noqa: E402
from services.infrastructure.vantage import CENTROIDS, REGION_COORDS  # noqa: E402
from services.infrastructure.zones import (  # noqa: E402
    MAX_ZONE_DISTANCE_KM,
    ZONE_DEFAULT_REGION,
    ZONE_LABELS,
    ZoneSelector,
    zone_label,
)

OUT = REPO / "dashboard" / "static" / "zones.json"


def main() -> int:
    catalog = load_catalog()
    regions = regions_from_catalog(catalog)
    selector = ZoneSelector(regions=regions, coords=REGION_COORDS, centroids=CENTROIDS)

    codes = sorted(c.alpha_2 for c in pycountry.countries)
    assignments = selector.select_all(codes)

    # Measured counts per country, so the zone table can show what was actually
    # observed rather than only what was planned.
    df = read_global()
    live = reachable(df)
    measured = {
        code: {
            "domains": int(len(g)),
            "reachable": int(len(reachable(g))),
        }
        for code, g in df.groupby("probe_country")
    }

    countries = []
    for a in assignments:
        d = a.as_dict()
        m = measured.get(a.country, {"domains": 0, "reachable": 0})
        d["measured_domains"] = m["domains"]
        d["measured_reachable"] = m["reachable"]
        countries.append(d)

    summary = selector.zone_summary(codes)
    for row in summary.values():
        row["default_region"] = ZONE_DEFAULT_REGION.get(
            next((z for z in ZONE_LABELS if z.value == row["zone"]), None)
        )

    payload = {
        "generated_from": "Vultr region catalogue + ISO-3166 centroids + zone table",
        "max_distance_km": MAX_ZONE_DISTANCE_KM,
        "total_countries": len(countries),
        "zones": sorted(summary.values(), key=lambda r: r["label"]),
        "countries": countries,
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
    OUT.with_suffix(".js").write_text(
        "window.ZONE_DATA=" + json.dumps(payload, separators=(",", ":")) + ";",
        encoding="utf-8",
    )

    print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KB)")
    print(f"  countries: {len(countries)}")
    print()
    print(f"  {'zone':32s} {'default':8s} {'countries':>9s} {'domestic':>8s} "
          f"{'measurable':>10s} {'unmeas.':>7s} {'max km':>7s}")
    for row in payload["zones"]:
        print(f"  {row['label']:32s} {str(row['default_region']):8s} "
              f"{row['countries']:9d} {row['domestic']:8d} "
              f"{row['measurable']:10d} {row['unmeasurable']:7d} "
              f"{row['max_distance_km']:7d}")

    unclassified = [c for c in countries if c["zone"] is None]
    if unclassified:
        print()
        print(f"  unclassified: {[c['country'] for c in unclassified]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
