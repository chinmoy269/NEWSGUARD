(() => {
    "use strict";
    const key = "newsguard.appearance";
    const root = document.documentElement;
    const bar = document.querySelector('meta[name="theme-color"]');
    let button;

    function apply(value) {
        const light = value === "light";
        root.dataset.theme = light ? "light" : "dark";
        bar.content = light ? "#ffffff" : "#121419";
        if (button) {
            button.title = light ? "Switch to dark mode" : "Switch to light mode";
            button.setAttribute("aria-label", button.title);
        }
    }
    function restore() {
        try { apply(localStorage.getItem(key)); }
        catch { apply(root.dataset.theme); }
    }
    // Set colors before styles load so a saved light theme never flashes dark.
    restore();
    document.addEventListener("DOMContentLoaded", () => {
        button = document.getElementById("appearance");
        apply(root.dataset.theme);
        button.hidden = false;
        button.addEventListener("click", () => {
            apply(root.dataset.theme === "light" ? "dark" : "light");
            try { localStorage.setItem(key, root.dataset.theme); }
            catch { /* The toggle still works on this page. */ }
        });
    });
    window.addEventListener("storage", event => {
        if (event.key === key || event.key === null) restore();
    });
    window.addEventListener("pageshow", event => { if (event.persisted) restore(); });
})();
