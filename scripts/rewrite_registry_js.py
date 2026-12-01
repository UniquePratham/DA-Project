"""Replace the registry section of app.js with the URL-aware implementation.

The registry now reads ``window.REGISTRY_DATA``: one row per measured domain
with its resolved URL, zone, and country. It shows domain and URL totals
separately, offers a country and a zone filter, and makes every resolved URL a
clickable link that opens in a new page.

Usage:
    python scripts/rewrite_registry_js.py
"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
APP = REPO / "dashboard" / "static" / "app.js"

NEW = r'''  /* ----------------------------------------------------------- registry */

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
      cell('Redirected', int(t.redirected_domains), 'resolved to a different host') +
      cell('Countries', int(t.countries), 'with at least one domain') +
      cell('In view', `${int(shownDomains)} / ${int(shownUrls)}`, 'domains / URLs after filters');
  }

  function renderRegistryFilters() {
    const d = state.registryData;
    if (!d) return;

    const country = $('#registry-country');
    if (country && country.options.length <= 1) {
      const opts = (d.countries || [])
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

'''


def main() -> int:
    src = APP.read_text(encoding="utf-8")
    start = src.index("  /* ----------------------------------------------------------- registry */")
    end = src.index("  /* --------------------------------------------------------------- tabs */")
    APP.write_text(src[:start] + NEW + src[end:], encoding="utf-8")
    print("registry section rewritten")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
