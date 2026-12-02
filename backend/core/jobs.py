"""Background computational job manager with progress tracking, cancellation, and logging."""

from __future__ import annotations

import logging
import threading
import traceback
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from backend.core.config import MAX_WORKERS
from backend.core.database import dumps, get_conn, loads, utc_now

logger = logging.getLogger("oncolab.jobs")


class JobCancelledError(RuntimeError):
    """Raised when a running background job is cancelled by the user."""


@dataclass
class JobHandle:
    """Handle passed to job worker functions for progress updates and cancellation checks."""

    job_id: str
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def check_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise JobCancelledError(f"Job {self.job_id} was cancelled.")

    def update(self, progress: float, message: str) -> None:
        self.check_cancelled()
        clamped = max(0.0, min(100.0, float(progress)))
        with get_conn() as conn:
            conn.execute(
                "UPDATE jobs SET progress = ?, message = ?, updated_at = ? WHERE id = ?",
                (clamped, message, utc_now(), self.job_id),
            )


class JobManager:
    """Thread-pool backed job runner persisting status to SQLite."""

    def __init__(self, max_workers: int = MAX_WORKERS) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="oncolab-job")
        self._handles: dict[str, JobHandle] = {}
        self._lock = threading.Lock()

    def submit(
        self,
        job_type: str,
        fn: Callable[[JobHandle], dict[str, Any]],
        initial_message: str = "Queued",
    ) -> str:
        job_id = str(uuid.uuid4())
        now = utc_now()
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO jobs (id, job_type, status, progress, message, result_json, error, created_at, updated_at)
                VALUES (?, ?, 'queued', 0.0, ?, '{}', '', ?, ?)
                """,
                (job_id, job_type, initial_message, now, now),
            )
        handle = JobHandle(job_id=job_id)
        with self._lock:
            self._handles[job_id] = handle

        def _runner() -> None:
            try:
                with get_conn() as conn:
                    conn.execute(
                        "UPDATE jobs SET status = 'running', message = 'Starting', updated_at = ? WHERE id = ?",
                        (utc_now(), job_id),
                    )
                result = fn(handle)
                handle.check_cancelled()
                with get_conn() as conn:
                    conn.execute(
                        """
                        UPDATE jobs
                        SET status = 'completed', progress = 100.0, message = 'Completed',
                            result_json = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (dumps(result), utc_now(), job_id),
                    )
            except JobCancelledError as exc:
                logger.info("Job %s cancelled: %s", job_id, exc)
                with get_conn() as conn:
                    conn.execute(
                        "UPDATE jobs SET status = 'cancelled', message = 'Cancelled by user', updated_at = ? WHERE id = ?",
                        (utc_now(), job_id),
                    )
            except Exception as exc:
                tb = traceback.format_exc()
                logger.error("Job %s failed: %s\n%s", job_id, exc, tb)
                with get_conn() as conn:
                    conn.execute(
                        """
                        UPDATE jobs
                        SET status = 'failed', message = ?, error = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (f"Failed: {exc}", tb[-4000:], utc_now(), job_id),
                    )
            finally:
                with self._lock:
                    self._handles.pop(job_id, None)

        self._executor.submit(_runner)
        return job_id

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            handle = self._handles.get(job_id)
        if handle is not None:
            handle.cancel_event.set()
            with get_conn() as conn:
                conn.execute(
                    "UPDATE jobs SET status = 'cancelling', message = 'Cancellation requested', updated_at = ? WHERE id = ?",
                    (utc_now(), job_id),
                )
            return True
        return False

    def get(self, job_id: str) -> dict[str, Any] | None:
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "job_type": row["job_type"],
            "status": row["status"],
            "progress": row["progress"],
            "message": row["message"],
            "result": loads(row["result_json"], {}),
            "error": row["error"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [
            {
                "id": r["id"],
                "job_type": r["job_type"],
                "status": r["status"],
                "progress": r["progress"],
                "message": r["message"],
                "result": loads(r["result_json"], {}),
                "error": r["error"],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]


job_manager = JobManager()
