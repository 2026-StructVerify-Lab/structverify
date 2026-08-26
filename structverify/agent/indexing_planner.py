"""structverify.agent.indexing_planner — 색인 전략 에이전트 (P1).

데이터셋 샘플 + 유저 config 를 분석해 **IndexingPlan**(색인·검색·판정 전략) 초안을 만든다.
사람이 keyword/semantic/chunk/provider/verdict를 손으로 고르지 않고, 에이전트가 결정.

흐름: 데이터 로드/통계(휴리스틱) → LLM 구조화 판단 → IndexingPlan + rationale.
계획: docs/indexing-agent-plan.md
"""
from __future__ import annotations

import csv
import io
import os
import re
from typing import Any

from structverify.utils.llm_client import LLMClient
from structverify.utils.logger import get_logger

logger = get_logger(__name__)

# 에이전트가 채우는 색인 전략 스키마 (generate_structured 강제)
INDEXING_PLAN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "datasource": {"type": "string", "enum": ["custom_csv", "custom_docs", "hybrid"]},
        "search_mode": {"type": "string", "enum": ["keyword", "embedding", "hybrid"]},
        "verdict_mode": {"type": "string", "enum": ["numeric", "conformance"]},
        "chunking": {
            "type": "object",
            "properties": {
                "strategy": {"type": "string", "enum": ["article", "paragraph", "fixed", "none"]},
                "size": {"type": "integer"},
                "overlap": {"type": "integer"},
            },
        },
        "embedding": {
            "type": "object",
            "properties": {
                "provider": {"type": "string"},
                "backend": {"type": "string", "enum": ["memory", "pgvector"]},
            },
        },
        "column_mapping": {"type": "object"},
        "rationale": {"type": "string"},
    },
    "required": ["datasource", "search_mode", "verdict_mode", "rationale"],
}

_PGVECTOR_ROW_THRESHOLD = 20000   # 이상이면 pgvector 권장
_ARTICLE_RE = re.compile(r"제?\s*\d+\s*조")
_LIMIT_KW = ("한도", "이하", "이상", "초과", "미만", "기준", "상한", "최대", "최소")


def _analyze_source(source: str) -> dict[str, Any]:
    """데이터 샘플 + 휴리스틱 통계. source = 파일 경로 또는 원시 텍스트."""
    from structverify.retrieval.chunking import read_document
    is_path = isinstance(source, str) and os.path.exists(source)
    ext = os.path.splitext(source)[1].lower() if is_path else ""
    text = read_document(source) if is_path else (source or "")   # .pdf 추출 포함

    stats: dict[str, Any] = {"ext": ext, "char_count": len(text)}

    # CSV 판별 (확장자 또는 헤더에 콤마 다수)
    first_line = text.splitlines()[0] if text.splitlines() else ""
    looks_csv = ext == ".csv" or (first_line.count(",") >= 1 and ext in ("", ".csv"))
    stats["is_tabular"] = looks_csv

    if looks_csv:
        rows = list(csv.reader(io.StringIO(text)))
        header = rows[0] if rows else []
        body = rows[1:]
        stats["columns"] = header
        stats["row_count"] = len(body)
        stats["sample_rows"] = body[:5]
        # 수치 컬럼 비율
        num_cells = tot = 0
        for r in body[:50]:
            for c in r:
                tot += 1
                try:
                    float(str(c).replace(",", ""))
                    num_cells += 1
                except ValueError:
                    pass
        stats["numeric_density"] = round(num_cells / tot, 2) if tot else 0.0
        stats["has_operator_col"] = any("operator" in (h or "").lower() for h in header)
    else:
        stats["article_markers"] = len(_ARTICLE_RE.findall(text))
        stats["sample_text"] = text[:1200]

    stats["limit_keyword_hits"] = sum(text.count(k) for k in _LIMIT_KW)
    return stats


def _build_prompt(stats: dict[str, Any], config: dict[str, Any]) -> str:
    emb_provider = ((config or {}).get("embedding") or {}).get("provider") \
        or ((config or {}).get("llm") or {}).get("provider") or "(미지정)"
    domain = ((config or {}).get("domain") or {}).get("description") or "(미지정)"
    return (
        "너는 데이터 색인 전략가다. 아래 데이터셋 통계와 유저 config를 보고, 이 데이터를 어떻게 "
        "색인·검색·판정할지 IndexingPlan(JSON)으로 정하라.\n\n"
        "[결정 기준]\n"
        "- datasource: 정형 표(컬럼·값)면 custom_csv, 자연어 문서(조항·문단)면 custom_docs, 섞이면 hybrid\n"
        "- search_mode: 지표 표기가 코드/정형이면 keyword, 동의어·의역 매칭이 중요하면 embedding, 둘 다면 hybrid\n"
        "- verdict_mode: 값 대 값 수치비교가 되면 numeric, 텍스트 규정에 대한 준수여부면 conformance\n"
        "- chunking(문서형만): 조항 마커 많으면 article, 문단 위주면 paragraph, 아니면 fixed\n"
        "- embedding.backend: 행/청크가 매우 많으면(수만+) pgvector, 아니면 memory\n"
        "- embedding.provider: 유저 config provider 우선\n"
        "- column_mapping(표형): 컬럼→ indicator/value/unit/time/region/operator 매핑\n"
        "- rationale: 왜 이렇게 정했는지 한국어로 2~3문장\n\n"
        f"[데이터 통계]\n{stats}\n\n"
        f"[유저 config] embedding/llm provider={emb_provider}, domain={domain}\n\n"
        "IndexingPlan JSON만 출력."
    )


async def plan_indexing(source: str, config: dict[str, Any] | None = None) -> dict[str, Any]:
    """데이터셋(source: 경로 또는 텍스트) + config → IndexingPlan(dict).

    항상 초안을 만든다(유저가 이후 검토·확정). LLM 실패 시 휴리스틱 폴백.
    """
    config = config or {}
    stats = _analyze_source(source)
    llm = LLMClient(config=config.get("llm", {}))

    try:
        plan = await llm.generate_structured(
            _build_prompt(stats, config),
            INDEXING_PLAN_SCHEMA,
            system_prompt="데이터 색인 전략가. 반드시 IndexingPlan JSON만 출력.",
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[indexing_planner] LLM 실패 → 휴리스틱 폴백: {e}")
        plan = {}

    plan = _apply_heuristic_guards(plan, stats, config)
    logger.info(
        f"[indexing_planner] datasource={plan.get('datasource')} "
        f"search={plan.get('search_mode')} verdict={plan.get('verdict_mode')}"
    )
    return plan


def _apply_heuristic_guards(plan: dict[str, Any], stats: dict[str, Any],
                            config: dict[str, Any]) -> dict[str, Any]:
    """LLM 결과에 명백한 휴리스틱 보정 (빈 값 채우기·규모/provider 강제)."""
    plan = dict(plan or {})
    # 형태
    if not plan.get("datasource"):
        plan["datasource"] = "custom_csv" if stats.get("is_tabular") else "custom_docs"
    # verdict: operator 컬럼 or 수치밀도 높으면 numeric
    if not plan.get("verdict_mode"):
        plan["verdict_mode"] = "numeric" if stats.get("is_tabular") else "conformance"
    # search_mode 기본
    if not plan.get("search_mode"):
        plan["search_mode"] = "keyword" if stats.get("is_tabular") else "embedding"
    # 규모 → backend
    n = stats.get("row_count") or stats.get("article_markers") or 0
    emb = dict(plan.get("embedding") or {})
    if not emb.get("backend"):
        emb["backend"] = "pgvector" if n >= _PGVECTOR_ROW_THRESHOLD else "memory"
    # provider: config 우선
    cfg_provider = ((config.get("embedding") or {}).get("provider")
                    or (config.get("llm") or {}).get("provider"))
    if cfg_provider:
        emb["provider"] = cfg_provider
    plan["embedding"] = emb
    return plan
