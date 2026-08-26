"""① 빠른 시작 — 규정 준수 검사 (대표 사용례).

내 규정집(PDF/txt)을 색인하고, 문서가 규정을 지켰는지 True/False로 읽는다.

필요:  pip install structverify   +   UPSTAGE_API_KEY (.env 또는 환경변수)
실행:  python examples/01_quickstart_conformance.py
"""
import structverify as sv

sv.configure_logging(level="WARNING")   # 결과만 보이게

# ── 1) 규정집 색인 — provider만 정하면 끝 (조항 단위 청킹 + 임베딩) ──
rules = sv.Ruleset.from_file("examples/demo/식품영양강조표시기준.txt", provider="upstage")
print(f"색인된 조항: {len(rules)}개")

# ── 2) 문장 하나 검사 → Verdict ──
v = rules.check("이 제품은 나트륨 함량이 100g당 200mg이므로 '低나트륨'으로 표시하였다.")
print("준수 여부 :", v.compliant)          # bool — if 문에 바로 사용
print("적용 조항 :", v.article)
print("기준 vs 주장:", v.rule_value, "vs", v.claim_value, v.unit or "")
print("근거     :", v.reason)

# ── 3) 문서 전체 — 측정값이 있는 줄마다 자동 판정 ──
for r in rules.check_file("examples/demo/영양성분_분석서.txt"):
    if r.is_unverifiable:
        continue
    print(("✓ 준수" if r.compliant else "✗ 위반"), r.article, "—", (r.claim or "")[:40])

# 큰 규정집이면 agent=True — 검색→판정→검색어 재구성→재검색을 스스로 반복(ReAct):
#   rules = sv.Ruleset.from_file("big_rulebook.pdf", provider="upstage", agent=True)
#   v.iterations 로 몇 번 만에 확정했는지 확인 가능
