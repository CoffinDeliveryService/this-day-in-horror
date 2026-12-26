#!/usr/bin/env python3
"""Run browser layout checks using pinned TRMNL CSS and deterministic test artwork.

Install: python -m pip install playwright && python -m playwright install chromium
This tests layout geometry, not production Liquid, actual poster availability or
physical-device dithering/scale. Reports and sample screenshots are git-ignored.
"""
import argparse
import base64
import json
import struct
import zlib

import preview
from dataset import ROOT


def fixture_png(orientation):
    """Small grayscale PNG with the same general aspect ratio as the entry."""
    w, h = {'portrait': (80, 120), 'landscape': (120, 70), 'square': (100, 100)}[orientation]
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    pixels = b''.join(b'\x00' + bytes((x * 255 // w + y * 255 // h) // 2 for x in range(w)) for y in range(h))
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 0, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b'')
    return 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')


def cases(days):
    """Select meaningful edge cases dynamically so future editorial edits are covered."""
    selected = {'02-29', '08-14', '10-26', '12-26'}
    selected.update(sorted(days, key=lambda date: (-len(days[date]['title']), date))[:4])
    for field in ('category', 'orientation'):
        for value in sorted({entry[field] for entry in days.values()}):
            matching = [date for date, entry in days.items() if entry[field] == value]
            selected.add(max(matching, key=lambda date: (len(days[date]['title']), date)))
    for date in sorted(selected):
        entry = dict(days[date])
        entry['image'] = fixture_png(entry['orientation'])
        yield date, date, {date: entry}
    entry = dict(days['10-26'], image='')
    yield 'missing-art', '10-26', {'10-26': entry}
    yield 'missing-date', '10-26', {}


MEASURE = r'''() => Array.from(document.querySelectorAll('figure')).map(figure => {
    const screen = figure.querySelector('.screen');
    const layout = figure.querySelector('.layout');
    const title = layout.querySelector('.value');
    const footer = figure.querySelector('.title_bar');
    const img = layout.querySelector('img');
    const r = screen.getBoundingClientRect();
    const f = footer.getBoundingClientRect();
    const range = document.createRange();
    range.selectNodeContents(title);
    const lines = Array.from(range.getClientRects());
    const tolerance = 3;
    const problems = [];
    if (!lines.length || lines.some(l => l.left < r.left-tolerance || l.right > r.right+tolerance || l.top < r.top-tolerance || l.bottom > f.top+tolerance)) problems.push('title outside screen/content area');
    if (title.scrollWidth > title.clientWidth + tolerance || title.scrollHeight > title.clientHeight + tolerance) problems.push('title overflow');
    if (f.bottom > r.bottom + tolerance || f.top < r.top) problems.push('footer outside screen');
    if (img && (!img.complete || !img.naturalWidth)) problems.push('fixture image not loaded');
    const style = getComputedStyle(title);
    const metrics = {width:title.clientWidth,height:title.clientHeight,scrollWidth:title.scrollWidth,scrollHeight:title.scrollHeight,fontSize:style.fontSize,lineHeight:style.lineHeight,overflowX:style.overflowX,overflowY:style.overflowY};
    return {device:figure.dataset.device,layout:figure.dataset.layout,title:title.textContent.trim(),problems,metrics};
})'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--framework-version', default='3.2.0')
    parser.add_argument('--offline', action='store_true')
    parser.add_argument('--strict', action='store_true', help='Fail on reported overflow, after baseline is reviewed')
    args = parser.parse_args()
    from playwright.sync_api import sync_playwright
    days = json.loads((ROOT / 'data/days.json').read_text())['days']
    out = ROOT / 'preview'
    css, js = preview.prepare_framework(out, args.framework_version, args.offline)
    if css.startswith('https://') or js.startswith('https://'):
        raise SystemExit('Could not cache the selected framework release')
    css_path = out / css
    source_css = css_path.with_name('plugins.css')
    missing_fonts = [name for name in preview.font_names(source_css.read_text()) if not (css_path.parent / 'fonts' / name).is_file()]
    if missing_fonts:
        raise SystemExit(f'Font cache incomplete: {missing_fonts}')
    report_dir = out / 'qa'
    report_dir.mkdir(exist_ok=True)
    records = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1600, 'height': 1200})
        for name, date, case_days in cases(days):
            source = out / 'qa-case.html'
            source.write_text(preview.gallery_html(date, case_days, list(preview.SIZES), list(preview.DEVICES), css, js))
            page.goto(source.as_uri(), wait_until='load')
            page.evaluate('document.fonts.ready')
            page.wait_for_function('Array.from(document.images).every(image => image.complete)')
            # Wait two paint frames for framework layout observers.
            page.evaluate('new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
            for record in page.evaluate(MEASURE):
                record['case'] = name
                records.append(record)
                if record['problems']:
                    device, layout = record['device'], record['layout']
                    page.locator(f'figure[data-device="{device}"][data-layout="{layout}"]').screenshot(path=str(report_dir / f'{name}-{device}-{layout}.png'))
            if name in {'10-26', 'missing-art', 'missing-date'}:
                page.locator('figure[data-device="kindle_md_xl"][data-layout="full"]').screenshot(path=str(report_dir / f'{name}-kindle.png'))
        browser.close()
    failures = [record for record in records if record['problems']]
    report = {'framework': args.framework_version, 'fixture_artwork': True, 'checks': len(records), 'flagged': len(failures), 'results': records}
    (report_dir / 'layout-report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(f"{len(records)} device/layout checks; {len(failures)} flagged for review. Report: {report_dir}")
    if failures and args.strict:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
