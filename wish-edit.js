// The page behind /wishlist/add. scripts/wish_server.py does the work; this shows it.
const $ = selector => document.querySelector(selector);
const form = $('[data-wish-form]');
const field = form.elements;
const hint = $('[data-hint]');
const usualHint = hint.textContent;
const card = $('[data-card]');
const image = card.querySelector('.wish-photo img');
const state = JSON.parse($('[data-state]')?.textContent || 'null');

let editing = null;   // The id of the wish in the form, if it is an old one.
let picture = '';     // The server's name for the photo in the form.
let typed = new Set(); // What a person typed wins over what the shop says.
let looking = null;   // The question to the shop that is still open.
let uploading = null; // The photo on its way.
let addWhenRead = false;

async function ask(what, body, signal) {
    const plain = !(body instanceof Blob);
    let response;
    try {
        response = await fetch(`/wishlist/api/${what}`, { method: 'POST', signal, body: plain ? JSON.stringify(body) : body, headers: { 'Content-Type': plain ? 'application/json' : body.type } });
    } catch (error) {
        throw error.name === 'AbortError' ? error : new Error('No connection.');
    }
    const answer = await response.json().catch(() => ({ problem: 'The wishlist is resting. Try again in a minute.' }));
    if (response.status === 401) location.reload();
    if (!response.ok || answer.problem) throw new Error(answer.problem || 'Something broke.');
    return answer;
}

const say = text => { hint.textContent = text; hint.hidden = !text; };

// "Add" may be pressed before everything has arrived. Then it waits.
function settle() {
    const waiting = Boolean(looking || uploading);
    card.classList.toggle('busy', waiting);
    if (!waiting && addWhenRead) save();
}

function show(address) {
    image.hidden = !address;
    if (address) image.src = address;
    else image.removeAttribute('src');
}

function clear() {
    looking?.abort();
    looking = uploading = null;
    editing = null;
    picture = '';
    addWhenRead = false;
    typed = new Set();
    form.reset();
    show('');
    settle();
    say(usualHint);
    card.hidden = $('[data-remove]').hidden = true;
    $('[data-by-hand]').hidden = false;
    $('[data-submit]').textContent = 'Add';
    $('[data-remove]').textContent = 'Remove';
}

function open() {
    card.hidden = false;
    $('[data-by-hand]').hidden = true;
}

function edit(id, message = '') {
    const wish = state.wishes.find(item => item.id === id);
    if (!wish) return;
    clear();
    editing = id;
    for (const name of ['link', 'title', 'price', 'note', 'kind']) field[name].value = wish[name];
    show(wish.large);
    open();
    say(message);
    $('[data-submit]').textContent = 'Save';
    $('[data-remove]').hidden = false;
    form.scrollIntoView({ block: 'start' });
}

/* The shop. */
// Sharing from an app often copies "Name https://…".
const address = () => field.link.value.match(/https?:\/\/\S+/)?.[0] || field.link.value.trim();
const isLink = text => /^https?:\/\/[^\s/]+\.[^\s/]+/.test(text);

async function look(link) {
    looking?.abort();
    const mine = looking = new AbortController();
    if (!typed.has('photo')) { picture = ''; show(''); }
    for (const name of ['title', 'price']) if (!typed.has(name)) field[name].value = '';
    open();
    settle();
    say(addWhenRead ? 'Reading the shop, then adding…' : 'Reading the shop…');
    try {
        const found = await ask('look', { link }, mine.signal);
        if (found.id) { edit(found.id, 'This one is already on the list.'); return; }
        for (const name of ['title', 'price', 'kind']) if (found[name] && !typed.has(name)) field[name].value = found[name];
        if (found.trouble) addWhenRead = false; // Better to look first.
        say(found.trouble);
        if (found.pictures?.length && !typed.has('photo')) {
            const taken = await ask('picture', { from: found.pictures }, mine.signal);
            if (!typed.has('photo')) { picture = taken.picture; show(taken.large); }
        }
    } catch (error) {
        if (looking !== mine) return;
        say(error.message);
        addWhenRead = false;
    }
    looking = null;
    settle();
}

let pause;
field.link.addEventListener('input', event => {
    clearTimeout(pause);
    if (editing || !isLink(address())) return;
    // A pasted link is complete; a typed one may not be.
    pause = setTimeout(() => look(address()), event.inputType === 'insertFromPaste' ? 0 : 700);
});
form.addEventListener('input', event => { if (event.target.name !== 'link') typed.add(event.target.name); });

/* A photo of one's own. */
async function takePhoto(file) {
    typed.add('photo');
    open();
    try {
        const bitmap = await createImageBitmap(file);
        const scale = Math.min(1, 1280 / Math.max(bitmap.width, bitmap.height));
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(bitmap.width * scale);
        canvas.height = Math.round(bitmap.height * scale);
        const context = canvas.getContext('2d');
        context.fillStyle = '#fff';
        context.fillRect(0, 0, canvas.width, canvas.height);
        context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
        file = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', .88));
    } catch {
        say('This photo does not open here. A screenshot of it will do.');
        return;
    }
    show(URL.createObjectURL(file));
    await bring(file);
}

async function bring(from) {
    const mine = uploading = {};
    settle();
    try {
        const taken = await ask('picture', from);
        if (uploading !== mine) return; // Another photo, or another wish.
        picture = taken.picture;
        show(taken.large);
        if (!looking) say('');
    } catch (error) {
        if (uploading !== mine) return;
        addWhenRead = false;
        say(error.message);
    }
    uploading = null;
    settle();
}
field.photo.addEventListener('change', () => { if (field.photo.files[0]) takePhoto(field.photo.files[0]); });
document.addEventListener('paste', event => {
    const file = [...event.clipboardData?.files || []].find(item => item.type.startsWith('image/'));
    if (file && !form.hidden) { event.preventDefault(); takePhoto(file); }
});

/* Saving. */
async function save() {
    addWhenRead = false;
    const button = $('[data-submit]');
    button.disabled = true;
    try {
        const added = !editing;
        const answer = await ask('save', { id: editing, picture, link: address(), title: field.title.value, price: field.price.value, note: field.note.value, kind: field.kind.value });
        state.wishes = answer.wishes;
        clear();
        draw(answer.id);
        say(added ? 'It is on the site.' : 'Saved.');
    } catch (error) {
        say(error.message);
        if (!field.title.value) field.title.focus();
    } finally {
        button.disabled = false;
    }
}

form.addEventListener('submit', event => {
    event.preventDefault();
    if (card.classList.contains('busy')) {
        addWhenRead = true;
        say(looking ? 'Reading the shop, then adding…' : 'Taking the photo, then adding…');
    } else if (card.hidden) {
        if (isLink(address())) { clearTimeout(pause); addWhenRead = true; look(address()); } else say('This does not look like a link.');
    } else save();
});
$('[data-by-hand]').addEventListener('click', () => { open(); say('It needs a title and a photo.'); field.title.focus(); });
$('[data-cancel]').addEventListener('click', clear);
$('[data-remove]').addEventListener('click', async event => {
    if (event.target.textContent === 'Remove') {
        event.target.textContent = 'Sure? Remove';
        return;
    }
    try {
        state.wishes = (await ask('remove', { id: editing })).wishes;
        clear();
        draw();
        say('Removed.');
    } catch (error) { say(error.message); }
});

/* The list. */
function draw(fresh) {
    $('[data-rows]').replaceChildren(...state.wishes.map(wish => {
        const item = document.createElement('li');
        const row = item.appendChild(document.createElement('button'));
        row.type = 'button';
        row.className = 'wish-row';
        row.classList.toggle('fresh', wish.id === fresh);
        const part = (parent, name, text = '') => {
            const element = parent.appendChild(document.createElement('span'));
            element.className = name;
            element.textContent = text;
            return element;
        };
        const picture = part(row, 'wish-tile').appendChild(new Image(56, 56));
        picture.alt = '';
        picture.loading = 'lazy';
        picture.src = wish.tile;
        const text = part(row, 'wish-row-text');
        part(text, 'wish-title', wish.title);
        part(text, 'wish-facts', [wish.price, wish.shop].filter(Boolean).join(' · '));
        row.addEventListener('click', () => edit(wish.id));
        return item;
    }));
}

$('[data-copy]').addEventListener('click', async event => {
    const code = $('[data-code]');
    code.select();
    try { await navigator.clipboard.writeText(code.value); } catch { document.execCommand('copy'); }
    event.target.textContent = 'Copied';
});

/* The start: signed in, or not, or no server at all. */
function follow() {
    const given = Object.fromEntries(new URLSearchParams(location.hash.slice(1)));
    if (!Object.keys(given).length) return;
    history.replaceState(null, '', location.pathname);
    if (given.edit) { edit(given.edit); return; }
    clear();
    open();
    for (const name of ['link', 'title', 'price']) if (given[name]) { field[name].value = given[name]; typed.add(name); }
    say('Read from the page. Check it and add.');
    if (given.picture) bring({ from: [given.picture] });
}

if (state) $('[data-resting]').hidden = true;
if (state?.owner) {
    form.hidden = $('[data-list]').hidden = $('[data-bookmark]').hidden = false;
    draw();
    follow();
    window.addEventListener('hashchange', follow);
    if (matchMedia('(pointer: fine)').matches && card.hidden) field.link.focus();
} else if (state) {
    $('[data-login]').hidden = false;
    $('[data-login-hint]').textContent = { wrong: 'Not this one.', often: 'Too many tries. Wait a quarter of an hour.' }[state.wrong] || '';
    $('[data-login-hint]').hidden = !state.wrong;
}
