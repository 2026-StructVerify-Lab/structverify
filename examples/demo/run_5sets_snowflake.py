"""Snowflake 대용량 데이터(정답) × 10페이지 기업 보고서 검증 — 5세트.

준비:
    pip install "structverify[db]" snowflake-sqlalchemy
    export UPSTAGE_API_KEY="up_..."
    export SNOWFLAKE_DSN="snowflake://user:pw@account/SV_DEMO/PUBLIC?warehouse=COMPUTE_WH"

주의(rate limit): 무료/저티어 계정은 아래 THROTTLE를 보수적으로.
    - 여유 있는 계정: min_call_interval_ms=600, max_concurrency=4
    - 저티어 계정   : min_call_interval_ms=3000~4000, max_concurrency=1
"""
import os
import structverify as sv

DSN = os.environ["SNOWFLAKE_DSN"]
THROTTLE = {"min_call_interval_ms": 3000, "max_concurrency": 1}   # 계정 한도에 맞게 조절

SETS = [
    ("무역",   "SALES_KPI",         "연차보고서_2023.pdf"),
    ("리테일", "RETAIL_KPI",        "보고서_리테일.pdf"),
    ("제조",   "MANUFACTURING_KPI", "보고서_제조.pdf"),
    ("금융",   "BANK_KPI",          "보고서_금융.pdf"),
    ("에너지", "ENERGY_KPI",        "보고서_에너지.pdf"),
]

for topic, table, pdf in SETS:
    cfg = sv.build_config(provider="upstage", extra={"llm": THROTTLE})
    cfg["data_sources"] = {"enabled": ["custom_db"], "default_source": "custom_db",
                           "custom_db": {"dsn": DSN, "table": table}}
    report = sv.Verifier(config=cfg).verify_file(pdf)
    print(f"\n[{topic}] 검출 {len(report)} | 일치 {len(report.matches)} · "
          f"불일치 {len(report.mismatches)} · 판단불가 {len(report.unverifiable)}")
    for r in report:
        mark = {"match": "✓", "mismatch": "✗", "unverifiable": "?"}.get(r.verdict, "?")
        print(f"  {mark} {' '.join((r.claim or '').split())[:40]}  → {r.value}")
