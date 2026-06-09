from __future__ import annotations

import os

from agentops_assessment.agent.executor import Executor
from agentops_assessment.agent.planner import Planner, extract_sku
from agentops_assessment.agent.tools import ToolRegistry
from agentops_assessment.backend import database


TOOL_PERMISSIONS = {
    "erp.get_inventory": "erp:read",
    "bi.get_sales": "bi:read",
    "knowledge.search": "knowledge:read",
    "supplier.get_risk": "supplier:read",
    "oa.create_approval_draft": "oa:approval:write",
}


def execute_run(run_id: str) -> None:
    """后台执行入口：Planner -> Executor -> 持久化 run 终态。"""
    with database.connect() as conn:
        database.init_db(conn)
        now = database.now_iso()
        row = conn.execute(
            """
            SELECT runs.*, tasks.prompt, tasks.created_by, users.permissions_json
            FROM runs
            JOIN tasks ON tasks.id = runs.task_id
            JOIN users ON users.id = runs.requested_by
            WHERE runs.id = ?
            """,
            (run_id,),
        ).fetchone()
        if not row:
            return

        conn.execute(
            "UPDATE runs SET status = ?, started_at = ? WHERE id = ?",
            ("running", now, run_id),
        )
        conn.execute(
            "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
            ("running", now, row["task_id"]),
        )
        conn.commit()

        permissions = database.decode_json(row["permissions_json"], [])
        prompt = row["prompt"]
        context = {
            "run_id": run_id,
            "task_id": row["task_id"],
            "user_id": row["requested_by"],
            "user_permissions": permissions,
            "sku": extract_sku(prompt),
            "prompt": prompt,
        }
        plan = Planner().create_plan(prompt, context)
        missing = [
            TOOL_PERMISSIONS[step.tool_name]
            for step in plan
            if TOOL_PERMISSIONS.get(step.tool_name) not in permissions
        ]
        if missing:
            message = f"缺少运行所需权限: {', '.join(sorted(set(missing)))}"
            _finish_failed(conn, run_id, row["task_id"], message)
            database.insert_audit_log(
                conn,
                actor_id=row["requested_by"],
                action="run.create",
                resource=run_id,
                decision="deny",
                payload={"missing_permissions": sorted(set(missing)), "task_id": row["task_id"]},
            )
            return

        registry = ToolRegistry.with_default_clients(
            fixtures_dir=os.getenv("ASSESSMENT_FIXTURES_DIR", "fixtures"),
            retry_attempts=2,
        )
        state = Executor(registry, conn=conn).execute(run_id, plan, context)
        finished_at = database.now_iso()
        if state.status == "completed":
            conn.execute(
                """
                UPDATE runs
                SET status = ?, result_json = ?, token_cost = ?, finished_at = ?
                WHERE id = ?
                """,
                (
                    "completed",
                    database.encode_json(database.sanitize_for_public(state.result or {})),
                    _estimate_cost(prompt, plan),
                    finished_at,
                    run_id,
                ),
            )
            conn.execute(
                "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
                ("completed", finished_at, row["task_id"]),
            )
            conn.commit()
            return

        error = "Agent 执行失败。"
        failed_step = next((step for step in state.steps if step.status == "failed"), None)
        if failed_step and failed_step.error:
            error = failed_step.error
        _finish_failed(conn, run_id, row["task_id"], error)


def _finish_failed(conn, run_id: str, task_id: str, error: str) -> None:
    now = database.now_iso()
    conn.execute(
        """
        UPDATE runs
        SET status = ?, error = ?, finished_at = ?
        WHERE id = ?
        """,
        ("failed", database.sanitize_text(error), now, run_id),
    )
    conn.execute(
        "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
        ("failed", now, task_id),
    )
    conn.commit()


def _estimate_cost(prompt: str, plan) -> int:
    return max(1, len(prompt) // 4) + len(plan) * 5
