"""③ 회사 DB 검증 — 정돈된 표 & 에이전틱 모드.

SQLAlchemy DSN이면 어떤 DB든 연결된다 (sqlite·postgres·mysql·Snowflake).
이 예제는 sqlite 파일을 즉석에서 만들어 셀프컨테인드로 시연한다.

필요:  pip install "structverify[db]"   +   UPSTAGE_API_KEY
실행:  python examples/03_database_agentic.py
"""
import sqlite3

import structverify as sv

sv.configure_logging(level="WARNING")

# ── 0) 시연용 DB 준비 (실전에서는 이미 있는 회사 DB에 연결) ──
db = "examples/_demo_company.db"
con = sqlite3.connect(db)
con.executescript("""
DROP TABLE IF EXISTS kpi;
CREATE TABLE kpi (name TEXT, year INT, value REAL, unit TEXT);
INSERT INTO kpi VALUES
  ('누적 고객 수', 2023, 1500000, '명'),
  ('평균 주문 금액', 2023, 145274, '달러'),
  ('연간 순매출', 2023, 3304, '억 달러');
DROP TABLE IF EXISTS orders;
CREATE TABLE orders (order_id INT, order_date TEXT, amount REAL);
INSERT INTO orders SELECT value, '2023-0' || (value % 9 + 1) || '-01', value * 137.5
  FROM (WITH RECURSIVE n(value) AS (SELECT 1 UNION ALL SELECT value+1 FROM n LIMIT 200) SELECT value FROM n);
""")
con.commit(); con.close()

# ── A) 정돈된 지표 표 — 컬럼 매핑만 주면 끝 ──
tidy = sv.DataSource.db(
    f"sqlite:///{db}", table="kpi",
    columns={"indicator": "name", "time_period": "year", "value": "value", "unit": "unit"},
)
report = sv.verify("2023년 평균 주문 금액은 20만 달러였다.", provider="upstage", data=tidy)
print("[정돈 표] 판정:", report[0].verdict, "— 실제", report[0].value, report[0].unit)

# ── B) 에이전틱 모드 — 원시 트랜잭션 테이블, 지표 정의 없이 ──
#    에이전트가 스키마를 조사해 claim마다 읽기전용 집계 SELECT를 자동 생성한다.
raw = sv.DataSource.db(f"sqlite:///{db}", agentic=True, tables=["orders"])
report = sv.verify("2023년 총 주문 건수는 200건이다.", provider="upstage", data=raw)
print("[에이전틱] 판정:", report[0].verdict, "—", report[0].reason[:70])

# 임베딩 의미검색 제어 (지표가 수백 개 이상일 때):
#   sv.DataSource.db(dsn, table="BIG_KPI", use_embedding="auto", embed_threshold=200)
# Snowflake 예:
#   sv.DataSource.db("snowflake://user:pw@account/DB/SCHEMA?warehouse=WH", table="REPORTING.KPI", ...)
