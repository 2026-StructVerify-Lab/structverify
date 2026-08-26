"""제품 안전기준 준수 검사 데모 — 진짜 임베딩 파이프라인.

안전기준 원문(product_safety_regulations.txt) → custom_docs 청킹+Upstage 임베딩 → 의미검색
제품 시험성적서 측정값(측정 표현은 규정과 다르게) → 관련 조항 검색 → conformance 준수판정.

실행: cd backend && PYTHONPATH=. python3 examples/demo/run_product_safety.py
"""
import asyncio
import os

from dotenv import load_dotenv

load_dotenv()

from structverify.retrieval.custom_docs_source import CustomDocsDataSource
from structverify.verification.conformance import judge_conformance

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = {"llm": {"provider": "upstage"}}

# 시험성적서 측정 항목 — 규정 원문과 *다른 표현*(영문 원소명·동의어)으로 작성 → 임베딩 필요
TEST_REPORT = [
    "본 제품에서 Pb(연) 성분이 25㎍/g 검출되었다.",          # 제1조 납 한도 20 → 위반
    "아르세닉(비소) 함량은 3㎍/g으로 측정되었다.",           # 제2조 비소 한도 5 → 준수
    "세균 총수(총호기성생균수)가 1,500 CFU/g으로 나왔다.",   # 제7조 미생물 한도 1000 → 위반
    "이 완구의 연(Pb) 총함량은 250mg/kg이다.",              # 제8조 어린이 총납 300 → 준수
    "제품의 니켈 검출량은 8㎍/g이다.",                       # 제4조 니켈(그밖) 10 → 준수
]


async def main():
    ds = CustomDocsDataSource(
        docs_path=os.path.join(HERE, "product_safety_regulations.pdf"),   # ← 진짜 PDF
        chunk_size=120,
        embedding={"provider": "upstage"},
    )
    print("안전기준 청킹+Upstage 임베딩 색인 → 시험성적서 준수판정\n" + "=" * 68)
    n_ok = n_bad = 0
    for line in TEST_REPORT:
        cands = await ds.search_catalog(line, top_k=3)   # 유사 조항 여러 개 → LLM이 단위 맞는 것 선택
        articles = []
        for c in cands:
            ev = await ds.fetch_evidence(c["id"])
            if ev and ev.get("text"):
                articles.append(ev["text"])
        article = "\n---\n".join(articles)
        res = await judge_conformance(line, article, CFG)
        v = res.get("verdict")
        icon = {"compliant": "✅ 적합", "violation": "⛔ 부적합(기준초과)"}.get(v, "❓ 판단불가")
        n_ok += v == "compliant"
        n_bad += v == "violation"
        print(f"{icon} | {line}")
        print(f"     근거: {(res.get('explanation') or '')[:82]}\n")
    print("=" * 68)
    print(f"적합 {n_ok} · 부적합 {n_bad}")


if __name__ == "__main__":
    asyncio.run(main())
