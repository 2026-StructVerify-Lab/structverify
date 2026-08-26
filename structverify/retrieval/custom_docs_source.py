"""structverify.retrieval.custom_docs_source — 문서형(광범위) 회사 데이터.

사규·규정·계약 등 긴 자연어 문서를 **청킹 → 임베딩 → 의미검색** 한다.
표형(custom_csv, 키워드)과 달리, 동의어/의역까지 매칭.

- 색인: 문서 로드 → chunk_text로 조각 → 각 조각을 EmbeddingClient(config.embedding)로 임베딩.
- 저장: in-memory (프로세스 내). 대규모는 pgvector 백엔드로 확장(계획 P3).
- 검색: 질의 임베딩 → 코사인 top-k 청크.
- 임베딩 provider는 config.embedding(hcx/openai/upstage) — 색인·질의 동일 client라 차원 self-consistent.
"""
from __future__ import annotations

import math
import os
from typing import Any

from .base import BaseDataSource, CatalogCandidate, EvidenceData
from .chunking import chunk_text, read_document
from .registry import register_datasource
from structverify.utils.embedding_client import EmbeddingClient
from structverify.utils.logger import get_logger

logger = get_logger(__name__)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


@register_datasource("custom_docs")
class CustomDocsDataSource(BaseDataSource):
    """문서형 회사 데이터 — 청킹 후 임베딩 → 의미검색 (in-memory).

    config 예 (data_sources.custom_docs):
        docs_path: "./uploads/regulations"   # .txt/.md 파일 또는 디렉토리
        chunk_size: 400
        chunk_overlap: 60
        top_k: 5
        embedding: { provider: "upstage" }    # 색인·질의 임베딩 provider
    """

    name = "custom_docs"

    def __init__(self, **config: Any):
        self.config = config
        self.docs_path = (
            config.get("docs_path") or config.get("csv_path")
            or config.get("base_path") or ""
        )
        self.chunk_size = int(config.get("chunk_size", 400))
        self.overlap = int(config.get("chunk_overlap", 60))
        self.top_k_default = int(config.get("top_k", 5))
        self._client = EmbeddingClient(config.get("embedding") or {})
        self._index: list[dict[str, Any]] | None = None  # [{id, text, vec}]
        logger.info(
            f"[CustomDocsDataSource] docs_path={self.docs_path!r} "
            f"chunk_size={self.chunk_size} provider={self._client.provider}"
        )

    def _load_text(self) -> str:
        p = self.docs_path
        if not p or not os.path.exists(p):
            logger.warning(f"[CustomDocsDataSource] 경로 없음: {p!r}")
            return ""
        if os.path.isdir(p):
            texts = [
                read_document(os.path.join(p, fn))
                for fn in sorted(os.listdir(p))
                if fn.lower().endswith((".txt", ".md", ".pdf"))
            ]
            return "\n\n".join(t for t in texts if t)
        return read_document(p)

    async def _ensure_index(self) -> None:
        """최초 검색 시 1회: 문서 로드 → 청킹 → 임베딩 (in-memory)."""
        if self._index is not None:
            return
        chunks = chunk_text(
            self._load_text(), chunk_size=self.chunk_size, overlap=self.overlap,
        )
        idx: list[dict[str, Any]] = []
        for i, c in enumerate(chunks):
            vec = await self._client.embed(c, role="passage")   # 문서 색인 → passage 모델
            if vec is None:
                logger.warning(f"[CustomDocsDataSource] 청크 {i} 임베딩 실패 — skip")
                continue
            idx.append({"id": f"chunk#{i}", "text": c, "vec": vec})
        self._index = idx
        logger.info(
            f"[CustomDocsDataSource] 색인 완료: {len(idx)}/{len(chunks)} 청크 임베딩 "
            f"(provider={self._client.provider}, dim={len(idx[0]['vec']) if idx else 0})"
        )

    async def build_index(self) -> int:
        """색인을 즉시 빌드하고 청크 수 반환 (업로드 직후 호출용)."""
        await self._ensure_index()
        return len(self._index or [])

    async def search_catalog(
        self, query: str, category: list[str] | None = None,
        top_k: int | None = None, context: dict[str, Any] | None = None,
    ) -> list[CatalogCandidate]:
        await self._ensure_index()
        if not self._index:
            return []
        qv = await self._client.embed(query, role="query")   # 검색어 → query 모델
        if qv is None:
            logger.warning("[CustomDocsDataSource] 질의 임베딩 실패")
            return []
        scored = sorted(
            ((_cosine(qv, it["vec"]), it) for it in self._index),
            key=lambda x: x[0], reverse=True,
        )
        k = top_k or self.top_k_default
        out: list[CatalogCandidate] = [
            {
                "id": it["id"],
                "name": it["text"][:40].replace("\n", " "),
                "score": round(float(sc), 4),
            }
            for sc, it in scored[:k]
        ]
        logger.info(
            f"[CustomDocsDataSource] search(query={query!r}): "
            f"{len(out)}개 (top={out[0]['score'] if out else None})"
        )
        return out

    async def fetch_evidence(
        self, candidate_id: str, params: dict[str, Any] | None = None,
        workspace: Any = None,
    ) -> EvidenceData | None:
        """검색된 청크 텍스트를 근거로 반환. (문서형 — 수치 없음, 텍스트가 근거)

        수치 규정(예: '한도는 10만원')이면 후속 단계에서 텍스트→값 추출/LLM 준수판정 필요.
        """
        if self._index is None:
            await self._ensure_index()
        it = next((x for x in (self._index or []) if x["id"] == candidate_id), None)
        if it is None:
            return None
        return {
            "value": None,
            "unit": "",
            "time_period": "",
            "text": it["text"],       # 검색된 규정 조각 (근거)
            "source": "custom_docs",
            "indicator": candidate_id,
        }
