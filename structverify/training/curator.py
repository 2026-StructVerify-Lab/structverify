"""structverify.training.curator — DataCurator (학습셋 품질 검사, 코어·GPU 불필요).

export/seed 데이터셋을 학습 전에 점검:
  · 포맷 유효성 (messages 3-turn, 빈 응답 없음)
  · 태스크별 출력 검증 (schema/verdict = JSON 파싱, sql = 읽기전용 SELECT)
  · 중복 제거 (같은 user→assistant)
  · 태스크 분포(편중) 리포트
나쁜 샘플은 *사유와 함께* 격리(quarantine)하고, 통과한 것만 clean 셋으로 반환.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

_FORBIDDEN_SQL = re.compile(
    r"\b(insert|update|delete|drop|alter|create|merge|truncate|grant|revoke)\b", re.IGNORECASE)


@dataclass
class CurationReport:
    total: int = 0
    kept: int = 0
    dropped: list[dict] = field(default_factory=list)   # [{reason, sample}]
    by_task: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [f"[DataCurator] 총 {self.total} → 통과 {self.kept} · 격리 {len(self.dropped)}"]
        if self.by_task:
            dist = ", ".join(f"{k} {v}" for k, v in sorted(self.by_task.items()))
            lines.append(f"  태스크 분포(통과): {dist}")
        for w in self.warnings:
            lines.append(f"  ⚠ {w}")
        for d in self.dropped[:12]:
            lines.append(f"  ✗ 격리({d['reason']}): {d['sample'][:70]}")
        if len(self.dropped) > 12:
            lines.append(f"  … 외 {len(self.dropped) - 12}건")
        return "\n".join(lines)


def _valid_json_output(text: str) -> bool:
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return False
    try:
        json.loads(m.group(0))
        return True
    except json.JSONDecodeError:
        return False


def _valid_sql_output(text: str) -> bool:
    s = text.strip().rstrip(";").strip()
    if not re.match(r"(?is)^\s*(with|select)\b", s):
        return False
    if ";" in s or _FORBIDDEN_SQL.search(s):
        return False
    return bool(re.search(r"(?is)\bfrom\b", s))


class DataCurator:
    """학습셋 품질 게이트. curate(rows) → (clean_rows, CurationReport)."""

    def curate(self, rows: list[dict], *, min_per_task: int = 3) -> tuple[list[dict], CurationReport]:
        rep = CurationReport(total=len(rows))
        seen: set = set()
        clean: list[dict] = []
        for row in rows:
            reason = self._reject_reason(row)
            key = self._dedup_key(row)
            if reason is None and key in seen:
                reason = "중복"
            if reason is not None:
                rep.dropped.append({"reason": reason, "sample": self._preview(row)})
                continue
            seen.add(key)
            clean.append(row)
            t = str(row.get("task", "?"))
            rep.by_task[t] = rep.by_task.get(t, 0) + 1
        rep.kept = len(clean)
        # 편중 경고 — 절대 과소 + 상대 편중(전체의 5% 미만) 둘 다 잡는다.
        for t, n in rep.by_task.items():
            if n < min_per_task:
                rep.warnings.append(f"태스크 '{t}' 예시 {n}개 — {min_per_task}개 미만(과소). 보강 권장")
            elif len(rep.by_task) > 1 and rep.kept and n / rep.kept < 0.05:
                rep.warnings.append(
                    f"태스크 '{t}' {n}건 ({n/rep.kept:.1%}) — 편중. 이 태스크는 학습 효과가 미미할 수 "
                    f"있음 (generate_dataset·build_example로 보강하거나 학습 대상에서 제외 검토)")
        if not rep.by_task:
            rep.warnings.append("통과한 예시가 없음 — 포맷 확인 필요")
        return clean, rep

    # ── 내부 ──
    @staticmethod
    def _msgs(row: dict) -> list[dict]:
        return row.get("messages") or []

    def _reject_reason(self, row: dict) -> str | None:
        msgs = self._msgs(row)
        if len(msgs) < 2:
            return "messages 부족"
        roles = [m.get("role") for m in msgs]
        if "user" not in roles or "assistant" not in roles:
            return "user/assistant 누락"
        out = next((m.get("content", "") for m in msgs if m.get("role") == "assistant"), "")
        if not str(out).strip():
            return "빈 응답"
        task = row.get("task")
        if task in ("schema", "verdict") and not _valid_json_output(out):
            return "JSON 출력 아님"
        if task == "sql" and not _valid_sql_output(out):
            return "안전한 SELECT 아님"
        return None

    @staticmethod
    def _dedup_key(row: dict):
        msgs = row.get("messages") or []
        u = next((m.get("content") for m in msgs if m.get("role") == "user"), "")
        a = next((m.get("content") for m in msgs if m.get("role") == "assistant"), "")
        return (str(u).strip(), str(a).strip())

    @staticmethod
    def _preview(row: dict) -> str:
        msgs = row.get("messages") or []
        u = next((m.get("content") for m in msgs if m.get("role") == "user"), "")
        return str(u).replace("\n", " ")[:80]
