// Offline smoke tests. A minimal DOM fixture exercises browser control logic.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const nodes = new Map();
function create() {
    return {
        value:"", children:[], dataset:{}, listeners:{}, focus(){}, scrollIntoView(){},
        showModal(){this.open=true;}, close(){this.open=false;},
        replaceChildren(){this.children=[];}, append(child){this.children.push(child);},
        addEventListener(name, callback){this.listeners[name]=callback;}, set innerHTML(value){this.firstElementChild=value;}
    };
}
const document = {createElement:create, addEventListener(){}, removeEventListener(){}, getElementById(id){
    if (!nodes.has(id)) nodes.set(id, create());
    return nodes.get(id);
}};
const storage = new Map();
const context = vm.createContext({document, setTimeout, clearTimeout, window:{TextDecoderStream, fetch}, location:{hash:"#selection=River+bridge"},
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
    el("open-history").onclick();
    assert.equal(el("history").open,true);
    el("save").onclick();
    assert.equal(storage.size,1);
    assert.equal(el("open-history").dataset.saved,"true");
    el("close-history").onclick();
    el("query").value="";
    el("open-history").onclick();
    el("saved").children[0].children[0].onclick();
    assert.equal(el("history").open,false);
    assert.equal(el("query").value,"River bridge");
    el("open-history").onclick();
    el("clear").onclick();
    assert.equal(el("open-history").dataset.saved,"false");
    el("close-history").onclick();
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
    const tones=[];
    context.window.AudioContext=class {
        currentTime=0;
        createOscillator(){return {frequency:{},connect(){},start(){tones.push(this.frequency.value);},stop(){}};}
        createGain(){return {gain:{setValueAtTime(){},linearRampToValueAtTime(){}},connect(){}};}
    };
    el("audio").listeners.click();
    assert.equal(el("audio-cue").hidden,false);
    el("audio").listeners.cancel();
    assert.equal(el("audio-cue").hidden,true);
    assert.deepEqual(tones,[]);
    el("audio").files=[{name:"news.wav",size:512,type:"audio/wav"}];
    await el("audio").onchange();
    assert.equal(el("transcribe").hidden,false);
    assert.match(el("media-status").textContent,/news\.wav/);
    assert.deepEqual(tones,[]);
    await el("transcribe").onclick();
    assert.deepEqual(tones,[880,523]);
    assert.equal(el("audio-cue").hidden,true);
    let session;
    context.window.confirm=()=>true;
    context.window.SpeechRecognition=class {start(){session=this;}};
    el("voice").onclick();
    session.onerror();
    session.onend();
    assert.equal(tones.length,2);
    el("voice").onclick();
    session.onstart();
    assert.equal(el("audio-caption").textContent,"Listening…");
    assert.equal(el("audio-cue").hidden,false);
    session.onresult({results:[[{transcript:"New report"}]]});
    session.onend();
    assert.equal(el("audio-cue").hidden,true);
    assert.deepEqual(tones,[880,523,880,523]);
    assert.match(el("query").value,/New report/);
    el("pdf").files=[{size:70*1024*1024}];
    await el("pdf").onchange();
    assert.equal(el("transcribe").hidden,true);
    const clean = context.cleanImageText;
    for (const [input, expected] of [
        ["▣ ◼ | City opens park | ■\n***\n□□ 12 May 2026 ▽", "City opens park\n12 May 2026"],
        ["₹1,200.50 + 12% = ₹1,344.56", "₹1,200.50 + 12% = ₹1,344.56"],
        ["▼ বাংলা খবর । ২০২৬\n★ नई दिल्ली में ३ स्कूल खुले।", "বাংলা খবর । ২০২৬\nनई दिल्ली में ३ स्कूल खुले।"],
        ["📸   @CityNews  #Update: 9:30 a.m. — 18°C\n|||","@CityNews #Update: 9:30 a.m. — 18°C"],
        ["https://example.org/a_b?q=10&v=2","https://example.org/a_b?q=10&v=2"],
        ["© 2026 A&B, C++ / 2–1", "© 2026 A&B, C++ / 2–1"],
        ["\uFFFD ─── \uE000\n ||| \n😀",""],
    ]) assert.equal(clean(input),expected);
    const scores=[{paragraphs:[{lines:[
        {text:"aa aa মমম",confidence:25}, {text:"রর",confidence:51},
        {text:"AAA",confidence:35}, {text:"111",confidence:15}, {text:"oo",confidence:95}
    ]}]}];
    assert.equal(clean("aa aa মমম\nরর\nAAA\n111\noo\nReal story",scores),"AAA\n111\noo\nReal story");
    const paste=el("query").listeners.paste;
    paste({clipboardData:{items:[{kind:"string",type:"text/plain"}]},preventDefault(){assert.fail("text paste blocked");}});
    let resume, prevented=false;
    context.window.requestMedia=action=>{resume=action;};
    const image=new Blob(["test"],{type:"image/png"});
    const item={kind:"file",type:image.type,getAsFile:()=>image};
    paste({clipboardData:{items:[item]},preventDefault(){prevented=true;}});
    assert(prevented);
    const before=el("query").value;
    el("media-tools").disabled=true;
    await resume();
    assert.equal(el("query").value,before);
    el("media-tools").disabled=false;
    context.createImageBitmap=async()=>({width:400,height:200,close(){}});
    let raw="▪ Test headline | \n###", terminated=0;
    context.window.Tesseract={createWorker:async()=>({
        recognize:async()=>({data:{text:raw}}),terminate:async()=>{terminated++;}
    })};
    await resume();
    assert.equal(el("query").value,"Test headline");
    assert.equal(el("raw-ocr").textContent,raw);
    assert.equal(el("search-button").disabled,false);
    raw="■■■ |||";
    await context.readPicture(image);
    assert.equal(el("query").value,"Test headline");
    assert.equal(terminated,2);
    assert.equal(el("query").readOnly,false);
    console.log("Browser control smoke tests passed.");
})().catch(e=>{console.error(e);process.exitCode=1;});
