(() => {
    "use strict";
    const el = id => document.getElementById(id);
    const dialog = el("choices");
    const consent = el("allow-all");
    // Older, separate permissions do not imply consent to the combined scope.
    const key = "newsguard.permissions.v2";
    let allowed = false, pending = null, mediaAction = null, persistent = true;

    function read() {
        try {
            allowed = sessionStorage.getItem(key) === "true";
        } catch { persistent = false; }
    }
    function render() {
        el("choice-status").textContent = (allowed ?
            "Searches, AI summaries and media tools are enabled." :
            "Browse headlines freely. We ask before sending a search.") +
            (persistent ? "" : " Storage unavailable. Choices apply to this page only.");
        if (el("media-tools")) {
            el("media-tools").disabled = !allowed;
        }
    }
    function openChoices(form = null, media = null) {
        pending = form;
        mediaAction = media;
        consent.checked = allowed;
        consent.required = !allowed;
        el("choice-hint").textContent = allowed && el("media-tools") ?
            "Withdrawing consent resets the checker and clears unsent text." :
            "Your choice applies to this tab. You can read headlines without agreeing.";
        el("choice-save").textContent = form || media ? "Continue" : "Save choice";
        el("choice-decline").textContent = allowed ? "Withdraw consent" : "Decline";
        dialog.showModal();
    }
    function save(off) {
        const next = !off && consent.checked;
        const form = next && pending;
        const resume = next && mediaAction;
        mediaAction = null;
        const stopMedia = allowed && !next && el("media-tools");
        if (!next) document.dispatchEvent(new Event("ng-revoke"));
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
        if (resume) resume();
    }
    window.requestMedia = action => allowed ? action() : openChoices(null, action);
    document.querySelectorAll("[data-file]").forEach(button =>
        button.addEventListener("click", () => window.requestMedia(() => el(button.dataset.file).click())));
    document.querySelectorAll("[data-choices]").forEach(button =>
        button.addEventListener("click", () => openChoices()));
    dialog.addEventListener("close", () => { mediaAction = null; pending = null; });
    el("choice-cancel").onclick = () => dialog.close();
    el("choice-decline").onclick = () => save(true);
    el("choice-form").onsubmit = event => { event.preventDefault(); save(false); };
    document.addEventListener("submit", event => {
        const form = event.target;
        if (form.method !== "post" || form === el("choice-form")) return;
        if (!allowed) {
            event.preventDefault();
            event.stopImmediatePropagation();
            openChoices(form);
        }
    }, true);
    document.querySelectorAll('form[method="post"]').forEach(form => {
        form.addEventListener("formdata", event => {
            const data = event.formData;
            for (const name of ["terms", "search", "ai"]) {
                if (allowed && (name !== "ai" || form.id === "lookup-form"))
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
