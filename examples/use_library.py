"""structverify 라이브러리 사용 예시 — 인체공학적 고수준 API.

설치:
    pip install -e .            # (+ pip install openai  — upstage/openai/gemini provider 쓸 때)

키 (인자로 직접 넘기거나 환경변수):
    UPSTAGE_API_KEY=up_...      # Upstage(Solar)  — provider="upstage"
    OPENAI_API_KEY=sk-...       # OpenAI          — provider="openai"
    GEMINI_API_KEY=...          # Gemini(Google)  — provider="gemini"
    NCP_API_KEY=...             # HCX(Clova)       — provider="hcx"

실행:
    python examples/use_library.py            # (규정집 경로/키는 아래 상수 참고)
"""
from __future__ import annotations

import os

import structverify as sv

PROVIDER = "upstage"
API_KEY = os.getenv("UPSTAGE_API_KEY")  # 또는 문자열로 직접
RULEBOOK = "examples/demo/식품영양강조표시기준.txt"
REPORT_DOC = "examples/demo/영양성분_분석서.txt"


# ── ① 규정 준수 검사 — Ruleset (내 규정집으로 검증) ──────────────────────────
def example_conformance() -> None:
    # 규정집(PDF/txt)을 색인 — 조항별로 청킹 + 임베딩.
    rules = sv.Ruleset.from_file(RULEBOOK, provider=PROVIDER, api_key=API_KEY)
    print(f"규정집: {rules!r} (조항 {len(rules)}개)")

    # 문장 하나 판정 — 결과에서 평범한 True/False 를 읽는다.
    v = rules.check("나트륨 함량은 100g당 150mg으로 측정되었다")
    print("compliant:", v.compliant, "| 조항:", v.article,
          "| 규정값:", v.rule_value, "| 실제값:", v.claim_value, v.unit)

    # 문서 전체 — 측정값이 있는 줄마다 자동 판정.
    print("\n[문서 전체 판정]")
    for vd in rules.check_file(REPORT_DOC):
        mark = "✓" if vd.compliant else ("✗" if vd.violated else "?")
        print(f"  {mark} {vd.verdict:11} {vd.rule_value} vs {vd.claim_value} {vd.unit or ''}")


# ── ② 사실 검증 — verify / Verifier (데이터 소스 대조) ───────────────────────
def example_fact_check() -> None:
    report = sv.verify(
        "올해 4월 출생아 수는 총 2만 717명으로 지난해 같은 달보다 8.7% 늘었다.",
        provider=PROVIDER, api_key=API_KEY,
    )
    print(f"\n사실검증: {report!r}")
    print("거짓 주장 없음?", report.ok)            # bool
    for r in report:                               # 순회
        print(" ", r.verdict, r.confidence, r.value, "—", r.reason)


# ── ③ 엔진 재사용 — 같은 설정으로 여러 번 ────────────────────────────────────
def example_reuse() -> None:
    engine = sv.Verifier(provider=PROVIDER, api_key=API_KEY, tolerance=1.0)
    for text in ["문장 1 …", "문장 2 …"]:
        report = engine.verify(text)
        print(text, "→ ok:", report.ok, "| 반박:", len(report.mismatches))


if __name__ == "__main__":
    print("공개 API:", sv.__all__)
    # 실제 호출 (키가 세팅돼 있어야 동작):
    example_conformance()
    # example_fact_check()   # 데이터 소스(카탈로그) 설정 필요
    # example_reuse()
