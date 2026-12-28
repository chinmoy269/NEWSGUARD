"use strict";
const byId = id => document.getElementById(id);
let previewURL;
function showPreview(file) {
    byId("compare").value = "";
    byId("comparison").textContent = "";
    URL.revokeObjectURL(previewURL);
    byId("preview").src = previewURL = URL.createObjectURL(file);
    byId("image-review").hidden = false;
}

function setInput(text) {
    byId("query").value = text.slice(0, 20000);
    syncQuery();
    byId("query").focus();
}

function syncQuery() {
    const input = byId("query");
    byId("clear-query").hidden = !input.value && byId("image-review").hidden && byId("transcribe").hidden;
    input.setCustomValidity?.(input.value && !input.value.trim() ? "Enter a question or text to search." : "");
}
byId("query").addEventListener("input", syncQuery);
byId("query").addEventListener("keydown", event => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !byId("search-button").disabled) {
        event.preventDefault();
        byId("lookup-form").requestSubmit();
    }
});
syncQuery();

function setBusy(busy) {
    byId("query").readOnly = busy;
    byId("lookup-form").querySelectorAll?.("button, select, input[type=file]").forEach(control => {
        control.disabled = busy;
    });
    byId("search-button").disabled = busy;
    syncQuery();
}

byId("clear-query").onclick = () => {
    setInput("");
    byId("media-status").textContent = byId("ocr-status").textContent = "";
    byId("image-review").hidden = byId("transcribe").hidden = true;
    byId("raw-ocr").textContent = "";
    byId("frames").replaceChildren();
    byId("preview").removeAttribute("src");
    URL.revokeObjectURL(previewURL);
    document.dispatchEvent(new Event("ng-clear"));
    syncQuery();
};

const historyKey = "newsguard.searches.v1";
function savedQueries(action) {
    try {
        let entries = JSON.parse(sessionStorage.getItem(historyKey) || "[]");
        const text = byId("query").value.trim();
        if (action === "save" && text) {
            entries = [text, ...entries.filter(x => x !== text)].slice(0, 15);
            sessionStorage.setItem(historyKey, JSON.stringify(entries));
        }
        if (action === "clear") {
            entries = [];
            sessionStorage.removeItem(historyKey);
            window.localStorage?.removeItem(historyKey);
        }
        byId("saved").replaceChildren();
        byId("open-history").dataset.saved = String(entries.length > 0);
        byId("save").disabled = !text || entries[0] === text;
        byId("clear").disabled = !entries.length;
        byId("history-status").textContent = entries.length
            ? (action === "save" ? "Query saved." : "") : "No saved queries.";
        for (const entry of entries) {
            const li = document.createElement("li");
            const button = document.createElement("button");
            button.textContent = entry.slice(0, 120);
            button.onclick = () => {
                byId("history").close();
                setInput(entry);
            };
            li.append(button);
            byId("saved").append(li);
        }
    } catch {
        byId("history-status").textContent = "Browser storage unavailable.";
    }
}
byId("open-history").onclick = () => {
    savedQueries();
    byId("history").showModal();
};
byId("close-history").onclick = () => byId("history").close();
byId("save").onclick = () => savedQueries("save");
byId("clear").onclick = () => savedQueries("clear");
savedQueries();
byId("report").onclick = e => {
    if (e.target.id === "print") {
        const closed = [...byId("report").querySelectorAll("details:not([open])")];
        closed.forEach(el => el.open = true);
        window.addEventListener("afterprint", () => closed.forEach(el => el.open = false), {once:true});
        window.print();
    }
    if (e.target.id === "ask" && byId("follow").value.trim()) {
        setInput(byId("follow").value.trim() + " (Topic: " + e.target.dataset.topic + ")");
    }
};

const progressBox = byId("progress");
function update(event) {
    if (event.error) throw new Error(event.error);
    if (event.html) {
        progressBox.replaceChildren();
        // Trusted same-origin Jinja fragment with automatic escaping.
        byId("report").innerHTML = event.html;
        byId("scan").hidden = true;
        byId("report").scrollIntoView({block:"start"});
        return;
    }
    progressBox.textContent = event.message;
    for (const link of event.links) {
        const a = document.createElement("a");
        if (!/^https?:\/\//i.test(link.url)) continue;
        a.href = link.url;
        a.rel = "noreferrer";
        a.target = "_blank";
        a.textContent = link.title;
        progressBox.append(a);
    }
}

if (window.TextDecoderStream && window.fetch) {
    byId("lookup-form").onsubmit = async e => {
        e.preventDefault();
        if (byId("search-button").disabled) return;
        setBusy(true);
        byId("scan").hidden = false;
        byId("scan").scrollIntoView({block:"nearest"});
        byId("search-label").textContent = "Searching…";
        byId("report").replaceChildren();
        progressBox.textContent = "Searching for reports…";
        try {
            const response = await fetch("/detect/stream", {method:"POST", body:new FormData(e.target)});
            if (!response.ok) {
                const info = await response.json().catch(() => ({}));
                throw new Error(info.error || "Busy or unavailable. Please retry shortly.");
            }
            const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
            let pending = "";
            while (true) {
                const {done, value} = await reader.read();
                if (done) break;
                pending += value;
                const lines = pending.split("\n");
                pending = lines.pop();
                for (const line of lines) update(JSON.parse(line));
            }
            if (!byId("report").firstElementChild) throw new Error("Search interrupted. Please retry.");
        } catch (error) {
            progressBox.textContent = error.message;
        } finally {
            byId("scan").hidden = true;
            byId("search-label").textContent = "Search sources";
            setBusy(false);
        }
    };
}
const selected = new URLSearchParams(location.hash.slice(1)).get("selection");
if (selected) {
    setInput(selected);
    history.replaceState(null, "", location.pathname);
}

