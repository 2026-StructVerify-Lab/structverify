#!/usr/bin/env python
"""StructVerify 학습 루프 — Colab GPU 원샷 실행 스크립트.

실행:  pip install -q "structverify[training]" && python run_training_10k.py
환경변수:  SV_EPOCHS=1  (무료 T4에서 시간 아끼려면 1로, 기본 2)
"""
import json, os, random, subprocess, sys

from structverify.training import LearningLoop
from structverify.training.tasks import build_example
from structverify.training.dataset import write_jsonl

print("=" * 60)
print("[1/5] 정답데이터 기반 학습 예시 ~1만 건 생성")
print("=" * 60)

import itertools, json, random
random.seed(42)

N_BASE = 6_700               # verdict+schema 합쳐 약 1만 건이 됨
N_DISTILL   = 3_000          # LLM 증류 목표 (키 없으면 0)

# ── 프로그램 증강: 지표×값×단위×표기×템플릿 조합 ──
def ko_num(v):
    "숫자 → 다양한 한국어 표기 중 하나"
    forms = [f"{v:,}"]
    if v >= 10**12 and v % 10**8 == 0: forms.append(f"{v//10**12}조 {v%10**12//10**8:,}억".replace(" 0억",""))
    if v >= 10**8 and v % 10**4 == 0:  forms.append(f"{v//10**8:,}억" if v%10**8==0 else f"{v//10**8}억 {v%10**8//10**4:,}만")
    if v >= 10**4 and v % 10**3 == 0 and v < 10**8:
        forms.append(f"{v//10**4}만" if v%10**4==0 else f"{v//10**4}만 {v%10**4:,}")
    return random.choice(forms)

INDICATORS = [  # (지표, 단위, 값 범위)
    ("누적 고객 수","명",(10_000, 5_000_000)), ("누적 주문 건수","건",(100_000, 50_000_000)),
    ("평균 주문 금액","달러",(1_000, 500_000)), ("공급업체 수","개",(1_000, 300_000)),
    ("연간 순매출","억 달러",(100, 30_000)),   ("시장 점유율","%",(1, 60)),
    ("전년 대비 성장률","%",(-40, 80)),        ("신규 가입자 수","명",(5_000, 2_000_000)),
    ("월간 활성 사용자","명",(50_000, 20_000_000)), ("반품률","%",(1, 25)),
]
def josa(w, a, b):
    "받침 유무로 조사 선택 — josa(단어, '는', '은')"
    code = ord(w[-1])
    has_final = 0xAC00 <= code <= 0xD7A3 and (code - 0xAC00) % 28 != 0
    return w + (b if has_final else a)

T_CLAIM = ["{y}{i_topic} {val}{u}입니다.", "{y}당사의 {i_topic} {val}{u_obj} 기록했습니다.",
           "{y}{i_subj} {val}{u}에 달했습니다.", "{y}{i_topic} 약 {val}{u} 수준입니다."]

def gen_rows(n):
    rows = []
    for _ in range(n):
        ind, u, (lo, hi) = random.choice(INDICATORS)
        v = random.randint(lo, hi) if u != "%" else round(random.uniform(lo, hi), 1)
        y = random.choice(["", "2022년 ", "2023년 ", "2024년 "])
        is_match = random.random() < 0.5
        claimed = v if is_match else round(v * random.choice([0.6, 0.75, 1.3, 1.5, 2.0]), 1)
        val_txt = ko_num(int(claimed)) if u != "%" else f"{claimed}"
        claim = random.choice(T_CLAIM).format(
            y=y, val=val_txt, u=u, u_obj=josa(u, "를", "을"),
            i_topic=josa(ind, "는", "은"), i_subj=josa(ind, "가", "이"))
        if is_match:
            out = {"verdict": "match", "reason": f"주장이 공식 수치 {v:,}{u}와 허용오차 내로 일치합니다."}
        else:
            pct = abs(claimed - v) / abs(v) * 100 if v else 100
            out = {"verdict": "mismatch", "reason": f"주장은 실제 {v:,}{u}와 약 {pct:.0f}% 차이로 불일치합니다."}
        rows.append(build_example("verdict", claim_text=claim, evidence_value=v, evidence_unit=u,
                                  output=json.dumps(out, ensure_ascii=False)))
        # 같은 claim으로 schema 추출 예시도 (2건 중 1건꼴)
        if random.random() < 0.5:
            rows.append(build_example("schema", claim_text=claim,
                output=json.dumps({"indicator": ind, "value": claimed if u=="%" else int(claimed),
                                   "unit": u, "time_period": y.strip("년 ") or None,
                                   "population": None}, ensure_ascii=False)))
    return rows

aug = gen_rows(N_BASE)           # 여유 있게 생성 (중복은 DataCurator가 격리)
write_jsonl(aug, "aug_dataset.jsonl")
print(f"프로그램 증강: {len(aug)}건 → aug_dataset.jsonl")



print()
print("=" * 60)
print("[2/5] 시드 병합 + DataCurator 품질검사")
print("=" * 60)
loop = LearningLoop(base_model="unsloth/Qwen2.5-7B-Instruct")
loop.add_seed().add_jsonl("aug_dataset.jsonl")
ds, curation = loop.prepare("train.jsonl")

print()
print("=" * 60)
print("[3/5] QLoRA 학습 (unsloth 4bit)")
print("=" * 60)
epochs = int(os.environ.get("SV_EPOCHS", "2"))
n_examples = sum(1 for _ in open("train.jsonl"))
steps = max(60, n_examples * epochs // 8)
print(f"학습 예시 {n_examples}건 × {epochs} epochs → {steps} 스텝")
info = loop.train("train.jsonl", "./adapter", backend="qlora", run=True, steps=steps)

print()
print("=" * 60)
print("[4/5] TrainDoctor 진단")
print("=" * 60)
diag = loop.diagnose("./adapter/trainer_state.json")

print()
print("=" * 60)
print("[5/5] 어댑터 패키징")
print("=" * 60)
subprocess.run(["zip", "-rq", "adapter.zip", "adapter"], check=False)
print("완료 — adapter.zip (VS Code 탐색기에서 우클릭 → Download)")
