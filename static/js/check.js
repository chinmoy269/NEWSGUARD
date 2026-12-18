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
    byId("query").focus();
}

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
        for (const entry of entries) {
            const li = document.createElement("li");
            const button = document.createElement("button");
            button.textContent = entry.slice(0, 120);
            button.onclick = () => setInput(entry);
            li.append(button);
            byId("saved").append(li);
        }
        if (!entries.length) byId("saved").textContent = "No saved searches.";
    } catch {
        byId("saved").textContent = "Browser storage unavailable.";
    }
}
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
        byId("search-button").disabled = true;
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
            byId("search-button").disabled = false;
        }
    };
}
const selected = new URLSearchParams(location.hash.slice(1)).get("selection");
if (selected) {
    setInput(selected);
    history.replaceState(null, "", location.pathname);
}

