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

The build produces 17 complete HTML pages, including one URL per project, and copies only an explicit allowlist of public files. JavaScript enhances links into an inline article or a native mobile dialog; the routes and descriptions also work without JavaScript. Rich text is sanitized at build time with a small allowlist. Remote quotes are never fetched or interpreted as HTML by a visitor's browser.

## Wishlist

`/wishlist` is for people who have the link: it is not in the menu or the sitemap and asks search engines to skip it. Reservations stay on mywishlist.online, so that they stay a surprise. The filters are radio buttons and CSS; the page adds no JavaScript.

**Add a wish:** open [bilyk.me/wishlist/add](https://bilyk.me/wishlist/add), paste a link, submit. It leads to an issue form, so GitHub is the login. The *Wish* workflow reads the shop's page, makes the picture, commits to `main` and publishes; only the repository owner's issues count. If something is missing, the reply says what: edit the issue and it tries again. The same link again updates the wish.

**From the shop's page:** eBay, Discogs and some others turn robots away, and others show a robot in the US their dollar prices. This bookmark reads the page in your own browser and opens the form filled in. On an iPhone: bookmark any page, then edit the bookmark and replace its address with this.

```
javascript:(() => { const nodes = []; const walk = node => { if (Array.isArray(node)) node.forEach(walk); else if (node && typeof node === 'object') { nodes.push(node); walk(node['@graph']); walk(node.mainEntity); } }; for (const script of document.querySelectorAll('script[type="application/ld+json"]')) { try { walk(JSON.parse(script.textContent)); } catch (error) {} } const first = value => Array.isArray(value) ? value[0] : value; const meta = (...names) => { for (const name of names) { const tag = document.querySelector(['property', 'name', 'itemprop'].map(key => `[${key}="${name}"]`).join()); const value = tag && (tag.content || tag.getAttribute('src') || tag.href); if (value) return value.trim(); } return ''; }; const product = nodes.find(node => node.name && /Product|VideoGame|Book|Music|Event|Course|Application/.test(node['@type'])) || {}; const offer = first(product.offers) || first((first(product.hasVariant) || {}).offers) || {}; const terms = first(offer.priceSpecification) || {}; const price = offer.price || offer.lowPrice || terms.price || meta('product:price:amount', 'og:price:amount', 'price'); const currency = offer.priceCurrency || terms.priceCurrency || meta('product:price:currency', 'og:price:currency', 'priceCurrency'); const image = first(product.image); const picture = (image && (image.url || image.contentUrl)) || image || meta('og:image:secure_url', 'og:image', 'twitter:image', 'image'); const heading = document.querySelector('h1'); const name = product.name || meta('og:title') || (heading && heading.innerText) || document.title; location.href = 'https://github.com/danielbilyk/bilyk.me/issues/new?' + new URLSearchParams({ template: 'wish.yml', title: 'Wish', link: location.href.split('#')[0], name: name.trim().replace(/\s+/g, ' '), price: price ? `${price} ${currency}`.trim() : '', picture: picture ? new URL(picture, location.href).href : '' }); })()
```

**By hand:** `python3 scripts/add_wish.py <link>` (`--help` for the rest; needs Pillow). To change how a picture is cut, set `crop` or `mat` in `data/wishlist.json` and run `prepare_media.py wish-<id>-`.

| File | What it does |
| --- | --- |
| `scripts/wish_parser.py` | Shop page → title, price, picture. JSON-LD, then microdata, then social tags; standard library only |
| `scripts/add_wish.py` | Fills the gaps in a wish, frames the picture, writes `data/wishlist.json` |
| `scripts/wish_bookmarklet.js` | The bookmark above, readable. A test keeps the two the same |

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
