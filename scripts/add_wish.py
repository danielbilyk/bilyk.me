#!/usr/bin/env python3
"""Add a wish, or change one. The same link again updates the wish it belongs to.

    python3 scripts/add_wish.py https://shop.example/thing [--title …] [--price "€59.99"] [--picture URL-or-file]
                                [--kind things|vinyl|games|experiences] [--note …]

bilyk.me/wishlist/add sends the same fields as JSON, in WISH, plus "id" to change a wish exactly as given and
"remove" to delete it. Exits with 2 when something has to be filled in by hand. Needs Pillow.
"""
import argparse
import base64
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

try:
    from PIL import Image, ImageOps
except ImportError:  # Only needed for pictures.
    Image = None

from build import KINDS, ROOT, build_site, price_label
from html_tools import safe_url
from wish_parser import Blocked, clean_link, fetch, guess_kind, parse_price, read_shop, shop_name

DATA = ROOT / 'data/wishlist.json'
MANIFEST = ROOT / 'static/optimized/manifest.json'
PICTURES = 'static/sources/wishlist'
ORDER = ('id', 'title', 'kind', 'note', 'price', 'currency', 'shop', 'link', 'image', 'crop', 'mat')


class Missing(Exception):
    """A person has to fill something in."""


def read_request(text):
    """What the page sent. Everything is text except the flag."""
    given = json.loads(text)
    fields = {key: str(given.get(key) or '').strip() for key in ('id', 'link', 'title', 'price', 'picture', 'note', 'kind')}
    if fields['kind'] not in KINDS:
        fields['kind'] = ''
    if fields['picture'] and not re.match(r'https?://|data:image/', fields['picture']):
        fields['picture'] = ''
    return fields | {'remove': given.get('remove') is True}


def slug(title, taken):
    ascii_title = unicodedata.normalize('NFKD', title).encode('ascii', 'ignore').decode().lower()
    base = '-'.join(re.findall('[a-z0-9]+', ascii_title)[:5])[:40].strip('-') or 'wish'
    return next(name for name in [base, *(f'{base}-{number}' for number in range(2, 999))] if name not in taken)


def open_picture(address):
    if address.startswith('data:'):
        data = base64.b64decode(address.partition(',')[2])
    elif re.match('https?:', address):
        data = fetch(address, 'image/*')[0]
    else:
        data = (ROOT / address).read_bytes()
    try:
        picture = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
        if 'A' in picture.getbands() or 'transparency' in picture.info:
            picture = Image.alpha_composite(Image.new('RGBA', picture.size, 'white'), picture.convert('RGBA'))
        return picture.convert('RGB')
    except (OSError, ValueError, Image.DecompressionBombError):
        raise Blocked('is not a picture I can open') from None


def framing(picture):
    """Decide what the square tile shows, the way a person would: products whole, photographs cropped."""
    width, height = picture.size
    small = picture.resize((64, 64))
    edge = [small.getpixel((x, y)) for x in range(64) for y in range(64) if x in (0, 63) or y in (0, 63)]
    white = sum(min(pixel) > 238 for pixel in edge) / len(edge)
    black = sum(max(pixel) < 24 for pixel in edge) / len(edge)
    ratio = width / height
    if .9 <= ratio <= 1.12:
        return {}
    if black > .85:
        return {'mat': ['black', 0]}
    if white > .85:
        return {'mat': ['white', .05]}
    # Covers and boxes carry a title at the top, so tall pictures stay whole.
    return {'mat': ['white', .09]} if ratio < 1 else {}


def add(fields):
    wishes = json.loads(DATA.read_text())
    link = clean_link(safe_url(fields['link'])) if fields['link'] else ''
    if fields.get('id'):
        return change(wishes, fields, link)
    old = next((wish for wish in wishes if link and wish.get('link') and clean_link(wish['link']) == link), None)
    page, trouble = {}, ''
    # What a person typed always wins; the shop fills the gaps.
    if link and not (fields['title'] and fields['price'] and fields['picture']):
        try:
            page = read_shop(link)
        except (Blocked, ValueError, KeyError, LookupError) as error:
            trouble = f'The shop {error}.' if isinstance(error, Blocked) else 'I could not make sense of the shop page.'
    title = fields['title'] or (old or {}).get('title') or page.get('title', '')
    price, currency = typed_price(fields) if fields['price'] else (page.get('price'), page.get('currency'))

    picture = None
    for address in [fields['picture']] if fields['picture'] else [] if old else page.get('pictures', []):
        try:
            picture = open_picture(address)
        except Blocked as error:
            trouble = trouble or f'The picture {error}.'
            continue
        if min(picture.size) >= 200:
            break
        picture, trouble = None, trouble or 'The picture is too small.'
    lacking = [name for name, value in (('title', title), ('picture', picture or old)) if not value]
    if lacking:
        raise Missing(f'{trouble or "The page does not say everything."} Please add the {" and the ".join(lacking)}'
                      + ('.' if price else ', and the price if there is one.'))

    wish = old if old is not None else {'id': slug(title, {wish['id'] for wish in wishes})}
    wish.update({key: value for key, value in {
        'title': title, 'kind': fields['kind'] or wish.get('kind') or page.get('kind') or guess_kind(link, title),
        'note': fields['note'] or wish.get('note'), 'price': price or wish.get('price'), 'currency': currency or wish.get('currency'),
        'shop': wish.get('shop') or page.get('shop'), 'link': link}.items() if value})
    if link and not wish.get('shop'):
        wish['shop'] = shop_name(link)
    if old is None:
        wishes.insert(0, wish)
    finish(wishes, wish, picture)
    return wish, 'Updated' if old is not None else 'Added', 'The shop says it is sold out.' if page.get('sold_out') else trouble


def typed_price(fields):
    if not fields['price']:
        return None, None
    price, currency = parse_price(fields['price'])
    if not price:
        raise Missing(f'I could not read the price “{fields["price"]}”. Something like €59.99 works.')
    return price, currency


def change(wishes, fields, link):
    """Exactly what the form shows: an emptied field empties the wish."""
    wish = next((wish for wish in wishes if wish['id'] == fields['id']), None)
    if wish is None:
        raise Missing('This wish is not on the list any more.')
    if fields.get('remove'):
        wishes.remove(wish)
        remove_picture(wish)
        save(wishes)
        build_site()
        return wish, 'Removed', ''
    if not fields['title']:
        raise Missing('It needs a title.')
    price, currency = typed_price(fields)
    picture = None
    if fields['picture']:
        try:
            picture = open_picture(fields['picture'])
        except Blocked as error:
            raise Missing(f'The picture {error}.') from None
    shop = wish.get('shop') if link and link == clean_link(wish.get('link', '')) else link and shop_name(link)
    wish.update({'title': fields['title'], 'kind': fields['kind'] or wish['kind'], 'note': fields['note'], 'price': price,
                 'currency': currency, 'shop': shop, 'link': link})
    finish(wishes, wish, picture)
    return wish, 'Updated', ''


def finish(wishes, wish, picture):
    """Store the wish, and its picture if there is a new one."""
    if picture:
        picture.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
        remove_picture(wish)
        target = f'{PICTURES}/{wish["id"]}.webp'
        (ROOT / PICTURES).mkdir(parents=True, exist_ok=True)
        picture.save(ROOT / target, 'WEBP', quality=90, method=6)
        for key in ('crop', 'mat'):
            wish.pop(key, None)
        wish.update({'image': '/' + target, **framing(picture)})
    ordered = {key: wish[key] for key in ORDER if wish.get(key)}
    if ordered.get('price') == int(ordered.get('price', .5)):
        ordered['price'] = int(ordered['price'])
    wish.clear()
    wish.update(ordered)
    save(wishes)
    if picture:
        subprocess.run([sys.executable, str(ROOT / 'scripts/prepare_media.py'), f'wish-{wish["id"]}-'], check=True, stdout=sys.stderr)
    build_site()


def remove_picture(wish):
    media = json.loads(MANIFEST.read_text())
    tiles = [media.pop(key) for key in list(media) if re.fullmatch(f'wish-{re.escape(wish["id"])}-\\d+', key)]
    for path in [*tiles, *filter(None, [wish.get('image')])]:
        (ROOT / path.lstrip('/')).unlink(missing_ok=True)
    MANIFEST.write_text(json.dumps(media, indent=2) + '\n')


def save(wishes):
    text = json.dumps(wishes, ensure_ascii=False, indent=2)
    text = re.sub(r'\[\s+([^\[\]{}]+?)\s+\]', lambda found: '[' + re.sub(r'\s*\n\s*', ' ', found[1]) + ']', text)
    DATA.write_text(text + '\n')


def tell(**answer):
    """GitHub keeps this with the run, where the page can read it."""
    text = json.dumps(answer, ensure_ascii=False).replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
    print(f'::notice title=wish::{text}')


def main():
    requested = 'WISH' in os.environ
    if requested:
        fields = read_request(os.environ['WISH'])
    else:
        parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
        parser.add_argument('link', nargs='?', default='')
        for name in ('title', 'price', 'picture', 'note'):
            parser.add_argument('--' + name, default='')
        parser.add_argument('--kind', default='', choices=['', *KINDS])
        fields = vars(parser.parse_args())
    try:
        wish, done, trouble = add(fields)
    except (Missing, ValueError) as error:
        tell(ask=str(error)) if requested else print(error)
        return 2
    facts = ' · '.join(filter(None, [price_label(wish), wish.get('shop')]))
    if requested:
        tell(id=wish['id'], title=wish['title'], facts=facts, trouble=trouble)
        Path(os.environ['SUMMARY']).write_text(f'Wishlist: {done.lower()} {wish["title"]}\n')
    else:
        print(*filter(None, [f'{done}: {wish["title"]} ({facts})', trouble]), sep='\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
