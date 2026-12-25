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
| Wishlist (`/wishlist`, unlisted) | `data/wishlist.json` |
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

The build produces 18 complete HTML pages, including one URL per project, and copies only an explicit allowlist of public files. JavaScript enhances links into an inline article or a native mobile dialog; the routes and descriptions also work without JavaScript. Rich text is sanitized at build time with a small allowlist. Remote quotes are never fetched or interpreted as HTML by a visitor's browser.

## Wishlist

`/wishlist` is for people who have the link: it is not in the menu or the sitemap and asks search engines to skip it. Reservations stay on mywishlist.online, so that they stay a surprise. The filters are radio buttons and CSS; the page adds no JavaScript.

**Add, change or remove a wish:** [bilyk.me/wishlist/add](https://bilyk.me/wishlist/add). Paste a link; the *Wish* workflow reads the shop's page, makes the picture, commits to `main` and publishes. The page shows the progress and asks if the shop hides something. It is static: a fine-grained GitHub key, kept in the owner's browser, may only start workflows in this repository (Actions: read and write). To take access away, delete the key on GitHub.

That is how it works while the living wishlist, below, is not running.

### The living wishlist

`scripts/wish_server.py` is a small service (standard library and Pillow) next to Apache. While it runs, `.htaccess` sends `/wishlist` to it: wishes appear on the site the moment they are saved, the owner signs in with a password, and guests reserve presents without an account. The owner sees no reservations while signed in. When the service is not running, Apache serves the static page from the last build.

**Install, repair or update by hand** on the server, as root: `scripts/install_wishlist.sh`. It checks everything first and stops if something is not as expected. `password` sets a new password and signs everybody out; `remove` goes back to the static page and keeps the wishes. Each deploy restarts the service with the new code.

**The data** is in `/var/lib/bilyk-wishlist`, with a copy of the list per day in `history/`. The list follows `data/wishlist.json` until the first change made through the service; after that the file is only the starting point. `/wishlist/list.json` is the current list, without reservations.

**Locally:** `WISHLIST_STATE=/tmp/wishes python3 scripts/wish_server.py password`, then the same without `password`.

**From the shop's page:** some shops turn robots away, and others show a robot in the US their dollar prices. The bookmark at the bottom of that page reads the shop in your own browser and opens the form filled in.

**By hand:** `python3 scripts/add_wish.py <link>` (`--help` for the rest; needs Pillow). To change how a picture is cut, set `crop` or `mat` in `data/wishlist.json` and run `prepare_media.py wish-<id>-`.

| File | What it does |
| --- | --- |
| `scripts/wish_parser.py` | Shop page → title, price, picture. JSON-LD, then microdata, then social tags; standard library only |
| `scripts/add_wish.py` | Fills the gaps in a wish, frames the picture, writes `data/wishlist.json` |
| `src/pages/wishlist-add.html`, `wishes.js` | The page for adding |
| `scripts/wish_server.py`, `scripts/install_wishlist.sh` | The living wishlist and its installation |
| `src/pages/wishlist-edit.html`, `wish-edit.js` | Its page for adding |
| `scripts/wish_cards.py`, `scripts/wish_pictures.py` | How wishes and their pictures look, shared by the service and the build |
| `scripts/wish_bookmarklet.js` | The bookmark, readable; the build puts it on that page |

## Media and PDF authoring

Install these only when rebuilding images/video or the downloadable CV:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
brew install ffmpeg webp
.venv/bin/python scripts/prepare_media.py            # everything
.venv/bin/python scripts/prepare_media.py dino icon  # only keys with these prefixes
.venv/bin/python scripts/build_cv.py
python3 scripts/build.py
```

On other platforms install `ffmpeg` and `cwebp` through the platform package manager. Original media remain available under `static/`, `projects/` and `static/sources/`; the optimized, content-hashed files and their mapping are under `static/optimized/`.

`data/cv.json` feeds both Work and the PDF. A source hash in `data/cv-pdf.json` makes a stale PDF a build error. After changing CV data, rebuild the PDF and visually check both pages before publishing. Quote provenance is recorded in `data/quotes-source.json`; update the snapshot deliberately and keep attribution.

## Deploy

A push to `main` is a deploy. `.github/workflows/deploy.yml` runs the tests, then asks the server to publish that commit: it builds the site from a clean export and syncs `dist/` into the document root. Nothing from the source checkout is ever served. To roll back, re-run an older "Deploy" run in GitHub Actions.

The included `.htaccess` handles clean URLs, blocks private paths and directory listing, sets a restrictive CSP, and caches files with content hashes for a year. HTML stays fresh for five minutes, so after a deploy a visitor may see the previous page that long; a reload always checks the server. Apache needs `mod_rewrite`, `mod_headers`, `mod_mime`, `mod_dir`, and `AllowOverride All` for the public directory. Hashed assets of earlier releases stay on the server, so an already-open page can still load its media.

## How it stays fast

- **Projects.** The article is a sticky pane with its own scroll, so choosing a project never moves the list. Covers of the projects on screen load one at a time after the page is done (not with Save-Data or on 2G); hover, focus or touch loads one at once.
- **Dinosaurs.** Drawings are lossless opacity masks, not lossy pictures. The skater's place on the line comes from the clock, so it rides on across pages and tab switches. Nothing is swapped back to a still unless motion is paused.
- **Navigation.** The other sections are fetched after load and open from cache. `speculation-rules.json` lets Chromium prerender a hovered link; Apache announces it in a header, so the CSP needs no inline script. Pages crossfade in 120 ms where the browser supports it.
- **Motion.** Everything above respects `prefers-reduced-motion` and the footer's Pause button.

Measured in December 2026 in Chromium against Apache with this `.htaccess`:

| | Before | After |
| --- | --- | --- |
| Page jump on choosing a project from the lower half of the list | up to 734 px | 0; up to 168 px, smoothly, at the very end of the page |
| Project cover after a click (4x CPU slowdown, 4 Mbit/s, 120 ms latency) | 184–308 ms | 11–74 ms |
| Next page painted after a click in the menu (120 ms latency) | 160–176 ms | 52–80 ms |
| Skater animation | 167 KB, 200 px | 75 KB, 300 px |
| Connect, first visit | 537 KB | 145 KB |
| Projects, first visit at 1440x900 | 99 KB | 390 KB, covers included |

Safari and Firefox were not measured. The optional live-server check is `python3 scripts/check_http.py`; it defaults to localhost:8000. Pass `--base http://localhost:8001` to check an Apache instance too.
