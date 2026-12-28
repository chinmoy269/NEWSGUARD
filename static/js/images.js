// Shared page interactions. Keep the normal post and permission flow for articles.
(() => {
    "use strict";
    const id = name => document.getElementById(name);
    id("footer-year").textContent = new Date().getFullYear();
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    const compactHeader = matchMedia("(max-width:620px)");
    const headlineSearch = document.querySelector(".mast input[type=search]");
    const fullHint = headlineSearch.placeholder;
    function fitSearchHint() {
        headlineSearch.placeholder = compactHeader.matches ? "Search news" : fullHint;
    }
    fitSearchHint();
    compactHeader.addEventListener("change", fitSearchHint);
    const pictures = document.querySelectorAll(".photo");
    function settle(image) {
        if (image.naturalWidth) {
            image.classList.add("ready");
            return;
        }
        const next = image.dataset.thumbnail;
        const field = image.closest(".story")?.querySelector('input[name="image"]');
        if (field) field.value = next || "";
        if (next) {
            delete image.dataset.thumbnail;
            image.src = next;
        } else image.remove();
    }
    for (const image of pictures) {
        image.onload = image.onerror = () => settle(image);
        if (image.complete) settle(image);
    }

    const load = id("page-load");
    const introKey = "newsguard.checkerIntro";
    const intro = id("checker-intro");
    if (intro) {
        let clicked = false;
        try {
            const stamp = Number(sessionStorage.getItem(introKey));
            sessionStorage.removeItem(introKey);
            clicked = stamp > Date.now() - 30000;
        } catch { /* Keep navigation usable when tab storage is blocked. */ }
        let stop;
        function playIntro(searching) {
            stop?.();
            if (reduced.matches) return;
            id("checker").classList.add("intro-active");
            intro.classList.toggle("searching", searching);
            intro.querySelector("strong").textContent = searching ? "Searching sources" : "Check sources";
            intro.hidden = false;
            const target = document.querySelector(".radar").getBoundingClientRect();
            intro.style.setProperty("--dx", target.left + target.width / 2 - innerWidth / 2 + "px");
            intro.style.setProperty("--dy", target.top + target.height / 2 - innerHeight / 2 + "px");
            intro.querySelectorAll("i").forEach((ray, i) => {
                ray.style.rotate = i * 11.25 + "deg";
                ray.style.animationDelay = 220 + (i * 73 % 260) + "ms";
            });
            const events = new AbortController();
            const timer = searching ? null : setTimeout(finish, 1500);
            function finish() {
                clearTimeout(timer);
                intro.hidden = true;
                events.abort();
                stop = null;
            }
            stop = finish;
            const options = {signal:events.signal, passive:true};
            window.addEventListener("pagehide", finish, options);
            if (searching) {
                window.addEventListener("keydown", event => {
                    if (event.key === "Escape" || event.key === "Tab") finish();
                }, options);
            } else {
                for (const type of ["pointerdown", "keydown", "wheel"]) {
                    window.addEventListener(type, finish, options);
                }
            }
            intro.querySelector(".intro-shield").addEventListener("animationend", event => {
                if (event.animationName === "shield-land") finish();
            }, {signal:events.signal});
        }
        if (clicked) playIntro(false);
        // Follow the checker's busy indicator, including retries and failed requests.
        const scan = id("scan");
        new MutationObserver(() => {
            if (scan.hidden) stop?.();
            else playIntro(true);
        }).observe(scan, {attributeFilter:["hidden"]});
    }
    let timeout;
    function loading(label) {
        clearTimeout(timeout);
        load.lastElementChild.textContent = label;
        load.hidden = false;
        timeout = setTimeout(() => { load.hidden = true; }, 35000);
    }
    window.addEventListener("pageshow", () => { load.hidden = true; });
    document.addEventListener("click", event => {
        const link = event.target.closest("a[href]");
        if (event.defaultPrevented || !link || link.target || event.button !== 0 ||
            event.ctrlKey || event.metaKey || event.shiftKey || event.altKey ||
            link.origin !== location.origin) return;
        if (link.pathname === "/detect" && !reduced.matches) {
            try { sessionStorage.setItem(introKey, String(Date.now())); } catch { /* Storage is optional. */ }
        }
        if (link.hash) return;
        loading(link.pathname === "/detect" ? "Opening checker…" : "Loading news…");
    });
    document.addEventListener("submit", event => {
        if (event.defaultPrevented || event.target.method !== "post") return;
        if (event.target.getAttribute("action") === "/news") loading("Opening story…");
        if (event.target.getAttribute("action") === "/search") loading("Finding headlines…");
    });
    document.addEventListener("keydown", e => {
        if (e.key !== "/" || e.ctrlKey || e.altKey || e.metaKey || document.querySelector("dialog[open]") ||
            e.target.matches("input,textarea,select,[contenteditable]")) return;
        e.preventDefault();
        document.querySelector(".mast input").focus();
    });

    const grid = document.querySelector(".grid");
    const stories = [...document.querySelectorAll(".story")];
    const edition = document.querySelector(".edition-date");
    if (edition) edition.textContent = new Date().toLocaleDateString("en-GB", {weekday:"short", day:"numeric", month:"short"});
    for (const time of document.querySelectorAll("time[datetime]")) {
        const date = new Date(time.dateTime);
        if (Number.isNaN(+date)) continue;
        time.title = date.toLocaleString();
        const mins = Math.floor((Date.now() - date) / 60000);
        if (mins >= 0 && mins < 1440) time.textContent = mins < 1 ? "Just now" :
            mins < 60 ? mins + " min ago" : Math.floor(mins / 60) + "h ago";
    }

    function animate(node, offset, delay = 0) {
        if (!reduced.matches && node.animate) node.animate([
            {transform:"translateY(" + offset + "px)",opacity:0}, {transform:"translateY(0)",opacity:1}
        ], {duration:430, easing:"cubic-bezier(.2,.8,.24,1)", delay, fill:"backwards"});
    }
    if (grid) {
        const more = id("more-stories");
        if (more) {
            const cards = [...grid.children];
            const featured = stories.length - cards.length;
            let shown = 0;
            function reveal() {
                const first = shown;
                shown = Math.min(shown + 12, cards.length);
                cards.forEach((card, index) => { card.hidden = index >= shown; });
                id("feed-count").textContent = (featured + shown) + " of " + stories.length + " stories";
                more.hidden = shown === cards.length;
                if (first) cards[first].querySelector(".open").focus({preventScroll:true});
            }
            more.parentElement.hidden = false;
            more.onclick = reveal;
            reveal();
        }
        function layout(rows) {
            grid.classList.toggle("rows", rows);
            id("rows-view").setAttribute("aria-pressed", String(rows));
            id("cards-view").setAttribute("aria-pressed", String(!rows));
            try { sessionStorage.setItem("ng.layout", rows ? "list" : "cards"); } catch {}
        }
        try { if (sessionStorage.getItem("ng.layout") === "list") layout(true); } catch {}
        for (const name of ["rows-view", "cards-view"]) id(name).onclick = () => {
            const rows = name === "rows-view";
            if (rows === grid.classList.contains("rows")) return;
            const items = [...grid.children].filter(card => !card.hidden && card.getBoundingClientRect().top < innerHeight);
            const before = items.map(card => card.getBoundingClientRect());
            layout(rows);
            if (reduced.matches || !grid.animate) return;
            items.forEach((card,i) => {
                const box = card.getBoundingClientRect();
                const dx = before[i].left - box.left, dy = before[i].top - box.top;
                card.animate([{transform:"translate(" + dx + "px," + dy + "px) scale(" + before[i].width/box.width +
                    "," + before[i].height/box.height + ")",transformOrigin:"top left"}, {transform:"none",transformOrigin:"top left"}],
                    {duration:390,easing:"cubic-bezier(.21,.85,.3,1)"});
            });
        };
        if ("IntersectionObserver" in window) {
            const observer = new IntersectionObserver(entries => {
                let i = 0;
                for (const entry of entries) if (entry.isIntersecting) {
                    animate(entry.target, 24, Math.min(i++, 3) * 65);
                    observer.unobserve(entry.target);
                }
            }, {rootMargin:"0px 0px 30px"});
            for (const card of grid.children) observer.observe(card);
        }
    }

    const fields = ["title","url","text","content","source","source_url","image","published"];
    function article(story) {
        const controls = story.querySelector(".story-link").elements;
        return Object.fromEntries(fields.map(key => [key, controls.namedItem(key)?.value || ""]));
    }
    function openArticle(item) {
        const form = id("reader");
        form.replaceChildren();
        for (const key of fields) {
            const input = document.createElement("input");
            input.type = "hidden";
            input.name = key;
            input.value = item[key] || "";
            form.append(input);
        }
        form.requestSubmit();
    }
    const keyOf = item => item.url || item.title;
    const storage = "newsguard.articles.v1";
    let saved = [];
    try {
        const items = JSON.parse(sessionStorage.getItem(storage) || "[]");
        if (Array.isArray(items)) saved = items.filter(item => item && typeof item.title === "string").slice(0,30);
    } catch {}
    const dialog = id("saved-articles");
    const cards = stories.map(story => ({item:article(story), button:story.querySelector(".save-story")}));
    function mark() {
        id("bookmarks").classList.toggle("has-saved", saved.length > 0);
        const keys = new Set(saved.map(keyOf));
        for (const {item, button} of cards) {
            const on = keys.has(keyOf(item));
            button.setAttribute("aria-pressed", String(on));
            button.title = on ? "Remove saved article" : "Save article";
            button.setAttribute("aria-label", button.title + ": " + item.title);
        }
    }
    function toggle(item) {
        const rest = saved.filter(entry => keyOf(entry) !== keyOf(item));
        saved = rest.length === saved.length ? [item,...saved].slice(0,30) : rest;
        try { sessionStorage.setItem(storage,JSON.stringify(saved)); }
        catch { dialog.querySelector(".muted").textContent = "Storage unavailable. Articles stay on this page only."; }
        mark();
    }
    for (const {button} of cards) button.onclick = () => toggle(article(button.closest(".story")));
    mark();
    function renderSaved() {
        const list = id("saved-list");
        list.replaceChildren();
        if (!saved.length) list.textContent = "Use the bookmark on a story to save it here.";
        for (const item of saved) {
            const row = document.createElement("div");
            const link = document.createElement("button");
            link.textContent = item.title;
            link.onclick = () => { dialog.close(); openArticle(item); };
            const remove = document.createElement("button");
            remove.textContent = "Remove";
            remove.onclick = () => { toggle(item); renderSaved(); };
            row.append(link,remove);
            list.append(row);
        }
    }
    dialog.querySelector(".round").onclick = () => dialog.close();
    id("bookmarks").onclick = () => { renderSaved(); dialog.showModal(); };

    const bar = document.querySelector(".bulletin");
    if (!bar || !stories.length) return;
    const headline = id("flash-story");
    const pause = id("pause-flash");
    let index = 0, paused = reduced.matches, timer;
    const alerts = nodes => nodes.map(node => {
        const item = article(node);
        return {item,breaking:node.hasAttribute("data-breaking") || /^(?:breaking(?: news)?|just in)\s*[:|–—!-]/i.test(item.title.trim())};
    }).sort((a,b) => Number(b.breaking)-Number(a.breaking) ||
        (Date.parse(b.item.published)||0)-(Date.parse(a.item.published)||0));
    let queue = alerts(stories);
    const seen = new Set(queue.map(x => keyOf(x.item)));
    if (!queue[0].breaking && queue.length > 4) {
        // Start with the freshest item that isn't already visible in the lead section.
        const featured = new Set(cards.slice(0,4).map(card => keyOf(card.item)));
        index = Math.max(0, queue.findIndex(x => !featured.has(keyOf(x.item))));
    }
    function schedule() {
        clearTimeout(timer);
        if (!paused && !document.hidden && queue.length > 1 && !headline.matches(":focus") && !(matchMedia("(hover:hover)").matches && headline.matches(":hover")))
            timer = setTimeout(() => show(index + 1), 8500);
    }
    function show(next) {
        index = (next + queue.length) % queue.length;
        const current = queue[index];
        id("flash-label").textContent = current.breaking ? "Breaking news" : "News flash";
        headline.textContent = headline.title = current.item.title;
        bar.querySelector(".flash-controls").hidden = queue.length < 2;
        bar.hidden = false;
        animate(headline, 9);
        schedule();
    }
    function setPause(value) {
        paused = value;
        pause.classList.toggle("paused",paused);
        pause.setAttribute("aria-label",paused ? "Play alerts" : "Pause alerts");
        schedule();
    }
    headline.onclick = () => openArticle(queue[index].item);
    id("previous-flash").onclick = () => show(index-1);
    id("next-flash").onclick = () => show(index+1);
    pause.onclick = () => { setPause(!paused); if (!paused) show(index+1); };
    headline.onmouseenter = () => {
        if (matchMedia("(hover:hover)").matches) clearTimeout(timer);
    };
    headline.onfocus = () => clearTimeout(timer);
    headline.onmouseleave = schedule;
    headline.onblur = () => setTimeout(schedule,0);
    document.addEventListener("visibilitychange", schedule);
    setPause(paused);
    show(index);

    // The existing public homepage has a ten-minute feed cache. Do not poll
    // background tabs or send searches. Keep reading positions and cards intact.
    setInterval(async () => {
        if (document.hidden || paused || document.querySelector("dialog[open]")) return;
        try {
            const response = await fetch("/", {credentials:"omit",redirect:"error"});
            if (!response.ok) return;
            const fragment = document.createElement("template");
            fragment.innerHTML = await response.text();
            const fresh = alerts([...fragment.content.querySelectorAll(".story")])
                .filter(x => !seen.has(keyOf(x.item)));
            if (!fresh.length || paused || document.hidden || headline.matches(":hover,:focus")) return;
            for (const x of fresh) seen.add(keyOf(x.item));
            queue = [...fresh,...queue].slice(0,30);
            show(0);
            id("new-alert").textContent = id("flash-label").textContent + ". " + headline.textContent;
        } catch { /* Retain the displayed alerts while offline. */ }
    }, 600000);
})();
