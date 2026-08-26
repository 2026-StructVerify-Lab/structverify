"""완전 에이전틱 모드 — 원시 테이블을 정답으로, 지표 정의 없이 검증.

정돈된 뷰(TPCH_KPI)를 만들 필요 없이, TPCH 원시 테이블(CUSTOMER/ORDERS/LINEITEM…)을
그대로 연결한다. 에이전트가 스키마를 조사해 claim마다 집계 SQL을 스스로 생성/실행한다.
("총 거래액=SUM(...)" 같은 정의를 사람이 config에 줄 필요 없음.)
"""
import os
import structverify as sv

sv.configure_logging(level="INFO", file=os.environ.get("SV_LOG", "run_tpch_agentic.log"))

# 원시 테이블이 있는 DB/스키마로 바로 연결 (정돈 뷰 없음)
DSN = os.environ["SNOWFLAKE_RAW_DSN"]   # …/SNOWFLAKE_SAMPLE_DATA/TPCH_SF10?...

# agentic=True → 스키마 자동 조사 + text-to-SQL. tables는 조사 범위(선택; 없으면 자동탐색).
data = sv.DataSource.db(
    DSN, agentic=True,
    tables=["CUSTOMER", "ORDERS", "LINEITEM", "SUPPLIER", "NATION", "REGION"],
)

cfg = sv.build_config(provider="upstage", api_key=os.environ["UPSTAGE_API_KEY"],
                      tolerance=2.0, data=data)
cfg["llm"]["max_concurrency"] = 1
cfg["llm"]["min_call_interval_ms"] = 1500

engine = sv.Verifier(config=cfg)
_pdf = os.environ.get("SV_PDF", "docs/테스트자료/reports/글로벌무역상사_연차보고서_2023.pdf")
if os.environ.get("SV_DASHBOARD") == "1":
    with sv.progress_dashboard(open_browser=os.environ.get("SV_OPEN_BROWSER", "1") != "0"):
        report = engine.verify_file(_pdf)
else:
    report = engine.verify_file(_pdf)

print("\n" + "=" * 70)
print(f"검증 소스: {engine.config['data_sources']['enabled']} (에이전틱 text-to-SQL)")
print(f"전체 통과(거짓 없음)?  {report.ok}")
print("=" * 70)
for i, r in enumerate(report, 1):
    mark = {"검증됨": "✅", "불일치": "❌", "판단보류": "⚠️"}.get(str(r.verdict), "•")
    print(f"{mark} [{i}] {r.verdict} | 기준값 {r.value} {r.unit or ''}")
    print(f"     {str(r.claim)[:60]}")
print("=" * 70)
