"""Drama Finder — paste one TikTok clip, get the rest of the mini-drama.

A deliberately small, single-user app: one set of credentials (yours), one
library, no roles, no sign-ups, no third-party API keys. Everything it needs
lives in one JSON file under /config, so backing it up is a file copy.
"""

import json
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Flask, jsonify, redirect, render_template, request, send_from_directory,
    session, url_for,
)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

import finder

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

CONFIG_PATH = os.environ.get("CONFIG_PATH", "/config/config.json")
DEFAULT_ACCENT = "#ff5c8a"
ACCENT_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

# Credentials may come from the environment instead of the config file, for
# anyone who would rather keep them in their compose file.
ENV_USERNAME = os.environ.get("DRAMA_USERNAME", "").strip()
ENV_PASSWORD = os.environ.get("DRAMA_PASSWORD", "")

DEFAULT_CONFIG = {
    "username": "",
    "password_hash": "",
    "secret_key": "",
    "tiktok_cookie": os.environ.get("TIKTOK_COOKIE", ""),
    "accent_color": os.environ.get("ACCENT_COLOR", DEFAULT_ACCENT),
    "library": [],
}

MAX_TRACKED_EPISODES = 500
MAX_LOGIN_ATTEMPTS = 8
LOCKOUT_SECONDS = 15 * 60
_failed_attempts = {}


def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH) as f:
            saved = json.load(f)
        cfg = dict(DEFAULT_CONFIG)
        cfg.update(saved)
        return cfg
    return dict(DEFAULT_CONFIG)


def save_config(updates):
    cfg = load_config()
    cfg.update(updates)
    directory = os.path.dirname(CONFIG_PATH)
    if directory:
        os.makedirs(directory, exist_ok=True)
    # Write to a temp file first so a crash mid-write can't shred the library.
    temp = CONFIG_PATH + ".tmp"
    with open(temp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.replace(temp, CONFIG_PATH)
    return cfg


def clean_accent(value):
    # Interpolated straight into a <style> block, so only a literal hex gets in.
    if isinstance(value, str) and ACCENT_RE.match(value.strip()):
        return value.strip().lower()
    return DEFAULT_ACCENT


def credentials_set(cfg):
    return bool(ENV_USERNAME and ENV_PASSWORD) or bool(cfg.get("password_hash"))


def check_credentials(cfg, username, password):
    if ENV_USERNAME and ENV_PASSWORD:
        return (secrets.compare_digest(username, ENV_USERNAME)
                and secrets.compare_digest(password, ENV_PASSWORD))
    if not cfg.get("password_hash"):
        return False
    return (username == cfg.get("username")
            and check_password_hash(cfg["password_hash"], password))


def record_failed_attempt(ip):
    now = time.time()
    attempts = [t for t in _failed_attempts.get(ip, []) if now - t < LOCKOUT_SECONDS]
    attempts.append(now)
    _failed_attempts[ip] = attempts


def is_locked_out(ip):
    now = time.time()
    attempts = [t for t in _failed_attempts.get(ip, []) if now - t < LOCKOUT_SECONDS]
    _failed_attempts[ip] = attempts
    return len(attempts) >= MAX_LOGIN_ATTEMPTS


_bootstrap = load_config()
if not _bootstrap.get("secret_key"):
    _bootstrap = save_config({"secret_key": secrets.token_hex(32)})
app.secret_key = _bootstrap["secret_key"]
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true",
    PERMANENT_SESSION_LIFETIME=timedelta(days=90),
)

PUBLIC_ENDPOINTS = {"login", "setup", "static", "manifest", "service_worker"}


@app.before_request
def require_login():
    if request.endpoint in PUBLIC_ENDPOINTS or request.endpoint is None:
        return
    cfg = load_config()
    if not credentials_set(cfg):
        if request.path.startswith("/api/"):
            return jsonify({"error": "setup required"}), 401
        return redirect(url_for("setup"))
    if not session.get("authenticated"):
        if request.path.startswith("/api/"):
            return jsonify({"error": "unauthorized"}), 401
        return redirect(url_for("login"))


def json_body():
    # A request without a JSON content-type makes request.json raise; be kind.
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

@app.route("/setup", methods=["GET", "POST"])
def setup():
    cfg = load_config()
    if credentials_set(cfg):
        return redirect(url_for("login"))
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm") or ""
        if len(username) < 2:
            return render_template("setup.html", error="Pick a username of at least 2 characters.",
                                   accent_color=clean_accent(cfg.get("accent_color")))
        if len(password) < 8:
            return render_template("setup.html", error="Use a password of at least 8 characters.",
                                   accent_color=clean_accent(cfg.get("accent_color")))
        if password != confirm:
            return render_template("setup.html", error="Those two passwords don't match.",
                                   accent_color=clean_accent(cfg.get("accent_color")))
        save_config({"username": username, "password_hash": generate_password_hash(password)})
        session["authenticated"] = True
        session["username"] = username
        session.permanent = True
        return redirect(url_for("index"))
    return render_template("setup.html", error="", accent_color=clean_accent(cfg.get("accent_color")))


@app.route("/login", methods=["GET", "POST"])
def login():
    cfg = load_config()
    if not credentials_set(cfg):
        return redirect(url_for("setup"))
    accent = clean_accent(cfg.get("accent_color"))
    if request.method == "POST":
        ip = request.remote_addr or "?"
        if is_locked_out(ip):
            return render_template("login.html", accent_color=accent,
                                   error="Too many attempts. Try again in 15 minutes.")
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        if check_credentials(cfg, username, password):
            _failed_attempts.pop(ip, None)
            session["authenticated"] = True
            session["username"] = username
            session.permanent = True
            return redirect(url_for("index"))
        record_failed_attempt(ip)
        return render_template("login.html", accent_color=accent,
                               error="Wrong username or password.")
    return render_template("login.html", accent_color=accent, error="")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/api/change-password", methods=["POST"])
def change_password():
    cfg = load_config()
    if ENV_USERNAME and ENV_PASSWORD:
        return jsonify({"error": "Your login is set by DRAMA_USERNAME/DRAMA_PASSWORD — "
                                 "change it there and restart."}), 400
    body = json_body()
    if not check_credentials(cfg, cfg.get("username", ""), body.get("current") or ""):
        return jsonify({"error": "Current password is wrong."}), 403
    new = body.get("new") or ""
    if len(new) < 8:
        return jsonify({"error": "Use a password of at least 8 characters."}), 400
    save_config({"password_hash": generate_password_hash(new)})
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# Pages and settings
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    cfg = load_config()
    return render_template(
        "index.html",
        accent_color=clean_accent(cfg.get("accent_color")),
        username=session.get("username", ""),
        env_login=bool(ENV_USERNAME and ENV_PASSWORD),
    )


@app.route("/manifest.json")
def manifest():
    return send_from_directory("static", "manifest.json")


@app.route("/sw.js")
def service_worker():
    response = send_from_directory("static", "sw.js")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Content-Type"] = "application/javascript"
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.route("/api/settings", methods=["GET"])
def get_settings():
    cfg = load_config()
    cookie = cfg.get("tiktok_cookie") or ""
    return jsonify({
        "username": cfg.get("username") or ENV_USERNAME,
        "accent_color": clean_accent(cfg.get("accent_color")),
        # Never hand the cookie itself back to the browser; just say if it's set.
        "cookie_set": bool(cookie),
        "cookie_from_env": bool(os.environ.get("TIKTOK_COOKIE")),
        "env_login": bool(ENV_USERNAME and ENV_PASSWORD),
    })


@app.route("/api/settings", methods=["POST"])
def update_settings():
    body = json_body()
    updates = {}
    if "accent_color" in body:
        updates["accent_color"] = clean_accent(body["accent_color"])
    if "tiktok_cookie" in body:
        updates["tiktok_cookie"] = str(body["tiktok_cookie"] or "")[:8000]
    if updates:
        save_config(updates)
    return get_settings()


# ---------------------------------------------------------------------------
# The finder
# ---------------------------------------------------------------------------

@app.route("/api/resolve", methods=["POST"])
def resolve():
    cfg = load_config()
    result = finder.find_series(json_body().get("url", ""), cookie=cfg.get("tiktok_cookie") or "")
    if result.get("error"):
        return jsonify(result), 400
    tracked = next(
        (s for s in cfg.get("library", []) if s.get("key") == result["series"].get("key")), None
    )
    result["tracked_id"] = tracked["id"] if tracked else None
    return jsonify(result)


# ---------------------------------------------------------------------------
# The library
# ---------------------------------------------------------------------------

def clean_text(value, limit=400):
    return str(value or "")[:limit]


def clean_link(value):
    value = str(value or "").strip()[:500]
    return value if value.startswith("http://") or value.startswith("https://") else ""


def episode_record(ep):
    if not isinstance(ep, dict):
        return None
    try:
        number = int(ep.get("number"))
    except (TypeError, ValueError):
        return None
    if not 0 < number <= 2000:
        return None
    return {
        "number": number,
        "url": clean_link(ep.get("url")),
        "caption": clean_text(ep.get("caption")),
        "thumbnail": clean_link(ep.get("thumbnail")),
        "origin": clean_text(ep.get("origin"), 20),
        "assumed": bool(ep.get("assumed")),
        "watched": bool(ep.get("watched")),
    }


def merge_episodes(existing, incoming):
    """Fold freshly-found episodes into a tracked series without losing watched
    marks or any link that was pasted in by hand."""
    by_number = {e["number"]: e for e in existing}
    for ep in incoming:
        record = episode_record(ep)
        if not record:
            continue
        current = by_number.get(record["number"])
        if not current:
            by_number[record["number"]] = record
            continue
        record["watched"] = current.get("watched", False)
        # A re-scan must never blank out a link we already have.
        record["url"] = record["url"] or current.get("url", "")
        record["thumbnail"] = record["thumbnail"] or current.get("thumbnail", "")
        by_number[record["number"]] = record
    return [by_number[n] for n in sorted(by_number)][:MAX_TRACKED_EPISODES]


def series_payload(series):
    episodes = series.get("episodes", [])
    total = series.get("total") or max((e["number"] for e in episodes), default=0)
    next_up = None
    for number in range(1, (total or 0) + 1):
        match = next((e for e in episodes if e["number"] == number), None)
        if not match or not match.get("watched"):
            next_up = {"number": number, "url": (match or {}).get("url", "")}
            break
    return {
        **series,
        "total": total or None,
        "watched_count": sum(1 for e in episodes if e.get("watched")),
        "found_count": len(episodes),
        "next_up": next_up,
        "missing": [
            n for n in range(1, (total or 0) + 1)
            if not any(e["number"] == n and e.get("url") for e in episodes)
        ][:200],
    }


def find_record(cfg, series_id):
    return next((s for s in cfg.get("library", []) if s.get("id") == series_id), None)


def valid_total(value):
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value <= 2000


@app.route("/api/library", methods=["GET"])
def library():
    cfg = load_config()
    items = [series_payload(s) for s in cfg.get("library", [])]
    items.sort(key=lambda s: s.get("updated_at", ""), reverse=True)
    return jsonify(items)


@app.route("/api/library", methods=["POST"])
def library_save():
    cfg = load_config()
    body = json_body()
    series_in = body.get("series") if isinstance(body.get("series"), dict) else {}
    source_in = body.get("source") if isinstance(body.get("source"), dict) else {}
    title = clean_text(series_in.get("title"), 200).strip()
    if not title:
        return jsonify({"error": "No series title to save."}), 400

    key = finder.series_key(title)
    items = cfg.get("library", [])
    series = next((s for s in items if s.get("key") == key), None)
    now = datetime.utcnow().isoformat() + "Z"
    if not series:
        series = {"id": uuid.uuid4().hex[:12], "key": key, "created_at": now, "episodes": []}
        items.append(series)

    total = series_in.get("total")
    series.update({
        "title": title,
        "author": clean_text(source_in.get("author"), 80),
        "author_name": clean_text(source_in.get("author_name"), 120),
        "author_url": clean_link(source_in.get("author_url")),
        "source_url": clean_link(source_in.get("url")) or series.get("source_url", ""),
        "thumbnail": clean_link(source_in.get("thumbnail")) or series.get("thumbnail", ""),
        "playlist_url": clean_link(series_in.get("playlist_url")),
        "total": total if valid_total(total) else series.get("total"),
        "updated_at": now,
    })
    incoming = body.get("episodes")
    series["episodes"] = merge_episodes(
        series.get("episodes", []), incoming if isinstance(incoming, list) else []
    )
    save_config({"library": items})
    return jsonify(series_payload(series))


@app.route("/api/library/<series_id>", methods=["DELETE"])
def library_delete(series_id):
    cfg = load_config()
    series = find_record(cfg, series_id)
    if not series:
        return jsonify({"error": "not found"}), 404
    save_config({"library": [s for s in cfg["library"] if s is not series]})
    return jsonify({"ok": True})


@app.route("/api/library/<series_id>/episode", methods=["POST"])
def library_episode(series_id):
    cfg = load_config()
    series = find_record(cfg, series_id)
    if not series:
        return jsonify({"error": "not found"}), 404
    body = json_body()
    try:
        number = int(body.get("number"))
    except (TypeError, ValueError):
        return jsonify({"error": "bad episode number"}), 400
    if not 0 < number <= 2000:
        return jsonify({"error": "bad episode number"}), 400

    episodes = series.get("episodes", [])
    entry = next((e for e in episodes if e["number"] == number), None)
    if not entry:
        entry = {"number": number, "url": "", "caption": "", "thumbnail": "",
                 "origin": "manual", "assumed": False, "watched": False}
        episodes.append(entry)
        episodes.sort(key=lambda e: e["number"])
    if "watched" in body:
        entry["watched"] = bool(body["watched"])
    if "url" in body:
        entry["url"] = clean_link(body["url"])
        entry["origin"] = entry.get("origin") or "manual"
    series["episodes"] = episodes[:MAX_TRACKED_EPISODES]
    series["updated_at"] = datetime.utcnow().isoformat() + "Z"
    save_config({"library": cfg["library"]})
    return jsonify(series_payload(series))


@app.route("/api/library/<series_id>/total", methods=["POST"])
def library_total(series_id):
    cfg = load_config()
    series = find_record(cfg, series_id)
    if not series:
        return jsonify({"error": "not found"}), 404
    try:
        total = int(json_body().get("total"))
    except (TypeError, ValueError):
        return jsonify({"error": "bad total"}), 400
    if not valid_total(total):
        return jsonify({"error": "bad total"}), 400
    series["total"] = total
    series["updated_at"] = datetime.utcnow().isoformat() + "Z"
    save_config({"library": cfg["library"]})
    return jsonify(series_payload(series))


@app.route("/api/library/<series_id>/refresh", methods=["POST"])
def library_refresh(series_id):
    cfg = load_config()
    series = find_record(cfg, series_id)
    if not series:
        return jsonify({"error": "not found"}), 404
    source = series.get("source_url") or next(
        (e["url"] for e in series.get("episodes", []) if e.get("url")), ""
    )
    if not source:
        return jsonify({"error": "No TikTok link stored for this series to re-scan."}), 400
    result = finder.find_series(source, cookie=cfg.get("tiktok_cookie") or "")
    if result.get("error"):
        return jsonify(result), 400
    before = len(series.get("episodes", []))
    series["episodes"] = merge_episodes(series.get("episodes", []), result.get("episodes", []))
    new_total = result.get("series", {}).get("total")
    if valid_total(new_total) and (series.get("total") or 0) < new_total:
        series["total"] = new_total
    series["updated_at"] = datetime.utcnow().isoformat() + "Z"
    save_config({"library": cfg["library"]})
    payload = series_payload(series)
    payload["added"] = len(series["episodes"]) - before
    payload["warnings"] = result.get("warnings", [])
    return jsonify(payload)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
