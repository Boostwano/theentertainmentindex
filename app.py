import json
import os
import re
import secrets
import smtplib
import time
import uuid
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.image import MIMEImage
from functools import wraps

import base64

import requests
from apscheduler.schedulers.background import BackgroundScheduler
from pywebpush import webpush, WebPushException
from py_vapid import Vapid02
from cryptography.hazmat.primitives import serialization
from flask import Flask, request, jsonify, render_template, redirect, url_for, session, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import generate_password_hash, check_password_hash

import dramafinder

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

TMDB_BASE = "https://api.themoviedb.org/3"
CONFIG_PATH = os.environ.get("CONFIG_PATH", "/config/config.json")

DEFAULT_ROOT_FOLDERS = [
    {"id": "movies", "label": "Movies", "path": os.environ.get("ROOT_FOLDER_MOVIES", "/data/Movies"), "type": "movie"},
    {"id": "kids_movies", "label": "Kids Movies", "path": os.environ.get("ROOT_FOLDER_KIDS_MOVIES", "/data/Kids_Movies"), "type": "movie"},
    {"id": "tv", "label": "TV", "path": os.environ.get("ROOT_FOLDER_TV", "/data/TV"), "type": "tv"},
    {"id": "kids_tv", "label": "Kids Shows", "path": os.environ.get("ROOT_FOLDER_KIDS_TV", "/data/Kids_Shows"), "type": "tv"},
]

DEFAULT_ACCENT_COLOR = "#4fc3f7"

DEFAULT_CONFIG = {
    "tmdb_api_key": os.environ.get("TMDB_API_KEY", ""),
    "sonarr_url": os.environ.get("SONARR_URL", "http://sonarr:8989"),
    "sonarr_api_key": os.environ.get("SONARR_API_KEY", ""),
    "radarr_url": os.environ.get("RADARR_URL", "http://radarr:7878"),
    "radarr_api_key": os.environ.get("RADARR_API_KEY", ""),
    "root_folders": DEFAULT_ROOT_FOLDERS,
    "allowed_radarr_profile_ids": [],
    "allowed_sonarr_profile_ids": [],
    "users": [],
    "requests": [],
    "registrations": [],
    "secret_key": "",
    "notify_email": "",
    "smtp_host": "",
    "smtp_port": 587,
    "smtp_username": "",
    "smtp_password": "",
    "smtp_use_tls": True,
    "smtp_from": "",
    "vapid_private_key": "",
    "vapid_public_key": "",
    "push_subscriptions": {},
    "accent_color": os.environ.get("ACCENT_COLOR", DEFAULT_ACCENT_COLOR),
    "login_log": [],
    "tiktok_cookie": os.environ.get("TIKTOK_COOKIE", ""),
    "drama_library": [],
}

# Fields that must never be editable through the generic /api/config save path,
# or returned to the browser in a config read.
MANAGED_FIELDS = {
    "users", "requests", "registrations", "secret_key",
    "vapid_private_key", "vapid_public_key", "push_subscriptions", "login_log",
    "drama_library",
}

MAX_LOGIN_LOG_ENTRIES = 500


def record_login(cfg, username, ip):
    log = cfg.get("login_log", [])
    log.append({
        "username": username,
        "ip": ip,
        "at": datetime.utcnow().isoformat() + "Z",
    })
    log = log[-MAX_LOGIN_LOG_ENTRIES:]
    save_config({"login_log": log})

# Fields only an admin should see (credentials); requesters get everything else.
ADMIN_ONLY_CONFIG_FIELDS = {
    "tmdb_api_key", "sonarr_url", "sonarr_api_key", "radarr_url", "radarr_api_key",
    "notify_email", "smtp_host", "smtp_port", "smtp_username", "smtp_password",
    "smtp_use_tls", "smtp_from", "tiktok_cookie",
}


def send_email(cfg, to_address, subject, body, attachments=None):
    if not cfg.get("smtp_host") or not to_address:
        return False, "Email is not configured"
    try:
        if attachments:
            msg = MIMEMultipart()
            msg.attach(MIMEText(body))
            for filename, data, mimetype in attachments:
                subtype = (mimetype.split("/")[-1] if mimetype else "png") or "png"
                img = MIMEImage(data, _subtype=subtype)
                img.add_header("Content-Disposition", "attachment", filename=filename)
                msg.attach(img)
        else:
            msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = cfg.get("smtp_from") or cfg.get("smtp_username") or "theentertainmentindex@localhost"
        msg["To"] = to_address
        with smtplib.SMTP(cfg["smtp_host"], int(cfg.get("smtp_port") or 587), timeout=10) as server:
            if cfg.get("smtp_use_tls", True):
                server.starttls()
            if cfg.get("smtp_username"):
                server.login(cfg["smtp_username"], cfg.get("smtp_password", ""))
            server.sendmail(msg["From"], [to_address], msg.as_string())
        return True, None
    except Exception as e:
        return False, str(e)


def send_notification_email(cfg, subject, body, attachments=None):
    return send_email(cfg, cfg.get("notify_email"), subject, body, attachments=attachments)


def ensure_vapid_keys(cfg):
    if cfg.get("vapid_private_key") and cfg.get("vapid_public_key"):
        return cfg["vapid_private_key"], cfg["vapid_public_key"]
    vapid = Vapid02()
    vapid.generate_keys()
    private_pem = vapid.private_pem().decode()
    public_bytes = vapid.public_key.public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    public_b64 = base64.urlsafe_b64encode(public_bytes).rstrip(b"=").decode()
    cfg = save_config({"vapid_private_key": private_pem, "vapid_public_key": public_b64})
    return cfg["vapid_private_key"], cfg["vapid_public_key"]


def send_push_to_user(cfg, username, title, body, url="/"):
    subs = cfg.get("push_subscriptions", {}).get(username, [])
    if not subs:
        return
    private_key, _ = ensure_vapid_keys(cfg)
    payload = json.dumps({"title": title, "body": body, "url": url})
    remaining = []
    changed = False
    for sub in subs:
        try:
            webpush(
                subscription_info=sub,
                data=payload,
                vapid_private_key=private_key,
                vapid_claims={"sub": "mailto:admin@localhost"},
            )
            remaining.append(sub)
        except WebPushException as e:
            status = e.response.status_code if e.response is not None else None
            if status in (404, 410):
                changed = True  # expired subscription, drop it
            else:
                remaining.append(sub)
        except Exception:
            remaining.append(sub)
    if changed:
        all_subs = cfg.get("push_subscriptions", {})
        all_subs[username] = remaining
        save_config({"push_subscriptions": all_subs})


def send_push_to_admins(cfg, title, body, url="/"):
    for u in cfg.get("users", []):
        if u.get("role") == "admin":
            send_push_to_user(cfg, u["username"], title, body, url)


def find_user(cfg, username):
    for u in cfg.get("users", []):
        if u["username"] == username:
            return u
    return None


def current_user(cfg=None):
    cfg = cfg or load_config()
    return find_user(cfg, session.get("username"))


def is_admin(cfg=None):
    user = current_user(cfg)
    return bool(user and user.get("role") == "admin")


def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not is_admin():
            return jsonify({"error": "Admin access required"}), 403
        return f(*args, **kwargs)
    return wrapper


MAX_LOGIN_ATTEMPTS = 5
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
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    with open(CONFIG_PATH, "w") as f:
        json.dump(cfg, f, indent=2)
    return cfg


ACCENT_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def clean_accent_color(value):
    # Interpolated straight into a <style> block, so only ever let a literal
    # 6-digit hex through — anything else could break out and inject CSS.
    if isinstance(value, str) and ACCENT_COLOR_RE.match(value.strip()):
        return value.strip().lower()
    return DEFAULT_ACCENT_COLOR


def root_folder_path(cfg, destination_id):
    for rf in cfg.get("root_folders", []):
        if rf["id"] == destination_id:
            return rf["path"]
    return None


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


# Ensure a stable, persisted secret key so sessions survive container restarts.
_bootstrap_cfg = load_config()
if not _bootstrap_cfg.get("secret_key"):
    _bootstrap_cfg = save_config({"secret_key": secrets.token_hex(32)})
app.secret_key = _bootstrap_cfg["secret_key"]

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
)

PUBLIC_ENDPOINTS = {"login", "setup_auth", "register", "static"}
PASSWORD_CHANGE_EXEMPT_ENDPOINTS = {"force_password_change", "logout"}


@app.before_request
def enforce_auth():
    if request.endpoint in PUBLIC_ENDPOINTS or request.endpoint is None:
        return
    cfg = load_config()
    if not cfg.get("users"):
        if request.path.startswith("/api/"):
            return jsonify({"error": "setup required"}), 401
        return redirect(url_for("setup_auth"))
    if not session.get("authenticated"):
        if request.path.startswith("/api/"):
            return jsonify({"error": "unauthorized"}), 401
        return redirect(url_for("login"))
    user = find_user(cfg, session.get("username"))
    if user and user.get("must_change_password") and request.endpoint not in PASSWORD_CHANGE_EXEMPT_ENDPOINTS:
        if request.path.startswith("/api/"):
            return jsonify({"error": "password change required"}), 403
        return redirect(url_for("force_password_change"))


@app.route("/setup", methods=["GET", "POST"])
def setup_auth():
    cfg = load_config()
    if cfg.get("users"):
        return redirect(url_for("login"))
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        if not username:
            error = "Please choose a username."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif password != confirm:
            error = "Passwords do not match."
        else:
            save_config({"users": [{"username": username, "password_hash": generate_password_hash(password), "role": "admin"}]})
            session.clear()
            session["authenticated"] = True
            session["username"] = username
            session.permanent = True
            return redirect(url_for("index"))
    return render_template("setup.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    cfg = load_config()
    if not cfg.get("users"):
        return redirect(url_for("setup_auth"))
    error = None
    if request.method == "POST":
        ip = request.remote_addr
        if is_locked_out(ip):
            error = "Too many failed attempts. Try again in 15 minutes."
        else:
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            user = find_user(cfg, username)
            if user and check_password_hash(user["password_hash"], password):
                session.clear()
                session["authenticated"] = True
                session["username"] = username
                session.permanent = True
                record_login(cfg, username, ip)
                return redirect(url_for("index"))
            record_failed_attempt(ip)
            error = "Invalid username or password."
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


def new_captcha():
    a, b = secrets.randbelow(9) + 1, secrets.randbelow(9) + 1
    session["captcha_answer"] = a + b
    session["captcha_question"] = f"What is {a} + {b}?"


@app.route("/register", methods=["GET", "POST"])
def register():
    cfg = load_config()
    error = None
    success = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        captcha_answer = request.form.get("captcha_answer", "").strip()
        expected = session.get("captcha_answer")
        if not username or not email:
            error = "Please fill in both fields."
        elif expected is None or captcha_answer != str(expected):
            error = "That answer wasn't correct — please try again."
        elif find_user(cfg, username):
            error = "That username is already taken."
        elif any(r["username"] == username and r["status"] == "pending" for r in cfg.get("registrations", [])):
            error = "A request for that username is already pending."
        else:
            reg = {
                "id": uuid.uuid4().hex[:10],
                "username": username,
                "email": email,
                "requested_at": datetime.utcnow().isoformat() + "Z",
                "status": "pending",
            }
            regs = cfg.get("registrations", [])
            regs.append(reg)
            save_config({"registrations": regs})
            send_notification_email(
                cfg,
                f"New account request: {username}",
                f'"{username}" ({email}) requested an account on TheEntertainmentIndex.\n\n'
                f"Log in to approve or deny this request.",
            )
            send_push_to_admins(cfg, "New account request", f'"{username}" requested an account.')
            success = "Your request has been submitted. You'll get an email once it's approved."
    if not success:
        new_captcha()
    return render_template(
        "register.html", error=error, success=success, captcha_question=session.get("captcha_question")
    )


@app.route("/force-password-change", methods=["GET", "POST"])
def force_password_change():
    if not session.get("authenticated"):
        return redirect(url_for("login"))
    cfg = load_config()
    user = current_user(cfg)
    if not user or not user.get("must_change_password"):
        return redirect(url_for("index"))
    error = None
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm = request.form.get("confirm", "")
        if not check_password_hash(user["password_hash"], current):
            error = "Temporary password is incorrect."
        elif len(new_password) < 8:
            error = "New password must be at least 8 characters."
        elif new_password != confirm:
            error = "Passwords do not match."
        else:
            user["password_hash"] = generate_password_hash(new_password)
            user["must_change_password"] = False
            save_config({"users": cfg["users"]})
            return redirect(url_for("index", welcome=1))
    return render_template("force_password_change.html", error=error)


@app.route("/api/registrations")
@admin_required
def list_registrations():
    cfg = load_config()
    regs = [r for r in cfg.get("registrations", []) if r["status"] == "pending"]
    regs.sort(key=lambda r: r["requested_at"], reverse=True)
    return jsonify(regs)


@app.route("/api/registrations/<reg_id>/approve", methods=["POST"])
@admin_required
def approve_registration(reg_id):
    cfg = load_config()
    regs = cfg.get("registrations", [])
    target = next((r for r in regs if r["id"] == reg_id), None)
    if not target:
        return jsonify({"error": "Registration not found"}), 404
    if target["status"] != "pending":
        return jsonify({"error": "Registration already handled"}), 400
    if find_user(cfg, target["username"]):
        return jsonify({"error": "That username already has an account"}), 400

    temp_password = secrets.token_urlsafe(9)
    users = cfg.get("users", [])
    users.append({
        "username": target["username"],
        "password_hash": generate_password_hash(temp_password),
        "role": "requester",
        "must_change_password": True,
        "email": target["email"],
    })
    target["status"] = "approved"

    email_sent, email_error = send_email(
        cfg,
        target["email"],
        "Your TheEntertainmentIndex account is ready",
        f"Username: {target['username']}\nTemporary password: {temp_password}\n\n"
        f"Log in and you'll be asked to set your own password before continuing.",
    )
    save_config({"users": users, "registrations": regs})
    return jsonify({"ok": True, "email_sent": email_sent, "email_error": email_error, "temp_password": temp_password})


@app.route("/api/registrations/<reg_id>/deny", methods=["POST"])
@admin_required
def deny_registration(reg_id):
    cfg = load_config()
    regs = cfg.get("registrations", [])
    target = next((r for r in regs if r["id"] == reg_id), None)
    if not target:
        return jsonify({"error": "Registration not found"}), 404
    target["status"] = "denied"
    save_config({"registrations": regs})
    return jsonify({"ok": True})


@app.route("/api/change-password", methods=["POST"])
def change_password():
    cfg = load_config()
    body = request.get_json()
    current = body.get("current_password", "")
    new_password = body.get("new_password", "")
    user = find_user(cfg, session.get("username"))
    if not user or not check_password_hash(user["password_hash"], current):
        return jsonify({"error": "Current password is incorrect"}), 400
    if len(new_password) < 8:
        return jsonify({"error": "New password must be at least 8 characters"}), 400
    user["password_hash"] = generate_password_hash(new_password)
    save_config({"users": cfg["users"]})
    return jsonify({"ok": True})


@app.route("/api/me")
def me():
    cfg = load_config()
    user = current_user(cfg)
    resp = {"username": session.get("username"), "role": user.get("role") if user else None}
    if user and user.get("role") == "admin":
        resp["pending_requests"] = len([r for r in cfg.get("requests", []) if r["status"] == "pending"])
        resp["pending_registrations"] = len([r for r in cfg.get("registrations", []) if r["status"] == "pending"])
    elif user:
        resp["unseen_notifications"] = len([
            r for r in cfg.get("requests", [])
            if r["requested_by"] == user["username"] and r["status"] in ("approved", "denied")
            and not r.get("seen_by_requester", True)
        ])
    return jsonify(resp)


@app.route("/api/users", methods=["GET"])
@admin_required
def list_users():
    cfg = load_config()
    return jsonify([
        {"username": u["username"], "role": u.get("role", "requester"), "email": u.get("email", "")}
        for u in cfg.get("users", [])
    ])


@app.route("/api/users", methods=["POST"])
@admin_required
def add_user():
    cfg = load_config()
    body = request.get_json()
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    email = (body.get("email") or "").strip()
    role = body.get("role") if body.get("role") in ("admin", "requester") else "requester"
    if not username:
        return jsonify({"error": "Username is required"}), 400
    if not email:
        return jsonify({"error": "Email is required"}), 400
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 400
    if find_user(cfg, username):
        return jsonify({"error": "That username already exists"}), 400
    users = cfg.get("users", [])
    users.append({
        "username": username,
        "password_hash": generate_password_hash(password),
        "role": role,
        "must_change_password": True,
        "email": email,
    })
    save_config({"users": users})
    return jsonify({"ok": True})


@app.route("/api/users/<username>/role", methods=["POST"])
@admin_required
def change_user_role(username):
    cfg = load_config()
    body = request.get_json() or {}
    new_role = body.get("role")
    if new_role not in ("admin", "requester"):
        return jsonify({"error": "Invalid role"}), 400
    if username == session.get("username"):
        return jsonify({"error": "Cannot change your own role"}), 400
    user = find_user(cfg, username)
    if not user:
        return jsonify({"error": "User not found"}), 404
    if user.get("role") == "admin" and new_role != "admin":
        admin_count = sum(1 for u in cfg.get("users", []) if u.get("role") == "admin")
        if admin_count <= 1:
            return jsonify({"error": "Cannot demote the last remaining admin"}), 400
    user["role"] = new_role
    save_config({"users": cfg["users"]})
    return jsonify({"ok": True})


@app.route("/api/users/<username>/rename", methods=["POST"])
@admin_required
def rename_user(username):
    cfg = load_config()
    body = request.get_json() or {}
    new_username = (body.get("new_username") or "").strip()
    if not new_username:
        return jsonify({"error": "New username is required"}), 400
    user = find_user(cfg, username)
    if not user:
        return jsonify({"error": "User not found"}), 404
    if new_username == username:
        return jsonify({"ok": True})
    if find_user(cfg, new_username):
        return jsonify({"error": "That username already exists"}), 400
    user["username"] = new_username
    for r in cfg.get("requests", []):
        if r.get("requested_by") == username:
            r["requested_by"] = new_username
    save_config({"users": cfg["users"], "requests": cfg.get("requests", [])})
    if session.get("username") == username:
        session["username"] = new_username
    return jsonify({"ok": True})


@app.route("/api/users/<username>/email", methods=["POST"])
@admin_required
def update_user_email(username):
    cfg = load_config()
    body = request.get_json() or {}
    email = (body.get("email") or "").strip()
    user = find_user(cfg, username)
    if not user:
        return jsonify({"error": "User not found"}), 404
    user["email"] = email
    save_config({"users": cfg["users"]})
    return jsonify({"ok": True})


@app.route("/api/users/<username>/reset-password", methods=["POST"])
@admin_required
def reset_user_password(username):
    cfg = load_config()
    user = find_user(cfg, username)
    if not user:
        return jsonify({"error": "User not found"}), 404

    temp_password = secrets.token_urlsafe(9)
    user["password_hash"] = generate_password_hash(temp_password)
    user["must_change_password"] = True
    save_config({"users": cfg["users"]})

    email_sent, email_error = False, None
    if user.get("email"):
        email_sent, email_error = send_email(
            cfg,
            user["email"],
            "Your TheEntertainmentIndex password was reset",
            f"Username: {username}\nTemporary password: {temp_password}\n\n"
            f"Log in and you'll be asked to set your own password before continuing.",
        )
    return jsonify({"ok": True, "temp_password": temp_password, "email_sent": email_sent, "email_error": email_error})


@app.route("/api/login-log")
@admin_required
def login_log():
    cfg = load_config()
    log = cfg.get("login_log", [])
    return jsonify(list(reversed(log))[:200])


@app.route("/api/users/<username>", methods=["DELETE"])
@admin_required
def remove_user(username):
    cfg = load_config()
    users = cfg.get("users", [])
    if len(users) <= 1:
        return jsonify({"error": "Cannot remove the last remaining user"}), 400
    if username == session.get("username"):
        return jsonify({"error": "Cannot remove the account you're currently logged in as"}), 400
    remaining = [u for u in users if u["username"] != username]
    if len(remaining) == len(users):
        return jsonify({"error": "User not found"}), 404
    save_config({"users": remaining})
    return jsonify({"ok": True})


@app.route("/")
def index():
    cfg = load_config()
    return render_template(
        "index.html", accent_color=clean_accent_color(cfg.get("accent_color"))
    )


@app.route("/sw.js")
def service_worker():
    response = send_from_directory("static", "sw.js")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Content-Type"] = "application/javascript"
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.route("/api/config", methods=["GET"])
def get_config():
    cfg = load_config()
    configured = bool(cfg["tmdb_api_key"] and cfg["sonarr_api_key"] and cfg["radarr_api_key"])
    public_cfg = {k: v for k, v in cfg.items() if k not in MANAGED_FIELDS}
    if not is_admin(cfg):
        for f in ADMIN_ONLY_CONFIG_FIELDS:
            public_cfg.pop(f, None)
    return jsonify({**public_cfg, "configured": configured})


@app.route("/api/config", methods=["POST"])
@admin_required
def update_config():
    updates = request.get_json()
    allowed = set(DEFAULT_CONFIG.keys()) - MANAGED_FIELDS
    updates = {k: v for k, v in updates.items() if k in allowed}
    if "accent_color" in updates:
        updates["accent_color"] = clean_accent_color(updates["accent_color"])
    if "root_folders" in updates:
        for rf in updates["root_folders"]:
            if not rf.get("id"):
                rf["id"] = uuid.uuid4().hex[:8]
    cfg = save_config(updates)
    public_cfg = {k: v for k, v in cfg.items() if k not in MANAGED_FIELDS}
    return jsonify({"ok": True, **public_cfg})


@app.route("/api/search")
def search_person():
    cfg = load_config()
    query = request.args.get("q", "").strip()
    if not query:
        return jsonify([])
    r = requests.get(
        f"{TMDB_BASE}/search/person",
        params={"api_key": cfg["tmdb_api_key"], "query": query},
    )
    r.raise_for_status()
    results = []
    for p in r.json().get("results", []):
        results.append(
            {
                "id": p["id"],
                "name": p["name"],
                "profile_path": p.get("profile_path"),
                "known_for": [k.get("title") or k.get("name") for k in p.get("known_for", [])],
            }
        )
    return jsonify(results)


def build_media_item(c, media_type):
    title = c.get("title") or c.get("name")
    date = c.get("release_date") or c.get("first_air_date") or ""
    year = date[:4] if date else None
    return {
        "tmdb_id": c["id"],
        "title": title,
        "year": year,
        "media_type": media_type,
        "poster_path": c.get("poster_path"),
        "overview": c.get("overview"),
        "vote_average": c.get("vote_average"),
        "genre_ids": c.get("genre_ids", []),
    }


@app.route("/api/search/title")
def search_title():
    cfg = load_config()
    query = request.args.get("q", "").strip()
    if not query:
        return jsonify([])
    movie_r = requests.get(
        f"{TMDB_BASE}/search/movie", params={"api_key": cfg["tmdb_api_key"], "query": query}
    )
    movie_r.raise_for_status()
    tv_r = requests.get(
        f"{TMDB_BASE}/search/tv", params={"api_key": cfg["tmdb_api_key"], "query": query}
    )
    tv_r.raise_for_status()
    items = [build_media_item(m, "movie") for m in movie_r.json().get("results", [])]
    items += [build_media_item(t, "tv") for t in tv_r.json().get("results", [])]
    seen_ids = {i["tmdb_id"] for i in items if i["media_type"] == "movie"}

    # Also match movies whose *collection* name matches the query (e.g. searching
    # "Star Wars" should surface "The Empire Strikes Back", which doesn't have
    # "Star Wars" in its own title but belongs to the Star Wars Collection).
    coll_r = requests.get(
        f"{TMDB_BASE}/search/collection", params={"api_key": cfg["tmdb_api_key"], "query": query}
    )
    coll_r.raise_for_status()
    for collection in coll_r.json().get("results", [])[:3]:
        parts_r = requests.get(
            f"{TMDB_BASE}/collection/{collection['id']}", params={"api_key": cfg["tmdb_api_key"]}
        )
        if not parts_r.ok:
            continue
        for part in parts_r.json().get("parts", []):
            if part["id"] not in seen_ids:
                seen_ids.add(part["id"])
                items.append(build_media_item(part, "movie"))

    items.sort(key=lambda x: x.get("vote_average") or 0, reverse=True)
    return jsonify(items)


@app.route("/api/genres")
def genres():
    cfg = load_config()
    movie_r = requests.get(f"{TMDB_BASE}/genre/movie/list", params={"api_key": cfg["tmdb_api_key"]})
    movie_r.raise_for_status()
    tv_r = requests.get(f"{TMDB_BASE}/genre/tv/list", params={"api_key": cfg["tmdb_api_key"]})
    tv_r.raise_for_status()
    return jsonify({"movie": movie_r.json().get("genres", []), "tv": tv_r.json().get("genres", [])})


@app.route("/api/keywords")
def search_keywords():
    cfg = load_config()
    query = request.args.get("q", "").strip()
    if not query:
        return jsonify([])
    r = requests.get(
        f"{TMDB_BASE}/search/keyword", params={"api_key": cfg["tmdb_api_key"], "query": query}
    )
    r.raise_for_status()
    return jsonify([{"id": k["id"], "name": k["name"]} for k in r.json().get("results", [])[:20]])


@app.route("/api/companies")
def search_companies():
    cfg = load_config()
    query = request.args.get("q", "").strip()
    if not query:
        return jsonify([])
    r = requests.get(
        f"{TMDB_BASE}/search/company", params={"api_key": cfg["tmdb_api_key"], "query": query}
    )
    r.raise_for_status()
    return jsonify([{"id": c["id"], "name": c["name"]} for c in r.json().get("results", [])[:20]])


@app.route("/api/discover/<media_type>")
def discover(media_type):
    if media_type not in ("movie", "tv"):
        return jsonify({"error": "invalid media type"}), 400
    cfg = load_config()
    genre_id = request.args.get("genre_id", "")
    keyword_id = request.args.get("keyword_id", "")
    company_id = request.args.get("company_id", "")
    page = request.args.get("page", "1")
    params = {
        "api_key": cfg["tmdb_api_key"],
        "sort_by": "popularity.desc",
        "page": page,
    }
    if genre_id:
        params["with_genres"] = genre_id
    if keyword_id:
        params["with_keywords"] = keyword_id
    if company_id:
        params["with_companies"] = company_id
    r = requests.get(f"{TMDB_BASE}/discover/{media_type}", params=params)
    r.raise_for_status()
    data = r.json()
    items = [build_media_item(m, media_type) for m in data.get("results", [])]
    return jsonify({"items": items, "page": data.get("page", 1), "total_pages": data.get("total_pages", 1)})


@app.route("/api/media/<media_type>/<int:tmdb_id>/cast")
def media_cast(media_type, tmdb_id):
    if media_type not in ("movie", "tv"):
        return jsonify({"error": "invalid media type"}), 400
    cfg = load_config()
    r = requests.get(
        f"{TMDB_BASE}/{media_type}/{tmdb_id}/credits",
        params={"api_key": cfg["tmdb_api_key"]},
    )
    r.raise_for_status()
    cast = r.json().get("cast", [])[:15]
    return jsonify([
        {"id": c["id"], "name": c["name"], "character": c.get("character"), "profile_path": c.get("profile_path")}
        for c in cast
    ])


@app.route("/api/person/<int:person_id>")
def person_details(person_id):
    cfg = load_config()
    r = requests.get(
        f"{TMDB_BASE}/person/{person_id}",
        params={"api_key": cfg["tmdb_api_key"]},
    )
    r.raise_for_status()
    p = r.json()
    return jsonify(
        {
            "id": p["id"],
            "name": p.get("name"),
            "biography": p.get("biography"),
            "birthday": p.get("birthday"),
            "deathday": p.get("deathday"),
            "place_of_birth": p.get("place_of_birth"),
            "profile_path": p.get("profile_path"),
            "known_for_department": p.get("known_for_department"),
        }
    )


@app.route("/api/person/<int:person_id>/credits")
def person_credits(person_id):
    cfg = load_config()
    r = requests.get(
        f"{TMDB_BASE}/person/{person_id}/combined_credits",
        params={"api_key": cfg["tmdb_api_key"]},
    )
    r.raise_for_status()
    data = r.json()
    items = []
    for c in data.get("cast", []):
        media_type = c.get("media_type")
        if media_type not in ("movie", "tv"):
            continue
        title = c.get("title") or c.get("name")
        date = c.get("release_date") or c.get("first_air_date") or ""
        year = date[:4] if date else None
        items.append(
            {
                "tmdb_id": c["id"],
                "title": title,
                "year": year,
                "media_type": media_type,
                "poster_path": c.get("poster_path"),
                "character": c.get("character"),
                "overview": c.get("overview"),
                "vote_average": c.get("vote_average"),
                "genre_ids": c.get("genre_ids", []),
            }
        )
    items.sort(key=lambda x: x["year"] or "0000", reverse=True)
    return jsonify(items)


@app.route("/api/movie/<int:tmdb_id>/collection")
def movie_collection(tmdb_id):
    cfg = load_config()
    r = requests.get(
        f"{TMDB_BASE}/movie/{tmdb_id}",
        params={"api_key": cfg["tmdb_api_key"]},
    )
    r.raise_for_status()
    collection = r.json().get("belongs_to_collection")
    if not collection:
        return jsonify(None)

    r2 = requests.get(
        f"{TMDB_BASE}/collection/{collection['id']}",
        params={"api_key": cfg["tmdb_api_key"]},
    )
    r2.raise_for_status()
    cdata = r2.json()
    parts = []
    for p in cdata.get("parts", []):
        date = p.get("release_date") or ""
        parts.append(
            {
                "tmdb_id": p["id"],
                "title": p.get("title"),
                "year": date[:4] if date else None,
                "poster_path": p.get("poster_path"),
                "overview": p.get("overview"),
                "vote_average": p.get("vote_average"),
                "media_type": "movie",
            }
        )
    parts.sort(key=lambda x: x["year"] or "0000")
    return jsonify({"id": cdata["id"], "name": cdata.get("name"), "parts": parts})


@app.route("/api/profiles/<service>")
def quality_profiles(service):
    cfg = load_config()
    if service == "radarr":
        url, key = f"{cfg['radarr_url']}/api/v3/qualityprofile", cfg["radarr_api_key"]
    elif service == "sonarr":
        url, key = f"{cfg['sonarr_url']}/api/v3/qualityprofile", cfg["sonarr_api_key"]
    else:
        return jsonify({"error": "unknown service"}), 400
    r = requests.get(url, headers={"X-Api-Key": key})
    r.raise_for_status()
    return jsonify([{"id": p["id"], "name": p["name"]} for p in r.json()])


@app.route("/api/library/radarr")
def radarr_library():
    cfg = load_config()
    r = requests.get(
        f"{cfg['radarr_url']}/api/v3/movie",
        headers={"X-Api-Key": cfg["radarr_api_key"]},
    )
    r.raise_for_status()
    return jsonify([m["tmdbId"] for m in r.json() if m.get("tmdbId")])


@app.route("/api/library/sonarr")
def sonarr_library():
    cfg = load_config()
    r = requests.get(
        f"{cfg['sonarr_url']}/api/v3/series",
        headers={"X-Api-Key": cfg["sonarr_api_key"]},
    )
    r.raise_for_status()
    return jsonify([{"title": s.get("title", ""), "year": s.get("year")} for s in r.json()])


@app.route("/api/requests/status")
def requests_status():
    cfg = load_config()
    reqs = [r for r in cfg.get("requests", []) if r["status"] in ("pending", "approved")]
    return jsonify([
        {
            "tmdb_id": r.get("tmdb_id"),
            "title": r.get("title"),
            "year": r.get("year"),
            "media_type": r.get("media_type"),
            "status": r["status"],
        }
        for r in reqs
    ])


@app.route("/api/test/<service>")
@admin_required
def test_connection(service):
    cfg = load_config()
    try:
        if service == "radarr":
            r = requests.get(
                f"{cfg['radarr_url']}/api/v3/system/status",
                headers={"X-Api-Key": cfg["radarr_api_key"]},
                timeout=5,
            )
        elif service == "sonarr":
            r = requests.get(
                f"{cfg['sonarr_url']}/api/v3/system/status",
                headers={"X-Api-Key": cfg["sonarr_api_key"]},
                timeout=5,
            )
        elif service == "tmdb":
            r = requests.get(
                f"{TMDB_BASE}/authentication",
                params={"api_key": cfg["tmdb_api_key"]},
                timeout=5,
            )
        elif service == "email":
            ok, err = send_notification_email(
                cfg, "TheEntertainmentIndex test email", "This is a test notification from TheEntertainmentIndex."
            )
            return jsonify({"ok": ok, "error": err})
        else:
            return jsonify({"error": "unknown service"}), 400
        r.raise_for_status()
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 200


def perform_add_movie(cfg, tmdb_id, quality_profile_id, destination):
    root_folder = root_folder_path(cfg, destination)
    if not root_folder:
        return jsonify({"error": "invalid destination"}), 400

    lookup = requests.get(
        f"{cfg['radarr_url']}/api/v3/movie/lookup/tmdb",
        params={"tmdbId": tmdb_id},
        headers={"X-Api-Key": cfg["radarr_api_key"]},
    )
    lookup.raise_for_status()
    movie = lookup.json()
    movie["qualityProfileId"] = quality_profile_id
    movie["rootFolderPath"] = root_folder
    movie["monitored"] = True
    movie["addOptions"] = {"searchForMovie": True}

    add = requests.post(
        f"{cfg['radarr_url']}/api/v3/movie",
        json=movie,
        headers={"X-Api-Key": cfg["radarr_api_key"]},
    )
    if add.status_code >= 400:
        return jsonify({"error": add.text}), add.status_code
    return jsonify({"ok": True, "movie": add.json()}), 200


def perform_add_series(cfg, title, year, quality_profile_id, destination):
    root_folder = root_folder_path(cfg, destination)
    if not root_folder:
        return jsonify({"error": "invalid destination"}), 400

    lookup = requests.get(
        f"{cfg['sonarr_url']}/api/v3/series/lookup",
        params={"term": title},
        headers={"X-Api-Key": cfg["sonarr_api_key"]},
    )
    lookup.raise_for_status()
    candidates = lookup.json()
    if not candidates:
        return jsonify({"error": "no match found in Sonarr lookup"}), 404

    series = candidates[0]
    if year:
        for c in candidates:
            if str(c.get("year")) == str(year):
                series = c
                break

    series["qualityProfileId"] = quality_profile_id
    series["rootFolderPath"] = root_folder
    series["monitored"] = True
    series["seasonFolder"] = True
    series["addOptions"] = {"monitor": "all", "searchForMissingEpisodes": True}

    add = requests.post(
        f"{cfg['sonarr_url']}/api/v3/series",
        json=series,
        headers={"X-Api-Key": cfg["sonarr_api_key"]},
    )
    if add.status_code >= 400:
        return jsonify({"error": add.text}), add.status_code
    return jsonify({"ok": True, "series": add.json()}), 200


def queue_request(cfg, body):
    req = {
        "id": uuid.uuid4().hex[:10],
        "media_type": body["media_type"],
        "tmdb_id": body.get("tmdb_id"),
        "title": body.get("title"),
        "year": body.get("year"),
        "poster_path": body.get("poster_path"),
        "genre_ids": body.get("genre_ids", []),
        "quality_profile_id": body["quality_profile_id"],
        "destination": body["destination"],
        "requested_by": session.get("username"),
        "requested_at": datetime.utcnow().isoformat() + "Z",
        "status": "pending",
        "seen_by_requester": True,
    }
    requests_list = cfg.get("requests", [])
    requests_list.append(req)
    save_config({"requests": requests_list})

    year_str = f" ({req['year']})" if req.get("year") else ""
    send_notification_email(
        cfg,
        f"New request: {req['title']}{year_str}",
        f"{req['requested_by']} requested \"{req['title']}\"{year_str} ({req['media_type'].upper()}).\n\n"
        f"Log in to TheEntertainmentIndex to approve or deny this request.",
    )
    send_push_to_admins(
        cfg,
        "New title request",
        f"{req['requested_by']} requested \"{req['title']}\"{year_str}",
    )
    return req


@app.route("/api/add/movie", methods=["POST"])
def add_movie():
    cfg = load_config()
    body = request.get_json()
    if not is_admin(cfg):
        allowed = cfg.get("allowed_radarr_profile_ids") or []
        if allowed and body.get("quality_profile_id") not in allowed:
            return jsonify({"error": "invalid quality profile"}), 400
        queue_request(cfg, {**body, "media_type": "movie"})
        return jsonify({"ok": True, "pending": True})
    if not body.get("destination"):
        return jsonify({"error": "invalid destination"}), 400
    return perform_add_movie(cfg, body["tmdb_id"], body["quality_profile_id"], body["destination"])


@app.route("/api/add/series", methods=["POST"])
def add_series():
    cfg = load_config()
    body = request.get_json()
    if not is_admin(cfg):
        allowed = cfg.get("allowed_sonarr_profile_ids") or []
        if allowed and body.get("quality_profile_id") not in allowed:
            return jsonify({"error": "invalid quality profile"}), 400
        queue_request(cfg, {**body, "media_type": "tv"})
        return jsonify({"ok": True, "pending": True})
    if not body.get("destination"):
        return jsonify({"error": "invalid destination"}), 400
    return perform_add_series(cfg, body["title"], body.get("year"), body["quality_profile_id"], body["destination"])


@app.route("/api/requests")
@admin_required
def list_requests():
    cfg = load_config()
    reqs = sorted(cfg.get("requests", []), key=lambda r: r["requested_at"], reverse=True)
    return jsonify(reqs)


@app.route("/api/requests/<request_id>/approve", methods=["POST"])
@admin_required
def approve_request(request_id):
    cfg = load_config()
    reqs = cfg.get("requests", [])
    target = next((r for r in reqs if r["id"] == request_id), None)
    if not target:
        return jsonify({"error": "Request not found"}), 404
    if target["status"] != "pending":
        return jsonify({"error": "Request already handled"}), 400

    body = request.get_json() or {}
    destination = body.get("destination")
    if not destination:
        return jsonify({"error": "Choose a destination folder before approving"}), 400

    if target["media_type"] == "movie":
        result = perform_add_movie(cfg, target["tmdb_id"], target["quality_profile_id"], destination)
    else:
        result = perform_add_series(cfg, target["title"], target.get("year"), target["quality_profile_id"], destination)

    resp, status = result
    if status >= 400:
        return resp, status
    target["status"] = "approved"
    target["destination"] = destination
    target["seen_by_requester"] = False
    save_config({"requests": reqs})

    requester = find_user(cfg, target["requested_by"])
    if requester and requester.get("email"):
        year_str = f" ({target['year']})" if target.get("year") else ""
        send_email(
            cfg,
            requester["email"],
            f"Your request for {target['title']}{year_str} was approved",
            f"Your request for \"{target['title']}\"{year_str} was approved and has been "
            f"queued to be actioned.\n\n"
            f"You'll get another email once it's downloaded and ready to watch.",
        )
    return jsonify({"ok": True})


@app.route("/api/requests/<request_id>/deny", methods=["POST"])
@admin_required
def deny_request(request_id):
    cfg = load_config()
    reqs = cfg.get("requests", [])
    target = next((r for r in reqs if r["id"] == request_id), None)
    if not target:
        return jsonify({"error": "Request not found"}), 404
    target["status"] = "denied"
    target["seen_by_requester"] = False
    save_config({"requests": reqs})

    requester = find_user(cfg, target["requested_by"])
    if requester and requester.get("email"):
        year_str = f" ({target['year']})" if target.get("year") else ""
        send_email(
            cfg,
            requester["email"],
            f"Your request for {target['title']}{year_str} was denied",
            f"Your request for \"{target['title']}\"{year_str} was denied.\n\n"
            f"Please contact the admin to find out why.",
        )
    return jsonify({"ok": True})


MAX_REPORT_SCREENSHOTS = 3
MAX_REPORT_SCREENSHOT_BYTES = 5 * 1024 * 1024
ALLOWED_SCREENSHOT_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}


@app.route("/api/push/vapid-public-key")
def push_vapid_public_key():
    cfg = load_config()
    _, public_key = ensure_vapid_keys(cfg)
    return jsonify({"key": public_key})


@app.route("/api/push/subscribe", methods=["POST"])
def push_subscribe():
    cfg = load_config()
    username = session.get("username")
    sub = request.get_json()
    if not sub or not sub.get("endpoint"):
        return jsonify({"error": "Invalid subscription"}), 400
    all_subs = cfg.get("push_subscriptions", {})
    user_subs = all_subs.setdefault(username, [])
    if not any(s.get("endpoint") == sub.get("endpoint") for s in user_subs):
        user_subs.append(sub)
    save_config({"push_subscriptions": all_subs})
    return jsonify({"ok": True})


@app.route("/api/push/unsubscribe", methods=["POST"])
def push_unsubscribe():
    cfg = load_config()
    username = session.get("username")
    sub = request.get_json() or {}
    all_subs = cfg.get("push_subscriptions", {})
    user_subs = all_subs.get(username, [])
    all_subs[username] = [s for s in user_subs if s.get("endpoint") != sub.get("endpoint")]
    save_config({"push_subscriptions": all_subs})
    return jsonify({"ok": True})


@app.route("/api/report-error", methods=["POST"])
def report_error():
    cfg = load_config()
    message = (request.form.get("message") or "").strip()
    if not message:
        return jsonify({"error": "Please describe what happened"}), 400
    if len(message) > 2000:
        message = message[:2000]

    username = session.get("username", "unknown")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    page_url = (request.form.get("url") or "").strip()[:500]
    context = (request.form.get("context") or "").strip()[:300]

    attachments = []
    files = request.files.getlist("screenshots")[:MAX_REPORT_SCREENSHOTS]
    for f in files:
        if not f or not f.filename:
            continue
        if f.mimetype not in ALLOWED_SCREENSHOT_TYPES:
            return jsonify({"error": f"Unsupported file type: {f.mimetype}"}), 400
        data = f.read(MAX_REPORT_SCREENSHOT_BYTES + 1)
        if len(data) > MAX_REPORT_SCREENSHOT_BYTES:
            return jsonify({"error": "Each screenshot must be under 5 MB"}), 400
        attachments.append((f.filename, data, f.mimetype))

    sent, err = send_notification_email(
        cfg,
        f"Error report from {username}",
        f"User: {username}\n"
        f"Date/time: {now}\n"
        f"Page: {page_url or 'not provided'}\n"
        f"Context: {context or 'not provided'}\n\n"
        f"Description:\n{message}",
        attachments=attachments or None,
    )
    if not sent:
        return jsonify({"error": err or "Could not send report"}), 500
    return jsonify({"ok": True})


@app.route("/api/my-notifications")
def my_notifications():
    cfg = load_config()
    username = session.get("username")
    mine = [
        r for r in cfg.get("requests", [])
        if r["requested_by"] == username and r["status"] in ("approved", "denied") and not r.get("seen_by_requester", True)
    ]
    mine.sort(key=lambda r: r["requested_at"], reverse=True)
    return jsonify(mine)


@app.route("/api/my-notifications/ack", methods=["POST"])
def ack_notifications():
    cfg = load_config()
    username = session.get("username")
    reqs = cfg.get("requests", [])
    for r in reqs:
        if r["requested_by"] == username and r["status"] in ("approved", "denied"):
            r["seen_by_requester"] = True
    save_config({"requests": reqs})
    return jsonify({"ok": True})


VIDEO_EXTENSIONS = {".mkv", ".mp4", ".avi", ".m4v", ".ts", ".wmv", ".mov", ".flv"}


def normalize_title(s):
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def find_media_folder(root_path, title):
    if not root_path or not os.path.isdir(root_path):
        return None
    target = normalize_title(title)
    if not target:
        return None
    try:
        entries = os.listdir(root_path)
    except OSError:
        return None
    for entry in entries:
        full = os.path.join(root_path, entry)
        if not os.path.isdir(full):
            continue
        if target in normalize_title(entry):
            for _dirpath, _dirnames, filenames in os.walk(full):
                for f in filenames:
                    if os.path.splitext(f)[1].lower() in VIDEO_EXTENSIONS:
                        return full
    return None


def check_pending_downloads():
    start = time.time()
    cfg = load_config()
    reqs = cfg.get("requests", [])
    pending = [r for r in reqs if r.get("status") == "approved" and not r.get("notified_ready")]
    print(f"[check_pending_downloads] starting, {len(pending)} pending request(s) to check", flush=True)
    changed = False
    for r in pending:
        req_start = time.time()
        root_path = root_folder_path(cfg, r.get("destination"))
        found = find_media_folder(root_path, r.get("title", ""))
        scan_elapsed = time.time() - req_start
        print(f"[check_pending_downloads] scanned '{r.get('title')}' in {scan_elapsed:.2f}s (root={root_path}, found={bool(found)})", flush=True)
        if found:
            requester = find_user(cfg, r["requested_by"])
            if requester and requester.get("email"):
                year_str = f" ({r['year']})" if r.get("year") else ""
                email_start = time.time()
                sent, err = send_email(
                    cfg,
                    requester["email"],
                    f"{r['title']}{year_str} is ready to watch!",
                    f'Good news — "{r["title"]}"{year_str} has finished downloading and is ready to watch.',
                )
                email_elapsed = time.time() - email_start
                print(f"[check_pending_downloads] email for '{r.get('title')}' took {email_elapsed:.2f}s (sent={sent}, err={err})", flush=True)
            r["notified_ready"] = True
            changed = True
    if changed:
        save_config({"requests": reqs})
    total_elapsed = time.time() - start
    print(f"[check_pending_downloads] done in {total_elapsed:.2f}s total", flush=True)


@app.route("/api/check-downloads-now", methods=["POST"])
@admin_required
def check_downloads_now():
    check_pending_downloads()
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# TikTok mini-drama series finder
# ---------------------------------------------------------------------------

MAX_TRACKED_EPISODES = 500


def _clean_text(value, limit=400):
    return str(value or "")[:limit]


def _clean_link(value):
    value = str(value or "").strip()[:500]
    return value if value.startswith("http://") or value.startswith("https://") else ""


def _episode_record(ep):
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
        "url": _clean_link(ep.get("url")),
        "caption": _clean_text(ep.get("caption")),
        "thumbnail": _clean_link(ep.get("thumbnail")),
        "origin": _clean_text(ep.get("origin"), 20),
        "assumed": bool(ep.get("assumed")),
        "watched": bool(ep.get("watched")),
    }


def _merge_episodes(existing, incoming):
    """Fold freshly-found episodes into a tracked series without losing the
    watched flags or any link the user pasted in by hand."""
    by_number = {e["number"]: e for e in existing}
    for ep in incoming:
        record = _episode_record(ep)
        if not record:
            continue
        current = by_number.get(record["number"])
        if not current:
            by_number[record["number"]] = record
            continue
        record["watched"] = current.get("watched", False)
        # Never let a re-scan blank out a link we already have.
        if not record["url"]:
            record["url"] = current.get("url", "")
        if not record["thumbnail"]:
            record["thumbnail"] = current.get("thumbnail", "")
        by_number[record["number"]] = record
    merged = [by_number[n] for n in sorted(by_number)]
    return merged[:MAX_TRACKED_EPISODES]


def _series_payload(series):
    episodes = series.get("episodes", [])
    watched = [e for e in episodes if e.get("watched")]
    total = series.get("total") or (max((e["number"] for e in episodes), default=0))
    next_up = None
    for number in range(1, (total or 0) + 1):
        match = next((e for e in episodes if e["number"] == number), None)
        if not match or not match.get("watched"):
            next_up = {"number": number, "url": (match or {}).get("url", "")}
            break
    return {
        **series,
        "total": total or None,
        "watched_count": len(watched),
        "found_count": len(episodes),
        "next_up": next_up,
        "missing": [
            n for n in range(1, (total or 0) + 1)
            if not any(e["number"] == n and e.get("url") for e in episodes)
        ][:200],
    }


def _find_series_record(cfg, series_id):
    username = session.get("username")
    for series in cfg.get("drama_library", []):
        if series.get("id") == series_id and series.get("owner") == username:
            return series
    return None


@app.route("/drama")
def drama_page():
    cfg = load_config()
    return render_template(
        "drama.html", accent_color=clean_accent_color(cfg.get("accent_color"))
    )


@app.route("/api/drama/resolve", methods=["POST"])
def drama_resolve():
    cfg = load_config()
    url = (request.get_json(silent=True) or {}).get("url", "")
    result = dramafinder.find_series(url, cookie=cfg.get("tiktok_cookie") or "")
    if result.get("error"):
        return jsonify(result), 400
    # Flag anything already tracked so the UI can offer "open" instead of "save".
    key = result["series"].get("key")
    existing = next(
        (
            s for s in cfg.get("drama_library", [])
            if s.get("owner") == session.get("username") and s.get("key") == key
        ),
        None,
    )
    result["tracked_id"] = existing["id"] if existing else None
    return jsonify(result)


@app.route("/api/drama/library", methods=["GET"])
def drama_library():
    cfg = load_config()
    mine = [
        _series_payload(s) for s in cfg.get("drama_library", [])
        if s.get("owner") == session.get("username")
    ]
    mine.sort(key=lambda s: s.get("updated_at", ""), reverse=True)
    return jsonify(mine)


@app.route("/api/drama/library", methods=["POST"])
def drama_library_save():
    cfg = load_config()
    payload = request.get_json(silent=True) or {}
    series_in = payload.get("series")
    source_in = payload.get("source")
    series_in = series_in if isinstance(series_in, dict) else {}
    source_in = source_in if isinstance(source_in, dict) else {}
    title = _clean_text(series_in.get("title"), 200).strip()
    if not title:
        return jsonify({"error": "No series title to save."}), 400

    key = dramafinder.series_key(title)
    library = cfg.get("drama_library", [])
    username = session.get("username")
    series = next(
        (s for s in library if s.get("owner") == username and s.get("key") == key), None
    )
    now = datetime.utcnow().isoformat() + "Z"
    if not series:
        series = {
            "id": uuid.uuid4().hex[:12],
            "owner": username,
            "key": key,
            "created_at": now,
            "episodes": [],
        }
        library.append(series)

    total = series_in.get("total")
    series.update({
        "title": title,
        "author": _clean_text(source_in.get("author"), 80),
        "author_name": _clean_text(source_in.get("author_name"), 120),
        "author_url": _clean_link(source_in.get("author_url")),
        "source_url": _clean_link(source_in.get("url")) or series.get("source_url", ""),
        "thumbnail": _clean_link(source_in.get("thumbnail")) or series.get("thumbnail", ""),
        "playlist_url": _clean_link(series_in.get("playlist_url")),
        "total": total if isinstance(total, int) and not isinstance(total, bool)
                 and 0 < total <= 2000 else series.get("total"),
        "updated_at": now,
    })
    incoming = payload.get("episodes")
    series["episodes"] = _merge_episodes(
        series.get("episodes", []), incoming if isinstance(incoming, list) else []
    )
    save_config({"drama_library": library})
    return jsonify(_series_payload(series))


@app.route("/api/drama/library/<series_id>", methods=["DELETE"])
def drama_library_delete(series_id):
    cfg = load_config()
    series = _find_series_record(cfg, series_id)
    if not series:
        return jsonify({"error": "not found"}), 404
    library = [s for s in cfg.get("drama_library", []) if s is not series]
    save_config({"drama_library": library})
    return jsonify({"ok": True})


@app.route("/api/drama/library/<series_id>/episode", methods=["POST"])
def drama_library_episode(series_id):
    cfg = load_config()
    series = _find_series_record(cfg, series_id)
    if not series:
        return jsonify({"error": "not found"}), 404
    body = request.get_json(silent=True) or {}
    try:
        number = int(body.get("number"))
    except (TypeError, ValueError):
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
        entry["url"] = _clean_link(body["url"])
        if entry["url"] and not entry.get("origin"):
            entry["origin"] = "manual"
    series["episodes"] = episodes[:MAX_TRACKED_EPISODES]
    series["updated_at"] = datetime.utcnow().isoformat() + "Z"
    save_config({"drama_library": cfg.get("drama_library", [])})
    return jsonify(_series_payload(series))


@app.route("/api/drama/library/<series_id>/total", methods=["POST"])
def drama_library_total(series_id):
    cfg = load_config()
    series = _find_series_record(cfg, series_id)
    if not series:
        return jsonify({"error": "not found"}), 404
    try:
        total = int((request.get_json(silent=True) or {}).get("total"))
    except (TypeError, ValueError):
        return jsonify({"error": "bad total"}), 400
    if not 0 < total <= 2000:
        return jsonify({"error": "bad total"}), 400
    series["total"] = total
    series["updated_at"] = datetime.utcnow().isoformat() + "Z"
    save_config({"drama_library": cfg.get("drama_library", [])})
    return jsonify(_series_payload(series))


@app.route("/api/drama/library/<series_id>/refresh", methods=["POST"])
def drama_library_refresh(series_id):
    cfg = load_config()
    series = _find_series_record(cfg, series_id)
    if not series:
        return jsonify({"error": "not found"}), 404
    source = series.get("source_url") or next(
        (e["url"] for e in series.get("episodes", []) if e.get("url")), ""
    )
    if not source:
        return jsonify({"error": "No TikTok link stored for this series to re-scan."}), 400
    result = dramafinder.find_series(source, cookie=cfg.get("tiktok_cookie") or "")
    if result.get("error"):
        return jsonify(result), 400
    before = len(series.get("episodes", []))
    series["episodes"] = _merge_episodes(series.get("episodes", []), result.get("episodes", []))
    new_total = result.get("series", {}).get("total")
    if (isinstance(new_total, int) and not isinstance(new_total, bool)
            and (series.get("total") or 0) < new_total <= 2000):
        series["total"] = new_total
    series["updated_at"] = datetime.utcnow().isoformat() + "Z"
    save_config({"drama_library": cfg.get("drama_library", [])})
    payload = _series_payload(series)
    payload["added"] = len(series["episodes"]) - before
    payload["warnings"] = result.get("warnings", [])
    return jsonify(payload)


_scheduler = BackgroundScheduler()
_scheduler.add_job(check_pending_downloads, "interval", minutes=5, id="check_pending_downloads")
_scheduler.start()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
