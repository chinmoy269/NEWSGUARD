chrome.runtime.onInstalled.addListener(() => {
    chrome.contextMenus.create({id:"review", title:"Check selection in NewsGuard", contexts:["selection"]});
});
chrome.contextMenus.onClicked.addListener(info => {
    if (info.menuItemId !== "review" || !info.selectionText) return;
    const fragment = new URLSearchParams({selection:info.selectionText.slice(0,20000)});
    chrome.tabs.create({url:"http://127.0.0.1:5050/detect#" + fragment});
});
