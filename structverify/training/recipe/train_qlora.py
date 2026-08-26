#!/usr/bin/env python
"""StructVerify QLoRA 학습 레시피 — RTX 3060 12GB / Colab T4 검증됨(사양 기준).

이 파일은 GPU 머신에서 실행하는 *샌드박스 레시피*다. 코어 라이브러리는 이 파일을 만들지도,
직접 import 하지도 않는다(무거운 deps 격리). 표준 chat jsonl 만 먹으므로 데이터는 어떤
경로로 만들어도 됨.

준비 (GPU 머신):
    pip install "structverify[training]"        # unsloth·trl·peft·bitsandbytes·torch
    # 또는:  pip install unsloth trl peft bitsandbytes accelerate datasets

실행:
    python train_qlora.py --model unsloth/Qwen2.5-7B-Instruct \
        --data train.jsonl --out ./adapter --max-steps 60

산출: {out}/ 에 LoRA 어댑터 + trainer_state.json (→ TrainDoctor가 읽음)
"""
import argparse
import json
import os
import sys
import time

# 학습과 무관한 라이브러리 잡음(TF·경고)을 미리 조용히 — UI 한 줄만 보이게.
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

# "Exception ignored in: <_io.BytesIO ...> BufferError" 도배 차단.
#   Python 3.13 + datasets 멀티프로세스 토큰화의 무해한 정리 단계 잡음인데,
#   워커가 fork로 뜨면서 이 훅을 물려받아 자식 프로세스 출력까지 조용해진다.
sys.unraisablehook = lambda *_: None

import contextlib
import logging
import warnings

warnings.filterwarnings("ignore")                       # Flax deprecated 등
logging.getLogger("torchao").setLevel(logging.CRITICAL)  # torchao .so 로드 WARNING


@contextlib.contextmanager
def _quiet():
    """서드파티 import·로드가 뿜는 무관한 출력 숨김. SV_VERBOSE=1이면 전부 표시."""
    if os.environ.get("SV_VERBOSE"):
        yield
        return
    with open(os.devnull, "w") as dn, \
         contextlib.redirect_stdout(dn), contextlib.redirect_stderr(dn):
        yield


def load_chat_dataset(path):
    from datasets import Dataset
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    # messages 만 남김 (task 필드는 학습에 불필요)
    return Dataset.from_list([{"messages": r["messages"]} for r in rows])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="unsloth/Qwen2.5-7B-Instruct",
                    help="4bit 베이스 모델 (unsloth 허브 권장). 3060 6GB면 3B 계열로.")
    ap.add_argument("--data", required=True, help="chat jsonl (structverify가 export)")
    ap.add_argument("--out", default="./adapter")
    ap.add_argument("--max-steps", type=int, default=60)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--seq-len", type=int, default=2048)
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--grad-accum", type=int, default=8)
    # 🩺 실시간 감독 (LossMonitor) — plateau/발산이면 스스로 멈춘다.
    ap.add_argument("--early-stop", dest="early_stop", action="store_true", default=True)
    ap.add_argument("--no-early-stop", dest="early_stop", action="store_false",
                    help="감독은 하되 조기 종료는 하지 않음 (관찰만)")
    ap.add_argument("--patience", type=int, default=200,
                    help="이 스텝 동안 개선 없으면 수렴 완료로 판단")
    ap.add_argument("--keep-checkpoints", action="store_true",
                    help="중간 체크포인트(checkpoint-*) 보존 — 기본은 성공 시 삭제 (어댑터만 수십 MB)")
    args = ap.parse_args()

    # unsloth: 3060/T4에서 QLoRA 2배 빠름 + 메모리 절약.
    # import·로드 단계의 배너·경고는 숨기고(_quiet) 우리 요약 한 줄로 대체.
    with _quiet():
        from unsloth import FastLanguageModel
        from trl import SFTTrainer, SFTConfig

        # tqdm 진행바(체크포인트 로드·Map·Tokenizing) 대신 우리 phase 라인으로.
        try:
            import datasets as _ds
            import transformers as _tf
            _ds.disable_progress_bars()
            _tf.utils.logging.disable_progress_bar()
        except Exception:  # noqa: BLE001
            pass

    try:
        import torch
        _p = torch.cuda.get_device_properties(0)
        _prec = "bf16" if torch.cuda.is_bf16_supported() else "fp16"
        print(f"⚙ 학습 엔진 준비 — unsloth · {_p.name} ({_p.total_memory/2**30:.0f}GB) · {_prec}",
              file=sys.stderr)
    except Exception:  # noqa: BLE001
        pass

    print(f"⚙ 베이스 모델 로드 — {args.model} (4bit)", file=sys.stderr)
    with _quiet():
        model, tokenizer = FastLanguageModel.from_pretrained(
            model_name=args.model,
            max_seq_length=args.seq_len,
            load_in_4bit=True,          # QLoRA — 12GB VRAM에 7B 적재
        )
        model = FastLanguageModel.get_peft_model(
            model,
            r=args.rank,
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                            "gate_proj", "up_proj", "down_proj"],
            lora_alpha=args.rank * 2,
            lora_dropout=0.0,
            bias="none",
            use_gradient_checkpointing="unsloth",
        )

    print("⚙ 데이터 준비·토큰화 중 …", file=sys.stderr)
    ds = load_chat_dataset(args.data)

    def fmt(ex):
        return {"text": tokenizer.apply_chat_template(
            ex["messages"], tokenize=False, add_generation_prompt=False)}
    ds = ds.map(fmt)

    trainer = SFTTrainer(
        model=model, tokenizer=tokenizer, train_dataset=ds,
        args=SFTConfig(
            output_dir=args.out,
            per_device_train_batch_size=args.batch,
            gradient_accumulation_steps=args.grad_accum,
            warmup_steps=5,
            max_steps=args.max_steps,
            learning_rate=args.lr,
            logging_steps=1,            # TrainDoctor용 촘촘한 loss 기록
            max_grad_norm=1.0,          # 발산 방지
            optim="adamw_8bit",
            lr_scheduler_type="linear",
            seed=42,
            dataset_text_field="text",
            report_to="none",
            disable_tqdm=True,          # 진행 표시는 🩺 감독 UI 한 줄이 담당
        ),
    )

    # ── 🩺 TrainDoctor 실시간 감독: 상태 한 줄 UI + plateau/발산 조기 종료 ──
    from transformers import TrainerCallback
    from transformers.trainer_callback import PrinterCallback

    from structverify.training.monitor import LossMonitor, _c, _color_enabled

    class SVLiveCallback(TrainerCallback):
        def __init__(self, early_stop: bool, patience: int):
            self.mon = LossMonitor(patience=patience)
            self.early_stop = early_stop
            self.t0 = time.time()

        def on_log(self, targs, state, control, logs=None, **kw):
            if not logs or "loss" not in logs:
                return control
            self.mon.update(state.global_step, logs["loss"])
            line = self.mon.render(state.max_steps, self.t0, lr=logs.get("learning_rate"))
            print("\r\x1b[2K" + line, end="", flush=True, file=sys.stderr)
            if self.mon.should_stop and self.early_stop:
                print("", file=sys.stderr)
                print(_c("amber", f"✂ {self.mon.stop_reason}", _color_enabled()), file=sys.stderr)
                control.should_training_stop = True
            return control

        def on_train_end(self, targs, state, control, **kw):
            print("", file=sys.stderr)
            print(_c("green", self.mon.summary(), _color_enabled()), file=sys.stderr)
            return control

    trainer.remove_callback(PrinterCallback)     # {'loss': ...} dict 도배 제거
    trainer.add_callback(SVLiveCallback(args.early_stop, args.patience))

    es = "ON" if args.early_stop else "OFF (관찰만)"
    print(f"🩺 실시간 감독 시작 — patience {args.patience} · 조기 종료 {es}", file=sys.stderr)
    trainer.train()

    # 어댑터 + trainer_state.json 저장 (TrainDoctor가 읽음)
    model.save_pretrained(args.out)
    tokenizer.save_pretrained(args.out)
    trainer.state.save_to_json(f"{args.out}/trainer_state.json")

    # 성공했으면 중간 체크포인트(옵티마이저 상태 포함, 수백 MB) 정리 — 최종 어댑터만 남긴다.
    if not args.keep_checkpoints:
        import glob
        import shutil
        for ck in glob.glob(os.path.join(args.out, "checkpoint-*")):
            shutil.rmtree(ck, ignore_errors=True)

    # 학습 메타 기록 — 이 어댑터가 무엇으로 어떻게 학습됐는지 (주입·추적용).
    by_task: dict[str, int] = {}
    with open(args.data, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                t = json.loads(line).get("task", "?")
                by_task[t] = by_task.get(t, 0) + 1
    hist = [h for h in trainer.state.log_history if "loss" in h]
    meta = {
        "library": "structverify", "backend": "qlora", "base_model": args.model,
        "dataset": os.path.abspath(args.data), "examples": sum(by_task.values()),
        "task_distribution": by_task, "max_steps": args.max_steps,
        "trained_steps": trainer.state.global_step,
        "loss": {"first": hist[0]["loss"] if hist else None,
                 "last": hist[-1]["loss"] if hist else None,
                 "min": min((h["loss"] for h in hist), default=None)},
        "lora": {"rank": args.rank, "lr": args.lr, "seq_len": args.seq_len},
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    with open(os.path.join(args.out, "training_meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f"\n✅ 완료 — 어댑터: {args.out}  (trainer_state.json · training_meta.json 포함)")
    print("   다음: TrainDoctor로 진단, EvalGate로 채택 여부 판정")
    print(f"   스모크 테스트: python -m structverify.training.recipe.sample --adapter {args.out}")


if __name__ == "__main__":
    main()
