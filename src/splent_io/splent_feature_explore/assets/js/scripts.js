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

const debouncedSearch = debounce(() => runSearch(true), 300);

function bindFilters() {
    const explore = form();
    // Typing waits for a pause; a choice searches at once.
    explore.addEventListener('input', (event) => {
        if (event.target.matches('input[type="search"], input[type="text"], input[type="number"]')) debouncedSearch();
    });
    explore.addEventListener('change', (event) => {
        if (event.target.matches('select, input[type="date"], input[type="checkbox"], input[type="radio"]')) runSearch(true);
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
        clearField(document.getElementById(chip.dataset.clear) || explore.elements[chip.dataset.clear]);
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
    // A value of a facet's list: its label, without its count.
    if (field.closest('[data-facet-list]')) {
        return document.querySelector(`label[for="${field.id}"] span`)?.textContent.trim() || field.value;
    }
    if (field.type === 'checkbox') return '';
    return field.value.trim();
}

// A value of a facet's list is named by the facet, not by its own label.
function chipName(field) {
    if (field.closest('[data-facet-list]')) {
        return field.closest('fieldset')?.querySelector('legend')?.textContent.trim() || field.name;
    }
    return fieldName(field);
}

// The filters in force (the words and the order apart), each a button that
// removes it, and one that removes them all.
function drawApplied() {
    const holder = document.getElementById('applied-filters');
    if (!holder) return 0;
    const applied = Array.from(form().elements).filter((field) => field.name
        && !['q', 'sorting', 'type'].includes(field.name)
        && (field.type === 'checkbox' || field.type === 'radio' ? field.checked : field.value.trim()));
    const chips = applied.map((field) => {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'btn btn-sm btn-light explore-chip';
        chip.dataset.clear = field.id || field.name;
        const name = document.createElement('span');
        name.className = 'text-body-secondary';
        name.textContent = chipName(field);
        const value = fieldValue(field);
        const close = document.createElement('span');
        close.setAttribute('aria-hidden', 'true');
        close.className = 'ms-1';
        close.textContent = '×';
        chip.append(name);
        if (value) chip.append(` ${value}`);
        chip.append(close);
        chip.setAttribute('aria-label', say('remove', { filter: `${chipName(field)} ${value}`.trim() }));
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
            if (reset) {
                sayCount(data.total ?? data.results.length, filters);
                drawCounts(data.facets || {});
            }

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

    const icons = resultIcons();

    results.forEach(result => {
        // Each source's own card (the card of its search source). The votes
        // are rating's: a hub without rating has no such field.
        const card = document.getElementById(`card-${result.type}`);
        if (!card) return;
        const rated = result.likes !== undefined;
        const disliked = result.dislikes !== undefined;
        const html = Mustache.render(card.innerHTML, { ...result, rated, disliked, icons });
        // Mustache escaped every value it drew, so the card holds no
        // stored markup until its description slot is filled below.
        const drawn = document.createElement('template');
        drawn.innerHTML = html;
        const slot = drawn.content.querySelector('[data-result-description]');
        if (slot) fillDescription(slot, result.description);
        container.appendChild(drawn.content);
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


// How many results each choice leaves, from the answer: the values of a
// list drawn again (those chosen kept, so a choice can always be undone),
// the count of a yes, the least and most of a range as its placeholders,
// and how many results each source has.
function drawCounts(facets) {
    document.querySelectorAll('[data-facet-list]').forEach((list) => {
        const key = list.dataset.facetList;
        const values = Array.isArray(facets[key]) ? facets[key] : [];
        const chosen = Array.from(list.querySelectorAll('input:checked')).map((input) => ({
            value: input.value,
            label: document.querySelector(`label[for="${input.id}"] span`)?.textContent || input.value,
        }));
        const shown = values.map((item) => ({ value: String(item.value), label: String(item.label), count: item.count }));
        chosen.forEach((item) => {
            if (!shown.some((value) => value.value === item.value)) shown.push({ ...item, count: 0 });
        });
        const picked = new Set(chosen.map((item) => item.value));
        list.replaceChildren(...shown.map((item, index) => {
            const row = document.createElement('li');
            row.className = 'form-check';
            const input = document.createElement('input');
            input.className = 'form-check-input';
            input.type = 'checkbox';
            input.id = `facet-${key}-${index + 1}`;
            input.name = key;
            input.value = item.value;
            input.checked = picked.has(item.value);
            const label = document.createElement('label');
            label.className = 'form-check-label d-flex justify-content-between gap-2';
            label.htmlFor = input.id;
            const name = document.createElement('span');
            name.textContent = item.label;
            const count = document.createElement('span');
            count.className = 'text-body-secondary small';
            count.dataset.count = '';
            count.textContent = item.count;
            label.append(name, count);
            row.append(input, label);
            return row;
        }));
    });
    document.querySelectorAll('fieldset[data-facet-kind="boolean"]').forEach((set) => {
        const yes = (facets[set.dataset.facet] || []).find((item) => item.value === true);
        const count = set.querySelector('[data-count]');
        if (count) count.textContent = yes ? yes.count : 0;
    });
    document.querySelectorAll('fieldset[data-facet-kind="range"]').forEach((set) => {
        const bounds = facets[set.dataset.facet] || {};
        ['min', 'max'].forEach((end) => {
            const input = set.querySelector(`input[name$="_${end}"]`);
            if (input) input.placeholder = bounds[end] != null ? Math.round(bounds[end]) : '';
        });
    });
    // A facet with nothing to offer and nothing chosen hides, and a group
    // whose facets all hide with it.
    document.querySelectorAll('fieldset[data-facet]').forEach((set) => {
        const found = facets[set.dataset.facet];
        const kind = set.dataset.facetKind;
        let has;
        if (kind === 'range') has = !!found && (found.min != null || found.max != null);
        else if (kind === 'boolean') has = (found || []).some((item) => item.value === true && item.count);
        else has = Array.isArray(found) && found.length > 0;
        const chosen = Array.from(set.querySelectorAll('input')).some((input) =>
            (input.type === 'checkbox' ? input.checked : input.value.trim() !== ''));
        set.hidden = !has && !chosen;
    });
    document.querySelectorAll('[data-facet-group]').forEach((group) => {
        group.hidden = Array.from(group.querySelectorAll('fieldset[data-facet]')).every((set) => set.hidden);
    });
    const sources = facets.type || {};
    document.querySelectorAll('[data-source-count]').forEach((span) => {
        const n = sources[span.dataset.sourceCount];
        span.textContent = n != null ? n : '';
    });
}
