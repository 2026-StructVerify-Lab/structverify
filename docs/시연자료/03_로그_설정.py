"""③ 로그 설정 — verification.log 파일로 저장.

실행:  python 03_로그_설정.py   → 끝나면 verification.log 를 열어보세요.
"""
import structverify as sv

# configure_logging 옵션:
#   file    : 로그를 저장할 파일 경로 (없으면 콘솔만)
#   level   : "INFO" | "DEBUG" | "WARNING"
#   verbose : False(기본)면 검증·에이전트 핵심 로그만, True면 내부 상세까지
sv.configure_logging("verification.log", level="INFO", verbose=False)

rules = sv.Ruleset.from_file("data/제품안전기준.pdf", provider="upstage")
v = rules.check("용출 납은 95mg/kg으로 측정되었다")

print("판정:", v.verdict, "|", v.article)
print("\n→ 같은 로그가 verification.log 파일에도 저장되었습니다. 파일을 열어보세요.")
