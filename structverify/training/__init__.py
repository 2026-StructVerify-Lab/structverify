"""structverify.training — 감독 학습 루프 (계획 기능).

OSS 설계: 차별화되는 부분(데이터 준비·품질·이상감지·자가평가)은 이 모듈이 소유하고,
실제 파인튜닝은 표준 데이터셋(chat jsonl)으로 넘겨 생태계(TRL/unsloth/axolotl)에 위임한다.

코어(GPU 불필요, 여기서 동작): dataset export · DataCurator · TrainDoctor · EvalGate · LearningLoop
GPU 필요: recipe/train_qlora.py (핸드오프 or [training] extra)

    from structverify.training import LearningLoop, EvalGate
    loop = LearningLoop(engine).add_seed()
    ds, _ = loop.prepare("train.jsonl")          # ① 데이터 + 🕵 품질검사
    loop.train(ds, "./adapter", run=False)       # ② GPU 머신에서 실행할 명령 반환
    loop.diagnose("./adapter/trainer_state.json")# 🩺 로그 진단
    # loop.evaluate(eval_set, tuned_engine=...)  # 🚦 자가평가 → 채택/거부
"""
from .curator import DataCurator, CurationReport
from .dataset import build_seed_dataset, export_dataset, read_jsonl, write_jsonl
from .doctor import TrainDoctor, Diagnosis
from .evalgate import EvalGate, EvalResult, GateDecision
from .loop import LearningLoop

__all__ = [
    "LearningLoop", "DataCurator", "TrainDoctor", "EvalGate",
    "CurationReport", "Diagnosis", "EvalResult", "GateDecision",
    "build_seed_dataset", "export_dataset", "read_jsonl", "write_jsonl",
]
