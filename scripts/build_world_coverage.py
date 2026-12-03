"""Join ISO-3166 geographies, catalogue assignments and canonical observations.

Assignments describe available cloud vantages under the selector's distance
policy. They are not historical measurement provenance: recorded probe regions
are retained separately, including geographies measured from several regions.
Coordinates come only from the infrastructure model used by the map builder.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pycountry

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

from services.infrastructure.catalog import load_catalog, regions_from_catalog
from services.infrastructure.vantage import (
    MAX_NEAREST_KM,
    REGION_COORDS,
    VantageClass,
    VantageSelector,
)

OUT = REPO / "dashboard" / "static" / "world.json"

def build() -> dict:
    catalog = load_catalog()
    regions = regions_from_catalog(catalog)
    region_by_id = {r.id: r for r in regions}
    missing_coords = set(region_by_id) - set(REGION_COORDS)
    if missing_coords:
        raise ValueError(f"Catalogue regions without coordinates: {sorted(missing_coords)}")
    selector = VantageSelector(regions)

    stats: dict[str, dict] = {}
    from global_dataset import read_global, reachable

    df = read_global()
    measured = set(df["probe_country"].dropna().unique())
    unknown_countries = measured - {c.alpha_2 for c in pycountry.countries}
    unknown_regions = set(df["probe_region"].dropna().unique()) - set(region_by_id)
    if unknown_countries or unknown_regions:
        raise ValueError(
            f"Unmapped measurement geographies: {sorted(unknown_countries)}; "
            f"regions: {sorted(unknown_regions)}"
        )
    for column in ("probe_country", "probe_region", "probe_region_country", "domestic_probe"):
        if df[column].isna().any():
            raise ValueError(f"Missing measurement provenance: {column}")
    region_countries = df["probe_region"].map({r.id: r.country for r in regions})
    if not (region_countries == df["probe_region_country"]).all():
        raise ValueError("Recorded probe countries disagree with the region catalogue")
    if not (df["domestic_probe"] == (df["probe_country"] == region_countries)).all():
        raise ValueError("Recorded domestic flags disagree with probe countries")

    for code, group in df.groupby("probe_country"):
        up = reachable(group)
        observed = []
        for region_id, rows in group.groupby("probe_region"):
            region = region_by_id[region_id]
            observed.append({
                "region": region.id,
                "city": region.city,
                "country": region.country,
                "domains": int(len(rows)),
                "reachable": int(len(reachable(rows))),
                "domestic": region.country == code,
            })
        stats[code] = {
            "domains": int(len(group)),
            "reachable": int(len(up)),
            "urls": int(up["final_url"].nunique()),
            "domestic_domains": int(group["domestic_probe"].sum()),
            "observed_probes": observed,
            "maturity": (
                round(float(up["observatory_maturity_score"].mean()), 1)
                if len(up)
                else None
            ),
            "accessibility": (
                round(float(up["sub_accessibility_score"].mean()), 1) if len(up) else None
            ),
            "security": (
                round(float(up["sub_security_headers_score"].mean()), 1) if len(up) else None
            ),
            "median_ttfb_ms": (
                int(round(float(up["sub_response_latency_ms"].median()))) if len(up) else None
            ),
        }

    region_usage: dict[str, dict] = {}
    for region_id, group in df.groupby("probe_region"):
        up = reachable(group)
        region_usage[str(region_id).lower()] = {
            "rows": int(len(group)),
            "reachable": int(len(up)),
            "targets": int(group["probe_country"].nunique()),
        }

    countries = []
    for c in pycountry.countries:
        code = c.alpha_2
        v = selector.select(code)
        d = v.as_dict()
        s = stats.get(code)

        if v.vantage_class is VantageClass.DOMESTIC:
            status = "operational" if s else "domestic_ready"
            note = "A domestic cloud region is available."
        elif v.vantage_class is VantageClass.NEAREST:
            status = "nearest_measured" if s else "nearest_available"
            note = "No domestic cloud region is available; the default is a foreign vantage."
        else:
            status = "unmeasurable"
            note = v.reason
        note += (
            " Results use the recorded probes below, which can differ from the current default."
            if s else " No measurements in this release."
        )

        countries.append(
            {
                "code": code,
                "name": c.name,
                "status": status,
                "vantage_class": d["vantage_class"],
                "probe_region": d["region_id"],
                "probe_city": d["region_city"],
                "probe_country": d["region_country"],
                "distance_km": d["distance_km"],
                "can_claim_domestic": d["can_claim_domestic"],
                "measured": code in measured,
                "domains": s["domains"] if s else 0,
                "reachable": s["reachable"] if s else 0,
                "urls": s["urls"] if s else 0,
                "domestic_domains": s["domestic_domains"] if s else 0,
                "nearest_domains": s["domains"] - s["domestic_domains"] if s else 0,
                "observed_probes": s["observed_probes"] if s else [],
                "maturity": s["maturity"] if s else None,
                "accessibility": s["accessibility"] if s else None,
                "security": s["security"] if s else None,
                "median_ttfb_ms": s["median_ttfb_ms"] if s else None,
                "note": note,
            }
        )

    countries.sort(key=lambda x: x["name"])

    from collections import Counter

    counts = Counter(x["status"] for x in countries)
    vantage_counts = Counter(x["vantage_class"] for x in countries)

    probes = []
    for r in regions:
        lat, lon = REGION_COORDS[r.id]
        usage = region_usage.get(r.id, {"rows": 0, "reachable": 0, "targets": 0})
        probes.append(
            {
                "id": r.id,
                "city": r.city,
                "country": r.country,
                "continent": r.continent,
                "lat": lat,
                "lon": lon,
                "rows": usage["rows"],
                "reachable": usage["reachable"],
                "targets": usage["targets"],
                "used": usage["rows"] > 0,
            }
        )
    probes.sort(key=lambda p: (-p["rows"], p["id"]))

    return {
        "generated_from": "Vultr region catalogue + country centroids + canonical release",
        "catalog_source": catalog["fetched_from"] + "/regions",
        "total_countries": len(countries),
        "total_domains": int(len(df)),
        "reachable_domains": int(len(reachable(df))),
        "resolved_urls": int(reachable(df)["final_url"].nunique()),
        "status_counts": dict(counts),
        "vantage_counts": dict(vantage_counts),
        "countries": countries,
        "probes": probes,
        "regions_total": len(regions),
        "regions_used": sum(1 for p in probes if p["used"]),
        "regions_countries": len({r.country for r in regions}),
        "max_nearest_km": MAX_NEAREST_KM,
    }


def main() -> int:
    payload = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    OUT.with_suffix(".js").write_text(
        "window.WORLD_DATA=" + json.dumps(payload, separators=(",", ":"), allow_nan=False) + ";",
        encoding="utf-8",
    )

    print(f"wrote {OUT}")
    print(f"  geographies: {payload['total_countries']}")
    print(f"  domains: {payload['total_domains']}; reachable: {payload['reachable_domains']}; "
          f"distinct reachable URLs: {payload['resolved_urls']}")
    print("  by status:")
    for k, v in sorted(payload["status_counts"].items()):
        print(f"    {k:20s} {v}")
    print("  by vantage class:")
    for k, v in sorted(payload["vantage_counts"].items()):
        print(f"    {k:20s} {v}")
    print(f"  probe regions: {payload['regions_used']}/{payload['regions_total']} used")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
