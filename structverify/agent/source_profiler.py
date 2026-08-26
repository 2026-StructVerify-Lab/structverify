"""structverify.agent.source_profiler — 연결된 데이터소스의 '검증 프로파일' 생성.

목적: 탐지·스키마 파이프라인이 KOSIS를 가정하지 않고, *연결된 소스*로 검증
가능한 것을 기준으로 삼게 한다.

에이전트 관점:
  · inspect  — 소스를 조회해 지표/단위/샘플을 수집 (도구)
  · reason   — LLM이 도메인·검증 범위를 요약
  · remember — SourceProfile(의미기억)로 캐시 → 탐지 프롬프트에 주입

메모리 구조: SourceProfile 은 소스당 1회 만들어 캐시하는 *semantic memory*.
(같은 소스로 여러 문서를 검증해도 재생성 안 함.)
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any

from structverify.utils.logger import get_logger

logger = get_logger(__name__)


# 지표가 이보다 많으면 "방대"로 보고 임베딩+랭커 전략을 쓴다. (KOSIS 26만 표 = 방대)
_LARGE_THRESHOLD = 200


@dataclass
class SourceProfile:
    """연결된 데이터소스가 '무엇을 검증할 수 있는지'에 대한 의미기억."""
    source_name: str
    domain: str = ""                       # 추론된 도메인 (예: 'corporate_finance')
    description: str = ""                   # 이 데이터가 다루는 것 한 문장
    indicators: list[str] = field(default_factory=list)   # 검증 가능한 지표들
    units: list[str] = field(default_factory=list)
    samples: list[str] = field(default_factory=list)       # 예시 사실 몇 개
    # ★ 검색 전략 — 프로파일러가 데이터 규모를 보고 결정 (소스 이름 분기 대체).
    #   {scale, indicator_count, method: keyword|embedding, use_ranker: bool, ranker_context}
    retrieval_plan: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def is_empty(self) -> bool:
        return not self.indicators


def _decide_plan(indicators: list[str], domain: str, description: str) -> dict[str, Any]:
    """데이터 특성을 보고 검색 전략을 정한다.

    규모-적응은 *검색 방식*에만 적용:
      작음  → 키워드 매칭 (후보가 적어 임베딩 비용 회피).
      방대  → 임베딩 의미검색 (KOSIS 26만 표처럼 키워드로 못 좁힘).

    판별(랭커)은 *규모와 무관하게 항상 ON* — KOSIS 수준의 자동 disambiguation.
    소규모라도 "총 주문건수 vs 연간 주문건수", "특수의료장비 vs 의료장비"처럼
    claim에 맞는 표를 고르는 모호성은 늘 존재한다. 후보가 2개 이상이면 LLM 랭커가
    claim(지표·시점·대상)에 가장 맞는 표를 고른다. (후보 1개면 호출자가 스킵.)
    """
    n = len(indicators)
    large = n > _LARGE_THRESHOLD
    ctx = f"{domain}: {description}".strip(" :") if (domain or description) else ""
    return {
        "indicator_count": n,
        "scale": "large" if large else "small",
        "method": "embedding" if large else "keyword",
        "use_ranker": n > 1,   # 후보 판별이 필요할 수 있으면 항상 (KOSIS 파리티)
        "ranker_context": ctx[:200],
    }


# 소스명 → SourceProfile (프로세스 캐시). 같은 소스 재프로파일 방지.
_CACHE: dict[str, SourceProfile] = {}


def _inspect_tabular(ds: Any) -> tuple[list[str], list[str], list[str]]:
    """csv/db 소스에서 (지표목록, 단위목록, 샘플문장). _read_rows 를 쓰는 소스용."""
    rows = ds._read_rows()
    cm = getattr(ds, "column_mapping", {})
    ind_c, unit_c, val_c = cm.get("indicator", "indicator"), cm.get("unit", "unit"), cm.get("value", "value")
    inds, units, samples = [], [], []
    seen_i, seen_u = set(), set()
    for r in rows:
        i = (r.get(ind_c) or "").strip()
        if i and i not in seen_i:
            seen_i.add(i); inds.append(i)
        u = (r.get(unit_c) or "").strip()
        if u and u not in seen_u:
            seen_u.add(u); units.append(u)
    for r in rows[:6]:
        i, v, u = (r.get(ind_c) or ""), (r.get(val_c) or ""), (r.get(unit_c) or "")
        if i:
            samples.append(f"{i} = {v}{u}")
    # 지표가 많은 소스(예: 부품유형 150+)에서 프로파일 상한에 잘려 'headline' 지표
    # (총/지역/연간/평균 등)가 빠지는 문제 방지 — 짧고 일반적인 이름을 앞으로 정렬.
    # (짧은 지표명 = 대개 종합/대표 지표; 긴 이름 = 세부 카테고리.)
    inds.sort(key=lambda s: (len(s), s))
    return inds, units, samples


def _inspect_docs(ds: Any) -> tuple[list[str], list[str], list[str]]:
    """custom_docs 소스에서 조각 미리보기 → 주제(지표 대용)."""
    chunks = getattr(ds, "_chunks", None) or getattr(ds, "chunks", None) or []
    previews = []
    for ch in list(chunks)[:8]:
        txt = ch if isinstance(ch, str) else (ch.get("text", "") if isinstance(ch, dict) else "")
        txt = " ".join(str(txt).split())[:60]
        if txt:
            previews.append(txt)
    return previews, [], previews


_PROFILE_PROMPT = """아래는 사실 검증의 '정답 기준'으로 쓸 데이터 소스의 내용이다.
이 소스로 어떤 주장을 검증할 수 있는지 파악하라.

[소스에 있는 지표/항목]
{indicators}

[단위]
{units}

[샘플]
{samples}

JSON으로만 답하라:
{{"domain": "이 데이터의 도메인 한 단어(영문 스네이크, 예: corporate_finance)",
  "description": "이 데이터가 다루는 내용을 한 문장으로"}}"""


async def profile_source(
    ds: Any,
    source_name: str,
    config: dict | None = None,
    *,
    max_indicators: int = 60,
) -> SourceProfile:
    """데이터소스를 프로파일링해 SourceProfile 반환 (캐시)."""
    # 캐시 키: 소스명 + 실제 데이터 식별자(테이블/경로) — 같은 custom_db라도 테이블이
    # 다르면 다른 프로파일이어야 한다.
    _ident = (
        getattr(ds, "table", None) or getattr(ds, "query", None)
        or getattr(ds, "csv_path", None) or getattr(ds, "docs_path", None)
        or (",".join(getattr(ds, "tables", []) or []) if getattr(ds, "agentic", False) else "")
        or ""
    )
    cache_key = f"{source_name}:{_ident}"
    if cache_key in _CACHE:
        return _CACHE[cache_key]

    # ── 에이전틱(text-to-SQL) 소스: 스키마 조사 → LLM이 지표 후보 제안 ──
    if getattr(ds, "agentic", False) and hasattr(ds, "propose_metrics"):
        try:
            meta = await ds.propose_metrics(config)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[source-profiler] propose_metrics 실패({source_name}): {e}")
            meta = {}
        profile = SourceProfile(
            source_name=source_name,
            domain=str(meta.get("domain", "") or ""),
            description=str(meta.get("description", "") or ""),
            indicators=list(meta.get("indicators", []) or [])[:max_indicators],
            units=list(meta.get("units", []) or [])[:20],
            samples=list(meta.get("samples", []) or [])[:6],
        )
        if profile.indicators:
            profile.retrieval_plan = _decide_plan(
                profile.indicators, profile.domain, profile.description,
            )
            profile.retrieval_plan["agentic"] = True  # SQL로 임의 집계 가능 → worthiness 관대
            logger.info(
                f"[source-profiler] {source_name}(에이전틱): domain={profile.domain!r} "
                f"제안지표 {len(profile.indicators)}개 · text-to-SQL 모드"
            )
        else:
            logger.info(f"[source-profiler] {source_name}(에이전틱): 지표 제안 없음")
        _CACHE[cache_key] = profile
        return profile

    # ── inspect ──
    try:
        if hasattr(ds, "_read_rows"):
            inds, units, samples = _inspect_tabular(ds)
        else:
            inds, units, samples = _inspect_docs(ds)
    except Exception as e:  # noqa: BLE001 — 프로파일 실패는 빈 프로파일로(파이프라인 보호)
        logger.warning(f"[source-profiler] inspect 실패({source_name}): {e}")
        inds = units = samples = []

    profile = SourceProfile(
        source_name=source_name,
        indicators=inds[:max_indicators],
        units=units[:20],
        samples=samples[:6],
    )
    if not inds:
        logger.info(f"[source-profiler] {source_name}: 지표 없음 — 빈 프로파일")
        _CACHE[cache_key] = profile
        return profile

    # ── reason (LLM 요약) ──
    try:
        from structverify.utils.llm_client import LLMClient
        llm = LLMClient(config=(config or {}).get("llm", {}))
        out = await llm.generate_json_light(_PROFILE_PROMPT.format(
            indicators="\n".join(f"- {i}" for i in inds[:40]),
            units=", ".join(units[:20]) or "(미상)",
            samples="\n".join(samples) or "(없음)",
        ))
        profile.domain = str((out or {}).get("domain", "") or "").strip()
        profile.description = str((out or {}).get("description", "") or "").strip()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[source-profiler] reason 실패({source_name}): {e}")

    # ★ 규모 보고 검색 전략 결정 (키워드 vs 임베딩+랭커)
    profile.retrieval_plan = _decide_plan(
        profile.indicators, profile.domain, profile.description,
    )

    logger.info(
        f"[source-profiler] {source_name} 프로파일: domain={profile.domain!r} "
        f"지표 {len(profile.indicators)}개 · 전략={profile.retrieval_plan['method']}"
        f"(랭커 {'ON' if profile.retrieval_plan['use_ranker'] else 'OFF'})"
    )
    _CACHE[cache_key] = profile
    return profile


def clear_cache() -> None:
    _CACHE.clear()
