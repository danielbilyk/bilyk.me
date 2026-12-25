"""Read a shop page: title, price, picture. Standard library only.

Shops describe a product in up to three places. In order of trust: JSON-LD, price microdata,
social-media tags. Whatever is still missing after that is asked for, never invented.
"""
from html import unescape
from html.parser import HTMLParser
import ipaddress
import json
import re
import socket
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit

CURRENCIES = {'€': 'EUR', '$': 'USD', '£': 'GBP', '₴': 'UAH', 'грн': 'UAH', '¥': 'JPY', 'zł': 'PLN'}
PRODUCT = re.compile(r'(?:^|/)(?:Product\w*|IndividualProduct|VideoGame|Book|MusicAlbum|MusicRelease|Event|\w+Event|Course|SoftwareApplication|MobileApplication)$')
TRACKING = re.compile(r'^(?:utm_\w+|gclid|gbraid|wbraid|fbclid|msclkid|mc_\w+|srsltid|_\w+|ref|ref_|tag|linkCode|mk\w+|campid|customid|toolid|siteid|amdata|epid|hash|itm\w+)$')
KINDS_BY_SHOP = {
    'vinyl': ('discogs.com', 'hhv.de', 'bandcamp.com', 'jpc.de', 'juno.co.uk', 'recordsale.de'),
    'games': ('nintendo.com', 'nintendo.de', 'steampowered.com', 'playstation.com', 'xbox.com', 'apps.apple.com', 'gog.com'),
    'experiences': ('eventim.de', 'ticketmaster.de', 'jochen-schweizer.de', 'mydays.de', 'dice.fm', 'ra.co'),
}
KINDS_BY_WORD = [
    ('vinyl', r'\b(?:vinyl|schallplatte|lp|12"|платівка)\b'),
    ('games', r'\b(?:nintendo|switch game|playstation|videogame|subscription|app)\b'),
    ('experiences', r'\b(?:workshop|ticket|tickets|concert|konzert|kurs|tasting|cupping|\w*verkostung|воркшоп|концерт\w*|квит\w+)\b'),
]


TIMEOUT, PAUSE = 20, 4  # Seconds to wait for a shop, and before asking it again.


class Blocked(Exception):
    """The shop would not show its page to a robot."""


def check_address(url):
    """Only the public internet: a link must not reach into the network this runs in."""
    parts = urlsplit(url)
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        raise Blocked('is not a web address')
    if urllib.request.getproxies():  # Behind a proxy names are its business.
        return
    for *_, address in socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(address[0].split('%')[0]).is_global:
            raise Blocked('is not on the public internet')


class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, url):
        check_address(url)
        return super().redirect_request(request, response, code, message, headers, url)


opener = urllib.request.build_opener(Redirects)


def fetch(url, accept='text/html,*/*;q=0.5', limit=15_000_000, again=True):
    # Shops guess the country from the address. Shopify ones take a hint.
    request = urllib.request.Request(quote(url, safe="%/:=&?~#+!$,;'@()*[]"), headers={
        'User-Agent': 'Mozilla/5.0 (compatible; wishlist-parser/1.0)', 'Accept': accept,
        'Accept-Language': 'en,de;q=0.8,uk;q=0.7', 'Cookie': 'localization=DE; cart_currency=EUR'})
    try:
        check_address(url)
        with opener.open(request, timeout=TIMEOUT) as response:
            return response.read(limit), response.headers.get_content_charset() or 'utf-8', response.url
    except urllib.error.HTTPError as error:
        if again and error.code in (403, 429, 500, 502, 503):  # eBay says no at random. Ask once more, then take it.
            time.sleep(PAUSE)
            return fetch(url, accept, limit, again=False)
        raise Blocked(f'answered {error.code}') from None
    except (OSError, ValueError) as error:
        raise Blocked(f'did not answer ({getattr(error, "reason", error)})') from None


def clean_link(url):
    """The same product always gets the same address: no trackers, no fragment."""
    parts = urlsplit(url.strip())
    if re.search(r'(?:^|\.)(?:ebay|amazon)\.', parts.netloc):
        item = re.search(r'/dp/\w{10}\b', parts.path) or re.search(r'/itm/(?:[^/]+/)?(\d+)', parts.path)
        if item:
            path = f'/itm/{item[1]}' if item.re.groups else item[0]
            return urlunsplit((parts.scheme, parts.netloc, path, '', ''))
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING.match(key)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ''))


def parse_price(text, currency=None):
    """'1.299,00 €', '$1,299.00', '2 499 грн' and 59.99 all become (number, code)."""
    text = str(text if text is not None else '').replace('\xa0', ' ').strip()
    code = re.search(r'\b([A-Z]{3})\b', text)
    symbol = next((CURRENCIES[sign] for sign in CURRENCIES if sign in text), None)
    currency = (code[1] if code else None) or symbol or currency
    number = re.search(r"\d(?:[\d.,'’ ]*\d)?", text)
    if not number:
        return None, None
    digits = re.sub(r"['’ ]", '', number[0])
    # The last separator is a decimal one only when one or two digits follow it.
    decimal = re.search(r'[.,](\d{1,2})$', digits)
    whole = re.sub(r'[.,]', '', digits[:decimal.start()] if decimal else digits)
    value = float(f'{whole or 0}.{decimal[1] if decimal else 0}')
    return (value, (currency or 'EUR').upper()) if value else (None, None)


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.meta, self.props, self.data, self.title, self.heading = {}, {}, [], '', ''
        self.reading, self.buffer = None, ''
        self.feed(text)

    def handle_starttag(self, tag, attributes):
        attributes = {key: value or '' for key, value in attributes}
        if tag == 'meta' and attributes.get('content', '').strip():
            for key in ('property', 'name'):
                self.meta.setdefault(attributes.get(key, '').lower(), attributes['content'].strip())
        if attributes.get('itemprop') in ('price', 'priceCurrency', 'image'):
            value = attributes.get('content') or attributes.get('src') or attributes.get('href')
            if value:
                self.props.setdefault(attributes['itemprop'], value.strip())
        if tag == 'script' and 'ld+json' in attributes.get('type', ''):
            self.reading, self.buffer = 'data', ''
        elif (tag == 'title' and not self.title) or (tag == 'h1' and not self.heading):
            self.reading, self.buffer = tag, ''

    def handle_data(self, data):
        if self.reading:
            self.buffer += data

    def handle_endtag(self, tag):
        if self.reading == 'data' and tag == 'script':
            try:
                self.data.append(json.loads(self.buffer, strict=False))
            except ValueError:
                pass
        elif self.reading == 'title' == tag:
            self.title = ' '.join(self.buffer.split())
        elif self.reading == 'h1' == tag:
            self.heading = ' '.join(self.buffer.split())
        else:
            return
        self.reading = None


def first(value):
    return next(iter(value), None) if isinstance(value, list) else value


def products(node):
    if isinstance(node, list):
        for child in node:
            yield from products(child)
    elif isinstance(node, dict):
        types = node.get('@type')
        if node.get('name') and any(PRODUCT.search(str(kind)) for kind in (types if isinstance(types, list) else [types])):
            yield node
        for key in ('@graph', 'mainEntity', 'mainEntityOfPage'):
            yield from products(node.get(key))


def offer_price(product, url):
    variants = product.get('hasVariant') or []
    variants = variants if isinstance(variants, list) else [variants]
    chosen = dict(parse_qsl(urlsplit(url).query)).get('variant')
    if chosen:  # A link to one colour or kit means that one's price.
        variants = [variant for variant in variants if chosen in json.dumps(variant)] or variants
    offers = [product.get('offers'), *(variant.get('offers') for variant in variants if isinstance(variant, dict))]
    if chosen:
        offers.reverse()
    for group in offers:
        for offer in group if isinstance(group, list) else [group]:
            if not isinstance(offer, dict):
                continue
            details = first(offer.get('priceSpecification')) or {}
            for source in (offer, details):
                value = source.get('price') or source.get('lowPrice')
                price = parse_price(value, source.get('priceCurrency') or offer.get('priceCurrency'))
                if price[0]:
                    return price
    return None, None


def sold_out(product):
    found = re.findall(r'"availability": "[^"]*?(\w+)"', json.dumps([product.get('offers'), product.get('hasVariant')]))
    return bool(found) and all(state in ('OutOfStock', 'SoldOut', 'Discontinued') for state in found)


def shop_name(url, site_name=''):
    host = re.sub(r'^(?:www|shop|store|m)\.', '', urlsplit(url).netloc.lower())
    known = {'ebay': 'eBay', 'hhv': 'HHV', 'atp': 'ATP', 'trmnl': 'TRMNL', 'ikea': 'IKEA', 'nintendo': 'Nintendo', 'steampowered': 'Steam'}
    name = host.split('.')[0]
    if name in known:
        return known[name]
    site_name = re.sub(r'\.\w{2,4}$', '', site_name)
    return site_name if 0 < len(site_name) <= 24 else name.capitalize()


def tidy_title(title, url, site_name=''):
    title = re.sub(r'^[^\w(«"„“]+', '', ' '.join(title.split()))
    title = re.sub(r'^Save \d+% on (.+) on Steam$', r'\1', title)
    names = {name.casefold() for name in (site_name, shop_name(url), urlsplit(url).netloc.removeprefix('www.')) if name}
    # "Thing | Shop", "Thing – Buy it at Shop Berlin": drop tails that only name the shop.
    while (tail := re.search(r'^(.+)\s[|–—·•-]\s(.+?)$', title)) and any(name in tail[2].casefold() for name in names):
        title = tail[1].strip()
    return title


def guess_kind(url, title, types=''):
    host = urlsplit(url).netloc.lower()
    for kind, shops in KINDS_BY_SHOP.items():
        if any(host == shop or host.endswith('.' + shop) for shop in shops):
            return kind
    for kind, pattern in (('games', 'VideoGame|Application'), ('vinyl', 'Music(?:Album|Release)'), ('experiences', 'Event|Course')):
        if re.search(pattern, types):
            return kind
    return next((kind for kind, pattern in KINDS_BY_WORD if re.search(pattern, title, re.I)), 'things')


def parse_page(text, url):
    page = Page(text)
    site_name = page.meta.get('og:site_name', '')
    product = next(products(page.data), {})
    price, currency = offer_price(product, url)
    if not price:
        price, currency = parse_price(page.props.get('price'), page.props.get('priceCurrency'))
    for prefix in ('product', 'og'):
        if not price:
            price, currency = parse_price(page.meta.get(f'{prefix}:price:amount'), page.meta.get(f'{prefix}:price:currency'))
    title = str(product.get('name') or '') or page.meta.get('og:title') or page.heading or page.title
    image = product.get('image') or first([v.get('image') for v in product.get('hasVariant') or [] if isinstance(v, dict) and v.get('image')])
    pictures = []
    for candidate in [*(image if isinstance(image, list) else [image]), page.meta.get('og:image:secure_url'), page.meta.get('og:image'),
                      page.meta.get('twitter:image'), page.props.get('image')]:
        if isinstance(candidate, dict):
            candidate = candidate.get('url') or candidate.get('contentUrl')
        if isinstance(candidate, str) and candidate.strip():
            address = urljoin(url, candidate.strip())
            if address not in pictures:
                pictures.append(address)
    title = tidy_title(unescape(title), url, site_name)
    return {'title': title, 'price': price, 'currency': currency, 'pictures': pictures, 'sold_out': sold_out(product),
            'shop': shop_name(url, site_name), 'kind': guess_kind(url, title, str(product.get('@type', '')))}


def parse_nintendo(url):
    """Nintendo's pages greet with a slogan and load the price later. Its own search knows both."""
    match = re.match(r'https://www\.nintendo\.com/(\w\w)-\w\w/.+-(\d+)\.html$', url)
    if not match:
        return None
    body, charset, _ = fetch(f'https://searching.nintendo-europe.com/{match[1]}/select?q=*&fq=fs_id:{match[2]}&rows=1&wt=json', 'application/json')
    game = next(iter(json.loads(body.decode(charset))['response']['docs']), None)
    if not game:
        return None
    price = game.get('price_regular_f') or game.get('price_sorting_f') or None
    price = None if price and price > 9999 else price
    pictures = [game[key] for key in ('image_url_sq_s', 'image_url') if game.get(key)]
    # The search lists a 500 px picture; the same file exists in full.
    pictures = [re.sub(r'_image500w(?=\.\w+$)', '', picture) for picture in pictures] + pictures
    return {'title': game['title'], 'price': price, 'currency': 'EUR' if price else None,
            'pictures': [urljoin(url, picture) for picture in pictures], 'shop': 'Nintendo', 'kind': 'games'}


def read_shop(url):
    special = parse_nintendo(url)
    if special:
        return special
    body, charset, final = fetch(url)
    return parse_page(body.decode(charset, 'replace'), final)
