"""Guards on the released dataset and the artefacts built from it.

These tests exist because two real defects shipped silently:

* Namibia's ISO code is ``NA``, which pandas treats as a missing value by
  default, so ten rows and one whole country vanished from every aggregate.
* The deck and the paper were built from different sector classifiers, so the
  same sector had two different security scores.

Each test here fails if either defect returns.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

from global_dataset import GLOBAL_CSV, read_global, reachable  # noqa: E402

import civicweb_observatory as cwo  # noqa: E402


def test_released_csv_exists():
    assert GLOBAL_CSV.exists(), f"missing released dataset at {GLOBAL_CSV}"


def test_default_reader_loses_namibia_and_ours_does_not():
    """The bug this module exists to prevent, demonstrated both ways."""
    naive = pd.read_csv(GLOBAL_CSV)
    assert naive["probe_country"].isna().sum() == 10, (
        "the default reader no longer drops Namibia; the guard below may be stale"
    )

    safe = read_global()
    assert safe["probe_country"].isna().sum() == 0
    assert (safe["probe_country"] == "NA").sum() == 10


def test_every_row_has_a_country():
    df = read_global()
    assert df["probe_country"].notna().all()
    assert df["probe_country"].nunique() == 82


def test_domestic_flag_is_structurally_true():
    """A row may only claim domestic when the probe region is in the country."""
    df = read_global()
    dom = df[df["domestic_probe"].fillna(False).astype(bool)]
    assert len(dom) > 0
    assert (dom["probe_region_country"] == dom["probe_country"]).all()


def test_unreachable_rows_carry_no_scores():
    """A host that did not serve an auditable page must not carry a content score.

    Latency is different: a host that answered ``HTTP 404`` or a WAF challenge
    has a real round-trip time even though there is no page to score. Those rows
    keep their latency and leave every content metric null.

    A host that returned ``HTTP 200`` with a body under 200 bytes is a third
    case: it answered, so it keeps its status, latency, byte count and hash, but
    there is no DOM to audit, so every content score is null. Scoring it would
    give an empty page 90.0 on accessibility, above the population mean.
    """
    df = read_global()
    down = df[~df["is_reachable"].fillna(False).astype(bool)]
    assert len(down) > 0

    for column in (
        "sub_accessibility_score",
        "sub_security_headers_score",
        "observatory_maturity_score",
        "sub_lcp_est_sec",
    ):
        assert down[column].isna().all(), f"{column} was filled for an unreachable host"

    # A latency is only present when the host actually answered.
    with_latency = down[down["sub_response_latency_ms"].notna()]
    assert len(with_latency) > 0
    assert with_latency["status_code"].notna().all()
    assert (with_latency["measurement_reason"] != "DNS or connection failure").all()

    # An empty body is recorded as such, not scored.
    empty = down[down["measurement_reason"] == "HTTP 200 with an empty body"]
    assert len(empty) > 0
    assert (empty["html_bytes"] < 200).all()
    assert empty["sha256"].notna().all()


def test_package_and_csv_agree():
    """The bundled Parquet must be the same release as the CSV."""
    csv = read_global()
    pkg = cwo.load()

    assert len(csv) == len(pkg)
    assert set(csv["domain_name"]) == set(pkg["domain_name"])
    assert csv["probe_country"].nunique() == pkg["probe_country"].nunique()
    assert csv["probe_region_country"].tolist() == pkg["probe_region_country"].tolist()


def test_package_vantage_matches_csv():
    csv = read_global()
    live = reachable(csv)
    dom = csv[csv["domestic_probe"].fillna(False).astype(bool)]
    near = csv[~csv["domestic_probe"].fillna(False).astype(bool)]
    dom_live = reachable(dom)

    table = cwo.vantage_comparison()
    assert table.loc["domestic", "domains"] == len(dom)
    assert table.loc["domestic", "reachable"] == len(dom_live)
    assert table.loc["domestic", "median_ttfb_ms"] == round(
        float(dom_live["sub_response_latency_ms"].median())
    )
    assert table.loc["nearest", "domains"] == len(csv) - len(dom)
    assert live["probe_country"].nunique() == cwo.describe_release()["countries_reachable"]
    assert set(dom["probe_country"]) & set(near["probe_country"]) == {"IL"}
    assert len(set(dom["probe_country"]) | set(near["probe_country"])) == 82


def test_sector_classifier_is_shared():
    """The deck and the package must not disagree about a sector."""
    from build_deck import classify as deck_classify

    for host in (
        "health.gov.example",
        "courts.gov.example",
        "education.gov.example",
        "gov.example",
        "police.gov.example",
    ):
        assert deck_classify(host) == cwo.classify_sector(host)


def test_deck_figures_match_the_dataset():
    """Every headline on the deck is computed, so it must equal the dataset."""
    from build_deck import figures

    f = figures()
    df = read_global()
    live = reachable(df)

    assert f["total"] == len(df)
    assert f["live"] == len(live)
    assert f["countries"] == df["probe_country"].nunique()
    assert f["reach"] == pytest.approx(len(live) / len(df) * 100, abs=0.05)
    assert f["acc"] == pytest.approx(live["sub_accessibility_score"].mean(), abs=0.05)
    assert f["sec"] == pytest.approx(live["sub_security_headers_score"].mean(), abs=0.05)


def test_deck_has_no_stale_india_figures():
    """The deck was rebuilt for the global release; old figures must not return."""
    from build_deck import build, figures

    html = build(figures())
    for stale in ("14,489", "12,092", "10,247", "7,542", "BharatGov", "36 States"):
        assert stale not in html, f"stale figure {stale!r} is back in the deck"


def test_dashboard_bundle_counts_rows_not_percentages():
    """A count must be counted, never derived by rounding a percentage.

    The dashboard once reported 647 reachable domains because it computed
    ``round(30.2 / 100 * 2143)`` instead of counting the rows. The deck said 648
    and the two artefacts disagreed on the same page.
    """
    import json

    bundle = json.loads((REPO / "dashboard" / "static" / "global.json").read_text(encoding="utf-8"))
    df = read_global()
    live = reachable(df)

    assert bundle["total_rows"] == len(df)
    assert bundle["reachable_rows"] == len(live)
    assert bundle["reachable_rows"] == 573
    assert bundle["overall_reach_pct"] == pytest.approx(len(live) / len(df) * 100, abs=0.05)

    # The bundle must carry an explicit count, and the dashboard must read it
    # rather than re-deriving it from the percentage.
    assert "reachable_rows" in bundle
    app_js = (REPO / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    assert "g.reachable_rows" in app_js, "the dashboard stopped reading the counted field"
    assert "overall_reach_pct / 100" not in app_js, (
        "the dashboard is deriving a count from a percentage again"
    )


def test_world_bundle_agrees_with_the_dataset():
    """World totals and country figures must use the canonical release."""
    import json

    world = json.loads((REPO / "dashboard" / "static" / "world.json").read_text(encoding="utf-8"))
    df = read_global()
    measured = set(df["probe_country"].dropna().unique())

    flagged = {c["code"] for c in world["countries"] if c["measured"]}
    assert flagged == measured
    assert len(flagged) == 82
    assert world["total_domains"] == len(df)
    assert world["reachable_domains"] == len(reachable(df))
    assert world["resolved_urls"] == reachable(df)["final_url"].nunique()

    for c in world["countries"]:
        group = df[df["probe_country"] == c["code"]]
        up = reachable(group)
        assert c["domains"] == len(group), c["code"]
        assert c["reachable"] == len(up), c["code"]
        assert c["urls"] == up["final_url"].nunique(), c["code"]
        for field, column in (
            ("accessibility", "sub_accessibility_score"),
            ("security", "sub_security_headers_score"),
            ("maturity", "observatory_maturity_score"),
        ):
            if up.empty:
                assert c[field] is None, (c["code"], field)
            else:
                assert c[field] == round(float(up[column].mean()), 1), (c["code"], field)
        assert c["median_ttfb_ms"] == (
            round(float(up["sub_response_latency_ms"].median())) if len(up) else None
        ), c["code"]


def test_world_observed_probes_follow_measurement_records():
    """A recommended probe cannot be substituted for a historical probe."""
    from build_world_coverage import build

    world = build()
    df = read_global()
    countries = {c["code"]: c for c in world["countries"]}
    for code, group in df.groupby("probe_country"):
        observed = {p["region"]: p for p in countries[code]["observed_probes"]}
        assert set(observed) == set(group["probe_region"]), code
        for region, rows in group.groupby("probe_region"):
            p = observed[region]
            assert p["domains"] == len(rows)
            assert p["reachable"] == len(reachable(rows))
            assert {p["country"]} == set(rows["probe_region_country"])
            assert p["domestic"] == bool((rows["probe_country"] == p["country"]).all())
    assert countries["GE"]["probe_region"] == "tlv"
    assert {p["region"] for p in countries["GE"]["observed_probes"]} == {"waw"}
    assert {p["domestic"] for p in countries["IL"]["observed_probes"]} == {True, False}


def test_world_probe_usage_reconciles_with_canonical_rows():
    from build_world_coverage import build

    world = build()
    df = read_global()
    probes = {p["id"]: p for p in world["probes"]}
    assert sum(p["rows"] for p in probes.values()) == len(df)
    assert sum(p["reachable"] for p in probes.values()) == len(reachable(df))
    for region, p in probes.items():
        rows = df[df["probe_region"] == region]
        assert p["rows"] == len(rows)
        assert p["reachable"] == len(reachable(rows))
        assert p["targets"] == rows["probe_country"].nunique()
        assert p["used"] == (len(rows) > 0)
        assert p["lat"] is not None and p["lon"] is not None


def test_world_builder_rejects_unknown_observed_regions(monkeypatch):
    import global_dataset
    from build_world_coverage import build

    rows = read_global().iloc[:1].copy()
    rows["probe_region"] = "unmapped-region"
    monkeypatch.setattr(global_dataset, "read_global", lambda: rows)
    with pytest.raises(ValueError, match="unmapped-region"):
        build()


def test_canonical_probe_normalization_preserves_measurements():
    from build_canonical_dataset import normalize_probe_provenance

    source = pd.DataFrame({
        "probe_country": ["NA", "IL"],
        "probe_region": ["jnb", "waw"],
        "probe_region_country": ["JNB", "WAW"],
        "domestic_probe": [False, False],
        "sub_response_latency_ms": [123.0, 456.0],
    })
    original = source.copy(deep=True)
    normalized = normalize_probe_provenance(source)
    pd.testing.assert_frame_equal(source, original)
    pd.testing.assert_frame_equal(
        normalized.drop(columns="probe_region_country"),
        source.drop(columns="probe_region_country"),
    )
    assert normalized["probe_region_country"].tolist() == ["ZA", "PL"]


def test_canonical_probe_normalization_rejects_unexplained_country():
    from build_canonical_dataset import normalize_probe_provenance

    source = read_global().iloc[:1].copy()
    source["probe_region_country"] = "US"
    with pytest.raises(ValueError, match="Unresolved probe provenance"):
        normalize_probe_provenance(source)


def test_world_map_covers_every_measured_country():
    """Every ISO country must have clickable geometry or a centroid marker."""
    import json
    import pycountry

    raw = (REPO / "dashboard" / "static" / "world_map.js").read_text(encoding="utf-8")
    payload = json.loads(raw[raw.index("=") + 1:].rstrip().rstrip(";"))

    drawn = {c["code"] for c in payload["countries"]}
    marked = {m["code"] for m in payload.get("markers", [])}

    all_countries = {country.alpha_2 for country in pycountry.countries}
    missing = all_countries - drawn - marked
    assert not missing, f"countries with no geometry and no marker: {sorted(missing)}"
    missing_points = all_countries - set(payload["country_points"])
    assert missing_points == {"AQ"}


def test_coastline_arcs_exclude_shared_borders_in_either_direction():
    from scripts.build_world_map import coastline_arc_ids

    geometries = [
        {"type": "Polygon", "arcs": [[0, 1]]},
        {"type": "MultiPolygon", "arcs": [[[~0, 2]], [[3]]]},
    ]
    assert coastline_arc_ids(geometries) == {1, 2, 3}


def test_open_geographic_path_does_not_close_across_an_inland_gap():
    from scripts.build_world_map import line_to_path

    assert line_to_path([(-10.0, 18.0), (0.0, 36.0), (10.0, 18.0)]) == (
        "M472.2 200.0L500.0 150.0L527.8 200.0"
    )
    wrapped = line_to_path([(170.0, 0.0), (-170.0, 0.0)])
    assert wrapped == "M972.2 250.0L1000.0 250.0M0.0 250.0L27.8 250.0"
    assert line_to_path([(180.0, 0.0), (-180.0, 0.0)]) == (
        "M1000.0 250.0L1000.0 250.0M0.0 250.0L0.0 250.0"
    )


def test_world_coastline_highlight_excludes_shared_us_border_segments():
    import json
    import re
    from scripts.build_world_map import TOPO, decode_arcs

    raw = (REPO / "dashboard" / "static" / "world_map.js").read_text(encoding="utf-8")
    payload = json.loads(raw.split("=", 1)[1].rstrip(";"))
    coastline = next(c["coastline"] for c in payload["countries"] if c["code"] == "US")
    assert coastline and "Z" not in coastline

    def edge(a, b):
        return tuple(sorted((a, b)))

    highlighted = set()
    for subpath in coastline.split("M"):
        values = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", subpath)]
        points = list(zip(values[::2], values[1::2]))
        highlighted.update(edge(a, b) for a, b in zip(points, points[1:]) if a != b)

    source = json.loads(TOPO.read_text(encoding="utf-8"))
    us_arcs, other_arcs = set(), set()
    for geometry in source["objects"]["countries"]["geometries"]:
        polygons = [geometry["arcs"]] if geometry["type"] == "Polygon" else geometry["arcs"]
        target = us_arcs if str(geometry.get("id")) == "840" else other_arcs
        target.update(ref if ref >= 0 else ~ref for poly in polygons for ring in poly for ref in ring)
    shared = us_arcs & other_arcs
    assert shared
    arcs = decode_arcs(source)
    for index in shared:
        points = [(round((lon + 180) / 360 * 1000, 1), round((90 - lat) / 180 * 500, 1))
                  for lon, lat in arcs[index]]
        assert not {edge(a, b) for a, b in zip(points, points[1:]) if a != b} & highlighted


def test_world_connection_splits_at_antimeridian_without_a_map_wide_chord():
    import re
    from scripts.build_world_map import geographic_connection, project, WIDTH

    path = geographic_connection((-13.3, -176.2), (-33.9, 151.2))
    pieces = [part for part in path.split("M") if part]
    assert len(pieces) == 2
    points = []
    for piece in pieces:
        nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", piece)]
        segment = list(zip(nums[::2], nums[1::2]))
        assert all(abs(a[0] - b[0]) < WIDTH / 2 for a, b in zip(segment, segment[1:]))
        points.extend(segment)
    assert points[0] == pytest.approx(project(-176.2, -13.3), abs=0.1)
    assert points[-1] == pytest.approx(project(151.2, -33.9), abs=0.1)
    assert pieces[0].split("L")[-1].startswith("0.0 ")
    assert pieces[1].startswith("1000.0 ")


def test_world_connection_is_a_geographic_arc_with_exact_endpoints():
    import re
    from scripts.build_world_map import geographic_connection, project

    path = geographic_connection((50.0, -100.0), (50.0, 100.0))
    nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", path)]
    points = list(zip(nums[::2], nums[1::2]))
    assert points[0] == pytest.approx(project(-100.0, 50.0), abs=0.1)
    assert points[-1] == pytest.approx(project(100.0, 50.0), abs=0.1)
    assert min(y for _, y in points) < project(0.0, 65.0)[1]
    assert geographic_connection((0.0, 0.0), (0.0, 0.0)) == "M500.0 250.0"


def test_canonical_release_has_one_row_per_host():
    """The raw log is append-only; the release must be deduplicated.

    128 hosts were measured in more than one job, giving 2,143 rows for 2,011
    domains. Aggregating the raw log double-counts them in every mean.
    """
    from global_dataset import RAW_CSV

    raw = read_global(RAW_CSV)
    canonical = read_global()

    assert len(raw) > len(canonical), "the raw log is no longer larger than the release"
    assert raw["domain_name"].duplicated().any(), "the raw log no longer has duplicates"
    assert not canonical["domain_name"].duplicated().any(), "the release has duplicate hosts"
    assert len(canonical) == canonical["domain_name"].nunique()


def test_canonical_release_refuses_to_score_an_empty_body():
    """An empty document is unmeasurable, not accessible.

    The crawler's coverage terms scored a zero-byte body at 90.0 because there
    were no images and no form fields to fail. That is above the population
    mean, so an empty page outranked a real one.
    """
    df = read_global()
    live = reachable(df)

    assert (live["html_bytes"] >= 200).all(), "a body under 200 bytes is still scored"
    assert live["sub_accessibility_score"].notna().all()

    empty = df[df["measurement_reason"] == "HTTP 200 with an empty body"]
    assert len(empty) > 0
    assert empty["sub_accessibility_score"].isna().all()
    assert empty["observatory_maturity_score"].isna().all()


def test_dataset_audit_passes():
    """Run the full consistency audit as a test."""
    import subprocess
    import os

    result = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "audit_dataset.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(REPO),
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert result.returncode == 0, f"audit failed:\n{result.stdout[-3000:]}"
