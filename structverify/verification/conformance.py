"""structverify.verification.conformance — 문서형 준수판정 (P3).

수치비교(decide_verdict)가 아니라, **검색된 규정 조항 텍스트**에 대해 신청/주장이
준수하는지 판정한다. (custom_docs verdict_mode="conformance"에서 사용)

신뢰성 설계(§7c):
  · LLM은 *추출만* — 적용 조항 + 기준값(rule_value) + 측정값(claim_value) + 비교방향(comparison).
  · **verdict는 코드가 결정론적으로 계산** (LLM verdict 필드의 근거-결론 불일치 제거).
  · 빈/무효 응답이면 재시도.
원칙: 근거 없으면 unverifiable(환각 방지).
계획: docs/indexing-agent-plan.md §4
"""
from __future__ import annotations

import asyncio
from collections import Counter
from typing import Any

from structverify.utils.llm_client import LLMClient
from structverify.utils.logger import get_logger

logger = get_logger(__name__)

CONFORMANCE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "applicable_article": {"type": ["string", "null"]},   # 적용한 조항(단위·대상 맞는 것)
        "rule_value": {"type": ["number", "null"]},           # 기준값(한도)
        "claim_value": {"type": ["number", "null"]},          # 측정/신청값
        "unit": {"type": ["string", "null"]},
        # 조항이 규정한 기준의 성격 (측정 결과가 아니라 *규정 자체*의 방향)
        "rule_type": {"type": "string", "enum": ["max", "min", "exact", "none"]},
        "explanation": {"type": "string"},
    },
    "required": ["rule_type", "explanation"],
}

_PROMPT = """너는 규정 준수 검사관이다. [측정/신청]을 [관련 규정 조항]과 대조해 아래를 추출하라.

[관련 규정 조항] (여러 개면 측정 단위·제품 종류에 맞는 것 하나 선택)
{article}

[측정/신청]
{claim}

추출 항목:
- applicable_article: 적용한 조항. ㎍/g 측정은 mg/kg 조항과 매칭하지 말 것.
- **같은 원소라도 기준이 여러 개면 측정 '유형'에 맞는 것을 골라라.** [측정]에 "총함량"이면
  총함량 허용치를, "용출"이면 용출 허용치를 rule_value로 사용. (예: 총 납 300mg/kg vs 용출 납 90mg/kg
  은 서로 다른 기준 — 총함량 측정에 90을 쓰면 오답)
- rule_value: 그 조항의 기준값(숫자만) / claim_value: 측정·신청값(숫자만) / unit: 단위
- rule_type: **조항(규정) 자체**가 '~이하 한도'면 max, '~이상 최소'면 min, '일치'면 exact, 맞는 조항 없으면 none
  (주의: 측정값이 기준보다 큰지 작은지가 아니라, *규정이 상한/하한 중 무엇인지* 를 넣어라)
- explanation: 어느 조항의 무엇을 근거로 하는지 1~2문장

* rule_value와 claim_value는 **같은 단위**로 맞춰서 숫자만. 맞는 조항 없으면 rule_type=none.
JSON만 출력."""


def _compute_verdict(rule: Any, claim: Any, rule_type: str) -> str:
    """추출된 값 + 규정 성격(max/min/exact)으로 verdict 결정 (LLM verdict 신뢰 안 함).

    max=상한(이하): 측정 ≤ 기준이면 적합 · min=하한(이상): 측정 ≥ 기준이면 적합.
    """
    if rule is None or claim is None or rule_type in (None, "none"):
        return "unverifiable"
    try:
        r, c = float(rule), float(claim)
    except (TypeError, ValueError):
        return "unverifiable"
    ok = {"max": c <= r, "min": c >= r, "exact": c == r}.get(rule_type)
    if ok is None:
        return "unverifiable"
    return "compliant" if ok else "violation"


async def _one_judgment(llm: LLMClient, claim_text: str, article_text: str) -> dict[str, Any]:
    try:
        res = await llm.generate_structured(
            _PROMPT.format(article=article_text, claim=claim_text),
            CONFORMANCE_SCHEMA,
            system_prompt="규정 준수 검사관. 반드시 JSON만 출력.",
        )
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[conformance] 판정 시도 실패: {e}")
        res = {}
    if not isinstance(res, dict):
        res = {}
    res["verdict"] = _compute_verdict(res.get("rule_value"), res.get("claim_value"),
                                      res.get("rule_type", "none"))
    return res


async def judge_conformance(
    claim_text: str,
    article_text: str,
    config: dict[str, Any] | None = None,
    *,
    votes: int = 3,
) -> dict[str, Any]:
    """(측정/신청, 규정 조항) → 준수판정. verdict는 코드가 결정론 계산 + self-consistency 투표(§7c).

    solar 모델 변동성(빈 응답·오판) 대응: votes회 *병렬* 판정 후 다수결.
    (병렬이라 지연은 1회 호출 수준)
    """
    llm = LLMClient(config=(config or {}).get("llm", {}))
    results = await asyncio.gather(
        *[_one_judgment(llm, claim_text, article_text) for _ in range(max(1, votes))]
    )
    # 확정 판정(compliant/violation) 중 다수결. 없으면 unverifiable.
    concrete = [r for r in results if r.get("verdict") in ("compliant", "violation")]
    if concrete:
        winner = Counter(r["verdict"] for r in concrete).most_common(1)[0][0]
        best = next(r for r in concrete if r["verdict"] == winner)
        logger.info(f"[conformance] 투표 {Counter(r['verdict'] for r in results)} → {winner}")
        return best
    return results[0] if results else {"verdict": "unverifiable", "explanation": ""}
