"""Stream initial links and the final server-rendered report in one request."""
from concurrent.futures import ThreadPoolExecutor
import json
from queue import Empty, Queue
from threading import BoundedSemaphore

from flask import g, Response, render_template, request, stream_with_context
from services.detector_service import check_news, SearchUnavailable

slots = BoundedSemaphore(3)
workers = ThreadPoolExecutor(max_workers=3)


def stream_report():
    query = request.form.get("query", "").strip()
    if not query or len(query) > 20000:
        return {"error": "Enter up to 20,000 characters."}, 400
    if not slots.acquire(blocking=False):
        return {"error": "All search slots are in use. Try again shortly."}, 429
    queue = Queue()
    allow_ai = g.allow_ai

    def progress(message, items):
        queue.put(dict(message=message, links=[{k: a[k] for k in ("title", "url")} for a in items[:5]]))

    def run():
        try:
            queue.put(dict(result=check_news(query, progress=progress, allow_ai=allow_ai)))
        except SearchUnavailable as exc:
            queue.put(dict(error=str(exc), verdict="Search unavailable"))
        except ValueError as exc:
            queue.put(dict(error=str(exc)))
        except Exception:
            queue.put(dict(error="Could not complete this check. Try a shorter query."))
        finally:
            slots.release()

    try:
        workers.submit(run)
    except RuntimeError:
        slots.release()
        return {"error": "Temporarily unavailable."}, 503

    @stream_with_context
    def generate():
        while True:
            try:
                event = queue.get(timeout=90)
            except Empty:
                yield json.dumps({"error":"Search timed out. Try a shorter query."}) + "\n"
                return
            if "result" in event:
                event = dict(html=render_template("_report.html", result=event["result"], query=query))
            yield json.dumps(event) + "\n"
            if "message" not in event:
                break

    return Response(generate(), mimetype="application/x-ndjson", headers={"Cache-Control": "no-store"})

