import copy
import html
import json
import sys
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build
import dataset
import preview
import audit
import visual_qa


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

    def test_source_backed_editorial_changes(self):
        days = self.static['days']
        self.assertEqual(days['05-06']['year'], 2022)
        self.assertEqual(days['08-14']['title'], 'The Monster Squad')
        self.assertTrue(days['08-14']['image'].endswith('/Monstersquadposter.jpg'))
        self.assertEqual(self.full['days']['08-14']['artwork_kind'], 'theatrical poster')
        self.assertNotIn('date_source', days['08-14'])
        self.assertEqual(days['12-03']['category'], 'premiere')
        for layout in preview.SIZES:
            for date in ('01-03', '02-08', '06-06', '06-15', '07-15', '10-23'):
                markup = preview.render_layout(layout, date, days)
                self.assertIn('RELEASE &bull;', markup)
                self.assertNotIn(f"{days[date]['region']} RELEASE", markup)
            self.assertIn('PREMIERE', preview.render_layout(layout, '12-03', days))

    def test_regional_releases_and_distinct_films(self):
        days = self.static['days']
        for date in ('06-15', '07-15', '10-23'):
            self.assertEqual(days[date]['region'], 'DE')
        self.assertEqual(days['05-04']['category'], 'premiere')
        self.assertEqual(days['08-28']['category'], 'trivia')
        self.assertNotEqual(self.full['days']['05-04']['wiki'], self.full['days']['12-22']['wiki'])
        self.assertEqual(days['12-22']['title'], 'The Mummy')

    def test_editorial_export(self):
        rows = list(audit.review_rows(self.full['days']))
        self.assertEqual(len(rows), 366)
        monster = next(row for row in rows if row['day'] == '08-14')
        self.assertIn('non-free', monster['image_rights_review'])
        self.assertEqual(monster['artwork_kind'], 'theatrical poster')
        self.assertEqual(monster['date_review'], 'source recorded')
        self.assertTrue(monster['poster_review'].startswith('poster recorded'))
        for row in rows:
            self.assertTrue(row['image_source'].startswith('https://'))
        source, name = audit.file_page('https://upload.wikimedia.org/wikipedia/commons/thumb/1/15/MaryExecution.jpg/500px-MaryExecution.jpg')
        self.assertEqual(name, 'MaryExecution.jpg')
        self.assertEqual(source, 'https://commons.wikimedia.org/wiki/File:MaryExecution.jpg')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'review.csv'
            audit.export_review(self.full['days'], path)
            self.assertTrue(path.read_text().startswith('day,title,year,'))

    def test_preview_local_fonts_and_version(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / 'framework' / '3.2.0'
            cache.mkdir(parents=True)
            css = '@font-face{src:url("/fonts/Inter.ttf")}'
            (cache / 'plugins.css').write_text(css)
            (cache / 'plugins.js').write_text('')
            self.assertEqual(preview.font_names(css), ['Inter.ttf'])
            local, js = preview.prepare_framework(Path(directory), '3.2.0', True)
            self.assertEqual(local, 'framework/3.2.0/plugins.local.css')
            self.assertIn('url("fonts/Inter.ttf")', (Path(directory) / local).read_text())
            self.assertEqual((cache / 'plugins.css').read_text(), css)
            self.assertEqual(js, 'framework/3.2.0/plugins.js')

    def test_visual_qa_cases(self):
        cases = list(visual_qa.cases(self.static['days']))
        names = {name for name, _, _ in cases}
        self.assertTrue({'02-29', '08-14', '10-26', 'missing-art', 'missing-date'} <= names)
        for name, date, days in cases:
            if name not in ('missing-art', 'missing-date'):
                self.assertTrue(days[date]['image'].startswith('data:image/png;base64,'))
        markup = preview.gallery_html('10-26', self.static['days'], list(preview.SIZES), list(preview.DEVICES), 'plugins.css', 'plugins.js')
        self.assertEqual(markup.count('<figure '), 24)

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
