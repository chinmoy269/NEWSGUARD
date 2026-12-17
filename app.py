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
_recent = deque()
_quota_lock = Lock()


@app.before_request
def guard_local_checker():
    if request.method != "POST" or request.path not in {"/detect", "/api/detect", "/detect/stream"}:
        return
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
        return {"error": "Open the checker directly on this device.", "success": False}, 403
    if not app.testing and request.remote_addr:
        now = monotonic()
        with _quota_lock:
            while _recent and now - _recent[0] >= 60:
                _recent.popleft()
            if len(_recent) >= 60:
                return {"error": "Please wait a minute before checking more stories.", "success": False}, 429
            _recent.append(now)


app.add_url_rule("/detect/stream", view_func=stream_report, methods=["POST"])


@app.after_request
def private_checks(response):
    if request.path in ("/detect", "/api/detect", "/detect/stream"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.route("/")
def home():

    category = request.args.get(
        "category",
        "general"
    ).strip()


    try:

        # get_top_headlines() already returns a LIST of articles
        # (not a dict with an "articles" key), so use it directly.
        news = get_top_headlines(
            category
        )

        if not news:

            print(
                "News API Error: no articles returned for category:",
                category
            )


    except Exception as e:

        print(
            "News API Error:",
            e
        )

        news = []


    return render_template(
        "index.html",
        news=news,
        category=category
    )


# ==================================================
# SEARCH NEWS
# ==================================================

@app.route("/search")
def search():

    query = request.args.get(
        "q",
        ""
    ).strip()


    if not query:
        return redirect(url_for("home"))


    from services.discovery import discover
    from services.news_api import search_google_news_rss
    try:
        news, notices = discover([query[:500]], search_google_news_rss)
    except (OSError, ValueError) as exc:
        news, notices = [], [str(exc)]
    return render_template("index.html", news=news, category="search", notices=notices)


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


    content = article_preview(url, max((content, text), key=len))
    return render_template(
        "news.html",
        title=title,
        text=text,
        content=content,
        source=source,
        source_url=source_url,
        url=url,
        published=request.values.get('published', ''),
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
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {"success": False, "error": "Send a JSON object."}, 400
    fields = ("query", "title", "text", "article_url")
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
    app.run(host='127.0.0.1', port=5050, debug=False)
