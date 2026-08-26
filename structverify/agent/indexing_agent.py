"""structverify.agent.indexing_agent — 색인 전략 ReAct 에이전트 (P1 재설계).

단순 API 1회 호출이 아니라, *진짜 에이전트*:
  · 파일 메모리(LocalWorkspaceBackend)에 관찰·판단을 기록(기억·추적·재개)
  · 도구로 데이터를 필요할 때마다 직접 읽음 (peek/columns/sample/grep/stats)
  · ReAct 루프: 생각 → 도구 호출 → 관찰 → 반복 → 최종 IndexingPlan

기존 인프라 재사용: agent/workspace.py(메모리), utils/llm_client(추론).
계획: docs/indexing-agent-plan.md
"""
from __future__ import annotations

import csv
import io
import json
import os
from typing import Any

from structverify.agent.indexing_planner import (
    INDEXING_PLAN_SCHEMA,
    _analyze_source,
    _apply_heuristic_guards,
)
from structverify.agent.workspace import LocalWorkspaceBackend
from structverify.utils.llm_client import LLMClient
from structverify.utils.logger import get_logger

logger = get_logger(__name__)

_STEP_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "thought": {"type": "string"},
        "action": {"type": "string",
                   "enum": ["peek", "columns", "sample", "grep", "stats", "finish"]},
        "args": {"type": "object"},   # peek:{n}, sample:{n}, grep:{pattern}
    },
    "required": ["thought", "action"],
}

_TOOLS_DESC = (
    "peek{n}: 원문 앞 n자 · columns: CSV 헤더 · sample{n}: 표 n행/문서 조각 · "
    "grep{pattern}: 패턴 매칭 줄(조항·한도 탐색) · stats: 통계(행수·수치밀도·조항수) · "
    "finish: 정보 충분하면 종료(다음 단계에서 IndexingPlan 확정)"
)


class IndexingAgent:
    """데이터를 도구로 탐색하며 색인 전략을 세우는 ReAct 에이전트."""

    def __init__(self, config: dict[str, Any] | None = None,
                 workspace_root: str = "./agent_workspace/indexing"):
        self.config = config or {}
        self.llm = LLMClient(config=self.config.get("llm", {}))
        self.ws = LocalWorkspaceBackend(workspace_root)
        self.max_iters = int(self.config.get("indexing_max_iters", 6))

    def _load(self, source: str) -> tuple[str, bool]:
        if isinstance(source, str) and os.path.exists(source):
            from structverify.retrieval.chunking import read_document
            text = read_document(source)   # .pdf 추출 포함
            is_csv = source.lower().endswith(".csv")
        else:
            text = source or ""
            is_csv = "," in (text.splitlines()[0] if text.splitlines() else "")
        return text, is_csv

    # ── 도구 (데이터를 필요할 때 읽음) ──
    def _run_tool(self, action: str, args: dict, source: str, text: str, is_csv: bool) -> str:
        try:
            if action == "peek":
                return text[: int(args.get("n", 600))]
            if action == "columns":
                if not is_csv:
                    return "(비정형 문서 — 컬럼 없음)"
                return ", ".join(next(csv.reader(io.StringIO(text)), []))
            if action == "sample":
                n = int(args.get("n", 5))
                if is_csv:
                    rows = list(csv.reader(io.StringIO(text)))[1:n + 1]
                    return "\n".join(", ".join(r) for r in rows)
                return text[:200 * n][:1200]
            if action == "grep":
                pat = str(args.get("pattern", ""))
                import re
                hits = [ln for ln in text.splitlines() if pat and re.search(pat, ln)]
                return "\n".join(hits[:15]) or "(매칭 없음)"
            if action == "stats":
                return json.dumps(_analyze_source(source), ensure_ascii=False, default=str)[:800]
        except Exception as e:  # noqa: BLE001
            return f"(도구 오류: {e})"
        return "(알 수 없는 도구)"

    async def run(self, source: str, run_id: str = "run") -> dict[str, Any]:
        """데이터를 탐색하며 IndexingPlan을 세운다. 관찰·판단은 workspace에 기록."""
        text, is_csv = self._load(source)
        trace_key = f"{run_id}/trace.md"
        self.ws.write_text(trace_key, f"# 색인 전략 에이전트 trace\nsource={source}\n\n")
        observations: list[str] = []

        for i in range(1, self.max_iters + 1):
            step = await self._decide(observations)
            thought, action, args = step.get("thought", ""), step.get("action", "stats"), step.get("args") or {}
            self.ws.append_text(trace_key, f"## iter {i}\n- 생각: {thought}\n- 행동: {action} {args}\n")
            if action == "finish":
                self.ws.append_text(trace_key, "- → 종료, plan 확정\n")
                break
            obs = self._run_tool(action, args, source, text, is_csv)
            observations.append(f"[{action} {args}] → {obs[:400]}")
            self.ws.append_text(trace_key, f"- 관찰: {obs[:300]}\n\n")

        plan = await self._finalize(observations)
        plan = _apply_heuristic_guards(plan, _analyze_source(source), self.config)
        self.ws.write_text(f"{run_id}/plan.json", json.dumps(plan, ensure_ascii=False, indent=2))
        logger.info(f"[indexing_agent] plan: datasource={plan.get('datasource')} "
                    f"verdict={plan.get('verdict_mode')} (iters={i}, trace={trace_key})")
        return plan

    async def _decide(self, observations: list[str]) -> dict[str, Any]:
        hist = "\n".join(observations) or "(아직 관찰 없음)"
        prompt = (
            "너는 데이터 색인 전략가 에이전트다. 데이터를 도구로 조사해 색인 전략을 세운다.\n"
            f"[도구]\n{_TOOLS_DESC}\n\n[지금까지 관찰]\n{hist}\n\n"
            "다음 한 스텝을 정하라. 표형/문서형·수치성·조항구조·규모를 파악할 정보가 더 필요하면 "
            "도구를 호출하고, 충분하면 finish. thought/action/args JSON만 출력."
        )
        try:
            return await self.llm.generate_structured(
                prompt, _STEP_SCHEMA, system_prompt="색인 전략 에이전트. JSON만.",
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[indexing_agent] decide 실패: {e}")
            return {"thought": "폴백", "action": "finish", "args": {}}

    async def _finalize(self, observations: list[str]) -> dict[str, Any]:
        hist = "\n".join(observations) or "(관찰 없음)"
        prompt = (
            "아래 데이터 조사 관찰을 근거로 IndexingPlan(JSON)을 확정하라.\n"
            "- datasource: 표형=custom_csv, 자연어 문서=custom_docs, 혼합=hybrid\n"
            "- search_mode: 정형=keyword, 동의어중요=embedding, 둘다=hybrid\n"
            "- verdict_mode: 값대값=numeric, 텍스트규정 준수=conformance\n"
            "- chunking(문서형): 조항多=article/문단=paragraph, size/overlap\n"
            "- embedding.backend: 대규모=pgvector 아니면 memory · provider: config 우선\n"
            "- column_mapping(표형) · rationale(왜 이렇게 정했는지)\n\n"
            f"[관찰]\n{hist}\n\nIndexingPlan JSON만 출력."
        )
        try:
            return await self.llm.generate_structured(
                prompt, INDEXING_PLAN_SCHEMA, system_prompt="색인 전략가. IndexingPlan JSON만.",
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[indexing_agent] finalize 실패 → 휴리스틱: {e}")
            return {}
