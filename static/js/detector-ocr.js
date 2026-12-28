const picture = document.getElementById("picture");
const query = document.getElementById("query");
const searchButton = document.getElementById("search-button");
const statusLine = document.getElementById("ocr-status");

async function loadOCR() {
    if (window.Tesseract) return window.Tesseract;
    const script = document.createElement("script");
    script.src = "https://cdn.jsdelivr.net/npm/tesseract.js@6.0.1/dist/tesseract.min.js";
    await new Promise((resolve, reject) => {
        script.onload = resolve;
        script.onerror = reject;
        document.head.appendChild(script);
    });
    return window.Tesseract;
}

// Only clean OCR output. Preserve ordinary punctuation, currency, dates,
// mixed scripts and the joiners used in Bengali and Hindi words.
function cleanImageText(text, blocks = []) {
    // Stylized borders can be read as repeated letters. Remove only whole
    // low-confidence lines of those shapes, never digits or capital initials.
    const noise = new Set();
    for (const block of blocks || []) {
        for (const paragraph of block.paragraphs || []) {
            for (const line of paragraph.lines || []) {
                const value = line.text?.trim();
                if (value && Number.isFinite(line.confidence) && line.confidence < 60 &&
                    value.split(/\s+/u).every(word => /^([\p{Ll}\p{Lo}])\1+$/u.test(word))) {
                    noise.add(value);
                }
            }
        }
    }
    const lines = [];
    for (const raw of text.split(/\r\n?|\n/)) {
        if (noise.has(raw.trim())) continue;
        const line = raw
            .replace(/[\u00ad\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff\ufe0f]/gu, "")
            .replace(/[\p{Co}\uFFFD\uFFFC\u2500-\u27bf\u{1f000}-\u{1faff}]/gu, " ")
            .replace(/[\u0000-\u001f\u007f-\u009f]/gu, " ")
            .replace(/[|¦_~^*\\=]{3,}/gu, " ")
            .replace(/(^|\s)[|¦\\_`•·»«]+(?=\s|$)/gu, " ")
            .replace(/^[\s|¦•]+|[\s|¦•]+$/gu, "")
            .replace(/\s+/gu, " ");
        if (!/[\p{L}\p{N}]/u.test(line)) continue;
        lines.push(line);
    }
    return lines.join("\n");
}

picture.addEventListener("change", () => readPicture(picture.files[0]));
query.addEventListener("paste", event => {
    const entry = Array.from(event.clipboardData?.items || []).find(
        item => item.kind === "file" && item.type.startsWith("image/"));
    if (!entry || query.readOnly) return;
    const file = entry.getAsFile();
    if (!file) return;
    event.preventDefault();
    window.requestMedia(() => readPicture(file));
});

async function readPicture(file) {
    if (picture.disabled || byId("media-tools").disabled || searchButton.disabled) return;
    if (!file) return;
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type) || file.size > 8 * 1024 * 1024) {
        statusLine.textContent = "Choose a PNG, JPEG or WebP image under 8 MB.";
        picture.value = "";
        return;
    }
    let worker;
    let bitmap;
    setBusy(true);
    byId("media-status").textContent = "";
    byId("original-ocr").hidden = true;
    byId("raw-ocr").textContent = "";
    try {
        bitmap = await createImageBitmap(file);
        if (bitmap.width * bitmap.height > 16000000) {
            statusLine.textContent = "Crop the screenshot to the headline and try again.";
            return;
        }
        showPreview(file);
        statusLine.textContent = "Reading English, Bengali and Hindi text…";
        const engine = await loadOCR();
        worker = await engine.createWorker(["eng", "ben", "hin"]);
        const { data } = await worker.recognize(file, {}, {text:true, blocks:true});
        const original = data.text.trim();
        const extracted = cleanImageText(original, data.blocks);
        if (extracted) {
            setInput(extracted);
            statusLine.textContent = (extracted.length > query.maxLength ? "Only the first 20,000 characters fit. " : "") +
                "Review the extracted text before searching.";
        } else {
            statusLine.textContent = "No readable text found. Your entry is unchanged. Try cropping the image.";
        }
        if (original && original !== query.value) {
            byId("raw-ocr").textContent = original.slice(0, 20000);
            byId("original-ocr").open = false;
            byId("original-ocr").hidden = false;
        }
    } catch {
        statusLine.textContent = "Could not read the screenshot. Check your connection or type the headline.";
    } finally {
        if (bitmap) bitmap.close();
        picture.value = "";
        setBusy(false);
        if (worker) await worker.terminate();
    }
}
