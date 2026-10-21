document.addEventListener('DOMContentLoaded', function () {
    const menu = document.querySelector('[data-kt-search-element="content"]');
    const toggle = document.getElementById('kt_header_search_toggle');

    if (menu && toggle) {
        // Listen for clicks on the toggle.
        toggle.addEventListener('click', function () {
            // Get the toggle's bounding rect.
            const toggleRect = toggle.getBoundingClientRect();

            // Position the menu right below the search icon.
            menu.style.position = 'fixed';
            menu.style.top = `${toggleRect.bottom}px`; // right below
            menu.style.left = `${toggleRect.left}px`; // aligned with the icon
            menu.style.transform = 'none'; // wipe any previous transform
        });
    }
});

// An element with these classes and, when given, this text. The text goes
// in as text, so a stored title never becomes markup.
function headerSearchElement(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

// One row of the results, built from elements rather than from markup,
// since its title and subtitle are stored values.
function headerSearchRow(item) {
    const title = item.title || item.filename || item.content || "Untitled";
    const icon = item.type === "dataset" ? "ki-folder" : "ki-file";

    const href = item.type === "dataset"
        ? (item.dataset_doi ? `/doi/${item.dataset_doi}` : "#")
        : (item.url || "#");

    let subtitle = "";
    if (item.type === "dataset") {
        if (item.dataset_doi) {
            subtitle = `DOI: ${item.dataset_doi}`;
        } else if (item.dataset_id) {
            subtitle = `Dataset ID: ${item.dataset_id}`;
        } else {
            subtitle = "Dataset";
        }
    } else {
        // File -> belongs to a dataset
        if (item.dataset_title) {
            subtitle = `Belongs to dataset: ${item.dataset_title}`;
        } else if (item.dataset_doi) {
            subtitle = `Belongs to dataset: ${item.dataset_doi}`;
        } else if (item.dataset_id) {
            subtitle = `Belongs to dataset: ${item.dataset_id}`;
        } else {
            subtitle = "File";
        }
    }

    const glyph = headerSearchElement("i", `ki-duotone ${icon} fs-2 text-primary`);
    glyph.append(headerSearchElement("span", "path1"), headerSearchElement("span", "path2"));
    const label = headerSearchElement("span", "symbol-label bg-light");
    label.append(glyph);
    const symbol = headerSearchElement("div", "symbol symbol-40px me-4");
    symbol.append(label);

    const link = headerSearchElement("a", "fs-6 text-gray-800 text-hover-primary fw-semibold", title);
    link.setAttribute("href", href);
    const text = headerSearchElement("div", "d-flex flex-column");
    text.append(link);
    if (subtitle) text.append(headerSearchElement("span", "fs-7 text-muted fw-semibold", subtitle));

    const row = headerSearchElement("div", "d-flex align-items-center mb-5");
    row.append(symbol, text);
    return row;
}

document.addEventListener("DOMContentLoaded", function () {
    const input = document.querySelector('[data-kt-search-element="input"]');
    if (!input) return;

    const getResultsWrapper = () => document.querySelector('[data-kt-search-element="results"]');
    const getResultsContainer = () => document.querySelector('[data-kt-search-element="results"] .scroll-y');
    const getEmptyWrapper = () => document.querySelector('[data-kt-search-element="empty"]');

    let timeout;
    let currentController = null;
    let lastQuerySent = "";

    input.addEventListener("input", function () {
        const rawQuery = input.value;
        const query = rawQuery.trim();

        if (timeout) clearTimeout(timeout);

        const resultsWrapper = getResultsWrapper();
        const resultsContainer = getResultsContainer();
        const emptyWrapper = getEmptyWrapper();

        if (!resultsWrapper || !resultsContainer || !emptyWrapper) return;

        if (query.length >= 2) {
            timeout = setTimeout(() => {
                if (query === lastQuerySent) return;

                if (currentController) currentController.abort();
                currentController = new AbortController();
                lastQuerySent = query;

                fetch(`/search?q=${encodeURIComponent(query)}`, {
                    signal: currentController.signal
                })
                .then(response => {
                    if (!response.ok) throw new Error("Network error");
                    return response.json();
                })
                .then(data => {
                    console.log(data.results)
                    if (data.results && data.results.length > 0) {
                        resultsWrapper.classList.remove("d-none");
                        emptyWrapper.classList.add("d-none");

                        let resultsArray = Array.isArray(data.results[0]) ? data.results[0] : data.results;

                        resultsContainer.replaceChildren(...resultsArray.map(headerSearchRow));

                    } else {
                        resultsWrapper.classList.add("d-none");
                        emptyWrapper.classList.remove("d-none");
                    }
                })
                .catch(err => {
                    if (err.name === "AbortError") return;
                    console.error("Search failed", err);
                    resultsWrapper.classList.add("d-none");
                    emptyWrapper.classList.remove("d-none");
                });
            }, 300);
        } else {
            if (currentController) currentController.abort();
            lastQuerySent = "";
            resultsWrapper.classList.add("d-none");
            emptyWrapper.classList.add("d-none");
        }
    });
});