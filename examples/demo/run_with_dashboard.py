"""진행상황 로컬 대시보드 + 터미널 진행바와 함께 검증.

    with sv.progress_dashboard():          # → http://localhost:8765 자동 오픈
        report = engine.verify_file("report.pdf")

로컬 웹페이지(sv_platform 스타일) + 터미널 라이브 진행바 + 터미널 로그 + 로그파일 동시.
"""
import os
import structverify as sv

sv.configure_logging(level="INFO", file=os.environ.get("SV_LOG", "run_dashboard.log"))

DSN = os.environ["SNOWFLAKE_DSN"]
data = sv.DataSource.db(
    DSN, table="SV_DEMO.PUBLIC.TPCH_KPI",
    columns={"indicator": "INDICATOR", "time_period": "YEAR",
             "region": "REGION", "value": "VALUE", "unit": "UNIT"},
)
cfg = sv.build_config(provider="upstage", api_key=os.environ["UPSTAGE_API_KEY"], tolerance=2.0, data=data)
cfg["llm"]["max_concurrency"] = 1
cfg["llm"]["min_call_interval_ms"] = 1500

engine = sv.Verifier(config=cfg)

_open = os.environ.get("SV_OPEN_BROWSER", "1") != "0"
with sv.progress_dashboard(open_browser=_open):     # ← 로컬 페이지 + 터미널 진행바
    report = engine.verify_file(os.environ.get("SV_PDF",
        "docs/테스트자료/reports/글로벌무역상사_연차보고서_2023.pdf"))

print(f"\n전체 통과(거짓 없음)? {report.ok}")
