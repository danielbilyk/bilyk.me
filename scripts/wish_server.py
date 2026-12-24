#!/usr/bin/env python3
"""The living part of bilyk.me/wishlist: adding, changing and reserving wishes. Standard library and Pillow.

Apache sends /wishlist here while the service runs (.htaccess). The look comes from the built pages in
WISHLIST_SITE: this only fills in what is between their markers. Everything it knows is in WISHLIST_STATE:

    wishes.json     the list, and history/ with one copy a day
    private.json    who is signed in, and what is reserved: guests see it, the owner does not
    password.json   python3 scripts/wish_server.py password
    adopted.json    reservations from the old wishlist: python3 scripts/wish_server.py adopt <address>
    pictures/       ready squares; originals/ what they were cut from

Until the first change made here the list follows data/wishlist.json.
"""
from collections import defaultdict
import getpass
import gzip
import hashlib
from html import escape, unescape
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sys
import threading
import time
import unicodedata
from urllib.parse import parse_qs, urlsplit

from html_tools import safe_url
from wish_cards import KINDS, cards, price_label
import wish_parser
from wish_parser import Blocked, clean_link, fetch, guess_kind, parse_price, read_shop, shop_name
from wish_pictures import NotAPicture, decode, framing, square

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.environ.get('WISHLIST_STATE', '/var/lib/bilyk-wishlist'))
SITE = Path(os.environ.get('WISHLIST_SITE', ROOT / 'dist'))
READY = os.environ.get('WISHLIST_READY')  # While this file exists, Apache sends people here.
PORT = int(os.environ.get('WISHLIST_PORT', 8127))
SIZES = (320, 480)
YEAR = 365 * 24 * 3600
ORDER = ('id', 'title', 'kind', 'note', 'price', 'currency', 'shop', 'link', 'picture')
CSP = "default-src 'self'; img-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
wish_parser.TIMEOUT, wish_parser.PAUSE = 8, 1  # Somebody is waiting.


class Problem(Exception):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def read(name, default):
    try:
        return json.loads((STATE / name).read_text())
    except FileNotFoundError:
        return default


def write(name, value):
    """All or nothing: a crash leaves the previous file."""
    path = STATE / name
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix('.new')
    with open(fresh, 'w', opener=lambda file, flags: os.open(file, flags, 0o600)) as file:
        json.dump(value, file, ensure_ascii=False, indent=1)
        file.flush()
        os.fsync(file.fileno())
    os.replace(fresh, path)


def set_password(password):
    salt = secrets.token_bytes(16)
    write('password.json', {'salt': salt.hex(), 'hash': scrypt(password, salt), 'since': time.time()})


def scrypt(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1).hex()


def slug(title, taken):
    plain = unicodedata.normalize('NFKD', title).encode('ascii', 'ignore').decode().lower()
    base = '-'.join(re.findall('[a-z0-9]+', plain)[:5])[:40].strip('-') or 'wish'
    return next(name for name in [base, *(f'{base}-{number}' for number in range(2, 9999))] if name not in taken)


class Wishlist:
    def __init__(self):
        self.lock = threading.RLock()
        self.shops = {}  # What the shops called themselves, by link.
        saved = read('wishes.json', {})
        self.own, self.wishes = saved.get('own', False), saved.get('wishes', [])
        private = read('private.json', {})
        self.sessions, self.reservations = private.get('sessions', {}), private.get('reservations', {})
        self.adopted = set(read('adopted.json', []))
        (STATE / 'pictures').mkdir(parents=True, exist_ok=True)
        (STATE / 'originals').mkdir(exist_ok=True)
        if not self.own:
            self.follow_repository()
        self.sweep()

    def follow_repository(self):
        media = json.loads((ROOT / 'static/optimized/manifest.json').read_text())
        self.wishes = []
        for wish in json.loads((ROOT / 'data/wishlist.json').read_text()):
            ready = {size: media[f'wish-{wish["id"]}-{size}'].lstrip('/') for size in SIZES}
            name = f'{wish["id"]}-{hashlib.sha256((ROOT / ready[480]).read_bytes()).hexdigest()[:10]}'
            for size, path in ready.items():
                shutil.copyfile(ROOT / path, STATE / f'pictures/{name}-{size}.webp')
            self.wishes.append({key: value for key, value in {**wish, 'picture': name}.items() if key in ORDER})
        write('wishes.json', {'own': False, 'wishes': self.wishes})

    def sweep(self):
        """Pictures that were looked at but not added."""
        used = {wish['picture'] for wish in self.wishes}
        for folder in ('pictures', 'originals'):
            for path in (STATE / folder).glob('*.webp'):
                if re.sub(r'-\d+$', '', path.stem) not in used and path.stem not in used and time.time() - path.stat().st_mtime > 86400:
                    path.unlink(missing_ok=True)

    def save(self):
        today = STATE / f'history/{time.strftime("%Y-%m-%d")}.json'
        if (STATE / 'wishes.json').exists() and not today.exists():
            today.parent.mkdir(exist_ok=True)
            shutil.copyfile(STATE / 'wishes.json', today)
        self.own = True
        write('wishes.json', {'own': True, 'wishes': self.wishes})

    def save_private(self):
        write('private.json', {'sessions': self.sessions, 'reservations': self.reservations})

    def find(self, key, value):
        return next((wish for wish in self.wishes if wish.get(key) == value), None)

    # The owner.

    def sign_in(self, password):
        known = read('password.json', None)
        if not known or not secrets.compare_digest(scrypt(password, bytes.fromhex(known['salt'])), known['hash']):
            return None
        token = secrets.token_urlsafe(32)
        with self.lock:
            now = time.time()
            self.sessions = {key: since for key, since in self.sessions.items() if now - since < YEAR} | {digest(token): now}
            self.save_private()
        return token

    def is_owner(self, token):
        since = self.sessions.get(digest(token)) if token else None
        # A new password signs everybody out.
        return bool(since) and time.time() - since < YEAR and since > read('password.json', {'since': time.time()})['since']

    def look(self, link):
        """What the shop says. Nothing is saved yet."""
        try:
            link = clean_link(safe_url(link))
        except ValueError:
            raise Problem('This does not look like a link.') from None
        if not re.match(r'https?://', link):
            raise Problem('This does not look like a link.')
        old = next((wish for wish in self.wishes if wish.get('link') and clean_link(wish['link']) == link), None)
        if old:
            return {'id': old['id']}
        try:
            page = read_shop(link)
        except Blocked as error:
            return {'link': link, 'trouble': f'The shop {error}. Fill it in by hand, or use the bookmark below.'}
        except (ValueError, KeyError, LookupError, RecursionError):
            return {'link': link, 'trouble': 'I could not make sense of this page. Fill it in by hand.'}
        self.shops[link] = page['shop']
        missing = [name for name, value in (('title', page['title']), ('price', page['price']), ('photo', page['pictures'])) if not value]
        trouble = 'The shop says it is sold out.' if page.get('sold_out') else f'The shop did not say the {" and the ".join(missing)}.' if missing else ''
        return {'link': link, 'title': page['title'], 'price': price_label(page), 'kind': page['kind'], 'pictures': page['pictures'][:4], 'trouble': trouble}

    def take_picture(self, addresses=(), data=None):
        """Cut the first picture that opens. Its name is what the page sends back when the wish is saved."""
        trouble = 'There is no picture.'
        for address in [None] if data else addresses[:4]:
            try:
                source = data or fetch(str(address), 'image/*')[0]
                picture = decode(source)
            except (Blocked, NotAPicture) as error:
                trouble = f'The picture {error}.'
                continue
            if min(picture.size) < 200:
                trouble = 'The picture is too small.'
                continue
            name = 'p-' + hashlib.sha256(source).hexdigest()[:16]
            picture.thumbnail((1280, 1280))
            mat = framing(picture).get('mat')
            for size in SIZES:
                square(picture, size, mat=mat).save(STATE / f'pictures/{name}-{size}.webp', 'WEBP', quality=82, method=4)
            picture.save(STATE / f'originals/{name}.webp', 'WEBP', quality=90, method=4)
            return {'picture': name, 'large': f'/wishlist/pictures/{name}-480.webp'}
        raise Problem(trouble + ' Add a photo yourself.')

    def keep(self, given):
        """Exactly what the form shows: an emptied field empties the wish."""
        fields = {key: ' '.join(str(given.get(key) or '').split()) for key in ('id', 'title', 'kind', 'note', 'price', 'link', 'picture')}
        price, currency = parse_price(fields['price']) if fields['price'] else (None, None)
        if fields['price'] and not price:
            raise Problem(f'I could not read the price “{fields["price"]}”. Something like €59.99 works.')
        try:
            link = clean_link(safe_url(fields['link'])) if fields['link'] else ''
        except ValueError:
            raise Problem('This does not look like a link.') from None
        if not fields['title']:
            raise Problem('It needs a title.')
        with self.lock:
            wish = self.find('id', fields['id']) if fields['id'] else None
            if fields['id'] and not wish:
                raise Problem('This wish is not on the list any more.', 404)
            picture = fields['picture'] or (wish or {}).get('picture', '')
            if not re.fullmatch(r'[\w-]+', picture) or not (STATE / f'pictures/{picture}-480.webp').is_file():
                raise Problem('It needs a photo.')
            old = wish or {}
            shop = old.get('shop') if link and link == clean_link(old.get('link', '')) else link and (self.shops.get(link) or shop_name(link))
            fresh = {'id': old.get('id') or slug(fields['title'], {item['id'] for item in self.wishes}), 'title': fields['title'][:200],
                     'kind': fields['kind'] if fields['kind'] in KINDS else old.get('kind') or guess_kind(link, fields['title']),
                     'note': fields['note'][:500], 'price': int(price) if price and price == int(price) else price, 'currency': currency,
                     'shop': shop, 'link': link, 'picture': picture}
            fresh = {key: fresh[key] for key in ORDER if fresh[key]}
            self.wishes = [fresh if item is wish else item for item in self.wishes] if wish else [fresh, *self.wishes]
            self.save()
            return {'id': fresh['id'], 'wishes': self.views()}

    def remove(self, key):
        with self.lock:
            if not self.find('id', key):
                raise Problem('This wish is not on the list any more.', 404)
            self.wishes = [wish for wish in self.wishes if wish['id'] != key]
            self.save()
            # Its name may be used again for something nobody has reserved.
            if self.reservations.pop(key, None):
                self.save_private()
            if key in self.adopted:
                self.adopted.discard(key)
                write('adopted.json', sorted(self.adopted))
            return {'wishes': self.views()}

    def views(self):
        return [{**{key: wish.get(key, '') for key in ('id', 'title', 'kind', 'note', 'shop', 'link')}, 'price': price_label(wish),
                 'tile': address(wish, 320), 'large': address(wish, 480)} for wish in self.wishes]

    # Guests.

    def reservation(self, wish, guest):
        """The little form under a wish."""
        key, holder = wish['id'], self.reservations.get(wish['id'])
        mine = bool(guest) and bool(holder) and holder['by'] == digest(guest)
        if (holder or key in self.adopted) and not mine:
            return '<p class="wish-reserve" data-taken>Reserved</p>'
        name = escape(wish['title'], quote=True)
        words = ('cancel', 'Cancel', f'Cancel your reservation: {name}') if mine else ('reserve', 'Reserve', f'Reserve: {name}')
        return (f'<form class="wish-reserve" method="post" action="/wishlist/reserve"{" data-mine" if mine else ""}>'
                + ('<span>You reserved this</span>' if mine else '') + f'<input type="hidden" name="id" value="{key}">'
                f'<button class="button button-quiet" name="do" value="{words[0]}" aria-label="{words[2]}">{words[1]}</button></form>')

    def reserve(self, key, what, guest):
        with self.lock:
            wish = self.find('id', key)
            if not wish:
                raise Problem('This wish is not on the list any more.', 404)
            holder = self.reservations.get(key)
            if what == 'cancel' and holder and holder['by'] == digest(guest):
                del self.reservations[key]
                self.save_private()
            elif what == 'reserve' and not holder and key not in self.adopted:
                self.reservations[key] = {'by': digest(guest), 'since': int(time.time())}
                self.save_private()
            return wish


def address(wish, size):
    return f'/wishlist/pictures/{wish["picture"]}-{size}.webp'


class Limit:
    """So many tries from one address in a while."""
    def __init__(self, tries, seconds):
        self.tries, self.seconds, self.seen, self.lock = tries, seconds, defaultdict(list), threading.Lock()

    def spent(self, key, count=True):
        with self.lock:
            now = time.time()
            if len(self.seen) > 5000:
                self.seen.clear()
            self.seen[key] = [when for when in self.seen[key] if now - when < self.seconds]
            if len(self.seen[key]) >= self.tries:
                return True
            if count:
                self.seen[key].append(now)
            return False


def shell(name, **parts):
    """A built page with what is between <!--part--> and <!--/part--> replaced."""
    html = (SITE / name).read_text()
    for part, content in parts.items():
        html, count = re.subn(f'<!--{part}-->.*?<!--/{part}-->', lambda _: content, html, flags=re.S)
        if count != 1:
            raise LookupError(f'{name} has no place for {part}')
    return html


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version, sys_version = 'wishlist', ''
    timeout = 60
    wishlist = None
    passwords, reservings = Limit(8, 900), Limit(40, 3600)

    def log_message(self, *args):
        """Apache keeps the log. Who reserves what is nobody's business."""

    # Answers.

    def answer(self, body, kind='text/html; charset=utf-8', status=200, cache='private, no-cache', headers=()):
        if isinstance(body, str):
            body = body.encode()
        tag = f'"{hashlib.sha256(body).hexdigest()[:20]}"'
        if status == 200 and self.command in ('GET', 'HEAD') and tag in self.headers.get('If-None-Match', '').replace('-gzip', ''):
            status, body = 304, b''
        packed = status == 200 and len(body) > 1000 and not kind.startswith('image/') and 'gzip' in self.headers.get('Accept-Encoding', '')
        if packed:
            body = gzip.compress(body, 5)
        self.send_response(status)
        for name, value in [('Content-Type', kind), ('Cache-Control', cache), ('ETag', tag), ('Vary', 'Accept-Encoding, Cookie'),
                            *([('Content-Encoding', 'gzip')] if packed else []), *headers]:
            self.send_header(name, value)
        if kind.startswith('text/html'):
            self.send_header('Content-Security-Policy', CSP)
        if status != 304:
            self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def json(self, value, status=200):
        self.answer(json.dumps(value, ensure_ascii=False), 'application/json', status, 'no-store')

    def go(self, where, headers=()):
        self.answer('', status=303, cache='no-store', headers=[('Location', where), *headers])

    # Questions.

    def cookie(self, name):
        try:
            found = SimpleCookie(self.headers.get('Cookie', '')).get(name)
        except CookieError:
            return ''
        return found.value if found else ''

    def bake(self, name, value, age=YEAR):
        return 'Set-Cookie', f'{name}={value}; Max-Age={age}; Path=/wishlist; HttpOnly; Secure; SameSite=Lax'

    @property
    def visitor(self):
        # Apache adds the real address at the end; whatever came before is hearsay.
        return self.headers.get('X-Forwarded-For', self.client_address[0]).split(',')[-1].strip()

    @property
    def owner(self):
        return self.wishlist.is_owner(self.cookie('wishlist-owner'))

    def body(self, limit):
        size = int(self.headers.get('Content-Length') or 0)
        if size > limit:
            self.close_connection = True
            raise Problem('This is too large.', 413)
        return self.rfile.read(size)

    def from_here(self):
        """Other sites may not press our buttons."""
        host = self.headers.get('X-Forwarded-Host', self.headers.get('Host', '')).split(',')[-1].strip()
        return urlsplit(self.headers.get('Origin', '')).netloc == host

    def do_GET(self):
        self.serve(self.pages)

    do_HEAD = do_GET

    def do_POST(self):
        self.serve(self.changes)

    def serve(self, route):
        try:
            route(re.sub(r'^/+wishlist/*|/+$', '', urlsplit(self.path).path))
        except Problem as problem:
            self.json({'problem': str(problem)}, problem.status)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception as error:
            print(f'{self.command} {urlsplit(self.path).path}: {type(error).__name__}: {error}', file=sys.stderr, flush=True)
            self.close_connection = True
            self.json({'problem': 'Something broke. Nothing was saved.'}, 500)

    def pages(self, path):
        if path == '':
            guest, owner = self.cookie('wishlist-guest'), self.owner
            def footer(wish):
                if owner:
                    return f'<p class="wish-reserve"><a class="button button-quiet" href="/wishlist/add#edit={wish["id"]}" aria-label="Edit: {escape(wish["title"], quote=True)}">Edit</a></p>'
                return self.wishlist.reservation(wish, guest)
            intro = ('<p class="subtitle">Guests can reserve things here. You won’t see which.</p><p class="wish-owner"><a class="button" href="/wishlist/add">Add a wish</a></p>' if owner else
                     '<p class="subtitle">Things I’d be very happy to get. If you pick one, please reserve it, so nobody brings the same thing twice. I won’t see it.</p>')
            self.answer(shell('wishlist.html', intro=intro, wishes=cards(self.wishlist.wishes, address, footer)))
        elif path == 'add':
            state = {'owner': True, 'wishes': self.wishlist.views()} if self.owner else {'owner': False, 'wrong': urlsplit(self.path).query}
            self.answer(shell('wishlist/edit.html', state='<script type="application/json" data-state>' + json.dumps(state, ensure_ascii=False).replace('<', '\\u003c') + '</script>'))
        elif re.fullmatch(r'pictures/[\w-]+\.webp', path) and (STATE / path).is_file():
            self.answer((STATE / path).read_bytes(), 'image/webp', cache='public, max-age=31536000, immutable')
        elif path == 'list.json':  # Without reservations, of course.
            self.answer(json.dumps(self.wishlist.wishes, ensure_ascii=False, indent=1), 'application/json')
        elif path == 'health':
            self.json({'alive': True, 'wishes': len(self.wishlist.wishes)})
        else:
            self.answer((SITE / '404.html').read_text(), status=404)

    def changes(self, path):
        if not self.from_here():
            self.close_connection = True
            raise Problem('This has to come from the page itself.', 403)
        if path == 'login':
            password = parse_qs(self.body(5000).decode('utf-8', 'replace')).get('password', [''])[0]
            if self.passwords.spent(self.visitor):
                return self.go('/wishlist/add?often')
            token = self.wishlist.sign_in(password)
            return self.go('/wishlist/add', [self.bake('wishlist-owner', token)]) if token else self.go('/wishlist/add?wrong')
        if path == 'reserve':
            form = parse_qs(self.body(2000).decode('utf-8', 'replace'))
            key, what = form.get('id', [''])[0], form.get('do', ['reserve'])[0]
            if self.reservings.spent(self.visitor):
                raise Problem('That is a lot of presents. Try again in an hour.', 429)
            guest = self.cookie('wishlist-guest')
            new = not re.fullmatch(r'[\w-]{40,}', guest)
            guest = secrets.token_urlsafe(32) if new else guest
            wish = self.wishlist.reserve(key, what, guest)
            headers = [self.bake('wishlist-guest', guest)] if new else []
            if self.headers.get('X-Part'):  # script.js swaps only the little form.
                return self.answer(self.wishlist.reservation(wish, guest), cache='no-store', headers=headers)
            return self.go(f'/wishlist#wish-{wish["id"]}', headers)
        if not self.owner:
            self.close_connection = True
            raise Problem('Sign in again.', 401)
        if path == 'api/picture' and self.headers.get('Content-Type', '').startswith('image/'):
            return self.json(self.wishlist.take_picture(data=self.body(12_000_000)))
        try:
            given = json.loads(self.body(100_000))
            assert isinstance(given, dict)
        except (ValueError, AssertionError):
            raise Problem('This is not what the page sends.', 400) from None
        if path == 'api/look':
            return self.json(self.wishlist.look(str(given.get('link', ''))))
        if path == 'api/picture':
            return self.json(self.wishlist.take_picture([item for item in given.get('from', []) if isinstance(item, str)]))
        if path == 'api/save':
            return self.json(self.wishlist.keep(given))
        if path == 'api/remove':
            return self.json(self.wishlist.remove(str(given.get('id', ''))))
        raise Problem('There is nothing here.', 404)


def adopt(page):
    """Reservations made on mywishlist.online move along. Prints nothing about them: the owner is reading."""
    text = unescape(fetch(page)[0].decode('utf-8', 'replace'))
    if '\\u0022' in text:
        text = text.replace('\\u0022', '"')
    names = {' '.join(wish['title'].casefold().split()): wish['id'] for wish in json.loads((ROOT / 'data/wishlist.json').read_text())}
    adopted, products, strange = set(read('adopted.json', [])), 0, []
    for found in re.finditer(r'"title":("(?:[^"\\]|\\.)*").{0,9000}?"reserved":(\d+|true|false|null)', text, re.S):
        title = json.loads(found[1], strict=False)
        products += 1
        key = names.get(' '.join(title.casefold().split()))
        if not key:
            strange.append(title)
        elif found[2] not in ('0', 'false', 'null'):
            adopted.add(key)
    if not products:
        sys.exit('The old list looks different now: I could not read it.')
    write('adopted.json', sorted(adopted))
    print(f'Read {products} wishes on the old list and moved their reservations. Which ones, if any, stays a secret.')
    if strange:
        print('Not on the new list under the same name, reserved or not:', ', '.join(strange))


def main():
    if sys.argv[1:2] == ['password']:
        while True:
            password = getpass.getpass('A password for bilyk.me/wishlist/add (8 characters or more): ')
            if len(password) >= 8 and password == getpass.getpass('Once more: '):
                break
            print('Too short, or the two are different. Again.')
        set_password(password)
    elif sys.argv[1:2] == ['adopt']:
        adopt(sys.argv[2])
    else:
        Handler.wishlist = Wishlist()
        server = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
        server.daemon_threads = True
        shell('wishlist.html', intro='', wishes=''), shell('wishlist/edit.html', state='')  # Better to fail here than in front of people.
        if READY:
            Path(READY).touch()
        print(f'{len(Handler.wishlist.wishes)} wishes on http://127.0.0.1:{PORT}/wishlist', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
