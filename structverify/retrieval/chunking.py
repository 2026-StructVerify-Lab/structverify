"""structverify.retrieval.chunking — 문서형(광범위) 데이터를 임베딩용 청크로 분할.

사규·규정·계약 등 긴 자연어 문서를 의미 단위(문단/조항)로 자르고, 너무 길면 size로
슬라이딩 윈도우 분할한다. 각 청크가 임베딩·검색의 단위가 된다.
"""
from __future__ import annotations

import re


def read_document(path: str) -> str:
    """파일 경로 → 텍스트. .pdf는 PyMuPDF(fitz)로 페이지 텍스트 추출, 그 외는 utf-8.

    custom_docs·indexing agent 공용 — CSV/문서/ PDF 어떤 정답 데이터든 텍스트로.
    """
    if path.lower().endswith(".pdf"):
        # pdfplumber 우선 — 한글 띄어쓰기 보존 (fitz는 정부 고시 PDF에서 공백을 자주 제거).
        try:
            import pdfplumber
            with pdfplumber.open(path) as pdf:
                text = "\n\n".join((pg.extract_text() or "") for pg in pdf.pages)
            if text.strip():
                return text
        except Exception:  # noqa: BLE001
            pass
        try:
            import fitz  # PyMuPDF 폴백
            with fitz.open(path) as doc:
                return "\n\n".join(p.get_text("text") for p in doc)
        except Exception:  # noqa: BLE001
            return ""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except Exception:  # noqa: BLE001
        return ""


def chunk_text(
    text: str,
    *,
    chunk_size: int = 400,
    overlap: int = 60,
) -> list[str]:
    """text → 청크 리스트.

    1) 빈 줄(문단) / 조항 마커(제N조, N., -)로 1차 분할
    2) 인접 조각을 chunk_size 이내로 병합
    3) 단일 조각이 chunk_size를 넘으면 overlap 슬라이딩으로 분할

    Args:
        chunk_size: 청크 최대 글자수
        overlap: 긴 조각 분할 시 겹치는 글자수(맥락 보존)
    """
    if not text or not text.strip():
        return []

    # 1) 문단/조항 경계로 1차 분할.
    #    조항 마커(제N조)는 *줄바꿈과 무관하게* 경계로 — PDF 추출 시 줄바꿈이 조 중간에
    #    끼어도 조가 안 깨지게. 각 조각은 공백/줄바꿈 정규화(PDF 줄나눔 아티팩트 제거).
    raw = re.split(r"(?=제\s*\d+\s*조)|\n\s*\n|\n(?=\d+[.)])", text)
    parts = [re.sub(r"\s+", " ", p).strip() for p in raw if p and p.strip()]

    _article = re.compile(r"^제?\s*\d+\s*조")   # 조항 마커로 시작하는 조각
    chunks: list[str] = []
    buf = ""
    for p in parts:
        is_article = bool(_article.match(p))
        if len(p) > chunk_size:
            # 긴 조각 → 먼저 buf flush 후 슬라이딩 분할
            if buf:
                chunks.append(buf)
                buf = ""
            step = max(1, chunk_size - overlap)
            for i in range(0, len(p), step):
                chunks.append(p[i:i + chunk_size].strip())
        elif is_article:
            # 조항(제N조)은 짧아도 *독립 청크* — 인접 조와 병합하지 않음(검색 정확도↑)
            if buf:
                chunks.append(buf)
                buf = ""
            chunks.append(p)
        elif len(buf) + len(p) + 1 <= chunk_size:
            buf = f"{buf}\n{p}".strip() if buf else p
        else:
            if buf:
                chunks.append(buf)
            buf = p
    if buf:
        chunks.append(buf)

    return [c for c in chunks if c.strip()]
