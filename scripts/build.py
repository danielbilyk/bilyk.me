#!/usr/bin/env python3
"""Build a static site using only Python's standard library.

Generated root HTML is kept compatible with existing checkouts. Publish dist/
only: its explicit asset allowlist never includes source files or .git.
"""
from pathlib import Path
from html import escape
import hashlib
import json
import re

from html_tools import rich_text, safe_url

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / 'dist'
SITE_DESCRIPTION = "I like doing things. Here is a collection of some of the things I've done."
CSP = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; media-src 'self'; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"

# Wishlist filters. A new kind also needs its line in style.css.
KINDS = {'things': 'Things', 'vinyl': 'Vinyl', 'games': 'Games & apps', 'experiences': 'Experiences'}
BUDGET = 50
SYMBOLS = {'EUR': '€', 'USD': '$', 'GBP': '£', 'UAH': '₴', 'JPY': '¥'}
ROUGHLY_IN_EUROS = {'EUR': 1, 'USD': .9, 'GBP': 1.15, 'UAH': .02}  # Good enough to tell a small present from a big one.

# The page for adding wishes talks to GitHub and shows pictures from shops. .htaccess says the same.
WISH_CSP = CSP.replace("img-src 'self'", "img-src 'self' https: data: blob:").replace("connect-src 'self'", "connect-src 'self' https://api.github.com")
WISH_KEY_URL = 'https://github.com/settings/personal-access-tokens/new?name=bilyk.me%2Fwishlist&description=Lets+the+wishlist+page+start+its+workflow&target_name=danielbilyk&expires_in=366&actions=write'


def price_label(wish):
    if not wish.get('price'):
        return ''
    amount = f'{wish["price"]:,.2f}'.removesuffix('.00')
    return SYMBOLS.get(wish['currency'], wish['currency'] + ' ') + amount


def read_json(path):
    return json.loads((ROOT / path).read_text())


def fill(template, values):
    def substitute(match):
        name = match.group(1)
        if name not in values:
            raise ValueError(f'Unknown template field: {name}')
        return str(values[name])
    return re.sub(r'\{\{([A-Z_]+)\}\}', substitute, template)


def plain(value):
    from html.parser import HTMLParser
    class Text(HTMLParser):
        def __init__(self):
            super().__init__(); self.parts = []
        def handle_data(self, data):
            self.parts.append(data)
    parser = Text(); parser.feed(value)
    return ' '.join(''.join(parser.parts).split())


def cv_sections(cv):
    output = ['<div id="cv-content">']
    for section in cv['sections']:
        extra = ' pdf-only' if section.get('pdf_only') else ''
        output.append(f'<section class="cv-section{extra}"><h2>{escape(section["title"])}</h2>')
        for item in section['items']:
            output.append('<div class="cv-item">')
            if item['title']:
                output.append(f'<h3>{escape(item["title"])}</h3>')
            if item['date']:
                output.append(f'<p class="sub-info">{escape(item["date"])}</p>')
            if item['points']:
                output.append('<ul>' + ''.join(f'<li>{rich_text(point)}</li>' for point in item['points']) + '</ul>')
            output.append('</div>')
        output.append('</section>')
    return '\n'.join(output) + '</div>'


def build_site():
    media = read_json('static/optimized/manifest.json')
    projects = read_json('projects.json')
    cv = read_json('data/cv.json')
    wishes = read_json('data/wishlist.json')
    ids = [p['id'] for p in projects]
    if len(set(ids)) != len(ids) or any(not re.fullmatch('[a-z0-9]+(?:-[a-z0-9]+)*', key) for key in ids):
        raise ValueError('Project IDs must be unique URL slugs.')
    for project in projects:
        if project.get('link'):
            safe_url(project['link'])
    # Fail instead of quietly shipping a CV whose PDF disagrees with the page.
    cv_hash = hashlib.sha256((ROOT / 'data/cv.json').read_bytes()).hexdigest()
    pdf_meta = ROOT / 'data/cv-pdf.json'
    if not pdf_meta.exists() or json.loads(pdf_meta.read_text()).get('source_sha256') != cv_hash:
        raise ValueError('CV PDF needs rebuilding: python3 scripts/build_cv.py')
    DIST.mkdir(exist_ok=True)
    old_files = []
    old_manifest = DIST / '.build-manifest.json'
    if old_manifest.exists():
        old_files = json.loads(old_manifest.read_text())['files']
    files = set()

    def write(path, content):
        target = DIST / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, str):
            content = content.encode()
        if not target.exists() or target.read_bytes() != content:
            target.write_bytes(content)
        files.add(path)

    def copy(path):
        write(path, (ROOT / path).read_bytes())

    def asset(path):
        data = (ROOT / path).read_bytes()
        source = Path(path)
        digest = hashlib.sha256(data).hexdigest()[:12]
        name = f'{source.stem}.{digest}{source.suffix}'
        target = f'static/site/{name}'
        write(target, data)
        # Root generated pages work too, without serving any development files.
        local = ROOT / target
        local.parent.mkdir(parents=True, exist_ok=True)
        if not local.exists() or local.read_bytes() != data:
            local.write_bytes(data)
        return '/' + target

    for value in media.values():
        copy(value.lstrip('/'))
    common = {
        'STYLESHEET': asset('style.css'), 'SCRIPT': asset('script.js'),
        'FAVICON': asset('static/favicon/dino-favicon-96x96.png'),
        'TOUCH_ICON': asset('static/favicon/dino-apple-touch-icon.png'),
        'QUOTES': asset('data/quotes.json'),
        'SOCIAL_IMAGE': media['dino-avatar-180'],
        'SKATER': media['dino-skating'], 'SKATER_STILL': media['dino-skating-still'],
        'NECK': media['dino-neck'], 'NECK_STILL': media['dino-neck-still'],
    }
    footer = fill((ROOT / 'src/partials/footer.html').read_text(), common)
    layout = (ROOT / 'src/layout.html').read_text()

    def avatar(command=False):
        prefix = 'command' if command else 'dino-avatar'
        return f'''<span class="dino-quote-anchor">
<button class="dino-button" type="button" aria-label="A little wisdom from a dinosaur" aria-expanded="false" aria-controls="dino-quote" data-quote-button>
<img class="dino-userpic" src="{media[prefix + '-120']}" srcset="{media[prefix + '-120']} 2x, {media[prefix + '-180']} 3x" width="60" height="60" alt="{'The Command key' if command else 'Dinosaur mascot'}"></button>
<span class="dino-tooltip" id="dino-quote" role="status" hidden><span class="quote-text"></span><a class="quote-source" target="_blank" rel="noopener noreferrer"></a></span></span>'''

    # Pages name the original icon; visitors get a small one that caches for a year.
    def icon(match):
        return media.get(f'icon-{match[1]}') or asset(match[0].lstrip('/'))

    def project_card(project, lazy=True):
        key = project['id']; title = escape(project['title'])
        attributes = 'data-src' if lazy else 'src'
        if key == 'hot-pie':
            picture = f'''<video class="project-video" loop muted playsinline disablepictureinpicture disableremoteplayback preload="none" poster="{media['hot-pie-still']}" data-autoplay="true" data-src="{media['hot-pie']}" role="img" aria-label="Hot Pie Miami birthday quest" tabindex="-1" width="420" height="420"><source {attributes}="{media['hot-pie']}" type="video/mp4"></video>'''
        else:
            srcset = 'data-srcset' if lazy else 'srcset'
            picture = f'''<img {attributes}="{media[f'project-{key}-800']}" {srcset}="{media[f'project-{key}-400']} 400w, {media[f'project-{key}-800']} 800w" sizes="(max-width: 768px) calc(100vw - 48px), 480px" alt="{title} project image" width="800" height="800" decoding="async">'''
        subtitle = f'<p class="project-subtitle">{escape(project["subtitle"])}</p>' if project.get('subtitle') else ''
        link = f'<a class="project-external hover-link" href="{escape(safe_url(project["link"]), quote=True)}" target="_blank" rel="noopener noreferrer">View project <span aria-hidden="true">↗</span><span class="sr-only"> (opens in a new tab)</span></a>' if project.get('link') else ''
        return f'''<article class="project-content" data-project="{key}">
<a class="project-back-fallback" href="/projects">← Projects</a>
<div class="project-heading"><h2 id="selected-project-title">{title}</h2>{subtitle}<p class="project-year">{escape(project['year'])}</p></div>
<div class="project-image">{picture}<span class="media-error" hidden>Image unavailable. The story is still here.</span></div>
<div class="project-description">{rich_text(project['description'])}</div>{link}</article>'''

    project_script = asset('projects.js')
    project_source = (ROOT / 'src/pages/projects.html').read_text()

    def page(path, title, description, content, active, body_class='', extra_head=''):
        nav = []
        for href, label in [('/', 'Home'), ('/projects', 'Projects'), ('/work', 'Work'), ('/say-hi', 'Connect')]:
            current = ' aria-current="page"' if href == active else ''
            nav.append(f'<a class="nav-link" href="{href}"{current}>{label}</a>')
        values = {**common, 'TITLE': escape(title, quote=True), 'DESCRIPTION': escape(description, quote=True),
                  'PATH': path, 'PAGE_HEAD': extra_head, 'BODY_CLASS': body_class,
                  'NAVIGATION': '\n'.join(nav), 'CONTENT': content, 'FOOTER': footer}
        html = fill(layout, values)
        filename = 'index.html' if path == '/' else path.strip('/') + '.html'
        write(filename, html)
        target = ROOT / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.read_text() != html:
            target.write_text(html)

    for selected in [None, *projects]:
        entries = []
        for project in projects:
            key = project['id']
            current = ' aria-current="true"' if selected and key == selected['id'] else ''
            title = escape(project['title'])
            if project.get('subtitle'):
                title += f' <span class="project-list-subtitle">({escape(project["subtitle"])})</span>'
            entries.append(f'''<li><a class="project-item" href="/projects/{key}" data-project-link="{key}" aria-labelledby="name-{key}"{current}>
<span class="project-list-heading"><span class="project-title" id="name-{key}">{title}</span><span class="project-year">{escape(project['year'])}</span></span>
<span class="project-summary">{rich_text(project['summary'])}</span></a></li>''')
        templates = '\n'.join(f'<template data-project-template="{p["id"]}" data-title="{escape(p["title"], quote=True)}" data-description="{escape(plain(p["summary"]), quote=True)}">{project_card(p)}</template>' for p in projects)
        content = fill(project_source, {**common, 'AVATAR': avatar(True), 'PROJECT_LIST': '\n'.join(entries),
                       'EMPTY_HIDDEN': 'hidden' if selected else '', 'SELECTED_PROJECT': project_card(selected, False) if selected else '', 'PROJECT_TEMPLATES': templates})
        path = f'/projects/{selected["id"]}' if selected else '/projects'
        title = f'{selected["title"]} — Daniel Bilyk' if selected else 'Projects — Daniel Bilyk'
        description = plain(selected['summary']) if selected else SITE_DESCRIPTION
        page(path, title, description, content, '/projects', 'projects-page has-project' if selected else 'projects-page', f'<script src="{project_script}" type="module"></script>')

    photo = f'''<button class="hero-cv-image" type="button" aria-label="See a somewhat less professional photo" aria-pressed="false" data-photo-button>
<img class="cv-photo" src="{media['cv-photo-300']}" srcset="{media['cv-photo-300']} 300w, {media['cv-photo-480']} 480w" sizes="150px" width="150" height="150" alt="Daniel Bilyk">
<video class="cv-photo-alternate" loop muted playsinline preload="none" poster="{media['cv-alternate-still']}" data-src="{media['cv-alternate']}" width="480" height="480" aria-hidden="true"></video></button>'''
    for name, path, title, description, body_class in [
        ('index', '/', 'Daniel Bilyk', 'Long being. Product manager, CTO, and a person who likes doing things.', ''),
        ('say-hi', '/say-hi', 'Say hi — Daniel Bilyk', 'Come say hi on the internet!', 'say-hi-page'),
        ('work', '/work', 'Work — Daniel Bilyk', cv['intro'], 'work-page')]:
        values = {'AVATAR': avatar(), 'CV_PHOTO': photo, 'CV_INTRO': escape(cv['intro']),
                  'CV_SKILLS': escape(cv['skills']), 'CV_SECTIONS': cv_sections(cv)}
        content = fill((ROOT / f'src/pages/{name}.html').read_text(), values)
        content = re.sub(r'/static/contact/([\w-]+)\.(\w+)', icon, content)
        if name == 'say-hi':
            content = content.replace('<h2 class="vibe-check-header">Vibe check</h2>', f'<h2 class="vibe-check-header">Vibe check <img class="vibe-nails" src="{media["nails-still"]}" data-motion-src="{media["nails"]}" data-motion-hover width="48" height="48" alt="" loading="lazy"></h2>')
        page(path, title, description, content, path, body_class)

    def is_small(item):
        return 0 < item.get('price', 0) * ROUGHLY_IN_EUROS.get(item.get('currency'), 1000) < BUDGET

    # Radio buttons and CSS do the filtering, so it works at once and without JavaScript.
    def kinds(first, label):
        return ''.join(f'<label><input type="radio" name="kind" value="{key}"{" checked" if key == first else ""}><span>{escape(text)}</span></label>'
                       for key, text in {first: label, **KINDS}.items())

    options = kinds('all', 'All') + f'<label class="wish-budget"><input type="checkbox" name="small"><span>Under €{BUDGET}</span></label>'
    # CSS cannot count, so the build says which combinations come out empty.
    nothing = ''.join(f'<li class="wish-nothing" data-kind="{key}" data-small>Nothing under €{BUDGET} here.</li>'
                      for key in KINDS if not any(item['kind'] == key and is_small(item) for item in wishes))

    def wish(item, place):
        small, large = media[f'wish-{item["id"]}-320'], media[f'wish-{item["id"]}-480']
        language = ' lang="uk"' if re.search('[а-яіїєґ]', item['title'], re.I) else ''
        facts = ' · '.join(escape(fact) for fact in (price_label(item), item.get('shop')) if fact)
        loading = ' fetchpriority="high"' if place < 2 else ' loading="lazy"' if place > 5 else ''
        group = f' data-kind="{item["kind"]}"' + (' data-small' if is_small(item) else '')
        body = f'''<span class="wish-image"><img src="{small}" srcset="{small} 320w, {large} 480w" sizes="(max-width: 600px) calc(50vw - 24px), 230px" width="320" height="320" alt=""{loading} decoding="async"></span>
<span class="wish-title"{language}>{escape(item['title'])}</span>'''
        if facts:
            body += f'\n<span class="wish-facts">{facts}</span>'
        if item.get('note'):
            body += f'\n<span class="wish-note">{escape(item["note"])}</span>'
        if not item.get('link'):
            return f'<li{group}><div class="wish">{body}</div></li>'
        href = escape(safe_url(item['link']), quote=True)
        return f'<li{group}><a class="wish" href="{href}" target="_blank" rel="noopener noreferrer">{body}<span class="sr-only"> (opens in a new tab)</span></a></li>'

    # For those who have the link: no menu entry, no sitemap, no search engines.
    content = fill((ROOT / 'src/pages/wishlist.html').read_text(), {
        'AVATAR': avatar(), 'WISHES': '\n'.join(wish(item, index) for index, item in enumerate(wishes)) + nothing,
        'OPTIONS': options})
    page('/wishlist', 'Wishlist — Daniel Bilyk', "Things I'd be very happy to get.", content, None, 'wishlist-page',
         '<meta name="robots" content="noindex">')
    bookmark = 'javascript:' + re.sub(r'\s*\n\s*', ' ', (ROOT / 'scripts/wish_bookmarklet.js').read_text().strip())
    known = {'wishes': wishes, 'pictures': {key: path for key, path in media.items() if re.fullmatch(r'wish-.+-320', key)}}
    content = fill((ROOT / 'src/pages/wishlist-add.html').read_text(), {
        'KNOWN': json.dumps(known, ensure_ascii=False).replace('<', '\\u003c'),
        'AVATAR': avatar(), 'OPTIONS': kinds('', 'Guess'), 'KEY_URL': escape(WISH_KEY_URL, quote=True), 'BOOKMARK': escape(bookmark)})
    page('/wishlist/add', 'Add a wish — Daniel Bilyk', 'Only of use to Daniel.', content, None, 'wish-add-page',
         f'<meta name="robots" content="noindex"><script src="{asset("wishes.js")}" type="module"></script>')
    copy('static/CV-Bilyk-Daniel.pdf')
    copy('.htaccess')
    write('404.html', '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Page not found — Daniel Bilyk</title><link rel="stylesheet" href="' + common['STYLESHEET'] + '"><main class="container"><h1>Nothing here. Yet.</h1><p>Even the dinosaur couldn’t find this page.</p><p><a href="/">Back home</a></p></main></html>')
    # Chromium renders the page behind a hovered link in advance. Project links are excluded:
    # they open in place.
    write('speculation-rules.json', json.dumps({'prerender': [{'eagerness': 'moderate', 'where': {'and': [
        {'href_matches': '/*'}, {'not': {'href_matches': '/static/*'}}, {'not': {'href_matches': '/work/cv.pdf'}},
        {'not': {'selector_matches': '[data-project-link], .project-back-fallback, [download]'}}]}}]}) + '\n')
    write('robots.txt', 'User-agent: *\nAllow: /\nSitemap: https://bilyk.me/sitemap.xml\n')
    paths = ['/', '/projects', '/work', '/say-hi', *['/projects/' + p['id'] for p in projects]]
    write('sitemap.xml', '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + ''.join(f'<url><loc>https://bilyk.me{path}</loc></url>' for path in paths) + '</urlset>\n')
    for stale in set(old_files) - files:
        path = (DIST / stale).resolve()
        if path.is_relative_to(DIST.resolve()) and path.is_file():
            path.unlink()
    old_manifest.write_text(json.dumps({'files': sorted(files), 'cv_source_sha256': cv_hash}, indent=2) + '\n')
    return len(paths) + 2, len(files)


if __name__ == '__main__':
    pages, files = build_site()
    print(f'Built {pages} pages and {files} public files in {DIST}')
