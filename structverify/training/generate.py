"""structverify.training.generate — 합성 학습 데이터 생성 (증류/부트스트랩).

초기엔 학습 데이터가 없다. 강한 클라우드 모델로 (주장→추출), (주장+근거→판정) 예시를
대량 생성해 작은 로컬 모델에 증류(distill)한다. 회사 지표 목록을 주면 그 도메인에 맞춰 생성.

    from structverify.training import generate_dataset
    n = generate_dataset(llm_config, out="gen.jsonl",
                         indicators=["매출","고객수","평균주문금액", ...], domain="유통", n=80)
"""
from __future__ import annotations

import json
import re
from typing import Any

from .tasks import build_example


def _extract_json_array(text: str) -> list[dict]:
    m = re.search(r"\[[\s\S]*\]", text)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


_SCHEMA_GEN = """너는 학습 데이터 생성기다. {domain} 회사의 수치 주장 문장 {k}개를 만들고,
각 문장에서 검증 대상 수치를 추출한 결과를 함께 제시하라.

다양하게: 지표({inds} 등), 단위(명·건·개·억 달러·%·원), 시점(연도 유/무),
그리고 **한국어 숫자 표기를 반드시 섞어라**(예: "1,500만"=15000000, "23만 8천"=238000, "2조 1,791억").

JSON 배열로만:
[{{"claim": "문장", "extraction": {{"indicator":"지표", "value": 숫자, "unit":"단위",
  "time_period":"시점 또는 null", "population":"대상/지역 또는 null"}}}}, ...]"""

_VERDICT_GEN = """너는 학습 데이터 생성기다. {domain} 회사 맥락의 (주장, 근거 데이터, 판정) 쌍 {k}개.
근거값과 주장이 *일치(match)* 하는 것과 *어긋나는(mismatch)* 것을 대략 반반 섞어라.
근거는 원시값(달러/명/건) 또는 %.

JSON 배열로만:
[{{"claim":"주장 문장", "evidence_value": 숫자, "evidence_unit":"단위",
  "verdict":"match 또는 mismatch", "reason":"한 줄 근거"}}, ...]"""


async def _agen(llm, prompt: str) -> list[dict]:
    try:
        raw = await llm.generate(prompt=prompt, system_prompt="JSON 배열만 출력.", model_tier="light")
    except Exception:  # noqa: BLE001
        return []
    return _extract_json_array(raw)


async def agenerate_dataset(llm_config: dict, out: str = "gen.jsonl", *,
                            indicators: list[str] | None = None, domain: str = "회사",
                            n: int = 80, batch: int = 8) -> int:
    """비동기 생성. schema:verdict ≈ 6:4 비율로 n개 근처까지."""
    from structverify.utils.llm_client import LLMClient
    from .dataset import write_jsonl
    llm = LLMClient(config=llm_config)
    inds = ", ".join((indicators or ["매출", "고객수", "주문건수", "평균주문금액", "순매출", "공급업체수"])[:12])
    rows: list[dict] = []
    n_schema, n_verdict = int(n * 0.6), int(n * 0.4)

    made = 0
    while made < n_schema:
        arr = await _agen(llm, _SCHEMA_GEN.format(domain=domain, k=min(batch, n_schema - made), inds=inds))
        for e in arr:
            ex = e.get("extraction") or {}
            if e.get("claim") and ex.get("indicator") is not None and ex.get("value") is not None:
                rows.append(build_example("schema", claim_text=str(e["claim"]),
                                          output=json.dumps(ex, ensure_ascii=False)))
                made += 1
        if not arr:
            break

    made = 0
    while made < n_verdict:
        arr = await _agen(llm, _VERDICT_GEN.format(domain=domain, k=min(batch, n_verdict - made)))
        for e in arr:
            if e.get("claim") and e.get("verdict") in ("match", "mismatch"):
                rows.append(build_example("verdict", claim_text=str(e["claim"]),
                                          evidence_value=e.get("evidence_value"),
                                          evidence_unit=e.get("evidence_unit", ""),
                                          output=json.dumps({"verdict": e["verdict"],
                                                             "reason": str(e.get("reason", ""))[:200]},
                                                            ensure_ascii=False)))
                made += 1
        if not arr:
            break

    return write_jsonl(rows, out)


def generate_dataset(llm_config: dict, out: str = "gen.jsonl", **kw: Any) -> int:
    """동기 래퍼. 반환: 생성된 예시 수."""
    import asyncio
    return asyncio.run(agenerate_dataset(llm_config, out, **kw))
