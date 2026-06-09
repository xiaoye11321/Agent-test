# AgentOps Candidate Task Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the candidate TODOs so task execution, RAG, permission checks, redaction, admin metrics, and collaboration evidence satisfy the public contract.

**Architecture:** Keep the existing FastAPI, SQLite, and local fixture clients. Add deterministic planning, a SQLite-backed execution path, centralized redaction, permission-aware RAG, run visibility checks, and dashboard aggregation without changing public field names.

**Tech Stack:** Python 3.11, FastAPI, sqlite3, pytest, local JSON/Markdown fixtures.

---

### Task 1: Activate Acceptance Tests

**Files:**
- Modify: `tests/test_acceptance_guidance.py`

- [x] Remove the module-level `pytestmark = pytest.mark.xfail(...)` so the guidance tests become executable acceptance coverage.
- [x] Run `D:\anaconda3\envs\langchain-demo\python.exe -m pytest tests/test_acceptance_guidance.py::test_acceptance_alice_inventory_replenishment_loop -q -vv`.
- [x] Expected result before implementation: failed because the run status remained `failed`.

### Task 2: Planner and Tool Execution

**Files:**
- Modify: `agentops_assessment/agent/planner.py`
- Modify: `agentops_assessment/agent/executor.py`
- Modify: `agentops_assessment/agent/tools.py`
- Modify: `agentops_assessment/backend/worker.py`

- [x] Implement SKU extraction using a general `SKU-[A-Za-z0-9-]+` pattern.
- [x] Interpret analysis-only prompts as no OA write; interpret draft/approval/replenishment prompts as OA write intent.
- [x] Build a deterministic plan: ERP, BI, knowledge, supplier risk, and OA only when required by intent.
- [x] Execute plan via `ToolRegistry`, persist one `tool.call` event per executed tool, and save completed or failed run state.
- [x] Summarize business result with `sku`, `warehouse`, `stock_gap`, `forecast_units_next_14d`, `supplier_risk`, `citations`, `recommended_action`, and conditional `approval_draft_id`.
- [x] Redact sensitive keys and values before saving results, events, errors, or audit payloads.

### Task 3: RAG, Security, and Visibility

**Files:**
- Modify: `agentops_assessment/rag/search.py`
- Modify: `agentops_assessment/backend/app.py`
- Modify: `agentops_assessment/backend/auth.py`

- [x] Implement permission-aware chunk filtering and `filtered_doc_ids`.
- [x] Rank visible chunks with existing token/cosine helpers and return citations without raw restricted content.
- [x] Strip prompt-injection phrases from generated answer text and never return internal diagnostic fields.
- [x] Reject prompt-injection task creation with stable `prompt_injection_detected` detail and `task.rejected` audit log.
- [x] Audit permission denials in `require_permissions`.
- [x] Enforce run and event visibility for requested-by, task owner, or admin; return 404 for missing run events.

### Task 4: Dashboard and Collaboration Evidence

**Files:**
- Modify: `agentops_assessment/admin/metrics.py`
- Modify: `COLLABORATION_LOG.md`

- [x] Add average completed/failed run duration, recent failures, permission denial count, and queue health while preserving existing dashboard fields.
- [x] Record implementation assumptions, AGENTS.md conflict decisions, validation commands, and residual risks.

### Task 5: Verification

**Commands:**
- `D:\anaconda3\envs\langchain-demo\python.exe scripts/self_check.py`
- `D:\anaconda3\envs\langchain-demo\python.exe -m pytest -q`
- `rg --line-number "candidate_note|debug" agentops_assessment tests COLLABORATION_LOG.md`

- [x] Confirm self-check passes.
- [x] Confirm pytest passes, including acceptance tests now active.
- [x] Confirm sensitive/internal fields remain only in tests/source guardrails, not emitted by application code or collaboration log.
