from __future__ import annotations

import sqlite3
from collections import Counter

from agentops_assessment.backend import database


def build_dashboard(conn: sqlite3.Connection) -> dict:
    task_count = conn.execute("SELECT COUNT(*) AS c FROM tasks").fetchone()["c"]
    run_count = conn.execute("SELECT COUNT(*) AS c FROM runs").fetchone()["c"]
    failed_count = conn.execute(
        "SELECT COUNT(*) AS c FROM runs WHERE status = 'failed'"
    ).fetchone()["c"]
    completed_count = conn.execute(
        "SELECT COUNT(*) AS c FROM runs WHERE status = 'completed'"
    ).fetchone()["c"]
    token_cost = conn.execute("SELECT COALESCE(SUM(token_cost), 0) AS c FROM runs").fetchone()[
        "c"
    ]
    events = conn.execute("SELECT tool_name FROM run_events WHERE tool_name IS NOT NULL").fetchall()
    tool_counts = Counter(row["tool_name"] for row in events)
    average_row = conn.execute(
        """
        SELECT COALESCE(AVG((julianday(finished_at) - julianday(started_at)) * 86400), 0) AS seconds
        FROM runs
        WHERE started_at IS NOT NULL
          AND finished_at IS NOT NULL
          AND status IN ('completed', 'failed')
        """
    ).fetchone()
    recent_failure_rows = conn.execute(
        """
        SELECT id, task_id, error, finished_at
        FROM runs
        WHERE status = 'failed'
        ORDER BY finished_at DESC
        LIMIT 5
        """
    ).fetchall()
    queued_count = conn.execute(
        "SELECT COUNT(*) AS c FROM runs WHERE status = 'queued'"
    ).fetchone()["c"]
    running_count = conn.execute(
        "SELECT COUNT(*) AS c FROM runs WHERE status = 'running'"
    ).fetchone()["c"]
    permission_denials = conn.execute(
        """
        SELECT COUNT(*) AS c
        FROM audit_logs
        WHERE decision = 'deny'
          AND (
            action = 'permission.denied'
            OR payload_json LIKE '%missing_permissions%'
          )
        """
    ).fetchone()["c"]

    return {
        "task_count": task_count,
        "run_count": run_count,
        "completed_count": completed_count,
        "failed_count": failed_count,
        "failure_rate": failed_count / run_count if run_count else 0,
        "token_cost": token_cost,
        "average_run_seconds": round(float(average_row["seconds"] or 0), 3),
        "tool_call_counts": dict(tool_counts),
        "recent_failures": [
            {
                "run_id": row["id"],
                "task_id": row["task_id"],
                "error": database.sanitize_text(row["error"] or ""),
                "finished_at": row["finished_at"],
            }
            for row in recent_failure_rows
        ],
        "queue_health": {
            "queued_count": queued_count,
            "running_count": running_count,
            "backlog_count": queued_count + running_count,
        },
        "permission_denial_count": permission_denials,
        "generated_at": database.now_iso(),
    }
