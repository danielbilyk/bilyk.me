// The server renders every route. JavaScript adds selection and a mobile dialog.
const root = document.querySelector('[data-projects]');
const dialog = document.querySelector('#project-dialog');
if (root && dialog && typeof dialog.showModal === 'function') {
    const mobile = matchMedia('(max-width: 768px)');
    const desktop = document.querySelector('#selected-project');
    const mobileContent = document.querySelector('#dialog-project');
    const empty = document.querySelector('.project-empty');
    const links = [...document.querySelectorAll('[data-project-link]')];
    const templates = new Map([...document.querySelectorAll('[data-project-template]')].map(template => [template.dataset.projectTemplate, template]));
    let currentId = null;
    let article = null;
    let lastTrigger = null;
    let layoutIsMobile = null;
    document.body.classList.add('projects-enhanced');
    // A tall article scrolls naturally before sticking at its lower edge.
    function positionArticle() {
        if (!mobile.matches) desktop.style.top = `${Math.min(32, innerHeight - desktop.offsetHeight - 32)}px`;
    }
    const articleSize = new ResizeObserver(positionArticle);
    articleSize.observe(desktop);
    window.addEventListener('resize', positionArticle, { passive: true });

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

    function closeDialog() {
        if (dialog.open) dialog.close();
        document.body.classList.remove('project-dialog-open');
    }

    function present() {
        if (!currentId || !article) {
            closeDialog();
            desktop.replaceChildren();
            mobileContent.replaceChildren();
            empty.hidden = false;
            document.body.classList.remove('has-project');
            layoutIsMobile = mobile.matches;
            return;
        }
        empty.hidden = true;
        document.body.classList.add('has-project');
        if (mobile.matches) {
            if (article.parentElement !== mobileContent) mobileContent.replaceChildren(article);
            document.body.classList.add('project-dialog-open');
            if (!dialog.open) { dialog.showModal(); dialog.scrollTop = 0; }
        } else {
            const hadDialog = dialog.open;
            closeDialog();
            if (article.parentElement !== desktop) desktop.replaceChildren(article);
            if (hadDialog) links.find(link => link.dataset.projectLink === currentId)?.focus({ preventScroll: true });
        }
        layoutIsMobile = mobile.matches;
        document.dispatchEvent(new Event('site:content'));
    }

    function renderRoute() {
        const nextId = routeId();
        const previousId = currentId;
        if (nextId !== currentId || !article) {
            // Dispose the previous media before replacing it: no stale callbacks or preload races.
            article?.querySelectorAll('video').forEach(video => { video.pause(); video.removeAttribute('src'); video.load(); });
            article?.remove();
            currentId = nextId;
            article = nextId ? templates.get(nextId).content.firstElementChild.cloneNode(true) : null;
        }
        links.forEach(link => {
            if (link.dataset.projectLink === nextId) link.setAttribute('aria-current', 'true');
            else link.removeAttribute('aria-current');
        });
        setMetadata(nextId);
        present();
        if (!nextId && previousId) {
            const target = lastTrigger?.isConnected ? lastTrigger : links.find(link => link.dataset.projectLink === previousId);
            target?.focus({ preventScroll: true });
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
        // Choosing an item low in the list must reveal the new story's beginning.
        if (!mobile.matches && article.querySelector('.project-heading').getBoundingClientRect().top < 24) {
            window.scrollTo({ top: Math.max(0, scrollY + root.getBoundingClientRect().top - 32), behavior: 'instant' });
        }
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
    }
    dialog.querySelector('[data-close-project]').addEventListener('click', closeProject);
    dialog.addEventListener('cancel', event => { event.preventDefault(); closeProject(); });
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && currentId && !dialog.open) closeProject();
    });
    window.addEventListener('popstate', renderRoute);
    mobile.addEventListener('change', () => {
        if (layoutIsMobile !== mobile.matches) present();
    });
    // Reuse the server-rendered article on a direct URL, including its chosen image.
    currentId = routeId();
    article = desktop.querySelector('.project-content');
    if (currentId && !article) article = templates.get(currentId).content.firstElementChild.cloneNode(true);
    present();
}
