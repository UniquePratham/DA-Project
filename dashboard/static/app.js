(function () {
  'use strict';

  /* ------------------------------------------------------------- helpers */

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  const esc = (v) =>
    String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));

  const int = (v) => (v == null || Number.isNaN(Number(v)) ? '—' : Math.round(Number(v)).toLocaleString('en-US'));
  const dec = (v, d) => (v == null || Number.isNaN(Number(v)) ? '—' : Number(v).toFixed(d == null ? 1 : d));

  const mean = (xs) => {
    const v = xs.filter((x) => x != null && !Number.isNaN(x));
    return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
  };

  const median = (xs) => {
    const v = xs.filter((x) => x != null && !Number.isNaN(x)).sort((a, b) => a - b);
    if (!v.length) return null;
    const m = Math.floor(v.length / 2);
    return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
  };

  /* --------------------------------------------------------------- state */

  const state = {
    rows: [],
    live: [],
    global: null,
    world: null,
    zones: null,
    registryData: null,
    selectedCountry: null,
    registry: {
      page: 0,
      size: 40,
      query: '',
      country: 'all',
      zone: 'all',
      status: 'all',
      sort: 'domain',
    },
    theme: 'light',
  };

  const VIEWS = ['overview', 'world', 'registry', 'standard', 'developers'];

  /* ------------------------------------------------------------ findings */

  function renderBinds() {
    const g = state.global;
    const rows = state.rows;
    const live = state.live;

    const set = (name, value) => {
      $$(`[data-bind="${name}"]`).forEach((el) => {
        el.textContent = value;
      });
    };

    set('countries', g ? int(g.countries_measured) : '—');
    set('total', g ? int(g.total_rows) : int(rows.length));
    const totalRows = g ? g.total_rows : rows.length;
    // Count the rows; never derive a count by rounding a percentage.
    const reachRows = g ? int(g.reachable_rows) : live.length;
    set('reachable', int(reachRows));
    set('reachablePct', g ? `${dec(g.overall_reach_pct)}%` : '—');
    set('unreachable', int(totalRows - reachRows));
    set('acc', dec(mean(live.map((r) => r.acc_score))));
    set('sec', dec(mean(live.map((r) => r.sec_score))));
    set('maturity', dec(mean(live.map((r) => r.maturity_score))));

    const note = $('#world-note');
    if (note && state.world) {
      const w = state.world;
      const measured = (w.countries || []).filter((c) => c.measured).length;
      note.textContent =
        `${int(w.total_countries)} geographies; ` +
        `${int(measured)} measured; ` +
        `${int(w.total_domains)} domains; ${int(w.resolved_urls)} reachable URLs`;
    }
  }

  function renderFindings() {
    const host = $('#findings');
    if (!host) return;
    const g = state.global;
    const live = state.live;
    if (!g || !live.length) {
      host.innerHTML = '';
      return;
    }

    const dom = g.vantage_comparison.find((v) => v.vantage === 'domestic');
    const near = g.vantage_comparison.find((v) => v.vantage === 'nearest');
    const worstSec = (g.sectors || [])
      .filter((s) => s.security != null && s.domains >= 20)
      .sort((a, b) => a.security - b.security)[0];
    const bestAcc = (g.sectors || [])
      .filter((s) => s.accessibility != null && s.domains >= 20)
      .sort((a, b) => b.accessibility - a.accessibility)[0];

    const items = [];

    if (dom && near) {
      items.push({
        h: 'Observed TTFB differs across vantage cohorts',
        p: `Median TTFB is ${int(dom.median_ttfb_ms)} ms for domestic rows and ${int(near.median_ttfb_ms)} ms for nearest-probe rows, a descriptive difference of ${int(near.median_ttfb_ms - dom.median_ttfb_ms)} ms. Only Israel appears in both cohorts, so this does not isolate a distance effect.`,
      });
    }

    items.push({
      h: 'Reachability is a discovery artefact, not a failure rate',
      p: `${int(state.rows.length - live.length)} of ${int(state.rows.length)} domains did not answer. Most were found in Certificate Transparency, which logs certificates for hosts that were never public portals.`,
    });

    if (worstSec) {
      items.push({
        h: `${worstSec.sector} is the weakest sector on security`,
        p: `Across ${int(worstSec.domains)} domains, mean header hardening is ${dec(worstSec.security)} of 100. That is a template-level defect, not individual neglect.`,
      });
    }

    if (bestAcc) {
      items.push({
        h: `${bestAcc.sector} leads on accessibility`,
        p: `Mean accessibility is ${dec(bestAcc.accessibility)} of 100 across ${int(bestAcc.domains)} domains, above the ${dec(mean(live.map((r) => r.acc_score)))} national mean.`,
      });
    }

    items.push({
      h: 'Security lags accessibility everywhere',
      p: `Mean accessibility is ${dec(mean(live.map((r) => r.acc_score)))}; mean header hardening is ${dec(mean(live.map((r) => r.sec_score)))}. Templates ship accessible markup; they cannot ship a content security policy.`,
    });

    host.innerHTML = items
      .map(
        (it, i) =>
          `<li><span class="findings__idx">${String(i + 1).padStart(2, '0')}</span>` +
          `<div class="findings__body"><h3>${esc(it.h)}</h3><p>${esc(it.p)}</p></div></li>`
      )
      .join('');
  }

  /* ------------------------------------------------------------- tables */

  function renderVantageTable(sel, data) {
    const body = $(`${sel} tbody`);
    if (!body || !data) return;
    body.innerHTML = data
      .map(
        (v) =>
          '<tr>' +
          `<td><b>${esc(v.vantage)}</b></td>` +
          `<td class="num">${int(v.domains)}</td>` +
          `<td class="num">${int(v.reachable)} <span class="muted">${dec(v.reach_pct)}%</span></td>` +
          `<td class="num">${dec(v.accessibility)}</td>` +
          `<td class="num">${dec(v.security)}</td>` +
          `<td class="num">${v.median_ttfb_ms == null ? '—' : int(v.median_ttfb_ms) + ' ms'}</td>` +
          '</tr>'
      )
      .join('');
  }

  function renderCoverageTable() {
    const body = $('#overview-coverage tbody');
    const w = state.world;
    if (!body || !w) return;
    const vc = w.vantage_counts || {};
    const rows = [
      ['domestic', vc.domestic || 0, 'A domestic probe region is available; check row-level measurements before interpreting results.'],
      ['nearest', vc.nearest || 0, 'No domestic region; assigned to a nearby foreign probe.'],
      ['unmeasurable', vc.unmeasurable || 0, 'No valid centroid or nearest-probe assignment is available.'],
    ];
    body.innerHTML = rows
      .map(
        ([k, n, meaning]) =>
          `<tr><td><b>${esc(k)}</b></td><td class="num">${int(n)}</td>` +
          `<td class="muted">${esc(meaning)}</td></tr>`
      )
      .join('');
  }

  function renderSectorTable(sel, sectors) {
    const body = $(`${sel} tbody`);
    if (!body || !sectors) return;
    body.innerHTML = sectors
      .map(
        (s) =>
          '<tr>' +
          `<td><b>${esc(s.sector)}</b></td>` +
          `<td class="num">${int(s.domains)}</td>` +
          `<td class="num">${int(s.reachable)} <span class="muted">${dec(s.reach_pct)}%</span></td>` +
          `<td class="num">${dec(s.accessibility)}</td>` +
          `<td class="num">${dec(s.security)}</td>` +
          `<td class="num">${s.median_ttfb_ms == null ? '—' : int(s.median_ttfb_ms) + ' ms'}</td>` +
          '</tr>'
      )
      .join('');
  }

  function renderSchemaTable() {
    const body = $('#schema-table tbody');
    if (!body) return;
    const cols = [
      ['domain_name', 'string', 'Registered domain identifier'],
      ['probe_country', 'string', 'ISO-3166 alpha-2 of the country measured'],
      ['probe_region', 'string', 'Cloud region that performed the measurement'],
      ['probe_region_country', 'string', 'Country the probe physically sits in'],
      ['domestic_probe', 'boolean', 'True when the probe is inside the target country'],
      ['distance_km', 'integer', 'Great-circle distance from country centroid to probe'],
      ['is_reachable', 'boolean', 'True when the domain answered with HTTP < 400'],
      ['measurement_reason', 'string', 'Why a domain was unreachable, or the status code'],
      ['sub_accessibility_score', 'float', 'axe-core severity-weighted index, 0–100'],
      ['sub_security_headers_score', 'float', 'OWASP directive score, 0–100'],
      ['sub_response_latency_ms', 'float', 'Time to first byte, milliseconds'],
      ['sub_lcp_est_sec', 'float', 'Estimated Largest Contentful Paint, seconds'],
      ['sub_https_enforced', 'boolean', 'Final URL served over TLS'],
      ['sub_is_multilingual', 'boolean', 'Non-English lang, hreflang, or Indic script present'],
      ['sub_mobile_responsive', 'boolean', 'Viewport declared and no overflow at 375 px'],
      ['sub_cms_architecture', 'string', 'Fingerprinted platform'],
      ['sub_has_citizen_services', 'boolean', 'Search or grievance affordance present'],
      ['observatory_maturity_score', 'float', 'Composite index, 0–100'],
      ['blocked_by_waf', 'boolean', 'A bot filter refused the request'],
      ['robots_disallowed', 'boolean', 'robots.txt forbade the path'],
    ];
    body.innerHTML = cols
      .map(
        ([name, type, meaning]) =>
          `<tr><td><code>${esc(name)}</code></td><td class="muted">${esc(type)}</td>` +
          `<td>${esc(meaning)}</td></tr>`
      )
      .join('');
  }

  /* ------------------------------------------------------------ tooltip */

  function showTip(event, html) {
    const tip = $('#tip');
    if (!tip) return;
    tip.innerHTML = html;
    tip.setAttribute('aria-hidden', 'false');
    tip.classList.add('is-visible');
    moveTip(event);
  }

  function moveTip(event) {
    const tip = $('#tip');
    if (!tip) return;
    const pad = 14;
    const w = tip.offsetWidth || 180;
    const h = tip.offsetHeight || 60;
    let x = event.clientX + pad;
    let y = event.clientY + pad;
    if (x + w > window.innerWidth - 8) x = event.clientX - w - pad;
    if (y + h > window.innerHeight - 8) y = event.clientY - h - pad;
    tip.style.left = `${Math.max(8, x)}px`;
    tip.style.top = `${Math.max(8, y)}px`;
  }

  function hideTip() {
    const tip = $('#tip');
    if (!tip) return;
    tip.classList.remove('is-visible');
    tip.setAttribute('aria-hidden', 'true');
  }

  /* ---------------------------------------------------------- world map */

  const STATUS_LABEL = {
    operational: 'Domestic, measured',
    domestic_ready: 'Domestic, ready',
    nearest_measured: 'Nearest, measured',
    nearest_available: 'Nearest, ready',
    unmeasurable: 'Unmeasurable',
  };

  const STATUS_ORDER = [
    'operational',
    'domestic_ready',
    'nearest_measured',
    'nearest_available',
    'unmeasurable',
  ];

  let worldFilter = 'all';
  let mapWired = false;

  function statusOf(code) {
    const w = state.world;
    if (!w) return 'unmeasurable';
    const c = (w.countries || []).find((x) => x.code === code);
    return c ? c.status : 'unmeasurable';
  }

  function countryByCode(code) {
    const w = state.world;
    return w ? (w.countries || []).find((c) => c.code === code) : null;
  }

  function countryName(code) {
    const c = countryByCode(code);
    return c ? c.name : code;
  }

  function recordedProbeLabel(probe) {
    return `${probe.city} (${probe.region}), ${probe.country}: ` +
      `${int(probe.domains)} domain records, ${probe.domestic ? 'domestic' : 'foreign'}`;
  }

  function updateMarkerVisibility() {
    const svg = $('#world-map');
    const map = window.WORLD_MAP;
    const scale = svg.getBoundingClientRect().width / map.width;
    if (!scale) return;
    $$('.world-marker-group', svg).forEach((group) => {
      group.classList.toggle('is-hidden',
        Number(group.dataset.area) * scale * scale >= map.min_clickable_area_css_px2);
    });
  }

  function renderWorldMap() {
    const svg = $('#world-map');
    const map = window.WORLD_MAP;
    if (!svg || !map) return;

    // Build the paths once. Re-rendering on every filter click would destroy
    // focus and re-add listeners; instead the paths persist and only their
    // classes change.
    if (!svg.dataset.built) {
      // Draw order matters for hit-testing: the last element painted wins.
      // Countries first, then the probe infrastructure, the assignment, the
      // markers, and finally the selection outline.
      const probes = (state.world && state.world.probes) || [];
      const probeLayer = probes
        .filter((p) => p.lat != null)
        .map((p) => {
          const pt = map.probe_points[p.id];
          if (!pt) return '';
          const r = p.used ? 3.4 : 2.2;
          return (
            `<g class="world-probe${p.used ? ' is-used' : ''}" data-probe="${esc(p.id)}">` +
            `<title>${esc(p.city)}, ${esc(p.country)}: ${int(p.rows)} rows from ${int(p.targets)} geographies</title>` +
            `<circle class="world-probe__halo" cx="${pt.x}" cy="${pt.y}" r="${r + 2.6}"></circle>` +
            `<circle class="world-probe__dot" cx="${pt.x}" cy="${pt.y}" r="${r}"></circle>` +
            `</g>`
          );
        })
        .join('');

      const areas = new Map((map.countries || []).map((c) => [c.code, c.area]));
      const markers = (map.markers || [])
        .map(
          (m) =>
            `<g class="world-marker-group" data-area="${areas.get(m.code) || 0}">` +
            (m.anchor_x == null
              ? ''
              : `<line class="world-marker-link" x1="${m.anchor_x}" y1="${m.anchor_y}" ` +
                `x2="${m.x}" y2="${m.y}" aria-hidden="true"></line>`) +
            `<circle class="world-marker world-marker--${esc(statusOf(m.code))}" ` +
            `cx="${m.x}" cy="${m.y}" r="3.4" data-code="${esc(m.code)}" ` +
            `tabindex="0" role="button" ` +
            `aria-label="${esc(countryName(m.code))}: ${esc(STATUS_LABEL[statusOf(m.code)] || statusOf(m.code))}"></circle></g>`
        )
        .join('');

      svg.innerHTML =
        (map.countries || [])
          .map((c) => {
            const status = statusOf(c.code);
            return (
              `<path class="world-country world-country--${esc(status)}" d="${c.d}" ` +
              `data-code="${esc(c.code)}" data-area="${c.area == null ? 0 : c.area}" ` +
              `tabindex="0" role="button" ` +
              `aria-label="${esc(c.name)}: ${esc(STATUS_LABEL[status] || status)}"></path>`
            );
          })
          .join('') +
        `<g class="world-probes" aria-label="Measurement probe regions">${probeLayer}</g>` +
        '<path class="world-assignment" d="" aria-hidden="true"></path>' +
        markers +
        '<path class="world-selected" d="" aria-hidden="true"></path>';
      svg.dataset.built = '1';
    }

    applyFilter();
    renderLegend();
    renderFilters();
    wireMapOnce();
    updateMarkerVisibility();
    paintSelection();
  }

  function applyFilter() {
    const svg = $('#world-map');
    if (!svg) return;
    $$('.world-country, .world-marker', svg).forEach((el) => {
      const status = statusOf(el.dataset.code);
      const dim = worldFilter !== 'all' && status !== worldFilter;
      el.classList.toggle('is-dimmed', dim);
      el.setAttribute('aria-pressed', el.dataset.code === state.selectedCountry ? 'true' : 'false');
    });
  }

  function renderLegend() {
    const legend = $('#world-legend');
    if (!legend || !state.world) return;
    const counts = state.world.status_counts || {};
    const item = (s) =>
      `<span class="world-legend__item">` +
      `<span class="world-legend__swatch world-legend__swatch--${s}"></span>` +
      `${esc(STATUS_LABEL[s])} <b>${int(counts[s] || 0)}</b></span>`;
    // Measured and not-measured are different claims, so the legend states
    // them as two groups rather than one ramp of five shades.
    legend.innerHTML =
      `<span class="world-legend__group"><span class="world-legend__k">Measured</span>` +
      ['operational', 'nearest_measured'].map(item).join('') +
      `</span>` +
      `<span class="world-legend__group"><span class="world-legend__k">Not measured</span>` +
      ['domestic_ready', 'nearest_available', 'unmeasurable'].map(item).join('') +
      `</span>` +
      `<span class="world-legend__group"><span class="world-legend__k">Probe</span>` +
      `<span class="world-legend__item"><span class="world-legend__probe"></span>` +
      `${int(state.world.regions_used)} used in release</span>` +
      `<span class="world-legend__item"><span class="world-legend__probe world-legend__probe--unused"></span>` +
      `${int(state.world.regions_total - state.world.regions_used)} catalogue only</span>` +
      `</span>` +
      `<span class="world-legend__item"><span class="world-legend__assignment"></span>` +
      `Dashed line: current default assignment, not a network route</span>`;
  }

  function renderFilters() {
    const filters = $('#world-filters');
    if (!filters || !state.world) return;
    const counts = state.world.status_counts || {};
    const opts = [
      ['all', 'All geographies', state.world.total_countries],
      ...STATUS_ORDER.map((s) => [s, STATUS_LABEL[s], counts[s] || 0]),
    ];
    filters.innerHTML = opts
      .map(
        ([k, label, n]) =>
          `<button type="button" class="world-filter${k === worldFilter ? ' is-active' : ''}" ` +
          `data-filter="${k}" aria-pressed="${k === worldFilter}">${esc(label)} <b>${int(n)}</b></button>`
      )
      .join('');
    $$('.world-filter', filters).forEach((btn) => {
      btn.addEventListener('click', () => {
        worldFilter = btn.dataset.filter;
        applyFilter();
        renderFilters();
      });
    });
  }

  function wireMapOnce() {
    if (mapWired) return;
    const svg = $('#world-map');
    if (!svg) return;
    mapWired = true;
    new ResizeObserver(updateMarkerVisibility).observe(svg);

    const target = (event) => {
      const el = event.target instanceof Element
        ? event.target.closest('.world-marker, .world-country')
        : null;
      return el && el.dataset.code ? el : null;
    };

    // One delegated listener for the life of the page.
    svg.addEventListener('click', (event) => {
      const el = target(event);
      if (el) selectCountry(el.dataset.code);
    });

    svg.addEventListener('keydown', (event) => {
      const el = event.target.closest('.world-country, .world-marker');
      if (!el || !el.dataset.code) return;
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        selectCountry(el.dataset.code);
      }
    });

    svg.addEventListener('mouseover', (event) => {
      const el = target(event);
      if (!el) return;
      const c = countryByCode(el.dataset.code);
      if (!c) return;
      showTip(
        event,
        `<b>${esc(c.name)}</b><br>${esc(STATUS_LABEL[c.status] || c.status)}` +
          (c.probe_city ? `<br>${esc(c.probe_city)}` : '')
      );
    });
    svg.addEventListener('mousemove', (event) => {
      if (target(event)) moveTip(event);
    });
    svg.addEventListener('mouseout', (event) => {
      if (target(event)) hideTip();
    });
  }

  function paintSelection() {
    const svg = $('#world-map');
    if (!svg) return;
    const outline = $('.world-selected', svg);
    const assignment = $('.world-assignment', svg);
    const selectedCountry = state.selectedCountry ? countryByCode(state.selectedCountry) : null;
    const selected = state.selectedCountry
      ? $(`.world-country[data-code="${state.selectedCountry}"]`, svg)
      : null;
    const map = window.WORLD_MAP;
    const countryPoint = map.country_points?.[state.selectedCountry];
    const probePoint = map.probe_points?.[selectedCountry?.probe_region];
    if (assignment) {
      assignment.setAttribute(
        'd',
        countryPoint && probePoint
          ? `M${probePoint.x} ${probePoint.y}L${countryPoint.x} ${countryPoint.y}`
          : ''
      );
    }
    if (outline) {
      outline.setAttribute('d', selected ? selected.getAttribute('d') : '');
    }
    $$('.world-country, .world-marker', svg).forEach((el) => {
      el.setAttribute('aria-pressed', el.dataset.code === state.selectedCountry ? 'true' : 'false');
    });
  }

  function selectCountry(code) {
    const cov = countryByCode(code);
    if (!cov) return;

    state.selectedCountry = code;
    paintSelection();

    const name = $('#country-name');
    if (name) name.textContent = cov.name;

    const vantage = $('#country-vantage');
    if (vantage) vantage.textContent = STATUS_LABEL[cov.status] || cov.status;

    const set = (id, value) => {
      const el = $(id);
      if (el) el.innerHTML = value;
    };

    // Clear every field when selection moves to an unmeasured geography.
    const src = cov.measured ? cov : null;
    if (src) {
      const domains = src.domains;
      const reachable = src.reachable;
      const pct = domains ? (reachable / domains) * 100 : null;
      set('#country-domains', int(domains));
      set('#country-reach', `${int(reachable)} <small>${pct == null ? '—' : dec(pct)}%</small>`);
      set('#country-urls', int(src.urls));
      set('#country-acc', src.accessibility == null ? '<span class="muted">—</span>' : `${dec(src.accessibility)} <small>/ 100</small>`);
      set('#country-sec', src.security == null ? '<span class="muted">—</span>' : `${dec(src.security)} <small>/ 100</small>`);
      set('#country-mat', src.maturity == null ? '<span class="muted">—</span>' : `${dec(src.maturity)} <small>/ 100</small>`);
      set('#country-ttfb', src.median_ttfb_ms == null ? '<span class="muted">—</span>' : `${int(src.median_ttfb_ms)} <small>ms</small>`);
    } else {
      ['#country-domains', '#country-reach', '#country-urls', '#country-acc', '#country-sec', '#country-mat', '#country-ttfb']
        .forEach((id) => set(id, '<span class="muted">not measured</span>'));
    }

    const probe = $('#country-probe');
    if (probe) {
      if (cov.probe_city) {
        const km = cov.vantage_class === 'domestic' || cov.distance_km == null
          ? '' : ` (${int(cov.distance_km)} km from approximate target centroid)`;
        probe.innerHTML =
          `<b>${esc(cov.probe_city)} (${esc(cov.probe_region)})</b>${esc(cov.probe_country ? ', ' + cov.probe_country : '')}` +
          `<span class="muted">${esc(km)}</span>`;
      } else {
        probe.innerHTML = '<span class="muted">no probe assigned</span>';
      }
    }
    const observed = $('#country-observed-probes');
    if (observed) {
      observed.innerHTML = cov.measured
        ? cov.observed_probes.map((p) =>
          `<div data-region="${esc(p.region)}">${esc(recordedProbeLabel(p))}</div>`).join('')
        : '<span class="muted">not measured</span>';
    }

    const note = $('#country-note');
    if (note) note.textContent = cov.note || '';
  }

  function renderWorldVantages() {
    const body = $('#world-vantages tbody');
    const w = state.world;
    if (!body || !w) return;
    const vc = w.vantage_counts || {};
    const rows = [
      ['domestic', vc.domestic || 0, 'A domestic cloud region is available. Check recorded probes for the vantage actually used.'],
      ['nearest', vc.nearest || 0, 'A foreign default is available within the distance policy. Recorded probes may differ.'],
      ['unmeasurable', vc.unmeasurable || 0, `No supported centroid or no region within the ${int(w.max_nearest_km)} km study policy; this does not imply a failed website.`],
    ];
    body.innerHTML = rows
      .map(
        ([k, n, meaning]) =>
          `<tr><td><b>${esc(k)}</b></td><td class="num">${int(n)}</td>` +
          `<td class="muted">${esc(meaning)}</td></tr>`
      )
      .join('');
  }

  function renderProbeTable() {
    const body = $('#probe-table-body');
    const w = state.world;
    if (!body || !w) return;
    const probes = w.probes || [];
    body.innerHTML = probes
      .map(
        (p) =>
          '<tr' + (p.used ? '' : ' class="is-unused"') + '>' +
          `<td><code>${esc(p.id)}</code></td>` +
          `<td><b>${esc(p.city)}</b></td>` +
          `<td class="muted">${esc(p.country)}</td>` +
          `<td class="num">${int(p.rows)}</td>` +
          `<td class="num">${int(p.reachable)}</td>` +
          `<td class="num">${int(p.targets)}</td>` +
          '</tr>'
      )
      .join('');
    const note = $('#probe-note');
    if (note) {
      note.textContent =
        `${int(w.regions_used)} of ${int(w.regions_total)} catalogue regions used`;
    }
  }

  function renderZoneTable() {
    const body = $('#zone-table-body');
    const z = state.zones;
    if (!body || !z) return;
    const rows = (z.zones || []).filter((r) => r.zone !== 'unclassified');
    body.innerHTML = rows
      .map(
        (r) =>
          '<tr>' +
          `<td><b>${esc(r.label)}</b></td>` +
          `<td><code>${esc(r.default_region || '—')}</code></td>` +
          `<td class="num">${int(r.countries)}</td>` +
          `<td class="num">${int(r.domestic)}</td>` +
          `<td class="num">${int(r.measurable)}</td>` +
          `<td class="num">${int(r.unmeasurable)}</td>` +
          `<td class="num">${r.max_distance_km ? int(r.max_distance_km) + ' km' : '—'}</td>` +
          '</tr>'
      )
      .join('');
  }

  function zoneOfCountry(code) {
    const z = state.zones;
    if (!z) return null;
    const c = (z.countries || []).find((x) => x.country === code);
    return c ? c.zone_label : null;
  }

  function renderCountryRank() {
    const body = $('#country-rank-body');
    const g = state.global;
    if (!body || !g) return;
    const rows = (g.countries || []).slice().sort((a, b) => (b.accessibility || 0) - (a.accessibility || 0));
    body.innerHTML = rows
      .map(
        (c, i) =>
          '<tr>' +
          `<td class="muted">${i + 1}</td>` +
          `<td><b>${esc(c.name)}</b> <span class="muted">${esc(c.code)}</span></td>` +
          `<td class="muted">${esc(zoneOfCountry(c.code) || '—')}</td>` +
          `<td class="muted">${countryByCode(c.code).domestic_domains
            ? (countryByCode(c.code).nearest_domains ? 'mixed' : 'domestic') : 'foreign'}</td>` +
          `<td class="num">${int(c.domains)}</td>` +
          `<td class="num">${int(c.reachable)} <span class="muted">${dec(c.reach_pct)}%</span></td>` +
          `<td class="num">${dec(c.accessibility)}</td>` +
          `<td class="num">${dec(c.security)}</td>` +
          `<td class="num">${c.median_ttfb_ms == null ? '—' : int(c.median_ttfb_ms) + ' ms'}</td>` +
          '</tr>'
      )
      .join('');
  }

  /* ------------------------------------------------------------- charts */

  function barChart(host, rows, label) {
    if (!host) return;
    const max = Math.max.apply(null, rows.map((r) => r.value)) || 1;
    host.innerHTML =
      `<svg viewBox="0 0 400 ${rows.length * 26 + 10}" width="400" height="${rows.length * 26 + 10}" ` +
      `role="img" aria-label="${esc(label)}" style="width:100%;height:auto">` +
      rows
        .map((r, i) => {
          const w = Math.max(2, (r.value / max) * 250);
          const y = i * 26 + 6;
          return (
            `<text x="0" y="${y + 12}" font-size="11" fill="currentColor">${esc(r.label)}</text>` +
            `<rect x="120" y="${y}" width="${w}" height="16" fill="var(--data-4)"></rect>` +
            `<text x="${124 + w}" y="${y + 12}" font-size="11" fill="currentColor">${dec(r.value)}</text>`
          );
        })
        .join('') +
      '</svg>';
  }

  function renderCharts() {
    const g = state.global;
    if (!g) return;
    const ranked = (g.countries || []).filter((c) => c.accessibility != null);
    const top = ranked.slice(0, 8).map((c) => ({ label: c.name, value: c.accessibility }));
    const bottom = ranked
      .slice(-8)
      .reverse()
      .map((c) => ({ label: c.name, value: c.accessibility }));
    barChart($('#chart-top-countries'), top, 'Highest mean accessibility by country');
    barChart($('#chart-bottom-countries'), bottom, 'Lowest mean accessibility by country');
  }

  /* ----------------------------------------------------------- registry */

  function registryRows() {
    const d = state.registryData;
    return d && d.rows ? d.rows : [];
  }

  function filteredRows() {
    const r = state.registry;
    let rows = registryRows();

    if (r.query) {
      const q = r.query.toLowerCase();
      rows = rows.filter(
        (x) =>
          (x.domain || '').toLowerCase().includes(q) ||
          (x.url || '').toLowerCase().includes(q) ||
          (x.country_name || '').toLowerCase().includes(q) ||
          (x.country || '').toLowerCase().includes(q)
      );
    }
    if (r.country !== 'all') rows = rows.filter((x) => x.country === r.country);
    if (r.zone !== 'all') rows = rows.filter((x) => x.zone === r.zone);
    if (r.status === 'reachable') rows = rows.filter((x) => x.reachable);
    if (r.status === 'unreachable') rows = rows.filter((x) => !x.reachable);
    if (r.status === 'redirected') rows = rows.filter((x) => x.redirected);

    const key = r.sort;
    rows = rows.slice().sort((a, b) => {
      if (key === 'domain') return (a.domain || '').localeCompare(b.domain || '');
      if (key === 'country') {
        const c = (a.country_name || '').localeCompare(b.country_name || '');
        return c !== 0 ? c : (a.domain || '').localeCompare(b.domain || '');
      }
      if (key === 'acc') return (b.acc == null ? -1 : b.acc) - (a.acc == null ? -1 : a.acc);
      if (key === 'sec') return (b.sec == null ? -1 : b.sec) - (a.sec == null ? -1 : a.sec);
      if (key === 'lat') return (a.ttfb == null ? 1e9 : a.ttfb) - (b.ttfb == null ? 1e9 : b.ttfb);
      return 0;
    });
    return rows;
  }

  function renderRegistryTotals() {
    const host = $('#registry-totals');
    const d = state.registryData;
    if (!host || !d) return;
    const t = d.totals;
    const rows = filteredRows();
    const shownDomains = rows.length;
    const shownUrls = new Set(rows.map((x) => x.url).filter(Boolean)).size;

    const cell = (k, v, n) =>
      `<div class="registry-total"><span class="registry-total__k">${esc(k)}</span>` +
      `<div class="registry-total__v">${v}</div>` +
      `<div class="registry-total__n">${esc(n)}</div></div>`;

    host.innerHTML =
      cell('Domains', int(t.domains), `${int(t.reachable_domains)} reachable`) +
      cell('URLs', int(t.urls), 'distinct resolved URLs') +
      cell('Redirected', int(t.redirected_domains), `${int(t.redirected_reachable)} of them reachable`) +
      cell('Countries', int(t.countries), 'with at least one domain') +
      cell('In view', `${int(shownDomains)} / ${int(shownUrls)}`, 'domains / URLs after filters');
  }

  function renderRegistryFilters() {
    const d = state.registryData;
    if (!d) return;

    const country = $('#registry-country');
    if (country && country.options.length <= 1) {
      const opts = ((state.world && state.world.countries) || d.countries || [])
        .map(
          (c) =>
            `<option value="${esc(c.code)}">${esc(c.name)} (${int(c.domains)})</option>`
        )
        .join('');
      country.insertAdjacentHTML('beforeend', opts);
    }

    const zone = $('#registry-zone');
    if (zone && zone.options.length <= 1) {
      const seen = new Map();
      (d.countries || []).forEach((c) => {
        if (c.zone && !seen.has(c.zone)) seen.set(c.zone, c.zone_label || c.zone);
      });
      const opts = Array.from(seen.entries())
        .sort((a, b) => a[1].localeCompare(b[1]))
        .map(([k, label]) => `<option value="${esc(k)}">${esc(label)}</option>`)
        .join('');
      zone.insertAdjacentHTML('beforeend', opts);
    }
  }

  function renderRegistry() {
    const body = $('#registry-body');
    if (!body) return;
    const rows = filteredRows();
    const r = state.registry;
    const start = r.page * r.size;
    const page = rows.slice(start, start + r.size);

    body.innerHTML = page
      .map((x) => {
        const url = x.url
          ? `<a class="registry-link" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">` +
            `${esc(x.url.replace(/^https?:\/\//, ''))}</a>` +
            (x.redirected ? '<span class="registry-redirect" title="Resolved to a different host">&#8599;</span>' : '')
          : '<span class="muted">no response</span>';
        const status = x.reachable
          ? `<span class="pill pill--ok">${x.status == null ? 'ok' : x.status}</span>`
          : `<span class="pill pill--off" title="${esc(x.reason || '')}">${esc((x.reason || 'offline').slice(0, 22))}</span>`;
        return (
          '<tr>' +
          `<td><code>${esc(x.domain)}</code></td>` +
          `<td class="registry-url">${url}</td>` +
          `<td class="muted">${esc(x.country_name || x.country || '')}</td>` +
          `<td class="muted">${esc(x.zone_label || '—')}</td>` +
          `<td class="num">${status}</td>` +
          `<td class="num">${dec(x.acc)}</td>` +
          `<td class="num">${dec(x.sec)}</td>` +
          `<td class="num">${x.ttfb == null ? '—' : int(x.ttfb) + ' ms'}</td>` +
          '</tr>'
        );
      })
      .join('');

    const count = $('#registry-count');
    if (count) {
      const urls = new Set(rows.map((x) => x.url).filter(Boolean)).size;
      count.textContent = `${int(rows.length)} domains · ${int(urls)} URLs`;
    }

    const pager = $('#registry-page');
    if (pager) {
      const pages = Math.max(1, Math.ceil(rows.length / r.size));
      pager.textContent = `Page ${r.page + 1} of ${pages}`;
    }

    renderRegistryTotals();
  }

  function wireRegistry() {
    const search = $('#registry-search');
    if (search) {
      search.addEventListener('input', () => {
        state.registry.query = search.value;
        state.registry.page = 0;
        renderRegistry();
      });
    }
    const country = $('#registry-country');
    if (country) {
      country.addEventListener('change', () => {
        state.registry.country = country.value;
        state.registry.page = 0;
        renderRegistry();
      });
    }
    const zone = $('#registry-zone');
    if (zone) {
      zone.addEventListener('change', () => {
        state.registry.zone = zone.value;
        state.registry.page = 0;
        renderRegistry();
      });
    }
    const status = $('#registry-status');
    if (status) {
      status.addEventListener('change', () => {
        state.registry.status = status.value;
        state.registry.page = 0;
        renderRegistry();
      });
    }
    const sort = $('#registry-sort');
    if (sort) {
      sort.addEventListener('change', () => {
        state.registry.sort = sort.value;
        renderRegistry();
      });
    }
    const prev = $('#registry-prev');
    if (prev) {
      prev.addEventListener('click', () => {
        state.registry.page = Math.max(0, state.registry.page - 1);
        renderRegistry();
      });
    }
    const next = $('#registry-next');
    if (next) {
      next.addEventListener('click', () => {
        state.registry.page += 1;
        renderRegistry();
      });
    }
    const exp = $('#registry-export');
    if (exp) {
      exp.addEventListener('click', () => {
        const rows = filteredRows();
        const head = [
          'domain', 'resolved_url', 'redirected', 'country', 'zone',
          'probe_region', 'domestic', 'reachable', 'status', 'reason',
          'accessibility', 'security', 'maturity', 'ttfb_ms', 'architecture',
        ];
        const csv = [head.join(',')]
          .concat(
            rows.map((x) =>
              [
                x.domain, x.url, x.redirected, x.country, x.zone,
                x.probe_region, x.domestic, x.reachable, x.status, x.reason,
                x.acc, x.sec, x.mat, x.ttfb, x.arch,
              ]
                .map((v) => `"${String(v == null ? '' : v).replace(/"/g, '""')}"`)
                .join(',')
            )
          )
          .join('\n');
        const blob = new Blob([csv], { type: 'text/csv' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'civicweb-registry.csv';
        a.click();
      });
    }
  }

  function wireDossier() {
    const open = $('#country-open-registry');
    if (open) {
      open.addEventListener('click', () => {
        const code = state.selectedCountry;
        if (!code) return;
        const country = $('#registry-country');
        if (country) {
          country.value = code;
          state.registry.country = code;
        }
        state.registry.query = '';
        state.registry.zone = 'all';
        state.registry.status = 'all';
        $('#registry-search').value = '';
        $('#registry-zone').value = 'all';
        $('#registry-status').value = 'all';
        state.registry.page = 0;
        renderRegistry();
        activateView('registry');
        $('#view-registry').focus({ preventScroll: true });
      });
    }

    const copy = $('#country-copy');
    if (copy) {
      copy.addEventListener('click', async () => {
        const code = state.selectedCountry;
        const cov = code ? countryByCode(code) : null;
        if (!cov) return;
        const lines = [
          `${cov.name} (${cov.code})`,
          `Vantage: ${STATUS_LABEL[cov.status] || cov.status}`,
          cov.probe_city
            ? `Current default: ${cov.probe_city} (${cov.probe_region}), ${cov.probe_country}` +
              (cov.distance_km == null ? '' : ` (${cov.distance_km} km)`)
            : 'Current default: none assigned',
        ];
        if (cov.measured) {
          lines.push(
            `Domains: ${cov.domains}`,
            `Reachable: ${cov.reachable}`,
            `Distinct reachable URLs: ${cov.urls}`,
            ...cov.observed_probes.map((p) => `Recorded probe: ${recordedProbeLabel(p)}`),
            `Accessibility: ${cov.accessibility == null ? '—' : cov.accessibility}`,
            `Security: ${cov.security == null ? '—' : cov.security}`,
            `Maturity: ${cov.maturity == null ? '—' : cov.maturity}`,
            `Median TTFB: ${cov.median_ttfb_ms == null ? '—' : cov.median_ttfb_ms + ' ms'}`
          );
        } else {
          lines.push('Not measured in this release.');
        }
        lines.push('Source: CivicWeb Observatory, canonical release');
        const text = lines.join('\n');
        const done = () => {
          copy.textContent = 'Copied';
          setTimeout(() => { copy.textContent = 'Copy summary'; }, 1400);
        };
        try {
          await navigator.clipboard.writeText(text);
          done();
        } catch {
          // Clipboard access can be denied; fall back to a selectable prompt.
          window.prompt('Copy the summary:', text);
        }
      });
    }
  }

  /* --------------------------------------------------------------- tabs */

  function activateView(name, focus) {
    if (VIEWS.indexOf(name) === -1) return;
    VIEWS.forEach((v) => {
      const panel = document.getElementById(`view-${v}`);
      const tab = document.getElementById(`tab-${v}`);
      const active = v === name;
      if (panel) panel.hidden = !active;
      if (tab) {
        tab.setAttribute('aria-selected', active ? 'true' : 'false');
        tab.tabIndex = active ? 0 : -1;
        if (active && focus) tab.focus();
      }
    });
    if (name === 'world') {
      renderWorldMap();
      renderWorldVantages();
      renderProbeTable();
    }
    if (history.replaceState) history.replaceState(null, '', `#${name}`);
  }

  function wireTabs() {
    const tabs = $$('.rail__btn');
    tabs.forEach((tab) => {
      tab.addEventListener('click', () => activateView(tab.dataset.view));
      tab.addEventListener('keydown', (event) => {
        const i = tabs.indexOf(tab);
        let next = null;
        if (event.key === 'ArrowRight') next = (i + 1) % tabs.length;
        if (event.key === 'ArrowLeft') next = (i - 1 + tabs.length) % tabs.length;
        if (event.key === 'Home') next = 0;
        if (event.key === 'End') next = tabs.length - 1;
        if (next == null) return;
        event.preventDefault();
        activateView(tabs[next].dataset.view, true);
      });
    });
    const initial = (location.hash || '').replace('#', '');
    if (VIEWS.indexOf(initial) !== -1) activateView(initial);
  }

  /* -------------------------------------------------------------- theme */

  function applyTheme(theme) {
    state.theme = theme;
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem('civicweb-theme', theme);
    } catch (e) {}
    $$('[data-theme-set]').forEach((b) => {
      b.setAttribute('aria-pressed', b.dataset.themeSet === theme ? 'true' : 'false');
    });
  }

  function wireTheme() {
    let saved = null;
    try {
      saved = localStorage.getItem('civicweb-theme');
    } catch (e) {}
    const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    applyTheme(saved || (prefersDark ? 'dark' : 'light'));
    $$('[data-theme-set]').forEach((b) => {
      b.addEventListener('click', () => applyTheme(b.dataset.themeSet));
    });
  }

  /* ---------------------------------------------------------- shortcuts */

  function wireShortcuts() {
    document.addEventListener('keydown', (event) => {
      const tag = (event.target.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
      if (event.key === 't') applyTheme(state.theme === 'dark' ? 'light' : 'dark');
      const n = parseInt(event.key, 10);
      if (n >= 1 && n <= VIEWS.length) activateView(VIEWS[n - 1]);
    });
  }

  /* --------------------------------------------------------------- boot */

  function boot() {
    const rows = window.RAW_DATASET;
    if (!Array.isArray(rows) || !rows.length) {
      const host = $('#findings');
      if (host) {
        host.innerHTML =
          '<li><span class="findings__idx">!</span><div class="findings__body">' +
          '<h3>Dataset unavailable</h3><p>The bundle did not load. Open this page from the ' +
          '<code>dashboard</code> directory so that <code>static/dataset.js</code> resolves.</p></div></li>';
      }
      return;
    }

    state.rows = rows;
    state.live = rows.filter((r) => r.reachable);
    state.global = window.GLOBAL_DATA || null;
    state.world = window.WORLD_DATA || null;
    state.zones = window.ZONE_DATA || null;
    state.registryData = window.REGISTRY_DATA || null;

    renderBinds();
    renderFindings();
    if (state.global) {
      renderVantageTable('#overview-vantage', state.global.vantage_comparison);
      renderSectorTable('#overview-sectors', state.global.sectors);
      renderCountryRank();
      renderCharts();
    }
    renderCoverageTable();
    renderSchemaTable();
    renderWorldMap();
    renderProbeTable();
    renderZoneTable();
    renderRegistryFilters();
    renderRegistry();

    wireTabs();
    wireTheme();
    wireShortcuts();
    wireRegistry();
    wireDossier();

    if (state.world) {
      const first = (state.world.countries || []).find((c) => c.measured);
      if (first) selectCountry(first.code);
    }

    document.body.setAttribute('data-ready', 'true');
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
