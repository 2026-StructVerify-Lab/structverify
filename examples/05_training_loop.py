"""⑤ 감독 학습 루프 — 정답 데이터로 자체 모델 기르기.

이 파일은 GPU 없이 끝까지 실행된다 (학습은 핸드오프 명령만 출력).
GPU 머신(Colab T4/L4, RTX 3060+)에서는 run=True로 바꾸면 그 자리에서 학습.

필요:  pip install structverify            # 코어는 GPU 불필요
       pip install "structverify[training]"      # NVIDIA에서 실제 학습 시
       pip install "structverify[training-mac]"  # Apple Silicon에서 실제 학습 시
실행:  python examples/05_training_loop.py
"""
import json

from structverify.training import LearningLoop
from structverify.training.dataset import write_jsonl
from structverify.training.tasks import build_example

# ── 1) 학습 데이터 만들기 — 정답 표에서 match/mismatch 예시를 프로그램 생성 ──
#    실전에서는 검증 운영 결과를 loop.add_reports(reports)로 넣는 게 핵심 재료.
GROUND_TRUTH = [
    {"indicator": "누적 고객 수", "value": 1_500_000, "unit": "명"},
    {"indicator": "평균 주문 금액", "value": 145_274, "unit": "달러"},
    {"indicator": "유럽 순매출 비율", "value": 20.05, "unit": "%"},
]
rows = []
for g in GROUND_TRUTH:
    v, u = g["value"], g["unit"]
    rows.append(build_example(                       # ✅ match 예시
        "verdict", claim_text=f"{g['indicator']}는 {v:,}{u}입니다.",
        evidence_value=v, evidence_unit=u,
        output=json.dumps({"verdict": "match",
                           "reason": f"주장이 공식 수치 {v:,}{u}와 일치합니다."}, ensure_ascii=False)))
    rows.append(build_example(                       # ❌ mismatch 예시 (40% 부풀림)
        "verdict", claim_text=f"{g['indicator']}는 {round(v*1.4):,}{u}에 달합니다.",
        evidence_value=v, evidence_unit=u,
        output=json.dumps({"verdict": "mismatch",
                           "reason": f"주장은 실제 {v:,}{u}와 약 40% 차이로 불일치합니다."}, ensure_ascii=False)))
write_jsonl(rows, "gt_dataset.jsonl")

# ── 2) 수집 → 🕵 품질검사 → 학습 ──
loop = LearningLoop(base_model="unsloth/Qwen2.5-7B-Instruct")
loop.add_seed().add_jsonl("gt_dataset.jsonl")        # 시드(한국어 파싱·SQL·판정 톤) + 내 데이터
ds, curation = loop.prepare("train.jsonl")           # 중복·라벨오류·편중 격리 + 사유 리포트

# run=False: 학습 머신에서 실행할 명령만 출력(핸드오프). GPU 머신이면 run=True.
# 학습 중에는 🩺 실시간 감독 한 줄 UI가 뜨고, 수렴하면 스스로 조기 종료한다.
info = loop.train("train.jsonl", "./adapter", backend="auto",
                  run=False, steps=500, early_stop=True, patience=200)

# ── 3) 학습 후 (GPU 머신에서) ──
# loop.diagnose("./adapter/trainer_state.json")      # 🩺 사후 진단 + 처방
# 스모크 테스트:  python -m structverify.training.recipe.sample --adapter ./adapter
# 자가평가/채택:  loop.evaluate(eval_set, tuned_engine=tuned)  → 🚦 .accepted
