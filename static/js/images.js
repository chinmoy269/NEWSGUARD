document.addEventListener("error", event => {
    if (event.target instanceof HTMLImageElement && event.target.matches(".photo")) event.target.remove();
}, true);
