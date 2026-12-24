import base64
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from build import KINDS
import wish_parser
from wish_parser import clean_link, guess_kind, parse_page, parse_price

try:
    from PIL import Image
    import add_wish
except ImportError:  # Publishing runs without Pillow; adding a wish has it.
    add_wish = None


def ld(value):
    return f'<script type="application/ld+json">{json.dumps(value)}</script>'


class ParserTests(unittest.TestCase):
    def test_prices_as_people_and_shops_write_them(self):
        for text, expected in {
            '1.299,00 €': (1299, 'EUR'), '$1,299.00': (1299, 'USD'), '2 499 грн': (2499, 'UAH'), '59,99': (59.99, 'EUR'),
            'EUR 22.70': (22.7, 'EUR'), '1.299': (1299, 'EUR'), '£69.99': (69.99, 'GBP'), "CHF 1’250.50": (1250.5, 'CHF'),
            '59.99 EUR': (59.99, 'EUR'), 'free': (None, None), '0.00': (None, None), '': (None, None), None: (None, None)}.items():
            with self.subTest(text=text): self.assertEqual(parse_price(text), expected)

    def test_structured_data_wins_over_social_tags(self):
        page = parse_page('<title>Mug | Shop</title><meta property="og:title" content="Buy now!"><meta property="og:image" content="/social.jpg">'
                          + ld({'@graph': [{'@type': 'Organization', 'name': 'Shop'}, {'@type': 'Product', 'name': 'Mug &amp; saucer',
                                'image': ['/mug.jpg'], 'offers': [{'priceSpecification': [{'price': '12,50', 'priceCurrency': 'EUR'}]}]}]}), 'https://www.shop.de/mug')
        self.assertEqual((page['title'], page['price'], page['currency'], page['shop']), ('Mug & saucer', 12.5, 'EUR', 'Shop'))
        self.assertEqual(page['pictures'], ['https://www.shop.de/mug.jpg', 'https://www.shop.de/social.jpg'])

    def test_a_variant_link_means_the_variant_price(self):
        group = ld({'@type': 'ProductGroup', 'name': 'Lamp', 'hasVariant': [
            {'offers': {'url': '/lamp?variant=1', 'price': 10, 'priceCurrency': 'EUR'}}, {'offers': {'url': '/lamp?variant=2', 'price': 20, 'priceCurrency': 'EUR'}}]})
        self.assertEqual(parse_page(group, 'https://shop.de/lamp')['price'], 10)
        self.assertFalse(parse_page(group, 'https://shop.de/lamp')['sold_out'])
        self.assertTrue(parse_page(group.replace('"price": ', '"availability": "http://schema.org/OutOfStock", "price": '), 'https://shop.de/lamp')['sold_out'])
        self.assertEqual(parse_page(group, 'https://shop.de/lamp?variant=2')['price'], 20)

    def test_pages_without_structured_data(self):
        page = parse_page('<meta property="og:title" content="🎤 Shure SM58 – Musikhaus Thomann"><meta property="og:site_name" content="Musikhaus Thomann">'
                          '<meta itemprop="price" content="115"><meta itemprop="priceCurrency" content="EUR">', 'https://www.thomann.de/x')
        self.assertEqual((page['title'], page['price'], page['shop']), ('Shure SM58', 115, 'Musikhaus Thomann'))
        empty = parse_page('<script type="application/ld+json">{broken</script><h1> Only a  heading</h1>', 'https://a.example/')
        self.assertEqual((empty['title'], empty['price'], empty['pictures']), ('Only a heading', None, []))

    def test_links_lose_trackers_only(self):
        for dirty, clean in {
            'https://www.ebay.com/itm/some-name/188168264860?mkcid=1&campid=2': 'https://www.ebay.com/itm/188168264860',
            'https://www.amazon.de/Some-Thing/dp/B0ABC12345/ref=sr_1_1?tag=x&qid=1': 'https://www.amazon.de/dp/B0ABC12345',
            'https://shop.de/p?variant=12&utm_source=a&fbclid=b#reviews': 'https://shop.de/p?variant=12'}.items():
            self.assertEqual(clean_link(dirty), clean)

    def test_kinds(self):
        for url, title, kind in [('https://www.discogs.com/release/1', 'Transa', 'vinyl'), ('https://www.nintendo.com/x', 'Stray', 'games'),
                                 ('https://a.de/', 'Kaffeeverkostung', 'experiences'), ('https://notdiscogs.com/', 'Lamp', 'things')]:
            self.assertEqual(guess_kind(url, title), kind)

    def test_every_kind_has_a_filter(self):
        style = (ROOT / 'style.css').read_text()
        for key in KINDS:
            self.assertIn(f':has([value="{key}"]:checked) .wishes > :not([data-kind="{key}"])', style)
        self.assertLessEqual({wish['kind'] for wish in json.loads((ROOT / 'data/wishlist.json').read_text())}, set(KINDS))


# Not the real list: these tests also run on GitHub after every change to it.
WISHES = [
    {'id': 'stray', 'title': 'Stray', 'kind': 'games', 'price': 27.99, 'currency': 'EUR', 'shop': 'Nintendo', 'link': 'https://nintendo.example/stray', 'image': '/static/sources/wishlist/stray.webp'},
    {'id': 'car', 'title': 'Citroen DS', 'kind': 'things', 'note': 'This one', 'price': 22.7, 'currency': 'EUR', 'shop': 'eBay', 'link': 'https://www.ebay.de/itm/155202800972', 'image': '/static/sources/wishlist/car.webp', 'mat': ['white', 0.05]},
]


@unittest.skipUnless(add_wish, 'needs Pillow')
class AddTests(unittest.TestCase):
    """The real thing on a small list, with the shop played by a dictionary."""
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.root)
        (self.root / 'data').mkdir(); (self.root / 'static/optimized').mkdir(parents=True)
        (self.root / 'data/wishlist.json').write_text(json.dumps(WISHES))
        (self.root / 'static/optimized/manifest.json').write_text('{"wish-stray-320": "/static/optimized/stray.webp", "wish-stray-2-320": "/other.webp"}')
        Image.new('RGB', (900, 600), 'white').save(self.root / 'shot.png')
        self.shop = {'title': 'Lamp', 'price': 40.0, 'currency': 'EUR', 'pictures': [str(self.root / 'shot.png')], 'shop': 'Shop', 'kind': 'things'}
        for target, value in {'ROOT': self.root, 'DATA': self.root / 'data/wishlist.json', 'MANIFEST': self.root / 'static/optimized/manifest.json',
                              'build_site': mock.Mock(), 'subprocess': mock.Mock(), 'read_shop': lambda url: dict(self.shop)}.items():
            patch = mock.patch.object(add_wish, target, value); patch.start(); self.addCleanup(patch.stop)

    def form(self, **answers):
        return add_wish.read_request(json.dumps(answers))

    def wishes(self):
        return json.loads((self.root / 'data/wishlist.json').read_text())

    def test_a_link_is_enough_and_goes_first(self):
        count = len(self.wishes())
        add_wish.add(self.form(link='https://shop.de/lamp?utm_source=x', kind='guess'))
        wish = self.wishes()[0]
        self.assertEqual((len(self.wishes()), wish['id'], wish['link'], wish['price'], wish['mat']), (count + 1, 'lamp', 'https://shop.de/lamp', 40, ['white', .05]))
        self.assertTrue((self.root / wish['image'].lstrip('/')).is_file())

    def test_what_a_person_typed_wins_and_the_same_link_updates(self):
        add_wish.add(self.form(link='https://shop.de/lamp', kind='experiences', title='Лампа', price='35,50 €'))
        self.assertEqual({key: self.wishes()[0][key] for key in ('id', 'title', 'price', 'kind')}, {'id': 'wish', 'title': 'Лампа', 'price': 35.5, 'kind': 'experiences'})
        count = len(self.wishes())
        _, done, _ = add_wish.add(self.form(link='https://shop.de/lamp#x', price='€30', note='Bigger one'))
        self.assertEqual(done, 'Updated'); self.assertEqual(len(self.wishes()), count)
        self.assertEqual({key: self.wishes()[0][key] for key in ('title', 'price', 'note', 'kind')}, {'title': 'Лампа', 'price': 30, 'note': 'Bigger one', 'kind': 'experiences'})

    def test_a_blocked_shop_asks_and_changes_nothing(self):
        before = self.wishes()
        with mock.patch.object(add_wish, 'read_shop', side_effect=wish_parser.Blocked('answered 403')), self.assertRaisesRegex(add_wish.Missing, r'answered 403.*title and the picture'):
            add_wish.add(self.form(link='https://ebay.de/itm/1'))
        with self.assertRaisesRegex(add_wish.Missing, 'price'): add_wish.add(self.form(link='https://shop.de/lamp', price='cheap'))
        with self.assertRaises(ValueError): add_wish.add(self.form(link='javascript:alert(1)'))
        self.assertEqual(self.wishes(), before)

    def test_a_wish_without_a_link_and_with_a_photo(self):
        photo = 'data:image/png;base64,' + base64.b64encode((self.root / 'shot.png').read_bytes()).decode()
        add_wish.add(self.form(title='See Radiohead', kind='experiences', picture=photo))
        self.assertNotIn('link', self.wishes()[0])
        self.assertEqual(self.form(picture='/etc/passwd')['picture'], '')

    def test_changing_a_wish_means_exactly_what_the_form_shows(self):
        before = next(wish for wish in self.wishes() if wish['id'] == 'car')
        add_wish.add(self.form(id='car', title='Citroën DS', price='€35', link=before['link']))
        after = next(wish for wish in self.wishes() if wish['id'] == 'car')
        self.assertEqual(after, {key: value for key, value in before.items() if key != 'note'} | {'title': 'Citroën DS', 'price': 35})
        with self.assertRaises(add_wish.Missing): add_wish.add(self.form(id='car'))
        with self.assertRaises(add_wish.Missing): add_wish.add(self.form(id='nope', title='x'))

    def test_removing_a_wish_takes_its_pictures_along(self):
        count = len(self.wishes())
        add_wish.add(self.form(id='stray', remove=True))
        self.assertEqual(len(self.wishes()), count - 1); self.assertNotIn('stray', [wish['id'] for wish in self.wishes()])
        self.assertEqual(json.loads((self.root / 'static/optimized/manifest.json').read_text()), {'wish-stray-2-320': '/other.webp'})


if __name__ == '__main__': unittest.main()
