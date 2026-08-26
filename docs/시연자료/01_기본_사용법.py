"""① 기본 사용법 — 규정집을 올리고, 검사하고, 결과를 읽는다.

실행:  python 01_기본_사용법.py   (반드시 이 폴더 안에서)
"""
import structverify as sv

# 내부 로그 정리 (로그 설정은 03_로그_설정.py 에서 자세히)
sv.configure_logging(level="WARNING")   # 결과만 보이게 로그 최소화

# ── 1) 규정집(PDF)을 색인 — provider만 정하면 끝 ──
#    내부적으로 조항 단위로 잘라 임베딩해 둡니다(의미 검색용).
rules = sv.Ruleset.from_file("data/제품안전기준.pdf", provider="upstage")
print("색인된 조항 수:", len(rules))

# ── 2) 측정 문장이 규정을 지켰는지 검사 → Verdict 객체 ──
v = rules.check("용출 납은 95mg/kg으로 측정되었다")

# ── 3) 결과는 평범한 파이썬 값 (if 문에 바로 사용) ──
print()
print("준수?      ", v.compliant)     # False
print("위반?      ", v.violated)      # True
print("적용 조항  ", v.article)        # 제9조 (어린이제품 유해원소 용출)
print("기준 vs 측정:", v.rule_value, "vs", v.claim_value, v.unit)   # 90 vs 95 mg/kg
print("근거:", v.reason)

# ※ 포인트: 규정집엔 '총함량 납 300'과 '용출 납 90'이 따로 있는데,
#    '용출'을 알아채고 제9조(90)를 적용 → 단순 키워드 매칭이 아님.

# ── 4) 문서 전체를 한 번에 (측정값이 있는 줄마다 자동 판정) ──
print("\n[ 시험성적서 전체 판정 ]")
for r in rules.check_file("data/시험성적서.txt"):
    if r.verdict == "unverifiable":
        continue
    mark = "위반" if r.violated else "준수"
    print(f"  {mark}  {r.article:24}  기준 {r.rule_value} vs 측정 {r.claim_value} {r.unit or ''}")
