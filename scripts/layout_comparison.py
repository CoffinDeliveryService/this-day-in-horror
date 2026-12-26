#!/usr/bin/env python3
"""Create a private visual QA comparison for the small-slot typography fix.

Uses existing calendar artwork only for a review screenshot, not for embedding
in the repository. Both views have identical data and device geometry.
"""
import argparse
import base64
import json
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
import preview
from dataset import ROOT

FIX = ' style="line-height:1.2; max-width:100%; overflow-wrap:anywhere; flex-shrink:0;"'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--date', default='02-08')
    p.add_argument('--framework-version', default='3.2.0')
    p.add_argument('--layout', choices=preview.SIZES, default='quadrant')
    p.add_argument('--single', action='store_true', help='Render only the current layout')
    args = p.parse_args()
    day = args.date
    days = json.loads((ROOT / 'data/days.json').read_text())['days']
    entry = dict(days[day])
    request = urllib.request.Request(entry['image'], headers={'User-Agent':'ThisDayInHorror/1.0 (private visual quality review)'})
    with urllib.request.urlopen(request, timeout=20) as response:
        mime = response.headers.get_content_type()
        if not mime.startswith('image/'):
            raise ValueError('Artwork response is not an image')
        raw = response.read(4_000_001)
        if len(raw) > 4_000_000:
            raise ValueError('Artwork exceeds review size limit')
    entry['image'] = f'data:{mime};base64,' + base64.b64encode(raw).decode('ascii')
    out = ROOT / 'preview'
    css, js = preview.prepare_framework(out, args.framework_version)
    html = preview.gallery_html(day, {day: entry}, [args.layout], ['kindle_md_xl'], css, js)
    if not args.single:
        if args.layout not in ('quadrant', 'half_vertical'):
            raise ValueError('Before/after comparison requires quadrant or half_vertical')
        start = html.index('<figure ')
        end = html.index('</figure>', start) + len('</figure>')
        current = html[start:end]
        if FIX not in current:
            raise ValueError('Expected title fix missing')
        caption = f'<figcaption>Kindle PW7 (md, text xlarge) &middot; {args.layout}</figcaption>'
        before = current.replace(FIX, '').replace(caption, f'<figcaption>BEFORE  |  Kindle PW7 · {args.layout}</figcaption>')
        after = current.replace(caption, f'<figcaption>AFTER  |  Kindle PW7 · {args.layout}</figcaption>')
        html = html[:start] + before + after + html[end:]
        html = html.replace('</style>', '.gallery { width:max-content; flex-wrap:nowrap; padding:32px; gap:32px; } .gallery figcaption { font-size:16px; font-weight:600; margin-bottom:16px; } </style>')
    source = out / 'layout-comparison.html'
    source.write_text(html)
    qa = out / 'qa'
    qa.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1920, 'height': 1200}, device_scale_factor=1)
        page.goto(source.as_uri(), wait_until='load')
        page.evaluate('document.fonts.ready')
        page.wait_for_function("Array.from(document.querySelectorAll('.layout img')).every(i => i.complete && i.naturalWidth > 0)")
        page.evaluate('new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        if args.single:
            page.locator('figure .screen').screenshot(path=str(qa / f'layout-example-{day}-{args.layout}.png'))
        else:
            page.locator('.gallery').screenshot(path=str(qa / 'layout-comparison.png'))
        metrics = page.locator('figure .layout .value').evaluate_all('(els) => els.map(e => ({title:e.textContent, clientHeight:e.clientHeight, scrollHeight:e.scrollHeight, clientWidth:e.clientWidth, scrollWidth:e.scrollWidth, lineHeight:getComputedStyle(e).lineHeight}))')
        print('Before/after title metrics:', json.dumps(metrics))
        browser.close()

if __name__ == '__main__':
    main()
