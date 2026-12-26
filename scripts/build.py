#!/usr/bin/env python3
"""Build data/days.json for the This Day In Horror TRMNL plugin.

1. Loads hand-curated entries from data/curated.json (these always win).
2. Queries Wikidata for notable horror films with exact release dates and
   fills every remaining day of the year with the most notable film that
   premiered on that day (notability = Wikipedia sitelink count).
3. Fetches each entry's lead image (poster/portrait) from Wikipedia and
   bakes the URL into the JSON.

Run:  python3 scripts/build.py
"""
import json
import argparse
import time
import urllib.request
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEADERS = {"User-Agent": "ThisDayInHorror/1.0 (personal TRMNL e-ink plugin)"}
MIN_SITELINKS = 1  # floor for auto-filled films (top pick per day is by sitelinks anyway)

from dataset import all_days, classify, publish, serialize

# Films Wikidata tags as "horror" that don't belong on a horror calendar
BLOCKLIST = {
    "Apocalypse Now", "Gravity (2013 film)", "Memento (film)",
    "Mulholland Drive (film)", "Blood Simple", "Blue Velvet (film)",
    "The Name of the Rose (film)", "The Girl on the Train (2016 film)",
    "Scoob!", "Cape Fear (1962 film)", "The Bone Collector",
    "One Hour Photo", "The Ghost and the Darkness", "The Naked Jungle",
    "Kalifornia", "The Deep (1977 film)", "Backrooms (film)",
    "Hotel Transylvania: Transformania", "The Snowman (2017 film)",
    "The Lovely Bones (film)",
}

SPARQL = """
SELECT ?film ?date ?sitelinks ?title WHERE {
  ?film wdt:P136 wd:Q200092 .
  ?film p:P577/psv:P577 ?dateNode .
  ?dateNode wikibase:timePrecision 11 ;
            wikibase:timeValue ?date .
  ?film wikibase:sitelinks ?sitelinks .
  FILTER(?sitelinks >= %d)
  ?article schema:about ?film ;
           schema:isPartOf <https://en.wikipedia.org/> ;
           schema:name ?title .
}
""" % MIN_SITELINKS


def http_json(url):
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=180) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 4:
                wait = 20 * (attempt + 1)
                print(f"  rate limited, retrying in {wait}s...")
                time.sleep(wait)
            else:
                raise


def fetch_films():
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode(
        {"query": SPARQL, "format": "json"}
    )
    rows = http_json(url)["results"]["bindings"]
    films = {}  # qid -> {date, sitelinks, title}
    for r in rows:
        qid = r["film"]["value"].rsplit("/", 1)[-1]
        date = r["date"]["value"][:10]  # YYYY-MM-DD
        year = int(date[:4])
        if year < 1895 or date > time.strftime("%Y-%m-%d"):
            continue
        cur = films.get(qid)
        # keep the earliest full-precision date per film (= premiere)
        if cur is None or date < cur["date"]:
            films[qid] = {
                "date": date,
                "sitelinks": int(r["sitelinks"]["value"]),
                "title": r["title"]["value"],
            }
        elif date == cur["date"]:
            cur["sitelinks"] = max(cur["sitelinks"], int(r["sitelinks"]["value"]))
    return films


def clean_title(wiki_title):
    # "Halloween (1978 film)" -> "Halloween"
    if wiki_title.endswith(")") and "(" in wiki_title:
        base = wiki_title[: wiki_title.rfind("(")].strip()
        if base:
            return base
    return wiki_title


def fetch_images(titles):
    """Wikipedia lead images (posters/portraits) for a list of article titles."""
    images = {}
    titles = list(dict.fromkeys(titles))
    for i in range(0, len(titles), 50):
        batch = titles[i : i + 50]
        url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {
                "action": "query",
                "titles": "|".join(batch),
                "prop": "pageimages",
                "piprop": "thumbnail",
                "pithumbsize": 480,
                "pilimit": "max",
                "pilicense": "any",
                "redirects": 1,
                "format": "json",
            }
        )
        data = http_json(url)
        # map redirected/normalized names back to what we asked for
        back = {}
        for n in data["query"].get("normalized", []) + data["query"].get("redirects", []):
            back[n["to"]] = back.get(n["from"], n["from"])
        for page in data["query"]["pages"].values():
            name = page.get("title", "")
            orig = back.get(name, name)
            thumb = page.get("thumbnail", {}).get("source")
            if thumb:
                record = (thumb, page["thumbnail"]["width"], page["thumbnail"]["height"])
                images[orig] = record
                images[name] = record
        time.sleep(0.5)
    return images


def build_calendar(curated, existing, refresh_candidates=False, offline=False):
    """Keep existing selections and images unless an explicit change requires a fetch."""
    curated_wikis = {entry['wiki'] for entry in curated.values()}
    curated_titles = {entry['title'].casefold() for entry in curated.values()}
    days = {}
    pending = []
    valid_dates = set(all_days())
    if set(curated) - valid_dates:
        raise ValueError('Curated data contains invalid calendar dates')
    for key in all_days():
        old = existing.get(key)
        if key in curated:
            entry = dict(curated[key], source='curated')
            if old and old.get('wiki') == entry['wiki']:
                cached = dict(old)
                if 'image' in entry and entry['image'] != old.get('image'):
                    for field in ('image', 'orientation', 'aspect', 'image_source', 'image_credit',
                                  'image_license', 'image_license_url', 'image_caption', 'artwork_kind'):
                        cached.pop(field, None)
                entry = {**cached, **entry}
            days[key] = entry
        elif (not refresh_candidates and old and old.get('source') == 'wikidata'
              and old['wiki'] not in BLOCKLIST and old['wiki'] not in curated_wikis
              and old['title'].casefold() not in curated_titles):
            days[key] = dict(old)
        else:
            pending.append(key)

    if pending:
        if offline:
            raise ValueError(f'Offline mode cannot select films for {pending}')
        by_day = {}
        for film in fetch_films().values():
            if (film['title'] in BLOCKLIST or film['title'] in curated_wikis
                    or clean_title(film['title']).casefold() in curated_titles):
                continue
            by_day.setdefault(film['date'][5:], []).append(film)
        for key in pending:
            candidates = sorted(by_day.get(key, []), key=lambda f: (-f['sitelinks'], f['title'], f['date']))
            if not candidates:
                raise ValueError(f'No suitable film found for {key}; add a curated entry')
            top = candidates[0]
            title = clean_title(top['title'])
            year = int(top['date'][:4])
            entry = dict(year=year, category='release', title=title,
                         fact=f'Wikidata lists a release of {title} on this date in {year}; verify the territory and event type.',
                         wiki=top['title'], source='wikidata')
            old = existing.get(key)
            if old and old.get('wiki') == top['title']:
                entry = {**old, **entry}
            days[key] = entry

    needs_art = [key for key, entry in days.items() if not entry.get('image') or not entry.get('orientation')]
    if needs_art:
        if offline:
            raise ValueError(f'Offline mode cannot fetch artwork for {needs_art}')
        images = fetch_images([days[key]['wiki'] for key in needs_art])
        for key in needs_art:
            entry = days[key]
            if entry['wiki'] not in images:
                raise ValueError(f'{key}: no lead image available; review the entry before publishing')
            image, width, height = images[entry['wiki']]
            entry.update(image=image, orientation=classify(width, height), aspect=round(width / height, 3))
    return dict(sorted(days.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--offline', action='store_true', help='Use existing selections and assets; fail if network data is needed')
    parser.add_argument('--refresh-candidates', action='store_true', help='Re-evaluate every automatically generated date')
    parser.add_argument('--check', action='store_true', help='Validate the existing data and verify production copies without writing')
    args = parser.parse_args()
    curated = json.loads((ROOT / 'data' / 'curated.json').read_text())
    full_path = ROOT / 'data' / 'days.full.json'
    full = json.loads(full_path.read_text()) if full_path.exists() else {'days': {}}
    if args.check:
        outputs = serialize(full)
        for name in ('days.json', 'static_data.json'):
            if json.loads(outputs[name]) != json.loads((ROOT / 'data' / name).read_text()):
                raise SystemExit(f'{name} is out of sync with days.full.json')
        for date, entry in curated.items():
            if any(full['days'].get(date, {}).get(field) != value for field, value in entry.items()):
                raise SystemExit(f'Curated date {date} is out of sync')
        print(f"Validated {len(full['days'])} days; static payload {len(outputs['static_data.json']):,} bytes")
        return
    days = build_calendar(curated, full['days'], args.refresh_candidates, args.offline)
    generated = full.get('generated') if days == full['days'] else time.strftime('%Y-%m-%d')
    publish({'generated': generated, 'days': days})


if __name__ == '__main__':
    main()
