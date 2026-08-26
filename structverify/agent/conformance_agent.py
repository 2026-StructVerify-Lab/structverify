"""structverify.agent.conformance_agent — a ReAct loop for compliance checking.

The one-shot path (retrieve top-k once → judge) is fine for a small rulebook,
but breaks down when the rulebook is large: the single retrieval may miss the
one article that actually applies. This agent adds the same *adaptive retrieval*
that the KOSIS fact-verification loop uses — it iterates:

    search → judge → (inconclusive?) reflect & reformulate the query → search again

so it keeps hunting for the applicable article until it reaches a decisive
verdict (compliant / violation) or exhausts its iteration budget. A small
working memory of tried queries and inspected articles steers each reflection
and prevents repeat searches.

Retrieval and judgment are reused as-is (``CustomDocsDataSource`` +
``judge_conformance``); this module only adds the loop around them.
"""
from __future__ import annotations

from typing import Any

from structverify.utils.llm_client import LLMClient
from structverify.utils.logger import get_logger
from structverify.verification.conformance import judge_conformance

logger = get_logger(__name__)

_DECISIVE = {"compliant", "violation"}

_REFORMULATE_PROMPT = """너는 규정집에서 적용 조항을 찾는 검색 전략가다.

[판정 대상]
{statement}

지금까지의 검색으로는 적용할 조항을 확정하지 못했다 (준수/위반 판정 불가).

[이미 시도한 검색어]
{tried}

[방금 검색됐지만 적합하지 않았던 조항 일부]
{snippet}

더 적합한 조항을 찾기 위한 **새로운 검색어 하나**를 제안하라.
- 측정 대상·항목명·단위·규제 키워드 중심으로 (예: 원소명, 성분명, 표시문구, 한도 유형).
- 이미 시도한 검색어와 달라야 한다.
JSON만 출력: {{"query": "새 검색어", "reason": "왜 이 검색어인지 한 문장"}}"""


class ConformanceAgent:
    """Adaptive, iterative compliance checker over a document data source.

    Args:
        ds: A ``CustomDocsDataSource`` (or any source exposing async
            ``search_catalog(query, top_k)`` and ``fetch_evidence(id)``).
        config: Engine config (``{"llm": {...}}``) for judgment/reflection.
        max_iters: Maximum search→judge rounds before giving up.
        top_k: Candidates retrieved per search.
        votes: Self-consistency votes passed to ``judge_conformance``.
    """

    def __init__(
        self, ds: Any, config: dict | None = None, *,
        max_iters: int = 4, top_k: int = 5, votes: int = 3,
    ):
        self._ds = ds
        self._config = config or {}
        self._max_iters = max(1, max_iters)
        self._top_k = top_k
        self._votes = votes
        self._llm = LLMClient(config=(self._config or {}).get("llm", {}))

    async def check(self, statement: str) -> dict[str, Any]:
        """Run the loop and return a ``judge_conformance``-style dict.

        The returned dict carries the usual keys (``verdict``,
        ``applicable_article``, ``rule_value``, ``claim_value``, ``unit``,
        ``explanation``) plus ``iterations`` — how many rounds it took.
        """
        tried_queries: list[str] = []
        seen_articles: dict[str, str] = {}   # id → text (dedup across rounds)
        query = statement
        last_result: dict[str, Any] = {"verdict": "unverifiable", "explanation": "검색 결과 없음"}

        for i in range(1, self._max_iters + 1):
            tried_queries.append(query)

            # ── retrieve ────────────────────────────────────────────────
            logger.info(f"[에이전트][{i}회] 검색 → {query!r}")
            new_snippets = await self._retrieve(query, seen_articles)
            if new_snippets:
                top = " ".join(new_snippets[0].split())[:46]
                logger.info(
                    f"[에이전트][{i}회] 조회 → 조항 {len(seen_articles)}개 확보 "
                    f"(신규 {len(new_snippets)}개, top: {top}…)"
                )
            else:
                logger.info(
                    f"[에이전트][{i}회] 조회 → 신규 조항 없음 (누적 {len(seen_articles)}개)"
                )

            # Judge against everything gathered so far (accumulated context helps
            # when the right article surfaces only after a reformulated search).
            corpus = "\n---\n".join(seen_articles.values())
            if corpus.strip():
                last_result = await judge_conformance(
                    statement, corpus, self._config, votes=self._votes,
                )
            verdict = last_result.get("verdict")
            rv, cv = last_result.get("rule_value"), last_result.get("claim_value")
            unit = last_result.get("unit") or ""
            logger.info(
                f"[에이전트][{i}회] 판정 → {verdict}  (기준 {rv} vs 측정 {cv} {unit})"
            )

            # ── reflect: decisive verdict ends the loop ────────────────
            if verdict in _DECISIVE:
                logger.info(f"[에이전트] 확정 — {i}회 만에 종료 ({last_result.get('applicable_article')})")
                last_result["iterations"] = i
                return last_result

            # ── replan: reformulate the query and search again ─────────
            if i < self._max_iters:
                logger.info(f"[에이전트][{i}회] 판정 불가 → 검색어 재구성 시도")
                query = await self._reformulate(statement, tried_queries, new_snippets)
                if not query or query in tried_queries:
                    logger.info("[에이전트] 더 나은 검색어 없음 — 종료")
                    break

        last_result["iterations"] = i
        return last_result

    # ── tools ───────────────────────────────────────────────────────────

    async def _retrieve(self, query: str, seen: dict[str, str]) -> list[str]:
        """Search + fetch article texts; record new ones in ``seen``. Returns new snippets."""
        fresh: list[str] = []
        try:
            cands = await self._ds.search_catalog(query, top_k=self._top_k)
        except Exception as e:  # retrieval must never crash the loop
            logger.warning(f"[conformance-agent] search 실패: {e}")
            return fresh
        for c in cands:
            cid = c.get("id")
            if cid in seen:
                continue
            ev = await self._ds.fetch_evidence(cid)
            if ev and ev.get("text"):
                seen[cid] = ev["text"]
                fresh.append(ev["text"])
        return fresh

    async def _reformulate(
        self, statement: str, tried: list[str], snippets: list[str],
    ) -> str | None:
        """Ask the LLM for a better search query given what didn't work."""
        prompt = _REFORMULATE_PROMPT.format(
            statement=statement,
            tried="\n".join(f"- {q}" for q in tried),
            snippet=("\n".join(snippets)[:800] or "(없음)"),
        )
        try:
            out = await self._llm.generate_json_light(prompt)
        except Exception as e:
            logger.warning(f"[에이전트] 쿼리 재구성 실패: {e}")
            return None
        q = (out or {}).get("query")
        if isinstance(q, str) and q.strip():
            reason = str((out or {}).get("reason", "")).strip()
            logger.info(f"[에이전트] 재구성 → {q.strip()!r}" + (f"  ({reason[:40]})" if reason else ""))
            return q.strip()
        return None
