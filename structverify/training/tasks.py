"""structverify.training.tasks — 파인튜닝 대상 태스크 정의 + instruction 템플릿.

StructVerify 검증 파이프라인에서 LLM이 하는 하위 작업 중, *회사 도메인/스키마에 특화*될수록
이득이 큰 3개를 학습 대상으로 잡는다:

  1. schema  — claim 문장 → 구조화 추출 {indicator, value, unit, time_period}
               (회사 용어·표기를 배우면 탐지/스키마 정확도↑)
  2. sql     — 스키마 + claim → 집계/파생 SQL (회사 테이블 스키마를 배우면 SQL 정확도↑)
  3. verdict — claim + 근거값 → 판정(match/mismatch) + 근거 (회사 톤/기준을 배움)

각 예시는 chat 포맷(messages: system/user/assistant)으로 표준화 — TRL/unsloth가
apply_chat_template으로 바로 학습 가능. 백엔드·모델에 안 종속.
"""
from __future__ import annotations

from typing import Any

TASKS = ("schema", "sql", "verdict")

_SYS = {
    "schema": "너는 문서의 수치 주장에서 검증에 필요한 구조를 추출하는 분석기다. JSON만 출력한다.",
    "sql": "너는 회사 데이터베이스로 주장을 검증하는 SQL 분석가다. 읽기전용 단일 SELECT만 출력한다.",
    "verdict": "너는 주장과 근거 데이터를 대조해 사실 여부를 판정하는 검증관이다.",
}


def _schema_user(claim_text: str) -> str:
    return (
        "아래 문장에서 검증 대상 수치를 추출해 JSON으로.\n"
        f'문장: "{claim_text}"\n'
        '{"indicator": "지표명", "value": 숫자, "unit": "단위", "time_period": "시점 또는 null", '
        '"population": "대상/지역 또는 null"}'
    )


def _sql_user(indicator: str, schema_hint: str, claim_text: str, dialect: str = "snowflake") -> str:
    return (
        f"[{dialect}] 아래 지표를 검증할 단일 SELECT 집계 쿼리 하나를 작성.\n"
        f"[스키마]\n{schema_hint}\n"
        f"[검증할 지표] {indicator}\n"
        f'[주장 원문] "{claim_text}"\n'
        "결과는 스칼라 값 1개. 비율/증감율이면 %로 직접 계산."
    )


def _verdict_user(claim_text: str, evidence_value: Any, evidence_unit: str) -> str:
    return (
        "주장과 근거 데이터를 대조해 판정.\n"
        f'주장: "{claim_text}"\n'
        f"근거 데이터: {evidence_value} {evidence_unit}\n"
        '판정(match/mismatch/unverifiable)과 한 줄 근거를 JSON으로: '
        '{"verdict": "...", "reason": "..."}'
    )


def build_example(task: str, **kw: Any) -> dict:
    """(task, 필드) → chat 포맷 학습 예시 dict.

    schema:  claim_text, output(JSON str)
    sql:     indicator, schema_hint, claim_text, output(SQL str), [dialect]
    verdict: claim_text, evidence_value, evidence_unit, output(JSON str)
    """
    if task == "schema":
        user = _schema_user(kw["claim_text"])
    elif task == "sql":
        user = _sql_user(kw["indicator"], kw["schema_hint"], kw["claim_text"],
                         kw.get("dialect", "snowflake"))
    elif task == "verdict":
        user = _verdict_user(kw["claim_text"], kw["evidence_value"], kw["evidence_unit"])
    else:
        raise ValueError(f"미지원 task: {task!r} (schema/sql/verdict 중 하나)")
    return {
        "task": task,
        "messages": [
            {"role": "system", "content": _SYS[task]},
            {"role": "user", "content": user},
            {"role": "assistant", "content": str(kw["output"]).strip()},
        ],
    }
