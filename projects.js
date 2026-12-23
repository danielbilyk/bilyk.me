// The server renders every route. JavaScript adds selection and a mobile dialog.
const root = document.querySelector('[data-projects]');
const dialog = document.querySelector('#project-dialog');
if (root && dialog && typeof dialog.showModal === 'function') {
    const mobile = matchMedia('(max-width: 768px)');
    const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
    const desktop = document.querySelector('#selected-project');
    const mobileContent = document.querySelector('#dialog-project');
    const empty = document.querySelector('.project-empty');
    const links = [...document.querySelectorAll('[data-project-link]')];
    const templates = new Map([...document.querySelectorAll('[data-project-template]')].map(template => [template.dataset.projectTemplate, template]));
    const articles = new Map();
    let currentId = null;
    let article = null;
    let lastTrigger = null;
    document.body.classList.add('projects-enhanced');

    // One live article per project: coming back to a project never reloads its cover.
    function getArticle(id) {
        if (articles.has(id)) return articles.get(id);
        const created = document.importNode(templates.get(id).content.firstElementChild, true);
        articles.set(id, created);
        created.querySelector('.project-image img')?.addEventListener('error', () => articles.delete(id));
        return created;
    }

    // Fetch and decode a cover before it is needed.
    function warm(id) {
        const image = getArticle(id).querySelector('.project-image img, .project-image video');
        if (image instanceof HTMLVideoElement) {
            const poster = new Image();
            poster.src = image.poster;
            return poster.decode().catch(() => {});
        }
        if (image.dataset.src) {
            // Set srcset before src so the browser selects a single candidate.
            image.srcset = image.dataset.srcset;
            image.src = image.dataset.src;
            delete image.dataset.srcset;
            delete image.dataset.src;
        }
        return image.decode().catch(() => {});
    }

    // A ready cover appears with its text. A late one fades in instead of popping.
    function revealCover() {
        const image = article.querySelector('.project-image img');
        if (!image) return;
        if (image.complete) { image.decoding = 'sync'; return; }
        image.classList.add('loading');
        for (const type of ['load', 'error']) image.addEventListener(type, () => image.classList.remove('loading'), { once: true });
    }

    function routeId() {
        const match = location.pathname.match(/^\/projects\/([a-z0-9-]+)\/?$/);
        return match && templates.has(match[1]) ? match[1] : null;
    }

    function setMetadata(id) {
        const template = templates.get(id);
        const title = template ? `${template.dataset.title} — Daniel Bilyk` : 'Projects — Daniel Bilyk';
        const description = template?.dataset.description || "I like doing things. Here is a collection of some of the things I've done.";
        document.title = title;
        document.querySelector('meta[name="description"]').content = description;
        const url = `https://bilyk.me/projects${id ? '/' + id : ''}`;
        document.querySelector('link[rel="canonical"]').href = url;
        for (const [property, content] of [['og:title', title], ['og:description', description], ['og:url', url]]) {
            document.querySelector(`meta[property="${property}"]`).content = content;
        }
    }

    // Going back returns focus to the list for keyboards and screen readers. The ring is for
    // keyboards only: Safari would draw it after a tap or a swipe as well.
    let usingKeys = false;
    document.addEventListener('keydown', () => { usingKeys = true; }, { capture: true });
    document.addEventListener('pointerdown', () => { usingKeys = false; }, { capture: true });
    function returnFocus(link) {
        if (!link) return;
        link.focus({ preventScroll: true });
        if (usingKeys) return;
        link.classList.add('quiet-focus');
        link.addEventListener('blur', () => link.classList.remove('quiet-focus'), { once: true });
    }

    function closeDialog() {
        if (dialog.open) dialog.close();
        document.body.classList.remove('project-dialog-open');
    }

    // `instant` skips the dialog's transition: on arrival, on a layout change, and when
    // the browser has already animated the swipe back.
    function present({ instant = false } = {}) {
        dialog.classList.toggle('instant', instant);
        if (!currentId || !article) {
            // The closing dialog keeps its article while it fades out.
            closeDialog();
            desktop.replaceChildren();
            empty.hidden = false;
            document.body.classList.remove('has-project');
            return;
        }
        warm(currentId);
        revealCover();
        empty.hidden = true;
        document.body.classList.add('has-project');
        if (mobile.matches) {
            if (article.parentElement !== mobileContent) mobileContent.replaceChildren(article);
            document.body.classList.add('project-dialog-open');
            if (!dialog.open) {
                dialog.showModal();
                dialog.focus({ preventScroll: true });
                dialog.scrollTop = 0;
            }
        } else {
            const hadDialog = dialog.open;
            closeDialog();
            if (article.parentElement !== desktop) desktop.replaceChildren(article);
            if (hadDialog) returnFocus(links.find(link => link.dataset.projectLink === currentId));
        }
        document.dispatchEvent(new Event('site:content'));
    }

    function renderRoute(options) {
        const nextId = routeId();
        const previousId = currentId;
        if (nextId !== currentId || !article) {
            article?.querySelector('video')?.pause();
            currentId = nextId;
            article = nextId ? getArticle(nextId) : null;
        }
        links.forEach(link => {
            if (link.dataset.projectLink === nextId) link.setAttribute('aria-current', 'true');
            else link.removeAttribute('aria-current');
        });
        setMetadata(nextId);
        present(options);
        if (!nextId && previousId) {
            returnFocus(lastTrigger?.isConnected ? lastTrigger : links.find(link => link.dataset.projectLink === previousId));
        }
    }

    function navigate(id, trigger) {
        if (currentId === id) present();
        else {
            lastTrigger = trigger;
            const depth = (history.state?.bilykProjects?.depth || 0) + 1;
            history.pushState({ ...history.state, bilykProjects: { depth } }, '', `/projects/${id}`);
            renderRoute();
        }
        if (mobile.matches) return;
        // The list stays put; the pane shows the new story from its start. Only at the very
        // end of the page does the footer push the pane up: scroll back just enough to see it.
        desktop.scrollTop = 0;
        const hiddenPart = desktop.getBoundingClientRect().top - 20;
        if (hiddenPart < 0) window.scrollBy({ top: hiddenPart, behavior: reducedMotion.matches ? 'instant' : 'smooth' });
    }

    function closeProject() {
        const depth = history.state?.bilykProjects?.depth || 0;
        if (depth > 0) history.go(-depth);
        else {
            history.replaceState({ ...history.state, bilykProjects: { depth: 0 } }, '', '/projects');
            renderRoute();
        }
    }

    for (const link of links) {
        link.addEventListener('click', event => {
            if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            navigate(link.dataset.projectLink, link);
        });
        link.addEventListener('keydown', event => {
            if (event.key === ' ') { event.preventDefault(); navigate(link.dataset.projectLink, link); }
        });
        for (const intent of ['pointerenter', 'pointerdown', 'focus']) link.addEventListener(intent, () => warm(link.dataset.projectLink));
    }

    // When the page itself is done, warm the projects on screen one at a time.
    const queue = new Set();
    let warming = false;
    async function warmQueue() {
        if (warming) return;
        warming = true;
        for (const id of queue) { queue.delete(id); await warm(id); }
        warming = false;
    }
    const onScreen = new IntersectionObserver(entries => {
        for (const entry of entries) {
            const id = entry.target.dataset.projectLink;
            if (entry.isIntersecting) queue.add(id); else queue.delete(id);
        }
        warmQueue();
    });
    const connection = navigator.connection;
    if (!connection?.saveData && !/2g/.test(connection?.effectiveType)) {
        const start = () => links.forEach(link => onScreen.observe(link));
        if (document.readyState === 'complete') start(); else window.addEventListener('load', start, { once: true });
    }

    dialog.querySelector('[data-close-project]').addEventListener('click', closeProject);
    dialog.addEventListener('cancel', event => { event.preventDefault(); closeProject(); });
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && currentId && !dialog.open) closeProject();
    });
    window.addEventListener('popstate', event => renderRoute({ instant: event.hasUAVisualTransition === true }));
    mobile.addEventListener('change', () => present({ instant: true }));
    // Reuse the server-rendered article on a direct URL, including its chosen image.
    currentId = routeId();
    article = desktop.querySelector('.project-content');
    if (article) articles.set(currentId, article);
    present({ instant: true });
}
