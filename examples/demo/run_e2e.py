"""full verify_text E2E — LLM층 안 건너뜀.

문서 텍스트 → (Upstage LLM) 주장추출·스키마유도 → custom_csv(회사 규정) 검색 → 결정론 판정.
DB 저장(save_*)만 no-op 패치(로컬 Postgres 불필요). 임베딩/HCX 불필요(custom_csv=키워드).

실행: cd backend && PYTHONPATH=. python3 examples/demo/run_e2e.py
"""
import asyncio
import os

from dotenv import load_dotenv

load_dotenv()  # UPSTAGE_API_KEY

# ── DB 저장 no-op (검증 로직과 무관 — 로컬 Postgres 없이 돌리기) ──
from structverify.storage import db_manager as _dbm


async def _noop(*a, **k):
    return None


_dbm.DBManager.save_claims = _noop
_dbm.DBManager.save_results = _noop
_dbm.DBManager.save_document = _noop

from structverify.core.config_loader import load_config
import structverify

HERE = os.path.dirname(os.path.abspath(__file__))

# ── config: 기본값 로드 후 provider=upstage + custom_csv(회사 규정) 주입 ──
cfg = load_config()
cfg["llm"]["provider"] = "upstage"          # provider 한 줄만 — 키/모델/소스는 코드가 알아서
cfg.setdefault("data_sources", {})
cfg["data_sources"]["enabled"] = ["custom_csv"]   # default_source는 enabled[0]로 자동 폴백
cfg["data_sources"].setdefault("custom_csv", {})
cfg["data_sources"]["custom_csv"]["csv_path"] = os.path.join(HERE, "factcheck_public_enterprise.csv")

# 팩트체크(공기업 지표) — 기본 check-worthiness 프롬프트가 받아주는 통계형 주장.
DOC = """한국전력공사의 2023년 부채비율은 480%로 나타났다.
한국토지주택공사의 2022년 공공주택 공급실적은 105000호였다."""


async def main():
    print("문서:\n" + DOC + "\n" + "=" * 60)
    report = await structverify.verify_text(DOC, config=cfg)
    print("=" * 60)
    for r in report.results:
        ev = getattr(r, "evidence", None)
        official = getattr(ev, "official_value", None)
        expl = getattr(r, "explanation", "") or ""
        print(f"[{r.verdict}] 규정기준={official} | {expl[:80]}")
    print("\n분포:", getattr(report, "verdict_distribution", None))


if __name__ == "__main__":
    asyncio.run(main())
