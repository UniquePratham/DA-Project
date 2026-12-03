"""Exercise real map targets, clusters, probes and geographic connection paths.

Run --matrix for all eight required widths in both themes. Pointer tests use
browser hit-testing and native clicks, never synthetic dispatchEvent calls.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from io import BytesIO
from itertools import combinations
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, sync_playwright
from PIL import Image

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from services.infrastructure.vantage import CENTROIDS, REGION_COORDS

PAGE = (REPO / "dashboard" / "index.html").as_uri()
WIDTHS = (320, 375, 390, 414, 768, 1024, 1280, 1600)
WORLD = json.loads((REPO / "dashboard" / "static" / "world.json").read_text(encoding="utf-8"))
COUNTRIES = {c["code"]: c for c in WORLD["countries"]}

FIND_POINTS = """(options) => {
  const {codes, polygonsOnly = false} = options || {};
  const svg = document.querySelector('#world-map');
  const wanted = codes || window.WORLD_DATA.countries.map(c => c.code);
  return wanted.map(code => {
    const symbol = [...document.querySelectorAll('.world-symbol')]
      .find(el => el.dataset.members.split(' ').includes(`country:${code}`));
    if (symbol && !polygonsOnly) return {code, symbol: symbol.dataset.symbol};
    const path = svg.querySelector(`[data-code="${code}"]`);
    if (!path) return {code};
    const b = path.getBBox();
    for (let i = 1; i < 50; i++) {
      for (let j = 1; j < 50; j++) {
        const local = new DOMPoint(b.x + b.width*i/50, b.y + b.height*j/50);
        if (!path.isPointInFill(local)) continue;
        const p = local.matrixTransform(svg.getScreenCTM());
        const target = document.elementFromPoint(Math.round(p.x), Math.round(p.y));
        if (target?.closest('.world-country')?.dataset.code === code)
          return {code, x: Math.round(p.x), y: Math.round(p.y)};
      }
    }
    return {code};
  });
}"""


def validate_connection(path: str, code: str, region: str) -> None:
    pieces = []
    for part in path.split("M"):
        if not part:
            continue
        values = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", part)]
        points = list(zip(values[::2], values[1::2]))
        assert all(0 <= x <= 1000 and 0 <= y <= 500 for x, y in points)
        assert all(abs(a[0] - b[0]) < 500 for a, b in zip(points, points[1:])), (code, region)
        pieces.append(points)
    assert pieces, (code, region)
    for point, coord in ((pieces[0][0], CENTROIDS[code]), (pieces[-1][-1], REGION_COORDS[region])):
        lat, lon = coord
        expected = ((lon + 180) / 360 * 1000, (90 - lat) / 180 * 500)
        assert math.dist(point, expected) < 0.15, (code, region, point, expected)
    for a, b in zip(pieces, pieces[1:]):
        assert {a[-1][0], b[0][0]} == {0.0, 1000.0}, (code, region)
        assert abs(a[-1][1] - b[0][1]) < 0.1


def activate_member(page, kind: str, identifier: str, keyboard: bool = False) -> None:
    symbol = page.locator(f'.world-symbol[data-members~="{kind}:{identifier}"]')
    assert symbol.count() == 1, (kind, identifier, "missing or duplicate symbol")
    if keyboard:
        page.keyboard.press("Tab")
        symbol.focus()
        try:
            page.wait_for_function("""id => {
                const el = document.querySelector(`[data-symbol="${id}"]`);
                return el === document.activeElement && getComputedStyle(el.querySelector('.world-symbol-focus')).opacity === '1';
            }""", arg=symbol.get_attribute('data-symbol'), timeout=5000)
        except PlaywrightTimeoutError as error:
            detail = symbol.evaluate("""el => ({focused: el === document.activeElement,
                visible: el.matches(':focus-visible'), opacity: getComputedStyle(el.querySelector('.world-symbol-focus')).opacity,
                active: document.activeElement.outerHTML.slice(0, 200)})""")
            raise AssertionError((kind, identifier, 'keyboard focus', detail)) from error
        page.keyboard.press("Enter")
    else:
        symbol.click()
    if "world-cluster" in (symbol.get_attribute("class") or ""):
        member = page.locator(f'[data-map-{kind}="{identifier}"]')
        assert member.count() == 1
        if keyboard:
            member.focus()
            page.keyboard.press("Space")
        else:
            member.click()


def select_country(page, code: str, keyboard: bool = False) -> None:
    symbol = page.locator(f'.world-symbol[data-members~="country:{code}"]')
    if symbol.count():
        activate_member(page, "country", code, keyboard)
        return
    path = page.locator(f'.world-country[data-code="{code}"]')
    if keyboard:
        path.focus()
        page.keyboard.press("Enter")
    else:
        page.locator('#world-stage').evaluate(
            "el=>window.scrollTo({top:scrollY+el.getBoundingClientRect().top-100,behavior:'instant'})"
        )
        point = page.evaluate(FIND_POINTS, {'codes': [code]})[0]
        assert "x" in point, (code, "no directly hittable geometry or cluster")
        page.mouse.click(point["x"], point["y"])


def check_country(page, code: str) -> None:
    assert page.locator("#country-name").inner_text() == COUNTRIES[code]["name"], code
    assert page.locator("#country-vantage").inner_text(), code
    path = page.locator(f'.world-country[data-code="{code}"]')
    if path.count():
        assert page.locator('.world-selected').get_attribute('d') == path.get_attribute('data-highlight'), code
        assert path.get_attribute('aria-pressed') == 'true', code
    symbol = page.locator(f'.world-symbol[data-members~="country:{code}"]')
    if symbol.count():
        assert symbol.get_attribute('aria-pressed') == 'true', code
        assert 'is-selected' in symbol.get_attribute('class'), code


def check_boundary_highlights(page) -> None:
    preview = page.locator('.world-preview')
    selected = page.locator('.world-selected')
    page.keyboard.press('Tab')
    for code in ('US', 'CA', 'RU', 'CH'):
        path = page.locator(f'.world-country[data-code="{code}"]')
        path.focus()
        assert preview.get_attribute('d') == path.get_attribute('data-highlight'), code
        if code == 'US':
            assert preview.get_attribute('d') != path.get_attribute('d')
            assert 'Z' not in preview.get_attribute('d')
        if code == 'CH':
            assert preview.get_attribute('d') == path.get_attribute('d')
        assert preview.evaluate('el=>parseFloat(getComputedStyle(el).strokeWidth)') >= 2
        page.keyboard.press('Enter')
        check_country(page, code)
        assert selected.evaluate('el=>parseFloat(getComputedStyle(el).strokeWidth)') >= 3
        assert selected.evaluate('el=>getComputedStyle(el).vectorEffect') == 'non-scaling-stroke'

    page.locator('#world-search').focus()
    assert preview.get_attribute('d') == ''
    page.locator('#world-stage').evaluate(
        "el=>window.scrollTo({top:scrollY+el.getBoundingClientRect().top-100,behavior:'instant'})"
    )
    point = next(p for p in page.evaluate(FIND_POINTS, {'polygonsOnly': True}) if 'x' in p)
    page.mouse.move(point['x'], point['y'])
    path = page.locator(f'.world-country[data-code="{point["code"]}"]')
    assert preview.get_attribute('d') == path.get_attribute('data-highlight')
    assert preview.evaluate("el=>el.compareDocumentPosition(document.querySelector('.world-country')) & Node.DOCUMENT_POSITION_PRECEDING")
    assert preview.evaluate('el=>getComputedStyle(el).pointerEvents') == 'none'
    page.locator('#world-search').hover()
    assert preview.get_attribute('d') == ''

    page.click('#world-zoom-in')
    assert selected.evaluate('el=>parseFloat(getComputedStyle(el).strokeWidth)') >= 3
    page.click('#world-zoom-reset')
    page.click('#world-selection-reset')


def check_inland_seam_pixels(page) -> None:
    if page.viewport_size['width'] < 1024:
        return
    page.fill('#world-search', 'US')
    page.locator('#world-search-form button').click()
    page.locator('#world-search').hover()
    svg = page.locator('#world-map')
    svg.scroll_into_view_if_needed()
    image = Image.open(BytesIO(svg.screenshot())).convert('RGB')
    width, height = image.size
    ink = page.locator('.world-selected').evaluate("""el => {
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = 1;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = getComputedStyle(el).stroke;
      ctx.fillRect(0, 0, 1, 1);
      return [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3);
    }""")

    def ink_count(bounds):
        left, top, right, bottom = bounds
        return sum(math.dist(image.getpixel((x, y)), ink) < 45
            for x in range(left, right) for y in range(top, bottom))

    def box(west, east, south, north):
        return (round((west + 180) / 360 * width), round((90 - north) / 180 * height),
            round((east + 180) / 360 * width), round((90 - south) / 180 * height))

    for bounds in (box(-115, -108, 48, 50), box(-142, -140, 62, 68)):
        assert ink_count(bounds) == 0, ('bright inland seam', bounds)
    assert ink_count(box(-164, -152, 54, 59)) > 0, 'Alaska coastline highlight is missing'
    page.click('#world-selection-reset')


def check_paths(page, code: str, mode: str = "default") -> None:
    expected = COUNTRIES[code]
    regions = {p["region"] for p in expected["observed_probes"]} if mode == "observed" else (
        {expected["probe_region"]} if expected["vantage_class"] != "unmeasurable" and code in CENTROIDS else set()
    )
    paths = page.locator('#world-connections path').evaluate_all(
        "els => els.map(el => ({region: el.dataset.region, d: el.getAttribute('d'), cls: el.getAttribute('class')}))"
    )
    assert {p['region'] for p in paths} == regions, (code, mode, regions, paths)
    for p in paths:
        assert p['cls'] == ('world-observation' if mode == 'observed' else 'world-assignment')
        validate_connection(p['d'], code, p['region'])


def check_tooltips(page) -> None:
    def visible() -> None:
        page.wait_for_function("""() => {
          const tip = document.querySelector('#tip');
          return tip.getAttribute('aria-hidden') === 'false' &&
            Number(getComputedStyle(tip).opacity) > 0.99 && tip.textContent.trim();
        }""", timeout=5000)
        bounds = page.locator('#tip').bounding_box()
        viewport = page.viewport_size
        assert bounds and viewport
        assert 0 <= bounds['x'] and bounds['x'] + bounds['width'] <= viewport['width']
        assert 0 <= bounds['y'] and bounds['y'] + bounds['height'] <= viewport['height']

    symbol = page.locator('.world-symbol').first
    symbol.hover()
    visible()
    page.locator('#world-search').focus()
    page.keyboard.press('Tab')
    symbol.focus()
    visible()
    page.locator('#world-search').focus()
    page.locator('#world-search').hover()
    page.wait_for_function("getComputedStyle(document.querySelector('#tip')).opacity === '0'")

    page.locator('#world-stage').evaluate(
        "el=>window.scrollTo({top:scrollY+el.getBoundingClientRect().top-100,behavior:'instant'})"
    )
    point = next(p for p in page.evaluate(FIND_POINTS, {'polygonsOnly': True}) if 'x' in p)
    page.mouse.move(point['x'], point['y'])
    visible()
    path = page.locator(f'.world-country[data-code="{point["code"]}"]')
    path.focus()
    visible()
    page.locator('#world-search').focus()
    page.locator('#world-search').hover()
    page.wait_for_function("getComputedStyle(document.querySelector('#tip')).opacity === '0'")


def run_case(browser, width: int, theme: str, url: str, output: Path) -> dict:
    context = browser.new_context(viewport={"width": width, "height": 1100}, has_touch=True, reduced_motion='reduce')
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(url)
    page.wait_for_selector("body[data-ready='true']", timeout=30000)
    page.click("[data-view='world']")
    page.click(f"[data-theme-set='{theme}']")
    page.wait_for_selector("#world-map[data-layout-ready='true']")
    assert page.locator('#country-empty').is_visible()
    assert page.locator('#country-details').is_hidden()
    assert page.locator('.world-selected').get_attribute('d') == ''
    assert page.locator('#world-connections path').count() == 0
    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
    page.locator('.world-stage').scroll_into_view_if_needed()
    page.locator('.world-wrap').screenshot(path=str(output / f'world-{width}-{theme}-neutral.png'))
    check_boundary_highlights(page)
    check_inland_seam_pixels(page)
    check_tooltips(page)

    sizes = page.locator('.world-symbol').evaluate_all("""els => els.map(el => {
      const r = el.querySelector('.world-hit').getBoundingClientRect();
      const symbol = el.getBoundingClientRect();
      return {x: r.x+r.width/2, y: r.y+r.height/2, w:r.width, h:r.height, members:el.dataset.members};
    })""")
    for item in sizes:
        assert item['w'] >= 27.9 and item['h'] >= 27.9, item
    for a, b in combinations(sizes, 2):
        assert math.hypot(a['x'] - b['x'], a['y'] - b['y']) >= 29.9, (a,b)

    points = {p['code']: p for p in page.evaluate(FIND_POINTS)}
    for index, code in enumerate(COUNTRIES):
        point = points[code]
        if 'symbol' in point:
            activate_member(page, 'country', code)
        else:
            assert 'x' in point, (width, code, 'no hit target')
            page.locator('.world-stage').scroll_into_view_if_needed()
            # The inspector changes document height; resolve current screen coordinates.
            select_country(page, code)
        check_country(page, code)
        check_paths(page, code)
        page.locator('[data-filter="unmeasurable"]').evaluate('el=>el.click()')
        check_country(page, code)
        symbol = page.locator(f'.world-symbol[data-members~="country:{code}"]')
        if symbol.count():
            assert 'is-dimmed' not in symbol.get_attribute('class')
        page.locator('[data-filter="all"]').evaluate('el=>el.click()')
        if (index + 1) % 50 == 0:
            print(f'  {width}px {theme}: pointer {index+1}/{len(COUNTRIES)}',flush=True)

    for code in COUNTRIES:
        select_country(page, code, keyboard=True)
        check_country(page, code)

    for p in WORLD['probes']:
        anchor = page.locator(f'.world-symbol-leader[data-member="probe:{p["id"]}"]').evaluate("""el => {
          const p = new DOMPoint(+el.getAttribute('x1'), +el.getAttribute('y1')).matrixTransform(el.getScreenCTM());
          const map = document.querySelector('#world-map');
          return new DOMPoint(p.x,p.y).matrixTransform(map.getScreenCTM().inverse()).toJSON();
        }""")
        lat, lon = REGION_COORDS[p['id']]
        assert math.dist((anchor['x'], anchor['y']), ((lon+180)/360*1000, (90-lat)/180*500)) < 0.15
        activate_member(page, 'probe', p['id'])
        values = page.locator('[data-probe-field]').evaluate_all(
            'els => Object.fromEntries(els.map(el => [el.dataset.probeField,el.textContent]))'
        )
        assert values == {'region': p['id'], 'city': p['city'], 'country': p['country'],
            'records': f"{p['rows']:,}", 'reachable': f"{p['reachable']:,}",
            'targets': f"{p['targets']:,}", 'usage': 'Used in this release' if p['used'] else 'Catalogue only'}, (p,values)
        assert 'currently running server' in page.locator('#world-inspector-body').inner_text()
        activate_member(page, 'probe', p['id'], keyboard=True)

    page.select_option('#world-connection-mode', 'observed')
    for code in ('IL', 'GE', 'AQ'):
        select_country(page, code, keyboard=True)
        check_paths(page, code, 'observed')
    select_country(page, 'IL', keyboard=True)
    page.locator('.world-wrap').screenshot(path=str(output / f'world-{width}-{theme}-provenance.png'))
    page.select_option('#world-connection-mode', 'default')
    select_country(page, 'WF', keyboard=True)
    check_paths(page, 'WF')
    assert 'M' in page.locator('#world-connections path').first.get_attribute('d')
    page.uncheck('#world-show-connections')
    assert page.locator('#world-connections path').count() == 0
    page.check('#world-show-connections')
    page.uncheck('#world-show-probes')
    assert not page.locator('.world-symbol[data-members*="probe:"]').count()
    page.check('#world-show-probes')

    page.fill('#world-search', 'IL')
    page.locator('#world-search-form button').click()
    check_country(page, 'IL')
    page.click('#world-zoom-in')
    page.click('#world-zoom-in')
    check_country(page, 'IL')
    assert page.locator('#world-zoom-level').inner_text() == '4×'
    page.locator('#world-stage').focus()
    before = page.locator('#world-map').get_attribute('viewBox')
    page.keyboard.press('ArrowRight')
    assert page.locator('#world-map').get_attribute('viewBox') != before
    for size in page.locator('.world-hit').evaluate_all('els => els.map(el=>el.getBoundingClientRect().width)'):
        assert size >= 27.9
    page.locator('.world-wrap').screenshot(path=str(output / f'world-{width}-{theme}-zoom.png'))
    stage = page.locator('#world-stage')
    stage.scroll_into_view_if_needed()
    before = page.locator('#world-map').get_attribute('viewBox')
    # Native drag on the geography plane, away from the symbol overlay.
    drag_point = page.evaluate("""() => {
      const stage=document.querySelector('#world-stage').getBoundingClientRect();
      for(let x=0.3;x<0.8;x+=0.1) for(let y=0.3;y<0.8;y+=0.1) {
        const px=stage.x+stage.width*x, py=stage.y+stage.height*y;
        if(!document.elementFromPoint(px,py)?.closest('.world-symbol')) return {x:px,y:py};
      }
    }""")
    assert drag_point
    page.mouse.move(drag_point['x'],drag_point['y'])
    page.mouse.down()
    page.mouse.move(drag_point['x']-20,drag_point['y'],steps=3)
    page.mouse.up()
    assert page.locator('#world-map').get_attribute('viewBox') != before
    check_country(page,'IL')
    page.click('#world-zoom-reset')
    assert page.locator('#world-map').get_attribute('viewBox') == '0 0 1000 500'
    page.click('#world-selection-reset')
    assert page.locator('#country-empty').is_visible()
    assert not page.locator('.world-symbol.is-selected').count()
    assert not page.locator('#world-connections path').count()
    touch_symbol = page.locator('.world-symbol').first
    touch_symbol.tap()
    if 'world-cluster' in touch_symbol.get_attribute('class'):
        page.locator('#world-inspector-body button').first.tap()
    assert page.locator('#country-details').is_visible() or page.locator('[data-probe-field="region"]').count()
    page.click('#world-selection-reset')
    page.emulate_media(reduced_motion='reduce')
    assert page.locator('.world-country').first.evaluate('el=>getComputedStyle(el).transitionProperty') == 'none'
    assert not errors, errors
    context.close()
    return {'width': width, 'theme': theme, 'countries_pointer': len(COUNTRIES),
        'countries_keyboard': len(COUNTRIES), 'probes_pointer_and_keyboard': len(WORLD['probes']),
        'target_min_css_px': 28, 'tooltips_hover_and_focus': True, 'errors': errors}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--width', type=int, default=1600)
    parser.add_argument('--theme', choices=['light','dark'], default='light')
    parser.add_argument('--matrix', action='store_true')
    parser.add_argument('--widths', type=int, nargs='+', help='Subset of widths to exercise')
    parser.add_argument('--both-themes', action='store_true')
    parser.add_argument('--url', default=PAGE)
    parser.add_argument('--output', type=Path, default=REPO / 'scratch' / 'map-repair')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    widths = WIDTHS if args.matrix else args.widths or [args.width]
    themes = ('light','dark') if args.matrix or args.both_themes else [args.theme]
    cases = [(w,t) for w in widths for t in themes]
    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width, theme in cases:
            results.append(run_case(browser,width,theme,args.url,args.output))
            (args.output/'results.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
            print(f'{width}px {theme}: {len(COUNTRIES)} pointer + keyboard countries, '
                f'{len(WORLD["probes"])} pointer + keyboard probes; connections, targets, controls PASS',flush=True)
        browser.close()
    (args.output/'results.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
