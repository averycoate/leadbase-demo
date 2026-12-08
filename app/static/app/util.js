(() => {
    const ENTITIES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

    function byId(id) {
        return document.getElementById(id);
    }

    // Safe to put inside HTML text and attribute values.
    function escape(text) {
        return String(text == null ? "" : text).replace(/[&<>"']/g, c => ENTITIES[c]);
    }

    function csrf() {
        const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        if (match) return decodeURIComponent(match[1]);
        const field = document.querySelector("[name=csrfmiddlewaretoken]");
        return field ? field.value : "";
    }

    // Talk to one of our JSON endpoints. No data: a GET. An object goes as JSON; FormData or URLSearchParams as a form.
    // A failed answer rejects with an Error to show the user; error.answer has the rest of what the server said.
    function request(url, data, fail) {
        const options = { credentials: "same-origin", headers: { "Accept": "application/json" } };
        if (data !== undefined) {
            const form = data instanceof FormData || data instanceof URLSearchParams;
            options.method = "POST";
            options.headers["X-CSRFToken"] = csrf();
            if (!form) options.headers["Content-Type"] = "application/json";
            options.body = form ? data : JSON.stringify(data);
        }
        return fetch(url, options).then(response => response.json().catch(() => ({})).then(answer => {
            if (!response.ok || answer.ok === false) {
                const error = new Error(answer.error || fail || "Something went wrong. Try again.");
                error.answer = answer;
                throw error;
            }
            return answer;
        }), () => { throw new Error("Couldn't reach LeadBase RE. Check your connection."); });
    }

    // Copy text. Without clipboard access, select the field (or show the text) so it can be copied by hand.
    function copy(text, field) {
        const fallback = () => {
            if (field) { field.select(); document.execCommand("copy"); } else window.prompt("Copy this:", text);
        };
        return (navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject()).catch(fallback);
    }

    // Briefly change a button's label ("Copied"), then put it back.
    function toast(text, ms, link) {
        const note = document.createElement("div");
        note.className = "toast";
        note.setAttribute("role", "status");
        note.textContent = text;
        if (link) {
            const a = document.createElement("a");
            a.href = link.href;
            a.textContent = link.label;
            note.append(" ", a);
        }
        document.body.appendChild(note);
        setTimeout(() => { note.remove(); }, ms || 3000);
    }

    const flashTimers = new WeakMap();
    function flash(button, text, ms) {
        const old = button.dataset.label || button.textContent;
        button.dataset.label = old;
        button.textContent = text;
        clearTimeout(flashTimers.get(button));
        flashTimers.set(button, setTimeout(() => { button.textContent = old; }, ms || 1600));
    }

    // Forms and buttons with data-confirm="Question?" ask before going ahead.
    document.addEventListener("submit", event => {
        const form = event.target;
        if (form.matches("form[data-confirm]") && !window.confirm(form.dataset.confirm)) {
            event.preventDefault();
            event.stopImmediatePropagation();
        }
    }, true);
    document.addEventListener("click", event => {
        const el = event.target.closest("a[data-confirm], button[data-confirm], input[data-confirm]");
        if (el && !window.confirm(el.dataset.confirm)) {
            event.preventDefault();
            event.stopImmediatePropagation();
        }
    }, true);

    // Whole dollars ("$1,250", "-$40"); with keepCents, "$12.50" when there are cents.
    const money = (value, keepCents) => {
        const n = Number(value);
        const size = Math.abs(n);
        const text = keepCents && !Number.isInteger(size)
            ? size.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
            : Math.round(size).toLocaleString();
        return (n < 0 && text !== "0" ? "-$" : "$") + text;
    };

    window.LeadBase = { byId: byId, escape: escape, csrf: csrf, request: request, copy: copy, flash: flash, toast: toast, money: money };
})();
