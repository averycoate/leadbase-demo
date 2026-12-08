(() => {
    if (window.__socialSoon) return;
    window.__socialSoon = true;
    const timers = new WeakMap();
    document.addEventListener("click", e => {
        const button = e.target.closest("[data-soc-soon]");
        if (!button) return;
        e.preventDefault();
        button.classList.add("show");
        clearTimeout(timers.get(button));
        timers.set(button, setTimeout(() => { button.classList.remove("show"); }, 1600));
    });
})();
