from services.security import configure
from datetime import datetime
from email.utils import parsedate_to_datetime
from services.article_reader import article_preview
from flask import Flask, redirect, render_template, request, url_for

from services.detector_service import SearchUnavailable, check_news
from services.news_api import get_top_headlines

from services.stream import stream_report
from collections import deque
from threading import Lock
from time import monotonic

app = Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=512000, MAX_FORM_MEMORY_SIZE=512000)
app.config["TRUSTED_HOSTS"] = ["localhost", "127.0.0.1", "[::1]"]
configure(app)
_recent = deque()
_quota_lock = Lock()


@app.before_request
def guard_local_checker():
    if request.method != "POST" or request.path not in {"/detect", "/api/detect", "/detect/stream"}:
        return
    if not app.testing and not app.config["PRODUCTION"] and request.remote_addr:
        now = monotonic()
        with _quota_lock:
            while _recent and now - _recent[0] >= 60:
                _recent.popleft()
            if len(_recent) >= 60:
                return {"error": "Please wait a minute before checking more stories.", "success": False}, 429
            _recent.append(now)


app.add_url_rule("/detect/stream", view_func=stream_report, methods=["POST"])


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.route("/")
def home():

    category = request.args.get(
        "category",
        "general"
    ).strip()


    if category not in {"general", "world", "business", "technology", "sports",
                        "entertainment", "science", "health"}:
        return "Unknown category", 400
    try:
        news = get_top_headlines(category)
    except Exception:
        app.logger.warning("Headlines unavailable")
        news = []

    return render_template(
        "index.html",
        news=news,
        category=category
    )


# ==================================================
# SEARCH NEWS
# ==================================================

@app.route("/search", methods=["GET", "POST"])
def search():

    query = (request.form if request.method == "POST" else request.args).get(
        "q",
        ""
    ).strip()


    if len(query) > 500:
        return "Search too long", 400
    if not query:
        return redirect(url_for("home"))


    from services.discovery import discover
    from services.news_api import search_google_news_rss
    try:
        news, notices = discover([query[:500]], search_google_news_rss)
    except (OSError, ValueError) as exc:
        news, notices = [], ["Search is unavailable. Please retry shortly."]
    return render_template("index.html", news=news, search_term=query, category="search", notices=notices)


# ==================================================
# NEWS ARTICLE PAGE
# ==================================================

@app.route(
    "/news",
    methods=["GET", "POST"]
)
def news_details():

    if request.method == "GET":

        url = request.args.get(
            "url",
            ""
        ).strip()

        title = request.args.get(
            "title",
            ""
        ).strip()

        text = request.args.get(
            "text",
            ""
        ).strip()

        content = request.args.get(
            "content",
            ""
        ).strip()

        source = request.args.get(
            "source",
            ""
        ).strip()

        source_url = request.args.get(
            "source_url",
            ""
        ).strip()

        image = request.args.get(
            "image",
            ""
        ).strip()


    else:

        url = request.form.get(
            "url",
            ""
        ).strip()

        title = request.form.get(
            "title",
            ""
        ).strip()

        image = request.form.get(
            "image",
            ""
        ).strip()

        text = request.form.get(
            "text",
            ""
        ).strip()

        content = request.form.get(
            "content",
            ""
        ).strip()

        source = request.form.get(
            "source",
            ""
        ).strip()

        source_url = request.form.get(
            "source_url",
            ""
        ).strip()


    if any(len(field) > 4096 for field in (url, source_url, image, title, source)):
        return "Article details too long", 400
    if max(len(text), len(content)) > 50000:
        return "Excerpt too long", 400
    content = article_preview(url, max((content, text), key=len))
    return render_template(
        "news.html",
        title=title,
        text=text,
        content=content,
        source=source,
        source_url=source_url,
        url=url,
        published=(request.form if request.method == 'POST' else request.args).get('published', '')[:100],
        image=image
    )


@app.route("/detect", methods=["GET", "POST"])
def detect():
    query = ""
    result = None
    error = None
    status = 200
    if request.method == "POST":
        query = request.form.get("query", "").strip()
        try:
            result = check_news(query)
        except ValueError as exc:
            error, status = str(exc), 400
        except SearchUnavailable as exc:
            error, status = str(exc), 503
    return render_template("detect.html", query=query, result=result, error=error), status


@app.post("/api/detect")
def api_detect():
    try:
        data = request.get_json(silent=True)
    except (RecursionError, ValueError):
        return {"success": False, "error": "Invalid JSON."}, 400
    if not isinstance(data, dict):
        return {"success": False, "error": "Send a JSON object."}, 400
    fields = ("query", "title", "text", "article_url")
    if set(data) - set(fields):
        return {"success": False, "error": "Unexpected input."}, 400
    if any(key in data and not isinstance(data[key], str) for key in fields):
        return {"success": False, "error": "Input fields must contain text."}, 400
    query = (data.get("query", "").strip() or
             "\n".join(data.get(k, "") for k in ("title", "text")).strip() or
             data.get("article_url", "").strip())
    try:
        return {"success": True, **check_news(query)}
    except ValueError as exc:
        return {"success": False, "error": str(exc)}, 400
    except SearchUnavailable as exc:
        return {"success": False, "error": str(exc)}, 503


@app.template_filter("news_date")
def news_date(value):
    if not value:
        return ""
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
        except (ValueError, TypeError, OverflowError):
            return value
    return date.strftime("%d %b %Y")


@app.get("/privacy")
def privacy():
    return render_template("privacy.html")


@app.get("/terms")
def terms():
    return render_template("terms.html")


if __name__ == "__main__":
    if app.config["PRODUCTION"]:
        raise RuntimeError("Use the production WSGI service.")
    app.run(host='127.0.0.1', port=5050, debug=False)
