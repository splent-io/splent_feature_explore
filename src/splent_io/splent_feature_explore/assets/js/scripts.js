// The explore page (templates/explore/index.html): one GET form whose
// fields carry the names /api/v1/search takes. As they change, the page asks
// the API, draws each result with the page's Mustache templates, writes the
// search back to the address (history.replaceState, so a reload, the back
// button and a shared link keep it), says how many results there are and
// lists the filters in force, each with a button that removes it. More
// results come with "Show more results", not as the page scrolls. What it
// says comes from #explore-config, in the page's language. Bootstrap is the
// shell's (a peerDependency, window.bootstrap).
import { Tooltip } from 'bootstrap';
import Mustache from 'mustache';

Mustache.tags = ['[[', ']]'];

const form = () => document.getElementById('explore-form');
let words = {};

document.addEventListener('DOMContentLoaded', () => {
    if (!form()) return;
    words = JSON.parse(document.getElementById('explore-config')?.textContent || '{}');
    bindFilters();
    setupDateValidation();
    runSearch(); // the search the address asks for
});

const say = (key, values = {}) => Object.entries(values)
    .reduce((text, [name, value]) => text.replace(`%(${name})s`, value), words[key] || key);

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
            toInput.setAttribute('aria-invalid', 'true');
        } else {
            dateError.classList.add('d-none');
            toInput.classList.remove('is-invalid');
            toInput.removeAttribute('aria-invalid');
        }
    };

    fromInput.addEventListener('change', validate);
    toInput.addEventListener('change', validate);
}

const debouncedSearch = debounce(() => runSearch(true), 300);

function bindFilters() {
    const explore = form();
    // Typing waits for a pause; a choice searches at once.
    explore.addEventListener('input', (event) => {
        if (event.target.matches('input[type="search"], input[type="text"], input[type="number"]')) debouncedSearch();
    });
    explore.addEventListener('change', (event) => {
        if (event.target.matches('select, input[type="date"], input[type="checkbox"]')) runSearch(true);
    });
    explore.addEventListener('submit', (event) => {
        event.preventDefault();
        runSearch(true);
    });
    document.getElementById('load-more')?.addEventListener('click', () => runSearch(false));
    ['clear-filters', 'no-results-clear'].forEach((id) => {
        document.getElementById(id)?.addEventListener('click', (event) => {
            event.preventDefault();
            clearAll();
        });
    });
    document.getElementById('applied-filters')?.addEventListener('click', (event) => {
        const chip = event.target.closest('[data-clear]');
        if (!chip) return;
        if (chip.dataset.clear === '*') {
            clearAll(true);
            return;
        }
        clearField(explore.elements[chip.dataset.clear]);
        runSearch(true);
        document.getElementById('search-query')?.focus();
    });
}

function clearField(field) {
    if (!field) return;
    if (field.type === 'checkbox') field.checked = false;
    else if (field.tagName === 'SELECT') field.selectedIndex = 0;
    else field.value = '';
}

// Every filter back to nothing; the words too, unless only the filters go.
function clearAll(keepWords = false) {
    Array.from(form().elements).forEach((field) => {
        if (!field.name || (keepWords && field.name === 'q')) return;
        clearField(field);
    });
    runSearch(true);
}

// The fields with a value, as the API names them.
function formParams() {
    const params = new URLSearchParams();
    new FormData(form()).forEach((value, name) => {
        const text = String(value).trim();
        if (text) params.append(name, text);
    });
    return params;
}

// What a field is called on the page: its label, or its fieldset's legend
// and its own label for the two ends of a range.
function fieldName(field) {
    const label = document.querySelector(`label[for="${field.id}"]`)?.textContent.trim() || field.name;
    const legend = field.closest('fieldset')?.querySelector('legend')?.textContent.trim();
    return legend ? `${legend}, ${label.toLowerCase()}` : label;
}

function fieldValue(field) {
    if (field.tagName === 'SELECT') return field.options[field.selectedIndex]?.text.trim() || field.value;
    if (field.type === 'checkbox') return '';
    return field.value.trim();
}

// The filters in force (the words and the order apart), each a button that
// removes it, and one that removes them all.
function drawApplied() {
    const holder = document.getElementById('applied-filters');
    if (!holder) return 0;
    const applied = Array.from(form().elements).filter((field) => field.name
        && !['q', 'sorting'].includes(field.name)
        && (field.type === 'checkbox' ? field.checked : field.value.trim()));
    const chips = applied.map((field) => {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'btn btn-sm btn-light explore-chip';
        chip.dataset.clear = field.name;
        const name = document.createElement('span');
        name.className = 'text-body-secondary';
        name.textContent = fieldName(field);
        const value = fieldValue(field);
        const close = document.createElement('span');
        close.setAttribute('aria-hidden', 'true');
        close.className = 'ms-1';
        close.textContent = '×';
        chip.append(name);
        if (value) chip.append(` ${value}`);
        chip.append(close);
        chip.setAttribute('aria-label', say('remove', { filter: `${fieldName(field)} ${value}`.trim() }));
        return chip;
    });
    if (chips.length > 1) {
        const all = document.createElement('button');
        all.type = 'button';
        all.className = 'btn btn-sm btn-link';
        all.dataset.clear = '*';
        all.textContent = say('removeAll');
        chips.push(all);
    }
    holder.replaceChildren(...chips);
    holder.classList.toggle('d-none', chips.length === 0);
    const count = document.querySelector('[data-filter-count]');
    if (count) count.textContent = applied.length ? `(${applied.length})` : '';
    return applied.length;
}

function sayCount(total, filters) {
    const heading = document.getElementById('results-count');
    if (heading) heading.textContent = total === 1 ? say('one') : say('many', { n: total.toLocaleString() });
    const query = document.getElementById('search-query')?.value.trim();
    const title = document.getElementById('no-results-title');
    const hint = document.getElementById('no-results-hint');
    if (title) title.textContent = query ? say('noneFor', { q: `«${query}»` }) : say('none');
    if (hint) {
        const narrowed = filters === 1 ? say('noneFilteredOne') : say('noneFiltered', { n: filters });
        hint.textContent = filters ? narrowed : say('noneHint');
    }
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

    if (fromInput?.value && toInput?.value && new Date(toInput.value) < new Date(fromInput.value)) {
        document.getElementById('date-error')?.classList.remove('d-none');
        toInput.classList.add('is-invalid');
        return;
    }

    if (reset) {
        currentPage = 1;
        hasMore = true;
        if (activeController) {
            activeController.abort();
        }
    } else if (isFetching || !hasMore) {
        return;
    }

    const search = formParams();
    if (reset) {
        // The address says the search, so it can be reloaded and shared.
        const address = search.toString();
        window.history.replaceState(null, '', address ? `?${address}` : window.location.pathname);
    }
    const filters = drawApplied();

    const params = new URLSearchParams(search);
    params.set('page', currentPage);
    params.set('size', pageSize);

    const requestId = ++latestRequestId;
    const controller = new AbortController();
    activeController = controller;
    isFetching = true;
    const more = document.getElementById('load-more');
    more?.classList.add('d-none');

    if (reset) {
        renderSkeletons(3);
    } else {
        renderSkeletons(1, /* append */ true);
    }

    fetch(`/api/v1/search?${params.toString()}`, { signal: controller.signal })
        // A request the API refuses (a 400 that names the filter) or an
        // index that is down finds nothing, rather than breaking the page.
        .then(res => (res.ok ? res.json() : { results: [], total: 0 }))
        .then(data => {
            if (requestId !== latestRequestId) {
                return;
            }

            const append = !reset;
            const loaded = (currentPage - 1) * pageSize + data.results.length;
            hasMore = data.results.length === pageSize && loaded < (data.total ?? Infinity);
            renderResults(data.results, append);
            if (reset) sayCount(data.total ?? data.results.length, filters);

            if (data.results.length > 0) {
                currentPage++;
            }
            more?.classList.toggle('d-none', !hasMore);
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
