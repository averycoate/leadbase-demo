(() => {
    const FIELDS = ".filter-group input[name], .filter-group select[name]";

    function setExpanded(container, expanded) {
        container.classList.toggle("show", expanded);
        document.querySelectorAll('[aria-controls="' + container.id + '"]').forEach(button => {
            button.setAttribute("aria-expanded", String(expanded));
        });
    }

    // Called by the "More Filters" button: onclick="toggleAdvancedFilters(this)".
    window.toggleAdvancedFilters = button => {
        button = button || document.getElementById("moreFiltersButton");
        const container = button && document.getElementById(button.getAttribute("aria-controls"));
        if (container) setExpanded(container, !container.classList.contains("show"));
    };

    // Called by Clear Filters: onclick="clearFilters(this.form)".
    window.clearFilters = form => {
        form = form || document.getElementById("listBuilderForm");
        if (!form) return;
        form.querySelectorAll(FIELDS).forEach(field => {
            if (field.tagName === "SELECT") field.selectedIndex = 0;
            else if (field.type === "checkbox") field.checked = false;
            else field.value = "";
        });
        const area = form.querySelector("#mapBoundsInput");   // Build a List's map area
        if (area) area.value = "";
        if (window.refreshMultiselects) window.refreshMultiselects();
        if (window.initChipInputs) window.initChipInputs();
        if (window.renderFilterChips) window.renderFilterChips(form);
    };

    document.addEventListener("click", event => {
        const header = event.target.closest(".advanced-section-header");
        if (header) header.parentElement.classList.toggle("open");
    });

    function hasValue(field) {
        if (field.type === "checkbox") return field.checked;
        return field.tagName === "SELECT" ? field.selectedIndex > 0 : field.value.trim() !== "";
    }

    function restoreFromUrl(form) {
        // A form can carry its own saved filters (data-filter-query), e.g. a marketing
        // campaign's audience; otherwise they come from the page address.
        const params = new URLSearchParams(form.dataset.filterQuery !== undefined ? form.dataset.filterQuery : window.location.search);
        form.querySelectorAll(FIELDS).forEach(field => {
            if (!params.has(field.name)) return;
            const value = params.get(field.name);
            if (field.type === "checkbox") {
                // Checkbox groups: one URL value per ticked box.
                field.checked = params.getAll(field.name).includes(field.value);
            } else if (field.tagName === "SELECT") {
                if ([...field.options].some(o => o.value === value)) field.value = value;
            } else {
                field.value = value;
            }
        });
        // Everything stays closed after a search: sections with a filter in use get a count, the
        // "More Filters" button says how many are on, and the chips above list them (see below).
        if (window.markActiveFilters) window.markActiveFilters(form);
    }

    function init() {
        document.querySelectorAll("form").forEach(form => {
            if (form.querySelector(FIELDS)) restoreFromUrl(form);
        });
        if (window.initChipInputs) window.initChipInputs();
        document.querySelectorAll("form").forEach(form => {
            if (form.querySelector(FIELDS) && window.renderFilterChips) window.renderFilterChips(form);
        });
    }

    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
    else init();

    /*
     * Forms marked data-compact leave empty fields out of the URL, so it
     * holds only the filters you actually set instead of 200+ "name=" pairs.
     */
    document.addEventListener("submit", event => {
        const form = event.target;
        if (!form.hasAttribute || !form.hasAttribute("data-compact") || (form.method || "").toLowerCase() !== "get") return;
        const customValue = form.querySelector("[name=custom_value]");
        form.querySelectorAll("input[name], select[name], textarea[name]").forEach(el => {
            if (el.disabled) return;
            const isDefault = (el.type === "radio" && el.name === "tag_match" && el.value === "any")
                || (el.name === "include_exclude" && !(customValue && customValue.value.trim()))
                || (el.name === "custom_field" && !(customValue && customValue.value.trim()));
            const empty = el.type !== "checkbox" && el.type !== "radio" && !String(el.value).trim();
            if (empty || isDefault) {
                el.disabled = true;
                el.dataset.compacted = "1";
            }
        });
    });

    // Coming back with the browser's Back button: turn those fields on again.
    window.addEventListener("pageshow", () => {
        document.querySelectorAll("[data-compacted]").forEach(el => {
            el.disabled = false;
            delete el.dataset.compacted;
        });
    });


    /*
     * Filters you can see at a glance:
     *  - chips above the filters list every filter in use ("Absentee owner: Yes ×"); × removes it
     *    (and searches again if it was part of the search);
     *  - "More Filters (3 on)" and a count on each section that has filters in use;
     *  - Cities / Counties / ZIP codes take several values as chips (Enter or comma adds one);
     *  - Quick picks tick the filters for you, where you can see and change them.
     */

    const PRESETS = {
        distress: { ticks: ["pre_foreclosure", "foreclosure", "auction", "distress_tax_delinquent", "financial_tax_delinquent", "probate",
                            "estate", "divorce", "bankruptcy", "long_term_vacant", "high_equity_distressed", "absentee_distressed",
                            "condition_code_violations"], values: { distress_match: "any" } },
        free_clear: { values: { loan_balance_max: "0" } },
        tired_landlord: { ticks: ["rental_property", "absentee_owner"], values: { minimum_years_owned: "10" } },
        inherited: { ticks: ["probate", "estate"], values: { distress_match: "any" } },
    };

    function labelFor(field) {
        const group = field.closest(".filter-group");
        const label = group && group.querySelector(":scope > label");
        return label ? label.textContent.trim() : field.name.replace(/_/g, " ");
    }
    function inUse(field) {
        if (field.disabled && !field.dataset.compacted) return false;
        if (field.type === "checkbox" || field.type === "radio") return field.checked;
        if (field.tagName === "SELECT") return field.selectedIndex > 0;
        if (field.type === "hidden" && field.dataset.chipValue === undefined) return false;
        return field.value.trim() !== "";
    }
    function chipText(field) {
        let value;
        if (field.type === "checkbox") value = (field.closest("label") || field).textContent.trim();
        else if (field.tagName === "SELECT") value = field.options[field.selectedIndex].text;
        else value = field.value.trim();
        let name = labelFor(field);
        if (/_min$/.test(field.name)) name += " from";
        if (/_max$/.test(field.name)) name += " up to";
        return name + ": " + value;
    }
    function clearField(field) {
        if (field.type === "checkbox" || field.type === "radio") field.checked = false;
        else if (field.tagName === "SELECT") field.selectedIndex = 0;
        else field.value = "";
    }
    function searched(form, field) {
        const params = new URLSearchParams(form.dataset.filterQuery !== undefined ? form.dataset.filterQuery : location.search);
        return field.type === "checkbox" ? params.getAll(field.name).includes(field.value) : (params.get(field.name) || "") !== "";
    }

    window.markActiveFilters = form => {
        let total = 0;
        form.querySelectorAll(".advanced-section").forEach(section => {
            const n = [...section.querySelectorAll(FIELDS)].filter(inUse).length;
            total += n;
            const header = section.querySelector(".advanced-section-header");
            let badge = header && header.querySelector(".section-count");
            if (header && !badge) {
                badge = document.createElement("span");
                badge.className = "section-count";
                header.insertBefore(badge, header.querySelector(".section-arrow"));
            }
            if (badge) { badge.textContent = n ? n + " on" : ""; badge.hidden = !n; }
        });
        const container = form.querySelector(".advanced-container");
        const button = container && document.querySelector('[aria-controls="' + container.id + '"]');
        const label = button && button.querySelector("span");
        if (label) {
            label.dataset.base = label.dataset.base || label.textContent.trim();
            label.textContent = label.dataset.base + (total ? " (" + total + " on)" : "");
        }
    };

    window.renderFilterChips = form => {
        let bar = form.querySelector(".active-filter-chips");
        if (!bar) {
            bar = document.createElement("div");
            bar.className = "active-filter-chips";
            bar.setAttribute("aria-label", "Filters in use");
            const first = form.querySelector(".quick-picks") || form.querySelector(".filter-grid");
            if (!first) return;
            first.parentNode.insertBefore(bar, first);
        }
        bar.innerHTML = "";
        const fields = [...form.querySelectorAll(FIELDS)].filter(f => inUse(f) && f.name !== "distress_match" && f.name !== "miles");
        fields.forEach(field => {
            const chip = document.createElement("button");
            chip.type = "button";
            chip.className = "filter-chip";
            let text = chipText(field);
            if (field.name === "near") {
                const miles = form.querySelector("[name=miles]");
                text = "Within " + ((miles && miles.value) || "10") + " miles of " + field.value.trim();
            }
            chip.textContent = text + " ×";
            chip.title = "Remove this filter";
            chip.addEventListener("click", () => {
                const wasSearched = searched(form, field);
                clearField(field);
                if (window.refreshMultiselects) window.refreshMultiselects();
                if (window.initChipInputs) window.initChipInputs();
                if (wasSearched && form.requestSubmit) form.requestSubmit();
                else { window.renderFilterChips(form); window.markActiveFilters(form); }
            });
            bar.appendChild(chip);
        });
        const match = form.querySelector("[name=distress_match]");
        if (match && match.value === "any" && fields.length) {
            const note = document.createElement("span");
            note.className = "filter-chip-note";
            note.textContent = "Distress signs: any of them";
            bar.appendChild(note);
        }
        bar.hidden = !bar.children.length;
    };

    function refreshChips(event) {
        const form = event.target.form || event.target.closest("form");
        if (form && event.target.closest(".filter-group")) {
            window.renderFilterChips(form);
            window.markActiveFilters(form);
        }
    }
    document.addEventListener("change", refreshChips);
    // Also while typing: if the chip bar only appeared when the box lost focus, it would push the Search button
    // down in the middle of a click on it, and the click would miss.
    document.addEventListener("input", event => {
        if (event.target.matches && event.target.matches("input[type=text], input[type=number], input[type=search], input:not([type])")) refreshChips(event);
    });

    // Quick picks
    document.addEventListener("click", event => {
        const button = event.target.closest("[data-preset]");
        if (!button) return;
        const form = button.closest("form");
        const preset = PRESETS[button.dataset.preset];
        if (!form || !preset) return;
        const touched = [];
        (preset.ticks || []).forEach(name => {
            form.querySelectorAll('input[type=checkbox][name="' + name + '"]').forEach(box => {
                box.checked = box.value === "yes";
                if (box.checked) touched.push(box);
            });
        });
        Object.keys(preset.values || {}).forEach(name => {
            const field = form.querySelector('[name="' + name + '"]');
            if (field) { field.value = preset.values[name]; touched.push(field); }
        });
        // Show them: open More Filters and the sections they're in
        const container = form.querySelector(".advanced-container");
        if (container && !container.classList.contains("show") && window.toggleAdvancedFilters) {
            window.toggleAdvancedFilters(document.querySelector('[aria-controls="' + container.id + '"]'));
        }
        touched.forEach(field => {
            const section = field.closest(".advanced-section");
            if (section) section.classList.add("open");
        });
        if (window.refreshMultiselects) window.refreshMultiselects();
        window.renderFilterChips(form);
        window.markActiveFilters(form);
        const note = form.querySelector(".qp-note");
        if (note) note.textContent = "Filled in " + touched.filter(f => f.name !== "distress_match").length +
            " filters below (untick any you don't want), then search.";
    });

    // Cities / Counties / ZIP codes as chips. The real field keeps "Columbus, Dayton" (what the search reads).
    window.initChipInputs = () => {
        document.querySelectorAll("input[data-chips]").forEach(field => {
            let box = field.nextElementSibling && field.nextElementSibling.classList.contains("chip-input") ? field.nextElementSibling : null;
            if (!box) {
                box = document.createElement("div");
                box.className = "chip-input";
                box.innerHTML = '<span class="chip-list"></span><input type="text" class="chip-entry">';
                const entry = box.querySelector(".chip-entry");
                entry.placeholder = field.placeholder;
                entry.setAttribute("aria-label", field.placeholder);
                if (field.inputMode) entry.inputMode = field.inputMode;
                field.type = "hidden";
                field.dataset.chipValue = "1";
                field.parentNode.insertBefore(box, field.nextSibling);
                function add() {
                    const parts = entry.value.split(",").map(v => v.trim()).filter(Boolean);
                    if (!parts.length) return;
                    const have = field.value.split(",").map(v => v.trim()).filter(Boolean);
                    parts.forEach(p => { if (have.map(h => h.toLowerCase()).indexOf(p.toLowerCase()) < 0) have.push(p); });
                    field.value = have.join(", ");
                    entry.value = "";
                    draw();
                    field.dispatchEvent(new Event("change", { bubbles: true }));
                }
                function draw() {
                    const list = box.querySelector(".chip-list");
                    list.innerHTML = "";
                    field.value.split(",").map(v => v.trim()).filter(Boolean).forEach(value => {
                        const chip = document.createElement("button");
                        chip.type = "button";
                        chip.className = "mini-chip";
                        chip.textContent = value + " ×";
                        chip.title = "Remove " + value;
                        chip.addEventListener("click", () => {
                            field.value = field.value.split(",").map(v => v.trim()).filter(v => v && v !== value).join(", ");
                            draw();
                            field.dispatchEvent(new Event("change", { bubbles: true }));
                        });
                        list.appendChild(chip);
                    });
                    entry.placeholder = field.value ? "Add another…" : field.placeholder;
                }
                box.draw = draw;
                entry.addEventListener("keydown", e => {
                    if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); }
                    else if (e.key === "Backspace" && !entry.value && field.value) {
                        const have = field.value.split(",").map(v => v.trim()).filter(Boolean);
                        have.pop();
                        field.value = have.join(", ");
                        draw();
                        field.dispatchEvent(new Event("change", { bubbles: true }));
                    }
                });
                entry.addEventListener("blur", add);
                box.addEventListener("click", e => { if (e.target === box) entry.focus(); });
                if (field.form) field.form.addEventListener("submit", add, true);  // a city typed but not added yet still counts
            }
            box.draw();
        });
    };
})();
