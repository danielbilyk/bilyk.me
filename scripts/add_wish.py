#!/usr/bin/env python3
"""Add a wish, or update the one with the same link.

    python3 scripts/add_wish.py https://shop.example/thing [--title …] [--price "€59.99"] [--picture URL-or-file]
                                [--kind things|vinyl|games|experiences] [--note …]

In GitHub Actions the same fields come from the issue form, in ISSUE_BODY. Prints what happened, for a
person. Exits with 2 when something has to be filled in by hand. Needs Pillow.
"""
import argparse
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

from PIL import Image, ImageOps

from build import KINDS, ROOT, build_site, price_label
from html_tools import safe_url
from wish_parser import Blocked, clean_link, fetch, guess_kind, parse_price, read_shop, shop_name

DATA = ROOT / 'data/wishlist.json'
MANIFEST = ROOT / 'static/optimized/manifest.json'
PICTURES = 'static/sources/wishlist'


class Missing(Exception):
    """A person has to fill something in."""


def read_issue(body):
    """GitHub renders a form as '### Label', blank line, answer."""
    parts = re.split(r'^### (.+)$', body.replace('\r\n', '\n'), flags=re.M)[1:]
    texts = {label.strip().lower(): '' if text.strip().startswith('_No response_') else text.strip() for label, text in zip(parts[::2], parts[1::2])}
    # Everything but the picture is a single line. Apps like to sign an issue at the end.
    answers = {label: text.split('\n')[0].strip() for label, text in texts.items()}
    picture = re.search(r'https?://[^\s"\')>]+', texts.get('picture', ''))
    kinds = {label.lower(): key for key, label in KINDS.items()}
    return {'link': answers.get('link', ''), 'title': answers.get('title', ''), 'price': answers.get('price', ''),
            'picture': picture[0] if picture else '', 'note': answers.get('note', ''), 'kind': kinds.get(answers.get('kind', '').lower(), '')}


def slug(title, taken):
    ascii_title = unicodedata.normalize('NFKD', title).encode('ascii', 'ignore').decode().lower()
    base = '-'.join(re.findall('[a-z0-9]+', ascii_title)[:5])[:40].strip('-') or 'wish'
    return next(name for name in [base, *(f'{base}-{number}' for number in range(2, 999))] if name not in taken)


def open_picture(address):
    path = ROOT / address
    data = path.read_bytes() if not re.match('https?:', address) and path.is_file() else fetch(address, 'image/*')[0]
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
    old = next((wish for wish in wishes if link and wish.get('link') and clean_link(wish['link']) == link), None)
    page, trouble = {}, ''
    # What a person typed always wins; the shop fills the gaps.
    if link and not (fields['title'] and fields['price'] and fields['picture']):
        try:
            page = read_shop(link)
        except (Blocked, ValueError, KeyError, LookupError) as error:
            trouble = f'The shop {error}.' if isinstance(error, Blocked) else 'I could not make sense of the shop page.'
    title = fields['title'] or (old or {}).get('title') or page.get('title', '')
    price, currency = parse_price(fields['price']) if fields['price'] else (page.get('price'), page.get('currency'))
    if fields['price'] and not price:
        raise Missing(f'I could not read the price “{fields["price"]}”. Something like €59.99 works.')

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
    lacking = [name for name, value in (('Title', title), ('Picture', picture or old)) if not value]
    if lacking:
        raise Missing(f'{trouble or "The page does not say everything."} Please fill in **{" and ".join(lacking)}**.'
                      + ('' if price else ' Price too, if there is one.'))

    wish = old if old is not None else {'id': slug(title, {wish['id'] for wish in wishes})}
    wish.update({key: value for key, value in {
        'title': title, 'kind': fields['kind'] or wish.get('kind') or page.get('kind') or guess_kind(link, title),
        'note': fields['note'] or wish.get('note'), 'price': price or wish.get('price'), 'currency': currency or wish.get('currency'),
        'shop': wish.get('shop') or page.get('shop'), 'link': link}.items() if value})
    if link and not wish.get('shop'):
        wish['shop'] = shop_name(link)
    if picture:
        picture.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
        target = f'{PICTURES}/{wish["id"]}.webp'
        previous = ROOT / wish.get('image', '').lstrip('/') if wish.get('image') else None
        (ROOT / PICTURES).mkdir(parents=True, exist_ok=True)
        picture.save(ROOT / target, 'WEBP', quality=90, method=6)
        if previous and previous != ROOT / target:
            previous.unlink(missing_ok=True)
        for key in ('crop', 'mat'):
            wish.pop(key, None)
        wish.update({'image': '/' + target, **framing(picture)})
    if old is None:
        wishes.insert(0, wish)
    save(wishes)
    if picture:
        before = json.loads(MANIFEST.read_text())
        subprocess.run([sys.executable, str(ROOT / 'scripts/prepare_media.py'), f'wish-{wish["id"]}-'], check=True, stdout=sys.stderr)
        after = json.loads(MANIFEST.read_text())
        for key, path in before.items():
            if after.get(key) != path:
                (ROOT / path.lstrip('/')).unlink(missing_ok=True)
    build_site()
    return wish, old is not None, 'The shop says it is sold out.' if page.get('sold_out') else trouble


def save(wishes):
    text = json.dumps(wishes, ensure_ascii=False, indent=2)
    text = re.sub(r'\[\s+([^\[\]{}]+?)\s+\]', lambda found: '[' + re.sub(r'\s*\n\s*', ' ', found[1]) + ']', text)
    DATA.write_text(text + '\n')


def main():
    if 'ISSUE_BODY' in os.environ:
        fields = read_issue(os.environ['ISSUE_BODY'])
    else:
        parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
        parser.add_argument('link', nargs='?', default='')
        for name in ('title', 'price', 'picture', 'note'):
            parser.add_argument('--' + name, default='')
        parser.add_argument('--kind', default='', choices=['', *KINDS])
        fields = vars(parser.parse_args())
    try:
        wish, updated, trouble = add(fields)
    except (Missing, ValueError) as error:
        print(error)
        return 2
    facts = ' · '.join(filter(None, [price_label(wish), wish.get('shop'), KINDS[wish['kind']]]))
    print(f'{"Updated" if updated else "Added"}: `{wish["title"].replace("`", "")}` ({facts})')
    if trouble:
        print(f'\n{trouble}')
    if not wish.get('price') and wish.get('link'):
        print('\nNo price on the page. Add one with a new wish for the same link: it updates this one.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
