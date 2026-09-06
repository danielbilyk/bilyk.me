#!/usr/bin/env python3
"""Read-only route, privacy, header and range checks against a running local site."""
import argparse
from pathlib import Path
import json
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import Request, build_opener, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parents[1]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default='http://localhost:8000')
    args = parser.parse_args()
    opener = build_opener(NoRedirect)
    media = json.loads((ROOT/'static/optimized/manifest.json').read_text())
    cases = [('/', 200), ('/projects', 200), ('/work', 200), ('/say-hi', 200), ('/work/cv.pdf', 200)]
    cases += [('/projects/'+p['id'], 200) for p in json.loads((ROOT/'projects.json').read_text())]
    cases += [(path, (403,404)) for path in ('/.git/HEAD','/.git/config','/.git/index','/%2egit/HEAD','/.htaccess','/data/cv.json','/scripts/build.py','/static/sources/transponster.png','/not-a-page')]
    for path, expected in cases:
        try: response=opener.open(Request(args.base+path, method='HEAD'), timeout=10)
        except HTTPError as error: response=error
        with response:
            allowed=expected if isinstance(expected,tuple) else (expected,)
            assert response.status in allowed, (path,response.status,allowed)
            assert response.headers.get('Content-Security-Policy'), path
            assert response.headers.get('X-Content-Type-Options')=='nosniff', path
    redirects = [('/index.html?from=test', '/?from=test'), ('/projects.html', '/projects'), ('/projects/editorial.html', '/projects/editorial')]
    for path, destination in redirects:
        try: response=opener.open(Request(args.base+path, method='HEAD'), timeout=10)
        except HTTPError as error: response=error
        with response:
            assert response.status==301, (path,response.status)
            assert urljoin(args.base, response.headers['Location'])==args.base+destination
    with opener.open(Request(args.base+media['hot-pie'],headers={'Range':'bytes=0-99'}),timeout=10) as response:
        assert response.status==206
        assert len(response.read())==100
        assert response.headers['Content-Range'].startswith('bytes 0-99/')
    print(f'Passed {len(cases)} route/security checks, {len(redirects)} canonical redirects and video byte ranges on {args.base}')


if __name__=='__main__': main()
