"""사규 위반 검사기 데모 (P3 = custom_docs 의미검색 + conformance 준수판정).

신청 문장 → 사규 조항 의미검색(custom_docs) → LLM 준수판정 → 준수/위반.

실행: cd backend && PYTHONPATH=. python3 examples/demo/run_conformance.py
"""
import asyncio
import os

from dotenv import load_dotenv

load_dotenv()

from structverify.retrieval.custom_docs_source import CustomDocsDataSource
from structverify.verification.conformance import judge_conformance

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = {"llm": {"provider": "upstage"}}

# 신청 문장 (검증 대상)
CLAIMS = [
    "국내 출장 숙박비로 하루 15만원을 신청했다.",     # 제1조 한도 10만원 → 위반
    "법인카드로 20만원을 결제 신청했다.",             # 제5조 한도 30만원 → 준수
    "마케팅팀 3분기 예산으로 3억원을 신청했다.",       # 제3조 5천만~2억 → 위반(초과)
    "직무 교육비로 연 150만원을 신청했다.",           # 제8조 한도 200만원 → 준수
]


async def main():
    ds = CustomDocsDataSource(
        docs_path=os.path.join(HERE, "company_regulations.txt"),
        chunk_size=100,
        embedding={"provider": "upstage"},
    )
    print("사규 색인(Upstage) + 준수판정...\n" + "=" * 66)
    for claim in CLAIMS:
        cands = await ds.search_catalog(claim, top_k=1)
        if not cands:
            print(f"❓ 판단불가(관련 조항 없음) | {claim}")
            continue
        ev = await ds.fetch_evidence(cands[0]["id"])
        article = ev["text"] if ev else ""
        res = await judge_conformance(claim, article, CFG)
        v = res.get("verdict")
        icon = {"compliant": "✅ 준수", "violation": "⛔ 위반"}.get(v, "❓ 판단불가")
        print(f"{icon} | {claim}")
        print(f"     조항: {article.replace(chr(10), ' ')[:48]}")
        print(f"     근거: {res.get('explanation', '')[:80]}\n")


if __name__ == "__main__":
    asyncio.run(main())
