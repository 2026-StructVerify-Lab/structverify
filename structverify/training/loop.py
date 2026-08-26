"""structverify.training.loop — LearningLoop (감독 학습 오케스트레이션).

OSS 원칙대로: *차별화되는 부분(데이터·감독)은 소유*, *학습 자체는 위임*.
  · export/curate/diagnose/evaluate → 코어(여기), GPU 불필요
  · train → 표준 데이터셋을 넘겨 생태계(TRL/unsloth/axolotl/회사 파이프라인)에 위임

    loop = LearningLoop(engine)
    loop.add_seed(); loop.add_reports(reports)     # 데이터 모으기
    ds = loop.prepare("train.jsonl")               # ① export + 🕵 DataCurator
    loop.train(ds, "./out", run=False)             # ② 레시피/명령 핸드오프 (또는 run=True)
    loop.diagnose("./out/trainer_state.json")      # 🩺 TrainDoctor
    gate = loop.evaluate(eval_set, tuned_engine)   # 🚦 EvalGate
    if gate.accepted: engine.use_adapter("./out")  # 채택
"""
from __future__ import annotations

import os
import shutil
from typing import Any

from .curator import DataCurator, CurationReport
from .dataset import build_example, export_dataset, read_jsonl, write_jsonl, _SEED_SPECS
from .doctor import TrainDoctor, Diagnosis
from .evalgate import EvalGate, GateDecision


class LearningLoop:
    def __init__(self, engine: Any = None, base_model: str = "unsloth/Qwen2.5-7B-Instruct"):
        self.engine = engine
        self.base_model = base_model
        self._rows: list[dict] = []
        self.curator = DataCurator()
        self.doctor = TrainDoctor()

    # ── 데이터 모으기 ──
    def add_seed(self) -> "LearningLoop":
        self._rows.extend(build_example(**spec) for spec in _SEED_SPECS)
        return self

    def add_reports(self, reports, include=("verdict",)) -> "LearningLoop":
        tmp = "_ll_tmp.jsonl"
        export_dataset(reports, tmp, include=include)
        self._rows.extend(read_jsonl(tmp))
        os.remove(tmp)
        return self

    def add_jsonl(self, path: str) -> "LearningLoop":
        self._rows.extend(read_jsonl(path))
        return self

    # ── ① 준비: export + DataCurator ──
    def prepare(self, out: str = "train.jsonl", *, verbose: bool = True) -> tuple[str, CurationReport]:
        clean, rep = self.curator.curate(self._rows)
        write_jsonl(clean, out)
        if verbose:
            print(rep.summary())
            print(f"[LearningLoop] clean 데이터셋 저장 → {out} ({rep.kept}건)")
        return out, rep

    # ── ② 학습: 위임 (레시피 핸드오프 or subprocess 실행) ──
    def train(self, dataset: str, output: str = "./adapter", *, backend: str = "auto",
              run: bool = False, steps: int = 60, early_stop: bool = True,
              patience: int = 200) -> dict:
        """학습을 위임. run=False(기본)면 실행 명령만 반환(핸드오프).

        backend: "qlora"(NVIDIA/3060·T4) | "mlx"(Apple Silicon) | "auto"(플랫폼 감지).
        run=True는 해당 extra + 하드웨어가 있을 때만 — 별도 프로세스(샌드박스)로 실행.
        early_stop: 🩺 실시간 감독이 plateau/발산을 감지하면 조기 종료 (qlora 백엔드).
        patience: 이 스텝 동안 개선이 없으면 수렴 완료로 판단.
        """
        import platform
        if backend == "auto":
            backend = "mlx" if platform.machine() == "arm64" and platform.system() == "Darwin" else "qlora"
        _dir = os.path.join(os.path.dirname(__file__), "recipe")
        if backend == "mlx":
            recipe = os.path.join(_dir, "train_mlx.py")
            model = self.base_model if "mlx" in self.base_model else "mlx-community/Qwen2.5-7B-Instruct-4bit"
            cmd = ["python", "-m", "structverify.training.recipe.train_mlx",
                   "--model", model, "--data", os.path.abspath(dataset),
                   "--out", os.path.abspath(output), "--iters", str(steps)]
            need = 'pip install "structverify[training-mac]"  (Apple Silicon)'
            _probe = "mlx_lm"
        else:
            recipe = os.path.join(_dir, "train_qlora.py")
            cmd = ["python", "-m", "structverify.training.recipe.train_qlora",
                   "--model", self.base_model, "--data", os.path.abspath(dataset),
                   "--out", os.path.abspath(output), "--max-steps", str(steps),
                   "--patience", str(patience)]
            if not early_stop:
                cmd.append("--no-early-stop")
            need = 'pip install "structverify[training]"  (NVIDIA GPU)'
            _probe = "torch"
        info = {"backend": backend, "recipe": recipe, "command": " ".join(cmd), "output": output}
        if not run:
            print(f"[LearningLoop] 핸드오프({backend}) — 학습 머신에서 아래 실행:")
            print("   " + info["command"])
            return info
        try:
            # 백엔드 존재 확인 — torch 등 무거운 import가 뿜는 잡음(torchao·Flax)은 숨긴다.
            import contextlib
            with open(os.devnull, "w") as _dn, \
                 contextlib.redirect_stdout(_dn), contextlib.redirect_stderr(_dn):
                __import__(_probe)
        except Exception:  # noqa: BLE001
            raise RuntimeError(f"run=True에는 학습 백엔드가 필요합니다 → {need}. "
                               "또는 run=False로 명령만 받아 별도 실행하세요.")
        import subprocess
        import sys
        print(f"[LearningLoop] 샌드박스 학습 시작 (backend={backend}) …")
        subprocess.run([sys.executable] + cmd[1:], check=True)
        return info

    # ── 🩺 진단 ──
    def diagnose(self, trainer_state: str, *, verbose: bool = True) -> Diagnosis:
        d = self.doctor.diagnose(trainer_state)
        if verbose:
            print(d.summary())
        return d

    # ── 🚦 자가평가 ──
    def evaluate(self, eval_set: list[dict], *, tuned_engine: Any,
                 margin: float = 0.0, verbose: bool = True) -> GateDecision:
        gate = EvalGate(self.engine).evaluate(eval_set, tuned_engine=tuned_engine, margin=margin)
        if verbose:
            print(gate.summary())
        return gate
