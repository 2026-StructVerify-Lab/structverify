"""sv_platform.tenant_config — 테넌트별 LLM/임베딩 설정 (BYO 제어판).

SaaS 사용자가 자기 provider·API키·허용오차를 설정하면, 검증 시 그 값으로 엔진을 구동한다.
키가 비어있으면 서버 .env 의 기본 키 사용.
[범위] 인메모리 (서버 재시작 시 초기화). 영속화·암호화는 후속.
"""
from __future__ import annotations

from typing import Any

# tenant_id(str) → {llm_provider, llm_api_key, embedding_provider, embedding_api_key, tolerance_percent}
_CONFIG: dict[str, dict[str, Any]] = {}

_DEFAULT: dict[str, Any] = {
    "llm_provider": "upstage",
    "llm_api_key": "",              # 비어있으면 서버 .env 사용
    "embedding_provider": "upstage",
    "embedding_api_key": "",
    "tolerance_percent": 1.0,
}

_FIELDS = ("llm_provider", "llm_api_key", "embedding_provider",
           "embedding_api_key", "tolerance_percent")


def get_config(tenant_id: Any) -> dict[str, Any]:
    """UI 표시용 — 키는 값 대신 *설정 여부(bool)* 만 노출."""
    c = {**_DEFAULT, **_CONFIG.get(str(tenant_id), {})}
    return {
        "llm_provider": c["llm_provider"],
        "llm_api_key_set": bool(c["llm_api_key"]),
        "embedding_provider": c["embedding_provider"],
        "embedding_api_key_set": bool(c["embedding_api_key"]),
        "tolerance_percent": c["tolerance_percent"],
    }


def set_config(tenant_id: Any, patch: dict[str, Any]) -> dict[str, Any]:
    cur = _CONFIG.setdefault(str(tenant_id), {})
    for k in _FIELDS:
        if k in patch and patch[k] is not None and patch[k] != "":
            cur[k] = patch[k]
    return get_config(tenant_id)


def build_engine_config(tenant_id: Any) -> dict[str, Any]:
    """엔진 주입용 오버레이 — provider + 직접 키(_direct_api_key) + tolerance.

    키가 비어있으면 _direct_api_key 를 넣지 않음 → 엔진이 서버 env 키로 폴백.
    """
    c = {**_DEFAULT, **_CONFIG.get(str(tenant_id), {})}
    llm: dict[str, Any] = {"provider": c["llm_provider"]}
    if c["llm_api_key"]:
        llm["_direct_api_key"] = c["llm_api_key"]
    emb: dict[str, Any] = {"provider": c["embedding_provider"]}
    if c["embedding_api_key"]:
        emb["_direct_api_key"] = c["embedding_api_key"]
    return {
        "llm": llm,
        "embedding": emb,
        "verification": {"tolerance_percent": c["tolerance_percent"]},
    }
