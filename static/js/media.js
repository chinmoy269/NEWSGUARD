const status = byId("media-status");
const transcribe = byId("transcribe");
const languages = {"en-IN":"english", "bn-IN":"bengali", "hi-IN":"hindi"};
const limit = 20000;

function insert(text) {
    if (!text.trim()) throw new Error("No readable text");
    const combined = [byId("query").value.trim(), text.trim()].filter(Boolean).join("\n");
    setInput(combined);
    status.textContent = (combined.length > limit ? "Truncated to 20,000 characters. " : "") +
        "Review the text before submitting.";
}

async function pdfText(file) {
    const base = "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/build/";
    const pdf = await import(base + "pdf.min.mjs");
    pdf.GlobalWorkerOptions.workerSrc = base + "pdf.worker.min.mjs";
    const doc = await pdf.getDocument({data:await file.arrayBuffer(), isEvalSupported:false}).promise;
    try {
        let text = "";
        for (let page = 1; page <= Math.min(30, doc.numPages) && text.length < limit; page++) {
            const content = await (await doc.getPage(page)).getTextContent();
            text += content.items.map(item => item.str || "").join(" ") + "\n";
        }
        insert(text);
        if (doc.numPages > 30) status.textContent += " Read up to 30 pages.";
    } finally {
        await doc.destroy();
    }
}

function waitFor(video, event) {
    return new Promise((resolve, reject) => {
        const timer = setTimeout(reject, 12000);
        video.onerror = () => { clearTimeout(timer); reject(); };
        video["on" + event] = () => { clearTimeout(timer); resolve(); };
    });
}

async function frames(file) {
    const video = document.createElement("video");
    video.muted = true;
    video.playsInline = true;
    const url = URL.createObjectURL(file);
    try {
        const ready = waitFor(video, "loadedmetadata");
        video.src = url;
        await ready;
        if (!Number.isFinite(video.duration) || !video.videoWidth) throw new Error();
        const canvas = document.createElement("canvas");
        const scale = Math.min(1, 1440 / Math.max(video.videoWidth, video.videoHeight));
        canvas.width = video.videoWidth * scale;
        canvas.height = video.videoHeight * scale;
        for (const fraction of [.05,.25,.5,.75,.95]) {
            const sought = waitFor(video, "seeked");
            video.currentTime = fraction * video.duration;
            await sought;
            canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
            const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", .92));
            if (!blob) continue;
            const button = document.createElement("button");
            button.type = "button";
            const img = new Image();
            img.src = URL.createObjectURL(blob);
            img.onload = () => URL.revokeObjectURL(img.src);
            img.alt = "Read text from frame";
            button.append(img, video.currentTime.toFixed(1) + "s");
            button.onclick = () => readPicture(blob);
            byId("frames").append(button);
        }
        status.textContent = "Choose a frame to replace the query with its text, or transcribe the audio.";
    } finally {
        URL.revokeObjectURL(url);
    }
}

const cue = byId("audio-cue");
let toneContext, previewTimer;
function showCue(label) {
    clearTimeout(previewTimer);
    byId("audio-caption").textContent = label;
    cue.hidden = !label;
}

// Unlock audio during the user's gesture, before asynchronous microphone access.
function prepareTones() {
    try {
        const Audio = window.AudioContext || window.webkitAudioContext;
        if (!Audio) return;
        if (!toneContext || toneContext.state === "closed") toneContext = new Audio();
        if (toneContext.state === "suspended") toneContext.resume().catch(() => {});
    } catch { /* Visual feedback remains available when audio is blocked. */ }
}

function beep(frequency) {
    if (!toneContext) return;
    try {
        const tone = toneContext.createOscillator();
        const volume = toneContext.createGain();
        const start = toneContext.currentTime;
        tone.frequency.value = frequency;
        volume.gain.setValueAtTime(0, start);
        volume.gain.linearRampToValueAtTime(.09, start + .012);
        volume.gain.linearRampToValueAtTime(0, start + .15);
        tone.connect(volume);
        volume.connect(toneContext.destination);
        tone.start(start);
        tone.stop(start + .16);
    } catch { /* A missing audio device must not interrupt transcription. */ }
}

function beginAudio(label) {
    showCue(label);
    beep(880);
    return () => {
        showCue("");
        beep(523);
    };
}

let speechFile;
document.addEventListener("ng-clear", () => { speechFile = null; showCue(""); });
byId("audio").addEventListener("click", () => showCue("Choose audio…"));
byId("audio").addEventListener("cancel", () => showCue(""));
for (const id of ["pdf", "audio", "media"]) {
    const input = byId(id);
    input.onchange = async () => {
        const file = input.files[0];
        input.value = "";
        showCue("");
        if (!file || byId("media-tools").disabled || byId("search-button").disabled) return;
        byId("frames").replaceChildren();
        transcribe.hidden = true;
        speechFile = null;
        syncQuery();
        byId("ocr-status").textContent = "";
        if (file.size > 60 * 1024 ** 2) {
            status.textContent = "Choose a file under 60 MB.";
            return;
        }
        if (id === "audio") {
            speechFile = file;
            transcribe.hidden = false;
            showCue("Audio ready");
            previewTimer = setTimeout(() => showCue(""), 1600);
            syncQuery();
            status.textContent = file.name + " · Choose the speech language, then transcribe to add the spoken text.";
            return;
        }
        setBusy(true);
        status.textContent = "Reading file…";
        try {
            if (id === "pdf") await pdfText(file);
            else {
                await frames(file);
                speechFile = file;
                transcribe.hidden = false;
            }
        } catch {
            status.textContent = id === "pdf" ? "Use an unlocked text PDF or an image of a scanned page." :
                "Could not read the video. Try an MP4 or WebM clip.";
        } finally {
            setBusy(false);
        }
    };
}

let recognizer;
transcribe.onclick = async () => {
    if (!speechFile || byId("media-tools").disabled || byId("search-button").disabled) return;
    setBusy(true);
    prepareTones();
    const endAudio = beginAudio("Transcribing…");
    status.textContent = "Decoding audio and loading the local speech model. The first download may take several minutes.";
    try {
        const context = new OfflineAudioContext(1, 16000, 16000);
        const audio = await context.decodeAudioData(await speechFile.arrayBuffer());
        const {pipeline, env} = await import("https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2");
        // Load the runtime directly from the allowed CDN. The library's WASM
        // cache otherwise tries to execute a blob script blocked by our CSP.
        env.useWasmCache = false;
        env.backends.onnx.wasm.numThreads = 1;
        recognizer ||= await pipeline("automatic-speech-recognition", "onnx-community/whisper-tiny", {dtype:"q8"});
        const output = await recognizer(audio.getChannelData(0).slice(0, 60*16000), {
            language:languages[byId("language").value], task:"transcribe", chunk_length_s:25, stride_length_s:4
        });
        insert(output.text);
        transcribe.hidden = true;
        speechFile = null;
    } catch {
        status.textContent = "Speech model or audio codec unavailable. Enter the spoken claim manually.";
    } finally {
        endAudio();
        setBusy(false);
    }
};

byId("voice").onclick = () => {
    const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Speech) {
        status.textContent = "Speech recognition is unavailable in this browser.";
        return;
    }
    if (!window.confirm("Allow dictation now? Your browser may send audio to its speech service. Only the transcript you submit goes to NewsGuard.")) return;
    const session = new Speech();
    session.lang = byId("language").value;
    let endAudio, finished = false;
    const finish = () => {
        if (finished) return;
        finished = true;
        document.removeEventListener("ng-revoke", stop);
        endAudio?.();
        setBusy(false);
    };
    const stop = () => {
        session.onresult = null;
        try { session.abort(); } catch {}
        finish();
    };
    document.addEventListener("ng-revoke", stop, {once:true});
    session.onstart = () => {
        if (finished || endAudio) return;
        endAudio = beginAudio("Listening…");
        status.textContent = "Listening…";
    };
    session.onresult = e => insert(e.results[0][0].transcript);
    session.onerror = () => {
        status.textContent = "No speech captured. Check microphone access.";
        finish();
    };
    session.onend = finish;
    prepareTones();
    setBusy(true);
    status.textContent = "Starting microphone…";
    try { session.start(); } catch {
        finish();
        status.textContent = "Unable to start dictation. Check microphone access.";
    }
};
byId("clean").onclick = () => {
    setInput(byId("query").value.replace(/^\s*(?:forwarded(?: many times)?|fwd:|forwarded message|ফরওয়ার্ড করা হয়েছে|फ़ॉरवर्ड किया गया)\s*/gim, "").trim());
    status.textContent = "Review names, phone numbers and private details before searching.";
};


// Difference hash compares relative brightness, not identity or publication dates.
function fingerprint(image) {
    const canvas = document.createElement("canvas");
    canvas.width = 9;
    canvas.height = 8;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(image, 0, 0, 9, 8);
    const bytes = ctx.getImageData(0, 0, 9, 8).data;
    const grey = i => bytes[i*4]*.299 + bytes[i*4+1]*.587 + bytes[i*4+2]*.114;
    return Array.from({length:64}, (_, bit) => {
        const i = bit + Math.floor(bit/8);
        return grey(i) > grey(i+1);
    });
}

byId("compare").onchange = async event => {
    const file = event.target.files[0];
    if (!file) return;
    let bitmap;
    try {
        if (file.size > 8*1024**2) throw new Error();
        bitmap = await createImageBitmap(file);
        if (bitmap.width*bitmap.height > 16000000) throw new Error();
        await byId("preview").decode();
        const a = fingerprint(byId("preview")), b = fingerprint(bitmap);
        const difference = a.filter((value, i) => value !== b[i]).length;
        const description = a.every(x => x === a[0]) || b.every(x => x === b[0]) ?
            "Too little detail." : difference <= 8 ? "Similar brightness pattern." : "Different brightness patterns.";
        byId("comparison").textContent = description + " Crops and edits can change this result. Check original publication dates separately.";
    } catch {
        byId("comparison").textContent = "Choose an image up to 8 MB and 16 million pixels.";
    } finally {
        bitmap?.close();
    }
};
