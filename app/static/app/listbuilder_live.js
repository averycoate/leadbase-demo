(() => {
    const form = document.getElementById("listBuilderForm");
    const panel = document.querySelector(".workspace .results-panel");
    const box = document.getElementById("lbMap");
    if (!form || !panel || !box || !window.fetch || !window.DOMParser || !window.history || !history.pushState) return;
    if (form.hasAttribute("data-explore-block")) return;  // look-around accounts: the popup handles searches

    let pending = null;
    let shown = location.pathname + location.search;

    function formUrl() {
        const params = new URLSearchParams(new FormData(form));
        return form.getAttribute("action").split("?")[0] + "?" + params.toString();
    }

    function runScripts(root) {   // scripts inside swapped-in HTML don't run on their own
        root.querySelectorAll("script").forEach(old => {
            const fresh = document.createElement("script");
            fresh.textContent = old.textContent;
            old.replaceWith(fresh);
        });
    }

    function syncFilterCard(doc) {   // phones: the "Show filters" toggle appears once you've searched
        const card = document.getElementById("filterCard");
        const newCard = doc.getElementById("filterCard");
        if (!card || !newCard) return;
        if (newCard.classList.contains("collapsible-phone") && !card.classList.contains("collapsible-phone")) {
            card.classList.add("collapsible-phone");
            const toggle = newCard.querySelector(".phone-filter-toggle");
            const before = card.querySelector("#moreFiltersButton");
            if (toggle && before && !card.querySelector(".phone-filter-toggle")) before.parentNode.insertBefore(toggle, before);
        }
    }

    function go(url, options) {
        options = options || {};
        if (pending) pending.abort();
        const controller = new AbortController();
        pending = controller;
        panel.setAttribute("aria-busy", "true");
        panel.classList.add("is-loading");
        fetch(url, { credentials: "same-origin", signal: controller.signal, headers: { "X-Requested-With": "fetch" } })
            .then(response => {
                if (!response.ok || response.redirected) throw new Error("reload");
                return response.text();
            })
            .then(html => {
                const doc = new DOMParser().parseFromString(html, "text/html");
                const newPanel = doc.querySelector(".workspace .results-panel");
                const newBox = doc.getElementById("lbMap");
                if (!newPanel || !newBox) throw new Error("reload");
                panel.innerHTML = newPanel.innerHTML;
                runScripts(panel);
                if (options.push !== false) history.pushState({ lb: true }, "", url);
                shown = location.pathname + location.search;
                const bounds = newBox.dataset.bounds || "";
                box.dataset.query = newBox.dataset.query || "";
                box.dataset.bounds = bounds;
                const boundsInput = document.getElementById("mapBoundsInput");
                if (boundsInput) boundsInput.value = bounds;
                const size = doc.getElementById("page_size_input");
                if (size && document.getElementById("page_size_input")) document.getElementById("page_size_input").value = size.value;
                syncFilterCard(doc);
                if (doc.title) document.title = doc.title;
                if (window.lbBindResults) window.lbBindResults(box.dataset.query);
                if (window.lbMapRefresh) window.lbMapRefresh(box.dataset.query, bounds);
                if (options.scroll) panel.scrollIntoView({ block: "start", behavior: "smooth" });
            })
            .catch(error => {
                if (error && error.name === "AbortError") return;
                window.location.href = url;  // fall back to a normal page load
            })
            .finally(() => {
                if (pending !== controller) return;
                pending = null;
                panel.removeAttribute("aria-busy");
                panel.classList.remove("is-loading");
            });
    }
    window.lbGo = go;

    // The search form (Search Properties, removing a filter chip, "Search this area", "Clear the area").
    // Runs after the page's other submit handlers, so anything that stops a search still stops it.
    form.addEventListener("submit", event => {
        if (event.defaultPrevented) return;
        event.preventDefault();
        const phone = window.matchMedia && window.matchMedia("(max-width: 860px)").matches;
        go(formUrl(), { scroll: phone });
    });
    // Links and buttons that call form.submit() directly (e.g. "show them" for hidden properties).
    form.submit = () => {
        if (form.requestSubmit) form.requestSubmit();
        else go(formUrl());
    };

    // Next / previous page.
    panel.addEventListener("click", event => {
        const link = event.target.closest("a.pagination-arrow");
        if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.button) return;
        event.preventDefault();
        go(link.href, { scroll: true });
    });

    // Back / Forward between searches: load that search the normal way (the form shows its filters).
    // Jumping to a "#..." link on the page also fires popstate; only a different search reloads.
    window.addEventListener("popstate", () => {
        if (location.pathname + location.search !== shown) window.location.reload();
    });
})();
