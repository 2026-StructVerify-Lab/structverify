# StructVerify 학습 루프 — GPU 워크플로우

검증하며 쌓인 **확정 정답**으로 자체 모델을 파인튜닝하고, **감독 에이전트**가 데이터·학습·회귀를 잡는다.
OSS 원칙: 데이터·감독은 라이브러리가 소유, **학습 자체는 표준 데이터셋으로 생태계(unsloth/TRL)에 위임.**

```
[코어 · GPU 불필요]                          [샌드박스 · GPU]
export_dataset ─→ 🕵 DataCurator ─→ (핸드오프) ─→ QLoRA 학습(train_qlora.py)
                                                        │ trainer_state.json
🩺 TrainDoctor ←────────────────────────────────────────┘
🚦 EvalGate (검증엔진 자가평가) ←── 어댑터 ──→ 채택 시 engine.use_adapter()
```

## 0. 어디서 뭘 돌리나
| 단계 | 어디서 | 명령 |
|---|---|---|
| ① 데이터 준비 + 품질검사 | 아무 데나(CPU) | `LearningLoop.prepare()` |
| ② QLoRA 학습 | **GPU 머신(3060/T4)** | `python train_qlora.py …` |
| ③ 진단 | 아무 데나 | `LearningLoop.diagnose()` |
| ④ 자가평가·채택 | 검증엔진 있는 데 | `LearningLoop.evaluate()` |

## 1. 데이터 준비 (CPU, 여기서)
```python
from structverify.training import LearningLoop

loop = LearningLoop(base_model="unsloth/Qwen2.5-7B-Instruct")
loop.add_seed()                       # 기본 seed(23개) — 시작점
# loop.add_reports(my_reports)        # 실제 검증 결과(확정 정답) 추가
# loop.add_jsonl("my_extra.jsonl")    # 손으로 만든 회사 도메인 예시 추가

ds, report = loop.prepare("train.jsonl")   # 🕵 DataCurator 품질검사 + clean 저장
print(report.summary())
```
> seed만으로도 파이프라인 검증엔 충분. 실전 품질은 **회사 도메인 예시를 add_jsonl로 보강**할수록 좋아짐.

## 2. 학습 — 하드웨어에 맞는 백엔드 (`backend="auto"`가 자동 감지)

**2-A. NVIDIA GPU (RTX 3060 12GB / Colab T4) — QLoRA**
```bash
pip install "structverify[training]"      # unsloth·trl·peft·bitsandbytes·torch
python -m structverify.training.recipe.train_qlora \
    --model unsloth/Qwen2.5-7B-Instruct --data train.jsonl --out ./adapter --max-steps 60
```
- 3060 12GB: 7B QLoRA 4bit 기본값 OK · 6GB면 `--model unsloth/Qwen2.5-3B-Instruct --seq-len 1024`

**2-B. Apple Silicon Mac (M1~M4) — MLX** ⚠️ *Mac엔 CUDA가 없어 QLoRA(unsloth/bitsandbytes) 불가 → MLX 사용*
```bash
pip install "structverify[training-mac]"  # mlx-lm
python -m structverify.training.recipe.train_mlx \
    --model mlx-community/Qwen2.5-7B-Instruct-4bit --data train.jsonl --out ./adapter --iters 100
```
- 통합메모리 36GB면 7B(4bit) 여유 · 빠듯하면 `-3B-4bit` · CUDA 불필요, **Mac에서 전체 루프 테스트 가능**

> `loop.train(ds, "./adapter", run=False)` 는 **머신 감지**해서 맞는 명령을 뽑아줌(Mac→mlx, NVIDIA→qlora).
> 두 백엔드 모두 `./adapter/trainer_state.json`을 남겨 **TrainDoctor가 동일하게** 읽음(백엔드 무관).

> `LearningLoop.train(ds, "./adapter", run=False)`를 호출하면 **위 명령을 자동 생성**해줌(핸드오프).
> GPU 머신에서 `run=True`로 직접 돌리려면 그 머신에 `[training]` 설치 후 실행.

## 3. 학습 진단 (CPU)
```python
loop.diagnose("./adapter/trainer_state.json")
# 🩺 TrainDoctor — 정상 / 발산·spike·overfit 감지 + 처방
```

## 4. 자가평가 → 채택 (검증엔진 재사용)
```python
import structverify as sv
from structverify.training import EvalGate

# 라벨된 eval 셋(확정 정답): [{"claim":"...", "expected":"match|mismatch|unverifiable"}]
eval_set = sv.read_jsonl("eval_labeled.jsonl")   # 또는 직접 리스트

base  = sv.Verifier(provider="upstage", data=data)                       # 학습 전
tuned = sv.Verifier(provider="local",                                     # 학습 후(어댑터 서빙)
                    base_url="http://localhost:11434/v1",
                    model="my-qwen-adapter", data=data)

gate = EvalGate(base).evaluate(eval_set, tuned_engine=tuned)
print(gate.summary())        # before 82% → after 91% → ✅ 채택
if gate.accepted:
    # 채택 — 이후 검증은 tuned 사용 (회귀면 자동 거부)
    ...
```

## 왜 이 구조인가 (OSS 관점)
- **표준 chat jsonl** 로 export → axolotl·TRL·자기 스크립트 등 **아무 도구로나** 학습 가능(락인 없음)
- **감독 3종(DataCurator/TrainDoctor/EvalGate)은 학습방법 무관** — QLoRA든 풀FT든 회사 파이프라인이든 붙음
- 무거운 deps(torch/unsloth)는 **`[training]` extra로 격리** — 검증만 쓰는 사람은 안 깔아도 됨
- **EvalGate = StructVerify만의 킬러** — 학습 결과를 자기 검증엔진으로 채점해 회귀 방지
