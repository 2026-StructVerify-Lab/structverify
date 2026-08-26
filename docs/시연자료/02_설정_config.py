"""② 설정(config) — 라이브러리가 따르는 '실제' 설정값들.

실행:  python 02_설정_config.py
"""
import structverify as sv
sv.configure_logging(level="WARNING")   # 결과만 보이게

# 라이브러리는 내부에 전체 기본 config를 갖고 있고,
# build_config()가 그 위에 provider·tolerance 등을 덮어씁니다.
cfg = sv.build_config(provider="upstage", tolerance=1.0)

print("── llm (판정용 LLM) ──")
print("  provider :", cfg["llm"]["provider"])
print("  temperature :", cfg["llm"]["temperature"], "| max_tokens :", cfg["llm"]["max_tokens"])
print("  rate limit(ms) :", cfg["llm"]["min_call_interval_ms"], "  # 호출 간격")

print("\n── embedding (규정집 의미검색) ──")
print("  provider :", cfg["embedding"]["provider"])

print("\n── verification (판정 기준) ──")
print("  허용오차(%) :", cfg["verification"]["tolerance_percent"])
print("  최소신뢰도 :", cfg["verification"]["min_confidence"], "  # 미만이면 판단불가")

print("\n── agent (ReAct 루프) ──")
print("  최대 반복 :", cfg["agent"]["loop"]["max_iterations"], "회")
print("  문서당 토큰상한 :", cfg["agent"]["budget"]["max_tokens_per_job"])

print("\n── data_sources (검증 기준 데이터) ──")
print("  enabled :", cfg["data_sources"]["enabled"], "  # 사실검증용 (규정 준수는 규정집을 직접 사용)")

# provider만 바꾸면 전환 (한 줄)
print("\nprovider 전환:", [sv.build_config(provider=p)["llm"]["provider"]
                           for p in ["openai", "gemini", "hcx"]])
