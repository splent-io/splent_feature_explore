// The hub's header search (templates/hooks/header_search.html). Bootstrap
// opens and closes its dropdown; this script focuses the box when it opens,
// asks /search as the reader types, lists what it answers with, and lets the
// arrow keys go from the box to the results and back.

// An element with these classes and, when given, this text. The text goes
// in as text, so a stored title never becomes markup.
function headerSearchElement(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

// A feather icon for a row. feather, the shell's icons (splent.shell),
// replaced the page's icons once, as it was parsed, so a row drawn later
// brings its own SVG, which is feather's markup and never a stored value.
// Without feather the row goes without an icon.
function headerSearchIcon(name) {
    const holder = headerSearchElement("span", "header-search-icon");
    const icon = window.feather && window.feather.icons[name];
    if (icon) holder.innerHTML = icon.toSvg();
    return holder;
}

// One row of the results, built from elements rather than from markup,
// since its title and subtitle are stored values. The row is the link, a
// dropdown item, so Bootstrap moves between the rows with the arrow keys.
function headerSearchRow(item) {
    const title = item.title || item.filename || item.content || "Untitled";
    const icon = item.type === "dataset" ? "folder" : "file";

    // A dataset opens at its landing, whatever its identifier; a file at
    // its page.
    const href = item.type === "dataset"
        ? (item.landing_path || "#")
        : (item.url || "#");

    let subtitle = "";
    if (item.type === "dataset") {
        // Its identifier, as the pages call it: a DOI, or an ID of the hub's.
        const identifier = item.doi || item.pid;
        if (identifier) {
            subtitle = `${item.identifier_label || "DOI"}: ${identifier}`;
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

    const text = headerSearchElement("span", "header-search-text d-flex flex-column");
    text.append(headerSearchElement("span", "fw-semibold text-truncate", title));
    if (subtitle) text.append(headerSearchElement("span", "small text-muted text-truncate", subtitle));

    const row = headerSearchElement("a", "dropdown-item d-flex align-items-center gap-3 py-2");
    row.setAttribute("href", href);
    row.append(headerSearchIcon(icon), text);
    return row;
}

document.addEventListener("DOMContentLoaded", function () {
    const search = document.querySelector("[data-search]");
    if (!search) return;

    const input = search.querySelector("[data-search-input]");
    const form = search.querySelector("[data-search-form]");
    const spinner = search.querySelector("[data-search-spinner]");
    const resultsWrapper = search.querySelector("[data-search-results]");
    const resultsList = search.querySelector("[data-search-list]");
    const emptyWrapper = search.querySelector("[data-search-empty]");

    if (!input || !resultsWrapper || !resultsList || !emptyWrapper) return;

    const rows = () => Array.from(resultsList.querySelectorAll(".dropdown-item"));

    // Bootstrap says on the dropdown's element when it has opened.
    search.addEventListener("shown.bs.dropdown", () => input.focus());

    // Bootstrap moves between the rows with the arrow keys, but never out of
    // a text box: Down goes from the box to the first row, and Up from the
    // first row back to the box, where Bootstrap would stay put. Bootstrap
    // reads the keys on the document as they go down to the row, and stops
    // them there, so Up is caught on the window, before it.
    input.addEventListener("keydown", (event) => {
        const first = rows()[0];
        if (event.key === "ArrowDown" && first) {
            event.preventDefault();
            first.focus();
        }
    });
    window.addEventListener("keydown", (event) => {
        if (event.key !== "ArrowUp" || event.target !== rows()[0]) return;
        event.preventDefault();
        event.stopPropagation();
        input.focus();
    }, true);

    // Enter opens the first row, instead of sending the form nowhere.
    if (form) {
        form.addEventListener("submit", (event) => {
            event.preventDefault();
            const first = rows()[0];
            if (first) window.location.assign(first.getAttribute("href"));
        });
    }

    const searching = (on) => {
        if (spinner) spinner.classList[on ? "remove" : "add"]("d-none");
    };

    let timeout;
    let currentController = null;
    let lastQuerySent = "";

    input.addEventListener("input", function () {
        const query = input.value.trim();

        if (timeout) clearTimeout(timeout);

        if (query.length >= 2) {
            timeout = setTimeout(() => {
                if (query === lastQuerySent) return;

                if (currentController) currentController.abort();
                const controller = new AbortController();
                currentController = controller;
                lastQuerySent = query;
                searching(true);

                fetch(`/search?q=${encodeURIComponent(query)}`, {
                    signal: controller.signal
                })
                .then(response => {
                    if (!response.ok) throw new Error("Network error");
                    return response.json();
                })
                .then(data => {
                    // /search answers {results, total} (DC-1).
                    const hits = data.results || [];

                    if (hits.length > 0) {
                        resultsWrapper.classList.remove("d-none");
                        emptyWrapper.classList.add("d-none");
                        resultsList.replaceChildren(...hits.map(headerSearchRow));
                    } else {
                        resultsList.replaceChildren();
                        resultsWrapper.classList.add("d-none");
                        emptyWrapper.classList.remove("d-none");
                    }
                })
                .catch(err => {
                    if (err.name === "AbortError") return;
                    console.error("Search failed", err);
                    resultsList.replaceChildren();
                    resultsWrapper.classList.add("d-none");
                    emptyWrapper.classList.remove("d-none");
                })
                .finally(() => {
                    if (currentController === controller) {
                        currentController = null;
                        searching(false);
                    }
                });
            }, 300);
        } else {
            if (currentController) currentController.abort();
            currentController = null;
            searching(false);
            lastQuerySent = "";
            // Hidden rows would still take the focus from the box.
            resultsList.replaceChildren();
            resultsWrapper.classList.add("d-none");
            emptyWrapper.classList.add("d-none");
        }
    });
});
