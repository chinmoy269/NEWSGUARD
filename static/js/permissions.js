(() => {
    "use strict";
    const el = id => document.getElementById(id);
    const dialog = el("choices");
    const names = ["terms", "search", "ai", "images", "media"];
    const key = "newsguard.permissions.v1";
    let allowed = {}, pending = null, persistent = true;

    function read() {
        try {
            const saved = JSON.parse(sessionStorage.getItem(key) || "{}");
            for (const name of names) allowed[name] = saved?.[name] === true;
        } catch { persistent = false; }
    }
    function render() {
        const enabled = [];
        if (allowed.search && allowed.terms) enabled.push("searches");
        if (allowed.ai && allowed.search && allowed.terms) enabled.push("AI summaries");
        if (allowed.images) enabled.push("images");
        if (allowed.media) enabled.push("media tools");
        el("choice-status").textContent = (enabled.length ?
            "Allowed in this tab: " + enabled.join(", ") + "." :
            "Browse headlines freely. We ask before sending a search.") +
            (persistent ? "" : " Storage unavailable. Choices apply to this page only.");
        document.querySelectorAll("img[data-photo]").forEach(img => {
            img.hidden = !allowed.images;
            if (allowed.images) {
                if (!img.hasAttribute("src")) img.src = img.dataset.photo;
            } else img.removeAttribute("src");
        });
        if (el("media-tools")) {
            el("media-tools").disabled = !allowed.media;
            el("enable-media").hidden = allowed.media;
        }
    }
    function openChoices(form = null, media = false) {
        pending = form;
        for (const name of names) el("allow-" + name).checked = !!allowed[name];
        el("choice-hint").textContent = form ?
            "To continue, select the first two boxes. Cancel to keep your entry without sending it." :
            media ? "Select media tools to open files. You can review extracted text before submitting." :
            "Choose what NewsGuard may use. You can read headlines with everything off.";
        el("choice-error").textContent = "";
        el("choice-save").textContent = form ? "Save and continue" : "Save choices";
        dialog.showModal();
    }
    function save(off) {
        const next = {};
        for (const name of names) next[name] = !off && el("allow-" + name).checked;
        if (!off && ((pending && !(next.terms && next.search)) ||
            (next.ai && !(next.terms && next.search)) || (next.search && !next.terms))) {
            el("choice-error").textContent = "Select the first two boxes to allow searching, or turn all off.";
            return;
        }
        const form = off ? null : pending;
        const stopMedia = allowed.media && !next.media && el("media-tools");
        if (off || stopMedia) document.dispatchEvent(new Event("ng-revoke"));
        allowed = next;
        try { sessionStorage.setItem(key, JSON.stringify(next)); } catch { persistent = false; }
        dialog.close();
        pending = null;
        render();
        if (stopMedia) {
            // Discard active workers, object URLs and any in-flight media processing.
            location.replace("/detect");
            return;
        }
        if (form) form.requestSubmit();
    }
    document.querySelectorAll("[data-choices]").forEach(button =>
        button.addEventListener("click", () => openChoices(null, button.id === "enable-media")));
    el("choice-cancel").onclick = () => dialog.close();
    el("choice-decline").onclick = () => save(true);
    el("choice-form").onsubmit = event => { event.preventDefault(); save(false); };
    document.addEventListener("submit", event => {
        const form = event.target;
        if (form.method !== "post" || form === el("choice-form")) return;
        if (!(allowed.terms && allowed.search)) {
            event.preventDefault();
            event.stopImmediatePropagation();
            openChoices(form);
        }
    }, true);
    document.querySelectorAll('form[method="post"]').forEach(form => {
        form.addEventListener("formdata", event => {
            const data = event.formData;
            for (const name of ["terms", "search", "ai"]) {
                if (allowed[name] && (name !== "ai" || form.id === "lookup-form"))
                    data.set("ng_" + name, "v1");
                else data.delete("ng_" + name);
            }
        });
    });
    window.addEventListener("pageshow", event => {
        if (event.persisted) {
            if (dialog.open) dialog.close();
            read();
            render();
        }
    });
    read();
    render();
})();
