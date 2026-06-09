from __future__ import annotations

import sqlite3
from typing import Any

from agentops_assessment.agent.planner import PlanStep
from agentops_assessment.agent.state import InMemoryRunStateStore, RunState, StepState
from agentops_assessment.agent.tools import ToolRegistry
from agentops_assessment.backend import database


class Executor:
    def __init__(
        self,
        registry: ToolRegistry,
        state_store: InMemoryRunStateStore | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        self.registry = registry
        self.state_store = state_store or InMemoryRunStateStore()
        self.conn = conn

    def execute(
        self,
        run_id: str,
        plan: list[PlanStep],
        context: dict[str, Any],
    ) -> RunState:
        """执行计划、持久化工具事件，并汇总最终业务结果。"""
        state = RunState(
            run_id=run_id,
            status="running",
            steps=[
                StepState(step_id=step.id, tool_name=step.tool_name, status="pending")
                for step in plan
            ],
        )
        self.state_store.save(state)
        outputs: dict[str, dict[str, Any]] = {}

        try:
            for step_state, step in zip(state.steps, plan):
                args = self._render_args(step.input_template, context, outputs)
                step_state.status = "running"
                result = self.registry.call(step.tool_name, args)
                step_state.status = "completed"
                step_state.output = result
                outputs[step.id] = result
                self._persist_tool_event(run_id, step, args, result)
                self._persist_tool_audit(context, step, args, result)

            state.status = "completed"
            state.result = database.sanitize_for_public(self._build_result(context, outputs))
            self.state_store.save(state)
            return state
        except Exception as exc:
            message = database.sanitize_text(str(exc))
            step_state.status = "failed"
            step_state.error = message
            state.status = "failed"
            self._persist_failure(run_id, step, message)
            self.state_store.save(state)
            return state

    def _render_args(
        self,
        template: dict[str, Any],
        context: dict[str, Any],
        outputs: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        return {
            key: self._render_value(value, context, outputs)
            for key, value in template.items()
            if value is not None
        }

    def _render_value(
        self,
        value: Any,
        context: dict[str, Any],
        outputs: dict[str, dict[str, Any]],
    ) -> Any:
        if isinstance(value, str) and value.startswith("{") and value.endswith("}"):
            path = value[1:-1].split(".")
            if path[0] == "user_permissions":
                return context.get("user_permissions", [])
            current: Any = outputs.get(path[0])
            for part in path[1:]:
                if not isinstance(current, dict):
                    return None
                current = current.get(part)
            return current
        if isinstance(value, dict):
            return {key: self._render_value(item, context, outputs) for key, item in value.items()}
        if isinstance(value, list):
            return [self._render_value(item, context, outputs) for item in value]
        return value

    def _persist_tool_event(
        self,
        run_id: str,
        step: PlanStep,
        args: dict[str, Any],
        result: dict[str, Any],
    ) -> None:
        if not self.conn:
            return
        attempts = self.registry.last_call_attempts.get(step.tool_name, 1)
        database.insert_run_event(
            self.conn,
            run_id,
            "tool.call",
            {
                "step_id": step.id,
                "description": step.description,
                "input": args,
                "output": result,
                "attempts": attempts,
            },
            tool_name=step.tool_name,
        )

    def _persist_tool_audit(
        self,
        context: dict[str, Any],
        step: PlanStep,
        args: dict[str, Any],
        result: dict[str, Any],
    ) -> None:
        if not self.conn:
            return
        actor_id = context["user_id"]
        resource = context["run_id"]
        database.insert_audit_log(
            self.conn,
            actor_id=actor_id,
            action="tool.call",
            resource=resource,
            payload={"tool_name": step.tool_name, "input": args, "output": result},
        )
        if step.tool_name == "oa.create_approval_draft":
            database.insert_audit_log(
                self.conn,
                actor_id=actor_id,
                action="approval.draft.create",
                resource=result.get("approval_draft_id", resource),
                payload={
                    "sku": args.get("sku"),
                    "approval_type": args.get("approval_type"),
                    "run_id": resource,
                },
            )

    def _persist_failure(self, run_id: str, step: PlanStep, message: str) -> None:
        if not self.conn:
            return
        database.insert_run_event(
            self.conn,
            run_id,
            "tool.call",
            {"step_id": step.id, "error": message},
            tool_name=step.tool_name,
        )

    def _build_result(
        self,
        context: dict[str, Any],
        outputs: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        inventory = outputs.get("get_inventory", {})
        sales = outputs.get("get_sales", {})
        knowledge = outputs.get("search_policy", {})
        supplier_risk = outputs.get("get_supplier_risk", {})
        approval = outputs.get("create_approval_draft", {})

        result: dict[str, Any] = {
            "sku": inventory.get("sku") or context.get("sku"),
            "warehouse": inventory.get("warehouse"),
            "stock_gap": inventory.get("stock_gap"),
            "forecast_units_next_14d": sales.get("forecast_units_next_14d"),
            "supplier_risk": supplier_risk,
            "citations": knowledge.get("citations", []),
            "recommended_action": "create_replenishment_approval"
            if approval
            else "analyze_inventory_risk",
        }
        if approval.get("approval_draft_id"):
            result["approval_draft_id"] = approval["approval_draft_id"]
        return result
