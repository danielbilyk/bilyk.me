"""The living wishlist over real HTTP, with the shops played by a dictionary."""
import contextlib
import http.client
import io
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from build import build_site
try:
    from PIL import Image
    import wish_server
except ImportError:
    wish_server = None

PASSWORD = 'correct horse'


def drawing(size=(900, 600), colour='#357', kind='PNG'):
    file = io.BytesIO(); Image.new('RGB', size, colour).save(file, kind)
    return file.getvalue()


@unittest.skipUnless(wish_server, 'needs Pillow')
class LivingWishlist(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with contextlib.redirect_stdout(io.StringIO()): build_site()

    def setUp(self):
        self.state = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.state)
        self.page = {'title': 'Lamp', 'price': 40.0, 'currency': 'EUR', 'pictures': ['https://shop.de/lamp.png'], 'shop': 'Lampenladen', 'kind': 'things'}
        self.files = {'https://shop.de/lamp.png': drawing()}
        def fetch(url, *_):
            if url not in self.files: raise wish_server.Blocked('answered 404')
            return self.files[url], 'utf-8', url
        def read_shop(url):
            if isinstance(self.page, Exception): raise self.page
            return dict(self.page)
        for name, value in {'STATE': self.state, 'SITE': ROOT / 'dist', 'fetch': fetch, 'read_shop': read_shop}.items():
            patch = mock.patch.object(wish_server, name, value); patch.start(); self.addCleanup(patch.stop)
        wish_server.set_password(PASSWORD)
        self.start()

    def start(self):
        Handler = type('Handler', (wish_server.Handler,), {'wishlist': wish_server.Wishlist(), 'passwords': wish_server.Limit(3, 900), 'reservings': wish_server.Limit(5, 900)})
        server = wish_server.ThreadingHTTPServer(('127.0.0.1', 0), Handler); server.daemon_threads = True
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .01}, daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        self.port, self.wishlist = server.server_address[1], Handler.wishlist
        # The real list changes; the tests should not mind.
        self.first, self.second = [wish['id'] for wish in self.wishlist.wishes if wish['id'] != 'lamp'][:2]

    def ask(self, method, path, body=None, cookie='', **headers):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        headers = {'Cookie': cookie, 'Origin': f'http://127.0.0.1:{self.port}'} | {name.replace('_', '-'): value for name, value in headers.items()}
        connection.request(method, '/wishlist' + path, body, headers)
        response = connection.getresponse(); response.text = response.read(); connection.close()
        with contextlib.suppress(UnicodeDecodeError): response.text = response.text.decode()
        return response

    def sign_in(self):
        answer = self.ask('POST', '/login', urlencode({'password': PASSWORD}))
        self.assertEqual((answer.status, answer.headers['Location']), (303, '/wishlist/add'))
        return answer.headers['Set-Cookie'].split(';')[0]

    def api(self, what, owner, **given):
        answer = self.ask('POST', f'/api/{what}', json.dumps(given), owner)
        return answer.status, json.loads(answer.text)

    def reserve(self, wish, guest='', do='reserve', **headers):
        return self.ask('POST', '/reserve', urlencode({'id': wish, 'do': do}), guest, **headers)

    def test_it_starts_with_the_list_from_the_repository_and_follows_it_until_the_first_change(self):
        known = json.loads((ROOT / 'data/wishlist.json').read_text())
        self.assertEqual([wish['title'] for wish in self.wishlist.wishes], [wish['title'] for wish in known])
        page = self.ask('GET', '').text
        for wish in self.wishlist.wishes:
            self.assertIn(f'/wishlist/pictures/{wish["picture"]}-320.webp', page)
            self.assertTrue((self.state / f'pictures/{wish["picture"]}-480.webp').is_file())
        (self.state / 'wishes.json').write_text('{"own": false, "wishes": []}'); self.assertEqual(len(wish_server.Wishlist().wishes), len(known))
        (self.state / 'wishes.json').write_text('{"own": true, "wishes": []}'); self.assertEqual(wish_server.Wishlist().wishes, [])

    def test_from_a_link_to_the_page(self):
        owner = self.sign_in()
        status, found = self.api('look', owner, link='https://shop.de/lamp?utm_source=x')
        self.assertEqual((status, found['link'], found['title'], found['price'], found['trouble']), (200, 'https://shop.de/lamp', 'Lamp', '€40', ''))
        _, taken = self.api('picture', owner, **{'from': ['https://shop.de/nope.png', *found['pictures']]})
        picture = self.ask('GET', taken['large'].removeprefix('/wishlist'))
        self.assertEqual((picture.status, Image.open(io.BytesIO(picture.text)).size), (200, (480, 480))); self.assertIn('immutable', picture.headers['Cache-Control'])
        status, saved = self.api('save', owner, link=found['link'], title='Лампа', price='€35.50', kind='things', note='<b>', picture=taken['picture'])
        self.assertEqual((status, saved['wishes'][0]['title'], saved['wishes'][0]['shop'], saved['wishes'][0]['price']), (200, 'Лампа', 'Lampenladen', '€35.50'))
        page = self.ask('GET', '').text
        self.assertLess(page.index('Лампа'), page.index(f'id="wish-{self.first}"')); self.assertIn('&lt;b&gt;', page)
        self.assertEqual(self.api('look', owner, link='https://shop.de/lamp#again')[1], {'id': saved['id']})
        # A restart remembers.
        self.start(); self.assertIn('Лампа', self.ask('GET', '').text)
        self.assertTrue(list((self.state / 'history').iterdir()))

    def test_changing_and_removing(self):
        owner = self.sign_in(); wish = self.wishlist.views()[1]
        status, saved = self.api('save', owner, **{**wish, 'price': '', 'note': 'This one', 'picture': ''})
        self.assertEqual(status, 200); after = next(item for item in self.wishlist.wishes if item['id'] == wish['id'])
        self.assertNotIn('price', after); self.assertEqual((after['note'], after['shop'], after['link']), ('This one', wish['shop'], wish['link']))
        self.assertEqual([item['id'] for item in saved['wishes']], [item['id'] for item in self.wishlist.views()])
        self.reserve(wish['id'])
        self.assertEqual(self.api('remove', owner, id=wish['id'])[0], 200); self.assertNotIn(wish['id'], json.dumps(self.wishlist.wishes))
        self.assertEqual(self.wishlist.reservations, {}); self.assertEqual(self.api('remove', owner, id=wish['id'])[0], 404)

    def test_what_is_missing_is_asked_for(self):
        owner = self.sign_in()
        for given, words in [({}, 'title'), ({'title': 'x'}, 'photo'), ({'title': 'x', 'picture': '../../etc/passwd'}, 'photo'), ({'title': 'x', 'price': 'cheap'}, 'price'),
                             ({'title': 'x', 'link': 'javascript:alert(1)'}, 'link')]:
            status, answer = self.api('save', owner, **given)
            self.assertEqual(status, 422); self.assertIn(words, answer['problem'])
        self.assertEqual(self.api('look', owner, link='file:///etc/passwd')[0], 422)
        self.page = wish_server.Blocked('answered 403')
        self.assertIn('answered 403', self.api('look', owner, link='https://shop.de/x')[1]['trouble'])
        self.files['https://shop.de/tiny.png'] = drawing((50, 50)); self.files['https://shop.de/junk.png'] = b'junk'
        self.assertIn('too small', self.api('picture', owner, **{'from': ['https://shop.de/tiny.png']})[1]['problem'])
        self.assertIn('not a picture', self.api('picture', owner, **{'from': ['https://shop.de/junk.png']})[1]['problem'])
        self.assertEqual(self.ask('POST', '/api/picture', drawing(kind='JPEG'), owner, Content_Type='image/jpeg').status, 200)

    def test_only_the_owner_changes_things(self):
        before = json.dumps(self.wishlist.wishes)
        for cookie in ('', 'wishlist-owner=guess'):
            for what in ('look', 'picture', 'save', 'remove'): self.assertEqual(self.api(what, cookie, id=self.first, title='x')[0], 401)
        self.assertNotIn('"owner": true', self.ask('GET', '/add').text); self.assertFalse('#edit=' in self.ask('GET', '').text)
        owner = self.sign_in()
        self.assertIn('"owner": true', self.ask('GET', '/add', cookie=owner).text)
        for origin in ('https://evil.example', 'null', ''):
            self.assertEqual(self.ask('POST', '/api/remove', json.dumps({'id': self.first}), owner, Origin=origin).status, 403)
        self.assertEqual(self.ask('POST', '/api/remove', '{"id":"nope"}', owner, Origin='https://bilyk.me', X_Forwarded_Host='bilyk.me').status, 404)
        self.assertEqual(json.dumps(self.wishlist.wishes), before)
        self.assertEqual(self.ask('POST', '/api/picture', b'', owner, Content_Type='image/jpeg', Content_Length='99999999').status, 413)
        for path in ('/pictures/../private.json', '/private.json', '/pictures/x.webp', '/nope'): self.assertEqual(self.ask('GET', path).status, 404)
        time.sleep(.01); wish_server.set_password('another horse'); self.assertEqual(self.api('look', owner, link='x')[0], 401)

    def test_guessing_the_password_stops(self):
        places = [self.ask('POST', '/login', 'password=nope').headers['Location'] for _ in range(4)]
        self.assertEqual(places, ['/wishlist/add?wrong'] * 3 + ['/wishlist/add?often'])
        # Apache's word about the address counts, the visitor's own does not.
        self.assertIn('often', self.ask('POST', '/login', 'password=nope', X_Forwarded_For='6.6.6.6, 127.0.0.1').headers['Location'])
        self.assertIn('wrong', self.ask('POST', '/login', 'password=nope', X_Forwarded_For='127.0.0.1, 5.5.5.5').headers['Location'])

    def test_reserving(self):
        answer = self.reserve(self.first)
        self.assertEqual((answer.status, answer.headers['Location']), (303, f'/wishlist#wish-{self.first}')); guest = answer.headers['Set-Cookie'].split(';')[0]
        card = lambda cookie: re.search(f'<li id="wish-{self.first}".*?</li>', self.ask('GET', '', cookie=cookie).text, re.S)[0]
        self.assertIn('You reserved this', card(guest)); self.assertIn('>Reserved<', card('')); self.assertNotIn('<button', card(''))
        self.reserve(self.first, do='cancel'); self.assertIn('>Reserved<', card(''))  # Somebody else's.
        self.reserve(self.first, 'wishlist-guest=' + 'x' * 43); self.assertIn('You reserved this', card(guest))
        self.start(); self.assertIn('You reserved this', card(guest))
        part = self.reserve(self.first, guest, 'cancel', X_Part='1')
        self.assertEqual(part.status, 200); self.assertIn('value="reserve"', part.text); self.assertIn('value="reserve"', card(''))
        self.assertEqual(self.reserve('nope', guest).status, 404)
        for _ in range(5): last = self.reserve(self.first, guest)
        self.assertEqual(last.status, 429)

    def test_the_owner_never_learns_what_is_reserved(self):
        owner = self.sign_in()
        look = lambda: [self.ask('GET', path, cookie=owner).text for path in ('', '/add', '/list.json', '/health')] + [self.ask('GET', '/list.json').text]
        before = look(); self.reserve(self.first); self.wishlist.adopted.add(self.second)
        self.assertEqual(look(), before)
        self.assertNotIn('eserved', ''.join(self.api('save', owner, **{**self.wishlist.views()[0], 'picture': ''})[1]['wishes'][0]))

    def test_reservations_from_the_old_list(self):
        titles = [wish['title'] for wish in json.loads((ROOT / 'data/wishlist.json').read_text())][:3]
        products = {str(place): {'id': place, 'title': title, 'description': 'a "quoted" one', 'reserved': int(place == 1), 'image': {}} for place, title in enumerate([*titles, 'Long gone'])}
        old = json.dumps(products, separators=(',', ':'))
        for text in (old, old.replace('"', '&quot;'), old.replace('\\"', '').replace('"', '\\u0022')):
            (self.state / 'adopted.json').unlink(missing_ok=True); self.files['https://old.example'] = text.encode(); told = io.StringIO()
            with contextlib.redirect_stdout(told): wish_server.adopt('https://old.example')
            self.assertEqual(json.loads((self.state / 'adopted.json').read_text()), [self.wishlist.wishes[1]['id']])
            self.assertIn('Read 4 wishes', told.getvalue()); self.assertIn('Long gone', told.getvalue())
            for title in titles: self.assertNotIn(title, told.getvalue())
        self.start(); self.assertEqual(self.ask('GET', '').text.count('>Reserved<'), 1)
        self.files['https://old.example'] = b'<h1>Moved</h1>'
        with self.assertRaises(SystemExit): wish_server.adopt('https://old.example')

    def test_pages_are_quick_to_ask_for_again(self):
        first = self.ask('GET', '', Accept_Encoding='gzip'); self.assertEqual(first.headers['Content-Encoding'], 'gzip')
        again = self.ask('GET', '', If_None_Match=first.headers['ETag']); self.assertEqual((again.status, again.text), (304, ''))
        self.assertIn("form-action 'self'", self.ask('GET', '').headers['Content-Security-Policy'])


class Addresses(unittest.TestCase):
    def test_apache_the_service_and_the_installer_agree(self):
        rules, service, installer = [(ROOT / name).read_text() for name in ('.htaccess', 'scripts/wish_server.py', 'scripts/install_wishlist.sh')]
        self.assertIn('RewriteCond /run/bilyk-wishlist/ready -f', rules); self.assertIn('NAME=bilyk-wishlist\n', installer); self.assertIn('WISHLIST_READY=/run/$NAME/ready', installer)
        for text in (rules, service, installer): self.assertIn('8127', text)

    def test_links_do_not_reach_into_the_server(self):
        import wish_parser
        with mock.patch('urllib.request.getproxies', return_value={}):
            for url in ('http://127.0.0.1:8127/x', 'http://localhost/', 'http://169.254.169.254/latest', 'http://[::1]/', 'http://10.0.0.1/', 'file:///etc/passwd'):
                with self.assertRaises(wish_parser.Blocked, msg=url): wish_parser.check_address(url)


if __name__ == '__main__':
    unittest.main()
