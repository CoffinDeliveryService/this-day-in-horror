#!/usr/bin/env python3
"""Report editorial review candidates and optionally test public Wikimedia image URLs."""
import argparse
import collections
import csv
import json
import time
import re
import urllib.parse
from pathlib import Path
import urllib.error
import urllib.request
from dataset import ROOT, validate_days


def image_status(url):
    request = urllib.request.Request(url, method='HEAD', headers={'User-Agent': 'ThisDayInHorror/1.0 (image availability check)'})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return 'ok' if response.headers.get_content_type().startswith('image/') else 'unexpected content type'
    except urllib.error.HTTPError as exc:
        return f'HTTP {exc.code}'
    except (urllib.error.URLError, TimeoutError):
        return 'network unavailable or timeout'



def file_page(image):
    """Derive the Wikimedia file record, not an assumed reuse license."""
    if not image:
        return '', ''
    parts = urllib.parse.urlsplit(image).path.split('/')
    if len(parts) < 5 or parts[1] != 'wikipedia':
        return '', ''
    filename = urllib.parse.unquote(parts[-2] if 'thumb' in parts else parts[-1])
    host = 'commons.wikimedia.org' if parts[2] == 'commons' else 'en.wikipedia.org'
    return f'https://{host}/wiki/File:{urllib.parse.quote(filename, safe="()_")}', filename


def poster_review(entry, filename):
    if entry['category'] not in ('release', 'premiere'):
        return 'not a film release'
    if entry.get('artwork_kind') == 'theatrical poster':
        return 'poster recorded; confirm edition and rights'
    if re.search(r'poster|one.?sheet|theatrical', filename, re.I):
        return 'poster filename candidate; verify visually'
    return 'priority: verify poster or replace'


def review_rows(days):
    counts = collections.Counter(e['wiki'] for e in days.values())
    for date, e in sorted(days.items()):
        image = e.get('image', '')
        file_source, filename = file_page(image)
        if not image:
            rights = 'missing artwork'
        elif '/wikipedia/en/' in image or 'non-free' in e.get('image_license', ''):
            rights = 'English Wikipedia/non-free: reuse review required'
        elif e.get('image_license') and e.get('image_source'):
            rights = 'license documented; verify attribution'
        else:
            rights = 'Commons file: check individual license'
        yield {
            'day': date, 'title': e['title'], 'year': e['year'],
            'category': e['category'], 'region': e.get('region', ''),
            'selection': e['source'], 'date_source': e.get('date_source', ''),
            'date_review': 'source recorded' if e.get('date_source') else 'verify date and context',
            'repeated_subject': counts[e['wiki']] > 1,
            'image_url': image.split('?')[0], 'image_rights_review': rights,
            'artwork_kind': e.get('artwork_kind', 'unreviewed'),
            'poster_review': poster_review(e, filename),
            'image_source': e.get('image_source', file_source), 'image_license': e.get('image_license', ''),
            'image_credit': e.get('image_credit', ''),
        }


def export_review(days, path):
    rows = list(review_rows(days))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-images', action='store_true')
    parser.add_argument('--date', action='append', help='Limit image checks to specified MM-DD dates')
    parser.add_argument('--export', type=Path, help='Write a 366-date editorial and artwork review CSV')
    args = parser.parse_args()
    days = json.loads((ROOT / 'data/days.full.json').read_text())['days']
    validate_days(days)
    print('Calendar sources:', dict(collections.Counter(e['source'] for e in days.values())))
    by_wiki = collections.defaultdict(list)
    for date, entry in days.items():
        by_wiki[entry['wiki']].append((date, entry['category'], entry['source']))
    print('Repeated subjects (some are intentional birthdays, deaths or releases):')
    for wiki, entries in sorted(by_wiki.items()):
        if len(entries) > 1:
            print(wiki, entries)
    print('Images on English Wikipedia requiring individual rights review:', sum('/wikipedia/en/' in e.get('image', '') for e in days.values()))
    print('Dates with a recorded independent source:', sum(bool(e.get('date_source')) for e in days.values()))
    print('Poster review:', dict(collections.Counter(row['poster_review'] for row in review_rows(days))))
    if args.export:
        export_review(days, args.export)
        print(f'Wrote editorial review: {args.export}')
    if args.check_images:
        statuses = {}
        for date in args.date or days:
            url = days[date].get('image', '').split('?')[0]
            if url and url not in statuses:
                statuses[url] = image_status(url)
                time.sleep(0.3)
            status = statuses.get(url, 'missing image')
            print(date, status)
        print('Image checks:', dict(collections.Counter(statuses.values())))


if __name__ == '__main__':
    main()
