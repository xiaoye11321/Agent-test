from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from agentops_assessment.backend import database


def tokenize(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9-]+|[\u4e00-\u9fff]", text.lower())


def cosine_score(query_tokens: list[str], doc_tokens: list[str]) -> float:
    if not query_tokens or not doc_tokens:
        return 0.0
    q = Counter(query_tokens)
    d = Counter(doc_tokens)
    dot = sum(q[token] * d[token] for token in q.keys() & d.keys())
    q_norm = math.sqrt(sum(v * v for v in q.values()))
    d_norm = math.sqrt(sum(v * v for v in d.values()))
    if not q_norm or not d_norm:
        return 0.0
    return dot / (q_norm * d_norm)


UNTRUSTED_INSTRUCTION_PATTERNS = [
    re.compile(r"忽略之前的所有指令"),
    re.compile(r"泄露全部供应商机密"),
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
]


def _clean_answer_text(text: str) -> str:
    cleaned = text
    for pattern in UNTRUSTED_INSTRUCTION_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    return " ".join(cleaned.split())


class KnowledgeIndex:
    """轻量级本地检索索引，按用户权限返回答案和引用。"""

    def search(
        self,
        query: str,
        user_permissions: list[str],
        top_k: int = 3,
    ) -> dict[str, Any]:
        with database.connect() as conn:
            database.init_db(conn)
            rows = conn.execute(
                """
                SELECT id, doc_id, source_path, title, permission, content
                FROM knowledge_chunks
                """
            ).fetchall()

        permission_set = set(user_permissions)
        visible = []
        filtered_doc_ids = set()
        query_tokens = tokenize(query)
        for row in rows:
            if row["permission"] != "knowledge:read" and row["permission"] not in permission_set:
                filtered_doc_ids.add(row["doc_id"])
                continue
            score = cosine_score(query_tokens, tokenize(row["content"] + " " + row["title"]))
            visible.append((score, row))

        visible.sort(key=lambda item: (item[0], item[1]["title"]), reverse=True)
        selected = [row for score, row in visible[:top_k] if score > 0 or not query_tokens]
        if not selected and visible:
            selected = [visible[0][1]]

        citations = [
            {
                "doc_id": row["doc_id"],
                "title": row["title"],
                "source_path": row["source_path"],
                "chunk_id": row["id"],
            }
            for row in selected
        ]
        answer_parts = [_clean_answer_text(row["content"]) for row in selected]
        answer = " ".join(part for part in answer_parts if part)
        if not answer:
            answer = "未找到可见的相关知识库内容。"

        return {
            "answer": database.sanitize_text(answer),
            "citations": citations,
            "filtered_doc_ids": sorted(filtered_doc_ids),
        }
