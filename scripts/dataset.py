"""Shared, deterministic serialization and validation for all calendar outputs."""
import calendar
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 100_000
CATEGORIES = {'release', 'premiere', 'birth', 'death', 'publication', 'trivia'}
ORIENTATIONS = {'portrait', 'landscape', 'square'}
WORD_MIN, LEN_MIN = 11, 30


def all_days():
    for month in range(1, 13):
        for day in range(1, calendar.monthrange(2024, month)[1] + 1):
            yield f'{month:02d}-{day:02d}'


def longest_word(title):
    return max((len(t.rstrip(':')) for t in re.split(r'[\s\-\u2013\u2014/]+', title)), default=0)


def flag_long_titles(days):
    for entry in days.values():
        entry.pop('lw', None)
        width = longest_word(entry['title'])
        if width >= WORD_MIN or len(entry['title']) >= LEN_MIN:
            entry['lw'] = width


def classify(width, height):
    ratio = width / height
    if ratio <= 0.85:
        return 'portrait'
    if ratio >= 1.18:
        return 'landscape'
    return 'square'


def validate_days(days):
    missing = sorted(set(all_days()) - days.keys())
    extra = sorted(days.keys() - set(all_days()))
    if missing or extra:
        raise ValueError(f'Invalid calendar: missing {missing}, extra {extra}')
    for day, entry in days.items():
        if not isinstance(entry.get('title'), str) or not entry['title'].strip():
            raise ValueError(f'{day}: missing title')
        if type(entry.get('year')) is not int or entry['year'] <= 0:
            raise ValueError(f'{day}: invalid year')
        if entry.get('category') not in CATEGORIES:
            raise ValueError(f'{day}: invalid category')
        if entry.get('orientation') not in ORIENTATIONS:
            raise ValueError(f'{day}: invalid orientation')
        if 'region' in entry and (entry['category'] != 'release' or not re.fullmatch(r'[A-Z]{2}', entry['region'])):
            raise ValueError(f'{day}: invalid release region')
        image = entry.get('image', '')
        if image:
            url = urlsplit(image)
            if url.scheme != 'https' or url.hostname != 'upload.wikimedia.org' or url.username or url.password:
                raise ValueError(f'{day}: expected a public Wikimedia HTTPS image URL')


def serialize(full):
    """Build all outputs together; validate before touching existing files."""
    days = full['days']
    validate_days(days)
    flag_long_titles(days)
    lean = {}
    for key, entry in sorted(days.items()):
        lean[key] = {field: entry[field] for field in ('year', 'category', 'title')}
        lean[key]['image'] = entry.get('image', '').split('?')[0]
        lean[key]['orientation'] = entry['orientation']
        if 'region' in entry:
            lean[key]['region'] = entry['region']
        if entry.get('image_credit') and entry.get('image_license'):
            lean[key]['credit'] = f"{entry['image_credit']} / {entry['image_license']}"
        if 'lw' in entry:
            lean[key]['lw'] = entry['lw']
    compact = lambda data: json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    static = compact({'days': lean})
    if len(static) > MAX_BYTES:
        raise ValueError(f'Static payload is {len(static)} bytes; limit is {MAX_BYTES}')
    return {
        'days.full.json': json.dumps(full, ensure_ascii=False, indent=2).encode('utf-8'),
        'days.json': compact({'generated': full.get('generated'), 'days': lean}),
        'static_data.json': static,
    }


def publish(full, directory=ROOT / 'data'):
    outputs = serialize(full)
    staged = []
    try:
        for filename, content in outputs.items():
            path = directory / filename
            if path.exists() and path.read_bytes() == content:
                continue
            with NamedTemporaryFile(dir=directory, delete=False) as temp:
                staged.append((Path(temp.name), path))
                temp.write(content)
        for temp, path in staged:
            temp.replace(path)
    finally:
        for temp, _ in staged:
            temp.unlink(missing_ok=True)
    print(f"Validated {len(full['days'])} days; static payload {len(outputs['static_data.json']):,} bytes")
