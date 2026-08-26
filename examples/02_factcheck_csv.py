"""② 사실 검증 — 회사 CSV를 정답 데이터로.

참조 통계 CSV(지표·연도·값·단위 행)를 정답으로 연결하고, 문서 속 수치 주장을
자동으로 참/거짓 판정한다.

필요:  pip install structverify   +   UPSTAGE_API_KEY
실행:  python examples/02_factcheck_csv.py
"""
import structverify as sv

sv.configure_logging(level="WARNING")

# ── 1) 정답 데이터 연결 + 엔진 준비 (재사용 가능) ──
engine = sv.Verifier(
    provider="upstage",
    data=sv.DataSource.csv("examples/demo/factcheck_public_enterprise.csv"),
)

# ── 2) 텍스트 검증 → Report (주장별 Result의 컬렉션) ──
report = engine.verify(
    "한국전력공사의 2023년 부채비율은 600%에 달했다. "
    "같은 해 임직원 수는 2만 3천여 명이었다."
)

# ── 3) 결과 읽기 ──
print("문서 통과? ", report.ok)            # 거짓(mismatch) 주장이 없으면 True
for r in report:
    print(f"  {r.verdict:13s} {r.claim[:38]}…")
    if r.is_mismatch:
        print(f"    → 실제 값: {r.value} {r.unit or ''} ({r.source}) — {r.reason[:60]}")

print("반박된 주장만:", len(report.mismatches), "건")
print(report.to_dict()["summary"] or "")    # JSON 직렬화도 지원

# 파일 검증은 engine.verify_file("연차보고서.pdf") — PDF/DOCX/txt 지원
# 일회성이면 sv.verify("문장", provider="upstage", data="kpi.csv") 한 줄로도 충분
