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
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

import qrcode
from flask import Flask, abort, jsonify, render_template, request, session
from waitress import serve
from admin_dashboard import register_admin
from selfie_storage import MAX_SELFIE_BYTES, StorageUnavailable, clean_selfie, selfie_writer


ROOT = Path(__file__).resolve().parent
TOKEN = re.compile(r"TB1\.[A-Za-z0-9_-]{32}|TB2\.[A-Z2-7]{26}")
DEMO_KEY = "talabat-demo"
ROLE_COLORS = {"مندوب توصيل": 0, "موظف": 1, "RIDER PLUS": 2, "VIP": 3}
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def compact_token(raw):
    return "TB2." + base64.b32encode(raw).decode("ascii").rstrip("=")


def normalize_id(value):
    value = unicodedata.normalize("NFKC", value).strip().casefold()
    return "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in value)


def normalize_name(value):
    value = unicodedata.normalize("NFKC", value).casefold().translate(str.maketrans("أإآٱ", "اااا"))
    value = "".join(char for char in value if not unicodedata.combining(char) and char != "ـ")
    return " ".join(value.split())


def registration_key(value, kind):
    if not isinstance(value, str) or kind not in ("rider", "employee"):
        return None
    if kind == "employee":
        email = value.strip().casefold()
        return email if len(email) <= 254 and EMAIL.fullmatch(email) else None
    return normalize_id(value) if 0 < len(value) <= 64 else None


def qr_png(token):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=15, border=4)
    qr.add_data(token)
    with io.BytesIO() as image:
        qr.make_image(fill_color="#411517", back_color="white").save(image)
        return image.getvalue()


def load_roster(path):
    roster = {}
    roles = {}
    with open(path, encoding="utf-8-sig", newline="") as source:
        rows = csv.DictReader(source)
        if not {"id", "name", "role"}.issubset(rows.fieldnames or []):
            raise ValueError("The roster needs id, name, and role columns")
        for row in rows:
            name = (row["name"] or "").strip()
            role = (row["role"] or "").strip()
            kind = (row.get("kind") or ("employee" if role == "موظف" and "@" in row["id"] else "rider")).strip()
            employee_id = normalize_id(row["id"] or "") if kind == "vip" else registration_key(row["id"], kind)
            if not employee_id or not normalize_name(name) or not role or employee_id in roster:
                raise ValueError(f"Invalid or duplicate roster entry on row {rows.line_num}")
            if len(employee_id) > 254 or len(name) > 120 or len(role) > 80:
                raise ValueError(f"Roster entry exceeds field lengths on row {rows.line_num}")
            if role not in roles:
                roles[role] = len(roles) % 3
            roster[employee_id] = (name, role, ROLE_COLORS.get(role, roles[role]), kind)
    if not roster:
        raise ValueError("The roster is empty")
    return roster


def create_app(roster_path, database_path, usher_key, *, demo=False, secure_cookie=True, hosted=False,
               flask_app=None, database_url=None):
    if not usher_key or (not demo and len(usher_key) < 16):
        raise ValueError("Set USHER_ACCESS_KEY to a shared random key of at least 16 characters")

    database_path = Path(database_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    param = "%s" if database_url else "?"
    pool = None
    if database_url:
        from psycopg_pool import ConnectionPool

        pool = ConnectionPool(
            database_url,
            kwargs={"connect_timeout": 5, "prepare_threshold": None, "autocommit": True},
            min_size=1,
            max_size=4,
            timeout=6,
            max_idle=60,
            check=ConnectionPool.check_connection,
            open=True,
        )

    @contextmanager
    def connect(*, transactional=True):
        if pool is None:
            with closing(sqlite3.connect(database_path, timeout=10)) as db, db:
                yield db
            return
        with pool.connection() as db:
            if transactional:
                with db.transaction():
                    yield db
            else:
                yield db

    roster = None
    if hosted and pool is not None:
        with connect(transactional=False) as db:
            if db.execute("SELECT to_regclass('talabat_event.roster') IS NOT NULL").fetchone()[0]:
                roster = {
                    identifier: (name, role, color, kind)
                    for identifier, name, role, color, kind in db.execute(
                        "SELECT employee_id, name, role, color, kind FROM talabat_event.roster"
                    )
                }
                if not roster:
                    raise ValueError("The hosted event roster is empty")
                demo = False
    if roster is None:
        roster = load_roster(roster_path)

    save_selfie = selfie_writer(database_path, local_demo=demo and not hosted, demo=demo)
    schema = "talabat_demo" if demo else "talabat_event"
    tickets = f"{schema}.tickets" if database_url else "tickets"

    def ticket_token(employee_id):
        with connect() as db:
            db.execute(f"INSERT INTO {tickets} (employee_id, token) VALUES ({param}, {param}) "
                       "ON CONFLICT(employee_id) DO NOTHING",
                       (employee_id, compact_token(secrets.token_bytes(16))))
            return db.execute(f"SELECT token FROM {tickets} WHERE employee_id = {param}", (employee_id,)).fetchone()[0]

    with connect() as db:
        if database_url:
            db.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        else:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("BEGIN IMMEDIATE")
        db.execute(f"""CREATE TABLE IF NOT EXISTS {tickets} (
            employee_id TEXT PRIMARY KEY, token TEXT NOT NULL UNIQUE, checked_in_at TEXT,
            entered_name TEXT
        )""")
        if database_url:
            column = db.execute("""
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = %s AND table_name = 'tickets' AND column_name = 'entered_name'
            """, (schema,)).fetchone()
            if not column:
                db.execute(f"ALTER TABLE {tickets} ADD COLUMN IF NOT EXISTS entered_name TEXT")
        elif not any(column[1] == "entered_name" for column in db.execute("PRAGMA table_info(tickets)")):
            db.execute("ALTER TABLE tickets ADD COLUMN entered_name TEXT")
        if hosted and demo:
            # A demo QR has the same token in every function instance. Check-ins are temporary.
            hosted_tokens = [
                (employee_id, compact_token(
                    hmac.digest(usher_key.encode(), f"vercel-demo:{employee_id}".encode(), "sha256")[:16]
                ))
                for employee_id in roster
            ]
            cursor = db.cursor()
            try:
                cursor.executemany(f"INSERT INTO {tickets} (employee_id, token) VALUES ({param}, {param}) "
                                   "ON CONFLICT(employee_id) DO NOTHING", hosted_tokens)
            finally:
                cursor.close()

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

    def registrations():
        with connect(transactional=False) as db:
            submitted = db.execute(f"""
                SELECT employee_id, entered_name, checked_in_at FROM {tickets}
                WHERE entered_name IS NOT NULL AND entered_name <> ''
                ORDER BY employee_id
            """).fetchall()
        rows = []
        for identifier, entered_name, checked_at in submitted:
            person = roster.get(identifier)
            name, role = person[:2] if person else ("", "")
            display_role = {"مندوب توصيل": "RIDER", "RIDER PLUS": "TOP PERFORMANCE"}.get(role, role)
            rows.append((identifier, entered_name, name, display_role, checked_at))
        return rows

    roster_entries = sorted(
        (identifier, person[0], {"مندوب توصيل": "RIDER", "RIDER PLUS": "TOP PERFORMANCE"}.get(person[1], person[1]))
        for identifier, person in roster.items()
    )
    register_admin(app, os.environ.get("ADMIN_ACCESS_KEY", ""), registrations, roster_entries, allow_attempt,
                   secure_cookie=secure_cookie, signing_secret=database_url.encode() if database_url else None)

    @app.get("/")
    def registration_page():
        return render_template("registration.html", demo=demo)

    @app.get("/scan")
    def scanner_page():
        return render_template("scanner.html", authorized=session.get("usher", False), demo=demo)

    @app.post("/api/registration/check-id")
    def check_registration_id():
        data = payload()
        kind = data.get("kind", "rider")
        employee_id = registration_key(data.get("id"), kind)
        if not employee_id:
            return jsonify(error="invalid"), 400
        if not allow_attempt("registration-id", 20):
            return jsonify(error="rate"), 429
        person = roster.get(employee_id)
        if not person or person[3] != kind:
            allow_attempt("registration-id", 20, failed=True)
            return jsonify(error="unknown"), 422
        return jsonify(ok=True)

    @app.post("/api/ticket")
    def issue_ticket():
        request.max_content_length = (MAX_SELFIE_BYTES + 2) // 3 * 4 + 4096
        data = payload()
        kind = data.get("kind", "rider")
        employee_id = registration_key(data.get("id"), kind)
        entered_name = data.get("name")
        if not employee_id or not isinstance(entered_name, str) or len(entered_name) > 120:
            return jsonify(error="invalid"), 400
        if not allow_attempt("ticket", 20):
            return jsonify(error="rate"), 429
        name = normalize_name(entered_name)
        person = roster.get(employee_id)
        if not person or person[3] != kind:
            allow_attempt("ticket", 20, failed=True)
            return jsonify(error="mismatch"), 422
        if not name or (kind == "employee" and not hmac.compare_digest(
                normalize_name(person[0]).encode(), name.encode())):
            allow_attempt("ticket", 20, failed=True)
            return jsonify(error="mismatch"), 422

        try:
            photo = clean_selfie(data.get("selfie"))
        except ValueError:
            return jsonify(error="selfie"), 400

        token = ticket_token(employee_id)

        try:
            save_selfie(token, employee_id, photo)
        except StorageUnavailable as error:
            app.logger.warning("Selfie storage unavailable: %s", error)
            return jsonify(error="storage"), 503

        with connect(transactional=False) as db:
            db.execute(f"UPDATE {tickets} SET entered_name = {param} WHERE token = {param}",
                       (entered_name.strip(), token))

        png = base64.b64encode(qr_png(token)).decode("ascii")
        return jsonify(id=employee_id if kind == "rider" else "", name=person[0], qr=f"data:image/png;base64,{png}")

    @app.cli.command("export-vip")
    def export_vip():
        folder = database_path.parent / "vip-tickets"
        folder.mkdir(exist_ok=True)
        entries = [(key, person) for key, person in roster.items() if person[3] == "vip"]
        with (folder / "index.csv").open("w", encoding="utf-8-sig", newline="") as index:
            writer = csv.writer(index)
            writer.writerow(["name", "file"])
            for number, (key, person) in enumerate(entries, 1):
                filename = f"vip-{number:03}.png"
                (folder / filename).write_bytes(qr_png(ticket_token(key)))
                writer.writerow([person[0], filename])
        print(f"Exported {len(entries)} VIP tickets to {folder}")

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

        with connect(transactional=False) as db:
            row = db.execute(f"SELECT employee_id, checked_in_at FROM {tickets} WHERE token = {param}", (token,)).fetchone()
            person = roster.get(row[0]) if row else None
            if not person:
                return jsonify(status="invalid"), 404
            updated = 0
            if row[1] is None:
                now = datetime.now(timezone.utc).isoformat(timespec="seconds")
                updated = db.execute(
                    f"UPDATE {tickets} SET checked_in_at = {param} WHERE token = {param} AND checked_in_at IS NULL",
                    (now, token),
                ).rowcount

        if not updated:
            return jsonify(status="used", id=row[0] if person[3] == "rider" else "", name=person[0]), 409
        return jsonify(status="accepted", id=row[0] if person[3] == "rider" else "",
                       name=person[0], role=person[1], color=person[2])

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
    return create_app(ROOT / "demo-roster.csv", database, key, demo=True, hosted=True, flask_app=flask_app,
                      database_url=os.environ.get("DATABASE_URL"))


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
    parser.add_argument("--export-vip", action="store_true")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    parser.add_argument("--trusted-proxy", help="IP address of the reverse proxy that sets X-Forwarded-For")
    args = parser.parse_args()
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env.local")
    database = args.db or ROOT / "instance" / ("demo.sqlite3" if args.demo else "event.sqlite3")
    try:
        create_app(
            ROOT / "demo-roster.csv" if args.demo else args.roster,
            database,
            DEMO_KEY if args.demo else os.environ.get("USHER_ACCESS_KEY"),
            demo=args.demo,
            secure_cookie=not args.demo,
            flask_app=app,
            database_url=os.environ.get("DATABASE_URL"),
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.export_vip:
        app.cli.main(args=["export-vip"], standalone_mode=False)
        raise SystemExit
    print(f"Talabat check-in http://{args.host}:{args.port}", flush=True)
    proxy = {"trusted_proxy": args.trusted_proxy, "trusted_proxy_headers": {"x-forwarded-for"}} if args.trusted_proxy else {}
    serve(app, host=args.host, port=args.port, **proxy)
