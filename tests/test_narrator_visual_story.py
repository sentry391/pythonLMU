"""Exercise the actual banner text formatter with Node when available."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest


BANNER = Path(__file__).resolve().parents[1] / 'src' / 'narrador_lmu' / 'banner.html'


@unittest.skipUnless(shutil.which('node'), 'Node is not available')
class VisualStoryTests(unittest.TestCase):
    def test_exact_timed_prefixes_and_safe_fallbacks(self):
        html = BANNER.read_text(encoding='utf-8')
        function = html[html.index('function visualStory(d)'):html.index('function fitStory()')]
        base = dict(status='live', name='Piloto', category='GT3', metric='1:48,123')
        personal = dict(base, title='MEJOR VUELTA PERSONAL',
                        story='Piloto marca 1:48,123 en GT3. Mejora en 15 ms. Encadena 2 vueltas de mejora personal, con una ganancia total de 0,38 s. Está a 0,27 s del mejor tiempo de su categoría.')
        first = dict(base, title='PRIMER TIEMPO REGISTRADO',
                     story='Piloto registra su primer tiempo en GT3: 1:48,123. Está a 2,10 s del mejor tiempo de su categoría.')
        record = dict(base, title='MEJOR VUELTA DE CATEGORÍA',
                      story='Piloto marca el mejor tiempo de GT3: 1:48,123. Supera el segundo mejor tiempo de la categoría por 0,27 s.')
        no_margin = dict(record, story='Piloto marca el mejor tiempo de GT3: 1:48,123.')
        cases = [
            (personal, 'Mejora en 15 ms. 2 mejoras consecutivas · 0,38 s de ganancia total. A 0,27 s del mejor tiempo de su categoría.'),
            (first, 'A 2,10 s del mejor tiempo de su categoría.'),
            (record, 'Ventaja sobre el segundo: 0,27 s.'),
            (no_margin, ''),
            (dict(record, metric='1:48,124'), record['story']),
            (dict(personal, category=''), personal['story']),
            (dict(first, status='replay'), first['story']),
            (dict(first, title='INCIDENTE REGISTRADO'), first['story']),
            (dict(first, status='demo'), 'A 2,10 s del mejor tiempo de su categoría.'),
            (dict(no_margin, story=no_margin['story']+'Texto sin separador'), no_margin['story']+'Texto sin separador'),
        ]
        payload = json.dumps([d for d, _ in cases], ensure_ascii=True)
        result = subprocess.run(
            ['node', '-e', function + '\nconsole.log(JSON.stringify(' + payload + '.map(visualStory)));'],
            capture_output=True, check=True, encoding='utf-8', timeout=10,
        )
        self.assertEqual(json.loads(result.stdout), [expected for _, expected in cases])



class RankLayoutTests(unittest.TestCase):
    def test_primary_and_secondary_category_share_position_column(self):
        from html.parser import HTMLParser

        class Layout(HTMLParser):
            def __init__(self):
                super().__init__()
                self.stack = []
                self.elements = {}
                self.ids = []

            def handle_starttag(self, tag, attrs):
                if tag in ('area', 'base', 'br', 'col', 'embed', 'hr', 'img',
                           'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'):
                    return
                attrs = dict(attrs)
                entry = (tag, attrs.get('id'), attrs.get('class', '').split())
                if entry[1]:
                    self.ids.append(entry[1])
                    self.elements[entry[1]] = (entry, tuple(self.stack))
                self.stack.append(entry)

            def handle_endtag(self, tag):
                for i in range(len(self.stack)-1, -1, -1):
                    if self.stack[i][0] == tag:
                        del self.stack[i:]
                        break

        parser = Layout()
        parser.feed(BANNER.read_text(encoding='utf-8'))
        for rank, category, name, row in (
            ('rank', 'category', 'name', 'subject'),
            ('secondaryRank', 'secondaryMeta', 'secondaryName', 'secondaryIdentity'),
        ):
            rank_parents = parser.elements[rank][1]
            category_parents = parser.elements[category][1]
            name_parents = parser.elements[name][1]
            self.assertEqual(rank_parents, category_parents)
            self.assertIn('rankBlock', rank_parents[-1][2])
            self.assertIn(row, rank_parents[-2][2])
            self.assertNotIn('rankBlock', name_parents[-1][2])
            self.assertLess(parser.ids.index(rank), parser.ids.index(category))
            self.assertLess(parser.ids.index(category), parser.ids.index(name))
            for element_id in (rank, category, name):
                self.assertEqual(parser.ids.count(element_id), 1)
