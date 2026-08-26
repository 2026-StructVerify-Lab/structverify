"""예산 승인 판정기 데모 — 규칙(한도) ↔ 신청서, ≤/≥ 연산자 판정.

정답 데이터 = 예산 승인 규칙(custom_csv, operator 컬럼).
검증 대상   = 예산·경비 신청서(문서).
LLM(Upstage)이 신청서에서 금액 추출 → 규칙 조회 → 규칙 operator로 승인/반려.

핵심 2가지:
  ① check-worthiness 도메인 주입 — policy 도메인팩(claim_worthiness_examples)으로
     '신청/한도' 문장도 검증대상이 되게 (config.domain_packs_dir).
  ② 규칙 operator(<=,>=,=) 판정 — decide_verdict_agent_fetch가 evidence.operator로
     신청값이 한도를 지켰는지 → MATCH(승인)/MISMATCH(반려).

실행: cd backend && PYTHONPATH=. python3 examples/demo/run_budget.py
"""
import asyncio
import os

from dotenv import load_dotenv

load_dotenv()

from structverify.storage import db_manager as _dbm


async def _noop(*a, **k):
    return None


_dbm.DBManager.save_claims = _noop
_dbm.DBManager.save_results = _noop
_dbm.DBManager.save_document = _noop

from structverify.core.config_loader import load_config
import structverify

HERE = os.path.dirname(os.path.abspath(__file__))

cfg = load_config()
cfg["llm"]["provider"] = "upstage"
cfg.setdefault("data_sources", {})
cfg["data_sources"]["enabled"] = ["custom_csv"]
cfg["data_sources"].setdefault("custom_csv", {})
cfg["data_sources"]["custom_csv"]["csv_path"] = os.path.join(HERE, "budget_rules.csv")
# ① check-worthiness 도메인 주입 — 데모 전용 domain-packs 사용
cfg["domain_packs_dir"] = os.path.join(HERE, "domain-packs")

DOC = """[2026년 예산·경비 신청 내역]
마케팅팀은 2026년 예산으로 6000만원을 신청했다.
2026년 출장비로 80만원을 신청했다.
2026년 법인카드로 50만원을 신청했다."""


async def main():
    print("신청서:\n" + DOC + "\n" + "=" * 64)
    report = await structverify.verify_text(DOC, config=cfg)
    print("=" * 64)
    for r in report.results:
        ev = getattr(r, "evidence", None)
        limit = getattr(ev, "official_value", None)
        v = str(r.verdict).split(".")[-1]
        decision = "✅ 승인" if v == "MATCH" else ("⛔ 반려" if v == "MISMATCH" else "❓ 확인불가")
        expl = (getattr(r, "explanation", "") or "")[:70]
        print(f"{decision} | 한도={limit} | {expl}")


if __name__ == "__main__":
    asyncio.run(main())
