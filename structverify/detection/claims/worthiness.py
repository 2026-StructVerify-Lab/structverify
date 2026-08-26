"""detection/claims/worthiness.py — check-worthiness LLM 판별.

claim_detector.py에서 분리 (로직 move-only).

TODO [김예슬]: 오류 응답 처리 강화 (재시도, score 클램핑)
"""
from __future__ import annotations

from structverify.core.schemas import ClaimType
from structverify.detection.prompts.claim_worthiness import CHECK_WORTHY_PROMPT
from structverify.detection._config import claim_worthy_score_floor, model_tier_for
from structverify.detection.prompts_loader import resolve_step_prompt
from structverify.utils.llm_client import LLMClient
from structverify.utils.logger import get_logger

logger = get_logger(__name__)


# 연결된 소스에 적응하는 check-worthiness 프롬프트 (KOSIS 가정 제거).
# config["_source_profile"] 가 있을 때 사용 — "정부 통계?" 대신 "이 소스로 검증되나?".
_SOURCE_AWARE_PROMPT = """아래 문장이 '연결된 검증 데이터'로 대조 가능한 수치 기반 사실 주장인지 판별하세요.

[연결된 검증 데이터]
{source_desc}
이 데이터가 다루는 지표(일부): {indicators}

[검증 가능 기준 — is_check_worthy=true]
1. 위 데이터의 지표와 관련된, 구체적 수치를 담은 *과거/현재 실측* 사실 주장
   (절대값·비율·증감·금액·개수·수량 등 모두 포함)
2. 단순 일정/발언 소개/감상이 아닌, 수치로 검증 가능한 사실 주장

[검증 불가 기준 — is_check_worthy=false]
- 예보/예상/전망/목표 수치 ("목표 성장률 3%")
- 순위 표현만 ("역대 최대", "1위")
- 단순 발언/의견 ("전문가는 ~라고 말했다")
- 위 데이터가 다루지 않는 주제의 수치

문장: "{sentence}"
중요:
- is_check_worthy=true이면 score는 반드시 0.5 이상
- is_check_worthy=false이면 score는 반드시 0.5 미만
- JSON만 출력. 설명 금지.
JSON:
{{"is_check_worthy": false, "score": 0.0, "claim_type": null}}"""


# 에이전틱(text-to-SQL) 소스용 — 원시 DB라 SQL 집계로 임의 지표를 만들 수 있으므로
# "제안 지표에 없는 주제"라고 쉽게 거부하지 않는다(지역·부문·연도별 분해 등 포함).
_AGENTIC_SOURCE_PROMPT = """아래 문장이 '연결된 원시 데이터베이스'로 SQL 집계를 통해 대조 가능한 수치 기반 사실 주장인지 판별하세요.

[연결된 검증 데이터]
{source_desc}
이 원시 데이터로 SQL 집계(합계·평균·건수, 지역별·부문별·세그먼트별·연도별 분해 등)를 자유롭게 만들 수 있습니다.
참고 지표(일부): {indicators}

[검증 가능 기준 — is_check_worthy=true]
1. 위 데이터의 도메인과 관련된, 구체적 수치를 담은 과거/현재 실측 주장
   (절대값·비율·증감·금액·개수·수량, 그리고 지역별·부문별·연도별 *분해*까지 모두 포함)
2. 숫자를 동반한 비교/순위 주장도 그 숫자가 검증 대상이면 true
   (예: "유럽이 4,369억 달러로 1위" → 4,369억이 검증 대상이므로 true)

[검증 불가 기준 — is_check_worthy=false]
- 예보/예상/전망/목표 수치 ("목표 성장률 3%")
- *숫자 없는* 순수 순위·감상 ("역대 최대", "업계 최고")
- 단순 발언/의견
- 데이터 도메인과 전혀 무관한 주제의 수치

문장: "{sentence}"
중요:
- is_check_worthy=true이면 score는 반드시 0.5 이상
- is_check_worthy=false이면 score는 반드시 0.5 미만
- JSON만 출력. 설명 금지.
JSON:
{{"is_check_worthy": false, "score": 0.0, "claim_type": null}}"""


def _resolve_worthy_prompt(sentence: str, config: dict | None, domain: str | None) -> str:
    """소스 프로파일이 있으면 소스-인지 프롬프트, 없으면 기존(도메인팩) 프롬프트.

    에이전틱 소스면 SQL로 임의 집계가 가능하므로 더 관대한 프롬프트를 쓴다.
    """
    sp = (config or {}).get("_source_profile")
    if sp and sp.get("indicators"):
        _agentic = bool((sp.get("retrieval_plan") or {}).get("agentic"))
        _tmpl = _AGENTIC_SOURCE_PROMPT if _agentic else _SOURCE_AWARE_PROMPT
        return _tmpl.format(
            sentence=sentence,
            source_desc=sp.get("description") or "연결된 회사/사용자 데이터",
            indicators=", ".join(sp["indicators"][:50]),   # headline 지표 포함되게 상한↑
        )
    return resolve_step_prompt(
        CHECK_WORTHY_PROMPT, {"sentence": sentence},
        domain, config, step="claim_worthiness",
    )


async def _check_worthiness(
    llm: LLMClient,
    sentence: str,
    *,
    config: dict | None = None,
    domain: str | None = None,
) -> tuple[float, str | None, ClaimType | None]:
    """
    LLM 기반 check-worthiness 판별 (2차 정밀 판별).
    candidate detection 이후 상위 후보에만 적용.
    """
    try:
        # 연결된 소스가 있으면 소스-인지 프롬프트, 없으면 기존(도메인팩) 프롬프트.
        prompt = _resolve_worthy_prompt(sentence, config, domain)
        r = await llm.generate_json(
            prompt,
            system_prompt="팩트체크 check-worthiness classifier. 반드시 JSON만 출력하세요.",
            model_tier=model_tier_for(config, "claim_worthiness"),
        )

        is_check_worthy = bool(r.get("is_check_worthy", False))
        score = float(r.get("score", 0.0) or 0.0)

        # true인데 score=0으로 오는 문제 방어
        if is_check_worthy and score <= 0.0:
            score = claim_worthy_score_floor(config)

        score = max(0.0, min(score, 1.0))

        if not is_check_worthy:
            return 0.0, None, None
        raw_type = r.get("claim_type")
        canonical = r.get("canonical_type")

        claim_type = raw_type if raw_type and raw_type != "null" else None

        try:
            canonical_type = ClaimType(canonical) if canonical else None
        except ValueError:
            canonical_type = None

        return score, claim_type, canonical_type

    except Exception as e:
        logger.error(f"check-worthiness 실패: {e}")
        return 0.0, None, None
