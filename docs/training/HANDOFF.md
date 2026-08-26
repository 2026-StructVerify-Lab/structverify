# 학습 루프 테스트 — 팀원 전달용 가이드

StructVerify 학습 루프를 노트북에서 돌려보는 순서. **머신 종류(Mac / NVIDIA)만 확인하면 나머지는 자동.**

---

## 0. 내 노트북 확인
| 머신 | 학습 백엔드 | 설치 extra |
|---|---|---|
| **Apple Silicon Mac** (M1~M4) | MLX | `training-mac` |
| **NVIDIA GPU** (Win/Linux) | QLoRA | `training` |
| GPU 없음 | 학습은 못 함, **코어는 테스트 가능** | (없음) |

확인: 터미널에서
```bash
python -c "import platform; print(platform.system(), platform.machine())"
# Darwin arm64 → Mac(MLX) │ Linux/Windows + NVIDIA → QLoRA
```

## 1. 라이브러리 받기 + 설치
```bash
git clone <레포주소> structverify         # 또는: cd 기존폴더 && git pull
cd structverify/backend

# 코어 (검증 + 감독 에이전트)
pip install -e .

# 학습 백엔드 (머신에 맞게 하나만)
pip install -e ".[training-mac]"          # ← Apple Silicon Mac
# pip install -e ".[training]"            # ← NVIDIA GPU
```

## 2. ✅ 스모크 테스트 (30초, GPU 불필요) — 설치가 됐는지
```bash
python - <<'EOF'
from structverify.training import LearningLoop, DataCurator, TrainDoctor
# ① 데이터 준비 + 품질검사
loop = LearningLoop().add_seed()
ds, rep = loop.prepare("train.jsonl")
print(rep.summary())
# ② 로그 진단 (가짜 발산 로그)
print(TrainDoctor().diagnose({"log_history":[
    {"step":1,"loss":2.0},{"step":2,"loss":1.2},{"step":3,"loss":4.5}]}).summary())
EOF
```
**성공 기준:** `[DataCurator] 총 23 → 통과 23` 와 `🩺 TrainDoctor — 이상 감지 … loss 발산` 이 뜨면 설치 OK.

## 3. 🔧 실제 학습 테스트 (머신 자동 감지)
```bash
python - <<'EOF'
from structverify.training import LearningLoop
loop = LearningLoop().add_seed()
ds, _ = loop.prepare("train.jsonl")
# run=False → 이 머신에 맞는 실행 명령을 출력만 (핸드오프)
loop.train(ds, "./adapter", run=False)
EOF
```
→ 출력된 명령(`python -m structverify.training.recipe.train_mlx …` 또는 `…train_qlora …`)을 **그대로 실행**:

```bash
# 예 (Mac/MLX) — 메모리 빠듯하면 모델을 -3B-4bit 로
python -m structverify.training.recipe.train_mlx \
    --model mlx-community/Qwen2.5-7B-Instruct-4bit --data train.jsonl --out ./adapter --iters 60

# 예 (NVIDIA/QLoRA)
python -m structverify.training.recipe.train_qlora \
    --model unsloth/Qwen2.5-7B-Instruct --data train.jsonl --out ./adapter --max-steps 60
```
> 첫 실행은 모델 다운로드로 몇 분 걸림. 처음엔 `--iters 20`(또는 `--max-steps 20`)으로 짧게 확인 권장.

**성공 기준:** `./adapter/` 에 어댑터 파일 + `trainer_state.json` 생성, `✅ 완료` 출력.

## 4. 🩺 학습 진단
```bash
python -c "from structverify.training import TrainDoctor; print(TrainDoctor().diagnose('./adapter/trainer_state.json').summary())"
```
→ loss 흐름 요약 + 발산/spike/overfit 여부 + 처방.

## 5. (선택) 🚦 자가평가 — 학습이 검증을 개선했나
검증 엔진 + 라벨 eval셋이 필요. base(원본) vs tuned(어댑터) 정확도 비교:
```python
import structverify as sv
from structverify.training import EvalGate
eval_set = [{"claim":"누적 고객 수는 150만 명입니다.","expected":"match"}, ...]  # 확정 정답
gate = EvalGate(base_engine).evaluate(eval_set, tuned_engine=tuned_engine)
print(gate.summary())   # before → after → 채택/거부
```

---

## 트러블슈팅
| 증상 | 원인 → 해결 |
|---|---|
| `No module named mlx_lm` (Mac) | `pip install -e ".[training-mac]"` |
| `CUDA`/`bitsandbytes` 에러 (Mac에서 qlora) | Mac은 QLoRA 불가 → `train_mlx` 써야 함 (auto가 알아서 선택) |
| `No module named torch` (NVIDIA) | `pip install -e ".[training]"` |
| 메모리 부족(OOM) | 모델을 3B(`-3B-4bit`)로, `--batch 1`, MLX면 `--num-layers` 줄이기 |
| 첫 실행이 오래 걸림 | 모델 다운로드 중(정상). 캐시되면 이후 빠름 |

## 무엇을 테스트하는 건가 (요약)
```
seed 데이터 → 🕵 DataCurator(품질) → 학습(MLX/QLoRA) → trainer_state.json
                                                            ↓
                              🩺 TrainDoctor(진단) · 🚦 EvalGate(자가평가)
```
- **코어(2·4·5단계)는 어느 머신에서나** 돌아감(GPU 불필요)
- **학습(3단계)만** 하드웨어 필요 — Mac이면 MLX, NVIDIA면 QLoRA (자동 선택)
- seed 23개는 파이프라인 검증용. 품질 높이려면 회사 도메인 예시를 `loop.add_jsonl(...)`로 보강
