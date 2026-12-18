"""Browser protections and bounded admission. The production proxy owns shared quotas."""
import os
import re
import secrets
from datetime import timedelta
from threading import BoundedSemaphore
from flask import g, request, session
from werkzeug.middleware.proxy_fix import ProxyFix

CHECKS = {"/detect", "/api/detect", "/detect/stream"}
PRIVATE = CHECKS | {"/news", "/search"}
CSP = (
    "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; "
    "form-action 'self'; style-src 'self'; img-src 'self' https: blob: data:; "
    "media-src 'self' blob:; script-src 'self'; connect-src 'self'"
)
MEDIA_CSP = CSP.replace(
    "script-src 'self'; connect-src 'self'",
    "script-src 'self' 'wasm-unsafe-eval' https://cdn.jsdelivr.net; "
    "worker-src 'self' blob: https://cdn.jsdelivr.net; "
    "connect-src 'self' blob: https://cdn.jsdelivr.net https://tessdata.projectnaptha.com "
    "https://huggingface.co https://*.huggingface.co https://*.hf.co"
)


def permission(name):
    """Only an explicit, unambiguous opt-in for this policy version counts."""
    header = request.headers.getlist("X-NewsGuard-" + name)
    values = header + request.form.getlist("ng_" + name)
    return values == ["v1"]


def configure(app):
    production = os.getenv("NEWSGUARD_PRODUCTION") == "1"
    app.config.update(PRODUCTION=production, MAX_FORM_PARTS=20,
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict",
                      SESSION_COOKIE_SECURE=production, SESSION_REFRESH_EACH_REQUEST=False,
                      PERMANENT_SESSION_LIFETIME=timedelta(minutes=30))
    if production:
        host = os.getenv("NEWSGUARD_HOST", "")
        key = os.getenv("NEWSGUARD_SECRET", "")
        if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?[.])+[a-z]{2,63}", host):
            raise RuntimeError("Set NEWSGUARD_HOST to the canonical DNS name.")
        if not re.fullmatch(r"[0-9a-f]{64}", key) or len(set(key)) < 8:
            raise RuntimeError("Generate NEWSGUARD_SECRET with secrets.token_hex(32).")
        if os.getenv("NEWSGUARD_DISK_CACHE") == "1":
            raise RuntimeError("Disable the disk cache for public operation.")
        app.config.update(TRUSTED_HOSTS=[host], SECRET_KEY=key,
                          SESSION_COOKIE_NAME="__Host-ng", DEBUG=False)
        # Unix socket only. The single edge overwrites the protocol header.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1)
        app.log_exception = lambda info: app.logger.error("Unhandled %s", info[0].__name__)

    slots = BoundedSemaphore(3)

    @app.before_request
    def protect():
        if production and request.endpoint == "static":
            if request.view_args["filename"] not in {
                "favicon.svg", "css/style.css", "css/findings.css", "js/images.js",
                "js/check.js", "js/permissions.js", "js/media.js", "js/detector-ocr.js"
            }:
                return "Not found", 404
        if production and request.endpoint == "home" and set(request.args) - {"category"}:
            return "Unexpected parameter", 400
        if production and request.method == "POST" and request.query_string:
            return {"error": "Use the request body."}, 400
        if production and not request.is_secure:
            return {"error": "HTTPS required."}, 400
        if request.path in PRIVATE and request.method in ("GET", "HEAD") and production:
            if request.path in ("/news", "/search") or request.query_string:
                return {"error": "Use the website form."}, 405
        if request.method != "POST":
            return
        origin = request.headers.get("Origin")
        if (origin or production) and origin != request.host_url.rstrip("/"):
            return {"error": "Open NewsGuard directly and retry."}, 403
        if request.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
            return {"error": "Same origin required."}, 403
        if request.path not in PRIVATE:
            return
        if request.path == "/api/detect":
            if not request.is_json:
                return {"error": "JSON required."}, 415
        elif request.content_length and request.mimetype not in ("application/x-www-form-urlencoded", "multipart/form-data"):
            return {"error": "Form required."}, 415
        elif request.files:
            return {"error": "Submit text only."}, 400
        if production and request.path in CHECKS:
            expected = session.get("csrf")
            token = request.headers.get("X-CSRF-Token") or request.form.get("csrf", "")
            if not expected or not token.isascii() or not secrets.compare_digest(expected, token):
                return {"error": "Reload the checker and try again."}, 403
        if not (permission("terms") and permission("search")):
            return {"error": "Review Privacy choices before sending a search or article."}, 403
        g.allow_ai = request.path in CHECKS and permission("ai")
        if request.path != "/detect/stream" and production:
            if not slots.acquire(blocking=False):
                return {"error": "Busy. Try again shortly."}, 429
            g.has_slot = True

    @app.errorhandler(413)
    def too_large(exc):
        return {"error": "Submission too large."}, 413

    @app.teardown_request
    def release(exc):
        if g.pop("has_slot", False):
            slots.release()

    @app.context_processor
    def csrf_field():
        if production and request.endpoint == "detect":
            if "csrf" not in session:
                session.permanent = True
                session["csrf"] = secrets.token_urlsafe(32)
            return {"csrf": session["csrf"]}
        return {}

    @app.after_request
    def headers(response):
        h = response.headers
        h["Content-Security-Policy"] = MEDIA_CSP if request.endpoint == "detect" else CSP
        h["X-Frame-Options"] = "DENY"
        h["X-Content-Type-Options"] = "nosniff"
        h["Referrer-Policy"] = "same-origin"
        h["Cross-Origin-Resource-Policy"] = "same-origin"
        h["Permissions-Policy"] = "camera=(), geolocation=(), payment=(), microphone=(self)"
        if production:
            h["Strict-Transport-Security"] = "max-age=31536000"
        if response.status_code == 429:
            h["Retry-After"] = "10"
        if production and request.endpoint == "home" and response.status_code == 200:
            h["Cache-Control"] = "public, max-age=15, s-maxage=60"
        elif request.endpoint != "static" or response.status_code != 200:
            h["Cache-Control"] = "private, no-store"
        return response
