import hmac
import io
import secrets
from functools import wraps

from flask import Blueprint, abort, redirect, render_template, request, send_file, url_for
from itsdangerous import BadData, URLSafeTimedSerializer


SESSION_SECONDS = 4 * 60 * 60
COOKIE = "talabat_admin"


def register_admin(app, access_key, registrations, roster_entries, allow_attempt, *, secure_cookie, signing_secret=None):
    if not access_key:
        return

    admin = Blueprint("admin", __name__, url_prefix="/admin")
    signing_key = hmac.digest(signing_secret or secrets.token_bytes(32), access_key.encode(), "sha256")
    signer = URLSafeTimedSerializer(signing_key, salt="talabat-admin-session")

    def signed_in():
        try:
            return signer.loads(request.cookies.get(COOKIE, ""), max_age=SESSION_SECONDS) == "admin"
        except BadData:
            return False

    def require_admin(view):
        @wraps(view)
        def secured(*args, **kwargs):
            if not signed_in():
                abort(403)
            return view(*args, **kwargs)
        return secured

    @admin.after_request
    def privacy_headers(response):
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response

    @admin.get("")
    def dashboard():
        if not signed_in():
            return render_template("admin.html")
        rows = registrations()
        checked_in = sum(checked_at is not None for _, _, _, _, checked_at in rows)
        registration_status = {
            identifier: "تم الدخول" if checked_at else "بانتظار الاسكان"
            for identifier, _, _, _, checked_at in rows
        }
        roster_rows = [
            (identifier, name, role, registration_status.get(identifier, "لم يسجل"))
            for identifier, name, role in roster_entries
        ]
        return render_template("admin.html", rows=rows, checked_in=checked_in, roster_rows=roster_rows)

    @admin.post("")
    def login():
        if not allow_attempt("admin-login", 8):
            return render_template("admin.html", error="محاولات كتير. جرّب بعد دقيقة."), 429
        key = request.form.get("key", "")
        if not hmac.compare_digest(access_key.encode(), key.encode()):
            allow_attempt("admin-login", 8, failed=True)
            return render_template("admin.html", error="كود الإدارة غير صحيح."), 401
        response = redirect(url_for("admin.dashboard"), code=303)
        response.set_cookie(COOKIE, signer.dumps("admin"), max_age=SESSION_SECONDS,
                            secure=secure_cookie, httponly=True, samesite="Strict", path="/admin")
        return response

    @admin.post("/logout")
    @require_admin
    def logout():
        response = redirect(url_for("admin.dashboard"), code=303)
        response.delete_cookie(COOKIE, secure=secure_cookie, httponly=True, samesite="Strict", path="/admin")
        return response

    @admin.get("/registrations.xlsx")
    @require_admin
    def export():
        from openpyxl import Workbook
        from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "التسجيلات"
        sheet.sheet_view.rightToLeft = True
        sheet.freeze_panes = "A2"
        sheet.append(["الرقم التعريفي", "الاسم المكتوب", "الاسم في الكشف", "الفئة", "وقت الدخول (UTC)"])
        for row in registrations():
            row_number = sheet.max_row + 1
            for column, value in enumerate(row, 1):
                if value is not None:
                    cell = sheet.cell(row_number, column, ILLEGAL_CHARACTERS_RE.sub("", value))
                    # IDs and attendee-supplied text must stay literal in Excel.
                    cell.data_type = "s"
        sheet.auto_filter.ref = sheet.dimensions
        for column, width in zip("ABCDE", (19, 32, 34, 23, 29)):
            sheet.column_dimensions[column].width = width
        output = io.BytesIO()
        workbook.save(output)
        output.seek(0)
        return send_file(output, as_attachment=True, download_name="talabat-registrations.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    app.register_blueprint(admin)
