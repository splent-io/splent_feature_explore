// The explore page (templates/explore/index.html): it asks /api/v1/search
// as the filters change and draws each result with the page's Mustache
// templates. Bootstrap is the shell's (a peerDependency, window.bootstrap).
import { Tooltip } from 'bootstrap';
import Mustache from 'mustache';

Mustache.tags = ['[[', ']]'];

document.addEventListener('DOMContentLoaded', () => {
    bindFilters();
    setupDateValidation();
    runSearch(); // initial load
});

function debounce(fn, delay=300) {
    let timeoutId;
    return (...args) => {
        clearTimeout(timeoutId);
        timeoutId = setTimeout(() => fn(...args), delay);
    };
}

function setupDateValidation() {
    const fromInput = document.getElementById('filter-date-from');
    const toInput = document.getElementById('filter-date-to');
    const dateError = document.getElementById('date-error');

    if (!fromInput || !toInput) return;

    const validate = () => {
        const from = new Date(fromInput.value);
        const to = new Date(toInput.value);

        if (fromInput.value && toInput.value && to < from) {
            dateError.classList.remove('d-none');
            toInput.classList.add('is-invalid');
        } else {
            dateError.classList.add('d-none');
            toInput.classList.remove('is-invalid');
        }
    };

    fromInput.addEventListener('change', validate);
    toInput.addEventListener('change', validate);
}

const debouncedSearch = debounce(() => runSearch(true), 300);

function bindFilters() {
    ['#search-query', '#filter-tags'].forEach(selector => {
        const el = document.querySelector(selector);
        if (el) {
            el.addEventListener('input', debouncedSearch);
        }
    });

    ['#filter-publication-type', '#filter-sorting', '#filter-date-from', '#filter-date-to', '#filter-year', '#filter-only-authors'].forEach(selector => {
        const el = document.querySelector(selector);
        if (el) {
            el.addEventListener('change', () => runSearch(true));
        }
    });
    // The ranges of the facets the product's features offer.
    facetInputs().forEach(el => el.addEventListener('change', () => runSearch(true)));

    document.getElementById('clear-filters').addEventListener('click', () => {
        document.getElementById('search-query').value = '';
        document.getElementById('filter-publication-type').value = '';
        // The first order, the best match, which without words is the newest.
        document.getElementById('filter-sorting').selectedIndex = 0;
        document.getElementById('filter-tags').value = '';
        document.getElementById('filter-date-from').value = '';
        document.getElementById('filter-date-to').value = '';
        facetInputs().forEach(el => { el.value = ''; });
        document.getElementById('filter-year').value = '';
        document.getElementById('filter-only-authors').checked = false;
        runSearch(true);
    });
}




// The inputs of the facets' ranges, each sent as its data-facet-param
// (features_min, models_max...).
function facetInputs() {
    return document.querySelectorAll('[data-facet-param]');
}

export function setPublicationTypeFilter(type) {
    document.getElementById('filter-publication-type').value = type;
    runSearch();
}

export function addTagToQuery(tag) {
    document.getElementById('search-query').value = tag;
    runSearch();
}

// The feather icons the result cards draw, by the name the templates use.
// feather, the shell's icons (splent.shell), replaced the page's icons once,
// as it was parsed, so a card drawn later brings its own SVG: feather's
// markup, which the [[& icons.name]] tags draw unescaped and which is never
// a stored value. Without feather the cards go without icons.
const RESULT_ICONS = {
    like: 'thumbs-up',
    dislike: 'thumbs-down',
    author: 'user',
    view: 'eye',
    download: 'download',
    copy: 'copy',
};

function resultIcons() {
    const icons = {};
    Object.entries(RESULT_ICONS).forEach(([key, name]) => {
        const icon = window.feather && window.feather.icons[name];
        icons[key] = icon ? icon.toSvg({ class: 'explore-icon', 'aria-hidden': 'true' }) : '';
    });
    return icons;
}

let currentPage = 1;
const pageSize = 10;
let isFetching = false;
let activeController = null;
let latestRequestId = 0;
let hasMore = true;

// Track mouse button state to prevent DOM clearing mid-click
let isMouseDown = false;
document.addEventListener('mousedown', () => { isMouseDown = true; });
document.addEventListener('mouseup', () => { isMouseDown = false; });

function runSearch(reset = true) {
    const fromInput = document.getElementById('filter-date-from');
    const toInput = document.getElementById('filter-date-to');
    const dateError = document.getElementById('date-error');

    const fromDate = fromInput.value ? new Date(fromInput.value) : null;
    const toDate = toInput.value ? new Date(toInput.value) : null;

    if (fromDate && toDate && toDate < fromDate) {
        dateError?.classList.remove('d-none');
        toInput.classList.add('is-invalid');
        return;
    }

    dateError?.classList.add('d-none');
    toInput.classList.remove('is-invalid');

    if (reset) {
        currentPage = 1;
        hasMore = true;
        if (activeController) {
            activeController.abort();
        }
    } else if (isFetching || !hasMore) {
        return;
    }

    const query = document.getElementById('search-query').value.trim();
    const publication_type = document.getElementById('filter-publication-type').value;
    const sorting = document.getElementById('filter-sorting').value;
    const tags = document.getElementById('filter-tags').value.trim();
    const date_from = fromInput.value;
    const date_to = toInput.value;
    const year = document.getElementById('filter-year').value;
    const only_with_authors = document.getElementById('filter-only-authors').checked;

    const params = new URLSearchParams({
        q: query,
        publication_type: publication_type,
        sorting: sorting,
        page: currentPage,
        size: pageSize
    });

    if (tags) params.append('tags', tags);
    if (date_from) params.append('date_from', date_from);
    if (date_to) params.append('date_to', date_to);
    facetInputs().forEach(el => {
        if (el.value) params.append(el.dataset.facetParam, el.value);
    });
    if (year) params.append('year', year);
    if (only_with_authors) params.append('only_with_authors', 'true');

    const requestId = ++latestRequestId;
    const controller = new AbortController();
    activeController = controller;
    isFetching = true;

    if (reset) {
        renderSkeletons(3);
    } else {
        renderSkeletons(1, /* append */ true);
    }

    fetch(`/api/v1/search?${params.toString()}`, { signal: controller.signal })
        // A request the API refuses (a 400 that names the filter) or an
        // index that is down finds nothing, rather than breaking the page.
        .then(res => (res.ok ? res.json() : { results: [] }))
        .then(data => {
            if (requestId !== latestRequestId) {
                return;
            }

            const append = !reset;
            if (data.results.length < pageSize) {
                hasMore = false;
            }
            renderResults(data.results, append);

            if (data.results.length > 0) {
                currentPage++;
            }
        })
        .catch(err => {
            if (err.name !== 'AbortError') {
                console.error('Search failed', err);
            }
        })
        .finally(() => {
            if (activeController === controller) {
                activeController = null;
                isFetching = false;
            }
            clearSkeletons();
        });
}



window.addEventListener('scroll', () => {
    if (window.innerHeight + window.scrollY >= document.body.offsetHeight - 200) {
        runSearch(false); // load more without resetting
    }
});


function renderResults(results, append = false) {
    // If the user has a mouse button held down (mid-click), defer the render
    // so we don't destroy the link element between mousedown and mouseup.
    if (!append && isMouseDown) {
        document.addEventListener('mouseup', function handler() {
            document.removeEventListener('mouseup', handler);
            renderResults(results, append);
        }, { once: true });
        return;
    }

    const container = document.getElementById('results-container');
    const notFound = document.getElementById('no-results');

    clearSkeletons();

    if (!append) {
        container.innerHTML = '';
    }

    if (!results || results.length === 0) {
        if (!append) notFound.classList.remove('d-none');
        return;
    }

    notFound.classList.add('d-none');

    const datasetTemplate = document.getElementById('result-template').innerHTML;
    const hubfileTemplate = document.getElementById('hubfile-template').innerHTML;
    const icons = resultIcons();

    results.forEach(result => {
        let html = '';
        if (result.type === 'dataset') {
            // The votes are rating's facets: a hub without rating, or that
            // takes no dislikes, has no such field on its results.
            const rated = result.likes !== undefined;
            const disliked = result.dislikes !== undefined;
            html = Mustache.render(datasetTemplate, { ...result, rated, disliked, icons });
        } else if (result.type === 'hubfile') {
            html = Mustache.render(hubfileTemplate, { ...result, icons });
        }
        // Mustache escaped every value it drew, so the card holds no
        // stored markup until its description slot is filled below.
        const card = document.createElement('template');
        card.innerHTML = html;
        const slot = card.content.querySelector('[data-result-description]');
        if (slot) fillDescription(slot, result.description);
        container.appendChild(card.content);
    });

    // The shell started the tooltips the page had when it was parsed; the
    // cards just drawn start theirs here, once each.
    container.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(el => {
        Tooltip.getOrCreateInstance(el);
    });
}

// A dataset's description is the one stored value drawn as markup. The API
// cleans it with the framework's sanitize_html, the allowlist the rich_text
// filter of the dataset pages uses, and it is parsed here in a document of
// its own, where no script runs and nothing loads, before its nodes move
// into the card. Scripts parsed that way never run, even once moved.
function fillDescription(slot, html) {
    const parsed = new DOMParser().parseFromString(html || '', 'text/html');
    slot.replaceChildren(...parsed.body.childNodes);
}

// --- Skeleton loaders -------------------------------------------------
function renderSkeletons(count, append = false) {
    const container = document.getElementById('results-container');
    const tpl = document.getElementById('dataset-skeleton-template');
    if (!container || !tpl) return;
    if (!append) container.innerHTML = '';
    document.getElementById('no-results')?.classList.add('d-none');
    for (let i = 0; i < count; i++) {
        const node = tpl.content.firstElementChild.cloneNode(true);
        node.classList.add('js-skeleton-placeholder');
        container.appendChild(node);
    }
}

function clearSkeletons() {
    document.querySelectorAll('.js-skeleton-placeholder').forEach(el => el.remove());
}
