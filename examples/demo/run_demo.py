"""custom_csv 데이터소스 데모 — "사용자 데이터로 검색·판정" 두 유즈케이스.

  1) 팩트체크    : 정답 = 공식 실제값(공기업 지표)  → 문서 숫자가 실제값과 맞나
  2) 컴플라이언스 : 정답 = 회사 규정 기준값          → 문서 숫자가 규정을 지켰나/위반했나

둘 다 같은 엔진 경로(custom_csv 키워드검색 + 결정론 수치비교)로 처리된다.
임베딩·HCX·DB 불필요 — 순수 CSV.  (LLM 없이 데이터 경로만 시연)

실행:
    cd backend && PYTHONPATH=. python3 examples/demo/run_demo.py

※ CSV의 공기업 수치는 데모용 예시값. 실제는 ALIO(alio.go.kr)·DART 다운로드로 교체.
"""
import asyncio
import os

from structverify.retrieval.custom_csv_source import CustomCSVDataSource

HERE = os.path.dirname(os.path.abspath(__file__))
TOLERANCE_PCT = 1.0  # 일치 허용 오차(%). config.verification.tolerance_percent 대응.


def _verdict(claim_value: float, official: float) -> str:
    """엔진의 결정론 판정 축약: 오차 내면 MATCH, 아니면 MISMATCH."""
    if official == 0:
        return "MATCH" if claim_value == 0 else "MISMATCH"
    diff_pct = abs(claim_value - official) / abs(official) * 100
    return "MATCH" if diff_pct <= TOLERANCE_PCT else "MISMATCH"


async def check(source: CustomCSVDataSource, *, indicator: str, value: float,
                year: str, label_ok: str, label_bad: str) -> None:
    """문서 주장 1건: 검색 → 정답값 조회 → 판정 출력."""
    cands = await source.search_catalog(indicator)
    if not cands:
        print(f"  UNVERIFIABLE | {indicator} {year} — 기준 데이터 없음")
        return
    ev = await source.fetch_evidence(cands[0]["id"], {"time_period": year})
    if not ev:
        print(f"  UNVERIFIABLE | {indicator} {year} — 해당 시점 값 없음")
        return
    official = ev["value"]
    v = _verdict(value, official)
    tag = label_ok if v == "MATCH" else label_bad
    print(f"  {v:9s} | {indicator} {year}: 문서 {value:g}{ev['unit']} "
          f"↔ 기준 {official:g}{ev['unit']}  → {tag}")


async def main() -> None:
    fact = CustomCSVDataSource(csv_path=os.path.join(HERE, "factcheck_public_enterprise.csv"))
    comp = CustomCSVDataSource(csv_path=os.path.join(HERE, "compliance_company_rules.csv"))

    print("\n[1] 팩트체크 — 공기업 지표(정답=공식 실제값)")
    await check(fact, indicator="한국전력공사 부채비율", value=543.1, year="2023",
                label_ok="사실", label_bad="오보")
    await check(fact, indicator="한국전력공사 부채비율", value=480.0, year="2023",
                label_ok="사실", label_bad="오보")           # 공식 543.1 → 오보
    await check(fact, indicator="한국토지주택공사 공공주택 공급실적", value=105000, year="2022",
                label_ok="사실", label_bad="오보")

    print("\n[2] 컴플라이언스 — 회사 규정(정답=규정 기준값)")
    await check(comp, indicator="야근수당 지급률", value=150, year="2026",
                label_ok="규정 준수", label_bad="규정 위반")
    await check(comp, indicator="야근수당 지급률", value=120, year="2026",
                label_ok="규정 준수", label_bad="규정 위반")   # 규정 150% → 위반
    await check(comp, indicator="출장비 일 한도", value=150000, year="2026",
                label_ok="규정 준수", label_bad="규정 위반")   # 규정 10만 → 위반
    await check(comp, indicator="최소 계약기간", value=12, year="2026",
                label_ok="규정 준수", label_bad="규정 위반")
    print()


if __name__ == "__main__":
    asyncio.run(main())
