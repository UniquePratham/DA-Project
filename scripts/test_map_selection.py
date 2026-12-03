"""Exhaustively test map selection using the browser's actual hit-testing.

For each country, find a point that the browser actually targets as its path or
marker, click that point, and assert the dossier shows the expected country.
This catches z-order bugs, unclickable geometry, marker overlaps, and
SVG-to-screen coordinate mistakes.

Usage:
    python scripts/test_map_selection.py [--width 390]
"""

from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parent.parent
PAGE = (REPO / "dashboard" / "index.html").resolve().as_uri()

FIND_POINTS = """
() => {
  const svg = document.querySelector('#world-map');
  const screen = (x, y) => {
    const point = svg.createSVGPoint();
    point.x = x;
    point.y = y;
    const p = point.matrixTransform(svg.getScreenCTM());
    return {x: p.x, y: p.y};
  };
  const local = (x, y) => {
    const point = svg.createSVGPoint();
    point.x = x;
    point.y = y;
    const p = point.matrixTransform(svg.getScreenCTM().inverse());
    return {x: p.x, y: p.y};
  };
  const codeAt = (x, y) => {
    const el = document.elementFromPoint(x, y);
    const target = el?.closest('.world-country, .world-marker');
    return target?.dataset.code || null;
  };
  const out = [];
  const wanted = (window.WORLD_DATA?.countries || []).map((country) => country.code);
  for (const code of wanted) {
    const path = [...svg.querySelectorAll('.world-country')]
      .find((el) => el.dataset.code === code);
    let point = null;
    let via = 'path';
    if (path) {
      const bb = path.getBBox();
      const steps = 80;
      for (let i = 0; i <= steps && !point; i++) {
        for (let j = 0; j <= steps && !point; j++) {
          const x = bb.x + (bb.width * i) / steps;
          const y = bb.y + (bb.height * j) / steps;
          const client = screen(x, y);
          const pixel = {x: Math.round(client.x), y: Math.round(client.y)};
          if (codeAt(pixel.x, pixel.y) === code) point = local(pixel.x, pixel.y);
        }
      }
    }
    if (!point) {
      const marker = [...svg.querySelectorAll('.world-marker')]
        .find((el) => el.dataset.code === code);
      if (marker) {
        via = 'marker';
        const center = screen(+marker.getAttribute('cx'), +marker.getAttribute('cy'));
        const radiusPoint = screen(
          +marker.getAttribute('cx') + +marker.getAttribute('r'),
          +marker.getAttribute('cy')
        );
        const radius = Math.hypot(radiusPoint.x - center.x, radiusPoint.y - center.y);
        for (let ring = 0; ring <= 6 && !point; ring++) {
          const r = radius * ring / 6;
          for (let i = 0; i < 48 && !point; i++) {
            const angle = (2 * Math.PI * i) / 48;
            const x = Math.round(center.x + Math.cos(angle) * r);
            const y = Math.round(center.y + Math.sin(angle) * r);
            if (codeAt(x, y) === code) point = local(x, y);
          }
        }
      }
    }
    out.push({code, point, via: point ? via : 'none'});
  }
  return out;
}
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--width", type=int, default=1600, help="Browser viewport width in CSS pixels")
    parser.add_argument("--url", default=PAGE, help="Dashboard URL; defaults to the local static page")
    parser.add_argument("--theme", choices=["light", "dark"], default="light")
    args = parser.parse_args()

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": args.width, "height": 1000})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(args.url)
        page.wait_for_selector("body[data-ready='true']", timeout=20000)
        page.click(f"[data-theme-set='{args.theme}']")
        page.click("[data-view='world']")
        page.wait_for_timeout(800)
        document_width = page.evaluate("document.documentElement.scrollWidth")
        horizontal_overflow = document_width > args.width
        print(
            f"horizontal document overflow: "
            f"{document_width}px > {args.width}px" if horizontal_overflow
            else f"horizontal document overflow: none ({document_width}px)"
        )

        points = page.evaluate(FIND_POINTS)
        no_point = [p["code"] for p in points if not p["point"]]
        via_marker = [p["code"] for p in points if p.get("via") == "marker"]
        print(f"countries: {len(points)}  selectable: {len(points) - len(no_point)}")
        print(f"  tested through a marker: {via_marker}")
        if no_point:
            print(f"  no point at all: {no_point}")

        # Click each point and confirm the dossier updates. Re-read the browser
        # hit target immediately before clicking in case selection reflowed the
        # map between country iterations.
        click_failures = []
        assignment_failures = []
        for p in points:
            if not p["point"]:
                continue
            sx, sy = page.evaluate(
                """(point) => {
                    const svg = document.querySelector('#world-map');
                    const p = svg.createSVGPoint();
                    p.x = point.x;
                    p.y = point.y;
                    const client = p.matrixTransform(svg.getScreenCTM());
                    return [Math.round(client.x), Math.round(client.y)];
                }""",
                p["point"],
            )
            page.mouse.click(sx, sy)
            page.wait_for_timeout(20)
            shown = page.eval_on_selector("#country-name", "e => e.textContent")
            expected = page.evaluate(
                """(code) => {
                    const w = window.WORLD_DATA;
                    const c = (w.countries || []).find(x => x.code === code);
                    return c ? c.name : code;
                }""",
                p["code"],
            )
            if shown != expected:
                click_failures.append((p["code"], expected, shown))
            assignment = page.evaluate(
                """(code) => {
                    const country = window.WORLD_DATA.countries.find((c) => c.code === code);
                    const countryPoint = window.WORLD_MAP.country_points[code];
                    const probePoint = window.WORLD_MAP.probe_points[country?.probe_region];
                    return {
                        actual: document.querySelector('.world-assignment').getAttribute('d'),
                        expected: countryPoint && probePoint
                            ? `M${probePoint.x} ${probePoint.y}L${countryPoint.x} ${countryPoint.y}`
                            : ''
                    };
                }""",
                p["code"],
            )
            if assignment["actual"] != assignment["expected"]:
                assignment_failures.append((p["code"], assignment["expected"], assignment["actual"]))

        keyboard_failures = []
        for country in page.evaluate("window.WORLD_DATA.countries.map((c) => c.code)"):
            locator = page.locator(
                f'.world-country[data-code="{country}"], .world-marker[data-code="{country}"]'
            ).first
            locator.focus()
            page.keyboard.press("Enter")
            shown = page.eval_on_selector("#country-name", "e => e.textContent")
            expected = page.evaluate(
                "(code) => window.WORLD_DATA.countries.find((c) => c.code === code).name",
                country,
            )
            if shown != expected:
                keyboard_failures.append((country, expected, shown))

        print(f"\nclick mismatches: {len(click_failures)}")
        for code, want, got in click_failures[:40]:
            print(f"  clicked {code} ({want}): dossier showed {got!r}")

        print(f"assignment line mismatches: {len(assignment_failures)}")
        for code, want, got in assignment_failures[:40]:
            print(f"  {code}: expected {want!r}, got {got!r}")

        print(f"keyboard mismatches: {len(keyboard_failures)}")
        for code, want, got in keyboard_failures[:40]:
            print(f"  Enter on {code}: dossier showed {got!r}, expected {want!r}")

        print(f"\nconsole errors: {errors or 'none'}")
        browser.close()

    return 0 if (
        not no_point
        and not horizontal_overflow
        and not click_failures
        and not assignment_failures
        and not keyboard_failures
        and not errors
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
