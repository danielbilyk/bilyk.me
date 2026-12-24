from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from html_tools import rich_text, safe_url
from build import WISH_CSP, build_site


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.elements = []; self.template_depth = 0
        self.feed(text)
    def handle_starttag(self, tag, attrs):
        if tag == 'template': self.template_depth += 1
        self.elements.append((tag, dict(attrs), self.template_depth > 0))
    def handle_endtag(self, tag):
        if tag == 'template': self.template_depth -= 1


class StaticSiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build_site()
        cls.projects = json.loads((ROOT/'projects.json').read_text())
        cls.manifest = json.loads((ROOT/'dist/.build-manifest.json').read_text())

    def test_content_cannot_create_executable_html(self):
        content = '<img src=x onerror=alert(1)><svg onload=alert(2)><b onclick="alert(3)">hello</b><script>alert(4)</script>'
        parsed = Page(rich_text(content))
        self.assertEqual([tag for tag, _, _ in parsed.elements], ['b'])
        self.assertFalse(any(key.startswith('on') for _, attrs, _ in parsed.elements for key in attrs))
        for url in ('javascript:alert(1)', 'data:text/html,test', '//evil.example', '/\\evil.example', 'https://safe.example\nattack'):
            with self.subTest(url=url), self.assertRaises(ValueError): safe_url(url)
        with self.assertRaises(ValueError): rich_text('<a href="jav&#x61;script:alert(1)">bad</a>')
        self.assertIn('<em>kept</em>', rich_text('<em>kept</em>'))

    def test_list_and_details_are_available_without_javascript(self):
        page = Page((ROOT/'dist/projects.html').read_text())
        urls = {attrs['href'] for tag, attrs, inert in page.elements if tag == 'a' and not inert and attrs.get('data-project-link')}
        self.assertEqual(urls, {'/projects/'+p['id'] for p in self.projects})
        for project in self.projects:
            html = (ROOT/f'dist/projects/{project["id"]}.html').read_text()
            self.assertIn('id="selected-project-title">'+project['title'], unescape(html), project['id'])
            self.assertIn('has-project', html)
            self.assertIn('href="/projects"', html)

    def test_entry_does_not_request_project_media(self):
        page = Page((ROOT/'dist/projects.html').read_text())
        initial = [attrs.get('src','') for tag, attrs, inert in page.elements if not inert and tag in ('img','video','source')]
        self.assertTrue(initial)
        self.assertFalse(any('project-' in src or 'hot-pie' in src or 'github.com' in src for src in initial))
        scripts = [attrs for tag, attrs, _ in page.elements if tag == 'script']
        self.assertTrue(all(attrs.get('src') for attrs in scripts))
        self.assertFalse(any(key.startswith('on') or key == 'style' for _, attrs, _ in page.elements for key in attrs))

    def test_wishlist_is_complete_and_unlisted(self):
        html = (ROOT/'dist/wishlist.html').read_text()
        page = Page(html)
        links = {attrs.get('href') for tag, attrs, _ in page.elements if tag == 'a'}
        for wish in json.loads((ROOT/'data/wishlist.json').read_text()):
            self.assertIn(wish['title'], unescape(html))
            if wish.get('link'): self.assertIn(wish['link'], links)
        for unlisted in (html, (ROOT/'dist/wishlist/add.html').read_text()): self.assertIn('<meta name="robots" content="noindex">', unlisted)
        self.assertIn(WISH_CSP, (ROOT/'dist/.htaccess').read_text())
        for file in self.manifest['files']:
            if not file.startswith('wishlist') and file.endswith(('.html', '.xml')):
                self.assertNotIn('/wishlist', (ROOT/'dist'/file).read_text(), file)

    def test_public_output_excludes_private_files(self):
        files = self.manifest['files']
        for file in files:
            self.assertFalse(any(segment.startswith('.') for segment in file.split('/')) and file != '.htaccess', file)
            self.assertFalse(file.startswith(('src/', 'scripts/', 'data/', 'tests/', 'venv/', 'static/sources/')), file)
        self.assertNotIn('local.py', files)
        self.assertNotIn('AUDIT-2026-09-06.md', files)

    def test_all_rendered_local_assets_exist(self):
        for file in self.manifest['files']:
            if not file.endswith('.html'): continue
            page = Page((ROOT/'dist'/file).read_text())
            for tag, attrs, _ in page.elements:
                for name in ('src','data-src','poster','data-motion-src','data-quotes-src'):
                    value=attrs.get(name,'')
                    if value.startswith('/'):
                        self.assertTrue((ROOT/'dist'/value.lstrip('/')).is_file(), (file, name, value))
                for name in ('srcset','data-srcset'):
                    for candidate in attrs.get(name,'').split(','):
                        if candidate.strip():
                            value=candidate.strip().split()[0]
                            self.assertTrue((ROOT/'dist'/value.lstrip('/')).is_file(), (file, value))

    def test_visitors_get_cacheable_assets_only(self):
        for file in self.manifest['files']:
            if not file.endswith('.html'): continue
            page = Page((ROOT/'dist'/file).read_text())
            for tag, attrs, _ in page.elements:
                value = attrs.get('src','')
                if value.startswith('/static/'):
                    self.assertRegex(value, r'\.[0-9a-f]{12}\.\w+$', (file, tag))

    def test_prerender_rules_skip_downloads_and_in_place_links(self):
        rules = json.loads((ROOT/'dist/speculation-rules.json').read_text())['prerender'][0]['where']['and']
        self.assertIn({'not': {'href_matches': '/work/cv.pdf'}}, rules)
        self.assertTrue(any('[data-project-link]' in json.dumps(rule) for rule in rules))
        self.assertIn('/speculation-rules.json', (ROOT/'dist/.htaccess').read_text())

    def test_build_is_repeatable(self):
        before={p:(ROOT/'dist'/p).read_bytes() for p in self.manifest['files']}
        build_site()
        after={p:(ROOT/'dist'/p).read_bytes() for p in self.manifest['files']}
        self.assertEqual(before,after)


if __name__ == '__main__': unittest.main()
