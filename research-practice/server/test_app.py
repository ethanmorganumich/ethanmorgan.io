import http.client
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from app import ClientError, Handler, Practice, ThreadingHTTPServer


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "test.sqlite3"
        self.now = datetime(2026, 12, 10, 10, tzinfo=timezone.utc)
        self.catalog = [
            dict(
                id=key,
                version=1,
                title=key,
                prompt="Choose one",
                answerChoices=["A", "B"],
                correctAnswer="A",
                feedback="Example explanation",
            )
            for key in ("seed", "tokens", "jitter")
        ]
        self.app = Practice(self.db, self.catalog, lambda: self.now)

    def attempt(self, **changes):
        return self.app.save(
            "attempts",
            dict(
                dict(
                    request_id=str(uuid4()),
                    lesson_id="seed",
                    version=1,
                    answer="A",
                    reasoning="Matched budgets",
                ),
                **changes,
            ),
        )

    def test_scheduler_delayed_and_early_recall(self):
        self.assertEqual(self.app.state()["schedule"][0]["lesson_id"], "seed")
        initial = self.attempt()
        self.now += timedelta(days=1)
        self.assertEqual(self.attempt()["due_at"], initial["due_at"])
        self.assertEqual(self.app.state()["schedule"][0]["lesson_id"], "tokens")
        self.now += timedelta(days=2)
        self.assertEqual([item["kind"] for item in self.app.state()["schedule"]], ["review", "new"])
        self.assertEqual(self.attempt()["due_at"], "2026-12-22T10:00:00Z")
        for key in ("tokens", "jitter"):
            self.attempt(lesson_id=key)
        self.assertEqual(self.app.state()["schedule"], [])
        self.assertEqual(self.app.state()["next_review_at"], "2026-12-16T10:00:00Z")

    def test_wrong_and_assisted_reviews(self):
        self.assertEqual(self.attempt(answer="B")["due_at"], "2026-12-11T10:00:00Z")
        self.now += timedelta(days=1)
        self.assertEqual(self.attempt(hints=1)["due_at"], "2026-12-12T10:00:00Z")
        self.now += timedelta(days=1)
        self.assertEqual(self.attempt()["due_at"], "2026-12-15T10:00:00Z")

    def test_restart_revision_and_retry(self):
        key = str(uuid4())
        first = self.attempt(request_id=key)
        self.app = Practice(
            self.db, [dict(l, version=2, prompt="New prompt") for l in self.catalog], lambda: self.now
        )
        self.assertEqual(self.app.state()["history"][0]["lesson"]["prompt"], "Choose one")
        self.assertEqual(self.app.state()["schedule"][0]["kind"], "new")
        self.assertEqual(self.attempt(request_id=key), first)
        with self.assertRaises(ClientError):
            self.attempt(request_id=key, answer="B")
        with self.assertRaises(ClientError):
            self.attempt(version=1)
        self.assertEqual(self.attempt(version=2)["lesson"]["prompt"], "New prompt")

    def test_simultaneous_retries_insert_once(self):
        key = str(uuid4())
        with ThreadPoolExecutor(4) as pool:
            ids = list(pool.map(lambda _: self.attempt(request_id=key)["id"], range(8)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(len(self.app.state()["history"]), 1)

    def test_inbox_pagination_and_persistence(self):
        for i in range(27):
            self.app.save("inbox", dict(request_id=str(uuid4()), text=f"source {i}"))
        state = Practice(self.db, self.catalog).state()
        self.assertTrue(state["inbox_has_more"])
        self.assertEqual(state["inbox"][0]["text"], "source 26")
        next_page = self.app.page("inbox", state["inbox"][-1]["id"])
        self.assertEqual([x["text"] for x in next_page["inbox"]], ["source 1", "source 0"])
        self.assertFalse(next_page["has_more"])

    def test_http_contract(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.app = self.app
        server.origins = {"https://www.ethanmorgan.io"}
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def request(method, path, body=None, headers=None):
            with closing(http.client.HTTPConnection(*server.server_address, timeout=3)) as conn:
                conn.request(method, path, body=body, headers=headers or {})
                r = conn.getresponse()
                return r.status, r.headers, r.read()

        ok, _, raw = request("GET", "/research-practice/api/lessons")
        self.assertEqual(ok, 200)
        self.assertNotIn("correctAnswer", json.loads(raw)["lessons"][0])
        attempt = self.attempt()
        status, _, raw = request("GET", f"/api/attempts/{attempt['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["attempt"], attempt)
        self.assertEqual(request("GET", "/api/attempts/999")[0], 404)
        headers = {"Content-Type": "application/json", "Origin": "https://www.ethanmorgan.io"}
        data = json.dumps(dict(request_id=str(uuid4()), text="Read a short note"))
        status, out, _ = request("POST", "/api/inbox", data, headers)
        self.assertEqual(status, 200)
        self.assertEqual(out["Access-Control-Allow-Origin"], headers["Origin"])
        self.assertEqual(
            request("POST", "/api/inbox", data, dict(headers, Origin="https://bad.example"))[0], 403
        )
        self.assertEqual(request("GET", "/api/../../secret")[0], 404)
        self.assertEqual(request("POST", "/api/inbox", "bad", headers)[0], 400)
        self.assertEqual(request("GET", "/api/inbox?before_id=invalid")[0], 400)


if __name__ == "__main__":
    unittest.main()
