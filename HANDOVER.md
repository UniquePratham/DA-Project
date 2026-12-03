# CivicWeb Observatory — Handover Document

**Project:** A cross-country measurement of public-sector web infrastructure
**Institution:** Department of Computer Science and Engineering, Indian Institute of Technology Kharagpur (Group 12)
**Subject:** Data Analytics
**Authors:** Pratham Agarwal, Amit Kumar Bairagi, Vishwajeet Nand Yaduraj
**Date:** November 2026

---

## 1. What this project is

CivicWeb Observatory measures the publicly observable web infrastructure of
governments across **82 countries**: **2,011 domains**, each carrying the vantage
point that produced it.

The methodological problem is the point of the project. A cloud provider operates
in only 20 countries, so a domestic probe is impossible in most of the world.
Rather than exclude those countries or pretend a foreign probe is domestic, every
row records `domestic_probe` — true only when the probe's region country equals
the target country. That single column is what makes the paper's main result
possible: median TTFB is **479 ms** for domestic rows and **1,156 ms** for
nearest-probe rows. This **677 ms aggregate difference is descriptive, not
causal**: only Israel appears in both cohorts, so country and site composition
are confounders.

---

## 2. The released dataset

### A. Headline figures

| | |
|---|---|
| Domains measured | 2,011 |
| Countries | 82 |
| Reachable | 573 (28.5%) |
| Countries with a reachable domain | 72 |
| Domestic-probe rows | 1,360 across 19 countries |
| Nearest-probe rows | 651 across 64 countries |
| Mean accessibility | 86.1 / 100 |
| Mean security | 40.8 / 100 |
| Mean maturity | 59.0 / 100 |
| Median TTFB | 632 ms |
| HTTPS enforced | 99.8% |
| Multilingual | 41.2% |
| Mobile viewport | 80.3% |
| robots-disallowed | 76 |
| WAF-blocked | 46 |
| Distinct URLs (reachable) | 564 |
| Domains redirecting to a different host | 240 (222 reachable) |

Reproduce every one of these with:

```bash
python scripts/verify_paper_figures.py
```

### B. The vantage split

| Vantage | Domains | Reach | Accessibility | Security | Maturity | Median TTFB |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| domestic | 1,360 | 29.3% | 87.0 | 44.2 | 61.3 | **479 ms** |
| nearest | 651 | 26.9% | 84.0 | 33.2 | 53.8 | **1,156 ms** |

These are aggregate cohorts, not matched-country estimates. Only Israel
appears in both, so the median difference cannot be attributed to distance.

### C. The zone base case

Every country is assigned to one of **eight geographic zones**, each with **one
default probe**. Zone membership is a geographic fact; the default probe is a
choice, made as the in-zone region that covers the most non-domestic zone
members within the 6,000 km cap, then has the lowest mean distance for them.

| Zone | Default probe | Countries | Domestic | Measurable | Unmeasurable |
| :--- | :--- | ---: | ---: | ---: | ---: |
| North America | `ewr` New Jersey | 6 | 3 | 6 | 0 |
| Latin America | `scl` Santiago | 49 | 2 | 46 | 3 |
| Western Europe | `cdg` Paris | 31 | 7 | 31 | 0 |
| Eastern Europe & Central Asia | `waw` Warsaw | 29 | 1 | 29 | 0 |
| Middle East | `tlv` Tel Aviv | 15 | 1 | 15 | 0 |
| Africa | `jnb` Johannesburg | 60 | 1 | 50 | 10 |
| South Asia | `del` Delhi NCR | 8 | 1 | 8 | 0 |
| East Asia & Pacific | `mel` Melbourne | 48 | 4 | 33 | 15 |
| Unclassified | — | 3 | 0 | 0 | 3 |

`scripts/verify_zone_defaults.py` proves each default is the best in-zone
choice, and fails if a catalogue region has no coordinate.

### D. Domains and URLs

A domain is not a URL. 240 of 573 reachable domains resolve to a different host,
so the estate is 573 hostnames but 564 distinct URLs. Both counts are reported.

### E. Sector table

Sector is inferred from the hostname. A sector mean is reported only when at
least ten of its domains answered; below that the mean is one or two portals
wearing a sector label.

| Sector | Domains | Reachable | Accessibility | Security |
| :--- | ---: | ---: | ---: | ---: |
| general | 1,354 | 393 | 86.4 | 44.9 |
| education | 420 | 129 | 85.2 | **26.6** |
| judiciary | 62 | 24 | 81.8 | 34.6 |
| health | 62 | 12 | 88.1 | 50.4 |

Excluded for insufficient reachable domains: transport (41 domains, 9 reachable),
finance (29, 3), social (11, 2), police (16, 1), agriculture (9, 0), defence (6, 0),
environment (1, 0).

### F. Files

| Path | What it is |
| :--- | :--- |
| `data/real/global_measurements_canonical.csv` | **The source of truth.** 2,011 rows, 26 columns, full provenance |
| `data/real/global_measurements.csv` | The append-only raw log. 2,143 rows for 2,011 hosts; never aggregate it directly |
| `dashboard/static/dataset.js` | `window.RAW_DATASET` — per-domain rows for the dashboard |
| `dashboard/static/global.js` | `window.GLOBAL_DATA` — country, sector and vantage aggregates |
| `dashboard/static/world.js` | `window.WORLD_DATA` — 249-country vantage classification |
| `dashboard/static/world_map.js` | `window.WORLD_MAP` — Natural Earth 110m geometry plus centroid markers |
| `packages/civicweb-observatory/src/civicweb_observatory/data/civicweb_observatory_global.parquet` | The bundled release |

The dashboard reads JS globals rather than `fetch()`, so it works from a
`file:///` URL with no server and no CORS problem.

### G. Reading the CSV yourself

Namibia's ISO-3166 alpha-2 code is `NA`, which is also the default missing-value
token in most CSV readers. A default `pandas.read_csv` silently drops all ten
Namibian rows — one whole country, with no error raised. Use:

```python
import pandas as pd
df = pd.read_csv("data/real/global_measurements_canonical.csv", keep_default_na=False, na_values=[""])
```

Or use `scripts/global_dataset.py`, which is the single reader for this file.

---

## 3. The measurement standard

Five pillars, twelve variables, one tool per dimension.

| Pillar | Variables | Tool |
| :--- | :--- | :--- |
| Accessibility | axe-core violation count, severity-weighted index | axe-core 4.x |
| Performance | TTFB, estimated LCP, document size | `time.perf_counter` |
| Security | HTTPS enforcement, TLS handshake, OWASP header score | `ssl`, response headers |
| Inclusion | non-English lang/script, responsive viewport | DOM inspection, 375 px Chromium render |
| Architecture | CMS fingerprint, citizen-service affordances | body and header markers |

The composite index:

$$M = 0.30 S_{\text{axe}} + 0.25 S_{\text{sec}} + 0.20 \max(0, 100 - 15 T_{\text{lcp}}) + 10 I_{\text{multi}} + 5 I_{\text{mobile}} + 5 I_{\text{services}} + 5 \mathbb{I}(A_{\text{cms}} = \text{s3waas})$$

The weights are a judgement, not a finding. Every component is published
separately so a reader can reweight.

---

## 4. The dashboard

Five views, no India-specific content, no "Future" tab.

| View | What it shows |
| :--- | :--- |
| **Overview** | Headline figures, the vantage finding, sector and platform tables |
| **World** | ISO-3166 geography coverage, recorded probes and current defaults, country dossier, region-use table and ranking |
| **Registry** | Per-domain table with search, status filter and pagination |
| **Standard** | The five-pillar measurement definition and the composite formula |
| **Developers** | Package API, CLI, column dictionary, reproduction commands |

### Map behaviour

- Country geometry is built once and listeners are delegated once. The CSS-pixel
  symbol layer is recomputed only when the map size, zoom, pan or probe toggle
  changes; filters do not rebuild it or destroy focus.
- Hover/focus and selection emphasize the shoreline in separate paths above
  the country layer, leaving shared inland borders at their subtle base weight.
  Shorelines are open, single-owner arcs from the same TopoJSON used for the
  country fill, with no closing chords across land. Countries without shoreline
  geometry use their full national boundary. Selection is drawn last at 3 CSS
  pixels and hover/focus at 2; both retain their weight while zooming.
  The HTML versions the script, stylesheet and map bundle together so returning
  browsers load the new shoreline geometry with its matching renderer.
- Keyboard accessible: a country has either a focusable polygon with a usable
  interior or a focusable supplementary symbol/cluster. Enter/Space opens the
  relevant geography or list; list entries are native 44px buttons.
- Filtering dims rather than removes and preserves the selected geography.
- Small or awkward shapes are tested for an inscribed 24px interior at the
  actual rendered scale, rather than polygon area alone. The separate symbol
  SVG provides 28px hit targets and smaller visible dots, with selected/focus
  rings. Screen-space cells keep neighbouring targets separate; cluster lists
  handle dense islands and microstates. Leader anchors retain the true geometry.
- Probe targets share the collision layer, so no region can silently cover a
  country's only selection path. Clicking a probe opens its recorded metadata;
  the existing infrastructure table remains intact. Catalogue status is historical
  availability/use, never a claim that an instance is running.
- Dashed links show current defaults; solid links show recorded probe regions,
  including mixed domestic/foreign observations. Great-circle paths are generated
  with the canonical projection and split at the antimeridian. Missing probes or
  observations produce no links. The selector and checkboxes control these layers.
- Initial selection is neutral. Search, clear selection, zoom, fit-world, pointer
  dragging and keyboard panning are all map-local controls. No research data is
  modified by the map renderer or its geometry builder.
- Tooltips use the same visibility class in JavaScript and CSS. The map
  regression checks their painted opacity, viewport bounds and dismissal on
  hover and keyboard focus, as well as touch activation of detail panels.
- World counts and metrics use `read_global()` and the canonical release. The
  canonical builder reads the raw log and normalizes legacy probe-country labels
  through the shared catalogue; unexplained provenance conflicts stop the build.

---

## 5. Reproducing everything

```bash
# Data bundles
python scripts/build_global_data.py
python scripts/build_world_coverage.py
python scripts/build_world_map.py
python scripts/build_dashboard_dataset.py
python scripts/build_package_data.py

# Artefacts
python scripts/capture_screenshots.py
python scripts/build_deck.py
python scripts/render_paper.py

# Verification
python scripts/verify_paper_figures.py
python scripts/verify_dashboard.py --suite world
python scripts/test_map_selection.py --width 1600
python scripts/test_map_selection.py --width 390 --theme dark
python scripts/test_map_selection.py --matrix
pytest tests/ -q
PYTHONPATH=packages/civicweb-observatory/src pytest packages/civicweb-observatory/tests -q
```

---

## 6. Deployment

Static site, published to GitHub Pages by `.github/workflows/pages.yml` on every
push to `main`.

**Live:** <https://uniquepratham.github.io/DA-Project/>

---

## 7. What this release does not claim

1. **Automated testing is not conformance.** axe-core catches a subset of WCAG
   failures. It cannot judge cognitive load, screen-reader audio flow or reading
   order.
2. **LCP is estimated, never measured.** It is derived from TTFB and payload
   size, not from a browser paint trace.
3. **Nearest probes are not domestic.** 651 of 2,011 rows were measured from a
   probe in another country. Any claim about what a citizen experiences must
   filter on `domestic_probe`.
4. **Discovery is not verification.** A domain in the registry was observed in an
   auditable source; it was not confirmed to be an operating citizen portal,
   which is why reachability is 30.2% rather than near 100%.
5. **One snapshot.** No per-domain timestamp series, so no trend claim.
6. **Sector is inferred from the hostname.** 1,445 of 2,143 rows are `general`,
   so the sector comparison is a comparison of the identifiable subset.
7. **The composite weights are a judgement.** The 30/25/20/10/5/5/5 weighting
   encodes a view, not an empirical result.
8. **One country is currently unclassified** because no supported centroid
   is available; do not infer a nearest-probe distance for it.
9. **A country code can collide with a missing-value sentinel.** Namibia's `NA`
   is the default missing-value token in most CSV readers. The released reader
   disables the default sentinel list; anyone re-analysing the CSV with a default
   reader will reproduce the bug.

---

## 8. Operating guidelines for the next agent

- **Never fabricate a number.** Every figure in the paper, the deck and the
  dashboard is computed from `data/real/global_measurements_canonical.csv`. If a figure
  cannot be computed, it does not go in the document.
- **Never fill an unmeasured metric with zero.** Unreachable hosts carry `null`
  scores. A zero is a measurement; a null is the absence of one.
- **Never present a foreign probe as domestic.** The rule is enforced in code by
  `domestic_probe`, not asserted in prose.
- **One reader for the CSV.** Use `scripts/global_dataset.py`. A default
  `read_csv` loses Namibia, and the raw log double-counts 128 hosts.
- **One sector classifier.** Use `civicweb_observatory.classify_sector`. The deck
  and the package previously disagreed, which produced two different security
  scores for the same sector.
- **Run the tests before claiming a change works.** 89 repo tests plus 18 package
  tests, `scripts/audit_dataset.py` for the data, and
  `scripts/verify_paper_figures.py` for the paper.
- **No secrets in tracked files.** The Vultr API key is an environment variable
  only. A leaked root password was purged from git history with
  `git-filter-repo`; it still needs rotating on the server.
