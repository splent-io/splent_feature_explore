// The hub's header search (templates/hooks/header_search.html): a box in
// view and a GET form to Explore, which Enter sends as it is. As the reader
// types, this script asks /search and lists the first matches under the
// box; Down goes from the box to them, Up and Down move between them and Up
// from the first goes back to the box; Escape, or a click elsewhere, closes
// the list. "See all the results in Explore" carries the words typed.

// An element with these classes and, when given, this text. The text goes
// in as text, so a stored title never becomes markup.
function headerSearchElement(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

// The icon of a row, from the icons feature's feather shim, whose SVG is
// the server's and never a stored value. Without it the row has none.
function headerSearchIcon(name) {
    const holder = headerSearchElement("span", "header-search-icon");
    const icon = window.feather && window.feather.icons[name];
    if (icon) holder.innerHTML = icon.toSvg();
    return holder;
}

// One row of the results, built from elements rather than from markup,
// since its title and subtitle are stored values.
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
        subtitle = identifier ? `${item.identifier_label || "DOI"} ${identifier}` : "Dataset";
    } else {
        const owner = item.dataset_title || item.dataset_doi || item.dataset_id;
        subtitle = owner ? `In ${owner}` : "File";
    }

    const text = headerSearchElement("span", "header-search-text d-flex flex-column");
    text.append(headerSearchElement("span", "fw-semibold text-truncate", title));
    if (subtitle) text.append(headerSearchElement("span", "small text-body-secondary text-truncate", subtitle));

    const row = headerSearchElement("a", "dropdown-item d-flex align-items-center gap-3 py-2");
    row.setAttribute("href", href);
    row.setAttribute("data-search-row", "");
    row.append(headerSearchIcon(icon), text);
    return row;
}

document.addEventListener("DOMContentLoaded", function () {
    const search = document.querySelector("[data-search]");
    if (!search) return;

    const input = search.querySelector("[data-search-input]");
    const menu = search.querySelector("[data-search-menu]");
    const spinner = search.querySelector("[data-search-spinner]");
    const resultsWrapper = search.querySelector("[data-search-results]");
    const resultsList = search.querySelector("[data-search-list]");
    const emptyWrapper = search.querySelector("[data-search-empty]");
    const all = search.querySelector("[data-search-all]");

    if (!input || !menu || !resultsWrapper || !resultsList || !emptyWrapper) return;

    const explore = all ? new URL(all.href, window.location.href) : null;
    const rows = () => Array.from(menu.querySelectorAll("[data-search-row], [data-search-all]"));

    function open() {
        menu.classList.add("show");
        input.setAttribute("aria-expanded", "true");
    }

    function close() {
        menu.classList.remove("show");
        input.setAttribute("aria-expanded", "false");
    }

    // The arrow keys between the box and the rows; Escape closes.
    search.addEventListener("keydown", (event) => {
        const list = rows();
        const index = list.indexOf(document.activeElement);
        if (event.key === "Escape") {
            close();
            input.focus();
            return;
        }
        if (!menu.classList.contains("show") || !list.length) return;
        if (event.key === "ArrowDown") {
            event.preventDefault();
            list[Math.min(index + 1, list.length - 1)].focus();
        } else if (event.key === "ArrowUp" && index >= 0) {
            event.preventDefault();
            if (index === 0) input.focus();
            else list[index - 1].focus();
        }
    });

    // A click or the focus elsewhere closes the list.
    document.addEventListener("click", (event) => {
        if (!search.contains(event.target)) close();
    });
    search.addEventListener("focusout", (event) => {
        if (!search.contains(event.relatedTarget)) close();
    });
    input.addEventListener("focus", () => {
        if (resultsList.children.length || !emptyWrapper.classList.contains("d-none")) open();
    });

    const searching = (on) => {
        if (spinner) spinner.classList[on ? "remove" : "add"]("d-none");
    };

    let timeout;
    let currentController = null;
    let lastQuerySent = "";

    input.addEventListener("input", function () {
        const query = input.value.trim();

        if (explore) {
            explore.searchParams.set("q", query);
            all.href = explore.toString();
        }
        if (timeout) clearTimeout(timeout);

        if (query.length < 2) {
            if (currentController) currentController.abort();
            currentController = null;
            searching(false);
            lastQuerySent = "";
            resultsList.replaceChildren();
            resultsWrapper.classList.add("d-none");
            emptyWrapper.classList.add("d-none");
            close();
            return;
        }

        timeout = setTimeout(() => {
            if (query === lastQuerySent) return;

            if (currentController) currentController.abort();
            const controller = new AbortController();
            currentController = controller;
            lastQuerySent = query;
            searching(true);

            fetch(`/search?q=${encodeURIComponent(query)}`, { signal: controller.signal })
                .then((response) => {
                    if (!response.ok) throw new Error("Network error");
                    return response.json();
                })
                .then((data) => {
                    // /search answers {results, total} (DC-1).
                    const hits = data.results || [];
                    resultsList.replaceChildren(...hits.map(headerSearchRow));
                    resultsWrapper.classList[hits.length ? "remove" : "add"]("d-none");
                    emptyWrapper.classList[hits.length ? "add" : "remove"]("d-none");
                    open();
                })
                .catch((err) => {
                    if (err.name === "AbortError") return;
                    console.error("Search failed", err);
                    resultsList.replaceChildren();
                    resultsWrapper.classList.add("d-none");
                    emptyWrapper.classList.remove("d-none");
                    open();
                })
                .finally(() => {
                    if (currentController === controller) {
                        currentController = null;
                        searching(false);
                    }
                });
        }, 300);
    });
});
