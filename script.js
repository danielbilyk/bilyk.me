// Progressive enhancement only: text, navigation and project links are HTML.
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
let explicitlyPaused = false;
try { explicitlyPaused = localStorage.getItem('bilyk-motion') === 'paused'; } catch { /* Optional preference storage. */ }
const motionAllowed = () => !reducedMotion.matches && !explicitlyPaused && !document.hidden;
const initialized = new WeakSet();
const visible = new Set();
const observed = new Set();

function play(video) {
    video.muted = true;
    video.playsInline = true;
    if (!video.src && video.dataset.src) video.src = video.dataset.src;
    const playback = video.play();
    if (playback) playback.catch(() => { /* Keep the still frame if the browser refuses motion. */ });
}

function updateMotion() {
    const running = motionAllowed();
    document.documentElement.dataset.motion = running ? 'running' : 'paused';
    document.querySelectorAll('.motion-toggle').forEach(button => {
        button.hidden = reducedMotion.matches;
        button.textContent = explicitlyPaused ? 'Play motion' : 'Pause motion';
        button.setAttribute('aria-pressed', String(explicitlyPaused));
    });
    for (const element of observed) {
        if (!element.isConnected) {
            observed.delete(element);
            visible.delete(element);
            observer.unobserve(element);
            continue;
        }
        if (element instanceof HTMLVideoElement) {
            if (running && visible.has(element) && element.dataset.autoplay === 'true') play(element);
            else if (!running || !visible.has(element)) element.pause();
        } else {
            if (!element.dataset.stillSrc) element.dataset.stillSrc = element.src;
            const src = running && visible.has(element) ? element.dataset.motionSrc : element.dataset.stillSrc;
            if (src && element.src !== new URL(src, location.href).href) element.src = src;
        }
    }
    const photo = document.querySelector('[data-photo-button]');
    const video = photo?.querySelector('video');
    if (video) {
        if (running && photo.dataset.alternate === 'true') play(video);
        else video.pause();
    }
}

const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
        if (entry.isIntersecting) visible.add(entry.target);
        else visible.delete(entry.target);
    }
    updateMotion();
}, { rootMargin: '80px' });

function activateMedia(root = document) {
    for (const image of root.querySelectorAll('img[data-src]')) {
        // Set sizes/srcset before src so the browser selects a single candidate.
        if (image.dataset.srcset) image.srcset = image.dataset.srcset;
        image.src = image.dataset.src;
        delete image.dataset.src;
        delete image.dataset.srcset;
    }
    for (const element of root.querySelectorAll('[data-motion-src], video[data-autoplay]')) {
        if (observed.has(element)) continue;
        observed.add(element);
        observer.observe(element);
    }
    for (const media of root.querySelectorAll('.project-image img, .project-image video')) {
        if (initialized.has(media)) continue;
        initialized.add(media);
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
reducedMotion.addEventListener('change', updateMotion);
document.addEventListener('visibilitychange', updateMotion);
document.addEventListener('site:content', () => { activateMedia(); updateMotion(); });
activateMedia();
updateMotion();

// Quotes never become HTML. The local snapshot is fetched only on first use.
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

if (quoteButton && bubble) {
    quoteButton.addEventListener('click', async () => {
        const version = ++quoteVersion;
        bubble.hidden = false;
        quoteButton.setAttribute('aria-expanded', 'true');
        displayQuote(fallback);
        if (!quoteRequest) {
            quoteRequest = fetch(document.body.dataset.quotesSrc)
                .then(response => { if (!response.ok) throw new Error('Quote snapshot unavailable'); return response.json(); })
                .then(quotes => Array.isArray(quotes) ? quotes.filter(q => typeof q?.text === 'string' && typeof q?.source === 'string') : [])
                .catch(() => { quoteRequest = null; return []; });
        }
        const quotes = await quoteRequest;
        if (version !== quoteVersion || bubble.hidden) return;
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
