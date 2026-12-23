"""A bounded, durable SQLite queue reference for a trusted web application.

Authentication, uploaded files, worker execution and result storage belong to the host
application. Pass only an owner identity derived from its verified session.
"""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import uuid


class QueueFull(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class JobQueue:
    def __init__(self, database: Path, *, max_pending=4, max_per_owner=2, max_running=1):
        if min(max_pending, max_per_owner, max_running) <= 0:
            raise ValueError("queue limits must be positive")
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.max_pending = max_pending
        self.max_per_owner = max_per_owner
        self.max_running = max_running
        with closing(self.connect()) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, operation TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('queued','running','succeeded','failed')),
                    created TEXT NOT NULL, updated TEXT NOT NULL, result_ref TEXT, error TEXT
                )
            """)
            connection.execute("CREATE INDEX IF NOT EXISTS idx_queue_state ON jobs(state, created)")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_queue_owner ON jobs(owner, created)")

    def connect(self):
        connection = sqlite3.connect(self.database, timeout=15)
        connection.row_factory = sqlite3.Row
        return connection

    def submit(self, owner, operation):
        if not isinstance(owner, str) or not owner or not isinstance(operation, str) or not operation:
            raise ValueError("verified owner and allowed operation required")
        job_id, timestamp = uuid.uuid4().hex, now()
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            total = connection.execute("SELECT COUNT(*) FROM jobs WHERE state IN ('queued','running')").fetchone()[0]
            owned = connection.execute(
                "SELECT COUNT(*) FROM jobs WHERE owner=? AND state IN ('queued','running')", (owner,)
            ).fetchone()[0]
            if total >= self.max_pending or owned >= self.max_per_owner:
                raise QueueFull("pending job limit")
            connection.execute("INSERT INTO jobs VALUES (?, ?, ?, 'queued', ?, ?, NULL, NULL)",
                               (job_id, owner, operation, timestamp, timestamp))
        return job_id

    def claim(self):
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            running = connection.execute("SELECT COUNT(*) FROM jobs WHERE state='running'").fetchone()[0]
            if running >= self.max_running:
                return None
            queued = connection.execute(
                "SELECT id FROM jobs WHERE state='queued' ORDER BY created, id LIMIT 1"
            ).fetchone()
            if queued is None:
                return None
            job_id = queued["id"]
            connection.execute("UPDATE jobs SET state='running', updated=? WHERE id=?", (now(), job_id))
            return dict(connection.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def finish(self, job_id, *, result_ref=None, error=None):
        if bool(result_ref) == bool(error):
            raise ValueError("supply exactly one complete result reference or error")
        state = "succeeded" if result_ref else "failed"
        with closing(self.connect()) as connection, connection:
            cursor = connection.execute(
                "UPDATE jobs SET state=?, updated=?, result_ref=?, error=? WHERE id=? AND state='running'",
                (state, now(), result_ref, error, job_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("job is not running")

    def get(self, owner, job_id):
        with closing(self.connect()) as connection:
            row = connection.execute("SELECT * FROM jobs WHERE owner=? AND id=?", (owner, job_id)).fetchone()
            return dict(row) if row else None

    def recover_interrupted(self):
        """Call only after the host has confirmed no worker still owns running tasks."""
        with closing(self.connect()) as connection, connection:
            cursor = connection.execute(
                "UPDATE jobs SET state='failed', updated=?, error='worker interrupted' WHERE state='running'",
                (now(),),
            )
            return cursor.rowcount

