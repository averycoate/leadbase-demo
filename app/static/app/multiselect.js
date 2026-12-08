(() => {
    const SEARCH_THRESHOLD = 8;
    let openGroup = null;

    function labelText(label) {
        const copy = label.cloneNode(true);
        copy.querySelectorAll(".ms-count").forEach(count => { count.remove(); });   // "Columbus Leads", not "Columbus Leads 2"
        return copy.textContent.replace(/\s+/g, " ").trim();
    }

    function summary(group) {
        const checked = [...group.querySelectorAll("input[type=checkbox]:checked")];
        if (!checked.length) return group.dataset.placeholder || "Any";
        const first = labelText(checked[0].closest("label"));
        return checked.length === 1 ? first : first + " + " + (checked.length - 1) + " more";
    }

    function refresh(group) {
        const button = group.parentElement.querySelector(":scope > .ms-button");
        if (!button) return;
        const count = group.querySelectorAll("input[type=checkbox]:checked").length;
        button.querySelector(".ms-text").textContent = summary(group);
        button.classList.toggle("ms-active", count > 0);
    }

    function ticked(group) {
        return [...group.querySelectorAll("input:checked")].map(box => box.name + "=" + box.value).join(",");
    }

    function close(group) {
        if (!group) return;
        const wasOpen = group.classList.contains("ms-open");
        group.classList.remove("ms-open");
        if (wasOpen && group.hasAttribute("data-autosubmit") && ticked(group) !== group.dataset.msOpenedWith) {
            const form = group.closest("form");
            if (form) (form.requestSubmit ? form.requestSubmit() : form.submit());
        }
        const button = group.parentElement.querySelector(":scope > .ms-button");
        if (button) button.setAttribute("aria-expanded", "false");
        if (openGroup === group) openGroup = null;
    }

    function open(group) {
        if (openGroup && openGroup !== group) close(openGroup);
        group.classList.add("ms-open");
        group.dataset.msOpenedWith = ticked(group);
        group.parentElement.querySelector(":scope > .ms-button").setAttribute("aria-expanded", "true");
        openGroup = group;
        const search = group.querySelector(".ms-search");
        const first = search || group.querySelector("input[type=checkbox]");
        if (first) first.focus();  // an empty list, like "No tags yet", has nothing to focus
    }

    function enhance(group, index) {
        if (group.dataset.msReady) return;
        group.dataset.msReady = "1";
        const wrapper = document.createElement("div");
        wrapper.className = group.hasAttribute("data-inline") ? "ms ms-inline" : "ms";
        group.parentNode.insertBefore(wrapper, group);
        const id = group.id || "ms-list-" + index;
        group.id = id;

        const button = document.createElement("button");
        button.type = "button";
        button.className = "ms-button";
        button.setAttribute("aria-haspopup", "true");
        button.setAttribute("aria-expanded", "false");
        button.setAttribute("aria-controls", id);
        const groupName = group.getAttribute("aria-label");
        if (groupName) button.setAttribute("aria-label", groupName + ": choose one or more");
        button.innerHTML = '<span class="ms-text"></span><span class="ms-caret" aria-hidden="true">▾</span>';
        wrapper.appendChild(button);
        wrapper.appendChild(group);
        group.classList.add("ms-panel");

        const options = group.querySelectorAll(":scope > label");
        const tools = document.createElement("div");
        tools.className = "ms-tools";
        if (options.length > SEARCH_THRESHOLD) {
            const search = document.createElement("input");
            search.type = "search";
            search.className = "ms-search";
            search.placeholder = "Search…";
            search.setAttribute("aria-label", "Search " + (groupName || "options"));
            search.addEventListener("input", () => {
                const q = search.value.trim().toLowerCase();
                options.forEach(label => {
                    label.hidden = q !== "" && !labelText(label).toLowerCase().includes(q);
                });
            });
            // Enter in the search box shouldn't submit the whole filter form.
            search.addEventListener("keydown", event => {
                if (event.key === "Enter") event.preventDefault();
            });
            tools.appendChild(search);
        }
        const clear = document.createElement("button");
        clear.type = "button";
        clear.className = "ms-clear";
        clear.textContent = "Clear";
        clear.addEventListener("click", () => {
            group.querySelectorAll("input[type=checkbox]").forEach(box => { box.checked = false; });
            refresh(group);
        });
        tools.appendChild(clear);
        group.insertBefore(tools, group.firstChild);

        button.addEventListener("click", () => {
            if (group.classList.contains("ms-open")) close(group); else open(group);
        });
        group.addEventListener("change", () => { refresh(group); });
        refresh(group);
    }

    function init() {
        document.querySelectorAll(".checkbox-group[data-multiselect]").forEach(enhance);
    }

    // Close when clicking elsewhere or pressing Escape.
    document.addEventListener("click", event => {
        if (openGroup && !openGroup.parentElement.contains(event.target)) close(openGroup);
    });
    document.addEventListener("keydown", event => {
        if (event.key === "Escape" && openGroup) {
            const button = openGroup.parentElement.querySelector(".ms-button");
            close(openGroup);
            button.focus();
            event.stopPropagation();
        }
    }, true);

    // For code that ticks/unticks boxes directly (e.g. Clear Filters).
    window.refreshMultiselects = () => {
        document.querySelectorAll(".checkbox-group[data-multiselect]").forEach(refresh);
    };

    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
    else init();
})();
