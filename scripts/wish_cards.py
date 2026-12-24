"""How wishes look on the page. The build and the living wishlist (wish_server.py) share it."""
from html import escape
import re

from html_tools import safe_url

# Filters. A new kind also needs its line in style.css.
KINDS = {'things': 'Things', 'vinyl': 'Vinyl', 'games': 'Games & apps', 'experiences': 'Experiences'}
BUDGET = 50
SYMBOLS = {'EUR': '€', 'USD': '$', 'GBP': '£', 'UAH': '₴', 'JPY': '¥'}
ROUGHLY_IN_EUROS = {'EUR': 1, 'USD': .9, 'GBP': 1.15, 'UAH': .02}  # Good enough to tell a small present from a big one.


def price_label(wish):
    if not wish.get('price'):
        return ''
    amount = f'{wish["price"]:,.2f}'.removesuffix('.00')
    return SYMBOLS.get(wish['currency'], wish['currency'] + ' ') + amount


def is_small(wish):
    return 0 < (wish.get('price') or 0) * ROUGHLY_IN_EUROS.get(wish.get('currency'), 1000) < BUDGET


def kind_options(chosen='', first=None):
    """Radio buttons and CSS do the filtering, so it works at once and without JavaScript."""
    return ''.join(f'<label><input type="radio" name="kind" value="{key}"{" checked" if key == chosen else ""}><span>{escape(label)}</span></label>'
                   for key, label in {**(first or {}), **KINDS}.items())


def cards(wishes, picture, footer=lambda wish: ''):
    """picture(wish, size) gives an address, footer(wish) what goes under the link to the shop."""
    # CSS cannot count, so the page says which combinations come out empty.
    nothing = ''.join(f'<li class="wish-nothing" data-kind="{key}" data-small>Nothing under €{BUDGET} here.</li>'
                      for key in KINDS if not any(wish['kind'] == key and is_small(wish) for wish in wishes))
    return '\n'.join(card(wish, place, picture, footer(wish)) for place, wish in enumerate(wishes)) + nothing


def card(wish, place, picture, footer):
    small, large = picture(wish, 320), picture(wish, 480)
    language = ' lang="uk"' if re.search('[а-яіїєґ]', wish['title'], re.I) else ''
    facts = ' · '.join(escape(fact) for fact in (price_label(wish), wish.get('shop')) if fact)
    loading = ' fetchpriority="high"' if place < 2 else ' loading="lazy"' if place > 5 else ''
    group = f' id="wish-{wish["id"]}" data-kind="{wish["kind"]}"' + (' data-small' if is_small(wish) else '')
    body = f'''<span class="wish-image"><img src="{small}" srcset="{small} 320w, {large} 480w" sizes="(max-width: 600px) calc(50vw - 24px), 230px" width="320" height="320" alt=""{loading} decoding="async"></span>
<span class="wish-title"{language}>{escape(wish['title'])}</span>'''
    if facts:
        body += f'\n<span class="wish-facts">{facts}</span>'
    if wish.get('note'):
        body += f'\n<span class="wish-note">{escape(wish["note"])}</span>'
    if not wish.get('link'):
        return f'<li{group}><div class="wish">{body}</div>{footer}</li>'
    href = escape(safe_url(wish['link']), quote=True)
    return f'<li{group}><a class="wish" href="{href}" target="_blank" rel="noopener noreferrer">{body}<span class="sr-only"> (opens in a new tab)</span></a>{footer}</li>'
