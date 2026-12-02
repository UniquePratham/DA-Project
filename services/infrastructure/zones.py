"""Geographic zones and the default probe assigned to each.

The problem this solves
-----------------------
A cloud provider operates in 20 countries, so a domestic probe exists for only
those. Of the remaining 229, 228 receive a nearest-probe assignment; the
remaining country has no supported centroid. Choosing
"the nearest region" per country is defensible but produces 228 different
answers, which makes a research paper's base case impossible to state: every
country has its own probe, its own distance, and its own latency baseline.

This module assigns countries with a defined zone to one of **eight geographic
zones** and gives each zone **one default probe region**. Three uninhabited
territories remain explicitly unclassified. A country with a domestic region
keeps it — that is always the better vantage. Every other zoned country is
assigned to its zone's default probe when it is within the distance cap;
otherwise it is marked unmeasurable. The base case is one sentence per zone:

    "South Asia is measured from Delhi NCR (del)."

That is a stated assumption a reader can check, not a per-country accident.

What is a fact and what is a choice
-----------------------------------
* **Zone membership is a geographic fact.** India is in South Asia; Brazil is in
  South America. The table below is a lookup, not a measurement.
* **The default probe per zone is a choice.** Among zone members without a
  domestic region, it is the region covering the most members within a distance
  cap, then the one with the lowest mean distance. Domestic members keep their
  own regions and do not influence this choice.
* **The distance cap is a choice.** Beyond 6,000 km a latency figure describes
  the path rather than the portal, so a country whose zone default is farther
  than that is marked `unmeasurable` rather than measured badly.

Every assignment carries its reason, so a reader can audit why a country was
measured from where it was.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum

#: Beyond this distance a latency measurement says more about the path than the
#: portal. Same threshold as the vantage model, so the two agree.
MAX_ZONE_DISTANCE_KM = 6000.0


class Zone(str, Enum):
    """Eight geographic zones. Membership is a fact; the probe is a choice."""

    NORTH_AMERICA = "north_america"
    LATIN_AMERICA = "latin_america"
    WESTERN_EUROPE = "western_europe"
    EASTERN_EUROPE = "eastern_europe"
    MIDDLE_EAST = "middle_east"
    AFRICA = "africa"
    SOUTH_ASIA = "south_asia"
    EAST_ASIA_PACIFIC = "east_asia_pacific"


ZONE_LABELS: dict[Zone, str] = {
    Zone.NORTH_AMERICA: "North America",
    Zone.LATIN_AMERICA: "Latin America",
    Zone.WESTERN_EUROPE: "Western Europe",
    Zone.EASTERN_EUROPE: "Eastern Europe & Central Asia",
    Zone.MIDDLE_EAST: "Middle East",
    Zone.AFRICA: "Africa",
    Zone.SOUTH_ASIA: "South Asia",
    Zone.EAST_ASIA_PACIFIC: "East Asia & Pacific",
}

#: The default probe region for each zone. Chosen by
#: ``scripts/verify_zone_defaults.py``: among regions **inside the zone**, the
#: one that puts the most non-domestic zone members within the distance cap,
#: then the lowest mean distance. Domestic members keep their own regions. A
#: probe outside the zone is rejected even when it is closer.
#:
#: Latin America has only Sao Paulo and Santiago, and neither covers the
#: Caribbean; East Asia & Pacific is too wide for any single region. The
#: countries a zone default cannot reach are marked unmeasurable rather than
#: measured badly.
ZONE_DEFAULT_REGION: dict[Zone, str] = {
    Zone.NORTH_AMERICA: "ewr",       # New Jersey: 3/3 non-domestic members
    Zone.LATIN_AMERICA: "scl",       # Santiago: 44/47, the best of two in-zone regions
    Zone.WESTERN_EUROPE: "cdg",      # Paris: 24/24, lowest mean distance
    Zone.EASTERN_EUROPE: "waw",      # Warsaw: 28/28, the only in-zone region
    Zone.MIDDLE_EAST: "tlv",         # Tel Aviv: 14/14, the only in-zone region
    Zone.AFRICA: "jnb",              # Johannesburg: 49/59, the only in-zone region
    Zone.SOUTH_ASIA: "del",          # Delhi NCR: 7/7, lowest mean distance
    Zone.EAST_ASIA_PACIFIC: "mel",   # Melbourne: 29/44 non-domestic members within the cap
}

#: Zone membership for every ISO-3166 alpha-2 code. A geographic fact table.
#: Countries not listed fall back to `None` and are reported as unclassified
#: rather than silently assigned to a zone.
ZONE_MEMBERS: dict[Zone, tuple[str, ...]] = {
    Zone.NORTH_AMERICA: (
        "US", "CA", "MX", "BM", "GL", "PM",
    ),
    Zone.LATIN_AMERICA: (
        "AR", "BO", "BR", "CL", "CO", "CR", "CU", "DO", "EC", "SV", "GT", "GY",
        "HT", "HN", "NI", "PA", "PY", "PE", "PR", "SR", "UY", "VE", "BZ",
        "AG", "AI", "AW", "BB", "BL", "BQ", "BS", "CW", "DM", "GD", "GP", "JM",
        "KN", "KY", "LC", "MF", "MQ", "MS", "SX", "TC", "TT", "VC", "VG", "VI",
        "FK", "GF",
    ),
    Zone.WESTERN_EUROPE: (
        "AD", "AT", "BE", "CH", "DE", "DK", "ES", "FI", "FO", "FR", "GB", "GI",
        "GR", "IE", "IS", "IT", "LI", "LU", "MC", "MT", "NL", "NO", "PT", "SE",
        "SM", "VA", "AX", "GG", "IM", "JE", "SJ",
    ),
    Zone.EASTERN_EUROPE: (
        "AL", "BA", "BG", "BY", "CY", "CZ", "EE", "HR", "HU", "LT", "LV", "MD",
        "ME", "MK", "PL", "RO", "RS", "RU", "SI", "SK", "UA", "GE", "AM", "AZ",
        "KZ", "KG", "TJ", "TM", "UZ",
    ),
    Zone.MIDDLE_EAST: (
        "AE", "BH", "IL", "IQ", "IR", "JO", "KW", "LB", "OM", "PS", "QA", "SA",
        "SY", "TR", "YE",
    ),
    Zone.AFRICA: (
        "AO", "BF", "BI", "BJ", "BW", "CD", "CF", "CG", "CI", "CM", "CV", "DJ",
        "DZ", "EG", "EH", "ER", "ET", "GA", "GH", "GM", "GN", "GQ", "GW", "KE",
        "KM", "LR", "LS", "LY", "MA", "MG", "ML", "MR", "MU", "MW", "MZ", "NA",
        "NE", "NG", "RE", "RW", "SC", "SD", "SH", "SL", "SN", "SO", "SS", "ST",
        "SZ", "TD", "TG", "TN", "TZ", "UG", "YT", "ZA", "ZM", "ZW", "IO", "TF",
    ),
    Zone.SOUTH_ASIA: (
        "IN", "AF", "BD", "BT", "LK", "MV", "NP", "PK",
    ),
    Zone.EAST_ASIA_PACIFIC: (
        "AU", "BN", "CN", "FJ", "FM", "HK", "ID", "JP", "KH", "KI", "KP", "KR",
        "LA", "MH", "MM", "MN", "MO", "MP", "MY", "NC", "NF", "NR", "NU", "NZ",
        "PF", "PG", "PH", "PW", "SB", "SG", "TH", "TL", "TO", "TV", "TW", "VN",
        "VU", "WF", "WS", "AS", "CC", "CK", "CX", "GU", "HM", "PN", "TK", "UM",
    ),
}

#: Reverse lookup, built once.
_COUNTRY_ZONE: dict[str, Zone] = {
    code: zone for zone, codes in ZONE_MEMBERS.items() for code in codes
}


def zone_of(country: str) -> Zone | None:
    """The zone a country belongs to, or ``None`` if it is not classified."""
    return _COUNTRY_ZONE.get(country.upper())


def zone_label(zone: Zone | None) -> str:
    """Human-readable zone name."""
    return ZONE_LABELS[zone] if zone else "Unclassified"


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance between two (lat, lon) points, in kilometres."""
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


@dataclass(frozen=True)
class ZoneAssignment:
    """Where a country is measured from, and why."""

    country: str
    zone: Zone | None
    probe_region: str | None
    probe_country: str | None
    distance_km: float | None
    is_domestic: bool
    measurable: bool
    reason: str

    def as_dict(self) -> dict:
        return {
            "country": self.country,
            "zone": self.zone.value if self.zone else None,
            "zone_label": zone_label(self.zone),
            "probe_region": self.probe_region,
            "probe_country": self.probe_country,
            "distance_km": round(self.distance_km) if self.distance_km is not None else None,
            "is_domestic": self.is_domestic,
            "measurable": self.measurable,
            "reason": self.reason,
        }


@dataclass
class ZoneSelector:
    """Assigns a country to a zone and a default probe when available.

    Args:
        regions: The available probe regions, each with ``id``, ``country``,
            ``city`` and a coordinate in ``coords``.
        coords: Region id to (lat, lon).
        centroids: Country code to (lat, lon).
    """

    regions: list
    coords: dict[str, tuple[float, float]]
    centroids: dict[str, tuple[float, float]]
    _by_id: dict = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        self._by_id = {r.id: r for r in self.regions if r.id in self.coords}

    def _region(self, region_id: str):
        return self._by_id.get(region_id)

    def select(self, country: str) -> ZoneAssignment:
        code = country.upper()
        zone = zone_of(code)

        # 1. A domestic region always wins. It is the only vantage that supports
        #    a claim about what a citizen of that country experiences.
        domestic = [r for r in self._by_id.values() if r.country == code]
        if domestic:
            r = domestic[0]
            return ZoneAssignment(
                country=code,
                zone=zone,
                probe_region=r.id,
                probe_country=r.country,
                distance_km=0.0,
                is_domestic=True,
                measurable=True,
                reason=f"Domestic region in {r.city}.",
            )

        # 2. No zone means no defensible default. Say so rather than guess.
        if zone is None:
            return ZoneAssignment(
                country=code,
                zone=None,
                probe_region=None,
                probe_country=None,
                distance_km=None,
                is_domestic=False,
                measurable=False,
                reason="No zone on record; cannot assign a default probe.",
            )

        # 3. The zone's default probe.
        region_id = ZONE_DEFAULT_REGION[zone]
        region = self._region(region_id)
        centroid = self.centroids.get(code)

        if region is None or centroid is None:
            return ZoneAssignment(
                country=code,
                zone=zone,
                probe_region=region_id,
                probe_country=None,
                distance_km=None,
                is_domestic=False,
                measurable=False,
                reason=(
                    f"Zone default {region_id} is unavailable or the country has no "
                    "centroid; cannot compute a distance."
                ),
            )

        distance = haversine_km(centroid, self.coords[region_id])
        measurable = distance <= MAX_ZONE_DISTANCE_KM

        return ZoneAssignment(
            country=code,
            zone=zone,
            probe_region=region.id,
            probe_country=region.country,
            distance_km=distance,
            is_domestic=False,
            measurable=measurable,
            reason=(
                f"{zone_label(zone)} default probe is {region.city}, {region.country}, "
                f"{distance:.0f} km away. "
                + (
                    "Measures a foreign client's view, not a citizen's."
                    if measurable
                    else "Beyond the distance cap, so a latency figure would describe the path."
                )
            ),
        )

    def select_all(self, countries: list[str]) -> list[ZoneAssignment]:
        return [self.select(c) for c in countries]

    def zone_summary(self, countries: list[str]) -> dict[str, dict]:
        """Per-zone counts, for the paper's base-case table."""
        out: dict[str, dict] = {}
        for a in self.select_all(countries):
            key = a.zone.value if a.zone else "unclassified"
            row = out.setdefault(
                key,
                {
                    "zone": key,
                    "label": zone_label(a.zone),
                    "default_region": ZONE_DEFAULT_REGION.get(a.zone) if a.zone else None,
                    "countries": 0,
                    "domestic": 0,
                    "measurable": 0,
                    "unmeasurable": 0,
                    "max_distance_km": 0,
                },
            )
            row["countries"] += 1
            if a.is_domestic:
                row["domestic"] += 1
            if a.measurable:
                row["measurable"] += 1
            else:
                row["unmeasurable"] += 1
            if a.distance_km is not None:
                row["max_distance_km"] = max(row["max_distance_km"], round(a.distance_km))
        return out
