// The page behind /wishlist/add. The site is static, so saving starts a GitHub workflow that reads the
// shop, makes the picture, commits and publishes. The key can only start workflows in one repository.
const REPOSITORY = 'danielbilyk/bilyk.me';
const API = `https://api.github.com/repos/${REPOSITORY}`;
const KEY = 'wishlist-key';
const JOBS = 'wishlist-jobs';
const NEVER = { 'discogs.com': 'Discogs', 'galeria.de': 'Galeria', 'hhv.de': 'HHV' };
const SYMBOLS = { EUR: '€', USD: '$', GBP: '£', UAH: '₴', JPY: '¥' };
const $ = selector => document.querySelector(selector);
const form = $('[data-wish-form]');
const field = form.elements;
const hint = $('[data-hint]');
const usualHint = hint.textContent;
const more = $('[data-more]');
const wait = seconds => new Promise(resolve => setTimeout(resolve, seconds * 1000));

// What the site knew when it was built. Good enough to show at once; GitHub has the latest.
let { wishes, pictures } = JSON.parse($('[data-known]').textContent);
let editing = null;
let photo = '';
let jobs = [];

/* The key. Safari forgets what scripts store after a week without a visit, but keeps cookies that a server
   sets, so the server is asked to send the key back as one. */
const store = {
    get key() {
        try { return localStorage.getItem(KEY) || document.cookie.match(/(?:^|; )wishlist-key=([^;]+)/)?.[1] || ''; } catch { return ''; }
    },
    keep(key) {
        try { localStorage.setItem(KEY, key); } catch { /* The cookie is enough. */ }
        return fetch(location.pathname, { headers: { 'X-Wishlist-Key': key }, cache: 'no-store' }).catch(() => {});
    },
    forget() {
        try { localStorage.removeItem(KEY); } catch { /* Nothing was stored. */ }
        document.cookie = `${KEY}=; Path=/wishlist; Max-Age=0; Secure; SameSite=Strict`;
    },
    saveJobs() {
        try { localStorage.setItem(JOBS, JSON.stringify(jobs.filter(job => job.run).map(({ picture, ...job }) => job))); } catch { /* Progress is a nicety. */ }
    },
    get jobs() {
        try { return JSON.parse(localStorage.getItem(JOBS)) || []; } catch { return []; }
    },
};

async function github(path, { key = store.key, accept = 'application/vnd.github+json', ...options } = {}) {
    const headers = { Accept: accept };
    if (key) headers.Authorization = `Bearer ${key}`;
    const response = await fetch(path.startsWith('https:') ? path : API + path, { cache: 'no-store', ...options, headers });
    if (response.status === 401 && key) {
        store.forget();
        askForKey('GitHub does not accept this key any more. Create a new one.');
    }
    if (!response.ok) throw Object.assign(new Error(`GitHub answered ${response.status}.`), { status: response.status });
    return response;
}
const json = async (path, options) => (await github(path, options)).json();
const file = path => json(`/contents/${path}?ref=main`, { accept: 'application/vnd.github.raw+json' });

function say(element, text) {
    element.textContent = text;
    element.hidden = !text;
}

function askForKey(message = '') {
    for (const part of [form, $('[data-list]'), $('[data-bookmark]')]) part.hidden = true;
    $('[data-connect]').hidden = false;
    say($('[data-connect-hint]'), message);
}

$('[data-connect-form]').addEventListener('submit', async event => {
    event.preventDefault();
    const key = event.target.elements.key.value.trim();
    const button = event.target.querySelector('button');
    button.disabled = true;
    try {
        const { login } = await json('https://api.github.com/user', { key });
        if (login !== REPOSITORY.split('/')[0]) throw new Error(`This key belongs to ${login}.`);
        await store.keep(key);
        event.target.reset();
        start();
    } catch (error) {
        say($('[data-connect-hint]'), error.status === 401 ? 'GitHub does not know this key. Copy it once more?' : error.message);
    } finally {
        button.disabled = false;
    }
});

/* Rows, for the list and for work in progress. */
const priceLabel = wish => typeof wish.price === 'string' ? wish.price : wish.price ? (SYMBOLS[wish.currency] || `${wish.currency} `) + wish.price.toLocaleString('en', { minimumFractionDigits: wish.price % 1 ? 2 : 0 }) : '';

function makeRow(tag) {
    const item = document.createElement('li');
    const row = item.appendChild(document.createElement(tag));
    row.className = 'wish-row';
    const tile = row.appendChild(document.createElement('span'));
    tile.className = 'wish-tile';
    const text = row.appendChild(document.createElement('span'));
    text.className = 'wish-row-text';
    const title = text.appendChild(document.createElement('span'));
    title.className = 'wish-title';
    const facts = text.appendChild(document.createElement('span'));
    facts.className = 'wish-facts';
    return { item, row, tile, title, facts };
}

function fillTile(tile, address, spare) {
    const image = new Image(56, 56);
    image.alt = '';
    image.loading = 'lazy';
    image.referrerPolicy = 'no-referrer';
    image.onerror = () => { if (spare && image.src !== spare) image.src = spare; else image.remove(); };
    image.src = address;
    tile.replaceChildren(image);
}

function drawTile(tile, id) {
    const path = pictures[`wish-${id}-320`];
    // A picture made a moment ago is in the repository before it is on the site.
    if (path) fillTile(tile, path, `https://raw.githubusercontent.com/${REPOSITORY}/main${path}`);
}

// The list as it will be: what is on its way to GitHub already counts.
const expected = () => jobs.reduceRight((list, { wish, picture }) => {
    if (wish.remove) return list.filter(item => item.id !== wish.id);
    return list.map(item => item.id === wish.id ? { ...item, ...wish, kind: wish.kind || item.kind, picture: picture || item.picture } : item);
}, wishes);

let drawn = '';
function draw() {
    const list = expected();
    const now = JSON.stringify([list, pictures]);
    if (now === drawn) return;
    drawn = now;
    $('[data-rows]').replaceChildren(...list.map(wish => {
        const { item, row, tile, title, facts } = makeRow('button');
        row.type = 'button';
        title.textContent = wish.title;
        facts.textContent = [priceLabel(wish), wish.shop].filter(Boolean).join(' · ');
        if (wish.picture) fillTile(tile, wish.picture);
        else drawTile(tile, wish.id);
        row.addEventListener('click', () => edit(wish, row));
        return item;
    }));
}

async function refresh() {
    [wishes, pictures] = await Promise.all([file('data/wishlist.json'), file('static/optimized/manifest.json')]);
    draw();
}

/* The form. */
function showPhoto(address) {
    const image = form.querySelector('.wish-photo img');
    image.hidden = !address;
    if (address) image.src = address;
    else image.removeAttribute('src');
}

function fill(wish) {
    for (const name of ['link', 'title', 'price', 'note']) field[name].value = wish[name] || '';
    field.kind.value = wish.kind || '';
    photo = wish.picture || '';
    showPhoto(photo);
}

function clear() {
    editing = null;
    more.open = false;
    more.firstElementChild.hidden = false;
    form.reset();
    fill({});
    say(hint, usualHint);
    $('[data-submit]').textContent = 'Add';
    $('[data-cancel]').hidden = $('[data-remove]').hidden = true;
    $('[data-remove]').textContent = 'Remove';
}

function edit(wish, row) {
    clear();
    editing = wish.id;
    fill({ ...wish, price: priceLabel(wish), picture: '' });
    // Already loaded for the list, so it is there at once.
    showPhoto(row.querySelector('img')?.src);
    say(hint, '');
    more.open = more.firstElementChild.hidden = true;
    $('[data-submit]').textContent = 'Save';
    $('[data-cancel]').hidden = $('[data-remove]').hidden = false;
    form.scrollIntoView({ block: 'start' });
}

// Small enough to travel inside the request, large enough for the largest tile.
async function shrink(blob) {
    const bitmap = await createImageBitmap(blob);
    for (const [side, quality] of [[900, .82], [720, .8], [600, .75], [480, .6], [360, .5], [260, .5]]) {
        const scale = Math.min(1, side / Math.max(bitmap.width, bitmap.height));
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(bitmap.width * scale);
        canvas.height = Math.round(bitmap.height * scale);
        const context = canvas.getContext('2d');
        context.fillStyle = '#fff';
        context.fillRect(0, 0, canvas.width, canvas.height);
        context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
        const data = canvas.toDataURL('image/jpeg', quality);
        if (data.length < 50000) return data;
    }
    throw new Error('too large');
}

async function takePhoto(blob) {
    more.open = true;
    try {
        photo = await shrink(blob);
        showPhoto(photo);
    } catch {
        say(hint, 'This photo does not open here. A screenshot of it will do.');
    }
}

field.photo.addEventListener('change', () => { if (field.photo.files[0]) takePhoto(field.photo.files[0]); });
document.addEventListener('paste', event => {
    const image = [...event.clipboardData?.files || []].find(item => item.type.startsWith('image/'));
    if (image && !form.hidden) { event.preventDefault(); takePhoto(image); }
});
field.link.addEventListener('input', () => {
    if (editing) return;
    const problem = shy();
    if (problem) more.open = true;
    say(hint, problem || usualHint);
});

// Sharing from an app often copies "Name https://…".
const address = () => field.link.value.match(/https?:\/\/\S+/)?.[0] || field.link.value.trim();

function shy() {
    let host;
    try { host = new URL(address()).hostname; } catch { return ''; }
    const name = Object.entries(NEVER).find(([shop]) => host === shop || host.endsWith(`.${shop}`))?.[1];
    return name && !(field.title.value && photo) ? `${name} does not talk to robots. Add a title and a photo, or use the bookmark below.` : '';
}

form.addEventListener('submit', event => {
    event.preventDefault();
    const wish = { link: address(), title: field.title.value.trim(), price: field.price.value.trim(), note: field.note.value.trim(), kind: field.kind.value, picture: photo };
    let problem = '';
    if (wish.link && !/^https?:\/\/[^\s/]+\.[^\s/]+/.test(wish.link)) problem = 'This does not look like a link.';
    else if (editing && !wish.title) problem = 'It needs a title.';
    else if (!editing) problem = shy() || (!wish.link && !(wish.title && wish.picture) ? 'Paste a link, or add a title and a photo.' : '');
    if (problem) {
        say(hint, problem);
        if (wish.link || wish.title) more.open = true;
        (wish.link && !wish.title ? field.title : field.link).focus();
        return;
    }
    send(editing ? { ...wish, id: editing } : wish);
});
$('[data-cancel]').addEventListener('click', clear);
$('[data-remove]').addEventListener('click', event => {
    if (event.target.textContent === 'Remove') {
        event.target.textContent = 'Sure? Remove';
        return;
    }
    send({ id: editing, title: expected().find(item => item.id === editing).title, remove: true });
});

/* Work in progress. It goes on without this page; the page only watches. */
function send(wish) {
    const { picture, ...light } = wish;
    const job = { wish: light, picture, title: wish.title || nameIn(wish.link), since: Date.now() };
    jobs.unshift(job);
    clear();
    draw();
    watch(job);
}

// Until the shop has been read: "…/lack-beistelltisch-weiss-30449908/" says enough.
function nameIn(link) {
    const { hostname, pathname } = new URL(link);
    const names = pathname.split('/').filter(part => /[-_]/.test(part) && !/[=%]/.test(part))
        .map(part => part.replace(/\.\w+$/, '').replace(/[-_]+/g, ' ').replace(/\b[a-z]?\d{4,}\b/gi, '').trim()).filter(part => /[a-z]{3}/i.test(part));
    return names.length ? names.at(-1)[0].toUpperCase() + names.at(-1).slice(1) : hostname.replace(/^www\./, '');
}

function finish(job) {
    jobs = jobs.filter(item => item !== job);
    store.saveJobs();
    draw();
}

async function watch(job) {
    const { item, row, tile, title, facts } = makeRow('div');
    const status = (text, busy = true) => { facts.textContent = text; row.classList.toggle('busy', busy); };
    const action = (label, act) => {
        const button = row.appendChild(document.createElement('button'));
        button.type = 'button';
        button.className = 'button button-quiet';
        button.textContent = label;
        button.addEventListener('click', act);
    };
    const giveBack = message => {
        status(message, false);
        if (!job.wish.id) action('Fill in', () => { clear(); fill({ ...job.wish, picture: job.picture }); more.open = true; say(hint, message); item.remove(); form.scrollIntoView({ block: 'start' }); });
    };
    title.textContent = job.title;
    if (job.picture) fillTile(tile, job.picture);
    else if (job.wish.id) drawTile(tile, job.wish.id);
    status(job.wish.id ? 'Publishing…' : 'Reading the shop…');
    $('[data-jobs]').prepend(item);
    try {
        if (!job.run) {
            const wish = JSON.stringify({ ...job.wish, picture: job.picture });
            const response = await github('/actions/workflows/wish.yml/dispatches', { method: 'POST', body: JSON.stringify({ ref: 'main', return_run_details: true, inputs: { wish } }) });
            job.run = (await response.json()).workflow_run_id;
            store.saveJobs();
            await wait(5);
        }
        let run;
        for (let tries = 0; run?.status !== 'completed'; tries++) {
            if (tries > 200) throw new Error('GitHub is taking too long.');
            if (tries) await wait(1);
            // A phone may lose the network for a moment.
            run = await json(`/actions/runs/${job.run}`).catch(error => { if (error.status) throw error; });
        }
        const [answer] = await Promise.all([readAnswer(run), refresh().catch(() => {})]);
        if (answer.ask) giveBack(answer.ask);
        else if (run.conclusion !== 'success') throw new Error('Something broke.');
        else {
            // The browser may hold the list for five minutes. Not for the person who has just changed it.
            fetch('/wishlist', { cache: 'reload' }).catch(() => {});
            if (answer.title) title.textContent = answer.title;
            if (answer.id && !job.wish.remove) drawTile(tile, answer.id);
            status([[answer.facts, answer.trouble].filter(Boolean).join('. '), job.wish.remove ? 'Removed' : 'On the site'].filter(Boolean).join(' · '), false);
            if (!job.wish.remove) action('See', () => { location.href = '/wishlist'; });
        }
    } catch (error) {
        if (!job.run) giveBack(error.status === 403 || error.status === 404 ? 'The key may not start workflows. It needs Repository permissions → Actions → Read and write.' : `${error.status ? error.message : 'No connection.'} Nothing was saved.`);
        else {
            status(`${error.message} `, false);
            const link = facts.appendChild(document.createElement('a'));
            link.href = `https://github.com/${REPOSITORY}/actions/runs/${job.run}`;
            link.textContent = 'Details';
        }
    }
    finish(job);
}

// The workflow leaves its answer as an annotation: public, and without a file to download.
async function readAnswer(run) {
    try {
        const { jobs: [first] } = await json(`/actions/runs/${run.id}/jobs`, { key: '' });
        const notes = await json(`/check-runs/${first.id}/annotations`, { key: '' });
        return JSON.parse(notes.filter(note => note.title === 'wish').at(-1).message);
    } catch { return {}; }
}

/* The bookmark. */
$('[data-copy]').addEventListener('click', async event => {
    const code = $('[data-code]');
    code.select();
    try { await navigator.clipboard.writeText(code.value); } catch { document.execCommand('copy'); }
    event.target.textContent = 'Copied';
});

function start() {
    $('[data-connect]').hidden = true;
    form.hidden = $('[data-list]').hidden = $('[data-bookmark]').hidden = false;
    draw();
    // Offline or GitHub is down: the list from the page stays.
    refresh().catch(() => {});
}

clear();
if (location.hash.length > 1) {
    fill(Object.fromEntries(new URLSearchParams(location.hash.slice(1))));
    history.replaceState(null, '', location.pathname);
    more.open = true;
    say(hint, 'Read from the page. Check it and add.');
}
if (store.key) {
    jobs = store.jobs.filter(job => job.run && Date.now() - job.since < 600000);
    start();
    [...jobs].reverse().forEach(watch);
} else askForKey();
