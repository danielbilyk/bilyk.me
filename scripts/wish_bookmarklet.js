(() => {
    const nodes = [];
    const walk = node => {
        if (Array.isArray(node)) node.forEach(walk);
        else if (node && typeof node === 'object') { nodes.push(node); walk(node['@graph']); walk(node.mainEntity); }
    };
    for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
        try { walk(JSON.parse(script.textContent)); } catch (error) {}
    }
    const first = value => Array.isArray(value) ? value[0] : value;
    const meta = (...names) => {
        for (const name of names) {
            const tag = document.querySelector(['property', 'name', 'itemprop'].map(key => `[${key}="${name}"]`).join());
            const value = tag && (tag.content || tag.getAttribute('src') || tag.href);
            if (value) return value.trim();
        }
        return '';
    };
    const product = nodes.find(node => node.name && /Product|VideoGame|Book|Music|Event|Course|Application/.test(node['@type'])) || {};
    const offer = first(product.offers) || first((first(product.hasVariant) || {}).offers) || {};
    const terms = first(offer.priceSpecification) || {};
    const price = offer.price || offer.lowPrice || terms.price || meta('product:price:amount', 'og:price:amount', 'price');
    const currency = offer.priceCurrency || terms.priceCurrency || meta('product:price:currency', 'og:price:currency', 'priceCurrency');
    const image = first(product.image);
    const picture = (image && (image.url || image.contentUrl)) || image || meta('og:image:secure_url', 'og:image', 'twitter:image', 'image');
    const heading = document.querySelector('h1');
    const name = product.name || meta('og:title') || (heading && heading.innerText) || document.title;
    location.href = 'https://github.com/danielbilyk/bilyk.me/issues/new?' + new URLSearchParams({
        template: 'wish.yml', title: 'Wish', link: location.href.split('#')[0], name: name.trim().replace(/\s+/g, ' '),
        price: price ? `${price} ${currency}`.trim() : '', picture: picture ? new URL(picture, location.href).href : ''
    });
})()
