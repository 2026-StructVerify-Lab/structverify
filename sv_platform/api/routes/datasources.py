"""
sv_platform.api.routes.datasources — /v1/datasources

- GET  : tenant가 쓸 수 있는 소스 목록 (KOSIS + 등록한 회사 규정)
- POST : 회사 규정(정답 데이터) 파일 업로드 → custom_docs 색인 → 등록
         (업로드 규정은 검증 시 datasources=[<id>] 로 지정 → conformance 준수판정)
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Form, UploadFile

from sv_platform.api.middleware.auth import AuthContext, get_auth
from sv_platform.sources_registry import list_sources, register_source


router = APIRouter(prefix="/v1/datasources", tags=["datasources"])

_UPLOAD_ROOT = os.path.join("uploads", "sources")

_KOSIS = {
    "id": "kosis",
    "name": "KOSIS (공공)",
    "type": "kosis",
    "status": "ready",
    "row_count": None,
    "created_at": datetime(1970, 1, 1, tzinfo=timezone.utc).isoformat(),
}


@router.get("")
async def list_datasources(ctx: AuthContext = Depends(get_auth)):
    """KOSIS(기본) + 현재 tenant가 등록한 회사 규정 소스."""
    return [_KOSIS, *list_sources(ctx.tenant_id)]


@router.post("")
async def register_datasource(
    file: UploadFile,
    name: str = Form(""),
    ctx: AuthContext = Depends(get_auth),
):
    """회사 규정(PDF/txt) 업로드 → custom_docs 청킹+임베딩 색인 → 소스 등록.

    임베딩 provider는 config.embedding 을 따름 (HCX 키 없으면 config에서 upstage로).
    반환: {id, name, type:"custom_docs", chunks, status}
    """
    tenant_dir = os.path.join(_UPLOAD_ROOT, str(ctx.tenant_id))
    os.makedirs(tenant_dir, exist_ok=True)
    path = os.path.join(tenant_dir, file.filename)
    with open(path, "wb") as f:
        f.write(await file.read())

    # 테넌트 BYO 설정 — 임베딩 provider + 사용자 키(없으면 서버 env 폴백)
    from sv_platform.tenant_config import build_engine_config
    emb_cfg = build_engine_config(ctx.tenant_id)["embedding"]
    return await register_source(ctx.tenant_id, name or file.filename, path, emb_cfg)
