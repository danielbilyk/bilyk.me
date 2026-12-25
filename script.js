// Progressive enhancement only: text, navigation and project links are HTML.
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
let explicitlyPaused = false;
try { explicitlyPaused = localStorage.getItem('bilyk-motion') === 'paused'; } catch { /* Optional preference storage. */ }
const motionAllowed = () => !reducedMotion.matches && !explicitlyPaused;
const onScreen = new WeakSet();
const watched = new Set();
const checked = new WeakSet();

function play(video) {
    video.muted = true;
    video.playsInline = true;
    if (!video.src && video.dataset.src) video.src = video.dataset.src;
    const playback = video.play();
    if (playback) playback.catch(() => { /* Keep the still frame if the browser refuses motion. */ });
}

// Once a drawing moves it keeps moving: browsers already idle whatever is off screen or in
// a background tab, and swapping it back to a still only makes it restart.
function updateMedia(element) {
    if (element instanceof HTMLVideoElement) {
        if (motionAllowed() && !document.hidden && onScreen.has(element)) play(element);
        else element.pause();
        return;
    }
    element.dataset.stillSrc ||= element.getAttribute('src');
    const src = !motionAllowed() ? element.dataset.stillSrc : onScreen.has(element) ? element.dataset.motionSrc : null;
    if (src && element.getAttribute('src') !== src) element.src = src;
}

const observer = new IntersectionObserver(entries => {
    for (const { target, isIntersecting } of entries) {
        if (isIntersecting) onScreen.add(target);
        else if (target instanceof HTMLVideoElement) onScreen.delete(target);
        updateMedia(target);
        // A removed article comes back through site:content.
        if (!target.isConnected) { observer.unobserve(target); watched.delete(target); }
    }
}, { rootMargin: '80px' });

function updateMotion() {
    document.documentElement.dataset.motion = motionAllowed() ? 'running' : 'paused';
    for (const button of document.querySelectorAll('.motion-toggle')) {
        button.hidden = reducedMotion.matches;
        button.textContent = explicitlyPaused ? 'Play motion' : 'Pause motion';
        button.setAttribute('aria-pressed', String(explicitlyPaused));
    }
    syncSkater();
    updateAllMedia();
}

function updateAllMedia() {
    watched.forEach(updateMedia);
    const photo = document.querySelector('[data-photo-button]');
    const video = photo?.querySelector('video');
    if (!video) return;
    if (motionAllowed() && !document.hidden && photo.dataset.alternate === 'true') play(video);
    else video.pause();
}

// The skater's place on the line comes from the clock, so it rides on from page to page
// instead of starting over on each one.
function syncSkater() {
    for (const ride of document.querySelector('.dino-skater')?.getAnimations() ?? []) {
        ride.currentTime = Date.now() % ride.effect.getTiming().duration;
    }
}

function activateMedia() {
    for (const element of document.querySelectorAll('[data-motion-src]:not([data-motion-hover]), video[data-autoplay]')) {
        if (watched.has(element)) continue;
        watched.add(element);
        observer.observe(element);
    }
    for (const media of document.querySelectorAll('.project-image img, .project-image video')) {
        if (checked.has(media)) continue;
        checked.add(media);
        const fail = () => {
            media.hidden = true;
            const message = media.parentElement.querySelector('.media-error');
            if (message) {
                message.hidden = false;
                message.textContent = media instanceof HTMLVideoElement ? 'Video unavailable. The story is still here.' : 'Image unavailable. The story is still here.';
            }
        };
        media.addEventListener('error', fail);
        if (media instanceof HTMLImageElement && media.complete && !media.naturalWidth && media.getAttribute('src')) fail();
    }
}

for (const button of document.querySelectorAll('.motion-toggle')) {
    button.addEventListener('click', () => {
        explicitlyPaused = !explicitlyPaused;
        try { localStorage.setItem('bilyk-motion', explicitlyPaused ? 'paused' : 'playing'); } catch { /* Optional preference storage. */ }
        updateMotion();
    });
}
// An easter egg nobody hovers should not cost anything to load.
for (const image of document.querySelectorAll('[data-motion-hover]')) {
    image.parentElement.addEventListener('pointerenter', () => { if (motionAllowed()) image.src = image.dataset.motionSrc; }, { once: true });
}
reducedMotion.addEventListener('change', updateMotion);
document.addEventListener('visibilitychange', updateAllMedia);
// Time stands still while a page is prerendered or kept for Back: catch up with the first frame.
document.addEventListener('prerenderingchange', () => requestAnimationFrame(() => requestAnimationFrame(syncSkater)));
window.addEventListener('pageshow', event => { if (event.persisted) requestAnimationFrame(() => requestAnimationFrame(syncSkater)); });
document.addEventListener('site:content', activateMedia);
activateMedia();
updateMotion();

// The other sections are a few KB each. Having them in cache makes the menu instant in
// browsers that cannot prerender.
if (!navigator.connection?.saveData) {
    window.addEventListener('load', () => {
        for (const link of document.querySelectorAll('.nav-link:not([aria-current])')) fetch(link.href, { priority: 'low' }).catch(() => {});
    }, { once: true });
}

// Reserving a wish changes one little form, not the page. Without JavaScript the form still works.
document.addEventListener('submit', async event => {
    const form = event.target.closest('form.wish-reserve');
    if (!form) return;
    event.preventDefault();
    const button = event.submitter || form.querySelector('button');
    const data = new URLSearchParams(new FormData(form));
    data.set(button.name, button.value);
    button.disabled = true;
    try {
        const response = await fetch(form.action, { method: 'POST', body: data, headers: { 'X-Part': '1' } });
        const answer = await response.text();
        if (!response.ok) throw new Error(JSON.parse(answer).problem);
        const card = form.closest('li');
        form.outerHTML = answer;
        card.querySelector('.wish-reserve button')?.focus({ preventScroll: true });
    } catch (error) {
        button.disabled = false;
        button.textContent = error instanceof SyntaxError || error instanceof TypeError ? 'No connection. Again?' : error.message;
    }
});

// The wishlist has a door for its owner. It opens nothing without the key itself.
for (const door of document.querySelectorAll('[data-owner]')) {
    try { door.hidden = !(localStorage.getItem('wishlist-key') || document.cookie.includes('wishlist-key=')); } catch { /* A visitor. */ }
}

// iOS only shows :active feedback on pages that listen for touches.
document.addEventListener('touchstart', () => {}, { passive: true });

// Quotes never become HTML. The local snapshot is fetched only when somebody reaches for the dino.
const quoteButton = document.querySelector('[data-quote-button]');
const bubble = document.querySelector('#dino-quote');
let quoteRequest;
let quoteVersion = 0;
const fallback = { text: 'Crocodiles walk whilst lying down.', source: 'Dino', link: null };

function formattedText(element, text) {
    element.replaceChildren();
    for (const token of String(text).split(/(\*\*[^*]+\*\*|\*[^*]+\*|_[^_]+_)/g)) {
        let child;
        if (token.startsWith('**') && token.endsWith('**') && token.length > 4) {
            child = document.createElement('strong'); child.textContent = token.slice(2, -2);
        } else if ((token.startsWith('*') && token.endsWith('*')) || (token.startsWith('_') && token.endsWith('_'))) {
            child = document.createElement('em'); child.textContent = token.slice(1, -1);
        } else child = document.createTextNode(token);
        element.append(child);
    }
}

function positionQuote() {
    if (!bubble || bubble.hidden) return;
    const anchor = quoteButton.getBoundingClientRect();
    const rect = bubble.getBoundingClientRect();
    const availableHeight = window.visualViewport?.height || innerHeight;
    const below = anchor.bottom + 12;
    const top = below + rect.height <= availableHeight - 16 ? below : Math.max(16, anchor.top - rect.height - 12);
    const left = Math.max(16, Math.min(anchor.left + anchor.width / 2 - rect.width / 2, innerWidth - rect.width - 16));
    bubble.style.left = `${left}px`;
    bubble.style.top = `${top}px`;
}

function displayQuote(quote) {
    formattedText(bubble.querySelector('.quote-text'), quote.text);
    const source = bubble.querySelector('.quote-source');
    source.textContent = quote.source;
    source.removeAttribute('href');
    if (quote.link) {
        try {
            const url = new URL(quote.link);
            if (url.protocol === 'https:' || url.protocol === 'http:') source.href = url.href;
        } catch { /* The attribution remains plain text for an invalid URL. */ }
    }
    positionQuote();
}

function closeQuote(restoreFocus = false) {
    if (!bubble || bubble.hidden) return;
    quoteVersion++;
    bubble.hidden = true;
    quoteButton.setAttribute('aria-expanded', 'false');
    if (restoreFocus) quoteButton.focus({ preventScroll: true });
}

function loadQuotes() {
    quoteRequest ??= fetch(document.body.dataset.quotesSrc)
        .then(response => { if (!response.ok) throw new Error('Quote snapshot unavailable'); return response.json(); })
        .then(quotes => Array.isArray(quotes) ? quotes.filter(q => typeof q?.text === 'string' && typeof q?.source === 'string') : [])
        .catch(() => { quoteRequest = null; return []; });
    return quoteRequest;
}

if (quoteButton && bubble) {
    for (const intent of ['pointerenter', 'pointerdown', 'focus']) quoteButton.addEventListener(intent, loadQuotes);
    quoteButton.addEventListener('click', async () => {
        const version = ++quoteVersion;
        // One quote per click: on a slow connection the dino says its own line and sticks to it.
        const quotes = await Promise.race([loadQuotes(), new Promise(resolve => setTimeout(resolve, 600, []))]);
        if (version !== quoteVersion) return;
        bubble.hidden = false;
        quoteButton.setAttribute('aria-expanded', 'true');
        displayQuote(quotes.length ? quotes[Math.floor(Math.random() * quotes.length)] : fallback);
    });
    document.addEventListener('click', event => {
        if (!bubble.contains(event.target) && !quoteButton.contains(event.target)) closeQuote();
    });
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && !bubble.hidden) { event.stopPropagation(); closeQuote(true); }
    });
    window.addEventListener('resize', positionQuote, { passive: true });
    window.addEventListener('scroll', () => closeQuote(), { passive: true });
}

// A real button keeps the cone accessible on touch, mouse, and keyboard.
const photoButton = document.querySelector('[data-photo-button]');
if (photoButton) {
    const video = photoButton.querySelector('video');
    let pinned = false;
    let hovering = false;
    let failed = false;
    function showAlternate() {
        const show = !failed && (pinned || hovering);
        photoButton.dataset.alternate = String(show);
        photoButton.setAttribute('aria-pressed', String(pinned));
        photoButton.setAttribute('aria-label', pinned ? 'Show the professional photo' : 'See a somewhat less professional photo');
        if (show && motionAllowed()) play(video);
        else video.pause();
    }
    photoButton.addEventListener('click', () => { pinned = !pinned; showAlternate(); });
    photoButton.addEventListener('pointerenter', event => {
        if (event.pointerType === 'mouse') { hovering = true; showAlternate(); }
    });
    photoButton.addEventListener('pointerleave', () => { hovering = false; showAlternate(); });
    video.addEventListener('error', () => { failed = true; pinned = false; showAlternate(); });
}
