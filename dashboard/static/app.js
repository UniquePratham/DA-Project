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
  const mapView = { zoom: 1, x: 0, y: 0, probes: true, connections: true, mode: 'default', groups: [], selectedProbe: null };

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

  function countryHasTouchInterior(path, scale) {
    const b = path.getBBox();
    const radius = 12 / scale;
    if (b.width < radius * 2 || b.height < radius * 2) return false;
    // An inscribed screen-space target catches thin and fragmented shapes
    // that an area threshold accepts. The search control remains available.
    for (let i = 1; i < 10; i++) {
      for (let j = 1; j < 10; j++) {
        const x = b.x + b.width * i / 10;
        const y = b.y + b.height * j / 10;
        if (Array.from({ length: 9 }, (_, k) => {
          const angle = k * Math.PI / 4;
          return path.isPointInFill(new DOMPoint(x + (k === 8 ? 0 : Math.cos(angle) * radius),
            y + (k === 8 ? 0 : Math.sin(angle) * radius)));
        }).every(Boolean)) return true;
      }
    }
    return false;
  }

  function updateMarkerVisibility() {
    const svg = $('#world-map');
    const symbols = $('#world-symbols');
    const map = window.WORLD_MAP;
    const box = svg.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const scale = box.width / (map.width / mapView.zoom);
    symbols.setAttribute('viewBox', `0 0 ${box.width} ${box.height}`);
    const paths = new Map($$('.world-country', svg).map((p) => [p.dataset.code, p]));
    const nodes = [];
    const add = (kind, id, point) => {
      const x = (point.x - mapView.x) * scale;
      const y = (point.y - mapView.y) * scale;
      if (x >= 0 && y >= 0 && x <= box.width && y <= box.height) nodes.push({ kind, id, x, y });
    };
    (state.world.countries || []).forEach((country) => {
      const path = paths.get(country.code);
      const supplementary = !path || !countryHasTouchInterior(path, scale);
      if (path) path.tabIndex = supplementary ? -1 : 0;
      if (!supplementary) return;
      let anchor = map.country_points[country.code];
      if (!anchor && path) {
        const b = path.getBBox();
        anchor = { x: b.x + b.width / 2, y: b.y + b.height / 2 };
      }
      if (anchor) add('country', country.code, anchor);
    });
    if (mapView.probes) state.world.probes.forEach((p) => add('probe', p.id, map.probe_points[p.id]));

    // Screen-space cells bound each cluster's geographic footprint. Reserving
    // 15px at cell edges keeps 28px hit targets disjoint, including neighbours.
    const columns = Math.max(1, Math.floor(box.width / 36));
    const rows = Math.max(1, Math.floor(box.height / 36));
    const cellWidth = box.width / columns;
    const cellHeight = box.height / rows;
    const cells = new Map();
    nodes.forEach((node) => {
      const col = Math.min(columns - 1, Math.floor(node.x / cellWidth));
      const row = Math.min(rows - 1, Math.floor(node.y / cellHeight));
      const id = `${col}-${row}`;
      if (!cells.has(id)) cells.set(id, { id, col, row, members: [] });
      cells.get(id).members.push(node);
    });
    mapView.groups = Array.from(cells.values()).map((group) => ({ ...group,
      x: Math.max(group.col * cellWidth + 15, Math.min((group.col + 1) * cellWidth - 15,
        group.members.reduce((sum, n) => sum + n.x, 0) / group.members.length)),
      y: Math.max(group.row * cellHeight + 15, Math.min((group.row + 1) * cellHeight - 15,
        group.members.reduce((sum, n) => sum + n.y, 0) / group.members.length)),
    }));
    const focused = document.activeElement?.closest('[data-symbol]')?.dataset.symbol;
    symbols.innerHTML = mapView.groups.map((group) => {
      const many = group.members.length > 1;
      const node = group.members[0];
      const probe = node.kind === 'probe' ? state.world.probes.find((p) => p.id === node.id) : null;
      const label = many ? `${group.members.length} nearby geographies and probe regions. Open list.`
        : probe ? `${probe.city} (${probe.id}), ${probe.country}. ${probe.used ? 'Used in release' : 'Catalogue only'}.`
          : `${countryName(node.id)}: ${STATUS_LABEL[statusOf(node.id)]}`;
      const classes = many ? 'world-cluster' : probe
        ? `world-probe${probe.used ? ' is-used' : ''}` : `world-marker world-marker--${statusOf(node.id)}`;
      const members = group.members.map((m) => `${m.kind}:${m.id}`).join(' ');
      const leaders = group.members.map((m) =>
        `<line class="world-symbol-leader" x1="${m.x}" y1="${m.y}" x2="${group.x}" y2="${group.y}" ` +
        `data-member="${m.kind}:${m.id}"></line>`).join('');
      return `<g class="world-symbol-group" data-members="${esc(members)}">${leaders}` +
        `<g class="world-symbol ${classes}" data-symbol="${group.id}" data-members="${esc(members)}" ` +
        `${many ? '' : node.kind === 'country' ? `data-code="${node.id}"` : `data-probe="${node.id}"`} ` +
        `transform="translate(${group.x} ${group.y})" role="button" tabindex="0" ` +
        `aria-label="${esc(label)}"${many ? ' aria-controls="world-inspector" aria-expanded="false"' : ''}>` +
        '<circle class="world-hit" r="14"></circle><circle class="world-symbol-focus" r="12"></circle>' +
        (many ? `<circle class="world-cluster-disc" r="10.5"></circle><text class="world-cluster-count" text-anchor="middle" dy="0.35em">${group.members.length}</text>`
          : probe ? '<circle class="world-probe__halo" r="6"></circle><circle class="world-probe__dot" r="3.5"></circle>'
            : '<circle class="world-marker-dot" r="3.8"></circle>') +
        '</g></g>';
    }).join('');
    if (focused) $(`[data-symbol="${focused}"]`, symbols)?.focus({ preventScroll: true });
    svg.dataset.layoutReady = 'true';
    applyFilter();
    paintSelection();
  }

  function renderWorldMap() {
    const svg = $('#world-map');
    const map = window.WORLD_MAP;
    if (!svg || !map) return;

    // Build the paths once. Re-rendering on every filter click would destroy
    // focus and re-add listeners; instead the paths persist and only their
    // classes change.
    if (!svg.dataset.built) {
      svg.innerHTML =
        (map.countries || [])
          .map((c) => {
            const status = statusOf(c.code);
            return (
              `<path class="world-country world-country--${esc(status)}" d="${c.d}" ` +
              `data-highlight="${c.coastline || c.d}" ` +
              `data-code="${esc(c.code)}" data-area="${c.area == null ? 0 : c.area}" ` +
              `tabindex="0" role="button" ` +
              `aria-label="${esc(c.name)}: ${esc(STATUS_LABEL[status] || status)}"></path>`
            );
          })
          .join('') +
        '<g id="world-connections" aria-hidden="true"></g>' +
        '<path class="world-preview" d="" aria-hidden="true"></path>' +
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
      const dim = worldFilter !== 'all' && status !== worldFilter && el.dataset.code !== state.selectedCountry;
      el.classList.toggle('is-dimmed', dim);
      el.setAttribute('aria-pressed', el.dataset.code === state.selectedCountry ? 'true' : 'false');
    });
    $$('.world-symbol', $('#world-symbols')).forEach((el) => {
      const group = mapView.groups.find((g) => g.id === el.dataset.symbol);
      const matches = group.members.some((m) => m.kind === 'probe' || m.id === state.selectedCountry ||
        worldFilter === 'all' || statusOf(m.id) === worldFilter);
      el.classList.toggle('is-dimmed', !matches);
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
      `<span class="world-legend__group world-legend__connections"><span class="world-legend__k">Connections</span>` +
      `<span class="world-legend__item"><span class="world-legend__assignment"></span>Default assignment</span>` +
      `<span class="world-legend__item"><span class="world-legend__observed"></span>Recorded observations</span>` +
      `<span class="world-legend__item">Geographic links, not measured network routes</span></span>`;
  }

  function renderFilters() {
    const filters = $('#world-filters');
    if (!filters || !state.world) return;
    if (filters.children.length) {
      $$('.world-filter', filters).forEach((b) => {
        b.classList.toggle('is-active', b.dataset.filter === worldFilter);
        b.setAttribute('aria-pressed', String(b.dataset.filter === worldFilter));
      });
      return;
    }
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
    let frame = 0;
    new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(updateMarkerVisibility);
    }).observe(svg);
    $('#world-options').innerHTML = state.world.countries.map((c) =>
      `<option value="${esc(c.name)} (${c.code})"></option>`).join('');
    $('#world-search-form').addEventListener('submit', (event) => {
      event.preventDefault();
      const query = $('#world-search').value.trim().toLocaleLowerCase('en');
      const country = state.world.countries.find((c) =>
        [c.name, c.code, `${c.name} (${c.code})`].some((v) => v.toLocaleLowerCase('en') === query));
      if (country) {
        $('#world-search').setCustomValidity('');
        selectCountry(country.code);
        const point = window.WORLD_MAP.country_points[country.code];
        if (point && mapView.zoom > 1) setMapViewport(mapView.zoom,
          point.x - window.WORLD_MAP.width / mapView.zoom / 2,
          point.y - window.WORLD_MAP.height / mapView.zoom / 2);
      } else {
        $('#world-search').setCustomValidity('Choose a geography by its name or ISO code.');
        $('#world-search').reportValidity();
      }
    });
    $('#world-search').addEventListener('input', () => $('#world-search').setCustomValidity(''));
    const changeZoom = (factor) => {
      const zoom = Math.max(1, Math.min(8, mapView.zoom * factor));
      const point = window.WORLD_MAP.country_points[state.selectedCountry];
      setMapViewport(zoom, point ? point.x - window.WORLD_MAP.width / zoom / 2 : undefined,
        point ? point.y - window.WORLD_MAP.height / zoom / 2 : undefined);
    };
    $('#world-zoom-in').addEventListener('click', () => changeZoom(2));
    $('#world-zoom-out').addEventListener('click', () => changeZoom(0.5));
    $('#world-zoom-reset').addEventListener('click', () => setMapViewport(1, 0, 0));
    $('#world-selection-reset').addEventListener('click', resetMapSelection);
    $('#world-show-probes').addEventListener('change', (event) => {
      mapView.probes = event.target.checked;
      closeMapInspector();
      updateMarkerVisibility();
    });
    $('#world-show-connections').addEventListener('change', (event) => {
      mapView.connections = event.target.checked;
      paintSelection();
    });
    $('#world-connection-mode').addEventListener('change', (event) => {
      mapView.mode = event.target.value;
      paintSelection();
    });
    $('#world-inspector-close').addEventListener('click', () => closeMapInspector(true));
    $('#world-inspector').addEventListener('keydown', (event) => {
      if (event.key === 'Escape') closeMapInspector(true);
    });
    $('#world-inspector-body').addEventListener('click', (event) => {
      const country = event.target.closest('[data-map-country]');
      const probe = event.target.closest('[data-map-probe]');
      if (country) selectCountry(country.dataset.mapCountry);
      if (probe) inspectProbe(probe.dataset.mapProbe);
    });

    const stage = $('#world-stage');
    let drag = null;
    let suppressClick = false;
    stage.addEventListener('pointerdown', (event) => {
      if (event.button !== 0 || mapView.zoom === 1 || event.target.closest('.world-symbol')) return;
      drag = { id: event.pointerId, x: event.clientX, y: event.clientY, mapX: mapView.x, mapY: mapView.y, moved: false };
    });
    stage.addEventListener('pointermove', (event) => {
      if (!drag) return;
      const dx = event.clientX - drag.x;
      const dy = event.clientY - drag.y;
      if (!drag.moved && Math.hypot(dx, dy) < 5) return;
      drag.moved = true;
      stage.setPointerCapture(drag.id);
      const scale = svg.getBoundingClientRect().width / (window.WORLD_MAP.width / mapView.zoom);
      setMapViewport(mapView.zoom, drag.mapX - dx / scale, drag.mapY - dy / scale);
    });
    const endDrag = (event) => {
      if (drag?.moved && event.type === 'pointerup') suppressClick = true;
      drag = null;
    };
    stage.addEventListener('pointerup', endDrag);
    stage.addEventListener('pointercancel', endDrag);
    stage.addEventListener('click', (event) => {
      if (suppressClick) {
        suppressClick = false;
        event.stopImmediatePropagation();
      }
    }, true);
    stage.addEventListener('keydown', (event) => {
      if (event.target !== stage || mapView.zoom === 1) return;
      const moves = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
      if (!moves[event.key]) return;
      event.preventDefault();
      const [x, y] = moves[event.key];
      setMapViewport(mapView.zoom, mapView.x + x * 80 / mapView.zoom, mapView.y + y * 80 / mapView.zoom);
    });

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
      previewCountry(c.code);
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
      if (target(event)) {
        previewCountry(null);
        hideTip();
      }
    });
    svg.addEventListener('focusin', (event) => {
      const el = target(event);
      if (!el) return;
      previewCountry(el.dataset.code);
      const b = el.getBoundingClientRect();
      showTip({ clientX: Math.max(0, Math.min(innerWidth - 30, b.x + b.width / 2)),
        clientY: Math.max(0, Math.min(innerHeight - 30, b.y + b.height / 2)) }, esc(countryName(el.dataset.code)));
    });
    svg.addEventListener('focusout', () => {
      previewCountry(null);
      hideTip();
    });

    const symbols = $('#world-symbols');
    const activate = (el) => {
      const group = mapView.groups.find((g) => g.id === el.dataset.symbol);
      if (!group) return;
      if (group.members.length > 1) inspectCluster(group);
      else if (group.members[0].kind === 'probe') inspectProbe(group.members[0].id);
      else selectCountry(group.members[0].id);
      hideTip();
    };
    symbols.addEventListener('click', (event) => {
      const el = event.target.closest('.world-symbol');
      if (el) activate(el);
    });
    symbols.addEventListener('keydown', (event) => {
      const el = event.target.closest('.world-symbol');
      if (el && (event.key === 'Enter' || event.key === ' ')) {
        event.preventDefault();
        activate(el);
      }
    });
    const symbolTip = (event) => {
      const el = event.target.closest('.world-symbol');
      if (!el) return;
      previewCountry(el.dataset.code);
      const b = el.getBoundingClientRect();
      showTip(event.type === 'focusin' ? { clientX: b.x + b.width / 2, clientY: b.y + b.height / 2 } : event,
        esc(el.getAttribute('aria-label')));
    };
    symbols.addEventListener('mouseover', symbolTip);
    symbols.addEventListener('focusin', symbolTip);
    const clearSymbolPreview = () => {
      previewCountry(null);
      hideTip();
    };
    symbols.addEventListener('mouseout', clearSymbolPreview);
    symbols.addEventListener('focusout', clearSymbolPreview);
  }

  function setMapViewport(zoom, x, y) {
    const map = window.WORLD_MAP;
    const oldWidth = map.width / mapView.zoom;
    const oldHeight = map.height / mapView.zoom;
    mapView.zoom = Math.max(1, Math.min(8, zoom));
    const width = map.width / mapView.zoom;
    const height = map.height / mapView.zoom;
    mapView.x = Math.max(0, Math.min(map.width - width, x == null ? mapView.x + (oldWidth - width) / 2 : x));
    mapView.y = Math.max(0, Math.min(map.height - height, y == null ? mapView.y + (oldHeight - height) / 2 : y));
    $('#world-map').setAttribute('viewBox', `${mapView.x} ${mapView.y} ${width} ${height}`);
    $('#world-zoom-level').textContent = `${mapView.zoom}×`;
    $('#world-zoom-in').disabled = mapView.zoom === 8;
    $('#world-zoom-out').disabled = mapView.zoom === 1;
    $('#world-stage').classList.toggle('is-zoomed', mapView.zoom > 1);
    closeMapInspector();
    previewCountry(null);
    hideTip();
    updateMarkerVisibility();
  }

  function closeMapInspector(restoreFocus) {
    const inspector = $('#world-inspector');
    inspector.hidden = true;
    $$('.world-cluster', $('#world-symbols')).forEach((el) => el.setAttribute('aria-expanded', 'false'));
    if (restoreFocus) $(`[data-symbol="${inspector.dataset.trigger}"]`, $('#world-symbols'))?.focus({ preventScroll: true });
  }

  function inspectCluster(group) {
    const panel = $('#world-inspector');
    panel.hidden = false;
    panel.dataset.trigger = group.id;
    $('#world-inspector-title').textContent = `${group.members.length} locations in this area`;
    $('#world-inspector-body').innerHTML = '<ul class="world-location-list">' + group.members.map((m) => {
      if (m.kind === 'country') return `<li><button type="button" data-map-country="${m.id}" aria-pressed="${m.id === state.selectedCountry}">` +
        `<b>${esc(countryName(m.id))}</b><span>${esc(STATUS_LABEL[statusOf(m.id)])}</span></button></li>`;
      const p = state.world.probes.find((probe) => probe.id === m.id);
      return `<li><button type="button" data-map-probe="${m.id}"><b>${esc(p.city)} (${p.id})</b>` +
        `<span>Probe region, ${esc(p.country)}; ${p.used ? 'used in release' : 'catalogue only'}</span></button></li>`;
    }).join('') + '</ul>';
    $(`[data-symbol="${group.id}"]`, $('#world-symbols'))?.setAttribute('aria-expanded', 'true');
    $('#world-inspector-title').focus({ preventScroll: true });
  }

  function inspectProbe(id) {
    const p = state.world.probes.find((probe) => probe.id === id);
    if (!p) return;
    mapView.selectedProbe = id;
    const panel = $('#world-inspector');
    panel.hidden = false;
    const group = mapView.groups.find((g) => g.members.some((m) => m.kind === 'probe' && m.id === id));
    if (group) panel.dataset.trigger = group.id;
    $('#world-inspector-title').textContent = `${p.city} (${p.id})`;
    const fields = { region: p.id, city: p.city, country: p.country, records: int(p.rows),
      reachable: int(p.reachable), targets: int(p.targets), usage: p.used ? 'Used in this release' : 'Catalogue only' };
    const labels = { region: 'Region ID', city: 'City', country: 'Country', records: 'Measurement records',
      reachable: 'Reachable records', targets: 'Target geographies', usage: 'Release use' };
    $('#world-inspector-body').innerHTML = '<dl class="world-probe-details">' + Object.entries(fields).map(([key, value]) =>
      `<div><dt>${labels[key]}</dt><dd data-probe-field="${key}">${esc(value)}</dd></div>`).join('') +
      '</dl><p class="world-help">Approximate catalogue city location. Release use is historical; this does not indicate a currently running server.</p>';
    paintSelection();
    $('#world-inspector-title').focus({ preventScroll: true });
  }

  function resetMapSelection() {
    state.selectedCountry = null;
    mapView.selectedProbe = null;
    $('#country-name').textContent = 'Country measurements';
    $('#country-vantage').textContent = '';
    $('#country-details').hidden = true;
    $('#country-empty').hidden = false;
    $('#world-search').value = '';
    closeMapInspector();
    previewCountry(null);
    hideTip();
    paintSelection();
    applyFilter();
  }

  function previewCountry(code) {
    const svg = $('#world-map');
    const country = code ? $(`.world-country[data-code="${code}"]`, svg) : null;
    $('.world-preview', svg).setAttribute('d', country ? country.dataset.highlight : '');
  }

  function paintSelection() {
    const svg = $('#world-map');
    if (!svg) return;
    const outline = $('.world-selected', svg);
    const selectedCountry = state.selectedCountry ? countryByCode(state.selectedCountry) : null;
    const selected = state.selectedCountry
      ? $(`.world-country[data-code="${state.selectedCountry}"]`, svg)
      : null;
    const map = window.WORLD_MAP;
    const countryPaths = map.connections?.[state.selectedCountry] || {};
    const regions = selectedCountry ? (mapView.mode === 'observed'
      ? selectedCountry.observed_probes.map((p) => p.region)
      : selectedCountry.vantage_class !== 'unmeasurable' && selectedCountry.probe_region ? [selectedCountry.probe_region] : []) : [];
    const shownRegions = mapView.connections ? regions.filter((region) => countryPaths[region]) : [];
    $('#world-connections').innerHTML = shownRegions.map((region) =>
      `<path class="${mapView.mode === 'observed' ? 'world-observation' : 'world-assignment'}" ` +
      `data-region="${region}" d="${countryPaths[region]}"></path>`).join('');
    const note = $('#world-connection-note');
    if (!selectedCountry) note.textContent = 'No geography selected.';
    else if (!mapView.connections) note.textContent = `Connections hidden for ${selectedCountry.name}.`;
    else if (mapView.mode === 'observed') note.textContent = selectedCountry.observed_probes.length
      ? `Recorded observations for ${selectedCountry.name}: ` + selectedCountry.observed_probes.map((p) =>
        `${p.city} (${p.region}, ${p.country}), ${p.domestic ? 'domestic' : 'foreign'}; ${int(p.domains)} records`).join('. ') + '. Geographic links, not measured network routes.'
      : `No recorded observations for ${selectedCountry.name}.`;
    else note.textContent = shownRegions.length
      ? `Current default for ${selectedCountry.name}: ${selectedCountry.probe_city} (${selectedCountry.probe_region}, ${selectedCountry.probe_country}). Candidate geographic assignment, not a measured network route.`
      : `No valid default probe for ${selectedCountry.name}.`;
    if (outline) {
      outline.setAttribute('d', selected ? selected.dataset.highlight : '');
    }
    $$('.world-country, .world-marker', svg).forEach((el) => {
      el.setAttribute('aria-pressed', el.dataset.code === state.selectedCountry ? 'true' : 'false');
    });
    $$('.world-symbol', $('#world-symbols')).forEach((el) => {
      const members = el.dataset.members.split(' ');
      const countrySelected = !!state.selectedCountry && members.includes(`country:${state.selectedCountry}`);
      const probeSelected = !!mapView.selectedProbe && members.includes(`probe:${mapView.selectedProbe}`);
      el.classList.toggle('is-selected', countrySelected || probeSelected);
      el.classList.toggle('is-connected', shownRegions.some((r) => members.includes(`probe:${r}`)));
      el.setAttribute('aria-pressed', String(countrySelected || probeSelected));
      const group = el.parentElement;
      $$('.world-symbol-leader', group).forEach((line) => line.classList.toggle('is-selected',
        line.dataset.member === `country:${state.selectedCountry}` || line.dataset.member === `probe:${mapView.selectedProbe}`));
    });
    $$('[data-map-country]', $('#world-inspector')).forEach((el) =>
      el.setAttribute('aria-pressed', String(el.dataset.mapCountry === state.selectedCountry)));
  }

  function selectCountry(code) {
    const cov = countryByCode(code);
    if (!cov) return;

    state.selectedCountry = code;
    $('#country-details').hidden = false;
    $('#country-empty').hidden = true;
    $('#world-search').value = `${cov.name} (${cov.code})`;
    hideTip();
    paintSelection();
    applyFilter();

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

    if (state.world) resetMapSelection();

    document.body.setAttribute('data-ready', 'true');
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
