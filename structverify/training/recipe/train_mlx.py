#!/usr/bin/env python
"""StructVerify LoRA 학습 레시피 — Apple Silicon (M1~M4, MLX 백엔드).

Mac에는 CUDA가 없어 unsloth/bitsandbytes(QLoRA)가 안 돈다. 대신 Apple 네이티브 **MLX**로
LoRA 파인튜닝. 36GB 통합메모리면 7B도 여유(4bit MLX 모델이면 더).

준비 (Mac):
    pip install "structverify[training-mac]"      # mlx-lm
    #  또는:  pip install mlx-lm

실행:
    python -m structverify.training.recipe.train_mlx \
        --model mlx-community/Qwen2.5-7B-Instruct-4bit \
        --data train.jsonl --out ./adapter --iters 100

산출: {out}/ 에 LoRA 어댑터 + trainer_state.json (mlx 로그를 표준 포맷으로 변환 → TrainDoctor 호환)
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile


def to_mlx_data(chat_jsonl: str, data_dir: str, valid_frac: float = 0.1):
    """우리 chat jsonl → MLX가 먹는 data 폴더(train.jsonl/valid.jsonl, messages 포맷)."""
    os.makedirs(data_dir, exist_ok=True)
    rows = []
    with open(chat_jsonl, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append({"messages": json.loads(line)["messages"]})
    n_valid = max(1, int(len(rows) * valid_frac))
    valid, train = rows[:n_valid], rows[n_valid:] or rows
    for name, part in (("train", train), ("valid", valid)):
        with open(os.path.join(data_dir, f"{name}.jsonl"), "w", encoding="utf-8") as f:
            for r in part:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(train), len(valid)


def parse_mlx_log(text: str) -> list[dict]:
    """mlx_lm.lora stdout("Iter N: Train loss X, ... Val loss Y")→ HF log_history 포맷."""
    hist = []
    for m in re.finditer(r"Iter\s+(\d+):.*?Train loss\s+([\d.]+)", text):
        hist.append({"step": int(m.group(1)), "loss": float(m.group(2))})
    for m in re.finditer(r"Iter\s+(\d+):\s*Val loss\s+([\d.]+)", text):
        hist.append({"step": int(m.group(1)), "eval_loss": float(m.group(2))})
    return sorted(hist, key=lambda h: h.get("step", 0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="mlx-community/Qwen2.5-7B-Instruct-4bit",
                    help="MLX 모델 (mlx-community 허브). 메모리 빠듯하면 -3B-4bit 로.")
    ap.add_argument("--data", required=True, help="chat jsonl (structverify export)")
    ap.add_argument("--out", default="./adapter")
    ap.add_argument("--iters", type=int, default=100)
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--rank", type=int, default=8)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--early-stop", dest="early_stop", action="store_true", default=True)
    ap.add_argument("--no-early-stop", dest="early_stop", action="store_false")
    ap.add_argument("--patience", type=int, default=200)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    data_dir = tempfile.mkdtemp(prefix="sv_mlx_")
    ntr, nva = to_mlx_data(args.data, data_dir)
    print(f"[train_mlx] MLX 데이터 변환: train {ntr} · valid {nva} → {data_dir}")

    cmd = [
        sys.executable, "-m", "mlx_lm", "lora",
        "--model", args.model, "--train",
        "--data", data_dir, "--adapter-path", args.out,
        "--iters", str(args.iters), "--batch-size", str(args.batch),
        "--num-layers", "8", "--learning-rate", str(args.lr),
        "--steps-per-report", "1",   # 🩺 실시간 감독용 촘촘한 loss
        "--save-every", "50",        # 조기 종료 대비 어댑터 주기 저장
    ]
    print("[train_mlx] 실행:", " ".join(cmd))

    # ── 🩺 실시간 감독: mlx 출력을 스트리밍으로 읽어 LossMonitor에 공급 ──
    import re as _re
    import time as _time

    from structverify.training.monitor import LossMonitor

    mon = LossMonitor(patience=args.patience)
    t0 = _time.time()
    log_lines: list[str] = []
    stopped_early = False
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, bufsize=1)
    assert proc.stdout is not None
    for line in proc.stdout:
        log_lines.append(line)
        m = _re.search(r"Iter\s+(\d+):.*?Train loss\s+([\d.]+)", line)
        if not m:
            continue
        mon.update(int(m.group(1)), float(m.group(2)))
        print("\r\x1b[2K" + mon.render(args.iters, t0), end="", flush=True, file=sys.stderr)
        if mon.should_stop and args.early_stop:
            print("", file=sys.stderr)
            print(f"✂ {mon.stop_reason}", file=sys.stderr)
            proc.terminate()
            stopped_early = True
            break
    proc.wait()
    print("", file=sys.stderr)
    print(mon.summary(), file=sys.stderr)
    shutil.rmtree(data_dir, ignore_errors=True)

    # mlx 로그 → 표준 trainer_state.json (TrainDoctor 호환)
    hist = parse_mlx_log("".join(log_lines))
    with open(os.path.join(args.out, "trainer_state.json"), "w", encoding="utf-8") as f:
        json.dump({"log_history": hist}, f, ensure_ascii=False)
    if proc.returncode != 0 and not stopped_early:
        print("".join(log_lines)[-2000:])
        print(f"⚠ mlx_lm.lora 종료코드 {proc.returncode} — 로그 확인")
        sys.exit(proc.returncode)
    print(f"\n✅ 완료 — 어댑터: {args.out}  (trainer_state.json {len(hist)}개 기록)")
    print("   다음: TrainDoctor 진단, EvalGate 채택 판정")


if __name__ == "__main__":
    main()
