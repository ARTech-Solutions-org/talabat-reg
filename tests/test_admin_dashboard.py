import io
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import load_workbook

from app import DEMO_KEY, ROOT, create_app


class AdminDashboardTest(unittest.TestCase):
    def test_separate_admin_access_and_excel_export(self):
        admin_key = "314159"
        with TemporaryDirectory() as folder, patch.dict("os.environ", {"ADMIN_ACCESS_KEY": admin_key}):
            database = Path(folder) / "event.sqlite3"
            app = create_app(ROOT / "demo-roster.csv", database, DEMO_KEY, demo=True, secure_cookie=False)
            with closing(sqlite3.connect(database)) as db, db:
                db.executemany("INSERT INTO tickets VALUES (?, ?, ?, ?)", [
                    ("00123", "ticket-a", "2026-12-06T12:30:00+00:00", "=1+1"),
                    ("1001", "ticket-b", None, "اسم مكتوب"),
                    ("1004", "ticket-c", None, None),
                ])

            client = app.test_client()
            for url in ("/", "/scan"):
                self.assertNotIn(b"/admin", client.get(url).data)
            self.assertEqual(client.get("/admin/registrations.xlsx").status_code, 403)
            self.assertEqual(client.post("/api/usher/login", json={"key": DEMO_KEY}).status_code, 200)
            self.assertEqual(client.post("/admin", data={"key": DEMO_KEY}).status_code, 401)
            self.assertEqual(client.get("/admin/registrations.xlsx").status_code, 403)

            dashboard = client.post("/admin", data={"key": admin_key}, follow_redirects=True)
            self.assertEqual(dashboard.status_code, 200)
            self.assertEqual(dashboard.headers["Cache-Control"], "private, no-store")
            self.assertIn("تنزيل Excel", dashboard.get_data(as_text=True))
            self.assertIn("اسم مكتوب", dashboard.get_data(as_text=True))
            self.assertIn("1004", dashboard.get_data(as_text=True))
            self.assertIn("عمر خالد", dashboard.get_data(as_text=True))
            self.assertIn("لم يسجل", dashboard.get_data(as_text=True))
            self.assertIn("كشف الأسماء", dashboard.get_data(as_text=True))
            self.assertIn("<dd>2</dd>", dashboard.get_data(as_text=True))

            export = client.get("/admin/registrations.xlsx")
            self.assertEqual(export.status_code, 200)
            self.assertIn("talabat-registrations.xlsx", export.headers["Content-Disposition"])
            workbook = load_workbook(io.BytesIO(export.data), read_only=True)
            try:
                sheet = workbook.active
                self.assertEqual(sheet.max_row, 3)
                self.assertEqual(sheet["A2"].value, "00123")
                self.assertEqual(sheet["B2"].value, "=1+1")
                self.assertEqual(sheet["B2"].data_type, "s")
                self.assertEqual(sheet["E2"].value, "2026-12-06T12:30:00+00:00")
                self.assertEqual(sheet["B3"].value, "اسم مكتوب")
            finally:
                workbook.close()

            self.assertEqual(client.post("/admin/logout").status_code, 303)
            self.assertEqual(client.get("/admin/registrations.xlsx").status_code, 403)
            self.assertEqual(client.post("/api/check-in", json={"token": ""}).status_code, 404)
