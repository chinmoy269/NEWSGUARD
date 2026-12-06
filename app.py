from datetime import datetime
from email.utils import parsedate_to_datetime
from services.article_reader import article_preview
from flask import Flask, render_template, request

from services.detector_service import SearchUnavailable, check_news
from services.news_api import get_top_headlines, search_news

app = Flask(__name__)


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

        return render_template(
            "index.html",
            news=[],
            category="general"
        )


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


@app.template_filter("public_summary")
def public_summary(result):
    """Keep diagnostics and attribution in Sources without rewriting quotes."""
    import re
    from urllib.parse import urlsplit
    basis = result["summary_basis"]
    label = ""
    if "excerpts" in basis or "Related passages" in basis:
        label = "Source excerpts · Answer unconfirmed"
    elif basis.startswith("Submitted story"):
        label = "Submitted story · Unverified"
    elif basis in ("Different accounts", "Clarification needed", "Headline only"):
        label = basis
    elif basis.startswith("Insufficient evidence"):
        label = "Insufficient evidence"

    parts = result["summary_parts"]
    names = {"gemini", "tavily"}
    for item in result["sources"]:
        host = (urlsplit(item["url"]).hostname or "").removeprefix("www.")
        names.update((host, item["publisher"].casefold()))
        brand = host.split(".")[0]
        if len(brand) >= 4 and brand not in {"news", "sports", "daily", "times"}:
            names.add(brand)
    query = result.get("claim", "").casefold()
    if basis.startswith("Gemini answer"):
        parts = [dict(p) for p in parts]
        for name in sorted(names - {""}, key=len, reverse=True):
            for part in parts:
                part["text"] = re.sub(r"^according to (?:the )?" + re.escape(name) + r",\s*",
                                      "One report says ", part["text"], flags=re.I)
    body = " ".join(p["text"] for p in parts).casefold()
    for name in names - {""}:
        pattern = r"(?<!\w)" + re.escape(name) + r"(?!\w)"
        if re.search(pattern, body) and not re.search(pattern, query):
            # Do not strip attribution from an opinion or alter quoted evidence.
            refs = sorted({n for p in parts for n in p["refs"]})
            return label, [dict(text="Read the attributed account in Sources below.", refs=refs)]
    return label, parts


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
    app.run()
