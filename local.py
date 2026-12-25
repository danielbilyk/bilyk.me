#!/usr/bin/env python3
"""Build and serve only public files on http://localhost:8000 (loopback only)."""
import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
import threading
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'scripts'))
from build import build_site, CSP, DIST, WISH_CSP

lock = threading.Lock()
last_signature = None


def source_signature():
    sources = [ROOT/'style.css', ROOT/'script.js', ROOT/'projects.js', ROOT/'wishes.js', ROOT/'wish-edit.js', ROOT/'scripts/wish_bookmarklet.js', ROOT/'projects.json', ROOT/'.htaccess', ROOT/'static/CV-Bilyk-Daniel.pdf']
    sources += list((ROOT/'src').rglob('*.html')) + list((ROOT/'data').glob('*.json'))
    sources += list((ROOT/'scripts').glob('*.py')) + [ROOT/'static/optimized/manifest.json']
    return tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(sources))


def rebuild():
    global last_signature
    signature = source_signature()
    with lock:
        if signature != last_signature:
            pages, _ = build_site()
            last_signature = signature
            print(f'Built {pages} pages. Refresh the browser to see edits.', flush=True)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIST), **kwargs)

    def end_headers(self):
        self.send_header('Content-Security-Policy', WISH_CSP if self.path == '/wishlist/add.html' else CSP)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'strict-origin-when-cross-origin')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def send_head(self):
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        # No directory listing, metadata, traversal, encoded separators or symlinks.
        if any(part.startswith('.') for part in path.split('/') if part) or '\\' in path or '\x00' in path:
            self.send_error(403)
            return None
        if path.endswith('.html'):
            destination = '/' if path == '/index.html' else path[:-5]
            self.send_response(301)
            self.send_header('Location', destination + ('?' + parsed.query if parsed.query else ''))
            self.end_headers()
            return None
        try:
            rebuild()
        except Exception:
            import traceback
            traceback.print_exc()
            self.send_error(500, 'Build failed. See the development terminal.')
            return None
        if path == '/': relative = 'index.html'
        elif path == '/work/cv.pdf': relative = 'static/CV-Bilyk-Daniel.pdf'
        elif path.rstrip('/') == '/projects': relative = 'projects.html'
        elif not Path(path).suffix: relative = path.strip('/') + '.html'
        else: relative = path.lstrip('/')
        file = (DIST / relative).resolve()
        public = set(json.loads((DIST / '.build-manifest.json').read_text())['files']) - {'.htaccess'}
        if not file.is_relative_to(DIST.resolve()) or relative not in public or not file.is_file():
            self.send_error(404)
            return None
        self.path = '/' + relative
        # Video scrubbing needs byte ranges. The standard handler does not provide them.
        if file.suffix == '.mp4' and self.headers.get('Range'):
            match = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers['Range'])
            size = file.stat().st_size
            if not match or not (match[1] or match[2]):
                self.send_error(416)
                return None
            start = int(match[1]) if match[1] else max(0, size-int(match[2]))
            end = min(int(match[2]), size-1) if match[1] and match[2] else size-1
            if start > end or start >= size:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.end_headers()
                return None
            self.send_response(206)
            self.send_header('Content-Type', 'video/mp4')
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.send_header('Content-Length', str(end-start+1))
            self.end_headers()
            stream = file.open('rb'); stream.seek(start)
            self.range_remaining = end-start+1
            return stream
        return super().send_head()

    def copyfile(self, source, output):
        remaining = getattr(self, 'range_remaining', None)
        if remaining is None:
            try: super().copyfile(source, output)
            except (BrokenPipeError, ConnectionResetError): pass
            return
        try:
            while remaining > 0:
                data = source.read(min(65536, remaining))
                if not data: break
                output.write(data); remaining -= len(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    rebuild()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'🦕 http://localhost:{args.port} — serving dist/, never the repository.', flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__ == '__main__':
    main()
