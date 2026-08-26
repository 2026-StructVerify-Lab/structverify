"""structverify.training.evalgate — EvalGate (학습된 모델을 *검증 엔진으로* 자가평가).

StructVerify만 할 수 있는 셀프-루프: 라벨된 eval 셋(확정 정답)으로 base vs 파인튜닝 모델의
검증 정확도를 재고, 좋아졌을 때만 어댑터 채택(회귀 방지). GPU 불필요(엔진이 알아서 추론).

eval 셋 포맷(라벨): [{"claim": "...", "expected": "match|mismatch|unverifiable"}, ...]
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class EvalResult:
    n: int = 0
    correct: int = 0
    by_verdict: dict[str, dict] = field(default_factory=dict)   # expected → {n, correct}

    @property
    def accuracy(self) -> float:
        return self.correct / self.n if self.n else 0.0

    def summary(self) -> str:
        parts = [f"정확도 {self.accuracy:.1%} ({self.correct}/{self.n})"]
        for k, v in sorted(self.by_verdict.items()):
            parts.append(f"{k} {v['correct']}/{v['n']}")
        return " · ".join(parts)


@dataclass
class GateDecision:
    before: EvalResult
    after: EvalResult
    margin: float
    accepted: bool
    reason: str

    def summary(self) -> str:
        mark = "✅ 채택" if self.accepted else "⛔ 거부"
        return (f"🚦 EvalGate — {mark}\n"
                f"  before: {self.before.summary()}\n"
                f"  after : {self.after.summary()}\n"
                f"  Δ정확도 {self.after.accuracy - self.before.accuracy:+.1%} (margin {self.margin:+.1%}) — {self.reason}")


def _claim_verdict(report: Any) -> str:
    """Report → 대표 판정. mismatch > match > unverifiable 우선(거짓을 놓치지 않게)."""
    verds = [str(getattr(r, "verdict", "") or "") for r in report]
    for pref in ("mismatch", "match", "unverifiable"):
        if pref in verds:
            return pref
    return verds[0] if verds else "unverifiable"


class EvalGate:
    """검증 엔진(Verifier) 재사용해 라벨 셋에 대한 정확도 측정 + 채택 판정."""

    def __init__(self, engine: Any):
        self.engine = engine

    def score(self, labeled: list[dict], engine: Any | None = None) -> EvalResult:
        eng = engine or self.engine
        res = EvalResult()
        for row in labeled:
            claim = str(row.get("claim", "")).strip()
            exp = str(row.get("expected", "")).strip()
            if not claim or not exp:
                continue
            try:
                report = eng.verify(claim)
                got = _claim_verdict(report)
            except Exception:  # noqa: BLE001 — 개별 실패는 오답 처리
                got = "unverifiable"
            b = res.by_verdict.setdefault(exp, {"n": 0, "correct": 0})
            res.n += 1
            b["n"] += 1
            if got == exp:
                res.correct += 1
                b["correct"] += 1
        return res

    def evaluate(self, labeled: list[dict], *, tuned_engine: Any,
                 margin: float = 0.0) -> GateDecision:
        """base(self.engine) vs tuned_engine 정확도 비교 → 채택/거부.

        tuned_engine = 어댑터 로드된 Verifier (provider=local + adapter 서빙).
        margin: after가 before보다 이만큼은 나아야 채택(기본 0 = 안 나빠지면 채택).
        """
        before = self.score(labeled, self.engine)
        after = self.score(labeled, tuned_engine)
        gain = after.accuracy - before.accuracy
        accepted = gain >= margin
        reason = ("개선됨" if gain > 0 else "동일" if gain == 0 else "악화") + \
                 (" → 채택" if accepted else " → 거부(회귀 방지)")
        return GateDecision(before, after, margin, accepted, reason)
