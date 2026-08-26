"""④ 에이전트 모드 — 큰 규정집에서 스스로 조항 찾기 (ReAct 루프).

실행:  python 04_에이전트_모드.py   → 콘솔에 에이전트 로그가 흐릅니다.
"""
import structverify as sv

# 에이전트 로그를 콘솔 + 파일에 저장
sv.configure_logging("verification.log")

# agent=True → 검색 → 조회 → 판정 → (애매하면) 검색어 재구성 → 재검색 을 스스로 반복
rules = sv.Ruleset.from_file("data/제품안전기준.pdf", provider="upstage", agent=True)

# 까다로운 케이스: 니켈은 제품 종류별로 한도가 다름(눈화장 35 / 색조 30 / 그밖 10)
v = rules.check("눈 화장용 아이섀도의 니켈 함량은 32㎍/g으로 측정되었다")

print()
print("판정 :", v.verdict)          # compliant
print("조항 :", v.article)          # 제4조 (니켈) — 눈화장 35 적용
print("회차 :", v.iterations, "회")  # 에이전트가 몇 번 만에 확정했는지
print("\n→ 검색·판정 과정이 verification.log 에도 남습니다.")
