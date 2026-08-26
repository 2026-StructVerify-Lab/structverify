#!/usr/bin/env python
"""StructVerify 어댑터 스모크 테스트 — 학습된 모델이 실제로 뭘 배웠는지 즉석 확인.

학습 데이터에 없는 새 문장으로 schema 추출·verdict 판정을 시켜 일반화 여부를 본다.
GPU 머신(어댑터 학습한 곳)에서 실행:

    python -m structverify.training.recipe.sample --adapter ./adapter
    python -m structverify.training.recipe.sample --adapter ./adapter \
        --task schema --claim "당사 물류 파트너는 2,300개사에 달했습니다."
"""
import argparse
import contextlib
import logging
import os
import sys
import warnings

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
sys.unraisablehook = lambda *_: None
warnings.filterwarnings("ignore")
logging.getLogger("torchao").setLevel(logging.CRITICAL)


@contextlib.contextmanager
def _quiet():
    if os.environ.get("SV_VERBOSE"):
        yield
        return
    with open(os.devnull, "w") as dn, \
         contextlib.redirect_stdout(dn), contextlib.redirect_stderr(dn):
        yield

# 내장 테스트 — 시드/증강 데이터에 없는 새 표현으로 일반화를 확인.
_DEFAULT_TESTS = [
    dict(task="schema",
         claim_text="당사와 협력하는 물류 파트너는 2,300개사에 달했습니다.", output=""),
    dict(task="schema",
         claim_text="지난해 해외 법인 매출은 1조 2,400억 원을 기록했습니다.", output=""),
    dict(task="verdict", claim_text="분기 반품률은 12.5%였습니다.",
         evidence_value=8.3, evidence_unit="%", output=""),
    dict(task="verdict", claim_text="누적 다운로드는 340만 건입니다.",
         evidence_value=3_400_000, evidence_unit="건", output=""),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default="./adapter", help="학습 산출 어댑터 폴더")
    ap.add_argument("--task", choices=["schema", "verdict"], help="단일 테스트 태스크")
    ap.add_argument("--claim", help="단일 테스트 문장 (--task와 함께)")
    ap.add_argument("--evidence", type=float, help="verdict용 근거값")
    ap.add_argument("--unit", default="", help="verdict용 단위")
    ap.add_argument("--max-tokens", type=int, default=120)
    args = ap.parse_args()

    with _quiet():
        from unsloth import FastLanguageModel

    from structverify.training.tasks import build_example

    if args.task and args.claim:
        kw = dict(task=args.task, claim_text=args.claim, output="")
        if args.task == "verdict":
            kw.update(evidence_value=args.evidence, evidence_unit=args.unit)
        tests = [kw]
    else:
        tests = _DEFAULT_TESTS

    print(f"⚙ 어댑터 로드 — {args.adapter}")
    with _quiet():
        model, tok = FastLanguageModel.from_pretrained(
            args.adapter, max_seq_length=2048, load_in_4bit=True)
        FastLanguageModel.for_inference(model)

    for t in tests:
        msgs = build_example(**t)["messages"][:2]     # system + user만
        prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        ids = tok(prompt, return_tensors="pt").to(model.device)
        out = model.generate(**ids, max_new_tokens=args.max_tokens, do_sample=False)
        answer = tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True).strip()
        claim = t.get("claim_text", "")
        print(f"\n[{t['task']}] {claim}")
        if t["task"] == "verdict":
            print(f"  근거: {t.get('evidence_value')} {t.get('evidence_unit')}")
        print(f"  → {answer}")


if __name__ == "__main__":
    main()
