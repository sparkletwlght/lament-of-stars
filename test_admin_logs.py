import asyncio
import csv
import io
import unittest
from unittest.mock import patch

import main


class AdminLogRequest:
    def __init__(self, role="admin"):
        self.session = {"user": {"id": 1, "username": "admin", "role": role}}


class LogCursor:
    def __init__(self, logs=None, total=None):
        self.logs = logs or []
        self.total = len(self.logs) if total is None else total
        self.queries = []
        self.last_query = ""
        self.closed = False
        self.batches = [self.logs]

    def execute(self, query, params=None):
        self.last_query = query
        self.queries.append((query, params))

    def fetchone(self):
        return {"total": self.total}

    def fetchall(self):
        return self.logs

    def fetchmany(self, size):
        return self.batches.pop(0) if self.batches else []

    def close(self):
        self.closed = True


class LogConnection:
    def __init__(self, cursor):
        self.fake_cursor = cursor
        self.closed = False

    def cursor(self, dictionary=False):
        return self.fake_cursor

    def close(self):
        self.closed = True


class AdminSecurityLogTests(unittest.TestCase):
    def test_log_page_paginates_and_filters_by_severity(self):
        rows = [{"id": 10, "severity": "WARNING", "event_type": "TEST"}]
        cursor = LogCursor(rows, total=51)
        connection = LogConnection(cursor)
        with patch("main.get_db", return_value=connection), \
             patch("main.nav_context", return_value={}), \
             patch("main.templates.TemplateResponse", return_value=object()) as render:
            response = asyncio.run(
                main.admin_security_logs_page(
                    AdminLogRequest(), severity="WARNING", page=2
                )
            )

        context = render.call_args.args[2]
        self.assertIsNotNone(response)
        self.assertEqual(render.call_args.args[1], "admin_logs.html")
        self.assertEqual(context["severity"], "WARNING")
        self.assertEqual(context["page"], 2)
        self.assertEqual(context["logs"], rows)
        self.assertIn("WHERE severity = %s", cursor.queries[0][0])
        self.assertEqual(cursor.queries[0][1], ("WARNING",))
        self.assertIn("LIMIT %s OFFSET %s", cursor.queries[1][0])
        self.assertEqual(cursor.queries[1][1], ("WARNING", 50, 50))
        self.assertTrue(cursor.closed)
        self.assertTrue(connection.closed)

    def test_log_routes_reject_non_admins_before_database_access(self):
        request = AdminLogRequest(role="user")
        with patch("main.get_db", side_effect=AssertionError("non-admin accessed log data")):
            page_response = asyncio.run(main.admin_security_logs_page(request))
            export_response = asyncio.run(main.export_admin_security_logs(request))

        self.assertEqual(page_response.status_code, 303)
        self.assertEqual(export_response.status_code, 303)

    def test_log_page_rejects_unrecognized_severity(self):
        with patch("main.get_db", side_effect=AssertionError("invalid filters must not query logs")):
            response = asyncio.run(
                main.admin_security_logs_page(
                    AdminLogRequest(), severity="DEBUG"
                )
            )

        self.assertEqual(response.status_code, 422)

    def test_csv_export_streams_filtered_logs_and_neutralizes_formulas(self):
        cursor = LogCursor([{
            "id": 5,
            "created_at": "2026-12-01 10:00:00",
            "severity": "CRITICAL",
            "event_type": "=HYPERLINK(\"bad\")",
            "ip_address": "127.0.0.1",
            "username_attempt": "+cmd",
            "description": "@SUM(1,1)",
        }])
        connection = LogConnection(cursor)
        with patch("main.get_db", return_value=connection):
            response = asyncio.run(
                main.export_admin_security_logs(
                    AdminLogRequest(), severity="CRITICAL"
                )
            )

        async def consume():
            return "".join([chunk async for chunk in response.body_iterator])

        csv_content = asyncio.run(consume()).lstrip("\ufeff")
        rows = list(csv.reader(io.StringIO(csv_content)))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-disposition"], 'attachment; filename="security-logs.csv"')
        self.assertIn("WHERE severity = %s", cursor.queries[0][0])
        self.assertEqual(cursor.queries[0][1], ("CRITICAL",))
        self.assertEqual(rows[1][3], '\'=HYPERLINK("bad")')
        self.assertEqual(rows[1][5], "'+cmd")
        self.assertEqual(rows[1][6], "'@SUM(1,1)")
        self.assertTrue(cursor.closed)
        self.assertTrue(connection.closed)


if __name__ == "__main__":
    unittest.main()
