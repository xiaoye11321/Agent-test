from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from agentops_assessment.agent.fake_llm import FakeLLM


@dataclass(frozen=True)
class PlanStep:
    id: str
    tool_name: str
    description: str
    input_template: dict[str, Any] = field(default_factory=dict)


SKU_PATTERN = re.compile(r"\bSKU-[A-Za-z0-9-]+\b", re.IGNORECASE)
ANALYSIS_ONLY_PATTERNS = [
    re.compile(r"只\s*分析"),
    re.compile(r"不\s*(创建|生成|写入).*(OA|审批|草稿)", re.IGNORECASE),
    re.compile(r"analysis\s+only", re.IGNORECASE),
]
APPROVAL_PATTERNS = [
    re.compile(r"(创建|生成|写入).*(OA|审批|草稿)"),
    re.compile(r"(补货|replenishment).*(审批|approval|草稿|draft)", re.IGNORECASE),
    re.compile(r"(approval|draft)", re.IGNORECASE),
]


def extract_sku(prompt: str) -> str | None:
    match = SKU_PATTERN.search(prompt)
    return match.group(0).upper() if match else None


def should_create_approval(prompt: str) -> bool:
    if any(pattern.search(prompt) for pattern in ANALYSIS_ONLY_PATTERNS):
        return False
    return any(pattern.search(prompt) for pattern in APPROVAL_PATTERNS)


class Planner:
    def __init__(self, llm: FakeLLM | None = None) -> None:
        self.llm = llm or FakeLLM()

    def create_plan(self, prompt: str, context: dict[str, Any] | None = None) -> list[PlanStep]:
        """为业务请求创建确定性的多步骤工具计划。"""
        self.llm.complete(prompt)
        context = context or {}
        sku = extract_sku(prompt) or context.get("sku")
        needs_approval = should_create_approval(prompt)
        steps = [
            PlanStep(
                id="get_inventory",
                tool_name="erp.get_inventory",
                description="读取 ERP 库存和供应商线索。",
                input_template={"sku": sku},
            ),
            PlanStep(
                id="get_sales",
                tool_name="bi.get_sales",
                description="读取 BI 销售与 14 天预测需求。",
                input_template={"sku": sku},
            ),
            PlanStep(
                id="search_policy",
                tool_name="knowledge.search",
                description="检索库存异常和审批规则。",
                input_template={
                    "query": f"{sku or ''} 库存异常 审批规则 补货风险".strip(),
                    "top_k": 3,
                    "user_permissions": "{user_permissions}",
                },
            ),
            PlanStep(
                id="get_supplier_risk",
                tool_name="supplier.get_risk",
                description="读取供应商风险。",
                input_template={"supplier_id": "{get_inventory.supplier_id}"},
            ),
        ]
        if needs_approval:
            steps.append(
                PlanStep(
                    id="create_approval_draft",
                    tool_name="oa.create_approval_draft",
                    description="创建补货 OA 审批草稿。",
                    input_template={
                        "sku": sku,
                        "approval_type": "inventory_replenishment",
                        "warehouse": "{get_inventory.warehouse}",
                        "stock_gap": "{get_inventory.stock_gap}",
                        "forecast_units_next_14d": "{get_sales.forecast_units_next_14d}",
                        "supplier_risk": "{get_supplier_risk.risk_level}",
                    },
                )
            )
        return steps
