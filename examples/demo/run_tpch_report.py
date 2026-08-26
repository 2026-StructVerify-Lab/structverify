"""공개 회사 데이터(Snowflake TPCH, 6천만 행)를 '정답'으로 연차보고서 PDF를 검증.

정답 = SV_DEMO.PUBLIC.TPCH_KPI (뷰) — TPCH 원장 6천만 행을 SUM/COUNT 실집계.
검증대상 = 글로벌무역상사_연차보고서_2023.pdf (오류 3개 심음).
"""
import os
import structverify as sv

# ── 로그: INFO 전부를 파일로, 콘솔은 WARNING ──
sv.configure_logging(level="INFO", file=os.environ.get("SV_LOG", "run_tpch_report.log"))

DSN = os.environ["SNOWFLAKE_DSN"]

# 정답 데이터: 실데이터 집계 뷰 (indicator/year/region/value/unit)
data = sv.DataSource.db(
    DSN,
    table="SV_DEMO.PUBLIC.TPCH_KPI",
    columns={"indicator": "INDICATOR", "time_period": "YEAR",
             "region": "REGION", "value": "VALUE", "unit": "UNIT"},
)

# rate limit 대비: 동시요청 1, 호출간격 넉넉히
cfg = sv.build_config(provider="upstage", api_key=os.environ["UPSTAGE_API_KEY"],
                      tolerance=2.0, data=data)
cfg["llm"]["max_concurrency"] = 1
cfg["llm"]["min_call_interval_ms"] = 1500

engine = sv.Verifier(config=cfg)
report = engine.verify_file(os.environ.get("SV_PDF",
    "docs/테스트자료/reports/글로벌무역상사_연차보고서_2023.pdf"))

print("\n" + "=" * 70)
print(f"검증 소스: {engine.config['data_sources']['enabled']}")
print(f"전체 통과(거짓 없음)?  {report.ok}")
print("=" * 70)
for i, r in enumerate(report, 1):
    mark = {"검증됨": "✅", "불일치": "❌", "판단보류": "⚠️"}.get(str(r.verdict), "•")
    print(f"{mark} [{i}] {r.verdict}")
    print(f"     주장: {r.claim}")
    print(f"     기준값: {r.value} {r.unit or ''}   근거: {r.reason}")
print("=" * 70)
