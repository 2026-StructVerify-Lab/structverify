"""
sv_platform.api.routes.config — /v1/config (테넌트별 BYO 설정)

- GET : 현재 테넌트의 LLM/임베딩 provider·키설정여부·허용오차
- PUT : 설정 변경 (provider·API키·tolerance)
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from sv_platform.api.middleware.auth import AuthContext, get_auth
from sv_platform.tenant_config import get_config, set_config


router = APIRouter(prefix="/v1/config", tags=["config"])


class ConfigPatch(BaseModel):
    llm_provider: str | None = None          # hcx | openai | upstage | gemini
    llm_api_key: str | None = None           # 사용자 키 (비우면 서버 기본값 유지)
    embedding_provider: str | None = None
    embedding_api_key: str | None = None
    tolerance_percent: float | None = None


@router.get("")
async def read_config(ctx: AuthContext = Depends(get_auth)):
    return get_config(ctx.tenant_id)


@router.put("")
async def update_config(patch: ConfigPatch, ctx: AuthContext = Depends(get_auth)):
    return set_config(ctx.tenant_id, patch.model_dump(exclude_none=True))
