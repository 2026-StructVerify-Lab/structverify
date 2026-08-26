"""structverify.training.doctor — TrainDoctor (학습 로그 이상 감지, 코어·GPU 불필요).

표준 HuggingFace `trainer_state.json`(log_history: step/loss/learning_rate/eval_loss)을 읽어
발산·NaN·spike·정체·overfit을 휴리스틱으로 감지하고, 자연어 진단 + 처방을 낸다.
표준 포맷만 보므로 TRL/unsloth/axolotl 어떤 트레이너로 학습하든 동작(백엔드 무관).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Diagnosis:
    healthy: bool = True
    issues: list[str] = field(default_factory=list)     # [severity] 설명
    prescriptions: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)

    def summary(self) -> str:
        head = "🩺 TrainDoctor — 정상" if self.healthy else "🩺 TrainDoctor — 이상 감지"
        lines = [head]
        s = self.stats
        if s:
            lines.append(f"  steps={s.get('steps')} · loss {s.get('first_loss')}→{s.get('last_loss')} "
                         f"· min={s.get('min_loss')}")
        for i in self.issues:
            lines.append(f"  ⚠ {i}")
        for p in self.prescriptions:
            lines.append(f"  → {p}")
        return "\n".join(lines)


def _load_history(path_or_state: Any) -> list[dict]:
    if isinstance(path_or_state, dict):
        return path_or_state.get("log_history", [])
    with open(path_or_state, encoding="utf-8") as f:
        return json.load(f).get("log_history", [])


class TrainDoctor:
    def diagnose(self, trainer_state: Any) -> Diagnosis:
        hist = _load_history(trainer_state)
        losses = [(h.get("step"), h["loss"]) for h in hist if "loss" in h]
        evals = [(h.get("step"), h["eval_loss"]) for h in hist if "eval_loss" in h]
        d = Diagnosis()
        if len(losses) < 2:
            d.healthy = False
            d.issues.append("[정보부족] loss 기록이 2개 미만 — 학습이 거의 안 돎")
            d.prescriptions.append("스텝 수·로깅 간격(logging_steps) 확인")
            return d

        vals = [v for _, v in losses]
        d.stats = {
            "steps": losses[-1][0], "first_loss": round(vals[0], 4),
            "last_loss": round(vals[-1], 4), "min_loss": round(min(vals), 4),
        }

        # NaN/inf
        if any(math.isnan(v) or math.isinf(v) for v in vals):
            d.healthy = False
            d.issues.append("[치명] loss에 NaN/inf — 발산")
            d.prescriptions.append("learning_rate를 1/5로 낮추고 warmup·grad clipping(max_grad_norm=1.0) 적용")
            return d

        # 발산: 마지막이 최소보다 크게 상승
        min_v = min(vals)
        if vals[-1] > min_v * 1.6 and vals[-1] > vals[0]:
            d.healthy = False
            d.issues.append(f"[심각] loss 발산 — 최소 {min_v:.3f} 후 {vals[-1]:.3f}로 상승")
            d.prescriptions.append("learning_rate 낮추기(÷2~5), 최소 지점 체크포인트 사용")

        # spike: 국소 급등(직전 대비 2배↑) — 복귀 여부로 심각도를 가른다.
        #   복귀한 스파이크(다음 기록이 원 수준으로 돌아옴)는 SGD의 정상 노이즈 → 정보성.
        #   복귀 안 한 스파이크만 배치/데이터 문제로 경고.
        spikes, unrecovered = [], []
        for i in range(1, len(vals)):
            if vals[i] > vals[i - 1] * 2.0 and vals[i - 1] > 1e-6:
                spikes.append(losses[i][0])
                nxt = vals[i + 1:i + 3]
                if not nxt or min(nxt) > vals[i - 1] * 1.5:
                    unrecovered.append(losses[i][0])
        if unrecovered:
            d.healthy = False
            d.issues.append(f"[주의] 복귀 없는 loss spike @ step {unrecovered[:3]} — 특정 배치·데이터 의심")
            d.prescriptions.append("해당 구간 데이터 재검토(DataCurator), batch shuffle·grad clipping 확인")
        elif spikes:
            d.issues.append(f"[정보] 일시적 spike {len(spikes)}건 @ step {spikes[:3]} — 모두 즉시 복귀 (정상 노이즈)")

        # 수렴 스텝 추정: 이동평균이 최저의 105% 안에 처음 든 지점 이후로 개선이 없으면,
        # 그 뒤 스텝은 낭비 — "얼마나 일찍 멈출 수 있었나"를 정량화해 처방.
        if len(vals) >= 30:
            w = max(5, len(vals) // 50)
            means = [sum(vals[max(0, i - w):i + 1]) / len(vals[max(0, i - w):i + 1])
                     for i in range(len(vals))]
            floor = min(means)
            conv_i = next((i for i, m in enumerate(means) if m <= floor * 1.05), len(vals) - 1)
            conv_step, last_step = losses[conv_i][0], losses[-1][0]
            if last_step and conv_step and last_step > conv_step * 2:
                wasted = (last_step - conv_step) / last_step
                d.issues.append(f"[정보] 실질 수렴 @ step ~{conv_step} — 전체 {last_step}스텝 중 "
                                f"{wasted:.0%}는 개선 없이 소모됨")
                d.prescriptions.append(
                    f"다음 학습은 실시간 감독의 조기 종료(early_stop=True, 기본값)에 맡기거나 "
                    f"steps={int(conv_step * 1.3)} 수준으로 지정 — GPU 시간 {wasted:.0%} 절약")

        # 정체: 후반 개선 미미
        tail = vals[max(0, len(vals) - 5):]
        if len(tail) >= 3 and (max(tail) - min(tail)) < 0.01 and min_v > 0.5:
            d.issues.append("[정보] 후반 loss 정체 — 이미 수렴했거나 lr 과소")
            d.prescriptions.append("수렴이면 조기 종료, 아니면 lr↑ 또는 데이터 증강")

        # overfit: eval_loss가 상승 전환
        if len(evals) >= 2:
            ev = [v for _, v in evals]
            if ev[-1] > min(ev) * 1.15:
                d.healthy = False
                d.issues.append(f"[주의] overfit — eval_loss 최소 {min(ev):.3f} 후 {ev[-1]:.3f}로 상승")
                d.prescriptions.append("early stopping, LoRA rank↓ 또는 dropout↑, 데이터 늘리기")

        if d.healthy and not d.issues:
            d.issues.append("[정상] 발산·spike·overfit 없음")
        return d
