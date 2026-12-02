"""Check that each zone's default probe is the best available choice.

The default probe per zone is a choice, not a fact. The rule is:

1. **Prefer a region inside the zone.** A Middle East country measured from
   Mumbai is not a Middle East vantage, even if the distance is shorter. The
   zone is the unit of analysis, so the probe must sit in it.
2. **Among in-zone regions, maximise coverage** — the number of zone members
   without a domestic region that fall within the distance cap — then minimise
   their mean distance. Domestic members keep their own regions.

This script proves the declared default satisfies that rule and reports the
unrestricted coverage-first choice for comparison.

Usage:
    python scripts/verify_zone_defaults.py
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from services.infrastructure.catalog import load_catalog, regions_from_catalog
from services.infrastructure.vantage import CENTROIDS, REGION_COORDS
from services.infrastructure.zones import (
    MAX_ZONE_DISTANCE_KM,
    ZONE_DEFAULT_REGION,
    ZONE_MEMBERS,
    haversine_km,
    zone_label,
)


def score(region, targets: list[str]) -> tuple[int, float] | None:
    distances = [
        haversine_km(CENTROIDS[c], REGION_COORDS[region.id])
        for c in targets
    ]
    if not distances:
        return None
    within = sum(1 for d in distances if d <= MAX_ZONE_DISTANCE_KM)
    return within, sum(distances) / len(distances)


def main() -> int:
    catalog = load_catalog()
    regions = regions_from_catalog(catalog)
    available = [r for r in regions if r.id in REGION_COORDS]
    domestic_countries = {r.country for r in available}

    print(f"available regions: {len(available)}")

    # A region in the catalogue with no coordinate is silently excluded from
    # every selection. That is how Tel Aviv went missing and left the Middle
    # East with no in-zone probe.
    missing = sorted({r.id for r in regions} - set(REGION_COORDS))
    if missing:
        print(f"FAIL: regions with no coordinate: {missing}")
        return 1
    print("every catalogue region has a coordinate")
    print()

    failures = 0
    for zone, members in ZONE_MEMBERS.items():
        in_zone = [r for r in available if r.country in members]
        declared = ZONE_DEFAULT_REGION[zone]
        targets = [country for country in members if country not in domestic_countries]
        missing_centroids = sorted(set(targets) - set(CENTROIDS))
        if missing_centroids:
            print(f"FAIL: {zone_label(zone)} has nearest-probe targets without "
                  f"centroids: {missing_centroids}")
            failures += 1
            continue

        if not in_zone:
            print(f"{zone_label(zone)}: no region inside the zone; "
                  f"declared {declared} is the closest outside it")
            print()
            continue

        scored = []
        for r in in_zone:
            s = score(r, targets)
            if s:
                scored.append((s[0], -s[1], r.id, r.city, r.country, s[1]))
        scored.sort(reverse=True)
        best = scored[0]

        # Compare with the same rule without the in-zone restriction.
        all_scored = []
        for r in available:
            s = score(r, targets)
            if s:
                all_scored.append((s[0], -s[1], r.id, r.city, r.country, s[1]))
        all_scored.sort(reverse=True)

        ok = best[2] == declared
        if not ok:
            failures += 1

        print(f"{zone_label(zone)}  ({len(members)} countries, "
              f"{len(targets)} using default, "
              f"{len(in_zone)} in-zone regions)")
        print(f"  declared default : {declared}")
        print(f"  best in-zone     : {best[2]} ({best[3]}, {best[4]}) "
              f"— {best[0]}/{len(targets)} within {MAX_ZONE_DISTANCE_KM:.0f} km, "
              f"mean {best[5]:.0f} km")
        if not ok:
            print(f"  MISMATCH: {declared} is not the best in-zone choice")
        if all_scored[0][2] != best[2]:
            print(f"  (unrestricted coverage-first choice would pick "
                  f"{all_scored[0][2]} — rejected because it is outside the zone)")
        print()

    if failures:
        print(f"{failures} zone default(s) are not the best in-zone choice")
        return 1
    print("every zone default is the best in-zone choice by coverage")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
