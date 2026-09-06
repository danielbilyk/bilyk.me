# bilyk.me

A small static site, with dinosaurs. No client-side framework or npm install.

## Run locally

```sh
python3 local.py
```

Open [localhost:8000](http://localhost:8000). The server listens only on loopback and serves the generated `dist/` directory. Source edits are rebuilt on the next request; refresh the browser to see them. Use `python3 local.py --port 8080` for another port.

Python 3.10 or newer is required. Ordinary page/CSS/JS edits need only the standard library. The prepared images and PDF are checked in, so authoring dependencies are optional until you change media or CV data.

## Where to edit

| Content | Source |
| --- | --- |
| Home, Connect, Work layouts | `src/pages/` |
| Shared metadata and navigation | `src/layout.html`, `scripts/build.py` |
| Footer and skater | `src/partials/footer.html` |
| Project titles, stories, links | `projects.json` |
| CV introduction, experience, education, skills | `data/cv.json` |
| Local dinosaur quotes | `data/quotes.json` |
| Styles | `style.css` |
| General interactions and media | `script.js` |
| Project selection and history | `projects.js` |

Root HTML and `projects/*.html` are generated for compatibility with the old checkout. Edit the sources above, then build. Don't edit generated pages by hand.

## Build and test

```sh
python3 scripts/build.py
python3 -m unittest discover -s tests -v
```

The build produces 16 complete HTML pages, including one URL per project, and copies only an explicit allowlist of public files. JavaScript enhances links into an inline article or a native mobile dialog; the routes and descriptions also work without JavaScript. Rich text is sanitized at build time with a small allowlist. Remote quotes are never fetched or interpreted as HTML by a visitor's browser.

## Media and PDF authoring

Install these only when rebuilding images/video or the downloadable CV:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
brew install ffmpeg webp
.venv/bin/python scripts/prepare_media.py
.venv/bin/python scripts/build_cv.py
python3 scripts/build.py
```

On other platforms install `ffmpeg` and `cwebp` through the platform package manager. Original media remain available under `static/`, `projects/` and `static/sources/`; the optimized, content-hashed files and their mapping are under `static/optimized/`.

`data/cv.json` feeds both Work and the PDF. A source hash in `data/cv-pdf.json` makes a stale PDF a build error. After changing CV data, rebuild the PDF and visually check both pages before publishing. Quote provenance is recorded in `data/quotes-source.json`; update the snapshot deliberately and keep attribution.

## Deploy

A push to `main` is a deploy. `.github/workflows/deploy.yml` runs the tests, then asks the server to publish that commit: it builds the site from a clean export and syncs `dist/` into the document root. Nothing from the source checkout is ever served. To roll back, re-run an older "Deploy" run in GitHub Actions.

The included `.htaccess` handles clean URLs, blocks private paths and directory listing, sets a restrictive CSP, and caches files with content hashes for a year. Apache needs `mod_rewrite`, `mod_headers`, `mod_mime`, `mod_dir`, and `AllowOverride All` for the public directory. Hashed assets of earlier releases stay on the server, so an already-open page can still load its media.

## Local validation, September 2026

- All six static tests pass. Python and Apache each pass 26 route/security checks, three canonical redirect checks, and a video byte-range check.
- Static tests cover safe rich text/URLs, no-JavaScript project routes, deferred media, public output boundaries, asset references and repeatable builds.
- Browser checks cover keyboard selection, native dialog focus, Back/Forward/Escape, video playback and 320/390 px layouts.
- Selecting a project near the bottom of the desktop list reveals the new article's heading; resizing an open mobile dialog restores the desktop article. The final browser check reported no console warnings or errors.
- PDF is generated from the shared CV source and visually checked after rendering.
- The optional live-server check is `python3 scripts/check_http.py`; it defaults to localhost:8000. Pass `--base http://localhost:8001` to check an Apache instance too.

File-size results (decimal units, before HTTP compression):

| Resource | Before | After |
| --- | --- | --- |
| Project media collection | 43.29 MB plus the remote Transponster cover | 2.41 MB including all largest covers, video and its poster; loaded only when selected |
| Hot Pie animation | 29.53 MB GIF | 1.79 MB MP4, about 16.5 times smaller |
| Work photo | 1.59 MB | 11.9 KB at 480 px |
| Downloadable CV | 1.87 MB | 133.1 KB, two pages |

The unselected Projects page plus its HTML, scripts, stylesheet, icons, avatar variants, static footer poster and animated neck totals at most 154 KB of file bytes. Scrolling to the footer can load another 167 KB for the skater animation; using the quote button loads the local quote snapshot. This is an asset-size calculation, not a measured LCP/INP/CLS or a promise of a tenfold speedup on every device.
