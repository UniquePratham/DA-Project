"""Build the registry bundle: one row per measured domain, with its URL.

The registry needs more than the measurement table carries:

* **The resolved URL.** A domain is not a URL. 222 of 573 reachable domains
  redirect to a *different host* — `abs.gov.au` to `www.abs.gov.au`,
  `aap.gov.md` to `inamp.gov.md`. The registry must show where a click actually
  lands, and the count of distinct URLs is a different number from the count of
  domains.
* **The zone and its default probe**, so a row can be filtered by zone and the
  paper's base case is visible per row.
* **A country filter list**, built from the data rather than hardcoded.

Output: ``dashboard/static/registry.json`` and ``registry.js``.

Usage:
    python scripts/build_registry_data.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

import pycountry  # noqa: E402

from global_dataset import country_name, read_global, reachable  # noqa: E402
from services.infrastructure.catalog import load_catalog, regions_from_catalog  # noqa: E402
from services.infrastructure.vantage import CENTROIDS, REGION_COORDS  # noqa: E402
from services.infrastructure.zones import ZoneSelector  # noqa: E402

OUT = REPO / "dashboard" / "static" / "registry.json"


def host_of(url: str | None) -> str | None:
    """The host a URL points at, without scheme, port or path."""
    if not url:
        return None
    m = re.match(r"^[a-z]+://([^/:]+)", url, re.I)
    return m.group(1).lower() if m else None


def main() -> int:
    df = read_global()

    catalog = load_catalog()
    regions = regions_from_catalog(catalog)
    selector = ZoneSelector(regions=regions, coords=REGION_COORDS, centroids=CENTROIDS)
    zone_by_country = {c: selector.select(c).as_dict() for c in df["probe_country"].dropna().unique()}

    rows = []
    for r in df.itertuples(index=False):
        code = r.probe_country
        z = zone_by_country.get(code, {})
        final_url = r.final_url if isinstance(r.final_url, str) and r.final_url else None
        target_host = host_of(final_url)
        reachable_flag = bool(r.is_reachable) if r.is_reachable is not None else False

        rows.append(
            {
                "domain": r.domain_name,
                "url": final_url,
                "host": target_host,
                "redirected": bool(target_host and target_host != r.domain_name.lower()),
                "country": code,
                "country_name": country_name(code),
                "zone": z.get("zone"),
                "zone_label": z.get("zone_label"),
                "probe_region": r.probe_region,
                "domestic": bool(r.domestic_probe) if r.domestic_probe is not None else False,
                "reachable": reachable_flag,
                "status": int(r.status_code) if r.status_code == r.status_code else None,
                "reason": r.measurement_reason,
                "acc": round(float(r.sub_accessibility_score), 1)
                if r.sub_accessibility_score == r.sub_accessibility_score
                else None,
                "sec": round(float(r.sub_security_headers_score), 1)
                if r.sub_security_headers_score == r.sub_security_headers_score
                else None,
                "mat": round(float(r.observatory_maturity_score), 1)
                if r.observatory_maturity_score == r.observatory_maturity_score
                else None,
                "ttfb": round(float(r.sub_response_latency_ms), 1)
                if r.sub_response_latency_ms == r.sub_response_latency_ms
                else None,
                "arch": r.sub_cms_architecture if isinstance(r.sub_cms_architecture, str) else None,
            }
        )

    rows.sort(key=lambda x: (x["country_name"] or "", x["domain"]))

    live = reachable(df)
    live_urls = {r.final_url for r in live.itertuples(index=False) if isinstance(r.final_url, str)}
    redirected_all = sum(1 for x in rows if x["redirected"])
    redirected_live = sum(1 for x in rows if x["redirected"] and x["reachable"])

    # Country filter list, from the data.
    countries = {}
    for x in rows:
        c = countries.setdefault(
            x["country"],
            {
                "code": x["country"],
                "name": x["country_name"],
                "zone": x["zone"],
                "zone_label": x["zone_label"],
                "domains": 0,
                "reachable": 0,
                "urls": set(),
            },
        )
        c["domains"] += 1
        if x["reachable"]:
            c["reachable"] += 1
        if x["url"]:
            c["urls"].add(x["url"])

    country_list = []
    for c in countries.values():
        country_list.append(
            {
                "code": c["code"],
                "name": c["name"],
                "zone": c["zone"],
                "zone_label": c["zone_label"],
                "domains": c["domains"],
                "reachable": c["reachable"],
                "urls": len(c["urls"]),
            }
        )
    country_list.sort(key=lambda c: (-c["domains"], c["name"] or ""))

    payload = {
        "generated_from": "data/real/global_measurements_canonical.csv",
        "totals": {
            "domains": len(rows),
            "reachable_domains": len(live),
            "urls": len(live_urls),
            "redirected_domains": redirected_all,
            "redirected_reachable": redirected_live,
            "countries": len(country_list),
        },
        "countries": country_list,
        "rows": rows,
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    OUT.with_suffix(".js").write_text(
        "window.REGISTRY_DATA=" + json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + ";",
        encoding="utf-8",
    )

    print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KB)")
    print(f"  domains            {payload['totals']['domains']:,}")
    print(f"  reachable domains  {payload['totals']['reachable_domains']:,}")
    print(f"  distinct URLs      {payload['totals']['urls']:,}")
    print(f"  redirected to a different host {payload['totals']['redirected_domains']:,} "
          f"({payload['totals']['redirected_reachable']:,} reachable)")
    print(f"  countries          {payload['totals']['countries']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
