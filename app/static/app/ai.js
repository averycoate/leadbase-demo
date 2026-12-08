(() => {
    function post(url, data) {
        return window.LeadBase.request(url, data || {}).catch(error => {
            if (error.answer && error.answer.explore) throw new Error("Start your free trial to use AI help.");
            throw error;
        });
    }

    // A busy state for a button while the AI thinks.
    function busy(button, on, text) {
        if (!button) return;
        if (on) {
            button.dataset.label = button.textContent;
            button.textContent = text || "Thinking…";
            button.disabled = true;
        } else {
            button.textContent = button.dataset.label || button.textContent;
            button.disabled = false;
        }
    }

    // The "Test mode" line under an answer.
    function note(box, answer) {
        if (!box) return;
        box.hidden = !answer.test_mode;
        box.textContent = answer.test_mode ? answer.test_note : "";
    }

    window.LeadBaseAI = { post: post, busy: busy, note: note, escape: window.LeadBase.escape };
})();
