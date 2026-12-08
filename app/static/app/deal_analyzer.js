(() => {
    const form = document.getElementById("dealForm");
    if (!form) return;
    const results = document.getElementById("results");
    const status = document.getElementById("calcStatus");
    const sourcesInput = document.getElementById("sourcesInput");
    let sources = {};
    try { sources = JSON.parse(sourcesInput.value || "{}") || {}; } catch (e) { sources = {}; }

    function currentType() {
        const checked = form.querySelector("input[name=analysis_type]:checked");
        return checked ? checked.value : "flip";
    }

    // Show one type's sections; only its inputs are sent with the form.
    function showType(type) {
        form.querySelectorAll("section[data-type]").forEach(section => {
            const active = section.dataset.type === type;
            section.hidden = !active;
            section.querySelectorAll("input").forEach(input => { input.disabled = !active; });
        });
        applyRule();
    }

    // Wholesale: only the inputs for the chosen end-buyer rule.
    function applyRule() {
        const rule = form.querySelector('section[data-type="wholesale"] input[name=buyer_rule]:checked');
        form.querySelectorAll("[data-rule]").forEach(field => {
            field.hidden = rule && field.dataset.rule !== rule.value;
        });
    }

    function setSource(key, value) {
        if (value) sources[key] = value; else delete sources[key];
        sourcesInput.value = JSON.stringify(sources);
        form.querySelectorAll('.field[data-key="' + key + '"] .source').forEach(badge => {
            badge.hidden = !value;
            badge.className = "source" + (value ? " source-" + value : "");
            badge.textContent = { you: "You", property: "Property data", assumption: "Assumption" }[value] || "";
        });
    }

    // Looking around (no trial yet): the numbers can be read, not changed.
    const exploring = form.hasAttribute("data-exploring");
    if (exploring) {
        form.addEventListener("focusin", event => {
            if (!event.target.matches("input:not([type=radio]), select, textarea")) return;
            event.target.blur();
            if (window.showExplorePopup) window.showExplorePopup();
        });
    }

    let timer = null, request = 0;
    function recalculate() {
        if (exploring) return;
        clearTimeout(timer);
        timer = setTimeout(() => {
            const mine = ++request;
            status.textContent = "Updating…";
            const body = new FormData(form);
            window.LeadBase.request(form.dataset.calculateUrl, body).then(json => {
                if (mine !== request) return;
                results.innerHTML = json.results_html;
                showErrors(json.errors || {});
                status.textContent = "";
            }).catch(() => {
                if (mine === request) status.textContent = "Couldn't update. Press Recalculate.";
            });
        }, 250);
    }

    function showErrors(errors) {
        const type = currentType();
        form.querySelectorAll('section[data-type="' + type + '"] .field[data-key]').forEach(field => {
            const message = errors[field.dataset.key] || "";
            field.classList.toggle("has-error", !!message);
            field.querySelector(".field-error").textContent = message;
            const input = field.querySelector("input");
            if (message) input.setAttribute("aria-invalid", "true"); else input.removeAttribute("aria-invalid");
        });
    }

    form.addEventListener("input", event => {
        const input = event.target;
        const field = input.closest(".field[data-key]");
        if (field) {
            // Keep the same field in the other types in step, and mark it as yours.
            form.querySelectorAll('.field[data-key="' + field.dataset.key + '"] input').forEach(other => {
                if (other !== input) other.value = input.value;
            });
            setSource(field.dataset.key, input.value.trim() ? "you" : "");
        }
        if (field || input.name === "analysis_type" || input.name === "buyer_rule") recalculate();
    });

    form.addEventListener("change", event => {
        if (event.target.name === "analysis_type") { showType(event.target.value); recalculate(); }
        if (event.target.name === "buyer_rule") { applyRule(); recalculate(); }
    });

    // Enter in a number box recalculates instead of saving.
    form.addEventListener("keydown", event => {
        if (event.key === "Enter" && event.target.matches(".field input")) {
            event.preventDefault();
            recalculate();
        }
    });

    const unlink = document.getElementById("unlinkButton");
    if (unlink) {
        unlink.addEventListener("click", () => {
            document.getElementById("propertyId").value = "";
            document.getElementById("linkedBox").hidden = true;
            document.getElementById("addressField").hidden = false;
            document.getElementById("address").focus();
        });
    }

    document.getElementById("calculateButton").hidden = true;
    showType(currentType());
})();
