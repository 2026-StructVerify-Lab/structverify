"""sv_platform.sources_registry — 회사 규정(정답 데이터) 소스 레지스트리 + conformance 검증.

PDF/txt 규정을 structverify.custom_docs 로 색인해 tenant별 등록하고,
검증 시 그 소스로 의미검색 + 준수판정(conformance)을 수행한다.

[범위] Phase 초기 — *인메모리* (서버 재시작 시 재등록 필요). 영속화(pgvector)는 후속.
       KOSIS 수치검증 파이프라인과 분리된 별도 경로. (verdict_mode=conformance)
"""
from __future__ import annotations

import re
import uuid
from typing import Any

from structverify.retrieval.custom_docs_source import CustomDocsDataSource
from structverify.verification.conformance import judge_conformance
from structverify.utils.logger import get_logger

logger = get_logger(__name__)

# source_id → {tenant_id, name, ds(CustomDocsDataSource), chunks, type}
_SOURCES: dict[str, dict[str, Any]] = {}

# 측정 단위가 있는 줄만 검증 항목으로 (성적서 헤더·날짜는 제외).
# 제품안전(㎍/g, mg/kg)·식품(mg, g, kcal, mL)·일반(원, 개, %, 시간 등) 폭넓게.
_UNIT = re.compile(
    r"㎍/?g|μg/?g|mg/?kg|CFU|ppm|㎎|㎍|㎖|℃|kcal|mg|kg|mL|mL당|g당|g\b|%|"
    r"원|개|명|건|시간|일|개월|년|회|㎡|배"
)


async def register_source(
    tenant_id: Any, name: str, path: str, embedding_cfg: dict | None = None,
) -> dict[str, Any]:
    """규정 파일(PDF/txt) → custom_docs 색인 → 등록. source 메타 반환."""
    ds = CustomDocsDataSource(
        docs_path=path, chunk_size=120, embedding=embedding_cfg or {},
    )
    n = await ds.build_index()
    sid = str(uuid.uuid4())
    _SOURCES[sid] = {
        "tenant_id": str(tenant_id), "name": name,
        "ds": ds, "chunks": n, "type": "custom_docs",
    }
    logger.info(f"[sources] 등록 {sid} '{name}' — {n}청크 (tenant={tenant_id})")
    return {"id": sid, "name": name, "type": "custom_docs", "chunks": n, "status": "ready"}


def get_source(source_id: str) -> dict[str, Any] | None:
    return _SOURCES.get(source_id)


def list_sources(tenant_id: Any) -> list[dict[str, Any]]:
    return [
        {"id": sid, "name": s["name"], "type": s["type"],
         "chunks": s["chunks"], "status": "ready"}
        for sid, s in _SOURCES.items() if s["tenant_id"] == str(tenant_id)
    ]


async def run_conformance(source_id: str, doc_text: str, config: dict) -> dict[str, Any]:
    """등록된 규정 소스로 검증 문서를 준수판정. Job.result 로 저장될 dict 반환."""
    s = _SOURCES.get(source_id)
    if s is None:
        return {"error": f"source {source_id} not found", "results": []}
    ds = s["ds"]
    lines = [
        ln.strip() for ln in doc_text.splitlines()
        if ln.strip() and any(c.isdigit() for c in ln) and _UNIT.search(ln)
    ]
    results: list[dict[str, Any]] = []
    for ln in lines:
        cands = await ds.search_catalog(ln, top_k=5)
        arts = []
        for c in cands:
            ev = await ds.fetch_evidence(c["id"])
            if ev and ev.get("text"):
                arts.append(ev["text"])
        r = await judge_conformance(ln, "\n---\n".join(arts), config)
        results.append({
            "claim": ln,
            "verdict": r.get("verdict"),            # compliant / violation / unverifiable
            "article": r.get("applicable_article"),
            "rule_value": r.get("rule_value"),
            "claim_value": r.get("claim_value"),
            "unit": r.get("unit"),
            "explanation": r.get("explanation"),
        })
    violations = sum(1 for x in results if x["verdict"] == "violation")
    return {
        "mode": "conformance",
        "source": s["name"],
        "total": len(results),
        "violations": violations,
        "results": results,
    }
