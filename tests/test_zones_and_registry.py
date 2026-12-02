"""Guards on the zone model and the registry bundle.

The zone model is the paper's base case, so it must be complete and provably
correct: every inhabited country assigned, every default the best in-zone
choice, and no region silently excluded for want of a coordinate. The registry must report
domains and URLs as separate counts, because 240 domains redirect to a
different host.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pycountry
import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

from global_dataset import read_global, reachable  # noqa: E402
from services.infrastructure.catalog import load_catalog, regions_from_catalog  # noqa: E402
from services.infrastructure.vantage import CENTROIDS, REGION_COORDS  # noqa: E402
from scripts.verify_zone_defaults import score as score_zone_default  # noqa: E402
from services.infrastructure.zones import (  # noqa: E402
    MAX_ZONE_DISTANCE_KM,
    ZONE_DEFAULT_REGION,
    ZONE_MEMBERS,
    ZoneSelector,
    zone_of,
)


def _selector() -> ZoneSelector:
    regions = regions_from_catalog(load_catalog())
    return ZoneSelector(regions=regions, coords=REGION_COORDS, centroids=CENTROIDS)


def test_every_catalogue_region_has_a_coordinate():
    """A region with no coordinate is silently excluded from every selection.

    That is how Tel Aviv went missing and left the Middle East with no in-zone
    probe at all.
    """
    regions = regions_from_catalog(load_catalog())
    missing = sorted({r.id for r in regions} - set(REGION_COORDS))
    assert not missing, f"regions with no coordinate: {missing}"


def test_every_zone_member_has_a_centroid():
    missing = sorted({c for codes in ZONE_MEMBERS.values() for c in codes if c not in CENTROIDS})
    assert not missing, f"zone members with no centroid: {missing}"


def test_zone_table_covers_every_inhabited_country():
    codes = {c.alpha_2 for c in pycountry.countries}
    assigned = {c for codes_ in ZONE_MEMBERS.values() for c in codes_}
    # Antarctica, Bouvet Island and South Georgia are uninhabited.
    unassigned = codes - assigned
    assert unassigned == {"AQ", "BV", "GS"}, f"unexpected unassigned: {sorted(unassigned)}"


def test_no_country_is_in_two_zones():
    seen: dict[str, str] = {}
    for zone, codes in ZONE_MEMBERS.items():
        for c in codes:
            assert c not in seen, f"{c} is in both {seen[c]} and {zone}"
            seen[c] = zone.value


def test_zone_default_is_the_best_in_zone_choice():
    """The default is scored only on countries that actually use it."""
    regions = regions_from_catalog(load_catalog())
    available = [r for r in regions if r.id in REGION_COORDS]
    domestic_countries = {r.country for r in available}

    for zone, members in ZONE_MEMBERS.items():
        targets = [c for c in members if c not in domestic_countries]
        in_zone = [r for r in available if r.country in members]
        if not in_zone:
            continue

        scored = []
        for r in in_zone:
            result = score_zone_default(r, targets)
            assert result is not None
            scored.append((result[0], -result[1], r.id))
        scored.sort(reverse=True)

        assert scored[0][2] == ZONE_DEFAULT_REGION[zone], (
            f"{zone.value}: declared {ZONE_DEFAULT_REGION[zone]} but best is {scored[0][2]}"
        )


def test_domestic_region_always_wins():
    sel = _selector()
    for code in ("IN", "NL", "US", "JP", "BR"):
        a = sel.select(code)
        assert a.is_domestic, f"{code} has a domestic region but was not assigned it"
        assert a.probe_country == code
        assert a.distance_km == 0.0


def test_foreign_probe_is_never_marked_domestic():
    sel = _selector()
    for code in ("AF", "ZW", "PE", "MN"):
        a = sel.select(code)
        assert not a.is_domestic
        assert a.probe_country != code


def test_unmeasurable_is_beyond_the_cap():
    sel = _selector()
    for code in ("WS", "TO", "KI"):
        a = sel.select(code)
        if a.distance_km is not None and a.distance_km > MAX_ZONE_DISTANCE_KM:
            assert not a.measurable


def test_zone_bundle_matches_the_selector():
    bundle = json.loads((REPO / "dashboard" / "static" / "zones.json").read_text(encoding="utf-8"))
    sel = _selector()

    assert bundle["total_countries"] == 249
    by_code = {c["country"]: c for c in bundle["countries"]}
    for code in ("IN", "NL", "AF", "ZW", "MN", "WS"):
        a = sel.select(code)
        assert by_code[code]["probe_region"] == a.probe_region
        assert by_code[code]["is_domestic"] == a.is_domestic


def test_registry_reports_domains_and_urls_separately():
    """A domain is not a URL: 240 domains redirect to a different host."""
    bundle = json.loads((REPO / "dashboard" / "static" / "registry.json").read_text(encoding="utf-8"))
    t = bundle["totals"]

    df = read_global()
    live = reachable(df)

    assert t["domains"] == len(df)
    assert t["reachable_domains"] == len(live)
    assert t["urls"] == len({u for u in live["final_url"].dropna() if isinstance(u, str)})
    assert t["urls"] < t["reachable_domains"], "URLs should be fewer than domains"
    assert t["redirected_reachable"] <= t["redirected_domains"]
    assert t["redirected_reachable"] > 0


def test_registry_rows_carry_a_clickable_url():
    bundle = json.loads((REPO / "dashboard" / "static" / "registry.json").read_text(encoding="utf-8"))
    rows = bundle["rows"]
    assert len(rows) == bundle["totals"]["domains"]

    reachable_rows = [r for r in rows if r["reachable"]]
    assert reachable_rows
    for r in reachable_rows[:50]:
        assert r["url"], f"{r['domain']} is reachable but has no URL"
        assert r["url"].startswith(("http://", "https://")), r["url"]


def test_registry_country_filter_is_complete():
    bundle = json.loads((REPO / "dashboard" / "static" / "registry.json").read_text(encoding="utf-8"))
    countries = bundle["countries"]
    assert len(countries) == bundle["totals"]["countries"]

    total = sum(c["domains"] for c in countries)
    assert total == bundle["totals"]["domains"], "country counts do not sum to the total"

    for c in countries:
        assert c["code"], "a country entry has no code"
        assert c["name"], f"{c['code']} has no display name"
        assert c["domains"] > 0
