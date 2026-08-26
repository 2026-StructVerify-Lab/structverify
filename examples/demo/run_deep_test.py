"""검증 심화 테스트 — 캐시 재사용 + 계산 + 문장 간 의존 + 임베딩 검색.

정답: SV_DEMO.PUBLIC.RETAIL_KPI (TPCH_SF100 6억 행 집계, 지표 161개).
지표가 많아(embed_threshold=100) 임베딩 의미검색 경로가 활성화된다.
"""
import os
import structverify as sv

sv.configure_logging(level="INFO", file=os.environ.get("SV_LOG", "run_deep_test.log"))

DSN = os.environ["SNOWFLAKE_DSN"]
data = sv.DataSource.db(
    DSN, table="SV_DEMO.PUBLIC.RETAIL_KPI",
    columns={"indicator": "INDICATOR", "time_period": "YEAR",
             "region": "REGION", "value": "VALUE", "unit": "UNIT"},
)
cfg = sv.build_config(provider="upstage", api_key=os.environ["UPSTAGE_API_KEY"], tolerance=2.0, data=data)
cfg["llm"]["max_concurrency"] = 1
cfg["llm"]["min_call_interval_ms"] = 1500
# 지표 161개 → 임베딩 의미검색 활성화 (기본 임계 200보다 낮춰 트리거)
cfg["data_sources"]["custom_db"]["embed_threshold"] = 100

engine = sv.Verifier(config=cfg)
_open = os.environ.get("SV_OPEN_BROWSER", "1") != "0"
with sv.progress_dashboard(open_browser=_open):
    report = engine.verify_file(os.environ.get("SV_PDF",
        "docs/테스트자료/reports/검증심화_테스트_2023.pdf"))

print(f"\n전체 통과(거짓 없음)? {report.ok}")
for i, r in enumerate(report, 1):
    print(f"  [{i}] {r.verdict} | {r.value} {r.unit or ''} | {str(r.claim)[:50]}")
