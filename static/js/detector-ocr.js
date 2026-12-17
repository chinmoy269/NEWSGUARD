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

picture.addEventListener("change", () => readPicture(picture.files[0]));
async function readPicture(file) {
    if (picture.disabled) return;
    if (!file) return;
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type) || file.size > 8 * 1024 * 1024) {
        statusLine.textContent = "Choose a PNG, JPEG or WebP image under 8 MB.";
        picture.value = "";
        return;
    }
    let worker;
    let bitmap;
    picture.disabled = true;
    searchButton.disabled = true;
    query.readOnly = true;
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
        const { data } = await worker.recognize(file);
        const extracted = data.text.trim();
        if (extracted) {
            query.value = extracted.slice(0, query.maxLength);
            statusLine.textContent = "Review the extracted text, then select Search sources.";
        } else {
            statusLine.textContent = "No readable text found. Crop the headline or type it above.";
        }
    } catch {
        statusLine.textContent = "Could not read the screenshot. Check your connection or type the headline.";
    } finally {
        if (bitmap) bitmap.close();
        picture.value = "";
        picture.disabled = false;
        searchButton.disabled = false;
        query.readOnly = false;
        if (worker) await worker.terminate();
    }
}
