"""문서형 회사 데이터 — 청킹 후 임베딩 → 의미검색 데모.

사규(company_regulations.txt)를 조항 단위로 청킹 → Upstage로 임베딩 → 의미검색.
키워드로는 못 잡는 *동의어/의역* 질의가 올바른 조항을 찾는지 확인.

실행: cd backend && PYTHONPATH=. python3 examples/demo/run_docs.py
"""
import asyncio
import os

from dotenv import load_dotenv

load_dotenv()

from structverify.retrieval.custom_docs_source import CustomDocsDataSource

HERE = os.path.dirname(os.path.abspath(__file__))

# 의역 질의(왼쪽) — 규정 원문 표현과 다르게 물어봄 (키워드론 실패)
QUERIES = [
    "출장 가서 잘 때 쓸 수 있는 돈 얼마까지 돼?",   # → 제1조 출장비
    "밤늦게 일하면 수당 얼마 더 줘?",              # → 제2조 야간근무
    "회사 카드로 한 번에 얼마까지 긁을 수 있어?",   # → 제5조 법인카드
    "큰 금액 외주 맡길 때 누구 결재 받아야 해?",     # → 제6조 계약 승인
    "집에서 일해도 돼?",                          # → 제7조 재택근무
]


async def main():
    ds = CustomDocsDataSource(
        docs_path=os.path.join(HERE, "company_regulations.txt"),
        chunk_size=100,   # 조항이 짧아 조별 1청크가 되도록 (200이면 여러 조가 한 청크로 병합)
        embedding={"provider": "upstage"},   # HCX 키 없이 Upstage 임베딩
    )
    print("사규 청킹 + Upstage 임베딩 색인 중...\n" + "=" * 64)
    for q in QUERIES:
        cands = await ds.search_catalog(q, top_k=1)
        if not cands:
            print(f"[미검색] {q}")
            continue
        ev = await ds.fetch_evidence(cands[0]["id"])
        snippet = (ev["text"] if ev else "").replace("\n", " ")[:55]
        print(f"질의: {q}")
        print(f"  → (유사도 {cands[0]['score']}) {snippet}\n")


if __name__ == "__main__":
    asyncio.run(main())
