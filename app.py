import argparse
import base64
import csv
import hmac
import io
import os
import re
import secrets
import sqlite3
import tempfile
import time
import unicodedata
from collections import OrderedDict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

import qrcode
from flask import Flask, abort, jsonify, render_template, request, session
from waitress import serve


ROOT = Path(__file__).resolve().parent
TOKEN = re.compile(r"TB1\.[A-Za-z0-9_-]{32}|TB2\.[A-Z2-7]{26}")
DEMO_KEY = "talabat-demo"


def compact_token(raw):
    return "TB2." + base64.b32encode(raw).decode("ascii").rstrip("=")


def normalize_id(value):
    value = unicodedata.normalize("NFKC", value).strip().casefold()
    return "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in value)


def normalize_name(value):
    value = unicodedata.normalize("NFKC", value).casefold().translate(str.maketrans("أإآٱ", "اااا"))
    value = "".join(char for char in value if not unicodedata.combining(char) and char != "ـ")
    return " ".join(value.split())


def load_roster(path):
    roster = {}
    roles = {}
    with open(path, encoding="utf-8-sig", newline="") as source:
        rows = csv.DictReader(source)
        if not {"id", "name", "role"}.issubset(rows.fieldnames or []):
            raise ValueError("The roster needs id, name, and role columns")
        for row in rows:
            employee_id = normalize_id(row["id"] or "")
            name = (row["name"] or "").strip()
            role = (row["role"] or "").strip()
            if not employee_id or not normalize_name(name) or not role or employee_id in roster:
                raise ValueError(f"Invalid or duplicate roster entry on row {rows.line_num}")
            if len(employee_id) > 64 or len(name) > 120 or len(role) > 80:
                raise ValueError(f"Roster entry exceeds field lengths on row {rows.line_num}")
            if role not in roles:
                roles[role] = len(roles) % 3
            roster[employee_id] = (name, role, roles[role])
    if not roster:
        raise ValueError("The roster is empty")
    return roster


def create_app(roster_path, database_path, usher_key, *, demo=False, secure_cookie=True, hosted=False, flask_app=None):
    if not usher_key or (not demo and len(usher_key) < 16):
        raise ValueError("Set USHER_ACCESS_KEY to a shared random key of at least 16 characters")

    roster = load_roster(roster_path)
    database_path = Path(database_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)

    def connect():
        return closing(sqlite3.connect(database_path, timeout=10))

    with connect() as db, db:
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS tickets (
            employee_id TEXT PRIMARY KEY, token TEXT NOT NULL UNIQUE, checked_in_at TEXT
        )""")
        if hosted:
            # A demo QR has the same token in every function instance. Check-ins are temporary.
            hosted_tokens = [
                (employee_id, compact_token(
                    hmac.digest(usher_key.encode(), f"vercel-demo:{employee_id}".encode(), "sha256")[:16]
                ))
                for employee_id in roster
            ]
            db.executemany("INSERT OR IGNORE INTO tickets (employee_id, token) VALUES (?, ?)", hosted_tokens)

    app = flask_app if flask_app is not None else Flask(__name__, static_folder="public/static", static_url_path="/static")
    app.config.update(
        SECRET_KEY=hmac.digest(usher_key.encode(), b"talabat-usher-session", "sha256"),
        SESSION_COOKIE_NAME="talabat_usher",
        SESSION_COOKIE_SECURE=secure_cookie,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_REFRESH_EACH_REQUEST=False,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        MAX_CONTENT_LENGTH=4096,
    )
    failures = OrderedDict()
    rate_lock = Lock()

    def allow_attempt(scope, limit, failed=False):
        key = (scope, request.remote_addr)
        now = time.monotonic()
        with rate_lock:
            while failures and next(iter(failures.values()))[0] + 60 <= now:
                failures.popitem(last=False)
            start, count = failures.get(key, (now, 0))
            if count >= limit:
                return False
            if failed:
                failures[key] = (start, count + 1)
                if len(failures) > 4096:
                    failures.popitem(last=False)
        return True

    @app.after_request
    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=()"
        if request.path == "/static/scanner/worker.js":
            policy = "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'"
        else:
            policy = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        response.headers["Content-Security-Policy"] = policy
        if request.path.startswith("/api/") or request.path == "/scan":
            response.headers["Cache-Control"] = "no-store"
        return response

    def payload():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            abort(400)
        return data

    @app.get("/")
    def registration_page():
        return render_template("registration.html", demo=demo)

    @app.get("/scan")
    def scanner_page():
        return render_template("scanner.html", authorized=session.get("usher", False), demo=demo, hosted=hosted)

    @app.post("/api/registration/check-id")
    def check_registration_id():
        employee_id = payload().get("id")
        if not isinstance(employee_id, str) or not employee_id.strip() or len(employee_id) > 64:
            return jsonify(error="invalid"), 400
        if not allow_attempt("registration-id", 20):
            return jsonify(error="rate"), 429
        if normalize_id(employee_id) not in roster:
            allow_attempt("registration-id", 20, failed=True)
            return jsonify(error="unknown"), 422
        return jsonify(ok=True)

    @app.post("/api/ticket")
    def issue_ticket():
        data = payload()
        employee_id = data.get("id")
        name = data.get("name")
        if not isinstance(employee_id, str) or not isinstance(name, str) or len(employee_id) > 64 or len(name) > 120:
            return jsonify(error="invalid"), 400
        if not allow_attempt("ticket", 20):
            return jsonify(error="rate"), 429
        employee_id = normalize_id(employee_id)
        name = normalize_name(name)
        person = roster.get(employee_id)
        expected = normalize_name(person[0]) if person else ""
        if not person or not hmac.compare_digest(expected.encode(), name.encode()):
            allow_attempt("ticket", 20, failed=True)
            return jsonify(error="mismatch"), 422

        with connect() as db, db:
            if not hosted:
                db.execute("INSERT INTO tickets (employee_id, token) VALUES (?, ?) ON CONFLICT(employee_id) DO NOTHING",
                           (employee_id, compact_token(secrets.token_bytes(16))))
            token = db.execute("SELECT token FROM tickets WHERE employee_id = ?", (employee_id,)).fetchone()[0]

        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=15, border=4)
        qr.add_data(token)
        qr.make(fit=True)
        with io.BytesIO() as image:
            qr.make_image(fill_color="#411517", back_color="white").save(image)
            png = base64.b64encode(image.getvalue()).decode("ascii")
        return jsonify(id=employee_id, name=person[0], qr=f"data:image/png;base64,{png}")

    @app.post("/api/usher/login")
    def login():
        key = payload().get("key")
        if not allow_attempt("login", 12):
            return jsonify(error="rate"), 429
        if not isinstance(key, str) or not hmac.compare_digest(usher_key.encode(), key.encode()):
            allow_attempt("login", 12, failed=True)
            return jsonify(error="key"), 401
        session.clear()
        session.permanent = True
        session["usher"] = True
        return jsonify(ok=True)

    @app.post("/api/usher/logout")
    def logout():
        payload()
        session.clear()
        return jsonify(ok=True)

    @app.post("/api/check-in")
    def check_in():
        if not session.get("usher"):
            return jsonify(error="auth"), 401
        token = payload().get("token")
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            return jsonify(status="invalid"), 404

        with connect() as db, db:
            row = db.execute("SELECT employee_id FROM tickets WHERE token = ?", (token,)).fetchone()
            person = roster.get(row[0]) if row else None
            if not person:
                return jsonify(status="invalid"), 404
            now = datetime.now(timezone.utc).isoformat(timespec="seconds")
            updated = db.execute("UPDATE tickets SET checked_in_at = ? WHERE token = ? AND checked_in_at IS NULL",
                                 (now, token)).rowcount

        if not updated:
            return jsonify(status="used", id=row[0], name=person[0]), 409
        return jsonify(status="accepted", id=row[0], name=person[0], role=person[1], color=person[2])

    return app


def create_hosted_app(flask_app=None):
    key = os.environ.get("USHER_ACCESS_KEY", "")
    if os.environ.get("TALABAT_VERCEL_DEMO") != "1" or not 6 <= len(key) <= 180:
        unavailable = flask_app if flask_app is not None else Flask(__name__, static_folder=None)

        @unavailable.get("/")
        @unavailable.get("/scan")
        def setup_required():
            return "Enable TALABAT_VERCEL_DEMO and configure USHER_ACCESS_KEY. See README.md.", 503

        return unavailable

    database_id = hmac.digest(key.encode(), b"talabat-hosted-demo-db", "sha256")[:12].hex()
    database = Path(tempfile.gettempdir()) / f"talabat-demo-{database_id}.sqlite3"
    return create_app(ROOT / "demo-roster.csv", database, key, demo=True, hosted=True, flask_app=flask_app)


# Vercel's Flask detector looks for a module-level Flask assignment.
app = Flask(__name__, static_folder="public/static", static_url_path="/static")

if __name__ != "__main__":
    create_hosted_app(app)
else:
    parser = argparse.ArgumentParser(description="Talabat event check-in")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true")
    mode.add_argument("--roster", type=Path)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    parser.add_argument("--trusted-proxy", help="IP address of the reverse proxy that sets X-Forwarded-For")
    args = parser.parse_args()
    database = args.db or ROOT / "instance" / ("demo.sqlite3" if args.demo else "event.sqlite3")
    try:
        create_app(
            ROOT / "demo-roster.csv" if args.demo else args.roster,
            database,
            DEMO_KEY if args.demo else os.environ.get("USHER_ACCESS_KEY"),
            demo=args.demo,
            secure_cookie=not args.demo,
            flask_app=app,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Talabat check-in http://{args.host}:{args.port}", flush=True)
    proxy = {"trusted_proxy": args.trusted_proxy, "trusted_proxy_headers": {"x-forwarded-for"}} if args.trusted_proxy else {}
    serve(app, host=args.host, port=args.port, **proxy)
