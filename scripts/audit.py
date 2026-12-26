#!/usr/bin/env python3
"""Report editorial review candidates and optionally test public Wikimedia image URLs."""
import argparse
import collections
import json
import time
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-images', action='store_true')
    parser.add_argument('--date', action='append', help='Limit image checks to specified MM-DD dates')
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
