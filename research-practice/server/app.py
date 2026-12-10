"""Shared research practice API. Start with python3 app.py --db /path/to/practice.sqlite3."""
import argparse
import hashlib
import json
import logging
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import UUID


ROOT = Path(__file__).resolve().parents[1]
PAGE_SIZE = 25
REVIEW_DAYS = (3, 9, 21, 45)
MAX_BODY = 32 * 1024


class ClientError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def utc_now():
    return datetime.now(timezone.utc)


def timestamp(value):
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def string_field(data, name, limit, *, required=False):
    value = data.get(name, "")
    if not isinstance(value, str) or len(value) > limit:
        raise ClientError(400, f"{name} must be text of at most {limit} characters.")
    if required and not value.strip():
        raise ClientError(400, f"{name} is required.")
    return value.strip()


class Practice:
    def __init__(self, db_path, lessons, clock=utc_now):
        self.db_path = Path(db_path)
        self.clock = clock
        self.catalog = {lesson["id"]: lesson for lesson in lessons}
        if not lessons or len(self.catalog) != len(lessons):
            raise ValueError("Lesson catalog requires unique lesson IDs.")
        for lesson in lessons:
            if (
                type(lesson["version"]) is not int
                or lesson["correctAnswer"] not in lesson["answerChoices"]
                or not isinstance(lesson["feedback"], str)
            ):
                raise ValueError(f"Invalid lesson: {lesson['id']}")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS attempts (
                    id INTEGER PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, fingerprint TEXT NOT NULL,
                    lesson_id TEXT NOT NULL, version INTEGER NOT NULL, streak INTEGER NOT NULL,
                    due_at TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS attempts_lesson ON attempts(lesson_id, id DESC);
                CREATE TABLE IF NOT EXISTS inbox (
                    id INTEGER PRIMARY KEY, request_id TEXT NOT NULL UNIQUE,
                    fingerprint TEXT NOT NULL, payload TEXT NOT NULL
                );
            """
            )

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.db_path, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    def lessons(self):
        return {
            "lessons": [
                {k: v for k, v in item.items() if k not in ("correctAnswer", "feedback")}
                for item in self.catalog.values()
            ]
        }

    def state(self):
        now = timestamp(self.clock())
        with self.connection() as db:
            db.execute("BEGIN")
            latest = {
                row["lesson_id"]: row
                for row in db.execute(
                    """
                SELECT a.lesson_id, a.version, a.due_at FROM attempts a JOIN
                (SELECT lesson_id, MAX(id) AS id FROM attempts GROUP BY lesson_id) last ON last.id = a.id
            """
                )
            }
            reviews = []
            fresh = []
            due_dates = []
            for lesson_id, lesson in self.catalog.items():
                last = latest.get(lesson_id)
                if last is None or last["version"] != lesson["version"]:
                    reason = (
                        "Next unpracticed skill in course order."
                        if last is None
                        else "A revised lesson is available."
                    )
                    fresh.append(dict(lesson_id=lesson_id, kind="new", reason=reason))
                elif last["due_at"] <= now:
                    reviews.append(
                        dict(
                            lesson_id=lesson_id,
                            kind="review",
                            reason="Due for spaced review.",
                            due_at=last["due_at"],
                        )
                    )
                else:
                    due_dates.append(last["due_at"])
            reviews.sort(key=lambda item: item["due_at"])
            history, history_more = self._page(db, "attempts", None)
            inbox, inbox_more = self._page(db, "inbox", None)
        return dict(
            schedule=reviews[:1] + fresh[:1],
            now=now,
            next_review_at=min(due_dates, default=None),
            history=history,
            history_has_more=history_more,
            inbox=inbox,
            inbox_has_more=inbox_more,
        )

    @staticmethod
    def _page(db, table, before):
        # Table is chosen exclusively by the endpoint handlers.
        condition = "WHERE id < ?" if before is not None else ""
        args = (before, PAGE_SIZE + 1) if before is not None else (PAGE_SIZE + 1,)
        rows = db.execute(
            f"SELECT id, payload FROM {table} {condition} ORDER BY id DESC LIMIT ?", args
        ).fetchall()
        return [dict(json.loads(r["payload"]), id=r["id"]) for r in rows[:PAGE_SIZE]], len(
            rows
        ) > PAGE_SIZE

    def page(self, table, before):
        with self.connection() as db:
            rows, more = self._page(db, table, before)
        return {"history" if table == "attempts" else "inbox": rows, "has_more": more}

    def attempt(self, item_id):
        with self.connection() as db:
            row = db.execute("SELECT id, payload FROM attempts WHERE id=?", (item_id,)).fetchone()
        if row is None:
            raise ClientError(404, "Unknown attempt.")
        return {"attempt": dict(json.loads(row["payload"]), id=row["id"])}

    def save(self, table, data):
        if not isinstance(data, dict):
            raise ClientError(400, "Expected a JSON object.")
        try:
            request_id = str(UUID(string_field(data, "request_id", 36, required=True)))
        except ValueError:
            raise ClientError(400, "request_id must be a UUID.") from None
        fingerprint = hashlib.sha256(
            json.dumps(data, sort_keys=True, ensure_ascii=True).encode()
        ).hexdigest()
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                f"SELECT id, fingerprint, payload FROM {table} WHERE request_id=?", (request_id,)
            ).fetchone()
            if old:
                if fingerprint != old["fingerprint"]:
                    raise ClientError(409, "This request ID already has a different submission.")
                return dict(json.loads(old["payload"]), id=old["id"])
            now = self.clock()
            if table == "attempts":
                lesson = self.catalog.get(string_field(data, "lesson_id", 128, required=True))
                if not lesson:
                    raise ClientError(404, "Unknown lesson.")
                if type(data.get("version")) is not int or data["version"] != lesson["version"]:
                    raise ClientError(409, "Lesson changed. Refresh before submitting.")
                answer = string_field(data, "answer", 2048, required=True)
                if answer not in lesson["answerChoices"]:
                    raise ClientError(400, "Choose an answer from the lesson.")
                hints = data.get("hints", 0)
                if type(hints) is not int or not 0 <= hints <= 1000:
                    raise ClientError(400, "hints must be a count.")
                correct = answer == lesson["correctAnswer"]
                previous = db.execute(
                    "SELECT version, streak, due_at FROM attempts WHERE lesson_id=? ORDER BY id DESC LIMIT 1",
                    (lesson["id"],),
                ).fetchone()
                streak = 0
                if correct and not hints:
                    streak = 1
                    if previous and previous["version"] == lesson["version"]:
                        # Early repeats do not earn another delayed recall interval.
                        streak = max(1, previous["streak"] + int(previous["due_at"] <= timestamp(now)))
                days = REVIEW_DAYS[min(streak, len(REVIEW_DAYS)) - 1] if streak else 1
                due_at = timestamp(now + timedelta(days=days))
                if (
                    streak
                    and previous
                    and previous["version"] == lesson["version"]
                    and previous["streak"]
                    and previous["due_at"] > timestamp(now)
                ):
                    due_at = previous["due_at"]
                payload = dict(
                    lesson_id=lesson["id"],
                    version=lesson["version"],
                    lesson=lesson,
                    answer=answer,
                    reasoning=string_field(data, "reasoning", 4000),
                    feedback=string_field(data, "feedback", 2000),
                    hints=hints,
                    correct=correct,
                    result=lesson["feedback"],
                    created_at=timestamp(now),
                    due_at=due_at,
                )
                cur = db.execute(
                    "INSERT INTO attempts(request_id,fingerprint,lesson_id,version,streak,due_at,payload) VALUES(?,?,?,?,?,?,?)",
                    (
                        request_id,
                        fingerprint,
                        lesson["id"],
                        lesson["version"],
                        streak,
                        due_at,
                        json.dumps(payload),
                    ),
                )
            else:
                payload = dict(
                    text=string_field(data, "text", 2000, required=True), created_at=timestamp(now)
                )
                cur = db.execute(
                    "INSERT INTO inbox(request_id,fingerprint,payload) VALUES(?,?,?)",
                    (request_id, fingerprint, json.dumps(payload)),
                )
            return dict(payload, id=cur.lastrowid)


class Handler(BaseHTTPRequestHandler):
    # Handle one request per connection; incomplete clients time out.
    timeout = 15

    def respond(self, status, data=None):
        raw = json.dumps(data, ensure_ascii=True).encode() if data is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Vary", "Origin")
        origin = self.headers.get("Origin")
        if origin in self.server.origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        if raw:
            self.wfile.write(raw)

    def handle_api(self):
        url = urlsplit(self.path)
        endpoint = None
        for prefix in ("/research-practice/api/", "/api/"):
            if url.path.startswith(prefix):
                endpoint = url.path[len(prefix) :].rstrip("/")
                break
        item_id = None
        if endpoint and endpoint.startswith("attempts/"):
            identifier = endpoint[len("attempts/") :]
            if (
                not identifier.isascii()
                or not identifier.isdigit()
                or len(identifier) > 19
                or not 0 < int(identifier) < 2**63
            ):
                raise ClientError(404, "Unknown attempt.")
            item_id = int(identifier)
            endpoint = "attempt"
        if endpoint not in ("state", "lessons", "attempts", "inbox", "health") and item_id is None:
            raise ClientError(404, "Unknown endpoint.")
        origin = self.headers.get("Origin")
        if origin and origin not in self.server.origins and self.command != "GET":
            raise ClientError(403, "Unknown site origin.")
        app = self.server.app
        if self.command == "OPTIONS":
            return self.respond(204)
        if self.command == "GET":
            if item_id is not None:
                return self.respond(200, app.attempt(item_id))
            if endpoint == "health":
                return self.respond(200, {"ok": True})
            if endpoint == "state":
                return self.respond(200, app.state())
            if endpoint == "lessons":
                return self.respond(200, app.lessons())
            cursor = parse_qs(url.query).get("before_id", [None])[0]
            if cursor is not None:
                if (
                    not cursor.isascii()
                    or not cursor.isdigit()
                    or len(cursor) > 19
                    or not 0 < int(cursor) < 2**63
                ):
                    raise ClientError(400, "Invalid history cursor.")
                cursor = int(cursor)
            return self.respond(200, app.page(endpoint, cursor))
        if endpoint not in ("attempts", "inbox"):
            raise ClientError(405, "This endpoint only supports GET.")
        if self.headers.get_content_type() != "application/json":
            raise ClientError(415, "Send an application/json request.")
        length = self.headers.get("Content-Length", "")
        if (
            not length.isascii()
            or not length.isdigit()
            or len(length) > 6
            or not 0 < int(length) <= MAX_BODY
        ):
            raise ClientError(413, "Missing or oversized request body.")
        try:
            data = json.loads(self.rfile.read(int(length)).decode())
        except (UnicodeError, ValueError, RecursionError):
            raise ClientError(400, "Invalid JSON.") from None
        saved = app.save(endpoint, data)
        self.respond(200, {"attempt" if endpoint == "attempts" else "entry": saved})

    def dispatch(self):
        try:
            self.handle_api()
        except ClientError as exc:
            self.respond(exc.status, {"error": str(exc)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except Exception:
            logging.exception("Practice request failed")
            self.respond(500, {"error": "Unable to complete request."})

    do_GET = do_POST = do_OPTIONS = dispatch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, default=ROOT / "lessons" / "unit1.json")
    parser.add_argument(
        "--origin",
        action="append",
        default=["https://ethanmorgan.io", "https://www.ethanmorgan.io", "https://home.ethanmorgan.io"],
    )
    args = parser.parse_args()
    app = Practice(args.db, json.loads(args.catalog.read_text()))
    http = ThreadingHTTPServer((args.host, args.port), Handler)
    http.app, http.origins = app, set(args.origin)
    print(f"Research practice API on {args.host}:{args.port}", flush=True)
    http.serve_forever()


if __name__ == "__main__":
    main()
