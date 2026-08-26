"""④ 설정·로깅·진행상황 — 운영에서 쓰는 손잡이들.

필요:  pip install structverify   +   UPSTAGE_API_KEY
실행:  python examples/04_config_logging_progress.py
"""
import structverify as sv

# ── 1) 로깅 — 콘솔 + 파일, verbose로 상세도 제어 ──
sv.configure_logging("verification.log", level="INFO", verbose=False)

# ── 2) config를 미리 만들어 재사용 — 세부 키는 dict로 직접 조정 ──
cfg = sv.build_config(
    provider="upstage",              # upstage | openai | gemini | hcx
    tolerance=2.0,                   # 수치 허용오차(%) — verification.tolerance_percent
    data="examples/demo/factcheck_public_enterprise.csv",
)
cfg["llm"]["max_concurrency"] = 2          # 429(rate limit) 나면 낮추기
cfg["llm"]["min_call_interval_ms"] = 800   # 호출 간 간격(ms)도 함께
cfg["agent"]["loop"]["max_iterations"] = 6 # claim당 에이전트 반복 상한

engine = sv.Verifier(config=cfg)

# ── 3) 진행상황 — 로컬 웹 대시보드 + 터미널 진행바 ──
#    환경변수로도 제어: SV_PROGRESS=off|terminal|web (인자보다 우선)
with sv.progress_dashboard(web=False):      # 터미널만. 웹까지: sv.progress_dashboard()
    report = engine.verify("한국전력공사의 2023년 부채비율은 600%에 달했다.")

print("판정:", [r.verdict for r in report], "→ verification.log에 로그 저장됨")
