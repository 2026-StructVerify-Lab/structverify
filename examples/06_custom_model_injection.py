"""⑥ 학습된 모델 주입 — 어댑터를 파이프라인에 꽂고 EvalGate로 채택.

사전 준비 (GPU 서버에서 어댑터를 OpenAI 호환으로 서빙):
    # Ollama:  Modelfile →  FROM qwen2.5:7b-instruct / ADAPTER ./adapter
    ollama create sv-tuned -f Modelfile && ollama serve
    # vLLM:
    vllm serve Qwen/Qwen2.5-7B-Instruct --enable-lora --lora-modules sv-tuned=./adapter

필요:  pip install structverify   (+ 위 서빙이 떠 있어야 실제 실행됨)
실행:  python examples/06_custom_model_injection.py
"""
import structverify as sv
from structverify.training import EvalGate

data = sv.DataSource.csv("examples/demo/factcheck_public_enterprise.csv")

# ── 1) 기존(클라우드) 엔진 — 비교 기준 ──
base = sv.Verifier(provider="upstage", data=data)

# ── 2) 학습 모델 주입 — base_url + 티어별 "부분" 주입이 핵심 ──
#    llm.models는 티어 단위로 덮어쓸 수 있어서, 학습된 자리만 자체 모델로 점진 전환:
#      structured = 스키마 추출·판정  ·  heavy = 에이전틱 SQL·설명  ·  light = 분류·랭킹
cfg = sv.build_config(provider="upstage", api_key="none", data=data)
cfg["llm"]["base_url"] = "http://localhost:11434/v1"      # 자체 서빙 주소 (Ollama/vLLM)
cfg["llm"]["models"] = {"structured": "sv-tuned"}         # 판정·추출 자리만 교체
tuned = sv.Verifier(config=cfg)

# ── 3) 🚦 EvalGate — 채택은 증명 후에 (학습 전/후를 같은 평가셋으로 채점) ──
eval_set = [
    {"text": "한국전력공사의 2023년 부채비율은 600%에 달했다.", "expected": "mismatch"},
    {"text": "한국전력공사의 2023년 임직원 수는 23,000여 명이다.", "expected": "match"},
    # ... 라벨된 문장 30~50개 권장
]
gate = EvalGate(base).evaluate(eval_set, tuned_engine=tuned, margin=0.0)
print(gate.summary())            # before/after 정확도 + ✅ 채택 / ⛔ 거부
if gate.accepted:
    engine = tuned               # 다음 검증부터 학습된 모델 사용 (나빠졌으면 자동 거부)
