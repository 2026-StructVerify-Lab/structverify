"""structverify.training.monitor — 학습 실시간 감독 (🩺 TrainDoctor live).

레시피(HF Trainer 콜백)가 매 로그 스텝마다 :class:`LossMonitor` 에 loss를 먹이면,
모니터가 ① 상태 판정(정상/스파이크/발산/plateau)과 ② 터미널 한 줄 UI 문자열을 돌려준다.
순수 파이썬(토치 불필요)이라 코어에서 단위테스트 가능.

터미널 UI 한 줄 예::

    🧠 1234/2496 ▓▓▓▓▓▓░░░░░░ 49% · loss 0.114 ▂▁▁▁▁▁ · lr 1.2e-4 · ETA 1:12:03 · 🩺 수렴 유지
"""
from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass, field

_SPARK = "▁▂▃▄▅▆▇█"

# ── 터미널 색 (v0.3.2 팔레트) ────────────────────────────────────────────────
_ANSI = {"cyan": "\x1b[38;5;117m", "spark": "\x1b[38;5;111m", "dim": "\x1b[2m",
         "bold": "\x1b[1m", "green": "\x1b[38;5;114m", "amber": "\x1b[38;5;179m",
         "red": "\x1b[38;5;210m", "reset": "\x1b[0m"}


def _color_enabled() -> bool:
    """NO_COLOR면 끔, SV_COLOR=1이면 강제 켬, 그 외엔 tty 감지."""
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("SV_COLOR"):
        return True
    try:
        return sys.stderr.isatty()
    except Exception:  # noqa: BLE001
        return False


def _c(name: str, s: str, on: bool) -> str:
    return f"{_ANSI[name]}{s}{_ANSI['reset']}" if on else s


def sparkline(values: list[float], width: int = 8) -> str:
    """최근 값들을 ▁▂▃ 스파크라인으로. 값이 없으면 빈 문자열."""
    if not values:
        return ""
    vs = values[-width:]
    lo, hi = min(vs), max(vs)
    span = (hi - lo) or 1.0
    return "".join(_SPARK[int((v - lo) / span * (len(_SPARK) - 1))] for v in vs)


def _fmt_eta(seconds: float) -> str:
    s = max(0, int(seconds))
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


@dataclass
class LossMonitor:
    """loss 흐름을 감시해 상태를 판정하는 감독 코어.

    Args:
        patience: 이만큼의 스텝 동안 개선이 없으면 plateau (early stop 후보).
        min_steps: 이 스텝 전에는 절대 early stop 하지 않음 (워밍업 보호).
        window: 이동평균 창 크기.
        improve_eps: "개선"으로 인정할 최소 상대 하락폭 (예: 0.02 = 2%).
        spike_ratio: 이동평균 대비 이 배수를 넘으면 스파이크로 기록.
        diverge_ratio: 이동평균이 최저 대비 이 배수를 넘어 유지되면 발산 판정.
    """

    patience: int = 200
    min_steps: int = 120
    window: int = 20
    improve_eps: float = 0.02
    spike_ratio: float = 3.0
    diverge_ratio: float = 2.0

    losses: list[float] = field(default_factory=list)
    means: list[float] = field(default_factory=list)      # 이동평균 궤적 (스파크라인용)
    spikes: list[int] = field(default_factory=list)       # 스파이크 발생 스텝
    best_mean: float | None = None
    best_step: int = 0
    step: int = 0
    status: str = "워밍업"
    should_stop: bool = False
    stop_reason: str = ""
    _diverge_run: int = 0

    def update(self, step: int, loss: float) -> str:
        """한 로그 스텝 반영 → 현재 상태 문자열 반환."""
        self.step = step
        self.losses.append(loss)
        mean = sum(self.losses[-self.window:]) / min(len(self.losses), self.window)
        self.means.append(mean)

        warm = len(self.losses) < self.window
        if warm:
            self.status = "워밍업"
            return self.status

        # 스파이크: 단일 loss가 이동평균의 spike_ratio배 초과
        if loss > mean * self.spike_ratio and loss > 0.05:
            self.spikes.append(step)

        # 개선 추적 (이동평균 기준)
        if self.best_mean is None or mean < self.best_mean * (1 - self.improve_eps):
            self.best_mean = mean
            self.best_step = step

        # 발산: 이동평균이 최저 대비 크게 나빠진 채 유지
        if self.best_mean and mean > self.best_mean * self.diverge_ratio:
            self._diverge_run += 1
        else:
            self._diverge_run = 0
        if self._diverge_run >= self.window:
            self.status = "발산 의심"
            if step >= self.min_steps:
                self.should_stop = True
                self.stop_reason = (
                    f"step {step}: 이동평균 loss {mean:.4f} — 최저 {self.best_mean:.4f} 대비 "
                    f"{self.diverge_ratio}배 이상으로 {self.window}스텝 유지 (발산). lr을 낮춰 재시도 권장."
                )
            return self.status

        # plateau: patience 스텝 동안 개선 없음
        stale = step - self.best_step
        if stale >= self.patience:
            self.status = f"수렴 완료 (개선 없음 {stale}스텝)"
            if step >= self.min_steps:
                self.should_stop = True
                self.stop_reason = (
                    f"step {step}: {stale}스텝 동안 이동평균 개선 없음 (최저 {self.best_mean:.4f}, "
                    f"step {self.best_step}). 더 학습해도 이득이 없어 조기 종료합니다."
                )
        elif stale >= self.patience // 2:
            self.status = "수렴 유지"
        else:
            self.status = "학습 중"
        return self.status

    # ── 터미널 UI ───────────────────────────────────────────────────────────
    def render(self, max_steps: int, started_at: float, lr: float | None = None,
               width: int = 12, color: bool | None = None) -> str:
        """현재 상태를 터미널 한 줄로 (tty면 색 포함 — NO_COLOR/SV_COLOR로 제어)."""
        on = _color_enabled() if color is None else color
        frac = self.step / max_steps if max_steps else 0.0
        filled = int(frac * width)
        bar = "▓" * filled + "░" * (width - filled)
        loss = self.losses[-1] if self.losses else float("nan")
        spark = sparkline(self.means)
        elapsed = time.time() - started_at
        eta = _fmt_eta(elapsed / frac - elapsed) if frac > 0.005 else "--:--"
        st_color = ("red" if "발산" in self.status
                    else "amber" if self.status == "워밍업" else "green")
        parts = [
            "🧠 " + _c("cyan", f"{self.step}/{max_steps} {bar} {frac*100:3.0f}%", on),
            _c("bold", f"loss {loss:.3f}", on) + " " + _c("spark", spark, on),
        ]
        if lr:
            parts.append(_c("dim", f"lr {lr:.1e}", on))
        parts.append(_c("dim", f"ETA {eta}", on))
        if self.spikes:
            parts.append(_c("amber", f"⚡{len(self.spikes)}", on))
        parts.append("🩺 " + _c(st_color, self.status, on))
        return " · ".join(parts)

    def summary(self) -> str:
        """학습 종료 시 요약 (레시피가 마지막에 출력)."""
        if not self.losses:
            return "🩺 기록된 loss 없음"
        lines = [
            f"🩺 실시간 감독 요약 — {self.step}스텝 관찰",
            f"  loss {self.losses[0]:.3f} → {self.losses[-1]:.3f} "
            f"(이동평균 최저 {self.best_mean:.4f} @ step {self.best_step})",
        ]
        if self.spikes:
            shown = ", ".join(str(s) for s in self.spikes[:5])
            more = f" 외 {len(self.spikes)-5}건" if len(self.spikes) > 5 else ""
            lines.append(f"  ⚡ 스파이크 {len(self.spikes)}건 (step {shown}{more}) — 모두 복귀함")
        # 조기 종료 사유(✂)는 정지 시점에 콜백이 이미 출력하므로 여기선 상태만.
        lines.append(f"  상태: {self.status}")
        return "\n".join(lines)
