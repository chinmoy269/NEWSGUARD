// Offline smoke tests. A minimal DOM fixture exercises browser control logic.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const nodes = new Map();
function create() {
    return {
        value:"", children:[], dataset:{}, focus(){}, scrollIntoView(){},
        replaceChildren(){this.children=[];}, append(child){this.children.push(child);},
        addEventListener(){}, set innerHTML(value){this.firstElementChild=value;}
    };
}
const document = {createElement:create, getElementById(id){
    if (!nodes.has(id)) nodes.set(id, create());
    return nodes.get(id);
}};
const storage = new Map();
const context = vm.createContext({document, window:{TextDecoderStream, fetch}, location:{hash:"#selection=River+bridge"},
    history:{replaceState(){}}, URL, URLSearchParams, TextDecoderStream, FormData:class {},
    sessionStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},
    fetch:async()=>new Response('{"message":"Found","links":[]}\n{"html":"<section>Report</section>"}\n')
});
for (const script of ["check","detector-ocr","media"]) {
    vm.runInContext(fs.readFileSync("static/js/"+script+".js","utf8"),context);
}
const el=document.getElementById;
(async()=>{
    assert.equal(el("query").value,"River bridge");
    el("save").onclick();
    assert.equal(storage.size,1);
    el("clear").onclick();
    assert.equal(storage.size,0);
    el("query").value="Forwarded many times\nSchools are closed.";
    el("clean").onclick();
    assert.equal(el("query").value,"Schools are closed.");
    el("follow").value="When?";
    el("report").onclick({target:{id:"ask",dataset:{topic:"Schools"}}});
    assert.match(el("query").value,/Schools/);
    await el("lookup-form").onsubmit({preventDefault(){}});
    assert.equal(el("report").firstElementChild,"<section>Report</section>");
    assert.equal(el("search-button").disabled,false);
    el("media").files=[{size:70*1024*1024}];
    await el("media").onchange();
    assert.match(el("media-status").textContent,/60 MB/);
    console.log("Browser control smoke tests passed.");
})().catch(e=>{console.error(e);process.exitCode=1;});
