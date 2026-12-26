import copy
import html
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build
import dataset
import preview


class CalendarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full = json.loads((ROOT / 'data/days.full.json').read_text())
        cls.curated = json.loads((ROOT / 'data/curated.json').read_text())
        cls.static = json.loads((ROOT / 'data/static_data.json').read_text())

    def test_checked_in_data_is_reproducible(self):
        outputs = dataset.serialize(copy.deepcopy(self.full))
        for filename, content in outputs.items():
            self.assertEqual(content, (ROOT / 'data' / filename).read_bytes(), filename)
        self.assertEqual(len(self.static['days']), 366)
        self.assertIn('02-29', self.static['days'])
        self.assertLessEqual(len(outputs['static_data.json']), dataset.MAX_BYTES)
        self.assertTrue(all('fact' not in e for e in self.static['days'].values()))

    def test_offline_build_preserves_calendar(self):
        with patch.object(build, 'fetch_images', side_effect=AssertionError('network')), patch.object(build, 'fetch_films', side_effect=AssertionError('network')):
            days = build.build_calendar(self.curated, self.full['days'], offline=True)
        self.assertEqual(days, self.full['days'])

    def test_oversized_or_incomplete_payload_rejected(self):
        full = copy.deepcopy(self.full)
        full['days'].pop('02-29')
        with self.assertRaisesRegex(ValueError, 'Invalid calendar'):
            dataset.serialize(full)
        full = copy.deepcopy(self.full)
        full['days']['01-01']['title'] = 'a' * dataset.MAX_BYTES
        with self.assertRaisesRegex(ValueError, 'limit'):
            dataset.serialize(full)

    def test_title_flags_and_escaping(self):
        days = {'01-01': {'title': 'Frankenweenie'}, '01-02': {'title': 'It', 'lw': 15}}
        dataset.flag_long_titles(days)
        self.assertEqual(days['01-01']['lw'], 13)
        self.assertNotIn('lw', days['01-02'])
        self.assertEqual(preview.apply_filter('<"&', 'escape', '', {}), '&lt;&quot;&amp;')

    def test_all_1464_layouts(self):
        days = self.static['days']
        for date, entry in days.items():
            for layout in preview.SIZES:
                with self.subTest(date=date, layout=layout):
                    rendered = preview.render_layout(layout, date, days)
                    self.assertIn(entry['title'], html.unescape(rendered))
                    self.assertIn(entry['image'], rendered)
                    self.assertNotIn('{%', rendered)
                    self.assertNotIn('{{', rendered)

    def test_missing_image_fallback(self):
        days = {'10-26': {'title': 'Donnie Darko', 'year': 2001, 'category': 'release', 'image': '', 'orientation': 'portrait'}}
        for layout in preview.SIZES:
            rendered = preview.render_layout(layout, '10-26', days)
            self.assertIn('Donnie Darko', rendered)
            self.assertNotIn('src=""', rendered)

    def test_local_date_rollover(self):
        import calendar
        import time
        timestamp = calendar.timegm(time.strptime('2024-01-01 00:15', '%Y-%m-%d %H:%M'))
        template = (ROOT / 'src/full.liquid').read_text().replace('"now" | date: "%s"', '__now__ | date: "%s"', 1)
        for offset, key in [(-8 * 3600, '12-31'), (9 * 3600, '01-01')]:
            context = {'__now__': timestamp, 'trmnl': {'user': {'utc_offset': offset}}, 'days': self.static['days']}
            rendered = preview.render(template, context)
            self.assertIn(html.escape(context['days'][key]['title']), rendered)


if __name__ == '__main__':
    unittest.main()
