"""Snowflake DB를 '정답 데이터'로 사용하는 예시.

StructVerify의 custom_db 커넥터는 SQLAlchemy DSN 하나로 어떤 SQL DB든 붙습니다.
Snowflake도 동일 — 아래 DSN만 채우면 됩니다.

──────────────────────────────────────────────────────────────
준비 (1회):
    pip install "structverify[db]" snowflake-sqlalchemy
    export UPSTAGE_API_KEY="up_..."          # 판정용 LLM
    export SNOWFLAKE_DSN="snowflake://<user>:<password>@<account>/<DB>/<SCHEMA>?warehouse=<WH>&role=<ROLE>"
      예) snowflake://yeseul:pw@ab12345.ap-northeast-2.aws/MY_DB/PUBLIC?warehouse=COMPUTE_WH

실행:
    python run_snowflake_db.py
──────────────────────────────────────────────────────────────

핵심: 검증 기준이 될 테이블은 (지표, 연도, 지역, 값, 단위) 형태면 됩니다.
    - 이미 그런 테이블이 있으면 TABLE 에 이름만.
    - 공개 데이터(예: Snowflake Marketplace의 경제지표 등)를 쓰려면
      QUERY 에 SELECT 로 그 형태(indicator/year/region/value/unit)로 맞춰 주세요.
"""
import os
import structverify as sv

sv.configure_logging(level="WARNING")

DSN = os.environ["SNOWFLAKE_DSN"]           # 위에서 export 한 값

# ── 방법 A: 이미 (indicator,year,region,value,unit) 형태의 테이블이 있으면 ──
TABLE = "REFERENCE_VALUES"                   # ← 본인 테이블명 (DB.SCHEMA.TABLE 도 가능)
COLUMNS = {                                  # 실제 컬럼명에 맞게 매핑 (Snowflake는 대문자)
    "indicator": "INDICATOR",
    "time_period": "YEAR",
    "region": "REGION",
    "value": "VALUE",
    "unit": "UNIT",
}

data = sv.DataSource.db(DSN, table=TABLE, columns=COLUMNS)

# ── 방법 B (공개 데이터 등): SELECT 로 원하는 형태로 빚어서 넘기기 ──
# QUERY = '''
#   SELECT variable_name AS INDICATOR, YEAR(date) AS YEAR,
#          'US' AS REGION, value AS VALUE, unit AS UNIT
#   FROM CYBERSYN.ECONOMIC_TIMESERIES        -- (Marketplace 데이터 예시)
#   WHERE variable_name = 'Real GDP'
# '''
# data = sv.DataSource.db(DSN, query=QUERY, columns=COLUMNS)

# ── 검증 ──
engine = sv.Verifier(provider="upstage", data=data)
report = engine.verify(
    # ↓ 검증할 문장 — 본인 데이터에 맞게 바꾸세요
    "한국전력공사의 2023년 부채비율은 600%에 달했다."
)

print("data_sources:", engine.config["data_sources"]["enabled"])
print("거짓 주장 없음?", report.ok)
for r in report:
    print(f"  {r.verdict}  | 주장과 대조한 기준값: {r.value} {r.unit or ''}")
    print(f"    근거: {r.reason}")
