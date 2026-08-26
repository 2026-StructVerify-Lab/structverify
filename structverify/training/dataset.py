"""structverify.training.dataset — 학습 데이터셋 준비 (코어, GPU 불필요).

두 경로:
  · export_dataset(reports)  — 실제 검증 결과(확정 정답) → verdict/schema 예시로 변환
  · build_seed_dataset()     — 시작용 seed 예시(아래 SEED) 를 jsonl로 (도메인 확장의 출발점)

표준 chat 포맷(messages) jsonl → TRL/unsloth/axolotl 어디서든 학습. 우리 방식에 안 가둠.
"""
from __future__ import annotations

import json
from typing import Any, Iterable

from .tasks import build_example

# ── SEED 예시 ────────────────────────────────────────────────────────────────
# StructVerify가 코드로 하드닝한 동작들을 그대로 모델에 각인시키는 실제 예시:
#   · 한국어 큰수 파싱("1,500만"→15,000,000)  · 순매출=net 공식  · 비율/증감율 SQL
#   · 단위 일관성(원시값+기본단위)            · 판정 근거 톤
_SEED_SPECS: list[dict] = [
    # ---- schema: claim → 구조화 추출 (한국어 숫자·단위 파싱 각인) ----
    dict(task="schema", claim_text="2023년 말 기준 당사의 누적 고객 수는 150만 명에 이르렀습니다.",
         output='{"indicator": "누적 고객 수", "value": 1500000, "unit": "명", "time_period": "2023", "population": null}'),
    dict(task="schema", claim_text="누적 주문 건수는 1,500만 건을 돌파하였습니다.",
         output='{"indicator": "누적 주문 건수", "value": 15000000, "unit": "건", "time_period": null, "population": null}'),
    dict(task="schema", claim_text="당사와 거래하는 공급업체는 총 10만 개사입니다.",
         output='{"indicator": "공급업체 수", "value": 100000, "unit": "개", "time_period": null, "population": null}'),
    dict(task="schema", claim_text="누적 총 순매출은 21,791억 달러를 기록했습니다.",
         output='{"indicator": "총 순매출", "value": 21791, "unit": "억 달러", "time_period": null, "population": null}'),
    dict(task="schema", claim_text="건당 평균 주문 금액은 151,121달러입니다.",
         output='{"indicator": "평균 주문 금액", "value": 151121, "unit": "달러", "time_period": null, "population": null}'),
    dict(task="schema", claim_text="1997년 순매출은 3,304억 달러였습니다.",
         output='{"indicator": "순매출", "value": 3304, "unit": "억 달러", "time_period": "1997", "population": null}'),
    dict(task="schema", claim_text="유럽(EUROPE)이 4,369억 달러로 가장 높은 매출을 기록했습니다.",
         output='{"indicator": "지역별 순매출", "value": 4369, "unit": "억 달러", "time_period": null, "population": "유럽"}'),
    dict(task="schema", claim_text="아메리카 권역 순매출은 전체 순매출의 약 20%를 차지합니다.",
         output='{"indicator": "순매출 비율", "value": 20, "unit": "%", "time_period": null, "population": "아메리카"}'),
    dict(task="schema", claim_text="1998년에는 전년 대비 약 41% 감소하였습니다.",
         output='{"indicator": "순매출 증감율", "value": -41, "unit": "%", "time_period": "1998", "population": null}'),
    dict(task="schema", claim_text="쉬었음 청년이 23만 8천명으로 집계됐다.",
         output='{"indicator": "쉬었음 청년 수", "value": 238000, "unit": "명", "time_period": null, "population": "청년"}'),
    dict(task="schema", claim_text="출생아 수는 2만 171명이었다.",
         output='{"indicator": "출생아 수", "value": 20171, "unit": "명", "time_period": null, "population": null}'),
    # ---- sql: 지표 → 집계/파생 SQL (net 공식·최소테이블·비율·증감율 각인) ----
    dict(task="sql", indicator="총 고객수", claim_text="누적 고객 수는 150만 명입니다.",
         schema_hint="CUSTOMER(c_custkey, c_name, c_mktsegment, c_nationkey)",
         output="SELECT COUNT(DISTINCT c_custkey) FROM CUSTOMER"),
    dict(task="sql", indicator="총 순매출(순=할인반영)", claim_text="누적 총 순매출은 21,791억 달러입니다.",
         schema_hint="LINEITEM(l_orderkey, l_extendedprice, l_discount, l_quantity)",
         output="SELECT SUM(l_extendedprice*(1-l_discount)) FROM LINEITEM"),
    dict(task="sql", indicator="1996년 주문 건수", claim_text="1996년 주문 건수는 약 228만 건입니다.",
         schema_hint="ORDERS(o_orderkey, o_orderdate, o_totalprice, o_custkey)",
         output="SELECT COUNT(*) FROM ORDERS WHERE YEAR(o_orderdate)=1996"),
    dict(task="sql", indicator="MACHINERY 세그먼트 고객 수", claim_text="기계 세그먼트 고객은 30만 명입니다.",
         schema_hint="CUSTOMER(c_custkey, c_mktsegment)  ※불필요한 JOIN 금지",
         output="SELECT COUNT(DISTINCT c_custkey) FROM CUSTOMER WHERE c_mktsegment='MACHINERY'"),
    dict(task="sql", indicator="지역별 순매출(유럽)", claim_text="유럽 순매출은 4,369억 달러입니다.",
         schema_hint="LINEITEM·ORDERS·CUSTOMER·NATION·REGION (l_orderkey=o_orderkey, o_custkey=c_custkey, c_nationkey=n_nationkey, n_regionkey=r_regionkey)",
         output=("SELECT SUM(l_extendedprice*(1-l_discount)) FROM LINEITEM "
                 "JOIN ORDERS ON l_orderkey=o_orderkey JOIN CUSTOMER ON o_custkey=c_custkey "
                 "JOIN NATION ON c_nationkey=n_nationkey JOIN REGION ON n_regionkey=r_regionkey "
                 "WHERE r_name='EUROPE'")),
    dict(task="sql", indicator="순매출 비율(아메리카/전체)", claim_text="아메리카는 전체 순매출의 약 20%입니다.",
         schema_hint="LINEITEM·ORDERS·CUSTOMER·NATION·REGION",
         output=("SELECT (SELECT SUM(l_extendedprice*(1-l_discount)) FROM LINEITEM "
                 "JOIN ORDERS ON l_orderkey=o_orderkey JOIN CUSTOMER ON o_custkey=c_custkey "
                 "JOIN NATION ON c_nationkey=n_nationkey JOIN REGION ON n_regionkey=r_regionkey "
                 "WHERE r_name='AMERICA') / (SELECT SUM(l_extendedprice*(1-l_discount)) FROM LINEITEM) * 100")),
    dict(task="sql", indicator="순매출 증감율(1998 vs 1997)", claim_text="1998년은 1997년 대비 약 41% 감소했습니다.",
         schema_hint="LINEITEM·ORDERS (l_orderkey=o_orderkey, o_orderdate)  ※FILTER 금지, 서브쿼리 2개",
         output=("SELECT (a.v - b.v)/b.v*100 FROM "
                 "(SELECT SUM(l_extendedprice*(1-l_discount)) v FROM LINEITEM JOIN ORDERS ON l_orderkey=o_orderkey WHERE YEAR(o_orderdate)=1998) a, "
                 "(SELECT SUM(l_extendedprice*(1-l_discount)) v FROM LINEITEM JOIN ORDERS ON l_orderkey=o_orderkey WHERE YEAR(o_orderdate)=1997) b")),
    # ---- verdict: claim + 근거 → 판정 (허용오차·근거 톤 각인) ----
    dict(task="verdict", claim_text="누적 고객 수는 150만 명입니다.", evidence_value=1500000, evidence_unit="명",
         output='{"verdict": "match", "reason": "주장 150만 명이 공식 수치 1,500,000명과 정확히 일치합니다."}'),
    dict(task="verdict", claim_text="건당 평균 주문 금액은 20만 달러입니다.", evidence_value=145274, evidence_unit="달러",
         output='{"verdict": "mismatch", "reason": "주장 200,000달러는 실제 145,274달러와 약 37.7% 차이로 불일치합니다."}'),
    dict(task="verdict", claim_text="유럽 순매출은 전체의 약 35%를 차지합니다.", evidence_value=20.05, evidence_unit="%",
         output='{"verdict": "mismatch", "reason": "주장 35%는 실제 비율 20.05%와 크게 어긋나 불일치합니다."}'),
    dict(task="verdict", claim_text="1997년 순매출은 3,304억 달러였습니다.", evidence_value=3304, evidence_unit="억 달러",
         output='{"verdict": "match", "reason": "주장 3,304억 달러가 공식 수치와 0.0% 오차로 일치합니다."}'),
    dict(task="verdict", claim_text="1998년 순매출은 3,300억 달러 수준을 유지했습니다.", evidence_value=1937, evidence_unit="억 달러",
         output='{"verdict": "mismatch", "reason": "주장 3,300억 달러는 실제 1,937억 달러와 70% 차이로 불일치합니다."}'),
]


def build_seed_dataset(out: str = "seed_dataset.jsonl") -> int:
    """SEED 예시를 chat 포맷 jsonl로 저장. 반환: 예시 수."""
    rows = [build_example(**spec) for spec in _SEED_SPECS]
    return write_jsonl(rows, out)


def export_dataset(reports: Iterable[Any], out: str = "train.jsonl",
                   include: tuple[str, ...] = ("verdict",)) -> int:
    """실제 검증 결과(Report들) → 학습 예시. 확정된(=사람이 승인한) 결과만 넣는 것을 권장.

    각 Result(claim/verdict/value/unit/reason)를 verdict 태스크 예시로 변환.
    (schema/sql 예시는 파이프라인 중간 산출을 별도 수집해야 하므로 seed/수동 확장 권장.)
    """
    rows: list[dict] = []
    for report in reports:
        for r in report:
            v = str(getattr(r, "verdict", "") or "")
            if v not in ("match", "mismatch", "unverifiable"):
                continue
            if "verdict" in include:
                reason = str(getattr(r, "reason", "") or "")[:200]
                rows.append(build_example(
                    "verdict",
                    claim_text=str(getattr(r, "claim", "") or "").replace("\n", " ").strip(),
                    evidence_value=getattr(r, "value", None),
                    evidence_unit=getattr(r, "unit", "") or "",
                    output=json.dumps({"verdict": v, "reason": reason}, ensure_ascii=False),
                ))
    return write_jsonl(rows, out)


# ── jsonl I/O ────────────────────────────────────────────────────────────────
def write_jsonl(rows: list[dict], path: str) -> int:
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(rows)


def read_jsonl(path: str) -> list[dict]:
    rows: list[dict] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows
