import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from wish_cards import KINDS
from wish_parser import clean_link, guess_kind, parse_page, parse_price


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


if __name__ == '__main__': unittest.main()
