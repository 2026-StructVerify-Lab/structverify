"""색인 전략 ReAct 에이전트 데모 (P1).

단순 API 호출이 아니라: 에이전트가 도구로 데이터를 조사(peek/columns/grep/stats)하며
여러 스텝 추론 → IndexingPlan 결정. 관찰·판단은 workspace 파일에 기록(기억).

실행: cd backend && PYTHONPATH=. python3 examples/demo/run_planner.py
"""
import asyncio
import os

from dotenv import load_dotenv

load_dotenv()

from structverify.agent.indexing_agent import IndexingAgent

HERE = os.path.dirname(os.path.abspath(__file__))
WS_ROOT = os.path.join(HERE, "_indexing_ws")
CFG = {"llm": {"provider": "upstage"}, "embedding": {"provider": "upstage"}}

CASES = [
    ("표형 예산 규칙 CSV", os.path.join(HERE, "budget_rules.csv"), "budget"),
    ("문서형 사규 텍스트", os.path.join(HERE, "company_regulations.txt"), "rules"),
]


async def main():
    agent = IndexingAgent(CFG, workspace_root=WS_ROOT)
    for label, path, rid in CASES:
        print("=" * 66)
        print(f"■ {label}")
        plan = await agent.run(path, run_id=rid)
        for k in ("datasource", "search_mode", "verdict_mode"):
            print(f"  {k:12s}: {plan.get(k)}")
        if plan.get("chunking"):
            print(f"  chunking    : {plan['chunking']}")
        print(f"  근거        : {plan.get('rationale')}")
        # 파일 메모리(trace) 몇 줄 — '에이전트가 도구로 조사한 흔적'
        trace = agent.ws.read_text(f"{rid}/trace.md")
        steps = [ln for ln in trace.splitlines() if ln.startswith("- 행동:")]
        print(f"  탐색 스텝   : {len(steps)}회 → {WS_ROOT}/{rid}/trace.md")
        for s in steps:
            print(f"     {s}")


if __name__ == "__main__":
    asyncio.run(main())
